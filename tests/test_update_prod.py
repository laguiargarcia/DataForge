"""scripts/prod/update-prod.ps1 (df-n8ac.30): a failed move to another Python leaves prod as it was.

Runs the real script in Windows PowerShell against throwaway venvs. uv is a fake (-Uv) that fails
at the step a test names, so no test downloads anything or touches prod.

One test registers a real task \\ninho\\servidor (df-86t9y): only where none exists and the process
is elevated, as on the CI runner. Elsewhere it is skipped, so prod's own task is never touched.
"""
import ctypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="update-prod.ps1 runs in Windows PowerShell")

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "prod" / "update-prod.ps1"
REGISTER = SCRIPT.with_name("register-ninho-task.ps1")
NINHO_TASK = "-TaskPath '\\ninho\\' -TaskName 'servidor'"

# Logs each call; exits 2 on the subcommand in FAKE_UV_FAIL; `venv` makes a real (pip-less) venv.
FAKE_UV = """
Add-Content -LiteralPath $env:FAKE_UV_LOG -Value ($args -join ' ')
if ($args[0] -eq $env:FAKE_UV_FAIL) { exit 2 }
if ($args[0] -eq 'venv') { & $env:FAKE_UV_PYTHON -m venv --without-pip $args[-1]; exit $LASTEXITCODE }
exit 0
"""


@pytest.fixture
def prod(tmp_path):
    venv = tmp_path / ".venv-prod"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)
    (venv / "marker.txt").write_text("the old venv", encoding="utf-8")
    (venv / "dataforge-releases").mkdir()
    (venv / "dataforge-releases" / "current.json").write_text("{}", encoding="utf-8")
    uv = tmp_path / "uv.ps1"
    uv.write_text(FAKE_UV, encoding="ascii")
    return {"tmp": tmp_path, "venv": venv, "uv": uv, "log": tmp_path / "uv.log"}


def _update(prod, fail: str) -> subprocess.CompletedProcess:
    # -Python 3.0 differs from any venv this test makes, so the script always moves to it.
    env = {**os.environ, "FAKE_UV_LOG": str(prod["log"]), "FAKE_UV_FAIL": fail,
           "FAKE_UV_PYTHON": sys.executable}
    return subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT),
         "-VenvPath", str(prod["venv"]), "-Wheel", str(prod["tmp"] / "missing.whl"), "-Python", "3.0",
         "-Uv", str(prod["uv"]), "-DataForgeHome", str(prod["tmp"])],
        env=env, capture_output=True, text=True, check=False)


def _assert_as_it_was(prod):
    assert (prod["venv"] / "marker.txt").read_text(encoding="utf-8") == "the old venv"
    state = prod["venv"] / "dataforge-releases"
    assert (state / "current.json").read_text(encoding="utf-8") == "{}"
    assert [p.name for p in (state / "releases").iterdir()] == []
    assert [p.name for p in prod["tmp"].iterdir() if p.name.startswith(".venv-prod.")] == []


@pytest.mark.parametrize("fail", ["self", "python", "venv"])
def test_a_uv_step_that_fails_leaves_the_old_venv(prod, fail):
    r = _update(prod, fail)
    assert r.returncode == 4, r.stdout + r.stderr
    assert "nothing changed" in r.stdout
    _assert_as_it_was(prod)


def test_an_install_that_fails_in_the_new_venv_brings_the_old_one_back(prod):
    r = _update(prod, "none")
    assert r.returncode == 4, r.stdout + r.stderr
    assert "venv --no-project --seed --python 3.0" in prod["log"].read_text(encoding="utf-8")
    _assert_as_it_was(prod)


def test_pyyaml_builds_as_pure_python_before_any_install():
    """Prod has no C compiler: with no PyYAML wheel for its Python, the build must not ask for MSVC (df-gwjh)."""
    text = SCRIPT.read_text(encoding="utf-8")
    assert '$env:PYYAML_FORCE_LIBYAML = "0"' in text
    assert text.index('$env:PYYAML_FORCE_LIBYAML = "0"') < text.index("pip install")


def _ps(command: str, **env: str) -> subprocess.CompletedProcess:
    return subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                          env={**os.environ, **env}, capture_output=True, text=True, errors="replace", check=False)


def _wait_ninho_task(state: str) -> None:
    limit = time.monotonic() + 30
    while _ps(f"(Get-ScheduledTask {NINHO_TASK}).State").stdout.strip() != state:
        assert time.monotonic() < limit, f"the task did not become {state}"
        time.sleep(0.5)


@pytest.fixture
def ninho_task():
    """Registers \\ninho\\servidor running from the venv it is given: the arguments the register
    script would write, behind a command that only sleeps."""
    if _ps(f"Get-ScheduledTask {NINHO_TASK} -ErrorAction Stop").returncode == 0:
        pytest.skip("this machine has its own ninho task")
    if not ctypes.windll.shell32.IsUserAnAdmin():
        assert not os.environ.get("CI"), "the CI runner must be elevated, or nothing tests the refusal"
        pytest.skip("registering a task needs elevation")

    def register(venv: Path) -> None:
        shown = subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(REGISTER),
             "-VenvPath", str(venv), "-WhatIf"], capture_output=True, text=True, errors="replace", check=True)
        [definition] = [line for line in shown.stdout.splitlines() if line.startswith("{")]
        r = _ps("$ErrorActionPreference = 'Stop'; "
                "$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $env:TASK_ARGUMENTS; "
                "$principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount; "
                f"Register-ScheduledTask {NINHO_TASK} -Action $action -Principal $principal -Force | Out-Null; "
                f"Start-ScheduledTask {NINHO_TASK}",
                TASK_ARGUMENTS="-NoProfile -Command Start-Sleep 300 # " + json.loads(definition)["arguments"])
        assert r.returncode == 0, r.stdout + r.stderr
        _wait_ninho_task("Running")

    yield register
    _ps(f"Stop-ScheduledTask {NINHO_TASK}; Unregister-ScheduledTask {NINHO_TASK} -Confirm:$false; "
        "$service = New-Object -ComObject Schedule.Service; $service.Connect(); "
        "$service.GetFolder('\\').DeleteFolder('ninho', 0)")


def test_only_the_ninho_task_running_from_the_venv_refuses_the_update(prod, ninho_task):
    """One test for the three states: the task has one name on the machine, and tests run in parallel."""
    passed = "The task \\ninho\\servidor is not running from"

    ninho_task(prod["venv"])
    r = _update(prod, "self")
    assert r.returncode == 3, r.stdout + r.stderr
    assert "REFUSED: The ninho server runs from" in r.stdout
    _assert_as_it_was(prod)

    assert _ps(f"Stop-ScheduledTask {NINHO_TASK}").returncode == 0
    _wait_ninho_task("Ready")
    r = _update(prod, "self")
    assert r.returncode == 4, r.stdout + r.stderr
    assert passed in r.stdout

    ninho_task(prod["tmp"] / "another" / ".venv-prod")
    r = _update(prod, "self")
    assert r.returncode == 4, r.stdout + r.stderr
    assert passed in r.stdout
