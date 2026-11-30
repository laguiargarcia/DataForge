---
topic: "Telas"
read_when: "When changing a React component of the Finanças app (cards, Conferência, Extratos, Categorias, Transações, the pending strip)"
code:
  - workspaces/GetFinance/apps/financas/src/components
status: pronto
---

# Telas

`src/components/`: the React components. Logic stays in the pure `.ts` modules; the components hold
state, call them and draw.

## What it does, and what not

- Resumo: `CartaoResumo`, `ListaCategorias`, `CartaoDetalhe`.
- Conferência: `TelaConferencia` reads `conferencia_saldo` and `lancamentos_suspeitos`
  (`src/components/TelaConferencia.tsx:14-15`) and draws `CartaoConferencia`, `ListaIntervalos`,
  `CartaoIntervalo` (explain / undo, `src/components/CartaoIntervalo.tsx:3`), `ListaSuspeitos`, `SeloEstado`.
- Extratos: `TelaExtratos` (upload, list, polls the job, `src/components/TelaExtratos.tsx:39`).
- Categorias: `TelaCategorias` on `TabelaEditavel` (create, edit, delete with confirm,
  `src/components/TabelaEditavel.tsx:57`).
- Transações: `TelaTransacoes` (filters, correction; confirms before overriding an automatic mark,
  `src/components/TelaTransacoes.tsx:31`; shows at most `LIMITE_LINHAS`, `:92`).
- `FaixaPendencia`: the "edits not applied" strip with Apply, polling the run
  (`src/components/FaixaPendencia.tsx:37`); `FalhaCarga`.

## Rules and invariants

- After a save a screen calls `onMudou`, and the [Casca](casa.frontFinancas.cascaFinancas.md) rereads
  (`src/App.tsx:167-172`).

## How to run and test

No component tests (`bd memories financas-app-e2e-edicao`); only the Playwright e2e covers them, run by hand and not in CI, with
reference screenshots in `e2e/referencia/` ([Front](casa.frontFinancas.md#how-to-run-and-test)).

## Known traps

- An expected 409/422 in the e2e must be listed in `permitidos`, or the console guard fails it
  (`bd memories financas-app-e2e-edicao`).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| Casca → Telas | none; TS import |
| Telas → Leitura de tabelas (Conferência), Cliente (edits, Apply), Extratos, Conferência, Resumo, Transações | none; TS import |
