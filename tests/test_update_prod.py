"""scripts/prod/update-prod.ps1 (df-n8ac.30): a failed move to another Python leaves prod as it was.

Runs the real script in Windows PowerShell against throwaway venvs. uv is a fake (-Uv) that fails
at the step a test names, so no test downloads anything or touches prod. A job runs when a test
writes a 'running' row in a throwaway dataforge.db: update-prod then refuses with exit 5
(df-8x0m.23.67).

One test registers a real task \\ninho\\servidor (df-86t9y): only where none exists and the process
is elevated, as on the CI runner. Elsewhere it is skipped, so prod's own task is never touched. It
also stops and starts that task with scripts/prod/ninho-task.ps1, the way deploy.sh does.
"""
import ctypes
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="update-prod.ps1 runs in Windows PowerShell")

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "prod" / "update-prod.ps1"
REGISTER = SCRIPT.with_name("register-ninho-task.ps1")
NINHO = SCRIPT.with_name("ninho-task.ps1")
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


def _check(prod, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT),
         "-VenvPath", str(prod["venv"]), "-Check", "-DataForgeHome", str(prod["tmp"]), *extra],
        capture_output=True, text=True, check=False)


def _job_runs(prod, status: str) -> None:
    """dataforge.db of the home with one job_runs row in <status> (the columns update-prod reads)."""
    with sqlite3.connect(prod["tmp"] / "dataforge.db") as conn:
        conn.execute("create table job_runs (id integer primary key, workspace text, job text, "
                     "status text, started_at text)")
        conn.execute("insert into job_runs (workspace, job, status, started_at) values (?, ?, ?, ?)",
                     ("GetFinance", "finance_daily", status, "2026-12-02T06:00:00"))
    conn.close()


def _assert_as_it_was(prod):
    assert (prod["venv"] / "marker.txt").read_text(encoding="utf-8") == "the old venv"
    state = prod["venv"] / "dataforge-releases"
    assert (state / "current.json").read_text(encoding="utf-8") == "{}"
    releases = state / "releases"   # a refusal comes before the folder is made
    assert not releases.exists() or [p.name for p in releases.iterdir()] == []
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


@pytest.mark.parametrize("status", ["running", "pending"])
def test_a_job_running_refuses_with_its_own_code_and_changes_nothing(prod, status):
    _job_runs(prod, status)
    r = _update(prod, "none")
    assert r.returncode == 5, r.stdout + r.stderr
    assert "REFUSED: 1 job_runs row(s)" in r.stdout
    assert not prod["log"].exists()   # uv never ran: the venv did not move
    _assert_as_it_was(prod)


def test_check_passes_with_no_job_and_refuses_one(prod):
    r = _check(prod)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "CHECK OK" in r.stdout
    assert not (prod["venv"] / "dataforge-releases" / "releases").exists()   # a check writes nothing
    _job_runs(prod, "running")
    r = _check(prod)
    assert r.returncode == 5, r.stdout + r.stderr
    r = _check(prod, "-IgnoreRunRows")
    assert r.returncode == 0, r.stdout + r.stderr


def test_ninho_task_without_a_task_for_the_venv_stops_and_starts_nothing(prod):
    # The runner has no task of its own, and the one the test below registers runs from another venv.
    for action, rc in (("-Stop", 2), ("-Start", 0)):
        r = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(NINHO),
                            action, "-VenvPath", str(prod["venv"])], capture_output=True, text=True, check=False)
        assert r.returncode == rc, r.stdout + r.stderr
        assert "STOPPED" not in r.stdout
        assert "STARTED" not in r.stdout


def test_pyyaml_builds_as_pure_python_before_any_install():
    """Prod has no C compiler: with no PyYAML wheel for its Python, the build must not ask for MSVC (df-gwjh)."""
    text = SCRIPT.read_text(encoding="utf-8")
    assert '$env:PYYAML_FORCE_LIBYAML = "0"' in text
    assert text.index('$env:PYYAML_FORCE_LIBYAML = "0"') < text.index("pip install")



def test_every_temp_file_of_the_prod_scripts_has_a_name_of_its_own():
    """df-jx43q: a name from the second (`$stamp`) was shared by two runs in the same second, and one
    run's `finally` deleted the other's file. A file under TEMP carries a GUID."""
    temps = [(ps.name, line.strip()) for ps in SCRIPT.parent.glob("*.ps1")
             for line in ps.read_text(encoding="utf-8").splitlines() if "$env:TEMP" in line]
    assert temps
    assert [t for t in temps if "NewGuid()" not in t[1]] == []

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


def _ninho(action: str, venv: Path) -> subprocess.CompletedProcess:
    return subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(NINHO),
                           action, "-VenvPath", str(venv)], capture_output=True, text=True, check=False)


def test_only_the_ninho_task_running_from_the_venv_refuses_the_update(prod, ninho_task):
    """One test for the three states: the task has one name on the machine, and tests run in parallel.
    The stops and starts are ninho-task.ps1's, as in a deploy (df-8x0m.23.67)."""
    passed = "The task \\ninho\\servidor is not running from"

    ninho_task(prod["venv"])
    r = _update(prod, "self")
    assert r.returncode == 3, r.stdout + r.stderr
    assert "REFUSED: The ninho server runs from" in r.stdout
    _assert_as_it_was(prod)
    r = _check(prod)   # the deploy's check before the stop does not look at the task
    assert r.returncode == 0, r.stdout + r.stderr

    r = _ninho("-Stop", prod["venv"])
    assert r.returncode == 0, r.stdout + r.stderr
    assert "STOPPED" in r.stdout
    assert _ps(f"(Get-ScheduledTask {NINHO_TASK}).State").stdout.strip() != "Running"
    r = _update(prod, "self")
    assert r.returncode == 4, r.stdout + r.stderr
    assert passed in r.stdout

    r = _ninho("-Start", prod["venv"])
    assert r.returncode == 0, r.stdout + r.stderr
    assert "STARTED" in r.stdout
    _wait_ninho_task("Running")

    # A disabled task is like no task: Start-ScheduledTask would throw, and the deploy would read
    # that as a failed smoke test and roll a good release back.
    assert _ps(f"Stop-ScheduledTask {NINHO_TASK}; Disable-ScheduledTask {NINHO_TASK} | Out-Null").returncode == 0
    _wait_ninho_task("Disabled")
    r = _ninho("-Stop", prod["venv"])
    assert r.returncode == 2, r.stdout + r.stderr
    assert "is disabled" in r.stdout
    r = _ninho("-Start", prod["venv"])
    assert r.returncode == 0, r.stdout + r.stderr
    assert "STARTED" not in r.stdout

    ninho_task(prod["tmp"] / "another" / ".venv-prod")
    r = _update(prod, "self")
    assert r.returncode == 4, r.stdout + r.stderr
    assert passed in r.stdout
    r = _ninho("-Stop", prod["venv"])   # another venv's server is not this deploy's to stop
    assert r.returncode == 2, r.stdout + r.stderr
    assert _ps(f"(Get-ScheduledTask {NINHO_TASK}).State").stdout.strip() == "Running"


def _wheel(folder: Path, release: str, help_exit: int = 0, name: str = "dataforge",
           packages: tuple[str, ...] = ()) -> Path:
    """A wheel of <name> with no dependency, so pip installs it offline, holding the package <name> and
    <packages> (as dataforge 0.1.0 held ninho). The dataforge one has the command `dataforge`, whose
    --help exits with <help_exit>: update-prod runs it after the install, when the venv has already
    changed."""
    info = f"{name}-0.1.0.dist-info"
    files = {
        f"{package}/__init__.py": f"RELEASE = {release!r}\n\n\ndef main():\n    raise SystemExit({help_exit})\n"
        for package in (name, *packages)
    }
    files |= {
        f"{info}/METADATA": f"Metadata-Version: 2.1\nName: {name}\nVersion: 0.1.0\n",
        f"{info}/WHEEL": "Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    if name == "dataforge":
        files[f"{info}/entry_points.txt"] = "[console_scripts]\ndataforge = dataforge:main\n"
    files[f"{info}/RECORD"] = "".join(f"{path},,\n" for path in [*files, f"{info}/RECORD"])
    folder.mkdir(exist_ok=True)
    wheel = folder / f"{name}-0.1.0-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        for path, text in files.items():
            archive.writestr(path, text)
    return wheel


@pytest.fixture
def venv(tmp_path):
    path = tmp_path / ".venv-prod"
    subprocess.run([sys.executable, "-m", "venv", str(path)], check=True)
    return path


def _run(venv: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT),
         "-VenvPath", str(venv), "-DataForgeHome", str(venv.parent), *args],
        capture_output=True, text=True, errors="replace", check=False)


def _installed(venv: Path, name: str = "dataforge") -> str:
    # -P: without it the repo's own package, in the working directory, is the one imported.
    return subprocess.run(
        [str(venv / "Scripts" / "python.exe"), "-P", "-c", f"import {name}; print({name}.RELEASE)"],
        capture_output=True, text=True, check=True).stdout.strip()


def _recorded(venv: Path, name: str) -> dict:
    return json.loads((venv / "dataforge-releases" / name).read_text(encoding="utf-8"))


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_a_release_of_two_wheels_installs_both_and_a_rollback_returns_both(venv):
    """df-8x0m.23.14.8.1: the engine's wheel and the product's are one release, given as the comma-joined
    list deploy.sh passes; its id is the sha256 of the wheels' sorted sha256s."""
    pairs = {release: [_wheel(venv.parent / release, release, name=name) for name in ("dataforge", "ninho")]
             for release in ("one", "two")}
    for release, wheels in pairs.items():
        r = _run(venv, "-Wheel", ",".join(map(str, wheels)))
        assert r.returncode == 0, r.stdout + r.stderr
        assert (_installed(venv), _installed(venv, "ninho")) == (release, release)
    current = _recorded(venv, "current.json")
    combined = hashlib.sha256("\n".join(sorted(map(_sha, pairs["two"]))).encode("ascii")).hexdigest()
    assert current["id"] == "sha256-" + combined[:12]
    assert [Path(w).name for w in current["wheels"]] == ["dataforge-0.1.0-py3-none-any.whl", "ninho-0.1.0-py3-none-any.whl"]

    r = _run(venv, "-Rollback")
    assert r.returncode == 0, r.stdout + r.stderr
    assert (_installed(venv), _installed(venv, "ninho")) == ("one", "one")


def _has(venv: Path, distribution: str) -> bool:
    return subprocess.run(
        [str(venv / "Scripts" / "python.exe"), "-P", "-c", f"from importlib import metadata; metadata.distribution({distribution!r})"],
        capture_output=True, check=False).returncode == 0


def test_the_split_into_two_wheels_keeps_ninho_and_a_rollback_across_it_removes_the_ninho_package(venv):
    """dataforge 0.1.0 held ninho/; the ninho wheel holds it after the split (df-8x0m.23.14.8). pip installs
    ninho before dataforge, so uninstalling the old dataforge after it would delete ninho's files: the
    update uninstalls the release in place first. A rollback to the old release removes the ninho package,
    whose files the old dataforge wheel writes again."""
    r = _run(venv, "-Wheel", str(_wheel(venv.parent / "old", "old", packages=("ninho",))))
    assert r.returncode == 0, r.stdout + r.stderr
    pair = [_wheel(venv.parent / "split", "split", name=name) for name in ("dataforge", "ninho")]
    r = _run(venv, "-Wheel", ",".join(map(str, pair)))
    assert r.returncode == 0, r.stdout + r.stderr
    assert (_installed(venv), _installed(venv, "ninho")) == ("split", "split")

    r = _run(venv, "-Rollback")
    assert r.returncode == 0, r.stdout + r.stderr
    assert (_installed(venv), _installed(venv, "ninho"), _has(venv, "ninho")) == ("old", "old", False)


def test_a_rollback_to_a_release_whose_wheel_is_gone_changes_nothing(venv):
    """The rollback uninstalls the release in place only once it knows it can install the other."""
    older = _wheel(venv.parent / "older", "older")
    for wheel in (older, _wheel(venv.parent / "newer", "newer")):
        r = _run(venv, "-Wheel", str(wheel))
        assert r.returncode == 0, r.stdout + r.stderr
    for path in _recorded(venv, "previous.json")["wheels"]:
        Path(path).unlink()
    r = _run(venv, "-Rollback")
    assert r.returncode == 1, r.stdout + r.stderr
    assert "nothing changed" in r.stdout + r.stderr
    assert _installed(venv) == "newer"


def test_one_wheel_keeps_its_id_and_a_release_recorded_with_one_wheel_field_rolls_back(venv):
    """A release recorded before df-8x0m.23.14.8.1 names its wheel in `wheel`, not `wheels`."""
    older = _wheel(venv.parent / "older", "older")
    for wheel in (older, _wheel(venv.parent / "newer", "newer")):
        r = _run(venv, "-Wheel", str(wheel))
        assert r.returncode == 0, r.stdout + r.stderr
    assert _recorded(venv, "previous.json")["id"] == "sha256-" + _sha(older)[:12]
    old = _recorded(venv, "previous.json")
    old["wheel"] = old.pop("wheels")[0]
    (venv / "dataforge-releases" / "previous.json").write_text(json.dumps(old), encoding="utf-8")

    r = _run(venv, "-Rollback")
    assert r.returncode == 0, r.stdout + r.stderr
    assert _installed(venv) == "older"


def test_a_rollback_after_an_install_that_failed_returns_to_the_release_it_replaced(tmp_path, venv):
    """The failed release was never recorded, so previous.json is one release too old (df-p8fn3)."""
    state = venv / "dataforge-releases"

    def recorded(name: str) -> str:
        return _recorded(venv, name)["id"]

    for release in ("older", "before"):
        r = _run(venv, "-Wheel", str(_wheel(tmp_path / release, release)))
        assert r.returncode == 0, r.stdout + r.stderr
    ids = {"before": recorded("current.json"), "older": recorded("previous.json")}

    r = _run(venv, "-Wheel", str(_wheel(tmp_path / "broken", "broken", help_exit=1)))
    assert r.returncode == 1, r.stdout + r.stderr
    assert _installed(venv) == "broken"   # the install failed after it changed the venv
    assert recorded("current.json") == ids["before"]

    r = _run(venv, "-Rollback")
    assert r.returncode == 0, r.stdout + r.stderr
    assert _installed(venv) == "before"
    assert (recorded("current.json"), recorded("previous.json")) == (ids["before"], ids["older"])
    assert not (state / "attempt.json").exists()

    r = _run(venv, "-Rollback")   # with no failed install in the way, the release before it
    assert r.returncode == 0, r.stdout + r.stderr
    assert _installed(venv) == "older"
    assert (recorded("current.json"), recorded("previous.json")) == (ids["older"], ids["before"])
