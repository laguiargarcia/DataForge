"""scripts/testloop/diffcover_cmd.py: which exit code each outcome of pytest and diff-cover gives (df-ahua.7).

pytest and diff-cover are replaced by canned results; tests/test_testloop.py runs the real ones.
"""

import errno
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "testloop"))

import cli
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


@pytest.fixture
def busy_temp_folder(tmp_path, monkeypatch):
    """The temporary folder cannot be removed: a process a test left running wrote its coverage data in it meanwhile."""
    rmdir = os.rmdir

    def busy(path, **kwargs):
        if Path(path).name.startswith("testloop-"):
            raise OSError(errno.ENOTEMPTY, os.strerror(errno.ENOTEMPTY), str(path))
        rmdir(path, **kwargs)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(os, "rmdir", busy)


@pytest.mark.usefixtures("busy_temp_folder")
def test_a_temporary_folder_that_cannot_be_removed_changes_no_answer(fake):
    """df-lk5xw: the branch is judged all the same, and a real failure is told as itself."""
    assert diffcover_cmd.main(fake["config"], "main") == 0
    fake["pytest"] = 1
    with pytest.raises(ToolError, match="engine tests failed"):
        diffcover_cmd.main(fake["config"], "main")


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


def _write(repo: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")


def test_a_test_names_a_package_module_by_its_dotted_name_and_a_script_by_its_bare_name_or_path(tmp_path):
    """df-1rwtd: what --changed runs. A bare `mod` names no module of a package; `tool` in a dotted name names no script."""
    _write(tmp_path, {
        "pkg/__init__.py": "", "pkg/mod.py": "", "scripts/tool.py": "",
        "tests/test_dotted.py": "from pkg.mod import f\n", "tests/test_from.py": "    from pkg import a, mod\n",
        "tests/test_bare.py": "import os, tool\n", "tests/test_path.py": 'SPEC = Path("scripts") / "tool.py"\n',
        "tests/test_other.py": "import mod\nfrom other.tool import g\nimport tool.x\nimport toolbox\n# tool and mod\n",
        "tests/test_gui_x.py": "import tool\n", "tests/test_changed.py": "",
    })
    assert diffcover_cmd.named_tests(tmp_path, "tests", ["pkg/mod.py"]) == ["tests/test_dotted.py", "tests/test_from.py"]
    assert diffcover_cmd.named_tests(tmp_path, "tests", ["scripts/tool.py"]) == ["tests/test_bare.py", "tests/test_path.py"]
    assert diffcover_cmd.named_tests(tmp_path, "tests", ["tests/test_changed.py"]) == ["tests/test_changed.py"]
    assert diffcover_cmd.named_tests(tmp_path, "tests", ["pkg/__init__.py"]) == ["tests/test_dotted.py", "tests/test_from.py"]


def test_a_test_names_a_package_module_by_path_a_script_by_its_quoted_name_and_a_workspace_file_from_its_root(
        tmp_path, monkeypatch):
    """A package's module loaded by its path (as scripts/arquitetura/'s tests do), a workspace script run by its
    quoted name, a workspace's helper imported as `tests.x`, and a package under scripts/ imported without `scripts.`."""
    monkeypatch.setattr(diffcover_cmd.workspaces, "FOLDER", "prod/ws")
    _write(tmp_path, {
        "scripts/arq/__init__.py": "", "scripts/arq/check.py": "", "scripts/arq/model.py": "",
        "prod/ws/scripts/layer/job.py": "", "prod/ws/tests/__init__.py": "", "prod/ws/tests/_util.py": "",
        "tests/test_check.py": 'SCRIPT = ROOT / "scripts" / "arq" / "check.py"\n',
        "tests/test_model.py": "from arq.model import m\n",
        "prod/ws/tests/test_job.py": 'from tests._util import run_script\nrun_script("layer", "job", [])\n',
        "prod/ws/tests/test_other.py": "jobs = 1\n",
    })
    assert diffcover_cmd.named_tests(tmp_path, "tests", ["scripts/arq/check.py"]) == ["tests/test_check.py"]
    assert diffcover_cmd.named_tests(tmp_path, "tests", ["scripts/arq/model.py"]) == ["tests/test_model.py"]
    for changed in ("prod/ws/scripts/layer/job.py", "prod/ws/tests/_util.py"):
        assert diffcover_cmd.named_tests(tmp_path, "prod/ws", [changed]) == ["prod/ws/tests/test_job.py"]


def test_changed_runs_each_suite_on_its_named_tests_and_leaves_out_a_suite_with_none(fake, monkeypatch):
    repo = fake["config"].repo
    _write(repo, {"dataforge/__init__.py": "", "dataforge/x.py": "", "tests/test_x.py": "from dataforge.x import f\n",
                  "tests/test_y.py": "", "workspaces/W/pytest.ini": "[pytest]\n", "workspaces/W/tests/test_w.py": ""})
    monkeypatch.setattr(diffcover_cmd, "changed_python", lambda config, ref: ["dataforge/x.py"])
    assert diffcover_cmd.main(fake["config"], "main", changed=True) == 0
    (tests, _), (diff, _) = fake["calls"]
    assert tests[tests.index("no:randomly") + 1:tests.index("-m", 3)] == ["tests/test_x.py"]
    assert "tests" not in tests
    assert diff[:3] == ["py", "-m", "diff_cover.diff_cover_tool"]


def test_changed_with_no_measured_python_file_runs_nothing(fake, monkeypatch, capsys):
    _write(fake["config"].repo, {"docs/x.py": "", "tests/test_x.py": "import x\n"})
    monkeypatch.setattr(diffcover_cmd, "changed_python", lambda config, ref: ["docs/x.py"])
    assert diffcover_cmd.main(fake["config"], "main", changed=True) == 0
    assert fake["calls"] == []
    assert "nothing to run" in capsys.readouterr().out


def test_changed_python_holds_commits_edits_and_new_files_but_not_deleted_ones(tmp_path):
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)
    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "t")
    _write(tmp_path, {"a.py": "", "gone.py": "", "same.py": "", "notes.md": ""})
    git("add", ".")
    git("commit", "-qm", "base")
    git("checkout", "-qb", "feat")
    _write(tmp_path, {"b.py": "x = 1\n", "notes.md": "x"})
    git("add", "b.py")
    git("rm", "-q", "gone.py")
    git("commit", "-qm", "feat")
    _write(tmp_path, {"a.py": "x = 1\n", "new.py": ""})
    assert diffcover_cmd.changed_python(Config(repo=tmp_path), "main") == ["a.py", "b.py", "new.py"]


def test_changed_python_with_an_unknown_base_is_a_tool_error(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    with pytest.raises(ToolError, match="merge-base"):
        diffcover_cmd.changed_python(Config(repo=tmp_path), "nope")


def test_changed_measured_files_no_test_names_are_listed_and_exit_1(fake, monkeypatch, capsys):
    """Measured changed files that no test names are said, not passed as covered: no test runs them by name."""
    _write(fake["config"].repo, {"dataforge/x.py": "", "tests/test_y.py": ""})
    monkeypatch.setattr(diffcover_cmd, "changed_python", lambda config, ref: ["dataforge/x.py"])
    assert diffcover_cmd.main(fake["config"], "main", changed=True) == 1
    assert fake["calls"] == []
    assert capsys.readouterr().out.splitlines()[1:] == ["dataforge/x.py"]


def test_changed_reaching_too_many_tests_is_a_tool_error_and_runs_nothing(fake, monkeypatch):
    _write(fake["config"].repo, {"dataforge/__init__.py": "", "dataforge/x.py": "", **{
        f"tests/test_{i}.py": "import dataforge.x\n" for i in range(diffcover_cmd.CHANGED_TESTS + 1)}})
    monkeypatch.setattr(diffcover_cmd, "changed_python", lambda config, ref: ["dataforge/x.py"])
    with pytest.raises(ToolError, match=f"reaches {diffcover_cmd.CHANGED_TESTS + 1} test files"):
        diffcover_cmd.main(fake["config"], "main", changed=True)
    assert fake["calls"] == []


def test_changed_tests_past_their_time_are_a_tool_error(fake, monkeypatch):
    _write(fake["config"].repo, {"dataforge/__init__.py": "", "dataforge/x.py": "", "tests/test_x.py": "import dataforge.x\n"})
    monkeypatch.setattr(diffcover_cmd, "changed_python", lambda config, ref: ["dataforge/x.py"])

    def slow(cmd, **kwargs):
        assert 0 < kwargs["timeout"] <= diffcover_cmd.CHANGED_SECONDS
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
    monkeypatch.setattr(diffcover_cmd.subprocess, "run", slow)
    with pytest.raises(ToolError, match="did not end within"):
        diffcover_cmd.main(fake["config"], "main", changed=True)


@pytest.mark.parametrize(("argv", "changed"), [(["diff-cover", "--changed"], True), (["diff-cover"], False)])
def test_the_cli_hands_changed_to_diff_cover(monkeypatch, argv, changed):
    """pr_open.py runs `cli.py diff-cover --changed`: without the option there, every push would say "could not judge"."""
    seen = {}
    monkeypatch.setattr(diffcover_cmd, "main", lambda config, **options: seen.update(options) or 0)
    monkeypatch.chdir(Path(__file__).resolve().parents[1])
    assert cli.main(argv) == 0
    assert seen == {"compare_branch": "origin/main", "changed": changed}
