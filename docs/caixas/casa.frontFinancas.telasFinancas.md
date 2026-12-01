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
  (`src/components/TelaConferencia.tsx::carregar`) and draws `CartaoConferencia`, `ListaIntervalos`,
  `CartaoIntervalo` (explain / undo, `src/components/CartaoIntervalo.tsx::Explicacao`), `ListaSuspeitos`, `SeloEstado`.
- Extratos: `TelaExtratos` (upload, list, polls the job, `src/components/TelaExtratos.tsx::TelaExtratos`).
- Categorias: `TelaCategorias` on `TabelaEditavel` (create, edit, delete with confirm,
  `src/components/TabelaEditavel.tsx::TabelaEditavel`).
- Transações: `TelaTransacoes` (filters, correction; confirms before overriding an automatic mark,
  `src/components/TelaTransacoes.tsx::TelaTransacoes`; shows at most `src/transacoes.ts::LIMITE_LINHAS`).
- `FaixaPendencia`: the "edits not applied" strip with Apply, polling the run
  (`src/components/FaixaPendencia.tsx::FaixaPendencia`); `FalhaCarga`.

## Rules and invariants

- After a save a screen calls `onMudou`, and the [Casca](casa.frontFinancas.cascaFinancas.md) rereads
  (`src/App.tsx::App`).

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
