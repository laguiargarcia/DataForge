---
topic: Migration order (the steps from today's code to v2, with prod working after each one)
read_when: Choosing which v2 bead to start next, asking whether a change may go to prod before another one, planning the move of the GetFinance workspace into ninho, or asking how a step is undone
related_issues: [df-8x0m.23.11, df-8x0m.23.14, df-8x0m.23.14.9, df-swrcc, df-8x0m.23.19, df-8x0m.23.61, df-8x0m.23.66, df-8x0m.23]
code: []
status: pronto
---

# Migration order: today → v2

A starting plan, not a frozen spec (see `README.md`). Decided by Lucas on 2026-12-01
(df-8x0m.23.11).

There is no big bang. The daily job and the screens in use keep working until the step that
replaces them, and each step can be undone without touching the data.

## What crosses

What goes from one step to the next: prod working, checked on the Windows server. A step is done
when its beads are closed with that check.

| Step | What changes | What still works meanwhile | How it is undone | Beads |
| --- | --- | --- | --- | --- |
| **1. Operate** | The ninho server starts with the machine; the deploy stops and starts it by itself, with a smoke test; then a merge reaches prod by itself. | Everything: no screen and no job changes. Each deploy takes the ninho server down for about a minute. | The scheduler task is removed and the server started by hand, as today. From df-8x0m.23.67 on, a deploy whose smoke test fails goes back to the release before by itself. | df-8x0m.23.66 → df-8x0m.23.67 → df-8x0m.23.58 |
| **2. Finish finances in ninho** | The finance screens that are missing (Conferência, Extratos; Categorias after the owner's mark is decided); the published tables declared and checked; the notice of a failed or missing run. | The Finanças app of the PC, side by side: both read the same lake and write the same edits. | A screen that is wrong is fixed or hidden; the PC app is still there. | df-8x0m.23.19, df-8x0m.23.6.8, df-8x0m.23.45, df-hsey, df-ahua.3.2, df-8x0m.23.68, df-8x0m.23.69 |
| **3. Remove what the product no longer uses** | After Lucas says the PC app can go: the app is deleted, then the hosting, the app window, the generic tables route and the Delta pool leave DataForge. | ninho, the daily job, the admin screen. | `git revert` of the removal and a deploy: nothing of the data was touched. The Desktop shortcut of the app, removed by hand, is created again by hand (`dataforge app --atalho`). | df-8x0m.23.61 → df-8x0m.23.64 → df-8x0m.23.62 → df-8x0m.23.63 |
| **4. Let a workspace live anywhere** | DataForge finds a workspace by a registry of name → folder; the scheduler registration becomes its own module. | Everything: `workspaces/<name>` stays the default. | The registry is empty by default. | df-7cyk, df-2kia |
| **5. The walls** | `workspaces/GetFinance` becomes `ninho/financas` (pipeline, rules as a package, routes); the finance edits move into the app database; engine and product become two packages with versions; the gate and the CI know the two parts. | The daily job and ninho, at every sub-step: the code moves first with the data where it is ("Step 5 on prod", part A), the data moves after, in its own step with a backup before. | The code move: `git revert` and a deploy. The data move is the one sub-step that does not undo cleanly: its way back is "The data sub-step: the way back" below. | df-8x0m.23.14 (which splits it); df-o0cc |

Step 4 does not wait for step 3: it only has to be done before step 5, which waits for both.
Steps 1 and 2 run at the same time. Step 5 is last because it is the only one that moves the real data and the paths the
scheduled triggers use.

## Step 5 on prod (df-swrcc)

Prod's workspace is one folder that holds two things: the code, which each deploy mirrors from the
repository, and prod's own files, all found by a path relative to that folder (the lake and the
edits under `data/`, `triggers/`, the workspace's run history, `.env`). "The code moves with the
data where it is" needs them told apart, and it is done in two parts (Lucas, 2026-12-03):

| Part | What changes on prod | How it is undone | Beads |
| --- | --- | --- | --- |
| **A, with the code move** | Nothing moves: prod's workspace stays one folder in the same place, and the deploy mirrors the code from the repository's new folder into it. The Task Scheduler calls the job by the workspace's name, which stays `GetFinance`. The registry of step 4 serves dev and CI (a versioned `workspaces.yaml` that points the name at the new folder); prod needs no entry. | `git revert` and a deploy. | df-8x0m.23.14.2, df-8x0m.23.14.3 |
| **C, after the edits moved** | Code on one side, prod's own files on the other: the engine, the pipeline and ninho find the lake, the triggers, the run history and `.env` by configuration, not by a path relative to the code. Where the lake lives is answered here (df-iatsx). | Written by its plan, before any real file moves. | df-8x0m.23.14.13 (the plan, which splits it) |

Not done: moving prod's whole folder to a new address (it moves the real data and separates
nothing).

## The data sub-step: the way back (df-8x0m.23.14.9)

What moves is only the finance edits: the tables of `data/edicao.db` of the workspace go into the
app database (`NINHO_BANCO`; on prod `ninho-dados/ninho.db`). The lake and raw stay where they are
(part C). The code is df-8x0m.23.14.10; the move on prod is df-8x0m.23.14.11, **done on 2026-12-07**:
the steps below were followed, the seven tables came out row for row equal to `data/edicao.db`, and
that file stays as it was at the move until Lucas says it can go (df-mqlg5).

**Why it does not undo cleanly.** After the move the edits are typed into the app database, and
`edicao.db` stops receiving them. The app database also holds the list, the wishes, the people and
the sessions, which keep changing: putting a backup of it back would undo those too. So the way
back is never "restore `ninho.db`": it is to carry the edits tables back.

**What the code of df-8x0m.23.14.10 has to give**, so that the way back exists:

1. The migration command copies. It opens `edicao.db` read-only and never changes or deletes it:
   the file stays in place, as it was at the move, until Lucas says it can go (its own bead). The
   `backup` job keeps zipping it meanwhile (today the job fails without it).
2. A merge deploys by itself, so the new code reaches prod before the data moves. Prod has to work
   in between, with the edits still in `edicao.db`: where the edits are is told by the data (the
   app database once it holds them, `edicao.db` until then), not by which release is installed.
   How is left to that bead's plan.
3. The command has a return direction: it copies the edits tables (with each person's version) from
   the app database over those of `edicao.db`, in one transaction, and takes them out of the app
   database, so the code reads `edicao.db` again. The forward direction refuses when the app
   database already holds edits, so a second use neither duplicates nor puts old edits over new ones.

**The backup taken before** (df-8x0m.23.14.11; a write on the Windows path, so Lucas says ok first):

1. Outside the hours of the scheduled jobs and with no deploy running (`docs/commands.md`, "Running a
   prod job by hand"), stop the ninho server: nothing is typed from here on.
2. Run prod's `backup` job. Its zip holds `edicao.db` and `ninho.db`, copied by the SQLite backup
   API ([backup](../caixas/casa.pipeline.backupDados.md)). Check the new zip: `testzip`,
   `PRAGMA integrity_check` on both databases, and the row count of each edits table equal to the
   live file. The run pushes the oldest weekly zip out (it keeps 8).
3. Write down the row count of each edits table and each person's version (counts only, never a
   value), in the bead.
4. Run the migration (`python -m ninho financas migrar-edicoes`, with prod's `.venv-prod`, `NINHO_BANCO`
   and `NINHO_WORKSPACE`; [edits.md](edits.md), "Moving the edits"), compare the counts and the versions, start the server, run `reclassificar`,
   and ask prod the finance routes (`CLAUDE.md`, "Served by prod").

**Going back**, at any time after the move:

1. Stop the ninho server, outside the hours of the scheduled jobs, and run `backup` again: the zip
   keeps the state of now, with the edits made after the move.
2. Run the command's return direction (`python -m ninho financas migrar-edicoes --volta`; point 3 above).
3. Start the server, run `reclassificar`, ask prod the finance routes.

No release has to be undone first (point 2 above); the `git revert` of the code follows as an
ordinary PR, or not at all.

**An edit made after the move** comes back with the return direction: nothing typed is lost, and
the list, the wishes and the people are not touched. Last resort, only if the return direction
cannot run (the app database is damaged): take the edits tables out of the app database, or put
back the `ninho.db` of the newest zip if the file itself is lost, and the code reads `edicao.db` as
it was at the move. The edits made after the move are then lost and typed again by hand, and with
the zip so is what the list and the wishes got since that zip.

**The scheduled triggers find the workspace** (checked read-only on prod, 2026-12-07; the code
move, df-8x0m.23.14.3, reached prod on 2026-12-04). Prod has no registry: the two tasks of the
Windows Task Scheduler call the workspace by its name, `scheduled-run -- GetFinance daily` and
`scheduled-run -- GetFinance backup`, and the engine finds it in the default folder,
`workspaces/GetFinance`, where the deploy mirrors the code. Prod's `job_runs` after the move (UTC):

| Trigger | Job | Started | Status |
| --- | --- | --- | --- |
| `daily` | `finance_daily` | 2026-12-05 09:00 | success |
| `daily` | `finance_daily` | 2026-12-06 09:00 | success |
| `backup` | `backup` | 2026-12-06 13:00 | success |
| `daily` | `finance_daily` | 2026-12-07 09:00 | success |
| `daily` (by hand, `scheduled-run -- GetFinance daily`) | `finance_daily` | 2026-12-07 20:20 | success, exit 0 |

Both tasks say last result 0 and are `Ready` for the next run. `scheduled-run` prints nothing on
success: the run row is its output. The data sub-step changes no folder and no name the triggers
use, so this needs no second check after it; part C does, and its plan says so.

**Outside the order** (they do not block a step and no step blocks them): the calendar
(df-8x0m.23.21), which does not touch finances; and every other open bead under df-8x0m.23 that this
file does not name (findings of the list, the wishes, the login and the engine's command line). **After step 5**, so they are built once and in the final place: a second source and a raw
that only grows (df-8x0m.23.10), the phone working without a network and the Android phone
(df-8x0m.23.8), the backup off this disk (df-8x0m.19).

## Owners

- Lucas owns the passage from step 2 to step 3: only he says the PC app can go.
- Each step's beads own their own check on prod; this file only orders them.
- df-8x0m.23.14 owns the split of step 5 into beads, after this file is decided.

## Check

- `bd dep cycles` finds no cycle, and bd holds the order inside steps 1 and 3 (each bead waits for
  the one before). Between steps, bd holds only this: step 3 cannot start before df-8x0m.23.19 is
  closed. The rest of step 2 is not a bd dependency of step 3: the passage is Lucas's word, given
  when he looks at what ninho has.
- Step 5 waiting for steps 3 and 4 is not in bd yet: df-8x0m.23.14 writes those dependencies when
  it creates the beads of step 5.
- Each step ends with the prod check of its beads (`CLAUDE.md`, df-p0pu) and, once df-8x0m.23.67
  is done, with the deploy's smoke test.
- A change of one step is deployed and checked on prod before a change of another step is merged.
  Nothing enforces this: whoever merges looks at what is waiting to be deployed.

## Left to the implementer

The order of the beads inside a step, and the sub-steps of step 5 (df-8x0m.23.14 writes them).

## Decision

Lucas, 2026-12-01:

- **This order** ("ok"): operate first, finish the finance screens with the PC app side by side,
  remove the old, then move the folders and the data last.
- **What lets the PC app go: he decides when the time comes**, with no rule set beforehand ("eu
  decido na hora. eu vou ver o que tem la e decidir"). df-8x0m.23.61 asks him.
- **What may run beside the migration** ("ok"): the calendar may; the second source, the phone
  without a network, the Android phone and the backup off the disk wait until step 5 is done.

Lucas, 2026-12-03 (df-swrcc): **step 5 on prod in two parts**, A now and C later as separate steps
("ok, vamos seguir assim"); the table is in "Step 5 on prod".

Lucas, 2026-12-07 (df-8x0m.23.14.9): **the way back of the data sub-step**, with the return
direction in the migration command, and the move on prod may be done after it ("e depois pode fazer
a migracao"); the section is "The data sub-step: the way back".
