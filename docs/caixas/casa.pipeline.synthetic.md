---
topic: "synthetic"
read_when: "Working on the C4 box casaHoje.pipelineHoje.syntheticHoje or the code it covers"
code:
  - workspaces/GetFinance/scripts/synthetic
status: pronto
---

# synthetic

The `fetch` task of `finance_demo`, which runs only in dev and CI, never in prod:
`workspaces/GetFinance/scripts/synthetic/generate_synthetic_data.py`. It stands in for
[landing](casa.pipeline.landing.md) with no credential and no network. Paths below are under
`workspaces/GetFinance/`.

## What it does, and what not

- Builds fabricated accounts (one BANK, one CREDIT), transactions, bills and three fixed-income
  holdings in the shape of the Pluggy payloads, and writes one raw partition per entity with the
  same helper landing uses (`generate_synthetic_data.py:6-10`, `:226-232`).
- Deterministic: fixed seed and anchor day, never `datetime.now()` (`:26-29`); the partition is
  the anchor day (`:44-45`).
- It does not change the transforms: a field they need is added here (`:7-9`).
- Holding ids must match `config/investments.synthetic.yaml` so they reach `dim_investment`
  (`generate_synthetic_data.py:9-10`, `:207`).

## Rules and invariants

- **Writes only into an empty raw or one it wrote**: otherwise it exits 1 before a byte
  (`generate_synthetic_data.py:35-40`). It then leaves a `SYNTHETIC` marker file (`:41-42`), which makes
  [landing](casa.pipeline.landing.md) refuse that raw (`scripts/landing/landing2raw.py:12-20`).
- One attempt: the refusal is deterministic (`jobs/finance_demo/job.yaml:22-31`). Every writing
  task of the demo waits for `fetch`, so on a checkout with real data the job writes nothing and
  ends failed (`jobs/finance_demo/job.yaml:6-8`).

## How to run and test

```bash
export DATAFORGE_HOME=$PWD                   # the worktree you work in
dataforge run GetFinance finance_demo        # whole pipeline on synthetic data, ~6 s
```

Tests: `tests/test_finance_demo.py` (the demo run, and its tasks equal to `finance_daily`'s but
for `fetch`, the seed and the holdings map, and `calendar` waits for `fetch`; `jobs/finance_demo/job.yaml:4-6`).

## Known traps

- One fetch is one balance snapshot, so the demo's `conferencia_saldo` has no interval and writes
  none (`generate_synthetic_data.py:48-50`).
- Sign conventions of the generator were wrong once and fixed (memory
  `getfinance-show-generator-sign-conventions`).
- Every value is fabricated; keep any new one obviously fake (CLAUDE.md, "No real value leaves the
  machine").
- To go from the demo to real data, delete `data/` (`scripts/landing/landing2raw.py:14`).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| DataForge tasks → synthetic: launches `fetch` of `finance_demo` | [engine-interface.md](../architecture-v2/engine-interface.md) |
| synthetic → functions: `exec` (`generate_synthetic_data.py:24`) | [scripts-conventions.md](../scripts-conventions.md) |
| synthetic → lake: writes the synthetic raw | none written |
