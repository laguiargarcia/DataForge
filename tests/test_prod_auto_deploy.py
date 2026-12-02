"""scripts/prod/auto-deploy.sh (df-8x0m.23.58): when the timer pulls, deploys again, or leaves prod alone.

The script runs for real in a throwaway main checkout with a bare origin. The deploy is a fake
scripts/prod/deploy.sh committed in that repository: it records its call and writes
df-deploy.state as the real one does, with the exit code the test gives. A post-merge hook runs
it, as pre-commit's does in the real checkout. No test touches prod, Windows or the network.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.sessions_repo import add_worktree, git, make_repo, write

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="auto-deploy.sh runs in WSL (bash)")

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "prod" / "auto-deploy.sh"

_FAKE_DEPLOY = """#!/usr/bin/env bash
source "$DATAFORGE_PROD_CONFIG"
mkdir -p "$PROD_TMP"
sha=$(git rev-parse HEAD)
echo "deploy $sha" >> "$STUB_LOG"
n=$(grep -c '^deploy ' "$STUB_LOG")
rcs=(${FAKE_DEPLOY_RC:-0})
rc=${rcs[$((n-1))]:-0}
echo "finished $sha $rc" > "$PROD_TMP/df-deploy.state"
exit "$rc"
"""
_HOOK = "#!/usr/bin/env bash\nexec scripts/prod/deploy.sh\n"


@pytest.fixture
def prod(tmp_path):
    """A main checkout on main, level with origin/main, holding the fake deploy and its hook."""
    repo = make_repo(tmp_path)
    write(repo / "scripts" / "prod" / "deploy.sh", _FAKE_DEPLOY)
    (repo / "scripts" / "prod" / "deploy.sh").chmod(0o755)
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "release")
    git(repo, "push", "-q", "origin", "main")
    hook = repo / ".git" / "hooks" / "post-merge"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(_HOOK, encoding="utf-8")
    hook.chmod(0o755)
    home = tmp_path / "prod"
    config = tmp_path / "prod.env"
    config.write_text(f"PROD_HOME={home}\nPROD_TMP={tmp_path / 'ctmp'}\n", encoding="utf-8")
    env = {**os.environ, "DATAFORGE_PROD_CONFIG": str(config), "STUB_LOG": str(tmp_path / "calls.log")}
    return {"repo": repo, "env": env, "log": tmp_path / "calls.log", "home": home,
            "state": tmp_path / "ctmp" / "df-deploy.state"}


def _run(prod, cwd: Path | None = None, **env: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(SCRIPT)], cwd=cwd or prod["repo"], env={**prod["env"], **env},
                          capture_output=True, text=True, check=False)


def _deploys(prod) -> list[str]:
    """The commit of each deploy that ran, in order."""
    if not prod["log"].exists():
        return []
    return [line.split()[1] for line in prod["log"].read_text(encoding="utf-8").splitlines()]


def _head(repo: Path) -> str:
    return git(repo, "rev-parse", "HEAD").strip()


def _new_commit_on_origin(prod) -> str:
    """origin/main gains a commit the main checkout does not have; returns it."""
    repo = prod["repo"]
    before = _head(repo)
    write(repo / "novo.txt", "n\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "merged PR")
    new = _head(repo)
    git(repo, "push", "-q", "origin", "main")
    git(repo, "reset", "-q", "--hard", before)
    git(repo, "update-ref", "refs/remotes/origin/main", before)   # as before any fetch
    return new


def _set_state(prod, text: str) -> None:
    prod["state"].parent.mkdir(parents=True, exist_ok=True)
    prod["state"].write_text(text, encoding="utf-8")


def test_a_new_commit_on_origin_is_pulled_and_deployed_once(prod):
    new = _new_commit_on_origin(prod)
    r = _run(prod)
    assert r.returncode == 0, r.stderr
    assert _head(prod["repo"]) == new
    assert _deploys(prod) == [new]   # the hook's deploy; the script does not deploy it again
    assert f"prod is on {new[:12]}" in r.stdout


def test_nothing_new_and_prod_on_head_deploys_nothing(prod):
    _set_state(prod, f"finished {_head(prod['repo'])} 0\n")
    r = _run(prod)
    assert r.returncode == 0, r.stderr
    assert _deploys(prod) == []


@pytest.mark.parametrize("code", ["3", "5", "8"])
def test_a_refused_deploy_is_tried_again_on_the_next_run(prod, code):
    new = _new_commit_on_origin(prod)
    first = _run(prod, FAKE_DEPLOY_RC=f"{code} 0")
    assert first.returncode == int(code)   # the hook's deploy was refused: one try in this run
    assert _deploys(prod) == [new]
    second = _run(prod, FAKE_DEPLOY_RC=f"{code} 0")
    assert second.returncode == 0, second.stderr
    assert _deploys(prod) == [new, new]
    assert prod["state"].read_text(encoding="utf-8") == f"finished {new} 0\n"
    third = _run(prod)
    assert third.returncode == 0
    assert _deploys(prod) == [new, new]


@pytest.mark.parametrize("code", ["1", "4", "6", "7", "127"])
def test_a_failed_deploy_is_not_tried_again_and_every_run_says_so(prod, code):
    head = _head(prod["repo"])
    _set_state(prod, f"finished {head} {code}\n")
    for _ in range(2):
        r = _run(prod)
        assert r.returncode == 1
        assert f"the deploy of {head[:12]} FAILED (exit {code})" in r.stderr
    assert _deploys(prod) == []


def test_a_new_commit_after_a_failed_deploy_is_deployed(prod):
    _set_state(prod, f"finished {_head(prod['repo'])} 6\n")
    new = _new_commit_on_origin(prod)
    assert _run(prod).returncode == 0
    assert _deploys(prod) == [new]


def test_a_deploy_that_was_killed_is_run_again(prod):
    head = _head(prod["repo"])
    _set_state(prod, f"running {head} 2026-12-02T12:00:00-03:00\n")
    assert _run(prod).returncode == 0
    assert _deploys(prod) == [head]


@pytest.mark.parametrize("state", [None, "", "finished 0000000000000000000000000000000000000000 0\n"])
def test_prod_on_another_commit_is_deployed_even_when_the_hook_did_not_run(prod, state):
    (prod["repo"] / ".git" / "hooks" / "post-merge").unlink()
    if state is not None:
        _set_state(prod, state)
    new = _new_commit_on_origin(prod)
    r = _run(prod)
    assert r.returncode == 0, r.stderr
    assert _deploys(prod) == [new]


def test_a_main_checkout_that_cannot_fast_forward_fails_and_deploys_nothing(prod):
    _new_commit_on_origin(prod)
    write(prod["repo"] / "local.txt", "l\n")
    git(prod["repo"], "add", ".")
    git(prod["repo"], "commit", "-q", "-m", "a local commit")
    r = _run(prod)
    assert r.returncode not in (0, 3, 5)
    assert _deploys(prod) == []


def test_a_main_checkout_off_main_fails_and_deploys_nothing(prod):
    _new_commit_on_origin(prod)
    git(prod["repo"], "switch", "-q", "-c", "outra")
    r = _run(prod)
    assert r.returncode == 1
    assert "not on main" in r.stderr
    assert _deploys(prod) == []


def test_a_worktree_does_nothing(prod):
    _new_commit_on_origin(prod)
    worktree = add_worktree(prod["repo"], "x")
    r = _run(prod, cwd=worktree)
    assert r.returncode == 0
    assert "is a worktree" in r.stdout
    assert _deploys(prod) == []


def test_without_the_prod_config_it_does_nothing(prod, tmp_path):
    new = _new_commit_on_origin(prod)
    r = _run(prod, DATAFORGE_PROD_CONFIG=str(tmp_path / "missing.env"))
    assert r.returncode == 0
    assert _head(prod["repo"]) != new
    assert _deploys(prod) == []


def test_without_the_network_the_run_goes_on_with_what_it_has(prod, tmp_path):
    head = _head(prod["repo"])
    _set_state(prod, f"finished {head} 5\n")
    git(prod["repo"], "remote", "set-url", "origin", str(tmp_path / "gone.git"))
    r = _run(prod)
    assert r.returncode == 0, r.stderr
    assert "git fetch failed" in r.stderr
    assert _deploys(prod) == [head]   # the refused deploy is still tried again


def test_the_units_run_the_script_with_the_tools_on_path_and_a_refusal_is_not_a_failure():
    units = SCRIPT.parent / "systemd"
    service = (units / "dataforge-auto-deploy.service").read_text(encoding="utf-8")
    timer = (units / "dataforge-auto-deploy.timer").read_text(encoding="utf-8")
    assert "ExecStart=%h/src/DataForge/scripts/prod/auto-deploy.sh\n" in service
    assert os.access(SCRIPT, os.X_OK)
    path = next(line for line in service.splitlines() if line.startswith("Environment=PATH=")).split("=", 2)[2]
    assert {"%h/.local/bin", "/usr/bin", "/mnt/c/WINDOWS/System32/WindowsPowerShell/v1.0"} <= set(path.split(":"))
    assert "SuccessExitStatus=3 5\n" in service
    assert "Type=oneshot\n" in service
    assert "OnUnitInactiveSec=5min\n" in timer
    assert "WantedBy=timers.target\n" in timer
