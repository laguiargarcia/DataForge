---
topic: Engine-scope contract (what leaves DataForge, where each part goes, what the admin API and screen become)
read_when: Removing or moving a module of dataforge/ that hosts or serves the product (apps, the generic tables route, the Delta pool, the app window); adding a route, a command or a panel to DataForge and asking whether it belongs there; asking when the DataForge API process exists
related_issues: [df-8x0m.23.3, df-8x0m.23.60, df-8x0m.23.61, df-8x0m.23.62, df-8x0m.23.63, df-8x0m.23.64, df-8x0m.23]
code:
  - dataforge
status: pronto
---

# Engine-scope contract: DataForge ↔ the product

A starting plan, not a frozen spec (see `README.md`). Decided by Lucas on 2026-12-01
(df-8x0m.23.3). Five beads carry it out (the `## Decision` section lists them).

Today DataForge is the orchestrator and also the host of workspace apps (the Finanças app, the only one, was deleted in df-8x0m.23.61; the hosting code is still here): it finds an app in the
workspace, starts and stops its backend, serves its build, forwards its calls, serves any curated
table by name and opens the app in a Qt window. In the target it runs jobs and shows what ran, and
the product (ninho) serves itself.

## What crosses

After this contract, three things cross between DataForge and anything outside it, and nothing
else:

| Thing | Who uses it | Where it is said |
| --- | --- | --- |
| The CLI | The product (`run --detach`, `run-state --wait`), the OS scheduler (`scheduled-run`), a person | `engine-interface.md` |
| The admin API | The admin screen only | here |
| The workspace definition (YAML, scripts) | The engine reads it | `docs/workspace-layout.md` |

What each part of `dataforge/` becomes:

| Part today | Code | Becomes | Why |
| --- | --- | --- | --- |
| App hosting | `apps.py`, `app_backends.py`, `app_backend_host.py`, `app_guard.py`, `api/routers/apps.py` | Deleted | The product has its own server (ninho), which serves its own screen and checks its own login. |
| Desktop shortcut of an app | `shortcut.py`, `dataforge app --atalho` | Deleted | The app it opens leaves; ninho opens in a browser or from the phone's home screen. |
| App window | `gui/app_window.py`, the `dataforge app` command | Deleted | Same. |
| Generic tables route | `api/routers/tables.py` | Deleted | Product data is read through the server's domain routes over the published tables (`published-tables.md`). |
| Delta reads pool | `delta_pool.py` | Deleted | Its two users leave (the tables route; the app backend is already deleted, df-8x0m.23.61); ninho has its own (`ninho/financas/leitura.py`). |
| Finanças app (backend and front) | `workspaces/GetFinance/apps/financas` | Deleted (df-8x0m.23.61, done) | Replaced by the finance screens of ninho (df-8x0m.23.19). |
| Admin API | `api/` (workspaces, jobs, executions, triggers, stream, instance) | Stays, admin only | It is what the admin screen talks to. |
| Admin screen | `gui/` (panels jobs, job editor, scheduler) | Stays, paused | See below. |
| Placeholder panels | `gui/panels/dashboards.py`, `sql.py`, `settings.py` | Deleted | Three empty panels that say "coming in Phase 2"; a screen has to match what runs behind it. |
| Background process and tray | `gui/background.py`, `gui/daemon.py` | Stays, admin only | It hosts the API for the admin screen. |
| Instance and presence | `instance.py`, `presence.py` | Stays, counts admin windows only | No app window is left to count. |
| Everything else | engine, tasks, definition, history, compat, CLI | Stays | It is the orchestrator. |

Nothing moves into the product: each part that leaves already has its replacement in ninho, written
for ninho, so the old code is deleted, not carried over.

**When the API process exists.** The API has four clients today: the admin screen, the Finanças app
(deleted), `dataforge stop` and the notice a scheduled run sends so an open screen refreshes.
None is the product, so it exists only while an admin window is open or a job it started is still
running: the window starts the background process when it does not find one, and the process exits
by itself when no window and no job is left (as today, minus the app). The scheduled jobs and the
product never need it: both use the CLI. `dataforge serve` stays for development and tests.

**The admin screen is paused, not dropped.** It keeps the three panels that work. Until the
migration to v2 is done it gets fixes and whatever a change in the engine forces (so it keeps
matching what runs), and no new feature. Whether it stays Qt or becomes a web screen is asked again
after the migration.

## Owners

- DataForge owns the engine, the run history, the schedules, the CLI, the admin API and the admin
  screen. It knows no product, no person and no table of the lake.
- The product (ninho) owns every screen a person of the house uses, every route that serves the
  lake's data, and the process that stays on.
- The order of the removals is `migration-order.md` (df-8x0m.23.11). Nothing that serves the
  Finanças app is removed before the finance screens of ninho cover what Lucas uses in it
  (df-8x0m.23.19) and he says the PC app can go.

## Check

Built with the removals:

- A test over the FastAPI app (`tests/test_api_escopo.py`, df-8x0m.23.63) that fails when a route
  exists outside the admin list, so a product route cannot come back unnoticed. The list: `/health`,
  `/api/workspaces` (workspaces, jobs, triggers, stream), `/api/executions`, `/api/instance`,
  `/api/triggers/notify` (the notice of a scheduled run), and FastAPI's own `/openapi.json`,
  `/docs` and `/redoc`; and no path has `/tables`.
- `lint-imports`: no product code imports a `dataforge` module. ninho already has the contract; the
  Finanças backend, which imports `delta_pool` and `app_guard`, is deleted (df-8x0m.23.61). The
  tests of a workspace and of the engine may import `dataforge`: they run its jobs.
- The components check (`scripts/arquitetura/componentes.py`) already fails when a deleted file is
  still named by a box of today's model.

## Left to the implementer

The order of the deletions inside one step, whether the admin route list is an allow-list in the
test or a prefix rule, how presence is simplified, and the names of what stays.

## Decision

Lucas, 2026-12-01:

- **Delete, not move** ("apagar"). Every part that hosts or serves the product is deleted from the
  repository once ninho covers it; nothing is frozen or kept in case.
- **The Finanças app of the PC goes** ("some": backend, front, window, shortcut) when the ninho
  finance screens cover it (df-8x0m.23.61); on the PC ninho opens in the browser.
- **The admin API exists only with the admin screen open.** His condition: "if it only talks to
  its own shell, it only makes sense with the screen open". It does (the clients are listed above),
  so no DataForge process stays on.
- **The admin screen stays Qt and is paused** ("ok"): three working panels, fixes only; the three
  placeholder panels are deleted now (df-8x0m.23.60).

The removals, in order: the app (df-8x0m.23.61, after df-8x0m.23.19 and after Lucas says the PC
app can go); then the prod check of a screen (df-p0pu in `CLAUDE.md`, and the command the bead hook
prints) asks the ninho routes instead of the generic tables route, and says what a bead that
deletes a served part shows (df-8x0m.23.64); then the hosting, the app window and the shortcut
(df-8x0m.23.62); then the tables route and the Delta pool (df-8x0m.23.63).
