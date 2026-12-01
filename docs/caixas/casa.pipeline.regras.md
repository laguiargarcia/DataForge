---
topic: "Regras de edição e classificação"
read_when: "Working on the C4 box casaHoje.pipelineHoje.regrasHoje, casaAlvo.pipelineAlvo.regrasAlvo or the code it covers"
code:
  - workspaces/GetFinance/scripts/report/classificacao.py
  - workspaces/GetFinance/scripts/report/edicao.py
status: pronto
---

# Regras de edição e classificação

Two flat modules in `scripts/report`, loaded by `sys.path`:

- `classificacao.py`: pure functions that give each live transaction subcategory, category, Tipo and
  side; no I/O (`scripts/report/classificacao.py:1-17`). `classificar` (`:122`), `efeito_da_regra`
  (`:167`) for the edit screen's warning.
- `edicao.py`: the edited tables in SQLite (categories, rules, corrections, explanations) and their
  version (`scripts/report/edicao.py:1-8`, `:24-28`).

## What it does, and what not

- It holds the rules and the edits; it does not apply them to the lake. The ETL classifies on each
  run by importing it (`arquitetura/componentes-pipeline.c4:278`), and after an edit the
  `reclassificar` job runs that again (`jobs/reclassificar/`).
- It touches no Delta table: `classificacao.py` has no I/O, and `edicao.py` only its SQLite file.
- It has no route or screen: the Finanças backend and ninho's finance module call it (below).

## Rules and invariants

- Precedence: the user's correction wins, then the structural `etl_tag`, then the longest matching
  rule (case-insensitive contains, direction gate on the winner), then the side default, then the
  dictionary (`classificacao.py:3-14`).
- The ETL only reads, through `abrir_leitura`: a read-only URI connection; with no file yet, an empty
  in-memory database, creating nothing (`edicao.py:78-91`; df-8x0m.23.13.3). That database has no
  categories, so `classify` then fails (`edicao.py:123-131`; [report](casa.pipeline.report.md)).
- Each write validates, writes and adds 1 to `versao` in one `BEGIN IMMEDIATE` transaction; a refused
  write raises `Recusa` and changes nothing (`edicao.py:155`, `:174-189`).
- A Tipo outside the lists is refused, else a rule would match no row (`edicao.py:208-209`; df-8uck).
- `carga_inicial` fills only empty tables (`edicao.py:134-152`); it runs only in `finance_demo`.

## How to run and test

`pytest workspaces/GetFinance/tests/test_edicao.py workspaces/GetFinance/tests/test_classificacao.py
workspaces/GetFinance/tests/test_classificacao_propriedades.py workspaces/GetFinance/tests/test_backend_edicao.py`; ninho's side: `tests/ninho/test_edicoes.py`.

## Known traps

- `edicao` imports `classificacao` by bare name, so a loader must put `scripts/report` on
  `sys.path` and drop stale copies from `sys.modules` (`ninho/financas/regras.py:18-30`).

## Who it talks to

| From | Arrow | Contract |
| --- | --- | --- |
| cleansed2curated, report, conferencias import them | `arquitetura/componentes-pipeline.c4:278,286,297` | none |
| ninho's finance module loads `edicao` and writes corrections | `arquitetura/componentes-ninho.c4:121` | `docs/architecture-v2/edits.md` |
| Finanças backend routes import them | `arquitetura/componentes-app-financas.c4:253` | `docs/architecture-v2/edits.md` |

## Target

An importable package of the finance module, imported without `sys.path` (df-8x0m.23.14).
