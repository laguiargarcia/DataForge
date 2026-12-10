"""The mark `ninho` (tests/marca_produto.py, df-8x0m.23.14.7.1): what CI runs alone on a PR that touches only ninho/."""
import subprocess
import sys
from pathlib import Path

import pytest

from tests.marca_produto import reads_the_product

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(("text", "expected"), [
    pytest.param("from ninho.servidor.app import app\n", True, id="imports-ninho"),
    pytest.param("ROOT / 'ninho/financas/pipeline'\n", True, id="a-path-in-ninho"),
    pytest.param("from scripts import finance_workspace\n", True, id="the-pipeline-s-folder"),
    pytest.param("WS = 'workspaces/GetFinance'\n", True, id="the-workspace-s-name"),
    pytest.param("from dataforge import engine\n", False, id="only-the-engine"),
])
def test_a_file_that_names_the_product_reads_it(tmp_path, text, expected):
    path = tmp_path / "test_x.py"
    path.write_text(text, encoding="utf-8")
    assert reads_the_product("tests/test_x.py::test_a", path) is expected


def test_every_test_of_tests_ninho_reads_the_product_whatever_its_file_names(tmp_path):
    path = tmp_path / "test_x.py"
    path.write_text("x = 1\n", encoding="utf-8")
    assert reads_the_product("tests/ninho/sub/test_x.py::test_a", path)


def test_dash_p_and_dash_m_ninho_collect_only_the_tests_of_files_that_read_the_product():
    """The command of CI's tests-ninho: the plugin marks before -m deselects (tryfirst)."""
    proc = subprocess.run([sys.executable, "-m", "pytest", "-p", "tests.marca_produto", "-m", "ninho", "--collect-only",
                           "-q", "-p", "no:cacheprovider", "-o", "addopts=", "tests/test_marca_produto.py", "tests/test_dag.py"],
                          cwd=ROOT, capture_output=True, text=True, check=False)
    collected = {line.split("::")[0] for line in proc.stdout.splitlines() if "::" in line}
    assert collected == {"tests/test_marca_produto.py"}, proc.stdout + proc.stderr
