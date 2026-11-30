---
topic: "Leituras Delta"
read_when: "Working on the C4 box casaHoje.dataforgeHoje.deltaPoolHoje, casaAlvo.dataforgeAlvo.deltaPoolAlvo or the code it covers"
code:
  - dataforge/delta_pool.py
status: pronto
---

# Leituras Delta

## What it does, and what not

- `read(path, build)` scans the Delta table at `path`, applies `build` (filters, head) and
  collects it, all on a pool of 4 threads that never end (`dataforge/delta_pool.py:18-29`).
- It exists for long-lived processes only: the API server and the app backends. Pipeline scripts
  run in a short process on their main thread and read Delta directly
  (`dataforge/delta_pool.py:9-10`).
- It does not write, cache or know table names.

## Rules and invariants

- Every Delta read of a server goes through `read`. The gate enforces it: ruff `TID251` bans
  `polars.scan_delta`/`read_delta` in the package (`pyproject.toml:120-121`) and gate rule
  `DF003` does the same in app backends (`scripts/quality/gate.py:56-58`, `:279`).
- Why: on Windows, deltalake imported first on a thread that later ends crashes the process with
  an access violation tens of reads later (df-5lk8; `bd memories delta-leitura`).
- `build` runs on the pool too, so it may call `collect_schema`; its errors reach the caller
  (`dataforge/delta_pool.py:25-28`).

## How to run and test

`pytest tests/test_tables_api.py tests/test_quality_gate.py`. The crash itself shows only on
Windows prod; the memory `delta-leitura-thread-que-termina-windows` says how to reproduce it.

## Known traps

- ninho cannot import `dataforge`, so it has its own pool (`ninho/financas/leitura.py:42`).
- Upstream: delta-io/delta-rs#4643 (memory above).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| API (generic tables route) → Leituras Delta | none; import (`dataforge/api/routers/tables.py:9`) |
| App backend of Finanças → Leituras Delta | none; import (`workspaces/GetFinance/apps/financas/backend/main.py:31`) |

In the target both users leave (the generic route and the app backend), and the box leaves with
them; ninho reads the lake under [published-tables.md](../architecture-v2/published-tables.md).
