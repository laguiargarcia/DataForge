import argparse
import ast
import glob as _glob
import os
import re
import yaml
import polars as pl
from contextlib import closing
from datetime import date
from pathlib import Path

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))
from ninho.financas.conferencias.conferencia_fatura import copias_pela_fatura
from ninho.financas.conferencias.conferencia_saldo import instante
from ninho.financas.conferencias.julgamento import CONFLITO_DECISAO, COPIA_NA_FATURA, julgar
from ninho.financas.regras.edicao import SCHEMA_DECISOES, abrir_leitura, ler_decisoes, ler_versoes, retrato

# df-s65 (A5 freeze): description_normalized + etl_merchant_key are derived ONCE here at the
# cleansed insert (mirroring the df-pzu counterparty freeze) and carried by cleansed2curated.
# Config-driven merchant_key normalization (multi-institution). Env override mirrors the
# fact_*_snapshot --parquet-path pattern and gives tests a seam.
_norm_config_path = Path(
    os.environ.get("MERCHANT_NORM_CONFIG")
    or str(Path(__file__).parent.parent.parent / "config" / "merchant_normalization.yaml")
)
with open(_norm_config_path, encoding="utf-8") as _f:
    _norm_rules = yaml.safe_load(_f).get("rules", [])


def _rule_applies_to(rule, institution):
    """A10: a rule with no `institution:` key is match-all. A rule WITH `institution:`
    (string or list) is eligible only when `institution` is non-None and in that set.
    `institution=None` => skip the institution filter (match-all, pre-A10 behaviour)."""
    declared = rule.get("institution")
    if declared is None:
        return True
    if institution is None:
        return False
    allowed = [declared] if isinstance(declared, str) else list(declared)
    return institution in allowed


def _normalize_description(description, institution=None):
    """Return the canonical normalized description string (spec §5 description_normalized):
    first matching rule's strips applied, whitespace collapsed. A10-scoped by institution.
    Frozen with institution=None (match-all) — identical output to the pre-freeze curated
    derivation under today's un-scoped config (df-s65)."""
    text = description or ""
    for rule in _norm_rules:
        if not _rule_applies_to(rule, institution):
            continue
        if re.search(rule["match"], text):
            for pat in rule.get("strip", []):
                text = re.sub(pat, "", text)
            break
    return re.sub(r"\s+", " ", text).strip()


def _merchant_name(merchant_value):
    """df-7sa: raw `merchant` is str()-ified at landing, so a nested Pluggy merchant object
    arrives as a Python repr-string like "{'name': 'ACME', 'businessName': 'ACME LTDA'}".
    If it parses to a dict, return name (preferred) or businessName; a non-empty plain string
    is returned unchanged; empty/None/"None" -> None."""
    if merchant_value is None:
        return None
    s = str(merchant_value).strip()
    if not s or s == "None":
        return None
    try:
        obj = ast.literal_eval(s)
    except (ValueError, SyntaxError):
        return s  # plain string, not a repr — use verbatim
    if isinstance(obj, dict):
        return obj.get("name") or obj.get("businessName")
    return s


def _merchant_key(description, merchant_value, counterparty_name):
    """etl_merchant_key precedence (df-pzu): Pluggy `merchant` name -> counterparty name
    (frozen cleansed column) -> normalized description. Frozen with institution=None."""
    name = _merchant_name(merchant_value)
    if name:
        return name
    if counterparty_name:
        return counterparty_name
    return _normalize_description(description)

# df-pzu: 4 frozen counterparty columns parsed once from raw.transactions.paymentData (a Python
# repr string, or "None"). Computed here at cleansed insert (A5) and carried thereafter.
_CP_DTYPE = pl.Struct({
    "counterparty_name": pl.Utf8,
    "counterparty_document": pl.Utf8,
    "counterparty_document_type": pl.Utf8,
    "payment_method": pl.Utf8,
})


# documentNumber.type -> the PF/PJ kind cleansed keeps; any other type is None.
_DOCUMENT_KIND = {"CNPJ": "PJ", "CPF": "PF"}


def _repr_dict(repr_str):
    """Parse a raw column holding a Python repr string. Return the dict, or None when the column
    is empty, the literal "None", malformed, or not a dict."""
    if not repr_str or repr_str == "None":
        return None
    try:
        obj = ast.literal_eval(repr_str)
    except (ValueError, SyntaxError):
        return None
    return obj if isinstance(obj, dict) else None


def _document(side):
    """(value, PF/PJ kind) of a paymentData side's documentNumber; None for what is missing."""
    dn = side.get("documentNumber")
    if not isinstance(dn, dict):
        return None, None
    raw_type = dn.get("type")
    return dn.get("value"), _DOCUMENT_KIND.get(raw_type) if isinstance(raw_type, str) else None


def _counterparty(txn_type, payment_data_str):
    name = doc = doc_type = method = None
    pd_obj = _repr_dict(payment_data_str)
    if pd_obj is not None:
        method = pd_obj.get("paymentMethod")
        # Counterparty = the side OPPOSITE our flow: receiver on a DEBIT (we paid out),
        # payer on a CREDIT (we were paid). NO fallback to the other side: the opposite side is
        # our own account holder, so falling back would label the holder's own CPF as the
        # counterparty on most rows and break the locked acceptance numbers. The chosen side is
        # simply null when no real counterparty.
        side = pd_obj.get("receiver") if txn_type == "DEBIT" else pd_obj.get("payer")
        if isinstance(side, dict):
            name = side.get("name")
            doc, doc_type = _document(side)
    return {"counterparty_name": name, "counterparty_document": doc,
            "counterparty_document_type": doc_type, "payment_method": method}


# Credit-card metadata: 4 frozen columns parsed once from raw.transactions.creditCardMetadata
# (a Python repr string, or "None"). billId links a charge to its closed bill; the installment
# trio identifies parcel purchases (2026-06-09 fatura-panel spec).
_CC_DTYPE = pl.Struct({
    "cc_bill_id": pl.Utf8,
    "cc_installment_number": pl.Int64,
    "cc_total_installments": pl.Int64,
    "cc_purchase_date": pl.Date,
})


def _cc_meta(meta_str):
    bill_id = inst_n = inst_total = purchase = None
    obj = _repr_dict(meta_str)
    if obj is not None:
        bill_id = obj.get("billId")
        inst_n = obj.get("installmentNumber")
        inst_total = obj.get("totalInstallments")
        pd_raw = obj.get("purchaseDate")
        if pd_raw is not None:
            try:
                purchase = date.fromisoformat(str(pd_raw)[:10])
            except ValueError:
                purchase = None
    return {"cc_bill_id": bill_id,
            "cc_installment_number": int(inst_n) if inst_n is not None else None,
            "cc_total_installments": int(inst_total) if inst_total is not None else None,
            "cc_purchase_date": purchase}


parser = argparse.ArgumentParser()
parser.add_argument("--source", required=True)
parser.add_argument("--target", required=True)
# P3 (df-5exw): an id the last run wrote and raw no longer has stops the run; this lets it through, warned.
parser.add_argument("--aceitar-ids-perdidos", action="store_true")
args = parser.parse_args()

src_root = _connection_root(args.source)

txn_glob = str(src_root / "transactions" / "ingestion_date=*" / "data.parquet")
acc_glob = str(src_root / "accounts" / "ingestion_date=*" / "data.parquet")

# Every run rebuilds cleansed from all of raw (df-5exw): raw keeps every fetch, so the tables are what raw
# says today, whatever earlier runs wrote. No raw partition fails here, before any write.
txn_files = sorted(_glob.glob(txn_glob))
if not txn_files:
    raise FileNotFoundError(f"raw has no transactions partition ({txn_glob}); cleansed is left as it was")
txn_raw = read_raw(txn_files)
# Check the combined raw before anything is derived from it (ADR 0004, df-ahua.3): impossible data
# stops here and cleansed keeps yesterday's rows.
validate(txn_raw, "raw.transactions", RAW_TRANSACTIONS_RULES)

# Defensive: old raw partitions predate these columns. diagonal_relaxed only surfaces a column present in at
# least one file, so project them as typed NULL if entirely absent.
txn_raw = txn_raw.with_columns(pl.lit(None, dtype=pl.Utf8).alias(c) for c in (
    "type", "paymentData", "creditCardMetadata", "status", "operationType", "amountInAccountCurrency", "createdAt")
    if c not in txn_raw.columns)

# The transactions of an account Pluggy re-created under a new id are transactions of the current
# id (df-plnmm). original_account keeps the id each row was fetched under, for julgar's twins.
acc_raw = read_raw(sorted(_glob.glob(acc_glob)))
txn_raw = to_current_account(txn_raw.with_columns(original_account=pl.col("accountId")), "accountId",
                             current_account_ids(acc_raw))

_DAY = pl.col("date").str.slice(0, 10).str.to_date("%Y-%m-%d", strict=False)
# The instant of the transaction (UTC); a raw date without a time is that day's midnight UTC.
_INSTANT = instante("date").alias("instante")
# df-ahua.3.1: a purchase in another currency has the foreign value in `amount` and the account-currency
# value, converted by the bank, in amountInAccountCurrency (null on every BRL row). cleansed keeps the
# account-currency amount, the one curated sums.
_AMOUNT = pl.coalesce("amountInAccountCurrency", "amount").cast(pl.Float64, strict=False).alias("amount")

# The person's decisions on the queue (R4), by transacao_id, from the app database, read only. Only the account's
# owner can decide (the server checks it), so every person's decisions are read, all in one snapshot.
with closing(abrir_leitura(_connection_root("banco_app"))) as _conn, retrato(_conn):
    decisions = pl.concat([pl.DataFrame(schema=SCHEMA_DECISOES),
                           *(ler_decisoes(_conn, person) for person in ler_versoes(_conn))])

# The judgement of every id (ninho/financas/conferencias/julgamento.py): the ids that count and the ones that
# leave (twin of a re-created account, replaced pending, same as another or not real by the person, expired
# pending), each with its reason and the id it counts as. Gone from the latest fetch alone removes nothing (R1).
newest_fetch = txn_raw["ingested_at"].max()
kept, saidas = julgar(txn_raw.select("id", "accountId", "original_account", _DAY, _INSTANT, _AMOUNT, "description",
                                     "status", "ingested_at"), decisions, newest_fetch)

# The fetches of each id: the first and the last (instants, or the day in old fetches) and the days it came.
presence = txn_raw.group_by("id").agg(
    pl.col("ingested_at").min().alias("primeira_coleta"), pl.col("ingested_at").max().alias("ultima_coleta"),
    pl.col("ingested_at").str.slice(0, 10).n_unique().cast(pl.Int64).alias("n_coletas"))

# Dedup raw transactions latest-per-id (latest ingested_at wins).
txn_latest = latest_by_key([txn_raw], ["id"], "ingested_at")

# Parse paymentData -> 4 frozen counterparty columns (df-pzu).
txn_latest = txn_latest.with_columns(
    pl.struct(["type", "paymentData"]).map_elements(
        lambda s: _counterparty(s.get("type"), s.get("paymentData")),
        return_dtype=_CP_DTYPE,
    ).alias("_cp")
).unnest("_cp")

# Parse creditCardMetadata -> 4 frozen credit-card columns (fatura-panel spec).
txn_latest = txn_latest.with_columns(
    pl.col("creditCardMetadata").map_elements(_cc_meta, return_dtype=_CC_DTYPE).alias("_cc")
).unnest("_cc")

# df-s65 (A5 freeze) + df-7sa fix: derive description_normalized + etl_merchant_key ONCE here
# (counterparty_name is the already-frozen column from the paymentData unnest above). The
# merchant key cleans a nested-object repr-string via _merchant_name; the raw `merchant`
# column is carried as-is (only the derived key is cleaned).
txn_latest = txn_latest.with_columns(
    pl.struct(["description", "merchant", "counterparty_name"]).map_elements(
        lambda s: _normalize_description(s.get("description")),
        return_dtype=pl.Utf8,
    ).alias("description_normalized"),
    pl.struct(["description", "merchant", "counterparty_name"]).map_elements(
        lambda s: _merchant_key(s.get("description"), s.get("merchant"), s.get("counterparty_name")),
        return_dtype=pl.Utf8,
    ).alias("etl_merchant_key"),
)

# Latest account per id → id + type, joined as account_type.
acc_latest = latest_by_key([acc_raw], ["id"], "ingested_at").select(pl.col("id").alias("accountId"), pl.col("type").alias("account_type"))

new_rows = (
    txn_latest.join(acc_latest, on="accountId", how="left")
    .select(
        "id",
        _DAY,
        _AMOUNT,
        "category",
        "categoryId",
        "description",
        "descriptionRaw",
        "merchant",
        pl.col("accountName").alias("account"),
        "accountId",
        "account_type",
        "counterparty_name",
        "counterparty_document",
        "counterparty_document_type",
        "payment_method",
        "cc_bill_id",
        "cc_installment_number",
        "cc_total_installments",
        "cc_purchase_date",
        "description_normalized",
        "etl_merchant_key",
        # df-668.1: E4 carries — settled-cash gate + flow direction + operation kind.
        pl.col("status").cast(pl.Utf8).alias("status"),
        pl.col("type").cast(pl.Utf8).alias("txn_type"),
        pl.col("operationType").cast(pl.Utf8).alias("operation_type"),
        "ingested_at",
        _INSTANT,
    )
    .join(presence, on="id")
    .join(kept.select("id", CONFLITO_DECISAO), on="id", how="left")
    .with_columns(pl.col(CONFLITO_DECISAO).fill_null(False))
)

# df-mk25: Pluggy returns a card entry under two ids, and the bill is the card's judge. The rule runs on the
# card's ids that still count: when the first id of a pair stops coming back, it is the one that leaves, and the
# purchase is never lost twice. A copy leaves only when its bill has more entries than its total and removing it
# makes the bill close to the centavo (ninho/financas/conferencias/conferencia_fatura.py); a bill where that is
# not one clear choice keeps everything.
_card = (new_rows.filter((pl.col("account_type") == "CREDIT") & ~pl.col("id").is_in(saidas["id"].implode()))
         .join(txn_latest.select("id", "createdAt"), on="id", how="left"))
_bills = (read_delta_table("cleansed", "bills") if delta_table_exists("cleansed", "bills")
          else pl.DataFrame(schema={c: pl.Utf8 for c in ("id", "accountId", "dueDate", "updatedAt")}
                            | {"totalAmount": pl.Float64}))
_bills = _bills.with_columns(pl.col("dueDate").str.slice(0, 10).str.to_date("%Y-%m-%d", strict=False)
                             .alias("due_date"), pl.col("accountId").alias("account_uuid"))
_statements = (_bills.filter(pl.col("id").is_in(kept_bill_ids(_bills, _card["cc_bill_id"].drop_nulls()).implode()))
               .select("account_uuid", pl.col("id").alias("statement_id"), "due_date",
                       pl.col("totalAmount").cast(pl.Float64).alias("statement_amount")))
copies, _ = copias_pela_fatura(
    _statements, _bills.select("id", "account_uuid", "due_date"),
    _card.select(pl.col("accountId").alias("account_uuid"), "date", "amount", "categoryId", "cc_bill_id",
                 "id", "txn_type", "createdAt", "ultima_coleta"),
    newest_fetch)
# A copy the person said is real ("é real" against copia_na_fatura) stays, and the bill takes no other in its place.
copies = copies.filter(~pl.col("id").is_in(
    kept.filter(pl.col("protegido_de").list.contains(COPIA_NA_FATURA))["id"].implode()))
saidas = pl.concat([saidas, copies.select("id", pl.lit(COPIA_NA_FATURA).alias("saida"),
                                          pl.col("mantido").alias("vale_como"))])

# Two disjoint tables whose union is every id of raw: the transactions that count, and the ones that left.
transactions = new_rows.filter(~pl.col("id").is_in(saidas["id"].implode()))
transactions_saidas = new_rows.drop(CONFLITO_DECISAO).join(saidas, on="id")
validate(transactions, "cleansed.transactions", CLEANSED_TRANSACTIONS_RULES)
validate(vale_como_ends(saidas, transactions["id"]), "cleansed.transactions_saidas", VALE_COMO_RULES)
# unique: a run killed between the two writes leaves an id that moved in both tables.
last_run = pl.concat([pl.DataFrame(schema={"id": pl.Utf8})] + [
    read_delta_table("cleansed", t).select("id") for t in ("transactions", "transactions_saidas")
    if delta_table_exists("cleansed", t)]).unique()
validate(layer_totals(last_run, new_rows, ["id"]), "cleansed.transactions vs last run",
         [(name, SUSPICIOUS, check) for name, _, check in LAST_RUN_IDS_RULES] if args.aceitar_ids_perdidos
         else LAST_RUN_IDS_RULES)

write_delta_overwrite("cleansed", "transactions", transactions)
write_delta_overwrite("cleansed", "transactions_saidas", transactions_saidas)

# Reconciliation (df-ahua.22, df-ahua.4.8): every id of raw is written once, in one of the two tables.
written = pl.concat([read_delta_table("cleansed", t).select("id") for t in ("transactions", "transactions_saidas")])
validate(layer_totals(txn_latest, written, ["id"]), "cleansed.transactions vs raw", IDS_KEPT_RULES)

for saida, count in saidas.group_by("saida").len().sort("saida").rows():
    print(f"transactions: {count} ids out ({saida})")
for copy_id, kept_id in copies.select("id", "mantido").rows():
    print(f"transactions: card entry copied under two ids, the bill settles it: kept {kept_id}, removed {copy_id}")
print(f"transactions: {transactions.height} rows written to cleansed, {transactions_saidas.height} to transactions_saidas")
