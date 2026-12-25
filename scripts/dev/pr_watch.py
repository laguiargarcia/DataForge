"""Follow one pull request from its CI to prod, doing what every session did by hand after `gh pr create` (df-6wq4j).

    pr_watch.py [<pr number or url>] [--routes ROUTE...]
    pr_watch.py <pr number or url> --avisar    for a session that waits for another session's PR: ends with a report
                          at the merge or at what stops it, beside the PR's own watcher, and changes nothing
    pr_watch.py --hook    Claude Code PostToolUse and PostToolUseFailure hook (asyncRewake, .claude/settings.json): reads the hook's
                          JSON on stdin and follows the PR a `gh pr create` or scripts/dev/pr_open.py made,
                          or the open PR of the branch a `git push` pushed

Steps, each one stopping the watch with a report when it goes wrong:
1. the CI of the PR's head, following each new head: it stops at the first check that fails, with the
   lines of its log that matter (a conflict with the base stops it too: no CI runs then); a failed `orders`
   job alone waits for the run to end, since `gh run rerun --failed` refuses before that, and its report
   gives that rerun (df-otskv);
2. Sonar, once it analysed the head: the gate, each open issue and hotspot;
3. the merge that auto-merge makes (a PR left open with auto-merge off is said; a clean one left open with it
   on gets it turned off and on again once);
4. the deploy of the merge (needs ~/.config/dataforge/prod.env): main's CI red on the merge's own run
   (even with a newer run going on, unless it was red before this watch got here: then it follows the newer
   run) or on the newest run after it, a failed deploy or one refused because prod is busy stop it; another
   refusal is tried again by itself;
5. the routes prod must serve: --routes, else the PR body's line `prod-routes: /api/a POST=202:/api/b#campo=valor`, asked
   through scripts/prod/ninho-com-login.sh, which takes the same forms; the report gives the `Servido pela prod:` line;
6. the cleanup of the PR's worktree under .worktrees/ and its local branch, when nothing but the merged
   commits and rebuildable caches would go.

It never ends silent: every call has a timeout, nothing that changes for STILL stops it, and an alarm
(or a SIGTERM) stops it with what it has. Run it again on a merged PR to follow it from step 4. Exit 2
always carries a report (asyncRewake wakes the session only on 2); exit 0: nothing to watch, a PR of
another repository, or another watcher of this PR already runs. Exit 2 reaches only the session that started
the hook: when its conversation moved to another session meanwhile (moved to the background), the report goes
to that one's messaging socket, else waits in the session registry for its next start (df-5ra8k). Linux only
(fcntl, SIGALRM, a Unix socket): it runs in WSL.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import shlex
import signal
import socket
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))  # scripts/: shellwords
sys.path.insert(0, str(SCRIPTS / "prod"))  # scripts/prod: deploy_status
sys.path.insert(0, str(SCRIPTS / "sessions"))  # scripts/sessions: state (the session registry)
import state
from deploy_status import TRIED_AGAIN, read_config
from shellwords import split_commands, strip_prefix

POLL = 30
DEADLINE = 100 * 60  # each wait (the PR's CI, the deploy after the merge) gives up here, with what it saw
HARD_LIMIT = 235 * 60  # SIGALRM: the whole watch, under the hook's timeout of 240 min
STILL = 50 * 60  # nothing watched changed for this long, above the longest job's timeout (mutation, 45 min)
NO_RUN_LIMIT = 10 * 60
SONAR_WAIT = 5 * 60
MERGE_WAIT = 3 * 60
GREEN_WAIT = SONAR_WAIT + 3 * MERGE_WAIT  # --avisar: above what the PR's own watcher takes to read Sonar and rearm the merge
GH_RETRIES = 5
GH_TIMEOUT = 90
ROUTES_TIMEOUT = 180
DELIVERY_WAIT = 30  # a message the session took shows in its transcript within seconds
SONAR = "https://sonarcloud.io/api"
LOG_TAIL = 30
LOG_MARKS = 20
OK = {"SUCCESS", "SKIPPED", "NEUTRAL"}
BUSY = "3"
SONAR_CHECKS = {"sonar", "SonarCloud Code Analysis"}  # the CI's job, and SonarCloud's own check, which may end first
CLOSED_UNMERGED = "The PR was closed without a merge."
PR_URL = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)")
JOB_URL = re.compile(r"/actions/runs/(\d+)/job/(\d+)")
ROUTES_LINE = re.compile(r"^prod-routes:(.*)$", re.MULTILINE)
# The forms of scripts/prod/ninho-com-login.sh: [METODO[=STATUS]:]/rota, and #campo=valor&... after a method that has a body.
ROUTE = re.compile(r"(?:(?:GET|POST|PUT|PATCH|DELETE)(?:=[0-9]{3})?:)?/[\w/.?=&-]*"
                   r"|(?:POST|PUT|PATCH|DELETE)(?:=[0-9]{3})?:/[\w/.?=&-]*#[^&=#\s]+=[^&#\s]*(?:&[^&=#\s]+=[^&#\s]*)*")
# What, in a command the hook cannot read, may have opened a PR or pushed to one.
MAY_OPEN = re.compile(r"pr_open\.py|\bgh\s+pr\s+create\b|\bgit\b[^\n]*\bpush\b")
BY_HAND = ("If the command opened a PR or pushed to one, follow it in the background: "
           "`python3 scripts/dev/pr_watch.py <number>`.")
NOT_A_PUSH = {"--dry-run", "-n", "--delete", "-d", "--tags", "--help"}
# A log line: `job<TAB>step<TAB>` (gh run view) or nothing (the jobs API), then the timestamp.
LOG_LINE = re.compile(r"^﻿?(?:[^\t]*\t[^\t]*\t)?\d{4}-\d\d-\d\dT[\d:.]+Z ?")
# Ignored paths a worktree may lose: caches and builds a command makes again.
REBUILT = re.compile(r"(?:^|/)(?:\.venv|__pycache__|[^/]+\.egg-info|\.pytest_cache|\.ruff_cache|\.mypy_cache|\.hypothesis|"
                     r"\.import_linter_cache|\.testloop|"
                     r"node_modules|dist|test-results|playwright-report|\.vitest)/$|(?:^|/)\.coverage$")
ANSI = re.compile(r"\x1b\[[0-9;]*m")
SEED = re.compile(r"--randomly-seed=(\d+)")
MARK = re.compile(r"##\[error\]|^E\s|^FAILED |^ERROR |Error:|error:|Traceback|AssertionError|What went wrong|surviving")
FOOTER = ("This report comes from scripts/dev/pr_watch.py, the one PR watcher every session shares. If it broke, "
          "missed something, or you had to ask gh, Sonar or prod again for something it should have said: fix it "
          "in this PR when the fix is small, else open a bead labeled pr-watch (CLAUDE.md, Git and pull requests).")


class Stop(Exception):
    """A step that ends the watch, with what it found."""


def gh(*args: str, cwd: str | None = None) -> str:
    return subprocess.run(["gh", *args], capture_output=True, check=True, encoding="utf-8", cwd=cwd,
                          timeout=GH_TIMEOUT).stdout


def git(folder: str | Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, check=False, encoding="utf-8",
                          timeout=GH_TIMEOUT)


def sonar(path: str, **params: str) -> dict:
    with urllib.request.urlopen(f"{SONAR}/{path}?{urllib.parse.urlencode(params)}", timeout=20) as answer:
        return json.load(answer)


def retried(read, *args: str, **params: str):
    """`read(*args, **params)`, tried again on a gh or Sonar that fails or hangs for a moment, up to GH_RETRIES times."""
    for attempt in range(GH_RETRIES):
        try:
            return read(*args, **params)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):  # OSError: urllib's, a timeout too
            if attempt == GH_RETRIES - 1:
                raise
            time.sleep(POLL)
    return None


def main_checkout() -> Path:
    """The clone's own folder, also when this script runs from one of its worktrees."""
    common = git(SCRIPTS, "rev-parse", "--path-format=absolute", "--git-common-dir").stdout.strip()
    return Path(common).parent


def home_repo() -> str:
    return gh("repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner", cwd=str(main_checkout())).strip()


def pushed_branch(words: list[str], cwd: str) -> tuple[str, str] | None:
    """(folder, branch) a `git … push …` pushes, or None when the words are no push of a branch."""
    folder, i = cwd, 1
    while i < len(words) and words[i].startswith("-"):
        if words[i] == "-C" and i + 1 < len(words):
            folder = os.path.join(folder, os.path.expanduser(words[i + 1]))
        i += 2 if words[i] in ("-C", "-c") else 1
    if words[:1] != ["git"] or words[i:i + 1] != ["push"] or NOT_A_PUSH & set(words[i + 1:]):
        return None
    refs = [w for w in words[i + 1:] if not w.startswith("-")][1:]  # after the remote
    branch = refs[-1].split(":")[-1].removeprefix("+").removeprefix("refs/heads/") if refs else "HEAD"
    if branch == "HEAD":
        branch = git(folder, "branch", "--show-current").stdout.strip()
    if not branch:  # folder is no checkout (a `cd "$X"` the hook cannot expand) or its HEAD is detached
        raise Stop(f"The PR watcher's hook could not tell which branch was pushed from {folder}, so no watcher "
                   f"started. {BY_HAND}")
    return folder, branch


def printed_by(event: dict) -> str:
    response = event.get("tool_response") or {}
    return f"{response.get('stdout', '')}\n{response.get('stderr', '')}" if isinstance(response, dict) else str(response)


def opens_a_pr(words: list[str]) -> bool:
    """The words run `gh pr create` or pr_open.py (a `cat` or `git add` of that file does not)."""
    if "--help" in words:
        return False
    script = next((i for i, w in enumerate(words) if w.endswith("pr_open.py")), None)
    return words[:3] == ["gh", "pr", "create"] or script == 0 or (
        script is not None and any(Path(w).name.startswith(("python", "timeout")) for w in words[:script]))


def inner_script(words: list[str]) -> str | None:
    """The script of a `bash -c '…'` (`-lc` too), or None."""
    if not words or Path(words[0]).name not in ("bash", "sh"):
        return None
    flag = next((i for i, w in enumerate(words) if re.fullmatch(r"-[a-z]*c", w)), len(words))
    return next(iter(words[flag + 1:]), None)


def hook_commands(command: str) -> list[list[str]]:
    """The simple commands of the hook's Bash call, those of a `bash -c` in its place; none when it cannot
    be read. One it cannot read that may have opened or pushed a PR stops with that, so the session starts
    the watcher itself instead of learning nothing (df-2c0aq)."""
    try:
        commands = [strip_prefix(words) for words in split_commands(command)]
    except ValueError as unreadable:
        if MAY_OPEN.search(command):
            raise Stop(f"The PR watcher's hook could not read this Bash command as shell ({unreadable}), so no "
                       f"watcher started. {BY_HAND}") from unreadable
        return []
    read = []
    for words in commands:
        script = inner_script(words)
        read += hook_commands(script) if script else [words]
    return read


def open_pr(folder: str, branch: str, after_failure: bool) -> str | None:
    """The open PR of the branch. After a command that failed, only when GitHub has the branch's head: the
    push went through and something after it failed (df-m3e9n)."""
    found = json.loads(gh("pr", "list", "--head", branch, "--state", "open", "--json", "url,headRefOid", cwd=folder) or "[]")
    if not found or (after_failure and git(folder, "rev-parse", branch).stdout.strip() != found[0]["headRefOid"]):
        return None
    return found[0]["url"]


def hook_target(event: dict) -> str | None:
    """The PR a hook call is about: the URL `gh pr create` or pr_open.py printed, else (its output went to a
    file, or it was a push) the open PR of the branch pushed (df-b6q8i)."""
    commands = hook_commands((event.get("tool_input") or {}).get("command") or "")
    if any(opens_a_pr(words) for words in commands) and (url := PR_URL.search(printed_by(event))):
        return url.group(0)
    cwd = event.get("cwd") or os.getcwd()
    for words in commands:
        if words[:1] == ["cd"] and len(words) > 1:
            cwd = os.path.join(cwd, os.path.expanduser(words[1]))
        elif pushed := pushed_branch(["git", "push"] if opens_a_pr(words) else words, cwd):
            return open_pr(*pushed, after_failure=event.get("hook_event_name") == "PostToolUseFailure")
    return None


def view(pr: str) -> dict:
    fields = ("number,url,state,isDraft,headRefOid,headRefName,baseRefName,mergeStateStatus,autoMergeRequest,"
              "mergeCommit,body,statusCheckRollup")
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


def excerpt(log: str) -> list[str]:
    """The lines of a failed log that matter: its error marks, then its tail up to its last `##[error]` (what
    comes after is the job's own cleanup), without prefixes or colours."""
    lines = [ANSI.sub("", LOG_LINE.sub("", line)).rstrip() for line in log.splitlines()]
    last = max((i for i, line in enumerate(lines) if line.startswith("##[error]")), default=len(lines) - 1)
    lines = lines[:last + 1]
    tail = lines[-LOG_TAIL:]
    marks = [line for line in lines[:-LOG_TAIL] if MARK.search(line)][-LOG_MARKS:]
    seed = [line for line in lines if SEED.search(line)][:1]  # pytest-randomly's header: the order to reproduce
    return [*seed, *marks, *(["…"] if marks or seed else []), *tail]


def failed_log(repo: str, check: dict) -> list[str]:
    """The log of a failed job, read through the jobs API: `gh run view --log-failed` refuses while the
    run's other jobs still go, which is when the watch stops."""
    job = JOB_URL.search(check.get("detailsUrl") or "")
    if not job or check.get("conclusion") == "CANCELLED":
        return []
    try:
        return excerpt(retried(gh, "api", f"repos/{repo}/actions/jobs/{job.group(2)}/logs"))
    except subprocess.CalledProcessError as error:
        return [f"(log not read: {error.stderr.strip()})"]
    except subprocess.TimeoutExpired:
        return ["(log not read: gh did not answer)"]


def failed_tests(log: list[str]) -> list[str]:
    """The tests a job's log names in pytest's short summary: `FAILED tests/test_a.py::test_b - why`."""
    return list(dict.fromkeys(line.removeprefix("FAILED ").split(" - ", 1)[0] for line in log if line.startswith("FAILED ")))


def orders_lines(check: dict, log: list[str], seed: str, elsewhere: dict[str, str]) -> list[str]:
    """How to reproduce a failed `orders` job and, when its log names the tests, the bead the failure becomes
    (docs/testing.md: an order-dependent failure or a new counterexample is a real finding; df-n8tr8).
    `elsewhere`: a test that failed in another job too (test -> that job) fails in any order, so it is the
    branch's failure, never an instability bead (df-015fn)."""
    tests = failed_tests(log)
    files = " ".join(dict.fromkeys(shlex.quote(t.split("::")[0]) for t in tests)) or "<the test's file>"
    reproduce = (f"pytest {files} -p randomly --randomly-seed={seed} --hypothesis-profile=explore "
                 f"--hypothesis-seed={seed}")
    lines = [f"  `orders` runs the suite in another random order (and Hypothesis' explore profile): a test that "
             f"passed in `tests` and fails here depends on the order or on a new example. Reproduce: `{reproduce}`."]
    if shared := [t for t in tests if t in elsewhere]:
        jobs = ", ".join(dict.fromkeys(elsewhere[t] for t in shared))
        lines.append(f"  {', '.join(shared)} failed in {jobs} too, in its own order: the failure is this branch's, "
                     "not the order's. Fix it; it is no instability bead.")
    if tests := [t for t in tests if t not in elsewhere]:
        more = f" (+{len(tests) - 1})" if len(tests) > 1 else ""
        title = f"Instável: {tests[0]}{more} falha no {name(check)} com a seed {seed}"
        about = (f"O job {name(check)} ({check.get('detailsUrl') or '?'}) falhou com --randomly-seed={seed} e o perfil "
                 f"explore do Hypothesis: {', '.join(tests)}. Passou no job tests, então depende da ordem (estado de "
                 f"módulo, variável de ambiente, arquivo que sobrou) ou de um exemplo novo. Reproduz: {reproduce}")
        done = "o comando de reprodução passa, com o vazamento corrigido ou o contraexemplo como teste fixo"
        lines.append("  The bead it becomes, to check and run (c4: the test's box, when it has one):\n    bd create "
                     f"{shlex.quote(title)} -t bug -p 2 -l erro:instavel,ci,origem:defeito,vol:1,inc:2,c4:transversal "
                     f"-d {shlex.quote(about)} --acceptance {shlex.quote(done)}")
    return lines


def checks_lines(repo: str, rollup: list[dict], merged: bool = False) -> list[str]:
    """The checks of a head; `merged`: auto-merge merged without waiting for the jobs still pending, none required."""
    bad, still = [c for c in rollup if failed(c)], [c for c in rollup if pending(c)]
    lines = [f"CI: {len(rollup) - len(bad) - len(still)} passed or skipped, {len(bad)} not passed, {len(still)} pending"]
    logged = [(check, failed_log(repo, check)) for check in bad]
    elsewhere = {test: name(check) for check, log in logged if not name(check).startswith("orders")
                 for test in failed_tests(log)}
    for check, log in logged:
        lines.append(f"✗ {name(check)}: {result(check).lower()}  {check.get('detailsUrl') or check.get('targetUrl') or ''}")
        lines.extend(f"    {line}" for line in log)
        if name(check).startswith("orders") and (seed := next((m for m in map(SEED.search, log) if m), None)):
            lines += orders_lines(check, log, seed.group(1), elsewhere)
    lines += [f"… {name(c)}: {result(c).lower()} since {c.get('startedAt') or '?'}"
              f"{' (not required: the merge did not wait for it)' if merged else ''}" for c in still]
    reruns = sorted({m.group(1) for c in bad if (m := JOB_URL.search(c.get("detailsUrl") or ""))})
    if reruns and not still and only_orders(bad):
        lines.append("  The run ended with only `orders` red. A failure this branch did not cause (it fails on main "
                     "too, or no change here touches it) gets its bead (docs/testing.md), then: "
                     + "; ".join(f"`gh run rerun {run} --failed -R {repo}`" for run in reruns)
                     + ", and the Verdict's command follows the rerun.")
    if still and not merged:
        lines.append("  A job stuck in progress ignores `gh run cancel`: `gh api -X POST repos/<repo>/actions/runs/<id>/"
                     "force-cancel`, then `gh run rerun <id> --failed`.")
    return lines


def only_orders(checks: list[dict]) -> bool:
    return all(name(c).startswith("orders") for c in checks)


def stop_on_red(pull: dict, ended: bool) -> None:
    """Stop at a conflict with the base or at the first check that failed (Sonar's says why); a failed
    `orders` alone stops only once the CI `ended`, when its failed jobs can be run again."""
    rollup = pull["statusCheckRollup"]
    if pull["mergeStateStatus"] == "DIRTY":
        raise Stop(f"The branch conflicts with {pull['baseRefName']}: merge origin/{pull['baseRefName']} into "
                   "it and push (no CI runs on a PR that conflicts).")
    bad = [c for c in rollup if failed(c)]
    if bad and (ended or not only_orders(bad)):
        sonar_failed = any(failed(c) and name(c) in SONAR_CHECKS for c in rollup)
        raise Stop("\n".join(checks_lines(repo_of(pull), rollup) + (sonar_lines(pull)[0] if sonar_failed else [])))


def ci_ended(runs: list[dict], rollup: list[dict]) -> bool:
    return bool(runs) and all(r["status"] == "completed" for r in runs) and not any(pending(c) for c in rollup)


def wait_ci(pr: str, start: float) -> dict:
    """Step 1: the PR once its head's CI ended green, or once it closed."""
    moving, heads = Moving(), {}
    while True:
        pull = retried(view, pr)
        if pull["state"] != "OPEN":
            return pull
        head_since = heads.setdefault(pull["headRefOid"], time.monotonic())  # a new head gets its run in its own time
        repo, rollup = repo_of(pull), pull["statusCheckRollup"]
        runs = json.loads(retried(gh, "run", "list", "-R", repo, "--commit", pull["headRefOid"], "--json", "status"))
        ended = ci_ended(runs, rollup)
        stop_on_red(pull, ended)
        if ended:
            return pull
        statuses = sorted(r["status"] for r in runs)
        moving.check((pull["headRefOid"], statuses, sorted(f"{name(c)} {result(c)}" for c in rollup)),
                     "\n".join([f"Runs of the head: {', '.join(statuses) or 'none'}", *checks_lines(repo, rollup)]))
        if not runs and time.monotonic() - head_since > NO_RUN_LIMIT:
            raise Stop(f"No CI run started for the head in {NO_RUN_LIMIT // 60} min.")
        if time.monotonic() - start > DEADLINE:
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
            pulls = retried(sonar, "project_pull_requests/list", project=key)["pullRequests"]
            analysed = next((p["commit"]["sha"] for p in pulls if p["key"] == pr), None)
            if analysed == sha:
                break
            time.sleep(POLL)
        gate = retried(sonar, "qualitygates/project_status", projectKey=key, pullRequest=pr)["projectStatus"]
        found = retried(sonar, "issues/search", componentKeys=key, pullRequest=pr, resolved="false", ps="100")
        spots = retried(sonar, "hotspots/search", projectKey=key, pullRequest=pr, status="TO_REVIEW", ps="100")
        issues, hotspots = found["issues"], spots["hotspots"]
    except (OSError, ValueError, KeyError) as error:
        return [f"Sonar: could not read ({error})"], True
    counts = [(found.get("paging", {}).get("total", len(issues)), len(issues)),
              (spots.get("paging", {}).get("total", len(hotspots)), len(hotspots))]
    cut = "" if all(total == listed for total, listed in counts) else " (only the first 100 of each are listed)"
    stale = "" if analysed == sha else f" (its last analysis is of {str(analysed)[:7]}, not the head)"
    lines = [f"Sonar: gate {gate['status']}{stale}, {counts[0][0]} open issue(s), {counts[1][0]} hotspot(s) to "
             f"review{cut}"]
    if gate["status"] == "NONE":
        lines.append("  gate NONE: the first analysis of a branch has no new-code baseline; run the sonar job again "
                     "(`gh run rerun <run> --failed`), the second one has it.")
    lines += [f"  gate {c['metricKey']}: {c.get('actualValue')} against {c['comparator']} {c['errorThreshold']}"
              for c in gate.get("conditions", []) if c["status"] != "OK"]
    lines += [f"  issue {i['rule']} {i['severity']} {where(i)} {i['message']}" for i in issues]
    lines += [f"  hotspot {h.get('ruleKey', '')} {where(h)} {h['message']}" for h in hotspots]
    return lines, bool(stale or issues or hotspots or gate["status"] != "OK")


def merge_window(pull: dict) -> dict:
    """The PR once merged, or as it is after MERGE_WAIT."""
    for _ in range(MERGE_WAIT // 10):
        if pull["state"] == "MERGED":
            return pull
        if pull["state"] == "CLOSED":
            raise Stop(CLOSED_UNMERGED)
        if pull["isDraft"] or not pull.get("autoMergeRequest"):
            raise Stop(f"CI is green and the PR waits{' (a draft)' if pull['isDraft'] else ''}: auto-merge is off. "
                       f"`gh pr merge {pull['number']} --auto --merge` (`--merge` when gh says it is in clean "
                       "status), then run the watcher again to follow the deploy.")
        time.sleep(10)
        pull = retried(view, pull["url"])
    return pull


def rearm(url: str) -> None:
    """Auto-merge off and on again; a PR GitHub calls clean takes the merge at once instead (as pr_open.py)."""
    gh("pr", "merge", url, "--disable-auto")
    try:
        gh("pr", "merge", url, "--auto", "--merge")
    except subprocess.CalledProcessError as error:
        if "clean status" not in error.stderr:
            raise
        gh("pr", "merge", url, "--merge")


def wait_merged(pull: dict) -> dict:
    """Step 3: the merge auto-merge makes seconds after the CI went green. A clean PR it left open gets its
    auto-merge turned off and on again once: GitHub may lose its trigger when the base moves during the CI (df-qoq2b)."""
    pull, again = merge_window(pull), ""
    if pull["state"] == "OPEN" and pull["mergeStateStatus"] == "CLEAN":
        try:
            rearm(pull["url"])
        except subprocess.CalledProcessError as error:
            raise Stop(f"CI is green, auto-merge is on and the PR is clean, yet it is still open after "
                       f"{MERGE_WAIT // 60} min; turning auto-merge off and on again failed: {error.stderr.strip()}\n"
                       f"Auto-merge may be off now: `gh pr merge {pull['number']} --auto --merge`.") from None
        pull, again = merge_window(retried(view, pull["url"])), ", and again after auto-merge was turned off and on"
    if pull["state"] != "MERGED":
        raise Stop(f"CI is green and auto-merge is on, yet the PR is still open after {MERGE_WAIT // 60} min{again} "
                   f"(merge state {pull['mergeStateStatus']}).")
    return pull


def wait_outcome(pr: str) -> str:
    """--avisar: the merge, or a Stop with why there is none. It only reads: the PR's own watcher may be turning
    auto-merge off and on meanwhile, so auto-merge seen off is no failure here (df-wm2ys)."""
    start, green = time.monotonic(), {}
    while (pull := wait_ci(pr, start))["state"] == "OPEN":
        if time.monotonic() - green.setdefault(pull["headRefOid"], time.monotonic()) > GREEN_WAIT:
            raise Stop(f"CI is green, yet the PR is still open after {GREEN_WAIT // 60} min (merge state "
                       f"{pull['mergeStateStatus']}, auto-merge {'on' if pull.get('autoMergeRequest') else 'off'}).")
        time.sleep(POLL)
    if pull["state"] == "CLOSED":
        raise Stop(CLOSED_UNMERGED)
    return f"Merged as {pull['mergeCommit']['oid'][:7]}"


def contains(repo: str, sha: str, commit: str) -> bool:
    """True when `sha` is `commit` or comes after it on its history."""
    status = gh("api", f"repos/{repo}/compare/{commit}...{sha}", "-q", ".status").strip()
    return status in ("identical", "ahead")


def deploy_state(tmp: Path) -> tuple[str, str, str]:
    path = tmp / "df-deploy.state"
    words = path.read_text(encoding="utf-8").split() if path.is_file() else []
    return (*words, "", "", "")[:3]


def main_red(runs: list[dict], commit: str) -> dict | None:
    """The CI run of main that stops the watch: the merge's own run when it ended red (the session hears of it
    now, even while a newer run that may bring a fix goes on: df-wrtw7), and the newest run since it when that
    one ended red (the queue may have cancelled the merge's own). A newer run that went green holds the merge."""
    mine = next((r for r in runs if r["headSha"] == commit), None)
    if mine is None:
        return None
    newest = max((r for r in runs if r["createdAt"] >= mine["createdAt"]), key=lambda r: r["createdAt"])
    if newest["status"] == "completed":
        return newest if newest["conclusion"] == "failure" else None
    return mine if mine["status"] == "completed" and mine["conclusion"] == "failure" else None


def deployed(tmp: Path, sha: str, code: str) -> str | None:
    """What a finished deploy that holds the merge says: went through, or a stop; None for a refusal tried again."""
    if code == "0":
        return f"Deploy: prod runs {sha[:7]}, which holds the merge"
    if code == BUSY:
        raise Stop(f"Deploy of {sha[:7]} refused: prod is busy (exit 3). Close the app as docs/commands.md, "
                   "'Prod is busy', says, then run the watcher again.")
    if code in TRIED_AGAIN:
        return None
    log = tmp / "df-deploy.log"
    tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-LOG_TAIL:] if log.is_file() else []
    raise Stop("\n".join([f"Deploy of {sha[:7]} FAILED (exit {code}); prod is on the release before and "
                          "it is not tried again. The end of $PROD_TMP/df-deploy.log:", *tail]))


def red_jobs(repo: str, run: dict) -> list[str]:
    """The failed jobs of a run of main, each with the lines of its log that matter (a gate of main's own
    Sonar shows as its `sonar` job)."""
    jobs = json.loads(retried(gh, "api", f"repos/{repo}/actions/runs/{run['databaseId']}/jobs?per_page=100"))["jobs"]
    lines = []
    for job in (j for j in jobs if j["conclusion"] == "failure"):
        lines.append(f"✗ {job['name']}: failure  {job['html_url']}")
        lines.extend(f"    {line}" for line in failed_log(repo, {"conclusion": "FAILURE", "detailsUrl": job["html_url"]}))
    return lines


def runs_of_main(pull: dict) -> list[dict]:
    return json.loads(retried(gh, "run", "list", "-R", repo_of(pull), "--branch", pull["baseRefName"], "--event", "push",
                              "--workflow", "ci", "--limit", "10", "--json", "databaseId,headSha,status,conclusion,url,createdAt"))


def newer(runs: list[dict], run: dict) -> list[dict]:
    return [r for r in runs if r["createdAt"] > run["createdAt"]]


def red_before(runs: list[dict], commit: str) -> dict | None:
    """The run of main already red at the first look, with a newer one going on: it ended before this watch
    got to the deploy, so an earlier watch reported it and this one follows the newer run (df-i0zdw)."""
    red = main_red(runs, commit)
    return red if red and newer(runs, red) else None


def stop_on_red_main(repo: str, commit: str, red: dict, later: list[dict]) -> None:
    after = (f"; a newer run of main ({later[0]['headSha'][:7]} {later[0]['status']})"
             " may still deploy it: run the watcher again on this PR to follow it" if later
             else "; nothing deploys until a fix is merged")
    raise Stop("\n".join([f"Main's CI is red at {red['headSha'][:7]}, which holds the merge {commit[:7]}: "
                          f"{red['url']}{after}.", *red_jobs(repo, red)]))


def wait_deploy(pull: dict, start: float) -> list[str]:
    """Step 4: the merge on prod, or why not."""
    config = Path(os.environ.get("DATAFORGE_PROD_CONFIG") or Path.home() / ".config/dataforge/prod.env")
    if not config.is_file():
        return ["Deploy: not followed (no prod.env: this is not the prod machine)"]
    tmp = Path(read_config(config)["PROD_TMP"])
    repo, commit = repo_of(pull), pull["mergeCommit"]["oid"]
    moving, known = Moving(), red_before(runs_of_main(pull), commit)
    lines = [f"Main's CI was already red at {known['headSha'][:7]} ({known['url']}): followed the newer run"] if known else []
    while True:
        what, sha, code = deploy_state(tmp)
        if what == "finished" and sha and retried(contains, repo, sha, commit) and (done := deployed(tmp, sha, code)):
            return [*lines, f"{done} {commit[:7]}"]
        runs = runs_of_main(pull)
        if (red := main_red(runs, commit)) and red != known:
            stop_on_red_main(repo, commit, red, newer(runs, red))
        seen = f"df-deploy.state: {what} {sha[:7]} {code}; main's last runs: " + (
            ", ".join(f"{r['headSha'][:7]} {r['status']} {r['conclusion']}".strip() for r in runs[:3]) or "none")
        moving.check(seen, f"{seen}. docs/commands.md, 'The automatic deploy'.")
        if time.monotonic() - start > DEADLINE:
            raise Stop(f"The merge {commit[:7]} is not on prod after {DEADLINE // 60} min ({seen}).")
        time.sleep(POLL)


def ask_routes(routes: list[str]) -> list[str]:
    """Step 5: each route prod must serve, through Lucas's session. A word of the PR body that is no route
    (an option, a URL, a shell word) stops the watch instead of reaching the script."""
    if not routes:
        return []
    if bad := [route for route in routes if not ROUTE.fullmatch(route)]:
        raise Stop(f"Not a route: {' '.join(bad)} (a route is [METODO[=STATUS]:]/api/rota[#campo=valor&...], "
                   "its path of letters, digits and /_.-?=&; only POST, PUT, PATCH and DELETE take the #).")
    safe = [ROUTE.fullmatch(route).group(0) for route in routes]
    try:
        done = subprocess.run([str(SCRIPTS / "prod/ninho-com-login.sh"), *safe], capture_output=True,
                              check=False, encoding="utf-8", timeout=ROUTES_TIMEOUT)
    except subprocess.TimeoutExpired as error:
        raise Stop(f"Prod did not answer the routes in {ROUTES_TIMEOUT} s.") from error
    answers = done.stdout.strip().splitlines()
    if done.returncode != 0:
        raise Stop("\n".join(["Prod did not serve every route:", *answers, done.stderr.strip()]))
    return [f"Servido pela prod: {'; '.join(answers)}"]


def clean(pull: dict, session_cwd: str = "") -> list[str]:
    """Step 6: the PR's worktree under .worktrees/ and its local branch, only when nothing but the merged
    commits and rebuildable caches would go: a local commit the PR does not have, a change, an untracked
    file or an ignored one outside REBUILT (a dataforge.db, ninho-dados/) keeps both."""
    root, branch, head = main_checkout(), pull["headRefName"], pull["headRefOid"]
    tip = git(root, "rev-parse", "--verify", "-q", f"refs/heads/{branch}").stdout.strip()
    if not tip:
        return []
    if tip != head:
        return [f"Cleanup: the local branch {branch} is at {tip[:7]}, not at the merged head {head[:7]} (a commit "
                "the PR does not have?): its worktree and branch are left as they are"]
    listed = git(root, "worktree", "list", "--porcelain").stdout.split("\n\n")
    trees = [b.splitlines()[0].removeprefix("worktree ") for b in listed if f"branch refs/heads/{branch}" in b.splitlines()]
    lines = []
    for tree in trees:
        if not tree.startswith(f"{root / '.worktrees'}/"):
            return [*lines, f"Cleanup: {branch} is checked out at {tree}, outside .worktrees/: left as it is"]
        entries = git(tree, "status", "--porcelain", "--ignored").stdout.splitlines()
        kept = [e[3:] for e in entries if not (e.startswith("!! ") and REBUILT.search(e[3:]))]
        if kept:
            return [*lines, f"Cleanup: {tree} is left as it is; it holds {', '.join(kept[:8])}"]
        gone = git(root, "worktree", "remove", tree)
        if gone.returncode != 0:
            return [*lines, f"Cleanup: {tree} not removed: {gone.stderr.strip()}"]
        lines.append(f"Cleanup: removed {tree}")
        if session_cwd == tree or session_cwd.startswith(f"{tree}/"):
            lines.append(f"Cleanup: YOUR SHELL WAS IN {tree}: Claude Code does not run your next command, whatever "
                         f"it is, even one that starts with `cd` (an error, or an empty answer). Spend it on `cd {root}` alone, "
                         "then go on; if you already sent another one, run it again.")
    if git(root, "update-ref", "-d", f"refs/heads/{branch}", head).returncode == 0:  # only while it is still the head
        lines.append(f"Cleanup: deleted the local branch {branch} (its commits are in the merge)")
    return lines


def follow(pr: str, routes: list[str], session_cwd: str = "") -> str:
    start, lines = time.monotonic(), []  # the CI's deadline; the deploy's starts at the merge
    try:
        pull = wait_ci(pr, start)
        if pull["state"] == "CLOSED":
            raise Stop(CLOSED_UNMERGED)
        lines += checks_lines(repo_of(pull), pull["statusCheckRollup"], merged=pull["state"] == "MERGED")
        found, open_ = sonar_lines(pull)
        lines += found
        pull = wait_merged(pull)
        lines.append(f"Merged as {pull['mergeCommit']['oid'][:7]}")
        if open_:
            lines.append("Sonar left the above open: fix it in a new PR, or open a bead for it.")
        lines += wait_deploy(pull, time.monotonic())
        routes = routes or (m.group(1).split() if (m := ROUTES_LINE.search(pull.get("body") or "")) else [])
        lines += ask_routes(routes) or ["No routes asked (--routes, or a `prod-routes:` line in the PR body): when "
                                        "the bead changes what a screen or the API reads, ask them with "
                                        "scripts/prod/ninho-com-login.sh."]
        lines += clean(pull, session_cwd)
    except Stop as stop:
        raise Stop("\n".join([*lines, str(stop)])) from None
    except Exception:  # noqa: BLE001 -- keep what was found before the watcher broke
        raise Stop("\n".join([*lines, f"pr_watch.py broke here:\n{traceback.format_exc()}"])) from None
    return "\n".join(lines)


def headline(pr: str) -> str:
    try:
        pull = view(pr)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return f"PR {pr}"
    return f"PR #{pull['number']} {pull['state'].lower()}, head {pull['headRefOid'][:7]}  {pull['url']}"


def claim(pr: str):
    """A lock on this PR held until this process ends (the kernel drops it even on a kill), or None when
    a live watcher holds it."""
    handle = (Path(tempfile.gettempdir()) / f"pr-watch-{re.sub(r'[^\w]+', '_', pr)}.lock").open("a")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None
    return handle


def post(inbox: str | None, text: str, mark: str) -> bool:
    """One message into a Claude Code session's messaging socket ($CLAUDE_CODE_MESSAGING_SOCKET), which
    starts a turn in an idle session. The line is what SendMessage writes (seen in Claude Code 2.1.347;
    the docs give the socket, not the line): True only says the socket took the bytes, `delivered` says
    whether the session took the message. False when nothing could take it."""
    if not inbox:
        return False
    body = (f'<cross-session-message from="pr_watch" from-name="pr_watch" from-mode="prompting">\n{text}\n'
            "</cross-session-message>")
    line = {"msgV": 1, "msg_id": mark, "type": "user", "message": {"role": "user", "content": body},
            "priority": "next", "from": "pr_watch"}
    try:
        with socket.socket(socket.AF_UNIX) as conn:
            conn.settimeout(GH_TIMEOUT)
            conn.connect(inbox)
            conn.sendall((json.dumps(line) + "\n").encode("utf-8"))
    except OSError:
        return False
    return True


def delivered(transcript: str | None, mark: str) -> bool:
    """The session took the message: its transcript holds the mark (a message lands there as a queued
    prompt, or as the user turn it starts) within DELIVERY_WAIT. A line the session dropped (a later Claude
    Code that reads another format) or one held for approval never shows there (df-b5dur)."""
    deadline = time.monotonic() + DELIVERY_WAIT
    while mark not in state.transcript_tail(transcript):
        if time.monotonic() >= deadline:
            return False
        time.sleep(1)
    return True


def hand_over(event: dict, key: str, report: str) -> None:
    """Send the report on when the conversation that started the hook went on in another session."""
    try:
        started = str(event.get("session_id") or "")
        if not started:
            return
        repo = state.Repo(main_checkout())
        now, transcript = state.current_session(repo, started, event.get("transcript_path"))
        if now == started:
            return
        mark = str(uuid.uuid4())
        text = (f"This report reaches you through your messaging socket: session {started[:8]} started the "
                f"watcher, and this conversation went on here (df-5ra8k; delivery {mark}).\n\n{report}")
        entry = state.load_entries(repo).get(now) or {}
        transcript = entry.get("transcript_path") or transcript
        posted = state.entry_alive(entry) and post(entry.get("messaging_socket"), text, mark)
        if posted and delivered(transcript, mark):
            return
        if posted:
            report = (f"pr_watch posted this report to this session's messaging socket, but did not see it arrive "
                      f"in {DELIVERY_WAIT} s (held for approval, or a line format this Claude Code no longer "
                      f"reads: df-b5dur); it may have reached you already.\n\n{report}")
        state.leave_report(repo, key, now, transcript, report)
    except Exception:  # noqa: BLE001 -- the report already went to stderr; say why it went no further
        print(f"pr_watch.py could not hand the report over:\n{traceback.format_exc()}", file=sys.stderr)


def interrupted(signum: int, _frame: object) -> None:
    raise Stop(f"Stopped by {signal.Signals(signum).name}: the watch ran out of time (hard limit "
               f"{HARD_LIMIT // 60} min) or was killed.")


def watched(pr: str, args: argparse.Namespace, session_cwd: str) -> str:
    """The report of one watch, --avisar's or the whole one, under the alarm."""
    os.chdir(main_checkout())  # the session may remove the worktree it ran from while this waits
    signal.signal(signal.SIGALRM, interrupted)
    signal.signal(signal.SIGTERM, interrupted)
    signal.alarm(HARD_LIMIT)
    try:
        if args.avisar:
            body, ending = wait_outcome(pr), "Verdict: merged; the deploy was not followed."
        else:
            body, ending = follow(pr, args.routes, session_cwd), "Verdict: merged and on prod; close the bead."
    except Stop as stop:
        body, ending = str(stop), (f"Verdict: stopped, act on what is above. `python3 scripts/dev/pr_watch.py "
                                   f"{pr}{' --avisar' if args.avisar else ''}` follows it again from where it is.")
    finally:
        signal.alarm(0)
    return "\n".join([headline(pr), body, ending, "", FOOTER])


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("pr", nargs="?")
    parser.add_argument("--hook", action="store_true")
    parser.add_argument("--routes", nargs="+", default=[])
    parser.add_argument("--avisar", action="store_true", help="only wait for the merge or what stops it")
    args = parser.parse_args(argv)
    if not args.hook and not args.pr:
        parser.error("give a PR number or url")
    event: dict = {}
    pr = ""
    try:
        event = json.load(sys.stdin) if args.hook else {}
        pr = hook_target(event) if args.hook else gh("pr", "view", args.pr, "--json", "url", "-q", ".url").strip()
        session_cwd = os.path.realpath(event.get("cwd") or os.getcwd())  # where the session's shell was
        if not pr or PR_URL.match(pr).group(1) != home_repo():
            return 0
        held = None if args.avisar else claim(pr)
        if held is None and not args.avisar:
            print(f"Another watcher of {pr} already runs and reports to the session that started it. To be told of "
                  f"the merge here too, in the background: `python3 scripts/dev/pr_watch.py {pr} --avisar`.", file=sys.stderr)
            return 0
        try:
            report = watched(pr, args, session_cwd)
        finally:
            if held:
                held.close()
    except Stop as stop:  # before the watch: the hook could not tell which PR
        report = f"{stop}\n\n{FOOTER}"
    except Exception:  # noqa: BLE001 -- any failure must reach the session so it fixes the watcher
        report = f"pr_watch.py failed:\n{traceback.format_exc()}\n{FOOTER}"
    print(report, file=sys.stderr)
    hand_over(event, pr or "pr_watch-failure", report)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
