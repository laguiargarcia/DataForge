import argparse
import glob as _glob
import sys
from datetime import datetime
from pathlib import Path

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))

# Whether the Pluggy has anything the last fetch did not see (df-7p0bm.2): the first task of the job coleta,
# for the ninho to ask for when the Finanças screen opens and from the Atualizar agora of a bank (df-7p0bm.3). Each item
# of the MeuPluggy connector syncs once a day, or when its owner refreshes it by hand (df-ikltj), and its
# lastUpdatedAt says when: so one GET /items/{id} per item answers, in a second or two, whether a fetch would
# land anything new. Nothing new: the task exits with the engine's skip code and the run ends there, writing
# nothing. This script only reads: it never writes data/.
#
# The items are the fetch's: the rows of the app's items table that are not removed (functions.py::pluggy_items,
# df-qrc49.3). The key is the item's Pluggy id (raw.items.id), never raw.items.item: that was the item's position in
# the old list of the .env in the partitions written before df-qrc49.3, and is its number in the table since. An id raw.items never
# had is new (a reconnect gives the item a new id). An id that left the table is not asked.

parser = argparse.ArgumentParser()
parser.add_argument("--source", required=True)
args = parser.parse_args()

# An item whose MeuPluggy authorization ran out answers LOGIN_ERROR (functions.py::LOGIN_ERROR), and one deleted at
# the Pluggy a 404 (::ITEM_GONE, df-6kpd8). The first time the Pluggy says so it is news (df-nwxln): the fetch lands
# that status and the daily's check (functions.py::item_rules) puts the notice on the Finanças screen within the run.
# Its lists bring nothing, which removes nothing, and the 06:00 finance_daily lands the same every day anyway. Once
# raw.items holds the status it is no longer news, so a screen that opens every 10 minutes does not run the daily
# each time.
LOST = {LOGIN_ERROR: f"autorização vencida ({LOGIN_ERROR}), para o aviso",
        ITEM_GONE: "não existe mais no Pluggy, para o aviso"}


def _instant(text):
    # Pluggy's timestamps are ISO 8601 in UTC with a trailing Z; compared as instants, not as text.
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def last_seen(raw_root):
    # For each item id raw.items holds: the newest lastUpdatedAt over every fetch of every day (None when it was
    # only ever null) and the status of its latest fetch (ingested_at orders the fetches; a partition written
    # before df-5exw.1 carries the bare day, which sorts before every instant of it).
    files = sorted(_glob.glob(str(raw_root / "items" / "ingestion_date=*" / "data.parquet")))
    if not files:
        return {}
    items = read_raw(files).sort("ingested_at").select("id", "lastUpdatedAt", "status")
    seen = {}
    for item_id, updated, status in items.iter_rows():
        newest = seen.get(item_id, (None, None))[0]
        if updated is not None and (newest is None or _instant(updated) > newest):
            newest = _instant(updated)
        seen[item_id] = (newest, status)
    return seen


items = pluggy_items()

seen = last_seen(_connection_root(args.source))
# Items are named by their number in the table, never by their id (a real value).
news = []
for entry in items:
    item = get_item(entry.item_id)
    updated = item.get("lastUpdatedAt")
    if entry.item_id not in seen:
        news.append(f"item {entry.numero}: nunca coletado")
        continue
    newest, last_status = seen[entry.item_id]
    status = item.get("status")
    if status in LOST:
        if last_status != status:
            news.append(f"item {entry.numero}: {LOST[status]}")
    elif last_status in LOST:
        # It is back (a passing 404, say), maybe with the same lastUpdatedAt: the fetch clears the notice.
        news.append(f"item {entry.numero}: voltou ao Pluggy")
    elif updated is not None and (newest is None or _instant(updated) > newest):
        news.append(f"item {entry.numero}: atualizado em {updated}")

if not news:
    print(f"nada novo no Pluggy desde a última coleta ({len(items)} itens conferidos)")
    sys.exit(SKIP_EXIT_CODE)
print("dado novo no Pluggy: " + "; ".join(news))
