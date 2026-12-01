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
  side; no I/O (its docstring). `scripts/report/classificacao.py::classificar`, and `scripts/report/classificacao.py::efeito_da_regra`
  for the edit screen's warning.
- `edicao.py`: the edited tables in SQLite (categories, rules, corrections, explanations) and their
  version (its docstring; `scripts/report/edicao.py::T_CATEGORIAS` and the table names after it).

## What it does, and what not

- It holds the rules and the edits; it does not apply them to the lake. The ETL classifies on each
  run by importing it (`arquitetura/componentes-pipeline.c4::casaHoje.pipelineHoje.cleansed2curatedHoje->casaHoje.pipelineHoje.regrasHoje`), and after an edit the
  `reclassificar` job runs that again (`jobs/reclassificar/`).
- It touches no Delta table: `classificacao.py` has no I/O, and `edicao.py` only its SQLite file.
- It has no route or screen: the Finanças backend and ninho's finance module call it (below).

## Rules and invariants

- Precedence (the user's correction wins, then `etl_tag`, then the rules): the docstring of
  `classificacao.py`.
- The ETL only reads, through `scripts/report/edicao.py::abrir_leitura` (df-8x0m.23.13.3; the contract is
  [edits.md](../architecture-v2/edits.md)). With no file yet it reads an empty database, which has no
  categories, so `classify` then fails (`scripts/report/edicao.py::ler_tabelas`; [report](casa.pipeline.report.md)).
- Each write validates, writes and adds 1 to `versao` in one `BEGIN IMMEDIATE` transaction; a refused
  write raises `Recusa` and changes nothing (`scripts/report/edicao.py::Recusa`, `scripts/report/edicao.py::_gravacao`).
- A Tipo outside the lists is refused, else a rule would match no row (`scripts/report/edicao.py::salvar_categoria`; df-8uck).
- `carga_inicial` fills only empty tables (`scripts/report/edicao.py::carga_inicial`); it runs only in `finance_demo`.

## How to run and test

`pytest workspaces/GetFinance/tests/test_edicao.py workspaces/GetFinance/tests/test_classificacao.py
workspaces/GetFinance/tests/test_classificacao_propriedades.py workspaces/GetFinance/tests/test_backend_edicao.py`; ninho's side: `tests/ninho/test_edicoes.py`.

## Known traps

- `edicao` imports `classificacao` by bare name, so a loader must put `scripts/report` on
  `sys.path` and drop stale copies from `sys.modules` (`ninho/financas/regras.py::edicao`).

## Who it talks to

| From | Arrow | Contract |
| --- | --- | --- |
| cleansed2curated, report, conferencias import them | `arquitetura/componentes-pipeline.c4::casaHoje.pipelineHoje.cleansed2curatedHoje->casaHoje.pipelineHoje.regrasHoje`, `arquitetura/componentes-pipeline.c4::casaHoje.pipelineHoje.reportHoje->casaHoje.pipelineHoje.regrasHoje`, `arquitetura/componentes-pipeline.c4::casaHoje.pipelineHoje.conferenciasHoje->casaHoje.pipelineHoje.regrasHoje` | none |
| ninho's finance module loads `edicao` and writes corrections | `arquitetura/componentes-ninho.c4::casaHoje.ninhoHoje.financasNinhoHoje->casaHoje.pipelineHoje.regrasHoje` | `docs/architecture-v2/edits.md` |
| Finanças backend routes import them | `arquitetura/componentes-app-financas.c4::casaHoje.financasHoje.rotasFinancasHoje->casaHoje.pipelineHoje.regrasHoje` | `docs/architecture-v2/edits.md` |

## Target

An importable package of the finance module, imported without `sys.path` (df-8x0m.23.14).
