"""scripts/ci_tested_tree.py (df-n8ac.65): a pull request run says whether it tests its head's own
tree; a push to main is a tested tree only when it is a merge with its PR head's tree and that head's
check runs hold, in one run, tested-head-tree and every required test passed. Anything else, or
anything unknown, is false."""
import importlib.util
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
# A fake `gh`: logs each call's arguments, then answers the first
# FAKE_GH entry whose key ends the API path, as {"out": stdout, "code": exit code}; none is an error.
FAKE_GH = f"""#!{sys.executable}
import json, os, sys
with open(os.environ["FAKE_GH_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
for suffix, answer in json.loads(os.environ["FAKE_GH"]).items():
    if sys.argv[1:2] == ["api"] and sys.argv[2].endswith(suffix):
        sys.stdout.write(answer["out"])
        sys.exit(answer["code"])
sys.stderr.write("HTTP 404: Not Found\\n")
sys.exit(1)
"""
PAGE1, PAGE2 = "&page=1", "&page=2"
OURS, SONAR_SUITE = 126920716396, 126918578755
# The check runs of a real PR head (gh api commits/<sha>/check-runs?filter=latest, 2026-12-02), plus
# tested-head-tree, with only the fields the script reads: (name, conclusion).
FULL = [
    ("report", "success"), ("tests-windows", "success"), ("tests", "success"), ("sonar", "success"),
    ("coverage", "success"), ("mutation ${{ matrix.job }}", "skipped"), ("mutation-ok", "success"),
    ("tests-docs", "skipped"), ("orders (1/2)", "success"), ("tests-shard (1/2)", "success"),
    ("tests-windows-shard (1/3)", "success"), ("tests-windows-shard (2/3)", "success"),
    ("tests-shard (2/2)", "success"), ("tests-gui", "success"), ("tests-windows-shard (3/3)", "success"),
    ("tests-getfinance-windows", "success"), ("testloop-tools", "success"), ("windows-smoke", "success"),
    ("orders (2/2)", "success"), ("tests-getfinance", "success"), ("telas-ninho", "success"),
    ("mutation-targets", "success"), ("arquitetura", "success"), ("classify", "success"),
    ("quality", "success"), ("leak-scan", "success"), ("tested-head-tree", "success"),
]


def _check(name: str, conclusion: str | None, suite: int = OURS, slug: str = "github-actions",
           status: str = "completed") -> dict:
    return {"name": name, "status": status, "conclusion": conclusion, "check_suite": {"id": suite},
            "app": {"slug": slug}}


def _checks(changes: dict | None = None, drop: tuple[str, ...] = ()) -> list[dict]:
    """The real answer's check runs, plus SonarCloud's in its own suite; `changes` maps a name to
    the fields it gets instead."""
    runs = [_check(name, conclusion) for name, conclusion in FULL if name not in drop]
    runs.append(_check("SonarCloud Code Analysis", "success", SONAR_SUITE, "sonarqubecloud"))
    for run in runs:
        run.update((changes or {}).get(run["name"], {}))
    return runs


def _page(runs: list[dict], total: int | None = None) -> str:
    return json.dumps({"total_count": len(runs) if total is None else total, "check_runs": runs})


def _ok(out: str) -> dict:
    return {"out": out, "code": 0}


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "init.defaultBranch=main",
                           *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def _commit(repo: Path, name: str, text: str) -> None:
    (repo / name).write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", name)


def _init(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _commit(repo, "base.py", "x = 1\n")
    return repo


def _merge_into(repo: Path, base: str, branch: str) -> None:
    """HEAD becomes `branch` merged into `base` with --no-ff, as GitHub's merge ref and merge button do."""
    _git(repo, "checkout", "-q", "--detach", base)
    _git(repo, "merge", "-q", "--no-ff", "-m", f"merge {branch} into {base}", branch)


def _merged(tmp_path: Path, main_moves: bool = False) -> Path:
    """main merged with a branch `pr` that holds main, or not when main moved after it."""
    repo = _init(tmp_path)
    _git(repo, "checkout", "-qb", "pr")
    _commit(repo, "pr.py", "y = 1\n")
    _git(repo, "checkout", "-q", "main")
    if main_moves:
        _commit(repo, "other.py", "z = 1\n")
    _merge_into(repo, "main", "pr")
    return repo


def _squashed(tmp_path: Path) -> Path:
    repo = _init(tmp_path)
    _commit(repo, "pr.py", "y = 1\n")
    return repo


def _octopus(tmp_path: Path) -> Path:
    repo = _init(tmp_path)
    for branch in ("a", "b"):
        _git(repo, "checkout", "-qb", branch, "main")
        _commit(repo, f"{branch}.py", "y = 1\n")
    _git(repo, "checkout", "-q", "main")
    _git(repo, "merge", "-q", "--no-ff", "-m", "octopus", "a", "b")
    return repo


def _same_tree(repo: Path) -> bool:
    return _git(repo, "rev-parse", "HEAD^{tree}") == _git(repo, "rev-parse", "HEAD^2^{tree}")


def _fake_gh(tmp_path: Path) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    gh = bin_dir / "gh"
    gh.write_text(FAKE_GH, encoding="utf-8")
    gh.chmod(stat.S_IRWXU)
    return bin_dir


def _classify(tmp_path: Path, repo: Path, answers: dict, *, cli: tuple[str, str] = ("push", REPO),
              path: str | None = None) -> tuple[str, list[list[str]]]:
    """The script's stdout in `repo`, given the event and repository `cli`, with the fake gh giving
    `answers` (or the PATH `path`), and the gh calls it made."""
    log = tmp_path / "gh.log"
    log.touch()
    env = os.environ | {"PATH": path or f"{_fake_gh(tmp_path)}{os.pathsep}{os.environ['PATH']}",
                        "FAKE_GH": json.dumps(answers), "FAKE_GH_LOG": str(log)}
    proc = subprocess.run([sys.executable, str(SCRIPT), "--event", cli[0], "--repo", cli[1]], cwd=repo, env=env,
                          capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
    calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    return proc.stdout, calls


TESTED = "head_tree=false\ntested_tree=true\n"
NOT_TESTED = "head_tree=false\ntested_tree=false\n"


def _not_tested(tmp_path: Path, repo: Path, answers: dict, **kwargs) -> list[list[str]]:
    out, calls = _classify(tmp_path, repo, answers, **kwargs)
    assert out == NOT_TESTED
    return calls


# --- A pull request run: does it test its head's tree --------------------------------------------

def test_a_pr_run_of_a_head_that_holds_its_base_tests_the_heads_tree(tmp_path):
    out, calls = _classify(tmp_path, _merged(tmp_path), {}, cli=("pull_request", REPO))
    assert (out, calls) == ("head_tree=true\ntested_tree=false\n", [])


def test_a_pr_run_of_a_head_behind_its_base_tests_another_tree(tmp_path):
    out, calls = _classify(tmp_path, _merged(tmp_path, main_moves=True), {}, cli=("pull_request", REPO))
    assert (out, calls) == (NOT_TESTED, [])


# The review's two cases (df-n8ac.65, round 1): at merge time the tree equals the PR head's, but the
# PR run tested the head merged into a base it no longer has. The PR run's classify says so, its
# tested-head-tree is skipped, and the push reads that.
SKIPPED_MARKER = _page(_checks({"tested-head-tree": {"conclusion": "skipped"}}))


def test_a_revert_on_main_after_the_pr_run_is_not_a_tested_tree(tmp_path):
    repo = _init(tmp_path)
    _git(repo, "checkout", "-qb", "pr")
    _commit(repo, "pr.py", "y = 1\n")
    _git(repo, "checkout", "-q", "main")
    _commit(repo, "m1.py", "z = 1\n")
    _merge_into(repo, "main", "pr")   # the PR run: the head merged into main with M1
    assert _classify(tmp_path, repo, {}, cli=("pull_request", REPO))[0] == NOT_TESTED
    _git(repo, "checkout", "-q", "main")
    _git(repo, "revert", "--no-edit", "HEAD")   # main drops M1: its tree is the PR's base again
    _merge_into(repo, "main", "pr")   # the push: no new PR run
    assert _same_tree(repo)
    _not_tested(tmp_path, repo, {PAGE1: _ok(SKIPPED_MARKER)})


def test_a_pr_stacked_on_a_branch_then_retargeted_to_main_is_not_a_tested_tree(tmp_path):
    repo = _init(tmp_path)
    _git(repo, "checkout", "-qb", "feat-a")
    _commit(repo, "a.py", "a = 1\n")
    _git(repo, "checkout", "-qb", "pr2", "main")
    _commit(repo, "docs.md", "d\n")
    _git(repo, "checkout", "-q", "feat-a")
    _commit(repo, "a2.py", "a = 2\n")
    _merge_into(repo, "feat-a", "pr2")   # the PR run, into feat-a with a code commit pr2 lacks
    assert _classify(tmp_path, repo, {}, cli=("pull_request", REPO))[0] == NOT_TESTED
    _merge_into(repo, "main", "pr2")   # retargeted to main and merged, no new run
    assert _same_tree(repo)
    _not_tested(tmp_path, repo, {PAGE1: _ok(SKIPPED_MARKER)})


# --- A push: is it a tree a PR run passed -----------------------------------------------------------

def test_a_merge_of_the_tree_a_full_pr_run_passed_is_a_tested_tree(tmp_path):
    repo = _merged(tmp_path)
    head = _git(repo, "rev-parse", "HEAD^2")
    out, calls = _classify(tmp_path, repo, {PAGE1: _ok(_page(_checks()))})
    assert out == TESTED
    assert calls == [["api", f"repos/{REPO}/commits/{head}/check-runs?filter=latest&per_page=100&page=1"]]


def test_check_runs_on_two_pages_are_read_whole(tmp_path):
    runs = _checks()
    answers = {PAGE1: _ok(_page(runs[:20], len(runs))), PAGE2: _ok(_page(runs[20:], len(runs)))}
    out, calls = _classify(tmp_path, _merged(tmp_path), answers)
    assert out == TESTED
    assert len(calls) == 2


def test_a_skipped_testloop_tools_is_a_tested_tree(tmp_path):
    """A PR whose diff touches nothing the tool tests read skips the job (df-n8ac.52.1)."""
    runs = _checks({"testloop-tools": {"conclusion": "skipped"}})
    assert _classify(tmp_path, _merged(tmp_path), {PAGE1: _ok(_page(runs))})[0] == TESTED


# A PR that touched only the product (classify's motor=false, df-8x0m.23.14.7), as GitHub records it: the
# shards' job skipped by its `if` is one check run named with the unexpanded matrix (as PR #572 showed for
# tests-ninho), and tests-ninho ran in their place, on Linux and Windows.
SHARD_NAMES = ("tests-shard (1/2)", "tests-shard (2/2)")
UNEXPANDED = "tests-shard (${{ matrix.shard }}/2)"
PRODUCT_RUNS = [_check("tests-ninho (ubuntu-latest)", "success"), _check("tests-ninho (windows-latest)", "success")]


def _product_only(*extra: dict, shards: str | None = "skipped") -> list[dict]:
    runs = _checks({"tests-gui": {"conclusion": "skipped"}}, drop=SHARD_NAMES)
    return runs + ([_check(UNEXPANDED, shards)] if shards else []) + list(extra)


def test_a_product_only_pr_run_is_a_tested_tree(tmp_path):
    assert _classify(tmp_path, _merged(tmp_path), {PAGE1: _ok(_page(_product_only(*PRODUCT_RUNS)))})[0] == TESTED


@pytest.mark.parametrize("runs", [
    pytest.param(_product_only(), id="no-tests-ninho"),
    pytest.param(_product_only(*PRODUCT_RUNS[:1]), id="only-the-linux-leg"),
    pytest.param(_product_only(PRODUCT_RUNS[0], _check("tests-ninho (windows-latest)", "failure")),
                 id="the-windows-leg-failed"),
    pytest.param(_product_only(PRODUCT_RUNS[0], _check("tests-ninho (windows-latest)", "skipped")),
                 id="the-windows-leg-skipped"),
    pytest.param(_product_only(PRODUCT_RUNS[0], _check("tests-ninho (windows-latest)", "success", 1)),
                 id="a-leg-in-another-suite"),
    pytest.param(_product_only(*PRODUCT_RUNS, PRODUCT_RUNS[1]), id="a-leg-twice"),
    pytest.param(_product_only(*PRODUCT_RUNS, shards=None), id="no-shard-at-all"),
    pytest.param(_product_only(*PRODUCT_RUNS, shards="success"), id="the-unexpanded-run-not-skipped"),
    pytest.param(_product_only(*PRODUCT_RUNS, _check(UNEXPANDED, "skipped")), id="two-unexpanded-runs"),
    pytest.param(_product_only(*PRODUCT_RUNS, shards=None) + [_check(UNEXPANDED, "skipped", 1)],
                 id="the-unexpanded-run-in-another-suite"),
    pytest.param(_checks() + [_check(UNEXPANDED, "skipped")] + PRODUCT_RUNS, id="unexpanded-beside-the-shards"),
    pytest.param(_checks({"tests-shard (2/2)": {"conclusion": "skipped"}}) + PRODUCT_RUNS, id="one-shard-skipped-one-passed"),
])
def test_skipped_shards_without_both_product_legs_passed_are_not_a_tested_tree(tmp_path, runs):
    _not_tested(tmp_path, _merged(tmp_path), {PAGE1: _ok(_page(runs))})


def test_a_check_that_failed_on_the_second_page_is_read(tmp_path):
    runs = _checks({"tests-shard (2/2)": {"conclusion": "failure"}})
    runs.sort(key=lambda run: run["name"] == "tests-shard (2/2)")
    answers = {PAGE1: _ok(_page(runs[:20], len(runs))), PAGE2: _ok(_page(runs[20:], len(runs)))}
    _not_tested(tmp_path, _merged(tmp_path), answers)


@pytest.mark.parametrize("runs", [
    pytest.param(_checks({"tested-head-tree": {"conclusion": "skipped"}}), id="tested-head-tree-skipped"),
    pytest.param(_checks(drop=("tested-head-tree",)), id="tested-head-tree-missing"),
    pytest.param(_checks({"tested-head-tree": {"app": {"slug": "another-app"}}}), id="tested-head-tree-of-another-app"),
    pytest.param(_checks({"tested-head-tree": {"check_suite": {"id": "1"}}}), id="a-suite-id-that-is-not-a-number"),
    pytest.param(_checks({"tests-windows": {"check_suite": {"id": 1}}}), id="checks-split-across-two-suites"),
    pytest.param(_checks({"tests-shard (2/2)": {"check_suite": {"id": 1}}}), id="a-shard-in-another-suite"),
    pytest.param(_checks({"tests-shard (2/2)": {"conclusion": "skipped"}}), id="one-shard-skipped"),
    pytest.param(_checks({"tests-shard (1/2)": {"conclusion": "skipped"}, "tests-shard (2/2)": {"conclusion": "skipped"},
                          "tests-docs": {"conclusion": "success"}}), id="a-docs-only-pr-run"),
    pytest.param(_checks({"tests-shard (2/2)": {"status": "in_progress", "conclusion": None}}), id="a-shard-in-progress"),
    pytest.param(_checks(drop=("tests-shard (2/2)",)), id="a-shard-missing"),
    pytest.param(_checks(drop=("tests-shard (1/2)", "tests-shard (2/2)")), id="no-shard"),
    pytest.param(_checks() + [_check("tests-shard (3/3)", "success")], id="two-shard-counts"),
    pytest.param(_checks({"tests": {"conclusion": "failure"}}), id="tests-failed"),
    pytest.param(_checks({"tests-windows": {"conclusion": "cancelled"}}), id="tests-windows-cancelled"),
    pytest.param(_checks(drop=("testloop-tools",)), id="testloop-tools-missing"),
    pytest.param(_checks({"testloop-tools": {"conclusion": "failure"}}), id="testloop-tools-failed"),
    pytest.param(_checks({"testloop-tools": {"conclusion": "cancelled"}}), id="testloop-tools-cancelled"),
    pytest.param(_checks({"testloop-tools": {"status": "in_progress", "conclusion": "skipped"}}), id="testloop-tools-skipped-in-progress"),
    pytest.param(_checks({"testloop-tools": {"check_suite": {"id": 1}, "conclusion": "skipped"}}), id="testloop-tools-skipped-in-another-suite"),
    pytest.param(_checks({"tests": {"conclusion": "skipped"}}), id="tests-skipped"),
    pytest.param(_checks({"tests-windows": {"conclusion": "skipped"}}), id="tests-windows-skipped"),
    pytest.param(_checks() + [_check("tested-head-tree", "success", 1)], id="two-tested-head-trees"),
    pytest.param([], id="no-check-run"),
])
def test_check_runs_that_do_not_show_one_full_passed_run_of_this_tree_are_not_a_tested_tree(tmp_path, runs):
    _not_tested(tmp_path, _merged(tmp_path), {PAGE1: _ok(_page(runs))})


@pytest.mark.parametrize("answers", [
    pytest.param({PAGE1: _ok(_page(_checks()[:20], 28))}, id="a-second-page-that-fails"),
    pytest.param({PAGE1: _ok(_page(_checks()[:20], 28)), PAGE2: _ok(_page([], 28))}, id="a-second-page-empty"),
    pytest.param({PAGE1: _ok(_page(_checks(), 27))}, id="more-than-total-count"),
    pytest.param({PAGE1: _ok(json.dumps({"check_runs": _checks()}))}, id="no-total-count"),
    pytest.param({PAGE1: _ok(json.dumps({"total_count": 1, "runs": _checks()}))}, id="no-check-runs"),
    pytest.param({PAGE1: _ok(json.dumps({"total_count": 1, "check_runs": ["tests"]}))}, id="a-run-that-is-not-an-object"),
    pytest.param({PAGE1: _ok(json.dumps(_checks()))}, id="a-list"),
    pytest.param({PAGE1: _ok("null")}, id="null"),
    pytest.param({PAGE1: _ok("")}, id="empty"),
    pytest.param({PAGE1: _ok('{"total_count": 28, "check_runs": [')}, id="malformed"),
    pytest.param({PAGE1: {"out": '{"message": "Bad credentials"}', "code": 1}}, id="an-error"),
])
def test_an_answer_the_script_cannot_read_whole_is_not_a_tested_tree(tmp_path, answers):
    _not_tested(tmp_path, _merged(tmp_path), answers)


def test_a_missing_gh_is_not_a_tested_tree(tmp_path):
    only_git = tmp_path / "only-git"
    only_git.mkdir()
    (only_git / "git").symlink_to(shutil.which("git"))
    _not_tested(tmp_path, _merged(tmp_path), {}, path=str(only_git))


def test_a_gh_that_hangs_is_not_a_tested_tree(tmp_path, monkeypatch, capsys):
    spec = importlib.util.spec_from_file_location("ci_tested_tree", SCRIPT)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    repo = _merged(tmp_path)
    log = tmp_path / "gh.log"
    gh = tmp_path / "bin" / "gh"
    gh.parent.mkdir()
    # sh, not the Python fake: on a loaded CI runner Python's start outlasted the timeout before it logged (df-ur1uk)
    gh.write_text('#!/bin/sh\necho "$*" >> "$FAKE_GH_LOG"\nexec sleep 30\n', encoding="utf-8")
    gh.chmod(stat.S_IRWXU)
    monkeypatch.setattr(script, "TIMEOUT", 2)
    monkeypatch.chdir(repo)
    monkeypatch.setenv("PATH", f"{gh.parent}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_GH_LOG", str(log))
    assert script.main(["--event", "push", "--repo", REPO]) == 0
    assert capsys.readouterr().out == NOT_TESTED
    assert log.read_text(encoding="utf-8").count("\n") == 1


@pytest.mark.parametrize("build", [
    pytest.param(lambda tmp: _merged(tmp, main_moves=True), id="pr-merged-behind-main"),
    pytest.param(_squashed, id="one-parent"),
    pytest.param(_octopus, id="three-parents"),
])
def test_a_push_whose_tree_no_pr_head_holds_is_not_a_tested_tree_and_asks_nothing(tmp_path, build):
    assert _not_tested(tmp_path, build(tmp_path), {PAGE1: _ok(_page(_checks()))}) == []


def test_a_repo_git_cannot_read_is_neither(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert _not_tested(tmp_path, empty, {}) == []
    assert _not_tested(tmp_path, empty, {}, cli=("pull_request", REPO)) == []


@pytest.mark.parametrize("event", ["workflow_dispatch", "pull_request_target", "merge_group", ""])
def test_an_event_that_is_not_push_or_pull_request_is_neither(tmp_path, event):
    assert _not_tested(tmp_path, _merged(tmp_path), {PAGE1: _ok(_page(_checks()))}, cli=(event, REPO)) == []


@pytest.mark.parametrize("name", ["", "owner", "owner/name/x", "owner/name?x=1", "../owner/name", "../name", "owner/na me"])
def test_a_repository_name_that_is_not_owner_slash_name_is_not_a_tested_tree(tmp_path, name):
    assert _not_tested(tmp_path, _merged(tmp_path), {"": _ok(_page(_checks()))}, cli=("push", name)) == []
