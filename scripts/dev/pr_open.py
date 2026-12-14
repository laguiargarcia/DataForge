"""Push the current branch and open its pull request with the house defaults, in one command (df-6wq4j).

    pr_open.py --title T (--body B | --body-file F) [--routes ROUTE...]    the first time
    pr_open.py [--routes ROUTE...]                                         a branch that has its PR already

What every session typed by hand, with the parts it forgot: the push carries GETFINANCE_DATA (from
prod.env, for the leak guard); the PR goes to main; the body gets the `prod-routes:` line the watcher
asks prod for; auto-merge (`--merge`) is turned on. Title, body and the branch's commits are refused when
they carry a Co-Authored-By trailer or a "Generated with Claude Code" line (CLAUDE.md). Run on a branch that
has its PR already, it pushes, adds the routes to its body and turns auto-merge on again; a title or body
given then is said to be left aside. The last line printed is the PR's URL: the hook of scripts/dev/pr_watch.py
reads it and starts the watcher.

Before the push it says on stderr, never stopping it, two things CI would say a round later: the mutation
targets whose module or tests the branch edited (scripts/testloop/affected.py, under a second), each with
the commands that mutate and gate it here, and how many others CI mutates (df-est99); and the changed lines no test of the changed files runs (`cli.py
diff-cover --changed`, up to 90 s; df-1rwtd), which Sonar's gate counts on the PR. Both run in the checkout
pushed (the current directory's), whichever pr_open.py runs. With them and auto-merge's retries (up to
100 s) a run can pass the 120 s a session's Bash command gets by default, and a command killed between the
push and the PR leaves a branch with no PR and no watcher: run it with a timeout of 600000 ms.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "prod"))  # scripts/prod: deploy_status
from deploy_status import finance_data

BASE = "main"
MERGE_TRIES = 6
TESTLOOP = "scripts/testloop"
VENV_PYTHON = ".venv/bin/python"
EDITED = "edited:"  # affected.py's reason for a target whose own module or test file changed (its EDITED)
AFFECTED_SECONDS = 60
COVER_SECONDS = 120  # past diff-cover --changed's own limit (90 s), which it says itself
# The lines CLAUDE.md forbids, as the harness writes them; a text that only names them passes.
FORBIDDEN = re.compile(r"^\s*co-authored-by:|^\W*generated with \[?claude code", re.IGNORECASE | re.MULTILINE)


def run(*args: str, env: dict | None = None) -> str:
    done = subprocess.run(args, capture_output=True, check=False, encoding="utf-8", env=env, timeout=300)
    if done.returncode != 0:
        sys.exit(f"{' '.join(args[:3])} failed:\n{done.stdout}{done.stderr}")
    return done.stdout.strip()


def check(top: Path, seconds: int, *args: str) -> subprocess.CompletedProcess | str:
    """A check run before the push, from the root of the checkout pushed; what went wrong as text when it
    could not run."""
    try:
        return subprocess.run(args, capture_output=True, check=False, encoding="utf-8", cwd=top, timeout=seconds)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"{args[1]} did not run: {exc}"


def mutation_targets(top: Path) -> list[str]:
    """The targets CI will mutate for the branch: the edited ones with their local mutate and gate, the
    others counted, left to CI (docs/testing.md)."""
    done = check(top, AFFECTED_SECONDS, sys.executable, f"{TESTLOOP}/affected.py", "--base-ref", f"origin/{BASE}")
    try:
        picked = json.loads(done.stdout) if not isinstance(done, str) and done.returncode == 0 else None
    except ValueError:
        picked = None
    if picked is None:
        return [f"mutation: the targets are unknown, affected.py failed: {done if isinstance(done, str) else done.stderr.strip()[-1000:]}"]
    reasons = {module: reason for module, reason in (
        line.removeprefix("affected: ").split(": ", 1) for line in done.stderr.splitlines()
        if line.startswith("affected: ") and line.count(": ") > 1)}
    edited = [module for module in picked if reasons.get(module, "").startswith(EDITED)]
    lines = [f"mutation: this branch edited the module or tests of {len(edited)} target(s); mutate and gate them here "
             "before CI does (docs/testing.md):"] if edited else []
    lines += [f"  {module} ({reasons[module]}): {VENV_PYTHON} {TESTLOOP}/cli.py mutate {module} && "
              f"{VENV_PYTHON} {TESTLOOP}/cli.py gate {module}" for module in edited]
    if others := len(picked) - len(edited):
        lines.append(f"mutation: CI also mutates {others} target(s) that import what changed or share a changed file: "
                     "leave them to CI.")
    return lines


def uncovered_lines(top: Path) -> list[str]:
    """The changed lines no test of the changed files runs (`diff-cover --changed`)."""
    done = check(top, COVER_SECONDS, VENV_PYTHON, f"{TESTLOOP}/cli.py", "diff-cover", "--changed",
                 "--compare-branch", f"origin/{BASE}")
    if isinstance(done, str) or done.returncode not in (0, 1):
        why = done if isinstance(done, str) else (done.stdout + done.stderr).strip()[-2000:]
        return [f"coverage: diff-cover --changed could not judge the branch: {why}"]
    if done.returncode == 0:
        return []
    return ["coverage: changed lines that no test of the changed files runs (Sonar fails a PR under 80% on new"
            " code; a test elsewhere may run them, the full answer is cli.py diff-cover):", done.stdout.strip()]


def push_env() -> dict:
    """The environment of the push, with GETFINANCE_DATA the leak guard needs."""
    env = dict(os.environ)
    data = finance_data()
    if "GETFINANCE_DATA" not in env and data:
        env["GETFINANCE_DATA"] = data
    return env


def body_of(args: argparse.Namespace) -> str:
    if args.body is not None:
        return args.body
    return args.body_file.read_text(encoding="utf-8") if args.body_file else ""


def add_routes(url: str, routes: str, kept: bool) -> None:
    """The `prod-routes:` line on the body of a PR that exists, through the REST API (gh pr edit fails on
    this repository's GraphQL); a title or body given is said to be left aside."""
    if kept:
        print(f"{url} exists: its title and body are left as they are.", file=sys.stderr)
    old = run("gh", "pr", "view", url, "--json", "body", "-q", ".body")
    if routes and routes not in old:
        run("gh", "api", "-X", "PATCH", f"repos/{{owner}}/{{repo}}/pulls/{url.rsplit('/', 1)[-1]}",
            "-f", f"body={old.rstrip()}\n\n{routes}\n")


def auto_merge(url: str) -> None:
    """Auto-merge on; GitHub may refuse it with "unstable status" while checks start, so it is asked again."""
    for _ in range(MERGE_TRIES):
        merged = subprocess.run(["gh", "pr", "merge", url, "--auto", "--merge"], capture_output=True, check=False,
                                encoding="utf-8", timeout=120)
        if "unstable status" not in merged.stderr:
            break
        time.sleep(20)
    if merged.returncode != 0 and "clean status" in merged.stderr:  # its CI is green already: merge it now
        run("gh", "pr", "merge", url, "--merge")
    elif merged.returncode != 0:
        sys.exit(f"Auto-merge not turned on for {url}:\n{merged.stderr}")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--title")
    body = parser.add_mutually_exclusive_group()
    body.add_argument("--body")
    body.add_argument("--body-file", type=Path)
    parser.add_argument("--routes", nargs="+", default=[], help="what prod must serve once the merge is there")
    args = parser.parse_args(argv)
    branch = run("git", "branch", "--show-current")
    if branch in ("", BASE):
        sys.exit(f"pr_open.py opens the PR of a feature branch, not of {branch or 'a detached HEAD'}.")
    url = run("gh", "pr", "list", "--head", branch, "--state", "open", "--json", "url", "-q", ".[0].url")
    given = args.body is not None or args.body_file is not None
    if not url and not (args.title and given):
        sys.exit("A new PR needs --title and --body (or --body-file).")
    text = body_of(args)
    routes = f"prod-routes: {' '.join(args.routes)}" if args.routes else ""
    if FORBIDDEN.search(f"{args.title or ''}\n{text}\n{run('git', 'log', f'origin/{BASE}..HEAD', '--format=%B')}"):
        sys.exit("Refused: the title, body or a commit carries a Co-Authored-By or 'Generated with Claude Code' line "
                 "(CLAUDE.md forbids them).")
    top = Path(run("git", "rev-parse", "--show-toplevel"))
    for line in mutation_targets(top) + uncovered_lines(top):
        print(line, file=sys.stderr)
    run("git", "push", "-u", "origin", branch, env=push_env())
    if not url:
        url = run("gh", "pr", "create", "--base", BASE, "--head", branch, "--title", args.title, "--body",
                  f"{text.rstrip()}\n\n{routes}\n" if routes else text)
    else:
        add_routes(url, routes, kept=args.title or given)
    auto_merge(url)
    print(url)
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
