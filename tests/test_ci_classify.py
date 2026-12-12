"""scripts/ci_classify.py: a pull request that touches only docs is docs-only, anything else is not (df-n8ac.53)."""
import ast
import importlib.util
import re
import shutil
import subprocess
import sys
from pathlib import Path, PurePosixPath

import pytest

from dataforge import yamlio
from scripts import finance_workspace

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "ci_classify.py"
WS = finance_workspace.FOLDER
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="builds a throwaway git repo")
# What the base branch holds before each PR.
BASE = {"README.md": "x\n", "docs/a.md": "a\n", "dataforge/m.py": "x = 1\n", "scripts/tool.py": "y = 1\n"}


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "init.defaultBranch=main",
                    *args], cwd=repo, check=True, capture_output=True)


def _write(repo: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def _repo(tmp_path: Path, change) -> Path:
    """A repo whose branch `pr`, checked out, is main plus `change(repo)`, committed."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _write(repo, BASE)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base")
    _git(repo, "checkout", "-qb", "pr")
    change(repo)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "pr", "--allow-empty")
    return repo


def _run(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=repo, capture_output=True, text=True, check=False)


# A PR into the repository's default branch, the only kind that may be docs-only.
INTO_MAIN = ("--base-branch", "main", "--default-branch", "main")


def _classify(repo: Path, event: str = "pull_request", *branches: str) -> str:
    proc = _run(repo, "--event", event, "--base-ref", "main", *(branches or INTO_MAIN))
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


def _answer(repo: Path, key: str, event: str = "pull_request", *branches: str) -> str:
    return dict(line.split("=") for line in _classify(repo, event, *branches).split())[key]


def _adds(files: dict[str, str]):
    return lambda repo: _write(repo, files)


@needs_git
@pytest.mark.parametrize(("change", "expected"), [
    pytest.param(_adds({"docs/a.md": "b\n", "docs/sub/new.md": "n\n"}), "true", id="only-docs"),
    pytest.param(_adds({"arquitetura/modelo.json": "{}\n", "arquitetura/hoje.c4": "x\n"}), "true", id="only-arquitetura"),
    pytest.param(_adds({"README.md": "y\n"}), "true", id="readme-at-the-root"),
    pytest.param(_adds({"ninho/identidade/README.md": "y\n", "docs/a.md": "b\n"}), "true", id="md-in-a-product-folder"),
    # scripts/ and tests/ hold code and what tests read: a .md there may be a test's input.
    pytest.param(_adds({"scripts/tool/notes.md": "p\n"}), "false", id="md-under-scripts"),
    pytest.param(_adds({"tests/fixture.md": "p\n"}), "false", id="md-under-tests"),
    pytest.param(_adds({f"{WS}/tests/notes.md": "p\n"}), "false", id="md-under-a-nested-tests"),
    pytest.param(_adds({"dataforge/deploy/notes.md": "p\n"}), "false", id="md-in-the-installed-package"),   # df-n8ac.69
    pytest.param(_adds({f"{WS}/README.md": "p\n"}), "true", id="md-in-a-workspace"),
    pytest.param(lambda repo: (repo / "docs" / "tool.md").symlink_to("../scripts/tool.py"), "false", id="a-link-in-docs-to-code",
                 marks=pytest.mark.skipif(sys.platform == "win32", reason="making a symbolic link needs a privilege on Windows")),
    pytest.param(_adds({"docs/a.md": "b\n", "dataforge/m.py": "x = 2\n"}), "false", id="docs-and-a-py"),
    pytest.param(_adds({"docs.py": "x\n"}), "false", id="a-file-named-like-the-folder"),
    pytest.param(lambda repo: (repo / "docs" / "a.md").unlink(), "true", id="a-deleted-doc"),
    pytest.param(lambda repo: (repo / "dataforge" / "m.py").unlink(), "false", id="a-deleted-py"),
    pytest.param(lambda repo: _git(repo, "mv", "docs/a.md", "docs/b.md"), "true", id="a-doc-renamed-in-docs"),
    pytest.param(lambda repo: _git(repo, "mv", "scripts/tool.py", "docs/tool.py"), "false", id="code-renamed-into-docs"),
    pytest.param(lambda repo: _git(repo, "mv", "docs/a.md", "scripts/a.md"), "false", id="a-doc-renamed-into-scripts"),
    pytest.param(lambda repo: None, "false", id="no-changed-file"),
])
def test_a_pull_request_is_docs_only_when_every_changed_path_is_a_doc(tmp_path, change, expected):
    assert _answer(_repo(tmp_path, change), "docs_only") == expected


@needs_git
@pytest.mark.parametrize("event", ["push", "workflow_dispatch", "pull_request_target", "merge_group"])
def test_an_event_that_is_not_a_pull_request_is_never_docs_only(tmp_path, event):
    repo = _repo(tmp_path, _adds({"docs/a.md": "b\n"}))
    assert _answer(repo, "docs_only", event) == "false"
    proc = _run(repo, "--event", event)
    assert (proc.returncode, proc.stdout) == (0, "docs_only=false\ntestloop=true\ngetfinance=true\ngui=true\nsmoke=true\nandroid=true\nmotor=true\n")


@needs_git
@pytest.mark.parametrize("branches", [
    pytest.param(("--base-branch", "feat/a", "--default-branch", "main"), id="into-a-feature-branch"),
    pytest.param(("--base-branch", "main", "--default-branch", "trunk"), id="into-main-that-is-not-the-default"),
    pytest.param(("--base-branch", "", "--default-branch", ""), id="both-empty"),
    pytest.param(("--default-branch", "main"), id="no-base-branch"),
    pytest.param(("--base-branch", "main"), id="no-default-branch"),
])
def test_a_pull_request_into_another_branch_is_never_docs_only(tmp_path, branches):
    """The required checks sit on the head commit and changing a PR's base starts no new run: a
    docs-only PR stacked on a feature branch and retargeted to main would carry that branch's code in
    on checks that never ran it."""
    assert _answer(_repo(tmp_path, _adds({"docs/a.md": "b\n"})), "docs_only", "pull_request", *branches) == "false"


@needs_git
@pytest.mark.parametrize(("change", "expected"), [
    pytest.param(_adds({"scripts/testloop/new.py": "x\n"}), "true", id="under-scripts-testloop"),
    pytest.param(_adds({"testloop.toml": "x\n"}), "true", id="testloop-toml"),
    pytest.param(_adds({"tests/test_testloop.py": "x\n"}), "true", id="test-testloop"),
    pytest.param(_adds({"tests/test_testloop_gate.py": "x\n"}), "true", id="test-testloop-star"),
    pytest.param(_adds({"tests/conftest.py": "x\n"}), "true", id="tests-conftest"),
    pytest.param(_adds({"uv.lock": "x\n"}), "true", id="uv-lock"),
    pytest.param(_adds({"pyproject.toml": "x\n"}), "true", id="pyproject"),
    pytest.param(_adds({".python-version": "3.14\n"}), "true", id="python-version"),
    pytest.param(_adds({".github/workflows/ci.yml": "x\n"}), "true", id="ci-yml"),
    pytest.param(lambda repo: (repo / "scripts" / "tool.py").unlink() or _write(repo, {"uv.lock": "x\n"}), "true", id="code-and-lock"),
    pytest.param(lambda repo: ((repo / "scripts" / "testloop").mkdir(), _git(repo, "mv", "scripts/tool.py", "scripts/testloop/tool.py")), "true", id="renamed-into-testloop"),
    pytest.param(_adds({"dataforge/m.py": "x = 2\n"}), "false", id="plain-code"),
    pytest.param(_adds({"docs/a.md": "b\n"}), "false", id="docs"),
    pytest.param(_adds({"scripts/testloops.py": "x\n"}), "false", id="a-name-that-only-starts-like-the-folder"),
    pytest.param(_adds({"testloop.toml.bak": "x\n"}), "false", id="a-name-that-only-starts-like-the-file"),
    pytest.param(_adds({"tests/test_testlo.py": "x\n"}), "false", id="another-test"),
    pytest.param(_adds({"workspaces/G/tests/conftest.py": "x\n"}), "false", id="another-conftest"),
    pytest.param(_adds({".github/workflows/other.yml": "x\n"}), "false", id="another-workflow"),
    pytest.param(_adds({"workspaces/G/uv.lock": "x\n", "sub/pyproject.toml": "x\n"}), "false", id="the-same-name-deeper"),
    pytest.param(lambda repo: None, "true", id="no-changed-file"),
])
def test_testloop_is_true_when_the_diff_touches_the_mutation_tool_or_its_environment(tmp_path, change, expected):
    assert _answer(_repo(tmp_path, change), "testloop") == expected


@needs_git
@pytest.mark.parametrize("event", ["push", "workflow_dispatch", "pull_request_target", "merge_group"])
def test_testloop_is_true_on_an_event_that_is_not_a_pull_request(tmp_path, event):
    assert _answer(_repo(tmp_path, _adds({"dataforge/m.py": "x = 2\n"})), "testloop", event) == "true"


@needs_git
@pytest.mark.parametrize("branches", [
    pytest.param(("--base-branch", "feat/a", "--default-branch", "main"), id="into-a-feature-branch"),
    pytest.param(("--base-branch", "", "--default-branch", ""), id="both-empty"),
])
def test_testloop_is_true_on_a_pull_request_into_another_branch(tmp_path, branches):
    repo = _repo(tmp_path, _adds({"dataforge/m.py": "x = 2\n"}))
    assert _answer(repo, "testloop", "pull_request", *branches) == "true"


def test_a_pull_request_without_a_base_ref_is_refused(tmp_path):
    proc = _run(tmp_path, "--event", "pull_request")
    assert proc.returncode == 2
    assert proc.stdout == ""


@needs_git
@pytest.mark.parametrize("ref", ["-p", "--output=x", "main..HEAD;x", "no-such-branch"])
def test_a_base_ref_git_cannot_read_fails_and_prints_no_answer(tmp_path, ref):
    """A failed classify leaves docs_only empty, so every job runs (ci.yml)."""
    proc = _run(_repo(tmp_path, _adds({"docs/a.md": "b\n"})), "--event", "pull_request", f"--base-ref={ref}", *INTO_MAIN)
    assert proc.returncode == 1
    assert proc.stdout == ""


@needs_git
@pytest.mark.parametrize(("change", "expected"), [
    pytest.param(_adds({f"{WS}/scripts/a.py": "x\n"}), "true", id="workspace-script"),
    pytest.param(_adds({f"{WS}/tests/test_a.py": "x\n"}), "true", id="workspace-test"),
    pytest.param(_adds({f"{WS}/jobs/j.yaml": "x\n"}), "true", id="workspace-job"),
    pytest.param(_adds({"dataforge/m.py": "x = 2\n"}), "true", id="engine"),
    pytest.param(_adds({"dataforge/testing.py": "x\n"}), "true", id="test-plugin"),
    pytest.param(_adds({"tests/crash_sweep.py": "x\n"}), "true", id="crash-sweep-helper"),
    pytest.param(_adds({"tests/__init__.py": "x\n"}), "true", id="tests-package"),
    # The crash sweep's child imports the scenarios by their dotted name, running each package above the folder.
    pytest.param(_adds({"ninho/__init__.py": "x\n"}), "true", id="ninho-package"),
    pytest.param(_adds({"ninho/financas/__init__.py": "x\n"}), "true", id="financas-package"),
    pytest.param(_adds({"ninho/financas/regras/edicao.py": "x\n"}), "true", id="a-rule-the-pipeline-imports"),
    pytest.param(_adds({"ninho/financas/publicadas/__init__.py": "x\n"}), "true", id="the-published-list"),
    pytest.param(_adds({"uv.lock": "x\n"}), "true", id="uv-lock"),
    pytest.param(_adds({"pyproject.toml": "x\n"}), "true", id="pyproject"),
    pytest.param(_adds({".python-version": "3.14\n"}), "true", id="python-version"),
    pytest.param(_adds({".github/workflows/ci.yml": "x\n"}), "true", id="ci-yml"),
    pytest.param(_adds({".github/actions/a/action.yml": "x\n"}), "true", id="an-action"),
    pytest.param(_adds({"docs/a.md": "b\n", "scripts/tool.py": "z = 2\n", "dataforge/m.py": "x = 2\n"}), "true", id="one-listed-among-others"),
    pytest.param(lambda repo: (repo / "dataforge" / "m.py").unlink(), "true", id="a-deleted-engine-file"),
    pytest.param(lambda repo: ((repo / "dataforge").mkdir(exist_ok=True), _git(repo, "mv", "scripts/tool.py", "dataforge/tool.py")), "true", id="renamed-into-the-engine"),
    pytest.param(lambda repo: _git(repo, "mv", "dataforge/m.py", "scripts/m.py"), "true", id="renamed-out-of-the-engine"),
    pytest.param(_adds({"scripts/other.py": "x\n"}), "false", id="another-script"),
    pytest.param(_adds({"tests/test_a.py": "x\n"}), "false", id="an-engine-test"),
    pytest.param(_adds({"tests/crash_sweep_other.py": "x\n"}), "false", id="a-name-that-only-starts-like-the-helper"),
    pytest.param(_adds({"tests/__init__.pyi": "x\n"}), "false", id="a-name-that-only-starts-like-the-package-file"),
    pytest.param(_adds({"tests/sub/__init__.py": "x\n"}), "false", id="an-init-deeper"),
    pytest.param(_adds({"ninho/telas/a.js": "x\n"}), "false", id="ninho"),
    pytest.param(_adds({"ninho/lista/__init__.py": "x\n"}), "false", id="another-ninho-package"),
    pytest.param(_adds({"docs/a.md": "b\n"}), "false", id="docs"),
    pytest.param(_adds({"workspaces/Other/a.py": "x\n"}), "false", id="another-workspace"),
    pytest.param(_adds({f"{WS}X/a.py": "x\n"}), "false", id="a-name-that-only-starts-like-the-workspace"),
    pytest.param(_adds({"ninho/financas/rotas.py": "x\n"}), "false", id="the-finance-routes"),
    pytest.param(_adds({"dataforge.py": "x\n"}), "false", id="a-name-that-only-starts-like-the-engine"),
    pytest.param(_adds({".githubx/a": "x\n"}), "false", id="a-name-that-only-starts-like-github"),
    pytest.param(_adds({"sub/uv.lock": "x\n"}), "false", id="the-same-name-deeper"),
    pytest.param(lambda repo: None, "true", id="no-changed-file"),
])
def test_getfinance_is_true_when_the_diff_touches_what_the_workspace_suite_depends_on(tmp_path, change, expected):
    assert _answer(_repo(tmp_path, change), "getfinance") == expected


@needs_git
@pytest.mark.parametrize("event", ["push", "workflow_dispatch", "pull_request_target", "merge_group"])
def test_getfinance_is_true_on_an_event_that_is_not_a_pull_request(tmp_path, event):
    assert _answer(_repo(tmp_path, _adds({"docs/a.md": "b\n"})), "getfinance", event) == "true"


@needs_git
@pytest.mark.parametrize("branches", [
    pytest.param(("--base-branch", "feat/a", "--default-branch", "main"), id="into-a-feature-branch"),
    pytest.param(("--base-branch", "", "--default-branch", ""), id="both-empty"),
])
def test_getfinance_is_true_on_a_pull_request_into_another_branch(tmp_path, branches):
    repo = _repo(tmp_path, _adds({"docs/a.md": "b\n"}))
    assert _answer(repo, "getfinance", "pull_request", *branches) == "true"


def _classifier():
    spec = importlib.util.spec_from_file_location("ci_classify", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Leaving(ast.NodeVisitor):
    """The paths one Python file builds from `Path(__file__)` (and `ROOT`, the folder `inside`:
    tests/_delta_util.py's name for the workspace folder) with .parent, .parents[k], .with_name("x")
    and `/ "literal"`, as repo paths. With `inside`, a path under it is not reported. A path no step
    of which can be read (a name, a call) is not followed: this sees what it can resolve and nothing
    else."""

    def __init__(self, file: Path, inside: Path | None):
        self.file, self.inside, self.found = file, inside, []

    def resolve(self, node):
        got = None
        match node:
            case ast.Name(id="__file__"):
                got = self.file
            case ast.Name(id="ROOT") | ast.Attribute(attr="ROOT"):
                got = self.inside
            case ast.Call(func=ast.Name(id="Path"), args=[arg]):
                got = self.resolve(arg)
            case ast.Call(func=ast.Attribute(attr="resolve", value=base), args=[]):
                got = self.resolve(base)
            case ast.Call(func=ast.Attribute(attr="with_name", value=base), args=[ast.Constant(value=str() as name)]):
                got = self.resolve(base)
                got = got and got.with_name(name)
            case ast.Attribute(attr="parent", value=base):
                got = self.resolve(base)
                got = got and got.parent
            case ast.Subscript(value=ast.Attribute(attr="parents", value=base), slice=ast.Constant(value=int() as k)):
                got = self.resolve(base)
                got = got and got.parents[k]
            case ast.BinOp(op=ast.Div(), left=left, right=ast.Constant(value=str() as part)):
                got = self.resolve(left)
                got = got and got / part
        return got

    def visit(self, node):
        got = self.resolve(node)
        if got is None:
            self.generic_visit(node)
        elif self.inside is None or (got != self.inside and self.inside not in got.parents):
            self.found.append(got)


def _imported(tree: ast.AST) -> list[str]:
    """The module names a file imports, and those it names in `pytest_plugins = [...]`."""
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and not node.level:
            # `from tests import live_api` may name a module: each name is tried as one too.
            names += [node.module or "", *[f"{node.module}.{a.name}" for a in node.names if node.module]]
        elif isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "pytest_plugins" for t in node.targets):
            names += [c.value for c in ast.walk(node.value) if isinstance(c, ast.Constant) and isinstance(c.value, str)]
    return names


def _repo_path(root: Path, rel: str, name: str, packages: tuple[str, ...]) -> str | None:
    """The repo path a module name reaches: a folder of `packages` ("dataforge/"), for ninho the file
    of the module ("ninho/financas/regras/edicao.py", or its package's __init__.py), which is read in
    turn, a file of the root `tests` package ("tests/live_api.py"), or a file beside the importing one
    (a bare name on sys.path); None for the standard library, the installed packages and a name of
    ninho that is no module (`from ninho.x import a_function` tries `ninho.x.a_function` too)."""
    parts = name.split(".")
    if parts[0] == "tests" and "tests" in packages:
        return f"tests/{parts[1]}.py" if len(parts) > 1 else "tests/__init__.py"
    if parts[0] == "ninho" and "ninho" in packages:
        base = root.joinpath(*parts)
        found = next((p for p in (base.with_suffix(".py"), base / "__init__.py") if p.is_file()), None)
        return found and found.relative_to(root).as_posix()
    if parts[0] in packages:
        return f"{parts[0]}/"
    beside = (root / rel).parent / f"{parts[0]}.py"
    return beside.relative_to(root).as_posix() if beside.exists() else None


def _reached_from(root: Path, start: list[str], inside: Path | None, packages: tuple[str, ...]) -> set[str]:
    """Every repo path (relative, POSIX form, as the list is written) that the tracked Python files
    `start` reach, and the files of `tests/` they reach in turn, by import or by a path built from
    `Path(__file__)`; the files themselves are reached. With `inside`, paths under it are left out."""
    reached, queue = set(), list(start)
    while queue:
        rel = queue.pop()
        if rel in reached:
            continue
        reached.add(rel)
        tree = ast.parse((root / rel).read_text(encoding="utf-8"))
        walker = _Leaving(root / rel, inside)
        walker.visit(tree)
        # as_posix: the list is written as git names paths, with '/', on Windows too.
        found = {path.relative_to(root).as_posix() for path in walker.found if path != root}
        found |= {path for name in _imported(tree) if (path := _repo_path(root, rel, name, packages))}
        reached |= {path for path in found if not path.endswith(".py")}
        queue += [path for path in found if path.endswith(".py") and (root / path).is_file()]
    return reached


def _tracked(root: Path, *pathspecs: str) -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z", "--", *pathspecs], cwd=root, capture_output=True, text=True, check=True).stdout
    return [rel for rel in out.split("\0") if rel.endswith(".py")]


def _leaves_the_workspace(root: Path) -> set[str]:
    """The repo paths, relative to the repo root, that the workspace's tracked Python files reach
    above their own folder, plus the repo's own packages they import."""
    return _reached_from(root, _tracked(root, WS), root / WS, ("dataforge", "ninho"))


@needs_git
def test_the_getfinance_paths_cover_what_the_workspace_reaches_above_its_folder():
    """df-n8ac.60.1: a file of the repo that a workspace test loads by path or imports is a path of the
    suite's inputs. Not seen: a path built from a name or a call, a string in a subprocess command, and
    the workspace's own `tests` package, which it shares with nobody (the root `tests` package is the
    engine's and is reached only by path, through the files this reads)."""
    classifier = _classifier()
    root = Path(__file__).resolve().parents[1]
    reached = _leaves_the_workspace(root)
    assert {"tests/crash_sweep.py", "dataforge/"} <= reached, "the walker has lost its sight"
    assert [path for path in sorted(reached) if not classifier.is_listed(path, classifier.GETFINANCE_PATHS)] == []


def test_the_walker_follows_a_module_imported_by_name_from_a_package(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "a.py").write_text("from tests import live_api, not_a_module\n", encoding="utf-8")
    (tmp_path / "tests" / "live_api.py").write_text("import dataforge\n", encoding="utf-8")
    reached = _reached_from(tmp_path, ["tests/a.py"], None, ("dataforge", "tests"))
    assert reached == {"tests/a.py", "tests/live_api.py", "dataforge/"}


GUI_CHANGES = [
    pytest.param(_adds({"dataforge/gui/a.py": "x\n"}), "true", id="gui-module"),
    pytest.param(_adds({"dataforge/api/a.py": "x\n"}), "true", id="api-module"),
    pytest.param(_adds({"dataforge/testing.py": "x\n"}), "true", id="test-plugin"),
    pytest.param(_adds({"tests/test_gui_new.py": "x\n"}), "true", id="a-gui-test"),
    pytest.param(_adds({"tests/gui_contract.py": "x\n"}), "true", id="contract-helper"),
    pytest.param(_adds({"tests/live_api.py": "x\n"}), "true", id="live-api-helper"),
    pytest.param(_adds({"tests/gc_guard_scenario.py": "x\n"}), "true", id="gc-guard-child"),
    pytest.param(_adds({"tests/conftest.py": "x\n"}), "true", id="conftest"),
    pytest.param(_adds({"tests/__init__.py": "x\n"}), "true", id="tests-package"),
    pytest.param(_adds({"uv.lock": "x\n"}), "true", id="uv-lock"),
    pytest.param(_adds({"pyproject.toml": "x\n"}), "true", id="pyproject"),
    pytest.param(_adds({".python-version": "3.14\n"}), "true", id="python-version"),
    pytest.param(_adds({".github/workflows/ci.yml": "x\n"}), "true", id="ci-yml"),
    pytest.param(_adds({".github/actions/qt-libs/action.yml": "x\n"}), "true", id="qt-libs-action"),
    pytest.param(_adds({"docs/a.md": "b\n", "scripts/tool.py": "z = 2\n", "dataforge/m.py": "x = 2\n"}), "true", id="one-listed-among-others"),
    pytest.param(lambda repo: (repo / "dataforge" / "m.py").unlink(), "true", id="a-deleted-engine-file"),
    pytest.param(lambda repo: ((repo / "dataforge").mkdir(exist_ok=True), _git(repo, "mv", "scripts/tool.py", "dataforge/tool.py")), "true", id="renamed-into-the-engine"),
    pytest.param(lambda repo: _git(repo, "mv", "dataforge/m.py", "scripts/m.py"), "true", id="renamed-out-of-the-engine"),
    pytest.param(_adds({"tests/test_a.py": "x\n"}), "false", id="an-engine-test"),
    pytest.param(_adds({"tests/test_guix.py": "x\n"}), "false", id="a-name-that-only-starts-like-the-gui-tests"),
    pytest.param(_adds({"tests/live_api_gate.py": "x\n"}), "false", id="a-name-that-only-starts-like-a-helper"),
    pytest.param(_adds({"tests/sub/conftest.py": "x\n"}), "false", id="a-conftest-deeper"),
    pytest.param(_adds({"scripts/other.py": "x\n"}), "false", id="a-script"),
    pytest.param(_adds({f"{WS}/a.py": "x\n"}), "false", id="the-workspace"),
    pytest.param(_adds({"ninho/telas/a.js": "x\n"}), "false", id="ninho"),
    pytest.param(_adds({"docs/a.md": "b\n"}), "false", id="docs"),
    pytest.param(_adds({"dataforge.py": "x\n"}), "false", id="a-name-that-only-starts-like-the-engine"),
    pytest.param(_adds({".githubx/a": "x\n"}), "false", id="a-name-that-only-starts-like-github"),
    pytest.param(_adds({"sub/uv.lock": "x\n"}), "false", id="the-same-name-deeper"),
    pytest.param(lambda repo: None, "true", id="no-changed-file"),
]


@needs_git
@pytest.mark.parametrize(("change", "expected"), GUI_CHANGES)
def test_gui_is_true_when_the_diff_touches_what_the_gui_tests_depend_on(tmp_path, change, expected):
    assert _answer(_repo(tmp_path, change), "gui") == expected


@needs_git
@pytest.mark.parametrize("event", ["push", "workflow_dispatch", "pull_request_target", "merge_group"])
def test_gui_is_true_on_an_event_that_is_not_a_pull_request(tmp_path, event):
    assert _answer(_repo(tmp_path, _adds({"docs/a.md": "b\n"})), "gui", event) == "true"


@needs_git
@pytest.mark.parametrize("branches", [
    pytest.param(("--base-branch", "feat/a", "--default-branch", "main"), id="into-a-feature-branch"),
    pytest.param(("--base-branch", "", "--default-branch", ""), id="both-empty"),
])
def test_gui_is_true_on_a_pull_request_into_another_branch(tmp_path, branches):
    repo = _repo(tmp_path, _adds({"docs/a.md": "b\n"}))
    assert _answer(repo, "gui", "pull_request", *branches) == "true"


@needs_git
def test_the_gui_paths_cover_what_the_gui_tests_reach():
    """df-n8ac.60.2: every file the twelve tests/test_gui_*.py and their helpers import (by name or
    through `pytest_plugins`) or build a path to from `Path(__file__)`, and the files of `tests/` those
    reach in turn, is a path of the job's inputs. The job's own steps are the workflow and the action
    under .github/, which the list holds whole. Not seen: a path built from a name or a call, and a
    string in a subprocess command or in the text of a script a test writes."""
    classifier = _classifier()
    root = Path(__file__).resolve().parents[1]
    start = _tracked(root, "tests/test_gui_*.py") + ["tests/gui_contract.py", "tests/live_api.py", "tests/conftest.py", "tests/__init__.py"]
    assert len(start) >= 16, "the walker no longer finds the twelve GUI tests"
    reached = _reached_from(root, start, None, ("dataforge", "ninho", "scripts", "tests"))
    assert {"dataforge/", "tests/gc_guard_scenario.py"} <= reached, "the walker has lost its sight"
    assert [path for path in sorted(reached) if not classifier.is_listed(path, classifier.GUI_PATHS)] == []


SMOKE_CHANGES = [
    pytest.param(_adds({"dataforge/gui/a.py": "x\n"}), "true", id="engine"),
    pytest.param(_adds({"ninho/servidor/a.py": "x\n"}), "true", id="ninho-server"),
    pytest.param(_adds({"ninho/telas/src/a.tsx": "x\n"}), "true", id="a-screen"),
    pytest.param(_adds({"ninho/telas/package-lock.json": "x\n"}), "true", id="the-screens-lock"),
    pytest.param(_adds({"ninho/identidade/logo-ninho.svg": "x\n"}), "true", id="the-logo"),
    pytest.param(_adds({"scripts/ci_telas_build.py": "x\n"}), "true", id="build-check"),
    pytest.param(_adds({"scripts/prod/update-prod.ps1": "x\n"}), "true", id="update-prod"),
    pytest.param(_adds({"scripts/prod/start-ninho.ps1": "x\n"}), "true", id="start-ninho"),
    pytest.param(_adds({"scripts/prod/register-ninho-task.ps1": "x\n"}), "true", id="register-ninho-task"),
    pytest.param(_adds({"scripts/prod/deploy.sh": "x\n"}), "true", id="any-file-of-the-prod-folder"),
    pytest.param(_adds({"uv.lock": "x\n"}), "true", id="uv-lock"),
    pytest.param(_adds({"pyproject.toml": "x\n"}), "true", id="pyproject"),
    pytest.param(_adds({".python-version": "3.14\n"}), "true", id="python-version"),
    pytest.param(_adds({".github/workflows/ci.yml": "x\n"}), "true", id="ci-yml"),
    pytest.param(_adds({".github/actions/qt-libs/action.yml": "x\n"}), "true", id="an-action"),
    pytest.param(_adds({"docs/a.md": "b\n", f"{WS}/a.py": "z = 2\n", "ninho/a.py": "x = 2\n"}), "true", id="one-listed-among-others"),
    pytest.param(lambda repo: (repo / "dataforge" / "m.py").unlink(), "true", id="a-deleted-engine-file"),
    pytest.param(lambda repo: ((repo / "ninho").mkdir(exist_ok=True), _git(repo, "mv", "scripts/tool.py", "ninho/tool.py")), "true", id="renamed-into-ninho"),
    pytest.param(lambda repo: _git(repo, "mv", "dataforge/m.py", "scripts/m.py"), "true", id="renamed-out-of-the-engine"),
    pytest.param(_adds({"scripts/production.py": "x\n"}), "false", id="a-name-that-only-starts-like-the-prod-folder"),
    pytest.param(_adds({"scripts/dev/x.sh": "x\n"}), "false", id="another-scripts-folder"),
    pytest.param(_adds({"scripts/other.py": "x\n"}), "false", id="a-script"),
    pytest.param(_adds({"tests/test_a.py": "x\n"}), "false", id="a-test"),
    pytest.param(_adds({"tests/conftest.py": "x\n"}), "false", id="the-conftest"),
    pytest.param(_adds({f"{WS}/a.py": "x\n"}), "false", id="the-workspace"),
    pytest.param(_adds({"workspaces/Other/a.py": "x\n"}), "false", id="another-workspace"),
    pytest.param(_adds({"docs/a.md": "b\n"}), "false", id="docs"),
    pytest.param(_adds({"ninho.py": "x\n"}), "false", id="a-name-that-only-starts-like-ninho"),
    pytest.param(_adds({"ninho/celular/www/casca.js": "x\n"}), "false", id="the-android-shell"),
    pytest.param(_adds({"scripts/ci_telas_build.pyc": "x\n"}), "false", id="a-name-that-only-starts-like-the-build-check"),
    pytest.param(_adds({".githubx/a": "x\n"}), "false", id="a-name-that-only-starts-like-github"),
    pytest.param(_adds({"sub/uv.lock": "x\n"}), "false", id="the-same-name-deeper"),
    pytest.param(lambda repo: None, "true", id="no-changed-file"),
]


@needs_git
@pytest.mark.parametrize(("change", "expected"), SMOKE_CHANGES)
def test_smoke_is_true_when_the_diff_touches_what_the_smoke_installs(tmp_path, change, expected):
    assert _answer(_repo(tmp_path, change), "smoke") == expected


@needs_git
@pytest.mark.parametrize("event", ["push", "workflow_dispatch", "pull_request_target", "merge_group"])
def test_smoke_is_true_on_an_event_that_is_not_a_pull_request(tmp_path, event):
    assert _answer(_repo(tmp_path, _adds({"docs/a.md": "b\n"})), "smoke", event) == "true"


@needs_git
@pytest.mark.parametrize("branches", [
    pytest.param(("--base-branch", "feat/a", "--default-branch", "main"), id="into-a-feature-branch"),
    pytest.param(("--base-branch", "", "--default-branch", ""), id="both-empty"),
])
def test_smoke_is_true_on_a_pull_request_into_another_branch(tmp_path, branches):
    repo = _repo(tmp_path, _adds({"docs/a.md": "b\n"}))
    assert _answer(repo, "smoke", "pull_request", *branches) == "true"


def _cited_paths(root: Path, jobs: dict) -> set[str]:
    """Every word of a `run:`, `working-directory`, `path` or `*-file` value of these jobs' steps (and
    the job's own defaults) that names a tracked path or sits under a tracked top-level folder, without
    the `$GITHUB_WORKSPACE/` prefix (a bare word is one only when it is a tracked file)."""
    tracked = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, text=True, check=True).stdout.split("\0")
    tracked = set(tracked)
    top = {PurePosixPath(rel).parts[0] for rel in tracked if rel}
    values = []
    for job in jobs.values():
        values.append(job.get("defaults", {}).get("run", {}).get("working-directory", ""))
        for step in job["steps"]:
            values += [step.get("run", ""), step.get("working-directory", "")]
            values += [str(v) for k, v in step.get("with", {}).items() if k.endswith(("-file", "path"))]
    found = set()
    for raw in re.split(r"[\s\"'`;|&()]+", "\n".join(map(str, values))):
        word = re.sub(r"^\$(?:env:)?GITHUB_WORKSPACE/", "", raw).rstrip("/")
        parts = PurePosixPath(word).parts
        if "$" not in word and parts[:1] and (word in tracked or len(parts) > 1 and parts[0] in top):
            found.add(PurePosixPath(word).as_posix())
    return found


@needs_git
def test_the_smoke_paths_cover_what_the_two_jobs_cite():
    """df-n8ac.60.3: every repository path the steps of telas-ninho and windows-smoke name in a `run:`, a
    `working-directory`, a `path` or a `*-file` value (a script they run, the folder they work in, the
    node version file, the lock they cache by) is covered by the list. Not seen: a file one of those
    scripts reads by a name it builds or through $PSScriptRoot (the two scripts `update-prod.ps1` copies:
    that is why the list holds scripts/prod/ whole), the `uses:` actions (the list holds `.github/` whole) and a path in a step that
    sits in a shell variable."""
    classifier = _classifier()
    root = Path(__file__).resolve().parents[1]
    jobs = yamlio.load((root / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))["jobs"]
    cited = _cited_paths(root, {name: jobs[name] for name in ("telas-ninho", "windows-smoke")})
    assert {"scripts/ci_telas_build.py", "scripts/prod/update-prod.ps1", "ninho/telas", ".python-version",
            "ninho/telas/.node-version", "ninho/telas/package-lock.json"} <= cited, "the reader has lost its sight"
    assert [path for path in sorted(cited)
            if not classifier.is_listed(path, classifier.SMOKE_PATHS) and not classifier.is_listed(path + "/", classifier.SMOKE_PATHS)] == []


ANDROID_CHANGES = [
    pytest.param(_adds({"ninho/celular/www/casca.js": "x\n"}), "true", id="the-shell"),
    pytest.param(_adds({"ninho/celular/android/app/build.gradle": "x\n"}), "true", id="the-android-project"),
    pytest.param(_adds({"ninho/identidade/logo-ninho.svg": "x\n"}), "true", id="the-logo"),
    pytest.param(_adds({".github/workflows/ci.yml": "x\n"}), "true", id="ci-yml"),
    pytest.param(_adds({"ninho/telas/src/a.tsx": "x\n"}), "false", id="a-screen"),
    pytest.param(_adds({"ninho/servidor/a.py": "x\n"}), "false", id="ninho-server"),
    pytest.param(_adds({"ninho/celularx/a": "x\n"}), "false", id="a-name-that-only-starts-like-the-shell"),
    pytest.param(_adds({"dataforge/m.py": "z = 2\n"}), "false", id="engine"),
    pytest.param(_adds({"docs/a.md": "b\n"}), "false", id="docs"),
    pytest.param(lambda repo: None, "true", id="no-changed-file"),
]


@needs_git
@pytest.mark.parametrize(("change", "expected"), ANDROID_CHANGES)
def test_android_is_true_when_the_diff_touches_what_the_apk_is_built_from(tmp_path, change, expected):
    assert _answer(_repo(tmp_path, change), "android") == expected


@needs_git
@pytest.mark.parametrize("event", ["push", "workflow_dispatch", "pull_request_target", "merge_group"])
def test_android_is_true_on_an_event_that_is_not_a_pull_request(tmp_path, event):
    assert _answer(_repo(tmp_path, _adds({"docs/a.md": "b\n"})), "android", event) == "true"


@needs_git
def test_android_is_true_on_a_pull_request_into_another_branch(tmp_path):
    repo = _repo(tmp_path, _adds({"docs/a.md": "b\n"}))
    assert _answer(repo, "android", "pull_request", "--base-branch", "feat/a", "--default-branch", "main") == "true"


@needs_git
def test_the_android_paths_cover_what_the_apk_job_cites():
    """df-8x0m.23.8.3: every repository path the steps of apk-ninho name (the folder it works in, the node
    version file, the lock it caches by) is under ANDROID_PATHS."""
    classifier = _classifier()
    root = Path(__file__).resolve().parents[1]
    jobs = yamlio.load((root / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))["jobs"]
    cited = _cited_paths(root, {"apk-ninho": jobs["apk-ninho"]})
    assert {"ninho/celular", "ninho/celular/.node-version", "ninho/celular/package-lock.json"} <= cited, "the reader has lost its sight"
    assert [path for path in sorted(cited)
            if not classifier.is_listed(path, classifier.ANDROID_PATHS) and not classifier.is_listed(path + "/", classifier.ANDROID_PATHS)] == []


MOTOR_CHANGES = [
    pytest.param(_adds({"ninho/servidor/a.py": "x\n"}), "false", id="ninho-server"),
    pytest.param(_adds({f"{WS}/scripts/a.py": "x\n"}), "false", id="the-finance-pipeline"),
    pytest.param(_adds({"ninho/telas/src/a.tsx": "x\n"}), "false", id="a-screen"),
    pytest.param(_adds({"ninho/a.py": "x\n", "docs/a.md": "b\n", "arquitetura/x.c4": "y\n"}), "false", id="ninho-and-docs"),
    pytest.param(_adds({"dataforge/gui/a.py": "x\n"}), "true", id="the-engine"),
    pytest.param(_adds({"ninho/a.py": "x\n", "dataforge/a.py": "y\n"}), "true", id="ninho-and-the-engine"),
    pytest.param(_adds({"ninho/a.py": "x\n", "scripts/a.py": "y\n"}), "true", id="ninho-and-scripts"),
    pytest.param(_adds({"ninho/a.py": "x\n", "tests/ninho/test_a.py": "y\n"}), "false", id="ninho-and-its-tests-in-tests"),
    pytest.param(_adds({"tests/ninho/conftest.py": "x\n"}), "false", id="only-ninho-s-tests"),
    pytest.param(_adds({"ninho/a.py": "x\n", "tests/conftest.py": "y\n"}), "true", id="ninho-and-the-tests-conftest"),
    pytest.param(_adds({"ninho/a.py": "x\n", "tests/marca_produto.py": "y\n"}), "true", id="ninho-and-the-mark"),
    pytest.param(_adds({"tests/ninhox.py": "x\n"}), "true", id="a-name-that-only-starts-like-ninho-s-tests"),
    pytest.param(_adds({"ninho/a.py": "x\n", "pyproject.toml": "y\n"}), "true", id="ninho-and-pyproject"),
    pytest.param(_adds({"ninho/a.py": "x\n", "uv.lock": "y\n"}), "true", id="ninho-and-the-lock"),
    pytest.param(_adds({"ninho/a.py": "x\n", ".github/workflows/ci.yml": "y\n"}), "true", id="ninho-and-the-workflow"),
    pytest.param(lambda repo: ((repo / "ninho").mkdir(), _git(repo, "mv", "dataforge/m.py", "ninho/m.py")), "true",
                 id="renamed-from-the-engine-into-ninho"),
    pytest.param(lambda repo: ((repo / "ninho").mkdir(), (repo / "ninho" / "link").symlink_to("../dataforge/m.py")),
                 "true", id="a-symbolic-link-in-ninho"),
    pytest.param(_adds({"ninho.py": "x\n"}), "true", id="a-name-that-only-starts-like-ninho"),
    pytest.param(_adds({"workspaces/Other/a.py": "x\n"}), "true", id="another-workspace"),
    pytest.param(lambda repo: None, "true", id="no-changed-file"),
]


@needs_git
@pytest.mark.parametrize(("change", "expected"), MOTOR_CHANGES)
def test_motor_is_false_only_when_every_path_is_ninho_or_a_doc(tmp_path, change, expected):
    """df-8x0m.23.14.7.2: one-way wall (decided in the notes of df-8x0m.23.14.7): only a PR that touches nothing but ninho/ and docs skips the engine's jobs."""
    assert _answer(_repo(tmp_path, change), "motor") == expected


@needs_git
@pytest.mark.parametrize("event", ["push", "workflow_dispatch", "pull_request_target", "merge_group"])
def test_motor_is_true_on_an_event_that_is_not_a_pull_request(tmp_path, event):
    assert _answer(_repo(tmp_path, _adds({"ninho/a.py": "x\n"})), "motor", event) == "true"


@needs_git
@pytest.mark.parametrize("branches", [
    pytest.param(("--base-branch", "feat/a", "--default-branch", "main"), id="into-a-feature-branch"),
    pytest.param(("--base-branch", "", "--default-branch", ""), id="both-empty"),
])
def test_motor_is_true_on_a_pull_request_into_another_branch(tmp_path, branches):
    repo = _repo(tmp_path, _adds({"ninho/a.py": "x\n"}))
    assert _answer(repo, "motor", "pull_request", *branches) == "true"
