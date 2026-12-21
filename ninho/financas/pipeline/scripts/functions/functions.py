import ast
import contextlib
import json
import os
import re
import time
import unicodedata
from datetime import date, datetime, timedelta, timezone
from http import HTTPStatus

import requests
import yaml
import polars as pl
from pathlib import Path
from urllib.parse import urlsplit
from dotenv import load_dotenv

from ninho.financas.regras import edicao as _edicao, itens as _itens

load_dotenv()

CLIENT_ID = os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET")

# Pluggy paginated endpoints: max page size (used by list_transactions / list_investments).
PLUGGY_PAGE_SIZE = 500
# Every Pluggy call gives up after this many seconds, so a stalled connection fails the task (and its
# retry) instead of holding the daily job forever.
PLUGGY_TIMEOUT_SECONDS = 60
# Pluggy API keys last 2 h; reuse one for that long.
PLUGGY_TOKEN_TTL_SECONDS = 7200
# Most pages one paginated call may read (df-ahua.10.2): at 500 rows a page that is far beyond any
# real history, so reaching it means Pluggy's paging is broken and the call raises instead of looping.
PLUGGY_MAX_PAGES = 1000
# The exit code a task script uses to say it decided there is nothing to do this time: the engine records the
# task skipped, does not try it again, and skips what depends on it, without failing the run. It must equal
# the engine's dataforge/tasks/__init__.py::SKIP_EXIT_CODE (tests/test_novidade.py checks it).
SKIP_EXIT_CODE = 77
# The JSON media type every Pluggy call sends and accepts.
JSON_MEDIA_TYPE = "application/json"
# Where the workspace keeps its connection paths, relative to the workspace root.
CONNECTIONS_FILE = Path("connections") / "connections.yaml"

# The cached API key and when it was created: one dict, mutated in place, so no `global`.
_api_token_cache = {"token": None, "created_at": 0.0}


def _require_ok(response, route):
    # A Pluggy call that did not answer 200 fails the fetch task (df-ahua.10.1): the script exits
    # non-zero, the engine retries the task and the job ends failed, instead of landing a partial day.
    # The message names the route and the status only: never the key, never the body (it may hold
    # personal data).
    if response.status_code != HTTPStatus.OK:
        raise RuntimeError(f"Pluggy {route} answered HTTP {response.status_code}")


def get_api_token():
    now = time.time()
    cached = _api_token_cache["token"]
    if cached is not None and (now - _api_token_cache["created_at"]) < PLUGGY_TOKEN_TTL_SECONDS:
        return cached
    url = "https://api.pluggy.ai/auth"
    body = {"clientId": CLIENT_ID, "clientSecret": CLIENT_SECRET}
    headers = {"accept": JSON_MEDIA_TYPE, "content-type": JSON_MEDIA_TYPE}
    response = requests.post(url, json=body, headers=headers, timeout=PLUGGY_TIMEOUT_SECONDS)
    _require_ok(response, "POST /auth")
    _api_token_cache["token"] = response.json().get("apiKey")
    _api_token_cache["created_at"] = now
    return _api_token_cache["token"]


def list_accounts(item_id):
    token = get_api_token()
    if token is None:
        raise RuntimeError("list_accounts: Pluggy POST /auth answered 200 without an apiKey")
    url = f"https://api.pluggy.ai/accounts?itemId={item_id}"
    headers = {"accept": JSON_MEDIA_TYPE, "X-API-KEY": token}
    response = requests.get(url, headers=headers, timeout=PLUGGY_TIMEOUT_SECONDS)
    _require_ok(response, "GET /accounts")
    return response.json()


# The status get_item gives an item Pluggy no longer has (df-6kpd8). It is ours: Pluggy answers a 404, not a status.
ITEM_GONE = "NOT_FOUND"


def get_item(item_id):
    # The item itself: its lastUpdatedAt says when the bank connection last brought data (df-hm2fm). A 404 is an
    # answer about this one item (deleted at Pluggy), so it comes back as the status ITEM_GONE, not as a failed call.
    token = get_api_token()
    if token is None:
        raise RuntimeError("get_item: Pluggy POST /auth answered 200 without an apiKey")
    url = f"https://api.pluggy.ai/items/{item_id}"
    headers = {"accept": JSON_MEDIA_TYPE, "X-API-KEY": token}
    response = requests.get(url, headers=headers, timeout=PLUGGY_TIMEOUT_SECONDS)
    if response.status_code == HTTPStatus.NOT_FOUND:
        return {"id": item_id, "status": ITEM_GONE}
    _require_ok(response, "GET /items")
    return response.json()


def list_transactions(account_id):
    token = get_api_token()
    if token is None:
        raise RuntimeError("list_transactions: Pluggy POST /auth answered 200 without an apiKey")
    headers = {"accept": JSON_MEDIA_TYPE, "X-API-KEY": token}
    all_results = []
    base = "https://api.pluggy.ai/v2/transactions"
    # Pluggy v2/transactions uses cursor pagination (the `next` field) and REJECTS a pageSize
    # param: sending it returns 400 "property pageSize should not exist". Request bare and
    # follow `next` until it is null. (Bills/investments still take pageSize — this is v2-only.)
    url = f"{base}?accountId={account_id}"
    page = 1
    requested = set()   # a `next` that leads back to a page already read would loop forever (df-ahua.10.2)
    while True:
        if url in requested:
            raise RuntimeError(f"list_transactions: Pluggy's next cursor repeats at page {page} "
                               f"for account {account_id}; stopping instead of looping")
        requested.add(url)
        response = requests.get(url, headers=headers, timeout=PLUGGY_TIMEOUT_SECONDS)
        _require_ok(response, f"GET /v2/transactions (page {page})")
        data = response.json()
        results = data.get("results", [])
        all_results.extend(results)
        print(f"  account {account_id}: page {page}, fetched {len(all_results)} so far")
        next_cursor = data.get("next")
        if next_cursor is None:
            break
        if page >= PLUGGY_MAX_PAGES:
            raise RuntimeError(f"list_transactions: still a next cursor after {page} pages "
                               f"for account {account_id}; stopping instead of looping")
        if next_cursor.startswith("http"):
            # The API key goes with the request: follow a full URL only to Pluggy itself (df-ahua.10.4).
            pluggy_host = urlsplit(base).netloc
            next_url = urlsplit(next_cursor)
            if (next_url.scheme, next_url.netloc) != ("https", pluggy_host):
                raise RuntimeError(f"list_transactions: refusing a next URL that is not https://{pluggy_host} "
                                   f"(it would carry the API key)")
            url = next_cursor
        else:
            url = base + "?" + next_cursor.lstrip("?")
        page += 1
    return {"results": all_results, "total": len(all_results)}


def _last_numbered_page(what, page, data, fetched):
    """Whether a page-number loop (list_bills, list_investments) has read its last page (df-ahua.10.2).

    `total` decides, as before: the loop ends once that many rows are in. Besides that, an empty page
    ends it, since asking for more would loop forever, and PLUGGY_MAX_PAGES raises. Counts that
    disagree with what was served are printed as a WARNING, and the rows read so far are kept."""
    total = data.get("total", 0)
    total_pages = data.get("totalPages")
    if len(fetched) >= total:
        if len(fetched) > total or (isinstance(total_pages, int) and page < total_pages):
            print(f"WARNING {what}: Pluggy's counts disagree: {len(fetched)} rows by page {page}, "
                  f"total={total}, totalPages={total_pages}; stopped on total, later pages not requested")
        return True
    if not data.get("results"):
        print(f"WARNING {what}: page {page} came back empty with {len(fetched)} of total={total} rows read; "
              f"keeping the rows read")
        return True
    if page >= PLUGGY_MAX_PAGES:
        raise RuntimeError(f"{what}: {len(fetched)} of total={total} rows after {page} pages; "
                           f"stopping instead of looping")
    return False


def list_bills(account_id):
    token = get_api_token()
    if token is None:
        raise RuntimeError("list_bills: Pluggy POST /auth answered 200 without an apiKey")
    headers = {"accept": JSON_MEDIA_TYPE, "X-API-KEY": token}
    all_results = []
    page = 1
    while True:
        url = f"https://api.pluggy.ai/bills?accountId={account_id}&pageSize={PLUGGY_PAGE_SIZE}&page={page}"
        response = requests.get(url, headers=headers, timeout=PLUGGY_TIMEOUT_SECONDS)
        _require_ok(response, f"GET /bills (page {page})")
        data = response.json()
        results = data.get("results", [])
        all_results.extend(results)
        total = data.get("total", 0)
        print(f"  account {account_id}: bills page {page}, fetched {len(all_results)}/{total}")
        if _last_numbered_page(f"bills of account {account_id}", page, data, all_results):
            break
        page += 1
    return {"results": all_results, "total": len(all_results)}


def list_investments(item_id):
    token = get_api_token()
    if token is None:
        raise RuntimeError("list_investments: Pluggy POST /auth answered 200 without an apiKey")
    headers = {"accept": JSON_MEDIA_TYPE, "X-API-KEY": token}
    all_results = []
    page = 1
    while True:
        url = f"https://api.pluggy.ai/investments?itemId={item_id}&pageSize={PLUGGY_PAGE_SIZE}&page={page}"
        response = requests.get(url, headers=headers, timeout=PLUGGY_TIMEOUT_SECONDS)
        _require_ok(response, f"GET /investments (page {page})")
        data = response.json()
        results = data.get("results", [])
        all_results.extend(results)
        total = data.get("total", 0)
        print(f"  item {item_id}: page {page}, fetched {len(all_results)}/{total}")
        if _last_numbered_page(f"investments of item {item_id}", page, data, all_results):
            break
        page += 1
    return {"results": all_results, "total": len(all_results)}


def _workspace_root() -> Path:
    # Every script sits at scripts/<layer>/x.py, two dirs under the workspace root.
    return Path(__file__).parent.parent.parent


def _connection_config(name: str) -> dict:
    connections_path = _workspace_root() / CONNECTIONS_FILE
    with open(connections_path, encoding="utf-8") as f:
        return yaml.safe_load(f)["connections"][name]


# The engine gives every python task the workspace's state folder (df-8x0m.23.14.13.3): where the data,
# the notices and the backups live when the registry keeps them apart from the code. Without it the
# state folder is the workspace itself, as before. connections.yaml is code and stays read from the
# workspace; its paths join the state folder, which sits at the workspace's depth so ../.. still lands
# on the same folders (df-8x0m.23.14.13.4).
WORKSPACE_STATE_ENV = "DATAFORGE_WORKSPACE_STATE"


def _state_root() -> Path:
    state = os.environ.get(WORKSPACE_STATE_ENV)
    return Path(state) if state else _workspace_root()


def _connection_root(name: str) -> Path:
    return _state_root() / _connection_config(name)["path"]


def pluggy_items():
    # The house's Pluggy items the fetch walks, in the order of their number: the rows of the items table
    # of the app database that are not removed (ninho/financas/regras/itens.py, df-qrc49.3). The ninho
    # server alone writes that table; here it is read only.
    with contextlib.closing(_edicao.abrir_leitura(_connection_root("banco_app"))) as conn:
        return [item for item in _itens.ler(conn) if item.estado != _itens.REMOVIDO]


def stopped_items():
    # The ids of the items their owner marked as stopped, for stale_item_rule.
    return [item.item_id for item in pluggy_items() if item.estado == _itens.PARADO]


# The temp file write_parquet_partition writes before moving it onto data.parquet (df-ahua.10.5).
# It starts with "." and does not end in .parquet, so no reader glob (`ingestion_date=*/data.parquet`)
# sees it; the backup skips it by this name.
RAW_PARTITION_TEMP = ".data.parquet.tmp"


def write_parquet_partition(connection_name, entity, records, ingestion_date):
    cfg = _connection_config(connection_name)
    if cfg["type"] != "parquet_dir":
        raise ValueError(f"connection {connection_name!r} is type {cfg['type']!r}, not parquet_dir")
    base = _connection_root(connection_name)
    partition_dir = base / entity / f"ingestion_date={ingestion_date.isoformat()}"
    partition_dir.mkdir(parents=True, exist_ok=True)
    out_path = partition_dir / "data.parquet"
    all_keys, seen = [], set()
    for r in records:
        for k in r:
            if k not in seen:
                all_keys.append(k); seen.add(k)
    rows = {k: [(str(r[k]) if r.get(k) is not None else None) for r in records] for k in all_keys}
    frame = pl.DataFrame(rows, schema={k: pl.Utf8 for k in all_keys})
    # Each fetch is a unit (df-5exw.1): a second fetch of the same UTC day is appended after the
    # day's earlier ones, and its rows carry their own ingested_at (the fetch's instant), so no row of
    # an earlier fetch is lost or overwritten. diagonal_relaxed unions the column sets, which differ
    # per fetch.
    if out_path.exists():
        frame = pl.concat([pl.read_parquet(out_path), frame], how="diagonal_relaxed")
    # Atomic (df-ahua.10.5): write a temp file beside data.parquet, flush it to disk, then os.replace
    # it over data.parquet in one step, so a crash leaves the old file or the new one, never a torn
    # one. The temp name is fixed, so a leftover from a crashed run is overwritten by the next write
    # of the same partition. On Windows os.replace fails while another process holds data.parquet
    # open (as the in-place write did): the task then fails.
    tmp_path = partition_dir / RAW_PARTITION_TEMP
    frame.write_parquet(str(tmp_path))
    with open(tmp_path, "r+b") as f:
        os.fsync(f.fileno())
    os.replace(tmp_path, out_path)
    return out_path


def slugify(text):
    # ASCII-fold (strip diacritics), lowercase, non-alnum runs -> single '-', none at the ends:
    # 'Banco Fictício' -> 'banco-ficticio', 'C6 Bank' -> 'c6-bank'.
    folded = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", folded.lower()).strip("-")


def _parse_transfer_number(bank_data):
    """transferNumber out of the raw bankData column, a Python-repr string (or null/None) —
    parsed defensively, mirroring how U4 repr-parses creditData. Returns None for a credit
    card / no-bankData account (transferNumber absent), a malformed blob, or a missing column."""
    if bank_data is None:
        return None
    try:
        bd = ast.literal_eval(str(bank_data))
        return bd.get("transferNumber")
    except (ValueError, SyntaxError, AttributeError):
        return None


def _last4(number):
    """last4: last 4 digits of `number` after stripping non-digits ('00012345-6' -> '3456')."""
    digits = re.sub(r"\D", "", str(number or ""))
    return digits[-4:] if digits else ""


def _account_segment(transfer_number):
    """Account-number segment of transferNumber (its last '/'-part) — used as the last4 source
    when a BANK account has no `number` ('001/0001/00012345-6' -> '00012345-6')."""
    if not transfer_number:
        return None
    return str(transfer_number).split("/")[-1].strip()


def _kind(account_type, subtype):
    """checking / savings (from subtype) for BANK; credit for CREDIT."""
    if account_type == "CREDIT":
        return "credit"
    sub = (subtype or "").upper()
    if "SAVING" in sub:
        return "savings"
    return "checking"


def _bank_code(transfer_number):
    """bank (COMPE) code = first '/'-segment of transferNumber ('001/0001/00012345-6' -> '001').
    COMPE codes are always exactly 3 digits; some connectors instead return only 'agency/account'
    (no bank code — see getfinance-pluggy-integration.md §4), where the first segment is the agency.
    Return None unless the first segment is a 3-digit code, so those fall to the plain `unknown`
    placeholder rather than being mis-keyed as `unknown-{agency}`."""
    if not transfer_number:
        return None
    first = str(transfer_number).split("/")[0].strip()
    return first if re.fullmatch(r"\d{3}", first) else None


def current_account_ids(raw_accounts):
    # id -> current_id for every account id raw ever had (df-plnmm). After a Pluggy delete-and-recreate
    # the same bank account comes back under a new id, and raw keeps the rows of the old one. Two ids
    # are one account when they have the same natural key (the bank code of their item's BANK account,
    # the kind and the last 4 digits: the parts of account_uuid, without the names config) and the old
    # one stopped arriving before the new one first arrived, never sharing a fetch with any other id
    # of that key (a fetch is an ingested_at, df-5exw.1: a reconnect between two fetches of one day
    # counts). Two ids with one key in the same fetch are two accounts, left as they are:
    # dim_account's "account_uuid is not unique" then stops the run.
    # `raw_accounts` is every raw accounts partition combined (id, itemId, type, subtype, number,
    # bankData, ingested_at; a column no fetch carried may be missing).
    for col in ("itemId", "bankData", "subtype", "number"):
        if col not in raw_accounts.columns:
            raw_accounts = raw_accounts.with_columns(pl.lit(None, dtype=pl.Utf8).alias(col))
    fetches = raw_accounts.group_by("id").agg(pl.col("ingested_at").min().alias("first_fetch"),
                                              pl.col("ingested_at").max().alias("last_fetch"))
    latest = latest_by_key([raw_accounts], ["id"], "ingested_at").join(fetches, on="id").sort("id")
    accounts = [dict(a, transfer_number=_parse_transfer_number(a["bankData"])) for a in latest.to_dicts()]
    current = {a["id"]: a["id"] for a in accounts}
    for same_key in _accounts_by_natural_key(accounts).values():
        last_fetch = max(a["last_fetch"] for a in same_key)
        newest = [a for a in same_key if a["last_fetch"] == last_fetch]
        if len(newest) == 1:
            for a in same_key:
                alone = all(a["last_fetch"] < b["first_fetch"] or b["last_fetch"] < a["first_fetch"]
                            for b in same_key if b is not a)
                if alone and a["last_fetch"] < newest[0]["first_fetch"]:
                    current[a["id"]] = newest[0]["id"]
    return pl.DataFrame({"id": list(current), "current_id": list(current.values())},
                        schema={"id": pl.Utf8, "current_id": pl.Utf8})


def _accounts_by_natural_key(accounts):
    # The accounts (dicts with itemId, type, subtype, number, transfer_number) grouped by natural key:
    # (bank code, kind, last 4 digits). A CREDIT account takes the bank code of a BANK account of its
    # item, as its institution does in dim_account (the first one with a code, in id order; dim_account
    # takes the first in cleansed's row order, which only differs for an item with BANK accounts of two banks).
    # An account with no digits or no bank code has no key, so it is never joined to another: two
    # cards of unknown banks with the same last 4 digits stay two, and dim_account refuses them.
    item_bank = {}
    for a in accounts:
        if a["type"] == "BANK" and _bank_code(a["transfer_number"]):
            item_bank.setdefault(a["itemId"], _bank_code(a["transfer_number"]))
    by_key = {}
    for a in accounts:
        bank = _bank_code(a["transfer_number"]) if a["type"] == "BANK" else item_bank.get(a["itemId"])
        last4 = _last4(a["number"] or _account_segment(a["transfer_number"]))
        if bank and last4:
            by_key.setdefault((bank, _kind(a["type"], a["subtype"]), last4), []).append(a)
    return by_key


def to_current_account(df, col, account_ids):
    # `df` with the account id in `col` replaced by its current id (current_account_ids).
    return (df.join(account_ids, left_on=col, right_on="id", how="left")
            .with_columns(pl.coalesce("current_id", col).alias(col)).drop("current_id"))


def holding_natural_key(institution, kind, due_date, name):
    # What stays the same in a holding when Pluggy's id changes on a reconnect (df-bl6n):
    # institution, kind (subtype, or type when Pluggy sends none) and the maturity day; a holding
    # with no maturity uses its name. It is also the holding_uuid a new holding gets:
    # 'Banco Fictício', 'CDB', '2031-07-22T03:00:00.000Z' -> 'banco-ficticio-cdb-2031-07-22'.
    tail = (due_date or "")[:10] or slugify(name)
    return "-".join(part for part in (slugify(institution), slugify(kind), tail) if part)


def _free_holding_uuids(key, given_here, given_anywhere):
    # The identities a holding of natural key `key` may take, in order: the ones already given to
    # this key's holdings (`given_here`, in its order), then the key itself, then key-2, key-3...
    # never one given to a holding of another key.
    yield from given_here
    n = 1
    while True:
        candidate = key if n == 1 else f"{key}-{n}"
        if candidate not in given_anywhere:
            yield candidate
        n += 1


def assign_holding_uuids(holdings, previous, known):
    # holding_uuid of every cleansed holding (df-bl6n). `holdings`: dicts with id, day (the fetch
    # day of the id's latest row), last_seen (the fetch day the id had on the run before, "" on
    # its first) and key (holding_natural_key); `previous`: id -> holding_uuid of the runs before
    # (cleansed.holding_identities, df-jppv.1); `known`: natural key -> the identities those runs
    # gave to its holdings.
    # No two holdings of one fetch day share an identity (dim_investment keeps one row of each):
    # - an id an earlier run identified keeps its identity, so a holding does not change holding_uuid
    #   from one day to the next;
    # - any other id takes, in id order, the first identity of its natural key that no holding of
    #   its day has: the ones earlier runs gave to the key, then a new one. So the new id of a
    #   reconnected holding (the old id stopped on an earlier day) continues it, and two holdings
    #   of one fetch stay two.
    # Two holdings with one natural key cannot be told apart once both ids change: they are then
    # matched in id order.
    given_anywhere = set().union(*known.values())
    by_day = {}
    for h in holdings:
        by_day.setdefault(h["day"] or "", []).append(h)
    given_by_key = {key: sorted(set(uuids)) for key, uuids in known.items()}
    out = {}
    for same_day in by_day.values():
        fetch = sorted(same_day, key=lambda h: (h["key"], h["id"]))
        out.update(_holding_uuids_of_one_fetch(fetch, previous, given_by_key, given_anywhere))
    return out


def _holding_uuids_of_one_fetch(fetch, previous, given_by_key, given_anywhere):
    # assign_holding_uuids for the holdings of one fetch day, in its two steps: the identities kept
    # from earlier runs, then a free one for each id left.
    out, taken = {}, set()
    # Two ids of one fetch that earlier runs gave one identity (the second took it while the first
    # was not arriving): the one that arrived last before this fetch had it last and keeps it, as
    # the dim, which kept the latest id of each identity, used to decide.
    for h in sorted(fetch, key=lambda h: h["last_seen"], reverse=True):
        kept = previous.get(h["id"])
        if h["id"] not in out and kept and kept not in taken:
            out[h["id"]] = kept
            taken.add(kept)
    for h in fetch:
        if h["id"] not in out:
            free = _free_holding_uuids(h["key"], given_by_key.get(h["key"], ()), given_anywhere)
            out[h["id"]] = next(u for u in free if u not in taken)
            taken.add(out[h["id"]])
    return out


def latest_by_key(frames, keys, order_by):
    # The raw -> cleansed rule shared by every raw2cleansed script (ADR 0004, df-ahua.15): combine
    # the raw partitions and keep ONE row per distinct `keys`, the one with the greatest `order_by`.
    # `frames` are the partitions in a fixed order (callers pass them sorted by path). Column sets
    # may differ per partition: diagonal_relaxed unions them and fills what is missing with null.
    # Edge cases, pinned by tests/workspaces/test_latest_by_key.py:
    # - rows whose key is null are one group, like any other key;
    # - a null `order_by` sorts FIRST in Polars' descending sort, so it beats every real value;
    # - rows tied on `order_by` keep the first in input order (earliest partition, then row order);
    #   the stable sort (maintain_order=True) is what guarantees it.
    combined = pl.concat(frames, how="diagonal_relaxed")
    return combined.sort(order_by, descending=True, maintain_order=True).unique(
        subset=keys, keep="first", maintain_order=True
    )


def kept_bill_ids(bills, referenced_bill_ids):
    # The bill ids that stand for their statement (df-hog). Pluggy may re-issue a statement under a new
    # bill id and keep returning the old one, so the bills of one account and due month are one statement:
    # the one kept is a bill some charge references (the re-issue re-keys the charges), then the latest
    # updatedAt, then the greatest id. A bill without a due date (or one that does not parse) is a
    # statement of its own.
    # `bills` has id, accountId, dueDate (text, the day in its first 10 characters) and updatedAt;
    # `referenced_bill_ids` is the cc_bill_id of the card transactions. fact_card_statement and the copy
    # rule of raw2cleansed (df-mk25) read the statements through this one choice.
    month = pl.col("dueDate").str.slice(0, 10).str.to_date("%Y-%m-%d", strict=False).dt.truncate("1mo")
    return (bills.with_columns(_referenced=pl.col("id").is_in(pl.Series(list(referenced_bill_ids),
                                                                        dtype=pl.Utf8).implode()))
            .sort(["_referenced", "updatedAt", "id"], descending=True, nulls_last=True)
            .filter(month.is_null() | (pl.int_range(pl.len()).over("accountId", month) == 0))
            ["id"])


# --- Data validation (ADR 0004: df-ahua.3 rules, df-ahua.22 reconciliation) ----------------------
# Every run checks the data BEFORE the write it protects, with validate() and a rule list below.
# A rule is data: (name, severity, check). `check` is a Polars expression that is True on every row
# breaking the rule, or a list of column names the frame must have. A column that a row rule reads
# but the frame lacks reads as all-null, as diagonal_relaxed does in raw: a "must not be null" rule
# then catches a column Pluggy stopped sending, and a rule on an optional column stays quiet.
IMPOSSIBLE = "impossible"   # validate raises: the job stops before the write, yesterday's data stays
SUSPICIOUS = "suspicious"   # recorded for the data_warnings task, which alerts; the write goes on
TAG_CARD_PAYMENT_CARD = "card_payment_card"   # etl_tag of the card-side leg of a bill payment
# etl_tag of a bank debit that paid the card of another person: an expense of the payer (df-8x0m.23.6.8.19)
TAG_PAID_ANOTHERS_CARD = "paid_anothers_card"
SAMPLE_KEYS = 5             # offending keys quoted per rule
MONEY_TOLERANCE = 0.005     # two money totals within half a centavo are equal


class DataValidationError(Exception):
    """A frame broke an `impossible` rule. The message names each rule, its count and a few keys."""


def not_in(col, values):
    # True where `col` is set and is none of `values` (a list, or a Series such as a dimension's
    # keys): an enum outside its known set, or a foreign key that does not resolve.
    return pl.col(col).is_not_null() & ~pl.col(col).is_in(pl.Series(values).implode())


def not_a_number(col):
    # True where `col` is set but does not parse as a number (raw is all text).
    return pl.col(col).is_not_null() & pl.col(col).cast(pl.Float64, strict=False).is_null()


def not_a_date(col):
    # True where `col` is set but its first 10 characters are not a YYYY-MM-DD date.
    text = pl.col(col).cast(pl.Utf8).str.slice(0, 10)
    return pl.col(col).is_not_null() & text.str.to_date("%Y-%m-%d", strict=False).is_null()


def duplicated(*cols):
    # True on every row that shares its (non-null) key with another row.
    return pl.all_horizontal([pl.col(c).is_not_null() for c in cols]) & pl.struct(list(cols)).is_duplicated()


def null_rule(col, severity=IMPOSSIBLE):
    # The rule "<col> is null", the most common one.
    return (f"{col} is null", severity, pl.col(col).is_null())


def columns_rule(cols, severity=IMPOSSIBLE, name="columns the script reads are present"):
    # The column-set rule: every column of `cols` is in the frame.
    return (name, severity, cols)


def expected_columns_rule(cols):
    # The column-set rule of a frame a script builds itself (its own schema).
    return columns_rule(cols, name="expected columns are present")


def number_rule(col):
    # The rule "<col> is not a number": a value that is set and does not parse.
    return (f"{col} is not a number", IMPOSSIBLE, not_a_number(col))


def date_rule(col):
    # The rule "<col> is not a date": a value that is set and whose day does not parse.
    return (f"{col} is not a date", IMPOSSIBLE, not_a_date(col))


def null_in_a_fetch_rule(col):
    # The rule "<col> is null on every row of a fetch": a field Pluggy stopped sending today, while
    # the older partitions still carry it (so the column itself is there). Raw frames only.
    return (f"{col} is null on every row of a fetch", SUSPICIOUS,
            pl.col(col).is_null().all().over("ingested_at"))


def _day(col):
    # The first 10 characters of `col` as a date, for raw text and typed dates alike; null when they
    # are not a YYYY-MM-DD day.
    return pl.col(col).cast(pl.Utf8).str.slice(0, 10).str.to_date("%Y-%m-%d", strict=False)


# An item of the MeuPluggy connector mirrors a connection of the owner's app and has no sync of its own:
# it stays UPDATED while the original stops, and only its lastUpdatedAt shows it (df-hm2fm). An item
# the owner knows is stopped is marked `parado` in the items table (stopped_items) and stays quiet.
STALE_ITEM_DAYS = 7


def stale_item(days=STALE_ITEM_DAYS):
    # True where the item brought nothing for more than <days> days before the fetch, on raw.items. An
    # item never updated is stale too. The warning and the published dim_item (the Bancos screen) share it.
    last = _day("lastUpdatedAt")
    return last.is_null() | ((_day("ingestion_date") - last).dt.total_days() > days)


def stale_item_rule(accepted=(), days=STALE_ITEM_DAYS):
    # The rule on raw.items, whose key is the item's number in the items table (never its id). An item Pluggy no
    # longer has carries no lastUpdatedAt and has its own rule (gone_item_rule).
    return (f"item do Pluggy sem atualizar há mais de {days} dias", SUSPICIOUS,
            stale_item(days) & pl.col("status").ne_missing(ITEM_GONE) & ~pl.col("id").is_in(list(accepted)))


# An item whose MeuPluggy authorization ran out (it lasts a year) answers this status, and its accounts and
# transactions come back EMPTY with no error (df-favtx, df-nwxln): the fetch lands an empty day for it, which
# removes nothing, and only this status says why. Its lastUpdatedAt stops, so stale_item_rule says it too, but a
# week later.
LOGIN_ERROR = "LOGIN_ERROR"
# How long before its authorization runs out an item warns (df-favtx): time to renew it in the MeuPluggy app.
CONSENT_WARN_DAYS = 30


# These three rules are one per item, named with the item's number (raw.items.item, never its id): a data notice
# carries the rule's name and never its sample keys (data_notices), and this one must say which bank to renew.


def expired_item_rule(item, accepted=()):
    # The rule "item <item>'s authorization ran out" on raw.items: the same day, where stale_item_rule needs a
    # week. An item marked stopped (accepted) stays quiet.
    return (f"item {item} do Pluggy com a autorização vencida ({LOGIN_ERROR}): reconectar no MeuPluggy", SUSPICIOUS,
            (pl.col("item") == item) & (pl.col("status") == LOGIN_ERROR) & ~pl.col("id").is_in(list(accepted)))


def gone_item_rule(item, accepted=()):
    # The rule "Pluggy no longer has item <item>" on raw.items (df-6kpd8): deleted there while the items table still
    # holds it. The bank comes back as another item, so the old one has to be disconnected too.
    return (f"item {item} não existe mais no Pluggy: conectar o banco de novo e desconectar o antigo na tela Bancos",
            SUSPICIOUS, (pl.col("item") == item) & (pl.col("status") == ITEM_GONE) & ~pl.col("id").is_in(list(accepted)))


def consent_expiring_rule(item, accepted=(), days=CONSENT_WARN_DAYS):
    # The rule "item <item>'s authorization runs out within <days> days of the fetch" on raw.items (its
    # consentExpiresAt; an item without one says nothing). One already past counts too, unless the item already
    # answers LOGIN_ERROR, which expired_item_rule says.
    left = (_day("consentExpiresAt") - _day("ingestion_date")).dt.total_days()
    return (f"item {item} do Pluggy com a autorização vencendo em {days} dias ou menos: renovar no MeuPluggy",
            SUSPICIOUS, (pl.col("item") == item) & (left <= days) & (pl.col("status") != LOGIN_ERROR)
            & ~pl.col("id").is_in(list(accepted)))


def item_rules(latest, accepted=()):
    # Every check of raw.items' latest fetch (`latest`): the stale one, and the expired, gone and
    # expiring ones of each item number it holds.
    numbers = sorted({n for n in latest["item"].to_list() if n is not None}, key=lambda n: (len(n), n))
    return [stale_item_rule(accepted), *(rule(n, accepted) for n in numbers
                                         for rule in (expired_item_rule, gone_item_rule, consent_expiring_rule))]


def run_day():
    # Today in UTC: the clock landing2raw names its partitions with (ingestion_date).
    return datetime.now(timezone.utc).date()


RUN_DAY_SLACK = timedelta(days=1)   # clocks of two machines (or WSL and Windows) may disagree a little
EARLIEST_DAY = date(2000, 1, 1)     # no account of this pipeline has a day before it
FAR_AHEAD = "366d"                  # an installment or a bill is never due further ahead than this


def after_run_day(col, today=None):
    # True where the day of `col` is later than the run day (`today`, run_day() by default) plus
    # RUN_DAY_SLACK: data from the future. `today` is the seam that makes the rule testable.
    return _day(col) > pl.lit((today or run_day()) + RUN_DAY_SLACK)


def implausible_day(col, ref=None, today=None):
    # True where the day of `col` is before EARLIEST_DAY or more than FAR_AHEAD after the day of the
    # column `ref` (the fetch's ingested_at), or after the run day when there is no `ref`.
    limit = _day(ref) if ref else pl.lit(today or run_day())
    return (_day(col) < pl.lit(EARLIEST_DAY)) | (_day(col) > limit.dt.offset_by(FAR_AHEAD))


# UTF-8 bytes decoded as cp1252 (the bug of df-ahua.4.4): an "Ã" or "Â" followed by what a
# UTF-8 continuation byte (0x80-0xBF) becomes in cp1252, or the replacement character. A plain
# "Ã"/"Â" is legitimate Portuguese ("SÃO", "CÂMBIO"): it is followed by a letter, never by these.
_MOJIBAKE = (r"Ã[\x80-\xBFŒœŠšŸŽžˆ˜–-›"
             r"€™ƒ]|Â[\x80-\xBF]|�")


def mojibake_rule(col):
    # The rule "<col> has broken encoding": text that went through a wrong decoding on its way here.
    return (f"{col} has broken encoding", SUSPICIOUS, pl.col(col).cast(pl.Utf8).str.contains(_MOJIBAKE))


def no_dim_account_rule(dim_account):
    # A fact row whose account_uuid is not in this run's dim_account: the report cannot name its
    # account (df-ahua.4.9). Built by each script from the dim_account it read.
    return ("account_uuid has no dim_account row", IMPOSSIBLE,
            not_in("account_uuid", dim_account["account_uuid"]))


MIRROR_WINDOW_DAYS = 3   # the two legs of a bill payment (bank debit, card inflow) or of a transfer between two
                         # BANK accounts of the house are within ±3 days (cleansed2curated.py)


def bill_payment_leg_without_pair_rule(fact, today=None):
    # A bill payment leg (etl_tag card_payment_bank or card_payment_card) with no leg of the other
    # side of equal |amount| within MIRROR_WINDOW_DAYS (df-7lp0). The pair of a healthy payment is
    # always there: when Pluggy renames the category of one side (df-sf61), the leg left alone shows
    # up here, not months later in a report. A leg of the last MIRROR_WINDOW_DAYS before the run day
    # (`today`, run_day() by default) may still get its pair, so it does not warn yet. A frame whose
    # columns are missing or of the wrong type is refused by the column rules; this one stays quiet.
    name = "a bill payment leg has no leg on the other side"
    schema = fact.schema
    if not ({"id", "etl_tag"} <= set(schema) and schema.get("date") == pl.Date
            and schema.get("amount", pl.Null).is_numeric()):
        return (name, SUSPICIOUS, pl.lit(False))
    # The bank debit that paid another person's card (TAG_PAID_ANOTHERS_CARD) is the bank side of that
    # card leg: the pair of a payment between two people is whole, and quiet (df-8x0m.23.6.8.19).
    legs = fact.filter(
        pl.col("etl_tag").is_in(["card_payment_bank", TAG_CARD_PAYMENT_CARD, TAG_PAID_ANOTHERS_CARD])).select(
        "id", pl.col("etl_tag").replace(TAG_PAID_ANOTHERS_CARD, "card_payment_bank"), "date",
        pl.col("amount").abs().round(2).alias("_abs"))
    paired = (
        legs.join(legs.select(pl.col("etl_tag").alias("_other_tag"), pl.col("date").alias("_other_date"),
                              "_abs"), on="_abs")
        .filter((pl.col("_other_tag") != pl.col("etl_tag"))
                & ((pl.col("date") - pl.col("_other_date")).dt.total_days().abs() <= MIRROR_WINDOW_DAYS))
        ["id"]
    )
    settled = pl.col("date") < pl.lit(today or run_day()) - timedelta(days=MIRROR_WINDOW_DAYS)
    return (name, SUSPICIOUS,
            pl.col("id").is_in(legs["id"].implode()) & ~pl.col("id").is_in(paired.implode()) & settled)


PAYMENT_SPREAD_DAYS = 20    # the payments of one bill (/bills gives the day of the last one) fall within these days
RECENT_PAYMENT_DAYS = 45    # a payment has no bill for 2 to 3 weeks (until the next bill closes): only then can it lower the open row
_CENT = 0.01


def paid_bill_without_payment_leg_rule(stmts, fact, today=None):
    # For the rows of fact_fatura_mes (a closed row carries its statement_id), built from
    # fact_card_statement (`stmts`): a bill the bank says was paid (paid_amount > 0) whose
    # card-side payment legs in `fact` (etl_tag card_payment_card) do not add up to paid_amount
    # (df-ghcuc). The payment then sits on the card without its tag: while it has no bill it lowers
    # the open bill of fact_fatura_mes, and the list of items shows it as a negative item, so the
    # two agree and nothing else notices.
    # - A leg counts for one bill only: the paid bill of its card with the nearest paid_date, and
    #   only from PAYMENT_SPREAD_DAYS before that day to MIRROR_WINDOW_DAYS after it. So a bill paid
    #   late and the next one paid early do not add each other's legs.
    # - Only a bill paid in the last RECENT_PAYMENT_DAYS before the run day (`today`, run_day() by
    #   default) is checked: after that its payment has a bill and no longer touches the open row,
    #   so an odd old payment (parts weeks apart) does not warn for good. A bill paid in the last
    #   MIRROR_WINDOW_DAYS may still get its leg, and one paid before the card's first transaction
    #   has its payment outside the history: neither warns.
    # Not seen by this rule: a payment of a bill /bills does not call paid, and an untagged payment
    # hidden by another tagged leg of the same amount in the same days.
    day = pl.lit(today or run_day())
    paid = stmts.filter((pl.col("paid_amount") > 0) & pl.col("paid_date").is_not_null()).select(
        "statement_id", "account_uuid", "paid_amount", "paid_date")
    legs = (
        fact.filter(pl.col("etl_tag") == TAG_CARD_PAYMENT_CARD)
        .select("account_uuid", pl.col("date").alias("_leg_date"), pl.col("amount").abs().alias("_leg"))
        .with_row_index("_leg_id")
        .join(paid, on="account_uuid")
        .with_columns((pl.col("_leg_date") - pl.col("paid_date")).dt.total_days().alias("_days"))
        .sort(pl.col("_days").abs(), "paid_date")
        .unique(subset="_leg_id", keep="first", maintain_order=True)
        .filter((pl.col("_days") >= -PAYMENT_SPREAD_DAYS) & (pl.col("_days") <= MIRROR_WINDOW_DAYS))
        .group_by("statement_id").agg(pl.col("_leg").sum().alias("_legs"))
    )
    first_seen = fact.group_by("account_uuid").agg(pl.col("date").min().alias("_first"))
    uncovered = (
        paid.filter((pl.col("paid_date") < day - timedelta(days=MIRROR_WINDOW_DAYS))
                    & (pl.col("paid_date") >= day - timedelta(days=RECENT_PAYMENT_DAYS)))
        .join(first_seen, on="account_uuid").filter(pl.col("paid_date") >= pl.col("_first"))
        .join(legs, on="statement_id", how="left")
        .filter((pl.col("_legs").fill_null(0.0) - pl.col("paid_amount")).abs().round(2) > _CENT)["statement_id"]
    )
    return ("the card payment legs of a paid bill do not add up to its paid amount", SUSPICIOUS,
            pl.col("statement_id").is_in(uncovered.implode()))


def read_raw(files):
    # Combine raw partitions (all text; diagonal_relaxed unions the column sets, which differ per
    # fetch, and fills what is missing with null), each with the day of its path as `ingestion_date`
    # (ingested_at, the fetch's instant, falls on that day; the raw rules check it, df-ahua.4.1).
    return pl.concat([pl.read_parquet(f).with_columns(
        ingestion_date=pl.lit(Path(f).parent.name.split("=", 1)[1])) for f in files],
        how="diagonal_relaxed")


def describe_finding(finding):
    # "<rule>: <count> (e.g. <keys>)"; the count is offending rows, or missing columns.
    sample = f" (e.g. {', '.join(finding['keys'])})" if finding["keys"] else ""
    return f"{finding['rule']}: {finding['count']}{sample}"


def _offenders(df, check, keys):
    # (count, sample) for one rule: the offending rows and up to SAMPLE_KEYS of their keys, or the
    # missing columns of a column-set rule. Only key columns are quoted, never other values.
    if not isinstance(check, pl.Expr):
        missing = [c for c in check if c not in df.columns]
        return len(missing), missing[:SAMPLE_KEYS]
    absent = [c for c in dict.fromkeys(check.meta.root_names()) if c not in df.columns]
    frame = df.with_columns([pl.lit(None, dtype=pl.Utf8).alias(c) for c in absent])
    try:
        bad = frame.filter(check)
    except pl.exceptions.PolarsError:
        if not absent:
            raise
        return df.height, [f"missing column {c}" for c in absent]
    quoted = [k for k in keys if k in bad.columns]
    sample = bad.select(quoted).unique(maintain_order=True).head(SAMPLE_KEYS).rows() if quoted else []
    return bad.height, ["|".join("null" if v is None else str(v) for v in row) for row in sample]


def _findings_path(table):
    return _connection_root("validation") / (re.sub(r"[^A-Za-z0-9_.-]+", "_", table) + ".json")


def validate(df, table, rules, key="id"):
    # Check `df` against `rules` before the write it protects. `table` names the check in messages
    # and in its findings file; `key` is the column (or list) quoted for offending rows. Quote ids
    # and dates only: logs and alerts may be shared, so never an amount, a name, a description or
    # account_uuid (it ends in the account number's last digits).
    # - suspicious findings replace this check's file under the `validation` connection, which the
    #   data_warnings task reads to alert (an empty list when clean, so a fixed problem clears);
    # - any impossible finding raises DataValidationError listing every impossible rule broken.
    # Returns the suspicious findings.
    keys = [key] if isinstance(key, str) else list(key)
    findings = []
    for name, severity, check in rules:
        if severity not in (IMPOSSIBLE, SUSPICIOUS):
            raise ValueError(f"rule {name!r}: unknown severity {severity!r}")
        count, sample = _offenders(df, check, keys)
        if count:
            findings.append({"rule": name, "severity": severity, "count": count, "keys": sample})
    suspicious = [f for f in findings if f["severity"] == SUSPICIOUS]
    path = _findings_path(table)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"table": table, "findings": suspicious}, indent=1), encoding="utf-8")
    for f in suspicious:
        print(f"{table}: suspicious: {describe_finding(f)}")
    impossible = [f for f in findings if f["severity"] == IMPOSSIBLE]
    if impossible:
        raise DataValidationError(f"{table}: " + "; ".join(describe_finding(f) for f in impossible))
    return suspicious


def clear_findings():
    # Empty the `validation` connection at the start of a run (task clear_findings, df-k98z): a
    # check that does not run this time (its task failed or was skipped) leaves no file behind, so
    # read_findings reports only this run's findings. Returns how many files it removed.
    paths = sorted(_connection_root("validation").glob("*.json"))
    for path in paths:
        path.unlink()
    return len(paths)


def read_findings():
    # Every suspicious finding recorded in this run (clear_findings emptied the folder at its
    # start), as (table, finding), for the data_warnings task.
    out = []
    for path in sorted(_connection_root("validation").glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        out.extend((record["table"], f) for f in record["findings"])
    return out


# The pending notices (DataForge df-hsey): the file channel of the alerts, one JSON line per notice
# in PENDING_NOTICES_FILE under the `avisos` connection. The ninho finance screen reads it.
PENDING_NOTICES_FILE = "pendentes.jsonl"
PENDING_DATA = "data"   # the kind of a notice left by a suspicious finding
PENDING_RUN = "run"     # the kind of the notice left by a run that failed
RUN_FAILED = "failed"   # the key of that notice: one per file, the last failed run
# What the engine tells a script about its run: the tasks that failed before it, comma-joined
# (docs/architecture-v2/engine-interface.md, "What a task gets").
FAILED_TASKS_ENV = "DATAFORGE_FAILED_TASKS"
# A failed task that is not a failed run: its failure is the data warning, which has its own notices.
WARNING_TASKS = ("data_warnings",)


def pending_notices_path():
    return _connection_root("avisos") / PENDING_NOTICES_FILE


def data_notices(findings, day):
    # One notice per (check, rule) of read_findings(): what broke, how many and the run day. Never
    # the finding's sample keys nor any value of the data: the file is shown on a screen.
    return [{"kind": PENDING_DATA, "key": f"{table}: {f['rule']}", "check": table, "rule": f["rule"],
             "count": f["count"], "date": day.isoformat()} for table, f in findings]


def failed_tasks():
    # The tasks of this run that failed, as the engine tells them, without the ones whose failure
    # is a data warning. Empty when the run is going well, and when the script runs outside a run.
    told = os.environ.get(FAILED_TASKS_ENV, "")
    return [t for t in told.split(",") if t and t not in WARNING_TASKS]


def run_notices(failed, day):
    # The notice of a run that failed: which tasks and the run day. No notice when nothing failed.
    if not failed:
        return []
    return [{"kind": PENDING_RUN, "key": RUN_FAILED, "tasks": ", ".join(failed), "date": day.isoformat()}]


def _read_pending_notices(path):
    # The notices in the file. A line that is not a notice (blank, cut by a power loss, edited by
    # hand) is dropped: it would otherwise fail this task, and so the run, until someone deleted it.
    notices = []
    if path.exists():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                notice = json.loads(line)
            except ValueError:
                continue
            if isinstance(notice, dict) and "kind" in notice:
                notices.append(notice)
    return notices


def _replace_text(path, text):
    # Write `text` beside `path` and move it onto it, so a reader never sees half a file.
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(text, encoding="utf-8", newline="")
    os.replace(temp, path)


def write_pending_notices(kind, notices):
    # Replace the pending notices of `kind` with `notices`, keeping the other kinds' lines; an empty
    # list clears the kind.
    path = pending_notices_path()
    kept = [n for n in _read_pending_notices(path) if n["kind"] != kind]
    _replace_text(path, "".join(json.dumps(n, ensure_ascii=False) + "\n" for n in kept + notices))
    return path


# When the last run where nothing failed ended (DataForge df-8x0m.23.69): one JSON object beside the
# pending notices. A run that never starts writes no notice, so the ninho finance screen reads this
# to say how old the data is.
LAST_GOOD_RUN_FILE = "ultima_rodada_boa.json"


def write_last_good_run(at):
    # `at`: the instant the run ended well, with its time zone.
    path = _connection_root("avisos") / LAST_GOOD_RUN_FILE
    _replace_text(path, json.dumps({"finished_at": at.isoformat(timespec="seconds")}) + "\n")
    return path


# How the backup job last ended (DataForge df-fghwr): one JSON object beside the pending notices, read
# by the ninho admin panel. `ultimo_sucesso` is when the last good backup ended and the size of its zip;
# `falha`, when a backup failed after it, until the next good one clears it.
BACKUP_STATUS_FILE = "backup.json"


def read_backup_status():
    # The recorded status; nothing recorded (or a file that does not hold one) is no success and no failure.
    try:
        status = json.loads((_connection_root("avisos") / BACKUP_STATUS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        status = None
    if not isinstance(status, dict):
        status = {}
    return {"ultimo_sucesso": status.get("ultimo_sucesso"), "falha": status.get("falha")}


def write_backup_status(status):
    path = _connection_root("avisos") / BACKUP_STATUS_FILE
    _replace_text(path, json.dumps(status) + "\n")
    return path


def layer_totals(before, after, by, value=None):
    # One row per `by` group with its row count (and `value` total) on each side of a write, for
    # the reconciliation rules (df-ahua.22). A group found on one side only counts 0 on the other.
    def side(df, name):
        aggs = [pl.len().alias(f"rows_{name}")]
        if value is not None:
            aggs.append(pl.col(value).sum().alias(f"total_{name}"))
        return df.group_by(by).agg(aggs)
    joined = side(before, "before").join(side(after, "after"), on=by, how="full", coalesce=True,
                                         nulls_equal=True)
    return joined.with_columns(pl.col(r"^(rows|total)_(before|after)$").fill_null(0))


# Rule lists, one per boundary. Kept as plain data so the data mutator (df-ahua.4) can import them.

# raw -> cleansed: the combined raw partitions, before latest_by_key. This is also the live check
# of Pluggy's payload: a renamed or dropped field shows up as a column of nulls.

# latest_by_key keeps the row with the greatest ingested_at, compared as text: a value that is not a
# day ("n/a") sorts above every real one and wins, as a null did (df-ahua.15.1). Data mutation,
# df-ahua.4. A fetch since df-5exw.1 (and two early partitions) carries the instant; its first 10
# characters are the day.
INGESTED_AT_IS_A_DATE = date_rule("ingested_at")

# The rules every raw entity shares (df-ahua.4.1, df-ahua.4.3). A row whose ingested_at is later than
# its fetch wins latest_by_key over the next fetches, and one in the future wins every fetch to come:
# ingested_at's day must be its partition's (landing2raw writes both from one clock) and not
# after the run day. The same id twice in one fetch with different content leaves latest_by_key an
# arbitrary row (an identical copy is harmless and stays quiet). Suspicious: raw is never rewritten,
# so an impossible rule would block every run after one occurrence, and the next fetch, with a later
# ingested_at, wins latest_by_key anyway.
RAW_COMMON = [
    null_rule("id"),             # df-ahua.15.2
    null_rule("ingested_at"),    # df-ahua.15.1
    INGESTED_AT_IS_A_DATE,
    ("ingested_at is not its partition's day", IMPOSSIBLE,
     pl.col("ingested_at").str.slice(0, 10) != pl.col("ingestion_date")),
    ("ingested_at is after the run day", IMPOSSIBLE, after_run_day("ingested_at")),
    ("id appears twice in one fetch with different content", SUSPICIOUS,
     pl.col("id").is_not_null() & (pl.struct(pl.all()).n_unique().over(["id", "ingested_at"]) > 1)),
]

RAW_TRANSACTIONS_RULES = RAW_COMMON + [
    columns_rule(["id", "date", "amount", "category", "categoryId", "description", "descriptionRaw",
                  "merchant", "accountName", "accountId", "ingested_at"]),
    null_rule("accountId"),
    ("date is missing or not a date", IMPOSSIBLE, pl.col("date").is_null() | not_a_date("date")),
    # An installment is dated up to a few months ahead; a century away is a broken date (df-ahua.4.7).
    ("date is more than a year after ingested_at or before 2000", SUSPICIOUS,
     implausible_day("date", "ingested_at")),
    ("amount is missing or not a number", IMPOSSIBLE,
     pl.col("amount").is_null() | not_a_number("amount")),
    number_rule("amountInAccountCurrency"),   # cleansed takes it over amount when it is set
    ("type is not DEBIT or CREDIT", SUSPICIOUS, not_in("type", ["DEBIT", "CREDIT"])),
    ("status is not POSTED or PENDING", SUSPICIOUS, not_in("status", ["POSTED", "PENDING"])),
    # A null type skips the sign rule of cleansed and the counterparty side; a null status clears
    # cash_flag (df-ahua.4.2). Suspicious: the row is incomplete, not contradictory.
    null_rule("type", SUSPICIOUS),
    null_rule("status", SUSPICIOUS),
    null_in_a_fetch_rule("description"),   # df-ahua.4.5
    null_in_a_fetch_rule("category"),
    mojibake_rule("description"),          # df-ahua.4.4
    mojibake_rule("category"),
    # A purchase in another currency carries the foreign amount in `amount` and the BRL one, converted
    # by the bank, in amountInAccountCurrency, which cleansed takes (df-ahua.3.1). Without it the
    # foreign number would be summed as BRL. Suspicious: raw is never rewritten, so an impossible rule
    # would block every run after one occurrence. A null currencyCode reads as the account's.
    ("currencyCode is not BRL and amountInAccountCurrency is null", SUSPICIOUS,
     pl.col("currencyCode").is_not_null() & (pl.col("currencyCode") != "BRL")
     & pl.col("amountInAccountCurrency").is_null()),
]

# Balances, bills and holdings are summed as BRL and have no converted value to take (df-ahua.3.1
# converted transactions only): another currency there stays suspicious.
RAW_ACCOUNTS_RULES = RAW_COMMON + [
    columns_rule(["id", "itemId", "type", "name", "balance", "currencyCode", "ingested_at"]),
    number_rule("balance"),
    null_rule("balance", SUSPICIOUS),
    null_rule("itemId", SUSPICIOUS),
    ("type is not BANK or CREDIT", SUSPICIOUS, not_in("type", ["BANK", "CREDIT"])),
    ("currencyCode is not BRL", SUSPICIOUS, pl.col("currencyCode").ne_missing("BRL")),   # df-ahua.4.6
]

# Pluggy omits a field that no row of a fetch has, so a column may legitimately be absent: the column
# rules of bills and investments are suspicious (df-ahua.4.5).
RAW_BILLS_RULES = RAW_COMMON + [
    columns_rule(["id", "accountId", "dueDate", "totalAmount", "totalAmountCurrencyCode",
                  "minimumPaymentAmount", "payments", "allowsInstallments", "ingested_at"], SUSPICIOUS),
    null_rule("accountId"),
    date_rule("dueDate"),
    ("dueDate is more than a year after ingested_at or before 2000", SUSPICIOUS,
     implausible_day("dueDate", "ingested_at")),
    number_rule("totalAmount"),
    number_rule("minimumPaymentAmount"),
    null_rule("dueDate", SUSPICIOUS),    # fact_fatura_mes skips the bill
    null_rule("totalAmount", SUSPICIOUS),
    null_rule("payments", SUSPICIOUS),
    ("allowsInstallments is not True or False", SUSPICIOUS,
     not_in("allowsInstallments", ["True", "False"])),
    null_in_a_fetch_rule("minimumPaymentAmount"),
    null_in_a_fetch_rule("allowsInstallments"),
    ("totalAmountCurrencyCode is not BRL", SUSPICIOUS,
     pl.col("totalAmountCurrencyCode").ne_missing("BRL")),
]

RAW_INVESTMENTS_RULES = RAW_COMMON + [
    columns_rule(["id", "itemId", "name", "type", "balance", "amountOriginal", "currencyCode",
                  "ingested_at"], SUSPICIOUS),
    number_rule("balance"),
    number_rule("amountOriginal"),
    number_rule("amountProfit"),
    null_rule("balance", SUSPICIOUS),
    ("type is not a Pluggy investment type", SUSPICIOUS,
     not_in("type", ["FIXED_INCOME", "EQUITY", "MUTUAL_FUND", "SECURITY", "ETF", "COE", "OTHER"])),
    null_in_a_fetch_rule("name"),
    null_in_a_fetch_rule("type"),
    null_in_a_fetch_rule("amountOriginal"),
    mojibake_rule("name"),
    ("currencyCode is not BRL", SUSPICIOUS, pl.col("currencyCode").ne_missing("BRL")),
]

# Pluggy's sign convention, which curated relies on (amount_signed, card payment legs, refunds): on a
# BANK account money in (CREDIT) is positive and money out (DEBIT) negative; on a CREDIT card a
# charge (DEBIT) is positive and a payment or refund (CREDIT) negative. Zero amounts are not judged.
_EXPECTED_SIGN = (
    pl.when((pl.col("account_type") == "BANK") == (pl.col("txn_type") == "CREDIT")).then(1).otherwise(-1)
)
_SIGN_IS_JUDGED = (pl.col("account_type").is_in(["BANK", "CREDIT"])
                   & pl.col("txn_type").is_in(["DEBIT", "CREDIT"]))

# raw -> cleansed: the transactions that count (cleansed.transactions), before the write.
CLEANSED_TRANSACTIONS_RULES = [
    ("accountId matches no raw account", IMPOSSIBLE, pl.col("account_type").is_null()),
    ("amount sign contradicts account and transaction type", IMPOSSIBLE,
     _SIGN_IS_JUDGED & (pl.col("amount") * _EXPECTED_SIGN < 0)),
]


def vale_como_fim(saidas):
    # Each saída (id, vale_como) with `fim`: the first id of its vale_como chain that is not a saída with a
    # vale_como (df-5exw); null when the chain loops.
    proximo = {i: v for i, v in saidas.select("id", "vale_como").iter_rows() if v is not None}

    def fim(i):
        for _ in range(len(proximo) + 1):
            if i not in proximo:
                return i
            i = proximo[i]
        return None
    return saidas.select("id", pl.col("id").map_elements(fim, return_dtype=pl.Utf8).alias("fim"))


def vale_como_ends(saidas, vivos):
    # Each saída with `termina`: its vale_como chain ends on a kept id (`vivos`) or on a saída without
    # vale_como. A chain that loops or points at an unknown id does not end.
    validos = pl.Series(list(set(vivos) | set(saidas["id"])), dtype=pl.Utf8).implode()
    return vale_como_fim(saidas).select("id", pl.col("fim").is_in(validos).fill_null(False).alias("termina"))


# raw -> cleansed: vale_como_ends over cleansed.transactions_saidas.
VALE_COMO_RULES = [
    ("vale_como chain ends neither on a kept id nor on a saída without vale_como", IMPOSSIBLE, ~pl.col("termina")),
]

# raw -> cleansed (P3, df-5exw): layer_totals of the ids the last run wrote (both tables) against this run's
# raw. Only lost raw or a bug takes an id away; raw2cleansed --aceitar-ids-perdidos lets it through, warned.
LAST_RUN_IDS_RULES = [
    ("id of the last run is not in raw", IMPOSSIBLE, pl.col("rows_after") < pl.col("rows_before")),
]

# Reconciliation (df-ahua.22), on layer_totals frames.
ROWS_KEPT_RULES = [
    ("rows lost", IMPOSSIBLE, pl.col("rows_after") < pl.col("rows_before")),
]
IDS_KEPT_RULES = ROWS_KEPT_RULES + [
    ("id written more than once", IMPOSSIBLE, pl.col("rows_after") > 1),
]
ROWS_CARRIED_RULES = [
    ("rows not carried one to one", IMPOSSIBLE, pl.col("rows_after") != pl.col("rows_before")),
]
TOTALS_CONSERVED_RULES = ROWS_CARRIED_RULES + [
    ("amount total not conserved", IMPOSSIBLE,
     (pl.col("total_after") - pl.col("total_before")).abs() > MONEY_TOLERANCE),
]

# The owner of each account (df-8x0m.23.6.8.4; docs/architecture-v2/people-and-visibility.md, "Finances per
# person"): the id of a ninho person, or null for an account without one. dim_account takes it from the app
# database, and so does classify (regras/itens.py::donos_das_contas: the admin's mark in contas_donos, else
# the person who connected the item that brought the account, df-qrc49.5); every other table per transaction
# or per account takes it from dim_account. A row without an owner is written like any other: nothing is dropped.
OWNER = "pessoa"

# cleansed -> curated, before each write.
DIM_ACCOUNT_RULES = [
    null_rule("pluggy_account_id"),
    # Every fact joins on it: a duplicate doubles each fact row of that account.
    ("pluggy_account_id is not unique", IMPOSSIBLE, duplicated("pluggy_account_id")),
    null_rule("account_uuid"),
    # The facts carry account_uuid: two accounts sharing one become one account in every fact and
    # in the report (data mutation, df-ahua.4).
    ("account_uuid is not unique", IMPOSSIBLE, duplicated("account_uuid")),
    ("account_uuid has no account digits", SUSPICIOUS, pl.col("account_uuid").str.ends_with("-")),
    # cleansed2curated_accounts.py falls back to an 'unknown' institution with a printed warning only.
    ("institution is a placeholder", SUSPICIOUS, pl.col("institution").str.starts_with("unknown")),
    mojibake_rule("institution"),
    # An account with no mark, of an item nobody connected through the house, is nobody's: no dictionary
    # classifies it, its card payments pair with no one's, and no screen but the admin's shows it
    # (df-8x0m.23.6.8.20). The admin marks it in the Bancos part of the finance screen.
    ("account has no owner", SUSPICIOUS, pl.col(OWNER).is_null() & pl.col(OWNER).is_not_null().any()),
    # No owner at all: the app database was not found where the banco_app connection points, or it has
    # neither a mark (contas_donos) nor an item (financas_itens) yet. Every table then has a null owner and every screen but the admin's is empty
    # (df-8x0m.23.6.8.15).
    ("no account has an owner: edits database missing or nobody marked", SUSPICIOUS,
     pl.col(OWNER).is_null().all()),
]


def account_owners(dim_account):
    """account_uuid -> pessoa of each account dim_account gives an owner. A dim_account without the column
    stops the run (polars names the missing column): read as 'nobody owns anything', it would empty every
    screen but the admin's in silence (df-8x0m.23.6.8.15)."""
    return dict(dim_account.filter(pl.col(OWNER).is_not_null()).select("account_uuid", OWNER).iter_rows())


def with_owner(df, owners):
    """`df` with the column `pessoa`: the owner `owners` gives its account_uuid, null for any other.
    Every row stays, in its order; a `pessoa` the frame already had is replaced."""
    return df.with_columns(
        pl.col("account_uuid").replace_strict(owners, default=None, return_dtype=pl.Utf8).alias(OWNER))


def per_owner(df, apply):
    """`apply(owner, rows)` on the rows of each owner of `df` (None: the rows nobody owns), put back
    together in the order of `df` (df-8x0m.23.6.8.5: each person's edits reach only her rows). `apply`
    may drop rows and add columns; with no rows it runs once, on the empty frame, as nobody's."""
    numbered = df.with_row_index("_owner_order")
    owners = numbered[OWNER].unique(maintain_order=True).to_list() or [None]
    parts = [apply(owner, numbered.filter(pl.col(OWNER).eq_missing(owner))) for owner in owners]
    return pl.concat(parts).sort("_owner_order").drop("_owner_order")


def item_owners(account_ids, dim_account):
    """itemId -> pessoa of each bank connection whose accounts all have that one owner (df-8x0m.23.6.8.13).
    An investment has no account, only its connection: it follows the owner of the connection's accounts.
    A connection with an account nobody owns, or with accounts of two people, has no owner.
    `account_ids` is cleansed.account_ids (current_id, itemId); dim_account gives each current id its owner."""
    contas = with_owner(dim_account.select("account_uuid", "pluggy_account_id"), account_owners(dim_account))
    return dict(
        account_ids.select(pl.col("current_id").alias("pluggy_account_id"), "itemId")
        .join(contas, on="pluggy_account_id", how="inner")
        .group_by("itemId").agg(pl.col(OWNER).n_unique().alias("donos"), pl.col(OWNER).first())
        .filter((pl.col("donos") == 1) & pl.col(OWNER).is_not_null())
        .select("itemId", OWNER).iter_rows()
    )


FACT_TRANSACTION_COLUMNS = [
    "id", "date", "account_uuid", "account_type", "etl_merchant_key", "description_normalized",
    "amount", "amount_signed", "category", "categoryId", "counterparty_document",
    "payment_method", "cc_bill_id", "cc_installment_number", "cc_total_installments",
    "cc_purchase_date", "status", "txn_type", "operation_type", "cash_flag", "etl_tag",
    "netting_applied", "income_source_key", OWNER,
]
FACT_TRANSACTION_RULES = [
    expected_columns_rule(FACT_TRANSACTION_COLUMNS),
    null_rule("id"),
    ("id is not unique", IMPOSSIBLE, duplicated("id")),
    null_rule("account_uuid"),
    null_rule("date"),
    null_rule("amount"),
    ("amount_signed is not amount (BANK) or -amount (CREDIT)", IMPOSSIBLE,
     pl.col("amount_signed")
     != pl.when(pl.col("account_type") == "CREDIT").then(-pl.col("amount")).otherwise(pl.col("amount"))),
]

# The snapshot facts below are written as built (write_delta_overwrite accepts any schema): each
# list checks the columns the script builds, that its amounts and dates are typed, and the values
# readers sum (df-ahua.4.10). A null or negative value is suspicious; a text amount is impossible.
FACT_CARD_STATEMENT_COLUMNS = [
    "account_uuid", "statement_id", "due_date", "anomes_key", "statement_amount", "minimum_payment",
    "paid_amount", "paid_date", "payment_type", "paid_in_full", "finance_charges",
    "allows_installments", "currency", "updated_at",
]
FACT_CARD_STATEMENT_RULES = [
    expected_columns_rule(FACT_CARD_STATEMENT_COLUMNS),
    null_rule("statement_id"),
    ("statement_id is not unique", IMPOSSIBLE, duplicated("statement_id")),
    ("more than one statement per account and due month", IMPOSSIBLE,
     duplicated("account_uuid", "anomes_key")),
    null_rule("account_uuid"),
    null_rule("due_date", SUSPICIOUS),   # fact_fatura_mes skips it
    date_rule("due_date"),
    ("due_date is more than a year after the run day or before 2000", SUSPICIOUS,
     implausible_day("due_date")),
    number_rule("statement_amount"),
    number_rule("paid_amount"),
    null_rule("statement_amount", SUSPICIOUS),   # an unpaid bill has no paid_amount: that one is legal
]

FACT_FATURA_MES_COLUMNS = [
    "account_uuid", "anomes_key", "mes_inicio", "due_date", "statement_id", "valor_fatura", "valor_pago",
    "valor_pendente", "is_open",
]
FACT_FATURA_MES_RULES = [
    expected_columns_rule(FACT_FATURA_MES_COLUMNS),
    ("more than one row per account and due month", IMPOSSIBLE,
     duplicated("account_uuid", "anomes_key")),
    null_rule("account_uuid"),
    null_rule("anomes_key"),
    # The open row (charges not yet billed) has no due date; a closed bill always has one.
    ("due_date is null on a closed bill", SUSPICIOUS, pl.col("due_date").is_null() & ~pl.col("is_open")),
    date_rule("due_date"),
    ("due_date is more than a year after the run day or before 2000", SUSPICIOUS,
     implausible_day("due_date")),
    number_rule("valor_fatura"),
    null_rule("valor_fatura", SUSPICIOUS),
]

FACT_BALANCE_SNAPSHOT_COLUMNS = [
    "account_uuid", "snapshot_date", "account_type", "balance", "available", "card_outstanding",
    "available_credit_limit", "credit_limit", "minimum_payment", "statement_close_date",
    "statement_due_date", "currency",
]
FACT_BALANCE_SNAPSHOT_RULES = [
    expected_columns_rule(FACT_BALANCE_SNAPSHOT_COLUMNS),
    ("more than one row per account and day", IMPOSSIBLE, duplicated("account_uuid", "snapshot_date")),
    null_rule("account_uuid"),
    null_rule("snapshot_date"),
    date_rule("snapshot_date"),
    ("snapshot_date is after the run day", IMPOSSIBLE, after_run_day("snapshot_date")),   # df-ahua.4.7
    number_rule("balance"),
    null_rule("balance", SUSPICIOUS),
    null_rule("account_type", SUSPICIOUS),
]

# The balance check (df-z4fh.1): one row per BANK account and interval between two snapshots, keyed by
# its end `ate`; `coletado_em` is the day its `ate` snapshot first arrived.
CONFERENCIA_SALDO_COLUMNS = [
    "account_uuid", OWNER, "de", "ate", "coletado_em", "saldo_de", "saldo_ate", "variacao_saldo",
    "soma_lancamentos", "n_lancamentos", "diferenca", "diferenca_acumulada", "estado", "explicacao",
    "saldo_contraditorio", "saldo_calculado",
]
CONFERENCIA_SALDO_RULES = [
    expected_columns_rule(CONFERENCIA_SALDO_COLUMNS),
    null_rule("account_uuid"),
    ("saldo_calculado is null on a balance the bank does not contradict", IMPOSSIBLE,
     ~pl.col("saldo_contraditorio") & pl.col("saldo_calculado").is_null()),
    ("more than one row per account and interval end", IMPOSSIBLE, duplicated("account_uuid", "ate")),
    ("de is not before ate", IMPOSSIBLE, pl.col("de") >= pl.col("ate")),
    ("estado is not a known state", IMPOSSIBLE,
     pl.col("estado").is_null()
     | not_in("estado", ["fecha", "fecha_com_vizinho", "explicado", "em_aberto", "nao_fecha"])),
    ("an explained interval has no reason", IMPOSSIBLE,
     (pl.col("estado") == "explicado") & pl.col("explicacao").is_null()),
]


# The card check by each bill's total (df-acz4): one row per closed statement of fact_card_statement. It only
# measures: no rule here is suspicious, so a bill that does not close never warns (owner's call, df-5g8b).
CONFERENCIA_FATURA_COLUMNS = [
    "account_uuid", "statement_id", "due_date", "total_fatura", "saldo_anterior", "soma_lancamentos",
    "n_lancamentos", "diferenca_lancamentos", "estado_lancamentos", "pago", "n_pagamentos",
    "diferenca_pagamento", "estado_pagamento",
]
CONFERENCIA_FATURA_RULES = [
    expected_columns_rule(CONFERENCIA_FATURA_COLUMNS),
    null_rule("account_uuid"),
    ("more than one row per statement", IMPOSSIBLE, duplicated("statement_id")),
    ("estado_lancamentos is not a known state", IMPOSSIBLE,
     pl.col("estado_lancamentos").is_null()
     | not_in("estado_lancamentos", ["fecha", "nao_fecha", "historico_incompleto", "sem_total"])),
    ("estado_pagamento is not a known state", IMPOSSIBLE,
     pl.col("estado_pagamento").is_null()
     | not_in("estado_pagamento", ["fecha", "nao_fecha", "historico_incompleto", "a_vencer", "sem_total"])),
]


# Rank of the balance-check interval that warns, newest first: two snapshots later, a transaction posted
# after a weekend or one sync late has arrived, so an older break is a real one (df-z4fh.1).
BALANCE_WARN_RANK = 3


def new_balance_break_rule(conferencia, today=None):
    # The one warning of the balance check (df-z4fh.1): the third-newest interval of an account is
    # `nao_fecha` and the account's newest snapshot arrived on the run day (`today`, run_day() by
    # default). Two snapshots later, a transaction the bank posts after a weekend or one sync late has
    # arrived (`fecha_com_vizinho`), so a healthy account stays quiet. A run without a new snapshot of
    # the account moves no interval up, so it does not repeat yesterday's warning: the run day is
    # compared exactly, without RUN_DAY_SLACK, which would repeat it on the next day. A break that
    # becomes the third-newest on a run that fails, or an older interval that changes later, gives no
    # warning; the table still shows it (docs/architecture.md).
    # The rule's name, which is the notice's text, says which months of statement to ask the bank's app
    # for: the months, on the bank's clock, that the breaks of `conferencia` touch (df-maqba.5).
    newest_arrival = pl.col("coletado_em").sort_by("ate").last().over("account_uuid")
    check = ((pl.col("estado") == "nao_fecha")
             & (pl.col("ate").rank("ordinal", descending=True).over("account_uuid") == BALANCE_WARN_RANK)
             & (newest_arrival == pl.lit(today or run_day())))
    months = (conferencia.filter(check).select(pl.concat_list("de", "ate").explode())
              .to_series().dt.convert_time_zone("America/Sao_Paulo").dt.strftime("%Y-%m").unique().sort())
    return ("the third-newest interval of an account does not close: ask the bank's app for the statement "
            f"of {', '.join(months)} (Pedir extrato)", SUSPICIOUS, check)


# The suspect transactions (df-z4fh.2): one row per (transaction, reason), with the balance-check interval
# it falls in. They only mark: no rule here is suspicious, so a suspect never warns (data_warnings).
LANCAMENTOS_SUSPEITOS_COLUMNS = [
    "transaction_id", "account_uuid", OWNER, "date", "amount", "description", "status", "motivo",
    "primeira_coleta", "ultima_coleta", "n_coletas", "intervalo_de", "intervalo_ate", "intervalo_estado",
]
LANCAMENTOS_SUSPEITOS_RULES = [
    expected_columns_rule(LANCAMENTOS_SUSPEITOS_COLUMNS),
    null_rule("transaction_id"),
    null_rule("account_uuid"),
    ("more than one row per transaction and reason", IMPOSSIBLE, duplicated("transaction_id", "motivo")),
]

# The bank statement PDFs (df-z4fh.5): one row per entry of the statement, and one per daily balance with
# its check. They only read and record: a day that does not close is printed and kept in `fecha`, and a day
# two files disagree on is printed and kept in `divergente`, never a suspicious finding (an old statement would
# repeat it every day). cleansed has them by Pluggy account id, as read (transform_extrato, df-5exw.8); curated
# adds account_uuid and the owner.
# A file of the folder (a PDF or an OFX) that was left out (unreadable, or not exactly one BANK account) is the one warning: it
# stays out until someone acts on it (a PDF read before keeps last run's rows meanwhile, df-5exw.8.1). The
# key is its position in the folder, never its name.
EXTRATOS_RUINS_RULES = [
    ("a statement file was left out (unreadable, or its account is not exactly one BANK account)", SUSPICIOUS,
     pl.col("arquivo").is_not_null()),
]
# The mailbox the statements arrive in could not be read (task fetch_extratos, df-maqba.4): the run goes on
# with the statements already in the folder. The key is the kind of error, never its text.
EXTRATOS_EMAIL_RULES = [
    ("the statement mailbox could not be read (login refused, or the mail server out of reach)", SUSPICIOUS,
     pl.col("motivo").is_not_null()),
]
EXTRATO_DUPLICATED_POSITION = "more than one row per account, day and position"
CLEANSED_EXTRATO_COLUMNS = ["arquivo", "account_id", "dia", "ordem", "descricao", "valor", "saldo_do_dia"]
CLEANSED_EXTRATO_RULES = [
    expected_columns_rule(CLEANSED_EXTRATO_COLUMNS),
    null_rule("account_id"),
    null_rule("dia"),
    null_rule("valor"),
    (EXTRATO_DUPLICATED_POSITION, IMPOSSIBLE, duplicated("account_id", "dia", "ordem")),
]
CLEANSED_EXTRATO_SALDOS_COLUMNS = [
    "account_id", "dia", "arquivo", "saldo_do_dia", "saldo_anterior", "soma_lancamentos", "n_lancamentos",
    "diferenca", "fecha", "divergente",
]
CLEANSED_EXTRATO_SALDOS_RULES = [
    expected_columns_rule(CLEANSED_EXTRATO_SALDOS_COLUMNS),
    null_rule("account_id"),
    null_rule("saldo_do_dia"),
    null_rule("divergente"),
    ("more than one balance per account and day", IMPOSSIBLE, duplicated("account_id", "dia")),
]
CLEANSED_EXTRATO_ARQUIVOS_COLUMNS = ["arquivo", "account_id", "emitido_em", "n_lancamentos", "n_saldos",
                                     "linhas_ignoradas"]
CLEANSED_EXTRATO_ARQUIVOS_RULES = [
    expected_columns_rule(CLEANSED_EXTRATO_ARQUIVOS_COLUMNS),
    null_rule("account_id"),
    ("more than one row per file", IMPOSSIBLE, duplicated("arquivo")),
]
EXTRATO_COLUMNS = ["arquivo", "account_uuid", OWNER, "dia", "ordem", "descricao", "valor", "saldo_do_dia"]
EXTRATO_RULES = [
    expected_columns_rule(EXTRATO_COLUMNS),
    null_rule("account_uuid"),
    null_rule("dia"),
    null_rule("valor"),
    (EXTRATO_DUPLICATED_POSITION, IMPOSSIBLE, duplicated("account_uuid", "dia", "ordem")),
]
EXTRATO_SALDOS_COLUMNS = [
    "account_uuid", OWNER, "dia", "arquivo", "saldo_do_dia", "saldo_anterior", "soma_lancamentos", "n_lancamentos",
    "diferenca", "fecha", "divergente",
]
EXTRATO_SALDOS_RULES = [
    expected_columns_rule(EXTRATO_SALDOS_COLUMNS),
    null_rule("account_uuid"),
    null_rule("saldo_do_dia"),
    null_rule("divergente"),
    ("more than one balance per account and day", IMPOSSIBLE, duplicated("account_uuid", "dia")),
]
# One row per PDF read, with what it gave and how many lines of its list were neither an entry nor a balance.
# Ignored lines are printed and kept here, never a finding: the file stays in the folder, so it would repeat.
EXTRATO_ARQUIVOS_COLUMNS = ["arquivo", "account_uuid", OWNER, "emitido_em", "n_lancamentos", "n_saldos",
                            "linhas_ignoradas"]
EXTRATO_ARQUIVOS_RULES = [
    expected_columns_rule(EXTRATO_ARQUIVOS_COLUMNS),
    null_rule("account_uuid"),
    ("more than one row per file", IMPOSSIBLE, duplicated("arquivo")),
]

# The statement's verdict on each suspect (df-z4fh.3): one row per (transaction, reason), the statement lines no
# transaction matched, and the count of each verdict per reason. They only measure: no rule here is suspicious,
# since an old statement would repeat the same finding every day.
VEREDITO_SUSPEITOS_COLUMNS = [
    "transaction_id", "account_uuid", "date", "amount", "motivo", "veredito", "dia_banco", "extrato_dia",
    "extrato_ordem",
]
VEREDITO_SUSPEITOS_RULES = [
    expected_columns_rule(VEREDITO_SUSPEITOS_COLUMNS),
    null_rule("transaction_id"),
    null_rule("account_uuid"),
    ("more than one row per transaction and reason", IMPOSSIBLE, duplicated("transaction_id", "motivo")),
    ("veredito is not a known verdict", IMPOSSIBLE,
     pl.col("veredito").is_null()
     | not_in("veredito", ["no_extrato", "fora_do_extrato", "sem_extrato_no_periodo"])),
    ("the statement line is set exactly when the verdict is no_extrato", IMPOSSIBLE,
     (pl.col("veredito") == "no_extrato") != pl.col("extrato_dia").is_not_null()),
]
EXTRATO_SEM_LANCAMENTO_COLUMNS = ["arquivo", "account_uuid", "dia", "ordem", "descricao", "valor"]
EXTRATO_SEM_LANCAMENTO_RULES = [
    expected_columns_rule(EXTRATO_SEM_LANCAMENTO_COLUMNS),
    null_rule("account_uuid"),
    (EXTRATO_DUPLICATED_POSITION, IMPOSSIBLE, duplicated("account_uuid", "dia", "ordem")),
]
ACERTO_POR_MOTIVO_COLUMNS = ["motivo", "n", "n_no_extrato", "n_fora_do_extrato"]
ACERTO_POR_MOTIVO_RULES = [
    expected_columns_rule(ACERTO_POR_MOTIVO_COLUMNS),
    null_rule("motivo"),
    ("more than one row per reason", IMPOSSIBLE, duplicated("motivo")),
    ("the verdicts add up to more than n", IMPOSSIBLE,
     pl.col("n_no_extrato") + pl.col("n_fora_do_extrato") > pl.col("n")),
]

# Append-only: a corrupt row here has no source to rebuild it from (A11).
# The institution of a holding whose Pluggy item has no bank or credit account to derive it from
# (cleansed2curated_investments.py): it still enters the position, and the dim's check warns (df-jppv.7).
UNKNOWN_INSTITUTION = "unknown"
DIM_INVESTMENT_COLUMNS = [
    "holding_uuid", "pluggy_holding_id", "name", "type", "subtype", "issuer", "institution", "due_date", OWNER,
]
DIM_INVESTMENT_RULES = [
    expected_columns_rule(DIM_INVESTMENT_COLUMNS),
    null_rule("holding_uuid"),
    # The position and the report join on it: a duplicate doubles each position row of that holding.
    ("holding_uuid is not unique", IMPOSSIBLE, duplicated("holding_uuid")),
    null_rule("pluggy_holding_id"),
    # The one notice the owner asked for in the investments redesign (df-jppv): the holding is in
    # the position, but nothing says which bank holds it.
    ("institution is unknown", SUSPICIOUS, pl.col("institution") == UNKNOWN_INSTITUTION),
]

FACT_INVESTMENT_POSITION_COLUMNS = [
    "holding_uuid", "snapshot_date", "invested_amount", "current_value", "return", "currency", OWNER,
]
FACT_INVESTMENT_POSITION_RULES = [
    expected_columns_rule(FACT_INVESTMENT_POSITION_COLUMNS),
    ("more than one row per holding and day", IMPOSSIBLE, duplicated("holding_uuid", "snapshot_date")),
    null_rule("holding_uuid"),
    null_rule("snapshot_date"),
    date_rule("snapshot_date"),
    ("snapshot_date is after the run day", IMPOSSIBLE, after_run_day("snapshot_date")),
    number_rule("current_value"),
    null_rule("current_value", SUSPICIOUS),
    ("current_value is negative", SUSPICIOUS, pl.col("current_value").cast(pl.Float64, strict=False) < 0),
]

FACT_TRANSACTION_CLASSIFIED_RULES = [
    null_rule("id"),
    ("id is not unique", IMPOSSIBLE, duplicated("id")),
]


def delta_table_path(layer, table):
    return _connection_root(layer) / table


def delta_table_exists(layer, table):
    return (delta_table_path(layer, table) / "_delta_log").exists()


def read_delta_table(layer, table):
    return pl.read_delta(str(delta_table_path(layer, table)))


def write_delta_overwrite(layer, table, df):
    path = delta_table_path(layer, table)
    path.mkdir(parents=True, exist_ok=True)
    # schema_mode="overwrite": DROP+CREATE tables intentionally accept schema drift (a
    # rebuilt-every-run table redefines its own schema), unlike accumulating upserts below.
    df.write_delta(str(path), mode="overwrite", delta_write_options={"schema_mode": "overwrite"})


def upsert_delta_table(layer, table, df, keys):
    path = delta_table_path(layer, table)
    if not delta_table_exists(layer, table):
        path.mkdir(parents=True, exist_ok=True)
        # First run on an empty df still creates the empty, typed table (the empty-seam contract).
        df.write_delta(str(path), mode="overwrite")
        return
    # A11: once history exists, an empty source must never lose it — an empty MERGE source is a
    # no-op that leaves prior rows intact (and skips a pointless merge).
    if df.is_empty():
        return
    _check_upsert_schema(table, pl.scan_delta(str(path)).collect_schema(), df.schema)
    # merge_schema: a column new in the source is added to the table, its older rows null
    # (df-ahua.3.5; without it the MERGE dropped the column with no error).
    (
        df.write_delta(str(path), mode="merge",
                       delta_merge_options={**_merge_options(keys), "merge_schema": True})
        .when_matched_update_all()
        .when_not_matched_insert_all()
        .execute()
    )


def _check_upsert_schema(table, target, source):
    # An accumulating table only grows columns. A column the source lacks would leave its matched
    # rows stale and its new rows null; a changed type is cast by the MERGE, and a float into an
    # integer column is truncated. Both pass with no error, so both stop here (df-ahua.3.5).
    missing = [c for c in target if c not in source]
    changed = [f"{c} ({target[c]} -> {source[c]})" for c in target
               if c in source and source[c] != target[c]]
    if missing or changed:
        raise ValueError(
            f"upsert into {table}: the source does not fit the accumulated table"
            f" (missing columns: {missing or 'none'}; changed types: {changed or 'none'});"
            " a column is removed or retyped only by a rebuild of the table"
        )


def update_delta_columns(layer, table, df, keys):
    # Set the other columns of `df` on every row of the table whose `keys` match a row of `df` (a MERGE
    # with only an update clause): one row of `df` may update many rows; rows that match none keep their
    # values and no row is added. Only rows whose value really changes are written: when none does, the
    # table gets no new version and no file. A table without one of the columns gets it on this call
    # (merge_schema), every matched row written once, null where no row matched; with no row matched the
    # call still adds the column (a version that changes only the schema). No table yet, or nothing to
    # set: a no-op.
    if df.is_empty() or not delta_table_exists(layer, table):
        return
    path = str(delta_table_path(layer, table))
    columns = [c for c in df.columns if c not in keys]
    options = _merge_options(keys)
    if all(c in pl.scan_delta(path).collect_schema() for c in columns):
        changed = " OR ".join(f"t.{c} IS DISTINCT FROM s.{c}" for c in columns)
        merge = df.write_delta(path, mode="merge", delta_merge_options=options)
        merge.when_matched_update(updates={c: f"s.{c}" for c in columns}, predicate=changed).execute()
    else:
        merge = df.write_delta(path, mode="merge", delta_merge_options={**options, "merge_schema": True})
        merge.when_matched_update(updates={c: f"s.{c}" for c in columns}).execute()


def _merge_options(keys):
    predicate = " AND ".join(f"t.{k} = s.{k}" for k in keys)
    return {"predicate": predicate, "source_alias": "s", "target_alias": "t"}
