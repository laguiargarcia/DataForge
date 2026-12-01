---
topic: "bin"
read_when: "Working on the C4 box casaHoje.pipelineHoje.binHoje, casaAlvo.pipelineAlvo.binAlvo or the code it covers"
code:
  - workspaces/GetFinance/bin
status: pronto
---

# bin

`bin/run.sh` and `bin/run.ps1`: leftovers of the old GetFinance repository. Nobody runs them.

## What it does, and what not

Each goes up to a project root, activates `.venv` and runs `dataforge jobs run finance_daily
--workspace GetFinance` (`workspaces/GetFinance/bin/run.sh:4-8`, `bin/run.ps1:1-6`). Prod has no
`.venv` (it is `.venv-prod`) and its trigger calls `dataforge scheduled-run`
(`docs/architecture-v2/engine-interface.md`), so neither script is the real entry point.

## Rules and invariants

None written down.

## How to run and test

No test covers them. Delete or fix them in df-o0cc (open).

## Known traps

- `bin/run.sh:4` goes three levels up, to the repo root, not the workspace, so it activates the
  clone's dev `.venv`.

## Who it talks to

Would call the DataForge CLI (`arquitetura/componentes-pipeline.c4::casaHoje.pipelineHoje.binHoje->casaHoje.dataforgeHoje.cliHoje`); nothing calls them.
