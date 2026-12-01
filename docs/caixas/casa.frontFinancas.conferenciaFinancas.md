---
topic: "Conferência"
read_when: "When changing how the Conferência tab orders, groups or labels the balance check and the suspect entries"
code:
  - workspaces/GetFinance/apps/financas/src/conferencia.ts
status: pronto
---

# Conferência

`src/conferencia.ts`: pure functions over the curated tables `conferencia_saldo` and
`lancamentos_suspeitos`, read by `TelaConferencia` (`src/components/TelaConferencia.tsx::carregar`).

## What it does, and what not

- `montarConferencia(linhas, suspeitos)`: notices for a table not computed yet, the current state per
  account, the intervals sorted by state then newest, and the suspects grouped under their interval
  (`src/conferencia.ts::montarConferencia`).
- It does not decide whether an interval closes or what is suspect: those are the pipeline's rules
  (`scripts/report/conferencia_saldo.py`; `bd memories getfinance-conferencia-saldo-armadilhas`).

## Rules and invariants

- A suspect with no interval (card) or of an interval the check lacks goes to `semIntervalo`, never
  vanishes (`src/conferencia.ts::montarConferencia`).
- Only `nao_fecha` and `em_aberto` can be explained (`podeExplicar` in `src/conferencia.ts::montarConferencia`); the backend also takes
  `explicado` to edit it (`backend/main.py::_ESTADOS_SEM_FECHAR`).
- An unknown state shows its raw name and does not count as closing (`src/conferencia.ts::estadoDe`).

## How to run and test

`npm test` (`src/conferencia.test.ts`).

## Known traps

- The instant keeps microseconds from Delta; `Date.parse` needs it cut to milliseconds
  (`src/conferencia.ts::paraMs`).
- An interval that closes shows `-R$ 0,00` when the difference comes as `-0.0` (`brlSinal`,
  `src/resumo.ts::brlSinal`; df-y536 F1).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| Telas → Conferência: builds the tab | none; TS import |
| Conferência → Resumo: money format | none; TS import |
