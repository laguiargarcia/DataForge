"""The mark `ninho`: the tests of tests/ that read the product (df-8x0m.23.14.7.1).

Every test of tests/ninho/ and of each file whose text names a product (NAMES_THE_PRODUCT, the same words
test_core_sem_financas.py refuses in the engine's own tests) carries it; no file writes it. On a PR that
touches only ninho/, CI skips the engine's jobs and runs these alone (df-8x0m.23.14.7):

    pytest tests -p tests.marca_produto -m 'ninho and not integration'

It marks too much rather than too little; what a file reads without naming it is not seen. Loaded only by
`-p`, never by tests/conftest.py: the engine's conftest names no product, and the mutation sandbox, which
copies the conftest, needs nothing more.
"""
import re
from pathlib import Path

import pytest

NAMES_THE_PRODUCT = re.compile(rb"pluggy|getfinance|ninho|financ|fatura|fact_transaction", re.I)
TESTS_OF_NINHO = "tests/ninho/"


def reads_the_product(nodeid: str, path: Path) -> bool:
    return nodeid.startswith(TESTS_OF_NINHO) or NAMES_THE_PRODUCT.search(path.read_bytes()) is not None


def pytest_configure(config):
    config.addinivalue_line("markers", "ninho: reads the product (tests/ninho/ and the tests that name it)")


@pytest.hookimpl(tryfirst=True)   # before -m deselects by marks
def pytest_collection_modifyitems(items):
    seen: dict[Path, bool] = {}
    for item in items:
        if seen.setdefault(item.path, reads_the_product(item.nodeid, item.path)):
            item.add_marker(pytest.mark.ninho)
