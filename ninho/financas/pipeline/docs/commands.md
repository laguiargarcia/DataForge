---
topic: Commands
read_when: When running the pipeline, individual scripts, the scheduler, or debugging a run
last_synced_at: "2026-12-01T00:00:00Z"
related_issues: []
---

# Commands

GetFinance is a DataForge workspace: the `dataforge` CLI comes from a DataForge venv, with
`DATAFORGE_HOME` set to a DataForge checkout, whose `workspaces.yaml` registers `ninho/financas/pipeline`
as `GetFinance`, or to prod's folder, where the workspace is `workspaces/GetFinance`. Where
development and prod live is in the README ("Where it lives"). A change is made in a DataForge
worktree like any other; how to run the tests and commit with `GETFINANCE_DATA`: DataForge's
`docs/commands.md`, section "GetFinance workspace".

## Configuration

`.env` in the workspace root (gitignored; copy `.env.example`), loaded via `job.yaml`
`env_file: .env`:

```
CLIENT_ID=<pluggy client id>
CLIENT_SECRET=<pluggy client secret>
EXTRATO_IMAP_USUARIO=<optional: the Gmail address the bank sends the statement to>
EXTRATO_IMAP_SENHA=<optional: a Google app password of that mailbox>
```

The Pluggy items the fetch walks are not here: they are rows of the items table of the house app
database, written by the ninho server (DataForge's `docs/architecture-v2/edits.md`, "The Pluggy items of
the house"). `ITEM_IDS` in the `.env` only brings the first ones in: the server moves them at its first
start, and a fetch that finds them there with the table still empty fails saying so.

Without the two `EXTRATO_IMAP_` values the task `fetch_extratos` looks at no mailbox
(DataForge's `docs/caixas/email.md`).

Investment holdings need no config: every holding Pluggy lists enters the position under an
identity the pipeline derives and keeps (`cleansed.holding_identities`), and its display name is
the alias the owner gave it in the ninho app (the edits database), else Pluggy's name.

`config/merchant_normalization.yaml` holds the rules that turn a transaction description into its
merchant key: the first rule whose `match` hits the description has its `strip` patterns removed.
`MERCHANT_NORM_CONFIG` points at another rules file.

Layer paths live in `connections/connections.yaml`, resolved relative to the workspace root.
The pipeline's data (raw Parquet, cleansed/curated Delta tables) lives under `data/` (gitignored); its inputs from the
house app (the edits in the app database and the statement PDFs of `extratos/`, which no pipeline script writes:
`connections/connections.yaml::connections.extratos`) live outside the workspace, in `../../ninho-dados/`. Which file holds DataForge's task rows (`execucoes`) and run rows
(`job_runs`), which `execucoes` reads too: `docs/subsystems/db.md`, "Where the rows live"
(DataForge df-ahua.16.14).

## Run a job

```bash
dataforge run GetFinance finance_daily     # the daily job: Pluggy fetch, all layers, report tables
dataforge run GetFinance finance_demo      # the same pipeline on synthetic data, no .env (see the README, Demo)
dataforge run GetFinance refazer           # the daily job without the Pluggy fetch: what Aplicar runs (edits, statements)
dataforge run GetFinance backup            # zip data/raw, extratos/ and ninho.db (with the edits) (see the README, Backup)
```

Prod runs `scheduled-run` from `.venv-prod` ("Production schedule", below).

## Production schedule (Windows Task Scheduler)

In prod the jobs run from Windows scheduled tasks, NOT cron. Each trigger in `triggers/` becomes one
task, `\DataForge\GetFinance\trigger\<trigger>`, whose action runs the prod venv's
`dataforge.exe scheduled-run -- GetFinance <trigger>` (`dataforge/scheduling.py::_register_windows_trigger`) with `DATAFORGE_HOME` set to the DataForge folder.
`scheduled-run GetFinance daily` runs the `daily` trigger, that is the `finance_daily` job.

The triggers are prod's own files (`triggers/` is gitignored and the deploy never touches it). They are
made from the app or the API, or by hand; prod has these two (cron in UTC):

```yaml
# triggers/daily.yaml: 06:00 in Brasília
name: daily
cron: 0 9 * * *
enabled: true
jobs:
- job: finance_daily
  params: {}
  workspace: GetFinance
```

```yaml
# triggers/backup.yaml: Sunday 10:00 in Brasília
name: backup
cron: 0 13 * * 0
enabled: true
jobs:
- job: backup
  params: {}
  workspace: GetFinance
```

```powershell
# Inspect / run the task (Windows)
schtasks /query /tn "\DataForge\GetFinance\trigger\daily" /v /fo LIST
schtasks /run   /tn "\DataForge\GetFinance\trigger\daily"   # run now
```

## Inspect / validate

```bash
dataforge validate -w GetFinance          # check workspace + job config
dataforge jobs list -w GetFinance
dataforge execucoes list -w GetFinance    # the task rows of `dataforge run`, scheduled-run and the app
dataforge execucoes logs <id> -w GetFinance
```

## Run individual scripts

Each script reads `connections/connections.yaml` to resolve layer paths. Run from the workspace
dir inside an activated venv:

```bash
# Landing (fetch from Pluggy → raw partitioned Parquet)
python scripts/landing/landing2raw.py --target raw

# The rest, in the order of jobs/finance_daily/job.yaml (raw → cleansed → curated → report → checks).
# transform_bills must run before transform: the card-copy rule reads cleansed.bills.
python scripts/cleansed2curated/dim_calendar.py
python scripts/raw2cleansed/raw2cleansed_accounts.py --source raw --target cleansed
python scripts/cleansed2curated/cleansed2curated_accounts.py --source cleansed --target curated
python scripts/cleansed2curated/fact_balance_snapshot.py --source raw --target curated
python scripts/raw2cleansed/raw2cleansed_bills.py --source raw --target cleansed
python scripts/raw2cleansed/raw2cleansed_investments.py --source raw --target cleansed
python scripts/cleansed2curated/cleansed2curated_investments.py --source cleansed --target curated
python scripts/cleansed2curated/fact_investment_position.py --source cleansed --target curated
python scripts/raw2cleansed/raw2cleansed_extrato.py --source extratos --target cleansed
python scripts/raw2cleansed/raw2cleansed.py --source raw --target cleansed
python scripts/cleansed2curated/fact_card_statement.py --source cleansed --target curated
python scripts/cleansed2curated/cleansed2curated.py --source cleansed --target curated
python scripts/cleansed2curated/dim_counterparty.py --source cleansed --target curated
python scripts/cleansed2curated/fact_fatura_mes.py --source cleansed --target curated
python scripts/report/classify.py --source curated --target curated
python scripts/report/report_curated.py --source curated --target curated
python scripts/cleansed2curated/cleansed2curated_conferencia_saldo.py --source raw --target curated
python scripts/cleansed2curated/cleansed2curated_lancamentos_suspeitos.py --source raw --target curated
python scripts/cleansed2curated/cleansed2curated_extrato.py --source cleansed --target curated
python scripts/cleansed2curated/cleansed2curated_veredito_suspeitos.py --source raw --target curated
python scripts/cleansed2curated/cleansed2curated_conferencia_fatura.py --source cleansed --target curated
python scripts/validation/data_warnings.py
python scripts/validation/alert_warnings.py
python scripts/validation/alert_failure.py   # by hand nothing failed: it clears the failed run's notice
```

`dim_calendar.py` is the job's `calendar` task; what its `--start` and `--end` set: `architecture.md`,
"dim_calendar".

The report is the finance module of ninho, which reads the `curated.report_*` tables. The
Excel workbooks are gone (README, "Report logic").

## Delta table layout

Each cleansed and curated table is its own Delta directory (e.g. `data/cleansed/transactions/`,
`data/curated/fact_balance_snapshot/`), so tables can be read independently at any time
(`architecture.md`, "Pipeline Flow"). The SQLite files are elsewhere (`../../ninho-dados/ninho.db`, the app database with the edits;
DataForge's `dataforge.db` files, above).
