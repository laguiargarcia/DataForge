---
topic: Architecture v2 contracts (what the four pieces agree on with each other)
read_when: Building or changing anything that crosses a boundary between the house server (ninho), the app database, the lake and DataForge; writing one of the contracts; asking what is still undecided in the v2 design
related_issues: [df-8x0m, df-8x0m.23]
code: []
status: pronto
---

# Architecture v2 contracts

The target split into four pieces (Lucas, 2026-11-24, df-8x0m; decided in ADR 0006, now history),
then one file per boundary between them. A contract says what two
pieces agree on, not how either is built inside: whoever builds a piece is free in everything the
contract does not name.

## The four pieces

| Piece | What it is | What it never does |
| --- | --- | --- |
| **House server** (ninho, `ninho/`) | The only process always on and the only one that knows people and sessions. Modules: finances, list, wishes (`server-modules.md`). Serves phones and the PC the same way. | Run a pipeline itself; write to the lake. |
| **App database** | Everything a person typed: people, list, wishes, the finance edits (`edits.md`). Beside it, in the same backup, the folder of the bank statement PDFs a person sends (`ninho-dados/extratos`; df-8x0m.23.35). It cannot be rebuilt, so it is the one that needs a real backup. | Hold anything the pipeline can compute again. |
| **Lake** | The pipeline's tables: raw in Parquet, today and in the target (Lucas, 2026-11-30, df-sgo8), which in the target only grows; cleansed and curated in Delta Lake, rebuilt from raw (except `fact_investment_position`, which accumulates); the published tables are the curated ones the server reads (`published-tables.md`). | Take a write from the server. |
| **DataForge** (`dataforge/`) | A generic orchestrator and nothing else: engine, scheduler, run history, CLI, an admin screen. It runs and ends. | Serve product data, host an app, know a user. |

GetFinance is ninho's finance module, in three parts: the pipeline (jobs DataForge runs), a
package with the business rules and the routes of its screens. In the target all three live in
`ninho/financas`; the pipeline already does, in `ninho/financas/pipeline` (df-8x0m.23.14.3).

- **Who writes what.** The app database: the server only; the pipeline reads the finance edits as
  input. The lake: the pipeline only; the server reads the published tables. Run history and
  schedules: DataForge; the server follows a run it asked for (`engine-interface.md`).
- **Statement PDFs** (`ninho-dados/extratos`, beside the app database; Lucas, 2026-11-30,
  df-8x0m.23.35). The server writes what a person uploads; the pipeline reads them as input (the
  `refazer` job, which the upload asks for), like the edits; the `backup` job zips them with the app database. Moving today's
  `data/extratos` there is df-qut6.1 (the pipeline) and df-qut6.2 (the real files, backed up first).
- **Dependencies.** The product uses the engine only through its public interface, the CLI
  (`engine-interface.md`); the engine never imports the product and has no rule, route or job for
  one product only. "Apply" after an edit stays a job asked of the engine (`refazer`, the daily job without the fetch; df-5exw.13).
- **Without a network** the phone keeps working: it holds a local copy of what it shows and a
  queue of the changes made meanwhile, sent when the network is back. The server stays the only
  writer of the app database (df-8x0m.23.8).
- **One public repository, with walls** (the target; df-8x0m.23.14 builds it). A wall is four
  parts: (1) engine and product in separate folders, each with its own package and version;
  (2) a quality-gate rule that the product uses only the engine's public interface; (3) CI runs
  only the jobs of the part that changed; (4) the engine never imports the product. Today (1) `dataforge`
  (the root `pyproject.toml`) and `ninho` (`ninho/pyproject.toml`, in the package's own folder) are
  two packages with their own version, two wheels from one `uv.lock` (df-8x0m.23.14.8); (2) the
  gate's rule DF007 (df-8x0m.23.14.5); (3) a PR that touches only the product skips the engine's
  jobs, while one that touches the engine still runs the product's, which runs on it
  (df-8x0m.23.14.7); (4) the import-linter contracts in `pyproject.toml` (run by the quality gate):
  `dataforge` and `ninho` do not import each other, and the ninho modules do not import one another. With the walls, the product could move to its own
  repository later. Data, names, local config and keys stay out of the repository.
- **Also decided by Lucas (2026-11-23):** Excel leaves every design, the screens are the only
  report; prod stays on native Windows and the Task Scheduler fires the jobs (WSL cannot be counted
  on to be up); the DataForge UI may shrink, but stays as an admin screen matching what runs; the list
  lives in the same app as finances (open-source code or embedding was acceptable;
  `server-modules.md` chose to build it inside ninho; the calendar became an app of its own on 2026-12-21, df-8j22x); the list is shared by both, and inside finances each person
  sees only their own (Lucas, 2026-12-01; where the owner's mark lives is open, df-8x0m.23.6.8,
  `people-and-visibility.md`).

## How to read them

A contract is the starting plan for a boundary, not a frozen spec (Lucas, 2026-11-24: no waterfall;
changes will come, but there has to be an initial plan). It says in plain words what the two sides
agree on today. When building shows a better way, change the contract in the same change and say
why in its `## Decision` section. A contract is written when its piece is about to be built, not
all of them up front.

## Format of a contract

Front matter like any doc (`topic`, `read_when`, `related_issues`), then five sections:

| Section | Says |
| --- | --- |
| `## What crosses` | The data or the call that goes over the boundary, and its shape. |
| `## Owners` | Who owns each side, and who may write. |
| `## Check` | The test or the quality-gate rule that fails when the contract is broken. A contract without one is not done. |
| `## Left to the implementer` | What is free on purpose. |
| `## Decision` | What Lucas decided, with the date. |

## The contracts

A file exists once its contract is written; a missing file means its bead holds what is known.

| File | Question it answers | Bead | Waits for |
| --- | --- | --- | --- |
| `engine-interface.md` | How does a product ask the engine for a run, follow it, and where may a project live? | df-8x0m.23.2 | |
| `engine-scope.md` | What leaves DataForge, where does each part go, and what do the admin screen and API become? | df-8x0m.23.3 | |
| `published-tables.md` | Which tables does the pipeline publish to the server, where is their schema declared, and who checks it? | df-8x0m.23.4 | (the visibility rule enters later, df-8x0m.23.6) |
| `edits.md` | What is the app database, how does the pipeline read the finance edits, and where do the business rules live? | df-8x0m.23.5 | |
| `people-and-visibility.md` | Who logs in, how, and what does each person see in the data? | df-8x0m.23.6 | (where the owner's mark lives inside finances is open, df-8x0m.23.6.8) |
| `server-modules.md` | What is a module of the server, what is common to all, and is the list built, adapted or embedded? | df-8x0m.23.7 | |
| `mobile-client.md` | Is there one front for phone and PC, what works without a network, and how does the Android phone join the private network? | df-8x0m.23.8 | |
| `operations.md` | How does the server stay on, how does a deploy stop and start it, how do dev and prod differ, and who is told when the pipeline fails? (The backup off this disk is put off: df-8x0m.19.) | df-8x0m.23.9 | |
| `raw-and-sources.md` | How does raw only grow, what is a source, and how does a second one come in? | df-8x0m.23.10 | |
| `calendar.md` | What is an item of the house's calendar and task app, and how do its data, routes and own shell work? | df-8j22x.7 | |
| `migration-order.md` | Which steps lead from today's code to v2, with prod working after each one? | df-8x0m.23.11 | |

Three beads of the same set produce beads, not a file: the walking skeleton that crosses the four
pieces (df-8x0m.23.13, after df-8x0m.23.2, .4 and .5), the triage of the open beads that v2 changes
(df-8x0m.23.12, after df-8x0m.23.3) and the implementation of the repository walls (df-8x0m.23.14,
step 5 of `migration-order.md`).

## First test on a phone (df-8x0m.23.13.7, 2026-11-24)

The skeleton's screen was opened on Lucas's iPhone, over the private network, against prod: he listed
a month, corrected a category and applied, and all three worked. What it took, for `operations.md`
(written since, df-8x0m.23.9) and for `mobile-client.md` (df-8x0m.23.8):

- **Where it ran.** On Windows, from prod's own install (`.venv-prod`, `python -m uvicorn
  ninho.servidor.app:app --host 127.0.0.1 --port 8100`, `NINHO_WORKSPACE` = the prod workspace). Lucas
  chose prod over WSL or a test folder: the server will live there, and a hop through WSL would not
  exist in the product.
- **How the phone reached it.** `tailscale serve --bg 8100` on Windows: HTTPS on the machine's
  tailnet name, tailnet only, proxied to the loopback port. The server never listens on the network,
  so the Windows firewall asks nothing. Serve has to be enabled once for the tailnet, by the account
  owner, on a link the command prints.
- **What the ninho wheel must carry.** Prod installs the wheels and has no checkout: the built screen
  (`ninho/telas/dist`) had to become package data (df-8x0m.23.13.11); it is no longer versioned, so each
  wheel build (deploy, `windows-smoke`) builds it first (df-n8ac.56).
- **What operations still has to answer.** The server was started by hand and does not survive a
  reboot; while it runs from `.venv-prod`, a deploy stops at "prod is busy"; one shared password
  stands in for login (df-8x0m.23.6). Answered since: `operations.md` (df-8x0m.23.66, df-8x0m.23.67)
  and `people-and-visibility.md`.
- **What the client still has to answer.** The screen is a small part of today's Finanças app; the
  gap is listed in df-8x0m.23.19. Only Chromium at iPhone size runs in the browser test (df-dffr).

## The list in prod (df-8x0m.23.20.4, 2026-11-24)

The shopping list, the first module that is not finances, was deployed and served from prod the same
way as the first phone test. What it added, for `operations.md` (df-8x0m.23.9):

- **Where the app database lives.** `NINHO_BANCO` = `<WIN>\ninho-dados\ninho.db`: a folder beside
  `workspaces/` and `.venv-prod`, which no deploy writes, mirrors or deletes. Nothing backed it up then;
  since df-8x0m.23.20.11 the weekly `backup` job zips it (the `banco_app` entry of `ninho/financas/pipeline/connections/connections.yaml::connections`),
  still on the same disk (it stays there until v2 is stable: `operations.md`, df-8x0m.19).
- **A deploy has to stop the ninho server first.** It runs from `.venv-prod`, so `update-prod`
  refuses with "prod is busy"; `dataforge stop` does not know it. It was stopped by process id and
  started again by hand after the deploy, with a new password (the environment of the old process is
  lost with it). The deploy is to do this by itself: `operations.md` (df-8x0m.23.67).
- **Checked on the Windows server after the deploy:** the page, `/api/lista/itens` and the finance
  routes answer 200 with the password and 401 without; `/docs` and `/openapi.json` are gone; one
  item added and deleted.

## People in prod (df-8x0m.23.6.4, 2026-11-24)

Since df-szrn9 (2026-12-14) there is no password: what below speaks of one is how it went then.

Login per person went to prod (`people-and-visibility.md`). What it took, for `operations.md`:

- **A deploy that changes login locks everyone out until the people exist.** The table `pessoas` of
  prod was empty: deploy, then create the people at once.
- **People are created by Lucas at a real Windows console**, never from WSL: the command refuses to
  ask for a password when its input is not a terminal. `$env:NINHO_BANCO` set to
  `<WIN>\ninho-dados\ninho.db`, then `<WIN>\.venv-prod\Scripts\python.exe -m ninho pessoas criar
  <name> --modulos financas,lista` (hers: `--modulos lista`); `... pessoas senha <name>` changes a
  password. No session ever sees a password.
- **The server is started without `NINHO_SENHA`** (it no longer exists) and needs no restart when a
  person is created or a password changed: it reads the table on every request.
- **Checked from Windows:** 401 on every route without a login; the command lists two people, one
  with finances and the list, one with the list only. The two logins in the browser were checked by
  Lucas.

