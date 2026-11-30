---
topic: "Deploy"
read_when: "When using or changing dataforge deploy (workspace-to-workspace copy, ledger, rollback); not for the prod deploy"
code:
  - dataforge/deploy
status: pronto
---

# Deploy

The deploy of one workspace's files into another (`dataforge deploy`). It is **not** the prod
deploy: that is `scripts/prod/deploy.sh` ([commands.md](../commands.md), "Updating prod"). Prod
has one workspace, so this box has no use there today.

## What it does, and what not

- **Plan.** `build_plan` pairs source and target files of a pipeline and marks each add, modify,
  delete, protected or ignored (`dataforge/deploy/plan.py`, `dataforge/deploy/models.py`;
  `.deployignore` in `dataforge/deploy/ignore.py`).
- **Apply and roll back.** `apply_plan` writes the plan and records it in the ledger
  (`dataforge/deploy/apply.py:86`); `rollback_last` undoes the last entry
  (`dataforge/deploy/rollback.py:22`). The ledger is a content-addressed blob store with an
  append-only log in `<target>/deploy/.ledger/` (`dataforge/deploy/ledger.py:38-52`).
- **Facade.** `service.py` is the entry for the CLI and the API (`dataforge/deploy/service.py:29-112`);
  `deploy/cli.py` is the Typer sub-app. The GUI panel calls the API over HTTP and imports only the
  plan's types (`dataforge/gui/panels/deploy.py:1-4`, `:30`).
- After a deploy or rollback the CLI asks the running server to reconcile the touched triggers
  with the OS scheduler; any failure of that call only warns, and with `quiet` (`run --json`)
  nothing is shown (`dataforge/deploy/cli.py:24-58`).

## Rules and invariants

- Crash-safe: files are written atomically (temp + `os.replace`, `dataforge/deploy/ledger.py:11`)
  and a failure mid-batch still records what was written (`bd memories dataforge-deploy-apply`).
- The ledger is never a deploy or prune target (`dataforge/deploy/plan.py:51`).
- Prune keeps every file the source has (df-gl6, `dataforge/deploy/plan.py:173-178`); with an
  empty source it skips the prune and warns, and the rest of the plan applies
  (`dataforge/deploy/plan.py:195-203`).

## How to run and test

`dataforge deploy --help`. Tests: `tests/test_deploy_*.py` (unit and `_properties`),
`tests/test_crash_sweep_deploy.py`, `tests/test_gui_deploy.py`.

## Known traps

- df-gl6: a prune with source equal to target deleted every target file; fixed, and the tests that
  relied on empty sources changed (`bd memories deploy-prune-gl6`).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| Deploy → pipeline (copies jobs, scripts, config, triggers, apps) | none in `docs/architecture-v2/` |
| Deploy → API (reconcile triggers) | [api](../subsystems/api.md) |
| CLI, API → Deploy | none; Python import |
| GUI → Deploy (plan types only) | none; Python import |
| Deploy → definição (yamlio), compat | [compat](../subsystems/compat.md) |

Target: a candidate to leave or freeze, open in df-8x0m.23.3.
