"""The engine names no product: neither dataforge/ nor the engine's own tests (df-8x0m.23.14.6).

The finance product and ninho live outside the engine (docs/architecture-v2/README.md,
"Dependencies"), so any file of the package, Python or not, and any test of the engine that names
one is a rule, a default or a fixture that exists for that product only.
"""
from fnmatch import fnmatch
from pathlib import Path

import dataforge
from tests.marca_produto import NAMES_THE_PRODUCT as PRODUCT

TESTS = Path(__file__).parent

# Tests of the repo's tooling, which knows the product by name to do its job.
TOOLING = (
    "ninho/*",                   # ninho's own tests
    "test_core_sem_financas.py",  # this test, which spells the words it refuses
    "leakguard_fixtures.py", "test_leakguard*.py",  # the leak guard reads the finance workspace
    "test_finance_workspace.py",  # the repo tools' one pointer to the finance workspace
    "test_arquitetura_*.py",     # the architecture model names every box, the product's included
    "test_ci_*.py",              # CI has jobs per product (tests-getfinance, telas-ninho)
    "test_prod_*.py", "test_update_prod.py",  # the deploy mirrors GetFinance and runs ninho
    "test_packages.py",          # the build makes the engine's wheel and the product's
    "test_quality_gate.py",      # the gate's rules know the workspace's paths
    "test_beads_check.py",       # bead labels and C4 boxes name the product
    "test_beads_avisos_financas.py",  # the finance job's notices become beads of the product
    "test_testloop_affected.py",  # the mutation tool follows the imports of the product's package
    "marca_produto.py", "test_marca_produto.py",  # the mark of the tests that name the product
    "test_pr_open.py", "test_pr_watch.py",  # the PR tools push with the finance data and ask ninho's routes
    "test_review_trigger.py",    # the review trigger names the login and database files of ninho
    "test_sessions_finance_data.py",  # the session hook exports the finance data for the leak guard
)


def _files_naming_a_product(root: Path) -> list[str]:
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*")
                  if p.is_file() and "__pycache__" not in p.parts and PRODUCT.search(p.read_bytes()))


def test_core_names_no_product():
    assert _files_naming_a_product(Path(dataforge.__file__).parent) == []


def test_engine_tests_name_no_product():
    hits = [f for f in _files_naming_a_product(TESTS) if not any(fnmatch(f, g) for g in TOOLING)]
    assert hits == []
