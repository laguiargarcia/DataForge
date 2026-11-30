---
topic: "Hospedagem de apps"
read_when: "When an app of a workspace does not open, its backend does not start or stop, the proxy or token refuses a call, or when changing the desktop shortcut"
code:
  - dataforge/api/routers/apps.py
  - dataforge/app_backend_host.py
  - dataforge/app_backends.py
  - dataforge/app_guard.py
  - dataforge/apps.py
  - dataforge/shortcut.py
status: pronto
---

# Hospedagem de apps

## What it does, and what not

- **Find.** An app is `workspaces/<ws>/apps/<name>/` with an `app.yaml` and a `dist/index.html`;
  `backend` must look like `module:object` or the app is skipped (`dataforge/apps.py:70-121`).
- **Serve.** `/apps/<ws>/<app>/` serves the build with `no-cache`, refusing unsafe paths, and
  `/apps/<ws>/<app>/api/...` is proxied to the backend (`dataforge/api/routers/apps.py:34-158`).
- **Run the backend.** `BackendSupervisor` starts one process per app,
  `python -m dataforge.app_backend_host <module:obj> <port>` (`dataforge/app_backends.py:135`),
  on a free port with a fresh secret, restarts it when its code changes (checked on a proxied call, at most once every 3 s; no timer, `:170-174`), and stops it when all its
  windows closed or after 900 s idle (`dataforge/app_backends.py:26-30`, `:140-245`).
  `app_backend_host` runs the backend and ends it when the parent's stdin closes
  (`dataforge/app_backend_host.py:18-46`).
- **Guard.** `AppTokenMiddleware` refuses any call without the secret header (403, or close 1008
  on a websocket), and refuses everything when the secret is missing: fail closed
  (`dataforge/app_guard.py:1-41`).
- **Shortcut.** `dataforge app --atalho` makes a Windows Desktop `.lnk`; elsewhere it prints the
  command (`dataforge/shortcut.py:74`, `dataforge/cli.py:666-694`).
- It does not know what an app does; the Finanças app is `workspaces/GetFinance/apps/financas`.

## Rules and invariants

- The proxy strips the token header from the request and hop-by-hop headers both ways
  (`dataforge/api/routers/apps.py:58-63`) and adds the secret it got from `supervisor.target`
  (`dataforge/api/routers/apps.py:116`, `:126`).
- The backend gets the API address in `DATAFORGE_API` (`dataforge/app_backends.py:127`).
- Backends stop with the server: the API lifespan calls `supervisor.stop_all`
  (`dataforge/api/__init__.py:107`, `dataforge/gui/background.py:101-104`).
- An app backend reads Delta through [Leituras Delta](casa.dataforge.deltaPool.md) (gate `DF003`).

## How to run and test

```bash
dataforge serve          # prints each app's URL
pytest tests/test_apps.py tests/test_apps_proxy.py tests/test_apps_static.py \
  tests/test_app_backends.py tests/test_app_guard.py tests/test_shortcut.py
```

## Known traps

- An orphan `-m uvicorn backend.main` whose server died is a leftover of an old release and may be
  stopped by hand (`bd memories deploy-prod-busy`).
- The desktop shortcuts and what each opens: `bd memories app-financas-atalho`.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| Apps → rotasFinancas (starts/stops the backend, token) | none in `docs/architecture-v2/` |
| Apps → frontFinancas (reads `app.yaml`, finds `dist`) | none |
| rotasFinancas → Apps (imports `app_guard`) | none; import |
| CLI, API, GUI, segundo plano → Apps | none; Python import |
| Apps → instância (presence), definição (yamlio), compat | [compat](../subsystems/compat.md) |

Target: the box leaves; DataForge hosts no app (decided in ADR 0006; `docs/architecture-v2/README.md`).
