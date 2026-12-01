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
dependency are commented in `jobs/finance_daily/job.yaml:31-240`.

| Task | Script (`scripts/cleansed2curated/`) | Writes `curated.` |
| --- | --- | --- |
| `calendar` | `dim_calendar.py` | `dim_calendar` |
| `dim_accounts` | `cleansed2curated_accounts.py` | `dim_account` |
| `fact_balance` | `fact_balance_snapshot.py` (from raw) | `fact_balance_snapshot` |
| `dim_investments` | `cleansed2curated_investments.py` | `dim_investment` (+ `cleansed.investments_unmapped`) |
| `fact_investments` | `fact_investment_position.py` | `fact_investment_position` (merge) |
| `fact_card_statement` | `fact_card_statement.py` | `fact_card_statement` |
| `curate` | `cleansed2curated.py` | `fact_transaction` |
| `dim_counterparty` | `dim_counterparty.py` | `dim_counterparty` |
| `fact_fatura_mes` | `fact_fatura_mes.py` | `fact_fatura_mes` |
| `conferencia_saldo` | `cleansed2curated_conferencia_saldo.py` | `conferencia_saldo` |
| `lancamentos_suspeitos` | `cleansed2curated_lancamentos_suspeitos.py` | `lancamentos_suspeitos` |
| `extrato` | `cleansed2curated_extrato.py` | `extrato`, `extrato_saldos`, `extrato_arquivos` |
| `veredito_suspeitos` | `cleansed2curated_veredito_suspeitos.py` | `veredito_suspeitos`, `extrato_sem_lancamento`, `acerto_por_motivo` |
| `conferencia_fatura` | `cleansed2curated_conferencia_fatura.py` | `conferencia_fatura` |

## What it does, and what not

- The check tasks are thin: the rules are pure functions in [conferencias](casa.pipeline.conferencias.md).
  They only measure or mark; none changes a transaction (header of each check script, e.g.
  `scripts/cleansed2curated/cleansed2curated_conferencia_fatura.py:1-4`).
- Classification and the app's report tables are not here ([report](casa.pipeline.report.md)).
- Accounts and investments read `config/institutions.yaml` and `config/investments.yaml`
  (`cleansed2curated_accounts.py:20-22`, `cleansed2curated_investments.py:21-25`); the demo passes
  `config/investments.synthetic.yaml` (`jobs/finance_demo/job.yaml:92`). `config/investments.yaml`
  exists only in prod.

## Rules and invariants

- **Curated is rebuilt every run** (`write_delta_overwrite`, `scripts/functions/functions.py:1008-1013`),
  so it needs no reprocess (`scripts/reprocess.py:24`). The one exception accumulates:
  `fact_investment_position` merges by `holding_uuid, snapshot_date` (`fact_investment_position.py:72`)
  and is never dropped (`:53-54`; the code comment says a past position has no source, but the raw
  daily `investments` partitions hold it, `landing/landing2raw.py:57-60`, `:74`). No code rebuilds
  it from them (df-0xtw): `reprocess.py` does not, the backup leaves it out (df-nuyz), and losing it
  loses that history.
- **Check before write** with `validate()` (decided in ADR 0004): an impossible finding fails the task and
  every task downstream of it in the data chain is skipped, so their curated tables keep yesterday's;
  `calendar` and the check tasks whose edges accept `skipped` (`extrato`, `conferencia_fatura`) still
  run when their own inputs succeeded (`jobs/finance_daily/job.yaml:242-245`).
- One curated writer at a time, through `depends_on` edges, several only for serialization
  (`jobs/finance_daily/job.yaml:12-15`).
- `conferencia_saldo` reads the explained differences from `data/edicao.db` read-only
  (`cleansed2curated_conferencia_saldo.py:17,:32`, df-y26v), governed by
  [edits.md](../architecture-v2/edits.md).

## How to run and test

- In the jobs; `conferencia_saldo` and `lancamentos_suspeitos` also run in `reclassificar`
  (`jobs/reclassificar/job.yaml:22-29`), `extrato` in its own job `extrato`, followed there by
  `veredito_suspeitos` (`jobs/extrato/job.yaml`).
- Tests: one file per script (`tests/test_cleansed2curated*.py`, `tests/test_dim_*.py`,
  `tests/test_fact_*.py`), the job wiring in `tests/test_finance_daily_dag.py` and
  `tests/test_job_wiring.py`.

## Known traps

- After a Pluggy delete-and-recreate, `dim_accounts` fails every day on "account_uuid is not
  unique" and every task after it is skipped (`DIM_ACCOUNT_RULES`, `scripts/functions/functions.py:737`,
  checked at `scripts/cleansed2curated/cleansed2curated_accounts.py:164`; df-plnmm, open). The whole
  trap: [Pluggy doc](../getfinance-pluggy-integration.md), §4 "Known trap".
- `dim_investments` writes its quarantine `investments_unmapped` into **cleansed**, not curated
  (`cleansed2curated_investments.py:112-126`).
- `extrato`: PDFs present but `pypdf` missing prints a warning and leaves the tables as they were
  (`cleansed2curated_extrato.py:8`, `:40`); a bad PDF is left out and the task fails after writing
  the good ones, with one attempt (`jobs/finance_daily/job.yaml:187-207`).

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
