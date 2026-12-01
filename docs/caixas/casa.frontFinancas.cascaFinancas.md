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

- The tabs and the chosen tab (`src/App.tsx::TELAS`, `::App`).
- Loads the curated tables of the Resumo at once (`src/App.tsx::carregar`; which ones:
  [published-tables.md](../architecture-v2/published-tables.md)); and the edit database by `lerEdicao`
  (`lerBanco` in `::App`).
- The Resumo tab: month list, previous/next, the chosen category (`src/App.tsx::App`), computed by
  [Resumo](casa.frontFinancas.resumoFinancas.md).
- After Apply it reloads both the tables and the edit database (`atualizado` in `src/App.tsx::App`); after
  a save in Conferência, Categorias or Transações only the edit database, so the pending strip updates
  (their `onMudou={lerBanco}`); after an upload in Extratos, the tables (`onMudou={abrir}`).
- It does not draw the other tabs: [Telas](casa.frontFinancas.telasFinancas.md) does.

## Rules and invariants

- States `carregando` / `erro` / `ok` for the tables and for the edits, separately (`src/App.tsx::Estado`, `::EstadoEdicao`).
- Categorias and Transações render only once the edits loaded (`edicao &&` in `src/App.tsx::App`).

## How to run and test

No unit test (df-tlgp); only the Playwright e2e covers it, and it runs by hand, not in CI
([Front](casa.frontFinancas.md#how-to-run-and-test)).

## Known traps

- A missing table reads as `null`, not an error ([Leitura de tabelas](casa.frontFinancas.tabelasFinancas.md)):
  the Resumo then shows a dash, not a failure (`semDados` in `src/App.tsx::App`).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| dono → Casca: opens the app | none |
| Casca → API: the build's JS and CSS by the app route | [workspace-layout.md](../workspace-layout.md) |
| Casca → Leitura de tabelas, Cliente do backend, Resumo, Telas | none; TS import |
