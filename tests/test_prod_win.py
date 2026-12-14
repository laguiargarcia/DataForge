"""scripts/prod/win.sh (df-9d1gl.6): call Windows from WSL from C:\\, with a timeout, and ask a port's HTTP status.

powershell.exe and curl.exe are stubs on PATH that record where and how they were called and answer
what a test names, so no test touches Windows.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="win.sh runs in WSL (bash, timeout)")

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "prod" / "win.sh"

POWERSHELL = """#!/usr/bin/env bash
{ echo "cwd=$PWD home=$DATAFORGE_HOME wslenv=$WSLENV"; echo "$*"; } >> "$STUB_LOG"
read -r -t 1 linha && echo "stdin: $linha" >> "$STUB_LOG"
printf 'C:\\\\\\r\\nantes\\r\\n'
sleep "${STUB_SLEEP:-0}"
exit "${STUB_RC:-0}"
"""
CURL = """#!/usr/bin/env bash
echo "$*" >> "$STUB_LOG"
printf '%s' "$STUB_CODE"
"""


@pytest.fixture
def casa(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for nome, corpo in (("powershell.exe", POWERSHELL), ("curl.exe", CURL)):
        (bin_dir / nome).write_text(corpo, encoding="utf-8")
        (bin_dir / nome).chmod(0o755)
    (tmp_path / "c").mkdir()
    config = tmp_path / "prod.env"
    config.write_text(f"PROD_HOME={tmp_path / 'prod'}\n", encoding="utf-8")
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "DATAFORGE_PROD_CONFIG": str(config),
           "STUB_LOG": str(tmp_path / "calls.log"), "WIN_CWD": str(tmp_path / "c"), "WSLENV": "", "DATAFORGE_HOME": ""}
    return {"env": env, "log": tmp_path / "calls.log", "c": tmp_path / "c", "home": tmp_path / "prod"}


def _run(casa, *args: str, **env: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(SCRIPT), *args], env={**casa["env"], **env}, input="não leia isto\n",
                          capture_output=True, text=True, check=False, timeout=30)


@pytest.mark.parametrize("rc", ["0", "3"])
def test_ps_runs_from_the_windows_folder_with_prod_home_and_no_stdin(casa, rc):
    r = _run(casa, "ps", "Get-Location", STUB_RC=rc)
    assert r.returncode == int(rc), r.stderr
    assert r.stdout == "C:\\\nantes\n"   # without Windows' \r
    seen, command = casa["log"].read_text(encoding="utf-8").split("\n", 1)
    assert seen == f"cwd={casa['c']} home={casa['home']} wslenv=DATAFORGE_HOME/p"
    assert command == "-NoProfile -NonInteractive -Command Get-Location\n"   # stdin was /dev/null: nothing read


def test_ps_without_prod_config_hands_no_home(casa):
    r = _run(casa, "ps", "Get-Date", DATAFORGE_PROD_CONFIG=str(casa["c"] / "absent.env"))
    assert r.returncode == 0, r.stderr
    assert casa["log"].read_text(encoding="utf-8").startswith(f"cwd={casa['c']} home= wslenv=\n")


def test_ps_that_hangs_returns_on_the_timeout_with_what_it_printed(casa):
    r = _run(casa, "ps", "Start-Process x -RedirectStandardOutput y", STUB_SLEEP="20", WIN_TIMEOUT="1")
    assert r.returncode == 124
    assert r.stdout == "C:\\\nantes\n"   # the output went to a file, so the kill did not lose it
    assert "timed out after 1s" in r.stderr


@pytest.mark.parametrize(("code", "rc"), [("200", 0), ("401", 0), ("000", 1)])
def test_http_prints_the_status_windows_sees(casa, code, rc):
    r = _run(casa, "http", "8100", "/api/eu", STUB_CODE=code)
    assert (r.returncode, r.stdout) == (rc, f"{code}\n")
    assert casa["log"].read_text(encoding="utf-8") == "-s -o NUL -w %{http_code} http://127.0.0.1:8100/api/eu\n"


@pytest.mark.parametrize("args", [(), ("ps",), ("ps", "a", "b"), ("http", "x", "/"), ("http", "8100", "api"),
                                  ("http", "8100"), ("curl", "8100", "/")])
def test_a_usage_error_calls_nothing(casa, args):
    r = _run(casa, *args)
    assert r.returncode == 2
    assert r.stderr.startswith("uso:")
    assert not casa["log"].exists()


def test_ps_with_a_prod_config_without_prod_home_names_the_file(casa):
    sem_home = casa["c"] / "prod.env"
    sem_home.write_text("PROD_TMP=/x\n", encoding="utf-8")
    r = _run(casa, "ps", "Get-Date", DATAFORGE_PROD_CONFIG=str(sem_home))
    assert r.returncode != 0
    assert f"set PROD_HOME in {sem_home}" in r.stderr
    assert not casa["log"].exists()
