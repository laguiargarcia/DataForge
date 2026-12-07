---
topic: "Regras de conferência e extrato"
read_when: "Working on the C4 box casaHoje.pipelineHoje.conferenciasHoje or the code it covers"
code:
  - ninho/financas/pipeline/scripts/report/conferencia_fatura.py
  - ninho/financas/conferencias
  - ninho/financas/pipeline/scripts/report/lancamentos_suspeitos.py
  - ninho/financas/pipeline/scripts/report/veredito_extrato.py
status: pronto
---

# Regras de conferência e extrato

Pure functions (polars, no I/O) that the check tasks of
[cleansed2curated](casa.pipeline.cleansed2curated.md) import. The two the ninho server also imports (to read an
uploaded PDF and to mark an explained difference) are the package `ninho.financas.conferencias`
(`ninho/financas/conferencias/`, df-8x0m.23.14.4); the other three are still flat modules the tasks reach by
`sys.path` (df-8x0m.23.14.4.2). Bare file names below are under `ninho/financas/pipeline/scripts/report/`; paths with a folder are from the workspace root, unless they start with `workspaces/`. Each
module's docstring states its rule in full; read it before changing one.

| Module | Judges | Rule in |
| --- | --- | --- |
| `ninho/financas/conferencias/conferencia_saldo.py` | BANK account: balance change between two snapshots vs the sum of its transactions (df-z4fh.1) | docstring; states `fecha`, `fecha_com_vizinho`, `em_aberto`, `explicado`, `nao_fecha`; `ninho/financas/conferencias/conferencia_saldo.py::TOLERANCIA` |
| `conferencia_fatura.py` | card: each closed bill's total vs its transactions and payments (df-acz4); also `copias_pela_fatura`, the card-copy rule (df-mk25) | docstring, `conferencia_fatura.py::copias_pela_fatura` |
| `lancamentos_suspeitos.py` | marks transactions by named reasons (df-z4fh.2) | `lancamentos_suspeitos.py::MOTIVOS` |
| `ninho/financas/conferencias/extrato.py` | reads the text of the bank's PDF statement into transactions and daily balances (df-z4fh.5) | docstring; `ninho/financas/conferencias/extrato.py::LayoutDesconhecido` |
| `veredito_extrato.py` | pairs every transaction with a statement line, then gives each suspect a verdict (df-z4fh.3) | docstring; `veredito_extrato.py::TOLERANCIA_DIAS`, `::FUSO` |

## What it does, and what not

- Measures and marks only: nothing here changes a transaction (docstrings of `ninho/financas/conferencias/conferencia_saldo.py` and
  `lancamentos_suspeitos.py`). The one exception in effect is `copias_pela_fatura`, whose
  answer `raw2cleansed` uses to drop card copies (the df-mk25 block of `scripts/raw2cleansed/raw2cleansed.py`, at `copies`).
- Reads no file and no PDF: `extrato.ler` takes the page texts (`ninho/financas/conferencias/extrato.py::ler`); the PDF is opened
  by the caller (`scripts/cleansed2curated/cleansed2curated_extrato.py::lido`,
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
  `tests/test_veredito_extrato.py`; the upload side is `tests/ninho/test_extratos.py`.

## Known traps

- Public repo: the bank's name and its statement layout may show (df-mdkf), but every value in an
  example is fake: no account, amount, description or person (memory
  `getfinance-banco-pode-ser-identificado`). How extrato and veredito
  fit: memory `getfinance-extrato-e-veredito-como-funciona`.
- Transaction times come from raw (`ninho/financas/conferencias/conferencia_saldo.py::instantes`): cleansed keeps only the day, and
  without the hour a late transaction falls on the wrong side of a same-day sync
  (the module's docstring).
- A change to a rule changes tables the Finanças screens read (`conferencia_saldo`,
  `lancamentos_suspeitos`): check them served by prod (CLAUDE.md, df-p0pu).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| raw2cleansed → conferencias: imports `conferencia_fatura` | none (same workspace) |
| cleansed2curated → conferencias: imports `extrato` and the checks | none (same workspace) |
| Finanças backend routes → conferencias: import `extrato` | none written; the module move is [edits.md](../architecture-v2/edits.md), "The rules" |
| conferencias → regras: imports `classificacao` | [edits.md](../architecture-v2/edits.md), "The rules" |
