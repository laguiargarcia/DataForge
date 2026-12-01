---
topic: "Backend GetFinance"
read_when: "When changing the Finanças app backend process: how DataForge starts it, what it reads and writes, or its move to the ninho server"
code:
  - workspaces/GetFinance/apps/financas/backend
status: pronto
---

# Backend GetFinance

The Finanças app's own process: a FastAPI app that DataForge starts on demand and proxies
`/apps/<ws>/financas/api/...` to (`app.yaml::backend`, [workspace-layout.md](../workspace-layout.md),
"Writing a backend"). Its routes are the one component, [Rotas](casa.financas.rotasFinancas.md).

## What it does, and what not

- Edits `data/edicao.db` (categories, rules, corrections, explanations), with the validations of the
  pipeline's `edicao.py` (the docstring of `backend/main.py`; `backend/main.py::_gravar`).
- Takes the bank statement PDF, checks it with the pipeline's reader and stores it in the `extratos` connection's folder, `ninho-dados/extratos`
  (`backend/main.py::_guardar_extrato`).
- Asks DataForge's API for the jobs `reclassificar` and `extrato` (`backend/main.py::JOB_APLICAR`, `::JOB_EXTRATO`, `::_pedir`).
- It does not run the pipeline and does not write the lake: the curated and cleansed
  `accounts` are only read (`backend/main.py::_tabela`, `::_guardar_extrato`).

## Rules and invariants

- Answers only calls that came through DataForge: `AppTokenMiddleware`, fail-closed
  (`dataforge/app_guard.py::AppTokenMiddleware`; installed on `backend/main.py::app`).
- Lives only as long as the DataForge server that started it, and must not read stdin (df-xy7c).
- Reads Delta only through `dataforge.delta_pool.read` (`backend/main.py::_tabela`; df-5lk8, gate rule
  DF003, df-vpo3).
- Imports the pipeline's code from `scripts/report` by `sys.path`, no copy (`backend/main.py:34-38`).

## How to run and test

DataForge starts it at the first `/apps/<ws>/financas/api/` call; by hand it refuses everything
(no token). Tests: `pytest workspaces/GetFinance/tests/test_backend_edicao.py
workspaces/GetFinance/tests/test_backend_extratos.py` (fake data, CI job `tests-getfinance`).

## Known traps

- Coupled both ways with DataForge (it imports `dataforge.*`; DataForge starts and proxies it): the
  pain in ADR 0006 that the target removes.
- A second writer of `edicao.db` besides the ninho server ([edits.md](../architecture-v2/edits.md)).

## Who it talks to

See [Rotas](casa.financas.rotasFinancas.md#who-it-talks-to); every arrow leaves from there.

Target: it leaves. What it does moves to the finance module of the ninho server (df-8x0m.23.19), and
DataForge stops hosting apps (df-8x0m.23.62); the backend is deleted, not moved (df-8x0m.23.61).
