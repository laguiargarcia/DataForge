---
topic: "Front do app Finanças"
read_when: "When changing the Finanças app's screens, its build, or how it reaches DataForge"
code:
  - workspaces/GetFinance/apps/financas
status: pronto
---

# Front do app Finanças

A React + Vite app (`package.json`), published by DataForge at `/apps/<ws>/financas/` from its
committed `dist/` (`app.yaml`; [workspace-layout.md](../workspace-layout.md), "Web apps").

## What it does, and what not

Tabs Resumo, Conferência, Extratos, Categorias, Transações (`src/App.tsx::TELAS`). It reads curated
tables by DataForge's generic route ([Leitura de tabelas](casa.frontFinancas.tabelasFinancas.md))
and talks to its backend by the proxy ([Cliente do backend](casa.frontFinancas.clienteBackendFinancas.md)).
It holds no finance rule: the numbers come ready from the pipeline; its `.ts` modules only pick,
sort and format.

Parts: [Casca](casa.frontFinancas.cascaFinancas.md), [Telas](casa.frontFinancas.telasFinancas.md),
[Resumo](casa.frontFinancas.resumoFinancas.md), [Conferência](casa.frontFinancas.conferenciaFinancas.md),
[Transações](casa.frontFinancas.transacoesFinancas.md), [Extratos](casa.frontFinancas.extratosFinancas.md).

## Rules and invariants

- Paths are relative to the page (`base: './'`, `vite.config.ts:8`), so the same build works under any
  `/apps/<ws>/financas/`; `npm run dev` proxies the routes (`vite.config.ts:11`).
- `dist/` is committed with every change to `src/`; CI job `app-financas` fails when it differs from
  the build ([commands.md](../commands.md), "Workspace web apps"). Tailwind also scans the committed
  `dist/`, so the output depends on the previous build and that diff can fail with `src/` fine (df-4h48).
- Logic lives in pure functions tested with vitest; there is no component test library
  (`bd memories financas-app-e2e-edicao`; App.tsx has no test, df-tlgp).

## How to run and test

```bash
cd workspaces/GetFinance/apps/financas
npm ci                     # first time in a worktree
npm test                   # vitest, src/*.test.ts
npm run build              # tsc + vite build into dist/ (commit it)
npm run test:e2e           # Playwright, after `dataforge run GetFinance finance_demo` in this worktree
```

The e2e runs `DATAFORGE_BIN`, by default `<worktree>/.venv/bin/dataforge`, and refuses to start without the demo's
`data/raw/SYNTHETIC` (`playwright.config.ts::bin`, `::marca`); its edit block writes the demo's `edicao.db`,
runs `reclassificar` for real and undoes what it created (`bd memories financas-app-e2e-edicao`). CI does not run the e2e: job
`app-financas` runs only `npm test`, the build and the `dist` diff (`.github/workflows/ci.yml::jobs.app-financas`).

## Known traps

- The SYNTHETIC guard has no test of its own (df-nyf9).
- Renovate npm updates fail on the lock (df-vvzi); `npm audit` flags dev dependencies (df-sg41).
- A screen change goes through the whole CI and reinstalls the engine in prod (df-8x0m.13).
- Done only after the prod server served the tables it reads (CLAUDE.md, df-p0pu).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| dono → Front: uses the app (Qt window or browser) | none |
| Front → DataForge API: downloads `dist`, `GET /api/workspaces/<ws>/tables/<t>`, backend by the proxy | [api](../subsystems/api.md), [published-tables.md](../architecture-v2/published-tables.md) |
| apps (DataForge) → Front: reads `app.yaml` and finds `dist` | [workspace-layout.md](../workspace-layout.md) |

Target: the screens move to the finance screen of the phone app (df-8x0m.23.19), and DataForge stops
serving the build and the tables route (df-8x0m.23.62, df-8x0m.23.63); the front is deleted (df-8x0m.23.61).
