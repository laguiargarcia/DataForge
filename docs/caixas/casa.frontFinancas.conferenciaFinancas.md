---
topic: "Conferência"
read_when: "When changing how the Conferência tab orders, groups or labels the balance check and the suspect entries"
code:
  - workspaces/GetFinance/apps/financas/src/conferencia.ts
status: pronto
---

# Conferência

`src/conferencia.ts`: pure functions over the curated tables `conferencia_saldo` and
`lancamentos_suspeitos`, read by `TelaConferencia` (`src/components/TelaConferencia.tsx:14-15`).

## What it does, and what not

- `montarConferencia(linhas, suspeitos)`: notices for a table not computed yet, the current state per
  account, the intervals sorted by state then newest, and the suspects grouped under their interval
  (`src/conferencia.ts:169-211`).
- It does not decide whether an interval closes or what is suspect: those are the pipeline's rules
  (`scripts/report/conferencia_saldo.py`; `bd memories getfinance-conferencia-saldo-armadilhas`).

## Rules and invariants

- A suspect with no interval (card) or of an interval the check lacks goes to `semIntervalo`, never
  vanishes (`src/conferencia.ts:181-185`).
- Only `nao_fecha` and `em_aberto` can be explained (`src/conferencia.ts:207`); the backend also takes
  `explicado` to edit it (`backend/main.py:207`).
- An unknown state shows its raw name and does not count as closing (`src/conferencia.ts:103`).

## How to run and test

`npm test` (`src/conferencia.test.ts`).

## Known traps

- The instant keeps microseconds from Delta; `Date.parse` needs it cut to milliseconds
  (`src/conferencia.ts:94`).
- An interval that closes shows `-R$ 0,00` when the difference comes as `-0.0` (`brlSinal`,
  `src/resumo.ts:84-86`; df-y536 F1).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| Telas → Conferência: builds the tab | none; TS import |
| Conferência → Resumo: money format | none; TS import |
