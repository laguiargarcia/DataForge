---
topic: "Tabelas publicadas"
read_when: "Working on the C4 box casaHoje.pipelineHoje.publicadasHoje or casaAlvo.pipelineAlvo.publicadasAlvo or the code it covers"
code:
  - workspaces/GetFinance/scripts/report/publicadas.py
status: pronto
---

# Tabelas publicadas

The named list of the tables the pipeline publishes for the house server, with the schema of each
(columns and polars types), declared once, and the function that says where the lake differs from
it. The rule it implements is the reading contract,
[published-tables.md](../architecture-v2/published-tables.md); read that, not this page, for the
detail. The bead is df-8x0m.23.45; the declaration is its first child, df-8x0m.23.45.1.

## What it does, and what not

- `workspaces/GetFinance/scripts/report/publicadas.py::PUBLICADAS`: table name to `{column: type}`.
  It started as every curated table `ninho/financas/leitura.py` reads (published-tables.md, "What
  crosses"). `report_lib.py` takes the schema of `report_investimentos_holdings` from it.
- `publicadas.py::conferir`: given a `curated` folder, one line per difference, naming the table and
  the column: a published table missing, a column the lake has and the declaration does not, a
  declared column the lake lacks, a type changed. Column order does not count; a table outside the
  list is not looked at.
- Not yet: the task at the end of each job that writes a published table (`finance_daily`,
  `reclassificar`, `extrato`, `finance_demo`) and fails the run on a difference (df-8x0m.23.45.2);
  the quality-gate rule refusing a server route that reads a table outside the list
  (df-8x0m.23.45.3).

## Rules and invariants

[published-tables.md](../architecture-v2/published-tables.md): "What crosses" (a table outside the
list is internal and may change freely), "Owners" and "Check" (who writes and owns the list and the
schema, and how a schema change travels: the declaration, the pipeline and the server's route in
the same change).

## How to run and test

`pytest workspaces/GetFinance/tests/test_publicadas.py` (each kind of difference, for every published
table); `test_finance_demo.py::test_the_demo_job_runs_to_the_end_on_a_fresh_copy` checks that the
synthetic run writes every published table as declared. The tables are written by
[cleansed2curated](casa.pipeline.cleansed2curated.md) and [report](casa.pipeline.report.md).

## Known traps

- Until the task of df-8x0m.23.45.2 runs, a renamed or dropped column breaks a screen, not a run:
  only the demo test above catches it, on synthetic data.
- `ninho/financas/leitura.py::contas` reads `cleansed/accounts`, which is not a curated table and is
  not in the list (df-br03u).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| report imports the declared schema of `report_investimentos_holdings` (`arquitetura/componentes-pipeline.c4::reportHoje->publicadasHoje`) | none |
| target: DataForge tasks → publicadas: launches the check at the end of each job | [engine-interface.md](../architecture-v2/engine-interface.md) |
| target: publicadas → lake: reads the published tables, compares with the schema | [published-tables.md](../architecture-v2/published-tables.md) |

The target box is tagged `servidoPelaProd` in `arquitetura/componentes-alvo.c4::publicadasAlvo`:
closing its bead needs the prod-served check (CLAUDE.md, df-8x0m.23.42).
