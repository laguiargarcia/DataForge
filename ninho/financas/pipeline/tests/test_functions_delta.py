import os
import re

import pytest
import polars as pl
import yaml
from deltalake import DeltaTable
from hypothesis import given, settings
from hypothesis import strategies as st
from pathlib import Path

from tests import _delta_util

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def _load_functions(tmp_path):
    ns = {"__file__": str(SCRIPTS / "functions" / "functions.py")}
    _delta_util.exec_functions(ns)
    ns["_connection_root"] = lambda layer: tmp_path / layer  # seam: point layers at tmp
    return ns


def _real_roots():
    """functions.py with its real _workspace_root (this workspace) and connections.yaml: no seam."""
    return _delta_util.exec_functions({"__file__": str(SCRIPTS / "functions" / "functions.py")})


def test_connections_join_the_state_folder_the_engine_passes(tmp_path, monkeypatch):
    """df-8x0m.23.14.13.4: the lake lives in the state folder; connections.yaml is still read from the code."""
    monkeypatch.setenv("DATAFORGE_WORKSPACE_STATE", str(tmp_path))
    ns = _real_roots()
    assert ns["_connection_root"]("raw") == tmp_path / "data" / "raw"
    assert ns["_connection_root"]("avisos") == tmp_path / "data" / "avisos"
    assert ns["_workspace_root"]() == SCRIPTS.parent


def test_without_a_state_folder_the_connections_join_the_workspace(monkeypatch):
    monkeypatch.delenv("DATAFORGE_WORKSPACE_STATE", raising=False)
    ns = _real_roots()
    assert ns["_connection_root"]("raw") == SCRIPTS.parent / "data" / "raw"


def test_a_state_folder_at_the_workspace_depth_keeps_the_app_database_and_backups_where_they_were(
        tmp_path, monkeypatch):
    """The plan's state folder, <home>/ninho-dados/financas, is two levels under <home> like prod's workspace
    (<prod>/workspaces/GetFinance). The connection paths and the backup's destino are written for that
    depth; this pins where they land from the state folder, so moving it to another depth shows up here."""
    home = tmp_path / "home"
    monkeypatch.setenv("DATAFORGE_WORKSPACE_STATE", str(home / "ninho-dados" / "financas"))
    ns = _real_roots()
    assert Path(os.path.normpath(ns["_connection_root"]("banco_app"))) == home / "ninho-dados" / "ninho.db"
    assert Path(os.path.normpath(ns["_connection_root"]("extratos"))) == home / "ninho-dados" / "extratos"
    destino = yaml.safe_load((SCRIPTS.parent / "jobs" / "backup" / "job.yaml").read_text(encoding="utf-8"))[
        "tasks"][0]["params"]["destino"]
    assert Path(os.path.normpath(ns["_state_root"]() / destino)) == tmp_path / "_backups" / "GetFinance"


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


def test_account_owners_reads_dim_account_and_one_without_the_column_stops_the_run(tmp_path):
    # df-8x0m.23.6.8.15: 'no owner column' read as 'nobody owns anything' emptied every screen in silence.
    ns = _load_functions(tmp_path)
    dim = pl.DataFrame({"account_uuid": ["a", "b"], "pessoa": ["pessoa-ana", None]})
    assert ns["account_owners"](dim) == {"a": "pessoa-ana"}
    sem_coluna = dim.drop("pessoa")
    with pytest.raises(pl.exceptions.ColumnNotFoundError, match="pessoa"):
        ns["account_owners"](sem_coluna)


# --- the owner of each bank connection (df-8x0m.23.6.8.13) ------------------------------------------

_DONO = st.sampled_from([None, "pessoa-ana", "pessoa-bia"])


@settings(max_examples=100, deadline=None)
@given(itens=st.lists(st.lists(_DONO, min_size=1, max_size=3), max_size=4))
def test_a_connection_has_an_owner_only_when_all_its_accounts_have_that_one_owner(tmp_path_factory, itens):
    ns = _load_functions(tmp_path_factory.mktemp("f"))
    contas = [(f"item-{i}", f"acc-{i}-{j}", dono) for i, donos in enumerate(itens) for j, dono in enumerate(donos)]
    ids = pl.DataFrame([(c, item, c) for item, c, _ in contas], schema={c: pl.String for c in ("id", "itemId", "current_id")},
                       orient="row")
    dim = pl.DataFrame([(f"u-{c}", c, dono) for _, c, dono in contas],
                       schema={"account_uuid": pl.String, "pluggy_account_id": pl.String, "pessoa": pl.String},
                       orient="row")
    esperado = {f"item-{i}": donos[0] for i, donos in enumerate(itens) if donos[0] and set(donos) == {donos[0]}}
    assert ns["item_owners"](ids, dim) == esperado


def test_an_old_account_id_counts_as_its_current_account(tmp_path):
    ns = _load_functions(tmp_path)
    ids = pl.DataFrame({"id": ["acc-velha", "acc-nova"], "itemId": ["item-x", "item-x"],
                        "current_id": ["acc-nova", "acc-nova"]})
    dim = pl.DataFrame({"account_uuid": ["u-1"], "pluggy_account_id": ["acc-nova"], "pessoa": ["pessoa-ana"]})
    assert ns["item_owners"](ids, dim) == {"item-x": "pessoa-ana"}


def test_update_delta_columns_sets_every_matching_row_and_adds_the_column(tmp_path):
    ns = _load_functions(tmp_path)
    ns["upsert_delta_table"]("curated", "t", pl.DataFrame({"k": ["a", "a", "b"], "d": [1, 2, 1]}), ["k", "d"])
    ns["update_delta_columns"]("curated", "t", pl.DataFrame({"k": ["a", "c"], "pessoa": ["pessoa-ana", "x"]}), ["k"])
    assert ns["read_delta_table"]("curated", "t").sort("k", "d").rows() == [
        ("a", 1, "pessoa-ana"), ("a", 2, "pessoa-ana"), ("b", 1, None)]
    versao = DeltaTable(str(tmp_path / "curated" / "t")).version()
    ns["update_delta_columns"]("curated", "t", pl.DataFrame({"k": ["a", "c"], "pessoa": ["pessoa-ana", "x"]}), ["k"])
    assert DeltaTable(str(tmp_path / "curated" / "t")).version() == versao, "nothing changes: no new version"
    ns["update_delta_columns"]("curated", "t", pl.DataFrame({"k": ["b"], "pessoa": ["pessoa-bia"]}), ["k"])
    assert ns["read_delta_table"]("curated", "t").sort("k", "d")["pessoa"].to_list() == [
        "pessoa-ana", "pessoa-ana", "pessoa-bia"]
    ns["update_delta_columns"]("curated", "nenhuma", pl.DataFrame({"k": ["a"], "pessoa": ["x"]}), ["k"])
    assert not ns["delta_table_exists"]("curated", "nenhuma")
