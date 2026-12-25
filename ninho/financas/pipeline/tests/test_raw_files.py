"""The readers of raw that write a table give the same one whether a day's fetches are in one file (the days before
df-8x0m.23.78) or in one file each. novidade.py is in test_novidade.py; the balance check reads through the same
raw_files, all files in one frame."""
import polars as pl
import pytest
from polars.testing import assert_frame_equal

from tests import _delta_util
from tests import _fake_pluggy as fp

DAY = "2026-06-15"
FETCHES = (f"{DAY}T06:00:00.000000Z", f"{DAY}T20:00:00.000000Z")
READERS = (("raw2cleansed", "raw2cleansed_accounts", "cleansed"), ("raw2cleansed", "raw2cleansed", "cleansed"),
           ("raw2cleansed", "raw2cleansed_bills", "cleansed"), ("raw2cleansed", "raw2cleansed_investments", "cleansed"),
           ("cleansed2curated", "fact_balance_snapshot", "curated"))


def _rows(n, fetch):
    """The day's n-th fetch: the balances and the item's status change, and a transaction comes in."""
    account = {"accountId": "acc-2", "accountName": "Cartão"}
    return {
        "accounts": [fp.account("acc-1", balance=100.0 + n), fp.account("acc-2", "CREDIT", balance=50.0 + n)],
        "transactions": [{**fp.txn(f"t-{i}", 10.0 + i, type="DEBIT", date="2026-06-10T03:00:00.000Z"), **account} for i in range(n + 2)],
        "bills": [{**fp.bill("b-1", totalAmount=250.0 + n, dueDate="2026-07-10T00:00:00.000Z"), **account}],
        "investments": [{**fp.investment("i-1", balance=1000.0 + n, date="2026-06-14T00:00:00.000Z"), "itemId": "item-a"}],
        "items": [{"id": "item-a", "item": "1", "status": ("LOGIN_ERROR", "UPDATED")[n], "lastUpdatedAt": fetch}],
    }


def _tables(root):
    dim = pl.DataFrame({"account_uuid": ["conta", "cartao"], "pluggy_account_id": ["acc-1", "acc-2"],
                        "name": ["a", "b"], "institution": ["Banco Fictício"] * 2, "type": ["BANK", "CREDIT"],
                        "currency": ["BRL"] * 2})
    _delta_util.seed(root, "curated", "dim_account", dim)
    for layer_dir, script, target in READERS:
        _delta_util.run_script(layer_dir, script, ["--source", "raw", "--target", target], root)
    return {log.parent.relative_to(root).as_posix(): pl.read_delta(str(log.parent))
            for log in sorted(root.glob("*/*/_delta_log"))}


@pytest.fixture
def layouts(tmp_path):
    one, each = tmp_path / "one", tmp_path / "each"
    fetches = [{e: [{**r, "ingested_at": f} for r in rows] for e, rows in _rows(n, f).items()}
               for n, f in enumerate(FETCHES)]
    for entity in fetches[0]:
        fp.write_partition(one / "raw", entity, DAY, fetches[0][entity] + fetches[1][entity])
        later = fp.write_partition(each / "raw", entity, DAY, fetches[1][entity])
        later.rename(later.with_name("data_002.parquet"))
        fp.write_partition(each / "raw", entity, DAY, fetches[0][entity])
    return one, each


def test_the_readers_give_the_same_tables_with_one_file_per_fetch(layouts):
    one, each = map(_tables, layouts)
    assert one.keys() == each.keys()
    for table, frame in one.items():
        assert_frame_equal(each[table], frame, check_row_order=False)
    assert each["curated/fact_balance_snapshot"].sort("balance")["balance"].to_list() == [51.0, 101.0]   # the last fetch
    assert each["cleansed/items"]["status"].to_list() == ["UPDATED"]
