---
topic: "Tabelas publicadas"
read_when: "Working on the C4 box casaHoje.pipelineHoje.publicadasHoje or casaAlvo.pipelineAlvo.publicadasAlvo or the code it covers"
code:
  - ninho/financas/publicadas/__init__.py
  - ninho/financas/pipeline/scripts/validation/conferir_publicadas.py
status: pronto
---

# Tabelas publicadas

The named list of the tables the pipeline publishes for the house server, with the schema of each
(columns and polars types), declared once, the function that says where the lake differs from
it, and the task that runs that function at the end of each job that writes a published table. The
rule it implements is the reading contract,
[published-tables.md](../architecture-v2/published-tables.md); read that, not this page, for the
detail. The bead is df-8x0m.23.45; the declaration is its first child, df-8x0m.23.45.1, the task its
second, df-8x0m.23.45.2.

## What it does, and what not

- `ninho/financas/publicadas/__init__.py::PUBLICADAS`: table name to `{column: type}`.
  It started as every curated table `ninho/financas/leitura.py` reads (published-tables.md, "What
  crosses"). `ninho/financas/relatorio/report_lib.py` takes the schema of `report_investimentos_holdings` from it.
- `ninho/financas/publicadas/__init__.py::conferir`: given a `curated` folder and, optionally, the tables to check (all of
  them when left out; only those are opened), one line per difference, naming the table and
  the column: a published table missing, a column the lake has and the declaration does not, a
  declared column the lake lacks, a type changed, a table whose `_delta_log` has no commit (a write
  cut in the middle) or has a file that cannot be read (locked or refused by the system): its own
  line, and the other tables are still compared. Column order does not
  count; a table outside the list is not looked at.
- `ninho/financas/pipeline/scripts/validation/conferir_publicadas.py`, the task `conferir_publicadas`:
  prints each line of `conferir` over the `curated` connection and exits 1 when there is any, so the
  run ends `failed` through `job_failed` and `alert_failure` leaves the failed run's notice. Its
  param `tabelas` (comma-separated, each one in the list, or the task refuses) limits it to the tables
  the job rebuilds; without it, every published table.
- Where it runs: `finance_daily` and `finance_demo` (every published table, after
  `lancamentos_suspeitos`, the last writer of one) and `reclassificar` (all but `fact_transaction`,
  which only the daily job writes, so a difference there waits for the job that fixes it). The job
  `extrato` writes no published table (`extrato*`, `veredito_suspeitos`, `extrato_sem_lancamento`,
  `acerto_por_motivo` are internal) and has no check. The task is skipped when a writer before it did
  not succeed: that failure already fails the run.
- `conferir` reads the schema of each table in the lake, inside `ninho/` and outside `leitura._ler`: the
  pipeline's task calls it, never the server, so its line suppresses DF006 and TID251 with that reason
  (df-8x0m.23.14.4).
- The server side: the quality-gate rule DF006 refuses a ninho read of a table outside the list
  (`docs/quality-gate.md`; it reads the keys of `PUBLICADAS` with `ast`), and
  `tests/ninho/test_publicadas.py` fails when a table of the list is read by no route in the
  synthetic run (df-8x0m.23.45.3).

## Rules and invariants

[published-tables.md](../architecture-v2/published-tables.md): "What crosses" (a table outside the
list is internal and may change freely), "Owners" and "Check" (who writes and owns the list and the
schema, and how a schema change travels: the declaration, the pipeline and the server's route in
the same change).

## How to run and test

`pytest ninho/financas/pipeline/tests/test_publicadas.py` (each kind of difference, for every published
table); `test_conferir_publicadas.py` (the task: its exit, its lines, `tabelas`, and a run with a
column less ending `failed` with the notice); `test_job_wiring.py::test_each_job_that_writes_a_published_table_checks_exactly_those_after_the_last_writer`
(which jobs run the task, after which writers, on which tables);
`test_finance_demo.py::test_the_demo_job_runs_to_the_end_on_a_fresh_copy`, where the task passes on
the synthetic run. The tables are written by
[cleansed2curated](casa.pipeline.cleansed2curated.md) and [report](casa.pipeline.report.md).

## Known traps

- A column added to the declaration together with its writer fails the first run of a job that
  checks the table but does not rebuild it. That is why `reclassificar` lists its tables: a new
  published table it does not write needs no change there, and one it does write is added to
  `tabelas` (the wiring test above says which).
- `ninho/financas/leitura.py::contas` reads `cleansed/accounts`, which is not a curated table and is
  not in the list (df-br03u); the gate's DF006 finding on that line is suppressed with a reason naming the bead.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| report imports the declared schema of `report_investimentos_holdings` (`arquitetura/componentes-pipeline.c4::reportHoje->publicadasHoje`) | none |
| DataForge tasks → publicadas: launches the check at the end of each job (`arquitetura/componentes-pipeline.c4::tasksHoje->publicadasHoje`) | [engine-interface.md](../architecture-v2/engine-interface.md) |
| publicadas → lake: reads the published tables, compares with the schema (`arquitetura/componentes-pipeline.c4::publicadasHoje->lagoHoje`) | [published-tables.md](../architecture-v2/published-tables.md) |
| publicadas → functions: the task loads it by exec for the connections (`arquitetura/componentes-pipeline.c4::publicadasHoje->functionsHoje`) | none |

The target box is tagged `servidoPelaProd` in `arquitetura/componentes-alvo.c4::publicadasAlvo`:
closing its bead needs the prod-served check (CLAUDE.md, df-8x0m.23.42).
