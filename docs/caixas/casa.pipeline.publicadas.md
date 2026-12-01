---
topic: "Tabelas publicadas"
read_when: "Working on the C4 box casaAlvo.pipelineAlvo.publicadasAlvo or the code it covers"
code: []
status: pronto
---

# Tabelas publicadas

**Target only: there is no code yet.** The bead that builds it is df-8x0m.23.45 (open, `vol:3`, to
be split first). The rule it implements is the reading contract,
[published-tables.md](../architecture-v2/published-tables.md); read that, not this page, for the
detail.

## What it will be

- A named list of the tables the pipeline publishes for the house server, starting as every table
  a Finanças screen or its backend reads today (published-tables.md, "What crosses").
- The schema of each one (columns and types), declared once, in the finance module.
- A task at the end of every job that writes a published table (today `finance_daily`,
  `reclassificar` and `extrato`, which rewrites the three `extrato` tables) that compares the tables with the declared schema and fails the run when they
  differ (published-tables.md, "Check").
- A quality-gate rule refusing a server route that reads a table outside the list (same bead).

## Rules and invariants

From [published-tables.md](../architecture-v2/published-tables.md), "Owners" and "Check":
- The pipeline is the only writer of the lake and owns the list and the schema; the server only
  reads, and never an internal table.
- A schema change goes into the declaration, the pipeline and the server's route in the same change.
- A table outside the list is internal and may change freely.

## Today

No list and no schema exist: a renamed column shows up when a screen breaks
(published-tables.md, first paragraph). The tables are written by
[cleansed2curated](casa.pipeline.cleansed2curated.md) and [report](casa.pipeline.report.md).

## How to run and test

Nothing to run yet (df-8x0m.23.45).

## Known traps

- Until the check exists, a renamed or dropped column breaks a screen, not a run. The one route
  already on the target path (`GET /api/financas/transacoes`) fails the read when a column it hands
  out is missing (`COLUNAS` in `ninho/financas/leitura.py`), but no test pins that by name yet
  (published-tables.md, "Covered by").

## Who it will talk to

| Arrow | Contract |
| --- | --- |
| DataForge tasks → publicadas: launches the check at the end of each job | [engine-interface.md](../architecture-v2/engine-interface.md) |
| publicadas → lake: reads the published tables, compares with the schema | [published-tables.md](../architecture-v2/published-tables.md) |

The box is tagged `servidoPelaProd` in `arquitetura/componentes-alvo.c4:367`: closing its bead needs
the prod-served check (CLAUDE.md, df-8x0m.23.42).
