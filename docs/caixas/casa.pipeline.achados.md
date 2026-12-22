---
topic: "Achados das validações"
read_when: "Working on the C4 box casaHoje.pipelineHoje.achadosHoje, casaAlvo.pipelineAlvo.achadosAlvo or the code it covers"
code:
  - ninho/financas/pipeline/connections/connections.yaml
status: pronto
---

# Achados das validações

A folder of JSON files, `data/validation/` of the GetFinance workspace: the `validation` connection
(`ninho/financas/pipeline/connections/connections.yaml::connections.validation`). It holds no code; the writer and the
reader are in `ninho/financas/pipeline/scripts/functions/functions.py` ([functions](casa.pipeline.functions.md)).
`data/` is gitignored: the folder exists only where a job ran.

## What it holds

- One file per check, named after the check's `table` argument with any other character turned into
  `_` (`ninho/financas/pipeline/scripts/functions/functions.py::_findings_path`), e.g. `raw.transactions.json`.
- Its content: `{"table": ..., "findings": [...]}`, each finding with `rule`, `severity`, `count`
  and up to a sample of offending keys (`ninho/financas/pipeline/scripts/functions/functions.py::validate`). Only the **suspicious** findings
  are stored; an impossible one raises instead.
- Keys are ids and dates only, never an amount, a name or `account_uuid` (the comment in `validate`).

## Rules and invariants

- Each `validate()` call rewrites its own file, with an empty list when clean, so a fixed problem
  clears on the next run (`validate`; test
  `tests/test_validation.py::test_a_clean_run_clears_the_previous_findings`).
- The run starts by emptying the folder: the `clear_findings` task, after `fetch` and before any
  check (`ninho/financas/pipeline/scripts/functions/functions.py::clear_findings`, df-k98z). So the folder holds only the
  findings of the checks that ran this time, and a check whose task failed or was skipped leaves no
  old file to be reported again (tests `tests/test_validation.py::test_a_check_that_did_not_run_is_not_reported_again`
  and `tests/test_finance_daily_dag.py::test_every_check_runs_after_the_findings_are_cleared`).
- Nothing else writes or deletes here.

## How to run and test

No task of its own: `clear_findings` empties it, every `validate()` writes it, the `data_warnings` and
`alert_warnings` tasks read it. Tests:
`tests/test_validation.py`.

## Known traps

- A script run by hand that calls `validate()` without running `clear_findings` first leaves its files for the next `finance_daily`, which clears them before its own checks.
- Not backed up and not needed: it is rebuilt by the next run (its comment in `ninho/financas/pipeline/connections/connections.yaml`).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| raw2cleansed, cleansed2curated, report → achados: `validate()` writes | `ninho/financas/pipeline/docs/architecture.md`, "Data checks"; `docs/testing.md, "How the test system works"` (decided in ADR 0004) |
| validation → achados: `clear_findings` empties it at the start of a run | `jobs/finance_daily/job.yaml`, task `clear_findings` (df-k98z) |
| validation → achados: `read_findings` | `ninho/financas/pipeline/docs/architecture.md`, "Data checks" (decided in ADR 0004) |
