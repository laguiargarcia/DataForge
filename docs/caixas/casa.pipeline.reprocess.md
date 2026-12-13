---
topic: "reprocess"
read_when: "Working on the C4 box casaHoje.pipelineHoje.reprocessHoje or the code it covers"
code:
  - ninho/financas/pipeline/scripts/reprocess.py
status: pronto
---

# reprocess

A manual script, outside every job: `ninho/financas/pipeline/scripts/reprocess.py` (df-fmc). It drops
a cleansed Delta table and runs its raw2cleansed transform again over all raw partitions, so a new
column or rule applies to the whole history.

## What it does, and what not

- Its arguments: the docstring and `--help` of `reprocess.py`; `--dry-run` prints the drops and
  transforms only.
- For each entity it sets the table directory aside, runs the transform as a subprocess with the
  job's argv (`scripts/functions/functions.py::run_transform_subprocess`), then deletes the old one.
- It never rebuilds curated, which is rebuilt every run anyway; the one curated table that
  accumulates is in [cleansed2curated](casa.pipeline.cleansed2curated.md) (df-0xtw).

## Rules and invariants

- It refuses a `parquet_dir` target, the raw: the system of record is never rebuilt (the "Law" comment of `reprocess.py`).
- `all` runs the entities in `ROUTING` order, bills before transactions, whose copy rule reads
  `cleansed.bills` (`reprocess.py::ROUTING`, df-mk25).
- A transform that fails does not cost the table: what it wrote is removed, the old table goes
  back in place, the remaining entities still run, and the script exits non-zero naming the
  entities that failed (the `except` branch of its loop, df-zwwcn). A later entity then read the
  old table of the failed one (transactions reads `cleansed.bills`): run both again after the fix.
- Manual only, never scheduled: no trigger runs it (its docstring).

## How to run and test

```bash
cd ninho/financas/pipeline
python3 scripts/reprocess.py --source raw --target cleansed --entity all --dry-run
```

Test: `tests/test_reprocess.py` (temporary workspace, fake data). In prod it rewrites cleansed: it
is a write to the Windows path, so ask first (`docs/commands.md`, "Running a prod job by hand").

## Known traps

- Before df-5exw.1 a second fetch in the same UTC day merged into that day's raw partition by `id`
  (df-fs58): in those days an id both fetches brought keeps only the later row, and partitions
  overwritten before df-fs58 are not recovered by reprocess. Since df-5exw.1 each fetch is appended.
- A transform may decline to write (no raw partition: raw2cleansed exits 0 without a table). The
  old table then goes back in place and the script says so; it is not a failure, so the exit code
  stays 0 (the `elif set_aside.exists()` branch of its loop, df-8psof). Nothing was rebuilt: read
  the output, not the exit code, to know whether an entity was reprocessed.
- While a transform runs, the old table waits beside it as `<table>.reprocess-old`
  (`reprocess.py::SET_ASIDE_SUFFIX`). One still there after a killed run is taken as the table to
  give back: the next run keeps it and discards what sits in the table's place.
- Its spec lives in gitignored history (`docs/superpowers/specs/`), main checkout only.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| owner → reprocess: run by hand | none |
| reprocess → functions: `exec` | [scripts-conventions.md](../scripts-conventions.md) |
| reprocess → raw2cleansed: runs a transform as a process | [raw2cleansed](casa.pipeline.raw2cleansed.md) |
| reprocess → lake: counts, sets aside and deletes the cleansed table | none written |
