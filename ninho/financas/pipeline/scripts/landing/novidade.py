import argparse
import glob as _glob
import os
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
# ITEM_IDS in the partitions written before df-qrc49.3, and is its number in the table since. An id raw.items never
# had is new (a reconnect gives the item a new id). An id that left the table is not asked.

parser = argparse.ArgumentParser()
parser.add_argument("--source", required=True)
args = parser.parse_args()

# An item whose MeuPluggy authorization ran out answers LOGIN_ERROR (functions.py::LOGIN_ERROR). The first time
# the Pluggy says so it is news (df-nwxln): the fetch lands that status and the daily's check
# (functions.py::expired_item_rule) puts the notice on the Finanças screen within the run. Its lists come back
# empty, which removes nothing, and the 06:00 finance_daily lands the same every day anyway. Once raw.items holds
# the status it is no longer news, so a screen that opens every 10 minutes does not run the daily each time.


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
# The same guard as landing2raw.py's, which leaves with it (df-qrc49.12): no row in the table while the .env still
# lists items means the ninho server has not moved them yet, and "nothing to ask" would read as "nothing new".
if not items and os.getenv("ITEM_IDS", "").strip() and not pluggy_items(removed=True):
    raise RuntimeError("the Pluggy items are still in ITEM_IDS of the .env and the items table of the app "
                       "database has none: start the ninho server once, it moves them, then run again")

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
    if item.get("status") == LOGIN_ERROR:
        if last_status != LOGIN_ERROR:
            news.append(f"item {entry.numero}: autorização vencida ({LOGIN_ERROR}), para o aviso")
    elif updated is not None and (newest is None or _instant(updated) > newest):
        news.append(f"item {entry.numero}: atualizado em {updated}")

if not news:
    print(f"nada novo no Pluggy desde a última coleta ({len(items)} itens conferidos)")
    sys.exit(SKIP_EXIT_CODE)
print("dado novo no Pluggy: " + "; ".join(news))
