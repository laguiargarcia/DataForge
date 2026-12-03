import argparse
import os
import sys
import yaml
import polars as pl
from contextlib import closing
from pathlib import Path

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))
sys.path.insert(0, str(Path(__file__).parent.parent / "report"))
from edicao import VariasPessoas, abrir_leitura, ler_apelidos, leitura_consistente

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
asked_config = args.investments_config or os.environ.get("INVESTMENTS_CONFIG")
investments_config_path = _workspace_root() / Path(
    asked_config or str(Path(__file__).parent.parent.parent / "config" / "investments.yaml")
)
# The file nobody asked for by name may be missing (a workspace with no holding named by hand, and
# `reclassificar` on the synthetic data): then it names nothing. Every identity is already in
# cleansed.holding_identities and the aliases come from the edits database (df-jppv.3).
if asked_config or investments_config_path.is_file():
    inv_cfg = yaml.safe_load(investments_config_path.read_text(encoding="utf-8")) or {}
else:
    print(f"dim_investment: no {investments_config_path.name} in config/, no holding is named by hand")
    inv_cfg = {}
holdings_map = inv_cfg.get("holdings") or {}          # pluggy_holding_id -> {holding_uuid, alias}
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
# institution UNKNOWN_INSTITUTION (as an account of an unlisted bank enters as unknown-<code>), so one
# such holding neither leaves the position nor stops the daily job. The dim's check warns the owner
# while it stays so (DIM_INVESTMENT_RULES, below).
located = located.with_columns(
    pl.when(no_institution).then(pl.lit(UNKNOWN_INSTITUTION)).otherwise("institution").alias("institution")
)

# The identities every earlier run gave (cleansed.holding_identities, written below; df-jppv.1):
# an id keeps the one it got, and the new id of a reconnected holding takes the one its natural key
# had, with or without an entry in investments.yaml. A lake from before that table starts it from
# the dim_investment of the last run.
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
holding_uuids = assign_holding_uuids(
    holdings,
    named=dict(zip(holding_map["pluggy_holding_id"].to_list(), holding_map["holding_uuid"].to_list(), strict=True)),
    previous=previous,
    known=known,
)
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
# The alias the owner gave the holding in the app (the edits database, read-only; df-jppv.3) comes
# before the one investments.yaml gives it. Until the pipeline works per person: the aliases of
# the one person who has edits, as classify reads them. With edits of two people nobody's alias is
# used and the task goes on: classify is the task that refuses and stops the run, at the end of
# the daily chain, and stopping here would skip the day's transactions and positions before it.
try:
    with closing(abrir_leitura(_connection_root("edicao"))) as conn, leitura_consistente(conn) as pessoa:
        apelidos = ler_apelidos(conn, pessoa)
except VariasPessoas as recusa:
    print(f"dim_investment: no alias of the edits database is used ({recusa})")
    apelidos = {}
# The alias follows the identity, not the Pluggy id: the new id of a reconnected holding shows it too.
identified = (
    located.drop("alias")
    .with_columns(
        pl.col("id").replace_strict(holding_uuids, return_dtype=pl.Utf8, default=None).alias("holding_uuid")
    )
    .join(holding_map.select("holding_uuid", "alias").unique(subset=["holding_uuid"], keep="first"),
          on="holding_uuid", how="left")
    .with_columns(
        pl.coalesce(pl.col("holding_uuid").replace_strict(apelidos, return_dtype=pl.Utf8, default=None), "alias")
        .alias("alias")
    )
)

# dim_investment (spec §5, grain holding_uuid). When two Pluggy ids carry one holding_uuid (the old
# and the new id of a reconnected holding: cleansed keeps both), the row of the latest fetch stays,
# so pluggy_holding_id is the current link and the report's joins on holding_uuid never double.
# The table is rebuilt each run; the identities come from cleansed.holding_identities above.
# name = COALESCE(the owner's alias, the yaml's alias, raw Pluggy name): several CDBs of one bank share one raw name, so the alias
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
# Keys and the unknown institution: a holding of an item with no bank/credit account is a suspicious
# finding, so it reaches the pending notices of the ninho finance screen (df-jppv.7). Pluggy ids are
# quoted, never holding_uuid: a derived one carries the holding's name.
validate(dim, "curated.dim_investment", DIM_INVESTMENT_RULES, "pluggy_holding_id")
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
