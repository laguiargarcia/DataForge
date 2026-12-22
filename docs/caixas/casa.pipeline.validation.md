---
topic: "validation"
read_when: "Working on the C4 box casaHoje.pipelineHoje.validationHoje, casaAlvo.pipelineAlvo.validationAlvo or the code it covers"
code:
  - ninho/financas/pipeline/scripts/validation
status: pronto
---

# validation

`clear_findings` at the start of `finance_daily`, `finance_demo` and `refazer`, which empties
[achados](casa.pipeline.achados.md) before any check writes there
(`ninho/financas/pipeline/scripts/validation/clear_findings.py`, df-k98z), and three tasks at their end: `data_warnings`
(`ninho/financas/pipeline/scripts/validation/data_warnings.py`, decided in ADR 0004, df-ahua.3),
`alert_warnings`, the file channel of the warnings
(`ninho/financas/pipeline/scripts/validation/alert_warnings.py`, df-hsey), and `alert_failure`, the
file channel of the failed run (`ninho/financas/pipeline/scripts/validation/alert_failure.py`,
df-ahua.3.2). The checks
themselves are not here: they are the `validate()` calls inside each writing script
(`scripts/functions/functions.py::validate`), which leave their suspicious findings in
[achados](casa.pipeline.achados.md). The folder also holds `conferir_publicadas.py`, the check of the
published tables' schema at the end of each job that writes one: it is the box
[publicadas](casa.pipeline.publicadas.md)'s, not this one's.

## What it does, and what not

- Reads every findings file, all of this run since `clear_findings` emptied the folder
  (`scripts/functions/functions.py::read_findings`), prints one line per finding
  and exits 1 when there is any (`data_warnings.py::findings`). With none it prints so and exits 0.
- It never stops or undoes the data: the writes already happened (header of `data_warnings.py`).
- `alert_warnings` runs after it, whatever it ended with, and rewrites the pending data notices
  with the findings of this run (`alert_warnings.py`; `scripts/functions/functions.py::data_notices`,
  `::write_pending_notices`). With findings, that is what delivers them: it takes the failure of
  `data_warnings` over and the run ends `success`. With none, no data notice stays pending.
- `alert_failure` runs at the end of every run, after the trip-wire `job_failed` ran or was skipped,
  and rewrites the pending run notice: one line naming the tasks that failed, or none when nothing
  failed, so the next run that ends well clears it (`alert_failure.py`;
  `functions.py::failed_tasks`, `::run_notices`). The engine tells it which tasks failed, in
  `DATAFORGE_FAILED_TASKS` ([engine-interface.md](../architecture-v2/engine-interface.md), "What a
  task gets"); `data_warnings` is left out of the list, since its failure is the data warning
  (`functions.py::WARNING_TASKS`). It does not fail or save the run: `job_failed` does.
- Nothing is sent outside the machine. A channel that does (e-mail) would be a `type: message` task
  beside `alert_warnings`, on `when: failed` ([tasks-message.md](../subsystems/tasks-message.md)).

## The pending notices file

`data/avisos/pendentes.jsonl` of the workspace: the `avisos` connection
(`ninho/financas/pipeline/connections/connections.yaml::connections.avisos`) plus
`functions.py::PENDING_NOTICES_FILE`. `data/` is gitignored and no deploy touches it: the file
exists only where a job ran. UTF-8, one JSON object per line, no line when nothing is pending:

```json
{"kind": "data", "key": "raw.transactions: null status", "check": "raw.transactions", "rule": "null status", "count": 3, "date": "2026-01-15"}
```

```json
{"kind": "run", "key": "failed", "tasks": "fetch, transform", "date": "2026-01-16"}
```

- `kind`: `data` for a suspicious finding, `run` for a run that failed (at most one line, the last
  failed run: `key` is always `failed`, `tasks` the tasks that failed). Each kind keeps its own
  lines: `write_pending_notices(kind, notices)` replaces only the lines of its kind.
- `key`: the check and the rule, the same on every run that finds the same thing; `count`: the
  offending rows (or missing columns); `date`: the run day, UTC (`functions.py::run_day`).
- Never a value of the data, and not the sample ids the findings files hold: a screen shows it.
- The screen puts every data line in one sentence, "Dado suspeito em <check>: <rule> (<count>)"
  (`ninho/telas/src/financas/avisosLogica.ts::textoAviso`). The investments redesign asked for one
  notice of its own (df-jppv.7): `curated.dim_investment: institution is unknown`, a holding in the
  position whose bank nothing names.
- The pipeline is the only writer and the one that clears it. The reader is the ninho finance
  screen (df-8x0m.23.68) and the session hook of df-mdug. The file is replaced in one move
  (`os.replace`), so a reader never sees half of it. The read and the write are not locked, so the
  two writers never share a level of the job: `alert_failure` comes after `job_failed`, a level
  after `alert_warnings` (`tests/test_job_wiring.py::test_the_two_notice_tasks_never_share_a_level`).

## Rules and invariants

- `data_warnings` has one attempt: a retry reads the same findings (its comment in
  `jobs/finance_daily/job.yaml`, df-ahua.3.4). `alert_warnings` has three, 10 s apart: it writes the
  same lines every time, and on Windows the move onto the file fails while a reader holds it open
  (its comment there; `tests/test_job_wiring.py::test_alert_warnings_is_tried_again`). The same for
  `alert_failure` (`::test_alert_failure_is_tried_again`).
- A line of the file that is not a notice (blank, cut short, without `kind`) is dropped by the next
  write instead of failing it (`functions.py::_read_pending_notices`).
- In `finance_demo`, `alert_failure` is the one script that runs when the synthetic fetch refuses a
  raw layer it did not write: it writes the notices file and nothing else
  (`tests/test_finance_demo.py::RUNS_ON_A_FAILED_RUN`).
- A run that never starts leaves no notice: nothing ran to write it. So `alert_failure`, on a run
  where nothing failed, also records when that run ended: `data/avisos/ultima_rodada_boa.json`,
  one object `{"finished_at": "<ISO instant, UTC>"}`, replaced in one move
  (`functions.py::write_last_good_run`; df-8x0m.23.69). A failed run leaves it as it was; a run
  with only a data warning is a good one. The ninho finance screen reads it to say how old the
  data is. In both jobs, so a `finance_demo` run records it too.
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

## Who it talks to

| Arrow | Contract |
| --- | --- |
| DataForge tasks → validation: launches `data_warnings` | [engine-interface.md](../architecture-v2/engine-interface.md); run status in [engine](../subsystems/engine.md) |
| validation → functions: `exec` | [scripts-conventions.md](../scripts-conventions.md) |
| validation → achados: reads them | [achados](casa.pipeline.achados.md) |
| validation → the pending notices file: writes it | "The pending notices file" above; [operations.md](../architecture-v2/operations.md), "Notice of a failure" |
