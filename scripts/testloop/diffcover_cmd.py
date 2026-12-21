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
files that the change touched or that name a changed Python file (`references`), and a suite with none
is not run. A change with no Python file under what the suites measure runs nothing (exit 0); one whose
measured files no test names lists them (exit 1); one that reaches more
than CHANGED_TESTS test files, or whose tests run past CHANGED_SECONDS, is a tool error (exit 2): that is
the full run's work, CI's. A suite that runs reports every file it measures, run or not, so a changed line
run only by a test that does not name its file is listed as uncovered: quicker than the full run, and it
may list more.
"""

import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))  # scripts/: finance_workspace

import finance_workspace as workspaces  # where the workspaces are: every folder under workspaces/, and the finance one
from common import Config, ToolError

ENGINE_TESTS = ["tests", "-m", "not integration", "--ignore-glob=tests/test_gui_*", "-q"]
PRODUCT = ["dataforge", "ninho"]  # what CI measures: the finance workspace's tests also reach ninho/financas/
TOOLING = "scripts"  # the repo's own tools, which the engine tests run (df-0gtj.2)
WORKSPACE_INI = "pytest.ini"   # in a workspace's folder (workspaces.folders): it has its own suite
INIT = "__init__.py"
CHANGED_TESTS = 40  # --changed: past this many test files the quick answer is a full run (dataforge/__init__.py: 90)
CHANGED_SECONDS = 90  # --changed: its tests end within this (pr_open.py runs it before its push and its PR)
BELOW = "Coverage is below"  # diff-cover's message when --fail-under is not met; any other exit 1 is an error


def _run(cmd: list[str], config: Config, env: dict[str, str], timeout: float | None = None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, cwd=config.repo, env=env, capture_output=True, text=True, check=False, timeout=timeout)
    except OSError as exc:
        raise ToolError(f"cannot run {cmd[0]}: {exc}") from exc
    except subprocess.TimeoutExpired as exc:
        raise ToolError(f"{' '.join(cmd[:3])} did not end within {CHANGED_SECONDS} s: run cli.py diff-cover in full") from exc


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
    """A regex of how a test names the file `rel`.
    - In a package (its folder has an __init__.py): its dotted name (`a.b.c`, or `c` imported from `a.b`;
      an __init__.py is its package's), from the root of its workspace for a file in one (whose tests
      import `tests.x`), and without the leading `scripts.` for a package under scripts/ (on sys.path).
    - Else a script, which tests import by its bare name after putting its folder on sys.path: that name
      in an import (`import name`, `from name import`), or quoted (`run_script("layer", "name")`).
    - Either one, as `<name>.py`: a test that loads it by its path."""
    path = Path(rel)
    inside = workspaces.split(rel)
    local = Path(inside[1]) if inside else path
    parts = list(local.parent.parts if path.name == INIT else local.with_suffix("").parts)
    name = re.escape(parts[-1])
    forms = [rf"\b{name}\.py\b"] if path.name != INIT else []
    if not (repo / path.parent / INIT).is_file():
        return "|".join([rf"^[ \t]*(?:from[ \t]+{name}[ \t]+import|import[ \t]+(?:\w+[ \t]*,[ \t]*)*{name}\b(?!\.))",
                         rf"[\"']{name}[\"']", *forms])
    for dotted in (parts, parts[1:]) if parts[0] == TOOLING and len(parts) > 1 else (parts,):
        full, package = (r"\.".join(map(re.escape, names)) for names in (dotted, dotted[:-1]))
        forms += [rf"\b{full}\b", rf"^[ \t]*from[ \t]+{package}[ \t]+import\b.*\b{name}\b"] if package else [rf"\b{full}\b"]
    return "|".join(forms)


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


def named_suites(config: Config, changed: list[str]) -> list[tuple[str, list[str], list[str], list[str]]]:
    """(name, named tests, other pytest arguments, coverage sources) of each suite with a named test."""
    picked = [(name, named_tests(config.repo, folder, changed), options, sources)
              for name, (folder, *options), sources in suites(config)]
    return [suite for suite in picked if suite[1]]


def _changed_suites(config: Config, compare_branch: str) -> tuple[list[tuple[str, list[str], list[str]]], str]:
    """The suites --changed runs, or why it runs none (said, with an exit 0 when nothing measured changed)."""
    files = changed_python(config, compare_branch)
    sources = {source for _, _, measured in suites(config) for source in measured}
    measured = [f for f in files if any(f.startswith(f"{source}/") for source in sources)]
    if not measured:
        return [], ""
    picked = named_suites(config, files)
    if (count := sum(len(tests) for _, tests, _, _ in picked)) > CHANGED_TESTS:
        raise ToolError(f"the change reaches {count} test files, over {CHANGED_TESTS}: run cli.py diff-cover "
                        "in full, or read Sonar's gate on the PR")
    if not picked:
        return [], ("no test names these changed files (whether a test runs them anyway, cli.py diff-cover in full "
                    "says):\n" + "\n".join(measured))
    return [(name, [*tests, *options], sources) for name, tests, options, sources in picked], ""


def main(config: Config, compare_branch: str, changed: bool = False) -> int:
    chosen, untested, deadline = suites(config), "", None
    if changed:
        chosen, untested = _changed_suites(config, compare_branch)
        deadline = time.monotonic() + CHANGED_SECONDS
    if not chosen:
        print(untested or "diff-cover: no Python file the suites measure changed: nothing to run.")
        return 1 if untested else 0
    # A process a test left running still writes its coverage data here while the folder is removed (df-lk5xw).
    with tempfile.TemporaryDirectory(prefix="testloop-", ignore_cleanup_errors=True) as tmp:
        reports = []
        for i, (name, args, sources) in enumerate(chosen):
            xml = Path(tmp) / f"coverage-{i}.xml"
            # The coverage data stays in tmp, so a .coverage the developer keeps is not overwritten.
            env = {**os.environ, **config.env, "COVERAGE_FILE": str(Path(tmp) / f".coverage-{i}")}
            tests = _run([
                config.python, "-m", "pytest", *config.pytest_args, *args,
                *(f"--cov={source}" for source in sources), "--cov-branch", f"--cov-report=xml:{xml}",
            ], config, env, timeout=None if deadline is None else max(1.0, deadline - time.monotonic()))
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
