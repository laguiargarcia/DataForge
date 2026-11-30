---
topic: "Regras de conferência e extrato"
read_when: "Working on the C4 box casaHoje.pipelineHoje.conferenciasHoje or the code it covers"
code:
  - workspaces/GetFinance/scripts/report/conferencia_fatura.py
  - workspaces/GetFinance/scripts/report/conferencia_saldo.py
  - workspaces/GetFinance/scripts/report/extrato.py
  - workspaces/GetFinance/scripts/report/lancamentos_suspeitos.py
  - workspaces/GetFinance/scripts/report/veredito_extrato.py
status: pronto
---

# Regras de conferência e extrato

Pure functions (polars, no I/O) that the check tasks of
[cleansed2curated](casa.pipeline.cleansed2curated.md) load, and that the Finanças backend also
imports to read an uploaded PDF. Bare file names below are under `workspaces/GetFinance/scripts/report/`; paths with a folder are from the workspace root, unless they start with `workspaces/`. Each
module's docstring states its rule in full; read it before changing one.

| Module | Judges | Rule in |
| --- | --- | --- |
| `conferencia_saldo.py` | BANK account: balance change between two snapshots vs the sum of its transactions (df-z4fh.1) | `:1-27`; states `fecha`, `fecha_com_vizinho`, `em_aberto`, `explicado`, `nao_fecha`; `TOLERANCIA` `:37` |
| `conferencia_fatura.py` | card: each closed bill's total vs its transactions and payments (df-acz4); also `copias_pela_fatura`, the card-copy rule (df-mk25) | `:1-31`, `:207` |
| `lancamentos_suspeitos.py` | marks transactions by named reasons (df-z4fh.2) | `MOTIVOS` `:27` |
| `extrato.py` | reads the text of the bank's PDF statement into transactions and daily balances (df-z4fh.5) | `:1-31`; `LayoutDesconhecido` `:65` |
| `veredito_extrato.py` | pairs every transaction with a statement line, then gives each suspect a verdict (df-z4fh.3) | `:1-33`; `TOLERANCIA_DIAS`, `FUSO` `:41-42` |

## What it does, and what not

- Measures and marks only: nothing here changes a transaction (`conferencia_saldo.py:27`,
  `lancamentos_suspeitos.py` header). The one exception in effect is `copias_pela_fatura`, whose
  answer `raw2cleansed` uses to drop card copies (`scripts/raw2cleansed/raw2cleansed.py:292-316`).
- Reads no file and no PDF: `extrato.ler` takes the page texts (`extrato.py:148`); the PDF is opened
  by the caller (`scripts/cleansed2curated/cleansed2curated_extrato.py:28,:55`,
  `workspaces/GetFinance/apps/financas/backend/main.py:293`).
- Classification rules are not here: `conferencia_saldo` and `lancamentos_suspeitos` import
  `eh_aplicacao_automatica` from [regras](casa.pipeline.regras.md) (`conferencia_saldo.py:31`).

## Rules and invariants

- **Balance** (`conferencia_saldo.py:1-27`): between two snapshots of a BANK account, the balance
  change must equal the sum of its transactions in `(de, ate]`, auto-investment moves left out. An
  interval closes within `TOLERANCIA` 1.00 (`:37`, measured on the real data), alone or paired with
  one neighbour; the newest one that does not close is `em_aberto`; an owner's explanation holds only
  while the difference is the marked one.
- **Card** (`conferencia_fatura.py:1-31`): each closed bill's total = previous unpaid balance + its
  transactions, and = the bill payments within `JANELA_PAGAMENTO_DIAS` 10 of its due date; tolerance
  0.01 (`:39`, `:48`). The payment's `billId` is not used: its meaning changed in 03/2026.
- **Statement verdict** (`veredito_extrato.py:1-33`): every transaction, not only the suspects, is
  paired one-to-one with a statement line of the same account and amount, at most `TOLERANCIA_DIAS` 4
  days apart, closest first; a suspect is `FORA_DO_EXTRATO` only when every day its pair could sit is
  inside one covered period.
- All are pure functions with no I/O, and the raw `diferenca` always stays on the row.

## How to run and test

- No task of its own. Tests (pure, fake frames): `tests/test_conferencia_saldo.py`,
  `tests/test_conferencia_fatura.py`, `tests/test_lancamentos_suspeitos.py`, `tests/test_extrato.py`,
  `tests/test_veredito_extrato.py`, and through the backend `tests/test_backend_extratos.py`.

## Known traps

- Public repo: the bank's name and its statement layout may show (df-mdkf), but every value in an
  example is fake: no account, amount, description or person (memory
  `getfinance-banco-pode-ser-identificado`). How extrato and veredito
  fit: memory `getfinance-extrato-e-veredito-como-funciona`.
- Transaction times come from raw (`conferencia_saldo.instantes`): cleansed keeps only the day, and
  without the hour a late transaction falls on the wrong side of a same-day sync
  (`conferencia_saldo.py:9-12`).
- A change to a rule changes tables the Finanças screens read (`conferencia_saldo`,
  `lancamentos_suspeitos`): check them served by prod (CLAUDE.md, df-p0pu).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| raw2cleansed → conferencias: imports `conferencia_fatura` | none (same workspace) |
| cleansed2curated → conferencias: imports `extrato` and the checks | none (same workspace) |
| Finanças backend routes → conferencias: import `extrato` | none written; the module move is [edits.md](../architecture-v2/edits.md), "The rules" |
| conferencias → regras: imports `classificacao` | [edits.md](../architecture-v2/edits.md), "The rules" |
