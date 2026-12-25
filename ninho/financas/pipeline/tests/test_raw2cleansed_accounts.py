import json
import sqlite3
from contextlib import closing

import polars as pl
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pathlib import Path

from ninho.financas.regras import itens
from tests import _delta_util

ACC_RAW_COLS = ["id", "itemId", "type", "subtype", "name", "balance",
                "currencyCode", "number", "creditData", "bankData", "ingested_at"]


def _write_partition(raw_root: Path, records: list[dict], ingestion_date: str,
                     cols: list[str] = ACC_RAW_COLS) -> None:
    part_dir = raw_root / "accounts" / f"ingestion_date={ingestion_date}"
    part_dir.mkdir(parents=True, exist_ok=True)
    out = part_dir / "data.parquet"
    data = {c: [(str(r.get(c)) if r.get(c) is not None else None) for r in records] for c in cols}
    pl.DataFrame(data, schema={c: pl.Utf8 for c in cols}).write_parquet(str(out))


def _run(tmp_path: Path) -> None:
    _delta_util.run_script("raw2cleansed", "raw2cleansed_accounts",
                           ["--source", "raw", "--target", "cleansed"], tmp_path)


def _read_accounts(tmp_path: Path) -> list[dict]:
    df = _delta_util.read(tmp_path, "cleansed", "accounts").sort("id")
    return df.to_dicts()


def test_accounts_latest_per_id_wins(tmp_path):
    raw = tmp_path / "raw"
    _write_partition(raw, [
        {"id": "acc-1", "itemId": "item-A", "type": "BANK", "subtype": "CHECKING",
         "name": "Checking", "balance": "100.0", "currencyCode": "BRL",
         "ingested_at": "2026-01-01T00:00:00Z"},
    ], "2026-01-01")
    _write_partition(raw, [
        {"id": "acc-1", "itemId": "item-A", "type": "BANK", "subtype": "CHECKING",
         "name": "Checking", "balance": "250.0", "currencyCode": "BRL",
         "ingested_at": "2026-01-02T00:00:00Z"},
    ], "2026-01-02")
    _run(tmp_path)
    rows = _read_accounts(tmp_path)
    assert len(rows) == 1, f"expected one deduped account, got {rows}"
    assert rows[0]["balance"] == 250.0, "latest ingested_at must win"


def test_balance_cast_to_double(tmp_path):
    raw = tmp_path / "raw"
    _write_partition(raw, [
        {"id": "acc-1", "itemId": "item-A", "type": "BANK", "subtype": "CHECKING",
         "name": "Checking", "balance": "1174.30", "currencyCode": "BRL",
         "ingested_at": "2026-01-01T00:00:00Z"},
    ], "2026-01-01")
    _run(tmp_path)
    df = _delta_util.read(tmp_path, "cleansed", "accounts")
    assert df.schema["balance"] == pl.Float64
    assert df["balance"][0] == 1174.30


def test_carries_native_itemId(tmp_path):
    raw = tmp_path / "raw"
    _write_partition(raw, [
        {"id": "acc-1", "itemId": "item-XYZ", "type": "BANK", "subtype": "CHECKING",
         "name": "Checking", "balance": "10.0", "currencyCode": "BRL",
         "ingested_at": "2026-01-01T00:00:00Z"},
    ], "2026-01-01")
    _run(tmp_path)
    rows = _read_accounts(tmp_path)
    assert "itemId" in rows[0], "cleansed.accounts must carry the institution FK"
    assert rows[0]["itemId"] == "item-XYZ"


def test_currency_renamed_from_currencyCode(tmp_path):
    raw = tmp_path / "raw"
    _write_partition(raw, [
        {"id": "acc-1", "itemId": "item-A", "type": "BANK", "subtype": "CHECKING",
         "name": "Checking", "balance": "10.0", "currencyCode": "BRL",
         "ingested_at": "2026-01-01T00:00:00Z"},
    ], "2026-01-01")
    _run(tmp_path)
    rows = _read_accounts(tmp_path)
    assert "currency" in rows[0]
    assert "currencyCode" not in rows[0]
    assert rows[0]["currency"] == "BRL"


def test_both_account_types_present(tmp_path):
    raw = tmp_path / "raw"
    _write_partition(raw, [
        {"id": "acc_bank", "itemId": "item-A", "type": "BANK", "subtype": "CHECKING_ACCOUNT",
         "name": "Conta", "balance": "500.0", "currencyCode": "BRL",
         "ingested_at": "2026-01-01T00:00:00Z"},
        {"id": "acc_card", "itemId": "item-A", "type": "CREDIT", "subtype": "CREDIT_CARD",
         "name": "Cartao", "balance": "1174.30", "currencyCode": "BRL",
         "creditData": "{'availableCreditLimit': 1725.70, 'creditLimit': 2900}",
         "ingested_at": "2026-01-01T00:00:00Z"},
    ], "2026-01-01")
    _run(tmp_path)
    rows = {r["id"]: r for r in _read_accounts(tmp_path)}
    assert rows["acc_bank"]["type"] == "BANK"
    assert rows["acc_card"]["type"] == "CREDIT"
    assert "availableCreditLimit" in rows["acc_card"]["creditData"]


def test_bank_only_item_without_creditData_column(tmp_path):
    # A bank-only item: raw partitions have NO creditData column at all (Pluggy omits it; the
    # raw writer only emits keys that appear). The script must still produce a row, with the
    # absent blob projected as NULL.
    raw = tmp_path / "raw"
    bank_only_cols = ["id", "itemId", "type", "subtype", "name", "balance",
                      "currencyCode", "number", "bankData", "ingested_at"]
    _write_partition(raw, [
        {"id": "acc-bank", "itemId": "item-A", "type": "BANK", "subtype": "CHECKING_ACCOUNT",
         "name": "Conta", "balance": "500.0", "currencyCode": "BRL", "number": "12345123-6",
         "bankData": "{'transferNumber': '901/0001/12345123-6', 'closingBalance': 500.0}",
         "ingested_at": "2026-01-01T00:00:00Z"},
    ], "2026-01-01", cols=bank_only_cols)
    _run(tmp_path)
    rows = _read_accounts(tmp_path)
    assert len(rows) == 1
    assert rows[0]["id"] == "acc-bank"
    assert rows[0]["creditData"] is None


def test_empty_glob_creates_empty_typed_table(tmp_path):
    # No raw accounts partition at all → the glob matches nothing. Accounts are rebuilt every
    # run (SCD1 overwrite), so the script must still ship an empty, correctly-typed cleansed
    # table (mirrors raw2cleansed_investments) rather than crash on pl.concat([]).
    (tmp_path / "raw").mkdir(parents=True, exist_ok=True)
    _run(tmp_path)
    df = _delta_util.read(tmp_path, "cleansed", "accounts")
    assert df.height == 0
    assert df.columns == ["id", "itemId", "type", "subtype", "number", "transfer_number",
                          "name", "balance", "currency", "creditData", "ingested_at"]
    assert df.schema["balance"] == pl.Float64
    for c in ("id", "itemId", "type", "subtype", "number", "transfer_number",
              "name", "currency", "creditData", "ingested_at"):
        assert df.schema[c] == pl.Utf8
    ids = _delta_util.read(tmp_path, "cleansed", "account_ids")
    assert (ids.height, ids.columns) == (0, ["id", "itemId", "current_id"]), "dim_investments reads it"


def test_carries_number_subtype_transfer_number(tmp_path):
    # D3: number, subtype, and transfer_number now flow to cleansed (the natural-key derivation
    # reads them). transfer_number is parsed out of the bankData repr blob.
    raw = tmp_path / "raw"
    _write_partition(raw, [
        {"id": "a1", "itemId": "i", "type": "BANK", "subtype": "CHECKING_ACCOUNT",
         "name": "Conta", "balance": "1.0", "currencyCode": "BRL", "number": "12345123-6",
         "bankData": "{'transferNumber': '901/0001/12345123-6', 'closingBalance': 1.0}",
         "ingested_at": "2026-01-01"},
    ], "2026-01-01")
    _run(tmp_path)
    r = _read_accounts(tmp_path)[0]
    assert r["subtype"] == "CHECKING_ACCOUNT"
    assert r["number"] == "12345123-6"
    assert r["transfer_number"] == "901/0001/12345123-6"


def test_transfer_number_none_for_credit(tmp_path):
    # CREDIT card has no bankData (None) → transfer_number parses to None, not a crash.
    raw = tmp_path / "raw"
    _write_partition(raw, [
        {"id": "card", "itemId": "i", "type": "CREDIT", "subtype": "CREDIT_CARD",
         "name": "Cartao", "balance": "100.0", "currencyCode": "BRL", "number": "7781",
         "creditData": "{'level': 'GOLD'}", "ingested_at": "2026-01-01"},
    ], "2026-01-01")
    _run(tmp_path)
    r = _read_accounts(tmp_path)[0]
    assert r["transfer_number"] is None
    assert r["number"] == "7781"
    assert r["subtype"] == "CREDIT_CARD"


def test_malformed_bankData_transfer_number_none(tmp_path):
    # A malformed bankData blob must not crash; transfer_number degrades to None.
    raw = tmp_path / "raw"
    _write_partition(raw, [
        {"id": "a1", "itemId": "i", "type": "BANK", "subtype": "CHECKING_ACCOUNT",
         "name": "Conta", "balance": "1.0", "currencyCode": "BRL", "number": "123",
         "bankData": "not-a-dict", "ingested_at": "2026-01-01"},
    ], "2026-01-01")
    _run(tmp_path)
    r = _read_accounts(tmp_path)[0]
    assert r["transfer_number"] is None


def _bank(account_id, item, day, number="12345123-6", bank="901"):
    return {"id": account_id, "itemId": item, "type": "BANK", "subtype": "CHECKING_ACCOUNT",
            "name": "Conta", "balance": "10.0", "currencyCode": "BRL", "number": number,
            "bankData": f"{{'transferNumber': '{bank}/0001/{number}'}}", "ingested_at": day}


def _card(account_id, item, day, number="7781"):
    return {"id": account_id, "itemId": item, "type": "CREDIT", "subtype": "CREDIT_CARD",
            "name": "Cartao", "balance": "5.0", "currencyCode": "BRL", "number": number,
            "ingested_at": day}


def test_reconnected_account_is_one_account_under_its_new_id(tmp_path):
    # df-plnmm: after a Pluggy delete-and-recreate the same accounts come back under new ids and a
    # new item. cleansed keeps one row of each, the new id's; the card follows its item's bank.
    raw = tmp_path / "raw"
    _write_partition(raw, [_bank("acc-old", "item-old", "2026-01-01"),
                           _card("card-old", "item-old", "2026-01-01")], "2026-01-01")
    _write_partition(raw, [_bank("acc-new", "item-new", "2026-01-02"),
                           _card("card-new", "item-new", "2026-01-02")], "2026-01-02")
    _run(tmp_path)
    assert [(r["id"], r["itemId"]) for r in _read_accounts(tmp_path)] == [
        ("acc-new", "item-new"), ("card-new", "item-new")]
    # account_ids keeps every id raw ever had, with its item and its current id.
    assert _delta_util.read(tmp_path, "cleansed", "account_ids").sort("id").rows() == [
        ("acc-new", "item-new", "acc-new"), ("acc-old", "item-old", "acc-new"),
        ("card-new", "item-new", "card-new"), ("card-old", "item-old", "card-new")]


def _run_dim(tmp_path: Path) -> None:
    cfg = tmp_path / "institutions.yaml"
    cfg.write_text("banks: {'901': Banco Ficticio}\n", encoding="utf-8")
    _delta_util.run_script("cleansed2curated", "cleansed2curated_accounts",
                           ["--source", "cleansed", "--target", "curated", "--institutions-config", str(cfg)],
                           tmp_path)


def test_dim_account_has_one_row_for_a_reconnected_account(tmp_path):
    # The two tasks in sequence: before df-plnmm the second one failed on "account_uuid is not unique".
    raw = tmp_path / "raw"
    _write_partition(raw, [_bank("acc-old", "item-old", "2026-01-01")], "2026-01-01")
    _write_partition(raw, [_bank("acc-new", "item-new", "2026-01-02")], "2026-01-02")
    _run(tmp_path)
    _run_dim(tmp_path)
    dim = _delta_util.read(tmp_path, "curated", "dim_account").to_dicts()
    assert [(r["account_uuid"], r["pluggy_account_id"]) for r in dim] == [
        ("banco-ficticio-checking-1236", "acc-new")]


def test_two_ids_with_one_natural_key_in_the_same_fetch_stay_two_accounts(tmp_path):
    # Not a reconnect: both arrive together, so they are two accounts (dim_account's rule
    # "account_uuid is not unique" then stops the run, as before).
    raw = tmp_path / "raw"
    _write_partition(raw, [_bank("acc-a", "item-A", "2026-01-01"),
                           _bank("acc-b", "item-B", "2026-01-01")], "2026-01-01")
    _run(tmp_path)
    assert [r["id"] for r in _read_accounts(tmp_path)] == ["acc-a", "acc-b"]
    with pytest.raises(Exception, match="account_uuid is not unique"):
        _run_dim(tmp_path)


def test_cards_of_items_without_a_bank_account_are_never_joined(tmp_path):
    # No bank code to tell the two cards apart: same last 4 digits, one after the other, stay two.
    raw = tmp_path / "raw"
    _write_partition(raw, [_card("card-a", "item-a", "2026-01-01")], "2026-01-01")
    _write_partition(raw, [_card("card-b", "item-b", "2026-01-02")], "2026-01-02")
    _run(tmp_path)
    assert [r["id"] for r in _read_accounts(tmp_path)] == ["card-a", "card-b"]


def test_accounts_of_other_banks_or_numbers_are_not_joined(tmp_path):
    raw = tmp_path / "raw"
    _write_partition(raw, [_bank("acc-old", "item-old", "2026-01-01"),
                           _bank("acc-outro-banco", "item-x", "2026-01-01", bank="902"),
                           _bank("acc-outro-numero", "item-y", "2026-01-01", number="99999999-9")],
                     "2026-01-01")
    _write_partition(raw, [_bank("acc-new", "item-new", "2026-01-02")], "2026-01-02")
    _run(tmp_path)
    assert [r["id"] for r in _read_accounts(tmp_path)] == ["acc-new", "acc-outro-banco", "acc-outro-numero"]


def test_a_reconnect_between_two_fetches_of_one_day_is_one_account(tmp_path):
    # df-5exw.1: a fetch is an instant, so the old id of the morning fetch and the new id of the
    # evening fetch of the same day never shared a fetch: one account under the new id.
    raw = tmp_path / "raw"
    _write_partition(raw, [_bank("acc-old", "item-old", "2026-01-01T06:00:00.000000Z"),
                           _bank("acc-new", "item-new", "2026-01-01T20:00:00.000000Z")], "2026-01-01")
    _run(tmp_path)
    assert _delta_util.read(tmp_path, "cleansed", "account_ids").sort("id").select("id", "current_id").rows() == [
        ("acc-new", "acc-new"), ("acc-old", "acc-new")]


_FN = _delta_util.exec_functions({})


def _fetch(n):
    # The ingested_at of the n-th fetch: three fetches a day, so some fetches share a day (df-5exw.1).
    return f"2026-01-{n // 3 + 1:02d}T{n % 3 * 6:02d}:00:00.000000Z"


# One fetch: which of six account ids arrive. Ids 0-2 share one natural key, ids 3-5 another.
_FETCHES = st.lists(st.sets(st.integers(0, 5), min_size=1), min_size=1, max_size=6)


@settings(max_examples=200, deadline=None)
@given(fetches=_FETCHES)
def test_current_account_ids_never_join_two_accounts_of_one_fetch(fetches):
    # Whatever arrives over the days: two ids seen in the same fetch are never made one account, an
    # id still arriving in the latest fetch is itself, and a current id is its own current id.
    rows = [_bank(f"acc-{n}", f"item-{n}", _fetch(i), number="11111111-1" if n < 3 else "22222222-2")
            for i, fetch in enumerate(fetches) for n in sorted(fetch)]
    raw = pl.DataFrame({c: [r.get(c) for r in rows] for c in ACC_RAW_COLS}, schema={c: pl.Utf8 for c in ACC_RAW_COLS})
    current = dict(_FN["current_account_ids"](raw).iter_rows())

    assert set(current) == {r["id"] for r in rows}
    for fetch in fetches:
        ids = [current[f"acc-{n}"] for n in fetch]
        assert len(set(ids)) == len(ids), "two accounts of one fetch became one"
    for n in fetches[-1]:
        assert current[f"acc-{n}"] == f"acc-{n}"
    for target in current.values():
        assert current[target] == target


@settings(max_examples=200, deadline=None)
@given(lives=st.lists(st.integers(1, 3), min_size=2, max_size=5), cards=st.booleans())
def test_current_account_ids_join_every_id_of_a_chain_of_reconnects(lives, cards):
    # The other half of the rule: an account re-created again and again, each id arriving for some
    # fetches and never together with the next one, is one account under its last id. With `cards`,
    # each item also has a card, which follows its item's bank.
    rows, fetch = [], 0
    for n, fetches in enumerate(lives):
        for _ in range(fetches):
            fetch += 1
            rows.append(_bank(f"acc-{n}", f"item-{n}", _fetch(fetch)))
            if cards:
                rows.append(_card(f"card-{n}", f"item-{n}", _fetch(fetch)))
    raw = pl.DataFrame({c: [r.get(c) for r in rows] for c in ACC_RAW_COLS}, schema={c: pl.Utf8 for c in ACC_RAW_COLS})
    current = dict(_FN["current_account_ids"](raw).iter_rows())

    last = len(lives) - 1
    assert {v for k, v in current.items() if k.startswith("acc-")} == {f"acc-{last}"}
    if cards:
        assert {v for k, v in current.items() if k.startswith("card-")} == {f"card-{last}"}


# --- items that stopped updating (df-hm2fm) ---------------------------------------------------

ITEM_COLS = ["id", "item", "status", "lastUpdatedAt", "ingested_at"]


def _write_items(raw_root: Path, day: str, items: list[tuple]) -> None:
    """One raw.items partition, all text as landing2raw writes it: each item as (id, position, lastUpdatedAt),
    or (id, position, lastUpdatedAt, ingested_at) for a day with more than one fetch."""
    part_dir = raw_root / "items" / f"ingestion_date={day}"
    part_dir.mkdir(parents=True, exist_ok=True)
    rows = [{"id": i[0], "item": i[1], "status": "UPDATED", "lastUpdatedAt": i[2],
             "ingested_at": i[3] if len(i) > 3 else day} for i in items]
    pl.DataFrame(rows, schema={c: pl.Utf8 for c in ITEM_COLS}).write_parquet(str(part_dir / "data.parquet"))


def _item_findings(tmp_path: Path) -> list[dict]:
    _delta_util.run_script("raw2cleansed", "raw2cleansed_accounts", ["--source", "raw", "--target", "cleansed"], tmp_path)
    return json.loads((tmp_path / "validation" / "raw.items.json").read_text(encoding="utf-8"))["findings"]


def test_an_item_stale_for_more_than_the_limit_is_a_warning_naming_its_number_never_its_id(tmp_path):
    _write_items(tmp_path / "raw", "2026-06-20", [
        ("item-fresco", "1", "2026-06-19T05:00:00.000Z"),
        ("item-parado", "2", "2025-12-01T05:00:00.000Z"),
        ("item-no-limite", "3", "2026-06-13T05:00:00.000Z"),   # 7 days: not yet
    ])
    (finding,) = _item_findings(tmp_path)
    assert finding["severity"] == "suspicious"
    assert "item do Pluggy sem atualizar" in finding["rule"]
    assert (finding["count"], finding["keys"]) == (1, ["2"])
    assert "item-parado" not in json.dumps(finding)


def test_an_item_never_updated_is_stale_and_an_accepted_item_is_quiet(tmp_path):
    _write_items(tmp_path / "raw", "2026-06-20", [("item-novo", "1", None), ("item-parado", "2", "2025-12-01")])
    assert [f["keys"] for f in _item_findings(tmp_path)] == [["1", "2"]]
    # Marked as stopped in the items table of the app database, both are quiet (df-qrc49.3).
    with closing(sqlite3.connect(tmp_path / "banco_app")) as conn:
        for item_id in ("item-novo", "item-parado", "item-ativo"):
            itens.guardar(conn, item_id, "pessoa-de-teste")
        itens.marcar_parado(conn, 1, True)
        assert [f["keys"] for f in _item_findings(tmp_path)] == [["2"]]
        itens.marcar_parado(conn, 2, True)
    assert _item_findings(tmp_path) == []


def test_only_the_days_last_fetch_of_the_items_counts(tmp_path):
    # df-5exw.1: the item reconnected between the morning and the evening fetch of one day is fresh.
    _write_items(tmp_path / "raw", "2026-06-20", [
        ("item-a", "1", "2026-06-01T05:00:00.000Z", "2026-06-20T06:00:00.000000Z"),
        ("item-a", "1", "2026-06-20T19:00:00.000Z", "2026-06-20T20:00:00.000000Z"),
    ])
    assert _item_findings(tmp_path) == []
    # df-8x0m.23.78: a later fetch of the day is a file of its own, and it is the one that counts.
    part = tmp_path / "raw" / "items" / "ingestion_date=2026-06-20"
    pl.read_parquet(part / "data.parquet").head(1).with_columns(
        ingested_at=pl.lit("2026-06-20T22:00:00.000000Z")).write_parquet(part / "data_002.parquet")
    assert [f["keys"] for f in _item_findings(tmp_path)] == [["1"]]


def _write_item_rows(raw_root: Path, day: str, rows: list[dict]) -> None:
    """One raw.items partition from whole rows (status and consentExpiresAt included), one fetch at 06:00."""
    part_dir = raw_root / "items" / f"ingestion_date={day}"
    part_dir.mkdir(parents=True, exist_ok=True)
    cols = [*ITEM_COLS, "consentExpiresAt"]
    full = [{"lastUpdatedAt": day, "status": "UPDATED", "ingested_at": f"{day}T06:00:00.000000Z", **r} for r in rows]
    pl.DataFrame({c: [r.get(c) for r in full] for c in cols},
                 schema={c: pl.Utf8 for c in cols}).write_parquet(str(part_dir / "data.parquet"))


def _rules_hit(tmp_path: Path) -> dict[str, list[str]]:
    return {f["rule"]: f["keys"] for f in _item_findings(tmp_path)}


def test_an_item_gone_from_the_pluggy_has_one_warning_naming_its_number_and_a_stopped_one_is_quiet(tmp_path):
    """df-6kpd8: NOT_FOUND, which has no lastUpdatedAt: its own notice, not the stale one too."""
    _write_item_rows(tmp_path / "raw", "2026-06-20", [
        {"id": "item-ok", "item": "1"},
        {"id": "item-apagado", "item": "2", "status": "NOT_FOUND", "lastUpdatedAt": None},
    ])
    (finding,) = _item_findings(tmp_path)
    assert finding["rule"] == ("item 2 não existe mais no Pluggy: conectar o banco de novo na tela Bancos e desconectar "
                               "o antigo se ele continuar lá")
    assert (finding["severity"], finding["keys"]) == ("suspicious", ["2"])
    with closing(sqlite3.connect(tmp_path / "banco_app")) as conn:
        itens.guardar(conn, "item-ok", "pessoa-de-teste")
        itens.marcar_parado(conn, itens.guardar(conn, "item-apagado", "pessoa-de-teste"), True)
    assert _item_findings(tmp_path) == []


def test_an_expired_authorization_warns_the_same_day_naming_the_number_and_a_stopped_item_is_quiet(tmp_path):
    """df-nwxln: LOGIN_ERROR, with lastUpdatedAt still fresh (stale_item_rule would need a week)."""
    _write_item_rows(tmp_path / "raw", "2026-06-20", [
        {"id": "item-ok", "item": "1"},
        {"id": "item-vencido", "item": "2", "status": "LOGIN_ERROR"},
    ])
    (finding,) = _item_findings(tmp_path)
    assert finding["severity"] == "suspicious"
    # The notice on the screen carries the rule, never the keys (data_notices): the rule names the item's number.
    assert finding["rule"] == "item 2 do Pluggy com a autorização vencida (LOGIN_ERROR): reconectar no MeuPluggy"
    assert finding["keys"] == ["2"]
    assert "item-vencido" not in json.dumps(finding)
    with closing(sqlite3.connect(tmp_path / "banco_app")) as conn:
        for item_id in ("item-ok", "item-vencido"):
            itens.guardar(conn, item_id, "pessoa-de-teste")
        itens.marcar_parado(conn, 2, True)
    assert _item_findings(tmp_path) == []


def test_an_authorization_running_out_within_thirty_days_of_the_fetch_warns(tmp_path):
    """df-favtx: 30 days or fewer before consentExpiresAt (one already past too); 31 days, or no date, is quiet. One
    past whose item already answers LOGIN_ERROR has the expired notice only."""
    _write_item_rows(tmp_path / "raw", "2026-06-20", [
        {"id": "item-longe", "item": "1", "consentExpiresAt": "2026-07-21T00:00:00.000Z"},   # 31 days
        {"id": "item-perto", "item": "2", "consentExpiresAt": "2026-07-20T23:59:59.000Z"},   # 30 days
        {"id": "item-passou", "item": "3", "consentExpiresAt": "2026-06-01T00:00:00.000Z"},
        {"id": "item-sem-data", "item": "4"},
        {"id": "item-vencido", "item": "10", "status": "LOGIN_ERROR", "consentExpiresAt": "2026-06-01T00:00:00.000Z"},
    ])
    vencendo = "do Pluggy com a autorização vencendo em 30 dias ou menos: renovar no MeuPluggy"
    assert _rules_hit(tmp_path) == {
        f"item 2 {vencendo}": ["2"], f"item 3 {vencendo}": ["3"],
        "item 10 do Pluggy com a autorização vencida (LOGIN_ERROR): reconectar no MeuPluggy": ["10"]}


def test_only_the_latest_fetch_of_the_items_counts(tmp_path):
    _write_items(tmp_path / "raw", "2026-06-01", [("item-a", "1", "2025-01-01")])
    _write_items(tmp_path / "raw", "2026-06-20", [("item-a", "1", "2026-06-19")])
    assert _item_findings(tmp_path) == []


def test_without_a_raw_items_partition_there_is_no_items_check(tmp_path):
    _run(tmp_path)
    assert not (tmp_path / "validation" / "raw.items.json").exists()


# --- the items the Bancos screen reads (df-qrc49.7) --------------------------------------------


def test_cleansed_items_is_the_latest_fetch_by_number_with_the_stale_flag_and_no_id(tmp_path):
    _write_items(tmp_path / "raw", "2026-06-01", [("item-velho", "9", "2026-05-31T05:00:00.000Z")])
    _write_items(tmp_path / "raw", "2026-06-20", [
        ("item-fresco", "1", "2026-06-19T05:00:00.000Z"), ("item-parado", "2", "2025-12-01T05:00:00.000Z"),
        ("item-novo", "3", None)])
    _run(tmp_path)
    items = _delta_util.read(tmp_path, "cleansed", "items").sort("item")
    assert items.columns == ["item", "status", "lastUpdatedAt", "ingested_at", "stale"]
    assert items.select("item", "status", "stale").rows() == [
        ("1", "UPDATED", False), ("2", "UPDATED", True), ("3", "UPDATED", True)]


def test_cleansed_items_is_empty_without_a_raw_items_partition(tmp_path):
    _run(tmp_path)
    assert _delta_util.read(tmp_path, "cleansed", "items").height == 0


def test_a_raw_items_partition_from_before_the_status_gives_a_null_status(tmp_path):
    part_dir = tmp_path / "raw" / "items" / "ingestion_date=2026-06-20"
    part_dir.mkdir(parents=True)
    pl.DataFrame({"id": ["item-a"], "item": ["1"], "lastUpdatedAt": ["2026-06-19T05:00:00.000Z"], "ingested_at": ["2026-06-20"]}
                 ).write_parquet(str(part_dir / "data.parquet"))
    _run(tmp_path)
    assert _delta_util.read(tmp_path, "cleansed", "items").select("item", "status", "stale").rows() == [("1", None, False)]
