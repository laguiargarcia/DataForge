"""Follow one pull request from its CI to prod, doing what every session did by hand after `gh pr create` (df-6wq4j).

    pr_watch.py [<pr number or url>] [--accept-sonar] [--routes ROUTE...]
    pr_watch.py --hook    Claude Code PostToolUse hook (asyncRewake, .claude/settings.json): reads the hook's
                          JSON on stdin and follows the PR a `gh pr create` made, or the open PR of the branch
                          a `git push` pushed

Steps, each one stopping the watch with a report when it goes wrong:
1. the CI of the PR's head: it stops at the first check that fails, with the lines of its log that matter
   (a conflict with the base stops it too: no CI runs then);
2. Sonar, once it analysed the head: the gate, each open issue and hotspot. Anything open stops the
   watch before the merge, unless --accept-sonar (the session read it and justified each one);
3. the merge (`gh pr merge --merge`; a draft is not merged);
4. the deploy of the merge (needs ~/.config/dataforge/prod.env): main's CI red, a failed deploy or a
   refused one because prod is busy stop it; a deploy refused for another reason is tried again by itself;
5. the routes prod must serve: --routes, else the PR body's line `prod-routes: /api/a /api/b`,
   asked through scripts/prod/ninho-com-login.sh; the report gives the `Servido pela prod:` line;
6. the cleanup: the PR's worktree under .worktrees/ (when clean) and its local branch.

Run it again on a merged PR to follow it from step 4. Exit 2 always carries a report (asyncRewake wakes
the session only on 2); exit 0: nothing to watch, or another watcher of this PR already runs (it follows
each new head by itself).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "prod"))
from deploy_status import TRIED_AGAIN, read_config  # scripts/prod is a folder, not a package

SCRIPTS = Path(__file__).resolve().parents[1]
POLL = 30
DEADLINE = 110 * 60  # under the hook's timeout, so the session hears of a run that hangs
NO_RUN_LIMIT = 10 * 60
STILL = 30 * 60  # nothing watched changed for this long: say so, whatever state it is stuck in
SONAR_WAIT = 5 * 60
MERGE_WAIT = 3 * 60
GH_RETRIES = 5
SONAR = "https://sonarcloud.io/api"
LOG_TAIL = 30
LOG_MARKS = 20
OK = {"SUCCESS", "SKIPPED", "NEUTRAL"}
BUSY = "3"
PR_URL = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)")
JOB_URL = re.compile(r"/actions/runs/(\d+)/job/(\d+)")
ROUTES_LINE = re.compile(r"^prod-routes:(.*)$", re.MULTILINE)
ENV = r"(?:\w+=\S*\s+)*"
PR_CREATE = re.compile(rf"(?:^|[;&|(]\s*){ENV}gh\s+pr\s+create\b")
GIT_PUSH = re.compile(rf"(?:^|[;&|(]\s*){ENV}git\s+(?:-C\s+(\S+)\s+)?push\b")
LEADING_CD = re.compile(r"^\s*cd\s+([^;&|]+?)\s*&&")
LOG_LINE = re.compile(r"^[^\t]*\t[^\t]*\t\S+Z ?")  # `gh run view --log-failed`: job, step, timestamp, text
ANSI = re.compile(r"\x1b\[[0-9;]*m")
MARK = re.compile(r"##\[error\]|^E\s|^FAILED |^ERROR |Error:|error:|Traceback|AssertionError|What went wrong|surviving")
FOOTER = ("This report comes from scripts/dev/pr_watch.py, the one PR watcher every session shares. If it broke, "
          "missed something, or you had to ask gh, Sonar or prod again for something it should have said: fix it "
          "in this PR when the fix is small, else open a bead labeled pr-watch (CLAUDE.md, Git and pull requests).")


class Stop(Exception):
    """A step that ends the watch, with what it found."""


def gh(*args: str, cwd: str | None = None) -> str:
    return subprocess.run(["gh", *args], capture_output=True, check=True, encoding="utf-8", cwd=cwd).stdout


def git(folder: str | Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, check=False, encoding="utf-8")


def sonar(path: str, **params: str) -> dict:
    with urllib.request.urlopen(f"{SONAR}/{path}?{urllib.parse.urlencode(params)}", timeout=20) as answer:
        return json.load(answer)


def hook_target(event: dict) -> str | None:
    """The PR a hook call is about: the URL `gh pr create` printed, or the open PR of the pushed branch."""
    command = (event.get("tool_input") or {}).get("command") or ""
    response = event.get("tool_response") or {}
    printed = f"{response.get('stdout', '')}\n{response.get('stderr', '')}" if isinstance(response, dict) else str(response)
    if PR_CREATE.search(command) and (url := PR_URL.search(printed)):
        return url.group(0)
    push = GIT_PUSH.search(command)
    if not push:
        return None
    folder = push.group(1) or ((cd := LEADING_CD.match(command)) and cd.group(1).strip("'\"")) or ""
    folder = os.path.join(event.get("cwd") or os.getcwd(), os.path.expanduser(folder))
    branch = git(folder, "branch", "--show-current").stdout.strip() if os.path.isdir(folder) else ""
    if not branch:
        return None
    found = json.loads(gh("pr", "list", "--head", branch, "--state", "open", "--json", "url", cwd=folder) or "[]")
    return found[0]["url"] if found else None


class Moving:
    """Stops a wait whose watched state has not changed for STILL: an answer nobody expected must not
    keep a watcher silent (a required check that never reports, a run awaiting approval, a deploy left running)."""

    def __init__(self) -> None:
        self.seen, self.since = None, time.monotonic()

    def check(self, state: object, said: str) -> None:
        if state != self.seen:
            self.seen, self.since = state, time.monotonic()
        elif time.monotonic() - self.since > STILL:
            raise Stop(f"Nothing changed for {STILL // 60} min, so the watch stops here.\n{said}")


def retried(read, *args: str):
    """`read(*args)`, tried again on a failing gh (no network for a moment) up to GH_RETRIES times."""
    for attempt in range(GH_RETRIES):
        try:
            return read(*args)
        except subprocess.CalledProcessError:
            if attempt == GH_RETRIES - 1:
                raise
            time.sleep(POLL)
    return None


def view(pr: str) -> dict:
    fields = "number,url,state,isDraft,headRefOid,headRefName,baseRefName,mergeStateStatus,mergeCommit,body,statusCheckRollup"
    return json.loads(gh("pr", "view", pr, "--json", fields))


def repo_of(pull: dict) -> str:
    return PR_URL.match(pull["url"]).group(1)


def name(check: dict) -> str:
    return check.get("name") or check.get("context")  # a CheckRun or a StatusContext


def result(check: dict) -> str:
    return check.get("conclusion") or check.get("state") or check.get("status")


def pending(check: dict) -> bool:
    if check.get("__typename") == "StatusContext":
        return check.get("state") in ("PENDING", "EXPECTED")
    return check.get("status") != "COMPLETED"


def failed(check: dict) -> bool:
    return not pending(check) and result(check) not in OK


def excerpt(log: str) -> list[str]:
    """The lines of a failed log that matter: its error marks, then its tail, without prefixes or colours."""
    lines = [ANSI.sub("", LOG_LINE.sub("", line)).rstrip() for line in log.splitlines()]
    tail = lines[-LOG_TAIL:]
    marks = [line for line in lines[:-LOG_TAIL] if MARK.search(line)][-LOG_MARKS:]
    return [*marks, *(["…"] if marks else []), *tail]


def failed_log(repo: str, check: dict) -> list[str]:
    job = JOB_URL.search(check.get("detailsUrl") or "")
    if not job or check.get("conclusion") == "CANCELLED":
        return []
    try:
        return excerpt(gh("run", "view", job.group(1), "-R", repo, "--job", job.group(2), "--log-failed"))
    except subprocess.CalledProcessError as error:
        return [f"(log not read: {error.stderr.strip()})"]


def checks_lines(repo: str, rollup: list[dict]) -> list[str]:
    bad, still = [c for c in rollup if failed(c)], [c for c in rollup if pending(c)]
    lines = [f"CI: {len(rollup) - len(bad) - len(still)} passed or skipped, {len(bad)} not passed, {len(still)} pending"]
    for check in bad:
        lines.append(f"✗ {name(check)}: {result(check).lower()}  {check.get('detailsUrl') or check.get('targetUrl') or ''}")
        lines.extend(f"    {line}" for line in failed_log(repo, check))
    lines += [f"… {name(c)}: {result(c).lower()} since {c.get('startedAt') or '?'}" for c in still]
    if still:
        lines.append("  A job stuck in progress ignores `gh run cancel`: `gh api -X POST repos/<repo>/actions/runs/<id>/"
                     "force-cancel`, then `gh run rerun <id> --failed`.")
    return lines


def wait_ci(pr: str, start: float) -> dict:
    """Step 1: the PR once its head's CI passed, or once it closed."""
    moving = Moving()
    while True:
        pull = retried(view, pr)
        if pull["state"] != "OPEN":
            return pull
        repo, rollup = repo_of(pull), pull["statusCheckRollup"]
        if pull["mergeStateStatus"] == "DIRTY":
            raise Stop(f"The branch conflicts with {pull['baseRefName']}: merge origin/{pull['baseRefName']} into "
                       "it and push (no CI runs on a PR that conflicts).")
        if any(failed(c) for c in rollup):
            raise Stop("\n".join(checks_lines(repo, rollup)))
        runs = json.loads(retried(gh, "run", "list", "-R", repo, "--commit", pull["headRefOid"], "--json", "status"))
        waited = time.monotonic() - start
        if runs and all(r["status"] == "completed" for r in runs) and not any(pending(c) for c in rollup):
            return pull
        statuses = sorted(r["status"] for r in runs)
        moving.check((pull["headRefOid"], statuses, sorted(f"{name(c)} {result(c)}" for c in rollup)),
                     "\n".join([f"Runs of the head: {', '.join(statuses) or 'none'}", *checks_lines(repo, rollup)]))
        if not runs and waited > NO_RUN_LIMIT:
            raise Stop(f"No CI run started for the head in {NO_RUN_LIMIT // 60} min.")
        if waited > DEADLINE:
            raise Stop(f"CI still running after {DEADLINE // 60} min.\n" + "\n".join(checks_lines(repo, rollup)))
        time.sleep(POLL)


def where(item: dict) -> str:
    return f"{item['component'].split(':', 1)[-1]}:{item.get('line', '?')}"


def sonar_lines(pull: dict) -> tuple[list[str], bool]:
    """Step 2: what Sonar says of the head, and whether anything is open."""
    scan = next((c for c in pull["statusCheckRollup"] if c.get("name") == "sonar"), None)
    if scan is None or scan.get("conclusion") == "SKIPPED":
        return ["Sonar: did not run on this head"], False
    key, pr, sha = repo_of(pull).replace("/", "_"), str(pull["number"]), pull["headRefOid"]
    try:
        analysed = None
        for _ in range(SONAR_WAIT // POLL + 1):
            pulls = sonar("project_pull_requests/list", project=key)["pullRequests"]
            analysed = next((p["commit"]["sha"] for p in pulls if p["key"] == pr), None)
            if analysed == sha:
                break
            time.sleep(POLL)
        gate = sonar("qualitygates/project_status", projectKey=key, pullRequest=pr)["projectStatus"]
        issues = sonar("issues/search", componentKeys=key, pullRequest=pr, resolved="false", ps="100")["issues"]
        hotspots = sonar("hotspots/search", projectKey=key, pullRequest=pr, status="TO_REVIEW", ps="100")["hotspots"]
    except (OSError, ValueError, KeyError) as error:
        return [f"Sonar: could not read ({error})"], True
    stale = "" if analysed == sha else f" (its last analysis is of {str(analysed)[:7]}, not the head)"
    lines = [f"Sonar: gate {gate['status']}{stale}, {len(issues)} open issue(s), {len(hotspots)} hotspot(s) to review"]
    lines += [f"  gate {c['metricKey']}: {c.get('actualValue')} against {c['comparator']} {c['errorThreshold']}"
              for c in gate.get("conditions", []) if c["status"] != "OK"]
    lines += [f"  issue {i['rule']} {i['severity']} {where(i)} {i['message']}" for i in issues]
    lines += [f"  hotspot {h.get('ruleKey', '')} {where(h)} {h['message']}" for h in hotspots]
    return lines, bool(stale or issues or hotspots or gate["status"] != "OK")


def merge(pull: dict) -> dict:
    """Step 3: the PR merged (what auto-merge did, without its refusals on a clean or unstable PR)."""
    if pull["isDraft"]:
        raise Stop("The PR is a draft: not merged. `gh pr ready` it and run the watcher again.")
    try:
        gh("pr", "merge", pull["url"], "--merge")
    except subprocess.CalledProcessError as error:
        if "already merged" not in error.stderr:
            raise Stop(f"The merge was refused: {error.stderr.strip()}") from error
    for _ in range(MERGE_WAIT // 10):
        pull = retried(view, pull["url"])
        if pull["state"] == "MERGED":
            return pull
        time.sleep(10)
    raise Stop(f"Asked to merge, the PR is still {pull['state']} after {MERGE_WAIT // 60} min.")


def contains(repo: str, sha: str, commit: str) -> bool:
    """True when `sha` is `commit` or comes after it on its history."""
    status = gh("api", f"repos/{repo}/compare/{commit}...{sha}", "-q", ".status").strip()
    return status in ("identical", "ahead")


def wait_deploy(pull: dict, start: float) -> list[str]:
    """Step 4: the merge on prod, or why not."""
    config = Path(os.environ.get("DATAFORGE_PROD_CONFIG") or Path.home() / ".config/dataforge/prod.env")
    if not config.is_file():
        return ["Deploy: not followed (no prod.env: this is not the prod machine)"]
    tmp = Path(read_config(config)["PROD_TMP"])
    repo, commit = repo_of(pull), pull["mergeCommit"]["oid"]
    moving = Moving()
    while True:
        what, sha, code = ((tmp / "df-deploy.state").read_text(encoding="utf-8").split() + ["", "", ""])[:3] \
            if (tmp / "df-deploy.state").is_file() else ("", "", "")
        if what == "finished" and sha and retried(contains, repo, sha, commit):
            if code == "0":
                return [f"Deploy: prod runs {sha[:7]}, which holds the merge {commit[:7]}"]
            if code == BUSY:
                raise Stop(f"Deploy of {sha[:7]} refused: prod is busy (exit 3). Close the app as docs/commands.md, "
                           "'Prod is busy', says, then run the watcher again.")
            if code not in TRIED_AGAIN:
                log = tmp / "df-deploy.log"
                tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-LOG_TAIL:] if log.is_file() else []
                raise Stop("\n".join([f"Deploy of {sha[:7]} FAILED (exit {code}); prod is on the release before and "
                                      "it is not tried again. The end of $PROD_TMP/df-deploy.log:", *tail]))
        runs = json.loads(retried(gh, "run", "list", "-R", repo, "--commit", commit, "--event", "push",
                                  "--workflow", "ci", "--json", "status,conclusion,url"))
        if any(r["conclusion"] == "failure" for r in runs):
            raise Stop(f"Main's CI is red on the merge {commit[:7]}: {runs[0]['url']}. Nothing deploys until main is green.")
        seen = f"df-deploy.state: {what} {sha[:7]} {code}; main's runs of the merge: " + (
            ", ".join(f"{r['status']} {r['conclusion']}".strip() for r in runs) or "none")
        moving.check(seen, f"{seen}. docs/commands.md, 'The automatic deploy'.")
        if time.monotonic() - start > DEADLINE:
            raise Stop(f"The merge {commit[:7]} is not on prod after {DEADLINE // 60} min ({seen}).")
        time.sleep(POLL)


def ask_routes(routes: list[str]) -> list[str]:
    """Step 5: each route prod must serve, through Lucas's session."""
    if not routes:
        return []
    done = subprocess.run([str(SCRIPTS / "prod/ninho-com-login.sh"), *routes], capture_output=True,
                          check=False, encoding="utf-8")
    answers = done.stdout.strip().splitlines()
    if done.returncode != 0:
        raise Stop("\n".join(["Prod did not serve every route:", *answers, done.stderr.strip()]))
    return [f"Servido pela prod: {'; '.join(answers)}"]


def main_checkout() -> Path:
    """The clone's own folder, also when this script runs from one of its worktrees."""
    common = git(SCRIPTS, "rev-parse", "--path-format=absolute", "--git-common-dir").stdout.strip()
    return Path(common).parent


def clean(pull: dict) -> list[str]:
    """Step 6: the PR's worktree under .worktrees/, when clean, and its local branch."""
    root = main_checkout()
    branch = f"refs/heads/{pull['headRefName']}"
    listed = git(root, "worktree", "list", "--porcelain").stdout.split("\n\n")
    trees = [b.splitlines()[0].removeprefix("worktree ") for b in listed if f"branch {branch}" in b.splitlines()]
    lines = []
    for tree in trees:
        if not tree.startswith(str(root / ".worktrees")):
            continue
        if git(tree, "status", "--porcelain").stdout.strip():
            return [f"Cleanup: {tree} has uncommitted changes, left as it is"]
        gone = git(root, "worktree", "remove", tree)
        lines.append(f"Cleanup: removed {tree}" if gone.returncode == 0 else f"Cleanup: {tree} not removed: {gone.stderr.strip()}")
    if git(root, "branch", "-D", pull["headRefName"]).returncode == 0:
        lines.append(f"Cleanup: deleted the local branch {pull['headRefName']}")
    return lines


def follow(pr: str, accept_sonar: bool, routes: list[str]) -> str:
    start, lines = time.monotonic(), []
    try:
        pull = wait_ci(pr, start)
        if pull["state"] == "CLOSED":
            raise Stop("The PR was closed without a merge.")
        lines += checks_lines(repo_of(pull), pull["statusCheckRollup"])
        found, open_ = sonar_lines(pull)
        lines += found
        if pull["state"] == "OPEN":
            if open_ and not accept_sonar:
                raise Stop("Not merged: fix what Sonar says and push, or justify each one in the PR and run "
                           "`pr_watch.py <pr> --accept-sonar`.")
            pull = merge(pull)
            lines.append(f"Merged as {pull['mergeCommit']['oid'][:7]}")
        elif open_:
            lines.append("The PR merged before Sonar was read (auto-merge?): fix the above in a new PR or open a bead.")
        lines += wait_deploy(pull, start)
        routes = routes or (m.group(1).split() if (m := ROUTES_LINE.search(pull.get("body") or "")) else [])
        lines += ask_routes(routes) or ["No routes asked (--routes, or a `prod-routes:` line in the PR body): when "
                                        "the bead changes what a screen or the API reads, ask them with "
                                        "scripts/prod/ninho-com-login.sh."]
        lines += clean(pull)
    except Stop as stop:
        raise Stop("\n".join([*lines, str(stop)])) from None
    return "\n".join(lines)


def headline(pr: str) -> str:
    try:
        pull = view(pr)
    except subprocess.CalledProcessError:
        return f"PR {pr}"
    return f"PR #{pull['number']} {pull['state'].lower()}, head {pull['headRefOid'][:7]}  {pull['url']}"


def claim(pr: str) -> Path | None:
    """A pid file for this PR, or None when a live watcher already holds it."""
    path = Path(tempfile.gettempdir()) / f"pr-watch-{re.sub(r'[^\w]+', '_', pr)}.pid"
    try:
        os.kill(int(path.read_text()), 0)
        return None
    except (OSError, ValueError):
        path.write_text(str(os.getpid()))
        return path


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("pr", nargs="?")
    parser.add_argument("--hook", action="store_true")
    parser.add_argument("--accept-sonar", action="store_true")
    parser.add_argument("--routes", nargs="+", default=[])
    args = parser.parse_args(argv)
    if not args.hook and not args.pr:
        parser.error("give a PR number or url")
    try:
        pr = hook_target(json.load(sys.stdin)) if args.hook else gh("pr", "view", args.pr, "--json", "url", "-q", ".url").strip()
        held = claim(pr) if pr else None
        if held is None:
            return 0
        os.chdir(main_checkout())  # the session may remove the worktree it ran from while this waits
        try:
            body, ending = follow(pr, args.accept_sonar, args.routes), "Verdict: merged and on prod; close the bead."
        except Stop as stop:
            body, ending = str(stop), "Verdict: stopped, act on what is above."
        finally:
            held.unlink(missing_ok=True)
        print("\n".join([headline(pr), body, ending, "", FOOTER]), file=sys.stderr)
    except Exception:  # noqa: BLE001 -- any failure must reach the session so it fixes the watcher
        print(f"pr_watch.py failed:\n{traceback.format_exc()}\n{FOOTER}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
