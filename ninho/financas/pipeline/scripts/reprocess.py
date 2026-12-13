"""Reprocess job (df-fmc) — re-derive a downstream layer from its durable upstream.

Drops the target Delta table and re-runs the existing upstream->target transform over ALL
durable upstream history, so a newly-added column or edited derivation rule applies across the
full history, not just rows ingested after the change.

The dropped table is only set aside until its transform ends. A transform that ends without
writing a table (no raw partition) gets the old table back and is not a failure (df-8psof). A
transform that fails gets the old table back too, the remaining entities still run, and the script
exits non-zero naming the entities that failed (df-zwwcn).

Lossless as far as raw is: raw is the parquet system-of-record, this job never writes it, and the
raw2cleansed* transforms glob every partition (incl. aged-out ids Pluggy no longer returns). One
partition per UTC day accumulates; a second fetch in the same UTC day is appended to it
(write_parquet_partition, df-5exw.1). Days before df-5exw.1 with two fetches hold their union merged
by id (df-fs58), so there an id keeps only its latest row of that day.
Manual/explicit only — NEVER scheduled.

  reprocess.py --source raw --target cleansed --entity transactions|accounts|investments|bills|all
  reprocess.py --source raw --target cleansed --entity all --dry-run

Spec: docs/superpowers/specs/2026-06-04-reprocess-job-design.md
"""

import argparse
import shutil
from pathlib import Path

exec((Path(__file__).parent / "functions" / "functions.py").read_text(encoding="utf-8"))

# entity -> (transform script relative to scripts/, target Delta table). raw -> cleansed only;
# curated is already DROP+CREATE every run, so it needs no reprocess. `all` runs them in this order:
# bills before transactions, whose copy rule reads cleansed.bills (df-mk25).
ROUTING = {
    "accounts": ("raw2cleansed/raw2cleansed_accounts.py", "accounts"),
    "bills": ("raw2cleansed/raw2cleansed_bills.py", "bills"),
    "transactions": ("raw2cleansed/raw2cleansed.py", "transactions"),
    "investments": ("raw2cleansed/raw2cleansed_investments.py", "investments"),
}

# The old table's directory name while its transform runs: <table> + this, beside the table.
SET_ASIDE_SUFFIX = ".reprocess-old"

parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
parser.add_argument("--source", required=True, help="upstream connection to re-derive from (e.g. raw)")
parser.add_argument("--target", required=True, help="downstream connection to rebuild (e.g. cleansed)")
parser.add_argument("--entity", required=True,
                    help="transactions | accounts | investments | bills | all")
parser.add_argument("--dry-run", action="store_true",
                    help="print the drops + transforms without executing them")
args = parser.parse_args()

# Law: never rebuild the immutable system of record. raw is a parquet_dir connection.
if _connection_config(args.target)["type"] == "parquet_dir":
    raise SystemExit(
        f"reprocess: refusing to rebuild parquet_dir target {args.target!r} — it is the "
        f"immutable system of record, not a derivable layer."
    )

if args.entity == "all":
    entities = list(ROUTING)
elif args.entity in ROUTING:
    entities = [args.entity]
else:
    raise SystemExit(
        f"reprocess: unknown entity {args.entity!r} (expected one of "
        f"{', '.join(ROUTING)} or 'all')."
    )

scripts_root = Path(__file__).parent
failed = []
for entity in entities:
    transform_rel, table = ROUTING[entity]
    transform_path = scripts_root / transform_rel
    target_dir = delta_table_path(args.target, table)
    # Where the old table waits while its transform runs. One left by an interrupted run is the
    # last good table: it is kept, and what that run wrote in its place is discarded.
    set_aside = target_dir.with_name(f"{table}{SET_ASIDE_SUFFIX}")

    if set_aside.exists() and not args.dry_run:
        print(f"{entity}: found {set_aside} from an interrupted run; it is the table to restore")
        shutil.rmtree(target_dir, ignore_errors=True)
    elif delta_table_exists(args.target, table):
        n_before = read_delta_table(args.target, table).height
        print(f"{entity}: dropping {args.target}.{table} ({n_before} rows) at {target_dir}")
        if not args.dry_run:
            target_dir.rename(set_aside)
    else:
        print(f"{entity}: {args.target}.{table} absent — nothing to drop")

    print(f"{entity}: re-deriving via {transform_rel} ({args.source} -> {args.target})")
    if args.dry_run:
        continue
    try:
        run_transform_subprocess(transform_path, args.source, args.target)
    except subprocess.CalledProcessError as error:
        failed.append(entity)
        shutil.rmtree(target_dir, ignore_errors=True)
        if set_aside.exists():
            set_aside.rename(target_dir)
            print(f"{entity}: FAILED ({error}); the previous {args.target}.{table} is back in place")
        else:
            print(f"{entity}: FAILED ({error}); there was no previous {args.target}.{table}")
        continue
    if delta_table_exists(args.target, table):
        shutil.rmtree(set_aside, ignore_errors=True)
        n_after = read_delta_table(args.target, table).height
        print(f"{entity}: {n_after} rows written to {args.target}.{table}")
    elif set_aside.exists():
        # A transform can legitimately decline to write (raw2cleansed exits 0 when no raw
        # partition exists). The old table may then be the only copy left: give it back (df-8psof).
        shutil.rmtree(target_dir, ignore_errors=True)
        set_aside.rename(target_dir)
        print(f"{entity}: transform wrote no table; the previous {args.target}.{table} is back in place")
    else:
        print(f"{entity}: {args.target}.{table} not written (transform produced no table)")

if failed:
    raise SystemExit(f"reprocess: the transform failed for {', '.join(failed)}; "
                     f"each kept the table it had before (see FAILED above).")
