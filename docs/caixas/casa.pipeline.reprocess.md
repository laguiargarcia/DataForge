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

## What it does and does not do

- `--source raw --target cleansed --entity accounts|bills|transactions|investments|all`, with
  `--dry-run` to print the drops and transforms only (`reprocess.py:11-12`, `:128-135`).
- For each entity: counts and deletes the table directory, then runs the transform as a subprocess
  with the job's argv (`:155-171`; `run_transform_subprocess`, `scripts/functions/functions.py:986-993`).
- `all` runs bills before transactions, whose copy rule reads `cleansed.bills` (`:118-126`, df-mk25).
- It never rebuilds curated (rebuilt every run anyway, `:118-119`) and refuses a `parquet_dir`
  target, the raw (`:137-142`).
- No trigger runs it (`:9`).

## Run and test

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
  (`:175-178`). For transactions this means the table stays dropped.
- Its spec lives in gitignored history (`docs/superpowers/specs/`), main checkout only.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| owner → reprocess: run by hand | none |
| reprocess → functions: `exec` (`:116`) | [scripts-conventions.md](../scripts-conventions.md) |
| reprocess → raw2cleansed: runs a transform as a process | [raw2cleansed](casa.pipeline.raw2cleansed.md) |
| reprocess → lake: counts and deletes the cleansed table | none written |
