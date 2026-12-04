---
topic: "landing"
read_when: "Working on the C4 box casaHoje.pipelineHoje.landingHoje, casaAlvo.pipelineAlvo.landingAlvo or the code it covers"
code:
  - ninho/financas/pipeline/scripts/landing
status: pronto
---

# landing

The `fetch` task of `finance_daily` (`jobs/finance_daily/job.yaml`): one script,
`ninho/financas/pipeline/scripts/landing/landing2raw.py`. Paths below are under `ninho/financas/pipeline/`.

## What it does, and what not

- For each Pluggy item in `ITEM_IDS` it lists accounts, their transactions, the bills of CREDIT
  accounts and the item's investments, then the item itself (`GET /items/{id}`: its `status` and
  `lastUpdatedAt`, with `item`, its position in `ITEM_IDS`; df-hm2fm), stamps every record with `ingested_at`, the UTC day, and
  writes one parquet partition per entity, `raw/<entity>/ingestion_date=<day>/data.parquet`
  (`scripts/landing/landing2raw.py`).
- Every value is written as text (`scripts/functions/functions.py::write_parquet_partition`); typing is raw2cleansed's job
  ([raw2cleansed](casa.pipeline.raw2cleansed.md)).
- It does not clean, dedupe a fetch or validate: no `validate()` call here (a same-day rerun drops only the earlier rows whose `id` it brings again, df-fs58).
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
  job"); needs `.env` with the Pluggy credentials and `ITEM_IDS` (`scripts/functions/functions.py::ITEMS_ID`).
- Retry is per task: 7 attempts 300 s apart to wait for the network at wake-up
  (the comment over `fetch` in `jobs/finance_daily/job.yaml`, df-muzy).
- Tests with a fake Pluggy, no network: `tests/test_landing2raw.py`,
  `tests/test_landing2raw_fake_pluggy.py`, `tests/test_pluggy_client.py`; crash sweep of the raw
  partition in `tests/test_landing2raw_fake_pluggy.py::sweep` and the `test_crash_sweep_*` tests after it, with the helper `tests/_landing_crash.py`
  (df-ahua.10).

## Known traps

- **A second run in the same UTC day merges into that day's partition** (df-fs58): its rows first,
  plus each row of the earlier run whose `id` it did not bring
  (`scripts/functions/functions.py::_merge_same_day`). So the day's partition is the union of the
  day's fetches, and a transaction gone between two fetches of one day is judged gone only by the
  next day's fetch ([raw2cleansed](casa.pipeline.raw2cleansed.md)). Raw that only grows, one file per
  fetch, is still the target (`landingAlvo`, df-8x0m.23.10).
- On Windows the raw write fails while another process holds `data.parquet` open
  ([functions](casa.pipeline.functions.md)).
- `ingested_at` is day-granular on purpose (its comment, `landing2raw.py::ingested_at`).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| DataForge tasks → landing: launches `fetch` | [engine-interface.md](../architecture-v2/engine-interface.md); task launch in [engine](../subsystems/engine.md) |
| landing → functions: loaded by `exec` | [scripts-conventions.md](../scripts-conventions.md) |
| landing → Pluggy: HTTP | [getfinance-pluggy-integration.md](../getfinance-pluggy-integration.md) |
| landing → lake: raw partition | none written yet; df-8x0m.23.10 will |
| Target: landing → outras fontes, "Busca dados" (`arquitetura/componentes-alvo.c4::landingAlvo->outrasFontesAlvo`, df-8x0m.23.10; [outrasFontes](outrasFontes.md)) | to be written in df-8x0m.23.10 |

## Target

`landingAlvo`: raw only grows (no day partition rewritten) and a second source enters the same way
(df-8x0m.23.10, an open decision; builds on df-fs58). Not built yet.
