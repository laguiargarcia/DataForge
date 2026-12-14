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

With --changed (what scripts/dev/pr_open.py runs before a push; df-1rwtd) each suite runs only its test
files that the change touched or that name a changed Python file (`references`): a module of a package
by its dotted name, a script by its bare name in an import or as `<name>.py` (loaded by its path).
A suite with none is not run, and a change with no Python file under what the suites measure runs
nothing. A line run only by a test that does not name its file is listed as uncovered: the answer is
quicker than the full run and may list more.
"""

import os
import re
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
INIT = "__init__.py"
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


def changed_python(config: Config, compare_branch: str) -> list[str]:
    """The Python files the change holds against the merge base with `compare_branch`, as diff-cover
    reads it: committed, staged and unstaged edits, and new files not yet added; deleted ones left out."""
    base = _run(["git", "merge-base", compare_branch, "HEAD"], config, dict(os.environ))
    if base.returncode != 0:
        raise ToolError(f"git merge-base {compare_branch} HEAD failed: {base.stderr.strip()}")
    edited = _run(["git", "diff", "--name-only", base.stdout.strip()], config, dict(os.environ)).stdout
    added = _run(["git", "ls-files", "--others", "--exclude-standard"], config, dict(os.environ)).stdout
    return sorted({f for f in (edited + added).splitlines() if f.endswith(".py") and (config.repo / f).is_file()})


def references(repo: Path, rel: str) -> str:
    """A regex of how a test names the file `rel`. In a package (its folder has an __init__.py): its dotted
    name (`a.b.c`, or `c` imported from `a.b`; an __init__.py is its package). Else a script, which tests
    import by its bare name after putting its folder on sys.path, or load by its path: that name on an
    import line (`import name`, `from name import`), or `<name>.py`."""
    path = Path(rel)
    parts = list(path.parent.parts if path.name == INIT else path.with_suffix("").parts)
    name = re.escape(parts[-1])
    if (repo / path.parent / INIT).is_file():
        dotted, package = (r"\.".join(map(re.escape, names)) for names in (parts, parts[:-1]))
        return rf"\b{dotted}\b|^[ \t]*from[ \t]+{package}[ \t]+import\b.*\b{name}\b"
    return rf"^[ \t]*(?:from[ \t]+{name}[ \t]+import|import[ \t]+(?:\w+[ \t]*,[ \t]*)*{name}\b(?!\.))|\b{name}\.py\b"


def named_tests(repo: Path, folder: str, changed: list[str]) -> list[str]:
    """The test files under `folder` (not the GUI ones, which the engine suite leaves out) that are in
    `changed` or name one of its files (`references`)."""
    named = re.compile("|".join(f"(?:{references(repo, f)})" for f in changed), re.MULTILINE)
    found = []
    for test in sorted((repo / folder).rglob("test_*.py")):
        rel = test.relative_to(repo).as_posix()
        if not test.name.startswith("test_gui_") and (rel in changed or named.search(test.read_text(encoding="utf-8"))):
            found.append(rel)
    return found


def _chosen(config: Config, compare_branch: str, changed: bool) -> list[tuple[str, list[str], list[str]]]:
    """The suites to run: all of them, or with `changed` each one on its named tests only."""
    if not changed:
        return suites(config)
    files = changed_python(config, compare_branch)
    chosen = []
    for name, (folder, *options), sources in suites(config):
        tests = named_tests(config.repo, folder, files) if any(
            f.startswith(f"{source}/") for f in files for source in sources) else []
        if tests:
            chosen.append((name, [*tests, *options], sources))
    return chosen


def main(config: Config, compare_branch: str, changed: bool = False) -> int:
    chosen = _chosen(config, compare_branch, changed)
    if not chosen:
        print("diff-cover: no test names a changed Python file that the suites measure: nothing to run.")
        return 0
    with tempfile.TemporaryDirectory(prefix="testloop-") as tmp:
        reports = []
        for i, (name, args, sources) in enumerate(chosen):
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
