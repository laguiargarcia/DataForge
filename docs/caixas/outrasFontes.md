---
topic: "Outras fontes"
read_when: "Working on the C4 box outrasFontesAlvo or the code it covers"
code: []
status: pronto
---

# Outras fontes

**Target only, external, and not built.** A second data source for the pipeline, beside Pluggy
(`arquitetura/alvo.c4::outrasFontesAlvo`, tag `#novo`). No code exists. The contract is
[raw-and-sources.md](../architecture-v2/raw-and-sources.md) (df-8x0m.23.10): the bank's own file, entering
by its own path and reconciled against Pluggy line by line. What is left to build is the closed card bill
(PDF, OFX or CSV; df-lxdb).

## What it would do, what it does not

- Deliver bank files the pipeline keeps whole in raw and turns into the common transaction shape
  (`arquitetura/alvo.c4::pipelineAlvo->outrasFontesAlvo`), by its own path, not Pluggy's `fetch` task.
- The account statement (PDF or OFX) already comes in and is checked, but **not** by this box: it goes to its
  own folder and tasks (`casa.extratos.md`).

## Rules and invariants

Approved by Lucas on 2026-12-10 ([raw-and-sources.md](../architecture-v2/raw-and-sources.md)): raw
only grows; each source enters by its own path; the original is kept and never overwritten, every row
says its source, and the cleansed table comes out in the same transaction shape.

## How to run and test

Nothing to run: no code exists (df-lxdb).

## Known traps

- Today a second `finance_daily` fetch the same UTC day is appended to that day's raw file
  (df-5exw.1), which is rewritten whole each time; the target of
  [raw-and-sources.md](../architecture-v2/raw-and-sources.md) is no rewrite at all.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| pipeline → outras fontes, "Busca dados" (`arquitetura/alvo.c4::pipelineAlvo->outrasFontesAlvo`, `arquitetura/componentes-alvo.c4::landingAlvo->outrasFontesAlvo`, bead df-lxdb) | [raw-and-sources.md](../architecture-v2/raw-and-sources.md) |
