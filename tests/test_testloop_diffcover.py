"""scripts/testloop/diffcover_cmd.py: which exit code each outcome of pytest and diff-cover gives (df-ahua.7).

pytest and diff-cover are replaced by canned results; tests/test_testloop.py runs the real ones.
"""

import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "testloop"))

import diffcover_cmd  # the test loop tools are scripts, not an installed package
from common import Config, ToolError


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """Replace subprocess.run: pytest writes the XML and exits `pytest`; diff-cover returns `diff`."""
    state = {"pytest": 0, "diff": (0, "", ""), "calls": []}

    def run(cmd, **kwargs):
        state["calls"].append((cmd, kwargs["env"]))
        if "pytest" in cmd:
            xml = next(a for a in cmd if a.startswith("--cov-report=xml:")).split(":", 1)[1]
            Path(xml).write_text("<coverage/>", encoding="utf-8")
            return subprocess.CompletedProcess(cmd, state["pytest"], "1 failed", "")
        return subprocess.CompletedProcess(cmd, *state["diff"])

    monkeypatch.setattr(diffcover_cmd.subprocess, "run", run)
    state["config"] = Config(repo=tmp_path, python="py", pytest_args=["-p", "no:randomly"], env={"QT": "offscreen"})
    return state


def test_every_changed_line_covered_exits_0(fake):
    assert diffcover_cmd.main(fake["config"], "origin/main") == 0


def test_uncovered_changed_lines_exit_1_and_are_printed(fake, capsys):
    fake["diff"] = (1, "dataforge/x.py (50.0%): Missing lines 3\n", "Failure. Coverage is below 100%.\n")
    assert diffcover_cmd.main(fake["config"], "origin/main") == 1
    assert "Missing lines 3" in capsys.readouterr().out


def test_failing_tests_are_a_tool_error_and_diff_cover_never_runs(fake):
    fake["pytest"] = 1
    with pytest.raises(ToolError, match="engine tests failed"):
        diffcover_cmd.main(fake["config"], "origin/main")
    assert len(fake["calls"]) == 1


@pytest.mark.parametrize("diff", [(1, "", "fatal: bad revision 'nope'\n"), (2, "", "usage: diff-cover\n")])
def test_any_other_diff_cover_failure_is_a_tool_error(fake, diff):
    fake["diff"] = diff
    with pytest.raises(ToolError, match="diff-cover exited"):
        diffcover_cmd.main(fake["config"], "nope")


def test_commands_run_the_engine_tests_with_branch_coverage_and_judge_every_line(fake):
    diffcover_cmd.main(fake["config"], "main")
    (tests, env), (diff, _) = fake["calls"]
    assert tests[:5] == ["py", "-m", "pytest", "-p", "no:randomly"]
    assert {"tests", "--ignore-glob=tests/test_gui_*", "--cov-branch"} <= set(tests)
    assert {f"--cov={folder}" for folder in [*diffcover_cmd.PRODUCT, diffcover_cmd.TOOLING]} <= set(tests)
    assert tests[tests.index("-m", 3) + 1] == "not integration"
    assert diff[:3] == ["py", "-m", "diff_cover.diff_cover_tool"]
    assert {"--compare-branch=main", "--branch-coverage", "--fail-under=100", "--include-untracked"} <= set(diff)
    assert env["QT"] == "offscreen"
    assert Path(env["COVERAGE_FILE"]).parent == Path(diff[3]).parent  # the data stays in the temp dir


def test_the_engine_suite_measures_what_the_ci_shards_measure():
    """df-0gtj.1: the engine suite measures the --cov list of the tests-shard job, so the local answer is CI's."""
    ci = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    shard = ci[ci.index("\n  tests-shard:"):]
    shard = shard[:shard.index("--cov-report=")]
    assert re.findall(r"--cov=(\S+)", shard) == [*diffcover_cmd.PRODUCT, diffcover_cmd.TOOLING]


def test_a_workspace_with_its_own_pytest_ini_runs_in_its_own_process_and_its_report_is_judged_too(fake):
    """df-xkhx.3: its `tests` package cannot share a process with the engine's, so it is a second pytest run."""
    ws = fake["config"].repo / "workspaces" / "W"
    ws.mkdir(parents=True)
    (ws / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (fake["config"].repo / "workspaces" / "NoTests").mkdir()  # no pytest.ini: not a suite
    diffcover_cmd.main(fake["config"], "main")
    (engine, _), (workspace, ws_env), (diff, _) = fake["calls"]
    assert "--cov=dataforge" in engine
    assert "workspaces/W" not in engine
    assert workspace[:5] == ["py", "-m", "pytest", "-p", "no:randomly"]
    # df-0gtj.1: a workspace's tests reach the product too, as its CI job measures
    assert {"workspaces/W", "--cov=workspaces/W/scripts", "--cov-branch"} <= set(workspace)
    assert {f"--cov={folder}" for folder in diffcover_cmd.PRODUCT} <= set(workspace)
    assert workspace[workspace.index("-m", 3) + 1] == "not integration"
    reports = [a for a in diff if a.endswith(".xml")]
    assert reports == [a.split(":", 1)[1] for a in (engine[-1], workspace[-1])]
    assert ws_env["COVERAGE_FILE"] != fake["calls"][0][1]["COVERAGE_FILE"]


def test_the_workspace_out_of_workspaces_is_a_suite_too(fake, monkeypatch):
    """df-8x0m.23.14.12: one workspace's folder (FOLDER of the tools' workspace module) need not be under workspaces/."""
    monkeypatch.setattr(diffcover_cmd.workspaces, "FOLDER", "produto/pipeline")
    for folder in ("produto/pipeline", "workspaces/W"):
        (fake["config"].repo / folder).mkdir(parents=True)
        (fake["config"].repo / folder / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    assert [name for name, *_ in diffcover_cmd.suites(fake["config"])] == [
        "engine", "produto/pipeline", "workspaces/W"]
    _, args, sources = diffcover_cmd.suites(fake["config"])[1]
    assert (args[0], sources[0]) == ("produto/pipeline", "produto/pipeline/scripts")


def test_a_failing_workspace_suite_names_the_workspace(fake, monkeypatch):
    ws = fake["config"].repo / "workspaces" / "W"
    ws.mkdir(parents=True)
    (ws / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    real = diffcover_cmd.subprocess.run

    def run(cmd, **kwargs):
        done = real(cmd, **kwargs)
        return subprocess.CompletedProcess(cmd, 1, "1 failed", "") if "workspaces/W" in cmd else done

    monkeypatch.setattr(diffcover_cmd.subprocess, "run", run)
    with pytest.raises(ToolError, match="workspaces/W tests failed"):
        diffcover_cmd.main(fake["config"], "main")
