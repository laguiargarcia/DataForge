---
topic: "landing"
read_when: "Working on the C4 box casaHoje.pipelineHoje.landingHoje, casaAlvo.pipelineAlvo.landingAlvo or the code it covers"
code:
  - ninho/financas/pipeline/scripts/landing
status: pronto
---

# landing

The `fetch` task of `finance_daily` (`jobs/finance_daily/job.yaml`),
`ninho/financas/pipeline/scripts/landing/landing2raw.py`, the `rede` task before it and the `novidade` task of the job
`coleta` (both below), and its task `fetch_extratos`,
`ninho/financas/pipeline/scripts/landing/email2extratos.py` (df-maqba.4), which reads the owner's mailbox and
keeps the statements the bank sent in the statement folder: [Caixa de e-mail](email.md) and
[Extratos em PDF](casa.extratos.md) say what it does, and the rest of this doc is about `fetch`. Paths
below are under `ninho/financas/pipeline/`.

## What it does, and what not

- For each Pluggy item of the items table of the app database that is not removed (`scripts/functions/functions.py::pluggy_items`, df-qrc49.3), in the order of its number, it reads the item itself, then lists its accounts, their transactions, the bills of CREDIT
  accounts and the item's investments (the item: `GET /items/{id}`, its `status`,
  `lastUpdatedAt` and `consentExpiresAt`, with `item`, its number in that table; df-hm2fm, df-favtx; and how its
  last sync went: `executionStatus`, `nextAutoSyncAt` and, from `statusDetail.transactions`, `transactionsIsUpdated`
  (`True`/`False`) and `transactionsLastUpdatedAt`, null when the Pluggy gives none; df-gfr7f, which nothing reads yet), stamps every record with `ingested_at`, the fetch's UTC instant
  (`YYYY-MM-DDTHH:MM:SS.ffffffZ`, df-5exw.1), and writes one parquet partition per entity and UTC day, `raw/<entity>/ingestion_date=<day>/data.parquet`
  (`scripts/landing/landing2raw.py`).
- An item Pluggy no longer has (`GET /items/{id}` answers 404, df-6kpd8) does not stop the others: its row lands with the
  status `NOT_FOUND` (`functions.py::ITEM_GONE`), nothing else is asked of it, and `transform_accounts` warns by its
  number (`::gone_item_rule`). A 404 of any other route is a failed call.
- Every value is written as text (`scripts/functions/functions.py::write_parquet_partition`); typing is raw2cleansed's job
  ([raw2cleansed](casa.pipeline.raw2cleansed.md)).
- It does not clean, dedupe a fetch or validate: no `validate()` call in `landing2raw.py`.
- The Pluggy client and the partition writer are in `scripts/functions/functions.py`
  ([functions](casa.pipeline.functions.md)).

## The coleta condicional (df-7p0bm.2)

The job `coleta` (`jobs/coleta/job.yaml`, no schedule) is the daily job only when the Pluggy has something new; the
ninho asks for it when a bank is connected and through `POST /api/financas/coleta`, which the Finanças screen opening and the Atualizar agora of a bank are to call (df-7p0bm.3; `docs/caixas/casa.ninho.financasNinho.md`). Its first task, `novidade`
(`scripts/landing/novidade.py`), asks `GET /items/{id}` of each item the fetch walks (the app's items table, df-qrc49.3) and compares its `lastUpdatedAt`
with the newest one `raw/items` holds for the same id, over every fetch:

- nothing newer: it exits with the engine's skip code (`scripts/functions/functions.py::SKIP_EXIT_CODE`,
  [engine](../subsystems/engine.md), "A task that skips itself"), the run ends a success in a second or two and
  writes nothing;
- a newer `lastUpdatedAt`, or an id `raw/items` never had (a reconnect gives a new id): exit 0, and the task
  `diario` runs `finance_daily` whole as a sub-job, with the same run id;
- an item with status `LOGIN_ERROR` (its MeuPluggy authorization ran out) whose latest fetch in `raw/items` did not
  have it: exit 0 too, so the fetch lands the status and the daily's check puts the notice on the Finanças screen in
  the same run (df-nwxln; its lists come back empty, which removes nothing, as in every 06:00 run until it is
  reconnected). Once `raw/items` has the status it is no longer news;
- an item Pluggy no longer has (`NOT_FOUND`, df-6kpd8): the same, news once; nothing is asked of its lists, and the notice
  stays until the item is disconnected on the Bancos screen;
- an item whose latest fetch had either status and that is back, even with the same `lastUpdatedAt`: exit 0, so the
  notice clears.

The key is the item's id (`raw.items.id`), never `raw.items.item` (its position, later the row of the app's item
table, df-qrc49.3); the output names items by position only. Tests: `tests/test_novidade.py`, and how the job
ends in each case, `tests/test_job_wiring.py`.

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
  job"); needs `.env` with the Pluggy credentials.
- Retry is per task: the task `rede` (`scripts/landing/rede.py`) waits for the network at wake-up, 7 attempts
  300 s apart (df-muzy), and passes on any HTTP answer of the Pluggy; `fetch`, after it, tries 3 times 30 s apart,
  so a coleta asked for from the screen does not hold the workspace for half an hour (the comments over both in
  `jobs/finance_daily/job.yaml`, df-7p0bm.2).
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
| landing → lake: raw partition | [raw-and-sources.md](../architecture-v2/raw-and-sources.md) |
| landing → mailbox and landing → statement folder (`fetch_extratos`) | [Caixa de e-mail](email.md), [Extratos em PDF](casa.extratos.md) |
| Target: landing → outras fontes, "Busca dados" (`arquitetura/componentes-alvo.c4::landingAlvo->outrasFontesAlvo`, df-lxdb; [outrasFontes](outrasFontes.md)) | [raw-and-sources.md](../architecture-v2/raw-and-sources.md) |

## Target

`landingAlvo`: raw only grows (no day partition rewritten: today a second fetch of the day rewrites
the day's file with the fetch appended, df-8x0m.23.78), and a second source enters by its own path
(df-lxdb). Contract: [raw-and-sources.md](../architecture-v2/raw-and-sources.md). Not built yet.
