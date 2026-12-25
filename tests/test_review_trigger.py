"""scripts/dev/review_trigger.py: which diffs call for the revisor (df-1khys)."""
import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_SPEC = importlib.util.spec_from_file_location("review_trigger", ROOT / "scripts" / "dev" / "review_trigger.py")
review_trigger = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(review_trigger)


def numstat(*files):
    return "".join(f"{added}\t{removed}\t{path}\n" for added, removed, path in files)


def test_the_size_counts_added_and_removed_lines_of_code_over_all_files():
    assert review_trigger.reason(numstat((100, 49, "ninho/a.py"))) == ""
    assert "150 lines" in review_trigger.reason(numstat((100, 0, "ninho/a.py"), (0, 50, "ninho/telas/src/b.tsx")))


@pytest.mark.parametrize("path", [
    "docs/a.md", "arquitetura/modelo.json", "ninho/README.md", "uv.lock", "ninho/telas/package-lock.json",
    "tests/test_a.py", "ninho/financas/pipeline/tests/x.py", "ninho/telas/src/A.test.tsx",
    "ninho/telas/e2e/login.spec.ts", "tests/conftest.py", "tests/test_backup.py"])
def test_docs_tests_and_lockfiles_do_not_count(path):
    assert review_trigger.reason(numstat((900, 900, path))) == ""


def test_a_binary_file_has_no_lines():
    assert review_trigger.reason(numstat(("-", "-", "ninho/telas/public/icone.png"))) == ""


@pytest.mark.parametrize("path", [
    "scripts/prod/deploy.sh", ".github/workflows/ci.yml", "ninho/servidor/banco.py", "ninho/servidor/login.py",
    "ninho/lista/sincronia.py", "ninho/telas/src/comum/sync.ts", "ninho/migracoes/0007.py",
    "ninho/financas/pipeline/scripts/backup/backup_dados.py"])
def test_one_line_in_a_risk_area_is_enough(path):
    assert path in review_trigger.reason(numstat((1, 0, path)))


@pytest.mark.parametrize("path", ["dataforge/async_run.py", "ninho/financas/bancos.py", "ninho/lista/rotas.py"])
def test_a_name_that_only_looks_like_a_risk_area_is_not_one(path):
    assert review_trigger.reason(numstat((1, 0, path))) == ""


def test_the_notice_reads_the_branch_against_main_and_says_when_it_could_not(monkeypatch, tmp_path):
    answers = [subprocess.CompletedProcess([], 0, numstat((1, 0, "scripts/prod/deploy.sh")), ""),
               subprocess.CompletedProcess([], 0, "", ""),
               subprocess.CompletedProcess([], 128, "", "fatal: bad revision")]
    monkeypatch.setattr(review_trigger.subprocess, "run", lambda *_a, **_k: answers.pop(0))
    assert "`revisor`" in review_trigger.notice(tmp_path)
    assert review_trigger.notice(tmp_path) == ""
    assert "bad revision" in review_trigger.notice(tmp_path)
