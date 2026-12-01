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
its own module (df-2kia, `casa.dataforge.agendamento.md`; `arquitetura/componentes-alvo.c4:580`).

## What it does, and what not

- Runs `dataforge scheduled-run -- <workspace> <trigger>` at each trigger's time, one task per
  enabled trigger (`dataforge/cli.py:473`, the action line at `dataforge/cli.py:482`).
- `scheduled-run` (`dataforge/cli.py:930`) loads the trigger, skips it when disabled, and runs its
  jobs; then POSTs `/api/triggers/notify`, fire-and-forget (`dataforge/cli.py:988`); the server only
  logs it (`dataforge/api/__init__.py:130-134`).
- It does **not** retry: Task Scheduler does not restart a task whose action exits non-zero
  (df-muzy, `dataforge/cli.py:381`). It does **not** replay missed runs (df-413, decided no-op);
  only `-StartWhenAvailable` runs a missed slot once the PC is on (`dataforge/cli.py:384`).

## Rules and invariants

- Two paths register tasks. `register-triggers` makes `\DataForge\<ws>\trigger\<name>`, which runs
  `dataforge scheduled-run -- <ws> <trigger>` (`dataforge/cli.py:473-482`); `schedule-sync` makes
  `\DataForge\<ws>\<job>` for every job with a `schedule:`, which runs `dataforge run -- <ws> <job>`
  (`dataforge/cli.py:624-632`, `:997-1033`). `finance_daily` has `schedule: "0 6 * * *"`
  (`jobs/finance_daily/job.yaml:2`), so a `schedule-sync` in prod would add a second 06:00 run beside
  the `daily` trigger, and a second fetch the same UTC day replaces the raw partition (df-fs58).
  Prod has only the trigger tasks (checked 2026-12-01); do not run `schedule-sync` there (df-620e).
- A trigger's cron is stored in UTC and the OS task gets the local time (`dataforge/cli.py:562`, `:599`).
  A job's `schedule:` is not shifted: `schedule-sync` registers it as written, as local time (`dataforge/cli.py:626-632`).
- Logon is S4U: runs logged on or not, no password, but no network shares, mapped drives or
  DPAPI (`dataforge/cli.py:370-374`). Two cases fall back to "only when logged on" and say so:
  registering from WSL (`dataforge/cli.py:449-456`), and a non-elevated registration whose UAC
  prompt is declined (`dataforge/cli.py:460-470`).
- A disabled trigger file removes its task on `register-triggers` (`dataforge/cli.py:1066`).
- Rules and costs in full: `docs/architecture.md`, "OS scheduler registration".

## How to run and test

- Register: `docs/commands.md`, "Registering triggers with the OS scheduler" (elevated
  PowerShell, prod's `dataforge.exe`). Check with `schtasks /Query /TN '\DataForge\<ws>\trigger\<name>' /XML`.
- Tests (Linux, scheduler faked): `tests/test_triggers.py`, `tests/test_scheduler.py`,
  `tests/test_scheduler_names.py`, and for the logon and its fallbacks `tests/test_windows_task_registration.py`.

## Known traps

- The daily trigger runs `finance_daily` around 06:00; do not run jobs or deploy between 05:30 and
  06:30, nor near the Sunday backup (CLAUDE.md, "Any session may run any prod job").
- A job run from WSL is outside the Windows job queue (df-1mdh.10): it can collide with the
  scheduled run on the same tables.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| agendador → CLI, `dataforge scheduled-run` (`arquitetura/componentes-dataforge.c4:125`, `arquitetura/alvo.c4:152`, `arquitetura/componentes-alvo.c4:906`) | `docs/architecture-v2/engine-interface.md` (scheduled-run runs the trigger's jobs like `run`) |
| CLI → agendador, registers and removes each trigger (`arquitetura/componentes-dataforge.c4:137`, `arquitetura/alvo.c4:153`, `arquitetura/componentes-alvo.c4:441`, `:580`) | no v2 contract; the rules are `docs/architecture.md`, "OS scheduler registration"; target module in df-2kia |
