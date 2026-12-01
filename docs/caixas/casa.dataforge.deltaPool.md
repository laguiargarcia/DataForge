---
topic: "Leituras Delta"
read_when: "When a server (the API or an app backend) reads a Delta table, or the gate refuses scan_delta/read_delta"
code:
  - dataforge/delta_pool.py
status: pronto
---

# Leituras Delta

## What it does, and what not

- `read(path, build)` scans the Delta table at `path`, applies `build` (filters, head) and
  collects it, all on a pool of 4 threads that never end (`dataforge/delta_pool.py::read`, `::WORKERS`).
- It exists for long-lived processes only: the API server and the app backends. Pipeline scripts
  run in a short process on their main thread and read Delta directly
  (`dataforge/delta_pool.py:11-12`).
- It does not write, cache or know table names.

## Rules and invariants

- Every Delta read of a server goes through `read`. The gate enforces it: ruff `TID251` bans
  `polars.scan_delta`/`read_delta` in the package (`pyproject.toml::tool.ruff.lint.flake8-tidy-imports.banned-api`) and gate rule
  `DF003` does the same in app backends (`scripts/quality/gate.py::APP_BACKEND`, `::DIRECT_DELTA_READS`, `::_token_rule`; df-vpo3).
- Why (df-5lk8, df-i62p; `bd memories delta-leitura`): on Windows (polars 2.1.0 + deltalake
  1.6.6), a process that imports the `deltalake` module for the first time on a thread that then
  ends dies tens of reads later with an access violation in `deltalake/_internal.pyd`. polars
  imports it on demand inside the first `scan_delta().collect()`, so the thread of the process's
  first Delta read is the one that counts. The request threads of FastAPI/anyio end after
  a few idle seconds, and the prod server died that way 7 times on 2026-11-21. The pool's threads
  live as long as the process, so the first read never happens on a thread that ends.
  Reproduced only on Windows, and only with a table of 2+ commits; Linux never crashed.
  `tests/test_tables_api.py::test_leituras_em_threads_que_terminam_nao_derrubam_o_servidor` is the
  regression (it crashes on Windows without the pool).
- `build` runs on the pool too, so it may call `collect_schema`; its errors reach the caller
  (`dataforge/delta_pool.py::read`).

## How to run and test

`pytest tests/test_tables_api.py tests/test_quality_gate.py`. The crash itself shows only on
Windows prod; the memory `delta-leitura-thread-que-termina-windows` says how to reproduce it.

## Known traps

- ninho cannot import `dataforge`, so it has its own pool (`ninho/financas/leitura.py::_POOL`).
- Upstream: delta-io/delta-rs#4643 (memory above).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| API (generic tables route) → Leituras Delta | none; import (`dataforge/api/routers/tables.py::read_table`) |
| App backend of Finanças → Leituras Delta | none; import (`workspaces/GetFinance/apps/financas/backend/main.py::_tabela`) |

In the target both users leave (the generic route and the app backend), and the box leaves with
them; ninho reads the lake under [published-tables.md](../architecture-v2/published-tables.md).
