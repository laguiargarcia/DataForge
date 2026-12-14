import json
import shutil
import tempfile
from contextlib import closing
from datetime import date

import polars as pl
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pathlib import Path

from tests import _delta_util

from ninho.financas.regras import edicao


def _seed_cleansed_investments(tmp_path: Path, rows: list[dict]) -> None:
    """Create cleansed.investments Delta table in U5's output shape."""
    df = pl.DataFrame(
        {
            "id": [r.get("id") for r in rows],
            "itemId": [r.get("itemId") for r in rows],
            "name": [r.get("name") for r in rows],
            "type": [r.get("type") for r in rows],
            "subtype": [r.get("subtype") for r in rows],
            "issuer": [r.get("issuer") for r in rows],
            "institution": [r.get("institution") for r in rows],
            "dueDate": [r.get("dueDate") for r in rows],
            "currency": [r.get("currency", "BRL") for r in rows],
            "balance": [r.get("balance") for r in rows],
            "amountOriginal": [r.get("amountOriginal") for r in rows],
            "ingested_at": [r.get("ingested_at", "2026-01-01T00:00:00Z") for r in rows],
        },
        schema={
            "id": pl.Utf8, "itemId": pl.Utf8, "name": pl.Utf8, "type": pl.Utf8,
            "subtype": pl.Utf8, "issuer": pl.Utf8, "institution": pl.Utf8,
            "dueDate": pl.Utf8, "currency": pl.Utf8, "balance": pl.Float64, "amountOriginal": pl.Float64,
            "ingested_at": pl.Utf8,
        },
    )
    _delta_util.seed(tmp_path, "cleansed", "investments", df)


def _seed_empty_cleansed(tmp_path: Path) -> None:
    """cleansed.investments present but empty (U5's empty-seam output)."""
    _seed_cleansed_investments(tmp_path, [])


def _seed_institution_via_accounts(tmp_path: Path, institutions: dict) -> None:
    # df-6j6: accounts.yaml is deleted; the itemId->institution map is now DERIVED by joining
    # cleansed.accounts (id, itemId) to curated.dim_account (pluggy_account_id, institution).
    # Seed one synthetic bank account per item so the join resolves the institution.
    items = list(institutions.keys())
    acc = pl.DataFrame(
        {"id": [f"acc-{i}" for i in range(len(items))], "itemId": items},
        schema={"id": pl.Utf8, "itemId": pl.Utf8},
    )
    # cleansed.accounts carries the full schema; only id/itemId matter for the institution join.
    for c in ("type", "subtype", "number", "transfer_number", "name", "currency",
              "creditData", "ingested_at"):
        acc = acc.with_columns(pl.lit(None, dtype=pl.Utf8).alias(c))
    acc = acc.with_columns(pl.lit(None, dtype=pl.Float64).alias("balance"))
    _delta_util.seed(tmp_path, "cleansed", "accounts", acc)
    _delta_util.seed(tmp_path, "cleansed", "account_ids",
                     acc.select("id", "itemId", pl.col("id").alias("current_id")))

    dim = pl.DataFrame(
        {
            "account_uuid": [f"u-{i}" for i in range(len(items))],
            "pluggy_account_id": [f"acc-{i}" for i in range(len(items))],
            "name": ["n" for _ in items],
            "institution": [institutions[it] for it in items],
            "type": ["BANK" for _ in items],
            "currency": ["BRL" for _ in items],
            "pessoa": [None for _ in items],
        },
        schema={"account_uuid": pl.Utf8, "pluggy_account_id": pl.Utf8, "name": pl.Utf8,
                "institution": pl.Utf8, "type": pl.Utf8, "currency": pl.Utf8, "pessoa": pl.Utf8},
    )
    _delta_util.seed(tmp_path, "curated", "dim_account", dim)


def _run(tmp_path: Path) -> None:
    _delta_util.run_script("cleansed2curated", "cleansed2curated_investments",
                           ["--source", "cleansed", "--target", "curated"], tmp_path)


def _seed_identities(tmp_path: Path, identities: dict) -> None:
    # cleansed.holding_identities as earlier runs left it: id -> (holding_uuid, natural_key, last_seen).
    _delta_util.seed(tmp_path, "cleansed", "holding_identities", pl.DataFrame(
        [{"pluggy_holding_id": i, "holding_uuid": u, "natural_key": k, "last_seen": d}
         for i, (u, k, d) in identities.items()],
        schema={"pluggy_holding_id": pl.Utf8, "holding_uuid": pl.Utf8, "natural_key": pl.Utf8,
                "last_seen": pl.Utf8}))


def _read_dim(tmp_path: Path) -> list[dict]:
    return _delta_util.read(tmp_path, "curated", "dim_investment").sort("holding_uuid").to_dicts()


def test_holding_uuid_is_derived_from_its_natural_key(tmp_path):
    # No config names a holding: its first identity is its natural key (institution, kind, and the
    # maturity day or, without one, the name), never a hash of the Pluggy id.
    _seed_cleansed_investments(tmp_path, [
        {"id": "inv-A", "itemId": "item-ficticio", "type": "FIXED_INCOME", "subtype": "CDB",
         "name": "CDB A"},
    ])
    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    _run(tmp_path)
    r = _read_dim(tmp_path)[0]
    assert r["holding_uuid"] == "banco-ficticio-cdb-cdb-a"
    assert r["pluggy_holding_id"] == "inv-A", "pluggy id is the current-link column"


def test_reconnect_new_pluggy_id_same_holding_uuid(tmp_path):
    # Reconnect-stability: the SAME real holding arriving under a NEW pluggy_holding_id, after the
    # old one left cleansed, keeps the holding_uuid its natural key had, so snapshot history does
    # not split. A hash of `id` could never do this.
    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    _seed_cleansed_investments(tmp_path, [
        {"id": "inv-OLD", "itemId": "item-ficticio", "type": "FIXED_INCOME", "name": "CDB"},
    ])
    _run(tmp_path)
    uuid_before = _read_dim(tmp_path)[0]["holding_uuid"]

    _seed_cleansed_investments(tmp_path, [
        {"id": "inv-NEW", "itemId": "item-ficticio", "type": "FIXED_INCOME", "name": "CDB"},
    ])
    _run(tmp_path)
    after = _read_dim(tmp_path)[0]

    assert after["holding_uuid"] == uuid_before == "banco-ficticio-fixed-income-cdb"
    assert after["pluggy_holding_id"] == "inv-NEW", "current link follows the new pluggy id"


def test_itemId_resolves_to_institution(tmp_path):
    _seed_cleansed_investments(tmp_path, [
        {"id": "inv-1", "itemId": "item-ficticio", "type": "EQUITY", "name": "FICT3",
         "institution": "B3"},
    ])
    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    _run(tmp_path)
    assert _read_dim(tmp_path)[0]["institution"] == "Banco Fictício"


def test_every_holding_enters_with_a_derived_identity(tmp_path):
    # df-bl6n: every cleansed holding enters dim_investment under an identity made of institution,
    # kind and maturity day, with Pluggy's raw name; no table of left-out holdings is written.
    _seed_cleansed_investments(tmp_path, [
        {"id": "inv-acao", "itemId": "item-ficticio", "type": "EQUITY", "name": "Acao"},
        {"id": "inv-cdb", "itemId": "item-ficticio", "type": "FIXED_INCOME", "subtype": "CDB",
         "name": "CDB - BANCO EXEMPLO S.A.", "dueDate": "2031-07-22T03:00:00.000Z"},
    ])
    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    _run(tmp_path)

    dim = {r["pluggy_holding_id"]: r for r in _read_dim(tmp_path)}
    assert {i: (r["holding_uuid"], r["name"]) for i, r in dim.items()} == {
        "inv-acao": ("banco-ficticio-equity-acao", "Acao"),
        "inv-cdb": ("banco-ficticio-cdb-2031-07-22", "CDB - BANCO EXEMPLO S.A.")}


def test_derived_identity_without_maturity_or_subtype_uses_name_and_type(tmp_path):
    _seed_cleansed_investments(tmp_path, [
        {"id": "inv-fund", "itemId": "item-ficticio", "type": "MUTUAL_FUND", "name": "Fundo Ação Fictícia FIC"},
    ])
    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    _run(tmp_path)
    assert [r["holding_uuid"] for r in _read_dim(tmp_path)] == [
        "banco-ficticio-mutual-fund-fundo-acao-ficticia-fic"]


def test_reconnected_holding_keeps_one_identity(tmp_path):
    # cleansed keeps the old and the new Pluggy id of a reconnected holding. The derived identity
    # does not use the id, so both get one holding_uuid, and the dim keeps the id of the latest fetch.
    cdb = {"itemId": "item-ficticio", "type": "FIXED_INCOME", "subtype": "CDB", "name": "CDB",
           "dueDate": "2031-07-22T03:00:00.000Z"}
    _seed_cleansed_investments(tmp_path, [
        {**cdb, "id": "inv-old", "ingested_at": "2026-01-01T00:00:00Z"},
        {**cdb, "id": "inv-new", "ingested_at": "2026-02-01T00:00:00Z"},
    ])
    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    _run(tmp_path)

    dim = _read_dim(tmp_path)
    assert [(r["holding_uuid"], r["pluggy_holding_id"]) for r in dim] == [
        ("banco-ficticio-cdb-2031-07-22", "inv-new")]


def test_holding_of_a_reconnected_item_keeps_its_institution_and_identity(tmp_path):
    # df-plnmm: Pluggy re-created the item. cleansed.accounts has the new account only, and cleansed
    # keeps the old holding under the old itemId: account_ids still leads it to its institution, so
    # the old and the new id are one holding of one bank.
    cdb = {"type": "FIXED_INCOME", "subtype": "CDB", "name": "CDB", "dueDate": "2031-07-22T03:00:00.000Z"}
    _seed_cleansed_investments(tmp_path, [
        {**cdb, "id": "inv-old", "itemId": "item-old", "ingested_at": "2026-01-01T00:00:00Z"},
        {**cdb, "id": "inv-new", "itemId": "item-new", "ingested_at": "2026-01-02T00:00:00Z"},
    ])
    _seed_institution_via_accounts(tmp_path, institutions={"item-new": "Banco Fictício"})
    _delta_util.seed(tmp_path, "cleansed", "account_ids", pl.DataFrame(
        {"id": ["acc-old", "acc-0"], "itemId": ["item-old", "item-new"], "current_id": ["acc-0", "acc-0"]}))
    _run(tmp_path)

    assert [(r["holding_uuid"], r["pluggy_holding_id"], r["institution"]) for r in _read_dim(tmp_path)] == [
        ("banco-ficticio-cdb-2031-07-22", "inv-new", "Banco Fictício")]


def test_two_holdings_of_one_fetch_with_the_same_derived_identity_stay_two(tmp_path):
    cdb = {"itemId": "item-ficticio", "type": "FIXED_INCOME", "subtype": "CDB", "name": "CDB",
           "dueDate": "2031-07-22T03:00:00.000Z"}
    _seed_cleansed_investments(tmp_path, [{**cdb, "id": "inv-b"}, {**cdb, "id": "inv-a"}])
    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    _run(tmp_path)

    assert {r["pluggy_holding_id"]: r["holding_uuid"] for r in _read_dim(tmp_path)} == {
        "inv-a": "banco-ficticio-cdb-2031-07-22", "inv-b": "banco-ficticio-cdb-2031-07-22-2"}


def test_identified_holding_keeps_its_identity_when_a_twin_arrives(tmp_path):
    # inv-b had the identity of its natural key alone. A holding with the same bank, kind and
    # maturity day that arrives with it takes the next one, though its id sorts first.
    cdb = {"itemId": "item-ficticio", "type": "FIXED_INCOME", "subtype": "CDB", "name": "CDB",
           "dueDate": "2031-07-22T03:00:00.000Z"}
    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    _seed_cleansed_investments(tmp_path, [{**cdb, "id": "inv-b"}])
    _run(tmp_path)
    _seed_cleansed_investments(tmp_path, [{**cdb, "id": "inv-a"}, {**cdb, "id": "inv-b"}])
    _run(tmp_path)

    assert {r["pluggy_holding_id"]: r["holding_uuid"] for r in _read_dim(tmp_path)} == {
        "inv-a": "banco-ficticio-cdb-2031-07-22-2", "inv-b": "banco-ficticio-cdb-2031-07-22"}


def test_holding_keeps_its_identity_when_its_twin_stops_arriving(tmp_path):
    # Day 1 lists two twins (inv-a, inv-b). From day 2 on only inv-b arrives: it stays "-2", or its
    # two snapshots of the month would sit under two holding_uuids and count twice.
    cdb = {"itemId": "item-ficticio", "type": "FIXED_INCOME", "subtype": "CDB", "name": "CDB",
           "dueDate": "2031-07-22T03:00:00.000Z"}
    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    _seed_cleansed_investments(tmp_path, [{**cdb, "id": "inv-a"}, {**cdb, "id": "inv-b"}])
    _run(tmp_path)
    _seed_cleansed_investments(tmp_path, [
        {**cdb, "id": "inv-a"}, {**cdb, "id": "inv-b", "ingested_at": "2026-01-02T00:00:00Z"}])
    _run(tmp_path)

    assert {r["pluggy_holding_id"]: r["holding_uuid"] for r in _read_dim(tmp_path)} == {
        "inv-a": "banco-ficticio-cdb-2031-07-22", "inv-b": "banco-ficticio-cdb-2031-07-22-2"}


def test_holding_of_an_item_without_accounts_enters_as_unknown(tmp_path):
    # It neither leaves the position nor stops the daily job.
    _seed_cleansed_investments(tmp_path, [
        {"id": "inv-orfao", "itemId": "item-sem-conta", "type": "FIXED_INCOME", "subtype": "CDB",
         "name": "CDB", "dueDate": "2031-07-22T03:00:00.000Z"},
    ])
    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    _run(tmp_path)

    assert [(r["holding_uuid"], r["institution"]) for r in _read_dim(tmp_path)] == [
        ("unknown-cdb-2031-07-22", "unknown")]


def _pending_data_notices(tmp_path: Path) -> list[dict]:
    # What the ninho finance screen gets: alert_warnings turns this run's findings into the data
    # lines of data/avisos/pendentes.jsonl, as at the end of finance_daily.
    _delta_util.run_script("validation", "alert_warnings", [], tmp_path)
    lines = (tmp_path / "avisos" / "pendentes.jsonl").read_text(encoding="utf-8").splitlines()
    return [n for n in map(json.loads, lines) if n["kind"] == "data"]


def test_a_holding_without_institution_is_a_pending_notice_while_it_lasts(tmp_path):
    # The one notice of the investments redesign (df-jppv.7): the holding enters the position under
    # "unknown" and the run goes on, and the owner is told, by count only, until its item gets a
    # bank/credit account that names the institution.
    _seed_cleansed_investments(tmp_path, [
        {"id": "inv-orfao", "itemId": "item-sem-conta", "type": "FIXED_INCOME", "subtype": "CDB",
         "name": "CDB ORFAO FICTICIO", "dueDate": "2031-07-22T03:00:00.000Z"},
        {"id": "inv-1", "itemId": "item-ficticio", "type": "EQUITY", "name": "ACAO FICTICIA"},
    ])
    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    _run(tmp_path)

    assert sorted((r["pluggy_holding_id"], r["institution"]) for r in _read_dim(tmp_path)) == [
        ("inv-1", "Banco Fictício"), ("inv-orfao", "unknown")]
    notices = _pending_data_notices(tmp_path)
    assert [(n["check"], n["rule"], n["count"]) for n in notices] == [
        ("curated.dim_investment", "institution is unknown", 1)]
    text = (tmp_path / "avisos" / "pendentes.jsonl").read_text(encoding="utf-8")
    for value in ("inv-orfao", "ORFAO", "unknown-cdb"):   # no id, name nor derived identity on a screen
        assert value not in text

    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício",
                                                           "item-sem-conta": "Banco Fictício"})
    _run(tmp_path)
    assert {r["institution"] for r in _read_dim(tmp_path)} == {"Banco Fictício"}
    assert _pending_data_notices(tmp_path) == []


def test_without_a_holding_of_unknown_institution_no_notice_is_pending(tmp_path):
    _seed_cleansed_investments(tmp_path, [
        {"id": "inv-1", "itemId": "item-ficticio", "type": "EQUITY", "name": "ACAO FICTICIA"},
    ])
    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    _run(tmp_path)
    assert _pending_data_notices(tmp_path) == []


def _identities(tmp_path: Path) -> dict:
    stored = _delta_util.read(tmp_path, "cleansed", "holding_identities")
    return dict(zip(stored["pluggy_holding_id"].to_list(), stored["holding_uuid"].to_list(), strict=True))


_CDB_FICTICIO = {"itemId": "item-ficticio", "type": "FIXED_INCOME", "subtype": "CDB", "name": "CDB",
                 "dueDate": "2031-07-22T03:00:00.000Z"}


def test_a_stored_identity_is_kept(tmp_path):
    # df-jppv.1: an identity an earlier run stored stays, whatever it looks like (prod has ones given
    # by hand), and a new holding beside it still gets its derived one.
    _seed_cleansed_investments(tmp_path, [{**_CDB_FICTICIO, "id": "inv-a"},
                                          {**_CDB_FICTICIO, "id": "inv-b", "dueDate": None, "name": "Fundo"}])
    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    _seed_identities(tmp_path, {"inv-a": ("apelidado-a", "banco-ficticio-cdb-2031-07-22", "2026-01-01")})

    _run(tmp_path)

    assert _identities(tmp_path) == {"inv-a": "apelidado-a", "inv-b": "banco-ficticio-cdb-fundo"}
    assert {r["holding_uuid"] for r in _read_dim(tmp_path)} == {"apelidado-a", "banco-ficticio-cdb-fundo"}


def test_identities_stay_when_the_dim_is_lost(tmp_path):
    # The dim is rebuilt every run and may be dropped with the curated layer: the identities are not in it.
    _seed_cleansed_investments(tmp_path, [{**_CDB_FICTICIO, "id": "inv-a"}, {**_CDB_FICTICIO, "id": "inv-b"}])
    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    _seed_identities(tmp_path, {"inv-b": ("apelidado-b", "banco-ficticio-cdb-2031-07-22", "2026-01-01")})
    _run(tmp_path)
    before = _identities(tmp_path)
    shutil.rmtree(tmp_path / "curated" / "dim_investment")

    _run(tmp_path)

    assert _identities(tmp_path) == before == {"inv-a": "banco-ficticio-cdb-2031-07-22", "inv-b": "apelidado-b"}


def test_reconnected_holding_takes_the_stored_identity_of_its_natural_key(tmp_path):
    # The old id had an identity given by hand; the new id still continues it.
    _seed_cleansed_investments(tmp_path, [
        {**_CDB_FICTICIO, "id": "inv-old", "ingested_at": "2026-01-01T00:00:00Z"},
        {**_CDB_FICTICIO, "id": "inv-new", "ingested_at": "2026-02-01T00:00:00Z"}])
    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    _seed_identities(tmp_path, {"inv-old": ("apelidado", "banco-ficticio-cdb-2031-07-22", "2026-01-01")})

    _run(tmp_path)

    assert _identities(tmp_path) == {"inv-old": "apelidado", "inv-new": "apelidado"}
    assert [(r["holding_uuid"], r["pluggy_holding_id"]) for r in _read_dim(tmp_path)] == [("apelidado", "inv-new")]


def test_a_lake_from_before_the_stored_identities_starts_them_from_the_dim(tmp_path):
    # The first run after df-jppv.1 in prod: no cleansed.holding_identities yet, the dim of the last run is there.
    _seed_cleansed_investments(tmp_path, [{**_CDB_FICTICIO, "id": "inv-a"}])
    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    _seed_identities(tmp_path, {"inv-a": ("apelidado-a", "banco-ficticio-cdb-2031-07-22", "2026-01-01")})
    _run(tmp_path)
    shutil.rmtree(tmp_path / "cleansed" / "holding_identities")

    _run(tmp_path)

    assert _identities(tmp_path) == {"inv-a": "apelidado-a"}


def test_an_id_the_dim_had_and_cleansed_lost_is_stored_on_the_first_run(tmp_path):
    # The first run writes what it starts from, so an id that is not in cleansed that day is not forgotten.
    _seed_cleansed_investments(tmp_path, [{**_CDB_FICTICIO, "id": "inv-a"}])
    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    _seed_identities(tmp_path, {"inv-a": ("apelidado-a", "banco-ficticio-cdb-2031-07-22", "2026-01-01")})
    _run(tmp_path)
    shutil.rmtree(tmp_path / "cleansed" / "holding_identities")
    _seed_empty_cleansed(tmp_path)

    _run(tmp_path)
    _seed_cleansed_investments(tmp_path, [{**_CDB_FICTICIO, "id": "inv-a"}])
    _run(tmp_path)

    assert _identities(tmp_path) == {"inv-a": "apelidado-a"}


def test_of_two_ids_that_shared_an_identity_the_one_that_arrived_last_keeps_it(tmp_path):
    # inv-b took the identity while inv-a was away; inv-a came back alone and had it last; then both arrive.
    def fetch(*rows):
        _seed_cleansed_investments(tmp_path, [{**_CDB_FICTICIO, "id": i, "ingested_at": f"2026-01-{d:02d}T00:00:00Z"}
                                              for i, d in rows])
        _run(tmp_path)

    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    fetch(("inv-a", 1))
    fetch(("inv-a", 1), ("inv-b", 3))
    fetch(("inv-a", 5), ("inv-b", 3))
    fetch(("inv-a", 6), ("inv-b", 6))

    assert _identities(tmp_path) == {"inv-a": "banco-ficticio-cdb-2031-07-22", "inv-b": "banco-ficticio-cdb-2031-07-22-2"}


_FN = _delta_util.exec_functions({})
_FETCH = st.lists(st.tuples(st.integers(0, 5), st.sampled_from(["k1", "k2"])), max_size=5, unique_by=lambda h: h[0])


@settings(max_examples=300, deadline=None)
@given(days=st.lists(_FETCH, min_size=1, max_size=5))
def test_identities_over_many_fetches(days):
    # The daily job, day after day, as dim_investments does it: cleansed holds the latest row of
    # every id ever fetched and the next run reads back the identity each id got and the ones each
    # natural key had (cleansed.holding_identities). Whatever arrives: the holdings of one fetch
    # never share a holding_uuid (the dim would drop one, df-bl6n), and an id keeps its holding_uuid
    # (a change counts it twice in the month) unless another id that had it and arrived later than
    # this one before this fetch is in its fetch.
    cleansed, previous, known, seen = {}, {}, {}, {}
    for day, fetch in enumerate(days):
        for n, key in fetch:
            last_seen = cleansed.get(f"inv-{n}", {}).get("last_seen", "")
            cleansed[f"inv-{n}"] = {"id": f"inv-{n}", "day": f"2026-01-{day + 1:02d}", "last_seen": last_seen,
                                    "key": seen.setdefault(n, key)}
        uuids = _FN["assign_holding_uuids"](list(cleansed.values()), previous, known)

        assert set(uuids) == set(cleansed), "every cleansed holding has an identity"
        assert all(uuids.values()), "an identity is never empty"
        today = [uuids[f"inv-{n}"] for n, _ in fetch]
        assert len(set(today)) == len(today), "two holdings of one fetch share a holding_uuid"
        for holding_id, uuid in previous.items():
            day_of = cleansed[holding_id]["day"]
            took_it = any(previous.get(i) == uuid and h["day"] == day_of
                          and h["last_seen"] > cleansed[holding_id]["last_seen"] for i, h in cleansed.items())
            if not took_it:
                assert uuids[holding_id] == uuid, "a holding changed identity"

        known = {}
        for holding_id, uuid in uuids.items():
            known.setdefault(cleansed[holding_id]["key"], set()).add(uuid)
        for h in cleansed.values():
            h["last_seen"] = h["day"]
        previous = dict(uuids)


_KINDS = st.sampled_from([("FIXED_INCOME", "CDB"), ("FIXED_INCOME", "TREASURY"), ("EQUITY", None),
                          ("MUTUAL_FUND", None)])
_HOLDING = st.tuples(_KINDS, st.sampled_from([None, "2030-01-10T03:00:00.000Z", "2031-07-22T03:00:00.000Z"]),
                     st.sampled_from(["CDB", "Fundo A", "Ação B"]))


@settings(max_examples=30, deadline=None)
@given(holdings=st.lists(_HOLDING, min_size=1, max_size=8))
def test_no_holding_of_a_fetch_is_left_out_of_the_dim(holdings):
    # The rule df-bl6n broke: whatever a fetch lists, and however alike two holdings look, each one
    # is one row of dim_investment under its own holding_uuid.
    rows = [{"id": f"inv-{n}", "itemId": "item-ficticio", "type": type_, "subtype": subtype, "name": name,
             "dueDate": due} for n, ((type_, subtype), due, name) in enumerate(holdings)]
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        _seed_cleansed_investments(tmp_path, rows)
        _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
        _run(tmp_path)
        dim = _read_dim(tmp_path)

    assert sorted(r["pluggy_holding_id"] for r in dim) == sorted(r["id"] for r in rows)
    assert len({r["holding_uuid"] for r in dim}) == len(rows), "one holding_uuid per holding"


def test_fixed_income_null_institution_filled_from_the_accounts(tmp_path):
    # Descriptive attributes carried through; for a FIXED_INCOME row where Pluggy leaves
    # institution NULL, the institution derived from the item's accounts must be present (A10/A1).
    _seed_cleansed_investments(tmp_path, [
        {"id": "inv-cdb", "itemId": "item-ficticio", "type": "FIXED_INCOME", "subtype": "CDB",
         "name": "CDB - BANCO EXEMPLO", "issuer": "BANCO FICTICIO S.A.", "institution": None},
    ])
    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    _run(tmp_path)
    r = _read_dim(tmp_path)[0]
    assert r["name"] == "CDB - BANCO EXEMPLO", "without an alias the name is Pluggy's"
    assert r["type"] == "FIXED_INCOME"
    assert r["issuer"] == "BANCO FICTICIO S.A."
    assert r["institution"] == "Banco Fictício", "NULL Pluggy institution must be supplied by config"


def test_subtype_carried_to_dim(tmp_path):
    # A19 (LOCKED 2026-06-02): subtype is the sole discriminator of investment kind (all live
    # holdings are type=FIXED_INCOME), so dim_investment carries it through from cleansed (U5).
    _seed_cleansed_investments(tmp_path, [
        {"id": "inv-cdb", "itemId": "item-ficticio", "type": "FIXED_INCOME", "subtype": "CDB",
         "name": "CDB - BANCO EXEMPLO"},
    ])
    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    _run(tmp_path)
    assert _read_dim(tmp_path)[0]["subtype"] == "CDB", "subtype must survive into dim_investment"


def test_due_date_carried_to_dim_as_the_brasilia_day(tmp_path):
    # df-dsy4: Pluggy writes the maturity as midnight in Brasília in UTC (T03:00Z); the dim keeps the day.
    _seed_cleansed_investments(tmp_path, [
        {"id": "inv-cdb", "itemId": "item-ficticio", "type": "FIXED_INCOME", "subtype": "CDB",
         "dueDate": "2030-08-07T03:00:00.000Z"},
        {"id": "inv-sem", "itemId": "item-ficticio", "type": "FIXED_INCOME", "subtype": "CDB"},
    ])
    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    _run(tmp_path)
    assert {r["pluggy_holding_id"]: r["due_date"] for r in _read_dim(tmp_path)} == {
        "inv-cdb": date(2030, 8, 7), "inv-sem": None}


def _give_alias(tmp_path: Path, pessoa: str, holding_uuid: str, apelido: str) -> None:
    with closing(edicao.abrir(tmp_path / "banco_app")) as conn:
        edicao.salvar_apelido(conn, pessoa, holding_uuid, apelido)


def test_the_alias_of_the_edits_database_names_the_holding_before_the_bank(tmp_path):
    # df-jppv.3: dim_investment.name = COALESCE(the owner's alias, Pluggy's name). Several CDBs of
    # one bank can share one raw Pluggy name, so the alias is what tells them apart.
    _seed_cleansed_investments(tmp_path, [
        {**_CDB_FICTICIO, "id": "inv-a"},
        {**_CDB_FICTICIO, "id": "inv-b", "dueDate": "2032-01-10T03:00:00.000Z"},
    ])
    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    _give_alias(tmp_path, "p-ana", "banco-ficticio-cdb-2031-07-22", "Reserva")

    _run(tmp_path)

    assert {r["holding_uuid"]: r["name"] for r in _read_dim(tmp_path)} == {
        "banco-ficticio-cdb-2031-07-22": "Reserva", "banco-ficticio-cdb-2032-01-10": "CDB"}
    assert not (tmp_path / "edicao-wal").exists()   # read-only: the script leaves nothing beside the database


def test_the_alias_follows_a_reconnected_holding(tmp_path):
    _seed_cleansed_investments(tmp_path, [
        {**_CDB_FICTICIO, "id": "inv-old", "ingested_at": "2026-01-01T00:00:00Z"},
        {**_CDB_FICTICIO, "id": "inv-new", "ingested_at": "2026-02-01T00:00:00Z"}])
    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    _give_alias(tmp_path, "p-ana", "banco-ficticio-cdb-2031-07-22", "Reserva")

    _run(tmp_path)

    assert [(r["pluggy_holding_id"], r["name"]) for r in _read_dim(tmp_path)] == [("inv-new", "Reserva")]


def test_with_aliases_of_two_people_none_is_used_and_the_holdings_still_enter(tmp_path, capsys):
    # Until the pipeline works per person it cannot say whose alias names the holding. classify is the
    # task that stops the run; this one comes early in finance_daily and must not skip the day's data.
    _seed_cleansed_investments(tmp_path, [{**_CDB_FICTICIO, "id": "inv-a"}])
    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    _give_alias(tmp_path, "p-ana", "banco-ficticio-cdb-2031-07-22", "Reserva")
    _give_alias(tmp_path, "p-beto", "banco-ficticio-cdb-2031-07-22", "CDB do Beto")

    _run(tmp_path)

    assert [(r["holding_uuid"], r["name"]) for r in _read_dim(tmp_path)] == [
        ("banco-ficticio-cdb-2031-07-22", "CDB")]
    assert "no alias of the edits database is used" in capsys.readouterr().out


def test_dim_investment_written_to_curated(tmp_path):
    _seed_cleansed_investments(tmp_path, [
        {"id": "inv-1", "itemId": "item-ficticio", "type": "FIXED_INCOME", "subtype": "CDB",
         "name": "CDB", "issuer": "FICTICIA PARTICIPACOES S.A."},
    ])
    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    _run(tmp_path)
    tbl = _read_dim(tmp_path)
    rows = [(r["holding_uuid"], r["pluggy_holding_id"], r["name"], r["type"],
             r["subtype"], r["issuer"], r["institution"]) for r in tbl]
    assert rows == [("banco-ficticio-cdb-cdb", "inv-1", "CDB", "FIXED_INCOME", "CDB", "FICTICIA PARTICIPACOES S.A.", "Banco Fictício")]


def test_empty_input_produces_empty_typed_dim(tmp_path):
    # Empty-input seam (mirrors U5): if cleansed.investments is empty, produce an empty,
    # correctly-typed dim_investment rather than crash.
    _seed_empty_cleansed(tmp_path)
    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    _run(tmp_path)
    df = _delta_util.read(tmp_path, "curated", "dim_investment")
    assert len(df) == 0, "empty seam must yield zero rows, not crash"
    assert df.schema["holding_uuid"] == pl.Utf8
    assert df.schema["pluggy_holding_id"] == pl.Utf8
    assert set(df.columns) == {"holding_uuid", "pluggy_holding_id", "name", "type", "subtype",
                               "issuer", "institution", "due_date", "pessoa"}, "dim_investment column contract (spec §5)"
    assert df.schema["due_date"] == pl.Date
    assert df.schema["pessoa"] == pl.Utf8


# --- the owner of each holding, through its connection (df-8x0m.23.6.8.13) ---------------------------

def _seed_accounts_with_owners(tmp_path: Path, contas: list[tuple]) -> None:
    """contas: (pluggy account id, itemId, owner or None), each of Banco Fictício."""
    ids = pl.DataFrame([(c, item, c) for c, item, _ in contas],
                       schema={"id": pl.Utf8, "itemId": pl.Utf8, "current_id": pl.Utf8}, orient="row")
    _delta_util.seed(tmp_path, "cleansed", "account_ids", ids)
    _delta_util.seed(tmp_path, "curated", "dim_account", pl.DataFrame(
        [(f"u-{c}", c, "n", "Banco Fictício", "BANK", "BRL", dono) for c, _, dono in contas],
        schema={"account_uuid": pl.Utf8, "pluggy_account_id": pl.Utf8, "name": pl.Utf8, "institution": pl.Utf8,
                "type": pl.Utf8, "currency": pl.Utf8, "pessoa": pl.Utf8}, orient="row"))


def test_a_holding_takes_the_one_owner_of_its_connection_and_no_holding_is_dropped(tmp_path):
    _seed_accounts_with_owners(tmp_path, [
        ("acc-1", "item-ana", "pessoa-ana"), ("acc-2", "item-ana", "pessoa-ana"),
        ("acc-3", "item-misto", "pessoa-ana"), ("acc-4", "item-misto", "pessoa-bia"),
        ("acc-5", "item-sem-dono", None),
        ("acc-6", "item-meio", "pessoa-bia"), ("acc-7", "item-meio", None),
    ])
    _seed_cleansed_investments(tmp_path, [
        {"id": f"inv-{item}", "itemId": f"item-{item}", "type": "FIXED_INCOME", "name": f"CDB {item}"}
        for item in ("ana", "misto", "sem-dono", "meio", "sem-conta")
    ])
    _run(tmp_path)
    donos = {r["pluggy_holding_id"]: r["pessoa"] for r in _read_dim(tmp_path)}
    assert donos == {"inv-ana": "pessoa-ana", "inv-misto": None, "inv-sem-dono": None, "inv-meio": None,
                     "inv-sem-conta": None}


def test_a_dim_account_without_the_owner_column_stops_the_run(tmp_path):
    # df-8x0m.23.6.8.15: read as 'nobody owns anything', it emptied every screen but the admin's in silence.
    _seed_cleansed_investments(tmp_path, [{"id": "inv-1", "itemId": "item-ficticio", "type": "FIXED_INCOME",
                                           "name": "CDB"}])
    _seed_institution_via_accounts(tmp_path, institutions={"item-ficticio": "Banco Fictício"})
    dim = _delta_util.read(tmp_path, "curated", "dim_account").drop("pessoa")
    _delta_util.seed(tmp_path, "curated", "dim_account", dim)
    with pytest.raises(pl.exceptions.ColumnNotFoundError, match="pessoa"):
        _run(tmp_path)
