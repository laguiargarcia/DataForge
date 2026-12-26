---
topic: Server-modules contract (what a module of the ninho house server is, what all modules share, why the calendar is not one of the ninho's screens)
read_when: Adding a module to ninho, moving the finance routes, deciding where a module's tables, routes or screen go, or asking where the calendar went (ninho_calendario)
related_issues: [df-8x0m.23.7, df-8x0m.23.20, df-8j22x, df-8x0m.23]
code:
  - ninho
status: pronto
---

# Server-modules contract: house server ↔ its modules

A starting plan, not a frozen spec (see `README.md`). Today ninho has four modules, and each is a
folder with its own `APIRouter` that the server mounts behind the check that the person has the
module: finances (`ninho/financas/rotas.py`, `/api/financas/`, plus `/api/admin/contas` mounted
behind the admin mark; df-j82u), the shopping list (`ninho/lista`, `/api/lista/`, df-8x0m.23.20),
the wish list (`ninho/desejos`, `/api/desejos/`) and the calendar (`ninho/calendario`, `/api/calendario/`,
df-8j22x.16; [calendar.md](calendar.md)). Finances keeps its edits in tables of the app
database too, found by the workspace's `banco_app` connection ([edits.md](edits.md), "Where the edits are").
The server also has one router of its own behind the admin mark, `GET /api/admin/saude`
(`ninho/servidor/saude.py`, df-fghwr): how the last backup and deploy went, read from files.

## What crosses

A module is one folder, `ninho/<modulo>/`, and gives the server three things:

| Thing | Shape |
| --- | --- |
| Routes | One FastAPI `APIRouter`, every path under `/api/<modulo>/`. The server mounts it and puts the session (a live one, `ninho/servidor/dependencias.py::entrar`) in front; the module never checks who is calling. |
| Tables | Its own tables in the app database, named with the module's prefix. The module creates them on first use, and migrates them there too: once, in one write transaction, never losing a row of the prod database (the wishlist's lists, `ninho/desejos/desejos.py::_migrar`). No module reads or writes another module's tables. |
| Screen | One folder in the front, `ninho/telas/src/<modulo>/`, and one entry in the list of modules that the bottom bar shows, or a part of an entry that joins several (`de`: the Listas join `lista` and `desejos`, df-75a62). The calendar has no entry: its screens are an app of their own, at `/calendario/`. |

A module whose screen queues changes without a network (`mobile-client.md`) also accepts an item id
made on the phone, writes only the fields a change names, and keeps the `op_id`s it applied so a
change sent twice is applied once. The server has this once for all of them
(`ninho/servidor/operacoes.py`: `::id_valido`, `::uma_vez`, `::Conflito`); each module calls it inside its own
write transaction and names its own table, `<modulo>_operacoes`
([Núcleo do servidor](../caixas/casa.ninho.servidor.md)).

What the server gives every module: the session and the check that the person has the module, the
person who is calling (the name is shown as "who added it"), the connection to the app
database, the people of the house (id and name, for a module that marks data as someone's:
`people-and-visibility.md`), and the built screen.

The app database of ninho is one SQLite file, named by the environment variable `NINHO_BANCO`. The
finance edits are tables of it since 2026-12-07 (with the module's prefix, `financas_`, since df-oh8va), and finances also keeps there the
table of the statement files (PDF or OFX) it was sent (`financas_extratos_enviados`: who sent which file) and the split of an
expense between two people (`financas_divisoes`, df-rzldh.2), neither of which the pipeline reads, and the
Pluggy items the house connected (`financas_itens`, df-qrc49.2: `edits.md`, "The Pluggy items of the house").

Only finances uses the lake and asks the engine for a job. A module that needs neither (the list)
has no pipeline at all.

## Owners

- The server owns the sessions, people, the app database file and the screen's shell (the navigation).
- Each module owns its tables, its routes and its screen folder, and nothing outside them.
- Target: nobody but the server process writes to `NINHO_BANCO`. Today the people CLI
  (`python -m ninho pessoas`, `ninho/__main__.py`) opens the database directly, without the server,
  to create people, change modules and end sessions (the model draws
  `pessoasCliHoje -> bancoNinhoHoje`).

## Check

- `lint-imports` (`pyproject.toml`): ninho does not import dataforge, and the modules do not import
  one another (an import-linter `independence` contract over `ninho.financas`, `ninho.lista`,
  `ninho.desejos` and `ninho.calendario`; each new module joins that list).
- `tests/ninho/test_modulos_amarrados.py`: the modules of `pessoas.MODULOS` are the same as those of
  that contract, of the bottom bar's `MODULOS` in `ninho/telas/src/App.tsx` (an entry with `de` counts as the modules it joins), of the packages under
  `ninho/` and of the screen folders under `ninho/telas/src/`; a new module missing from one of them
  fails naming the place (df-ecs5f.2). The calendar has to be out of the bar (`tests/ninho/test_modulos_amarrados.py::FORA_DA_BARRA`).
- Each module has its route tests in `tests/ninho/` (`test_lista.py`, `test_desejos.py`, `test_calendario.py`; finances
  in `test_edicoes.py`, `test_leitura.py` and `test_aplicar.py`).
- `tests/ninho/test_rotas_protegidas.py` walks every `/api` route the app registers: a module's
  route answers 401 without a session and 403 to a person who has every module but that one, an
  `/api/admin/` route 403 to a person without the admin mark, and a route outside both fails the
  test until it is listed there with what it asks for (df-ecs5f.1). A new module's router is
  covered once its name is in `pessoas.MODULOS`.
- The browser test (`ninho/telas/e2e`) opens each module from the bottom bar.

## Left to the implementer

The schema of a module's tables, the names inside its folder, how the front keeps which module is
open, and whether the rules of a module sit in one file or several.

## Decision

Lucas, 2026-11-24:

- **Built by us, inside ninho.** The list is our own module (tables, routes, screen, same
  login), not KitchenOwl or Grocy beside it: that is the only way it is really "in the same app".
- **The list is fully shared.** No private item. Who sees what is a finance
  question only (there, each person sees only their own: `people-and-visibility.md`).
- **The list starts thin:** add an item, mark it bought, delete it, clear the bought ones.
- Each person says who they are with one touch on their name, with no password (`people-and-visibility.md`); the server knows who
  is calling from the session.

Working without a network is decided in `mobile-client.md`: the shopping list and the wishes queue
their changes, finances are read-only without a network.

Lucas, 2026-12-21 (df-8j22x.1): **the calendar leaves ninho.** The house gets a calendar of its own that
is also a task app (appointments, to-dos, plans), in a separate app, `ninho_calendario`: same repository,
same server and same login, its own shell. The read-only agenda module over Google Calendar
(2026-12-10, df-8x0m.23.21) was deleted; ninho will only show the calendar, and for now shows nothing of
it. It is a module of this server like the others, `calendario`, whose screens are in another shell, at
`/calendario/`, instead of the bottom bar. Its data, routes, shell and what comes last (Google) are in
[calendar.md](calendar.md).
