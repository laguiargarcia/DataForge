---
topic: "Outras fontes"
read_when: "Working on the C4 box outrasFontesAlvo or the code it covers"
code: []
status: pronto
---

# Outras fontes

**Target only, external, and not built.** A second data source for the pipeline, beside Pluggy
(`arquitetura/alvo.c4::outrasFontesAlvo`, tag `#novo`). No code exists. The decision bead df-8x0m.23.10 (open)
defines it: raw becomes an archive that only grows, and a source is whatever delivers data in the
form raw takes, entering by the same path as Pluggy. Its doc will be
`docs/architecture-v2/raw-and-sources.md`, not written yet.

## What it would do, what it does not

- Deliver data the pipeline fetches into raw, like Pluggy's `fetch` task of `finance_daily`
  (`arquitetura/alvo.c4::pipelineAlvo->pluggyAlvo`, `::pipelineAlvo->outrasFontesAlvo`). The example in df-8x0m.23.10 is a statement imported by hand.
- Today the bank statement PDFs do **not** come in this way: they go to their own folder and task
  (`casa.extratos.md`).

## Rules and invariants

Proposed in the decision bead df-8x0m.23.10, not yet approved by Lucas: raw is an archive that only
grows (nothing fetched is lost); a source is whatever delivers data in the form raw takes; a second
source enters by the same path as Pluggy.

## How to run and test

Nothing to run: no code exists (df-8x0m.23.10).

## Known traps

- Today a second `finance_daily` fetch the same UTC day merges into that day's raw partition by `id`
  (df-fs58): no id is lost, but the later row of an id overwrites the earlier one. The append-only
  rule of df-8x0m.23.10 must end that before a second source joins.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| pipeline → outras fontes, "Busca dados" (`arquitetura/alvo.c4::pipelineAlvo->outrasFontesAlvo`, `arquitetura/componentes-alvo.c4::landingAlvo->outrasFontesAlvo`, bead df-8x0m.23.10) | to be written in df-8x0m.23.10 (`raw-and-sources.md`) |
