---
topic: "Pasta dos scripts (scripts/)"
read_when: "Working on the C4 box casaHoje.pipelineHoje.pastaScriptsHoje or the code it covers"
code:
  - workspaces/GetFinance/scripts
status: pronto
---

# Pasta dos scripts (scripts/)

`workspaces/GetFinance/scripts` seen as files, not as running code. The code of each `.py` belongs
to the pipeline's components (see [Pipeline](casa.pipeline.md)); this box is the folder DataForge
looks at.

## What it does, and what not

- Holds the task scripts: each `.py` belongs to a component of the pipeline. It runs nothing by
  itself; DataForge's API reads it (below).
- Holds no data. At run time only Python's `__pycache__` appears, under `scripts/report`, whose
  modules the tasks, the Finanças backend and ninho import bare (`scripts/report/classify.py:15-17`);
  the API listing skips it and git ignores it (`.gitignore:3`).

## Who it talks to

No arrow leaves it; DataForge's API reads it:

- The API lists every `.py` under `scripts/` (recursive, skipping `__pycache__`), as bare paths
  relative to `scripts/`, for the job editor; a missing folder returns an empty list
  (`dataforge/api/routers/jobs.py:205-222`).
- When a job is saved, the API checks that each task's script exists, as a warning only
  (`dataforge/api/routers/jobs.py:85-88`; `arquitetura/componentes-dataforge.c4:166`).

## Rules and invariants

`task.script` is relative to `scripts/` (`docs/scripts-conventions.md`).

## How to run and test

The API side is `tests/test_jobs_crud.py:410-455` (nested, `__pycache__`, no folder, no workspace);
the missing-script warning is `tests/test_jobs_crud.py:163`; the GUI side is
`tests/test_gui_job_editor.py:438-499`.

## Known traps

- A missing script only warns on save; the job fails at run time (`dataforge/api/routers/jobs.py:85-88`).

## Target

No box in the target model; the folder moves with the workspace to `ninho/financas` (df-8x0m.23.14).
