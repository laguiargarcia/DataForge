import re

import pytest
import polars as pl
from pathlib import Path

from tests import _delta_util

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def _load_functions(tmp_path):
    ns = {"__file__": str(SCRIPTS / "functions" / "functions.py")}
    _delta_util.exec_functions(ns)
    ns["_connection_root"] = lambda layer: tmp_path / layer  # seam: point layers at tmp
    return ns


def test_overwrite_then_read_roundtrip(tmp_path):
    ns = _load_functions(tmp_path)
    df = pl.DataFrame({"id": ["a", "b"], "v": [1, 2]})
    ns["write_delta_overwrite"]("cleansed", "accounts", df)
    got = ns["read_delta_table"]("cleansed", "accounts").sort("id")
    assert got.to_dicts() == [{"id": "a", "v": 1}, {"id": "b", "v": 2}]


def test_upsert_creates_then_merges(tmp_path):
    ns = _load_functions(tmp_path)
    ns["upsert_delta_table"]("curated", "fact", pl.DataFrame({"k": [1], "d": ["x"], "v": [10]}), ["k", "d"])
    ns["upsert_delta_table"]("curated", "fact", pl.DataFrame({"k": [1, 1], "d": ["y", "x"], "v": [99, 11]}), ["k", "d"])
    got = ns["read_delta_table"]("curated", "fact").sort(["k", "d"])
    assert got.to_dicts() == [
        {"k": 1, "d": "x", "v": 11},   # updated
        {"k": 1, "d": "y", "v": 99},   # inserted
    ]


def test_upsert_adds_a_new_source_column_to_the_existing_table(tmp_path):
    # df-ahua.3.5: the MERGE used to drop a column the table did not have yet, with no error.
    ns = _load_functions(tmp_path)
    ns["upsert_delta_table"]("cleansed", "t", pl.DataFrame({"k": [1, 2], "v": [10, 20]}), ["k"])
    ns["upsert_delta_table"]("cleansed", "t", pl.DataFrame({"k": [2, 3], "v": [21, 30], "c": ["b", "c"]}), ["k"])
    got = ns["read_delta_table"]("cleansed", "t").sort("k")
    assert got.to_dicts() == [
        {"k": 1, "v": 10, "c": None},
        {"k": 2, "v": 21, "c": "b"},
        {"k": 3, "v": 30, "c": "c"},
    ]



@pytest.mark.parametrize("source, reason", [
    (pl.DataFrame({"k": [2]}), "missing columns: ['v']"),
    (pl.DataFrame({"k": [2], "v": [1.5]}), "v (Int64 -> Float64)"),
    (pl.DataFrame({"k": [2], "v": ["x"]}), "v (Int64 -> String)"),
])
def test_upsert_refuses_a_missing_or_retyped_column_and_keeps_the_table(tmp_path, source, reason):
    # A float merged into an integer column was truncated (1.5 -> 1) with no error.
    ns = _load_functions(tmp_path)
    ns["upsert_delta_table"]("cleansed", "t", pl.DataFrame({"k": [1, 2], "v": [10, 20]}), ["k"])
    with pytest.raises(ValueError, match=re.escape(reason)):
        ns["upsert_delta_table"]("cleansed", "t", source, ["k"])
    assert ns["read_delta_table"]("cleansed", "t").sort("k").to_dicts() == [{"k": 1, "v": 10}, {"k": 2, "v": 20}]


# --- the owner of each account (df-8x0m.23.6.8.4) ---------------------------------------------------

def test_with_owner_keeps_every_row_in_order_and_an_account_without_owner_gets_null(tmp_path):
    ns = _load_functions(tmp_path)
    df = pl.DataFrame({"id": ["3", "1", "2", "4"], "account_uuid": ["b", "a", None, "a"],
                       "pessoa": ["velha", "velha", "velha", "velha"]})
    out = ns["with_owner"](df, {"a": "pessoa-ana"})
    assert out.rows() == [("3", "b", None), ("1", "a", "pessoa-ana"), ("2", None, None), ("4", "a", "pessoa-ana")]
    assert ns["with_owner"](df.clear(), {"a": "pessoa-ana"}).schema["pessoa"] == pl.String


def test_per_owner_gives_each_owner_only_its_rows_and_puts_them_back_in_order(tmp_path):
    """df-8x0m.23.6.8.5: classify and the balance check apply each person's edits to that person's rows."""
    ns = _load_functions(tmp_path)
    df = pl.DataFrame({"id": ["1", "2", "3", "4", "5"], "pessoa": ["ana", None, "beto", "ana", None]})
    seen = {}

    def apply(owner, rows):
        seen[owner] = rows["id"].to_list()
        return rows.filter(pl.col("id") != "4").with_columns(pl.lit(owner).alias("by"))

    out = ns["per_owner"](df, apply)
    assert seen == {"ana": ["1", "4"], None: ["2", "5"], "beto": ["3"]}
    assert out.rows() == [("1", "ana", "ana"), ("2", None, None), ("3", "beto", "beto"), ("5", None, None)]
    # no rows: the rows nobody owns, empty, so the result still has every column
    assert ns["per_owner"](df.clear(), apply).columns == ["id", "pessoa", "by"]


def test_account_owners_reads_dim_account_and_one_from_before_the_column_has_none(tmp_path):
    ns = _load_functions(tmp_path)
    dim = pl.DataFrame({"account_uuid": ["a", "b"], "pessoa": ["pessoa-ana", None]})
    assert ns["account_owners"](dim) == {"a": "pessoa-ana"}
    assert ns["account_owners"](dim.drop("pessoa")) == {}
