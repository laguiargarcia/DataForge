---
topic: "reprocess"
read_when: "Working on the C4 box casaHoje.pipelineHoje.reprocessHoje or the code it covers"
code:
  - workspaces/GetFinance/scripts/reprocess.py
status: pronto
---

# reprocess

A manual script, outside every job: `workspaces/GetFinance/scripts/reprocess.py` (df-fmc). It drops
a cleansed Delta table and runs its raw2cleansed transform again over all raw partitions, so a new
column or rule applies to the whole history.

## What it does, and what not

- `--source raw --target cleansed --entity accounts|bills|transactions|investments|all`, with
  `--dry-run` to print the drops and transforms only (`reprocess.py:11-12`, `:33-40`).
- For each entity: counts and deletes the table directory, then runs the transform as a subprocess
  with the job's argv (`:60-76`; `run_transform_subprocess`, `scripts/functions/functions.py:986-993`).
- It never rebuilds curated, which is rebuilt every run anyway (`reprocess.py:24`). The exception,
  `fact_investment_position`, accumulates and no code rebuilds it; the raw daily `investments`
  partitions hold it (df-0xtw; [cleansed2curated](casa.pipeline.cleansed2curated.md)).

## Rules and invariants

- It refuses a `parquet_dir` target, the raw: the system of record is never rebuilt (`reprocess.py:42-47`).
- `all` runs the entities in `ROUTING` order, bills before transactions, whose copy rule reads
  `cleansed.bills` (`reprocess.py:23-31`, df-mk25).
- Manual only, never scheduled: no trigger runs it (`reprocess.py:9`).

## How to run and test

```bash
cd workspaces/GetFinance
python3 scripts/reprocess.py --source raw --target cleansed --entity all --dry-run
```

Test: `tests/test_reprocess.py` (temporary workspace, fake data). In prod it rewrites cleansed: it
is a write to the Windows path, so ask first (CLAUDE.md, "Still asking").

## Known traps

- The docstring says raw partitions "are never rewritten" (`reprocess.py:7-9`); they are, on a
  second fetch the same UTC day (df-fs58). History lost there is not recovered by reprocess.
- A transform may decline to write (no raw partition); the script reports it instead of failing
  (`:80-83`). For transactions this means the table stays dropped.
- A transform that fails after the drop leaves the table dropped. The table directory is removed
  first (`:68-69`), then the transform runs with `check=True`
  (`workspaces/GetFinance/scripts/functions/functions.py:990-993`). A failure raises
  `CalledProcessError`, the script stops, and with `--entity all` the later entities do not run.
  A rerun or the next daily run rewrites the table (bug df-zwwcn).
- Its spec lives in gitignored history (`docs/superpowers/specs/`), main checkout only.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| owner → reprocess: run by hand | none |
| reprocess → functions: `exec` (`reprocess.py:21`) | [scripts-conventions.md](../scripts-conventions.md) |
| reprocess → raw2cleansed: runs a transform as a process | [raw2cleansed](casa.pipeline.raw2cleansed.md) |
| reprocess → lake: counts and deletes the cleansed table | none written |
