---
topic: API
read_when: "When working on the HTTP / FastAPI surface (routers, `/health`, `/api/instance` presence and shutdown)"
subsystem: api
last_synced_at: "2026-05-23T01:13:02Z"
related_issues: [df-0lf, df-37a]
code:
  - dataforge/api
status: pronto
---

# API

## API surface

<!-- AUTO:overview -->
<!-- AUTO-END:overview -->

## How to use

<!-- MANUAL:how-to-use -->
The API is a **FastAPI** app (`dataforge/api/__init__.py`, `app = FastAPI(...)`) served
by **uvicorn**. In the desktop app it runs embedded in a background thread
(`dataforge/gui/daemon.py`); standalone it can be served via `uvicorn dataforge.api:app`.

Routers live under `dataforge/api/routers/` and are mounted in `__init__.py`:

- `workspaces` — `GET /api/workspaces/` (list) and per-workspace execution history.
- `jobs` — under `/api/workspaces`: list jobs/scripts, `POST .../jobs/{job}/run` (202),
  read/create jobs, `PUT .../jobs/{job}` (edit), `DELETE .../jobs/{job}` (204), `GET
  .../jobs/{job}/references`, schedule lookup (`dataforge/api/routers/jobs.py::list_jobs` to `::remove_job`).
- `executions` — under `/api/executions`: `GET /{run_id}/stream` (SSE) and `/{run_id}/output`.
  The stream polls every 1 s and sends one `data: {run_id, status, tasks}` snapshot per tick, each
  task `{name, status, started_at, finished_at}` in `inicio` order, plus `output` only when this
  connection has not yet sent that row's current output (df-ahua.16.1): a task stores its output
  once, when it ends (an orphan's also gets `orphans.REASON` appended, and that change is sent), and
  `execucoes.output` has no size limit, so each output crosses a connection once instead of every
  second. An absent `output` means "unchanged"; a new connection (a finished run opened from History)
  gets every output in its first snapshot. It closes after the snapshot with `success`/`failed` and
  when the run row disappears. It never reconciles orphans: a run whose process died while the server
  is up stays `running` there and the stream stays open until another read reconciles it
  (df-ahua.16.11). The run detail panel is its only client; `tests/test_gui_live_api.py` checks that
  every field the panel reads is one the stream sends.
- `stream` — `GET /api/workspaces/{ws}/stream` (per-workspace SSE event feed).
- `triggers` — under `/api/workspaces`: CRUD + `reconcile` for OS-scheduled triggers.
- `tables` — under `/api/workspaces`: `GET /{ws}/tables/{table}` reads a curated Delta table
  (`curated_dir(ws)/<table>`, name `[A-Za-z0-9_]+`; unknown workspace/table -> 404). The read (schema,
  filters, collect) runs on `dataforge.delta_pool`, never on the request thread (df-5lk8;
  [Leituras Delta](../caixas/casa.dataforge.deltaPool.md)).
  Query params, all optional and repeatable except `limit`: `eq`, `gte`, `lte` as
  `column:value` (split at the first `:`, value cast to the column type; `Date` takes
  `YYYY-MM-DD`, `Boolean` takes `true`/`false`), and `limit` (1..100000, default 100000).
  Bad filter, unknown column or bad value -> 422. Response:
  `{"columns": [...], "rows": [{...}], "truncated": bool}`; NaN and +/-inf floats become `null`.

- `instance` — under `/api/instance` (`routers/instance.py`), used by the GUI and `dataforge stop`:

  - `POST /api/instance/presence` — body `{client_id}`. Registers or refreshes that admin window in
  `presence.registry`; 204. How often windows repeat it and when a silent one expires:
  [Instância e presença](../caixas/casa.dataforge.instancia.md).
  - `DELETE /api/instance/presence/{client_id}` — the window closed; 204 (also for an unknown id).
  - `POST /api/instance/shutdown[?force=true]` — asks the hosting process to stop. `202 {"ok": true}` when it
  accepted. `409 {"detail": "há job rodando"}` when a job runs in this server and `force` is not set;
  `409 {"detail": "este servidor não pode ser parado por aqui; use Ctrl+C"}` when the process registered
  no stop handler (`serve --reload`, or a plain `uvicorn dataforge.api:app`). The handler only signals; the
  process stops after the 202 is sent.

Top-level: `GET /health` and `POST /api/triggers/notify` (fire-and-forget daemon wake hint
from the CLI after a scheduled run).

**`/health` identity.** `GET /health` returns `{"status": "ok", "service": "dataforge", "version": <the
code fingerprint>, "home": <resolved data dir>}`. Clients (`instance.probe`) use it to tell this
DataForge from another program (`service`), another home (`home`) or an older running version
(`version`); what the fingerprint covers: [Instância e presença](../caixas/casa.dataforge.instancia.md).

**Security: no login on `instance` either.** With `dataforge serve --host 0.0.0.0` (Host check off), any
client on the LAN can `POST /api/instance/shutdown` and stop the server, just as it can already trigger
jobs. This is the same "no login" exposure described below; the Origin check blocks only browsers.
Bind to loopback unless you accept it.

**Host and Origin.** There is no login. `HostOriginMiddleware` (`dataforge/api/__init__.py`)
answers 403 to any request whose Host name is outside `compat.allowed_hosts()` (loopback plus
the comma-separated `DATAFORGE_ALLOWED_HOSTS`; `*` turns the Host check off), and to any method
other than GET, HEAD and OPTIONS whose `Origin` differs from `Host` in host:port (`Origin: null`
counts as different). No `Origin` passes, since the CLI and Qt send none. `dataforge serve --host`
sets the variable; a plain `uvicorn dataforge.api:app --host X` must set it by hand.

**Streaming (SSE).** `broadcaster.py` holds a per-workspace `WorkspaceBroadcaster`
(`get_broadcaster(workspace)`); each SSE subscriber gets its own `asyncio.Queue` via
`subscribe()`. Run-status events are pushed with `publish(...)` — including from the
FastAPI `lifespan` startup scan, which re-surfaces `JobRunORM` rows still `status="running"`.

**Orphaned runs (df-bw7).** The lifespan first runs `orphans.reconcile_or_log()`, and only the runs
left `running` (alive, or not judgeable) are published; which reads reconcile too, and what an orphan
becomes: `subsystems/engine.md`, "Run states and orphaned runs". Each `executions` item carries
`reason` (null unless the run was interrupted). A failing reconciliation is logged and never blocks
startup or the read.
<!-- MANUAL-END:how-to-use -->

## Subsystem-specific rules

- **Delta reads go through `dataforge.delta_pool.read(path, build)`** (df-5lk8): why, and the gate
  rules that enforce it, in [Leituras Delta](../caixas/casa.dataforge.deltaPool.md).

<!-- MANUAL:rules -->
- Persistence is **SQLAlchemy over SQLite** (see `dataforge/db.py`), reached through
  `dataforge.compat.global_db_url()`. There is **no DuckDB anywhere in `dataforge/api/`** —
  do not reintroduce the old "endpoints open DuckDB read_only" model.
- There is **no CORS middleware**: the API serves only the admin screen and the CLI, which send
  no cross-site request. Host and Origin checks are described above; auth is deferred to Phase 4.1.
<!-- MANUAL-END:rules -->

## Component diagram

<!-- AUTO:mermaid -->
<!-- AUTO-END:mermaid -->

## Past learnings

<!-- LEARNINGS:AUTO -->
- 2026-05-19 (CORRECTED 2026-06-22): the API is SQLAlchemy/SQLite (`dataforge/db.py`), NOT DuckDB — there is no DuckDB in `dataforge/api/`. The original "endpoints open DuckDB read_only" claim was stale. <!-- obs:918 -->
- 2026-05-19: launchd plist generation XML-escapes workspace/trigger names to avoid breakage/injection (WR-01). <!-- obs:904 -->
<!-- LEARNINGS:AUTO-END -->
