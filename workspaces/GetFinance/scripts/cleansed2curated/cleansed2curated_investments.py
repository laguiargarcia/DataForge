import argparse
import os
import yaml
import polars as pl
from pathlib import Path

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))

parser = argparse.ArgumentParser()
parser.add_argument("--source", required=True)   # cleansed
parser.add_argument("--target", required=True)   # curated
parser.add_argument("--investments-config", default=None)
args = parser.parse_args()

# investments.yaml names holdings by hand (pluggy_holding_id -> holding_uuid, alias). A holding it
# does not name still flows, under an identity derived below (df-bl6n); retiring the file for the
# holdings it names is df-rir. The itemId -> institution map is derived from the account layers
# (df-6j6), not from a config.
# A relative path starts at the workspace root, not at the caller's directory: the demo job passes
# config/investments.synthetic.yaml, and `dataforge run` may be started from anywhere.
investments_config_path = _workspace_root() / Path(
    args.investments_config
    or os.environ.get("INVESTMENTS_CONFIG")
    or str(Path(__file__).parent.parent.parent / "config" / "investments.yaml")
)

inv_cfg = yaml.safe_load(investments_config_path.read_text(encoding="utf-8")) or {}
holdings_map = inv_cfg.get("holdings") or {}          # pluggy_holding_id -> {holding_uuid, alias}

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
_acc = read_delta_table(args.source, "account_ids").select(pl.col("current_id").alias("id"), "itemId")
_dim_acc = read_delta_table(args.target, "dim_account").select("pluggy_account_id", "institution")
institution_map = (
    _acc.join(_dim_acc, left_on="id", right_on="pluggy_account_id", how="inner")
    .select("itemId", "institution")
    .unique(subset=["itemId"], keep="first")
)
holding_map = pl.DataFrame(
    {
        "pluggy_holding_id": list(holdings_map.keys()),
        "holding_uuid": [m["holding_uuid"] for m in holdings_map.values()],
        "alias": [m.get("alias") for m in holdings_map.values()],
    },
    schema={"pluggy_holding_id": pl.Utf8, "holding_uuid": pl.Utf8, "alias": pl.Utf8},
)

investments = read_delta_table(args.source, "investments")

# Every cleansed holding gets an identity (df-bl6n): the one investments.yaml gives it or, without
# an entry there, a derived one (functions.py::assign_holding_uuids). Left out of the map, a holding
# used to leave the position without a word (two real holdings did, for months). Drop cleansed's own
# `institution` before the join: the dim's institution is the one derived from the item's accounts
# (for FIXED_INCOME Pluggy leaves it NULL anyway), and dropping it avoids a join-suffix clash.
located = (
    investments.drop("institution")
    .join(holding_map, left_on="id", right_on="pluggy_holding_id", how="left")
    .join(institution_map, on="itemId", how="left")
    .with_columns(pl.col("holding_uuid").is_null().alias("derived"))
)

# Fail loud if a holding NAMED in investments.yaml has an itemId that resolves to a NULL/blank
# institution: a half-resolved identity would silently mis-scope downstream (A1). Placed before the
# write so dim_investment is never left half-built.
no_institution = pl.col("institution").is_null() | (pl.col("institution").str.strip_chars() == "")
missing_df = located.filter(~pl.col("derived") & no_institution)
if len(missing_df) > 0:
    missing = list(zip(missing_df["id"].to_list(), missing_df["holding_uuid"].to_list(), strict=True))
    raise SystemExit(
        f"dim_investment: {len(missing)} mapped holding(s) have an itemId that resolves to no "
        f"institution via the account layers — {missing}. Ensure the holding's Pluggy item has a "
        f"bank/credit account in dim_account (so its institution is derivable) and re-run."
    )
# Fail loud too when investments.yaml gives one holding_uuid to two holdings of one fetch: the dim
# keeps one row of each holding_uuid, so one of the two would leave the position without a word.
shared_df = (
    located.filter(~pl.col("derived"))
    .group_by("holding_uuid", pl.col("ingested_at").str.slice(0, 10).alias("day"))
    .agg(pl.col("id").sort())
    .filter(pl.col("id").list.len() > 1)
    .sort("holding_uuid")
)
if len(shared_df) > 0:
    shared = list(zip(shared_df["holding_uuid"].to_list(), shared_df["id"].to_list(), strict=True))
    raise SystemExit(
        f"dim_investment: investments.yaml gives one holding_uuid to more than one holding of the "
        f"same fetch — {shared}. Give each holding its own holding_uuid and re-run."
    )
# A holding nobody named, of an item with no bank/credit account, still enters: under the
# institution "unknown" (as an account of an unlisted bank enters as unknown-<code>), so one such
# holding neither leaves the position nor stops the daily job.
located = located.with_columns(
    pl.when(no_institution).then(pl.lit("unknown")).otherwise("institution").alias("institution")
)

# The identities of the last run: a holding nobody named keeps the one it got.
previous = {}
if delta_table_exists(args.target, "dim_investment"):
    last_dim = read_delta_table(args.target, "dim_investment")
    previous = dict(zip(last_dim["pluggy_holding_id"].to_list(), last_dim["holding_uuid"].to_list(), strict=True))
holding_uuids = assign_holding_uuids(
    [
        {"id": h["id"], "day": (h["ingested_at"] or "")[:10],
         "key": holding_natural_key(h["institution"], h["subtype"] or h["type"], h["dueDate"], h["name"])}
        for h in located.iter_rows(named=True)
    ],
    named=dict(zip(holding_map["pluggy_holding_id"].to_list(), holding_map["holding_uuid"].to_list(), strict=True)),
    previous=previous,
)
# The alias follows the identity, not the Pluggy id: the new id of a reconnected holding shows it too.
identified = (
    located.drop("alias")
    .with_columns(
        pl.col("id").replace_strict(holding_uuids, return_dtype=pl.Utf8, default=None).alias("holding_uuid")
    )
    .join(holding_map.select("holding_uuid", "alias").unique(subset=["holding_uuid"], keep="first"),
          on="holding_uuid", how="left")
)

# dim_investment (spec §5, grain holding_uuid). When two Pluggy ids carry one holding_uuid (the old
# and the new id of a reconnected holding: cleansed keeps both), the row of the latest fetch stays,
# so pluggy_holding_id is the current link and the report's joins on holding_uuid never double.
# The table is rebuilt each run, but it is not stateless: the identity of a holding nobody named
# is read back from it above.
# name = COALESCE(alias, raw Pluggy name): several CDBs of one bank share one raw name, so the alias
# is what tells them apart. subtype is carried through (A19): within type=FIXED_INCOME it tells a
# CDB from a TREASURY. Descriptive only: measures and currency stay in the fact (A18).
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
    )
)
write_delta_overwrite(args.target, "dim_investment", dim)

# The holdings of dim_investment that investments.yaml does not name, with the identity each one
# got: they are in the position like any other, under Pluggy's raw name. To give one an alias,
# add it to investments.yaml with this same holding_uuid: under another one, the month of the
# change has the holding's snapshots under both and the position counts it twice.
# Written back to the cleansed layer.
unmapped = (
    identified.filter(pl.col("derived") & pl.col("id").is_in(dim["pluggy_holding_id"].to_list()))
    .select(
        pl.col("id").alias("pluggy_holding_id"),
        "holding_uuid",
        "itemId",
        "type",
        "name",
        "ingested_at",
    )
)
write_delta_overwrite(args.source, "investments_unmapped", unmapped)

print(f"dim_investment: {len(dim)} rows -> curated ({len(unmapped)} holding(s) not in "
      f"investments.yaml, entered with a derived identity)")
