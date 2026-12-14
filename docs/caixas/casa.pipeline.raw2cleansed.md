---
topic: "raw2cleansed"
read_when: "Working on the C4 box casaHoje.pipelineHoje.raw2cleansedHoje, casaAlvo.pipelineAlvo.raw2cleansedAlvo or the code it covers"
code:
  - ninho/financas/pipeline/scripts/raw2cleansed
status: pronto
---

# raw2cleansed

The `transform*` tasks of `finance_daily` and `finance_demo`: raw (parquet, all partitions) →
cleansed (Delta). Paths below are under `ninho/financas/pipeline/scripts/raw2cleansed/`;
a path that starts with `scripts/` or `jobs/` is under `ninho/financas/pipeline/`.

| Task | Script | Writes `cleansed.` | How |
| --- | --- | --- | --- |
| `transform_accounts` | `raw2cleansed_accounts.py` | `accounts`, `account_ids` | overwrite, latest per current id; `account_ids` maps every id raw ever had to its current one (df-plnmm) |
| `transform_bills` | `raw2cleansed_bills.py` | `bills` | overwrite, latest per id |
| `transform_investments` | `raw2cleansed_investments.py` | `investments` | overwrite |
| `transform` | `raw2cleansed.py` | `transactions` | delete + merge, accumulates |

## What it does, and what not

- Reads every raw partition, types the text columns and keeps the latest state of each id.
- `transform` also freezes `description_normalized` and the merchant key from
  `config/merchant_normalization.yaml` (`raw2cleansed.py::_norm_config_path`, df-s65), drops transactions gone
  from the latest fetch under the df-75ol rule (`::latest_fetch`) and drops the card copies that the bill
  shows as duplicated, purchases and bill payments (`::copies`, df-mk25, df-75ol, rule in
  [conferencias](casa.pipeline.conferencias.md)).
- It does not build dimensions or facts ([cleansed2curated](casa.pipeline.cleansed2curated.md)).

## Rules and invariants

- **Check before write** (decided in ADR 0004, df-ahua.3): `validate()` on the raw and
  on what is about to be merged (`raw2cleansed.py`). An impossible finding raises and cleansed keeps yesterday's
  rows; a suspicious one is recorded in [achados](casa.pipeline.achados.md) and the write goes on.
  After the write, `layer_totals` checks that no row was lost (`::written`).
- **Transactions only accumulate**: with no raw partition the task exits 0 and leaves cleansed
  intact, never an empty overwrite (`raw2cleansed.py::txn_files`, A11). The three snapshot entities
  (accounts, bills, investments) instead write an empty typed table (the `if not files` branch of
  `raw2cleansed_accounts.py`, `raw2cleansed_bills.py` and `raw2cleansed_investments.py`).
- **What leaves cleansed** (df-75ol, df-mk25, df-hog): the rule is in the workspace's
  `docs/architecture.md`, "cleansed"; its code is `scripts/functions/functions.py::gone_from_latest_fetch`,
  `::FETCH_REMOVALS_RULES` (an account whose fetch looks incomplete is held),
  `ninho/financas/conferencias/julgamento.py::gemeos` (twins of a re-created account),
  `ninho/financas/conferencias/conferencia_fatura.py::copias_pela_fatura` and `scripts/functions/functions.py::kept_bill_ids`, which
  `scripts/cleansed2curated/fact_card_statement.py` reads too; `cleansed.bills` itself keeps every bill.
- `transform` reads `cleansed.bills`, so `transform_bills` runs first (`jobs/finance_daily/job.yaml`;
  the comment over the entity map of `scripts/reprocess.py`).

## How to run and test

- Inside the jobs, or rebuilt over all of raw with [reprocess](casa.pipeline.reprocess.md).
- Tests: `tests/test_raw2cleansed.py`, `tests/test_raw2cleansed_accounts.py`,
  `tests/test_raw2cleansed_bills.py`, `tests/test_raw2cleansed_investments.py`,
  `tests/test_validation.py` (the rules), `tests/test_latest_by_key.py`.

## Known traps

- The cleansed writers are serialized only by `depends_on` edges, some of them serialization-only
  (the header comment of `jobs/finance_daily/job.yaml` and the one over its investments branch): a new edge must keep one writer at a time.
- The "latest fetch" the gone-transaction rule reads is the latest day's file, which holds every
  fetch of that day (df-5exw.1): an id dropped between two fetches of one day leaves cleansed only
  after the next day's fetch.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| DataForge tasks → raw2cleansed: launches `transform*` | [engine-interface.md](../architecture-v2/engine-interface.md) |
| raw2cleansed → functions: `exec` | [scripts-conventions.md](../scripts-conventions.md) |
| raw2cleansed → conferencias: imports `copias_pela_fatura` and `gemeos` | none (same workspace) |
| raw2cleansed → lake: reads raw, writes cleansed | none written yet (df-8x0m.23.10 for raw) |
| raw2cleansed → achados: `validate()` | [achados](casa.pipeline.achados.md) |
| raw2cleansed → arquivosWorkspace: reads `config/merchant_normalization.yaml` | none written ([arquivosWorkspace](casa.pipeline.arquivosWorkspace.md)) |
| reprocess → raw2cleansed: runs a transform as a process | [reprocess](casa.pipeline.reprocess.md) |
