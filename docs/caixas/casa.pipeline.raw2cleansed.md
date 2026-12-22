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
| `transform_accounts` | `raw2cleansed_accounts.py` | `accounts`, `account_ids`, `items` | overwrite, latest per current id; `account_ids` maps every id raw ever had to its current one (df-plnmm); `items` is the latest fetch of `raw/items` by the item's number, with `stale` and without its id (df-qrc49.7) |
| `transform_bills` | `raw2cleansed_bills.py` | `bills` | overwrite, latest per id |
| `transform_investments` | `raw2cleansed_investments.py` | `investments` | overwrite |
| `transform_extrato` | `raw2cleansed_extrato.py` | `extrato`, `extrato_saldos`, `extrato_arquivos` | overwrite, from the bank statement PDFs of the `extratos` folder, by Pluggy account id (df-5exw.8) |
| `transform` | `raw2cleansed.py` | `transactions`, `transactions_saidas` | overwrite, both rebuilt from all of raw (df-5exw) |

## What it does, and what not

- Reads every raw partition, types the text columns and keeps the latest state of each id.
- `transform` also freezes `description_normalized` and the merchant key from
  `config/merchant_normalization.yaml` (`raw2cleansed.py::_norm_config_path`, df-s65), judges every id with
  `julgar()` (`::saidas`: twins of a re-created account, a pending replaced under a new id, the person's
  "same as" and "not real", an expired pending) and moves the card copies that the bill proves, purchases and
  bill payments (`::copies`, df-mk25, rule in [conferencias](casa.pipeline.conferencias.md)), to
  `transactions_saidas`. Gone from the latest fetch alone removes nothing (R1 of df-5exw).
- The person's decisions (`::decisions`, df-5exw.10) are read from the app database (`banco_app`), read only,
  every person's, by `transacao_id`; a "não é real" that stopped holding marks the row `conflito_decisao`.
- `transform_extrato` reads every PDF and every `.ofx` (df-maqba.2) of the `extratos` folder with the statement reader of
  [conferencias](casa.pipeline.conferencias.md) and matches each to one BANK account of `cleansed.accounts`
  (a re-created account has one row, under its current id). A bad PDF is left out with a suspicious finding
  (`raw.extratos`, keyed by its position, never its name) and the good ones are written; one the previous run
  read keeps the rows it won, and each day still goes to the file issued last (df-5exw.8.1); PDFs without `pypdf`
  leave the tables as they were (the header of `raw2cleansed_extrato.py`). The columns: the workspace's
  `docs/architecture.md`, "extrato".
- It does not build dimensions or facts ([cleansed2curated](casa.pipeline.cleansed2curated.md)): the
  `account_uuid` and the owner of the statement enter in curated.

## Rules and invariants

- **Check before write** (decided in ADR 0004, df-ahua.3): `validate()` on the raw and
  on what is about to be written (`raw2cleansed.py`). An impossible finding raises and cleansed keeps yesterday's
  rows; a suspicious one is recorded in [achados](casa.pipeline.achados.md) and the write goes on.
  After the write, `layer_totals` checks that every raw id is in exactly one of the two tables (`::written`).
- **Transactions are rebuilt from all of raw** (df-5exw): an id the last run wrote (either table) that raw no
  longer has stops the run before the write (P3, `scripts/functions/functions.py::LAST_RUN_IDS_RULES`; only
  lost raw or a bug causes it); `raw2cleansed.py --aceitar-ids-perdidos` lets it through as a suspicious
  finding. With no raw partition the run fails before any write. The three snapshot entities (accounts,
  bills, investments) instead write an empty typed table (the `if not files` branch of
  `raw2cleansed_accounts.py`, `raw2cleansed_bills.py` and `raw2cleansed_investments.py`).
- **What leaves cleansed.transactions** (df-5exw, df-mk25, df-hog): the rule is in the workspace's
  `docs/architecture.md`, "cleansed"; its code is `ninho/financas/conferencias/julgamento.py::julgar`,
  `ninho/financas/conferencias/conferencia_fatura.py::copias_pela_fatura` and `scripts/functions/functions.py::kept_bill_ids`, which
  `scripts/cleansed2curated/fact_card_statement.py` reads too; `cleansed.bills` itself keeps every bill. Every
  `vale_como` chain must end on a kept id or on a saída without `vale_como` (`scripts/functions/functions.py::VALE_COMO_RULES`).
- `transform` reads `cleansed.bills`, so `transform_bills` runs first, and runs after `transform_extrato`
  whatever its outcome (`when: completed`), so the statement is there for the transactions' judgement
  (`jobs/finance_daily/job.yaml`).

## How to run and test

- Inside the jobs; every run rebuilds cleansed from all of raw.
- Tests: `tests/test_raw2cleansed.py`, `tests/test_raw2cleansed_accounts.py`,
  `tests/test_raw2cleansed_bills.py`, `tests/test_raw2cleansed_investments.py`, `tests/test_extrato.py`,
  `tests/test_validation.py` (the rules), `tests/test_latest_by_key.py`.

## Known traps

- The cleansed writers are serialized only by `depends_on` edges, some of them serialization-only
  (the header comment of `jobs/finance_daily/job.yaml` and the one over its investments branch): a new edge must keep one writer at a time.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| DataForge tasks → raw2cleansed: launches `transform*` | [engine-interface.md](../architecture-v2/engine-interface.md) |
| raw2cleansed → functions: `exec` | [scripts-conventions.md](../scripts-conventions.md) |
| raw2cleansed → conferencias: imports `copias_pela_fatura`, `julgar` and the statement reader `extrato` | none (same workspace) |
| raw2cleansed → lake: reads raw, writes cleansed | raw: [raw-and-sources.md](../architecture-v2/raw-and-sources.md) (one new file per fetch: to build in df-8x0m.23.78); cleansed: none written yet |
| raw2cleansed → extratos: reads the PDFs (`transform_extrato`) | none written ([extratos](casa.extratos.md)) |
| raw2cleansed → achados: `validate()` | [achados](casa.pipeline.achados.md) |
| raw2cleansed → arquivosWorkspace: reads `config/merchant_normalization.yaml` | none written ([arquivosWorkspace](casa.pipeline.arquivosWorkspace.md)) |
| raw2cleansed → app database: reads the person's `decisoes` (read only) | [edits.md](../architecture-v2/edits.md), "The decisions on the queue" |
