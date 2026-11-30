---
topic: "Casca do app"
read_when: "When changing the Finanças app's tabs, its data loading or the reload after Apply"
code:
  - workspaces/GetFinance/apps/financas/index.html
  - workspaces/GetFinance/apps/financas/src/App.tsx
  - workspaces/GetFinance/apps/financas/src/main.tsx
status: pronto
---

# Casca do app

The page (`index.html`, which Vite turns into `dist/index.html`), the entry point (`src/main.tsx`
mounts `App` in `StrictMode`) and `App` (`src/App.tsx`).

## What it does, and what not

- The tabs and the chosen tab (`src/App.tsx:20-23`, `:44`).
- Loads six curated tables at once: `report_saude`, `report_saude_categoria`,
  `fact_transaction_classified`, `report_liquidity`, `report_investimentos`, `report_cartao`
  (`src/App.tsx:26-36`); and the edit database by `lerEdicao` (`:63-69`).
- The Resumo tab: month list, previous/next, the chosen category (`src/App.tsx:73-88`), computed by
  [Resumo](casa.frontFinancas.resumoFinancas.md).
- After Apply it reloads both the tables and the edit database (`src/App.tsx:71-72`); after any
  save only the edit database, so the pending strip updates (`:63-69`, `:156-172`).
- It does not draw the other tabs: [Telas](casa.frontFinancas.telasFinancas.md) does.

## Rules and invariants

- States `carregando` / `erro` / `ok` for the tables and for the edits, separately (`src/App.tsx:19-21`).
- Categorias and Transações render only once the edits loaded (`src/App.tsx:170-172`).

## How to run and test

No unit test (df-tlgp); covered by the Playwright e2e ([Front](casa.frontFinancas.md#how-to-run-and-test)).

## Known traps

- A missing table reads as `null`, not an error ([Leitura de tabelas](casa.frontFinancas.tabelasFinancas.md)):
  the Resumo then shows a dash, not a failure (`src/App.tsx:91`).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| dono → Casca: opens the app | none |
| Casca → API: the build's JS and CSS by the app route | [workspace-layout.md](../workspace-layout.md) |
| Casca → Leitura de tabelas, Cliente do backend, Resumo, Telas | none; TS import |
