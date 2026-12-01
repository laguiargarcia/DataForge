---
topic: "Núcleo do servidor"
read_when: "When changing login, sessions, the people of the house, the module check on a route, the /api/financas routes or how the built screen is served"
code:
  - ninho/__init__.py
  - ninho/servidor
status: pronto
---

# Núcleo do servidor

The FastAPI app of the house (`uvicorn ninho.servidor.app:app`). It owns login and the people; each
module brings its own routes and tables (`docs/architecture-v2/server-modules.md`).

## What it does, and what not

- Opens and ends sessions (`POST /api/entrar`, `POST /api/sair`; `ninho/servidor/app.py:177-196`)
  and answers who is in (`/api/eu`) and the people of the house (`/api/pessoas`; `app.py:159-169`).
- Gives every module's route the person of the session, the module check and a connection to the
  app database (`ninho/servidor/dependencias.py:30-119`).
- Mounts the list and wishlist routers behind their module (`app.py:155-156`) and, for now, holds
  the `/api/financas` routes itself (`app.py:82-152`); the work behind them is
  [Finanças](casa.ninho.financasNinho.md).
- Serves the built screen `ninho/telas/dist` at `/` to anyone (`app.py:199-213`).
- Does not create people or change passwords: only `python -m ninho pessoas` does
  (`ninho/__main__.py:1-7`, documented in `docs/architecture-v2/people-and-visibility.md`).
- Never imports `dataforge` (`ninho/__init__.py:1-2`).

## Rules and invariants

- Every `/api/` route but `entrar` and `sair` answers 401 without a live session, with no `WWW-Authenticate`
  header (`dependencias.py:5-8`, `82-94`); a module route answers 403 to a person without
  that module (`dependencias.py:100-110`). The modules are `financas`, `lista`, `desejos`
  (`ninho/servidor/pessoas.py:19`).
- The person is read again on every request, so a module taken away stops answering at once
  (`dependencias.py:9-10`).
- The table `sessoes` keeps only the SHA-256 of the token; a session lives 90 days from its last
  use and is pushed forward at most once a day (`ninho/servidor/sessoes.py:1-17`, `53-71`). The middleware sends the renewed cookie even on an error
  (`app.py:53-61`).
- Passwords are scrypt hashes with their parameters in the string; an unknown name costs one
  scrypt like a wrong password (`pessoas.py:1-9`, `244-248`). A new password ends every session
  (`pessoas.py:188-198`).
- Without `NINHO_BANCO`, or with its folder missing, every `/api/` route answers 503 (the screen still opens, `tests/ninho/test_telas.py:33`); the server never
  creates the folder (`ninho/servidor/banco.py:1-8`, `20-26`). `NINHO_WORKSPACE` must hold a
  `workspace.yaml`, or the finance routes answer 503 (`app.py:72-79`).
- No `/docs`, `/redoc` or `/openapi.json`: they would map every route without a login (`app.py:46-47`).
- A login body out of shape gets a fixed 422 that never echoes the password (`app.py:64-69`).

The full session contract: `docs/architecture-v2/people-and-visibility.md`, "The session".

## How to run and test

How to run it locally and what each route answers: `docs/commands.md`, "ninho house server".
Tests (fake people `ana` and `beto`, `tests/ninho/conftest.py`):

```bash
pytest tests/ninho/test_login.py tests/ninho/test_sessao.py tests/ninho/test_pessoas.py tests/ninho/test_telas.py
pytest tests/ninho/test_esqueleto.py   # the server end to end on a synthetic run
```

## Known traps

- In prod the running server holds the install: a deploy refuses while it runs, so stop it first
  and start it again after (`docs/commands.md`, "Updating prod"; df-5dy3).
- The screen route `/{caminho:path}` is declared last and is a GET: a GET route added after it is never
  reached; other methods still are (`app.py:199-203`).
- The 200 of a data route needs a real session, so its prod check is done with a real session: the screen opened on the phone or the PC, or the route called with a session cookie
  (`docs/commands.md`, "Updating prod").

## Who it talks to

| Arrow (`arquitetura/`) | Contract |
| --- | --- |
| Screens → here: `/`, `/api/entrar`, `/api/sair`, `/api/eu`, `/api/pessoas`, `/api/financas` | `docs/architecture-v2/people-and-visibility.md` |
| Here → [Lista](casa.ninho.lista.md), [Desejos](casa.ninho.desejos.md), [Finanças](casa.ninho.financasNinho.md): mounts or serves their routes | `docs/architecture-v2/server-modules.md` |
| Lista → here: person of the session, connection (`dependencias`) | `docs/architecture-v2/server-modules.md` |
| Desejos → here: person of the session, people of the house, connection (`dependencias`) | `docs/architecture-v2/server-modules.md` |
| CLI de pessoas → here: the rules of `pessoas` and the opening of `banco` | `docs/architecture-v2/people-and-visibility.md` |
| Here → [ninho.db](casa.bancoNinho.md): `pessoas`, `sessoes` | `docs/architecture-v2/people-and-visibility.md` |
| Here → workspace files: checks `workspace.yaml` | none written; `app.py:72-79` |
| Here → screen build `ninho/telas/dist` | none; `app.py:199-213` |

## Target

Same box as `casaAlvo.servidorAlvo.nucleoAlvo`. Planned: the `/api/financas` routes move to a router
of the finance module, as the list and the wishes already have (today they sit in `app.py`:
`docs/architecture-v2/server-modules.md:12-16`; the target: `arquitetura/componentes-alvo.c4:220`; df-j82u), the agenda router comes in (df-8x0m.23.21), and
`NINHO_WORKSPACE` changes when the workspace moves to `ninho/financas` (df-8x0m.23.14).
