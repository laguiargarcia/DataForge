---
topic: Operations contract (how the ninho server stays on, how a deploy stops and starts it, how dev and prod differ, who is told when the pipeline fails)
read_when: Changing how the ninho server starts on the prod machine, what a deploy does to a running server, where a backup is written, or how a failed job or a data warning reaches a person; building the automatic deploy
related_issues: [df-8x0m.23.9, df-8x0m.23.66, df-8x0m.23.67, df-8x0m.23.68, df-8x0m.23.58, df-8x0m.19, df-hsey, df-ahua.3.2, df-8x0m.23]
code:
  - scripts/prod
status: pronto
---

# Operations contract: the prod machine ↔ what runs on it

A starting plan, not a frozen spec (see `README.md`). Decided by Lucas on 2026-12-01
(df-8x0m.23.9); the last section names the beads that build it.

Today (`docs/commands.md`, "Updating prod" and "Prod is busy"): the ninho server starts with the
machine and comes back after a crash (built, df-8x0m.23.66); a deploy stops at "prod is
busy" until a session stops the server, runs the deploy and starts it again; the weekly backup zip
stays on the same disk; and when the daily job failed nobody was told, until its notice went to
the file the finance screen shows (df-hsey, df-ahua.3.2).

## What crosses

| Thing | Agreed |
| --- | --- |
| **The server stays on** | One task of the Windows Task Scheduler, `\ninho\servidor`, runs the start script when the machine starts (not "when the user logs on": df-18s6), and the start script starts the server again when it dies. The loop is in the script because the scheduler does not restart a task whose action exits non-zero (tested, df-muzy). The deploy installs the start script and the script that registers the task; Lucas runs that one once in an elevated Windows console (administrator permission, no password). No new service manager: the scheduler already fires the jobs. |
| **Its configuration** | One file in the prod folder that no deploy writes, `ninho-servidor.env` (beside `ninho-dados/`), with the values the server reads: `NINHO_WORKSPACE`, `NINHO_BANCO` and, only to point at another DataForge than the venv's own, `NINHO_DATAFORGE`; optional, only when the workspace is not `<home>/workspaces/<its folder's name>` (it is on prod), `NINHO_DATAFORGE_HOME`, the engine's home, with the workspace then known by the name its `workspace.yaml` gives (df-8x0m.23.14.1). The start script reads it at each start. The register script, run by Lucas, writes it with that folder's values when it does not exist. No value of it is in the repository. |
| **A deploy with the server up** | The deploy does it all by itself: refuses inside the closed windows (05:30 to 06:30, Sunday near 10:00) and while a job runs; stops the server through its task; installs; starts it; then runs the smoke test. A failed smoke test rolls back to the release before and starts that one. The server is down for about a minute. |
| **The smoke test** | From Windows, with no session: `/` and `/calendario/` answer 200, `/api/eu` and one route of each module answer 401. It is the check a session does by hand today. |
| **Dev and prod** | The same code; only the configuration differs. Dev is a worktree with the synthetic data of `finance_demo` and a throwaway app database; prod is the Windows folder with the real ones. No third environment: a new screen is tried on prod (Lucas, 2026-11-24). |
| **Backup** | Stays as it is: the weekly zip (raw, the holding identities, the history of investment positions, the app database, the edits, the statements) on the same disk. A copy off this disk waits until v2 is stable (df-8x0m.19). |
| **Notice of a failure** | The pipeline writes what went wrong to a file channel inside the workspace, `data/avisos/pendentes.jsonl` (its format: `docs/caixas/casa.pipeline.validation.md`, "The pending notices file"): a data warning (done, df-hsey) and a failed run (done, df-ahua.3.2). The ninho finance screen shows what is pending at the top (df-8x0m.23.68). The pipeline is the only writer, so it is also the one that clears a notice, on the next good run. A run that never starts (the PC off, the Task Scheduler did not fire) writes no notice, so the pipeline also records when its last good run ended, in `data/avisos/ultima_rodada_boa.json`, and the finance screen says how old the data is and warns 30 hours after the last good run ended, about noon of the day the 06:00 run did not happen (df-8x0m.23.69; the limit: df-8x0m.23.72, Lucas left it to the session on 2026-12-02). The backup job and the deploy keep the same kind of record for the ninho admin panel: the last success, and a failure that stays highlighted until the next success clears it (`backup.json` beside the notices, `$PROD_HOME/deploy.json`; df-fghwr). Nothing is sent outside the house network. |

## Owners

- The deploy (`scripts/prod`) owns the server's task, its start script, the stop and start around
  an install, and the smoke test.
- Lucas owns the configuration file and the people; no deploy and no session writes them.
- The pipeline owns the notice file; the server only reads it.
- DataForge knows none of this: it still runs and ends (`engine-scope.md`).

## Check

Built with each part:

- Tests of the start and register scripts with a fake server: the server gets the file's values, a
  server that ends is started again, a missing or wrong file starts nothing, and the task starts
  with the machine with nobody logged on and no time limit (`tests/test_prod_ninho_server.py`,
  df-8x0m.23.66). CI job `windows-smoke` checks that an install leaves the two scripts and
  registers no task.
- A test of the deploy with a fake server: it is stopped before the install and started after, a
  failing smoke test rolls back, and a deploy inside a closed window or with a job running does
  nothing and exits with its own code (df-8x0m.23.67).
- The smoke test itself runs at the end of every deploy (df-8x0m.23.67).
- A data warning leaves a notice the finance route returns and the screen shows: the pipeline writes it
  (`ninho/financas/pipeline/tests/test_validation.py::test_alert_warnings_writes_one_notice_per_finding`), the
  route returns it (`tests/ninho/test_avisos.py::test_a_pending_notice_comes_with_its_check_count_and_date`,
  `::test_after_a_good_run_there_is_no_notice`) and the screen shows it at the top (`ninho/telas/e2e/tela.spec.ts`,
  "o aviso do pipeline fica no topo…"; df-hsey, df-8x0m.23.68).
- A run that never starts does not pass in silence: a good run records when it ended
  (`ninho/financas/pipeline/tests/test_validation.py::test_a_run_where_nothing_failed_records_when_it_ended`,
  `::test_a_failed_run_keeps_the_last_good_run`), the route returns that instant
  (`tests/ninho/test_avisos.py::test_the_route_returns_when_the_last_good_run_ended`) and the screen warns once it
  is 30 hours old (`ninho/telas/src/financas/avisosLogica.test.ts`, "idadeDoDado"; `ninho/telas/e2e/tela.spec.ts`,
  "sem rodada boa há mais de um dia…"; df-8x0m.23.69, df-8x0m.23.72).
- A failed run leaves a notice naming the tasks that failed and the next good run clears it
  (`ninho/financas/pipeline/tests/test_job_wiring.py::test_a_failed_run_leaves_one_notice_and_the_next_good_run_clears_it`,
  the real engine and the real script; df-ahua.3.2); the route hands out its `tasks` and the screen says
  "A rodada de 16/06 falhou: …" (`tests/ninho/test_avisos.py`, `ninho/telas/src/financas/avisosLogica.test.ts`).

## Left to the implementer

How the rollback keeps the release before, and the format of the notice file. The name of the task
and of the files and how the start script reads the configuration are built: `docs/commands.md`,
"Updating prod".

## Decision

Lucas, 2026-12-01:

- **The server starts with the machine, by the Task Scheduler**, and comes back by itself after a
  crash ("ok"; df-8x0m.23.66). He registers the task once at a real Windows console if it needs
  his credentials.
- **The deploy stops and starts the server by itself** ("sim"), with about a minute down, a smoke
  test and a rollback (df-8x0m.23.67). Main is deployed by itself, and only a commit whose CI is
  green: a workflow on a self-hosted runner of the prod machine as soon as the CI passes, and a
  Windows task that tries again, both through `wsl.exe` (df-8x0m.23.58, df-8glmv; `docs/commands.md`, "The automatic deploy"). When it is stuck, the session that
  starts is told (df-yxaly; `docs/commands.md`, "Who is told when it is stuck"); no message leaves
  the house for it either.
- **No third environment** ("isso"): dev on synthetic data, new screens tried on prod.
- **No backup off the disk for now**: "backup so quando tudo tiver estavel e funcionando". The
  weekly zip on the same disk stays; the copy elsewhere is asked again when v2 is stable
  (df-8x0m.19).
- **A notice inside the app is enough** ("ok"): the pipeline writes it (df-hsey for a data
  warning, df-ahua.3.2 for a failed run), the finance screen shows it (df-8x0m.23.68); no message
  leaves the house.
