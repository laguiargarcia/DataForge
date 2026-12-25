"""scripts/dev/pr_watch.py: the one PR watcher, from CI to prod, with gh, Sonar and prod faked (df-6wq4j)."""
import importlib.util
import io
import json
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import pytest

pytest.importorskip("fcntl", reason="the watcher runs in WSL only (fcntl, SIGALRM)")

_SPEC = importlib.util.spec_from_file_location(
    "pr_watch", Path(__file__).resolve().parent.parent / "scripts" / "dev" / "pr_watch.py")
pr_watch = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(pr_watch)

import lifecycle  # scripts/sessions is on sys.path: pr_watch put it there when it was loaded above
import state
from tests.sessions_repo import ME, OTHER_SESSION, make_repo, register, write

URL = "https://github.com/owner/repo/pull/7"
HEAD = "a" * 40
MERGE = "b" * 40
AUTO = {"mergeMethod": "MERGE"}
# The jobs API: no job/step prefix, only the timestamp.
LOG = "﻿2026-01-01T00:00:00.0Z FAILED tests/test_x.py::test_y\n2026-01-01T00:00:01.0Z ##[error]exit code 1\n"


def check(name, status="COMPLETED", conclusion="SUCCESS", job=1):
    return {"__typename": "CheckRun", "name": name, "status": status, "conclusion": conclusion,
            "detailsUrl": f"https://github.com/owner/repo/actions/runs/9/job/{job}", "startedAt": "t"}


def pr(state="OPEN", checks=(), **extra):
    return {"number": 7, "url": URL, "state": state, "isDraft": False, "headRefOid": HEAD, "headRefName": "feat/x",
            "baseRefName": "main", "mergeStateStatus": "CLEAN", "autoMergeRequest": AUTO,
            "mergeCommit": {"oid": MERGE} if state == "MERGED" else None, "body": "",
            "statusCheckRollup": list(checks), **extra}


def main_run(status="completed", conclusion="success", sha=MERGE, created="2"):
    return {"databaseId": int(created), "headSha": sha, "status": status, "conclusion": conclusion, "url": f"u{created}", "createdAt": created}


class Fake:
    """gh and Sonar: each `gh pr view` answers the next of `views` (the last one repeats).
    Options: runs (the head's run statuses, one tuple per poll), main_runs (main's runs, one list per
    poll), compare, sonar, rearmed (what `gh pr view` answers once `gh pr merge` ran)."""

    def __init__(self, views, **options):
        self.views, self.calls, self.heads = list(views), [], []
        self.runs = [list(r) for r in options.get("runs", [("completed",)])]
        self.main_runs = list(options.get("main_runs", [[]]))
        self.compare = options.get("compare", "ahead")
        self.sonar_answers = options.get("sonar") or sonar_clean()
        self.rearmed = options.get("rearmed")

    def gh(self, *args, cwd=None):
        self.calls.append(args)
        handlers = {("pr", "view"): self._view, ("run", "list"): self._runs, ("api",): self._api,
                    ("repo", "view"): lambda a: "owner/repo\n", ("pr", "list"): self._list, ("pr", "merge"): self._merge}
        return handlers[args[:2] if args[0] in ("pr", "run", "repo") else args[:1]](args)

    def _view(self, args):
        if "-q" in args:
            return URL + "\n"
        return json.dumps(self.views.pop(0) if len(self.views) > 1 else self.views[0])

    def _runs(self, args):
        if "push" in args:
            return json.dumps(self.main_runs.pop(0) if len(self.main_runs) > 1 else self.main_runs[0])
        statuses = self.runs.pop(0) if len(self.runs) > 1 else self.runs[0]
        return json.dumps([{"status": s} for s in statuses])

    def _api(self, args):
        if "/actions/jobs/" in args[1]:
            return LOG
        if args[1].endswith("/jobs?per_page=100"):
            return json.dumps({"jobs": [
                {"name": "sonar", "conclusion": "failure", "html_url": "https://github.com/owner/repo/actions/runs/2/job/77"},
                {"name": "quality", "conclusion": "success", "html_url": "https://github.com/owner/repo/actions/runs/2/job/78"}]})
        return self.compare + "\n"

    def _merge(self, args):
        if self.rearmed:
            self.views = [self.rearmed]
        return ""

    def _list(self, args):
        self.heads.append(args[args.index("--head") + 1])
        return json.dumps([{"url": URL, "headRefOid": HEAD}])

    def sonar(self, path, **params):
        return self.sonar_answers[path]


def sonar_clean(issues=(), analysed=HEAD):
    return {"project_pull_requests/list": {"pullRequests": [{"key": "7", "commit": {"sha": analysed}}]},
            "qualitygates/project_status": {"projectStatus": {"status": "OK", "conditions": []}},
            "issues/search": {"issues": list(issues)}, "hotspots/search": {"hotspots": []}}


ISSUE = {"rule": "python:S1", "severity": "MAJOR", "component": "k:scripts/a.py", "line": 3, "message": "m"}
GREEN = [check("classify"), check("sonar"), check("tests", conclusion="SKIPPED")]


@pytest.fixture
def prod(tmp_path, monkeypatch):
    """A prod config whose state file the test writes; it starts on a deploy of the merge that went through."""
    tmp = tmp_path / "prodtmp"
    tmp.mkdir()
    (tmp_path / "prod.env").write_text(f"PROD_TMP={tmp}\n", encoding="utf-8")
    monkeypatch.setenv("DATAFORGE_PROD_CONFIG", str(tmp_path / "prod.env"))
    (tmp / "df-deploy.state").write_text(f"finished {MERGE} 0\n", encoding="utf-8")
    return tmp


@pytest.fixture
def fake(monkeypatch, prod):
    def install(f):
        monkeypatch.setattr(pr_watch, "gh", f.gh)
        monkeypatch.setattr(pr_watch, "sonar", f.sonar)
        monkeypatch.setattr(pr_watch, "clean", lambda pull, session_cwd: ["Cleanup: done"])
        monkeypatch.setattr(pr_watch.time, "sleep", lambda s: None)
        return f
    return install


def clock(monkeypatch, step):
    ticks = iter(range(0, 10**7, step))
    monkeypatch.setattr(pr_watch.time, "monotonic", lambda: next(ticks))


def stopped() -> str:
    with pytest.raises(pr_watch.Stop) as stop:
        pr_watch.follow(URL, routes=[])
    return str(stop.value)


def test_a_green_pr_is_followed_through_its_auto_merge_to_prod(fake):
    fake(Fake([pr(checks=[check("classify", "IN_PROGRESS", None)]), pr(checks=GREEN), pr("MERGED", GREEN)]))
    out = pr_watch.follow(URL, routes=[])
    assert "CI: 3 passed or skipped" in out
    assert "Merged as bbbbbbb" in out
    assert "Deploy: prod runs bbbbbbb" in out
    assert out.endswith("Cleanup: done")


def test_a_job_still_running_when_auto_merge_merged_is_not_called_stuck(fake):
    """df-8eylu: a job no required check waits for (report) may still run after the merge; it is not stuck."""
    checks = [*GREEN, check("report", "IN_PROGRESS", None)]
    fake(Fake([pr("MERGED", checks)], runs=[("in_progress",)]))
    out = pr_watch.follow(URL, routes=[])
    assert "… report: in_progress since t (not required: the merge did not wait for it)" in out
    assert "force-cancel" not in out
    assert "Merged as bbbbbbb" in out


def test_the_first_failed_check_stops_with_its_log_read_while_the_run_goes_on(fake):
    f = fake(Fake([pr(checks=[check("arquitetura", conclusion="FAILURE", job=42), check("tests", "IN_PROGRESS", None)])]))
    text = stopped()
    assert "✗ arquitetura: failure" in text
    assert "    FAILED tests/test_x.py::test_y" in text
    assert "    ##[error]exit code 1" in text
    assert "… tests: in_progress" in text
    assert "force-cancel" in text
    assert ("api", "repos/owner/repo/actions/jobs/42/logs") in f.calls


def test_a_new_head_pushed_mid_wait_is_the_one_followed_and_gets_its_own_time_to_start(fake, monkeypatch):
    other = "c" * 40
    f = fake(Fake([pr(checks=[check("tests", "IN_PROGRESS", None)])] * 10 +  # 20 min on the first head
                  [pr(headRefOid=other), pr(checks=[check("tests", "QUEUED", None)], headRefOid=other),
                   pr(checks=GREEN, headRefOid=other), pr("MERGED", GREEN, headRefOid=other)],
                  runs=[("in_progress",)] * 10 + [(), ("queued",), ("completed",)], sonar=sonar_clean(analysed=other)))
    clock(monkeypatch, 60)
    assert "Merged as" in pr_watch.follow(URL, routes=[])
    assert ("run", "list", "-R", "owner/repo", "--commit", other, "--json", "status") in f.calls


@pytest.mark.parametrize("checks", [
    [check("classify"), check("sonar", conclusion="FAILURE")],
    # df-h0qc0: SonarCloud's own check fails while the CI's sonar job still runs
    [check("SonarCloud Code Analysis", conclusion="FAILURE"), check("sonar", "IN_PROGRESS", None)],
])
def test_a_failed_sonar_check_says_why_its_gate_failed(fake, checks):
    answers = sonar_clean([ISSUE])
    answers["qualitygates/project_status"] = {"projectStatus": {"status": "ERROR", "conditions": [
        {"status": "ERROR", "metricKey": "new_coverage", "actualValue": "61.0", "comparator": "LT", "errorThreshold": "80"}]}}
    fake(Fake([pr(checks=checks)], sonar=answers))
    text = stopped()
    assert f"✗ {next(c['name'] for c in checks if c['conclusion'] == 'FAILURE')}: failure" in text
    assert "gate new_coverage: 61.0 against LT 80" in text
    assert "issue python:S1 MAJOR scripts/a.py:3 m" in text


def test_a_gate_none_says_to_run_sonar_again(fake):
    answers = sonar_clean()
    answers["qualitygates/project_status"] = {"projectStatus": {"status": "NONE"}}
    fake(Fake([pr(checks=GREEN), pr("MERGED", GREEN)], sonar=answers))
    assert "gate NONE: the first analysis of a branch" in pr_watch.follow(URL, routes=[])


def test_sonar_with_more_than_a_page_says_its_total(fake):
    answers = sonar_clean([ISSUE])
    answers["issues/search"]["paging"] = {"total": 130}
    fake(Fake([pr(checks=GREEN), pr("MERGED", GREEN)], sonar=answers))
    assert "130 open issue(s), 0 hotspot(s) to review (only the first 100 of each are listed)" in pr_watch.follow(URL, routes=[])


def test_sonar_left_open_is_said_after_the_auto_merge(fake):
    fake(Fake([pr(checks=GREEN), pr("MERGED", GREEN)], sonar=sonar_clean([ISSUE])))
    out = pr_watch.follow(URL, routes=[])
    assert "issue python:S1 MAJOR scripts/a.py:3 m" in out
    assert "fix it in a new PR, or open a bead" in out


def test_sonar_not_yet_analysing_the_head_is_waited_for_then_said(fake):
    fake(Fake([pr(checks=GREEN), pr("MERGED", GREEN)], sonar=sonar_clean(analysed="c" * 40)))
    assert "not the head" in pr_watch.follow(URL, routes=[])


@pytest.mark.parametrize("path", list(sonar_clean()))
def test_a_sonar_read_that_times_out_once_is_tried_again(fake, monkeypatch, path):
    """df-ta9kl: one slow answer hid two open issues."""
    f = fake(Fake([pr(checks=GREEN), pr("MERGED", GREEN)], sonar=sonar_clean([ISSUE])))
    slow = [path]

    def sonar(asked, **params):
        if asked in slow:
            slow.remove(asked)
            raise TimeoutError("The read operation timed out")
        return f.sonar(asked, **params)

    monkeypatch.setattr(pr_watch, "sonar", sonar)
    out = pr_watch.follow(URL, routes=[])
    assert not slow
    assert "issue python:S1 MAJOR scripts/a.py:3 m" in out
    assert "could not read" not in out


def test_sonar_that_does_not_answer_is_said(fake, monkeypatch):
    fake(Fake([pr(checks=GREEN), pr("MERGED", GREEN)]))
    monkeypatch.setattr(pr_watch, "sonar", lambda path, **p: (_ for _ in ()).throw(TimeoutError("timed out")))
    assert "Sonar: could not read (timed out)" in pr_watch.follow(URL, routes=[])


@pytest.mark.parametrize("extra", [{"autoMergeRequest": None}, {"isDraft": True}])
def test_a_green_pr_that_auto_merge_will_not_merge_is_said(fake, extra):
    fake(Fake([pr(checks=GREEN, **extra)]))
    assert "auto-merge is off. `gh pr merge 7 --auto --merge`" in stopped()


def test_a_green_pr_that_stays_open_with_auto_merge_on_is_said(fake):
    f = fake(Fake([pr(checks=GREEN, mergeStateStatus="BLOCKED")]))
    assert "still open after 3 min (merge state BLOCKED)" in stopped()
    assert not [c for c in f.calls if c[:2] == ("pr", "merge")]


def test_a_clean_pr_auto_merge_left_open_gets_it_turned_off_and_on_once(fake):
    """df-qoq2b: GitHub may lose the auto-merge trigger; off and on again merges in seconds."""
    f = fake(Fake([pr(checks=GREEN)], rearmed=pr("MERGED", GREEN)))
    assert "Merged as bbbbbbb" in pr_watch.follow(URL, routes=[])
    assert [c for c in f.calls if c[:2] == ("pr", "merge")] == [
        ("pr", "merge", URL, "--disable-auto"), ("pr", "merge", URL, "--auto", "--merge")]


def test_a_clean_pr_still_open_after_auto_merge_was_turned_off_and_on_is_said(fake):
    f = fake(Fake([pr(checks=GREEN)]))
    assert "still open after 3 min, and again after auto-merge was turned off and on (merge state CLEAN)" in stopped()
    assert len([c for c in f.calls if c[:2] == ("pr", "merge")]) == 2


@pytest.mark.parametrize(("refusal", "expected"), [
    ("Pull request is in clean status", "Merged as bbbbbbb"),  # gh refuses auto-merge on a clean PR: merge it
    ("GraphQL: not allowed", "turning auto-merge off and on again failed: GraphQL: not allowed"),
])
def test_a_refused_auto_merge_on_a_clean_pr_merges_it_or_is_said(fake, refusal, expected):
    f = fake(Fake([pr(checks=GREEN)], rearmed=pr("MERGED", GREEN)))
    rearmed = f._merge

    def merge(args):
        if "--auto" in args:
            raise subprocess.CalledProcessError(1, "gh", stderr=refusal)
        return rearmed(args) if "--merge" in args else ""

    f._merge = merge
    try:
        text = pr_watch.follow(URL, routes=[])
    except pr_watch.Stop as stop:
        text = str(stop)
    assert expected in text


def test_a_conflict_with_the_base_stops_at_once(fake):
    fake(Fake([pr(mergeStateStatus="DIRTY")], runs=[()]))
    assert "conflicts with main" in stopped()


def test_a_closed_pr_stops(fake):
    fake(Fake([pr("CLOSED")]))
    assert "closed without a merge" in stopped()


@pytest.mark.parametrize(("code", "expected"), [("3", "prod is busy"), ("1", "FAILED (exit 1)")])
def test_a_busy_or_failed_deploy_of_the_merge_stops(fake, prod, code, expected):
    (prod / "df-deploy.state").write_text(f"finished {MERGE} {code}\n", encoding="utf-8")
    (prod / "df-deploy.log").write_text("step x broke\n", encoding="utf-8")
    fake(Fake([pr("MERGED", GREEN)]))
    text = stopped()
    assert expected in text
    assert code == "3" or "step x broke" in text


def test_a_red_main_after_the_merge_stops(fake, prod):
    (prod / "df-deploy.state").write_text("finished " + "0" * 40 + " 0\n", encoding="utf-8")
    fake(Fake([pr("MERGED", GREEN)], main_runs=[[main_run(conclusion="failure", created="2")]], compare="behind"))
    text = stopped()
    assert "Main's CI is red at bbbbbbb, which holds the merge bbbbbbb: u2" in text
    assert "✗ sonar: failure  https://github.com/owner/repo/actions/runs/2/job/77\n    FAILED tests/test_x.py::test_y" in text
    assert "quality" not in text


def test_a_red_run_of_the_merge_stops_at_once_while_a_newer_run_goes_on(fake, prod):
    (prod / "df-deploy.state").write_text("finished " + "0" * 40 + " 0\n", encoding="utf-8")
    newer = main_run("in_progress", "", NEXT, "3")
    runs = [[newer, main_run("in_progress", "")], [newer, main_run(conclusion="failure")]]
    fake(Fake([pr("MERGED", GREEN)], main_runs=runs, compare="behind"))
    text = stopped()
    assert "Main's CI is red at bbbbbbb, which holds the merge bbbbbbb: u2; a newer run of main (ddddddd in_progress)" in text
    assert "run the watcher again on this PR" in text
    assert "✗ sonar: failure" in text


def test_run_again_on_a_red_merge_it_follows_the_newer_run_to_the_deploy(fake, prod, monkeypatch):
    """df-i0zdw: the watcher run again gave the same report and ended, with the newer run still going on."""
    state = prod / "df-deploy.state"
    state.write_text("finished " + "0" * 40 + " 5\n", encoding="utf-8")
    red = main_run(conclusion="failure")
    going = [main_run("in_progress", "", NEXT, "3"), red]
    f = fake(Fake([pr("MERGED", GREEN)], main_runs=[going, going, [main_run(sha=NEXT, created="3"), red]]))

    def sleep(_seconds):
        if len(f.main_runs) == 1:  # the newer run ended green: its deploy goes through
            state.write_text(f"finished {NEXT} 0\n", encoding="utf-8")

    monkeypatch.setattr(pr_watch.time, "sleep", sleep)
    out = pr_watch.follow(URL, routes=[])
    assert "Main's CI was already red at bbbbbbb (u2): followed the newer run" in out
    assert "Deploy: prod runs ddddddd, which holds the merge bbbbbbb" in out
    assert "run the watcher again" not in out


def test_run_again_on_a_red_merge_it_stops_when_the_newer_run_ends_red_too(fake, prod):
    (prod / "df-deploy.state").write_text("finished " + "0" * 40 + " 0\n", encoding="utf-8")
    red = main_run(conclusion="failure")
    runs = [[main_run("in_progress", "", NEXT, "3"), red], [main_run(conclusion="failure", sha=NEXT, created="3"), red]]
    fake(Fake([pr("MERGED", GREEN)], main_runs=runs, compare="behind"))
    text = stopped()
    assert "Main's CI is red at ddddddd, which holds the merge bbbbbbb: u3; nothing deploys until a fix is merged" in text


NEXT = "d" * 40


@pytest.mark.parametrize(("runs", "red"), [
    ([main_run("in_progress", "", NEXT, "3"), main_run(conclusion="failure")], "u2"),  # said now, though a fix may come
    ([main_run("in_progress", "", NEXT, "3"), main_run(conclusion="cancelled")], None),  # the newer run holds the merge
    ([main_run(sha=NEXT, created="3"), main_run(conclusion="failure")], None),  # it came: the next deploy holds the merge
    ([main_run(conclusion="failure", sha=NEXT, created="3"), main_run(conclusion="cancelled")], "u3"),  # queue cancelled ours
    ([main_run(conclusion="failure", sha=NEXT, created="1"), main_run()], None),  # red before the merge
    ([main_run(sha=NEXT)], None),  # the merge's run not there yet
])
def test_main_is_red_for_the_merge_when_its_own_run_or_the_newest_since_failed(runs, red):
    found = pr_watch.main_red(runs, MERGE)
    assert (found and found["url"]) == red


def test_the_deploy_waits_past_a_refusal_that_is_tried_again(prod, monkeypatch):
    state = prod / "df-deploy.state"
    state.write_text(f"finished {MERGE} 5\n", encoding="utf-8")
    monkeypatch.setattr(pr_watch.time, "sleep", lambda s: state.write_text(f"finished {MERGE} 0\n", encoding="utf-8"))
    monkeypatch.setattr(pr_watch, "gh", Fake([pr("MERGED", GREEN)]).gh)
    assert pr_watch.wait_deploy(pr("MERGED", GREEN), pr_watch.time.monotonic()) == [
        "Deploy: prod runs bbbbbbb, which holds the merge bbbbbbb"]


def test_without_prod_config_the_deploy_is_not_followed(monkeypatch, tmp_path):
    monkeypatch.setenv("DATAFORGE_PROD_CONFIG", str(tmp_path / "none.env"))
    assert "not followed" in pr_watch.wait_deploy(pr("MERGED"), 0)[0]


def test_the_routes_come_from_the_pr_body_and_give_the_close_line(fake, monkeypatch):
    fake(Fake([pr("MERGED", GREEN, body="x\nprod-routes: /api/eu /api/x\n")]))
    asked = []
    monkeypatch.setattr(pr_watch, "ask_routes", lambda routes: asked.extend(routes) or ["Servido pela prod: ok"])
    assert "Servido pela prod: ok" in pr_watch.follow(URL, routes=[])
    assert asked == ["/api/eu", "/api/x"]


def test_every_routes_line_of_the_pr_body_is_asked_and_a_repeated_route_once(fake, monkeypatch):
    fake(Fake([pr("MERGED", GREEN, body="x\r\nprod-routes: /api/a /api/b\r\n\r\nprod-routes: /api/b POST=202:/api/c#d=e\r\n")]))
    asked = []
    monkeypatch.setattr(pr_watch, "ask_routes", lambda routes: asked.extend(routes) or ["Servido pela prod: ok"])
    pr_watch.follow(URL, routes=[])
    assert asked == ["/api/a", "/api/b", "POST=202:/api/c#d=e"]


def test_no_routes_is_said(fake):
    fake(Fake([pr("MERGED", GREEN)]))
    assert "No routes asked" in pr_watch.follow(URL, routes=[])


def test_a_route_prod_does_not_serve_or_a_prod_that_hangs_stops(monkeypatch):
    done = subprocess.CompletedProcess([], 1, stdout="/api/eu 200\n/api/x 500\n", stderr="")
    monkeypatch.setattr(pr_watch.subprocess, "run", lambda *a, **k: done)
    with pytest.raises(pr_watch.Stop, match="/api/x 500"):
        pr_watch.ask_routes(["/api/eu", "/api/x"])
    done.returncode = 0
    assert pr_watch.ask_routes(["/api/eu"]) == ["Servido pela prod: /api/eu 200; /api/x 500"]
    monkeypatch.setattr(pr_watch.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(subprocess.TimeoutExpired("x", 1)))
    with pytest.raises(pr_watch.Stop, match="did not answer"):
        pr_watch.ask_routes(["/api/eu"])


@pytest.mark.parametrize("route", [
    "PUT=422:/api/x", "DELETE:/api/x/1", "GET=404:/api/x?a=b", "POST=202:/api/x#origem=tela", "PATCH:/api/x#a=1&b=",
])
def test_a_write_route_of_the_pr_body_is_asked_with_its_status_and_fields(fake, monkeypatch, route):
    fake(Fake([pr("MERGED", GREEN, body=f"x\nprod-routes: /api/eu {route}\n")]))
    calls = []
    monkeypatch.setattr(pr_watch, "wait_deploy", lambda *a: [])
    monkeypatch.setattr(pr_watch, "clean", lambda *a: [])
    monkeypatch.setattr(pr_watch.subprocess, "run", lambda args, **k: calls.append(args) or subprocess.CompletedProcess(
        args, 0, stdout=f"/api/eu 200\n{route} 202\n", stderr=""))
    assert f"Servido pela prod: /api/eu 200; {route} 202" in pr_watch.follow(URL, routes=[])
    assert [call[1:] for call in calls] == [["/api/eu", route]]
    assert calls[0][0].endswith("scripts/prod/ninho-com-login.sh")


@pytest.mark.parametrize("word", [
    "--force", "https://x/api", "/api/x;rm", "api/x", "/api/$(id)", "HEAD:/api/x", "POST=20:/api/x", "POST=202:api/x",
    "/api/x#a=b", "GET:/api/x#a=b", "POST:/api/x#", "POST:/api/x#a", "POST:/api/x#a=b#c=d", "POST:/api/$(id)#a=b",
])
def test_a_word_of_the_pr_body_that_is_no_route_never_reaches_the_script(monkeypatch, word):
    monkeypatch.setattr(pr_watch.subprocess, "run", lambda *a, **k: pytest.fail("the script ran"))
    with pytest.raises(pr_watch.Stop, match="Not a route"):
        pr_watch.ask_routes(["/api/eu", word])


@pytest.mark.parametrize(("command", "found"), [
    # found: (what the command printed, the folder of a push, the branch it pushed)
    ("gh pr create --title t --body b", (URL, None, None)),
    ("python3 scripts/dev/pr_open.py --title t --body b", (f"pushed\n{URL}\n", None, None)),
    ("scripts/dev/pr_open.py --title t --body b", (URL, None, None)),
    ("uv run python3 -u scripts/dev/pr_open.py", (URL, None, None)),
    ("cd .worktrees/x && GETFINANCE_DATA=/d gh pr create -t 'a && b'", (f"warn\n{URL}\n", None, None)),
    ("git add . && GETFINANCE_DATA=/d git push -u origin feat/x", ("", "", "feat/x")),
    ("cd wt\nGETFINANCE_DATA=/d git push -u origin feat/y", ("", "wt", "feat/y")),
    ("  git push", ("", "", "current")),
    ("cd wt; git push origin", ("", "wt", "current")),
    ('git -C "a b" push origin HEAD:feat/z', ("", "a b", "feat/z")),
    ("git -c k=v push origin +refs/heads/feat/w", ("", "", "feat/w")),
    # df-b6q8i: the PR's URL went to a file, or the command ran inside a `bash -c`
    ("python3 scripts/dev/pr_open.py > pr.log 2>&1; echo exit=$?", ("exit=0", "", "current")),
    ("cd wt && timeout 600 scripts/dev/pr_open.py > pr.log", ("", "wt", "current")),
    ("cd wt && bash -c 'source .venv/bin/activate; python3 scripts/dev/pr_open.py | tail -5'", (URL, None, None)),
    ("cd wt && bash -lc 'source x; python3 scripts/dev/pr_open.py > pr.log'", ("", "wt", "current")),
    ("bash -c 'cd wt; git push'", ("", "wt", "current")),
])
def test_the_hook_finds_the_pr_of_a_create_or_of_the_branch_a_push_pushed(monkeypatch, tmp_path, command, found):
    printed, folder, branch = found
    f = Fake([pr()])
    monkeypatch.setattr(pr_watch, "gh", f.gh)
    asked = []
    monkeypatch.setattr(pr_watch, "git", lambda d, *a: asked.append(d) or subprocess.CompletedProcess([], 0, stdout="current\n"))
    for sub in ("wt", "a b"):
        (tmp_path / sub).mkdir()
    event = {"tool_input": {"command": command}, "tool_response": {"stdout": printed, "stderr": ""}, "cwd": str(tmp_path)}
    assert pr_watch.hook_target(event) == URL
    assert f.heads == ([branch] if branch else [])
    if branch == "current":
        assert asked == [str(tmp_path / folder) if folder else str(tmp_path)]


def test_the_hook_finds_the_pr_of_a_create_after_a_here_document_with_an_apostrophe():
    command = "python3 - <<'EOF'\nprint(\"it's\")\nEOF\ngit commit -qm x && python3 scripts/dev/pr_open.py 2>&1 | tail -1"
    event = {"tool_input": {"command": command}, "tool_response": {"stdout": URL + "\n"}}
    assert pr_watch.hook_target(event) == URL


def test_a_command_the_hook_cannot_read_that_may_open_a_pr_wakes_the_session(entry, monkeypatch, capsys):
    unreadable = {"tool_input": {"command": "python3 scripts/dev/pr_open.py --title 'unbalanced"},
                  "tool_response": {"stdout": URL}}
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(unreadable)))
    monkeypatch.setattr(pr_watch, "follow", lambda *a: pytest.fail("followed a PR it could not tell"))
    assert pr_watch.main(["--hook"]) == 2
    err = capsys.readouterr().err
    assert "could not read this Bash command" in err
    assert "pr_watch.py <number>" in err
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"tool_input": {"command": "echo 'unbalanced"}})))
    assert pr_watch.main(["--hook"]) == 0  # nothing in it could open a PR


@pytest.mark.parametrize("command", [
    "gh pr view 7", "echo gh pr create", "git status", 'git commit -m "x && git push"', "echo 'a; git push'",
    "git push --dry-run", "git push origin --delete feat/x", "cat scripts/dev/pr_open.py", "bash scripts/x.sh",
    "python3 scripts/dev/pr_open.py --help", "bash -c 'git status'",
])
def test_the_hook_ignores_what_creates_or_pushes_nothing(monkeypatch, command):
    f = Fake([pr()])
    monkeypatch.setattr(pr_watch, "gh", f.gh)
    monkeypatch.setattr(pr_watch, "git", lambda d, *a: subprocess.CompletedProcess([], 0, stdout="feat/x\n"))
    assert pr_watch.hook_target({"tool_input": {"command": command}, "tool_response": {"stdout": URL}}) is None
    assert f.heads == []


@pytest.mark.parametrize(("local", "found"), [(HEAD, URL), ("c" * 40, None)])
def test_a_command_that_failed_is_followed_only_when_its_push_reached_github(monkeypatch, local, found):
    """df-m3e9n: the PostToolUseFailure event has `error` and no `tool_response`."""
    monkeypatch.setattr(pr_watch, "gh", Fake([pr()]).gh)
    monkeypatch.setattr(pr_watch, "git", lambda d, *a: subprocess.CompletedProcess(
        [], 0, stdout="feat/x\n" if a[0] == "branch" else f"{local}\n"))
    event = {"hook_event_name": "PostToolUseFailure", "tool_input": {"command": "python3 scripts/dev/pr_open.py"},
             "error": f"Exit code 1\nAuto-merge not turned on for {URL}:"}
    assert pr_watch.hook_target(event) == found


@pytest.mark.parametrize("command", ['cd "$W" && python3 scripts/dev/pr_open.py > pr.log', 'cd "$W" && git push'])
def test_a_push_from_a_folder_the_hook_cannot_tell_wakes_the_session(tmp_path, command):
    event = {"tool_input": {"command": command}, "tool_response": {"stdout": ""}, "cwd": str(tmp_path)}
    with pytest.raises(pr_watch.Stop, match=r"could not tell which branch.*pr_watch\.py <number>"):
        pr_watch.hook_target(event)


@pytest.mark.parametrize("prefix", ["", "job\tstep\t"])
def test_the_log_excerpt_keeps_error_marks_and_the_tail_without_prefixes(prefix):
    log = "\n".join([f"{prefix}2026-01-01T00:00:00.0Z line {i}" for i in range(100)] +
                    [f"{prefix}2026-01-01T00:00:00.0Z \x1b[31mE   assert 1 == 2\x1b[0m"])
    lines = pr_watch.excerpt(log.replace("line 5\n", "Traceback here\n", 1))
    assert lines[-1] == "E   assert 1 == 2"
    assert "line 71" in lines
    assert "line 70" not in lines
    assert lines[0] == "Traceback here"
    assert len(lines) == pr_watch.LOG_TAIL + 2  # the mark and the "…" before the tail


def test_the_log_excerpt_ends_at_the_last_error_not_at_the_jobs_cleanup():
    log = "\n".join(["2026-01-01T00:00:00.0Z FAILED t", "2026-01-01T00:00:00.0Z ##[error]Process completed with exit code 1.",
                      *[f"2026-01-01T00:00:00.0Z Post job cleanup {i}" for i in range(40)]])
    assert pr_watch.excerpt(log) == ["FAILED t", "##[error]Process completed with exit code 1."]


def test_a_failed_orders_job_gives_its_seed_and_how_to_reproduce(fake, monkeypatch):
    log = "\n".join(["2026-01-01T00:00:00.0Z Using --randomly-seed=4242", *[f"2026-01-01T00:00:00.0Z x {i}" for i in range(50)],
                     "2026-01-01T00:00:00.0Z FAILED tests/test_a.py::test_b", "2026-01-01T00:00:00.0Z ##[error]exit 1"])
    f = fake(Fake([pr(checks=[check("orders (1/2)", conclusion="FAILURE")])]))
    monkeypatch.setattr(f, "_api", lambda args: log)
    text = stopped()
    assert "    Using --randomly-seed=4242\n    …" in text
    assert ("`pytest tests/test_a.py -p randomly --randomly-seed=4242 --hypothesis-profile=explore "
            "--hypothesis-seed=4242`") in text


def test_a_failed_orders_job_gives_the_bead_its_failure_becomes(fake, monkeypatch):
    """df-n8tr8: the `bd create` of the instability bead, ready to check and run."""
    log = "\n".join(["2026-01-01T00:00:00.0Z Using --randomly-seed=4242",
                     "2026-01-01T00:00:00.0Z FAILED tests/test_a.py::test_b[x y] - AssertionError: it's 2",
                     "2026-01-01T00:00:00.0Z FAILED tests/test_c.py::test_d - E", "2026-01-01T00:00:00.0Z ##[error]exit 1"])
    f = fake(Fake([pr(checks=[check("orders (1/2)", conclusion="FAILURE", job=8)])]))
    monkeypatch.setattr(f, "_api", lambda args: log)
    command = next(line for line in stopped().splitlines() if line.startswith("    bd create "))
    words = shlex.split(command)
    assert words[2] == "Instável: tests/test_a.py::test_b[x y] (+1) falha no orders (1/2) com a seed 4242"
    assert words[words.index("-l") + 1] == "erro:instavel,ci,origem:defeito,vol:1,inc:2,c4:transversal"
    about = words[words.index("-d") + 1]
    assert "actions/runs/9/job/8" in about
    assert "tests/test_a.py::test_b[x y], tests/test_c.py::test_d" in about
    assert "pytest tests/test_a.py tests/test_c.py -p randomly --randomly-seed=4242" in about
    assert "--acceptance" in words


def test_a_test_that_failed_in_tests_too_is_the_branchs_failure_not_an_instability(fake, monkeypatch):
    """df-015fn: only the tests that failed in `orders` alone become the instability bead."""
    logs = {"6": ["FAILED tests/test_a.py::test_b - E"],
            "8": ["Using --randomly-seed=4242", "FAILED tests/test_a.py::test_b - E", "FAILED tests/test_c.py::test_d - E"]}
    f = fake(Fake([pr(checks=[check("orders (1/2)", conclusion="FAILURE", job=8),
                              check("tests-shard (1/2)", conclusion="FAILURE", job=6)])]))
    monkeypatch.setattr(f, "_api", lambda args: "\n".join(f"2026-01-01T00:00:00.0Z {line}"
                                                         for line in logs[args[1].split("/")[-2]]))
    text = stopped()
    assert "tests/test_a.py::test_b failed in tests-shard (1/2) too, in its own order" in text
    command = next(line for line in text.splitlines() if line.startswith("    bd create "))
    assert shlex.split(command)[2] == "Instável: tests/test_c.py::test_d falha no orders (1/2) com a seed 4242"
    logs["8"].pop()
    assert "bd create" not in stopped()


def test_a_failed_orders_log_without_a_failed_test_gives_no_bead(fake, monkeypatch):
    f = fake(Fake([pr(checks=[check("orders (1/2)", conclusion="FAILURE")])]))
    monkeypatch.setattr(f, "_api", lambda args: "2026-01-01T00:00:00.0Z Using --randomly-seed=7\n2026-01-01T00:00:00.0Z ##[error]x")
    text = stopped()
    assert "pytest <the test's file> -p randomly --randomly-seed=7" in text
    assert "bd create" not in text


def test_a_failed_orders_alone_waits_for_the_run_to_end_and_gives_the_rerun(fake):
    """df-otskv: `gh run rerun --failed` refuses while the run goes on, so the report waits for its end."""
    orders = check("orders-getfinance", conclusion="FAILURE", job=5)
    f = fake(Fake([pr(checks=[orders, check("tests", "IN_PROGRESS", None)]), pr(checks=[orders, check("tests")])],
                  runs=[("in_progress",), ("completed",)]))
    text = stopped()
    assert sum(call[:2] == ("run", "list") for call in f.calls) == 2
    assert "CI: 1 passed or skipped, 1 not passed, 0 pending" in text
    assert "`gh run rerun 9 --failed -R owner/repo`" in text
    assert "force-cancel" not in text


def test_a_failed_orders_with_another_failure_stops_at_once_without_a_rerun(fake):
    f = fake(Fake([pr(checks=[check("orders (1/2)", conclusion="FAILURE"), check("arquitetura", conclusion="FAILURE"),
                              check("tests", "IN_PROGRESS", None)])], runs=[("in_progress",)]))
    text = stopped()
    assert sum(call[:2] == ("pr", "view") for call in f.calls) == 1
    assert "✗ arquitetura: failure" in text
    assert "gh run rerun 9" not in text


def test_a_log_gh_cannot_give_is_said_in_its_place(monkeypatch):
    monkeypatch.setattr(pr_watch.time, "sleep", lambda s: None)
    monkeypatch.setattr(pr_watch, "gh", lambda *a: (_ for _ in ()).throw(subprocess.CalledProcessError(1, "gh", stderr="gone")))
    assert pr_watch.failed_log("o/r", check("t", job=3)) == ["(log not read: gone)"]
    monkeypatch.setattr(pr_watch, "gh", lambda *a: (_ for _ in ()).throw(subprocess.TimeoutExpired("gh", 1)))
    assert pr_watch.failed_log("o/r", check("t", job=3)) == ["(log not read: gh did not answer)"]
    assert pr_watch.failed_log("o/r", check("t", conclusion="CANCELLED")) == []


def test_a_gh_that_fails_or_hangs_for_a_moment_is_asked_again_and_one_that_keeps_at_it_is_reported(monkeypatch):
    monkeypatch.setattr(pr_watch.time, "sleep", lambda s: None)
    answers = [subprocess.CalledProcessError(1, "gh"), subprocess.TimeoutExpired("gh", 1), "ok"]

    def flaky(*args):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    assert pr_watch.retried(flaky, "x") == "ok"
    answers[:] = [subprocess.TimeoutExpired("gh", 1)] * pr_watch.GH_RETRIES
    with pytest.raises(subprocess.TimeoutExpired):
        pr_watch.retried(flaky, "x")


@pytest.mark.parametrize(("runs", "expected"), [
    ([()], "No CI run started"),
    ([("in_progress",), ("queued",)] * 500, "still running"),  # it keeps moving, so only the deadline ends it
])
def test_a_ci_that_never_starts_or_never_ends_stops_at_its_limit(fake, monkeypatch, runs, expected):
    fake(Fake([pr(checks=[check("tests", "IN_PROGRESS", None)])], runs=runs))
    clock(monkeypatch, 600)
    assert expected in stopped()


@pytest.mark.parametrize("rollup", [
    [{"__typename": "StatusContext", "context": "required-check", "state": "EXPECTED"}],  # never reports
    [check("tests", "WAITING", None)],  # a run awaiting an approval nobody gives
])
def test_a_ci_stuck_in_an_unexpected_state_is_said_once_nothing_changes(fake, monkeypatch, rollup):
    fake(Fake([pr(checks=rollup)], runs=[("action_required",)]))
    clock(monkeypatch, 120)
    text = stopped()
    assert "Nothing changed for 50 min" in text
    assert "action_required" in text


def test_a_job_quiet_for_less_than_the_stall_limit_is_waited_for(fake, monkeypatch):
    quiet = [pr(checks=[check("mutation 1", "IN_PROGRESS", None)])] * 40  # 40 polls of 60 s: 40 min, no change
    fake(Fake([*quiet, pr(checks=GREEN), pr("MERGED", GREEN)], runs=[("in_progress",)] * 40 + [("completed",)]))
    clock(monkeypatch, 20)  # two or three clock reads per poll: about a minute each
    assert "Merged as" in pr_watch.follow(URL, routes=[])


def test_a_deploy_left_running_is_said_once_nothing_changes(fake, prod, monkeypatch):
    (prod / "df-deploy.state").write_text(f"running {MERGE} 2026-01-01\n", encoding="utf-8")
    fake(Fake([pr("MERGED", GREEN)], main_runs=[[main_run()]]))
    clock(monkeypatch, 120)
    text = stopped()
    assert "Nothing changed for 50 min" in text
    assert "running bbbbbbb" in text


def test_a_watcher_that_breaks_after_the_merge_keeps_what_it_had(fake, monkeypatch):
    fake(Fake([pr(checks=GREEN), pr("MERGED", GREEN)]))
    monkeypatch.setattr(pr_watch, "wait_deploy", lambda pull, start: 1 / 0)
    text = stopped()
    assert "Merged as bbbbbbb" in text
    assert "pr_watch.py broke here" in text
    assert "ZeroDivisionError" in text


def test_a_signal_stops_the_watch_with_what_it_had(fake, monkeypatch):
    fake(Fake([pr(checks=GREEN)]))
    monkeypatch.setattr(pr_watch, "sonar_lines", lambda pull: pr_watch.interrupted(signal.SIGALRM, None))
    text = stopped()
    assert text.startswith("CI: 3 passed or skipped")
    assert "Stopped by SIGALRM" in text


@pytest.fixture
def entry(monkeypatch, tmp_path):
    """main() with gh faked, a lock folder of its own and no signals or chdir."""
    monkeypatch.setattr(pr_watch.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(pr_watch.os, "chdir", lambda p: None)
    monkeypatch.setattr(pr_watch.signal, "signal", lambda *a: None)
    monkeypatch.setattr(pr_watch.signal, "alarm", lambda s: None)
    monkeypatch.setattr(pr_watch, "gh", Fake([pr()]).gh)
    monkeypatch.setattr(pr_watch, "main_checkout", lambda: tmp_path)
    return tmp_path


def test_main_wakes_the_session_with_a_report_or_with_its_own_failure(entry, monkeypatch, capsys):
    monkeypatch.setattr(pr_watch, "follow", lambda *a: (_ for _ in ()).throw(pr_watch.Stop("ci red")))
    assert pr_watch.main(["7"]) == 2
    err = capsys.readouterr().err
    assert "ci red" in err
    assert "Verdict: stopped" in err
    assert f"pr_watch.py {URL}` follows it again" in err
    assert "bead labeled pr-watch" in err
    monkeypatch.setattr(pr_watch, "follow", lambda *a: "all fine")
    assert pr_watch.main(["7"]) == 2
    assert "Verdict: merged and on prod" in capsys.readouterr().err
    monkeypatch.setattr(pr_watch, "follow", lambda *a: 1 / 0)
    assert pr_watch.main(["7"]) == 2
    assert "ZeroDivisionError" in capsys.readouterr().err


def test_main_leaves_a_pr_of_another_repository_alone(entry, monkeypatch):
    monkeypatch.setattr(pr_watch, "home_repo", lambda: "owner/other")
    monkeypatch.setattr(pr_watch, "follow", lambda *a: pytest.fail("followed a PR of another repository"))
    assert pr_watch.main(["7"]) == 0


def test_the_hook_without_a_pr_says_nothing(entry, monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"tool_input": {"command": "ls"}})))
    assert pr_watch.main(["--hook"]) == 0


def test_a_second_watcher_of_the_same_pr_steps_aside_until_the_first_ends(entry, monkeypatch, capsys):
    held = pr_watch.claim(URL)
    assert held is not None
    assert pr_watch.claim(URL) is None
    monkeypatch.setattr(pr_watch, "follow", lambda *a: pytest.fail("a second watcher ran"))
    assert pr_watch.main(["7"]) == 0
    assert f"pr_watch.py {URL} --avisar" in capsys.readouterr().err
    held.close()  # the first one ended, or was killed: the kernel drops its lock
    again = pr_watch.claim(URL)
    assert again is not None
    again.close()


@pytest.mark.usefixtures("entry")
@pytest.mark.parametrize(("views", "expected"), [
    # auto-merge off for a moment: the PR's own watcher is turning it off and on
    ([pr(checks=GREEN, autoMergeRequest=None), pr("MERGED", GREEN)], "Merged as bbbbbbb\nVerdict: merged;"),
    ([pr(checks=[check("tests", conclusion="FAILURE")])], "✗ tests: failure"),
    ([pr("CLOSED")], "closed without a merge"),
    ([pr(checks=GREEN)], "still open after 14 min (merge state CLEAN, auto-merge on)"),
])
def test_avisar_reports_the_outcome_while_another_watcher_holds_the_pr(fake, monkeypatch, capsys, views, expected):
    """df-wm2ys: a session that waits for another session's PR wakes once, and touches nothing."""
    f = fake(Fake(views))
    clock(monkeypatch, 60)
    held = pr_watch.claim(URL)
    assert pr_watch.main(["7", "--avisar"]) == 2
    held.close()
    err = capsys.readouterr().err
    assert expected in err
    assert ("--avisar` follows it again" in err) == ("Merged as" not in err)
    assert not [c for c in f.calls if c[:2] == ("pr", "merge")]


THIRD_SESSION = "cccccccc-3333-4000-8000-000000000003"


def moved(folder, old, new):
    """Session `old`'s transcript after Claude Code moved it to the background as session `new`."""
    path = folder / f"{old}.jsonl"
    write(path, json.dumps({"type": "continued-in", "sessionId": old, "continuedInSessionId": new}) + "\n")
    return path


@pytest.fixture
def inbox():
    """A session's messaging socket, under a short path (a socket path holds about 107 bytes, less than a
    pytest tmp_path may take). `inbox(transcript)` starts the session behind it: it takes one line and,
    as Claude Code does with a message it accepts, queues it in its transcript; with None it drops it.
    Returns (socket path, the lines it got)."""
    folder = tempfile.mkdtemp(prefix="inbox-")
    path = str(Path(folder) / "s.sock")
    server = socket.socket(socket.AF_UNIX)
    server.bind(path)
    server.listen(1)
    server.settimeout(10)
    got, threads = [], []

    def session(transcript):
        conn, _ = server.accept()
        with conn:
            got.append(json.loads(b"".join(iter(lambda: conn.recv(65536), b""))))
        if transcript is not None:
            content = got[-1]["message"]["content"]
            record = {"type": "queue-operation", "operation": "enqueue", "content": content}
            with open(transcript, "a", encoding="utf-8") as f:
                f.write(json.dumps(record) + "\n")

    def start(transcript):
        thread = threading.Thread(target=session, args=(transcript,), daemon=True)
        thread.start()
        threads.append(thread)
        return path, got

    yield start
    for thread in threads:
        thread.join(15)
    server.close()
    shutil.rmtree(folder)


@pytest.fixture
def transcripts(monkeypatch, tmp_path):
    """Claude Code's config dir: the watcher reads transcripts only under its projects/."""
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    return tmp_path / "projects" / "-repo"


def run_hook_for(monkeypatch, session, transcript):
    monkeypatch.setattr(pr_watch, "hook_target", lambda event: URL)
    monkeypatch.setattr(pr_watch, "follow", lambda *a: "all fine")
    event = {"session_id": session, "transcript_path": str(transcript), "cwd": "/"}
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(event)))
    return pr_watch.main(["--hook"])


def test_a_report_that_ends_after_the_conversation_moved_wakes_the_session_it_is_in(entry, monkeypatch, inbox, capsys, transcripts):
    repo = make_repo(entry)
    monkeypatch.setattr(pr_watch, "main_checkout", lambda: repo)
    third = transcripts / f"{THIRD_SESSION}.jsonl"
    write(third, json.dumps({"type": "user", "sessionId": THIRD_SESSION}) + "\n")
    path, got = inbox(third)
    first = moved(transcripts, OTHER_SESSION, ME)
    register(repo, ME, transcript_path=moved(transcripts.with_name("-other"), ME, THIRD_SESSION))  # moved twice
    register(repo, THIRD_SESSION, messaging_socket=path, transcript_path=third)
    assert run_hook_for(monkeypatch, OTHER_SESSION, first) == 2
    assert "Verdict: merged and on prod" in capsys.readouterr().err  # exit 2 still wakes whoever started it
    [line] = got
    assert (line["msgV"], line["type"], line["priority"], line["message"]["role"]) == (1, "user", "next", "user")
    content = line["message"]["content"]
    assert content.startswith('<cross-session-message from="pr_watch" from-name="pr_watch" from-mode="prompting">')
    assert "Verdict: merged and on prod" in content
    assert f"session {OTHER_SESSION[:8]} started the watcher" in content
    assert not (state.Repo(repo).registry / state.REPORTS_DIR).exists()


def test_a_message_the_session_never_took_is_kept_for_its_next_start(entry, monkeypatch, inbox, transcripts):
    repo = make_repo(entry)
    monkeypatch.setattr(pr_watch, "main_checkout", lambda: repo)
    monkeypatch.setattr(pr_watch, "DELIVERY_WAIT", 0)
    mine = transcripts / f"{ME}.jsonl"
    write(mine, json.dumps({"type": "user", "sessionId": ME}) + "\n")
    path, _ = inbox(None)  # the socket takes the line, the session drops it
    register(repo, ME, messaging_socket=path, transcript_path=mine)
    assert run_hook_for(monkeypatch, OTHER_SESSION, moved(transcripts, OTHER_SESSION, ME)) == 2
    event = {"session_id": ME, "cwd": str(repo), "source": "resume", "transcript_path": str(mine)}
    text = lifecycle.on_start(state.Repo(repo), event, {}, background=False, bd_exe=None)
    assert "did not see it arrive" in text
    assert "Verdict: merged and on prod" in text


def test_a_report_the_moved_conversation_cannot_take_now_waits_for_its_next_start(entry, monkeypatch, tmp_path, transcripts):
    repo = make_repo(entry)
    monkeypatch.setattr(pr_watch, "main_checkout", lambda: repo)
    register(repo, ME, messaging_socket=str(tmp_path / "gone.sock"), transcript_path=transcripts / f"{ME}.jsonl")
    assert run_hook_for(monkeypatch, OTHER_SESSION, moved(transcripts, OTHER_SESSION, ME)) == 2
    event = {"session_id": ME, "cwd": str(repo), "source": "resume", "transcript_path": str(transcripts / f"{ME}.jsonl")}
    text = lifecycle.on_start(state.Repo(repo), event, {}, background=False, bd_exe=None)
    assert "Verdict: merged and on prod" in text
    assert lifecycle.on_start(state.Repo(repo), event, {}, background=False, bd_exe=None) == ""


def test_a_report_of_a_conversation_that_never_moved_goes_nowhere_else(entry, monkeypatch, transcripts):
    repo = make_repo(entry)
    monkeypatch.setattr(pr_watch, "main_checkout", lambda: repo)
    monkeypatch.setattr(pr_watch, "post", lambda *a: pytest.fail("posted although the conversation never moved"))
    transcript = transcripts / f"{OTHER_SESSION}.jsonl"
    write(transcript, json.dumps({"type": "user", "sessionId": OTHER_SESSION}) + "\n")
    assert run_hook_for(monkeypatch, OTHER_SESSION, transcript) == 2
    assert not (state.Repo(repo).registry / state.REPORTS_DIR).exists()


@pytest.mark.parametrize(("tip", "status", "removed"), [
    (HEAD, "!! .venv/\n!! ninho/telas/node_modules/\n!! scripts/dev/__pycache__/\n!! dataforge.egg-info/\n!! .coverage\n", True),
    (HEAD, "!! ninho/telas/test-results/\n!! ninho/telas/playwright-report/\n!! ninho/telas/.vitest/\n", True),  # test runs' output (df-d14c1)
    (HEAD, "!! .import_linter_cache/\n", True),  # df-g0gti
    (HEAD, "!! .testloop/\n", True),  # df-53qbu
    (HEAD, "!! .testloop/\n?? notes.txt\n", False),
    ("c" * 40, "", False),  # a local commit the PR does not have
    (HEAD, " M a.py\n", False),
    (HEAD, "?? notes.txt\n", False),
    (HEAD, "!! .venv/\n!! dataforge.db\n!! ninho-dados/\n", False),  # ignored, but not a cache
])
def test_cleanup_removes_the_worktree_and_branch_only_when_nothing_else_would_go(monkeypatch, tmp_path, tip, status, removed):
    root = tmp_path / "repo"
    monkeypatch.setattr(pr_watch, "main_checkout", lambda: root)
    tree = root / ".worktrees" / "x"
    listing = f"worktree {root}\nbranch refs/heads/main\n\nworktree {tree}\nbranch refs/heads/feat/x\n"
    calls = []

    def git(folder, *args):
        calls.append(args)
        out = {"rev-parse": tip, "worktree": listing, "status": status}.get(args[0], "")
        return subprocess.CompletedProcess([], 0, stdout=out, stderr="")

    monkeypatch.setattr(pr_watch, "git", git)
    lines = pr_watch.clean(pr("MERGED"), session_cwd=str(tree / "sub"))
    assert (("worktree", "remove", str(tree)) in calls) is removed
    assert any("YOUR SHELL WAS IN" in line and f"Spend it on `cd {root}` alone" in line for line in lines) is removed  # df-9xcp2
    assert (("update-ref", "-d", "refs/heads/feat/x", HEAD) in calls) is removed
    assert lines[0].startswith("Cleanup: removed") is removed
    assert removed or "left as" in lines[0]


def test_cleanup_leaves_a_branch_checked_out_outside_the_worktrees_folder(monkeypatch, tmp_path):
    monkeypatch.setattr(pr_watch, "main_checkout", lambda: tmp_path)
    listing = f"worktree {tmp_path}-other\nbranch refs/heads/feat/x\n"
    out = {"rev-parse": HEAD, "worktree": listing}
    monkeypatch.setattr(pr_watch, "git", lambda f, *a: subprocess.CompletedProcess([], 0, stdout=out.get(a[0], ""), stderr=""))
    assert "outside .worktrees/" in pr_watch.clean(pr("MERGED"))[0]
