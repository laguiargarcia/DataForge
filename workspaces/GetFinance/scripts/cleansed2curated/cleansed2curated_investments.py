import argparse
import sys
import polars as pl
from contextlib import closing
from pathlib import Path

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))
sys.path.insert(0, str(Path(__file__).parent.parent / "report"))
from edicao import VariasPessoas, abrir_leitura, ler_apelidos, leitura_consistente

parser = argparse.ArgumentParser()
parser.add_argument("--source", required=True)   # cleansed
parser.add_argument("--target", required=True)   # curated
args = parser.parse_args()

# Every holding's identity comes from the pipeline itself (cleansed.holding_identities, df-jppv.1)
# and its alias from the owner's edits (the edits database, df-jppv.3); no config file names a
# holding. The itemId -> institution map is derived from the account layers (df-6j6).
HOLDING_IDENTITIES_SCHEMA = {
    "pluggy_holding_id": pl.Utf8, "holding_uuid": pl.Utf8, "natural_key": pl.Utf8, "last_seen": pl.Utf8,
}

# itemId -> institution, derived (no accounts.yaml): cleansed.account_ids carries every account id
# raw ever had with its itemId and its current id; curated.dim_account carries the current id + the
# derived institution. Joining them yields itemId -> institution for every connection with a
# bank/credit account (one item = one institution), the item Pluggy deleted in a reconnect included:
# cleansed keeps its holdings under the old itemId (df-plnmm). One row per itemId.
# DATA DEP (df-6j6): this now requires curated.dim_account. In finance_daily the dim_accounts task
# is transitively upstream (dim_accounts -> fact_balance -> ... -> transform_investments ->
# dim_investments), so ordering holds; this guard makes a standalone/out-of-order run fail clearly.
if not (delta_table_exists(args.target, "dim_account") and delta_table_exists(args.source, "account_ids")):
    raise SystemExit(
        "dim_investment requires cleansed.account_ids and curated.dim_account (itemId -> institution "
        "is derived from them). Run the transform_accounts and dim_accounts tasks first; "
        "finance_daily guarantees this ordering."
    )
account_ids = read_delta_table(args.source, "account_ids")
dim_account = read_delta_table(args.target, "dim_account")
institution_map = (
    account_ids.select(pl.col("current_id").alias("id"), "itemId")
    .join(dim_account.select("pluggy_account_id", "institution"), left_on="id", right_on="pluggy_account_id",
          how="inner")
    .select("itemId", "institution")
    .unique(subset=["itemId"], keep="first")
)
# The owner of each holding (df-8x0m.23.6.8.13): the one owner of all the accounts of its connection, or
# null (functions.py::item_owners). The position and the report take it from this dim.
owners = item_owners(account_ids, dim_account)

investments = read_delta_table(args.source, "investments")

# Every cleansed holding gets an identity (df-bl6n): the one earlier runs gave it or a derived
# one (functions.py::assign_holding_uuids). Drop cleansed's own `institution` before the join: the
# dim's institution is the one derived from the item's accounts (for FIXED_INCOME Pluggy leaves it
# NULL anyway), and dropping it avoids a join-suffix clash.
located = investments.drop("institution").join(institution_map, on="itemId", how="left")
no_institution = pl.col("institution").is_null() | (pl.col("institution").str.strip_chars() == "")
# A holding of an item with no bank/credit account still enters: under the institution
# UNKNOWN_INSTITUTION (as an account of an unlisted bank enters as unknown-<code>), so one such
# holding neither leaves the position nor stops the daily job. The dim's check warns the owner
# while it stays so (DIM_INVESTMENT_RULES, below).
located = located.with_columns(
    pl.when(no_institution).then(pl.lit(UNKNOWN_INSTITUTION)).otherwise("institution").alias("institution"),
    pl.col("itemId").replace_strict(owners, default=None, return_dtype=pl.Utf8).alias(OWNER),
)

# The identities every earlier run gave (cleansed.holding_identities, written below; df-jppv.1):
# an id keeps the one it got, and the new id of a reconnected holding takes the one its natural key
# had. A lake from before that table starts it from the dim_investment of the last run.
previous, known = {}, {}
if delta_table_exists(args.source, "holding_identities"):
    stored = read_delta_table(args.source, "holding_identities")
elif delta_table_exists(args.target, "dim_investment"):
    stored = read_delta_table(args.target, "dim_investment").select(
        "pluggy_holding_id", "holding_uuid",
        pl.lit(None, dtype=pl.Utf8).alias("natural_key"), pl.lit(None, dtype=pl.Utf8).alias("last_seen"))
else:
    stored = pl.DataFrame(schema=HOLDING_IDENTITIES_SCHEMA)
# last_seen: the fetch day the id had on the run before. It settles which of two ids that come
# back together keeps the identity both had: the one that arrived last.
last_seen = dict(zip(stored["pluggy_holding_id"].to_list(), stored["last_seen"].to_list(), strict=True))
holdings = [
    {"id": h["id"], "day": (h["ingested_at"] or "")[:10],
     "last_seen": last_seen.get(h["id"]) or "",
     "key": holding_natural_key(h["institution"], h["subtype"] or h["type"], h["dueDate"], h["name"])}
    for h in located.iter_rows(named=True)
]
# The natural key of an id cleansed still has is the one of today; the stored one stands for an
# id cleansed lost.
key_now = {h["id"]: h["key"] for h in holdings}
for row in stored.iter_rows(named=True):
    previous[row["pluggy_holding_id"]] = row["holding_uuid"]
    key = key_now.get(row["pluggy_holding_id"], row["natural_key"])
    if key:
        known.setdefault(key, set()).add(row["holding_uuid"])
holding_uuids = assign_holding_uuids(holdings, previous=previous, known=known)
# Only grows: one row per Pluggy id ever identified, never dropped with the curated layer. An id
# cleansed does not have keeps its row (on the first run, the ones that come from the dim too).
upsert_delta_table(
    args.source, "holding_identities",
    pl.DataFrame(
        [{"pluggy_holding_id": h["id"], "holding_uuid": holding_uuids[h["id"]], "natural_key": h["key"],
          "last_seen": h["day"]} for h in holdings]
        + [row for row in stored.iter_rows(named=True) if row["pluggy_holding_id"] not in key_now],
        schema=HOLDING_IDENTITIES_SCHEMA,
    ),
    keys=["pluggy_holding_id"],
)
# The alias the owner gave the holding in the app (the edits database, read-only; df-jppv.3).
# Until the pipeline works per person: the aliases of the one person who has edits, as classify
# reads them. With edits of two people nobody's alias is used and the task goes on: classify is
# the task that refuses and stops the run, at the end of the daily chain, and stopping here would
# skip the day's transactions and positions before it.
try:
    with closing(abrir_leitura(_connection_root("edicao"))) as conn, leitura_consistente(conn) as pessoa:
        apelidos = ler_apelidos(conn, pessoa)
except VariasPessoas as recusa:
    print(f"dim_investment: no alias of the edits database is used ({recusa})")
    apelidos = {}
# The alias follows the identity, not the Pluggy id: the new id of a reconnected holding shows it too.
identified = located.with_columns(
    pl.col("id").replace_strict(holding_uuids, return_dtype=pl.Utf8, default=None).alias("holding_uuid")
).with_columns(pl.col("holding_uuid").replace_strict(apelidos, return_dtype=pl.Utf8, default=None).alias("alias"))

# dim_investment (spec §5, grain holding_uuid). When two Pluggy ids carry one holding_uuid (the old
# and the new id of a reconnected holding: cleansed keeps both), the row of the latest fetch stays,
# so pluggy_holding_id is the current link and the report's joins on holding_uuid never double.
# The table is rebuilt each run; the identities come from cleansed.holding_identities above.
# name = COALESCE(the owner's alias, raw Pluggy name): several CDBs of one bank share one raw
# name, so the alias is what tells them apart. subtype is carried through (A19): within
# type=FIXED_INCOME it tells a CDB from a TREASURY. Descriptive only: measures and currency stay
# in the fact (A18).
dim = (
    identified.sort("ingested_at", "id")
    .unique(subset=["holding_uuid"], keep="last", maintain_order=True)
    .select(
        "holding_uuid",
        pl.col("id").alias("pluggy_holding_id"),
        pl.coalesce([pl.col("alias"), pl.col("name")]).alias("name"),
        "type",
        "subtype",
        "issuer",
        "institution",
        # Pluggy's dueDate is midnight in Brasília written in UTC (T03:00Z): the day is its first 10 characters.
        pl.col("dueDate").str.slice(0, 10).str.to_date("%Y-%m-%d", strict=False).alias("due_date"),
        OWNER,
    )
)
# Keys and the unknown institution: a holding of an item with no bank/credit account is a suspicious
# finding, so it reaches the pending notices of the ninho finance screen (df-jppv.7). Pluggy ids are
# quoted, never holding_uuid: a derived one carries the holding's name.
validate(dim, "curated.dim_investment", DIM_INVESTMENT_RULES, "pluggy_holding_id")
write_delta_overwrite(args.target, "dim_investment", dim)

print(f"dim_investment: {len(dim)} rows -> curated")
