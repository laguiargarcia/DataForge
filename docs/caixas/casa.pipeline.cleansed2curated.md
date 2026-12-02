---
topic: "cleansed2curated"
read_when: "Working on the C4 box casaHoje.pipelineHoje.cleansed2curatedHoje, casaAlvo.pipelineAlvo.cleansed2curatedAlvo or the code it covers"
code:
  - workspaces/GetFinance/scripts/cleansed2curated
status: pronto
---

# cleansed2curated

The tasks that build the curated layer (Delta) of `finance_daily` and `finance_demo`: dimensions,
facts and the checks. Paths below are under `workspaces/GetFinance/`; the task order and every data
dependency are commented in `jobs/finance_daily/job.yaml::tasks`.

Each task names its script (under `scripts/cleansed2curated/`) in the job's `tasks`, which is
where to look up the script that writes a table; what each curated table holds:
`docs/architecture.md` of the workspace, "curated".

## What it does, and what not

- The check tasks are thin: the rules are pure functions in [conferencias](casa.pipeline.conferencias.md).
  They only measure or mark; none changes a transaction (header of each check script, e.g.
  `scripts/cleansed2curated/cleansed2curated_conferencia_fatura.py`).
- Classification and the app's report tables are not here ([report](casa.pipeline.report.md)).
- Accounts and investments read `config/institutions.yaml` and `config/investments.yaml`
  (`cleansed2curated_accounts.py::config_path`, `cleansed2curated_investments.py::investments_config_path`); the demo passes
  `config/investments.synthetic.yaml` (`jobs/finance_demo/job.yaml`). `config/investments.yaml`
  exists only in prod.

## Rules and invariants

- **Curated is rebuilt every run** (`scripts/functions/functions.py::write_delta_overwrite`),
  so it needs no reprocess (the comment over `scripts/reprocess.py::ROUTING`). The one exception accumulates:
  `fact_investment_position` merges by `holding_uuid, snapshot_date` (`fact_investment_position.py`)
  and is never dropped (the code comment says a past position has no source, but the raw
  daily `investments` partitions hold it, `landing/landing2raw.py::all_investments`). No code rebuilds
  it from them (df-0xtw): `reprocess.py` does not, the backup leaves it out (df-nuyz), and losing it
  loses that history. `dim_investment` is overwritten like the rest, but the identity of a holding
  that `config/investments.yaml` does not name is read back from the last run's table
  (`cleansed2curated_investments.py::previous`, df-bl6n): without it the identity is derived again.
- **Check before write** with `validate()` (decided in ADR 0004): an impossible finding fails the task and
  every task downstream of it in the data chain is skipped, so their curated tables keep yesterday's;
  `calendar` and the check tasks whose edges accept `skipped` (`extrato`, `conferencia_fatura`) still
  run when their own inputs succeeded (the comment over the data checks in `jobs/finance_daily/job.yaml`).
- One curated writer at a time, through `depends_on` edges, several only for serialization
  (header comment of `jobs/finance_daily/job.yaml`).
- `conferencia_saldo` reads the explained differences from `data/edicao.db` read-only
  (`cleansed2curated_conferencia_saldo.py::explicacoes`, df-y26v), governed by
  [edits.md](../architecture-v2/edits.md).

## How to run and test

- In the jobs; `conferencia_saldo` and `lancamentos_suspeitos` also run in `reclassificar`
  (`jobs/reclassificar/job.yaml`), `extrato` in its own job `extrato`, followed there by
  `veredito_suspeitos` (`jobs/extrato/job.yaml`).
- Tests: one file per script (`tests/test_cleansed2curated*.py`, `tests/test_dim_*.py`,
  `tests/test_fact_*.py`), the job wiring in `tests/test_finance_daily_dag.py` and
  `tests/test_job_wiring.py`.

## Known traps

- After a Pluggy delete-and-recreate, `curate` fails every day on "rows not carried one to one"
  and every task after it is skipped: `dim_account` has the account under its new id only
  (`scripts/functions/functions.py::current_account_ids`, df-plnmm.1), and `cleansed.transactions`
  still carries the old one (df-plnmm.2, open). The whole trap:
  [Pluggy doc](../getfinance-pluggy-integration.md), §4 "Known trap".
- `dim_investments` writes `investments_unmapped` into **cleansed**, not curated
  (`cleansed2curated_investments.py::unmapped`). It is a list, not a quarantine: a holding that
  `config/investments.yaml` does not name is in `dim_investment` and in the position, under a
  derived `holding_uuid` (df-bl6n).
- `extrato`: PDFs present but `pypdf` missing prints a warning and leaves the tables as they were
  (header of `cleansed2curated_extrato.py`); a bad PDF is left out and the task fails after writing
  the good ones, with one attempt (the comment over the `extrato` task in `jobs/finance_daily/job.yaml`).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| DataForge tasks → cleansed2curated: launches the tasks | [engine-interface.md](../architecture-v2/engine-interface.md) |
| cleansed2curated → functions: `exec` | [scripts-conventions.md](../scripts-conventions.md) |
| cleansed2curated → conferencias: imports `extrato` and the checks | none (same workspace) |
| cleansed2curated → regras: imports `classificacao`, `edicao` | [edits.md](../architecture-v2/edits.md), "The rules" |
| cleansed2curated → lake: reads raw, cleansed, curated; writes curated | [published-tables.md](../architecture-v2/published-tables.md) for the tables a screen reads |
| cleansed2curated → edicao.db: reads explanations | [edits.md](../architecture-v2/edits.md) |
| cleansed2curated → extratos: reads the PDFs | none written |
| cleansed2curated → achados: `validate()` | [achados](casa.pipeline.achados.md) |
| cleansed2curated → arquivosWorkspace: reads institutions and the investments map in `config/` | none written ([arquivosWorkspace](casa.pipeline.arquivosWorkspace.md)) |

The target box (`cleansed2curatedAlvo`) is the same code; the edits reach it from the app database
of ninho instead of `edicao.db` ([edits.md](../architecture-v2/edits.md)).
