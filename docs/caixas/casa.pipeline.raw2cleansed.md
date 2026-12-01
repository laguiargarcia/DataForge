---
topic: "raw2cleansed"
read_when: "Working on the C4 box casaHoje.pipelineHoje.raw2cleansedHoje or the code it covers"
code:
  - workspaces/GetFinance/scripts/raw2cleansed
status: pronto
---

# raw2cleansed

The `transform*` tasks of `finance_daily` and `finance_demo`: raw (parquet, all partitions) →
cleansed (Delta). Paths below are under `workspaces/GetFinance/scripts/raw2cleansed/`;
a path that starts with `scripts/` or `jobs/` is under `workspaces/GetFinance/`.

| Task | Script | Writes `cleansed.` | How |
| --- | --- | --- | --- |
| `transform_accounts` | `raw2cleansed_accounts.py` | `accounts` | overwrite, latest per id (`:95`) |
| `transform_bills` | `raw2cleansed_bills.py` | `bills` | overwrite, latest per id (`:80`) |
| `transform_investments` | `raw2cleansed_investments.py` | `investments` | overwrite (`:74`) |
| `transform` | `raw2cleansed.py` | `transactions` | delete + merge, accumulates (`:328-329`) |

## What it does, and what not

- Reads every raw partition, types the text columns and keeps the latest state of each id.
- `transform` also freezes `description_normalized` and the merchant key from
  `config/merchant_normalization.yaml` (`raw2cleansed.py:16-25`, df-s65), drops transactions gone
  from the latest fetch under the df-75ol rule (`:279-290`) and drops the card copies that the bill
  shows as duplicated (`:292-316`, df-mk25, rule in [conferencias](casa.pipeline.conferencias.md)).
- It does not build dimensions or facts ([cleansed2curated](casa.pipeline.cleansed2curated.md)).

## Rules and invariants

- **Check before write** (decided in ADR 0004, df-ahua.3): `validate()` on the raw (`raw2cleansed.py:193`) and
  on what is about to be merged (`:319`). An impossible finding raises and cleansed keeps yesterday's
  rows; a suspicious one is recorded in [achados](casa.pipeline.achados.md) and the write goes on.
  After the write, `layer_totals` checks that no row was lost (`:338-342`).
- **Transactions only accumulate**: with no raw partition the task exits 0 and leaves cleansed
  intact, never an empty overwrite (`raw2cleansed.py:183-188`, A11). The three snapshot entities
  (accounts, bills, investments) instead write an empty typed table (`raw2cleansed_accounts.py:47-54`,
  `raw2cleansed_bills.py:37-42`, `raw2cleansed_investments.py:41-46`).
- **What leaves cleansed** (`gone_from_latest_fetch`, `scripts/functions/functions.py:277-313`,
  df-75ol): a card id absent from the latest fetch inside its account's window leaves; a bank id
  leaves only when it was PENDING (`GONE_IS_REMOVED`, `:266`). An account where a run would remove
  more than 20 ids and more than 10 % of its window is held: nothing leaves it, and a suspicious
  finding is recorded (`FETCH_REMOVALS_RULES`, `:699-702`). Card copies proven by the bill leave too (`copias_pela_fatura`,
  df-mk25, `raw2cleansed.py:292-316`). Which bill stands for a re-issued statement is
  `kept_bill_ids` (`scripts/functions/functions.py:316-330`, df-hog), read by that rule and by `fact_card_statement`
  (`scripts/cleansed2curated/fact_card_statement.py:128-148`); `cleansed.bills` itself keeps every bill.
  The full rule is in the workspace's `docs/architecture.md`, "cleansed".
- `transform` reads `cleansed.bills`, so `transform_bills` runs first (`jobs/finance_daily/job.yaml:63-104`;
  `scripts/reprocess.py:23-25`).

## How to run and test

- Inside the jobs, or rebuilt over all of raw with [reprocess](casa.pipeline.reprocess.md).
- Tests: `tests/test_raw2cleansed.py`, `tests/test_raw2cleansed_accounts.py`,
  `tests/test_raw2cleansed_bills.py`, `tests/test_raw2cleansed_investments.py`,
  `tests/test_validation.py` (the rules), `tests/test_latest_by_key.py`.

## Known traps

- The cleansed writers are serialized only by `depends_on` edges, some of them serialization-only
  (`jobs/finance_daily/job.yaml:12-15`, `:70-74`): a new edge must keep one writer at a time.
- A raw day partition can shrink on a second fetch the same day (df-fs58); the cleansed state of
  that day follows it.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| DataForge tasks → raw2cleansed: launches `transform*` | [engine-interface.md](../architecture-v2/engine-interface.md) |
| raw2cleansed → functions: `exec` (`raw2cleansed.py:12`) | [scripts-conventions.md](../scripts-conventions.md) |
| raw2cleansed → conferencias: imports `copias_pela_fatura` (`raw2cleansed.py:13-14`) | none (same workspace) |
| raw2cleansed → lake: reads raw, writes cleansed | none written yet (df-8x0m.23.10 for raw) |
| raw2cleansed → achados: `validate()` | [achados](casa.pipeline.achados.md) |
| raw2cleansed → arquivosWorkspace: reads `config/merchant_normalization.yaml` | none written ([arquivosWorkspace](casa.pipeline.arquivosWorkspace.md)) |
| reprocess → raw2cleansed: runs a transform as a process | [reprocess](casa.pipeline.reprocess.md) |
