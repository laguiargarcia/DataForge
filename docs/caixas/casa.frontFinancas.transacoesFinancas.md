---
topic: "Transações"
read_when: "When changing the Transações tab's search, filters or the state of a manual correction"
code:
  - workspaces/GetFinance/apps/financas/src/transacoes.ts
status: pronto
---

# Transações

`src/transacoes.ts`: pure functions of the Transações tab, over `fact_transaction_classified` and the
corrections of `GET /edicao`.

## What it does, and what not

- `filtrar`: month, category and a search that ignores case and accents over description and merchant;
  newest first, ties by id (`src/transacoes.ts::filtrar`).
- `estadoCorrecao`: none, applied, to apply, or undone-to-apply, comparing the edit database with the
  curated that has not been reclassified yet (`src/transacoes.ts::estadoCorrecao`).
- `orfas`: corrections whose transaction is no longer in the data (`src/transacoes.ts::orfas`).
- It does not save: `TelaTransacoes` calls the [Cliente](casa.frontFinancas.clienteBackendFinancas.md).

## Rules and invariants

- A correction on a row marked automatically (investment, card payment) asks first, since it
  overrides that mark after Apply (`src/transacoes.ts::textoConfirmacao`); `aplicacao_automatica` is not one of
  those marks yet (df-xaoq).
- The list shows at most `LIMITE_LINHAS` rows (`src/transacoes.ts::LIMITE_LINHAS`).

## How to run and test

`npm test` (`src/transacoes.test.ts`).

## Known traps

- `marcacaoAutomatica` does not know `aplicacao_automatica`, so correcting such a row asks no
  confirmation (`src/transacoes.ts::marcacaoAutomatica`, df-xaoq).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| Telas, Extratos → Transações | none; TS import |
| Transações → Resumo (row type, month label), Cliente (correction type) | none; TS import |
