"""`diff-cover`: changed lines that no test runs, before a PR (df-ahua.7).

Runs each suite as CI does, each in its own pytest process: the engine tests (tests-shard), and the
tests of each workspace that has its own pytest.ini (tests-getfinance; df-xkhx.3: a workspace's `tests`
package cannot share a process with the engine's). Each measures branch coverage of dataforge/ and
ninho/ (df-0gtj.1); the engine's also of the repo's scripts/ (df-0gtj.2), a workspace's of its own. Then diff-cover on the change against a
branch, over all their reports (default origin/main; committed, staged and unstaged edits, and new files not yet added; df-7y38o): a line
is listed only when every report that measures it says it was not run, so measuring a folder in
more than one suite adds no false finding.
Exit 0 every changed line and branch is covered, 1 some are not (listed), 2 the tests failed or a
tool broke. SonarQube Cloud judges the same on the PR; this is the local, earlier answer.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))  # scripts/: finance_workspace

import finance_workspace as workspaces  # where the workspaces are: every folder under workspaces/, and the finance one
from common import Config, ToolError

ENGINE_TESTS = ["tests", "-m", "not integration", "--ignore-glob=tests/test_gui_*", "-q"]
PRODUCT = ["dataforge", "ninho"]  # what CI measures: the finance workspace's tests also reach ninho/financas/
TOOLING = "scripts"  # the repo's own tools, which the engine tests run (df-0gtj.2)
WORKSPACE_INI = "pytest.ini"   # in a workspace's folder (workspaces.folders): it has its own suite
BELOW = "Coverage is below"  # diff-cover's message when --fail-under is not met; any other exit 1 is an error


def _run(cmd: list[str], config: Config, env: dict[str, str]) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, cwd=config.repo, env=env, capture_output=True, text=True, check=False)
    except OSError as exc:
        raise ToolError(f"cannot run {cmd[0]}: {exc}") from exc


def suites(config: Config) -> list[tuple[str, list[str], list[str]]]:
    """(name, pytest arguments, coverage sources) of each suite: the engine's, then each workspace's."""
    return [("engine", ENGINE_TESTS, [*PRODUCT, TOOLING])] + [
        (ws, [ws, "-m", "not integration", "-q"], [f"{ws}/scripts", *PRODUCT])
        for ws in workspaces.folders(config.repo) if (config.repo / ws / WORKSPACE_INI).is_file()]


def main(config: Config, compare_branch: str) -> int:
    with tempfile.TemporaryDirectory(prefix="testloop-") as tmp:
        reports = []
        for i, (name, args, sources) in enumerate(suites(config)):
            xml = Path(tmp) / f"coverage-{i}.xml"
            # The coverage data stays in tmp, so a .coverage the developer keeps is not overwritten.
            env = {**os.environ, **config.env, "COVERAGE_FILE": str(Path(tmp) / f".coverage-{i}")}
            tests = _run([
                config.python, "-m", "pytest", *config.pytest_args, *args,
                *(f"--cov={source}" for source in sources), "--cov-branch", f"--cov-report=xml:{xml}",
            ], config, env)
            if tests.returncode != 0 or not xml.is_file():
                raise ToolError(f"{name} tests failed (pytest exit {tests.returncode}):\n{(tests.stdout + tests.stderr)[-2000:]}")
            reports.append(str(xml))
        diff = _run([
            config.python, "-m", "diff_cover.diff_cover_tool", *reports, f"--compare-branch={compare_branch}",
            "--branch-coverage", "--fail-under=100", "--include-untracked",
        ], config, env)
    print(diff.stdout, end="")
    print(diff.stderr, end="", file=sys.stderr)
    if diff.returncode == 0:
        return 0
    if diff.returncode == 1 and BELOW in diff.stderr:
        return 1
    raise ToolError(f"diff-cover exited {diff.returncode}")
