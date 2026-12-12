"""`dataforge` starts without the heavy libraries a command does not use (df-8x0m.23.18).

Each command is a fresh Python process (the Task Scheduler, the products and people all call it), and on
Windows every library imported at start costs tenths of a second. The import list comes from
`python -X importtime`, the same tool used to measure it.
"""
import subprocess
import sys

import pytest

# Never needed by a command that only prints help or reads a run's state.
_HEAVY = {"polars", "deltalake", "fastapi", "starlette", "uvicorn", "PySide6", "twilio", "requests", "httpx"}


def _imported(*args: str, exit_code: int) -> set[str]:
    """The modules a `dataforge` process imports to answer *args*, which must end in *exit_code*
    (a renamed command would exit early with a usage error, having measured nothing)."""
    done = subprocess.run(  # DATAFORGE_HOME: the temporary one of the autouse fixture
        [sys.executable, "-X", "importtime", "-m", "dataforge.cli", *args],
        capture_output=True, text=True, timeout=60, check=False,
    )
    assert done.returncode == exit_code, done.stderr[-2000:]
    lines = [line for line in done.stderr.splitlines() if line.startswith("import time:")]
    return {line.rsplit("|", 1)[1].strip() for line in lines[1:]}


def _packages(modules: set[str]) -> set[str]:
    return {m.split(".")[0] for m in modules}


def test_help_loads_no_heavy_library():
    assert not _packages(_imported("--help", exit_code=0)) & (_HEAVY | {"sqlalchemy"})


@pytest.mark.parametrize("args", [["run-state", "run-que-nao-existe"], ["run-state", "run-que-nao-existe", "--wait"]])
def test_run_state_loads_only_the_database_library(args):
    # SQLAlchemy stays: it reads job_runs and reconciles orphans, the one way the tables are read
    # (Lucas, 2026-12-12).
    modules = _imported(*args, exit_code=2)  # 2: unknown run id
    assert "dataforge.run_request" in modules  # it reached the code that reads the state
    assert not _packages(modules) & _HEAVY
