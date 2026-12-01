---
topic: "landing"
read_when: "Working on the C4 box casaHoje.pipelineHoje.landingHoje, casaAlvo.pipelineAlvo.landingAlvo or the code it covers"
code:
  - workspaces/GetFinance/scripts/landing
status: pronto
---

# landing

The `fetch` task of `finance_daily` (`jobs/finance_daily/job.yaml:22`): one script,
`workspaces/GetFinance/scripts/landing/landing2raw.py`. Paths below are under `workspaces/GetFinance/`.

## What it does, and what not

- For each Pluggy item in `ITEM_IDS` it lists accounts, their transactions, the bills of CREDIT
  accounts and the item's investments (`scripts/landing/landing2raw.py:37-60`), tags transactions
  and bills with their `accountId` (`:43`, `:53`), stamps every record with `ingested_at`, the UTC
  day (`:22-29`, `:62-63`), and writes one parquet partition per entity,
  `raw/<entity>/ingestion_date=<day>/data.parquet` (`:65-76`).
- Every value is written as text (`scripts/functions/functions.py:231`); typing is raw2cleansed's job
  ([raw2cleansed](casa.pipeline.raw2cleansed.md)).
- It does not clean, dedupe or validate: no `validate()` call here.
- The Pluggy client and the partition writer are in `scripts/functions/functions.py`
  ([functions](casa.pipeline.functions.md)).

## Rules and invariants

- **All fetches before any write** (df-ahua.10.1, `landing2raw.py:35-36`): a failed Pluggy call
  raises, so a failed attempt writes nothing and the retry starts from the same disk.
- **Atomic partition write** (df-ahua.10.5): temp file, fsync, `os.replace`
  (`functions.py:232-242`).
- **Refuses the demo's raw**: a `SYNTHETIC` file in the raw root means `finance_demo` wrote it, and
  the task exits 1 before any call (`landing2raw.py:12-20`). The mirror rule is in
  [synthetic](casa.pipeline.synthetic.md).
- An entity with no records writes no partition (`:65-76`).

## How to run and test

- Runs only in prod, from the trigger or by hand (see CLAUDE.md, "Any session may run any prod
  job"); needs `.env` with the Pluggy credentials and `ITEM_IDS` (`functions.py:21`).
- Retry is per task: 7 attempts 300 s apart to wait for the network at wake-up
  (`jobs/finance_daily/job.yaml:17-29`, df-muzy).
- Tests with a fake Pluggy, no network: `tests/test_landing2raw.py`,
  `tests/test_landing2raw_fake_pluggy.py`, `tests/test_pluggy_client.py`; crash sweep of the raw
  partition in `tests/test_landing2raw_fake_pluggy.py:863-955`, with the helper `tests/_landing_crash.py`
  (df-ahua.10).

## Known traps

- **A second run in the same UTC day replaces that day's partition** (df-fs58, open): what only the
  first fetch saw is lost. `reprocess.py`'s docstring still says raw is never rewritten; it is wrong.
- On Windows `os.replace` fails while another process holds `data.parquet` open, and the task
  fails (`functions.py:235-236`).
- `ingested_at` is day-granular on purpose (`landing2raw.py:24-28`).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| DataForge tasks → landing: launches `fetch` | [engine-interface.md](../architecture-v2/engine-interface.md); task launch in [engine](../subsystems/engine.md) |
| landing → functions: loaded by `exec` (`landing2raw.py:6`) | [scripts-conventions.md](../scripts-conventions.md) |
| landing → Pluggy: HTTP | [getfinance-pluggy-integration.md](../getfinance-pluggy-integration.md) |
| landing → lake: raw partition | none written yet; df-8x0m.23.10 will |
| Target: landing → outras fontes, "Busca dados" (`arquitetura/componentes-alvo.c4:898`, df-8x0m.23.10; [outrasFontes](outrasFontes.md)) | to be written in df-8x0m.23.10 |

## Target

`landingAlvo`: raw only grows (no day partition rewritten) and a second source enters the same way
(df-8x0m.23.10, an open decision; builds on df-fs58). Not built yet.
