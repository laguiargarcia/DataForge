---
topic: "Pipeline GetFinance / Pipeline do módulo finanças"
read_when: "Working on the C4 box casaHoje.pipelineHoje, casaAlvo.pipelineAlvo or the code it covers"
code:
  - ninho/financas/pipeline
  - ninho/financas/regras
  - ninho/financas/conferencias
  - ninho/financas/relatorio
  - ninho/financas/publicadas
status: pronto
---

# Pipeline GetFinance / Pipeline do módulo finanças

The finance pipeline: the jobs of `ninho/financas/pipeline` (`finance_daily`, `finance_demo`,
`refazer`, `coleta`, `backup`, each a `jobs/<job>/job.yaml`) and the scripts their tasks
run. DataForge launches each task as its own Python process (`docs/subsystems/engine.md`); the
pipeline owns no server and no scheduler. What the data is and how its tests work: the workspace's
`README.md`. Its own docs: `ninho/financas/pipeline/docs/architecture.md` (data flow and layer schemas)
and `ninho/financas/pipeline/docs/commands.md` (how to run jobs and scripts).

## What it does, and what not

- Writes the lake (raw, cleansed, curated, paths in `connections/connections.yaml::connections`); it is
  the only writer of it (the target box says so, `arquitetura/alvo.c4`).
- Reads the app's edits from the app database (the `banco_app` connection) and never writes them from the ETL: it opens the file with
  `edicao.abrir_leitura` (`ninho/financas/regras/edicao.py::abrir_leitura`; contract `docs/architecture-v2/edits.md`).
  The exception is the `finance_demo` seed (`scripts/report/carga_inicial_edicao.py`).
- Does not schedule itself: the triggers live only in prod, outside git (see
  [arquivosWorkspace](casa.pipeline.arquivosWorkspace.md)). No `job.yaml` has a `schedule:`, so
  `schedule-sync` registers nothing for it ([agendador](agendador.md)).

## Parts

| Box | Doc |
| --- | --- |
| task scripts | [landing](casa.pipeline.landing.md), [synthetic](casa.pipeline.synthetic.md), [raw2cleansed](casa.pipeline.raw2cleansed.md), [cleansed2curated](casa.pipeline.cleansed2curated.md), [report](casa.pipeline.report.md), [validation](casa.pipeline.validation.md), [backup](casa.pipeline.backupDados.md) |
| shared code | [functions](casa.pipeline.functions.md), [regras](casa.pipeline.regras.md), [conferencias](casa.pipeline.conferencias.md) |
| published tables (the list, its schema and the check at the end of each job that writes one) | [publicadas](casa.pipeline.publicadas.md) |
| files | [arquivosWorkspace](casa.pipeline.arquivosWorkspace.md), [pastaScripts](casa.pipeline.pastaScripts.md), [achados](casa.pipeline.achados.md) |

## Rules and invariants

Paths starting with `scripts/` or `apps/` are relative to `ninho/financas/pipeline`; `ninho/` and
`arquitetura/` are relative to the repo.

- A script is flat, top to bottom, and loads `functions.py` by `exec`; `task.script` is relative
  to `scripts/` (both in `docs/scripts-conventions.md`).
- Data checks run before the write they protect: an `impossible` finding stops the task and
  yesterday's data stays; a `suspicious` one is recorded and the write goes on
  (`scripts/functions/functions.py::IMPOSSIBLE`, `::SUSPICIOUS`; decided in ADR 0004, df-ahua.3).
- The rules the server also uses are packages beside the workspace, imported by name by the tasks and
  by ninho: `ninho/financas/regras` (`classificacao`, `edicao`, `itens`) and `ninho/financas/conferencias`
  (`conferencia_saldo`, `extrato`). The ones only the tasks use are packages there too: the other checks
  of `ninho/financas/conferencias`, the report library `ninho/financas/relatorio` and the published list
  `ninho/financas/publicadas` (df-8x0m.23.14.4). No script puts a folder on `sys.path`. A task runs with
  the Python that has ninho installed (prod: the ninho wheel in `.venv-prod`).

## How to run and test

`docs/commands.md`, section "GetFinance workspace": `dataforge run GetFinance finance_demo` (synthetic,
no credentials) and `pytest ninho/financas/pipeline -m 'not integration'` (CI `tests-getfinance`, and
`tests-getfinance-windows`).

## Known traps

- A second `finance_daily` run in a UTC day is a new file of that day's raw partition, under its own
  `ingested_at` (df-8x0m.23.78; [landing](casa.pipeline.landing.md)): a reader by day picks the day's last
  fetch. Days before df-5exw.1 with two runs hold their union merged by `id` (df-fs58).
- The job-level `retry:` does not reach tasks (df-a16k); `fetch` has its own (`jobs/finance_daily/job.yaml`).

## Who it talks to

| Link | Contract |
| --- | --- |
| DataForge launches each task (`arquitetura/hoje.c4::dataforgeHoje->pipelineHoje`) | `docs/architecture-v2/engine-interface.md` |
| writes the lake (`arquitetura/hoje.c4::pipelineHoje->lagoHoje`) | `docs/architecture-v2/published-tables.md` (what the server reads) |
| reads the edits in `ninho.db` (`arquitetura/hoje.c4::pipelineHoje->bancoNinhoHoje`) | `docs/architecture-v2/edits.md` |
| reads the bank statements, and keeps the ones the bank sent by e-mail (`arquitetura/hoje.c4::pipelineHoje->extratosHoje`, [Caixa de e-mail](email.md)) | none |
| the backup task copies `ninho.db` weekly, through SQLite's backup API (`arquitetura/componentes-pipeline.c4::backupDadosHoje->bancoNinhoHoje`; [backupDados](casa.pipeline.backupDados.md)) | none |
| the backup task writes the weekly zip and deletes the older ones (`arquitetura/componentes-pipeline.c4::backupDadosHoje->backupHoje`; [Zips do backup](casa.backup.md)) | none; df-8x0m.19 |
| the landing task fetches from Pluggy (`arquitetura/componentes-pipeline.c4::landingHoje->pluggyHoje`; target `arquitetura/alvo.c4::pipelineAlvo->pluggyAlvo`) | `docs/getfinance-pluggy-integration.md` |
| target: fetches from other sources (`arquitetura/alvo.c4::pipelineAlvo->outrasFontesAlvo`, to build in df-lxdb; [outrasFontes](outrasFontes.md)) | [raw-and-sources.md](../architecture-v2/raw-and-sources.md) |
| the server imports the rules (`arquitetura/hoje.c4::ninhoHoje->pipelineHoje`) | `docs/architecture-v2/server-modules.md`, `edits.md` |

## Target

The code is already in its target folder, `ninho/financas/pipeline` (df-8x0m.23.14.3), and the modules its
scripts share are packages of `ninho.financas`, imported by name (df-8x0m.23.14.4).
