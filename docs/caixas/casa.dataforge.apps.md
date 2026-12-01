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

- **Find.** `dataforge/apps.py::discover_apps` and `::load_app` find the valid apps of every
  workspace; what makes an app valid (`app.yaml`, `dist/index.html`, a `backend` that is well formed) and what a bad `icon` does:
  [workspace-layout.md](../workspace-layout.md), "Web apps".
- **Serve.** `/apps/<ws>/<app>/` serves the build and `/apps/<ws>/<app>/api/...` is proxied to the
  backend (`dataforge/api/routers/apps.py::app_file`, `::app_api`); the rules of both, the headers the
  proxy drops and the secret it adds: [api](../subsystems/api.md), the `apps` router and "App
  backend proxy".
- **Run the backend.** `dataforge/app_backends.py::BackendSupervisor` starts one process per app
  (`::_spawn`, under `dataforge/app_backend_host.py::main`), restarts it when its code changed
  (`dataforge/app_backends.py::BackendSupervisor._usable`) and stops it; its command, environment,
  lifetime and log, and why it never outlives the server: [workspace-layout.md](../workspace-layout.md),
  "Writing a backend".
- **Guard.** `dataforge/app_guard.py::AppTokenMiddleware`, which the backend adds; what it refuses
  and why it fails closed: [workspace-layout.md](../workspace-layout.md), "Writing a backend".
- **Shortcut.** `dataforge app --atalho` makes a Windows Desktop `.lnk`; elsewhere it prints the
  command (`dataforge/shortcut.py::create_app_shortcut`, `dataforge/cli.py::_app_shortcut`).
- It does not know what an app does; the Finanças app is `workspaces/GetFinance/apps/financas`.

## Rules and invariants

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
