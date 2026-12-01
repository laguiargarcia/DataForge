---
topic: "Agendamento"
read_when: "When moving the OS-scheduler registration out of dataforge/cli.py (df-2kia), or changing how a trigger becomes a scheduler task"
code: []
status: pronto
---

# Agendamento

A box of the target only. **It has no code yet**: bead df-2kia (open) builds it. Today the same
work is private functions of `dataforge/cli.py`, which the triggers API imports
(`dataforge/api/routers/triggers.py:10-14`); see [the CLI's doc](casa.dataforge.cli.md).

## What it will do, and what not

- Register and remove each trigger as a task in the OS scheduler, in a module of its own that the
  CLI (`register-triggers`) and the API (the route that saves a trigger) both call (df-2kia).
- It does not run jobs: the scheduler calls `dataforge scheduled-run`, which stays in the CLI.

## Rules it inherits from today's code

- A cron is stored in UTC and shifted to local time when registered
  (`dataforge/cli.py:559-569`); a DST change needs a new registration.
- A cron the platform cannot register is refused before anything is saved or removed
  (`dataforge/cli.py:572-587`, df-vo3x.3). Task Scheduler takes daily and weekly only.
- Workspace and trigger names are checked before they reach a scheduler
  (`dataforge/cli.py:219`, `tests/test_scheduler_names.py`).
- Windows/WSL goes to Task Scheduler through PowerShell, macOS to launchd, Linux to crontab
  (`dataforge/cli.py:590-623`).

## How to run and test

Not built. The tests that move with the code are `tests/test_scheduler.py`,
`tests/test_windows_task_registration.py`, `tests/test_scheduler_names.py` and
`tests/test_triggers.py`.

## Known traps

- A task registered only "when the user is logged on" missed a run (df-18s6, closed): a task is now
  registered S4U, so it runs whether or not the user is logged on, except
  from WSL or after a declined UAC prompt: those fall back to "only when logged on" and say so
  (`dataforge/cli.py:436-470`; df-18s6, closed). S4U has no network credentials (`dataforge/cli.py:370-374`).
- df-q8j9 (open): the task's default 72 h limit and `IgnoreNew` let one stuck run block days of runs.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| CLI → Agendamento (register-triggers) | none; Python call (df-2kia) |
| API → Agendamento (the trigger the route saves) | none; Python call (df-2kia) |
| Agendamento → [agendador](agendador.md) (PowerShell) | none in `docs/architecture-v2/` |
