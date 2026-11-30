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
its own module (df-2kia, `casa.dataforge.agendamento.md`; `arquitetura/componentes-alvo.c4:600`).

## What it does, what it does not

- Runs `dataforge scheduled-run -- <workspace> <trigger>` at each trigger's time, one task per
  enabled trigger (`dataforge/cli.py:475`, the action line at `dataforge/cli.py:484`).
- `scheduled-run` (`dataforge/cli.py:932`) loads the trigger, skips it when disabled, and runs its
  jobs; then pokes the API at `/api/triggers/notify` so an open GUI refreshes (`dataforge/cli.py:990`).
- It does **not** retry: Task Scheduler does not restart a task whose action exits non-zero
  (df-muzy, `dataforge/cli.py:383`). It does **not** replay missed runs (df-413, decided no-op);
  only `-StartWhenAvailable` runs a missed slot once the PC is on (`dataforge/cli.py:386`).

## Rules and invariants

- Cron is stored in UTC; the OS task gets the local time (`dataforge/cli.py:564`).
- Logon is S4U: runs logged on or not, no password, but no network shares, mapped drives or
  DPAPI (`dataforge/cli.py:375`). Non-elevated registration gets UAC per trigger and may fall back
  to "only when logged on" (`dataforge/cli.py:379`).
- A disabled trigger file removes its task on `register-triggers` (`dataforge/cli.py:1068`).
- Rules and costs in full: `docs/architecture.md`, "OS scheduler registration".

## How to run and test

- Register: `docs/commands.md`, "Registering triggers with the OS scheduler" (elevated
  PowerShell, prod's `dataforge.exe`). Check with `schtasks /Query /TN '\DataForge\<ws>\trigger\<name>' /XML`.
- Tests (Linux, scheduler faked): `tests/test_triggers.py`, `tests/test_scheduler.py`,
  `tests/test_scheduler_names.py`.

## Known traps

- The daily trigger runs `finance_daily` around 06:00; do not run jobs or deploy between 05:30 and
  06:30, nor near the Sunday backup (CLAUDE.md, "Any session may run any prod job").
- A job run from WSL is outside the Windows job queue (df-1mdh.10): it can collide with the
  scheduled run on the same tables.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| agendador → CLI, `dataforge scheduled-run` (`arquitetura/componentes-dataforge.c4:133`, `arquitetura/alvo.c4:152`, `arquitetura/componentes-alvo.c4:926`) | `docs/architecture-v2/engine-interface.md` (scheduled-run runs the trigger's jobs like `run`) |
| CLI → agendador, registers and removes each trigger (`arquitetura/componentes-dataforge.c4:145`, `arquitetura/alvo.c4:153`, `arquitetura/componentes-alvo.c4:451`, `:600`) | no v2 contract; the rules are `docs/architecture.md`, "OS scheduler registration"; target module in df-2kia |
