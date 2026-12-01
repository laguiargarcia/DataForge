---
topic: Migration order (the steps from today's code to v2, with prod working after each one)
read_when: Choosing which v2 bead to start next, asking whether a change may go to prod before another one, planning the move of the GetFinance workspace into ninho, or asking how a step is undone
related_issues: [df-8x0m.23.11, df-8x0m.23.14, df-8x0m.23.19, df-8x0m.23.61, df-8x0m.23.66, df-8x0m.23]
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
| **1. Operate** | The ninho server starts with the machine; the deploy stops and starts it by itself, with a smoke test; then a merge reaches prod by itself. | Everything: no screen and no job changes. | The deploy goes back to the release before. | df-8x0m.23.66 → df-8x0m.23.67 → df-8x0m.23.58 |
| **2. Finish finances in ninho** | The finance screens that are missing (Conferência, Extratos; Categorias after the owner's mark is decided); the published tables declared and checked; the notice of a failed or missing run. | The Finanças app of the PC, side by side: both read the same lake and write the same edits. | A screen that is wrong is fixed or hidden; the PC app is still there. | df-8x0m.23.19, df-8x0m.23.6.8, df-8x0m.23.45, df-hsey, df-ahua.3.2, df-8x0m.23.68, df-8x0m.23.69 |
| **3. Remove what the product no longer uses** | After Lucas says the PC app can go: the app is deleted, then the hosting, the app window, the generic tables route and the Delta pool leave DataForge. | ninho, the daily job, the admin screen. | `git revert` of the removal and a deploy: nothing of the data was touched. | df-8x0m.23.61 → df-8x0m.23.64 → df-8x0m.23.62 → df-8x0m.23.63 |
| **4. Let a workspace live anywhere** | DataForge finds a workspace by a registry of name → folder; the scheduler registration becomes its own module. | Everything: `workspaces/<name>` stays the default. | The registry is empty by default. | df-7cyk, df-2kia |
| **5. The walls** | `workspaces/GetFinance` becomes `ninho/financas` (pipeline, rules as a package, routes); the finance edits move into the app database; engine and product become two packages with versions; the gate and the CI know the two parts. | The daily job and ninho, at every sub-step: the code moves first with the data where it is (the registry of step 4 points at it), the data moves after, in its own step with a backup before. | The registry points back at the old folder; the data move has its backup. | df-8x0m.23.14 (which splits it) |

Step 4 does not wait for step 3: it only has to be done before step 5. Steps 1 and 2 run at the
same time. Step 5 is last because it is the only one that moves the real data and the paths the
scheduled triggers use.

**Outside the order** (they do not block a step and no step blocks them): the calendar
(df-8x0m.23.21), which does not touch finances; the open findings of the list, the wishes and the
login. **After step 5**, so they are built once and in the final place: a second source and a raw
that only grows (df-8x0m.23.10), the phone working without a network and the Android phone
(df-8x0m.23.8), the backup off this disk (df-8x0m.19).

## Owners

- Lucas owns the passage from step 2 to step 3: only he says the PC app can go.
- Each step's beads own their own check on prod; this file only orders them.
- df-8x0m.23.14 owns the split of step 5 into beads, after this file is decided.

## Check

- `bd dep cycles` finds no cycle, and the dependencies between the beads above say this order:
  a bead of step 3 cannot be claimed before df-8x0m.23.19 is closed, and df-8x0m.23.14 makes the
  beads of step 5 wait for df-7cyk when it creates them.
- Each step ends with the prod check of its beads (`CLAUDE.md`, df-p0pu) and, from step 1 on, with
  the deploy's smoke test.
- Never two steps that change prod in the same deploy.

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
