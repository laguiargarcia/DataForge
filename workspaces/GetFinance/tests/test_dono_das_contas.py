"""The owner of today reaches the tables an "apply" does not rebuild (df-8x0m.23.6.8.17)."""
from pathlib import Path

import polars as pl
import pytest
from deltalake import DeltaTable

from dataforge.parser import load_job
from tests import _delta_util

WORKSPACE = Path(__file__).resolve().parent.parent
TABLES = ["fact_transaction", "extrato", "extrato_saldos", "extrato_arquivos"]


def _seed(tmp_path: Path, owners: dict) -> None:
    """dim_account with `owners` (account_uuid -> pessoa) and the four tables with one row of each of three
    accounts, all stamped with the owner of a past daily run; the third account is not in dim_account."""
    _delta_util.seed(tmp_path, "curated", "dim_account", pl.DataFrame(
        {"account_uuid": list(owners), "pessoa": list(owners.values())},
        schema={"account_uuid": pl.Utf8, "pessoa": pl.Utf8}))
    for table in TABLES:
        _delta_util.seed(tmp_path, "curated", table, pl.DataFrame(
            {"account_uuid": ["conta-a", "conta-a", "conta-b", "conta-sumida"],
             "pessoa": ["pessoa-velha", "pessoa-velha", "pessoa-velha", "pessoa-velha"],
             "valor": [1.0, 2.0, 3.0, 4.0]},
            schema={"account_uuid": pl.Utf8, "pessoa": pl.Utf8, "valor": pl.Float64}))


def _run(tmp_path: Path) -> None:
    _delta_util.run_script("cleansed2curated", "dono_das_contas", ["--target", "curated"], tmp_path)


def _version(tmp_path: Path, table: str) -> int:
    return DeltaTable(str(tmp_path / "curated" / table)).version()


@pytest.mark.parametrize("table", TABLES)
def test_each_row_takes_the_owner_of_today_and_nothing_else_changes(tmp_path, table):
    _seed(tmp_path, {"conta-a": "pessoa-nova", "conta-b": None})
    _run(tmp_path)
    assert _delta_util.read(tmp_path, "curated", table).sort("valor").to_dicts() == [
        {"account_uuid": "conta-a", "pessoa": "pessoa-nova", "valor": 1.0},
        {"account_uuid": "conta-a", "pessoa": "pessoa-nova", "valor": 2.0},
        {"account_uuid": "conta-b", "pessoa": None, "valor": 3.0},            # the mark was taken off
        {"account_uuid": "conta-sumida", "pessoa": "pessoa-velha", "valor": 4.0},   # not in dim_account: kept
    ]


@pytest.mark.parametrize("table", TABLES)
def test_an_apply_that_changes_no_owner_writes_no_version(tmp_path, table):
    _seed(tmp_path, {"conta-a": "pessoa-velha", "conta-b": "pessoa-velha"})
    before = _version(tmp_path, table)
    _run(tmp_path)
    assert _version(tmp_path, table) == before
    _delta_util.seed(tmp_path, "curated", "dim_account", pl.DataFrame(
        {"account_uuid": ["conta-a", "conta-b"], "pessoa": ["pessoa-nova", "pessoa-velha"]}))
    _run(tmp_path)
    assert _version(tmp_path, table) == before + 1
    _run(tmp_path)
    assert _version(tmp_path, table) == before + 1


def test_a_table_that_does_not_exist_is_left_alone(tmp_path):
    _delta_util.seed(tmp_path, "curated", "dim_account", pl.DataFrame(
        {"account_uuid": ["conta-a"], "pessoa": ["pessoa-nova"]}))
    _run(tmp_path)
    assert [t for t in TABLES if (tmp_path / "curated" / t).exists()] == []


def test_the_apply_job_stamps_the_owner_after_dim_account_and_before_what_reads_it():
    tasks = {t.name: t for t in load_job(WORKSPACE, "reclassificar").tasks}
    assert [d.task for d in tasks["dono_das_contas"].depends_on] == ["dim_accounts"]
    assert [d.task for d in tasks["dim_investments"].depends_on] == ["dono_das_contas"]
