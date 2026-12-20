---
topic: "cleansed2curated"
read_when: "Working on the C4 box casaHoje.pipelineHoje.cleansed2curatedHoje, casaAlvo.pipelineAlvo.cleansed2curatedAlvo or the code it covers"
code:
  - ninho/financas/pipeline/scripts/cleansed2curated
status: pronto
---

# cleansed2curated

The tasks that build the curated layer (Delta) of `finance_daily`, `finance_demo` and `refazer`: dimensions,
facts and the checks. Paths below are under `ninho/financas/pipeline/`; the task order and every data
dependency are commented in `jobs/finance_daily/job.yaml::tasks`.

Each task names its script (under `scripts/cleansed2curated/`) in the job's `tasks`, which is
where to look up the script that writes a table; what each curated table holds:
`docs/architecture.md` of the workspace, "curated".

## What it does, and what not

- The check tasks are thin: the rules are pure functions in [conferencias](casa.pipeline.conferencias.md).
  They only measure or mark; none changes a transaction (header of each check script, e.g.
  `scripts/cleansed2curated/cleansed2curated_conferencia_fatura.py`).
- Classification and the app's report tables are not here ([report](casa.pipeline.report.md)).
- Accounts read `config/institutions.yaml` (`cleansed2curated_accounts.py::config_path`). Investments
  read no config file: the identity of a holding is the pipeline's (`cleansed.holding_identities`) and
  its name the owner's alias from the edits database, else the bank's (df-jppv.8).

## Rules and invariants

- **Curated is rebuilt every run** (`scripts/functions/functions.py::write_delta_overwrite`),
  so it never needs a rebuild by hand. The one exception accumulates:
  `fact_investment_position` merges by `holding_uuid, snapshot_date` (`fact_investment_position.py`)
  and is never dropped (the code comment says a past position has no source, but the raw
  daily `investments` partitions hold it, `landing/landing2raw.py::all_investments`). No code rebuilds
  it from them (df-0xtw): the backup leaves it out (df-nuyz), and losing it
  loses that history. `dim_investment` is overwritten like the rest; the identity of every holding
  is kept in `cleansed.holding_identities`, merged by Pluggy id and never dropped
  (`cleansed2curated_investments.py::stored`, df-jppv.1): an id keeps the `holding_uuid` it got and a
  reconnected holding takes the one its natural key had. A lake from before that table starts it
  from the last run's `dim_investment`. Losing the table loses the identities given by hand in the
  past (prod has some); the weekly backup zips it (df-jppv.9).
- **Check before write** with `validate()` (decided in ADR 0004): an impossible finding fails the task and
  every task downstream of it in the data chain is skipped, so their curated tables keep yesterday's;
  `calendar` and the check tasks whose edges accept `skipped` (`extrato`, `conferencia_fatura`) still
  run when their own inputs succeeded (the comment over the data checks in `jobs/finance_daily/job.yaml`).
- One curated writer at a time, through `depends_on` edges, several only for serialization
  (header comment of `jobs/finance_daily/job.yaml`).
- `conferencia_saldo` reads the explained differences from the edits (the app database) read-only
  (`cleansed2curated_conferencia_saldo.py::explicacoes`, df-y26v), governed by
  [edits.md](../architecture-v2/edits.md).
- `dim_accounts` reads from it, read-only too, the owner of each account (`ninho/financas/regras/itens.py::donos_das_contas`:
  the admin's mark in `contas_donos`, df-8x0m.23.6.8.4, else the person who connected the item that brought the
  account, `financas_itens`, df-qrc49.5) and stamps it as `dim_account.pessoa`, null for an account with neither.
  It writes the item of each account as `dim_account.pluggy_item_id`, and `cleansed.items` typed as the published `dim_item` (df-qrc49.7). No account is dropped for having no owner, but each run warns (`DIM_ACCOUNT_RULES`, a data
  notice on top of the finance screens): "account has no owner" names the account without one when others
  have one (df-8x0m.23.6.8.20), and "no account has an owner" says the app database was not found where
  `banco_app` points or it has neither a mark nor an item (df-8x0m.23.6.8.15). A `dim_account` without the column
  stops the scripts that read it (`account_owners`) instead of reading as "nobody owns anything". `fact_transaction`, `conferencia_saldo`,
  `lancamentos_suspeitos` and the three `extrato*` tables take `pessoa` from `dim_account` by `account_uuid`
  (`scripts/functions/functions.py::account_owners`, `::with_owner`); the contract is
  [published-tables.md](../architecture-v2/published-tables.md), "The owner of each row". Investments have no
  account: `dim_investment.pessoa` is the one owner of all the accounts of the holding's connection, else null
  (`functions.py::item_owners`, df-8x0m.23.6.8.13), and `fact_investment_position` takes it from the dim, on
  today's snapshots and on those of past days (`functions.py::update_delta_columns`). In `finance_demo`,
  `dim_accounts` waits for `seed_edicao`, which marks the synthetic accounts (`config/edicao/donos.csv`).
- **The bill-payment mirrors pair the legs of one person only** (`cleansed2curated.py`, the comment over
  `_bank_mirror_ids`, `_pix_mirror_ids`, `_mirror_ids`; df-8x0m.23.6.8.7): a bank debit and a card inflow
  of the same amount pair only when both accounts have the same owner in `dim_account`, or both have none.
  When one person pays the other's card, the mirror tags neither leg: each sees only their own side.
  A bank leg its category tags, with no card leg of its owner within the window but one of another
  person (both accounts owned), becomes `paid_anothers_card` (`functions.py::TAG_PAID_ANOTHERS_CARD`,
  df-8x0m.23.6.8.19): an expense of the payer, which `bill_payment_leg_without_pair_rule` counts as the
  bank side of that card leg. With an account nobody owns on either side it stays a payment.
- **A transfer between two accounts of the house tags both legs `transferencia`** (`cleansed2curated.py`, the
  comment over `_transfers`; `ninho/financas/regras/classificacao.py::TAG_TRANSFERENCIA`; df-83m8o, decided by
  Lucas): an untagged BANK debit and an untagged BANK credit on another account, the same |amount| within
  `MIRROR_WINDOW_DAYS`, each the other's only candidate; with two candidates neither leg is tagged. Unlike the
  bill-payment mirrors it crosses people: between two people of the house the money only changes place too.
  It runs after every other tag, so a bill payment, `paid_anothers_card` or an investment is never a transfer
  leg. The classification makes both legs neutral ([regras](casa.pipeline.regras.md)). Known limitation: it
  looks at no category nor counterparty, so an expense and an unrelated income of the same |amount| within the
  window, with no third candidate, become a transfer (a correction of either leg undoes it); a later row of
  that |amount| in the window makes the pair ambiguous again.
- `dim_investments` reads from it, read-only too, the alias the owner gave each holding
  (`cleansed2curated_investments.py::apelidos`, df-jppv.3): `dim_investment.name` is that alias, else the
  bank's name. With edits of two people it uses nobody's
  alias, says so and goes on, until the aliases are read per person (df-xq33r): stopping here would skip the
  day's transactions and positions (`jobs/finance_daily/job.yaml`). The balance check uses only the
  explanations of each account's owner (`cleansed2curated_conferencia_saldo.py`, `functions.py::per_owner`; df-8x0m.23.6.8.5). A failure of the investments
  dim also fails an "apply" of a category edit (`refazer` runs it like the daily job).
- `dim_investment` is checked before its write (`functions.py::DIM_INVESTMENT_RULES`): a null or
  repeated `holding_uuid` stops the task; a holding of an item with no bank/credit account enters under
  the institution `unknown` (`functions.py::UNKNOWN_INSTITUTION`), the run goes on, and the finding
  `curated.dim_investment: institution is unknown` stays a pending notice of the ninho finance screen
  while it lasts (df-jppv.7; [validation](casa.pipeline.validation.md)). Only the count reaches the
  screen; the log quotes the Pluggy ids, never `holding_uuid`, which carries the holding's name.

## How to run and test

- In the jobs: every task runs in `finance_daily` and in `refazer`, the daily job without the fetch that the app's
  Aplicar and the statement upload ask for (`jobs/refazer/job.yaml`, df-5exw.13). `dim_accounts` is the first reader
  of the edits in a run and records the version it read (`curated.edicao_lida`), so `classify` never marks as applied
  an edit saved after it (`tests/test_refazer.py`).
- Tests: one file per script (`tests/test_cleansed2curated*.py`, `tests/test_dim_*.py`,
  `tests/test_fact_*.py`), the job wiring in `tests/test_finance_daily_dag.py` and
  `tests/test_job_wiring.py`.

## Known traps

- A Pluggy delete-and-recreate is read as the same account (`scripts/functions/functions.py::current_account_ids`,
  df-plnmm), but not when a fetch brings the old and the new item together, nor for an account with
  no bank code: then `dim_accounts` fails every day on "account_uuid is not unique" and every task
  after it is skipped. The whole rule: [Pluggy doc](../getfinance-pluggy-integration.md), end of §4.
- `dim_investments` writes `holding_identities` into **cleansed**, not curated
  (`cleansed2curated_investments.py::stored`).
- `extrato` does not read the PDFs: [raw2cleansed](casa.pipeline.raw2cleansed.md)'s `transform_extrato` does,
  into cleansed by Pluggy account id (df-5exw.8), and `extrato` gives each row the `account_uuid` and the owner
  of `dim_account`. Without the cleansed tables (never read: `pypdf` missing) it writes nothing (header of
  `cleansed2curated_extrato.py`).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| DataForge tasks → cleansed2curated: launches the tasks | [engine-interface.md](../architecture-v2/engine-interface.md) |
| cleansed2curated → functions: `exec` | [scripts-conventions.md](../scripts-conventions.md) |
| cleansed2curated → conferencias: imports the checks | none (same workspace) |
| cleansed2curated → regras: imports `classificacao`, `edicao` | [edits.md](../architecture-v2/edits.md), "The rules" |
| cleansed2curated → lake: reads raw, cleansed, curated; writes curated | [published-tables.md](../architecture-v2/published-tables.md) for the tables a screen reads |
| cleansed2curated → ninho.db: reads explanations, aliases and the owners of the accounts | [edits.md](../architecture-v2/edits.md) |
| cleansed2curated → achados: `validate()` | [achados](casa.pipeline.achados.md) |
| cleansed2curated → arquivosWorkspace: reads institutions and the investments map in `config/` | none written ([arquivosWorkspace](casa.pipeline.arquivosWorkspace.md)) |

The target box (`cleansed2curatedAlvo`) is the same code, and the edits already reach it from the app database
of ninho ([edits.md](../architecture-v2/edits.md)).
