---
topic: "landing"
read_when: "Working on the C4 box casaHoje.pipelineHoje.landingHoje, casaAlvo.pipelineAlvo.landingAlvo or the code it covers"
code:
  - ninho/financas/pipeline/scripts/landing
status: pronto
---

# landing

The `fetch` task of `finance_daily` (`jobs/finance_daily/job.yaml`),
`ninho/financas/pipeline/scripts/landing/landing2raw.py`, and its task `fetch_extratos`,
`ninho/financas/pipeline/scripts/landing/email2extratos.py` (df-maqba.4), which reads the owner's mailbox and
keeps the statements the bank sent in the statement folder: [Caixa de e-mail](email.md) and
[Extratos em PDF](casa.extratos.md) say what it does, and the rest of this doc is about `fetch`. Paths
below are under `ninho/financas/pipeline/`.

## What it does, and what not

- For each Pluggy item of the items table of the app database that is not removed (`scripts/functions/functions.py::pluggy_items`, df-qrc49.3), in the order of its number, it lists accounts, their transactions, the bills of CREDIT
  accounts and the item's investments, then the item itself (`GET /items/{id}`: its `status` and
  `lastUpdatedAt`, with `item`, its number in that table; df-hm2fm), stamps every record with `ingested_at`, the fetch's UTC instant
  (`YYYY-MM-DDTHH:MM:SS.ffffffZ`, df-5exw.1), and writes one parquet partition per entity and UTC day, `raw/<entity>/ingestion_date=<day>/data.parquet`
  (`scripts/landing/landing2raw.py`).
- Every value is written as text (`scripts/functions/functions.py::write_parquet_partition`); typing is raw2cleansed's job
  ([raw2cleansed](casa.pipeline.raw2cleansed.md)).
- It does not clean, dedupe a fetch or validate: no `validate()` call in `landing2raw.py`.
- The Pluggy client and the partition writer are in `scripts/functions/functions.py`
  ([functions](casa.pipeline.functions.md)).

## Rules and invariants

- **All fetches before any write** (df-ahua.10.1, the comment over the fetch loop of `landing2raw.py`): a failed Pluggy call
  raises, so a failed attempt writes nothing and the retry starts from the same disk.
- **Atomic partition write** (df-ahua.10.5): [functions](casa.pipeline.functions.md).
- **Refuses the demo's raw**: a `SYNTHETIC` file in the raw root means `finance_demo` wrote it, and
  the task exits 1 before any call (`landing2raw.py::SYNTHETIC_MARKER`). The mirror rule is in
  [synthetic](casa.pipeline.synthetic.md).
- An entity with no records writes no partition.

## How to run and test

- Runs only in prod, from the trigger or by hand (see CLAUDE.md, "Any session may run any prod
  job"); needs `.env` with the Pluggy credentials. While the table has no row and the `.env` still has `ITEM_IDS`, the
  run fails saying the ninho server must start once (it moves them; the guard leaves with df-qrc49.12).
- Retry is per task: 7 attempts 300 s apart to wait for the network at wake-up
  (the comment over `fetch` in `jobs/finance_daily/job.yaml`, df-muzy).
- Tests with a fake Pluggy, no network: `tests/test_landing2raw.py`,
  `tests/test_landing2raw_fake_pluggy.py`, `tests/test_pluggy_client.py`; crash sweep of the raw
  partition in `tests/test_landing2raw_fake_pluggy.py::sweep` and the `test_crash_sweep_*` tests after it, with the helper `tests/_landing_crash.py`
  (df-ahua.10).

## Known traps

- **A second run in the same UTC day is appended to that day's file** (df-5exw.1): the file holds
  every fetch of the day, each row under its fetch's `ingested_at`, so a reader that wants one row per
  day picks the day's last fetch (`fact_balance_snapshot.py`). Partitions written before df-5exw.1
  carry the bare day in `ingested_at` and, for a day with two runs, the union of its fetches merged by
  `id` (df-fs58): there an id keeps only its later row.
- **A retry after a crash lands a second fetch**: a death after an entity's file was published leaves
  that fetch in it, and the retry appends its own. The writes go accounts, transactions, bills,
  investments, items, so `raw.accounts` can hold a fetch `raw.transactions` lacks: count an account's
  fetches in `raw.transactions` (`tests/test_landing2raw_fake_pluggy.py::test_a_retry_after_any_crash_lands_one_whole_fetch_and_no_partial_one`).
- On Windows the raw write fails while another process holds `data.parquet` open
  ([functions](casa.pipeline.functions.md)).
- `ingested_at` orders the fetches as text: the bare day of an old partition sorts before every instant of that day (its comment, `landing2raw.py::ingested_at`).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| DataForge tasks → landing: launches `fetch` | [engine-interface.md](../architecture-v2/engine-interface.md); task launch in [engine](../subsystems/engine.md) |
| landing → functions: loaded by `exec` | [scripts-conventions.md](../scripts-conventions.md) |
| landing → Pluggy: HTTP | [getfinance-pluggy-integration.md](../getfinance-pluggy-integration.md) |
| landing → lake: raw partition | none written yet; df-8x0m.23.10 will |
| landing → mailbox and landing → statement folder (`fetch_extratos`) | [Caixa de e-mail](email.md), [Extratos em PDF](casa.extratos.md) |
| Target: landing → outras fontes, "Busca dados" (`arquitetura/componentes-alvo.c4::landingAlvo->outrasFontesAlvo`, df-8x0m.23.10; [outrasFontes](outrasFontes.md)) | to be written in df-8x0m.23.10 |

## Target

`landingAlvo`: raw only grows (no day partition rewritten: today a second fetch of the day rewrites
the day's file with the fetch appended) and a second source enters the same way (df-8x0m.23.10, an
open decision; builds on df-5exw.1). Not built yet.
