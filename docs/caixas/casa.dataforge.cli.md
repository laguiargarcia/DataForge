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
(`dataforge/__main__.py`). The everyday commands are in [commands.md](../commands.md); `schedule-sync`, not to be run in prod
(df-620e), is in [agendador](agendador.md).

## What it does, and what not

- **Runs.** `run` runs a job in this process and exits 1 when it failed (`dataforge/cli.py:883-926`,
  df-h864). `run --detach` records the run, starts it detached and answers its id as one JSON
  object; `run-state [--wait]` answers the state (`:840-881`). `scheduled-run`, which the OS
  scheduler calls, starts every job of a trigger in its own thread (jobs of one workspace still run
  one at a time: `run_job` takes the workspace's run lock, `dataforge/engine.py:168`), tells the server by
  `POST /api/triggers/notify` and exits 1 if any failed (`cli.py:929-994`).
- **Processes.** `serve` (uvicorn, `:695-753`), `background` (server and tray, `:756-763`), `gui`,
  `app` and `app --atalho` (`:637-692`), `stop` (`:766-810`).
- **Scheduler.** `register-triggers` registers each trigger in the OS scheduler (Task Scheduler,
  launchd or crontab); `schedule-sync` registers each job's `schedule:` in Windows Task Scheduler
  only, through `powershell.exe` (`:997-1035`): from WSL it works (the task runs `wsl.exe` with the
  interactive logon, `:436-445`); on plain Linux it fails with a traceback (df-ilh5), and a trigger's cron is UTC while
  a `schedule:` is taken as local time ([agendador](agendador.md)). The registration functions are private here and the triggers
  API imports them (`dataforge/api/routers/triggers.py:10-14`); df-2kia moves them to
  [Agendamento](casa.dataforge.agendamento.md).
- **Admin.** `validate`, `init`, `jobs list|run`, and `execucoes list|logs`.
- It does not hold run logic: the engine runs, the CLI records the run row and reports.

## Rules and invariants

- With `--detach` and `run-state`, stdout carries one JSON object and nothing else; other output
  goes to stderr (`dataforge/cli.py:835-881`). Exit codes come from `run_request`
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

- `execucoes list` and `execucoes logs` read `<ws>/data/dataforge.db` (`dataforge/compat.py:108-119`),
  but `run`, `scheduled-run` and the API write `<ws>/dataforge.db` (`dataforge/cli.py:909`): after a real
  run they miss the task or show another row with the same id. Pass the SQLAlchemy URL of that file,
  `--db "sqlite:///$DATAFORGE_HOME/workspaces/<ws>/dataforge.db"` (an absolute path: `--db` is used as a URL as it is, `dataforge/compat.py:115-116`; a
  bare path fails with `ArgumentError`) (df-ahua.16.14, open; `docs/commands.md`).
- `jobs list` prints the job-level `retry` (`dataforge/cli.py:1100-1111`), which the engine ignores:
  only a task's `retry` counts (df-a16k).
- An unguarded exception in a command still gives `exit_code == 1` in `CliRunner`, with no trace
  (`bd memories typer-click`).
- df-q8j9 (open): the Windows task's time limit. The logon mode is settled: a task is registered S4U, so it runs whether or not the user is logged on, except
  from WSL or after a declined UAC prompt: those fall back to "only when logged on" and say so
  (`dataforge/cli.py:436-470`; df-18s6, closed).
- Only `bin/` calls `jobs run` in this repo (df-o0cc).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| ninho (financasNinho) → CLI: `run --detach`, `run-state --wait` | [engine-interface.md](../architecture-v2/engine-interface.md) |
| dono → CLI (opens the app with `dataforge app`, administers) | none |
| API → CLI (registers the trigger through the CLI's function, df-2kia) | none; Python import |
| bin → CLI (`dataforge jobs run finance_daily`, unused leftover, df-o0cc) | none; process |
| agendador → CLI: `scheduled-run`; CLI → agendador: register-triggers | none in `docs/architecture-v2/` |
| CLI → API: `serve`; `stop` and the scheduled-run notice over HTTP | [api](../subsystems/api.md) |
| CLI → motor, definição, histórico, banco | [engine](../subsystems/engine.md), [db](../subsystems/db.md) |
| CLI → GUI, segundo plano, apps, instância, compat | none; Python import |
| motor, segundo plano, instância → CLI (detached `run-requested`, `gui`, `background`) | none; process |

Target: finds a workspace by the folder registry (df-7cyk), scheduler code moves out (df-2kia),
the commands that serve an app leave; the rest is open in df-8x0m.23.3.
