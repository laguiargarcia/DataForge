"""The mark `ninho` (tests/marca_produto.py, df-8x0m.23.14.7.1): what CI runs alone on a PR that touches only ninho/."""
import pytest

from tests.marca_produto import reads_the_product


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


def test_collection_marks_the_tests_of_a_file_that_reads_the_product(request):
    assert request.node.get_closest_marker("ninho") is not None
