---
topic: "Agendamento"
read_when: "When moving the OS-scheduler registration out of dataforge/cli.py (df-2kia), or changing how a trigger becomes a scheduler task"
code: []
status: pronto
---

# Agendamento

A box of the target only. **It has no code yet**: bead df-2kia (open) builds it. Today the same
work is private functions of `dataforge/cli.py`; who calls them: [the CLI's doc](casa.dataforge.cli.md).

## What it will do, and what not

- Register and remove each trigger as a task in the OS scheduler, in a module of its own that the
  CLI (`register-triggers`) and the API (the route that saves a trigger) both call (df-2kia); the
  job-schedule path of `schedule-sync` (`_register_windows_task`) moves with it, or goes (df-620e).
- It does not run jobs: the scheduler calls `dataforge scheduled-run`, which stays in the CLI.

## Rules it inherits from today's code

- A trigger's cron is stored in UTC and shifted to local time when registered
  (`dataforge/cli.py::_utc_cron_to_local`); a DST change needs a new registration. A job's `schedule:` is not shifted: `schedule-sync` registers it as
  written, as local time (`::_register_windows_task`).
- A cron the platform cannot register is refused before anything is saved or removed
  (`dataforge/cli.py::_platform_check_cron`, df-vo3x.3). Task Scheduler takes daily and weekly only.
- Workspace and trigger names are checked before they reach a scheduler
  (`dataforge/cli.py::_check_scheduler_names`, `tests/test_scheduler_names.py`).
- Windows/WSL goes to Task Scheduler through PowerShell, macOS to launchd, Linux to crontab
  (`dataforge/cli.py::_platform_register_trigger`, `::_platform_deregister_trigger`).

## How to run and test

Not built. The tests that move with the code are `tests/test_scheduler.py`,
`tests/test_windows_task_registration.py`, `tests/test_scheduler_names.py` and
`tests/test_triggers.py`.

## Known traps

- Two paths register tasks, and a `schedule-sync` in prod would add a second daily run beside the
  trigger's: [agendador](agendador.md), "Rules and invariants" (df-620e).
- A task registered only "when the user is logged on" missed a run (df-18s6, closed); the logon is
  now S4U: [architecture.md](../architecture.md), "OS scheduler registration".
- df-q8j9 (open): the task's default 72 h limit and `IgnoreNew` let one stuck run block days of runs.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| CLI → Agendamento (register-triggers) | none; Python call (df-2kia) |
| API → Agendamento (the trigger the route saves) | none; Python call (df-2kia) |
| Agendamento → [agendador](agendador.md) (PowerShell) | none in `docs/architecture-v2/` |
