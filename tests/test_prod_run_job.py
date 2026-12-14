"""scripts/prod/run-job.sh (df-vqiis): one prod job by hand, refused in a closed window and during a deploy.

The script runs for real from a throwaway git repository; powershell.exe is a stub on PATH that
records what it was given and answers the output and exit code a test names, so no test touches
prod or Windows. The closed windows themselves are tested on deploy.sh, which shares them.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="run-job.sh runs in WSL (bash, flock)")
fcntl = pytest.importorskip("fcntl")  # POSIX only, like the whole module

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "prod" / "run-job.sh"
OPEN = "2026-12-02 12:00"   # a Wednesday noon

# Writes its arguments and the values it was handed into STUB_LOG, prints Windows lines, exits STUB_RC.
POWERSHELL = """#!/usr/bin/env bash
{ echo "home=$DATAFORGE_HOME ws=$RUN_JOB_WORKSPACE job=$RUN_JOB_JOB wslenv=$WSLENV"; echo "$*"; } >> "$STUB_LOG"
printf '  fetch: OK\\r\\n  report: FALHOU\\r\\n'
exit "${STUB_RC:-0}"
"""


@pytest.fixture
def casa(tmp_path):
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    for script in ("run-job.sh", "closed-window.sh"):   # run from outside the clone: its own folder finds the lock
        shutil.copy(SCRIPT.with_name(script), repo / script)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "powershell.exe").write_text(POWERSHELL, encoding="utf-8")
    (bin_dir / "powershell.exe").chmod(0o755)
    config = tmp_path / "prod.env"
    config.write_text(f"PROD_HOME={tmp_path / 'prod'}\n", encoding="utf-8")
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "DATAFORGE_PROD_CONFIG": str(config),
           "STUB_LOG": str(tmp_path / "calls.log"), "RUN_JOB_NOW": OPEN}
    return {"repo": repo, "env": env, "log": tmp_path / "calls.log", "home": tmp_path / "prod"}


def _run(casa, *args: str, **env: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(casa["repo"] / "run-job.sh"), *args], cwd=casa["repo"].parent, env={**casa["env"], **env},
                          capture_output=True, text=True, check=False)


@pytest.mark.parametrize(("rc", "status"), [("0", "success"), ("1", "failed"), ("3", "refused")])
def test_runs_the_job_on_prod_and_says_how_it_ended(casa, rc, status):
    r = _run(casa, "GetFinance", "finance_daily", STUB_RC=rc)
    assert r.returncode == int(rc), r.stderr
    assert "  fetch: OK\n  report: FALHOU\n" in r.stdout   # dataforge's lines, without Windows' \r
    assert r.stdout.splitlines()[-1].startswith(f"run-job: GetFinance finance_daily: {status}")
    seen, command = casa["log"].read_text(encoding="utf-8").split("\n", 1)
    assert seen.startswith(f"home={casa['home']} ws=GetFinance job=finance_daily wslenv=DATAFORGE_HOME/p:")
    assert "run $env:RUN_JOB_WORKSPACE $env:RUN_JOB_JOB --if-busy refuse" in command   # the names never enter it
    # A dataforge.exe PowerShell cannot start leaves $LASTEXITCODE empty, and `exit $null` is a 0.
    assert "if (-not (Test-Path -LiteralPath $exe))" in command


def test_a_closed_window_runs_nothing(casa):
    r = _run(casa, "GetFinance", "finance_daily", RUN_JOB_NOW="2026-12-06 09:45")   # Sunday, the backup
    assert r.returncode == 5
    assert "closed window" in r.stderr
    assert not casa["log"].exists()


def test_a_running_deploy_runs_nothing(casa):
    with (casa["repo"] / ".git" / "df-deploy.lock").open("w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        r = _run(casa, "GetFinance", "finance_daily")
    assert r.returncode == 4
    assert "a deploy is running" in r.stderr
    assert not casa["log"].exists()


@pytest.mark.parametrize("args", [(), ("GetFinance",), ("GetFinance", "finance_daily", "extra")])
def test_a_usage_error_runs_nothing(casa, args):
    assert _run(casa, *args).returncode == 2
    assert not casa["log"].exists()


def test_a_clone_without_prod_config_runs_nothing(casa, tmp_path):
    r = _run(casa, "GetFinance", "finance_daily", DATAFORGE_PROD_CONFIG=str(tmp_path / "none.env"))
    assert r.returncode == 2
    assert "not the prod machine" in r.stderr
    assert not casa["log"].exists()
