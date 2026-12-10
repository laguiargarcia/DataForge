"""Whether a pull request run tests its head's tree, and whether a push to main is a tree such a run
passed (df-n8ac.65).

Run by the `classify` job in .github/workflows/ci.yml, from the repository root, after
scripts/ci_classify.py, with the standard library only (the runner's python3) and the runner's `gh`
(GH_TOKEN of the job, permission checks: read). It prints `head_tree=true|false` and
`tested_tree=true|false` for $GITHUB_OUTPUT; the reasons go to stderr.

head_tree, on a pull_request: the commit the run tests (refs/pull/N/merge, the PR's head merged into
its base as it is now) has two parents and the tree of the second, the PR's head. Then the job
MARKER runs and passes, and so the run states on the head commit that it tested exactly that tree.
When the base holds anything the head lacks (main moved on, or a PR stacked on a feature branch),
the run tests another tree and MARKER is skipped.

tested_tree, on a push: HEAD is a merge of exactly two parents whose tree is HEAD^2's (the PR's head),
and the latest check runs of HEAD^2 (commits/<sha>/check-runs, every page) hold, from GitHub Actions
and in ONE check suite (one run of this workflow): MARKER, tests, tests-windows and testloop-tools
passed (testloop-tools may be skipped, see SKIPPABLE), and every `tests-shard (i/N)`, i = 1..N,
passed (a docs-only PR's run skips them, df-n8ac.53,
and tested no code), or the shards were skipped and both PRODUCT_JOBS passed: a PR that touched only the
product (classify's motor=false, df-8x0m.23.14.7) ran its tests there, on Linux and Windows, and the push
runs the Linux shards again. A matrix job its `if` skips leaves one check run whose name keeps the
expression (SKIPPED_SHARDS), never one per shard. That run tested this push's very tree, so CI skips the Windows jobs and the
other jobs that only repeat it (docs/testing.md). Anything else, and anything the script cannot know
(another event, git failing, `gh` missing, failing or hanging, an answer that is not the JSON
expected, any exception), is false with exit 0: every job runs. The script calls `gh` itself, as a
list of arguments: no answer of the API goes through a shell.

    python3 scripts/ci_tested_tree.py --event push --repo owner/name
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

MARKER = "tested-head-tree"
# The required checks of the PR run besides the shards; sonar and mutation-ok run again on the push.
PASSED = ("tests", "tests-windows", "testloop-tools")
# testloop-tools alone may be skipped (df-n8ac.52.1): a PR run skips it when classify said
# testloop=false, that is, its diff touches nothing the tool tests read, so the push, which has the
# PR head's very tree, skips nothing it should have run. Any other cause of a skip leaves a mark
# that fails this check: docs_only skips the shards too and tested_tree is false on a PR run, and a
# classify that failed or was cancelled runs the job (fail-safe `if`) or leaves the shards unpassed.
SKIPPABLE = ("testloop-tools",)
ACTIONS = "github-actions"
MERGE_PARENTS = 2
PER_PAGE = 100
MAX_PAGES = 10
TIMEOUT = 60  # seconds for each git or gh call
SHA = re.compile(r"[0-9a-f]{40}")
REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+")
SHARD = re.compile(r"tests-shard \((\d+)/(\d+)\)")
# The one check run of the shards' job when its `if` skipped it: GitHub does not expand the matrix then.
SKIPPED_SHARDS = re.compile(r"tests-shard \(\$\{\{ matrix\.shard \}\}/\d+\)")
# The jobs that run in the shards' place on a PR that touches only the product (df-8x0m.23.14.7).
PRODUCT_JOBS = ("tests-ninho (ubuntu-latest)", "tests-ninho (windows-latest)")


class Unknown(Exception):
    """What the script cannot know, or a condition that does not hold: false."""


def call(args: list[str], cwd: Path | None = None) -> str:
    try:
        proc = subprocess.run(args, cwd=cwd, capture_output=True, text=True, check=False, timeout=TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Unknown(f"{args[0]} {args[1]} did not answer: {error}") from error
    if proc.returncode != 0:
        raise Unknown(f"{' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


def merged_head(repo: Path) -> str:
    """HEAD^2 when HEAD is a merge of exactly two parents whose tree is HEAD^2's."""
    _, *parents = call(["git", "rev-list", "--parents", "-n", "1", "HEAD"], repo).split()
    if len(parents) != MERGE_PARENTS:
        raise Unknown(f"HEAD has {len(parents)} parent(s), not {MERGE_PARENTS}")
    head = parents[1]
    if not SHA.fullmatch(head):
        raise Unknown(f"HEAD^2 is not a commit id: {head!r}")
    trees = call(["git", "rev-parse", "HEAD^{tree}", "HEAD^2^{tree}"], repo).split()
    if len(trees) != MERGE_PARENTS or trees[0] != trees[1]:
        raise Unknown("HEAD's tree differs from HEAD^2's")
    return head


def api(path: str) -> dict:
    out = call(["gh", "api", path])
    try:
        answer = json.loads(out)
    except json.JSONDecodeError as error:
        raise Unknown(f"gh api {path} answered no JSON: {error}") from error
    if not isinstance(answer, dict):
        raise Unknown(f"gh api {path} answered {type(answer).__name__}, not an object")
    return answer


def check_runs(repo: str, head: str) -> list[dict]:
    """Every latest check run of `head`, page after page, as many as total_count says."""
    runs: list[dict] = []
    for page in range(1, MAX_PAGES + 1):
        answer = api(f"repos/{repo}/commits/{head}/check-runs?filter=latest&per_page={PER_PAGE}&page={page}")
        items, total = answer.get("check_runs"), answer.get("total_count")
        if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
            raise Unknown("the answer has no list of check_runs")
        if type(total) is not int:
            raise Unknown(f"the answer's total_count is {total!r}")
        runs += items
        if len(runs) >= total or not items:
            if len(runs) != total:
                raise Unknown(f"the pages list {len(runs)} check runs of {total}")
            return runs
    raise Unknown(f"more than {MAX_PAGES} pages of check runs")


def passed(run: dict) -> bool:
    return run.get("status") == "completed" and run.get("conclusion") == "success"


def skipped(run: dict) -> bool:
    return run.get("status") == "completed" and run.get("conclusion") == "skipped"


def suite(run: dict) -> object:
    check_suite = run.get("check_suite")
    return check_suite.get("id") if isinstance(check_suite, dict) else None


def suite_tested(runs: list[dict]) -> bool:
    """MARKER, PASSED and every tests-shard passed, all in MARKER's check suite."""
    ours = [r for r in runs if isinstance(r.get("app"), dict) and r["app"].get("slug") == ACTIONS]
    markers = [r for r in ours if r.get("name") == MARKER]
    if len(markers) != 1 or not passed(markers[0]) or type(suite(markers[0])) is not int:
        raise Unknown(f"no passed {MARKER}: the PR run did not test its head's tree")
    same = [r for r in ours if suite(r) == suite(markers[0])]
    for name in PASSED:
        found = [r for r in same if r.get("name") == name]
        if len(found) != 1 or not (passed(found[0]) or (name in SKIPPABLE and skipped(found[0]))):
            raise Unknown(f"{name} did not pass in the run that holds {MARKER}")
    shards_tested(same)
    return True


def shards_tested(same: list[dict]) -> None:
    """Every tests-shard of the suite passed, or their job was skipped and both PRODUCT_JOBS passed."""
    shards = [(SHARD.fullmatch(str(r.get("name"))), r) for r in same]
    shards = [(int(m[1]), int(m[2]), r) for m, r in shards if m]
    unexpanded = [r for r in same if SKIPPED_SHARDS.fullmatch(str(r.get("name")))]
    if not shards and len(unexpanded) == 1 and skipped(unexpanded[0]):
        if all([passed(r) for r in same if r.get("name") == name] == [True] for name in PRODUCT_JOBS):
            return
        raise Unknown("the shards were skipped and tests-ninho did not pass on Linux and Windows "
                      "(a docs-only PR's run skips them too)")
    counts = {n for _, n, _ in shards}
    if unexpanded or len(counts) != 1 or sorted(i for i, _, _ in shards) != list(range(1, counts.pop() + 1)):
        raise Unknown("the run does not hold one full set of tests-shard jobs")
    if not all(passed(r) for _, _, r in shards):
        raise Unknown("a tests-shard did not pass")


def tested_tree(repo: str, cwd: Path) -> bool:
    if not REPO.fullmatch(repo):
        raise Unknown(f"not a repository name: {repo!r}")
    head = merged_head(cwd)
    suite_tested(check_runs(repo, head))
    print(f"ci_tested_tree: the PR run of {head} tested this push's tree", file=sys.stderr)
    return True


def answer(event: str, repo: str, cwd: Path) -> tuple[bool, bool]:
    """(head_tree, tested_tree) for the event."""
    if event == "pull_request":
        return bool(merged_head(cwd)), False
    if event == "push":
        return False, tested_tree(repo, cwd)
    raise Unknown(f"a {event} run is neither")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--event", required=True, help="github.event_name")
    parser.add_argument("--repo", default="", help="github.repository, owner/name")
    args = parser.parse_args(argv)
    try:
        head, tested = answer(args.event, args.repo, Path.cwd())
    except Exception as why:  # noqa: BLE001 -- whatever goes wrong the answer is false and every job runs
        print(f"ci_tested_tree: {type(why).__name__}: {why}", file=sys.stderr)
        head, tested = False, False
    print(f"head_tree={'true' if head else 'false'}")
    print(f"tested_tree={'true' if tested else 'false'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
