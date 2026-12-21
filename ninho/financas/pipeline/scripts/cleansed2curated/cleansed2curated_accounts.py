import argparse
import ast
import os
import yaml
import polars as pl
from contextlib import closing
from pathlib import Path

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))
from ninho.financas.regras.edicao import abrir_leitura, ler_versoes, retrato
from ninho.financas.regras.itens import donos_das_contas

parser = argparse.ArgumentParser()
parser.add_argument("--source", required=True)   # cleansed
parser.add_argument("--target", required=True)   # curated
parser.add_argument("--institutions-config", default=None)
args = parser.parse_args()

# D1: bank (COMPE) code -> institution display name. Permanent key; set once per bank.
config_path = Path(
    args.institutions_config
    or os.environ.get("INSTITUTIONS_CONFIG")
    or str(Path(__file__).parent.parent.parent / "config" / "institutions.yaml")
)
# encoding pinned: the daily job runs under Windows Python (cp1252 locale default), which would
# mis-decode UTF-8 names like 'Banco Fictício' (bytes c3 ad) into 'Banco FictÃ\xadcio' → slug
# 'banco-fictacio'. Always read utf-8.
cfg = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
bank_names = cfg.get("banks") or {}                 # "001" -> "Banco do Brasil"


def _credit_level(credit_data):
    """creditData.level title-cased (repr-parsed), e.g. 'GOLD' -> 'Gold'. None if absent."""
    if not credit_data:
        return None
    try:
        cd = ast.literal_eval(str(credit_data))
        level = cd.get("level")
        return level.title() if level else None
    except (ValueError, SyntaxError, AttributeError):
        return None


cleansed_accounts = read_delta_table(args.source, "accounts")
accounts = cleansed_accounts.to_dicts()

# Pass 1 (BANK rows): bank_code from transfer_number -> institution via institutions.yaml,
# else a logged `unknown-{code}` placeholder. Build itemId -> institution for the item.
item_institution = {}
for a in accounts:
    if a["type"] != "BANK":
        continue
    code = _bank_code(a.get("transfer_number"))
    if code and code in bank_names:
        institution = bank_names[code]
    else:
        institution = f"unknown-{code}" if code else "unknown"
        print(f"dim_account: BANK account {a['id']} has bank code {code!r} not in "
              f"institutions.yaml — using placeholder {institution!r} (account still flows).")
    item_institution.setdefault(a["itemId"], institution)

# Pass 2 (CREDIT / no transfer_number): institution = the item's bank institution from Pass 1;
# else a logged `unknown` placeholder (no current case — every connection today has a bank account).
rows = []
for a in accounts:
    account_type = a["type"]
    if account_type == "BANK":
        code = _bank_code(a.get("transfer_number"))
        if code and code in bank_names:
            institution = bank_names[code]
        elif code:
            institution = f"unknown-{code}"
        else:
            institution = "unknown"
    else:
        institution = item_institution.get(a["itemId"])
        if institution is None:
            institution = "unknown"
            print(f"dim_account: CREDIT account {a['id']} (item {a['itemId']}) has no BANK "
                  f"account to inherit an institution from — using placeholder 'unknown'.")

    kind = tipo(account_type, a.get("subtype"))
    # Prefer the account's `number`; fall back to the transferNumber account segment for a BANK
    # account that arrives without a `number` (keeps the uuid stable instead of degenerate).
    last4 = ultimos4(a.get("number") or segmento_da_conta(a.get("transfer_number")))
    slug = slugify(institution)
    account_uuid = f"{slug}-{kind}-{last4}"

    # alias (report-visible). BANK -> '{institution} Conta Corrente' (checking) / 'Poupança'
    # (savings). CREDIT -> '{institution} Cartão {Level}' (creditData.level title-cased).
    if account_type == "BANK":
        suffix = "Poupança" if kind == "savings" else "Conta Corrente"
        alias = f"{institution} {suffix}"
    else:
        level = _credit_level(a.get("creditData"))
        alias = f"{institution} Cartão {level}" if level else f"{institution} Cartão"

    rows.append({
        "account_uuid": account_uuid,
        "pluggy_account_id": a["id"],
        "pluggy_item_id": a["itemId"],
        "name": alias,
        "institution": institution,
        "type": account_type,
        "currency": a["currency"],
    })

# Whose each account is: the admin's mark in the app database (contas_donos, read-only;
# df-8x0m.23.6.8.4) and, for an account without one, the person who connected the item that brought it
# (financas_itens; df-qrc49.5). No database or neither table yet: nobody owns any account, and
# DIM_ACCOUNT_RULES warns.
# In the same snapshot, each person's version of the edits: this is the first task of the run that reads
# them, so every reader after it saw at least this version, and classify records as applied no more than
# it (df-5exw.13): an edit saved while the run goes would otherwise show as applied without being.
with closing(abrir_leitura(_connection_root("banco_app"))) as conn, retrato(conn):
    owners = donos_das_contas(conn, {row["account_uuid"]: row["pluggy_item_id"] for row in rows})
    versions = ler_versoes(conn)

# dim_account: account_uuid, pluggy_account_id, pluggy_item_id (the item that brought the account),
# name=alias, institution, type, currency, and the owner (pessoa, null for an account with no mark
# whose item nobody connected through the house). NO filter — every account flows (D3), an
# account without an owner too. Safe to drop/rebuild from the accumulating cleansed layer each run.
dim = with_owner(pl.DataFrame(
    rows,
    schema={
        "account_uuid": pl.Utf8,
        "pluggy_account_id": pl.Utf8,
        "pluggy_item_id": pl.Utf8,
        "name": pl.Utf8,
        "institution": pl.Utf8,
        "type": pl.Utf8,
        "currency": pl.Utf8,
    },
), owners)

validate(dim, "curated.dim_account", DIM_ACCOUNT_RULES, "pluggy_account_id")
# Every fact joins its accounts on dim_account: an account missing here takes its rows out of every
# fact (df-ahua.4.9).
validate(layer_totals(cleansed_accounts.select(pl.col("id").alias("pluggy_account_id")), dim,
                      ["pluggy_account_id"]),
         "curated.dim_account vs cleansed", ROWS_CARRIED_RULES, "pluggy_account_id")
write_delta_overwrite(args.target, "dim_account", dim)
# dim_item: each bank connection of the latest fetch, by its number in the app's items table (never its
# Pluggy id): the status Pluggy gave, when it last brought data, when it was fetched, and whether it is
# stale (stale_item, the rule of the warning). The Bancos screen reads it (df-qrc49.7). Empty in a lake
# whose cleansed has no items yet.
items = (read_delta_table(args.source, "items") if delta_table_exists(args.source, "items")
         else pl.DataFrame(schema={"item": pl.Utf8, "status": pl.Utf8, "lastUpdatedAt": pl.Utf8, "ingested_at": pl.Utf8, "stale": pl.Boolean}))
dim_item = items.select(
    pl.col("item").cast(pl.Int64, strict=False), "status",
    pl.col("lastUpdatedAt").str.to_datetime(time_unit="us", time_zone="UTC", strict=False).alias("last_updated_at"),
    pl.col("ingested_at").str.to_datetime(time_unit="us", time_zone="UTC", strict=False).alias("fetched_at"),
    "stale").filter(pl.col("item").is_not_null())
write_delta_overwrite(args.target, "dim_item", dim_item)
write_delta_overwrite(args.target, "edicao_lida", pl.DataFrame(
    {"pessoa": list(versions), "versao": list(versions.values())}, schema={"pessoa": pl.String, "versao": pl.Int64}))

print(f"dim_account: {len(dim)} rows -> curated")
