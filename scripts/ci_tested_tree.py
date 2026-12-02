"""Whether a push to main is a tree a green pull request run already tested (df-n8ac.65).

Run by the `classify` job in .github/workflows/ci.yml, from the repository root, after
scripts/ci_classify.py, with the standard library only (the runner's python3) and the runner's `gh`
(GH_TOKEN of the job, permission actions: read). It prints `tested_tree=true` or `tested_tree=false`
for $GITHUB_OUTPUT; the reasons go to stderr.

A push is a tested tree when all four hold:
1. HEAD has exactly two parents (a merge commit: a squash, a rebase or a direct commit has one);
2. HEAD's tree is HEAD^2's: the merge brought nothing from main the PR's head did not have;
3. a run of this workflow (WORKFLOW), event pull_request, head_sha HEAD^2, completed with success;
4. in that run every `tests-shard (k/n)` job completed with success, at least one of them: a
   docs-only PR's run skips them (df-n8ac.53) and tested no code.
Then CI skips the Windows jobs and the other jobs that only repeat what that run tested
(docs/testing.md). Anything else, and anything the script cannot know (another event, git failing,
`gh` failing, an answer that is not the JSON expected), is not a tested tree: every job runs. The
script reads the GitHub API itself, through `gh` as a list of arguments, because the second query
needs the run id the first one answers; no answer of the API goes through a shell.

    python3 scripts/ci_tested_tree.py --event push --repo owner/name
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

WORKFLOW = "ci.yml"
MERGE_PARENTS = 2
SHA = re.compile(r"[0-9a-f]{40}")
REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+")
SHARD_JOB = re.compile(r"tests-shard \(\d+/\d+\)")


class Unknown(Exception):
    """What the script cannot know, or a condition that does not hold: not a tested tree."""


def git(repo: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise Unknown(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout.strip()


def merged_head(repo: Path) -> str:
    """HEAD^2 when HEAD is a merge of two parents whose tree is HEAD^2's (conditions 1 and 2)."""
    _, *parents = git(repo, "rev-list", "--parents", "-n", "1", "HEAD").split()
    if len(parents) != MERGE_PARENTS:
        raise Unknown(f"HEAD has {len(parents)} parent(s), not {MERGE_PARENTS}")
    head = parents[1]
    if not SHA.fullmatch(head):
        raise Unknown(f"HEAD^2 is not a commit id: {head!r}")
    if git(repo, "rev-parse", "HEAD^{tree}") != git(repo, "rev-parse", "HEAD^2^{tree}"):
        raise Unknown("HEAD's tree differs from HEAD^2's: the merge brought changes the PR run did not test")
    return head


def api(path: str) -> dict:
    proc = subprocess.run(["gh", "api", path], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise Unknown(f"gh api {path} failed: {proc.stderr.strip()}")
    try:
        answer = json.loads(proc.stdout)
    except json.JSONDecodeError as error:
        raise Unknown(f"gh api {path} answered no JSON: {error}") from error
    if not isinstance(answer, dict):
        raise Unknown(f"gh api {path} answered {type(answer).__name__}, not an object")
    return answer


def listed(answer: dict, key: str) -> list[dict]:
    """answer[key], a list of objects holding all `total_count` of them (one page)."""
    items = answer.get(key)
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise Unknown(f"the answer has no list of {key}")
    if answer.get("total_count") != len(items):
        raise Unknown(f"the answer lists {len(items)} {key} of {answer.get('total_count')!r}")
    return items


def green_runs(answer: dict, head: str) -> list[int]:
    """The ids of the completed, successful pull_request runs of HEAD^2 (condition 3)."""
    return [run["id"] for run in listed(answer, "workflow_runs")
            if run.get("event") == "pull_request" and run.get("head_sha") == head
            and run.get("status") == "completed" and run.get("conclusion") == "success"
            and type(run.get("id")) is int]


def shards_passed(answer: dict) -> bool:
    """Every tests-shard job of the run completed with success, and there was one (condition 4)."""
    shards = [job for job in listed(answer, "jobs") if SHARD_JOB.fullmatch(str(job.get("name")))]
    return bool(shards) and all(job.get("status") == "completed" and job.get("conclusion") == "success"
                                for job in shards)


def tested_tree(event: str, repo: str, cwd: Path) -> bool:
    if event != "push":
        raise Unknown(f"a {event} run is never a tested tree")
    if not REPO.fullmatch(repo):
        raise Unknown(f"not a repository name: {repo!r}")
    head = merged_head(cwd)
    runs = green_runs(api(f"repos/{repo}/actions/workflows/{WORKFLOW}/runs"
                          f"?event=pull_request&head_sha={head}&status=success&per_page=100"), head)
    if not runs:
        raise Unknown(f"no green pull_request run of {head}")
    for run in runs:
        if shards_passed(api(f"repos/{repo}/actions/runs/{run}/jobs?filter=latest&per_page=100")):
            print(f"ci_tested_tree: run {run} tested {head}, whose tree this push is", file=sys.stderr)
            return True
    raise Unknown(f"no green run of {head} ran tests-shard (a docs-only PR's run skips it)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--event", required=True, help="github.event_name")
    parser.add_argument("--repo", default="", help="github.repository, owner/name")
    args = parser.parse_args(argv)
    try:
        result = tested_tree(args.event, args.repo, Path.cwd())
    except Unknown as why:
        print(f"ci_tested_tree: not a tested tree: {why}", file=sys.stderr)
        result = False
    print(f"tested_tree={'true' if result else 'false'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
