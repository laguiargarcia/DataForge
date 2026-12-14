import argparse
import polars as pl
from pathlib import Path

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))
from ninho.financas.regras.classificacao import TAG_APLICACAO_AUTOMATICA, TAG_TRANSFERENCIA, eh_aplicacao_automatica

# Pluggy taxonomy code for "Credit card payment" — tags both bill-settlement legs
# (checking-side debit + card-side payment) identically across any institution.
CC_PAYMENT_CATEGORY_ID = "05100000"
# On the bank, Pluggy also files a Pix QR Code paid to a merchant as 05100000 (measured on the real
# data, df-t6h2: one in 09/2026, with no card leg). A Pix 05100000 debit is a payment only when a
# mirror below finds its card leg, tagged or not (df-zpme).
PIX_OPERATION_TYPE = "PIX"
# On the card, the bill payment by automatic debit comes as "Transfer - Internal" (05060000) since
# 07/2026, measured on the real data (df-sf61); every 05060000 inflow on a card is a bill payment.
CARD_SIDE_PAYMENT_CATEGORY_IDS = (CC_PAYMENT_CATEGORY_ID, "05060000")


parser = argparse.ArgumentParser()
parser.add_argument("--source", required=True)   # cleansed
parser.add_argument("--target", required=True)   # curated
args = parser.parse_args()

# account_uuid comes from dim_account (inner join). dim_account has every cleansed account (D3, no
# quarantine), so the reconciliation before the write refuses a transaction this join would drop.
transactions = read_delta_table(args.source, "transactions")
dim_account = read_delta_table(args.target, "dim_account")
owners = account_owners(dim_account)

# df-s65 (A5 freeze): description_normalized + etl_merchant_key are now FROZEN at the cleansed
# insert (raw2cleansed.py) and carried here. Fail fast rather than silently re-deriving (which
# would violate A5) when an old cleansed table predates the freeze.
for _frozen in ("description_normalized", "etl_merchant_key"):
    if _frozen not in transactions.columns:
        raise RuntimeError(
            "cleansed.transactions missing frozen columns "
            "(description_normalized/etl_merchant_key) — run raw2cleansed.py, which rebuilds it "
            "from all of raw (df-s65)."
        )

for _carried in ("status", "txn_type", "operation_type"):
    if _carried not in transactions.columns:
        raise RuntimeError(
            "cleansed.transactions missing v3 carried columns (status/txn_type/"
            "operation_type) — run raw2cleansed.py, which rebuilds it from all of raw (df-668.1)."
        )

joined = transactions.join(
    dim_account.select(
        pl.col("pluggy_account_id"),
        pl.col("account_uuid"),
    ),
    left_on="accountId",
    right_on="pluggy_account_id",
    how="inner",
)

fact_rows = []
for row in joined.iter_rows(named=True):
    account_type = row["account_type"]
    amount = row["amount"]
    amount_signed = -amount if account_type == "CREDIT" else amount
    # df-s65 (A5 freeze): carry the frozen cleansed columns, do NOT re-derive.
    description_normalized = row["description_normalized"]
    etl_merchant_key = row["etl_merchant_key"]
    fact_rows.append((
        row["id"], row["date"], row["account_uuid"], account_type, etl_merchant_key,
        description_normalized, amount, amount_signed, row["category"], row["categoryId"],
        row["counterparty_document"], row["payment_method"],
        row["cc_bill_id"], row["cc_installment_number"],
        row["cc_total_installments"], row["cc_purchase_date"],
        row["status"], row["txn_type"], row["operation_type"],
        row["counterparty_name"],
    ))

# Event fact (one row per transaction id) — rebuilt each run from cleansed.transactions, which raw2cleansed
# rebuilds from all of raw (df-5exw). Unlike the snapshot facts it is DROP+CREATE, not append-only:
# durability lives upstream, in raw, exactly as dim_account is rebuilt each run.
df = pl.DataFrame(
    fact_rows,
    schema={
        "id": pl.Utf8,
        "date": pl.Date,
        "account_uuid": pl.Utf8,
        "account_type": pl.Utf8,
        "etl_merchant_key": pl.Utf8,
        "description_normalized": pl.Utf8,
        "amount": pl.Float64,
        "amount_signed": pl.Float64,
        "category": pl.Utf8,
        "categoryId": pl.Utf8,
        "counterparty_document": pl.Utf8,
        "payment_method": pl.Utf8,
        "cc_bill_id": pl.Utf8,
        "cc_installment_number": pl.Int64,
        "cc_total_installments": pl.Int64,
        "cc_purchase_date": pl.Date,
        "status": pl.Utf8,
        "txn_type": pl.Utf8,
        "operation_type": pl.Utf8,
        "_counterparty_name": pl.Utf8,
    },
    orient="row",
)

# df-668.1 (E4): cash-basis gate — a row is settled cash iff it hit a BANK account and POSTED.
df = df.with_columns(
    cash_flag=((pl.col("account_type") == "BANK") & (pl.col("status") == "POSTED")).fill_null(False)
)

# df-dnc + E2b: structural etl_tag (E3 precedence step 1 — user rules can never override).
INVESTMENT_CATEGORY_PREFIX = "03"          # Pluggy 03xxxxxx = Investments family
RESGATE_OPERATION_TYPE = "RESGATE_APLIC_FINANCEIRA"
# Pluggy files a pension benefit received (INSS) under 0307 "Pension", inside the Investments family. A
# credit there is a benefit, so income; a debit stays an investment, a pension contribution (df-g9yre).
PENSION_CATEGORY_PREFIX = "0307"

# df-7twv.2: an automatic investment or redemption line of a BANK account is internal movement (account <->
# automatic investment), not an investment flow, whatever its category (Pluggy files it as Investments, the
# redemption as RESGATE_APLIC_FINANCEIRA). The description is cleansed's raw one, not description_normalized.
_aplicacao_automatica_ids = transactions.filter(
    (pl.col("account_type") == "BANK") & eh_aplicacao_automatica())["id"]

df = df.with_columns(
    etl_tag=pl.when(pl.col("id").is_in(_aplicacao_automatica_ids.implode()))
    .then(pl.lit(TAG_APLICACAO_AUTOMATICA))
    .when(
        (pl.col("categoryId").str.starts_with(INVESTMENT_CATEGORY_PREFIX)
         & ~(pl.col("categoryId").str.starts_with(PENSION_CATEGORY_PREFIX) & (pl.col("txn_type") == "CREDIT")))
        | (pl.col("operation_type") == RESGATE_OPERATION_TYPE)
    )
    .then(pl.lit("investment"))
    .when(
        (pl.col("account_type") == "BANK")
        & (pl.col("categoryId") == CC_PAYMENT_CATEGORY_ID)
        & pl.col("operation_type").ne_missing(PIX_OPERATION_TYPE)
    )
    .then(pl.lit("card_payment_bank"))
    .when(
        (pl.col("account_type") == "CREDIT")
        & (pl.col("txn_type") == "CREDIT")
        & pl.col("categoryId").is_in(CARD_SIDE_PAYMENT_CATEGORY_IDS)
    )
    .then(pl.lit("card_payment_card"))
    .otherwise(None)
)

# The three mirrors below pair the legs of one person only (df-8x0m.23.6.8.7): when one person pays the
# other's card, each sees only their own side, so those two legs stay unpaired. The owner is the account's
# (dim_account, read above; the column pessoa itself is stamped at the end); an account nobody owns pairs
# only with another nobody owns, hence nulls_equal.
# Shape 3 (df-sf61): the BANK leg of the automatic debit carries no stable category (03000000, null
# or 05060000 from 07/2026 on), so mirror-match BANK debits against the card-side payment legs: equal
# |amount|, within 3 days. It overrides a category-made `investment` tag: Pluggy filed two of these
# debits as Investments. Same known limitation as Shape 2, mirrored: a genuine debit (an investment
# included) equal to the centavo to a bill payment within the window is taken as the payment.
_card_legs = with_owner(df.filter(pl.col("etl_tag") == "card_payment_card"), owners).select(
    pl.col("amount").abs().round(2).alias("_pay_abs"),
    pl.col("date").alias("_pay_date"),
    OWNER,
)
_bank_mirror_ids = (
    df.filter(
        (pl.col("account_type") == "BANK")
        & (pl.col("txn_type") == "DEBIT")
        & (pl.col("etl_tag").is_null() | (pl.col("etl_tag") == "investment"))
    )
    .pipe(with_owner, owners)
    .select("id", pl.col("amount").abs().round(2).alias("_pay_abs"), "date", OWNER)
    .join(_card_legs, on=["_pay_abs", OWNER], nulls_equal=True)
    .filter((pl.col("date") - pl.col("_pay_date")).dt.total_days().abs() <= MIRROR_WINDOW_DAYS)["id"]
    .unique()
)
df = df.with_columns(
    etl_tag=pl.when(pl.col("id").is_in(_bank_mirror_ids.implode()))
    .then(pl.lit("card_payment_bank"))
    .otherwise(pl.col("etl_tag"))
)

# A bill paid by Pix whose card leg Pluggy mislabeled (df-zpme): an untagged Pix 05100000 debit is
# the bank leg when an untagged inflow on a card has its |amount| within 3 days; Shape 2 below then
# tags that inflow. Without it neither leg is tagged and the leg-without-pair warning stays quiet.
_card_inflows = with_owner(df.filter(
    (pl.col("account_type") == "CREDIT") & (pl.col("txn_type") == "CREDIT") & pl.col("etl_tag").is_null()
), owners).select(pl.col("amount").abs().round(2).alias("_pay_abs"), pl.col("date").alias("_pay_date"), OWNER)
_pix_mirror_ids = (
    df.filter(
        (pl.col("account_type") == "BANK")
        & (pl.col("txn_type") == "DEBIT")
        & (pl.col("categoryId") == CC_PAYMENT_CATEGORY_ID)
        & (pl.col("operation_type") == PIX_OPERATION_TYPE)
        & pl.col("etl_tag").is_null()
    )
    .pipe(with_owner, owners)
    .select("id", pl.col("amount").abs().round(2).alias("_pay_abs"), "date", OWNER)
    .join(_card_inflows, on=["_pay_abs", OWNER], nulls_equal=True)
    .filter((pl.col("date") - pl.col("_pay_date")).dt.total_days().abs() <= MIRROR_WINDOW_DAYS)["id"]
    .unique()
)
df = df.with_columns(
    etl_tag=pl.when(pl.col("id").is_in(_pix_mirror_ids.implode()))
    .then(pl.lit("card_payment_bank"))
    .otherwise(pl.col("etl_tag"))
)

# Shape 2 (Finding B): the card-side leg is mislabeled (Shopping/08000000), so mirror-match
# untagged CREDIT-account inflows against BANK payment legs: equal |amount|, within 3 days.
# Known limitation (final review): a genuine refund whose |amount| coincides to the centavo
# with a bill payment within the ±3-day window gets tagged card_payment_card and escapes
# df-0fc netting; accepted (documented) — Saúde unaffected (both rows non-cash), Cartão
# surface risk only.
_bank_legs = with_owner(df.filter(pl.col("etl_tag") == "card_payment_bank"), owners).select(
    pl.col("amount").abs().round(2).alias("_pay_abs"),
    pl.col("date").alias("_pay_date"),
    OWNER,
)
_mirror_ids = (
    df.filter(
        (pl.col("account_type") == "CREDIT")
        & (pl.col("txn_type") == "CREDIT")
        & pl.col("etl_tag").is_null()
    )
    .pipe(with_owner, owners)
    .select("id", pl.col("amount").abs().round(2).alias("_pay_abs"), "date", OWNER)
    .join(_bank_legs, on=["_pay_abs", OWNER], nulls_equal=True)
    .filter((pl.col("date") - pl.col("_pay_date")).dt.total_days().abs() <= MIRROR_WINDOW_DAYS)["id"]
    .unique()
)
df = df.with_columns(
    etl_tag=pl.when(pl.col("id").is_in(_mirror_ids.implode()))
    .then(pl.lit("card_payment_card"))
    .otherwise(pl.col("etl_tag"))
)

# One person pays another's card (df-8x0m.23.6.8.19, decided by Lucas 2026-12-03): the bank leg, which its
# category tagged above, is money that left the payer for good, so it is an expense of hers and not the
# payment of a card of her own. It is the leg with no card leg of its owner of equal |amount| within the
# window but with one of another person; both accounts have an owner, so an account nobody marked yet
# never turns a payment into an expense. The tag keeps the pair known to the leg-without-pair warning;
# the classification treats it as any untagged row. The card leg stays a payment: that bill was paid.
_paid_card_legs = with_owner(df.filter(pl.col("etl_tag") == TAG_CARD_PAYMENT_CARD), owners).select(
    pl.col("amount").abs().round(2).alias("_pay_abs"),
    pl.col("date").alias("_pay_date"),
    pl.col(OWNER).alias("_card_owner"),
)
_bank_with_card = (
    df.filter(pl.col("etl_tag") == "card_payment_bank")
    .pipe(with_owner, owners)
    .select("id", pl.col("amount").abs().round(2).alias("_pay_abs"), "date", OWNER)
    .join(_paid_card_legs, on="_pay_abs")
    .filter((pl.col("date") - pl.col("_pay_date")).dt.total_days().abs() <= MIRROR_WINDOW_DAYS)
)
_own_card_ids = _bank_with_card.filter(pl.col(OWNER).eq_missing(pl.col("_card_owner")))["id"]
_anothers_card_ids = _bank_with_card.filter(
    pl.col(OWNER).is_not_null() & pl.col("_card_owner").is_not_null() & (pl.col(OWNER) != pl.col("_card_owner"))
    & ~pl.col("id").is_in(_own_card_ids.implode())
)["id"].unique()
df = df.with_columns(
    etl_tag=pl.when(pl.col("id").is_in(_anothers_card_ids.implode()))
    .then(pl.lit(TAG_PAID_ANOTHERS_CARD))
    .otherwise(pl.col("etl_tag"))
)

# A transfer between two accounts of the house (df-83m8o, decided by Lucas 2026-12-14): the money only changes
# place, so both legs get TAG_TRANSFERENCIA and the classification makes them neutral. The pair is an untagged
# BANK debit and an untagged BANK credit on another account, equal |amount| within the window, each the other's
# only candidate: with two candidates neither leg is tagged. The owner does not matter, a transfer between two
# people of the house is neutral too; the rows tagged above (bill payment, another's card, investment) stay.
# Known limitation, as in the mirrors above: the pair looks at no category nor counterparty, so an expense and an
# unrelated income of the same |amount| on two accounts within the window, with no third candidate, become a
# transfer (both leave the Saúde; a correction of either leg undoes it). A later row of the same |amount| in the
# window makes the pair ambiguous and both legs count again. On the real data (2026-12) every pair found was
# filed by Pluggy as a transfer.
_bank_untagged = df.filter((pl.col("account_type") == "BANK") & pl.col("etl_tag").is_null()).select(
    "id", "account_uuid", "txn_type", "date", pl.col("amount").abs().round(2).alias("_pay_abs"))
_transfers = (
    _bank_untagged.filter(pl.col("txn_type") == "DEBIT")
    .join(_bank_untagged.filter(pl.col("txn_type") == "CREDIT"), on="_pay_abs", suffix="_in")
    .filter((pl.col("account_uuid") != pl.col("account_uuid_in"))
            & ((pl.col("date") - pl.col("date_in")).dt.total_days().abs() <= MIRROR_WINDOW_DAYS))
    .filter((pl.len().over("id") == 1) & (pl.len().over("id_in") == 1))
)
df = df.with_columns(
    etl_tag=pl.when(pl.col("id").is_in(pl.concat([_transfers["id"], _transfers["id_in"]]).implode()))
    .then(pl.lit(TAG_TRANSFERENCIA))
    .otherwise(pl.col("etl_tag"))
)

# df-0fc: reversal netting. Candidates: CREDIT-account rows with a cc_bill_id, not payment
# legs. Within (cc_bill_id, |amount|), pair k = min(#DEBIT, #CREDIT) rows per side, earliest
# first (date, id) — both members of a pair get netting_applied=True. Flag, never drop.
_cand = (
    df.filter(
        (pl.col("account_type") == "CREDIT")
        & pl.col("cc_bill_id").is_not_null()
        & pl.col("etl_tag").is_null()
    )
    .select("id", "cc_bill_id", "txn_type", "date",
            pl.col("amount").abs().round(2).alias("_amount_abs"))
    .sort(["cc_bill_id", "_amount_abs", "txn_type", "date", "id"])
    .with_columns(
        _rank=pl.int_range(pl.len()).over(["cc_bill_id", "_amount_abs", "txn_type"]) + 1
    )
)
_pairs = (
    _cand.group_by(["cc_bill_id", "_amount_abs"])
    .agg(
        _n_debit=(pl.col("txn_type") == "DEBIT").sum(),
        _n_credit=(pl.col("txn_type") == "CREDIT").sum(),
    )
    .with_columns(_k=pl.min_horizontal("_n_debit", "_n_credit"))
)
_netted_ids = (
    _cand.join(_pairs.select("cc_bill_id", "_amount_abs", "_k"), on=["cc_bill_id", "_amount_abs"])
    .filter(pl.col("_rank") <= pl.col("_k"))["id"]
)
df = df.with_columns(netting_applied=pl.col("id").is_in(_netted_ids.implode()))

# df-668.2 (D2 default): income source key — cleaned receiver on untagged BANK inflows.
# counterparty_name preferred (the payer), fallback etl_merchant_key; whitespace collapsed.
df = df.with_columns(
    income_source_key=pl.when(
        (pl.col("account_type") == "BANK")
        & (pl.col("txn_type") == "CREDIT")
        & pl.col("etl_tag").is_null()
    )
    .then(
        pl.coalesce(pl.col("_counterparty_name"), pl.col("etl_merchant_key"))
        .str.replace_all(r"\s+", " ")
        .str.strip_chars()
    )
    .otherwise(None)
).drop("_counterparty_name")

# The owner of each transaction is the owner of its account (dim_account, df-8x0m.23.6.8.4); a
# transaction of an account nobody owns stays, with pessoa null.
df = with_owner(df, owners)

# Checks before the write (ADR 0004): a bad day leaves yesterday's fact_transaction, and so the
# report, as it was. The calendar rule is suspicious: dim_calendar has no reader today (df-cri), and
# the calendar task runs before this one, from the previous run's facts.
calendar_dates = (read_delta_table(args.target, "dim_calendar")["date"]
                  if delta_table_exists(args.target, "dim_calendar") else pl.Series(dtype=pl.Date))
validate(df, "curated.fact_transaction", FACT_TRANSACTION_RULES + [
    ("date has no row in dim_calendar", SUSPICIOUS, not_in("date", calendar_dates)),
    no_dim_account_rule(dim_account),
    bill_payment_leg_without_pair_rule(df),
])
# Reconciliation (df-ahua.22): per account, every cleansed transaction is in the fact once, with the
# same amount total. dim_account has every cleansed account (D3), so a transaction the inner join
# above drops is a lost account, not an excluded one (df-ahua.4.9).
validate(
    layer_totals(
        transactions,
        df.join(transactions.select("id", "accountId"), on="id", how="left"),
        ["accountId"], "amount",
    ),
    "curated.fact_transaction vs cleansed", TOTALS_CONSERVED_RULES, "accountId",
)

write_delta_overwrite(args.target, "fact_transaction", df)

# df-5exw.6: each id that left for a live one (its vale_como chain ends on a cleansed transaction) -> that live
# id and its own first fetch: classify applies a correction made on any id of the group to the live one.
saidas = read_delta_table(args.source, "transactions_saidas")
vivo_do_id = (vale_como_fim(saidas).filter(pl.col("fim").is_in(transactions["id"].implode()))
              .join(saidas.select("id", "primeira_coleta"), on="id")
              .select("id", pl.col("fim").alias("vivo"), "primeira_coleta"))
write_delta_overwrite(args.target, "vivo_do_id", vivo_do_id)

print(f"fact_transaction: {len(df)} rows -> curated | vivo_do_id: {vivo_do_id.height} ids of a live one")
