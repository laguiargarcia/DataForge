---
topic: Architecture — Layer Responsibilities
read_when: "When you need module responsibilities, key behaviors, and the cross-platform compat layer (cross-module deps/hubs: grep the code)"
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

- `cli.py`: the Typer app (`dataforge`); `--workspace` is optional and auto-detects from
  `workspace.yaml` in the cwd.
- `models.py`: `Task`, `Job`, `Workspace`, `RetryConfig`, `Connection`, `DependencyEdge`, the
  trigger models. A `Task` without `type:` infers it from exactly one of `script:` (python) or
  `job:`; with `type:` (an `error` or `message` task, for instance) neither is needed
  (`models.py:88-99`).
- `parser.py`: loads the workspace, its jobs (tasks inline in `job.yaml`) and connections.
- `dag.py`: `topological_levels(tasks)`; raises `ValueError` on cycles or unknown deps.
- `db.py`: three tables, `execucoes` (one row per task run), `job_runs` (one per job run) and
  `schedules` (`db.py:24-60`); `init_db(db_url)`.
- `engine.py`: `run_task`, `run_task_with_retry`, `run_job`, which returns each task's
  `TaskResult` (`int | str | None`, `engine.py:19`).

## Key behaviors

- `run_task` is thread-safe: each call creates its own `Session`, so levels run in a thread pool.
- Inactive tasks (`active: false`) are left out, and their edges are stripped from dependents before
  the DAG is resolved (`_prune_inactive`).
- A failed task does not abort the run: each edge's condition decides whether a dependent runs, a
  dependent that does not run gets a `skipped` row (`engine.py:190-195`), and `run_status`
  (`engine.py:66-83`) decides the run's status (`docs/subsystems/engine.md`, "Per-edge conditions"
  and "Outcome rule").
- `env_file` on `Job` is relative to the workspace root; `tasks/python_handler.py` loads it
  (`_load_env_file`, `:13`) into the task's environment.

## OS scheduler registration (df-18s6, df-muzy)

`dataforge/cli.py` turns a trigger into an OS task (`_platform_register_trigger`; callers: the
triggers API, `dataforge register-triggers`), and `dataforge schedule-sync` turns each job's
`schedule:` into one (`_register_windows_task`), with the same logon and settings but no UTC shift: a trigger's cron is UTC and
registered as local time, a job's `schedule:` is registered as written (`cli.py:599`, `:626-632`).
The two can double a run: see `docs/caixas/agendador.md`. Rules:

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

## dataforge.compat — Cross-Platform Path and URL Module

### Purpose

`dataforge/compat.py` is the single authority for all platform-sensitive path logic and SQLite
URL construction. It exists to fix two concrete Windows bugs:

1. **SQLite URL backslash corruption** — `f"sqlite:///{Path(base).resolve()}/..."` produces
   backslash-separated paths on Windows that SQLAlchemy cannot parse. `db_url()` fixes this via
   `path.resolve().as_posix()`, producing forward slashes on all platforms.
2. **`DATAFORGE_HOME` defaulting to `"."` (CWD)** — unpredictable when launching from a GUI
   shortcut. `data_dir()` uses `platformdirs.user_data_dir("DataForge", appauthor=False)` as the
   default, giving a stable platform-appropriate directory.

### Public API

```python
def data_dir() -> Path: ...
def db_url(path: Path) -> str: ...
def resolve_db(db: Optional[str], workspace_path: Path) -> str: ...
def resolve_workspace(name: Optional[str]) -> Path: ...
def list_workspaces() -> list[Path]: ...
```

- `data_dir()` — Returns `DATAFORGE_HOME` env var as Path if set; otherwise
  `platformdirs.user_data_dir("DataForge", appauthor=False)`. Creates directory on first call
  with a one-line stdout notice. Linux: `~/.local/share/DataForge`. Windows:
  `C:\Users\<user>\AppData\Local\DataForge`.
- `db_url(path)` — Returns `sqlite:///` URL with forward slashes via `path.resolve().as_posix()`.
  Windows-safe. Always pass the full path including filename (e.g. `db_url(data_dir() / "dataforge.db")`).
- `resolve_db(db, workspace_path)` — Returns `db` as it is if given (a SQLAlchemy URL such as `sqlite:////abs/path/dataforge.db`, never a bare path), else `db_url(workspace_path / "data" / "dataforge.db")`, creating `data/` (`compat.py:108-119`; `dataforge run` and the API write `<ws>/dataforge.db` instead, df-ahua.16.14).
- `resolve_workspace(name)` — Returns `data_dir() / "workspaces" / name` if name given; otherwise
  checks CWD for `workspace.yaml`; raises `ValueError` if neither.
- `list_workspaces()` — Scans `data_dir() / "workspaces/"` and returns the workspace paths whose folder name is a valid workspace name (others are skipped with a warning).

### compat.py Rule

All path and database URL logic goes through `dataforge/compat.py`. No raw
`os.environ.get('DATAFORGE_HOME')` or inline `sqlite:///` f-strings elsewhere in the codebase.
Always use `from dataforge.compat import data_dir, db_url` for any path/URL construction.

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
- 2026-05-19: `run_job()` is always invoked via `asyncio.to_thread`, never directly in route handlers. <!-- obs:918 -->
- The API server runs in the background process (`dataforge background`, `gui/background.py`),
  not in the admin window, which is a client of it (`dataforge/gui/__init__.py`). Nothing uses DuckDB.
<!-- LEARNINGS:AUTO-END -->
