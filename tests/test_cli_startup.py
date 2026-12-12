"""`dataforge` starts without the heavy libraries a command does not use (df-8x0m.23.18).

Each command is a fresh Python process (the Task Scheduler, ninho and people all call it), and on
Windows every library imported at start costs tenths of a second. The import list comes from
`python -X importtime`, the same tool used to measure it.
"""
import os
import subprocess
import sys

import pytest

# Never needed by a command that only prints help or reads a run's state.
_HEAVY = {"polars", "deltalake", "fastapi", "starlette", "uvicorn", "PySide6", "twilio", "requests", "httpx"}


def _imported(*args: str) -> set[str]:
    """The top-level packages a `dataforge` process imports to answer *args*."""
    done = subprocess.run(
        [sys.executable, "-X", "importtime", "-m", "dataforge.cli", *args],
        capture_output=True, text=True, env=os.environ, timeout=60, check=False,
    )
    lines = [line for line in done.stderr.splitlines() if line.startswith("import time:")]
    assert lines, done.stderr
    return {line.rsplit("|", 1)[1].strip().split(".")[0] for line in lines[1:]}


def test_help_loads_no_heavy_library():
    assert not _imported("--help") & (_HEAVY | {"sqlalchemy"})


@pytest.mark.parametrize("args", [["run-state", "run-que-nao-existe"], ["run-state", "run-que-nao-existe", "--wait"]])
def test_run_state_loads_only_the_database_library(args):
    # SQLAlchemy stays: it reads job_runs and reconciles orphans, the one way the tables are read
    # (Lucas, 2026-12-12).
    assert not _imported(*args) & _HEAVY
