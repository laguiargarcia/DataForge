---
topic: "Agendamento"
read_when: "When changing how a trigger or a job's schedule becomes an OS scheduler task (Task Scheduler, launchd, crontab)"
code:
  - dataforge/scheduling.py
status: pronto
---

# Agendamento

The registration of triggers and job schedules in the OS scheduler, `dataforge/scheduling.py`
(df-2kia). The CLI (`register-triggers`, `schedule-sync`) and the API (the route that saves a
trigger) both call it.

## What it does, and what not

- Registers and removes each trigger as a task in the OS scheduler
  (`dataforge/scheduling.py::_platform_register_trigger`, `::_platform_deregister_trigger`); the
  job-schedule path of `schedule-sync` registers each job's `schedule:` (`::_register_windows_task`,
  or goes: df-ahua.16.7).
- It does not run jobs: the scheduler calls `dataforge scheduled-run`, which stays in the CLI.

## Rules

- A trigger's cron is stored in UTC and shifted to local time when registered
  (`dataforge/scheduling.py::_utc_cron_to_local`); a DST change needs a new registration. A job's `schedule:` is not shifted: `schedule-sync` registers it as
  written, as local time (`::_register_windows_task`).
- A cron the platform cannot register is refused before anything is saved or removed
  (`dataforge/scheduling.py::_platform_check_cron`, df-vo3x.3). Task Scheduler takes daily and weekly only.
- Workspace and trigger names are checked before they reach a scheduler
  (`dataforge/scheduling.py::_check_scheduler_names`, `tests/test_scheduler_names.py`).
- Windows/WSL goes to Task Scheduler through PowerShell, macOS to launchd, Linux to crontab
  (`dataforge/scheduling.py::_platform_register_trigger`, `::_platform_deregister_trigger`).
- The logon, the command a task runs and the task settings: [architecture.md](../architecture.md),
  "OS scheduler registration".

## How to run and test

The scheduler is faked in every test: `tests/test_scheduler.py`,
`tests/test_windows_task_registration.py`, `tests/test_scheduler_names.py` and
`tests/test_triggers.py`. Registering for real: `docs/commands.md`, "Registering triggers with the
OS scheduler".

## Known traps

- Two paths register tasks; `schedule-sync` skips a job that a trigger lists, so they never run the
  same job: [agendador](agendador.md), "Rules and invariants".
- A task registered only "when the user is logged on" missed a run (df-18s6, closed); the logon is
  now S4U: [architecture.md](../architecture.md), "OS scheduler registration".
- df-q8j9 (open): the task's default 72 h limit and `IgnoreNew` let one stuck run block days of runs.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| CLI → Agendamento (register-triggers, schedule-sync) | none; Python call |
| API → Agendamento (the trigger the route saves) | none; Python call |
| Agendamento → definição, compat (UTC shift of the cron, DataForge folder, valid names) | none; Python import |
| Agendamento → [agendador](agendador.md) (PowerShell) | none in `docs/architecture-v2/` |
