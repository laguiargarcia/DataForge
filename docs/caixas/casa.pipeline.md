---
topic: "Pipeline GetFinance / Pipeline do módulo finanças"
read_when: "Working on the C4 box casaHoje.pipelineHoje, casaAlvo.pipelineAlvo or the code it covers"
code:
  - workspaces/GetFinance
status: pronto
---

# Pipeline GetFinance / Pipeline do módulo finanças

The finance pipeline: the jobs of `workspaces/GetFinance` (`finance_daily`, `finance_demo`,
`extrato`, `reclassificar`, `backup`, each a `jobs/<job>/job.yaml`) and the scripts their tasks
run. DataForge launches each task as its own Python process (`docs/subsystems/engine.md`); the
pipeline owns no server and no scheduler. What the data is and how its tests work: the workspace's
`README.md`. Its own docs: `workspaces/GetFinance/docs/architecture.md` (data flow and layer schemas)
and `workspaces/GetFinance/docs/commands.md` (how to run jobs and scripts).

## What it does, and what not

- Writes the lake (raw, cleansed, curated, paths in `connections/connections.yaml::connections`); it is
  the only writer of it (the target box says so, `arquitetura/alvo.c4`).
- Reads the app's edits from `data/edicao.db` and never writes it from the ETL: it opens it with
  `edicao.abrir_leitura` (`scripts/report/edicao.py::abrir_leitura`; contract `docs/architecture-v2/edits.md`).
  The exception is the `finance_demo` seed (`scripts/report/carga_inicial_edicao.py`).
- Does not schedule itself: the triggers live only in prod, outside git (see
  [arquivosWorkspace](casa.pipeline.arquivosWorkspace.md)). But `finance_daily`'s `job.yaml` in git has
  `schedule: "0 6 * * *"`, which `schedule-sync` would register ([agendador](agendador.md), df-620e).

## Parts

| Box | Doc |
| --- | --- |
| task scripts | [landing](casa.pipeline.landing.md), [synthetic](casa.pipeline.synthetic.md), [raw2cleansed](casa.pipeline.raw2cleansed.md), [cleansed2curated](casa.pipeline.cleansed2curated.md), [report](casa.pipeline.report.md), [validation](casa.pipeline.validation.md), [reprocess](casa.pipeline.reprocess.md), [backup](casa.pipeline.backupDados.md) |
| shared code | [functions](casa.pipeline.functions.md), [regras](casa.pipeline.regras.md), [conferencias](casa.pipeline.conferencias.md) |
| target: published tables | [publicadas](casa.pipeline.publicadas.md) |
| files | [arquivosWorkspace](casa.pipeline.arquivosWorkspace.md), [pastaScripts](casa.pipeline.pastaScripts.md), [achados](casa.pipeline.achados.md), [bin](casa.pipeline.bin.md) |

## Rules and invariants

Paths starting with `scripts/` or `apps/` are relative to `workspaces/GetFinance`; `ninho/` and
`arquitetura/` are relative to the repo.

- A script is flat, top to bottom, and loads `functions.py` by `exec`; `task.script` is relative
  to `scripts/` (both in `docs/scripts-conventions.md`).
- Data checks run before the write they protect: an `impossible` finding stops the task and
  yesterday's data stays; a `suspicious` one is recorded and the write goes on
  (`scripts/functions/functions.py::IMPOSSIBLE`, `scripts/functions/functions.py::SUSPICIOUS`; decided in ADR 0004, df-ahua.3).
- The rule modules in `scripts/report` are loaded by `sys.path`, by the tasks
  (`scripts/raw2cleansed/raw2cleansed.py`), the Finanças backend
  (`apps/financas/backend/main.py`) and ninho (`ninho/financas/regras.py::edicao`).

## How to run and test

`docs/commands.md`, section "GetFinance workspace": `dataforge run GetFinance finance_demo` (synthetic,
no credentials) and `pytest workspaces/GetFinance -m 'not integration'` (CI `tests-getfinance`, and
`tests-getfinance-windows`).

## Known traps

- Each `finance_daily` fetch replaces the raw partition of its UTC day, so a second run in a day
  drops what only the first one saw (CLAUDE.md; target fix df-8x0m.23.10).
- The job-level `retry:` does not reach tasks (df-a16k); `fetch` has its own (`jobs/finance_daily/job.yaml`).

## Who it talks to

| Link | Contract |
| --- | --- |
| DataForge launches each task (`arquitetura/hoje.c4::casaHoje.dataforgeHoje->casaHoje.pipelineHoje`) | `docs/architecture-v2/engine-interface.md` |
| writes the lake (`arquitetura/hoje.c4::casaHoje.pipelineHoje->casaHoje.lagoHoje`) | `docs/architecture-v2/published-tables.md` (what the server reads) |
| reads `edicao.db` (`arquitetura/hoje.c4::casaHoje.pipelineHoje->casaHoje.edicaoHoje`) | `docs/architecture-v2/edits.md` |
| reads the bank statements (`arquitetura/hoje.c4::casaHoje.pipelineHoje->casaHoje.extratosHoje`) | none |
| the backup task copies `ninho.db` weekly, through SQLite's backup API (`arquitetura/componentes-pipeline.c4::casaHoje.pipelineHoje.backupDadosHoje->casaHoje.bancoNinhoHoje`; [backupDados](casa.pipeline.backupDados.md)) | none |
| the backup task writes the weekly zip and deletes the older ones (`arquitetura/componentes-pipeline.c4::casaHoje.pipelineHoje.backupDadosHoje->casaHoje.backupHoje`; [Zips do backup](casa.backup.md)) | none; df-8x0m.23.9 |
| the landing task fetches from Pluggy (`arquitetura/componentes-pipeline.c4::casaHoje.pipelineHoje.landingHoje->pluggyHoje`; target `arquitetura/alvo.c4::casaAlvo.pipelineAlvo->pluggyAlvo`) | `docs/getfinance-pluggy-integration.md` |
| target: fetches from other sources (`arquitetura/alvo.c4::casaAlvo.pipelineAlvo->outrasFontesAlvo`, df-8x0m.23.10; [outrasFontes](outrasFontes.md)) | to be written in df-8x0m.23.10 |
| server and backend import the rules (`arquitetura/hoje.c4::casaHoje.financasHoje->casaHoje.pipelineHoje`, `arquitetura/hoje.c4::casaHoje.ninhoHoje->casaHoje.pipelineHoje`) | `docs/architecture-v2/server-modules.md`, `edits.md` |

## Target

Moves from `workspaces/GetFinance` to `ninho/financas`, and the rules become an importable package
instead of `sys.path` (df-8x0m.23.14).
