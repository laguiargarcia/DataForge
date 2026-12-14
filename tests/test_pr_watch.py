"""scripts/dev/pr_watch.py: the one PR watcher, from CI to prod, with gh, Sonar and prod faked (df-6wq4j)."""
import importlib.util
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "pr_watch", Path(__file__).resolve().parent.parent / "scripts" / "dev" / "pr_watch.py")
pr_watch = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(pr_watch)

URL = "https://github.com/owner/repo/pull/7"
HEAD = "a" * 40
MERGE = "b" * 40


def check(name, status="COMPLETED", conclusion="SUCCESS", job=1):
    return {"__typename": "CheckRun", "name": name, "status": status, "conclusion": conclusion,
            "detailsUrl": f"https://github.com/owner/repo/actions/runs/9/job/{job}", "startedAt": "t"}


def pr(state="OPEN", checks=(), **extra):
    return {"number": 7, "url": URL, "state": state, "isDraft": False, "headRefOid": HEAD, "headRefName": "feat/x",
            "baseRefName": "main", "mergeStateStatus": "CLEAN", "mergeCommit": {"oid": MERGE} if state == "MERGED" else None,
            "body": "", "statusCheckRollup": list(checks), **extra}


LOG = "job\tstep\t2026-01-01T00:00:00.0Z FAILED tests/test_x.py::test_y\njob\tstep\t2026-01-01T00:00:01.0Z ##[error]exit code 1\n"


class Fake:
    """gh, Sonar and the clock: each `gh pr view` answers the next of `views` (the last one repeats).
    Options: runs (the head's run statuses, one tuple per poll), main_runs, compare, merge_error, sonar."""

    def __init__(self, views, **options):
        self.views, self.calls = list(views), []
        self.runs = [list(r) for r in options.get("runs", [("completed",)])]
        self.main_runs = list(options.get("main_runs", []))
        self.compare, self.merge_error = options.get("compare", "ahead"), options.get("merge_error")
        self.sonar_answers = options.get("sonar") or sonar_clean()

    def gh(self, *args, cwd=None):
        self.calls.append(args)
        handlers = {("pr", "view"): self._view, ("pr", "merge"): self._merge, ("run", "list"): self._runs,
                    ("run", "view"): lambda a: LOG, ("api",): lambda a: self.compare + "\n",
                    ("pr", "list"): lambda a: json.dumps([{"url": URL}])}
        return handlers[args[:2] if args[0] in ("pr", "run") else args[:1]](args)

    def _view(self, args):
        if "-q" in args:
            return URL + "\n"
        return json.dumps(self.views.pop(0) if len(self.views) > 1 else self.views[0])

    def _merge(self, args):
        if self.merge_error:
            raise subprocess.CalledProcessError(1, "gh", stderr=self.merge_error)
        self.views = [pr("MERGED", self.views[-1]["statusCheckRollup"])]
        return ""

    def _runs(self, args):
        if "push" in args:
            return json.dumps(self.main_runs)
        statuses = self.runs.pop(0) if len(self.runs) > 1 else self.runs[0]
        return json.dumps([{"status": s} for s in statuses])

    def sonar(self, path, **params):
        return self.sonar_answers[path]


def sonar_clean(issues=(), analysed=HEAD):
    return {"project_pull_requests/list": {"pullRequests": [{"key": "7", "commit": {"sha": analysed}}]},
            "qualitygates/project_status": {"projectStatus": {"status": "OK", "conditions": []}},
            "issues/search": {"issues": list(issues)}, "hotspots/search": {"hotspots": []}}


@pytest.fixture
def prod(tmp_path, monkeypatch):
    """A prod config whose state file the test writes."""
    tmp = tmp_path / "prodtmp"
    tmp.mkdir()
    (tmp_path / "prod.env").write_text(f"PROD_TMP={tmp}\n", encoding="utf-8")
    monkeypatch.setenv("DATAFORGE_PROD_CONFIG", str(tmp_path / "prod.env"))
    return tmp


@pytest.fixture
def fake(monkeypatch, prod):
    def install(f):
        monkeypatch.setattr(pr_watch, "gh", f.gh)
        monkeypatch.setattr(pr_watch, "sonar", f.sonar)
        monkeypatch.setattr(pr_watch, "clean", lambda pull: ["Cleanup: done"])
        monkeypatch.setattr(pr_watch.time, "sleep", lambda s: None)
        return f
    return install


GREEN = [check("classify"), check("sonar"), check("tests", conclusion="SKIPPED")]


def test_a_green_pr_with_clean_sonar_is_merged_and_followed_to_prod(fake, prod):
    (prod / "df-deploy.state").write_text(f"finished {MERGE} 0\n", encoding="utf-8")
    f = fake(Fake([pr(checks=[check("classify", "IN_PROGRESS", None)]), pr(checks=GREEN)]))
    out = pr_watch.follow(URL, accept_sonar=False, routes=[])
    assert "Merged as bbbbbbb" in out
    assert "Deploy: prod runs bbbbbbb" in out
    assert ("pr", "merge", URL, "--merge") in f.calls


def test_the_first_failed_check_stops_the_watch_with_its_log_while_others_run(fake):
    fake(Fake([pr(checks=[check("arquitetura", conclusion="FAILURE"), check("tests", "IN_PROGRESS", None)])]))
    with pytest.raises(pr_watch.Stop) as stop:
        pr_watch.follow(URL, accept_sonar=False, routes=[])
    text = str(stop.value)
    assert "✗ arquitetura: failure" in text
    assert "FAILED tests/test_x.py::test_y" in text
    assert "… tests: in_progress" in text
    assert "force-cancel" in text


def test_sonar_issues_stop_before_the_merge_unless_accepted(fake, prod):
    issue = {"rule": "python:S1", "severity": "MAJOR", "component": "k:scripts/a.py", "line": 3, "message": "m"}
    f = fake(Fake([pr(checks=GREEN)], sonar=sonar_clean([issue])))
    with pytest.raises(pr_watch.Stop) as stop:
        pr_watch.follow(URL, accept_sonar=False, routes=[])
    assert "issue python:S1 MAJOR scripts/a.py:3 m" in str(stop.value)
    assert not any(c[:2] == ("pr", "merge") for c in f.calls)
    (prod / "df-deploy.state").write_text(f"finished {MERGE} 0\n", encoding="utf-8")
    fake(Fake([pr(checks=GREEN)], sonar=sonar_clean([issue])))
    assert "Merged as" in pr_watch.follow(URL, accept_sonar=True, routes=[])


def test_sonar_not_yet_analysing_the_head_is_waited_for_then_said(fake):
    fake(Fake([pr(checks=GREEN)], sonar=sonar_clean(analysed="c" * 40)))
    with pytest.raises(pr_watch.Stop) as stop:
        pr_watch.follow(URL, accept_sonar=False, routes=[])
    assert "not the head" in str(stop.value)


def test_a_pr_merged_by_auto_merge_still_gets_its_sonar_read(fake, prod):
    (prod / "df-deploy.state").write_text(f"finished {MERGE} 0\n", encoding="utf-8")
    issue = {"rule": "python:S1", "severity": "MAJOR", "component": "k:a.py", "message": "m"}
    fake(Fake([pr("MERGED", GREEN)], sonar=sonar_clean([issue])))
    out = pr_watch.follow(URL, accept_sonar=False, routes=[])
    assert "merged before Sonar was read" in out
    assert "a.py:?" in out


def test_a_conflict_with_the_base_stops_at_once(fake):
    fake(Fake([pr(mergeStateStatus="DIRTY")], runs=[()]))
    with pytest.raises(pr_watch.Stop, match="conflicts with main"):
        pr_watch.follow(URL, accept_sonar=False, routes=[])


def test_a_draft_is_not_merged(fake):
    fake(Fake([pr(checks=GREEN, isDraft=True)]))
    with pytest.raises(pr_watch.Stop, match="draft"):
        pr_watch.follow(URL, accept_sonar=False, routes=[])


def test_a_refused_merge_says_why(fake):
    fake(Fake([pr(checks=GREEN)], merge_error="Required status check is expected"))
    with pytest.raises(pr_watch.Stop, match="Required status check"):
        pr_watch.follow(URL, accept_sonar=False, routes=[])


@pytest.mark.parametrize(("code", "expected"), [("3", "prod is busy"), ("1", "FAILED \\(exit 1\\)")])
def test_a_busy_or_failed_deploy_of_the_merge_stops(fake, prod, code, expected):
    (prod / "df-deploy.state").write_text(f"finished {MERGE} {code}\n", encoding="utf-8")
    (prod / "df-deploy.log").write_text("step x broke\n", encoding="utf-8")
    fake(Fake([pr("MERGED", GREEN)]))
    with pytest.raises(pr_watch.Stop, match=expected):
        pr_watch.follow(URL, accept_sonar=False, routes=[])


def test_a_red_main_after_the_merge_stops(fake, prod):
    (prod / "df-deploy.state").write_text("finished " + "0" * 40 + " 0\n", encoding="utf-8")
    fake(Fake([pr("MERGED", GREEN)], main_runs=[{"conclusion": "failure", "url": "u"}], compare="behind"))
    with pytest.raises(pr_watch.Stop, match="Main's CI is red"):
        pr_watch.follow(URL, accept_sonar=False, routes=[])


def test_the_deploy_waits_past_a_refusal_that_is_tried_again(fake, prod, monkeypatch):
    state = prod / "df-deploy.state"
    state.write_text(f"finished {MERGE} 5\n", encoding="utf-8")
    monkeypatch.setattr(pr_watch.time, "sleep", lambda s: state.write_text(f"finished {MERGE} 0\n", encoding="utf-8"))
    monkeypatch.setattr(pr_watch, "gh", Fake([pr("MERGED", GREEN)]).gh)
    assert pr_watch.wait_deploy(pr("MERGED", GREEN), pr_watch.time.monotonic()) == ["Deploy: prod runs bbbbbbb, which holds the merge bbbbbbb"]


def test_the_routes_come_from_the_pr_body_and_give_the_close_line(fake, prod, monkeypatch):
    (prod / "df-deploy.state").write_text(f"finished {MERGE} 0\n", encoding="utf-8")
    fake(Fake([pr("MERGED", GREEN, body="x\nprod-routes: /api/eu /api/x\n")]))
    asked = []
    monkeypatch.setattr(pr_watch, "ask_routes", lambda routes: asked.extend(routes) or ["Servido pela prod: ok"])
    assert "Servido pela prod: ok" in pr_watch.follow(URL, accept_sonar=False, routes=[])
    assert asked == ["/api/eu", "/api/x"]


def test_a_route_prod_does_not_serve_stops(monkeypatch):
    done = subprocess.CompletedProcess([], 1, stdout="/api/eu 200\n/api/x 500\n", stderr="")
    monkeypatch.setattr(pr_watch.subprocess, "run", lambda *a, **k: done)
    with pytest.raises(pr_watch.Stop, match="/api/x 500"):
        pr_watch.ask_routes(["/api/eu", "/api/x"])
    done.returncode = 0
    assert pr_watch.ask_routes(["/api/eu"]) == ["Servido pela prod: /api/eu 200; /api/x 500"]


def test_without_prod_config_the_deploy_is_not_followed(monkeypatch, tmp_path):
    monkeypatch.setenv("DATAFORGE_PROD_CONFIG", str(tmp_path / "none.env"))
    assert "not followed" in pr_watch.wait_deploy(pr("MERGED"), 0)[0]


@pytest.mark.parametrize(("command", "printed", "found"), [
    ("gh pr create --title t --body b", URL, URL),
    ("cd .worktrees/x && GETFINANCE_DATA=/d gh pr create -t t", f"warn\n{URL}\n", URL),
    ("git add . && GETFINANCE_DATA=/d git push -u origin feat/x", "", URL),
    ("git -C /tmp push", "", URL),
    ("gh pr view 7", URL, None),
    ("echo gh pr create", URL, None),
    ("git status", "", None),
])
def test_the_hook_finds_the_pr_of_a_create_or_a_push(monkeypatch, tmp_path, command, printed, found):
    monkeypatch.setattr(pr_watch, "gh", Fake([pr()]).gh)
    monkeypatch.setattr(pr_watch, "git", lambda *a: subprocess.CompletedProcess([], 0, stdout="feat/x\n"))
    event = {"tool_input": {"command": command}, "tool_response": {"stdout": printed, "stderr": ""}, "cwd": str(tmp_path)}
    (tmp_path / ".worktrees/x").mkdir(parents=True)
    assert pr_watch.hook_target(event) == found


def test_the_log_excerpt_keeps_error_marks_and_the_tail_without_prefixes():
    log = "\n".join([f"j\ts\t2026-01-01T00:00:00.0Z line {i}" for i in range(100)] +
                    ["j\ts\t2026-01-01T00:00:00.0Z \x1b[31mE   assert 1 == 2\x1b[0m"])
    lines = pr_watch.excerpt(log.replace("line 5\n", "Traceback here\n", 1))
    assert lines[-1] == "E   assert 1 == 2"
    assert "line 71" in lines
    assert "line 70" not in lines
    assert lines[0] == "Traceback here"
    assert len(lines) == pr_watch.LOG_TAIL + 2  # the mark and the "…" before the tail


def test_main_wakes_the_session_with_a_report_or_with_its_own_failure(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(pr_watch.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(pr_watch.os, "chdir", lambda p: None)
    monkeypatch.setattr(pr_watch, "gh", Fake([pr()]).gh)
    monkeypatch.setattr(pr_watch, "follow", lambda *a: (_ for _ in ()).throw(pr_watch.Stop("ci red")))
    assert pr_watch.main(["7"]) == 2
    err = capsys.readouterr().err
    assert "ci red" in err
    assert "Verdict: stopped" in err
    assert "bead labeled pr-watch" in err
    monkeypatch.setattr(pr_watch, "follow", lambda *a: 1 / 0)
    assert pr_watch.main(["7"]) == 2
    assert "ZeroDivisionError" in capsys.readouterr().err
    assert not list(tmp_path.glob("pr-watch-*"))


def test_a_second_watcher_of_the_same_pr_steps_aside(monkeypatch, tmp_path):
    monkeypatch.setattr(pr_watch.tempfile, "gettempdir", lambda: str(tmp_path))
    held = pr_watch.claim(URL)
    assert held is not None
    assert pr_watch.claim(URL) is None
    held.write_text("999999999")  # a watcher that died
    assert pr_watch.claim(URL) is not None


def test_the_hook_without_a_pr_says_nothing(monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"tool_input": {"command": "ls"}})))
    assert pr_watch.main(["--hook"]) == 0


def test_cleanup_removes_only_a_clean_worktree_of_the_pr_branch(monkeypatch, tmp_path):
    root = tmp_path / "repo"
    monkeypatch.setattr(pr_watch, "main_checkout", lambda: root)
    tree = root / ".worktrees" / "x"
    listing = f"worktree {root}\nbranch refs/heads/main\n\nworktree {tree}\nbranch refs/heads/feat/x\n"
    calls, dirty = [], [""]

    def git(folder, *args):
        calls.append(args)
        out = listing if args[:2] == ("worktree", "list") else dirty[0] if args[0] == "status" else ""
        return subprocess.CompletedProcess([], 0, stdout=out, stderr="")

    monkeypatch.setattr(pr_watch, "git", git)
    assert pr_watch.clean(pr("MERGED")) == [f"Cleanup: removed {tree}", "Cleanup: deleted the local branch feat/x"]
    dirty[0] = " M a.py"
    assert "uncommitted" in pr_watch.clean(pr("MERGED"))[0]


def test_a_gh_that_fails_for_a_moment_is_asked_again_and_one_that_keeps_failing_is_reported(monkeypatch):
    monkeypatch.setattr(pr_watch.time, "sleep", lambda s: None)
    answers = [subprocess.CalledProcessError(1, "gh"), subprocess.CalledProcessError(1, "gh"), "ok"]

    def flaky(*args):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    assert pr_watch.retried(flaky, "x") == "ok"
    answers[:] = [subprocess.CalledProcessError(1, "gh")] * pr_watch.GH_RETRIES
    with pytest.raises(subprocess.CalledProcessError):
        pr_watch.retried(flaky, "x")


@pytest.mark.parametrize(("runs", "expected"), [([()], "No CI run started"), ([("in_progress",), ("queued",)] * 500, "still running")])
def test_a_ci_that_never_starts_or_never_ends_stops_at_its_limit(fake, monkeypatch, runs, expected):
    fake(Fake([pr(checks=[check("tests", "IN_PROGRESS", None)])], runs=runs))
    clock = iter(range(0, 10**6, 600))
    monkeypatch.setattr(pr_watch.time, "monotonic", lambda: next(clock))
    with pytest.raises(pr_watch.Stop, match=expected):
        pr_watch.follow(URL, accept_sonar=False, routes=[])


@pytest.mark.parametrize("rollup", [
    [{"__typename": "StatusContext", "context": "required-check", "state": "EXPECTED"}],  # never reports
    [check("tests", "WAITING", None)],  # a run awaiting an approval nobody gives
])
def test_a_ci_stuck_in_an_unexpected_state_is_said_once_nothing_changes(fake, monkeypatch, rollup):
    fake(Fake([pr(checks=rollup)], runs=[("action_required",)]))
    clock = iter(range(0, 10**6, 120))
    monkeypatch.setattr(pr_watch.time, "monotonic", lambda: next(clock))
    with pytest.raises(pr_watch.Stop, match="Nothing changed for 30 min") as stop:
        pr_watch.follow(URL, accept_sonar=False, routes=[])
    assert "action_required" in str(stop.value)


def test_a_deploy_left_running_is_said_once_nothing_changes(fake, prod, monkeypatch):
    (prod / "df-deploy.state").write_text(f"running {MERGE} 2026-01-01\n", encoding="utf-8")
    fake(Fake([pr("MERGED", GREEN)], main_runs=[{"status": "completed", "conclusion": "success", "url": "u"}]))
    clock = iter(range(0, 10**6, 120))
    monkeypatch.setattr(pr_watch.time, "monotonic", lambda: next(clock))
    with pytest.raises(pr_watch.Stop, match="(?s)Nothing changed .*running bbbbbbb"):
        pr_watch.follow(URL, accept_sonar=False, routes=[])
