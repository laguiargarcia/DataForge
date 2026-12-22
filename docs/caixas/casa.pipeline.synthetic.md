---
topic: "synthetic"
read_when: "Working on the C4 box casaHoje.pipelineHoje.syntheticHoje, casaAlvo.pipelineAlvo.syntheticAlvo or the code it covers"
code:
  - ninho/financas/pipeline/scripts/synthetic
status: pronto
---

# synthetic

The `fetch` task of `finance_demo`, which runs only in dev and CI, never in prod:
`ninho/financas/pipeline/scripts/synthetic/generate_synthetic_data.py`. It stands in for
[landing](casa.pipeline.landing.md) with no credential and no network. Paths below are under
`ninho/financas/pipeline/`.

## What it does, and what not

- Builds fabricated accounts (one BANK, one CREDIT), transactions, bills and three fixed-income
  holdings in the shape of the Pluggy payloads, and writes one raw partition per entity with the
  same helper landing uses (header of `generate_synthetic_data.py`).
- Two earlier fetches, of transactions only, carry three histories that raw2cleansed's judgement settles
  (`generate_synthetic_data.py::earlier_fetches`, df-5exw.4): a pending replaced by a posted row under a new id,
  a pending that expires, and a card purchase Pluggy stopped sending, which still counts.
- Deterministic: fixed seed and anchor day, never `datetime.now()` (`generate_synthetic_data.py::SEED`, `::ANCHOR`); the main
  fetch is the anchor day (`::ingestion_date`).
- It does not change the transforms: a field they need is added here (its header).
- The holdings get derived identities and reach `dim_investment` under their own names, which are
  distinct and readable because no alias is seeded (`generate_synthetic_data.py::INVESTMENT_NAMES`).

## Rules and invariants

- **Writes only into an empty raw or one it wrote**: otherwise it exits 1 before a byte
  (`generate_synthetic_data.py::raw_root`). It then leaves a `SYNTHETIC` marker file (`::SYNTHETIC_MARKER`), which makes
  [landing](casa.pipeline.landing.md) refuse that raw.
- One attempt: the refusal is deterministic (the comment over `fetch` in `jobs/finance_demo/job.yaml`). Every writing
  task of the demo waits for `fetch`, so on a checkout with real data the job writes nothing and
  ends failed (header of `jobs/finance_demo/job.yaml`).

## How to run and test

```bash
export DATAFORGE_HOME=$PWD                   # the worktree you work in
dataforge run GetFinance finance_demo        # whole pipeline on synthetic data, ~6 s
```

Tests: `tests/test_finance_demo.py` (the demo run, and its tasks equal to `finance_daily`'s but
for `fetch` and the seed, and `calendar` waits for `fetch`).

## Known traps

- The accounts come in one fetch only, so there is one balance snapshot: the demo's `conferencia_saldo` has no
  interval and writes none (the comment over `generate_synthetic_data.py::accounts`).
- Sign conventions of the generator were wrong once and fixed (memory
  `getfinance-show-generator-sign-conventions`).
- Every value is fabricated; keep any new one obviously fake (CLAUDE.md, "No real value leaves the
  machine").
- To go from the demo to real data, delete `data/` (`scripts/landing/landing2raw.py::SYNTHETIC_MARKER`).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| DataForge tasks → synthetic: launches `fetch` of `finance_demo` | [engine-interface.md](../architecture-v2/engine-interface.md) |
| synthetic → functions: `exec` | [scripts-conventions.md](../scripts-conventions.md) |
| synthetic → lake: writes the synthetic raw | none written |
