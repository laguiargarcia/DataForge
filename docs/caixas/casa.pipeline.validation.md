---
topic: "validation"
read_when: "Working on the C4 box casaHoje.pipelineHoje.validationHoje or the code it covers"
code:
  - workspaces/GetFinance/scripts/validation
status: pronto
---

# validation

The `data_warnings` task of `finance_daily` and `finance_demo`:
`workspaces/GetFinance/scripts/validation/data_warnings.py` (decided in ADR 0004, df-ahua.3). The checks
themselves are not here: they are the `validate()` calls inside each writing script
(`scripts/functions/functions.py:518-544`), which leave their suspicious findings in
[achados](casa.pipeline.achados.md).

## What it does, and what not

- Reads every findings file (`read_findings`, `functions.py:547-553`), prints one line per finding
  and exits 1 when there is any (`data_warnings.py:10-17`). With none it prints so and exits 0.
- It never stops or undoes the data: the writes already happened (`data_warnings.py:5`).
- It does not send anything: `alert_warnings`, the message task that would quote its last lines, is
  inactive until the owner picks a channel (`jobs/finance_daily/job.yaml:274-289`, df-ahua.3.2).

## Rules and invariants

- One attempt: a retry reads the same findings (`jobs/finance_daily/job.yaml:253-256`, df-ahua.3.4).
- It runs whatever the check tasks before it ended with (`when: completed` / `skipped` edges,
  `jobs/finance_daily/job.yaml:262-269`), so a failed balance check does not hide the other warnings.
- Findings quote ids and dates only, never an amount, name or `account_uuid`
  (`functions.py:520-522`).

## How to run and test

- In the jobs only. Tests: `tests/test_validation.py` (the rules and `validate`),
  `tests/test_job_wiring.py` (the edges).

## Known traps

- **A suspicious finding leaves the run `failed`** (exit 1) with the data written, while
  `alert_warnings` is inactive (`jobs/finance_daily/job.yaml:315-323`). Whether to keep this wiring
  is open: df-vlfl. `tests/test_job_wiring.py::test_finance_daily_warning_does_not_fail_the_run`
  is an expected failure for that reason (`workspaces/GetFinance/README.md:246-247`).
- When `report` did not succeed, this task is skipped; `job_failed` catches that case
  (`jobs/finance_daily/job.yaml:261`, `:335`).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| DataForge tasks → validation: launches `data_warnings` | [engine-interface.md](../architecture-v2/engine-interface.md); run status in [engine](../subsystems/engine.md) |
| validation → functions: `exec` (`data_warnings.py:8`) | [scripts-conventions.md](../scripts-conventions.md) |
| validation → achados: reads them | [achados](casa.pipeline.achados.md) |
