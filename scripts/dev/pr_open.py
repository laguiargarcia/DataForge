"""Push the current branch and open its pull request with the house defaults, in one command (df-6wq4j).

    pr_open.py --title T (--body B | --body-file F) [--routes ROUTE...]

What every session typed by hand, with the parts it forgot: the push carries GETFINANCE_DATA (from
prod.env, for the leak guard); the PR goes to main; the body gets the `prod-routes:` line the watcher
asks prod for; auto-merge (`--merge`) is turned on. Title, body and the branch's commits are refused when
they carry a Co-Authored-By or a "Generated with Claude Code" line (CLAUDE.md). Run on a branch that has
its PR already, it pushes and turns auto-merge on again. The last line printed is the PR's URL: the hook
of scripts/dev/pr_watch.py reads it and starts the watcher.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "prod"))  # scripts/prod: deploy_status
from deploy_status import read_config

BASE = "main"
FORBIDDEN = ("co-authored-by", "generated with claude code")


def run(*args: str, env: dict | None = None) -> str:
    done = subprocess.run(args, capture_output=True, check=False, encoding="utf-8", env=env, timeout=300)
    if done.returncode != 0:
        sys.exit(f"{' '.join(args[:3])} failed:\n{done.stdout}{done.stderr}")
    return done.stdout.strip()


def push_env() -> dict:
    """The environment of the push, with GETFINANCE_DATA the leak guard needs."""
    env = dict(os.environ)
    config = Path(env.get("DATAFORGE_PROD_CONFIG") or Path.home() / ".config/dataforge/prod.env")
    if "GETFINANCE_DATA" not in env and config.is_file():
        env["GETFINANCE_DATA"] = f"{read_config(config)['PROD_HOME']}/ninho-dados/financas/data"
    return env


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--title", required=True)
    body = parser.add_mutually_exclusive_group(required=True)
    body.add_argument("--body")
    body.add_argument("--body-file", type=Path)
    parser.add_argument("--routes", nargs="+", default=[], help="what prod must serve once the merge is there")
    args = parser.parse_args(argv)
    text = args.body if args.body is not None else args.body_file.read_text(encoding="utf-8")
    if args.routes:
        text = f"{text.rstrip()}\n\nprod-routes: {' '.join(args.routes)}\n"
    branch = run("git", "branch", "--show-current")
    if branch in ("", BASE):
        sys.exit(f"pr_open.py opens the PR of a feature branch, not of {branch or 'a detached HEAD'}.")
    commits = run("git", "log", f"origin/{BASE}..HEAD", "--format=%B")
    if found := [f for f in FORBIDDEN if f in f"{args.title}\n{text}\n{commits}".lower()]:
        sys.exit(f"Refused: the title, body or a commit carries {', '.join(found)} (CLAUDE.md forbids it).")
    run("git", "push", "-u", "origin", branch, env=push_env())
    url = run("gh", "pr", "list", "--head", branch, "--state", "open", "--json", "url", "-q", ".[0].url")
    if not url:
        url = run("gh", "pr", "create", "--base", BASE, "--head", branch, "--title", args.title, "--body", text)
    merged = subprocess.run(["gh", "pr", "merge", url, "--auto", "--merge"], capture_output=True, check=False,
                            encoding="utf-8", timeout=120)
    if merged.returncode != 0 and "clean status" in merged.stderr:  # its CI is green already: merge it now
        run("gh", "pr", "merge", url, "--merge")
    elif merged.returncode != 0:
        sys.exit(f"Auto-merge not turned on for {url}:\n{merged.stderr}")
    print(url)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
