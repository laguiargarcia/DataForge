import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(encoding="utf-8"))

parser = argparse.ArgumentParser()
parser.add_argument("--target", required=True)
args = parser.parse_args()

# A raw layer the demo wrote (finance_demo's synthetic fetch leaves this file in it) is fabricated
# data: landing real partitions next to it would mix the two for good. Refuse before any Pluggy call
# or write; delete data/ to go from the demo to real data.
SYNTHETIC_MARKER = "SYNTHETIC"
raw_root = _connection_root(args.target)
if (raw_root / SYNTHETIC_MARKER).exists():
    print(f"refusing to land real data: {raw_root} holds the demo's synthetic data "
          f"({SYNTHETIC_MARKER} file). Delete data/ before running finance_daily on this checkout.")
    sys.exit(1)

# The items come from the items table of the app database (df-qrc49.3).
items = pluggy_items()

now = datetime.now(timezone.utc)
ingestion_date = now.date()
# ingested_at is the fetch: the UTC instant of this run, fixed width ("YYYY-MM-DDTHH:MM:SS.ffffffZ"),
# on every row it lands (df-5exw.1). Its first 10 characters are the day that names the partition
# (`ingestion_date=`); a second fetch of the day is appended to the day's file under its own instant.
# Compared as text it orders the fetches: partitions written before df-5exw.1 carry the bare day
# ("YYYY-MM-DD"), which sorts before every instant of that day.
ingested_at = now.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
all_accounts: list = []
all_transactions: list = []
all_bills: list = []
all_investments: list = []
all_items: list = []

# Every fetch comes before every write, and a failed Pluggy call raises (df-ahua.10.1): a run that
# fails anywhere in this loop writes nothing, so the task's retry starts from the same disk.
for entry in items:
    item_id = entry.item_id
    # When the item last brought data, keyed by its number in the items table for the warning (df-hm2fm):
    # a number is never used again, and the id never leaves the raw.
    # And how its last sync went (df-gfr7f): executionStatus, whether that sync brought the transactions, and
    # when the next one runs. statusDetail and each product in it can be null.
    item = get_item(item_id)
    synced = (item.get("statusDetail") or {}).get("transactions") or {}
    all_items.append({"id": item_id, "item": str(entry.numero), "status": item.get("status"),
                      "lastUpdatedAt": item.get("lastUpdatedAt"), "consentExpiresAt": item.get("consentExpiresAt"),
                      "executionStatus": item.get("executionStatus"),
                      "transactionsIsUpdated": synced.get("isUpdated"),
                      "transactionsLastUpdatedAt": synced.get("lastUpdatedAt"),
                      "nextAutoSyncAt": item.get("nextAutoSyncAt")})
    # An item Pluggy no longer has does not stop the other banks (df-6kpd8): its row lands with that status, which
    # the daily's check turns into a notice (functions.py::gone_item_rule), and there is nothing else to ask of it.
    if item.get("status") == ITEM_GONE:
        print(f"item {entry.numero}: não existe mais no Pluggy; a coleta segue sem ele")
        continue

    accounts = list_accounts(item_id).get("results", [])
    all_accounts.extend(accounts)
    for account in accounts:
        txn_resp = list_transactions(account["id"])
        for txn in txn_resp.get("results", []):
            txn["accountId"] = account["id"]
            txn["accountName"] = account.get("name", "")
            all_transactions.append(txn)

        # Bills (credit-card statements) only exist for CREDIT accounts; a BANK account's
        # /bills returns total:0. The bill payload has NO native accountId, so tag it here
        # the same way transactions are tagged.
        if account.get("type") == "CREDIT":
            bills_resp = list_bills(account["id"])
            for bill in bills_resp.get("results", []):
                bill["accountId"] = account["id"]
                bill["accountName"] = account.get("name", "")
                all_bills.append(bill)

    inv_resp = list_investments(item_id)
    for inv in inv_resp.get("results", []):
        inv["itemId"] = item_id
        all_investments.append(inv)

for rec in all_accounts + all_transactions + all_bills + all_investments + all_items:
    rec["ingested_at"] = ingested_at

if all_accounts:
    out = write_parquet_partition(args.target, "accounts", all_accounts, ingestion_date)
    print(f"accounts: {len(all_accounts)} -> {out}")
if all_transactions:
    out = write_parquet_partition(args.target, "transactions", all_transactions, ingestion_date)
    print(f"transactions: {len(all_transactions)} -> {out}")
if all_bills:
    out = write_parquet_partition(args.target, "bills", all_bills, ingestion_date)
    print(f"bills: {len(all_bills)} -> {out}")
if all_investments:
    out = write_parquet_partition(args.target, "investments", all_investments, ingestion_date)
    print(f"investments: {len(all_investments)} -> {out}")
if all_items:
    out = write_parquet_partition(args.target, "items", all_items, ingestion_date)
    print(f"items: {len(all_items)} -> {out}")
