---
topic: "Agendador do Windows"
read_when: "Working on the C4 box agendadorHoje, agendadorAlvo or the code it covers"
code:
  - dataforge/cli.py
status: pronto
---

# Agendador do Windows

An **external system**: the Windows Task Scheduler of the house PC. No code of this repository is
the scheduler; DataForge only registers tasks in it and is called by it. Today and target are the
same box (`agendadorHoje`, `agendadorAlvo`); in the target, registration moves out of the CLI into
its own module (df-2kia, `casa.dataforge.agendamento.md`; `arquitetura/componentes-alvo.c4::agendamentoAlvo->agendadorAlvo`).

## What it does, and what not

- Runs `dataforge scheduled-run -- <workspace> <trigger>` at each trigger's time, one task per
  enabled trigger (`dataforge/cli.py::_register_windows_trigger`, the action line from
  `::_windows_action_line`). For a disabled trigger `scheduled-run` only prints
  `scheduled-run: trigger <name> disabled, skipping` and exits 0; else it runs its jobs
  ([the CLI's doc](casa.dataforge.cli.md), "Runs"), then POSTs `/api/triggers/notify`,
  fire-and-forget, and the server only logs it (`dataforge/cli.py::scheduled_run`,
  `dataforge/api/__init__.py::notify`).
- It does **not** retry: Task Scheduler does not restart a task whose action exits non-zero
  (df-muzy, `dataforge/cli.py::_WINDOWS_TASK_SETTINGS`). It does **not** replay missed runs (df-413, decided no-op);
  only `-StartWhenAvailable` runs a missed slot once the PC is on (`::_WINDOWS_TASK_SETTINGS`).

## Rules and invariants

- Two paths register tasks. `register-triggers` makes `\DataForge\<ws>\trigger\<name>`, which runs
  `dataforge scheduled-run -- <ws> <trigger>` (`dataforge/cli.py::_register_windows_trigger`); `schedule-sync` makes
  `\DataForge\<ws>\<job>` for every job with a `schedule:`, which runs `dataforge run -- <ws> <job>`
  (`dataforge/cli.py::_register_windows_task`, `::schedule_sync`). The two never run the same job: `schedule-sync` skips a job that any trigger
  lists, enabled or not, in any workspace (`dataforge/cli.py::_jobs_run_by_triggers`), because a second
  fetch the same UTC day merges into the raw partition (df-fs58); and no GetFinance job has a `schedule:`
  (`workspaces/GetFinance/tests/test_job_wiring.py::test_no_job_carries_a_schedule_because_the_triggers_run_them`).
  Prod has only the trigger tasks (checked 2026-12-01).
- A disabled trigger file removes its task on `register-triggers` (`dataforge/cli.py::_register_one_trigger`).
- The UTC shift of a trigger's cron (a job's `schedule:` is registered as written), the S4U logon
  and its two fallbacks, and the task settings: `docs/architecture.md`, "OS scheduler registration".

## How to run and test

- Register: `docs/commands.md`, "Registering triggers with the OS scheduler" (elevated
  PowerShell, prod's `dataforge.exe`). Check with `schtasks /Query /TN '\DataForge\<ws>\trigger\<name>' /XML`.
- Tests (Linux, scheduler faked): `tests/test_triggers.py`, `tests/test_scheduler.py`,
  `tests/test_scheduler_names.py`, and for the logon and its fallbacks `tests/test_windows_task_registration.py`.

## Known traps

- The daily trigger runs `finance_daily` around 06:00; do not run jobs or deploy between 05:30 and
  06:30, nor near the Sunday backup (`docs/commands.md`, "Running a prod job by hand").
- A job run from WSL is outside the Windows job queue (df-1mdh.10): it can collide with the
  scheduled run on the same tables.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| agendador → CLI, `dataforge scheduled-run` (`arquitetura/componentes-dataforge.c4::agendadorHoje->cliHoje`, `arquitetura/alvo.c4::agendadorAlvo->dataforgeAlvo`, `arquitetura/componentes-alvo.c4::agendadorAlvo->cliAlvo`) | `docs/architecture-v2/engine-interface.md` (scheduled-run runs the trigger's jobs like `run`) |
| CLI → agendador, registers and removes each trigger (`arquitetura/componentes-dataforge.c4::cliHoje->agendadorHoje`, `arquitetura/alvo.c4::dataforgeAlvo->agendadorAlvo`, `arquitetura/componentes-alvo.c4::cliAlvo->agendadorAlvo`, `::agendamentoAlvo->agendadorAlvo`) | no v2 contract; the rules are `docs/architecture.md`, "OS scheduler registration"; target module in df-2kia |
