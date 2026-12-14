"""scripts/prod/deploy.sh (df-n8ac.11): what the post-merge hook deploys, and when it rolls back.

The script runs for real in a throwaway git repository; uv, wslpath and powershell.exe are stubs on
PATH that record their arguments, so no test touches prod, Windows or the network. npx (LikeC4) is a
stub too: its build writes a placeholder page. The ninho server is a fake too (df-8x0m.23.67): the
powershell.exe stub names each call by what it does (check, stop, install, start, smoke, rollback)
and answers the exit codes a test gives for that kind of call. A start notes whether the mirror
had already run, and a call can send the deploy a signal, as a closed session would.
"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from scripts import finance_workspace
from tests.sessions_repo import add_worktree, git, make_repo, write

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="deploy.sh runs in WSL (bash, wslpath)")
fcntl = pytest.importorskip("fcntl")  # POSIX only, like the whole module
pty = pytest.importorskip("pty")

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "prod" / "deploy.sh"
MIRROR = SCRIPT.with_name("mirror_workspace.py")
MODELO = SCRIPT.parents[1] / "arquitetura" / "modelo.py"
WHERE = SCRIPT.parents[1] / "finance_workspace.py"
STATUS = SCRIPT.with_name("deploy_status.py")

_STUBS = {
    # uv build --wheel --out-dir DIR SRC / uv export ... --output-file FILE
    "uv": """#!/usr/bin/env bash
echo "uv $*" >> "$STUB_LOG"
while [[ $# -gt 0 ]]; do
  case $1 in
    --out-dir) for w in ${STUB_WHEELS:-dataforge-0.1.0-py3-none-any.whl}; do touch "$2/$w"; done; shift ;;
    --output-file) echo "pyyaml==6.0.3" > "$2"; shift ;;
  esac
  shift
done
""",
    "wslpath": '#!/usr/bin/env bash\necho "W:$2"\n',
    # Each call is one kind; its exit codes come from STUB_RC_<kind> ("3" or "1 0"...), one per
    # call of that kind, and 0 once they run out. A start logs "mirrored" when STUB_SEE exists;
    # STUB_SIGNAL_<kind> (TERM, HUP...) sends that signal to the deploy during that kind of call.
    # STUB_WAIT_<kind>=<dir>: that call writes <dir>/ready and waits for <dir>/go (the test closes
    # the deploy's output in between).
    "powershell.exe": """#!/usr/bin/env bash
case "$*" in
  *"ninho-task.ps1 -Stop"*) kind=stop ;;
  *"ninho-task.ps1 -Start"*) kind=start ;;
  *"ninho-task.ps1 -Smoke"*) kind=smoke ;;
  *update-prod.ps1*-Rollback*) kind=rollback ;;
  *update-prod.ps1*-Check*) kind=check ;;
  *update-prod.ps1*) kind=install ;;
  *) kind=unknown ;;
esac
seen=""
[[ $kind == start && -e ${STUB_SEE:-/nonexistent} ]] && seen=" mirrored"
echo "ps $kind $*$seen" >> "$STUB_LOG"
wait=STUB_WAIT_$kind
if [[ -n ${!wait:-} ]]; then
  touch "${!wait}/ready"
  for _ in $(seq 200); do [[ -e ${!wait}/go ]] && break; sleep 0.1; done
fi
sig=STUB_SIGNAL_$kind
[[ -z ${!sig:-} ]] || kill -s "${!sig}" "$PPID"
n=$(grep -c "^ps $kind " "$STUB_LOG")
var=STUB_RC_$kind
rcs=(${!var:-})
exit "${rcs[$((n-1))]:-0}"
""",
    # npm ci / npm run build: logs where it ran (--version is not logged); a build writes a marker into
    # dist; STUB_NPM_FAIL=<word> makes the call whose arguments contain that word exit 1.
    "npm": """#!/usr/bin/env bash
[[ $1 == --version ]] && { echo 10.0.0; exit 0; }
echo "npm $* @ $PWD" >> "$STUB_LOG"
if [[ -n ${STUB_NPM_FAIL:-} && " $* " == *" $STUB_NPM_FAIL "* ]]; then echo "npm: $STUB_NPM_FAIL broke" >&2; exit 1; fi
[[ $1 == run ]] && { rm -rf dist; mkdir -p dist; echo built > dist/built.js; }
exit 0
""",
    # npx --yes likec4@V validate|build ... -o DIR SRC; every call exits STUB_NPX_RC (0 by default).
    "npx": """#!/usr/bin/env bash
echo "npx $*" >> "$STUB_LOG"
[[ ${STUB_NPX_RC:-0} == 0 ]] || exit "$STUB_NPX_RC"
while [[ $# -gt 0 ]]; do
  [[ $1 == -o ]] && { mkdir -p "$2"; echo "<html>c4</html>" > "$2/index.html"; }
  shift
done
""",
}


@pytest.fixture
def prod(tmp_path):
    """A main checkout holding deploy.sh's inputs, stubs on PATH and a prod config."""
    repo = make_repo(tmp_path)
    write(repo / ".python-version", "3.14\n")
    write(repo / "scripts" / "prod" / "mirror_workspace.py", MIRROR.read_text(encoding="utf-8"))
    write(repo / "scripts" / "arquitetura" / "modelo.py", MODELO.read_text(encoding="utf-8"))
    write(repo / "scripts" / "finance_workspace.py", WHERE.read_text(encoding="utf-8"))
    write(repo / "scripts" / "prod" / "deploy_status.py", STATUS.read_text(encoding="utf-8"))
    write(repo / "ninho" / "telas" / "package.json", "{}\n")
    write(repo / "ninho" / "telas" / "dist" / "old.js", "old\n")
    write(repo / "ninho" / "identidade" / "logo.svg", "<svg/>\n")
    write(repo / finance_workspace.FOLDER / "scripts" / "a.py", "a = 1\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "release")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in _STUBS.items():
        (bin_dir / name).write_text(body, encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    home = tmp_path / "prod"
    finance_workspace.in_home(home).mkdir(parents=True)
    (finance_workspace.in_home(home) / ".env").write_text("prod's own\n", encoding="utf-8")
    config = tmp_path / "prod.env"
    config.write_text(f"PROD_HOME={home}\nPROD_TMP={tmp_path / 'ctmp'}\n", encoding="utf-8")
    # UV: `uv run` exports the real uv's path, which deploy.sh prefers to PATH (df-n8ac.28).
    # DEPLOY_NOW: a Wednesday noon, outside the closed windows, whatever the real clock says.
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "UV": str(bin_dir / "uv"), "NPM": str(bin_dir / "npm"),
           "DATAFORGE_PROD_CONFIG": str(config), "STUB_LOG": str(tmp_path / "calls.log"),
           "DEPLOY_NOW": OPEN, "STUB_SEE": str(finance_workspace.in_home(home) / "scripts" / "a.py")}
    return {"repo": repo, "env": env, "log": tmp_path / "calls.log", "home": home, "tmp": tmp_path}


def _deploy(cwd: Path, env: dict) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(SCRIPT)], cwd=cwd, env=env, capture_output=True, text=True, check=False)


def _with(prod, **rcs: str) -> dict:
    """The deploy's environment, with the exit codes of each kind of call (STUB_RC_<kind>)."""
    return {**prod["env"], **{f"STUB_RC_{kind}": codes for kind, codes in rcs.items()}}


def _ps_calls(log: Path) -> list[str]:
    if not log.exists():
        return []
    return [line for line in log.read_text(encoding="utf-8").splitlines() if line.startswith("ps ")]


def _kinds(prod) -> list[str]:
    return [line.split()[1] for line in _ps_calls(prod["log"])]


def _install_calls(prod) -> list[str]:
    return [line for line in _ps_calls(prod["log"]) if line.split()[1] == "install"]


OPEN = "2026-12-02 12:00"   # a Wednesday
DEPLOYED = ["check", "stop", "install", "start", "smoke"]
ROLLED_BACK = ["check", "stop", "install", "rollback", "start", "smoke"]


def test_deploys_head_with_the_lock_constraints_and_the_release_python(prod):
    r = _deploy(prod["repo"], prod["env"])
    assert r.returncode == 0, r.stderr
    sha = git(prod["repo"], "rev-parse", "HEAD").strip()
    assert f"deploy: {sha[:12]} OK" in r.stdout
    [call] = _install_calls(prod)
    work = prod["tmp"] / "ctmp" / f"df-deploy-{sha[:12]}"
    assert f"-File W:{work}/src/scripts/prod/update-prod.ps1" in call   # the release's own update-prod
    assert f"-VenvPath W:{prod['home']}/.venv-prod" in call
    assert f"-Wheel W:{work}/dataforge-0.1.0-py3-none-any.whl" in call
    assert f"-Constraints W:{work}/constraints.txt" in call
    assert "-Python 3.14" in call
    assert "-Requirements" not in call   # every package the workspaces need is in uv.lock
    assert "-Rollback" not in call
    assert (work / "src" / "tracked.txt").is_file()   # the wheel is built from HEAD's tree


def test_every_wheel_of_the_build_goes_to_update_prod_as_one_comma_joined_list(prod):
    """df-8x0m.23.14.8.1: one release with the engine's wheel and the product's; -File passes the list as
    one string, which update-prod.ps1 splits."""
    env = {**prod["env"], "STUB_WHEELS": "dataforge-0.2.0-py3-none-any.whl ninho-0.1.0-py3-none-any.whl"}
    r = _deploy(prod["repo"], env)
    assert r.returncode == 0, r.stderr
    sha = git(prod["repo"], "rev-parse", "HEAD").strip()
    work = prod["tmp"] / "ctmp" / f"df-deploy-{sha[:12]}"
    [call] = _install_calls(prod)
    assert f"-Wheel W:{work}/dataforge-0.2.0-py3-none-any.whl,W:{work}/ninho-0.1.0-py3-none-any.whl " in call


def test_the_ninho_server_is_stopped_before_the_install_and_started_and_checked_after(prod):
    r = _deploy(prod["repo"], prod["env"])
    assert r.returncode == 0, r.stderr
    assert _kinds(prod) == DEPLOYED
    calls = _ps_calls(prod["log"])
    sha = git(prod["repo"], "rev-parse", "HEAD").strip()
    work = prod["tmp"] / "ctmp" / f"df-deploy-{sha[:12]}"
    venv = f"-VenvPath W:{prod['home']}/.venv-prod"
    assert f"-File W:{work}/src/scripts/prod/update-prod.ps1 {venv} -DataForgeHome W:{prod['home']} -Check" in calls[0]
    for call in calls[1], calls[3]:   # the release's own ninho-task.ps1, on prod's venv
        assert f"-File W:{work}/src/scripts/prod/ninho-task.ps1 -" in call
        assert f" {venv}" in call
    assert calls[4].endswith("ninho-task.ps1 -Smoke")
    assert calls[3].endswith(" mirrored")   # the server starts on the mirrored workspace


@pytest.mark.parametrize(("signal", "rc"), [("HUP", 129), ("INT", 130), ("TERM", 143)])
def test_a_deploy_killed_with_the_server_stopped_starts_it_again(prod, signal, rc):
    """A session closed mid-deploy (df-4j83) must not leave the server down until the next boot."""
    r = _deploy(prod["repo"], {**prod["env"], "STUB_SIGNAL_install": signal})
    assert r.returncode == rc
    assert f"killed by SIG{signal} with the ninho server stopped; started it again" in r.stderr
    assert _kinds(prod) == ["check", "stop", "install", "start"]
    assert _state(prod).startswith("running ")   # the next deploy reports this one


def test_a_deploy_killed_during_the_stop_starts_the_task_again(prod):
    """Stop-ScheduledTask may have run before the signal: the task is started whatever -Stop answers."""
    r = _deploy(prod["repo"], {**prod["env"], "STUB_SIGNAL_stop": "TERM"})
    assert r.returncode == 143
    assert "killed by SIGTERM during ninho-task -Stop; asked the task to start" in r.stderr
    assert _kinds(prod) == ["check", "stop", "start"]


def test_a_deploy_killed_after_a_stop_that_found_no_task_says_only_that(prod):
    r = _deploy(prod["repo"], {**_with(prod, stop="2"), "STUB_SIGNAL_install": "TERM"})
    assert r.returncode == 143
    assert "killed by SIGTERM" in r.stderr
    assert "stopped" not in r.stderr
    assert _kinds(prod) == ["check", "stop", "install"]


def test_a_deploy_killed_during_the_rollback_starts_the_server_again(prod):
    r = _deploy(prod["repo"], {**_with(prod, smoke="1"), "STUB_SIGNAL_rollback": "HUP"})
    assert r.returncode == 129
    assert "with the ninho server stopped; started it again" in r.stderr
    assert _kinds(prod) == [*DEPLOYED, "stop", "rollback", "start"]


def test_a_server_that_does_not_start_after_a_signal_is_reported(prod):
    r = _deploy(prod["repo"], {**_with(prod, start="1"), "STUB_SIGNAL_install": "TERM"})
    assert r.returncode == 143
    assert "it did not start, prod needs a look" in r.stderr


def _deploy_with_output_closed(prod, env: dict, *, terminal: bool) -> int:
    """Runs the deploy, and once the stub's call is waiting, closes what reads the deploy's
    output: a pipe's read end, or a terminal's master side (a session closed during `git pull`)."""
    sync = prod["tmp"] / "sync"
    sync.mkdir()
    if terminal:
        master, slave = pty.openpty()
        p = subprocess.Popen(["bash", str(SCRIPT)], cwd=prod["repo"], env=env, stdout=slave, stderr=slave)
        os.close(slave)
    else:
        p = subprocess.Popen(["bash", str(SCRIPT)], cwd=prod["repo"], env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    for _ in range(300):
        if (sync / "ready").exists() or p.poll() is not None:
            break
        time.sleep(0.1)
    assert (sync / "ready").exists(), "the deploy never reached the stub's call"
    if terminal:
        os.close(master)
    else:
        p.stdout.close()
        p.stderr.close()
    (sync / "go").touch()
    return p.wait(timeout=60)


def _log_has(prod, text: str) -> bool:
    """The tee that writes df-deploy.log ends a moment after the deploy does: wait for the text."""
    log = prod["tmp"] / "ctmp" / "df-deploy.log"
    limit = time.monotonic() + 10
    while text not in log.read_text(encoding="utf-8") and time.monotonic() < limit:
        time.sleep(0.05)
    return text in log.read_text(encoding="utf-8")


@pytest.mark.parametrize("terminal", [False, True], ids=["pipe", "terminal"])
def test_a_deploy_killed_after_its_output_died_still_starts_the_server(prod, terminal):
    env = {**prod["env"], "STUB_WAIT_install": str(prod["tmp"] / "sync"), "STUB_SIGNAL_install": "HUP"}
    assert _deploy_with_output_closed(prod, env, terminal=terminal) == 129
    assert _kinds(prod) == ["check", "stop", "install", "start"]
    assert _log_has(prod, "killed by SIGHUP with the ninho server stopped; started it again")


@pytest.mark.parametrize("terminal", [False, True], ids=["pipe", "terminal"])
def test_a_deploy_whose_output_died_goes_on_to_its_end(prod, terminal):
    env = {**prod["env"], "STUB_WAIT_install": str(prod["tmp"] / "sync")}
    assert _deploy_with_output_closed(prod, env, terminal=terminal) == 0
    assert _kinds(prod) == DEPLOYED
    assert _mirrored(prod).is_file()   # the mirror printed into the dead output and went on
    sha = git(prod["repo"], "rev-parse", "HEAD").strip()
    assert _state(prod) == f"finished {sha} 0\n"
    assert _log_has(prod, f"deploy: {sha[:12]} OK")


def test_the_deploy_output_is_kept_in_the_log(prod):
    r = _deploy(prod["repo"], prod["env"])
    assert _log_has(prod, r.stdout.strip().splitlines()[-1])
    assert _log_has(prod, "1 written")


def test_a_deploy_killed_before_the_stop_starts_nothing(prod):
    r = _deploy(prod["repo"], {**prod["env"], "STUB_SIGNAL_check": "TERM"})
    assert r.returncode == 143
    assert r.stderr.splitlines()[-1] == "deploy: killed by SIGTERM"
    assert _kinds(prod) == ["check"]


def test_a_deploy_killed_without_a_ninho_task_starts_nothing(prod):
    r = _deploy(prod["repo"], {**_with(prod, stop="2"), "STUB_SIGNAL_install": "TERM"})
    assert r.returncode == 143
    assert _kinds(prod) == ["check", "stop", "install"]


def test_without_the_ninho_task_the_server_is_neither_started_nor_checked(prod):
    # ninho-task -Stop exits 2 when no task runs the server from prod's venv (not registered yet).
    r = _deploy(prod["repo"], _with(prod, stop="2"))
    assert r.returncode == 0, r.stderr
    assert _kinds(prod) == ["check", "stop", "install"]


def test_a_server_that_does_not_stop_changes_nothing_and_is_started_again(prod):
    r = _deploy(prod["repo"], _with(prod, stop="3"))
    assert r.returncode == 7   # not 3: the stop was tried, so the retry task must not try again (df-8x0m.23.58)
    assert "did not stop in time; nothing was installed, prod needs a look" in r.stderr
    assert _kinds(prod) == ["check", "stop", "start", "smoke"]
    assert not _mirrored(prod).exists()


def test_a_stop_that_fails_is_not_reported_as_busy(prod):
    """An error of ninho-task -Stop (access denied to the task) never passes on a retry."""
    r = _deploy(prod["repo"], _with(prod, stop="1"))
    assert r.returncode == 1
    assert "ninho-task -Stop failed with exit 1" in r.stderr
    assert "again later" not in r.stderr
    assert "does not answer" not in r.stderr   # the smoke test passed (the stub's default)
    assert _kinds(prod) == ["check", "stop", "start", "smoke"]
    assert not _mirrored(prod).exists()
    assert "rollback" not in _kinds(prod)


def test_a_failed_stop_then_a_failed_start_says_so_not_that_the_server_does_not_answer(prod):
    r = _deploy(prod["repo"], _with(prod, stop="1", start="1"))
    assert r.returncode == 1
    assert "the ninho server did not start (ninho-task -Start exit 1); prod needs a look" in r.stderr
    assert "does not answer" not in r.stderr
    assert _kinds(prod) == ["check", "stop", "start"]


@pytest.mark.parametrize(("rcs", "said"), [({"check": "5"}, "a job runs"), ({"check": "3"}, "prod is busy")])
def test_a_refusal_before_the_stop_touches_nothing(prod, rcs, said):
    """update-prod -Check refuses while a job runs (exit 5) or the API holds the venv (exit 3):
    stopping the server first would kill a job it started (df-8x0m.23.66)."""
    r = _deploy(prod["repo"], _with(prod, **rcs))
    assert r.returncode == int(rcs["check"])
    assert said in r.stderr
    assert "nothing changed" in r.stderr
    assert _kinds(prod) == ["check"]


@pytest.mark.parametrize("code", ["1", "127"])
def test_a_check_that_breaks_changes_nothing_and_ends_as_a_refusal(prod, code):
    """Exit 8, which the retry task tries again; the check's own code it would never retry (df-yxaly)."""
    r = _deploy(prod["repo"], _with(prod, check=code))
    assert r.returncode == 8
    assert f"-Check failed (exit {code}); nothing changed, run scripts/prod/deploy.sh again later" in r.stderr
    assert _kinds(prod) == ["check"]
    sha = git(prod["repo"], "rev-parse", "HEAD").strip()
    assert _state(prod) == f"finished {sha} 8\n"


def _pending(prod) -> Path:
    return prod["tmp"] / "ctmp" / "df-deploy.pending"


def test_the_pending_mark_keeps_the_time_of_the_first_try_until_a_deploy_goes_through(prod):
    """deploy_status.py reads it: since when prod does not follow main (df-yxaly)."""
    assert _deploy(prod["repo"], _with(prod, check="5")).returncode == 5
    first = _pending(prod).read_text(encoding="utf-8")
    assert abs(int(first) - time.time()) < 60
    _pending(prod).write_text("1000\n", encoding="utf-8")   # as if that try were long ago
    assert _deploy(prod["repo"], _with(prod, smoke="1")).returncode == 6
    assert _pending(prod).read_text(encoding="utf-8") == "1000\n"   # a later try does not restart the clock
    assert _deploy(prod["repo"], prod["env"]).returncode == 0
    assert not _pending(prod).exists()


@pytest.mark.parametrize("now", ["2026-12-02 05:30", "2026-12-02 06:29", "2026-12-06 05:45",
                                 "2026-12-06 09:30", "2026-12-06 10:29"])
def test_a_deploy_inside_a_closed_window_changes_nothing(prod, now):
    """05:30-06:30 every day (finance_daily at 06:00), Sunday 09:30-10:30 (backup at 10:00)."""
    r = _deploy(prod["repo"], {**prod["env"], "DEPLOY_NOW": now})
    assert r.returncode == 5
    assert "closed window" in r.stderr
    assert not prod["log"].exists()   # nothing built, nothing stopped, nothing installed
    sha = git(prod["repo"], "rev-parse", "HEAD").strip()
    assert _state(prod) == f"finished {sha} 5\n"


@pytest.mark.parametrize("now", ["2026-12-02 05:29", "2026-12-02 06:30", "2026-12-06 09:29",
                                 "2026-12-06 10:30", "2026-12-05 09:45", "2026-12-02T09:45:00-03:00"])
def test_a_deploy_outside_the_closed_windows_goes_on(prod, now):
    r = _deploy(prod["repo"], {**prod["env"], "DEPLOY_NOW": now})
    assert r.returncode == 0, r.stderr
    assert _kinds(prod) == DEPLOYED


def test_the_windows_are_in_brasilia_time(prod):
    r = _deploy(prod["repo"], {**prod["env"], "DEPLOY_NOW": "2026-12-02T08:45:00Z", "TZ": "UTC"})
    assert r.returncode == 5   # 05:45 in Brasilia


def test_a_busy_prod_is_left_alone_not_rolled_back(prod):
    r = _deploy(prod["repo"], _with(prod, install="3"))
    assert r.returncode == 3
    assert "nothing changed" in r.stderr
    assert _kinds(prod) == DEPLOYED   # the server it stopped is started again


def test_a_job_that_started_after_the_check_is_left_alone_not_rolled_back(prod):
    r = _deploy(prod["repo"], _with(prod, install="5"))
    assert r.returncode == 5
    assert "a job runs" in r.stderr
    assert _kinds(prod) == DEPLOYED


def test_a_failed_python_move_is_not_rolled_back(prod):
    # update-prod already put the old venv back (exit 4, df-n8ac.30); a rollback would move prod.
    r = _deploy(prod["repo"], _with(prod, install="4"))
    assert r.returncode == 4
    assert "prod is as it was" in r.stderr
    assert _kinds(prod) == DEPLOYED


def test_a_failed_install_rolls_back(prod):
    r = _deploy(prod["repo"], _with(prod, install="1"))
    assert r.returncode == 1
    assert _kinds(prod) == ROLLED_BACK
    assert "rolling back" in r.stderr
    assert "the release before is back and the ninho server answers" in r.stderr


def test_a_failed_rollback_is_reported(prod):
    r = _deploy(prod["repo"], _with(prod, install="1", rollback="1"))
    assert r.returncode == 1
    assert "the rollback failed too" in r.stderr
    assert "the release before is back" not in r.stderr
    assert "the ninho server answers, but the rollback did not go through" in r.stderr


def test_a_rollback_without_a_ninho_task_does_not_say_the_server_answers(prod):
    r = _deploy(prod["repo"], _with(prod, stop="2", install="1"))
    assert r.returncode == 1
    assert "the release before is back (no ninho task: the server was not checked)" in r.stderr
    assert "answers" not in r.stderr


@pytest.mark.parametrize(("rcs", "said"), [({"smoke": "1"}, "does not answer"),
                                           ({"start": "1"}, "did not start (ninho-task -Start exit 1)")])
def test_a_server_that_does_not_come_back_after_a_refusal_is_reported(prod, rcs, said):
    r = _deploy(prod["repo"], _with(prod, install="3", **rcs))
    assert r.returncode == 3
    assert f"the ninho server {said}; prod needs a look" in r.stderr
    assert "rollback" not in _kinds(prod)


def test_a_failed_smoke_test_rolls_back_and_starts_the_release_before(prod):
    r = _deploy(prod["repo"], _with(prod, smoke="1 0"))
    assert r.returncode == 6
    assert _kinds(prod) == [*DEPLOYED, "stop", "rollback", "start", "smoke"]
    assert "FAILED the smoke test; rolling back" in r.stderr
    assert "the release before is back and the ninho server answers" in r.stderr
    sha = git(prod["repo"], "rev-parse", "HEAD").strip()
    assert _state(prod) == f"finished {sha} 6\n"
    assert not _page(prod).exists()


@pytest.mark.parametrize("before", ["a = 0\n", None])
def test_a_failed_smoke_test_puts_the_workspace_back_too(prod, before):
    """The mirror ran before the smoke test: engine and workspace go back together."""
    if before is not None:
        _mirrored(prod).parent.mkdir(parents=True)
        _mirrored(prod).write_text(before, encoding="utf-8")
    r = _deploy(prod["repo"], _with(prod, smoke="1 0"))
    assert r.returncode == 6
    if before is None:
        assert not _mirrored(prod).exists()
    else:
        assert _mirrored(prod).read_text(encoding="utf-8") == before
    assert (finance_workspace.in_home(prod["home"]) / ".env").read_text(encoding="utf-8") == "prod's own\n"
    assert "back as it was before the mirror" in r.stdout


def test_a_workspace_that_does_not_go_back_is_reported(prod):
    sha = git(prod["repo"], "rev-parse", "HEAD").strip()
    journal = prod["tmp"] / "ctmp" / f"df-deploy-{sha[:12]}" / "workspace-backup" / ".mirror-journal"
    # The smoke test's call removes what the undo needs: a journal naming a backup that is not there.
    env = _with(prod, smoke="1 0")
    _mirrored(prod).parent.mkdir(parents=True)
    _mirrored(prod).write_text("a = 0\n", encoding="utf-8")
    bin_dir = Path(env["PATH"].split(os.pathsep)[0])
    real = (bin_dir / "powershell.exe").read_text(encoding="utf-8")
    (bin_dir / "powershell.exe").write_text(
        real.replace('seen=""', f'seen=""\n[[ $kind == smoke ]] && rm -rf "{journal.parent}/scripts"'), encoding="utf-8")
    r = _deploy(prod["repo"], env)
    assert r.returncode == 6
    assert "the workspace did not go back; prod needs a look" in r.stderr
    assert "the release before is back" not in r.stderr


def test_a_release_before_that_does_not_answer_either_is_reported(prod):
    r = _deploy(prod["repo"], _with(prod, smoke="1 1"))
    assert r.returncode == 6
    assert "after the rollback the ninho server does not answer; prod needs a look" in r.stderr


def test_a_worktree_never_deploys(prod):
    wt = add_worktree(prod["repo"], "df-x")
    r = _deploy(wt, prod["env"])
    assert (r.returncode, r.stdout) == (0, "")
    assert not prod["log"].exists()


def test_another_branch_of_the_main_checkout_never_deploys(prod):
    git(prod["repo"], "checkout", "-q", "-b", "other")
    r = _deploy(prod["repo"], prod["env"])
    assert (r.returncode, r.stdout) == (0, "")
    assert not prod["log"].exists()


def test_without_the_prod_config_nothing_is_deployed(prod, tmp_path):
    r = _deploy(prod["repo"], {**prod["env"], "DATAFORGE_PROD_CONFIG": str(tmp_path / "missing.env")})
    assert r.returncode == 0
    assert "nothing deployed" in r.stdout
    assert not prod["log"].exists()


def _mirrored(prod) -> Path:
    return finance_workspace.in_home(prod["home"]) / "scripts" / "a.py"


def test_the_workspace_of_the_same_commit_is_mirrored_after_the_install(prod):
    r = _deploy(prod["repo"], prod["env"])
    assert r.returncode == 0, r.stderr
    assert _mirrored(prod).read_text(encoding="utf-8") == "a = 1\n"
    assert (finance_workspace.in_home(prod["home"]) / ".env").read_text(encoding="utf-8") == "prod's own\n"
    assert "1 written" in r.stdout


def test_the_mirror_takes_the_folder_the_commit_names(prod):
    """df-8x0m.23.14.2: the deploy reads the workspace's folder from scripts/finance_workspace.py of the
    commit it deploys, so a commit that moves the folder mirrors it from its new place."""
    repo = prod["repo"]
    where = repo / "scripts" / "finance_workspace.py"
    where.write_text(where.read_text(encoding="utf-8").replace(f'FOLDER = "{finance_workspace.FOLDER}"',
                                                               'FOLDER = "elsewhere/finance"'), encoding="utf-8")
    (repo / "elsewhere").mkdir()
    git(repo, "mv", finance_workspace.FOLDER, "elsewhere/finance")
    git(repo, "commit", "-q", "-am", "move")
    r = _deploy(repo, prod["env"])
    assert r.returncode == 0, r.stderr
    assert _mirrored(prod).read_text(encoding="utf-8") == "a = 1\n"


@pytest.mark.parametrize("rc", ["3", "4", "5", "1"])
def test_no_mirror_when_the_install_did_not_go_through(prod, rc):
    _deploy(prod["repo"], _with(prod, install=rc))
    assert not _mirrored(prod).exists()


def test_prod_still_a_git_checkout_installs_the_engine_but_keeps_the_workspace(prod):
    (finance_workspace.in_home(prod["home"]) / ".git").mkdir()
    r = _deploy(prod["repo"], prod["env"])
    assert r.returncode == 0, r.stderr
    assert "still a git checkout" in r.stdout
    assert not _mirrored(prod).exists()
    assert _kinds(prod) == DEPLOYED


def test_a_failed_mirror_rolls_the_engine_back(prod):
    ws = finance_workspace.in_home(prod["home"])
    shutil.rmtree(ws)
    ws.write_text("a file where the workspace folder goes\n", encoding="utf-8")
    r = _deploy(prod["repo"], prod["env"])
    assert r.returncode == 1
    assert _kinds(prod) == ROLLED_BACK   # the server, still stopped, starts on the release before
    assert "mirror: FAILED" in r.stderr


def _page(prod) -> Path:
    return prod["home"] / "arquitetura.html"


def test_the_c4_diagrams_of_the_same_commit_are_built_into_prod(prod):
    r = _deploy(prod["repo"], prod["env"])
    assert r.returncode == 0, r.stderr
    assert _page(prod).read_text(encoding="utf-8") == "<html>c4</html>\n"
    sha = git(prod["repo"], "rev-parse", "HEAD").strip()
    src = prod["tmp"] / "ctmp" / f"df-deploy-{sha[:12]}" / "src" / "arquitetura"
    npx = [line for line in prod["log"].read_text(encoding="utf-8").splitlines() if line.startswith("npx ")]
    assert [line.split()[3] for line in npx] == ["validate", "build"]
    assert all(line.endswith(f" {src}") for line in npx)   # the release's own .c4, not the checkout's


def test_a_failed_c4_build_warns_and_keeps_the_deploy_and_the_previous_page(prod):
    _page(prod).write_text("previous\n", encoding="utf-8")
    r = _deploy(prod["repo"], {**prod["env"], "STUB_NPX_RC": "1"})
    assert r.returncode == 0
    assert "did not build" in r.stderr
    assert _page(prod).read_text(encoding="utf-8") == "previous\n"
    assert _kinds(prod) == DEPLOYED


@pytest.mark.parametrize("rcs", [{"install": "3"}, {"install": "4"}, {"check": "5"}, {"install": "1"},
                                 {"smoke": "1"}])
def test_no_c4_build_when_the_deploy_did_not_go_through(prod, rcs):
    _deploy(prod["repo"], _with(prod, **rcs))
    assert not _page(prod).exists()


def _state(prod) -> str:
    return (prod["tmp"] / "ctmp" / "df-deploy.state").read_text(encoding="utf-8")


@pytest.mark.parametrize(("rcs", "rc"), [({}, 0), ({"install": "3"}, 3), ({"install": "4"}, 4),
                                        ({"check": "5"}, 5), ({"install": "1"}, 1), ({"smoke": "1"}, 6),
                                        ({"stop": "3"}, 7)])
def test_every_ending_is_recorded_as_finished(prod, rcs, rc):
    r = _deploy(prod["repo"], _with(prod, **rcs))
    assert r.returncode == rc
    sha = git(prod["repo"], "rev-parse", "HEAD").strip()
    assert _state(prod) == f"finished {sha} {rc}\n"
    assert "did not reach its end" not in r.stderr


def _saude(prod) -> dict:
    return json.loads((prod["home"] / "deploy.json").read_text(encoding="utf-8"))


# deploy.json, what the ninho admin panel says of the deploys (df-fghwr): a failure that is not tried
# again is marked, and the last deploy that went through stays until another one does.
def test_the_panel_file_keeps_the_last_success_through_a_failure(prod):
    sha = git(prod["repo"], "rev-parse", "HEAD").strip()
    assert _deploy(prod["repo"], prod["env"]).returncode == 0
    ok = _saude(prod)
    assert (ok["sucesso"]["sha"], ok["tentativa"]["codigo"], ok["falha"], ok["pendente_desde"]) == (sha, 0, None, None)
    assert _deploy(prod["repo"], _with(prod, smoke="0 1")).returncode == 6   # one code per call, the log counts both deploys
    falhou = _saude(prod)
    assert (falhou["sucesso"], falhou["tentativa"]["codigo"], falhou["falha"]["codigo"]) == (ok["sucesso"], 6, 6)
    assert falhou["pendente_desde"] is not None


def test_a_refused_deploy_is_not_a_failure_in_the_panel_file(prod):
    assert _deploy(prod["repo"], _with(prod, check="5")).returncode == 5
    assert (_saude(prod)["falha"], _saude(prod)["sucesso"]) == (None, None)


def test_a_deploy_killed_midway_leaves_the_panel_file_of_its_start(prod):
    env = {**prod["env"], "UV": "false"}
    assert _deploy(prod["repo"], env).returncode != 0
    saude = _saude(prod)
    assert (saude["tentativa"]["codigo"], saude["falha"]) == (None, None)
    assert saude["pendente_desde"] is not None


def test_a_deploy_that_never_reached_its_end_is_reported_by_the_next(prod):
    """df-4j83: a session closed mid-pull killed the post-merge deploy during the build, silently."""
    (prod["tmp"] / "ctmp").mkdir()
    (prod["tmp"] / "ctmp" / "df-deploy.state").write_text(
        "running 369f19cd99430000 2026-11-30T14:43:26-03:00\n", encoding="utf-8")
    r = _deploy(prod["repo"], prod["env"])
    assert r.returncode == 0, r.stderr
    assert ("the deploy of 369f19cd9943 started at 2026-11-30T14:43:26-03:00 did not reach its end"
            in r.stderr)
    assert _state(prod).startswith("finished ")


def test_a_failed_build_leaves_the_deploy_running_for_the_next_to_report(prod):
    env = {**prod["env"], "UV": "false"}
    r = _deploy(prod["repo"], env)
    assert r.returncode != 0
    assert _state(prod).startswith("running ")
    assert not _ps_calls(prod["log"])   # update-prod never ran
    assert "did not reach its end" in _deploy(prod["repo"], prod["env"]).stderr


def test_a_second_deploy_while_one_runs_changes_nothing(prod):
    lock = prod["repo"] / ".git" / "df-deploy.lock"
    with lock.open("w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        r = _deploy(prod["repo"], prod["env"])
    assert r.returncode == 3
    assert "another deploy is running" in r.stderr
    assert not prod["log"].exists()


def _work_folder(prod, sha: str, text: str = "x") -> Path:
    folder = prod["tmp"] / "ctmp" / f"df-deploy-{sha}"
    folder.mkdir(parents=True)
    (folder / "constraints.txt").write_text(text, encoding="utf-8")
    return folder


def _cite(prod, name: str, folder: Path) -> None:
    """A release record as update-prod writes it: JSON with the Windows path of its constraints."""
    releases = prod["home"] / ".venv-prod" / "dataforge-releases"
    releases.mkdir(parents=True, exist_ok=True)
    win = f"C:\\\\tmp\\\\{folder.name}\\\\constraints.txt"
    (releases / name).write_text(f'{{"id": "x", "constraints": "{win}"}}', encoding="utf-8")


def test_a_deploy_that_went_through_keeps_only_the_work_folders_still_cited(prod):
    """Its own folder and those current.json and previous.json name stay; the rest go (df-o8hd)."""
    in_use = _work_folder(prod, "1" * 12)
    before = _work_folder(prod, "2" * 12)
    old = [_work_folder(prod, c * 12) for c in "3a"]
    _cite(prod, "current.json", in_use)
    _cite(prod, "previous.json", before)
    other = prod["tmp"] / "ctmp" / "df-deploy.keep-me"   # not a work folder: no -<sha> name
    other.write_text("k", encoding="utf-8")
    assert _deploy(prod["repo"], prod["env"]).returncode == 0
    sha = git(prod["repo"], "rev-parse", "HEAD").strip()
    left = sorted(p.name for p in (prod["tmp"] / "ctmp").glob("df-deploy-*"))
    assert left == sorted([in_use.name, before.name, f"df-deploy-{sha[:12]}"])
    assert not any(folder.exists() for folder in old)
    assert other.read_text(encoding="utf-8") == "k"
    assert (in_use / "constraints.txt").read_text(encoding="utf-8") == "x"


def test_without_release_records_only_this_deploys_folder_stays(prod):
    old = _work_folder(prod, "4" * 12)
    assert _deploy(prod["repo"], prod["env"]).returncode == 0
    assert not old.exists()


@pytest.mark.parametrize("rcs", [{"check": "5"}, {"install": "3"}, {"install": "1"}, {"smoke": "1"}])
def test_a_deploy_that_did_not_go_through_removes_no_work_folder(prod, rcs):
    """A rollback reads previous.json's folder, and a refusal changes nothing."""
    old = _work_folder(prod, "5" * 12)
    assert _deploy(prod["repo"], _with(prod, **rcs)).returncode != 0
    assert old.is_dir()


def _calls(prod, tool: str) -> list[str]:
    log = prod["log"]
    lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return [line for line in lines if line.startswith(f"{tool} ")]


def test_the_ninho_screens_are_built_on_the_linux_disk_and_only_dist_comes_back(prod):
    r = _deploy(prod["repo"], prod["env"])
    assert r.returncode == 0, r.stderr
    sha = git(prod["repo"], "rev-parse", "HEAD").strip()
    work = prod["tmp"] / "ctmp" / f"df-deploy-{sha[:12]}"
    ci, build = _calls(prod, "npm")
    assert ci.startswith("npm ci --ignore-scripts @ ")
    assert build.startswith("npm run build @ ")
    where = Path(build.split(" @ ")[1])
    assert where.name == "telas"
    assert where.parent.name == "ninho"
    assert not str(where).startswith(str(prod["tmp"] / "ctmp"))
    assert str(where) not in str(work)
    dist = work / "src" / "ninho" / "telas" / "dist"
    assert (dist / "built.js").read_text(encoding="utf-8") == "built\n"
    assert not (dist / "old.js").exists()
    order = [line.split()[0] for line in prod["log"].read_text(encoding="utf-8").splitlines()]
    assert order.index("npm") < order.index("uv")
    assert not where.exists()   # the temp folder is removed
    assert "building the ninho screens with node" in r.stdout


def test_a_failed_npm_ci_is_tried_again_like_a_failed_uv_build(prod):
    r = _deploy(prod["repo"], {**prod["env"], "STUB_NPM_FAIL": "ci"})
    sha = git(prod["repo"], "rev-parse", "HEAD").strip()
    assert r.returncode != 0
    assert _kinds(prod) == []
    assert _calls(prod, "uv") == []
    assert "install of the ninho screens' dependencies" in r.stderr
    assert "tried again" in r.stderr
    state = (prod["tmp"] / "ctmp" / "df-deploy.state").read_text(encoding="utf-8")
    assert state.startswith(f"running {sha} ")
    assert not any(Path(c.split(" @ ")[1]).exists() for c in _calls(prod, "npm"))


def test_a_failed_npm_run_build_is_final(prod):
    r = _deploy(prod["repo"], {**prod["env"], "STUB_NPM_FAIL": "build"})
    sha = git(prod["repo"], "rev-parse", "HEAD").strip()
    assert r.returncode == 9
    assert _kinds(prod) == []
    assert _calls(prod, "uv") == []
    assert "FAILED building the ninho screens" in r.stderr
    state = (prod["tmp"] / "ctmp" / "df-deploy.state").read_text(encoding="utf-8")
    assert state.strip() == f"finished {sha} 9"
    assert not any(Path(c.split(" @ ")[1]).exists() for c in _calls(prod, "npm"))


def test_npm_comes_from_the_NPM_variable(prod, tmp_path):
    fake = tmp_path / "other-npm"
    fake.write_text("#!/usr/bin/env bash\n[[ $1 == --version ]] || echo \"other $*\" >> \"$STUB_LOG\"\n"
                    "[[ $1 == run ]] && { mkdir -p dist; echo x > dist/x.js; }\nexit 0\n", encoding="utf-8")
    fake.chmod(0o755)
    r = _deploy(prod["repo"], {**prod["env"], "NPM": str(fake)})
    assert r.returncode == 0, r.stderr
    assert _calls(prod, "other") == ["other ci --ignore-scripts", "other run build"]
    assert _calls(prod, "npm") == []


def test_a_missing_npm_is_a_retried_failure_that_says_so(prod, tmp_path):
    r = _deploy(prod["repo"], {**prod["env"], "NPM": str(tmp_path / "no-such-npm")})
    sha = git(prod["repo"], "rev-parse", "HEAD").strip()
    assert r.returncode != 0
    assert _kinds(prod) == []
    assert "npm missing" in r.stdout
    assert "install of the ninho screens' dependencies" in r.stderr
    state = (prod["tmp"] / "ctmp" / "df-deploy.state").read_text(encoding="utf-8")
    assert state.startswith(f"running {sha} ")
