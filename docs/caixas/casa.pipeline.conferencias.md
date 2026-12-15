---
topic: "Regras de conferência e extrato"
read_when: "Working on the C4 box casaHoje.pipelineHoje.conferenciasHoje, casaAlvo.pipelineAlvo.conferenciasAlvo or the code it covers"
code:
  - ninho/financas/conferencias
status: pronto
---

# Regras de conferência e extrato

Pure functions (polars, no I/O) that the check tasks of
[cleansed2curated](casa.pipeline.cleansed2curated.md) import: the package `ninho.financas.conferencias` (`ninho/financas/conferencias/`, df-8x0m.23.14.4). The
ninho server imports two of them too, `extrato` to read an uploaded PDF and `conferencia_saldo` to mark an
explained difference. Paths below that start with `scripts/` or `tests/` are from the workspace root. Each
module's docstring states its rule in full; read it before changing one.

| Module | Judges | Rule in |
| --- | --- | --- |
| `ninho/financas/conferencias/conferencia_saldo.py` | BANK account: balance change between two snapshots vs the sum of its transactions (df-z4fh.1); a balance the bank contradicts and its calculated one (df-27rx1) | docstring; states `fecha`, `fecha_com_vizinho`, `em_aberto`, `explicado`, `nao_fecha`; `saldo_contraditorio`, `saldo_calculado`; `ninho/financas/conferencias/conferencia_saldo.py::TOLERANCIA` |
| `ninho/financas/conferencias/conferencia_fatura.py` | card: each closed bill's total vs its transactions and payments (df-acz4); also `copias_pela_fatura`, the card-copy rule for purchases (df-mk25) and bill payments (df-75ol) | docstring, `ninho/financas/conferencias/conferencia_fatura.py::copias_pela_fatura` |
| `ninho/financas/conferencias/lancamentos_suspeitos.py` | marks transactions by named reasons (df-z4fh.2) | `ninho/financas/conferencias/lancamentos_suspeitos.py::MOTIVOS` |
| `ninho/financas/conferencias/extrato.py` | reads the text of the bank's PDF statement into transactions and daily balances (df-z4fh.5), and an OFX statement into transactions and the balance of its last day (`ler_ofx`, df-maqba.2) | docstring; `ninho/financas/conferencias/extrato.py::LayoutDesconhecido` |
| `ninho/financas/conferencias/julgamento.py` | every Pluggy id: alive or out with a reason, by identity groups (twins of a re-created account, a pending replaced, the person's "same as"), the person's "not real" and "is real" on the group (df-5exw.10) and the expired pending (df-5exw.2); raw2cleansed judges every id with `julgar` (df-5exw.4) | docstring; `ninho/financas/conferencias/julgamento.py::JANELA_SUBSTITUICAO`, `::VENCE_DIAS`, `::VENCE_COLETAS` |
| `ninho/financas/conferencias/veredito_extrato.py` | pairs every transaction with a statement line, then gives each suspect a verdict (df-z4fh.3) | docstring; `ninho/financas/conferencias/veredito_extrato.py::TOLERANCIA_DIAS`, `::FUSO` |

## What it does, and what not

- `saldo_calculado` is what `report_liquidity` counts for a balance the bank contradicts
  (`ninho/financas/relatorio/report_lib.py::_saldo_calculado`): the one figure of a screen that a check
  here changes (df-27rx1). The bank's balance stays in `saldo_ate` and in `fact_balance_snapshot`.
- Measures and marks only: nothing here changes a transaction (docstrings of `ninho/financas/conferencias/conferencia_saldo.py` and
  `ninho/financas/conferencias/lancamentos_suspeitos.py`). The exceptions in effect are `copias_pela_fatura`, whose
  answer `raw2cleansed` uses to move card copies out (the df-mk25 block of `scripts/raw2cleansed/raw2cleansed.py`, at `copies`),
  and `julgamento.julgar`, which decides what stays in `cleansed.transactions` and what goes to
  `cleansed.transactions_saidas` (at `saidas`).
- Reads no file and no PDF: `extrato.ler` takes the page texts (`ninho/financas/conferencias/extrato.py::ler`) and `ler_ofx` the text of the OFX; the file is opened
  by the caller (`scripts/raw2cleansed/raw2cleansed_extrato.py::lido`,
  `ninho/financas/extratos.py::_ler_extrato`).
- Classification rules are not here: `conferencia_saldo` and `lancamentos_suspeitos` import
  `eh_aplicacao_automatica` from [regras](casa.pipeline.regras.md).

## Rules and invariants

- The rule of each module is its docstring (balance, card bill, statement verdict); this doc does not
  repeat it.
- All are pure functions with no I/O, and the raw `diferenca` always stays on the row.

## How to run and test

- No task of its own. Tests (pure, fake frames): `tests/test_conferencia_saldo.py`,
  `tests/test_conferencia_fatura.py`, `tests/test_lancamentos_suspeitos.py`, `tests/test_extrato.py`,
  `tests/test_veredito_extrato.py`, `tests/test_julgamento.py`; the upload side is `tests/ninho/test_extratos.py`.

## Known traps

- Public repo: the bank's name and its statement layout may show (df-mdkf), but every value in an
  example is fake: no account, amount, description or person (memory
  `getfinance-banco-pode-ser-identificado`). How extrato and veredito
  fit: memory `getfinance-extrato-e-veredito-como-funciona`.
- Transaction times are cleansed's `instante` (`ninho/financas/conferencias/conferencia_saldo.py::instantes`): without the
  hour a late transaction falls on the wrong side of a same-day sync (the module's docstring). No check reads
  raw/transactions: the fetch columns are cleansed's too (df-5exw.7). Every ISO text of Pluggy is read with
  `ninho/financas/conferencias/conferencia_saldo.py::instante`, whose explicit format does not depend on the
  other values of the column.
- A change to a rule changes tables the Finanças screens read (`conferencia_saldo`,
  `lancamentos_suspeitos`): check them served by prod (CLAUDE.md, df-p0pu).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| raw2cleansed → conferencias: imports `conferencia_fatura`, `julgamento` and `extrato` | none (same workspace) |
| cleansed2curated → conferencias: imports the checks | none (same workspace) |
| Finanças backend routes → conferencias: import `extrato` | none written; the module move is [edits.md](../architecture-v2/edits.md), "The rules" |
| conferencias → regras: imports `classificacao` | [edits.md](../architecture-v2/edits.md), "The rules" |
