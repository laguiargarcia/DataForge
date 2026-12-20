import argparse
import glob as _glob
import polars as pl
from pathlib import Path

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))

parser = argparse.ArgumentParser()
parser.add_argument("--source", required=True)
parser.add_argument("--target", required=True)
args = parser.parse_args()

src_root = _connection_root(args.source)

acc_glob = str(src_root / "accounts" / "ingestion_date=*" / "data.parquet")

# Raw partitions are all-VARCHAR and each fetch only emits the keys present in that fetch, so
# column sets differ per file. diagonal_relaxed unions columns and fills missing as null
# (the Polars equivalent of DuckDB's read_parquet(..., union_by_name=true)).
# Fixed cleansed output schema (mirrors the final .select below): identity/descriptive Utf8,
# balance Float64. number/subtype/transfer_number now flow (D2/D3): the natural-key derivation
# in cleansed2curated_accounts.py reads them (account_uuid last4 from number, kind from subtype,
# institution/bank-code from transfer_number) — A17 "no consumer reads them" no longer holds.
ACCOUNT_IDS_SCHEMA = {"id": pl.Utf8, "itemId": pl.Utf8, "current_id": pl.Utf8}
OUTPUT_SCHEMA = {
    "id": pl.Utf8, "itemId": pl.Utf8, "type": pl.Utf8, "subtype": pl.Utf8,
    "number": pl.Utf8, "transfer_number": pl.Utf8, "name": pl.Utf8,
    "balance": pl.Float64, "currency": pl.Utf8, "creditData": pl.Utf8, "ingested_at": pl.Utf8,
}
# The items of the latest fetch, by their number in the items table and never by their id: what the
# published dim_item says of each bank connection (df-qrc49.7).
ITEMS_SCHEMA = {"item": pl.Utf8, "status": pl.Utf8, "lastUpdatedAt": pl.Utf8, "ingested_at": pl.Utf8, "stale": pl.Boolean}


# Each item of the latest fetch against its lastUpdatedAt (df-hm2fm), its status (df-nwxln) and when its
# authorization runs out (df-favtx): warnings, never a stop. The latest day's file holds every fetch of that day
# (df-5exw.1): only its last fetch counts. A fetch before df-favtx has no consentExpiresAt: validate reads the
# missing column as null, no warning.
item_files = sorted(_glob.glob(str(src_root / "items" / "ingestion_date=*" / "data.parquet")))
last_fetch = pl.DataFrame(schema=ITEMS_SCHEMA)
if item_files:
    items = read_raw(item_files[-1:])
    items = items.filter(pl.col("ingested_at") == pl.col("ingested_at").max())
    validate(items, "raw.items", item_rules(items, stopped_items()), key="item")
    # A partition from before the fetch wrote the status has no such column.
    items = items.with_columns(pl.lit(None, dtype=pl.Utf8).alias(col) for col in ("status", "lastUpdatedAt") if col not in items.columns)
    last_fetch = items.select("item", "status", "lastUpdatedAt", "ingested_at", stale=stale_item())
write_delta_overwrite("cleansed", "items", last_fetch)

files = sorted(_glob.glob(acc_glob))

if not files:
    # No raw accounts partition (the glob matched nothing). Accounts are rebuilt every run
    # (SCD1 overwrite), so ship an empty, correctly-typed table — the column contract is known
    # in-script, so downstream U3 sees the same schema either way (mirrors raw2cleansed_investments).
    latest = pl.DataFrame(schema=OUTPUT_SCHEMA)
    write_delta_overwrite("cleansed", "accounts", latest)
    write_delta_overwrite("cleansed", "account_ids", pl.DataFrame(schema=ACCOUNT_IDS_SCHEMA))
    print("accounts: 0 rows written to cleansed (no raw partition)")
    raise SystemExit(0)

# Accounts are SCD Type 1 (keep latest, no history). Pluggy returns the full account set
# each fetch, so latest-per-id across all raw partitions is the current state — safe to
# drop and rebuild every run (unlike snapshot facts, which have no replay source).
raw = read_raw(files)
validate(raw, "raw.accounts", RAW_ACCOUNTS_RULES)
# An account Pluggy re-created under a new id (a reconnect) is one account: its old rows count as
# rows of the current id, so the latest of them all is the account (df-plnmm).
# cleansed.account_ids keeps every id raw ever had, with its item and its current id: a holding
# fetched under the old item still finds its institution through it (cleansed2curated_investments.py).
account_ids = (latest_by_key([raw], ["id"], "ingested_at").select("id", "itemId")
               .join(current_account_ids(raw), on="id").select(list(ACCOUNT_IDS_SCHEMA)))
raw = to_current_account(raw, "id", account_ids.select("id", "current_id"))
df = latest_by_key([raw], ["id"], "ingested_at")

# Pluggy omits a key when no account in the fetch carries it, and the raw writer only emits
# columns that appear — so for a bank-only item creditData is absent, and for a credit-only
# item bankData/subtype/number may be absent. Project each defensively as typed NULL.
for col in ("creditData", "bankData", "subtype", "number"):
    if col not in df.columns:
        df = df.with_columns(pl.lit(None, dtype=pl.Utf8).alias(col))

# transfer_number: parse it out of the raw bankData repr blob row-by-row (None for credit /
# no-bankData accounts). bankData itself is NOT carried past cleansed — only its transferNumber.
df = df.with_columns(
    pl.col("bankData")
    .map_elements(_parse_transfer_number, return_dtype=pl.Utf8)
    .alias("transfer_number")
)

# itemId is native to the Pluggy payload (institution FK; resolved to a name at U3).
# creditData is carried as a raw blob (Python-repr string); U4 parses availableCreditLimit.
# number/subtype/transfer_number feed the natural-key account_uuid derivation at U3.
latest = df.select(
    "id",
    "itemId",
    "type",
    pl.col("subtype").cast(pl.Utf8, strict=False).alias("subtype"),
    pl.col("number").cast(pl.Utf8, strict=False).alias("number"),
    pl.col("transfer_number").cast(pl.Utf8, strict=False).alias("transfer_number"),
    "name",
    pl.col("balance").cast(pl.Float64, strict=False).alias("balance"),
    pl.col("currencyCode").alias("currency"),
    "creditData",
    "ingested_at",
)

write_delta_overwrite("cleansed", "accounts", latest)
write_delta_overwrite("cleansed", "account_ids", account_ids)

# Reconciliation (df-ahua.22): every current account id of raw is in cleansed once (an id Pluggy
# replaced is a row of account_ids only).
validate(layer_totals(df, read_delta_table("cleansed", "accounts"), ["id"]),
         "cleansed.accounts vs raw", IDS_KEPT_RULES)

print(f"accounts: {len(latest)} rows written to cleansed")
