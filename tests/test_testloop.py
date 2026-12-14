"""Black-box tests for scripts/testloop/cli.py (runs the CLI in a subprocess)."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "testloop"))

from diffcover_cmd import PRODUCT, TOOLING  # the test loop tools are scripts, not an installed package

pytestmark = pytest.mark.integration

CLI = Path(__file__).resolve().parent.parent / "scripts" / "testloop" / "cli.py"

MOD_SRC = (
    "def classify(x):\n"
    "    if x > 0:\n"
    '        return "pos"\n'
    '    return "nonpos"\n'
)
IF_LINE = 2

TEST_POS = "from sample.mod import classify\n\n\ndef test_pos():\n    assert classify(1) == 'pos'\n"
TEST_FULL = TEST_POS + "\n\ndef test_neg():\n    assert classify(-1) == 'nonpos'\n"
TEST_UNRELATED = "def test_unrelated():\n    assert 1 + 1 == 2\n"

TOML = f"""python = {json.dumps(sys.executable)}
pytest_args = ["-o", "addopts=", "-p", "no:cacheprovider", "-p", "no:randomly"]
check_args = []

[targets."sample/mod.py"]
tests = ["tests/test_mod*.py"]
copy = ["sample/**/*.py"]
"""


def make_repo(root: Path, test_src: str | None, test_name: str = "test_mod.py") -> Path:
    (root / "sample").mkdir()
    (root / "sample" / "__init__.py").write_text("")
    (root / "sample" / "mod.py").write_text(MOD_SRC)
    (root / "testloop.toml").write_text(TOML)
    if test_src is not None:
        (root / "tests").mkdir()
        (root / "tests" / test_name).write_text(test_src)
    return root


@pytest.fixture
def sample_repo(tmp_path):
    return make_repo(tmp_path, TEST_POS)


@pytest.fixture
def sample_repo_full(tmp_path):
    return make_repo(tmp_path, TEST_FULL)


@pytest.fixture
def sample_repo_unrelated_tests(tmp_path):
    return make_repo(tmp_path, TEST_UNRELATED)


@pytest.fixture
def sample_repo_no_tests(tmp_path):
    return make_repo(tmp_path, None)


def run(repo, *args):
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        cwd=repo, capture_output=True, text=True, timeout=300,
    )


def result_path(repo, command, module):
    return Path(repo) / ".testloop" / f"{command}-{module.replace('/', '_')}.json"


def read_json(repo, command, module):
    return json.loads(result_path(repo, command, module).read_text())


def run_ok(repo, command, module, *extra):
    proc = run(repo, command, module, *extra)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert Path(proc.stdout.strip()) == result_path(repo, command, module)
    return read_json(repo, command, module)


def test_map_lists_uncovered_branch(sample_repo):
    data = run_ok(sample_repo, "map", "sample/mod.py")
    assert [b["from"] for b in data["uncovered_branches"]] == [IF_LINE]
    assert "tests/test_mod.py::test_pos" in data["line_tests"][str(IF_LINE)]
    assert data["source_sha"].startswith("sha256:")
    assert data["command"] == "map"
    assert data["tests"] == ["tests/test_mod.py"]
    assert data["summary"]["num_branches"] == 2


def test_map_full_coverage_has_no_gaps(sample_repo_full):
    assert run_ok(sample_repo_full, "map", "sample/mod.py")["uncovered_branches"] == []


def test_map_unknown_module_exits_2(sample_repo):
    assert run(sample_repo, "map", "sample/nope.py").returncode == 2


def test_map_module_never_imported_exits_2(sample_repo_unrelated_tests):
    assert run(sample_repo_unrelated_tests, "map", "sample/mod.py").returncode == 2


def test_map_no_matching_tests_exits_2(sample_repo_no_tests):
    assert run(sample_repo_no_tests, "map", "sample/mod.py").returncode == 2


@pytest.mark.parametrize("command", ["map", "check", "mutate"])
def test_module_without_target_entry_exits_2(sample_repo, command):
    (sample_repo / "sample" / "other.py").write_text(MOD_SRC)
    (sample_repo / "tests" / "test_other.py").write_text(TEST_POS)
    proc = run(sample_repo, command, "sample/other.py")
    assert proc.returncode == 2
    assert "sample/other.py" in proc.stderr
    assert "testloop.toml" in proc.stderr
    assert not result_path(sample_repo, command, "sample/other.py").exists()


def test_map_broken_python_exits_2_with_one_line_error(sample_repo):
    toml = sample_repo / "testloop.toml"
    toml.write_text(toml.read_text().replace(sys.executable, "/nonexistent/py"))
    proc = run(sample_repo, "map", "sample/mod.py")
    assert proc.returncode == 2
    assert "/nonexistent/py" in proc.stderr
    assert "Traceback" not in proc.stderr


# ---- check ----

TEST_FAILING = TEST_POS + "\n\ndef test_fails():\n    assert classify(1) == 'nope'\n"
TEST_EMPTY = "# no tests here\n"


@pytest.fixture
def sample_repo_failing(tmp_path):
    return make_repo(tmp_path, TEST_FAILING)


@pytest.fixture
def sample_repo_empty_test_file(tmp_path):
    return make_repo(tmp_path, TEST_EMPTY)


def check_twice(repo):
    out = []
    for _ in range(2):
        run(repo, "check", "sample/mod.py")
        data = read_json(repo, "check", "sample/mod.py")
        data.pop("generated_at")
        out.append(data)
    return out


def test_check_passes(sample_repo):
    data = run_ok(sample_repo, "check", "sample/mod.py")
    assert data["passed"] is True
    assert data["collected"] == 1
    assert data["failed"] == []


def test_check_failure_exits_1_and_names_test(sample_repo_failing):
    result = run(sample_repo_failing, "check", "sample/mod.py")
    assert result.returncode == 1
    data = read_json(sample_repo_failing, "check", "sample/mod.py")
    assert data["passed"] is False
    assert data["failed"] == ["tests/test_mod.py::test_fails"]


def test_check_zero_collected_exits_2_and_never_passes(sample_repo_empty_test_file):
    result = run(sample_repo_empty_test_file, "check", "sample/mod.py")
    assert result.returncode == 2
    data = read_json(sample_repo_empty_test_file, "check", "sample/mod.py")
    assert data["passed"] is False
    assert data["collected"] == 0
    assert data["exit_code"] == 5


def test_check_pytest_crash_exits_2_not_1(sample_repo):
    toml = sample_repo / "testloop.toml"
    toml.write_text(toml.read_text().replace('"no:randomly"]', '"no:randomly", "--no-such-option"]'))
    result = run(sample_repo, "check", "sample/mod.py")
    assert result.returncode == 2
    data = read_json(sample_repo, "check", "sample/mod.py")
    assert data["passed"] is False
    assert data["exit_code"] == 4
    assert data["error"]
    assert "no-such-option" in result.stderr


def test_check_xfail_is_reported_and_passes(sample_repo):
    (sample_repo / "tests" / "test_mod.py").write_text(
        TEST_POS + "\nimport pytest\n\n\n@pytest.mark.xfail(strict=True, reason='df-x')\n"
        "def test_known():\n    assert classify(1) == 'nope'\n"
    )
    data = run_ok(sample_repo, "check", "sample/mod.py")
    assert data["passed"] is True
    assert data["xfailed"] == ["tests/test_mod.py::test_known"]


def test_check_same_result_twice(sample_repo_failing):
    first, second = check_twice(sample_repo_failing)
    assert first == second
    assert first["failed"]


def test_check_all_skipped_exits_2_and_never_passes(sample_repo):
    (sample_repo / "tests" / "test_mod.py").write_text(
        "import pytest\n\n\n@pytest.mark.skip(reason='r')\ndef test_s():\n    assert False\n"
    )
    result = run(sample_repo, "check", "sample/mod.py")
    assert result.returncode == 2
    data = read_json(sample_repo, "check", "sample/mod.py")
    assert data["passed"] is False
    assert data["collected"] == 1
    assert data["skipped"] == ["tests/test_mod.py::test_s"]
    assert "actually ran" in result.stderr


def test_check_skip_mixed_with_pass_still_passes(sample_repo):
    (sample_repo / "tests" / "test_mod.py").write_text(
        TEST_POS + "\nimport pytest\n\n\n@pytest.mark.skip(reason='r')\ndef test_s():\n    pass\n"
    )
    data = run_ok(sample_repo, "check", "sample/mod.py")
    assert data["passed"] is True
    assert data["skipped"] == ["tests/test_mod.py::test_s"]


def test_check_names_an_xfail_under_a_folder_with_dots(tmp_path):
    """df-ahua.26: a pytest.ini above the repo (a worktree under the clone) makes pytest's rootdir the
    parent, so the junit classname starts with the dotted folder name ('.worktrees.df-ahua.23a....')
    and splitting it on dots gave '::worktrees::df-ahua::23a::...'."""
    (tmp_path / "pytest.ini").write_text("[pytest]\n")
    repo = tmp_path / ".wt" / "df-ahua.23a"
    repo.mkdir(parents=True)
    make_repo(repo, TEST_POS + "\nimport pytest\n\n\n@pytest.mark.xfail(strict=True, reason='df-x')\n"
              "def test_known():\n    assert classify(1) == 'nope'\n")
    data = run_ok(repo, "check", "sample/mod.py")
    assert data["xfailed"] == ["tests/test_mod.py::test_known"]


TEST_ASCII_LOCALE = (
    "import codecs, locale\n\n\ndef test_locale():\n"
    "    assert codecs.lookup(locale.getpreferredencoding(False)).name == 'ascii'\n"
)


@pytest.mark.parametrize("command", ["check", "mutate"])
def test_tests_run_under_an_ascii_locale_encoding(sample_repo, command):
    """df-ahua.26: open() without encoding= is ASCII in the test runs of check and mutate (mutate's
    baseline must pass for mutate to exit 0)."""
    (sample_repo / "tests" / "test_mod.py").write_text(TEST_POS + "\n\n" + TEST_ASCII_LOCALE)
    run_ok(sample_repo, command, "sample/mod.py")


def test_map_runs_tests_under_an_ascii_locale_encoding(sample_repo):
    """map accepts failing tests, so the test runs the module only under the ASCII locale: its
    lines are covered only if map loaded the plugin."""
    (sample_repo / "tests" / "test_mod.py").write_text(
        "import codecs, locale\n\nfrom sample.mod import classify\n\n\ndef test_locale():\n"
        "    if codecs.lookup(locale.getpreferredencoding(False)).name == 'ascii':\n"
        "        classify(1)\n"
    )
    data = run_ok(sample_repo, "map", "sample/mod.py")
    assert any("test_locale" in name for name in data["line_tests"][str(IF_LINE)])


MOD_READ_SRC = (
    "def read(path):\n"
    '    return path.read_text(encoding="utf-8")\n'
)
TEST_READ = (
    "from sample.mod import read\n\n\ndef test_read(tmp_path):\n"
    "    f = tmp_path / 'x.txt'\n"
    "    f.write_bytes('caf\\u00e9'.encode('utf-8'))\n"
    "    assert read(f) == 'caf\\u00e9'\n"
)


def test_mutate_kills_encoding_mutants_but_the_utf8_spelling(tmp_path):
    """df-ahua.26: under Linux's UTF-8 locale encoding=None or no encoding read UTF-8 too and
    survived; the ASCII session locale makes them fail on 'caf\u00e9'. Only "UTF-8" (the same codec)
    is equivalent."""
    repo = make_repo(tmp_path, TEST_READ)
    (repo / "sample" / "mod.py").write_text(MOD_READ_SRC)
    data = run_ok(repo, "mutate", "sample/mod.py")
    assert data["killed"] > 0
    assert data["survived"]
    for survivor in data["survived"]:
        assert 'encoding="UTF-8"' in survivor["diff"], survivor["diff"]


@pytest.mark.parametrize("command", ["check", "map"])
def test_stale_result_removed_when_next_run_is_tool_error(sample_repo, command):
    run_ok(sample_repo, command, "sample/mod.py")
    assert result_path(sample_repo, command, "sample/mod.py").is_file()
    for f in (sample_repo / "tests").glob("test_mod*.py"):
        f.unlink()
    result = run(sample_repo, command, "sample/mod.py")
    assert result.returncode == 2
    assert "no tests match" in result.stderr
    assert not result_path(sample_repo, command, "sample/mod.py").exists()


# ---------------------------------------------------------------- mutate

TEST_STRONG = TEST_FULL + (
    "\n\ndef test_zero():\n    assert classify(0) == 'nonpos'\n"
)
TEST_SLOW = TEST_POS + (
    "\n\ndef test_slow():\n"
    "    import time\n"
    "    time.sleep(2)\n"
)


@pytest.fixture
def sample_repo_strong(tmp_path):
    return make_repo(tmp_path, TEST_STRONG)


@pytest.fixture
def sample_repo_slow(tmp_path):
    return make_repo(tmp_path, TEST_SLOW)


def snapshot_excluding_testloop(repo):
    import hashlib

    snap = {}
    for p in sorted(Path(repo).rglob("*")):
        rel = p.relative_to(repo)
        if p.is_file() and rel.parts[0] != ".testloop":
            snap[rel.as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return snap


def run_with_tmpdir(repo, tmp_root, *args):
    import os

    tmp_root.mkdir(exist_ok=True)
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        cwd=repo, capture_output=True, text=True, timeout=300,
        env={**os.environ, "TMPDIR": str(tmp_root)},
    )


def processes_running_in(root):
    import os

    found = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            if os.readlink(f"/proc/{pid}/cwd").startswith(str(root)):
                found.append(pid)
        except OSError:
            continue
    return found


def test_mutate_reports_survivor_with_diff(sample_repo):        # does not check "nonpos"
    data = run_ok(sample_repo, "mutate", "sample/mod.py")
    assert data["complete"] is True
    assert data["survived"]
    assert data["survived"][0]["diff"]
    assert "@@" in data["survived"][0]["diff"]
    assert data["survived"][0]["id"]
    assert data["total"] == data["killed"] + len(data["survived"]) + len(data["timeout"]) + len(data["not_tested"])
    assert data["score"] == pytest.approx(
        data["killed"] / (data["killed"] + len(data["survived"]) + len(data["not_tested"]))
    )
    assert data["elapsed_s"] >= 0
    assert data["warnings"] == []


def test_mutate_strong_suite_kills_mutants(sample_repo_strong):
    data = run_ok(sample_repo_strong, "mutate", "sample/mod.py")
    assert data["killed"] > 0
    assert data["survived"] == []
    assert data["score"] == 1.0


TEST_THREAD_POOL = (
    "from concurrent.futures import ThreadPoolExecutor\n\n"
    "from sample.mod import classify\n\n"
    "POOL = ThreadPoolExecutor(max_workers=1)   # its thread starts at the first submit, in a test\n\n\n"
    "def test_pos():\n    assert POOL.submit(classify, 1).result() == 'pos'\n\n\n"
    "def test_neg():\n    assert POOL.submit(classify, -1).result() == 'nonpos'\n\n\n"
    "def test_zero():\n    assert POOL.submit(classify, 0).result() == 'nonpos'\n"
)


def test_a_thread_pool_started_by_a_test_does_not_turn_mutants_into_timeouts(tmp_path):
    """df-kmx0: forked from a process whose clean run started a pool's thread, a mutant waits for a
    thread that is not there (polars did this to the leak guard: 249 timeouts hid its survivors).
    The target's process_isolation = "forkserver" reaches mutmut, whose server only collects."""
    repo = make_repo(tmp_path, TEST_THREAD_POOL)
    with (repo / "testloop.toml").open("a") as f:   # the target table is the last one
        f.write('process_isolation = "forkserver"\n')
    data = run_ok(repo, "mutate", "sample/mod.py")
    assert data["timeout"] == []
    assert data["survived"] == []
    assert data["killed"] > 0


def test_check_args_reach_map_and_mutate(sample_repo_strong):
    """With no filter this suite covers every branch and kills every mutant (see
    test_mutate_strong_suite_kills_mutants), so a gap proves both commands ran with check_args."""
    toml = sample_repo_strong / "testloop.toml"
    toml.write_text(toml.read_text().replace("check_args = []", 'check_args = ["-k", "test_pos"]'))
    assert [b["from"] for b in run_ok(sample_repo_strong, "map", "sample/mod.py")["uncovered_branches"]] == [IF_LINE]
    assert run_ok(sample_repo_strong, "mutate", "sample/mod.py")["survived"]


def test_mutate_refuses_when_baseline_fails(sample_repo_failing, tmp_path):
    tmp_root = tmp_path / "tmp"
    result = run_with_tmpdir(sample_repo_failing, tmp_root, "mutate", "sample/mod.py")
    assert result.returncode == 2
    assert "baseline" in result.stderr
    assert not result_path(sample_repo_failing, "mutate", "sample/mod.py").exists()
    assert list(tmp_root.iterdir()) == []


def test_mutate_leaves_repo_untouched(sample_repo):
    before = snapshot_excluding_testloop(sample_repo)           # path -> sha
    run_ok(sample_repo, "mutate", "sample/mod.py")
    assert snapshot_excluding_testloop(sample_repo) == before


def test_mutate_cleans_temp_dir_on_success(sample_repo, tmp_path):
    tmp_root = tmp_path / "tmp"
    result = run_with_tmpdir(sample_repo, tmp_root, "mutate", "sample/mod.py")
    assert result.returncode == 0, result.stderr
    assert list(tmp_root.iterdir()) == []


@pytest.mark.parametrize("budget", ["1", "8"])   # 1: dies during baseline; 8: usually mid-mutation
def test_mutate_budget_marks_incomplete(sample_repo_slow, tmp_path, budget):
    tmp_root = tmp_path / "tmp"
    result = run_with_tmpdir(
        sample_repo_slow, tmp_root, "mutate", "sample/mod.py", "--budget-seconds", budget
    )
    assert result.returncode == 2
    assert "budget" in result.stderr
    data = read_json(sample_repo_slow, "mutate", "sample/mod.py")
    assert data["complete"] is False
    assert any("budget" in w for w in data["warnings"])
    # Partial counts never look like a finished score. Survivors found before the cut are
    # reported; how many depends on disk speed, so their number is not asserted.
    assert data["score"] != 1.0
    assert list(tmp_root.iterdir()) == []                    # temp copy removed
    assert processes_running_in(tmp_root) == []              # whole process group killed


# ---------------------------------------------------------------- gate

def set_min_score(repo, value):
    # The target table is the last one in TOML, so an appended key lands in it.
    with (Path(repo) / "testloop.toml").open("a") as f:
        f.write(f"min_score = {value}\n")


def test_gate_passes_at_or_above_min_score(sample_repo_strong):
    set_min_score(sample_repo_strong, 1.0)
    run_ok(sample_repo_strong, "mutate", "sample/mod.py")
    data = run_ok(sample_repo_strong, "gate", "sample/mod.py")
    assert data["passed"] is True
    assert data["score"] == 1.0
    assert data["min_score"] == 1.0


def test_gate_below_min_score_exits_1_and_names_survivors(sample_repo):
    set_min_score(sample_repo, 1.0)
    survivors = [s["id"] for s in run_ok(sample_repo, "mutate", "sample/mod.py")["survived"]]
    proc = run(sample_repo, "gate", "sample/mod.py")
    assert proc.returncode == 1, proc.stdout + proc.stderr
    data = read_json(sample_repo, "gate", "sample/mod.py")
    assert data["passed"] is False
    assert data["score"] < 1.0
    assert data["survived"] == survivors
    assert survivors
    assert all(s in proc.stderr for s in survivors)


def test_gate_without_min_score_exits_2(sample_repo_strong):
    run_ok(sample_repo_strong, "mutate", "sample/mod.py")
    proc = run(sample_repo_strong, "gate", "sample/mod.py")
    assert proc.returncode == 2
    assert "min_score" in proc.stderr


def test_gate_without_mutate_result_exits_2(sample_repo_strong):
    set_min_score(sample_repo_strong, 0.5)
    proc = run(sample_repo_strong, "gate", "sample/mod.py")
    assert proc.returncode == 2
    assert "mutate" in proc.stderr


def test_gate_refuses_a_result_for_older_code(sample_repo_strong):
    set_min_score(sample_repo_strong, 0.5)
    run_ok(sample_repo_strong, "mutate", "sample/mod.py")
    mod = Path(sample_repo_strong) / "sample" / "mod.py"
    mod.write_text(mod.read_text() + "\n# changed\n")
    proc = run(sample_repo_strong, "gate", "sample/mod.py")
    assert proc.returncode == 2
    assert "stale" in proc.stderr


def test_gate_refuses_a_partial_result(sample_repo_strong):
    set_min_score(sample_repo_strong, 0.5)
    run_ok(sample_repo_strong, "mutate", "sample/mod.py")
    path = result_path(sample_repo_strong, "mutate", "sample/mod.py")
    data = json.loads(path.read_text())
    data["complete"] = False
    path.write_text(json.dumps(data))
    proc = run(sample_repo_strong, "gate", "sample/mod.py")
    assert proc.returncode == 2
    assert "partial" in proc.stderr


# ---------------------------------------------------------------------------- diff-cover


def _git(repo, *args):
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=repo, check=True, capture_output=True)


# The [tool.coverage.*] tables of the repo's pyproject.toml, so the diff-cover runs judge with its settings.
REPO_PYPROJECT = (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8")
COVERAGE_CONFIG = "".join(re.findall(r"^\[tool\.coverage\..*?(?=^\[(?!tool\.coverage\.)|\Z)", REPO_PYPROJECT, re.M | re.S))


@pytest.fixture
def change_repo(tmp_path):
    """A git repo whose branch `main` holds dataforge/mod.py and a test reaching half of it."""
    (tmp_path / "dataforge").mkdir()
    (tmp_path / "dataforge" / "__init__.py").write_text("")
    (tmp_path / "dataforge" / "mod.py").write_text(MOD_SRC)
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_mod.py").write_text(TEST_POS.replace("sample.mod", "dataforge.mod"))
    (tmp_path / "conftest.py").write_text("")  # puts the repo root first on sys.path: this dataforge, not ours
    (tmp_path / "testloop.toml").write_text(TOML)
    (tmp_path / "pyproject.toml").write_text(COVERAGE_CONFIG)  # the repo's own coverage settings
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "init")
    return tmp_path


def test_diff_cover_judges_only_changed_lines(change_repo):
    """The old uncovered branch (return "nonpos") is not judged; the new function is, until a test runs it."""
    mod = change_repo / "dataforge" / "mod.py"
    mod.write_text(MOD_SRC + "\n\ndef added(x):\n    return x + 1\n")
    proc = run(change_repo, "diff-cover", "--compare-branch", "main")
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "dataforge/mod.py" in proc.stdout

    (change_repo / "tests" / "test_added.py").write_text(
        "from dataforge.mod import added\n\n\ndef test_added():\n    assert added(1) == 2\n"
    )
    proc = run(change_repo, "diff-cover", "--compare-branch", "main")
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_diff_cover_judges_a_workspaces_scripts_with_its_own_tests(change_repo):
    """df-xkhx.3: a workspace with its own pytest.ini and `tests` package; a new script line no test of
    the workspace runs is listed, and passes once one does."""
    ws = change_repo / "workspaces" / "W"
    (ws / "scripts").mkdir(parents=True)
    (ws / "tests").mkdir()
    (ws / "pytest.ini").write_text("[pytest]\ntestpaths = tests\npythonpath = scripts\n"
                                   "markers =\n    integration: real data\n")
    (ws / "tests" / "__init__.py").write_text("")
    (ws / "scripts" / "calc.py").write_text("def double(x):\n    return x * 2\n")
    (ws / "tests" / "test_calc.py").write_text("from calc import double\n\n\ndef test_double():\n    assert double(2) == 4\n")
    _git(change_repo, "add", "-A")
    _git(change_repo, "commit", "-qm", "workspace")  # on main: the workspace is old code, its next edit the change
    (ws / "scripts" / "calc.py").write_text("def double(x):\n    return x * 2\n\n\ndef triple(x):\n    return x * 3\n")
    proc = run(change_repo, "diff-cover", "--compare-branch", "main")
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "workspaces/W/scripts/calc.py" in proc.stdout

    (ws / "tests" / "test_triple.py").write_text("from calc import triple\n\n\ndef test_triple():\n    assert triple(1) == 3\n")
    proc = run(change_repo, "diff-cover", "--compare-branch", "main")
    assert proc.returncode == 0, proc.stdout + proc.stderr


# The product's folder (df-0gtj.1) and the repo tooling's (df-0gtj.2), by the tool's own lists: these
# tooling tests name no product. The last case is a subfolder with no __init__.py, as most of the
# tooling's are: its untested file must be listed too, not left out of the report.
@pytest.mark.parametrize(("folder", "package"), [(PRODUCT[-1], True), (TOOLING, True), (f"{TOOLING}/sub", False)])
def test_diff_cover_judges_the_product_and_the_tools_with_the_engine_tests(change_repo, folder, package):
    """A new line of the folder no test runs is listed, as tests-shard measures it in CI."""
    (change_repo / folder).mkdir(parents=True)
    if package:
        (change_repo / folder / "__init__.py").write_text("")
    (change_repo / folder / "casa.py").write_text("def nome():\n    return 'casa'\n")
    _git(change_repo, "add", folder)  # staged: diff-cover does not read untracked files
    proc = run(change_repo, "diff-cover", "--compare-branch", "main")
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert f"{folder}/casa.py" in proc.stdout

    module = folder.replace("/", ".")
    (change_repo / "tests" / "test_casa.py").write_text(
        f"from {module}.casa import nome\n\n\ndef test_nome():\n    assert nome() == 'casa'\n"
    )
    proc = run(change_repo, "diff-cover", "--compare-branch", "main")
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_diff_cover_with_failing_tests_exits_2(change_repo):
    (change_repo / "tests" / "test_broken.py").write_text("def test_broken():\n    assert False\n")
    proc = run(change_repo, "diff-cover", "--compare-branch", "main")
    assert proc.returncode == 2
    assert "engine tests failed" in proc.stderr


# ---------------------------------------------------------------- mutate --shard (df-n8ac.32)

MOD_SHARDED_SRC = MOD_SRC + (
    "\n\ndef noop():\n    pass\n"
    "\n\nclass Box:\n    def double(self, x):\n        return x * 2\n"
)
TEST_SHARDED = TEST_FULL + (
    "\n\ndef test_double():\n    from sample.mod import Box, noop\n\n"
    "    noop()\n    assert Box().double(3) == 6\n"
)


def shard_path(repo, module, i, n):
    return Path(repo) / ".testloop" / f"mutate-{module.replace('/', '_')}.shard-{i}of{n}.json"


def run_shard(repo, i, n):
    """mutate --shard i/n, with the target set to n shards (mutate refuses another count)."""
    toml = repo / "testloop.toml"
    if "shards = " not in toml.read_text():
        toml.write_text(toml.read_text() + f"shards = {n}\n")
    proc = run(repo, "mutate", "sample/mod.py", "--shard", f"{i}/{n}")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert Path(proc.stdout.strip()) == shard_path(repo, "sample/mod.py", i, n)
    return json.loads(shard_path(repo, "sample/mod.py", i, n).read_text())


def ids(data):
    return {s["id"] for s in data["survived"]}


def test_shards_of_a_module_add_up_to_the_whole_run(tmp_path):
    repo = make_repo(tmp_path, TEST_SHARDED)
    (repo / "sample" / "mod.py").write_text(MOD_SHARDED_SRC)
    whole = run_ok(repo, "mutate", "sample/mod.py")
    parts = [run_shard(repo, i, 2) for i in (1, 2)]
    assert [p["shard"] for p in parts] == [[1, 2], [2, 2]]
    assert all(p["complete"] for p in parts)
    assert all(p["total"] > 0 for p in parts)
    assert sum(p["total"] for p in parts) == whole["total"]
    assert sum(p["killed"] for p in parts) == whole["killed"]
    assert set().union(*map(ids, parts)) == ids(whole)
    assert result_path(repo, "mutate", "sample/mod.py").is_file()   # the whole run's file is its own
    # df-n8ac.39: each result measures the seconds of exactly its own functions
    assert set(whole["function_seconds"]) == {"x_classify", "x_noop", "xǁBoxǁdouble"}
    assert [set(p["function_seconds"]) for p in parts] == [{"x_classify"}, {"x_noop", "xǁBoxǁdouble"}]
    assert whole["function_seconds"]["x_noop"] == 0   # no mutant
    assert all(whole["function_seconds"][k] > 0 for k in ("x_classify", "xǁBoxǁdouble"))


def test_a_shard_without_mutants_is_complete_with_no_score(tmp_path):
    """With 3 shards noop() (no mutant) gets a shard of its own: mutmut refuses a filter matching
    nothing, and the shard is still a complete result of 0 mutants."""
    repo = make_repo(tmp_path, TEST_SHARDED)
    (repo / "sample" / "mod.py").write_text(MOD_SHARDED_SRC)
    parts = [run_shard(repo, i, 3) for i in (1, 2, 3)]
    empty = [p for p in parts if p["total"] == 0]
    assert len(empty) == 1
    assert empty[0]["complete"] is True
    assert empty[0]["score"] is None
    assert empty[0]["warnings"] == []


def test_mutate_with_costs_splits_the_shards_by_the_measured_seconds(tmp_path):
    """df-n8ac.39: by lines classify (4 lines) is shard 1 alone; measured, Box.double is the slow one."""
    repo = make_repo(tmp_path, TEST_SHARDED)
    (repo / "sample" / "mod.py").write_text(MOD_SHARDED_SRC)
    with (repo / "testloop.toml").open("a") as f:
        f.write("shards = 2\n")
    (repo / "costs.json").write_text(json.dumps({"sample/mod.py": {
        "elapsed": 9.0, "functions": {"x_classify": 1.0, "x_noop": 0.0, "xǁBoxǁdouble": 5.0}}}))
    proc = run(repo, "mutate", "sample/mod.py", "--shard", "1/2", "--costs", "costs.json")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    data = json.loads(shard_path(repo, "sample/mod.py", 1, 2).read_text())
    assert set(data["function_seconds"]) == {"xǁBoxǁdouble"}
    assert data["total"] > 0
    assert {function_of(s["id"]) for s in data["survived"]} <= {"xǁBoxǁdouble"}


def test_mutate_with_a_bad_costs_file_warns_and_splits_by_lines(tmp_path):
    repo = make_repo(tmp_path, TEST_SHARDED)
    (repo / "sample" / "mod.py").write_text(MOD_SHARDED_SRC)
    with (repo / "testloop.toml").open("a") as f:
        f.write("shards = 2\n")
    (repo / "costs.json").write_text("[]")
    proc = run(repo, "mutate", "sample/mod.py", "--shard", "1/2", "--costs", "costs.json")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "costs file" in proc.stderr
    assert set(json.loads(shard_path(repo, "sample/mod.py", 1, 2).read_text())["function_seconds"]) == {"x_classify"}


@pytest.mark.parametrize("shard", ["0/2", "3/2", "2", "a/b", "1/0"])
def test_mutate_rejects_a_bad_shard(sample_repo, shard):
    proc = run(sample_repo, "mutate", "sample/mod.py", "--shard", shard)
    assert proc.returncode == 2
    assert "--shard" in proc.stderr


def test_gate_judges_the_sum_of_the_shards(tmp_path):
    repo = make_repo(tmp_path, TEST_SHARDED)
    (repo / "sample" / "mod.py").write_text(MOD_SHARDED_SRC)
    with (repo / "testloop.toml").open("a") as f:
        f.write("shards = 2\nmin_score = 0.5\n")
    run_shard(repo, 1, 2)
    proc = run(repo, "gate", "sample/mod.py")
    assert proc.returncode == 2
    assert "shard 2/2" in proc.stderr
    run_shard(repo, 2, 2)
    assert run_ok(repo, "gate", "sample/mod.py")["passed"] is True


# ---------------------------------------------------------------- mutate --cache-dir (df-n8ac.38, df-n8ac.44)

TEST_MARKED = (
    "import os\n\nfrom sample.mod import Box, classify, noop\n\n\n"
    "def _mark():   # one line per test run: the mutant under test, empty outside a mutant\n"
    "    with open(os.environ['MARKER'], 'a', encoding='utf-8') as f:\n"
    "        f.write(os.environ.get('MUTANT_UNDER_TEST', '') + '\\n')\n\n\n"
    "def test_classify():\n    _mark()\n    assert classify(1) == 'pos'\n    assert classify(-1) == 'nonpos'\n\n\n"
    "def test_double():\n    _mark()\n    noop()\n    assert Box().double(3) == 6\n"
)


def marked_repo(tmp_path):
    """The sharded module, with tests that log each mutant they run under to a marker file."""
    (tmp_path / "repo").mkdir()
    repo = make_repo(tmp_path / "repo", TEST_MARKED)
    (repo / "sample" / "mod.py").write_text(MOD_SHARDED_SRC)
    marker = tmp_path / "marker.txt"
    toml = repo / "testloop.toml"
    toml.write_text(toml.read_text().replace(
        "check_args = []\n", f"check_args = []\nenv = {{ MARKER = {json.dumps(str(marker))} }}\n"))
    return repo, marker


def mutants_run(marker):
    """The mutants run since the last call (and clear the log)."""
    names = {line for line in marker.read_text(encoding="utf-8").splitlines() if "__mutmut_" in line} \
        if marker.exists() else set()
    marker.unlink(missing_ok=True)
    return names


def function_of(mutant):
    """sample.mod.xǁBoxǁdouble__mutmut_2 -> xǁBoxǁdouble"""
    return mutant.rpartition("__mutmut_")[0].rpartition(".")[2]


def mutate_cached(repo, cache, *extra):
    proc = run(repo, "mutate", "sample/mod.py", "--cache-dir", str(cache), *extra)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return json.loads(Path(proc.stdout.strip()).read_text(encoding="utf-8"))


def verdicts(data):
    return data["total"], data["killed"], ids(data), data["timeout"], data["not_tested"], data["score"]


def unsettled(data):
    """The mutants of a result that are not killed: the cache reuses their verdict only while the
    target's test files are the ones it was found with (df-n8ac.44)."""
    return ids(data) | set(data["timeout"]) | set(data["not_tested"])


def test_a_cached_mutate_with_the_same_tests_reruns_only_the_changed_function(tmp_path):
    repo, marker = marked_repo(tmp_path)
    cache = tmp_path / "cache"
    first = mutate_cached(repo, cache)
    assert (first["cache"], first["cached"], first["cached_survivors"]) == ("none", 0, 0)
    double = "xǁBoxǁdouble"
    doubles = {m for m in mutants_run(marker) if function_of(m) == double}
    others_unsettled = {m for m in unsettled(first) if function_of(m) != double}
    assert doubles
    assert others_unsettled
    assert (cache / "mutants").is_dir()

    mod = repo / "sample" / "mod.py"
    mod.write_text(MOD_SHARDED_SRC.replace("return x * 2", "return 2 * x"))
    second = mutate_cached(repo, cache)
    rerun = mutants_run(marker)
    assert rerun
    assert {function_of(m) for m in rerun} == {double}
    assert second["cache"] == "restored"
    assert second["cached"] == first["total"] - len(doubles)
    assert second["cached_survivors"] == len(others_unsettled)

    fresh = run_ok(repo, "mutate", "sample/mod.py")
    assert (fresh["cache"], fresh["cached"], fresh["cached_survivors"]) == ("none", 0, 0)
    assert verdicts(second) == verdicts(fresh)


def test_a_function_added_since_the_cache_is_linked_to_the_tests_that_reach_it_through_an_old_one(tmp_path):
    """df-2dlq: mutmut's cached stats link a function to the tests that reached it when they were
    collected; a new function called by an old one must get the old tests, as without a cache."""
    repo, _ = marked_repo(tmp_path)
    cache = tmp_path / "cache"
    mutate_cached(repo, cache)
    mod = repo / "sample" / "mod.py"
    mod.write_text(MOD_SHARDED_SRC.replace("return x * 2", "return _twice(x)") + "\n\ndef _twice(x):\n    return x * 2\n")
    second = mutate_cached(repo, cache)
    assert second["cache"] == "restored"
    fresh = run_ok(repo, "mutate", "sample/mod.py")
    assert verdicts(second) == verdicts(fresh)


def test_an_old_test_edited_to_reach_another_function_is_linked_to_it_as_without_a_cache(tmp_path):
    """df-g4qq: mutmut, from restored stats, collects stats only for tests with a new name; test_double
    keeps its name and starts reaching Box.double, whose text did not change."""
    repo, _ = marked_repo(tmp_path)
    test = repo / "tests" / "test_mod.py"
    test.write_text(TEST_MARKED.replace("    assert Box().double(3) == 6\n", "    Box\n"))
    cache = tmp_path / "cache"
    first = mutate_cached(repo, cache)
    assert any(function_of(m) == "xǁBoxǁdouble" for m in first["not_tested"])
    test.write_text(TEST_MARKED)
    second = mutate_cached(repo, cache)
    assert second["cache"] == "restored"
    fresh = run_ok(repo, "mutate", "sample/mod.py")
    assert verdicts(second) == verdicts(fresh)


@pytest.mark.parametrize("key", ["timeout_multiplier = 30", 'process_isolation = "forkserver"'])
def test_a_cache_written_under_another_tool_config_is_not_restored(tmp_path, key):
    """df-n8ac.48: mutmut keeps a killed verdict through a new timeout_multiplier or process_isolation,
    the two keys that decide whether a mutant is killed or times out."""
    repo, marker = marked_repo(tmp_path)
    cache = tmp_path / "cache"
    first = mutate_cached(repo, cache)
    every = mutants_run(marker)
    assert len(every) == first["total"] - len(first["not_tested"])

    toml = repo / "testloop.toml"
    toml.write_text(toml.read_text() + key + "\n")
    second = mutate_cached(repo, cache)
    assert (second["cache"], second["cached"], second["cached_survivors"]) == ("none", 0, 0)
    assert mutants_run(marker) == every
    # The new cache is the new config's: the next run reuses it.
    third = mutate_cached(repo, cache)
    assert (third["cache"], third["cached"]) == ("restored", second["total"])
    assert mutants_run(marker) == set()


def test_a_cached_shard_with_no_change_runs_no_mutant(tmp_path):
    repo, marker = marked_repo(tmp_path)
    (repo / "testloop.toml").write_text((repo / "testloop.toml").read_text() + "shards = 2\n")
    cache = tmp_path / "cache"
    first = mutate_cached(repo, cache, "--shard", "1/2")
    assert unsettled(first)
    mutants_run(marker)
    second = mutate_cached(repo, cache, "--shard", "1/2")
    assert mutants_run(marker) == set()
    assert (second["cache"], second["cached"], second["cached_survivors"]) == \
        ("restored", first["total"], first["total"] - first["killed"])
    assert verdicts(second) == verdicts(first)
    assert second["survived"] == first["survived"]   # diffs included


def _change_a_test_file(repo, cache):
    test = repo / "tests" / "test_mod.py"
    test.write_text(test.read_text(encoding="utf-8") + "# changed\n", encoding="utf-8")


def _drop_the_record_of_test_files(repo, cache):
    (cache / "mutants" / "testloop-test-files.json").unlink()


@pytest.mark.parametrize("change", [_change_a_test_file, _drop_the_record_of_test_files])
def test_a_changed_test_file_or_no_record_of_them_reruns_what_was_not_killed(tmp_path, change):
    repo, marker = marked_repo(tmp_path)
    cache = tmp_path / "cache"
    first = mutate_cached(repo, cache)
    assert unsettled(first)
    mutants_run(marker)
    change(repo, cache)
    second = mutate_cached(repo, cache)
    assert mutants_run(marker) == ids(first) | set(first["timeout"])   # a mutant without tests runs none
    assert (second["cache"], second["cached"], second["cached_survivors"]) == ("restored", first["killed"], 0)
    assert verdicts(second) == verdicts(first)


def test_a_cached_survivor_that_a_new_test_kills_is_reported_killed(sample_repo):
    """The usual way to raise min_score: a PR that only adds tests. The function is the same, so its
    killed verdicts come from the cache, but the test file changed, so its survivors are tested again."""
    cache = sample_repo / "cache"
    first = mutate_cached(sample_repo, cache)
    assert first["survived"]
    (sample_repo / "tests" / "test_mod.py").write_text(TEST_STRONG)   # same file: same test selection
    second = mutate_cached(sample_repo, cache)
    assert (second["cache"], second["cached"], second["cached_survivors"]) == ("restored", first["killed"], 0)
    assert second["survived"] == []
    assert second["killed"] == first["killed"] + len(first["survived"])
    assert second["score"] == 1.0


TEST_BY_FIXTURE = (
    "from sample.mod import classify\n\n\n"
    "def test_cases(cases):\n    for value, expected in cases:\n        assert classify(value) == expected\n"
)
CONFTEST = "import pytest\n\n\n@pytest.fixture\ndef cases():\n    return {cases}\n"
WEAK_CASES, STRONG_CASES = "[(1, 'pos')]", "[(1, 'pos'), (-1, 'nonpos'), (0, 'nonpos')]"


def test_a_cached_survivor_that_a_changed_copied_helper_kills_is_reported_killed(tmp_path):
    """The tests of a target also run its copied helpers: a conftest that now feeds the same test file
    the cases that kill a survivor must not leave the cache's `survived` standing (df-n8ac.47)."""
    repo = make_repo(tmp_path, TEST_BY_FIXTURE)
    toml = repo / "testloop.toml"
    toml.write_text(toml.read_text().replace('copy = ["sample/**/*.py"]', 'copy = ["sample/**/*.py", "tests/conftest.py"]'))
    (repo / "tests" / "conftest.py").write_text(CONFTEST.format(cases=WEAK_CASES))
    cache = repo / "cache"
    first = mutate_cached(repo, cache)
    assert first["survived"]
    (repo / "tests" / "conftest.py").write_text(CONFTEST.format(cases=STRONG_CASES))
    second = mutate_cached(repo, cache)
    assert (second["cache"], second["cached"], second["cached_survivors"]) == ("restored", first["killed"], 0)
    assert second["survived"] == []
    assert second["score"] == 1.0


def test_the_cache_holds_only_mutmut_state_and_no_path_of_the_copy(tmp_path):
    """The copy is a new temp dir each run: what the cache keeps must not name it."""
    repo, _ = marked_repo(tmp_path)
    cache = tmp_path / "cache"
    mutate_cached(repo, cache)
    files = sorted(p.relative_to(cache).as_posix() for p in cache.rglob("*") if p.is_file())
    assert files == ["mutants/mutmut-stats.json", "mutants/sample/mod.py.meta",
                     "mutants/testloop-function-text.json", "mutants/testloop-test-files.json",
                     "mutants/testloop-tool-config.json"]
    assert all("testloop-mutate-" not in (cache / f).read_text(encoding="utf-8") for f in files)


@pytest.mark.parametrize("fixture,extra", [("sample_repo_slow", ["--budget-seconds", "8"]),
                                           ("sample_repo_failing", [])])
def test_a_partial_or_failed_mutate_leaves_the_cache_alone(request, fixture, extra, tmp_path):
    repo = request.getfixturevalue(fixture)
    cache = tmp_path / "cache"
    proc = run(repo, "mutate", "sample/mod.py", "--cache-dir", str(cache), *extra)
    assert proc.returncode == 2
    assert not (cache / "mutants").exists()



PRAGMA_SRC = (
    "def f(x):\n"
    "    y = x + 1\n"
    "    return y * 2\n"
)
# Kills only some mutants of f, so its survivors and killed ones sit side by side in the numbering.
TEST_PRAGMA = "from sample.mod import f\n\n\ndef test_f():\n    assert f(0) != 4\n"


def test_a_pragma_that_renumbers_a_functions_mutants_does_not_lend_one_mutants_verdict_to_another(tmp_path):
    """mutmut keeps a verdict by mutant name while the function's AST hash holds, and the hash ignores
    comments: a `# pragma: no mutate` renumbers the mutants under the same hash, so without a check of
    the function's text a survivor would take the killed verdict of the mutant that had its number."""
    repo = make_repo(tmp_path, TEST_PRAGMA)
    mod = repo / "sample" / "mod.py"
    mod.write_text(PRAGMA_SRC)
    cache = tmp_path / "cache"
    first = mutate_cached(repo, cache)
    assert first["killed"]
    assert first["survived"]
    mod.write_text(PRAGMA_SRC.replace("x + 1\n", "x + 1  # pragma: no mutate\n"))
    second = mutate_cached(repo, cache)
    fresh = run_ok(repo, "mutate", "sample/mod.py")
    assert second["cache"] == "restored"
    assert verdicts(second) == verdicts(fresh)


def test_a_cached_module_left_without_mutants_is_a_tool_error_as_without_cache(sample_repo):
    """With the cache nothing is left to test and mutmut never runs; without it mutmut stops on its own.
    Both are a tool error, never a crash of mutate."""
    cache = sample_repo / "cache"
    mutate_cached(sample_repo, cache)
    (sample_repo / "sample" / "mod.py").write_text("def classify(x):\n    pass\n")
    (sample_repo / "tests" / "test_mod.py").write_text(
        "from sample.mod import classify\n\n\ndef test_pos():\n    classify(1)\n")
    for extra in (["--cache-dir", str(cache)], []):
        proc = run(sample_repo, "mutate", "sample/mod.py", *extra)
        assert proc.returncode == 2
        assert proc.stderr.startswith("testloop: ")
        assert "unexpected" not in proc.stderr
