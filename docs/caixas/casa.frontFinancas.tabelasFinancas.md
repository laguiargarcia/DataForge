---
topic: "Leitura de tabelas"
read_when: "When changing how the Finanças front reads a curated table through DataForge's generic route"
code:
  - workspaces/GetFinance/apps/financas/src/api.ts
status: pronto
---

# Leitura de tabelas

`src/api.ts`: `lerTabela<T>(tabela)` reads one whole curated table by DataForge's generic route.

## What it does, and what not

- The workspace comes from the page URL `/apps/<ws>/`; outside it (dev), from `VITE_WORKSPACE` or
  `GetFinance` (`src/api.ts::endereco`).
- 404 is `null` (table not built yet); another error or a truncated answer throws (`src/api.ts::lerTabela`).
- It does not filter or page: it takes all rows.

## Rules and invariants

- Never shows a partial table: `truncated` is an error (`src/api.ts::lerTabela`).

## How to run and test

`npm test` (`src/api.test.ts`). In prod the route must answer 200 for each table a screen reads
(CLAUDE.md, df-p0pu).

## Known traps

- The route cuts at `limit`, which defaults to 100 000 rows (`dataforge/api/routers/tables.py::_MAX_LIMIT`,
  `::read_table`). Since a truncated answer is an error here, a table past that size (the one that
  grows is `fact_transaction_classified`) breaks what the shell loads at start, the Resumo and
  Transações screens (`src/App.tsx::carregar`), instead of showing part of it; the Conferência reads
  other tables (`src/components/TelaConferencia.tsx::carregar`). df-wb1z.
- The route lives in DataForge, not in the app; the [published-tables](../architecture-v2/published-tables.md)
  contract moves this reading to the server's domain routes.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| Casca, Telas (Conferência) → Leitura de tabelas | none; TS import |
| Leitura de tabelas → API: `GET /api/workspaces/<ws>/tables/<tabela>` | [api](../subsystems/api.md), [published-tables.md](../architecture-v2/published-tables.md) |
