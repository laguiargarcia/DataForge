"""scripts/prod/auto-deploy.sh (df-8x0m.23.58): when the timer pulls, deploys again, or leaves prod alone.

The script runs for real in a throwaway main checkout with a bare origin. The deploy is a fake
scripts/prod/deploy.sh committed in that repository: it records its call and writes
df-deploy.state as the real one does, with the exit code the test gives. A post-merge hook runs
it, as pre-commit's does in the real checkout. GitHub is a fake `gh` on PATH: STUB_GREEN names
the commits whose CI passed ("all" by default), and it records each question. No test touches prod,
Windows or the network.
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
# gh api "repos/{owner}/{repo}/actions/runs?head_sha=<sha>&event=push" -q <filter>: answers with the
# runs of that commit and applies the script's own filter to them, as gh does. Every commit has runs
# that are not a green CI (a failed one, one still running, another workflow's success); a commit of
# STUB_GREEN ("all" by default) has the green one too. STUB_GH_RC makes every call fail with that
# code (GitHub does not answer).
_GH = """#!/usr/bin/env bash
echo "$2" >> "$GH_LOG"
if [[ -n ${STUB_GH_RC:-} ]]; then echo "gh: HTTP 503"; echo "more"; exit "$STUB_GH_RC"; fi
sha=${2#*head_sha=}; sha=${sha%%&*}
green=${STUB_GREEN-all}
runs='{"id":2,"name":"ci","conclusion":"failure"},{"id":3,"name":"ci","conclusion":null},{"id":4,"name":"deploy","conclusion":"success"},{"id":5,"name":"ci","conclusion":"cancelled"}'
if [[ $green == all || " $green " == *" $sha "* ]]; then runs+=',{"id":1,"name":"ci","conclusion":"success"}'; fi
[[ $3 == -q ]] && jq -r "$4" <<< "{\\"workflow_runs\\":[$runs]}"
"""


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
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "gh").write_text(_GH, encoding="utf-8")
    (bin_dir / "gh").chmod(0o755)
    env = {**os.environ, "DATAFORGE_PROD_CONFIG": str(config), "STUB_LOG": str(tmp_path / "calls.log"),
           "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "GH_LOG": str(tmp_path / "gh.log")}
    env.pop("STUB_GREEN", None)
    return {"repo": repo, "env": env, "log": tmp_path / "calls.log", "home": home,
            "state": tmp_path / "ctmp" / "df-deploy.state"}


def _run(prod, *args: str, cwd: Path | None = None, **env: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(SCRIPT), *args], cwd=cwd or prod["repo"], env={**prod["env"], **env},
                          capture_output=True, text=True, check=False)


def _asked(prod) -> list[str]:
    """The commits GitHub was asked about, in order."""
    log = Path(prod["env"]["GH_LOG"])
    if not log.exists():
        return []
    return [line.split("head_sha=")[1].split("&")[0] for line in log.read_text(encoding="utf-8").splitlines()]


def _deploys(prod) -> list[str]:
    """The commit of each deploy that ran, in order."""
    if not prod["log"].exists():
        return []
    return [line.split()[1] for line in prod["log"].read_text(encoding="utf-8").splitlines()]


def _head(repo: Path) -> str:
    return git(repo, "rev-parse", "HEAD").strip()


def _new_commits_on_origin(prod, count: int) -> list[str]:
    """origin/main gains `count` commits the main checkout does not have; returns them, oldest first."""
    repo = prod["repo"]
    before = _head(repo)
    new = []
    for n in range(count):
        write(repo / f"novo{n}.txt", "n\n")
        git(repo, "add", ".")
        git(repo, "commit", "-q", "-m", f"merged PR {n}")
        new.append(_head(repo))
    git(repo, "push", "-q", "origin", "main")
    git(repo, "reset", "-q", "--hard", before)
    git(repo, "update-ref", "refs/remotes/origin/main", before)   # as before any fetch
    return new


def _new_commit_on_origin(prod) -> str:
    return _new_commits_on_origin(prod, 1)[0]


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


@pytest.mark.parametrize("env", [{"STUB_GREEN": ""}, {"STUB_GH_RC": "1"}], ids=["not green", "github does not answer"])
def test_a_commit_without_a_green_ci_is_not_deployed(prod, env):
    """Red, still running or unknown: main waits (df-8glmv)."""
    before = _head(prod["repo"])
    new = _new_commit_on_origin(prod)
    _set_state(prod, f"finished {before} 0\n")
    r = _run(prod, **env)
    assert r.returncode == 0, r.stderr
    assert "1 commit(s) ahead and none has a green CI yet; waiting" in r.stdout
    said = f"GitHub did not say whether the CI of {new[:12]} is green (gh: HTTP 503); taken as not green"
    assert (said in r.stderr) == ("STUB_GH_RC" in env)   # a GitHub that fails is not read as a red main
    assert _head(prod["repo"]) == before
    assert _deploys(prod) == []
    assert _asked(prod) == [new]


def test_under_a_tip_that_is_not_green_the_newest_green_commit_is_deployed(prod):
    old, green, red, tip = _new_commits_on_origin(prod, 4)
    r = _run(prod, STUB_GREEN=f"{old} {green}")
    assert r.returncode == 0, r.stderr
    assert _head(prod["repo"]) == green
    assert _deploys(prod) == [green]
    assert _asked(prod) == [tip, red, green]   # newest first, and no further than the first green


def test_the_commit_the_workflow_gives_is_deployed_without_asking_github(prod):
    first, _tip = _new_commits_on_origin(prod, 2)
    r = _run(prod, first, STUB_GREEN="")
    assert r.returncode == 0, r.stderr
    assert _head(prod["repo"]) == first   # that commit, not the tip of main
    assert _deploys(prod) == [first]
    assert _asked(prod) == []


def test_a_given_commit_already_deployed_brings_nothing(prod):
    """The run of an older push that ends after a newer one was deployed."""
    first, second = _new_commits_on_origin(prod, 2)
    assert _run(prod, second).returncode == 0
    r = _run(prod, first)
    assert r.returncode == 0, r.stderr
    assert _head(prod["repo"]) == second
    assert _deploys(prod) == [second]


def test_a_given_commit_that_is_not_on_origin_main_is_refused(prod):
    new = _new_commit_on_origin(prod)
    worktree = add_worktree(prod["repo"], "y")
    git(worktree, "commit", "-q", "--allow-empty", "-m", "never merged")
    stray = _head(worktree)
    for given in (stray, "0" * 40, "not-a-commit"):
        r = _run(prod, given)
        assert r.returncode == 1
        assert "is not a commit of origin/main; nothing deployed" in r.stderr
    assert _head(prod["repo"]) != new
    assert _deploys(prod) == []


def test_the_deploy_workflow_runs_only_after_a_green_ci_of_a_push_to_main_on_the_prod_runner():
    """What keeps a pull request, a red run or another machine away from prod (df-8glmv)."""
    text = (SCRIPT.parents[2] / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
    assert "  workflow_run:\n    workflows: [ci]\n    types: [completed]\n    branches: [main]\n" in text
    assert "pull_request" not in text
    assert ("    if: github.event.workflow_run.conclusion == 'success' && "
            "github.event.workflow_run.event == 'push'\n") in text
    assert "    runs-on: [self-hosted, dataforge-prod]\n" in text
    assert "permissions: {}\n" in text
    assert 'scripts/prod/auto-deploy.sh "$SHA" || rc=$?' in text
    assert "${{" not in text.split("run: |")[1]   # the commit reaches the shell as a variable, never as text
    runner = (SCRIPT.parent / "systemd" / "dataforge-actions-runner.service").read_text(encoding="utf-8")
    assert "ExecStart=%h/actions-runner/run.sh\n" in runner
    assert "%h/.local/bin:" in runner
    assert "WindowsPowerShell" in runner


def test_a_given_commit_of_a_merged_branch_is_refused(prod):
    """An ancestor of origin/main that is not one of main's own commits: no push CI tested its tree."""
    repo = prod["repo"]
    before = _head(repo)
    git(repo, "checkout", "-q", "-b", "pr")
    write(repo / "pr.txt", "p\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "a commit of the PR")
    of_the_pr = _head(repo)
    git(repo, "checkout", "-q", "main")
    write(repo / "outro.txt", "o\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "main moved")
    git(repo, "merge", "-q", "--no-ff", "-m", "Merge pull request", "pr")
    git(repo, "push", "-q", "origin", "main")
    git(repo, "reset", "-q", "--hard", before)
    r = _run(prod, of_the_pr)
    assert r.returncode == 1
    assert "is not a commit of origin/main; nothing deployed" in r.stderr
    assert _head(repo) == before
    assert _deploys(prod) == []
