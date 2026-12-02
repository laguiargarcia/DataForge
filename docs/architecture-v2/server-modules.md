---
topic: Server-modules contract (what a module of the ninho house server is, what all modules share, how list and calendar are made)
read_when: Adding a module to ninho (list, calendar, a fourth one), moving the finance routes, deciding where a module's tables, routes or screen go, or asking whether list and calendar are built or adopted
related_issues: [df-8x0m.23.7, df-8x0m.23.20, df-8x0m.23.21, df-8x0m.23]
code:
  - ninho
status: pronto
---

# Server-modules contract: house server ↔ its modules

A starting plan, not a frozen spec (see `README.md`). Today ninho has three modules. Finances has
its routes in the server file itself (`ninho/servidor/app.py`) and its edits in the finance
workspace's `data/edicao.db`. The shopping list (`ninho/lista`, df-8x0m.23.20) and the wish list
(`ninho/desejos`) already follow this contract: each is a folder with its own `APIRouter`
(`/api/lista/`, `/api/desejos/`) that the server mounts behind the check that the person has the
module. The calendar follows in the same mould (df-8x0m.23.21).

## What crosses

A module is one folder, `ninho/<modulo>/`, and gives the server three things:

| Thing | Shape |
| --- | --- |
| Routes | One FastAPI `APIRouter`, every path under `/api/<modulo>/`. The server mounts it and puts the login (a live session, `ninho/servidor/dependencias.py::entrar`) in front; the module never checks who is calling. |
| Tables | Its own tables in the app database, named with the module's prefix. The module creates them on first use. No module reads or writes another module's tables. |
| Screen | One folder in the front, `ninho/telas/src/<modulo>/`, and one entry in the list of modules that the bottom bar shows. |

What the server gives every module: the login and the check that the person has the module, the
person who is calling (the name is shown as "who added it"), the connection to the app
database, the people of the house (id and name, for a module that marks data as someone's:
`people-and-visibility.md`), and the built screen.

The app database of ninho is one SQLite file, named by the environment variable `NINHO_BANCO`. The
finance edits stay in the workspace's `data/edicao.db` until the workspace moves into
`ninho/financas` (df-8x0m.23.14); every other module uses `NINHO_BANCO`, and finances keeps there the one
table of the statement PDFs it was sent (`financas_extratos_enviados`: who sent which file).

Only finances uses the lake and asks the engine for a job. A module that needs neither (the list)
has no pipeline at all.

## Owners

- The server owns login, people, the app database file and the screen's shell (the navigation).
- Each module owns its tables, its routes and its screen folder, and nothing outside them.
- Target: nobody but the server process writes to `NINHO_BANCO`. Today the people CLI
  (`python -m ninho pessoas`, `ninho/__main__.py`) opens the database directly, without the server,
  to create people, change passwords and modules and end sessions (the model draws
  `pessoasCliHoje -> bancoNinhoHoje`).

## Check

- `lint-imports` (`pyproject.toml`): ninho does not import dataforge, and the modules do not import
  one another (an import-linter `independence` contract over `ninho.financas`, `ninho.lista` and
  `ninho.desejos`; each new module joins that list).
- Each module has its route tests in `tests/ninho/` (`test_lista.py`, `test_desejos.py`; finances
  in `test_edicoes.py`, `test_leitura.py` and `test_aplicar.py`), including "401 without a
  session" for every route.
- The browser test (`ninho/telas/e2e`) opens each module from the bottom bar.

## Left to the implementer

The schema of a module's tables, the names inside its folder, how the front keeps which module is
open, and whether the rules of a module sit in one file or several. Moving the finance routes out of
`app.py` into their own router is free to happen whenever finances is next touched.

## Decision

Lucas, 2026-11-24:

- **Built by us, inside ninho.** List and calendar are our own modules (tables, routes, screen, same
  login), not KitchenOwl or Grocy beside it: that is the only way they are really "in the same app".
- **List first, calendar after**, in the same mould.
- **List and calendar are fully shared.** No private item or event. Who sees what is a finance
  question only (there, each person sees only their own: `people-and-visibility.md`).
- **The list starts thin:** add an item, mark it bought, delete it, clear the bought ones.
- **The calendar starts inside the app only**, without Google (2026-11-23).
- Each person logs in with their own password (`people-and-visibility.md`); the server knows who
  is calling from the session.

Still open: what the thin calendar has (df-8x0m.23.21), and working without a network
(`mobile-client.md`, df-8x0m.23.8: list and calendar are the first candidates for the phone's queue).
