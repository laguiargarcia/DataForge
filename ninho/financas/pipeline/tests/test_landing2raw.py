import re
import sys
import polars as pl
import pytest
from pathlib import Path
from unittest.mock import patch

from ninho.financas.regras.itens import Item
from tests import _delta_util

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def run_script(name: str, argv: list[str], overrides: dict | None = None) -> dict:
    script_path = SCRIPTS / "landing" / f"{name}.py"
    code = _delta_util.compile_script(script_path)
    ns: dict = {"__file__": str(script_path)}
    _delta_util.exec_functions(ns)
    if overrides:
        ns.update(overrides)
    old_argv, sys.argv = sys.argv, ["script"] + argv
    try:
        exec(code, ns)
    except SystemExit:
        pass
    finally:
        sys.argv = old_argv
    return ns


@pytest.fixture(autouse=True)
def _pluggy_env(monkeypatch):
    monkeypatch.setenv("CLIENT_ID", "test-client")
    monkeypatch.setenv("CLIENT_SECRET", "test-secret")


def _raw_overrides(raw_root: Path) -> dict:
    """Redirect the 'raw' parquet_dir connection at a tmp directory."""
    return {
        "_connection_config": lambda name: {"type": "parquet_dir", "path": "raw/"},
        "_connection_root": lambda name: raw_root,
    }


def _partition_files(raw_root: Path, entity: str) -> list[Path]:
    return list((raw_root / entity).glob("ingestion_date=*/data.parquet"))


def _count(parquet_path: Path) -> int:
    return pl.read_parquet(str(parquet_path)).height


MOCK_ITEM = {"id": "item-111", "status": "UPDATED", "lastUpdatedAt": "2026-06-01T05:00:00.000Z"}


def test_landing2raw_writes_accounts_transactions_investments(tmp_path):
    raw_root = tmp_path / "raw"

    mock_accounts = {"results": [{"id": "acc-1", "name": "Checking", "type": "BANK"}]}
    mock_transactions = {
        "results": [{"id": "txn-1", "amount": -50.0, "date": "2026-01-15", "description": "Coffee", "category": "Food"}],
        "total": 1,
    }
    mock_investments = {
        "results": [{"id": "inv-1", "type": "FIXED_INCOME", "name": "CDB", "amount": 1000.0}],
        "total": 1,
    }

    with patch("requests.post") as mock_post, patch("requests.get") as mock_get:
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {"apiKey": "test-token"}
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.side_effect = [mock_accounts, mock_transactions, mock_investments, MOCK_ITEM]

        run_script("landing2raw", ["--target", "raw"], overrides={
            "pluggy_items": lambda: [Item(1, "item-111", "pessoa", "ativo", None)],
            **_raw_overrides(raw_root),
        })

    for entity in ("accounts", "transactions", "investments"):
        parts = _partition_files(raw_root, entity)
        assert len(parts) == 1, f"expected one {entity} partition, got {parts}"
        assert _count(parts[0]) == 1, f"expected 1 {entity} record"


def test_landing2raw_partition_stamped_with_ingestion_date(tmp_path):
    raw_root = tmp_path / "raw"

    mock_accounts = {"results": [{"id": "acc-1", "name": "Checking", "type": "BANK"}]}
    mock_transactions = {"results": [{"id": "txn-1", "amount": -1.0, "date": "2026-01-15"}], "total": 1}
    mock_investments = {"results": [], "total": 0}

    with patch("requests.post") as mock_post, patch("requests.get") as mock_get:
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {"apiKey": "test-token"}
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.side_effect = [mock_accounts, mock_transactions, mock_investments, MOCK_ITEM]

        run_script("landing2raw", ["--target", "raw"], overrides={
            "pluggy_items": lambda: [Item(1, "item-111", "pessoa", "ativo", None)],
            **_raw_overrides(raw_root),
        })

    parts = _partition_files(raw_root, "transactions")
    assert len(parts) == 1
    # partition directory must be the hive-style ingestion_date=YYYY-MM-DD stamp
    assert parts[0].parent.name.startswith("ingestion_date=")
    # the written records must carry ingested_at
    cols = pl.read_parquet(str(parts[0])).columns
    assert "ingested_at" in cols


def test_landing2raw_stamps_ingested_at_as_the_fetch_instant(tmp_path):
    # df-5exw.1: ingested_at is the fetch, the UTC instant of the run in a fixed-width format that
    # orders as text; its first 10 characters are the day that names the partition.
    raw_root = tmp_path / "raw"
    mock_accounts = {"results": [{"id": "acc-1", "name": "Checking", "type": "BANK"}]}
    mock_transactions = {"results": [{"id": "txn-1", "amount": -1.0, "date": "2026-01-15"}], "total": 1}
    mock_investments = {"results": [], "total": 0}

    with patch("requests.post") as mock_post, patch("requests.get") as mock_get:
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {"apiKey": "test-token"}
        mock_get.return_value.status_code = 200
        mock_get.return_value.json.side_effect = [mock_accounts, mock_transactions, mock_investments, MOCK_ITEM]

        run_script("landing2raw", ["--target", "raw"], overrides={
            "pluggy_items": lambda: [Item(1, "item-111", "pessoa", "ativo", None)],
            **_raw_overrides(raw_root),
        })

    part = _partition_files(raw_root, "transactions")[0]
    (val,) = pl.read_parquet(str(part))["ingested_at"].unique().to_list()
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z", val), val
    assert part.parent.name == f"ingestion_date={val[:10]}"


def test_landing2raw_fails_on_a_failed_item(tmp_path):
    # df-ahua.10.1: a failed Pluggy call fails the run (it used to skip the item and end with success).
    raw_root = tmp_path / "raw"
    overrides = {"pluggy_items": lambda: [Item(1, "item-111", "pessoa", "ativo", None)], **_raw_overrides(raw_root)}

    with patch("requests.post") as mock_post, patch("requests.get") as mock_get:
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {"apiKey": "test-token"}
        mock_get.return_value.status_code = 500
        mock_get.return_value.text = "Server Error"

        with pytest.raises(RuntimeError, match="GET /accounts answered HTTP 500"):
            run_script("landing2raw", ["--target", "raw"], overrides=overrides)

    # nothing fetched -> no partitions written at all
    assert not raw_root.exists() or not list(raw_root.glob("*/ingestion_date=*/data.parquet"))
