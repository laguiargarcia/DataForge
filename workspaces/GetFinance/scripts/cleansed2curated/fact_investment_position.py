import argparse
import polars as pl
from datetime import date
from pathlib import Path

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))

parser = argparse.ArgumentParser()
parser.add_argument("--source", required=True)   # cleansed
parser.add_argument("--target", required=True)   # curated
args = parser.parse_args()

# holding_uuid comes from dim_investment, which has every cleansed holding (df-bl6n) under the
# identity the pipeline keeps for it (cleansed.holding_identities). The join leaves out only the
# old Pluggy id of a reconnected holding (dim keeps the current id; the old id's snapshots were
# written on their own days, under the same holding_uuid). A holding that matured or was sold
# stops arriving, so no fact is written for it from then on: an honest gap, never a
# carried-forward or fabricated value (A11).
investments = read_delta_table(args.source, "investments")
dim_investment = read_delta_table(args.target, "dim_investment")

joined = investments.join(
    dim_investment.select("pluggy_holding_id", "holding_uuid", OWNER),
    left_on="id",
    right_on="pluggy_holding_id",
    how="inner",
)

fact_rows = []
for row in joined.iter_rows(named=True):
    holding_uuid = row["holding_uuid"]
    amount_original = row["amountOriginal"]
    balance = row["balance"]
    currency = row["currency"]
    ingested_at = row["ingested_at"]
    snapshot_date = date.fromisoformat(str(ingested_at)[:10])
    invested_amount = amount_original
    current_value = balance
    # df-9uv: prefer Pluggy's own P&L (amountProfit, populated by some banks) — amountOriginal is
    # gross-ever-deposited and never reduced by partial withdrawals, so the arithmetic fallback
    # reads withdrawals as losses. Fallback stays for holdings where Pluggy leaves amountProfit
    # NULL: without a partial withdrawal, current − invested remains correct.
    # .get(): tolerate a cleansed table built before amountProfit was carried (SCD1 rebuild).
    amount_profit = row.get("amountProfit")
    ret = None
    if amount_profit is not None:
        ret = amount_profit
    elif invested_amount is not None and current_value is not None:
        ret = current_value - invested_amount
    fact_rows.append((holding_uuid, snapshot_date, invested_amount, current_value, ret, currency, row[OWNER]))

# Append-only snapshot fact: NEVER dropped (a past position has no source — A11). Upsert by
# (holding_uuid, snapshot_date): same-day re-run replaces today's rows; prior dates untouched.
df = pl.DataFrame(
    fact_rows,
    schema={
        "holding_uuid": pl.Utf8,
        "snapshot_date": pl.Date,
        "invested_amount": pl.Float64,
        "current_value": pl.Float64,
        "return": pl.Float64,
        "currency": pl.Utf8,
        OWNER: pl.Utf8,
    },
    orient="row",
)

validate(df, "curated.fact_investment_position", FACT_INVESTMENT_POSITION_RULES, "snapshot_date")
# Reconciliation (df-ahua.4.11): every holding of cleansed that is in the dim is one row of this run.
validate(layer_totals(joined.select("holding_uuid"), df, ["holding_uuid"]),
         "curated.fact_investment_position vs cleansed", ROWS_CARRIED_RULES, "holding_uuid")
# A table from before the owner (df-8x0m.23.6.8.13) gains the column here (merge_schema), null on its rows.
upsert_delta_table(args.target, "fact_investment_position", df, ["holding_uuid", "snapshot_date"])
# The owner is the holding's owner of today (dim_investment) on every day of its history, as every other
# table carries its account's owner of today: the rows of past days, written before the column or under
# an earlier owner, take it too. A holding the dim no longer has keeps the owner its rows had. Only the rows
# whose owner changes are written: a day without a change leaves the files of past days untouched.
update_delta_columns(args.target, "fact_investment_position", dim_investment.select("holding_uuid", OWNER),
                     ["holding_uuid"])

print(f"fact_investment_position: {len(df)} rows this run -> curated")
