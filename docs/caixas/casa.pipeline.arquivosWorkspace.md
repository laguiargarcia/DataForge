---
topic: "Arquivos do workspace: workspace.yaml, jobs, conexões e config"
read_when: "Working on the C4 box casaHoje.pipelineHoje.arquivosWorkspaceHoje, casaAlvo.pipelineAlvo.arquivosWorkspaceAlvo or the code it covers"
code:
  - workspaces/GetFinance/config
  - workspaces/GetFinance/connections
  - workspaces/GetFinance/jobs
  - workspaces/GetFinance/workspace.yaml
status: pronto
---

# Arquivos do workspace: workspace.yaml, jobs, conexões e config

The files that say what the workspace runs and where its data is. No code runs here; others read them.

| File | Holds |
| --- | --- |
| `workspace.yaml` | name, and two vestigial fields (`engine: duckdb`, `database: sqlite`) that nothing uses: only `dataforge validate` prints the engine (`dataforge/cli.py:55`); nothing uses DuckDB (df-kmnai) (`workspaces/GetFinance/workspace.yaml:1-4`); its presence is what makes a folder a workspace (`dataforge/compat.py:140`) |
| `jobs/<job>/job.yaml` | tasks, script, params, `depends_on`, retry, schedule; five jobs: `backup`, `extrato`, `finance_daily`, `finance_demo`, `reclassificar` |
| `connections/connections.yaml` | where raw, cleansed, curated, `edicao.db`, the findings (`validation`) and the statements (`extratos`) live (`connections/connections.yaml:1-24`) |
| `config/` | institutions, merchant map, synthetic investments, `investments.example.yaml`, and the `edicao/` CSVs of the demo seed |

## What it does not hold

`triggers/`, `.env`, the real `data/` and `config/investments.yaml` exist only in prod, outside git;
no deploy touches them (CLAUDE.md, "GetFinance"; df-bsb2.2.6.3). The `schedule:` of a job.yaml is in
git, though, and `schedule-sync` would register it beside the triggers ([agendador](agendador.md), df-620e).

## Rules and invariants

- Every path in `connections.yaml` is relative to the workspace root; `functions.py` finds that root
  by walking up to the folder that holds `connections/connections.yaml`
  (`scripts/functions/functions.py:188-213`).
- `task.script` is relative to `scripts/` (`docs/scripts-conventions.md`).
- The job's comments are the record of why a param has its value (e.g. `fetch` retry,
  `jobs/finance_daily/job.yaml`, df-muzy).

## How to run and test

`tests/test_job_wiring.py` and `tests/test_finance_daily_dag.py` of the workspace check the jobs;
the backup job's `ninho` path is pinned by `tests/test_backup.py:134`.

## Known traps

- `config/investments.yaml` is the owner's own map and exists only in prod: the demo passes
  `config/investments.synthetic.yaml` instead (`jobs/finance_demo/job.yaml:86`, `:92`). A change that
  reads the real file works in prod and breaks the demo, or the other way round.

## Who it talks to (all read, except Definição)

| From | Arrow | Contract |
| --- | --- | --- |
| DataForge Definição: reads workspace and connections, reads and writes jobs and triggers | `arquitetura/componentes-dataforge.c4:150` | `docs/subsystems/compat.md` |
| DataForge compat: finds and lists workspaces by `workspace.yaml` | `arquitetura/componentes-dataforge.c4:155` | `docs/architecture-v2/engine-interface.md` |
| DataForge API: checks workspace, job, trigger exist | `arquitetura/componentes-dataforge.c4:160` | `docs/subsystems/api.md` |
| functions, raw2cleansed, cleansed2curated, report (seed) | `arquitetura/componentes-pipeline.c4:433-451` | none (same container) |
| ninho: finds `edicao.db`; checks `NINHO_WORKSPACE` is a workspace | `arquitetura/componentes-ninho.c4:127,132` | `docs/architecture-v2/edits.md` |
| Finanças backend: finds lake, `edicao.db`, statements | `arquitetura/componentes-app-financas.c4:265` | none |

## Target

Moves to `ninho/financas` with the module; DataForge finds the folder through a registry (df-7cyk).
