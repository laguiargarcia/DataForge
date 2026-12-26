"""scripts/dev/pr_open.py: push and open the PR with the house defaults, with git and gh faked (df-6wq4j)."""
import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_SPEC = importlib.util.spec_from_file_location("pr_open", ROOT / "scripts" / "dev" / "pr_open.py")
pr_open = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(pr_open)

URL = "https://github.com/owner/repo/pull/7"
CHECKS = {"affected": "testloop/affected.py", "cover": "testloop/cli.py"}


@pytest.fixture
def world(monkeypatch, tmp_path):
    """git and gh answering from `answers`; every call lands in `calls`, the push's environment in `env`."""
    (tmp_path / "prod.env").write_text("PROD_HOME=/mnt/c/prod\n", encoding="utf-8")
    monkeypatch.setenv("DATAFORGE_PROD_CONFIG", str(tmp_path / "prod.env"))
    monkeypatch.delenv("GETFINANCE_DATA", raising=False)
    state = {"calls": [], "env": None, "branch": "feat/x", "commits": "a commit\n", "listed": "", "merge": (0, ""),
             "body": "old body", "affected": (0, "[]", ""), "cover": (0, "", ""), "top": tmp_path / "checkout", "ahead": "1", "diff": ""}

    def fake(args, **kwargs):
        args = list(args)
        state["calls"].append(args)
        for check in ("affected", "cover"):
            if args[1].endswith(CHECKS[check]):
                assert kwargs["cwd"] == state["top"]
                return subprocess.CompletedProcess(args, *state[check])
        if args[:2] == ["git", "push"]:
            state["env"] = kwargs["env"]
        out = {("git", "rev-parse"): str(state["top"]), ("git", "rev-list"): state["ahead"], ("git", "diff"): state["diff"], ("git", "branch"): state["branch"], ("git", "log"): state["commits"], ("pr", "list"): state["listed"],
               ("pr", "create"): f"{URL}\n", ("pr", "view"): state["body"]}.get((args[0], args[1]) if args[0] == "git" else (args[1], args[2]), "")
        code, err = state["merge"] if args[1:3] == ["pr", "merge"] and "--auto" in args else (0, "")
        return subprocess.CompletedProcess(args, code, stdout=out, stderr=err)

    monkeypatch.setattr(pr_open.subprocess, "run", fake)
    return state


def test_it_pushes_with_the_leak_guard_data_opens_the_pr_with_its_routes_and_turns_auto_merge_on(world, capsys):
    assert pr_open.main(["--title", "t", "--body", "b", "--routes", "/api/a", "/api/b"]) == 0
    assert world["env"]["GETFINANCE_DATA"] == "/mnt/c/prod/ninho-dados/financas/data"
    create = next(c for c in world["calls"] if c[1:3] == ["pr", "create"])
    assert create[create.index("--body") + 1] == "b\n\nprod-routes: /api/a /api/b\n"
    assert create[create.index("--base") + 1] == "main"
    assert ["gh", "pr", "merge", URL, "--auto", "--merge"] in world["calls"]
    assert capsys.readouterr().out.strip().splitlines()[-1] == URL


def test_a_branch_with_its_pr_is_pushed_and_its_pr_not_opened_again(world, tmp_path, capsys):
    world["listed"] = URL
    (tmp_path / "body.md").write_text("b", encoding="utf-8")
    assert pr_open.main(["--title", "t", "--body-file", str(tmp_path / "body.md")]) == 0
    assert not any(c[1:3] == ["pr", "create"] for c in world["calls"])
    assert ["gh", "pr", "merge", URL, "--auto", "--merge"] in world["calls"]
    assert "left as they are" in capsys.readouterr().err


def test_routes_given_later_are_added_to_the_body_of_the_open_pr_once(world):
    world["listed"] = URL
    assert pr_open.main(["--routes", "/api/a"]) == 0
    patch = next(c for c in world["calls"] if c[1:2] == ["api"])
    assert patch[patch.index("-f") + 1] == "body=old body\n\nprod-routes: /api/a\n"
    world["body"], world["calls"] = "old body\n\nprod-routes: /api/a\n", []
    assert pr_open.main(["--routes", "/api/a"]) == 0
    assert not any(c[1:2] == ["api"] for c in world["calls"])


def test_only_the_routes_the_open_pr_does_not_ask_yet_are_added(world):
    world["listed"], world["body"] = URL, "old body\n\nprod-routes: /api/ab /api/b\n"
    assert pr_open.main(["--routes", "/api/a", "/api/b"]) == 0
    patch = next(c for c in world["calls"] if c[1:2] == ["api"])
    assert patch[patch.index("-f") + 1] == "body=old body\n\nprod-routes: /api/ab /api/b\n\nprod-routes: /api/a\n"


@pytest.mark.parametrize(("diff", "said"), [("1\t0\tscripts/prod/deploy.sh\n", True), ("1\t0\tREADME.md\n", False)])
def test_a_diff_that_calls_for_a_review_is_said_and_still_pushed(world, capsys, diff, said):
    world["diff"] = diff
    assert pr_open.main(["--title", "t", "--body", "b"]) == 0
    assert ("`revisor`" in capsys.readouterr().err) is said
    assert any(c[:2] == ["git", "push"] for c in world["calls"])


@pytest.mark.parametrize(("listed", "argv"), [
    ("", ["--title", "t", "--body", "b", "--routes", "/api/a", "POST=20:/api/b"]),
    ("", ["--title", "t", "--body", "b\n\nprod-routes: /api/a POST=20:/api/b"]),
    (URL, ["--routes", "POST=20:/api/b"]),
])
def test_a_route_the_watcher_could_not_ask_is_refused_before_the_push(world, listed, argv):
    world["listed"] = listed
    with pytest.raises(SystemExit, match=r"Not a route: POST=20:/api/b .*\[METODO\[=STATUS\]:\]/api/rota"):
        pr_open.main(argv)
    assert not any(c[:2] == ["git", "push"] or c[1:2] == ["api"] for c in world["calls"])


def test_a_write_route_with_fields_goes_to_the_body_as_given(world):
    assert pr_open.main(["--title", "t", "--body", "b", "--routes", "PUT=422:/api/a", "POST=202:/api/b#campo=valor"]) == 0
    create = next(c for c in world["calls"] if c[1:3] == ["pr", "create"])
    assert create[create.index("--body") + 1] == "b\n\nprod-routes: PUT=422:/api/a POST=202:/api/b#campo=valor\n"


def test_a_new_pr_needs_a_title_and_a_body(world):
    with pytest.raises(SystemExit, match="needs --title"):
        pr_open.main(["--title", "t"])
    assert not any(c[:2] == ["git", "push"] for c in world["calls"])


def test_a_pr_whose_ci_is_green_already_is_merged_now(world):
    world["merge"] = (1, "Pull request is in clean status")
    assert pr_open.main(["--title", "t", "--body", "b"]) == 0
    assert ["gh", "pr", "merge", f"{URL}", "--merge"] in world["calls"]


def test_auto_merge_refused_while_checks_start_is_asked_again(world, monkeypatch):
    monkeypatch.setattr(pr_open.time, "sleep", lambda s: None)
    world["merge"] = (1, "Pull request is in unstable status")
    with pytest.raises(SystemExit, match="unstable status"):
        pr_open.main(["--title", "t", "--body", "b"])
    assert sum(c[1:3] == ["pr", "merge"] for c in world["calls"]) == pr_open.MERGE_TRIES


def test_auto_merge_refused_for_another_reason_is_said(world):
    world["merge"] = (1, "auto-merge is not allowed")
    with pytest.raises(SystemExit, match="Auto-merge not turned on"):
        pr_open.main(["--title", "t", "--body", "b"])


@pytest.mark.parametrize(("field", "value"), [
    ("body", "b\n\n🤖 Generated with [Claude Code](https://claude.com)"), ("body", "b\n\nCo-Authored-By: someone"),
    ("commits", "x\n\nCo-authored-by: y <y@example.com>"),
])
def test_an_attribution_line_is_refused_before_anything_is_pushed(world, field, value):
    world["commits"] = value if field == "commits" else "ok"
    args = {"title": "t", "body": "b", field: value}
    with pytest.raises(SystemExit, match="Refused"):
        pr_open.main(["--title", args["title"], "--body", args["body"]])
    assert not any(c[:2] == ["git", "push"] for c in world["calls"])


def test_a_text_that_only_names_the_forbidden_lines_passes(world):
    assert pr_open.main(["--title", "Refuse Co-Authored-By", "--body", "It refuses a Co-Authored-By trailer."]) == 0


@pytest.mark.parametrize("branch", ["main", ""])
def test_main_or_a_detached_head_is_refused(world, branch):
    world["branch"] = branch
    with pytest.raises(SystemExit, match="feature branch"):
        pr_open.main(["--title", "t", "--body", "b"])


def test_a_branch_with_no_commit_ahead_of_main_is_refused_before_anything_runs(world):
    """df-110em: a commit the pre-commit hook stopped left the branch at main; pushed, it gave an empty branch and no PR."""
    world["ahead"] = "0"
    with pytest.raises(SystemExit, match="no commit ahead of origin/main"):
        pr_open.main(["--title", "t", "--body", "b"])
    assert ["git", "rev-list", "--count", "origin/main..HEAD"] in world["calls"]
    assert not any(c[:2] == ["git", "push"] or c[1].endswith(CHECKS["affected"]) for c in world["calls"])


def test_a_command_that_fails_stops_with_its_output(world, monkeypatch):
    monkeypatch.setattr(pr_open.subprocess, "run",
                        lambda args, **k: subprocess.CompletedProcess(args, 1, stdout="", stderr="no remote"))
    with pytest.raises(SystemExit, match="no remote"):
        pr_open.main(["--title", "t", "--body", "b"])


def test_a_getfinance_data_already_set_is_kept(world, monkeypatch):
    monkeypatch.setenv("GETFINANCE_DATA", "/elsewhere")
    pr_open.main(["--title", "t", "--body", "b"])
    assert world["env"]["GETFINANCE_DATA"] == "/elsewhere"


AFFECTED_ERR = ("affected: dataforge/cron.py: edited: tests/test_cron.py\n"
                "affected: dataforge/db.py: depends on changed dataforge/cron.py\n"
                "affected: dataforge/dag.py: skipped: no changed file in its module, tests or their imports\n")


def test_the_edited_mutation_targets_and_their_commands_are_said_before_the_push_and_the_others_counted(world, capsys):
    """df-est99: what affected.py picks; the commands only for a target whose module or tests the branch edited."""
    world["affected"] = (0, '["dataforge/cron.py", "dataforge/db.py"]', AFFECTED_ERR)
    assert pr_open.main(["--title", "t", "--body", "b"]) == 0
    err = capsys.readouterr().err.splitlines()
    assert err[1:] == [
        "  dataforge/cron.py (edited: tests/test_cron.py): .venv/bin/python scripts/testloop/cli.py mutate "
        "dataforge/cron.py && .venv/bin/python scripts/testloop/cli.py gate dataforge/cron.py",
        "mutation: CI also mutates 1 target(s) that import what changed or share a changed file: leave them to CI."]
    assert "1 target(s); mutate and gate them here" in err[0]
    affected = next(c for c in world["calls"] if c[1].endswith(CHECKS["affected"]))
    assert affected[2:] == ["--base-ref", "origin/main"]
    assert world["calls"].index(affected) < next(i for i, c in enumerate(world["calls"]) if c[:2] == ["git", "push"])


def test_targets_none_of_them_edited_are_one_line(world, capsys):
    world["affected"] = (0, '["dataforge/db.py", "dataforge/dag.py"]', "affected: dataforge/db.py: shared file\n")
    assert pr_open.main(["--title", "t", "--body", "b"]) == 0
    assert capsys.readouterr().err.splitlines() == [
        "mutation: CI also mutates 2 target(s) that import what changed or share a changed file: leave them to CI."]


def test_the_edited_reason_is_the_one_affected_writes():
    spec = importlib.util.spec_from_file_location("affected", ROOT / "scripts" / "testloop" / "affected.py")
    affected = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(affected)
    assert pr_open.EDITED == affected.EDITED


def test_a_branch_without_targets_or_uncovered_lines_says_nothing(world, capsys):
    assert pr_open.main(["--title", "t", "--body", "b"]) == 0
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("affected", [(2, "", "affected: not a git ref name"), (0, "not json", "")])
def test_a_broken_affected_is_said_and_the_push_goes_on(world, capsys, affected):
    world["affected"] = affected
    assert pr_open.main(["--title", "t", "--body", "b"]) == 0
    assert "targets are unknown" in capsys.readouterr().err
    assert any(c[:2] == ["git", "push"] for c in world["calls"])


def test_the_changed_lines_no_test_runs_are_said_before_the_push(world, capsys):
    """df-1rwtd: diff-cover on the tests of the changed files, against main, in the checkout pushed."""
    world["cover"] = (1, "dataforge/x.py (50.0%): Missing lines 3\n", "Failure. Coverage is below 100%.\n")
    assert pr_open.main(["--title", "t", "--body", "b"]) == 0
    assert "no test of the changed files runs" in (err := capsys.readouterr().err)
    assert "dataforge/x.py (50.0%): Missing lines 3" in err
    cover = next(c for c in world["calls"] if c[1].endswith(CHECKS["cover"]))
    assert cover == [".venv/bin/python", "scripts/testloop/cli.py", "diff-cover", "--changed", "--compare-branch", "origin/main"]
    assert world["calls"].index(cover) < next(i for i, c in enumerate(world["calls"]) if c[:2] == ["git", "push"])


def test_a_failed_coverage_run_is_said_with_its_output_and_the_push_goes_on(world, capsys):
    world["cover"] = (2, "", "testloop: engine tests failed (pytest exit 1)")
    assert pr_open.main(["--title", "t", "--body", "b"]) == 0
    assert "could not judge the branch: testloop: engine tests failed" in capsys.readouterr().err
    assert any(c[:2] == ["git", "push"] for c in world["calls"])


@pytest.mark.parametrize("error", [subprocess.TimeoutExpired("x", 600), FileNotFoundError("no .venv")])
def test_a_check_that_cannot_run_is_said(monkeypatch, tmp_path, error):
    def boom(*a, **k):
        raise error
    monkeypatch.setattr(pr_open.subprocess, "run", boom)
    assert "did not run" in pr_open.uncovered_lines(tmp_path)[0]
    assert "did not run" in pr_open.mutation_targets(tmp_path)[0]
