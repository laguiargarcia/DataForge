---
topic: "Núcleo do servidor"
read_when: "When changing how a person says who they are, sessions, the people of the house, the module check on a route, the /api/financas routes or how the built screen is served"
code:
  - ninho/__init__.py
  - ninho/servidor
status: pronto
---

# Núcleo do servidor

The FastAPI app of the house (`uvicorn ninho.servidor.app:app`). It owns the sessions and the people; each
module brings its own routes and tables (`docs/architecture-v2/server-modules.md`).

## What it does, and what not

- Opens and ends sessions (`POST /api/entrar`, `POST /api/sair`; `ninho/servidor/app.py::abrir_sessao`, `::encerrar_sessao`)
  and answers who is in, with their modules and whether they have the admin mark (`/api/eu`), and the people of the house (`/api/pessoas`, open without a session; `::eu`, `::pessoas_da_casa`). The person of the session changes their own name (`PUT /api/eu/nome`; `::trocar_de_nome`, `ninho/servidor/pessoas.py::renomear`).
- A person may have the admin mark (`ninho/servidor/pessoas.py::definir_admin`, set by `python -m ninho pessoas admin <nome> [--tirar]`); a route only for the admin depends on `ninho/servidor/dependencias.py::exigir_admin` (403 for anyone else). The routes of the accounts' owners use it (`/api/admin/contas`, mounted behind it at `ninho/servidor/app.py:114`; the routes are `ninho/financas/rotas.py::contas_e_donos`, `::marcar_dono`; [finanças](casa.ninho.financasNinho.md)). So does `GET /api/admin/saude` (`ninho/servidor/saude.py`, df-fghwr): the backup job's `backup.json` (beside the pipeline's notices) and the deploy's `deploy.json` (`NINHO_DEPLOY`), as written, each `null` when missing or unreadable; only their known fields leave.
- Gives every module's route the person of the session, the module check and a connection to the
  app database (`ninho/servidor/dependencias.py::entrar`, `::exigir`, `::conexao`).
- Holds the checks of the fields the list, wishlist and calendar modules share (a text; a colour `#rrggbb`, a
  true-or-false mark, a place in the order within ±1 000 000) and their error `Invalido`, which each
  of those modules takes as its own (`ninho/servidor/campos.py`): the modules may not import each other.
- Holds what the modules share to apply once a change the phone sends twice (`ninho/servidor/operacoes.py`,
  df-4x4ht.8; [mobile-client](../architecture-v2/mobile-client.md), "The queue"): `::id_valido` checks an id or
  `op_id` made on the phone (a UUID in 32 hex digits) or makes a new one; `::uma_vez` runs a change and keeps
  `(pessoa, op_id, pedido, feita_em)` in the table the calling module names (`<modulo>_operacoes`, made on first
  use, kept for `::GUARDADA`, 30 days), and the same `op_id` of the same person runs nothing the second time, or
  raises `::Conflito` when it comes with another change (the route answers 409). It runs inside the caller's write
  transaction (`BEGIN IMMEDIATE`) and refuses to run outside one. The calendar uses the id check and the error, and
  keeps its own table, with what each change replaced, to undo it; the list and the wishes use all of it
  (`lista_operacoes`, df-4x4ht.9; `desejos_operacoes`, df-4x4ht.10).
- A text (`ninho/servidor/campos.py::texto`: an item, a title, a note, a list's name and icon) loses the spaces at its ends, has at
  most the characters its field allows, no line break, tab, other control character or half a character (a lone surrogate,
  which SQLite cannot store), and something that can be seen: only zero-width spaces is empty. An emoji's joiner stays.
- Mounts the finance, list, wishlist and calendar routers behind their module (`app.py:113-118`); the finance
  routes and the work behind them are [Finanças](casa.ninho.financasNinho.md).
- Serves the built screens `ninho/telas/dist` (not versioned; built by the deploy and CI) to anyone: ninho's page at `/`, the
  calendar's at `/calendario/` (`/calendario` redirects there), each asked again on every load, as is the service worker that lists the build's files, `/sw.js` (`no-cache`; `ninho/servidor/app.py::tela`).
- Does not create people: only `python -m ninho pessoas` does
  (`ninho/__main__.py:1-7`, documented in `docs/architecture-v2/people-and-visibility.md`).
- Never imports `dataforge` (`ninho/__init__.py:1-2`).

## Rules and invariants

- A module route answers 403 to a person without that module (`ninho/servidor/dependencias.py::exigir`).
  The modules are `financas`, `lista`, `desejos`, `calendario` (`ninho/servidor/pessoas.py::MODULOS`); one written on
  a person that the code no longer has is ignored (`::_pessoa`).
- Without `NINHO_BANCO`, or with its folder missing, every `/api/` route answers 503 (the screen
  still opens, `tests/ninho/test_telas.py::test_a_tela_abre_sem_o_banco_do_app`;
  `ninho/servidor/banco.py::caminho`, `ninho/servidor/dependencias.py::conexao`); the server never
  creates the folder ([ninho.db](casa.bancoNinho.md)). `NINHO_WORKSPACE` must hold a
  `workspace.yaml`, or the finance routes answer 503 (`ninho/financas/rotas.py::workspace_do_ambiente`); with
  `NINHO_FINANCAS_ESTADO` set, also when its `banco_app` is not the file of `NINHO_BANCO`
  ([finanças](casa.ninho.financasNinho.md)).
- No `/docs`, `/redoc` or `/openapi.json`: they would map every route without a session (`ninho/servidor/app.py::app`).
- The access log never keeps a Pluggy item id (`ninho/servidor/app.py::SemItemNoLog`, put on `uvicorn.access` at the start;
  df-qrc49.10): on a phone the bank's login comes back to the screen as `GET /?itemId=<id>`, and the line is logged with the id cut.

The session: `docs/architecture-v2/people-and-visibility.md`, "The session" (the 401 without one and
its missing `WWW-Authenticate`, the person read again on every request, the token kept as its
SHA-256, the 90 days and the renewed cookie even on an error, and a session that opens with a person's
name, with no password). The table of the people: `docs/commands.md`, "People".

## How to run and test

How to run it locally and what each route answers: `docs/commands.md`, "ninho house server".
Tests (fake people `ana` and `beto`, `tests/ninho/conftest.py`):

```bash
pytest tests/ninho/test_login.py tests/ninho/test_sessao.py tests/ninho/test_pessoas.py tests/ninho/test_telas.py
pytest tests/ninho/test_campos.py tests/ninho/test_operacoes.py   # what the modules share
pytest tests/ninho/test_esqueleto.py   # the server end to end on a synthetic run
```

## Known traps

- In prod the running server holds the install: `scripts/prod/deploy.sh` stops it through its task
  before the install and starts it again after, then runs the smoke test (df-8x0m.23.67);
  update-prod run by hand still refuses while it runs (`docs/commands.md`, "Updating prod"; df-5dy3).
- The screen route `/{caminho:path}` is declared last and is a GET: a GET route added after it is never
  reached; other methods still are (`ninho/servidor/app.py::tela`).
- The 200 of a data route needs a real session, so its prod check is done with a real session: the screen opened on the phone or the PC, or the route called with a session cookie
  (`docs/commands.md`, "Updating prod").

## Who it talks to

| Arrow (`arquitetura/`) | Contract |
| --- | --- |
| Screens → here: `/`, `/api/entrar`, `/api/sair`, `/api/eu`, `/api/pessoas` | `docs/architecture-v2/people-and-visibility.md` |
| Here → [Lista](casa.ninho.lista.md), [Desejos](casa.ninho.desejos.md), [Finanças](casa.ninho.financasNinho.md), [calendar](../architecture-v2/calendar.md): mounts their routers | `docs/architecture-v2/server-modules.md` |
| Lista → here: person of the session, connection (`dependencias`), the id made on the phone, the conflict error and the change applied once (`operacoes`) | `docs/architecture-v2/server-modules.md` |
| Desejos → here: person of the session, people of the house, who has the module, connection (`ninho/servidor/dependencias.py::com_modulo`), the id made on the phone, the conflict error and the change applied once (`operacoes`) | `docs/architecture-v2/server-modules.md` |
| Calendar → here: person of the session, who has the module, connection (`dependencias`), the check of a text and its error (`campos`), the id made on the phone and the conflict error (`operacoes`) | `docs/architecture-v2/calendar.md` |
| Finanças → here: person of the session, connection (`dependencias`), the people with finances (`pessoas`), the app database's folder (`banco`) | `docs/architecture-v2/server-modules.md` |
| CLI de pessoas → here: the rules of `pessoas` and the opening of `banco` | `docs/architecture-v2/people-and-visibility.md` |
| Here → [ninho.db](casa.bancoNinho.md): `pessoas`, `sessoes` | `docs/architecture-v2/people-and-visibility.md` |
| Here → screen build `ninho/telas/dist` | none; `ninho/servidor/app.py::tela` |

## Target

Same box as `casaAlvo.servidorAlvo.nucleoAlvo`.
