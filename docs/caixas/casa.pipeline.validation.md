---
topic: "validation"
read_when: "Working on the C4 box casaHoje.pipelineHoje.validationHoje or the code it covers"
code:
  - workspaces/GetFinance/scripts/validation
status: pronto
---

# validation

Two tasks at the end of `finance_daily` and `finance_demo`: `data_warnings`
(`workspaces/GetFinance/scripts/validation/data_warnings.py`, decided in ADR 0004, df-ahua.3) and
`alert_warnings`, the file channel of the warnings
(`workspaces/GetFinance/scripts/validation/alert_warnings.py`, df-hsey). The checks
themselves are not here: they are the `validate()` calls inside each writing script
(`scripts/functions/functions.py::validate`), which leave their suspicious findings in
[achados](casa.pipeline.achados.md).

## What it does, and what not

- Reads every findings file (`scripts/functions/functions.py::read_findings`), prints one line per finding
  and exits 1 when there is any (`data_warnings.py::findings`). With none it prints so and exits 0.
- It never stops or undoes the data: the writes already happened (header of `data_warnings.py`).
- `alert_warnings` runs after it, whatever it ended with, and rewrites the pending data notices
  with the findings of this run (`alert_warnings.py`; `scripts/functions/functions.py::data_notices`,
  `::write_pending_notices`). With findings, that is what delivers them: it takes the failure of
  `data_warnings` over and the run ends `success`. With none, no data notice stays pending.
- Nothing is sent outside the machine. A channel that does (e-mail) would be a `type: message` task
  beside `alert_warnings`, on `when: failed` ([tasks-message.md](../subsystems/tasks-message.md)).

## The pending notices file

`data/avisos/pendentes.jsonl` of the workspace: the `avisos` connection
(`workspaces/GetFinance/connections/connections.yaml::connections.avisos`) plus
`functions.py::PENDING_NOTICES_FILE`. `data/` is gitignored and no deploy touches it: the file
exists only where a job ran. UTF-8, one JSON object per line, no line when nothing is pending:

```json
{"kind": "data", "key": "raw.transactions: null status", "check": "raw.transactions", "rule": "null status", "count": 3, "date": "2026-01-15"}
```

- `kind`: `data` for a suspicious finding. Another kind (a failed run, df-ahua.3.2) keeps its own
  lines: `write_pending_notices(kind, notices)` replaces only the lines of its kind.
- `key`: the check and the rule, the same on every run that finds the same thing; `count`: the
  offending rows (or missing columns); `date`: the run day, UTC (`functions.py::run_day`).
- Never a value of the data, and not the sample ids the findings files hold: a screen shows it.
- The pipeline is the only writer and the one that clears it. The reader is the ninho finance
  screen (df-8x0m.23.68) and the session hook of df-mdug. The file is replaced in one move
  (`os.replace`), so a reader never sees half of it. A second writer must not run in the same
  level of the job as `alert_warnings`: the read and the write are not locked.

## Rules and invariants

- `data_warnings` has one attempt: a retry reads the same findings (its comment in
  `jobs/finance_daily/job.yaml`, df-ahua.3.4). `alert_warnings` has three, 10 s apart: it writes the
  same lines every time, and on Windows the move onto the file fails while a reader holds it open
  (its comment there; `tests/test_job_wiring.py::test_alert_warnings_is_tried_again`).
- A line of the file that is not a notice (blank, cut short, without `kind`) is dropped by the next
  write instead of failing it (`functions.py::_read_pending_notices`).
- A notice that could not be written is not delivered: `alert_warnings` fails and so does the run
  (`tests/test_job_wiring.py::test_finance_daily_fails_when_the_notice_cannot_be_written`).
- It runs whatever the check tasks before it ended with (`when: completed` / `skipped` edges of
  `data_warnings` in `jobs/finance_daily/job.yaml`), so a failed balance check does not hide the other warnings.
- Findings quote ids and dates only ([achados](casa.pipeline.achados.md)).

## How to run and test

- In the jobs only. Tests: `tests/test_validation.py` (the rules, `validate` and the notices
  file), `tests/test_job_wiring.py` (the edges), `tests/test_finance_demo.py` (the whole demo job
  leaves the file).

## Known traps

- **A run with a suspicious finding ends `success`** with `data_warnings` shown as failed in its
  history: the notice is in the file, not in the run status (decided in df-vlfl;
  `tests/test_job_wiring.py::test_finance_daily_warning_does_not_fail_the_run`).
- When `report` did not succeed, both tasks are skipped and `job_failed` catches that case
  (the edges of `data_warnings` and `job_failed` in `jobs/finance_daily/job.yaml`). The data
  notices then stay as the last run that reached them left them.
- A check that did not run this time keeps its old findings file (df-k98z), so its old finding is
  written again as a notice with today's date.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| DataForge tasks → validation: launches `data_warnings` | [engine-interface.md](../architecture-v2/engine-interface.md); run status in [engine](../subsystems/engine.md) |
| validation → functions: `exec` | [scripts-conventions.md](../scripts-conventions.md) |
| validation → achados: reads them | [achados](casa.pipeline.achados.md) |
| validation → the pending notices file: writes it | "The pending notices file" above; [operations.md](../architecture-v2/operations.md), "Notice of a failure" |
