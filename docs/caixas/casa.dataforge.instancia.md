---
topic: "Instância e presença"
read_when: "When the server does not start, another program or DataForge holds the port, dataforge stop refuses, or the server stops by itself"
code:
  - dataforge/instance.py
  - dataforge/presence.py
status: pronto
---

# Instância e presença

## What it does, and what not

- **Who owns the port.** `probe` asks `GET /health` and answers `NONE`, `OURS`, `OTHER_PROGRAM`,
  `OTHER_HOME` or `OTHER_VERSION`
  (`dataforge/instance.py::Probe`, `::probe`). Ours means the same
  `DATAFORGE_HOME` and the same code fingerprint, a sha256 over the relative path, size and `mtime_ns` of
  each `.py` of the package, not their content, so a reinstall or a `touch` reads as another version
  (`dataforge/instance.py::code_fingerprint`, `::probe`).
- **Start it.** `ensure_server` returns the port of our DataForge or starts
  `python -m dataforge background` detached, under a file lock so two callers start one
  (`dataforge/instance.py::ensure_server`). `spawn_detached` is also the launcher of `run --detach`
  (`dataforge/instance.py::spawn_detached`).
- **When to stop.** The server stops itself when no window is open and no server job runs for
  `DATAFORGE_GRACE_SECONDS` (default 60) (`dataforge/instance.py::grace_seconds`, `::should_auto_shutdown`); jobs are counted by
  `begin_server_job`/`end_server_job` (`::begin_server_job`, `::end_server_job`). `request_shutdown` calls the handler the host
  process set (`::request_shutdown`, `::set_shutdown_handler`).
- **Presence.** Each window (admin or app) beats every 30 s; one silent for 120 s counts as closed
  (`dataforge/presence.py::HEARTBEAT_SECONDS`, `::EXPIRY_SECONDS`). In memory only, with the clock passed in (`::PresenceRegistry`).
- It does not serve HTTP: the routes are `dataforge/api/routers/instance.py`.

## Rules and invariants

- A stranger on the port is never POSTed to; only an older DataForge of the same home may still be
  stopped (`dataforge/cli.py::stop`).
- `dataforge stop` asks `POST /api/instance/shutdown`, which answers 409 while a job runs inside
  the server, unless `--force` (`dataforge/api/routers/instance.py::shutdown`). It counts only jobs
  of the server (`server_jobs`): a `dataforge run` or `scheduled-run` in another process is not
  seen, so check `job_runs` before stopping prod ([commands.md](../commands.md), "Prod is busy").

## How to run and test

`pytest tests/test_instance.py tests/test_presence.py tests/test_gui_presence_client.py`.
`dataforge stop` stops what runs on the port.

## Known traps

- Closing the app window leaves the background process up for the grace period (60 s; about 3 min
  if the window died without saying goodbye, `dataforge/presence.py::EXPIRY_SECONDS`). A deploy in that time says
  "prod is busy" (`bd memories deploy-prod-busy`; df-u6st).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| Instância → API (`GET /health`) | none in `docs/architecture-v2/` |
| Instância → CLI (starts `dataforge background`) | none; process |
| Instância → Motor (runlock while starting) | none; file lock |
| Instância → compat (port, home, logs) | [compat](../subsystems/compat.md) |
| CLI, API, GUI, segundo plano, motor, apps → Instância | none; Python import |

Target: the registry also counts app windows, which leave: it then counts admin windows only (df-8x0m.23.62).
