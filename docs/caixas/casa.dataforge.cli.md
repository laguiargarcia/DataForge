---
topic: "CLI"
read_when: "When adding or changing a dataforge command, its exit codes or JSON output, or how a product or the OS scheduler calls the engine"
code:
  - dataforge/__main__.py
  - dataforge/cli.py
status: pronto
---

# CLI

The `dataforge` command (Typer, `dataforge/cli.py`); `python -m dataforge` runs the same app
(`dataforge/__main__.py`). The everyday commands are in [commands.md](../commands.md); `schedule-sync`
is in [agendador](agendador.md).

## What it does, and what not

- **Runs.** `run` runs a job in this process, prints each task's status and exits 1 when it failed
  (`dataforge/cli.py::run`, df-h864), after the first failed task and the end of its output (df-vqiis). A workspace or job that cannot run is refused first, with exit 2 and nothing written to
  `job_runs`, as with `--detach` (`dataforge/run_request.py::load_request`; df-8x0m.23.16). `run --detach` records the run, starts it detached and answers its id as one JSON
  object; `--if-busy refuse` (either form) is refused with exit 3 when another run holds the
  workspace, naming it in `held_by` (default `wait`: queue; df-8x0m.23.56); `run-state [--wait]` answers the state (`dataforge/cli.py::_request_run`, `::run_state_cmd`). `scheduled-run`, which the OS
  scheduler calls, starts every job of a trigger in its own thread (how jobs of one workspace still
  queue: [engine](../subsystems/engine.md), "Per-workspace job queue"), tells the server by
  `POST /api/triggers/notify` and exits 1 if any failed (`dataforge/cli.py::scheduled_run`).
- **Processes.** `serve` (uvicorn, `dataforge/cli.py::serve`), `background` (server and tray, `::background`), `gui`
  (`::gui`) and `stop` (`::stop`).
- **Scheduler.** `register-triggers` registers each trigger in the OS scheduler (Task Scheduler,
  launchd or crontab); `schedule-sync` registers each job's `schedule:`, unless a trigger lists the job, in Windows Task Scheduler
  only, through `powershell.exe` (`dataforge/cli.py::schedule_sync`, `::_sync_job_schedule`): from WSL it works (the task runs `wsl.exe`, `dataforge/scheduling.py::_windows_action_line`; its
  logon: [architecture.md](../architecture.md), "OS scheduler registration"); on plain Linux it fails with a traceback (df-ilh5). Both commands
  register through [Agendamento](casa.dataforge.agendamento.md), which the triggers API also calls.
- **Admin.** `validate`, `init`, `jobs list|run`, and `execucoes list|logs`. `--version` answers the
  installed package's version (`importlib.metadata`, `dataforge/cli.py::_print_version`; df-8x0m.23.14.8.2).
- It does not hold run logic: the engine runs, the CLI records the run row and reports.

## Rules and invariants

- With `--detach` and `run-state`, stdout carries one JSON object and nothing else; other output
  goes to stderr (`dataforge/cli.py::_print_json`, `::_request_run`, `::run_state_cmd`). Exit codes come from `run_request`
  ([engine-interface.md](../architecture-v2/engine-interface.md)).
- How a cron becomes an OS task (UTC shift, what each platform takes): see
  [Agendamento](casa.dataforge.agendamento.md).
- Paths, DB URL and port come from `dataforge.compat` ([compat](../subsystems/compat.md)).

## How to run and test

```bash
export DATAFORGE_HOME=$PWD                   # the worktree you work in
dataforge run GetFinance finance_demo
pytest tests/test_cli.py tests/test_cli_execution_contract.py tests/test_cli_validate.py \
  tests/test_cli_execucoes_logs.py tests/test_scheduler.py tests/test_windows_task_registration.py
```

## Known traps

- `execucoes list` and `execucoes logs` read another store of `execucoes` than the one `run`,
  `scheduled-run` and the API write ([db](../subsystems/db.md), "Where the rows live"): after a real
  run they miss the task or show another row with the same id. Pass the SQLAlchemy URL of the store `run` writes,
  `--db "sqlite:///$DATAFORGE_HOME/workspaces/<ws>/dataforge.db"` (an absolute path; how `--db` is
  read: `resolve_db` in [compat](../subsystems/compat.md); a
  bare path fails with `ArgumentError`) (df-ahua.16.14, open; `docs/commands.md`).
- `jobs list` prints the job-level `retry` (`dataforge/cli.py::jobs_list`), which the engine ignores:
  only a task's `retry` counts (df-a16k).
- An unguarded exception in a command still gives `exit_code == 1` in `CliRunner`, with no trace
  (`bd memories typer-click`).
- df-q8j9 (open): the Windows task's time limit. The logon mode is settled (S4U, df-18s6, closed):
  [architecture.md](../architecture.md), "OS scheduler registration".
- Only `bin/` calls `jobs run` in this repo (df-o0cc).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| ninho (financasNinho) → CLI: `run --detach`, `run-state --wait` | [engine-interface.md](../architecture-v2/engine-interface.md) |
| dono → CLI (administers) | none |
| bin → CLI (`dataforge jobs run finance_daily`, unused leftover, df-o0cc) | none; process |
| agendador → CLI: `scheduled-run`; CLI → agendador: register-triggers | none in `docs/architecture-v2/` |
| CLI → API: `serve`; `stop` and the scheduled-run notice over HTTP | [api](../subsystems/api.md) |
| CLI → motor, definição, histórico, banco | [engine](../subsystems/engine.md), [db](../subsystems/db.md) |
| CLI → Agendamento (register-triggers, schedule-sync) | none; Python import |
| CLI → GUI, segundo plano, instância, compat | none; Python import |
| motor, segundo plano, instância → CLI (detached `run-requested`, `gui`, `background`) | none; process |

A workspace name resolves through the folder registry, `$DATAFORGE_HOME/workspaces.yaml` (df-7cyk, [compat](../subsystems/compat.md)).
