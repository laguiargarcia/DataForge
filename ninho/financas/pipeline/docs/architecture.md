---
topic: Architecture — Data Flow & Layer Schema
read_when: When you need the end-to-end pipeline flow, or the schema of each storage layer
last_synced_at: "2026-12-01T00:00:00Z"
related_issues: []
---

# Architecture — Data Flow & Layer Schema

## Pipeline Flow

```
Pluggy API
   │  landing/landing2raw.py    (fetch: accounts + transactions + bills + investments, all VARCHAR)
   ▼
data/raw/<entity>/ingestion_date=*/data*.parquet   (partitioned Parquet, raw JSON flattened to strings)
   │  raw2cleansed/raw2cleansed{,_accounts,_bills,_investments}.py
   │      (transform: dedupe by id, type-cast, rename accountName→account)
   │  raw2cleansed/raw2cleansed_extrato.py   (the bank statement PDFs of ../../ninho-dados/extratos/)
   ▼
data/cleansed/<table>/   (Delta tables: transactions, transactions_saidas, accounts, account_ids, bills,
                          investments, extrato, extrato_saldos, extrato_arquivos;
                          holding_identities is written by the curated task dim_investments)
   │  cleansed2curated/*.py     (build star schema: conformed dims + facts)
   ▼
data/curated/<table>/    (Delta tables: dim_account, dim_investment, dim_calendar,
                          dim_counterparty, fact_transaction, fact_balance_snapshot,
                          fact_investment_position, fact_card_statement, fact_fatura_mes,
                          conferencia_saldo, lancamentos_suspeitos, extrato, extrato_saldos,
                          extrato_arquivos, veredito_suspeitos, extrato_sem_lancamento,
                          acerto_por_motivo, conferencia_fatura)
   │  report/classify.py, report/report_curated.py   (see Report)
   ▼
data/curated/<table>/    (fact_transaction_classified, edicao_aplicada, report_*)
   │
   ▼
servidor do ninho (ninho/financas) ──► telas de finanças do ninho
```

Compute is **Polars + delta-rs** (`deltalake`). No DuckDB; the layers hold no `.db` file (the edits
live in the app database, see Report).

`raw` is a partitioned Parquet directory (`data/raw/`); `cleansed` and `curated` are Delta table
directories under `data/cleansed/` and `data/curated/` respectively, one directory per table, so no two
tables share a file and there is no lock to contend with. All layer paths are defined
in `connections/connections.yaml`. The accumulating table (`fact_investment_position` by
`holding_uuid+snapshot_date`) uses Delta MERGE (upsert); all other tables, `cleansed.transactions` and
`cleansed.transactions_saidas` included (df-5exw), are full overwrites.

## Layer Schemas

### raw — partitioned Parquet
Files written to `data/raw/<entity>/ingestion_date=<YYYY-MM-DD>/data.parquet` by
`landing/landing2raw.py` (a later fetch of the day: `data_02.parquet` on). Every Pluggy JSON key becomes a `VARCHAR` column (union of keys across
all records). `transactions` and `bills` carry an injected `accountId` and `accountName`,
`investments` an injected `itemId`, and every record `ingested_at`
(`landing/landing2raw.py::all_transactions`, `::all_bills`, `::all_investments`, `::ingested_at`).
No types, no dedup. An entity with no records that day writes no partition
(the `if all_<entity>:` writes at the end of `landing/landing2raw.py`; [landing](../../../../docs/caixas/casa.pipeline.landing.md)), so the `investments` partition is missing
when the connected Pluggy items expose no investment data.

How the fetch fails and writes (df-ahua.10): every fetch before any write, and a same-day rerun
as a new file under its own `ingested_at` (df-8x0m.23.78), are in [landing](../../../../docs/caixas/casa.pipeline.landing.md);
the Pluggy answers that raise and the bounded pagination, in the
[Pluggy doc](../../../../docs/getfinance-pluggy-integration.md), §2; the atomic partition write and its
Windows failure, in [functions](../../../../docs/caixas/casa.pipeline.functions.md). Its temp file
(`scripts/functions/functions.py::RAW_PARTITION_TEMP`) matches no reader glob, the backup skips it
([backup](../../../../docs/caixas/casa.pipeline.backupDados.md)) and the next write of that partition
overwrites a leftover.

### cleansed — Delta tables
Delta tables at `data/cleansed/<table>/`: `transactions`, `accounts`, `bills`
(`raw2cleansed/raw2cleansed_bills.py::latest`), `investments`, `holding_identities` and the three of the
bank statement (below, "extrato"). No account is quarantined since df-6j6: every account flows to `dim_account`.

`holding_identities` is the one cleansed table the raw cannot rebuild: one row per Pluggy holding
id ever identified (`pluggy_holding_id`, `holding_uuid`, `natural_key`, `last_seen`: the fetch day the id had on the last run), merged by id
and never dropped (`cleansed2curated_investments.py::stored`, DataForge df-jppv.1). It is where a
holding's identity lives; the weekly backup zips it (DataForge df-jppv.9).

An account Pluggy re-created under a new id (a delete-and-recreate of its item) is one account
(DataForge df-plnmm): `functions.py::current_account_ids` maps the old id to the current one when both
have the same bank code, kind and last 4 digits and the old one stopped arriving before the new one
first arrived. `accounts` has the current id only; `account_ids` (`id, itemId, current_id`) keeps every
id raw ever had. Bills, balance snapshots and the balance check read the old id's raw rows as rows of
the current id, and so are its transactions (below, "Twin of a re-created account").

`transactions` key columns:
```
id VARCHAR, date DATE, amount DOUBLE, category VARCHAR,
description VARCHAR, account VARCHAR, ingested_at,
instante TIMESTAMP (UTC), primeira_coleta VARCHAR, ultima_coleta VARCHAR, n_coletas BIGINT,
conflito_decisao BOOLEAN
```
- Rebuilt on every run from all of raw (DataForge df-5exw), as two disjoint tables whose union is every id
  of raw: `cleansed.transactions` holds the ids that count, each at its latest version (the newest
  `ingested_at`); `cleansed.transactions_saidas` holds the ids that left, with the same columns plus `saida`
  (the reason) and `vale_como` (the id it counts as, or null). `instante` is the transaction's instant (a raw
  date with no time is that day's midnight UTC); `primeira_coleta` and `ultima_coleta` are the first and the
  last fetch that brought the id (text, as raw's `ingested_at`: the ISO instant, or the day in old fetches, so
  text order is fetch order), and `n_coletas` the
  days it came. An id the last run wrote that raw no longer has stops the run (P3; `--aceitar-ids-perdidos`
  lets it through, warned).
- Gone from the latest fetch alone removes nothing (R1): an id leaves only on proof. The judgement is
  `julgar()` (`ninho/financas/conferencias/julgamento.py`, its docstring has the rules), then the bill:
  - `gemeo_de_conta`: after a Pluggy delete-and-recreate (DataForge df-plnmm) the new account brings its
    window again under new ids, and every transaction carries the account's current id. One fetched under
    an older account id leaves when a newer account id has one of the same day, amount and description in
    any row raw holds, repeats counted; what only the old id has stays.
  - `substituido`: a PENDING row that stopped coming is replaced by the one (any status, same account and
    amount) that first came after it, dated from the day before to 8 days after it, when the pair is unique
    both ways.
  - `mesmo_que`: the person said the entry is the same as another one (`sao_o_mesmo`, DataForge df-5exw.10);
    the two join one group. A POSTED row of the group counts first (posted never goes back to pending, not
    even by her choice); among the rest, the one she chose counts unless a row that replaced it does.
  - `nao_e_real`: the person said the entry does not exist; the whole group leaves (a pending recreated under
    a new id too), with `vale_como` null, while the counting row has the status and amount she saw. Once it
    changed (the pending posted), the decision no longer holds: the row counts and carries
    `conflito_decisao`, for the queue.
  - `pendente_vencido`: a PENDING row that has not come for 8 days and was missing from fetches of the
    account on at least 2 days leaves, with `vale_como` null, unless the person said it is real (`e_real`
    answering `pendente_vencido`) and it is still as she saw it.
  - `copia_na_fatura`: copied by Pluggy, proven by the bill (DataForge df-mk25); a copy the person said is
    real (`e_real` answering `copia_na_fatura`) stays, and the bill takes no other in its place.
  The person's decisions come from the app database (`banco_app`, table `decisoes`), read only and by
  `transacao_id`, every person's (only an account's owner can decide); a decision on any id of a group holds
  for the group.
- Copied by Pluggy, proven by the bill (DataForge df-mk25, df-75ol): Pluggy may return a card entry, a
  purchase or a bill payment, under two ids. On the card rows that still count after `julgar()`,
  `copias_pela_fatura` (`ninho/financas/conferencias/conferencia_fatura.py`) checks each side of a closed bill
  on its own, with the same sums as `conferencia_fatura`. Purchases: the entries that are not bill payments,
  grouped by statement (re-issued twins together, the choice of `kept_bill_ids`), amount and type, when
  `estado_lancamentos` is `nao_fecha` and the entries exceed the total. Payments: the bill payments that count
  for the bill (nearest due date, within the payment window), grouped by amount, when `estado_pagamento` is
  `nao_fecha` and the card paid more than the total. Day and description do not count. A side loses copies
  only when exactly one combination of candidates adds up to the excess: of each group the id still coming
  stays (the latest `ultima_coleta`, the fetch that last brought it) and, when all still come, the one created
  first (`createdAt`, read as an instant); the others leave with `vale_como` the id kept, and the run prints
  `kept <id>, removed <id>` for each. More than one combination, too many, or an order that is not clear (last
  fetch and `createdAt` missing or repeated): nothing leaves. No combination (the excess is not a copy), a side
  that closes, a payment still due (`a_vencer`, judged on the day of the newest fetch, not the run's clock), an
  open bill and one with incomplete history lose nothing. Raw keeps both ids, so each copy is judged on every
  run; `transform_bills` runs before `transform` for this.
- `amount` is in the account's currency (BRL), the value curated sums (DataForge df-ahua.3.1). For a
  purchase in another currency Pluggy sends the foreign value in `amount`, its code in `currencyCode`
  and the BRL value the bank converted in `amountInAccountCurrency` (null on every BRL row): cleansed
  takes `amountInAccountCurrency` when it is set, else `amount`. The foreign value and its currency
  stay in raw only. Every run rebuilds the table, so a row written earlier with the foreign value is
  corrected by the next run.
- `accountName` (raw) → `account` (cleansed).
- `category` carries the raw Pluggy value untranslated (no in-ETL translation — LOCKED decision
  A10); the category overrides are the `mapeamento` rules of `ninho/financas/regras/classificacao.py`.

### curated — Delta tables (star schema)
Delta tables at `data/curated/<table>/`, written by the scripts under `scripts/cleansed2curated/`
(most write one table; `extrato` and `veredito_suspeitos` write three, and `dim_investments`
writes `dim_investment` and cleansed's `holding_identities`,
`cleansed2curated_investments.py::dim`, `::stored`):

- `dim_account` — one row per stable account identity (`account_uuid`), with its owner `pessoa` (the admin's
  mark in `contas_donos` of the app database, df-8x0m.23.6.8.4, else the person who connected the item that brought it,
  `pluggy_item_id`, df-qrc49.5; null with neither), which the tables
  per transaction or account carry too. Full overwrite.
- `dim_investment` — one row per stable investment identity (`holding_uuid`), for every cleansed holding:
  the identity an earlier run gave it or, for a new one, a derived one
  (`functions.py::assign_holding_uuids`: institution, kind, maturity day; DataForge df-bl6n), which the
  holding keeps from one run to the next and across a reconnect: every identity given is stored in
  cleansed's `holding_identities`, so it stays when the dim is lost. `name` is the alias the owner gave
  the holding in the edits database, else Pluggy's name (no config file names a holding). `pessoa` is the one
  owner of every account of the holding's connection (`itemId`) in `dim_account`, else null
  (`functions.py::item_owners`, df-8x0m.23.6.8.13). Full overwrite.
- `dim_calendar` — date dimension (see below). Full overwrite.
- `dim_counterparty` — one row per counterparty document of `cleansed.transactions` (`dim_counterparty.py:8-9`). Full overwrite.
- `fact_transaction` — full overwrite each run from cleansed (`cleansed2curated.py:78-80`). An automatic investment or
  redemption line of a BANK account (`eh_aplicacao_automatica` in `ninho/financas/regras/classificacao.py`: the
  cleansed `description` has `APL APLIC AUT` or `RES APLIC AUT`, not `REND PAGO APLIC AUT`) gets `etl_tag`
  `aplicacao_automatica` before any other rule (DataForge df-7twv.2): it is internal movement between the
  account and its automatic investment, which the balance (the total of both) and the bank statement do not
  show. It stays, out of income, expense and aplicado/resgatado: the classification gives it the neutral
  subcategory and Tipo `Aplicação automática` (a user correction still wins). Next, `etl_tag`
  `investment`: the Investments family (`categoryId` `03…`) or a `RESGATE_APLIC_FINANCEIRA` line, except a
  credit under `0307` Pension, which Pluggy uses for a pension benefit received (INSS): that one is income
  (df-g9yre). The two legs of a bill
  payment get `etl_tag` `card_payment_bank` / `card_payment_card` (rules in `cleansed2curated.py`): by
  category (`05100000` on both legs; `05060000` on the card, the automatic debit since 07/2026), or by
  mirror, when one leg has its tag, the other one is the same |amount| within `MIRROR_WINDOW_DAYS` on the
  other account (the bank leg of the automatic debit comes as Investments, no category or `05060000`).
  A Pix `05100000` debit on the bank is a payment only by mirror: Pluggy also files a Pix QR Code paid to
  a merchant under that category (df-t6h2). Its mirror is any inflow on a card of the same |amount|
  within the window, even one Pluggy mislabeled, which then gets its tag too (df-zpme). A leg with no leg of the other side (`bill_payment_leg_without_pair_rule`
  in `functions.py`, suspicious, df-7lp0) warns once it is older than `MIRROR_WINDOW_DAYS`: it is what a
  new category of one side, as in 07/2026 (df-sf61), looks like. A bill `/bills` says was paid in the last 45 days whose
  card legs (each counted for the bill paid nearest to it) do not add up to `paid_amount`
  (`paid_bill_without_payment_leg_rule`, suspicious, checked by `fact_fatura_mes.py`, df-ghcuc) is a payment
  that sits on the card without its tag: while it has no bill it lowers the open bill, and no other check sees it.
  Last, the two legs of a transfer between two BANK accounts of the house get `etl_tag` `transferencia`: an
  untagged debit and an untagged credit on another account, the same |amount| within `MIRROR_WINDOW_DAYS`, each
  the other's only candidate, whoever owns the accounts (DataForge df-83m8o). The classification gives them the
  neutral subcategory and Tipo `Transferência`, out of income and expense (a user correction still wins).
- `vivo_do_id` — written by `cleansed2curated.py` after `fact_transaction`: one row per id of
  `cleansed.transactions_saidas` whose `vale_como` chain ends on a transaction that counts (`id`, that live id
  `vivo`, the id's own `primeira_coleta`), the group a correction follows (DataForge df-5exw.6; `classify` and
  `ninho/financas/regras/classificacao.py::no_vivo`). A live id is not in it. Full overwrite.
- `fact_balance_snapshot` — full overwrite each run, rebuilt from every `raw.accounts` partition
  (the comment over `fact_balance_snapshot.py::df`; the write at `fact_balance_snapshot.py:122`).
- `fact_investment_position` — the one curated table that accumulates, by `(holding_uuid, snapshot_date)`;
  its `pessoa` is the holding's owner in `dim_investment`, set each run on the snapshots of past days too;
  why losing the table loses that history, and that no code rebuilds it from raw: [cleansed2curated](../../../../docs/caixas/casa.pipeline.cleansed2curated.md),
  "Rules and invariants" (df-0xtw).
- `fact_card_statement` — one row per card statement from `cleansed.bills`, re-issued twins dropped
  (`kept_bill_ids`, df-hog). Full overwrite.
- `fact_fatura_mes` — one row per (card account, due month): the closed bills from
  `fact_card_statement` and one open row of the charges not billed yet, without the bill payments
  that have no bill: a payment is a line of the next cycle, PENDING with no bill until that bill closes (`fact_fatura_mes.py:14-21`). Full overwrite.
- `conferencia_saldo` — the balance check (df-z4fh.1), full overwrite. See below.
- `lancamentos_suspeitos` — the suspect transactions (df-z4fh.2), full overwrite. See below.
- `extrato`, `extrato_saldos`, `extrato_arquivos` — the bank statement PDFs (df-z4fh.5), full overwrite.
  See below.
- `veredito_suspeitos`, `extrato_sem_lancamento`, `acerto_por_motivo` — the statement's verdict on each suspect
  (df-z4fh.3), full overwrite. See below.
- `conferencia_fatura` — the card check by each bill's total (df-acz4), full overwrite. See below.

Each table's columns are the `schema=` of the frame its script writes. The data-model redesign spec
(`docs/superpowers/specs/2026-05-26-finance-data-model-redesign-design.md`) is history and exists
only in the main checkout (gitignored).

### curated — `conferencia_saldo` (built by `cleansed2curated_conferencia_saldo.py`)
The rule (which transactions count, their instant, the five `estado` values) is the docstring of
`ninho/financas/conferencias/conferencia_saldo.py` ([conferencias](../../../../docs/caixas/casa.pipeline.conferencias.md)).
One row per (BANK account, consecutive snapshot pair):
```
account_uuid, de, ate (updatedAt, UTC), coletado_em (day the `ate` snapshot first arrived),
saldo_de, saldo_ate, variacao_saldo, soma_lancamentos, n_lancamentos,
diferenca (= variacao_saldo - soma_lancamentos), diferenca_acumulada, estado
```
- An `explicado` interval (table `explicacoes` of the app database, `aplicar_explicacoes`, DataForge
  df-y26v) holds while its `diferenca` is still the one marked, to the centavo: money that moves into the
  interval afterwards breaks it again. Its reason is in the column `explicacao`, null on every other row.
  `diferenca` and `diferenca_acumulada` are always the raw ones.
- The one suspicious finding (`new_balance_break_rule` in `functions.py`): the third-newest interval of
  an account is `nao_fecha` and the account's newest snapshot arrived on the run day. Two snapshots
  later, a transaction the bank posts after a weekend or one sync late has arrived, so a healthy account
  stays quiet; a run without a new snapshot of the account repeats nothing. A new break therefore warns
  two fetches late, once. The rule's name, which the notice shows, names the months (on the bank's clock)
  the break touches and tells the person to ask the bank's app for their statement ("Pedir extrato",
  df-maqba.5).
- Two cases where a break gives no warning (the table still shows it, the warning does not): the run in
  which the break becomes the third-newest interval fails between the fetch and this task (the next run
  has moved it to fourth); and an older interval that changes later (a transaction arrives or vanishes
  long after its date). The task prints the count per `estado` and the non-closing intervals among the 3
  newest of each account, with dates and state only: the amounts are in the table.

### curated — `lancamentos_suspeitos` (built by `cleansed2curated_lancamentos_suspeitos.py`)
Each transaction of `cleansed.transactions` that a reason marks, with the balance-check interval it falls
in, so a break in `conferencia_saldo` can be read next to its suspects. One row per (transaction, reason):
```
transaction_id, account_uuid, date, amount, description, status, motivo,
primeira_coleta, ultima_coleta, n_coletas (the days of the first and last fetch of the id, and how
  many fetch days brought it: cleansed's columns),
intervalo_de, intervalo_ate, intervalo_estado (the conferencia_saldo interval with de < instant <= ate)
```
- The reasons (`motivo`) are the entries of `ninho/financas/conferencias/lancamentos_suspeitos.py::MOTIVOS`, from what
  DataForge df-7twv measured against the balance and the bank statement; what each one reads, and the
  interval's instant, are the module's docstring.
- The table has no suspicious rule, so it never warns. The task prints the count per reason, never an id or an amount.

### cleansed and curated — `extrato`, `extrato_saldos` and `extrato_arquivos` (built by `raw2cleansed_extrato.py` and `cleansed2curated_extrato.py`)
The bank only exports the checking-account statement as a PDF. The owner uploads each one through the
Finanças screen of ninho (`POST /api/financas/extratos` checks it and saves it under the name it was sent with)
or drops it by hand in `../../ninho-dados/extratos/` (connection `extratos`, beside the house app's database; not versioned, and the `backup`
job zips the folder with raw, since a statement has no rebuild). The task `transform_extrato` reads every `.pdf`
there with `pypdf`, before the transactions' `transform` (DataForge df-5exw.8), and writes to cleansed, by
Pluggy account id:
```
extrato:        arquivo, account_id, dia, ordem (position within the day in the file), descricao,
                valor (signed: a debit is negative), saldo_do_dia (null when the file has no balance that day)
extrato_saldos: account_id, dia, arquivo, saldo_do_dia, saldo_anterior, soma_lancamentos, n_lancamentos,
                diferenca (= saldo_anterior + soma_lancamentos - saldo_do_dia), fecha,
                divergente (two files print different balances for the day)
extrato_arquivos: arquivo, account_id, emitido_em, n_lancamentos, n_saldos, linhas_ignoradas (lines of the
                list that are neither an entry nor a balance: printed and kept, never a finding)
```
The task `extrato` writes the same three tables to curated, with `account_uuid` and the owner (`pessoa`) of
each account from `curated.dim_account` in place of `account_id`.
- The layout read, how the account is matched to the PDF header at run time (no account number lives in
  the code; `cleansed.accounts` has one row per account, a re-created one under its current id), and which
  file a day takes its entries and balance from when files overlap, are the docstring of
  `ninho/financas/conferencias/extrato.py`.
- A bad file (any error reading it: unreadable or encrypted, another layout, an impossible date; or an
  account that matches no BANK account or more than one) is left out with a warning: a suspicious finding
  of the check `raw.extratos`, keyed by the file's position, and the reason in the log. A bad file the
  previous run read (it is in that run's `extrato_arquivos`) keeps its `extrato_arquivos` row and goes back
  into the join with the entries and balances it won in that run, under its own issue time: each day then
  goes, as between two good files, to the file issued last, so a newer good file takes the day and an older
  one does not split it (df-5exw.8.1). Only while its account is still a BANK account of `cleansed.accounts`;
  a file deleted from the folder goes. The good ones are
  written and the task does not fail; it runs once (`retry: attempts: 1`), since what still fails it fails
  the same way on a retry. The log names a file by its position in the folder (by name order) and
  its period, never by its name, which may carry the account number; the name stays in `extrato_arquivos`.
- Two files with different balances for one day do not stop the task: `divergente` is true, and the task
  prints a warning with the dates (never an amount or a file name).
- `extrato_saldos` checks each balance against the previous one: an entry counts toward the first balance
  on or after its day (the bank prints no balance on weekends and on some days), and `fecha` is
  `|diferenca| <= 0.005`. The first balance of an account has no previous one (`fecha` null). The task
  prints the count of days that do not close and their dates, never an amount; it has no suspicious rule,
  since an old statement would repeat the same finding every day.
- An empty or missing folder writes empty tables. With PDFs in the folder and `pypdf` not installed, the
  task prints a warning, writes nothing (tables already there stay as they were, so what the statement
  proved does not come back for a run) and succeeds; without the cleansed tables the curated task writes
  nothing either. `transform` waits for `transform_extrato` whatever its outcome (`when: completed`), and the
  curated `extrato` runs after `lancamentos_suspeitos` only to keep one curated writer at a time (`when:
  [completed, skipped]`), so a failed balance check does not stop it. Both only read and record: nothing here
  changes a transaction, a fact or a report number (df-z4fh).

### curated — `veredito_suspeitos`, `extrato_sem_lancamento` and `acerto_por_motivo` (built by `cleansed2curated_veredito_suspeitos.py`)
The rule (why every transaction is matched and not only the suspects, the pairing, the period a statement
covers, the three verdicts) is the docstring of `ninho/financas/conferencias/veredito_extrato.py`.
```
veredito_suspeitos:     transaction_id, account_uuid, date, amount, motivo, veredito, dia_banco (the day of the
                        transaction in the bank's time zone), extrato_dia, extrato_ordem (its statement line)
extrato_sem_lancamento: arquivo, account_uuid, dia, ordem, descricao, valor (statement lines no transaction matched)
acerto_por_motivo:      motivo, n, n_no_extrato, n_fora_do_extrato (one row per reason of MOTIVOS, zeros included)
```
- How the tolerance was measured: the comment over `ninho/financas/conferencias/veredito_extrato.py::TOLERANCIA_DIAS`
  (DataForge df-z4fh.3).
- `acerto_por_motivo` counts the verdicts per reason: the `sem_extrato_no_periodo` ones are
  `n - n_no_extrato - n_fora_do_extrato`.
- Without statement tables (no PDF read yet) every suspect is `sem_extrato_no_periodo` and the task succeeds.
  It runs after `lancamentos_suspeitos` succeeded (otherwise that table is yesterday's) and after `extrato`
  whatever its outcome (a failed `extrato` wrote nothing: yesterday's tables stay). It has no suspicious rule, since an
  old statement would repeat the same finding every day; the task prints counts per verdict and per reason, the
  lines without a transaction and the transactions of the covered period without a line, never an id or an
  amount. It only reads and records (df-z4fh).

### curated — `conferencia_fatura` (built by `cleansed2curated_conferencia_fatura.py`)
The rule (what a bill payment is, the two checks against each closed bill's total, the states) is the
docstring of `ninho/financas/conferencias/conferencia_fatura.py`. One row per closed statement of `fact_card_statement`:
```
account_uuid, statement_id, due_date, total_fatura,
saldo_anterior, soma_lancamentos, n_lancamentos,
diferenca_lancamentos (= total_fatura - saldo_anterior - soma_lancamentos), estado_lancamentos,
pago, n_pagamentos, diferenca_pagamento (= total_fatura - pago), estado_pagamento
```
- A bill's transactions include those whose `cc_bill_id` is a re-issued twin of the same account and due
  month, the one `fact_card_statement` left out.
- Why the tolerance is what it is: the comment over `ninho/financas/conferencias/conferencia_fatura.py::TOLERANCIA` (df-acz4).
- It reconciles one row per `fact_card_statement` statement before the write. The same sum decides the card
  copies earlier, in `raw2cleansed` (df-mk25). It has no suspicious rule, so a bill that does not close never warns
  (owner's call; a warning for a new bill is DataForge df-5g8b). The task prints the count per state of each
  check, never an amount. The source is Pluggy's own total; the bank's bill PDF as an independent one is
  DataForge df-lxdb.

### curated — `dim_calendar` (built by `dim_calendar.py`)
Columns: `dim_calendar.py::df`. The range starts at `--start` (default 2024-01-01). The end is
`--end` when given; by default it comes from the data: the latest date of `fact_transaction`,
`fact_balance_snapshot` or `fact_investment_position`, or the last day of the current month, whichever
is later (`::FACT_DATE_COLUMNS`, `::_data_driven_end`). There is no fixed end year.

## Report

Since 2026-11-09 (DataForge df-cns) the report logic runs in the ETL: the `classify` and `report`
tasks, what they read and write and the jobs they run in are in
[report](../../../../docs/caixas/casa.pipeline.report.md). The ninho finance module (`ninho/financas`) reads their tables (`curated.fact_transaction_classified`,
`curated.edicao_aplicada`, `curated.report_*`) and edits the
categories, rules and per-transaction corrections in the app database and asks the engine for a
`refazer` run (the daily job without the fetch; DataForge df-5exw.13) when the user clicks Aplicar; it also marks a
balance-check interval as an explained divergence, which `refazer` carries to `curated.conferencia_saldo` (DataForge
df-y26v). The alias a person gives a holding is in the app database too, and `refazer` carries it to
`curated.dim_investment.name` (the task `dim_investments`; DataForge df-jppv.3). The Excel workbooks are gone
(DataForge df-qzabd).

## Data checks (DataForge df-ahua.3 and df-ahua.22)

Every run checks the data before the write it protects, with one function, `validate(df, table,
rules, key)` in `functions.py`, and rule lists kept as data next to it (`RAW_*_RULES`,
`CLEANSED_TRANSACTIONS_RULES`, `FACT_*_RULES`, and the reconciliation lists used with
`layer_totals`). Each rule is `(name, severity, check)`:

- `impossible`: `validate` raises `DataValidationError`, the task fails before writing, every task
  downstream of it in the data chain is skipped, and their curated tables keep the last good day.
  `calendar` (outside the data chain) and the check tasks whose edges accept `skipped` (`extrato`,
  `conferencia_fatura`) still run when their own inputs succeeded. The error lists every broken rule with a
  count and a few ids (never amounts or names: logs may be shared).
- `suspicious`: recorded in `data/validation/<check>.json` (connection `validation`) and the write
  goes on. The `clear_findings` task empties that folder at the start of the run (df-k98z), so it
  holds only the findings of the checks that ran this time. The `data_warnings` task at the end of `finance_daily` prints them and fails; the
  `alert_warnings` task after it writes them as pending notices in `data/avisos/pendentes.jsonl`
  (connection `avisos`: one line per check and rule, with the count and the run day, no value).

Where they run: the four `raw2cleansed` scripts check the combined raw before `latest_by_key` (the
live check of Pluggy's payload, too); `raw2cleansed.py` also checks the transactions that count, every
`vale_como` chain and that every id the last run wrote is still in raw (P3) before the write, and after it
that every id of raw is in exactly one of `transactions` and `transactions_saidas`. The curated scripts
check keys, nulls and sign conventions before each write, and `cleansed2curated.py` checks that each
account's rows and amount total are carried from cleansed to `fact_transaction`.

What the raw rules also check (DataForge df-ahua.4.1 to 4.7): `read_raw` gives every row the day of
its partition path (`ingestion_date`), and `ingested_at` (the fetch's instant) must fall on that day and not after the run day
(UTC, one day of slack), since a later `ingested_at` wins `latest_by_key` over every fetch to come
(impossible). Suspicious: the same id twice in one fetch with different content (an identical copy
is harmless; raw is never rewritten and the next fetch wins, so it warns instead of blocking every
run), a null `type`/`status`, a field null on every row of one fetch, broken
encoding (UTF-8 read as cp1252, df-ahua.4.4), a currency other than BRL on an account, a bill
or a holding (summed as BRL, with no converted value to take), a transaction in another currency
without `amountInAccountCurrency` (its foreign value would be summed as BRL; df-ahua.3.1), a date
before 2000 or more than a year after its fetch, and a missing column of bills or investments (Pluggy
omits fields per fetch there). An `amountInAccountCurrency` that is set and is not a number is
impossible, like an `amount` that is not one.

What the curated rules also check (df-ahua.4.8 to 4.11): every fact's `account_uuid` has a
`dim_account` row, and `dim_account` has every cleansed account (D3), so an inner join that would drop
an account's rows stops the run instead (impossible). Each snapshot fact is reconciled with its source:
`fact_card_statement` with `cleansed.bills` (minus the re-issued twins it drops), `fact_fatura_mes`
with `fact_card_statement` (its closed rows) and with `fact_transaction` (its open rows: one per account
with unbilled charges, worth their sum, df-ahua.4.12), `fact_balance_snapshot` with `raw.accounts`, `fact_investment_position`
with the mapped holdings. Each of them checks its columns, that amounts and dates are typed
(impossible), and the values readers use: a null amount, a negative `current_value` or a due date
more than a year away is suspicious; a `snapshot_date` after the run day is impossible.
`dim_investment` checks its columns and that `holding_uuid` is set and unique (impossible); a holding
of an item with no bank/credit account, which enters under the institution `unknown`, is suspicious,
so the owner sees it among the pending notices (DataForge df-jppv.7).

Job wiring: when a run is `failed` is the engine's rule (`dataforge/engine.py::run_status`, df-h864;
`docs/subsystems/engine.md`, "Outcome rule").
In `finance_daily`, `finance_demo` and `refazer` the `job_failed` error task is what fails the run: a
failed check task (`conferencia_saldo`, `lancamentos_suspeitos`, `transform_extrato`, `extrato`, `veredito_suspeitos`,
`conferencia_fatura`) is taken over by a dependent whose edge accepts `failed` and that runs anyway (`data_warnings`,
`transform`, `extrato`, `veredito_suspeitos`, `conferencia_fatura`; their `depends_on` in `jobs/finance_daily/job.yaml`),
so without it the run would end `success` (the comment over `job_failed`).
A suspicious finding does not fail the run: `alert_warnings` takes the failure of `data_warnings`
over once the notice is written, and fails the run if it cannot write it (DataForge df-vlfl, df-hsey).
The notices file and each task's retry: [validation](../../../../docs/caixas/casa.pipeline.validation.md).
The job-level `retry:` of `finance_daily` does not reach its tasks (DataForge df-a16k):
a task without its own gets the engine default, 3 attempts 30 s apart. `alert_failure`, the last
task, leaves the notice of a failed run in `data/avisos/pendentes.jsonl` (the tasks that failed and the
run day) and clears it on a run where nothing failed (DataForge df-ahua.3.2). On such a run it also
records when the run ended, in `data/avisos/ultima_rodada_boa.json` (DataForge df-8x0m.23.69): the
finance screen says how old the data is, the only sign of a run that never started.

Data mutation (DataForge df-ahua.4) tests the checks themselves: `tests/data_mutator.py` corrupts a
small valid dataset per boundary in named ways (null, duplicate key, flipped sign, broken encoding,
shifted date, empty input, missing column, a field gone from today's fetch, a repeated or cut
partition...), and `tests/test_data_mutation.py` records, for every pair, the rule that fires, why
it is tolerated, or the bead of the hole (a strict xfail). The 90 holes it first found are closed
(df-ahua.4.1 to 4.11); a new one lands as a strict xfail naming its bead.
`tests/test_data_mutation_e2e.py` runs the same corruptions through `raw2cleansed.py` as a subprocess.

## Conventions & Gotchas

- `scripts/functions/functions.py` is loaded by `exec()` at the top of each script, not imported as a
  module; what that implies: [functions](../../../../docs/caixas/casa.pipeline.functions.md). Every value
  reaches raw as text and is typed in cleansed ([landing](../../../../docs/caixas/casa.pipeline.landing.md)).
- The pipeline's artifacts live under `data/` (gitignored).
- DataForge's databases: which file holds the task rows (`execucoes`) and the run rows (`job_runs`) of
  `dataforge run`, `scheduled-run` and the API, which `execucoes` reads too, is
  `docs/subsystems/db.md`, "Where the rows live" (DataForge df-ahua.16.14). Every file gets all
  three tables (`dataforge/db.py::init_db` → `::_create_schema`), so `job_runs` of the workspace file
  stays empty.

## Target

GetFinance moves into ninho's finance module, `ninho/financas` (df-8x0m.23.14); the decided design
is `docs/architecture-v2/README.md`.
