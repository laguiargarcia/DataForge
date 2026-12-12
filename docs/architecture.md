---
topic: Architecture — Layer Responsibilities
read_when: "When you need module responsibilities, key behaviors, or the OS scheduler registration rules (cross-module deps/hubs: grep the code)"
last_synced_at: "2026-05-23T01:13:02Z"
related_issues: []
code:
  - dataforge
status: pronto
---

# Architecture — Layer Responsibilities

> **Cross-module dependencies, hubs, and fan-in/fan-out** are not maintained by hand here; grep the
> code for them. The sections below are the human-authored **responsibilities**.

## Modules

Each module of `dataforge/` belongs to a box of the C4 model, and its doc is the box's doc
(`docs/caixas/casa.dataforge.*.md`, listed in `docs/INDEX.md`). The subsystem docs hold the detailed
rules: `docs/subsystems/engine.md` (DAG run, edge conditions, run status, the per-workspace queue,
task types), `db.md` (the tables), `api.md`, `gui.md`, `compat.md`. In short:

One line per module or package of `dataforge/` (`tests/test_architecture_descriptor.py` fails when
one is missing or one listed no longer exists):

- `__init__.py`: the package; resolves what must load before Qt.
- `__main__.py`: `python -m dataforge`, the CLI for a launcher that has only the interpreter path.
- `cli.py`: the Typer app (`dataforge`); `--workspace` is optional, and without it the workspace
  is found as `resolve_workspace` says ([compat](subsystems/compat.md)).
- `compat.py`: every filesystem path and database URL ([compat](subsystems/compat.md)).
- `models.py`: `Task`, `Job`, `Workspace`, `RetryConfig`, `Connection`, `DependencyEdge`, the
  trigger models.
- `parser.py`: loads the workspace, its jobs (tasks inline in `job.yaml`) and connections.
- `yamlio.py`: YAML in and out, through libyaml when PyYAML has it.
- `dag.py`: `topological_levels(tasks)`; raises `ValueError` on cycles or unknown deps.
- `conditions.py`: pure evaluation of an edge's condition.
- `engine.py`: runs a job's DAG and its tasks ([engine.md](subsystems/engine.md)).
- `tasks/`: the registry of task types and their handlers.
- `runlock.py`: the per-workspace run lock, so one workspace runs one job at a time.
- `run_states.py`: the states of a run in `job_runs.status`.
- `run_request.py`: asks for a detached run and reads a run's state by id.
- `db.py`: the run history tables and `init_db(db_url)` ([db.md](subsystems/db.md)).
- `liveness.py`: which process owns a run row and whether it has ended.
- `orphans.py`: marks failed the run rows whose process died.
- `cron.py`: cron expressions between UTC and local time.
- `scheduling.py`: registers triggers and job schedules in the OS scheduler
  ([Agendamento](caixas/casa.dataforge.agendamento.md)).
- `instance.py`: which DataForge owns the API port; finds or starts the background one.
- `presence.py`: which admin windows are open, by their heartbeats.
- `api/`: the FastAPI server ([api.md](subsystems/api.md)).
- `gui/`: the desktop admin app and the background process ([gui.md](subsystems/gui.md)).
- `testing.py`: the pytest plugin shared by the engine's and the workspaces' tests.

## OS scheduler registration (df-18s6, df-muzy)

`dataforge/scheduling.py` turns a trigger into an OS task (`_platform_register_trigger`; callers: the
triggers API, `dataforge register-triggers`), and `dataforge schedule-sync` turns each job's
`schedule:` into one (`_register_windows_task`), with the same logon and settings but no UTC shift
(how each cron reaches local time: [Agendamento](caixas/casa.dataforge.agendamento.md)).
`schedule-sync` skips a job that a trigger lists, so the two never run the same job
(`docs/caixas/agendador.md`). Rules:

- **Command:** the DataForge that registers the task (`_dataforge_command`): the `dataforge`
  console script next to the running interpreter (`sysconfig` scripts dir), else
  `<python> -m dataforge.cli`, as separate quoted tokens, with `--` before the names (a valid name
  may start with `-`). Not `shutil.which`: PATH order would pick the
  venv the task runs. Registering from another venv repoints the task at that venv, so register
  prod triggers with prod's `dataforge.exe`.
- **Windows logon: S4U** (`New-ScheduledTaskPrincipal -LogonType S4U -RunLevel Limited`, the
  current user). The task runs whether or not the user is logged on; no password is stored or
  asked. It runs in a non-interactive session: no console window (closing that window killed the
  2026-11-11 catch-up run with 0xC000013A). S4U has no network credentials (SMB shares, mapped
  drives, Windows-integrated auth) and no DPAPI/EFS (Credential Manager, `keyring`'s Windows
  backend, encrypted files). Plain HTTPS, `.env` files and local files under the user profile
  work. A job that needs those must not be scheduled this way.
- **Elevation:** Windows refuses S4U from a non-elevated process of an administrator under UAC
  (`0x80070005`, checked on Windows 11). Registration then shows the UAC consent prompt once; if
  declined or impossible it registers the task as interactive ("only when logged on") and returns
  a warning naming `dataforge register-triggers <ws> --trigger <name>` to run elevated.
- **WSL:** a task registered from WSL runs `wsl.exe`, which is not known to work in an S4U session:
  it stays interactive, with a warning.
- **Settings:** `-StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries` (df-413).
  Deliberately not set: `RestartCount/RestartInterval` (Task Scheduler does not restart a task
  whose action exits non-zero; checked on Windows 11 with a time-triggered task exiting 1),
  `RunOnlyIfNetworkAvailable` (a start without a network can leave the day with no run at all, and
  "a network" is not DNS working), `WakeToRun` (changes the machine's power behaviour).
- **Network not up yet (df-muzy):** retry inside DataForge, on the task that needs the network:
  `retry: {attempts: N, delay_seconds: S}` on that task in `job.yaml`. Only task-level `retry`
  takes effect (job-level `retry` is ignored today, df-a16k).

---

## dataforge.compat

Why it exists, its public API and the rule that every path and database URL goes through it:
[compat](subsystems/compat.md).

---

## Manual Windows Checklist

Before any Windows-facing release, verify the following manually:

1. A prod install (`scripts/prod/deploy.sh`, `docs/commands.md`, "Updating prod") leaves a
   working `.venv-prod\Scripts\dataforge.exe`
2. `dataforge gui` launches without SQLite errors
3. `dataforge run <ws> <job>` completes and writes DB
4. `dataforge validate` resolves workspace from `DATAFORGE_HOME`
5. API server starts and `/api/workspaces` returns correct workspace list

## Past learnings

<!-- LEARNINGS:AUTO -->
- The API server runs in the background process (`dataforge background`, `gui/background.py`),
  not in the admin window, which is a client of it (`dataforge/gui/__init__.py`). Nothing uses DuckDB.
<!-- LEARNINGS:AUTO-END -->
