---
topic: Workspace Scripts Conventions
read_when: When writing workspace-level scripts (functions.py, argparse params)
last_synced_at: "2026-05-23T01:13:02Z"
related_issues: [df-762, df-t7v]
transversal: true
---

# Workspace Scripts Conventions

## Where a script lives

`task.script` in `job.yaml` is relative to the workspace's `scripts/` folder, with no `scripts/`
prefix (`script: raw2cleansed/raw2cleansed.py`): the python handler joins it to
`<workspace>/scripts/` (`dataforge/tasks/python_handler.py::PythonHandler.run`).

## functions.py

All workspace scripts share a `functions/functions.py` (a `functions/` subdir under
`scripts/`) loaded via `exec(...)`. The relative path depends on script depth:

```python
# Scripts under scripts/<layer>/x.py (e.g. scripts/cleansed/foo.py):
exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))

# Scripts directly under scripts/x.py:
exec((Path(__file__).parent / "functions" / "functions.py").read_text(encoding="utf-8"))
```

Write it exactly so (df-g4z7): `read_text` closes the file (the older `exec(open(...).read())` left
it open, which the tests now report as a leak), the tests recognize this line to drop it
(`compile_script` in the workspace's `tests/_delta_util.py`), and coverage excludes it by its text
(`[tool.coverage.report]` in `pyproject.toml`). A script that opens a connection closes it on the
failure path too: `with closing(abrir(...)) as conn:`.

Rules:
- All imports go at the **top of `functions.py`**, never inside functions
- Code that two scripts share, other than `functions.py`, is a module of a package of `ninho.financas`
  (`regras`, `conferencias`, `relatorio`, `publicadas`), imported by its dotted name
  (`from ninho.financas.relatorio.report_lib import ...`). No script puts a folder on `sys.path` and none
  imports a sibling file by its bare name (df-8x0m.23.14.4)
- Ask Lucas before adding a heavy dependency not already in `pyproject.toml` (`uv.lock`)
  (CLAUDE.md, Conventions)

## Params via argparse

Engine passes task `params` as `--key value` CLI args to each script. Scripts receive them via `argparse`:

```python
import argparse
parser = argparse.ArgumentParser()
parser.add_argument("--source")
parser.add_argument("--target")
args = parser.parse_args()
```

Each value is passed as `str(v)` (`dataforge/tasks/python_handler.py::PythonHandler.run`): a YAML `true` arrives
as `True`, `false` as `False`, and a list as its Python repr. `type=bool` reads any non-empty string
as true, so parse booleans explicitly (compare the string).
