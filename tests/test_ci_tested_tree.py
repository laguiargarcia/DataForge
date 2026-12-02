"""scripts/ci_tested_tree.py: a push to main is a tested tree only when a merge brings exactly the tree a
green, full pull request run tested; anything else, or anything unknown, is not (df-n8ac.65)."""
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "ci_tested_tree.py"
REPO = "owner/name"
pytestmark = [
    pytest.mark.skipif(shutil.which("git") is None, reason="builds a throwaway git repo"),
    pytest.mark.skipif(sys.platform == "win32", reason="the fake gh is a script run through its shebang"),
]
# A fake `gh`: logs each call's arguments, then answers the first FAKE_GH entry whose key the API path
# starts with, as {"out": stdout, "code": exit code}; no entry is an error.
FAKE_GH = f"""#!{sys.executable}
import json, os, sys
with open(os.environ["FAKE_GH_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
for prefix, answer in json.loads(os.environ["FAKE_GH"]).items():
    if sys.argv[1:2] == ["api"] and sys.argv[2].startswith(prefix):
        sys.stdout.write(answer["out"])
        sys.exit(answer["code"])
sys.stderr.write("HTTP 404: Not Found\\n")
sys.exit(1)
"""
RUNS = f"repos/{REPO}/actions/workflows/ci.yml/runs?"
JOBS = f"repos/{REPO}/actions/runs/"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "init.defaultBranch=main",
                           *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def _commit(repo: Path, name: str, text: str) -> None:
    (repo / name).write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", name)


def _merged(tmp_path: Path, main_moves: bool = False) -> Path:
    """main merged with --no-ff a branch `pr` that holds main (or not, when main moved after it)."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _commit(repo, "base.py", "x = 1\n")
    _git(repo, "checkout", "-qb", "pr")
    _commit(repo, "pr.py", "y = 1\n")
    _git(repo, "checkout", "-q", "main")
    if main_moves:
        _commit(repo, "other.py", "z = 1\n")
    _git(repo, "merge", "-q", "--no-ff", "-m", "merge pr", "pr")
    return repo


def _squashed(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _commit(repo, "base.py", "x = 1\n")
    _commit(repo, "pr.py", "y = 1\n")
    return repo


def _octopus(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _commit(repo, "base.py", "x = 1\n")
    for branch in ("a", "b"):
        _git(repo, "checkout", "-qb", branch, "main")
        _commit(repo, f"{branch}.py", "y = 1\n")
    _git(repo, "checkout", "-q", "main")
    _git(repo, "merge", "-q", "--no-ff", "-m", "octopus", "a", "b")
    return repo


def _head2(repo: Path) -> str:
    return _git(repo, "rev-parse", "HEAD^2")


def _run_obj(head: str, **fields) -> dict:
    return {"id": 7, "event": "pull_request", "head_sha": head, "status": "completed", "conclusion": "success"} | fields


def _runs(*runs: dict) -> str:
    return json.dumps({"total_count": len(runs), "workflow_runs": list(runs)})


def _shard(k: int, conclusion: str = "success", status: str = "completed") -> dict:
    return {"name": f"tests-shard ({k}/2)", "status": status, "conclusion": conclusion}


def _jobs(*jobs: dict) -> str:
    return json.dumps({"total_count": len(jobs), "jobs": list(jobs)})


FULL = (_shard(1), _shard(2), {"name": "tests-windows-shard (1/3)", "status": "completed", "conclusion": "success"})
DOCS = (_shard(1, "skipped"), _shard(2, "skipped"), {"name": "tests-docs", "status": "completed", "conclusion": "success"})


def _ok(out: str) -> dict:
    return {"out": out, "code": 0}


def _classify(tmp_path: Path, repo: Path, answers: dict, *, event: str = "push",
              repo_name: str = REPO) -> tuple[str, list[list[str]]]:
    """The script's stdout in `repo` with the fake gh giving `answers`, and the gh calls it made."""
    bin_dir, log = tmp_path / "bin", tmp_path / "gh.log"
    bin_dir.mkdir(exist_ok=True)
    gh = bin_dir / "gh"
    gh.write_text(FAKE_GH, encoding="utf-8")
    gh.chmod(stat.S_IRWXU)
    log.touch()
    env = os.environ | {"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "FAKE_GH": json.dumps(answers),
                        "FAKE_GH_LOG": str(log)}
    proc = subprocess.run([sys.executable, str(SCRIPT), "--event", event, "--repo", repo_name], cwd=repo, env=env,
                          capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
    calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    return proc.stdout, calls


def test_a_merge_of_the_tree_a_green_full_pr_run_tested_is_a_tested_tree(tmp_path):
    repo = _merged(tmp_path)
    head = _head2(repo)
    out, calls = _classify(tmp_path, repo, {RUNS: _ok(_runs(_run_obj(head))), JOBS: _ok(_jobs(*FULL))})
    assert out == "tested_tree=true\n"
    assert calls == [["api", f"{RUNS}event=pull_request&head_sha={head}&status=success&per_page=100"],
                     ["api", f"{JOBS}7/jobs?filter=latest&per_page=100"]]


def test_one_full_run_among_green_runs_is_enough(tmp_path):
    """A docs-reduced run (id 7) and a full one (id 8) of the same head: the full one tested it."""
    repo = _merged(tmp_path)
    head = _head2(repo)
    answers = {RUNS: _ok(_runs(_run_obj(head), _run_obj(head, id=8))),
               f"{JOBS}7/": _ok(_jobs(*DOCS)), f"{JOBS}8/": _ok(_jobs(*FULL))}
    assert _classify(tmp_path, repo, answers)[0] == "tested_tree=true\n"


def _not_tested(tmp_path: Path, repo: Path, answers: dict, **kwargs) -> list[list[str]]:
    out, calls = _classify(tmp_path, repo, answers, **kwargs)
    assert out == "tested_tree=false\n"
    return calls


@pytest.mark.parametrize("runs", [
    pytest.param(lambda head: _runs(), id="no-run"),
    pytest.param(lambda head: _runs(_run_obj(head, conclusion="failure")), id="a-failed-run"),
    pytest.param(lambda head: _runs(_run_obj(head, conclusion="cancelled")), id="a-cancelled-run"),
    pytest.param(lambda head: _runs(_run_obj(head, status="in_progress", conclusion=None)), id="a-run-in-progress"),
    pytest.param(lambda head: _runs(_run_obj(head, event="push")), id="a-push-run"),
    pytest.param(lambda head: _runs(_run_obj("0" * 40)), id="a-run-of-another-commit"),
    pytest.param(lambda head: _runs(_run_obj(head, id="7")), id="a-run-id-that-is-not-a-number"),
    pytest.param(lambda head: _runs(_run_obj(head, id=True)), id="a-run-id-that-is-a-bool"),
    pytest.param(lambda head: json.dumps({"total_count": 2, "workflow_runs": [_run_obj(head)]}), id="a-second-page"),
    pytest.param(lambda head: json.dumps({"workflow_runs": [_run_obj(head)]}), id="no-total-count"),
    pytest.param(lambda head: json.dumps({"total_count": 1, "runs": [_run_obj(head)]}), id="no-workflow-runs"),
    pytest.param(lambda head: json.dumps({"total_count": 1, "workflow_runs": ["7"]}), id="a-run-that-is-not-an-object"),
    pytest.param(lambda head: json.dumps([_run_obj(head)]), id="a-list"),
    pytest.param(lambda head: "null", id="null"),
    pytest.param(lambda head: "", id="empty"),
    pytest.param(lambda head: '{"total_count": 1, "workflow_runs": [', id="malformed"),
])
def test_a_merge_without_a_green_pr_run_the_script_can_read_is_not_a_tested_tree(tmp_path, runs):
    repo = _merged(tmp_path)
    _not_tested(tmp_path, repo, {RUNS: _ok(runs(_head2(repo))), JOBS: _ok(_jobs(*FULL))})


@pytest.mark.parametrize("jobs", [
    pytest.param(_ok(_jobs(*DOCS)), id="a-docs-reduced-run"),
    pytest.param(_ok(_jobs(_shard(1), _shard(2, "skipped"))), id="a-shard-skipped"),
    pytest.param(_ok(_jobs(_shard(1), _shard(2, "failure"))), id="a-shard-failed"),
    pytest.param(_ok(_jobs(_shard(1), _shard(2, None, "in_progress"))), id="a-shard-in-progress"),
    pytest.param(_ok(_jobs({"name": "tests", "status": "completed", "conclusion": "success"})), id="no-shard"),
    pytest.param(_ok(json.dumps({"total_count": 3, "jobs": [_shard(1), _shard(2)]})), id="a-second-page"),
    pytest.param(_ok(""), id="empty"),
    pytest.param(_ok("{not json"), id="malformed"),
    pytest.param({"out": "", "code": 1}, id="an-error"),
])
def test_a_green_run_whose_shards_did_not_all_pass_is_not_a_tested_tree(tmp_path, jobs):
    repo = _merged(tmp_path)
    _not_tested(tmp_path, repo, {RUNS: _ok(_runs(_run_obj(_head2(repo)))), JOBS: jobs})


@pytest.mark.parametrize("answer", [{"out": "", "code": 1}, {"out": '{"message": "Bad credentials"}', "code": 1}],
                         ids=["an-error", "an-error-with-json"])
def test_an_api_error_is_not_a_tested_tree(tmp_path, answer):
    repo = _merged(tmp_path)
    assert len(_not_tested(tmp_path, repo, {RUNS: answer})) == 1


@pytest.mark.parametrize("build", [
    pytest.param(lambda tmp: _merged(tmp, main_moves=True), id="pr-merged-behind-main"),
    pytest.param(_squashed, id="one-parent"),
    pytest.param(_octopus, id="three-parents"),
])
def test_a_push_whose_tree_no_pr_head_holds_is_not_a_tested_tree_and_asks_nothing(tmp_path, build):
    """The tree differs from HEAD^2's, or there is no single HEAD^2: squash, rebase, direct commit."""
    repo = build(tmp_path)
    head = _git(repo, "rev-parse", "HEAD")
    answers = {RUNS: _ok(_runs(_run_obj(head))), JOBS: _ok(_jobs(*FULL))}
    assert _not_tested(tmp_path, repo, answers) == []


def test_a_repo_git_cannot_read_is_not_a_tested_tree(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert _not_tested(tmp_path, empty, {}) == []


@pytest.mark.parametrize("event", ["pull_request", "workflow_dispatch", "pull_request_target", "merge_group", ""])
def test_an_event_that_is_not_push_is_never_a_tested_tree(tmp_path, event):
    repo = _merged(tmp_path)
    answers = {RUNS: _ok(_runs(_run_obj(_head2(repo)))), JOBS: _ok(_jobs(*FULL))}
    assert _not_tested(tmp_path, repo, answers, event=event) == []


@pytest.mark.parametrize("name", ["", "owner", "owner/name/x", "owner/name?x=1", "../owner/name", "../name", "owner/na me"])
def test_a_repository_name_that_is_not_owner_slash_name_is_not_a_tested_tree(tmp_path, name):
    repo = _merged(tmp_path)
    answers = {"": _ok(_runs(_run_obj(_head2(repo))))}
    assert _not_tested(tmp_path, repo, answers, repo_name=name) == []
