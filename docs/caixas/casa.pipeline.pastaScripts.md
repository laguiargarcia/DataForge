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
  modules the tasks, the Finanças backend and ninho import bare (`scripts/report/classify.py` puts
  its folder on `sys.path` and imports `classificacao` and `edicao`); the API listing skips it and
  git ignores it (`__pycache__/` in `.gitignore`).

## Who it talks to

No arrow leaves it; DataForge's API reads it:

- The API lists every `.py` under `scripts/` (recursive, skipping `__pycache__`), as bare paths
  relative to `scripts/`, for the job editor; a missing folder returns an empty list
  (`dataforge/api/routers/jobs.py::list_scripts`).
- When a job is saved, the API checks that each task's script exists, as a warning only
  (`dataforge/api/routers/jobs.py::_validate_job_dag`;
  `arquitetura/componentes-dataforge.c4::casaHoje.dataforgeHoje.apiHoje->casaHoje.pipelineHoje.pastaScriptsHoje`).

## Rules and invariants

`task.script` is relative to `scripts/` (`docs/scripts-conventions.md`).

## How to run and test

The API side is `tests/test_jobs_crud.py::test_scripts_lists_nested_sorted`,
`tests/test_jobs_crud.py::test_scripts_excludes_pycache`,
`tests/test_jobs_crud.py::test_scripts_empty_when_no_scripts_dir` and
`tests/test_jobs_crud.py::test_scripts_404_when_workspace_missing`; the missing-script warning is
`tests/test_jobs_crud.py::test_post_job_warns_on_missing_script_but_saves`; the GUI side is
`tests/test_gui_job_editor.py::test_load_fires_scripts_and_jobs_fetch`,
`tests/test_gui_job_editor.py::test_scripts_reply_populates_script_combo` and
`tests/test_gui_job_editor.py::test_repopulation_preserves_freetext_script`.

## Known traps

- A missing script only warns on save; the job fails at run time (`dataforge/api/routers/jobs.py::_validate_job_dag`).

## Target

No box in the target model; the folder moves with the workspace to `ninho/financas` (df-8x0m.23.14).
