---
topic: "Pasta dos scripts (scripts/)"
read_when: "Working on the C4 box casaHoje.pipelineHoje.pastaScriptsHoje or the code it covers"
code:
  - workspaces/GetFinance/scripts
  - dataforge/api/routers/jobs.py
status: pronto
---

# Pasta dos scripts (scripts/)

`workspaces/GetFinance/scripts` seen as files, not as running code. The code of each `.py` belongs
to the pipeline's components (see [Pipeline](casa.pipeline.md)); this box is the folder DataForge
looks at.

## What reads it

- The API lists every `.py` under `scripts/` (recursive, skipping `__pycache__`), as bare paths
  relative to `scripts/`, for the job editor; a missing folder returns an empty list
  (`dataforge/api/routers/jobs.py:205-222`).
- The API checks that each task's script exists (`arquitetura/componentes-dataforge.c4:172`;
  `docs/subsystems/api.md`).

## Rules

`task.script` is relative to `scripts/` (`docs/scripts-conventions.md`). Nothing writes here at run time.

## Target

No box in the target model; the folder moves with the workspace to `ninho/financas` (df-8x0m.23.14).
