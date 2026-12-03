"""scripts/ci_classify.py: a pull request that touches only docs is docs-only, anything else is not (df-n8ac.53)."""
import ast
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "ci_classify.py"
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
    pytest.param(_adds({"workspaces/GetFinance/tests/notes.md": "p\n"}), "false", id="md-under-a-nested-tests"),
    pytest.param(_adds({"dataforge/deploy/notes.md": "p\n"}), "false", id="md-in-the-installed-package"),   # df-n8ac.69
    pytest.param(_adds({"workspaces/GetFinance/README.md": "p\n"}), "true", id="md-in-a-workspace"),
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
    assert (proc.returncode, proc.stdout) == (0, "docs_only=false\ntestloop=true\ngetfinance=true\n")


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
    pytest.param(_adds({"workspaces/GetFinance/scripts/a.py": "x\n"}), "true", id="workspace-script"),
    pytest.param(_adds({"workspaces/GetFinance/tests/test_a.py": "x\n"}), "true", id="workspace-test"),
    pytest.param(_adds({"workspaces/GetFinance/jobs/j.yaml": "x\n"}), "true", id="workspace-job"),
    pytest.param(_adds({"dataforge/m.py": "x = 2\n"}), "true", id="engine"),
    pytest.param(_adds({"dataforge/testing.py": "x\n"}), "true", id="test-plugin"),
    pytest.param(_adds({"tests/crash_sweep.py": "x\n"}), "true", id="crash-sweep-helper"),
    pytest.param(_adds({"tests/__init__.py": "x\n"}), "true", id="tests-package"),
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
    pytest.param(_adds({"docs/a.md": "b\n"}), "false", id="docs"),
    pytest.param(_adds({"workspaces/Other/a.py": "x\n"}), "false", id="another-workspace"),
    pytest.param(_adds({"workspaces/GetFinanceX/a.py": "x\n"}), "false", id="a-name-that-only-starts-like-the-workspace"),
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
    """The paths one workspace file builds from `Path(__file__)` (and the workspace's `ROOT`, the
    workspace folder: tests/_delta_util.py) with .parent, .parents[k] and `/ "literal"`, as repo
    paths. A path no step of which can be read (a name, a call) is not followed: this sees what
    it can resolve and nothing else."""

    def __init__(self, file: Path, workspace: Path):
        self.file, self.workspace, self.found = file, workspace, []

    def resolve(self, node):
        got = None
        match node:
            case ast.Name(id="__file__"):
                got = self.file
            case ast.Name(id="ROOT") | ast.Attribute(attr="ROOT"):
                got = self.workspace
            case ast.Call(func=ast.Name(id="Path"), args=[arg]):
                got = self.resolve(arg)
            case ast.Call(func=ast.Attribute(attr="resolve", value=base), args=[]):
                got = self.resolve(base)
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
        elif got != self.workspace and self.workspace not in got.parents:
            self.found.append(got)


def _leaves_the_workspace(root: Path) -> set[str]:
    """The repo paths, relative to the repo root, that the workspace's tracked Python files reach
    above their own folder, plus the repo's own packages they import."""
    workspace = root / "workspaces" / "GetFinance"
    tracked = subprocess.run(["git", "ls-files", "-z", "--", "workspaces/GetFinance"], cwd=root, capture_output=True,
                             text=True, check=True).stdout.split("\0")
    reached = set()
    for rel in (r for r in tracked if r.endswith(".py")):
        tree = ast.parse((root / rel).read_text(encoding="utf-8"))
        walker = _Leaving(root / rel, workspace)
        walker.visit(tree)
        # as_posix: the list is written as git names paths, with '/', on Windows too.
        reached |= {path.relative_to(root).as_posix() for path in walker.found if path != root}
        for node in ast.walk(tree):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            reached |= {f"{name.split('.')[0]}/" for name in names if name.split(".")[0] in ("dataforge", "ninho")}
    return reached


@needs_git
def test_the_getfinance_paths_cover_what_the_workspace_reaches_above_its_folder():
    """df-n8ac.60.1: a file of the repo that a workspace test loads by path or imports is a path of the
    suite's inputs. Not seen: a path built from a name or a call, a string in a subprocess command, and
    the workspace's own `tests` package, which it shares with nobody (the root `tests` package is the
    engine's and is reached only by path, through the files this reads)."""
    classifier = _classifier()
    root = Path(__file__).resolve().parents[1]
    reached = _leaves_the_workspace(root)
    assert reached, "the walker no longer finds anything: it has lost its sight"
    assert [path for path in sorted(reached) if not classifier.is_listed(path, classifier.GETFINANCE_PATHS)] == []
