---
topic: "Achados das validações"
read_when: "Working on the C4 box casaHoje.pipelineHoje.achadosHoje or the code it covers"
code:
  - workspaces/GetFinance/connections/connections.yaml
status: pronto
---

# Achados das validações

A folder of JSON files, `data/validation/` of the GetFinance workspace: the `validation` connection
(`workspaces/GetFinance/connections/connections.yaml:14-18`). It holds no code; the writer and the
reader are in `workspaces/GetFinance/scripts/functions/functions.py` ([functions](casa.pipeline.functions.md)).
`data/` is gitignored: the folder exists only where a job ran.

## What it holds

- One file per check, named after the check's `table` argument with any other character turned into
  `_` (`functions.py:514-515`), e.g. `raw.transactions.json`.
- Its content: `{"table": ..., "findings": [...]}`, each finding with `rule`, `severity`, `count`
  and up to a sample of offending keys (`functions.py:533-538`). Only the **suspicious** findings
  are stored; an impossible one raises instead (`:542-543`).
- Keys are ids and dates only, never an amount, a name or `account_uuid` (`functions.py:520-522`).

## Rules and invariants

- Each `validate()` call rewrites its own file, with an empty list when clean, so a fixed problem
  clears on the next run (`functions.py:524-525`, `:536-538`; test
  `tests/test_validation.py::test_a_clean_run_clears_the_previous_findings`).
- Nothing else writes here, and nothing deletes a file.

## How to run and test

No task of its own: every `validate()` writes it, the `data_warnings` task reads it. Tests:
`tests/test_validation.py`.

## Known traps

- A check that did not run this time (its task failed or was skipped) keeps its file from the last
  run that reached it, and `read_findings` reads every file in the folder (`functions.py:547-553`):
  an old finding can be reported again. Tracked in df-k98z.
- Not backed up and not needed: it is rebuilt by the next run (`connections.yaml:15`).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| raw2cleansed, cleansed2curated, report → achados: `validate()` writes | `workspaces/GetFinance/docs/architecture.md:342`, "Data checks"; `docs/testing.md, "How the test system works"` (decided in ADR 0004) |
| validation → achados: `read_findings` | `workspaces/GetFinance/docs/architecture.md:342`, "Data checks" (decided in ADR 0004) |
