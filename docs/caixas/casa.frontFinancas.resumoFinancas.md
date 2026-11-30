---
topic: "Resumo do mês"
read_when: "When changing the Resumo tab's numbers, the category list of a month or the money and month formats"
code:
  - workspaces/GetFinance/apps/financas/src/resumo.ts
status: pronto
---

# Resumo do mês

`src/resumo.ts`: pure functions over the report tables the [Casca](casa.frontFinancas.cascaFinancas.md)
loads, plus the shared row types and formats.

## What it does, and what not

- `meses`, `rotuloMes` (`src/resumo.ts:71-78`); `brl`, `brlSinal` (BRL, pt-BR; `:66`, `:80-86`).
- `resumirMes(mes, dados)`: Entrou/Saiu/Sobrou from `report_saude`, the card, cash and invested from
  their reports, and the spending categories biggest first with their share and bar width
  (`src/resumo.ts:127-161`).
- Each category's transactions: the same cut as `report_saude_categoria` (cash rows of the month, of
  the type and category; `src/resumo.ts:113-125`).
- It computes no total: every number is a report column; it computes only the shares and bar widths
  (`src/resumo.ts:145-146`).

## Rules and invariants

- The `Entradas` group is left out of the spending list (`src/resumo.ts:59`, `:131-133`).
- A month with no row gives `null`, shown as a dash, never zero (`src/resumo.ts:109-111`, `:153-159`).

## How to run and test

`npm test` (`src/resumo.test.ts`).

## Known traps

- The tests do not tell numeric from default sort order (df-tlgp).
- The Investido card is `report_investimentos.posicao` (`bd memories getfinance-investido-composicao`).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| Casca, Telas, Conferência, Transações → Resumo: types and formats | none; TS import |

Its inputs are tables of the [published-tables](../architecture-v2/published-tables.md) contract.
