---
topic: GetFinance ↔ Pluggy API Integration
read_when: When working on the GetFinance ETL or Pluggy integration; onboarding a new bank/account, debugging the GetFinance fetch, or when Pluggy item/account IDs change after a reconnect
last_synced_at: "2026-12-01"
related_issues: [df-6j6, df-1f1]
code:
  - ninho/financas/pipeline/config/institutions.yaml
  - ninho/financas/pipeline/scripts/cleansed2curated/cleansed2curated_accounts.py
  - ninho/financas/pipeline/scripts/functions/functions.py
  - ninho/financas/pipeline/scripts/landing/landing2raw.py
  - ninho/financas/pipeline/scripts/raw2cleansed/raw2cleansed_accounts.py
status: pronto
---

# GetFinance ↔ Pluggy Integration

How GetFinance ingests bank data from the [Pluggy](https://pluggy.ai) API, the shape of
that data, and how an account is linked to its stable identity so that Pluggy's churning
UUIDs need no re-mapping on a reconnect (done in df-6j6, §4).

> All facts here are verified against the **live API** (the `MeuPluggy` connector 200 that
> prod uses, §8; 2026-06-04) and the official docs. AI agents: Pluggy publishes an LLM-friendly index at
> <https://docs.pluggy.ai/llms.txt> (every page has a `.md` twin; endpoints are in OpenAPI).

Source of truth in code: `ninho/financas/pipeline/scripts/functions/functions.py` (API client)
and `ninho/financas/pipeline/scripts/landing/landing2raw.py` (fetch loop).

---

## 1. Authentication

Two token types, both derived from the dashboard `CLIENT_ID` / `CLIENT_SECRET`:

| Token | How | TTL | Purpose |
|-------|-----|-----|---------|
| **API Key** | `POST /auth` `{clientId, clientSecret}` → `{apiKey}` | **2 h** | Backend. Read all product data; create connect tokens; CRUD items; configure webhooks; review connectors. **This is what GetFinance uses.** |
| **Connect Token** | `POST /connect_token` (needs an API Key) | 30 min | Frontend only (the Connect widget). **Cannot read product data.** |

Every data request sends the API Key in the `X-API-KEY` header. GetFinance caches the
token for 7200 s (`functions.get_api_token`). The credentials live in the workspace's `.env`
(`ninho/financas/pipeline/docs/commands.md`, "Configuration"); the items (one item id per connection) are
rows of the items table of the app database, which the fetch reads (`scripts/functions/functions.py::pluggy_items`;
`docs/architecture-v2/edits.md`, "The Pluggy items of the house", df-qrc49.3).

---

## 2. Endpoints GetFinance calls

| Endpoint | Wrapper | Notes |
|----------|---------|-------|
| `POST /auth` | `functions.py::get_api_token` | 2 h cache |
| `GET /items/{id}` | `raw/items` (`status`, `lastUpdatedAt`, `consentExpiresAt`, `executionStatus`, `nextAutoSyncAt`, `statusDetail.transactions` as `transactionsIsUpdated` and `transactionsLastUpdatedAt`, the item's number in the items table) | item status + `connector` block; the stale, expired and expiring item warnings read it (df-hm2fm, df-nwxln, df-favtx) |
| `GET /accounts?itemId={id}` | `functions.py::list_accounts` | all accounts for one connection |
| `GET /v2/transactions?accountId={id}` | `functions.py::list_transactions` | cursor: follows `next` until `null` |
| `GET /bills?accountId={id}&pageSize=500&page=N` | `functions.py::list_bills` | CREDIT accounts only; page-based |
| `GET /investments?itemId={id}&pageSize=500&page=N` | `functions.py::list_investments` | page-based |

Which calls the fetch loop makes, and that every fetch comes before any write:
[landing](caixas/casa.pipeline.landing.md). Empty results are tolerated (an empty account contributes
nothing downstream). Any answer other than 200 raises, naming the route and the status only, never the
key or the body, which may hold personal data (`functions.py::_require_ok`). So the task writes nothing,
and its retry ([landing](caixas/casa.pipeline.landing.md), "How to run and test") covers a `429`; when
every attempt fails, the tasks after it are skipped and the run ends `failed`. The client itself
never sleeps or backs off.

### Transactions use the cursor endpoint `GET /v2/transactions` (df-1f1, done)

The page-based `GET /transactions?…&page=N` is deprecated by Pluggy and removed after
2026-12-31; `list_transactions` moved off it in df-1f1 (closed 2026-06-20). The contract it
follows:

- Request: `GET /v2/transactions?accountId={id}`, with **no** `pageSize`: v2 answers 400
  "property pageSize should not exist" (the comment in `functions.py::list_transactions`).
- Response: `{ "results": [...], "next": "<query-string or URL>" | null }`.
- Loop: follow `next` until it is `null`. A repeated cursor, more than `PLUGGY_MAX_PAGES` pages,
  or a full `next` URL off `https://api.pluggy.ai` raise instead of looping or sending the key
  elsewhere (`functions.py::list_transactions`, `::PLUGGY_MAX_PAGES`).
- Bills and investments still take `pageSize` and `page`: they stop once `total` rows are in, and
  also on an empty page (a `WARNING` line; the rows read are kept), and raise after `PLUGGY_MAX_PAGES`
  pages (`functions.py::_last_numbered_page`).

### Related endpoints (available, not yet wired)

| Endpoint | What it gives | Why GetFinance might want it |
|----------|---------------|------------------------------|
| `GET /accounts/{id}/balance` | Real-time balance straight from the bank, **without** a full item sync (`{balance, blockedBalance, automaticallyInvestedBalance, currencyCode, updateDateTime}`) | Point-in-time liquidity between syncs — see `fact_balance_*`. Shares the institution's rate-limit quota (§7). |
| `GET /identity?itemId={id}` | Authoritative holder identity (`document`, `taxNumber`, `birthDate`, full name, emails, phones) | Stronger natural key when account-level `owner`/`taxNumber` are null (§4). |
| `GET /investments/{id}/transactions` | Per-holding investment movements (buys/sells/yield) | GetFinance currently captures only positions (U7), not movements. |

---

## 3. The Account object (full field reference)

Captured live. **Stable** = survives a delete+re-create of the connection (it reflects the
real-world account); **Churns** = a fresh Pluggy UUID is minted on re-create.

| Field | Example (Itaú checking; made-up values) | Stability | Meaning |
|-------|-----------------------------------------|-----------|---------|
| `id` | `11111111-…` | **Churns** | Pluggy account UUID |
| `itemId` | `22222222-…` | **Churns** | Pluggy connection UUID |
| `type` | `BANK` / `CREDIT` | Stable | top-level kind |
| `subtype` | `CHECKING_ACCOUNT` / `CREDIT_CARD` | Stable | carried to cleansed (`raw2cleansed_accounts.py::OUTPUT_SCHEMA`, `::latest`); sets the `kind` of `account_uuid` (`ninho/financas/regras/contas.py::tipo`, `cleansed2curated_accounts.py::kind`) |
| `number` | `00012345-6` (bank) / `1234` (card last-4) | **Stable** | account / card number |
| `name` | `itau` | semi | connector-supplied label |
| `marketingName` | `null` | semi | product name |
| `balance` | `1000.00` | n/a | current balance |
| `currencyCode` | `BRL` | Stable | |
| `taxNumber` | `123.456.789-00` | **Stable** | holder CPF/CNPJ (often null) |
| `owner` | `FULANO DE TAL` | **Stable** | account holder name |
| `bankData.transferNumber` | `341/0001/00012345-6` | **Stable** | **`bankCode/agency/account-digit`** (BANK only) |
| `bankData.closingBalance` | `1000.00` | n/a | |
| `bankData.automaticallyInvestedBalance` | `1000.00` | n/a | auto-applied balance |
| `bankData.overdraft*` | `500 / 0 / 0` | n/a | cheque-especial limits; `overdraftUsedLimit` + `unarrangedOverdraftAmount` tell `conferencia_saldo` whether a negative balance is real (df-27rx1) |
| `creditData` | `{level, brand, creditLimit, availableCreditLimit, balanceDueDate, minimumPayment, disaggregatedCreditLimits[], …}` | n/a | CREDIT only; U4 parses `availableCreditLimit` |

The `itemId` also carries a **`connector`** block (from `GET /items/{id}`):
`connector.id` (int, **stable per institution**), `connector.name`, `connector.type`
(`PERSONAL_BANK`…), `connector.country`.

---

## 4. ⭐ ID churn and stable linking — the core problem

**Pain (before df-6j6):** every time a connection is deleted and re-created, `item_id` and
every `account.id` change; the old account map, keyed by `account.id`, then needed a manual edit.
Today the account identity is derived from the natural key below, so no account map needs an
edit, and a delete-and-recreate is read as the same account: the end of §4 says how, and what it
does not do (df-plnmm).

### When do IDs actually change?

| Event | Trigger | item_id / account_id |
|-------|---------|----------------------|
| Credential refresh / MFA | `PATCH /items/{id}` with new creds (item was `LOGIN_ERROR` / `WAITING_USER_INPUT`) | **Preserved** — same item, same accounts |
| Delete + re-create | `DELETE /items/{id}` then connect again | **New UUIDs** — old data permanently wiped |
| Sandbox idle cleanup | sandbox item `updatedAt` > **30 days** → auto-deleted | **New UUIDs** on re-create |
| Connector deprecated | 30-day window, then auto-deleted | **New UUIDs** on re-connect to a new connector |
| New item of connector 200 (MeuPluggy, §8) over the same MeuPluggy connection, in the same or a new app | Connect again in GetFinance's app (a new app included) | **item_id new; every account.id and transaction id preserved** |

So a normal reconnect that *just refreshes credentials keeps the IDs*. Churn happens on
**delete-and-recreate**. Prod's items use the connector 200 `MeuPluggy` (§8), not a sandbox
item, so the sandbox row above is not what churns them; a delete and re-create of the bank's
connection inside the MeuPluggy app is. Re-creating only GetFinance's item over the same MeuPluggy
connection is not: on 2026-12-19 every item was created again in a new Pluggy app (the old app was
deleted) and the next fetch brought the same 5 account ids and the same 1951 transaction ids under
3 new item ids (df-tnvhq). The account and transaction ids come from the MeuPluggy layer; only
`item_id` belongs to the app. In every churn case the **real bank account is unchanged**, so its
natural-identity fields stay identical.

### The stable natural key (answer to "link independent of ID")

| Account type | Recommended natural key | Why stable |
|--------------|-------------------------|-----------|
| **BANK** | `bankData.transferNumber` → `bankCode/agency/account` | It *is* the real-world account coordinates. Globally unique. |
| **CREDIT** | `(connector.id, number)` — i.e. institution + card last-4 (optionally `+ owner`) | Cards expose no agency; last-4 + institution is the stable handle |
| fallback | `(connector.id, number, owner)` | works when `bankData` is absent |

**The bank code is the institution, for free.** The first `transferNumber` segment is the
Brazilian COMPE code — verified live: `341`→Itaú, `077`→Inter. Common codes:

| COMPE | Bank | COMPE | Bank |
|------|------|------|------|
| 001 | Banco do Brasil | 237 | Bradesco |
| 033 | Santander | 260 | Nubank (Nu Pagamentos) |
| 077 | Banco Inter | 290 | PagBank |
| 104 | Caixa Econômica | 336 | C6 Bank |
| 212 | Banco Original | 341 | Itaú Unibanco |

> Caveat: `transferNumber` format and population **vary by connector** (some return only
> `agency/account`, some omit `bankData` entirely). Parse defensively and fall back to
> `connector.id` for the institution. Confirm against real (non-sandbox) connectors before
> relying on it for every bank.

When the account-level `owner` / `taxNumber` come back null (common), `GET /identity?itemId={id}`
is the authoritative source for the holder: it returns `document`, `taxNumber`, `birthDate`,
the full name, and contact info for the whole item. Use it to enrich the natural key rather
than trusting the per-account fields.

### How accounts are linked today (done in df-6j6, closed 2026-06-04)

- `config/institutions.yaml` holds only `banks:`, the COMPE code → display name, set once per
  bank (`config/institutions.yaml::banks`).
- A BANK account's institution is its bank code from `transferNumber`; a code missing from
  `banks:` gives `unknown-<code>`, and no code gives `unknown`
  (`functions.py::_bank_code`, `cleansed2curated_accounts.py::institution`). A CREDIT account takes the institution of
  a BANK account of the same item.
- `account_uuid` is `<institution slug>-<kind>-<last4>`: `kind` from `type`/`subtype`, last 4
  from `number`, or from the account segment of `transferNumber`
  (`ninho/financas/regras/contas.py::ultimos4`, `::segmento_da_conta`, `cleansed2curated_accounts.py::account_uuid`). A new
  `account.id` after a churn gets the same `account_uuid` as the old one, and the two are read as one
  account (below).
- No account is filtered out: every account flows to `dim_account` (the comment over
  `cleansed2curated_accounts.py::dim`).
- A holding's identity survives a reconnect too (df-bl6n): the new `pluggy_holding_id` continues
  the holding with the same institution, kind and maturity day
  (`functions.py::assign_holding_uuids`). So a reconnect only has to capture the new
  `item_id` (see §5). Two holdings with the same institution, kind and maturity day cannot be told
  apart once both ids change: they are matched in id order.

**A delete-and-recreate is read as the same account (df-plnmm).**
`functions.py::current_account_ids` reads the old and the new `account.id` as one account when both
have the same bank code, kind and last 4 digits and the old one stopped arriving before the new one
first arrived. From raw on, every script uses the current id (`functions.py::to_current_account`):

- `cleansed.accounts` and `dim_account` have the new id only; `cleansed.account_ids` keeps every id
  raw ever had, which is how a holding fetched under the old item finds its institution.
- Bills, balance snapshots and the balance check continue the account's history under the new id. A
  statement the new item brings again is a re-issue of the same account and due month
  (`functions.py::kept_bill_ids`).
- Transactions: the new item brings its window again under new ids. A transaction of the old id
  leaves cleansed when the new id has, or ever had in raw, one of the same day, amount and
  description, repeats counted (`ninho/financas/conferencias/julgamento.py::gemeos`: of two old ids of one key,
  the copy is the one seen last, then the posted one, then the one that appeared later, so a pending
  recreated on the day the first one stopped is the copy and the first one is replaced; it counts as the new id
  that appeared first, the one
  of its own status on a tie); raw keeps it. Every version raw
  holds counts, so a description Pluggy rewrites later does not bring the old copy back. An old PENDING that had
  stopped before the old account's last fetch is no copy: it was replaced or dropped, and substitution joins it to
  its successor (df-iymta). A stopped POSTED one still is: Pluggy drops posted ones the bank still has, and the new
  item brings them again. What only the old id has stays: the days before
  the new window, and inside it the judgement of any other day applies (gone from the latest fetch
  alone removes nothing; a PENDING one is replaced or expires, `ninho/financas/conferencias/julgamento.py`).

What it does not do:

- **Both ids in one fetch are never joined.** If the old and the new item are both in the items table for
  one daily fetch, the two ids share a fetch day, are taken for two accounts, and `dim_accounts`
  fails on "account_uuid is not unique" every day; raw is never edited, so it does not heal. Replace
  the old item by the new one in one write of the items table (`ninho/financas/regras/itens.py::trocar`, §9).
- **An account with no bank code is never joined** (an item with no BANK account, or a connector
  that sends only agency/account): two such accounts with the same last 4 digits cannot be told
  from one, so `dim_accounts` fails as above.
- **A correction made on a transaction of the old id does not follow its twin** (the edits
  key corrections by transaction id; df-z9tvs, open): the twin goes back to its automatic category.
- Not checked against Pluggy itself: that a re-created item returns the same day, amount and
  description (nobody has reconnected since the rule exists; a switch of connector may well change
  the descriptions). A transaction that does not match is not a twin: it stays next to its
  copy. On a bank account the balance check shows the difference; on a card the bill does, and
  removes the copy when it proves it (`copias_pela_fatura`).

---

## 5. You cannot list items (must persist item_ids yourself)

Official: *"Listing existing connections is not provided due to security reasons. We request
all our customers to track all their connections in the datasource referencing the `itemId`
of Pluggy."* Confirmed live — `GET /items` (no id) → **401**.

So a persisted list is unavoidable: the items table of the app database (df-qrc49). Ways to capture a new
`item_id` without hand-copying:

- **Connect widget `onSuccess`** returns the created item — capture it there.
- **Webhooks**: subscribe to `item/created` (also `item/updated`, `item/deleted`,
  `item/login_succeeded`) by passing `webhookUrl` when creating the connect token / item, or
  via `POST /webhooks`. Pluggy `POST`s JSON; you must reply `2xx` within 5 s (retries up to 9×).
- **Reality for this local tool**: no public HTTPS endpoint → webhooks are impractical;
  the Connect widget on a screen of ninho is the way chosen (df-qrc49; checked live on 2026-12-19: our
  app's Connect takes connector 200 and `onSuccess` gives the item). The
  natural-key linking (§4) removed the account-map churn, which was the bulk of the pain.

`clientUserId` can tag items at creation (carried from the connect token), but does **not**
enable listing them.

---

## 6. Item lifecycle & statuses

`item.status` (health) + `item.executionStatus` (last run detail):

| status | executionStatus | meaning / action |
|--------|-----------------|------------------|
| `UPDATED` | `SUCCESS` | all products fetched |
| `UPDATED` | `PARTIAL_SUCCESS` | some products failed — see `statusDetail` (`isUpdated: false` on each one not collected; `raw/items` keeps the transactions' one, df-gfr7f) |
| `OUTDATED` | `ERROR` | fatal; nothing retrieved |
| `LOGIN_ERROR` | — | bad/expired creds → must `PATCH /items/{id}` with new creds |
| `WAITING_USER_INPUT` | — | MFA / device challenge pending |
| `UPDATING` | — | in progress |

Deletion always emits the `item/deleted` webhook. Open Finance **consents** expire (default
~12 months) and must be renewed via reconnect (`GET /consents?itemId=` to inspect).

---

## 7. Data freshness, rate limits & partial data

GetFinance's "daily" job *reads* stored product data — it never triggers a bank sync. So the
freshness of what you fetch depends entirely on **when the item last synced**, and large
backfills can hit rate limits. Three realities to design around:

### Freshness — who re-syncs the item?

Stored data is only as fresh as the item's last sync. An item re-syncs two ways:

- **Auto-sync** (Pluggy, automatic): every **24 / 12 / 8 h** depending on subscription,
  Pluggy collects the last few days of data and appends it. **Production-only premium
  feature.** `GET /items/{id}.nextAutoSyncAt` shows the next run (**`null` = no auto-sync**).
  On `LOGIN_ERROR` the item is dropped from auto-sync until reconnected; other errors retry
  hourly up to 5×, then drop.
- **A MeuPluggy item (connector 200, §8) has neither**: it mirrors the owner's connection in the
  MeuPluggy app, stays `UPDATED` when that one stops, and only its `lastUpdatedAt` shows it. So each
  `finance_daily` lands every item's `lastUpdatedAt` in `raw/items`, and `transform_accounts` warns
  (`suspicious`, so a data notice on the finance screen) for an item that brought nothing for more than
  `STALE_ITEM_DAYS` (7) days before the fetch, naming its number in the items table, never its id. An item
  known to be stopped is marked `parado` there and stays quiet
  (`scripts/functions/functions.py::stale_item_rule`, `::stopped_items`, df-hm2fm). The same test
  (`::stale_item`) is published per item as `dim_item.stale`, which the Bancos screen of the ninho reads (df-qrc49.7).
- **An authorization runs out** (MeuPluggy's lasts about a year): the item answers `LOGIN_ERROR` and its
  accounts and transactions come back **empty, with no error**. Its `lastUpdatedAt` stops, so the stale
  warning would come a week later; `transform_accounts` warns the same day from the status
  (`functions.py::expired_item_rule`, df-nwxln), and 30 days or fewer before `consentExpiresAt`, which the fetch
  lands in `raw/items` too (`::consent_expiring_rule`, `CONSENT_WARN_DAYS`, df-favtx). Both are one rule per item, whose
  name says the item's number (a notice on the screen carries the rule, never the keys), and stay quiet for an
  item marked `parado`.
- **An item is gone** (deleted in Pluggy's dashboard, say, while the items table still holds it): `GET /items/{id}`
  answers 404. The fetch goes on with the other banks and lands it with our own status `NOT_FOUND`
  (`functions.py::ITEM_GONE`, df-6kpd8); `transform_accounts` warns the same day by its number
  (`::gone_item_rule`), quiet for an item marked `parado`, and the Bancos screen says it needs reconnecting. The bank
  comes back as another item, and connecting it takes the old one out by itself when an account of both has the same
  kind and last 4 digits (`ninho/financas/bancos.py::registrar`, df-26imq); else the old one is disconnected on that screen.
- **A Meu Pluggy item is refreshed by hand, on its page there** (`https://passport.pluggy.ai/connections/<connection id>`;
  the API refuses it, `MEU_PLUGGY_ITEM_UPDATE_NOT_ALLOWED`). The refresh reaches our item in under a minute and moves
  its daily sync to that hour (df-7p0bm). The connection id is not the item id and no endpoint gives it: the person
  pastes the link once on the Bancos screen, whose "Atualizar agora" opens it and waits for the new data (df-qrc49.13,
  `ninho/financas/bancos.py::ligar`, `::pagina`).
- **Manual** `PATCH /items/{id}`: triggers a fresh sync (optionally updating credentials).
  Rate-limited (20/min). Pluggy explicitly says **don't** build a batch `PATCH` loop for
  daily refresh — use auto-sync instead.

> **Implication:** if the connected item has **no auto-sync** (a sandbox item, a non-Production
> app, or an item that stopped syncing → `nextAutoSyncAt` is `null`; df-qvui is one of prod's), a daily GetFinance run just re-reads the *same* stored
> data. Real freshness then depends on a manual reconnect / `PATCH`. Confirm `nextAutoSyncAt`
> before assuming the daily fetch sees new transactions.

### Rate limits

Per-IP, per-minute, counted independently per endpoint; exceeding → `429 Too Many Requests`.

| Endpoint | Max req/min |
|----------|-------------|
| `POST /auth` | 360 |
| `GET /transactions` (+ `/{id}`; GetFinance calls `/v2/transactions`) | 360 |
| `GET /investments` (+ `/{id}`) | 360 |
| `GET /investments/{id}/transactions` | 360 |
| `PATCH /items` | 20 (user-triggered updates only) |

A `429` carries `RateLimit-Limit`, `RateLimit-Reset` (seconds until reset), and `Retry-After`
(always `60`); the counter clears after one minute. `GET /accounts/{id}/balance` (real-time
balance) shares the **institution's** sync quota, not these. GetFinance is low-volume today,
but `list_transactions` paginates with **no backoff** — a multi-account, multi-page backfill
can approach 360/min. Advice, not what the code does: a client that meets a `429` should sleep
`Retry-After` and retry. GetFinance's fetch instead fails and the task retry runs it again (§2).

### Partial data — warnings vs. errors

A *successful* response can still be incomplete. Pluggy attaches a **`statusDetail`** per
product with warnings shaped `{code, message, providerMessage?}` — e.g. `ACCT_006` (>260
accounts hard cap), `ACCT_001/002/003/004` (missing permission / pending / temporarily
unavailable / unavailable). **Errors** mean the whole request failed (no data); **warnings**
mean it succeeded but some data is missing. GetFinance treats empty results as benign, but a
warning is different: the data exists, Pluggy just couldn't collect it this run — worth
logging rather than silently dropping.

---

## 8. Connectors

`GET /connectors` lists every institution; `GET /connectors/{id}` for one. `connector.id` is
stable. **Direct** connectors (scraping/sandbox) have low ids. **Open Finance** (regulated)
connectors have id **≥ 601** (Itaú OF = 601) and use an OAuth redirect flow (create item → open
returned URL → user logs in at the bank → callback).

**Prod uses the connector 200 `MeuPluggy`** (`PERSONAL_BANK`, not Open Finance; checked with
`GET /items/{id}` of each item on 2026-11-21, df-7twv), not the bank's own connector. It mirrors the connection the
owner made in the MeuPluggy app, which is the one that talks to the bank. So the data comes
through two layers: bank → the bank's connector in the MeuPluggy app → connector 200 → GetFinance.
That is why `providerId` comes back null, and why a change to the bank's connector (Pluggy's
changelog) reaches GetFinance through that layer, not through a connector of ours.

---

## 9. How GetFinance onboards a new bank today

1. The items table of the app database (`ninho/financas/regras/itens.py`) → a new bank is a new row; a
   reconnect replaces the old item by the new one **in one write** (`::trocar`; the old item is deleted at
   Pluggy). **The person does both in the ninho app: Ajustes > Finanças > Bancos > "Conectar um banco"** (df-qrc49.10)
   opens Pluggy Connect with Meu Pluggy, and the server keeps the item under her name, swaps an old item of the same
   accounts, and asks for a fetch at once (df-qrc49.6, df-qrc49.8). Editing the `.env` no longer adds or swaps an item
   (the server moves its list only into an empty table). Why one write: a fetch that brings the old and the new item together keeps their accounts apart for
   good (end of §4, df-plnmm). No other config needs an edit: accounts, bills, balances, transactions
   and holdings continue under the new ids. Corrections made by hand on transactions of the old
   ids have to be made again (end of §4, df-z9tvs).
   A new Pluggy app (new `CLIENT_ID` and `CLIENT_SECRET`) needs every item connected again in it
   (MeuPluggy, §8): the credentials of the `.env` and every row of the items table change together, a
   stopped item keeping its mark. With connector 200 nothing else
   changes (§4, the MeuPluggy row), and each item keeps the update hour of its MeuPluggy
   connection, not the hour it was created in the app (`lastUpdatedAt` stayed the same, df-tnvhq).
2. `config/institutions.yaml` → add the bank's COMPE line under `banks:` only if it is missing;
   without it the account still flows, named `unknown-<code>`.
3. Holdings need no edit: a new holding enters the position under a derived `holding_uuid`
   (institution, kind, maturity day) and Pluggy's raw name (df-bl6n); the owner gives it an alias in
   the ninho app (the edits database, df-jppv.2/.3). After a reconnect the new id continues the
   holding by itself (§4), alias included. Every identity given is kept in
   `cleansed.holding_identities` (df-jppv.1).

Neither accounts (§4) nor holdings are quarantined.

---

## References

- Live evidence: account objects of one Itaú item and one Inter item, 2026-06-04.
- Pluggy docs: [Auth](https://docs.pluggy.ai/reference/auth) ·
  [Item](https://docs.pluggy.ai/docs/item) ·
  [Item lifecycle](https://docs.pluggy.ai/docs/item-lifecycle) ·
  [Auto-sync](https://docs.pluggy.ai/docs/item#auto-sync) ·
  [Creating an Item](https://docs.pluggy.ai/docs/creating-an-item) ·
  [Webhooks](https://docs.pluggy.ai/docs/webhooks) ·
  [Transactions v2 (cursor)](https://docs.pluggy.ai/reference/transactions-list-by-cursor) ·
  [Real-time balance](https://docs.pluggy.ai/docs/real-time-balance) ·
  [Identity](https://docs.pluggy.ai/reference/identity-find-by-item) ·
  [Rate limits](https://docs.pluggy.ai/docs/rate-limits) ·
  [Warnings & status codes](https://docs.pluggy.ai/docs/warnings-status-codes) ·
  [Accounts coverage](https://docs.pluggy.ai/docs/accounts-coverage) ·
  [llms.txt index](https://docs.pluggy.ai/llms.txt)
- Code: `scripts/functions/functions.py`, `scripts/landing/landing2raw.py`,
  `scripts/raw2cleansed/raw2cleansed_accounts.py`,
  `scripts/cleansed2curated/cleansed2curated_accounts.py`, `config/institutions.yaml`.
