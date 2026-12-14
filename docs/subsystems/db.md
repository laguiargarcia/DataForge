---
topic: DB
read_when: "When changing schema or queries (SQLAlchemy ORM over SQLite: the execucoes, job_runs and schedules tables of dataforge.db)"
subsystem: db
last_synced_at: "2026-05-23T01:13:02Z"
related_issues: []
code:
  - dataforge/db.py
  - dataforge/liveness.py
  - dataforge/orphans.py
  - dataforge/run_states.py
status: pronto
---

# DB

## API surface

<!-- AUTO:overview -->
<!-- AUTO-END:overview -->

## How to use

<!-- MANUAL:how-to-use -->
`dataforge/db.py` is **SQLAlchemy ORM over SQLite** (`DeclarativeBase`). Three tables:

- `ExecucaoORM` → `execucoes` — per-task execution rows
  (`job`, `task`, `status`, `inicio`/`fim`, `duracao_segundos`, `output`, `run_id`, `owner_id`,
  `owner_process`).
- `JobRunORM` → `job_runs` — one row per job run, keyed by string `id`
  (`workspace`, `job`, `status`, `started_at`/`finished_at`, `owner_id`, `trigger`, `owner_process`,
  `reason`; `trigger` is `"manual"` for CLI/GUI runs or the trigger name for OS-scheduled runs;
  `reason` says why a run ended when the status alone does not, today only an interrupted run).
- `owner_process` (both tables) is the process that wrote the row, as JSON
  (`dataforge.liveness.Owner`: OS, host, Linux pid namespace and boot id, pid, process start time).
  It is the column default, so every insert records it; rows from before 2026-11-13 have NULL.
  It is not `owner_id`, which is the (future) user and is always `'system'` today.
- `ScheduleORM` → `schedules` — id `"{workspace}:{job}"`, `cron`, `enabled`,
  `last_run_at`/`next_run_at`, `owner_id`.

`init_db(db_url)` calls `Base.metadata.create_all(...)` then runs an **additive migration**:
because SQLite lacks `ADD COLUMN IF NOT EXISTS`, it reads `PRAGMA table_info(<table>)` and
issues `ALTER TABLE ... ADD COLUMN` only for missing columns, listed in `_ADDED_COLUMNS`
(currently `execucoes.owner_id`, `.output`, `.run_id`, `.owner_process`; `job_runs.trigger`,
`.owner_process`, `.reason`), then creates the indexes of `_ADDED_INDEXES` with `CREATE INDEX IF
NOT EXISTS` (currently `ix_execucoes_run_id`, df-fnkn2: each python task reads its run's rows by
`run_id`). It returns the engine.

Every caller makes its own engine and none disposes of it, so the engine of a database **file**
uses `NullPool` (df-n8ac.19): a connection closes when its session or `with` block ends, and nothing
stays open holding the file. An in-memory URL keeps SQLAlchemy's default pool (the database is the
connection). Do not add `engine.dispose()` after a session, and close a raw `sqlite3` connection
with `contextlib.closing` (sqlite3's own `with` only ends the transaction).

Every engine waits `BUSY_TIMEOUT_SECONDS` (30 s) for another connection's write lock before
`database is locked` (df-9xz71): the tasks of one level write their rows from parallel threads, and
on a loaded disk one commit outlasted sqlite3's default 5 s, which killed the whole run.

**End states of a run.** `run_states.RUN_END_STATES` (`success`, `failed`, `refused`) is the one list of the `job_runs.status` values after which a run is over; the run stream, the API and the GUI read it. `refused` is a request that never ran (workspace busy, `--if-busy refuse`; [engine-interface](../architecture-v2/engine-interface.md)).

**Where the rows live.** `job_runs` is in the global `<DATAFORGE_HOME>/dataforge.db`. `execucoes` is in
the workspace's `<state>/dataforge.db`, in its state folder (`<ws>` itself unless the registry gives a
`state`: `docs/subsystems/compat.md`), written by `run`, `scheduled-run` and the API and read by the
GUI, `/api/executions/...` and `dataforge execucoes list|logs`. A second store,
`<state>/data/dataforge.db`, written only by the removed `jobs run`, is gone (df-ahua.16.14). A task's stdout and stderr go to
`execucoes.output` once, when it ends; the column has no size limit.

**Orphaned rows (df-bw7).** A run whose process dies leaves `pending`/`running` rows. They are
corrected by `dataforge/orphans.py` (see `engine.md`, "Run states and orphaned runs").
<!-- MANUAL-END:how-to-use -->

## Subsystem-specific rules

<!-- MANUAL:rules -->
- This module is **pure SQLAlchemy/SQLite**. Nothing in the repo uses DuckDB. Delta Lake is not
  here either: the workspace pipeline writes it, and DataForge never reads it (ninho reads the
  published tables; `docs/architecture-v2/engine-scope.md`).
- New columns must be added both to the ORM class **and** to `_ADDED_COLUMNS` (the `init_db`
  PRAGMA-guarded `ALTER TABLE` list), or existing databases won't pick them up; then add them to
  `_MIGRATED` in `tests/test_db_properties.py`.
<!-- MANUAL-END:rules -->

## Component diagram

<!-- AUTO:mermaid -->
<!-- AUTO-END:mermaid -->

## Past learnings

<!-- LEARNINGS:AUTO -->
- 2026-05-19: Every SQLite table carries `owner_id TEXT NOT NULL DEFAULT 'system'`; auth becomes additive in Phase 4.1. <!-- obs:918 -->
<!-- LEARNINGS:AUTO-END -->
