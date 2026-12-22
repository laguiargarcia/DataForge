---
topic: "Arquivos do workspace: workspace.yaml, jobs, conexões e config"
read_when: "Working on the C4 box casaHoje.pipelineHoje.arquivosWorkspaceHoje, casaAlvo.pipelineAlvo.arquivosWorkspaceAlvo or the code it covers"
code:
  - ninho/financas/pipeline/config
  - ninho/financas/pipeline/connections
  - ninho/financas/pipeline/jobs
  - ninho/financas/pipeline/workspace.yaml
status: pronto
---

# Arquivos do workspace: workspace.yaml, jobs, conexões e config

The files that say what the workspace runs and where its data is. No code runs here; others read them.

| File | Holds |
| --- | --- |
| `workspace.yaml` | name and version (`dataforge/models.py::Workspace`; the old `engine` and `database` fields went in df-kmnai, and a file that still has them loads); its presence is what makes a folder a workspace (`dataforge/compat.py::resolve_workspace`) |
| `jobs/<job>/job.yaml` | tasks, script, params, `depends_on`, retry, schedule; one folder per job ([the job list](casa.pipeline.md)) |
| `connections/connections.yaml` | where raw, cleansed, curated, the findings (`validation`), the pending notices (`avisos`), the statements (`extratos`) and the app database of the house (`banco_app`, where the edits are read from) live (`connections/connections.yaml::connections`) |
| `config/` | institutions, merchant map, and the `edicao/` CSVs of the demo seed; no file names an investment holding (its identity is the pipeline's, its alias an edit) |

## What it does not hold

`triggers/`, `.env` and the real `data/` exist only in prod, outside git; no deploy touches them
(CLAUDE.md, "GetFinance"; df-bsb2.2.6.3). No job.yaml has a `schedule:`: the triggers run the
jobs ([agendador](agendador.md)).

## Rules and invariants

- Every path in `connections.yaml` is relative to the workspace root; `functions.py` finds that root
  by walking up to the folder that holds `connections/connections.yaml`
  (`scripts/functions/functions.py::_workspace_root`).
- `task.script` is relative to `scripts/` (`docs/scripts-conventions.md`).
- The job's comments are the record of why a param has its value (e.g. the `rede` and `fetch` retries,
  `jobs/finance_daily/job.yaml`, df-muzy).
- A job that writes a published table ends with the task `conferir_publicadas`, after the last
  writer of one, which checks every published table ([publicadas](casa.pipeline.publicadas.md), df-8x0m.23.45.2).

## How to run and test

`tests/test_job_wiring.py` (with the check of the published tables in each job) and
`tests/test_finance_daily_dag.py` of the workspace check the jobs;
the path of the app database the backup job zips (the `banco_app` connection, the job's params give none) is pinned by `tests/test_backup.py::test_the_house_app_database_of_prod_has_one_name_the_connection`.

## Known traps

- A config file that exists only in prod works there and breaks the demo, or the other way round:
  that is why no task reads a per-user file under `config/` (the holdings map was retired in df-jppv.8).

## Who it talks to (all read, except Definição)

| From | Arrow | Contract |
| --- | --- | --- |
| DataForge Definição: reads workspace and connections, reads and writes jobs and triggers | `arquitetura/componentes-dataforge.c4::definicaoHoje->arquivosWorkspaceHoje` | `docs/subsystems/compat.md` |
| DataForge compat: finds and lists workspaces through the folder registry (default `workspaces/<name>`) and `workspace.yaml` | `arquitetura/componentes-dataforge.c4::compatHoje->arquivosWorkspaceHoje` | `docs/architecture-v2/engine-interface.md` |
| DataForge API: checks workspace, job, trigger exist | `arquitetura/componentes-dataforge.c4::apiHoje->arquivosWorkspaceHoje` | `docs/subsystems/api.md` |
| functions, raw2cleansed, cleansed2curated, report (seed) | `arquitetura/componentes-pipeline.c4::functionsHoje->arquivosWorkspaceHoje` and the three arrows after it | none (same container) |
| ninho: finds the app database (the edits) and the pending notices file; checks `NINHO_WORKSPACE` is a workspace | `arquitetura/componentes-ninho.c4::financasNinhoHoje->arquivosWorkspaceHoje` | `docs/architecture-v2/edits.md` |

## Target

Same box as `casaAlvo.pipelineAlvo.arquivosWorkspaceAlvo`; only the seed's reading of `config/edicao` leaves the
pipeline (df-8x0m.23.77). The code already lives in `ninho/financas/pipeline`, registered as `GetFinance` in the checkout's folder registry (`workspaces.yaml` at the root, [compat](../subsystems/compat.md); df-8x0m.23.14.3); prod keeps the code in `workspaces/GetFinance`, which the deploy mirrors it into, and since 2026-12-10 its own files in `ninho-dados/financas`, named by prod's registry (df-8x0m.23.14.13.7) (docs/architecture-v2/migration-order.md, "Step 5 on prod").
