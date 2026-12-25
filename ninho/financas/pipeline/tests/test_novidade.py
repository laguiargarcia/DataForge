"""novidade.py, the first task of the job coleta (df-7p0bm.2), against the fake Pluggy: it asks each item of
the app's items table for its lastUpdatedAt and compares it with raw.items, by item id. Nothing new: it exits with the engine's
skip code; something new: exit 0, and the job goes on to the fetch; an item whose authorization ran out: it fails.
It only reads: raw is byte-for-byte the same after any outcome. How the job ends in each case: test_job_wiring.py.
"""
import polars as pl
import pytest

from dataforge.parser import load_job
from dataforge.tasks import SKIP_EXIT_CODE
from tests import _delta_util
from tests import _fake_pluggy as fp
from tests._fake_pluggy import Reply

NOON = "2030-01-15T12:00:00.000Z"
LATER = "2030-01-15T12:00:01.000Z"
EARLIER = "2030-01-15T11:59:59.000Z"


@pytest.fixture
def ws(tmp_path):
    return tmp_path / "ws"


@pytest.fixture
def raw(ws):
    return fp.make_workspace(ws)


@pytest.fixture
def pluggy(monkeypatch, ws, raw):
    """The fake, installed fail-closed, with items item-a and item-b."""
    fake = fp.FakePluggy()
    for key, value in fp.FAKE_ENV.items():
        monkeypatch.setenv(key, value)
    fp.set_items(ws, "item-a", "item-b")
    fp.install(monkeypatch.setattr, fake, ws)
    return fake


def seen(raw, day="2030-01-14", status="UPDATED", **updated):
    """raw.items as a fetch of `day` left it: one row per item id given, with that lastUpdatedAt and `status`."""
    fp.write_partition(raw, "items", day, [
        {"id": item_id.replace("_", "-"), "item": str(n), "status": status, "lastUpdatedAt": at,
         "ingested_at": f"{day}T09:00:00.000000Z"}
        for n, (item_id, at) in enumerate(updated.items(), start=1)])


def exit_code(ws, capsys):
    """Run novidade.py --source raw; its exit code (0 when it ended normally) and what it printed."""
    try:
        fp.run_script(ws, "novidade.py", ["--source", "raw"])
        code = 0
    except SystemExit as exc:
        code = exc.code
    return code, capsys.readouterr().out


def test_the_skip_code_is_the_engines():
    ns = _delta_util.exec_functions({})
    assert ns["SKIP_EXIT_CODE"] == SKIP_EXIT_CODE


def test_nothing_new_since_the_last_fetch_skips_and_writes_nothing(pluggy, ws, raw, capsys):
    seen(raw, item_a=NOON, item_b=NOON)
    pluggy.items = {"item-a": fp.item("item-a", NOON), "item-b": fp.item("item-b", NOON)}
    before = fp.hashes(raw)

    code, out = exit_code(ws, capsys)

    assert code == SKIP_EXIT_CODE
    assert "nada novo" in out
    assert fp.hashes(raw) == before
    assert sorted(u for u in pluggy.urls() if "/items/" in u) == ["https://api.pluggy.ai/items/item-a",
                                                                   "https://api.pluggy.ai/items/item-b"]


@pytest.mark.parametrize("at", [LATER, "2030-01-15T12:00:01Z"])
def test_a_newer_last_update_of_one_item_goes_on_to_the_fetch(pluggy, ws, raw, capsys, at):
    """Compared as instants: Pluggy's text with or without milliseconds."""
    seen(raw, item_a=NOON, item_b=NOON)
    pluggy.items = {"item-a": fp.item("item-a", NOON), "item-b": fp.item("item-b", at)}

    code, out = exit_code(ws, capsys)

    assert code == 0
    assert "item 2: atualizado" in out
    assert "item-b" not in out


def test_a_stored_fraction_of_a_second_later_than_pluggy_is_not_new(pluggy, ws, raw, capsys):
    """Where text and instant disagree: as text "...00Z" sorts after "...00.500Z"; as an instant it is before."""
    seen(raw, item_a=NOON, item_b="2030-01-15T12:00:00.500Z")
    pluggy.items = {"item-a": fp.item("item-a", NOON), "item-b": fp.item("item-b", "2030-01-15T12:00:00Z")}
    assert exit_code(ws, capsys)[0] == SKIP_EXIT_CODE


def test_an_older_last_update_is_not_new(pluggy, ws, raw, capsys):
    seen(raw, item_a=NOON, item_b=NOON)
    pluggy.items = {"item-a": fp.item("item-a", EARLIER), "item-b": fp.item("item-b", NOON)}
    assert exit_code(ws, capsys)[0] == SKIP_EXIT_CODE


def test_the_newest_fetch_of_any_day_is_the_reference(pluggy, ws, raw, capsys):
    """An older day with a newer lastUpdatedAt (a fetch of the day before) still counts: max over all fetches."""
    seen(raw, "2030-01-13", item_a=NOON, item_b=NOON)
    seen(raw, "2030-01-14", item_a=EARLIER, item_b=EARLIER)
    pluggy.items = {"item-a": fp.item("item-a", NOON), "item-b": fp.item("item-b", NOON)}
    assert exit_code(ws, capsys)[0] == SKIP_EXIT_CODE


def test_an_item_never_fetched_is_new(pluggy, ws, raw, capsys):
    """A reconnect gives the item a new id: an id raw.items never had is new, whatever its lastUpdatedAt."""
    seen(raw, item_a=NOON)
    pluggy.items = {"item-a": fp.item("item-a", NOON), "item-b": fp.item("item-b", EARLIER)}

    code, out = exit_code(ws, capsys)

    assert code == 0
    assert "item 2: nunca coletado" in out


def test_no_raw_items_yet_is_new(pluggy, ws, capsys):
    assert exit_code(ws, capsys)[0] == 0


def test_an_item_that_left_the_table_is_not_asked_and_does_not_count(pluggy, ws, raw, capsys):
    fp.set_items(ws, "item-a")
    seen(raw, item_a=NOON, item_old="2020-01-01T00:00:00.000Z")
    pluggy.items = {"item-a": fp.item("item-a", NOON)}

    assert exit_code(ws, capsys)[0] == SKIP_EXIT_CODE
    assert [u for u in pluggy.urls() if "/items/" in u] == ["https://api.pluggy.ai/items/item-a"]


def test_a_stored_null_last_update_is_older_than_any(pluggy, ws, raw, capsys):
    seen(raw, item_a=NOON, item_b=None)
    pluggy.items = {"item-a": fp.item("item-a", NOON), "item-b": fp.item("item-b", NOON)}
    assert exit_code(ws, capsys)[0] == 0


def test_an_item_with_no_last_update_at_pluggy_is_not_new(pluggy, ws, raw, capsys):
    seen(raw, item_a=NOON, item_b=NOON)
    pluggy.items = {"item-a": fp.item("item-a", NOON),
                    "item-b": {"id": "item-b", "status": "UPDATED", "lastUpdatedAt": None}}
    assert exit_code(ws, capsys)[0] == SKIP_EXIT_CODE


def test_an_authorization_that_just_ran_out_is_news_so_the_fetch_lands_it_for_the_notice(pluggy, ws, raw, capsys):
    """LOGIN_ERROR the first time (df-nwxln): the fetch lands the status and the daily's check warns, the same run.
    Its lastUpdatedAt does not move, so only the status says it."""
    seen(raw, item_a=NOON, item_b=NOON)
    pluggy.items = {"item-a": fp.item("item-a", NOON), "item-b": fp.item("item-b", NOON, status="LOGIN_ERROR")}
    before = fp.hashes(raw)

    code, out = exit_code(ws, capsys)

    assert code == 0
    assert "item 2: autorização vencida" in out
    assert "item-b" not in out
    assert fp.hashes(raw) == before


def test_an_authorization_already_recorded_as_run_out_is_not_news_again(pluggy, ws, raw, capsys):
    """The screen asks every 10 minutes: an item still in LOGIN_ERROR, as raw.items has it, must not run the daily
    each time, even with a lastUpdatedAt that moved."""
    seen(raw, "2030-01-13", item_a=NOON)
    seen(raw, "2030-01-14", status="LOGIN_ERROR", item_b=NOON)
    pluggy.items = {"item-a": fp.item("item-a", NOON), "item-b": fp.item("item-b", LATER, status="LOGIN_ERROR")}
    assert exit_code(ws, capsys)[0] == SKIP_EXIT_CODE


def test_a_later_fetch_of_the_day_in_a_file_of_its_own_is_read(pluggy, ws, raw, capsys):
    """df-8x0m.23.78: what the day's second fetch brought is not news again."""
    seen(raw, item_a=NOON, item_b=NOON)
    first = raw / "items" / "ingestion_date=2030-01-14" / "data.parquet"
    later = "2030-01-14T20:00:00.000Z"
    pl.read_parquet(first).with_columns(lastUpdatedAt=pl.lit(later), ingested_at=pl.lit("2030-01-14T21:00:00.000000Z")
                                        ).write_parquet(first.with_name("data_002.parquet"))
    pluggy.items = {"item-a": fp.item("item-a", later), "item-b": fp.item("item-b", later)}
    assert exit_code(ws, capsys)[0] == SKIP_EXIT_CODE


def test_the_status_of_the_latest_fetch_is_the_one_compared(pluggy, ws, raw, capsys):
    """Expired once, reconnected under the same id, expired again: news again, since the latest fetch said UPDATED."""
    seen(raw, "2030-01-13", status="LOGIN_ERROR", item_a=NOON, item_b=NOON)
    seen(raw, "2030-01-14", item_a=NOON, item_b=NOON)
    pluggy.items = {"item-a": fp.item("item-a", NOON), "item-b": fp.item("item-b", NOON, status="LOGIN_ERROR")}
    assert exit_code(ws, capsys)[0] == 0


def test_an_item_the_pluggy_no_longer_has_is_news_once(pluggy, ws, raw, capsys):
    """df-6kpd8: a 404 is news the first time, so the fetch lands it for the notice, and not after raw.items has it."""
    seen(raw, "2030-01-13", item_a=NOON, item_b=NOON)
    pluggy.items = {"item-a": fp.item("item-a", NOON), "item-b": Reply(404, None)}

    code, out = exit_code(ws, capsys)

    assert code == 0
    assert "item 2: não existe mais no Pluggy" in out
    assert "item-b" not in out

    seen(raw, "2030-01-14", status="NOT_FOUND", item_b=None)
    assert exit_code(ws, capsys)[0] == SKIP_EXIT_CODE


@pytest.mark.parametrize("status", ["NOT_FOUND", "LOGIN_ERROR"])
def test_an_item_that_came_back_with_the_same_last_update_is_news_so_the_notice_clears(pluggy, ws, raw, capsys, status):
    """df-6kpd8: after a passing 404 the notice tells the person to disconnect a bank that is there."""
    seen(raw, "2030-01-13", item_a=NOON, item_b=NOON)
    seen(raw, "2030-01-14", status=status, item_b=None)
    pluggy.items = {"item-a": fp.item("item-a", NOON), "item-b": fp.item("item-b", NOON)}

    code, out = exit_code(ws, capsys)

    assert code == 0
    assert "item 2: voltou ao Pluggy" in out


def test_a_pluggy_error_fails_the_task(pluggy, ws, raw):
    seen(raw, item_a=NOON, item_b=NOON)
    pluggy.items = {"item-a": Reply(500, None)}
    with pytest.raises(RuntimeError, match="GET /items answered HTTP 500"):
        fp.run_script(ws, "novidade.py", ["--source", "raw"])


def test_no_items_asks_nothing_and_skips(pluggy, ws, capsys):
    """The demo and a checkout with no bank: no Pluggy call at all, not even the token."""
    fp.set_items(ws)
    assert exit_code(ws, capsys)[0] == SKIP_EXIT_CODE
    assert pluggy.calls == []


def test_the_job_coleta_is_novidade_then_the_daily_as_a_sub_job():
    job = load_job(_delta_util.ROOT, "coleta")
    tasks = {t.name: t for t in job.tasks}
    assert set(tasks) == {"novidade", "diario"}
    assert (tasks["novidade"].script, tasks["novidade"].params) == ("landing/novidade.py", {"source": "raw"})
    assert (tasks["diario"].type, tasks["diario"].job) == ("job", "finance_daily")
    assert [(e.task, e.when) for e in tasks["diario"].depends_on] == [("novidade", ["succeeded"])]
    assert (job.env_file, job.schedule) == (load_job(_delta_util.ROOT, "finance_daily").env_file, None)
