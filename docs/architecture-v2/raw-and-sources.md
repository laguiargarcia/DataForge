---
topic: Raw and sources contract (raw only grows; each source enters by its own path under three common rules)
read_when: Adding a data source to the finance pipeline (a bank file, a second aggregator); changing how a fetch or an upload writes raw; deciding whether a raw file may be rewritten or deleted
related_issues: [df-8x0m.23.10, df-8x0m.23, df-lxdb, df-vd2fg, df-fs58, df-5exw.1, df-8x0m.23.78]
code:
  - ninho/financas/pipeline/scripts/landing/landing2raw.py
  - ninho/financas/extratos.py
  - ninho/financas/pipeline/scripts/raw2cleansed/raw2cleansed_extrato.py
status: pronto
transversal: true
---

# Raw and sources contract: sources → lake

A starting plan, not a frozen spec (see `README.md`). Today Pluggy is the only aggregator: the
`fetch` task of `finance_daily` writes one Parquet partition per entity and UTC day
([landing](../caixas/casa.pipeline.landing.md)), and each later fetch of the
same day is a file of its own in that partition (df-8x0m.23.78; before it, the day's one file was rewritten
with every fetch in it, df-5exw.1). Pluggy can drop or change a transaction it delivered before, so what was fetched once
must not depend on Pluggy keeping it. The bank statement PDFs already enter by a path of their own
([Extratos em PDF](../caixas/casa.extratos.md)).

No aggregator for a person is independent of Pluggy (df-vd2fg: Belvo takes only a company e-mail;
Organizze has no bank id and exposes `pluggy_*` fields). So the second source is the bank's own file:
the closed card bill (PDF, OFX or CSV) and the account statement (OFX or CSV), reconciled against
Pluggy line by line (df-lxdb).

## What crosses

- **Rule 1, raw only grows.** Nothing fetched or received is lost: a new fetch or file adds to raw
  and never replaces, rewrites or deletes what is there (Pluggy: one file per fetch, df-8x0m.23.78).
- **Rule 2, each source enters by its own path.** Pluggy by the `fetch` task; a bank file by its own
  intake (an upload to the house server, like the statement PDFs, or a folder the pipeline reads),
  with its own parser per issuer and format. No source is pushed through another's path. All of them
  keep three common rules:
  - (a) **the original is kept and never overwritten**: the API's answer as fetched, the file as
    received (the same name sent twice is refused or stored beside, never over);
  - (b) **every row says which source it came from** (a `fonte` column: `pluggy`, `fatura_pdf`,
    `extrato_ofx`, ...) and, for a file, which file;
  - (c) **the cleansed table comes out in the same transaction shape**: date, amount, description,
    card or account, bill; so the check of df-lxdb compares source with source row by row.
- **What is a source, for the pipeline.** Anything that delivers transactions (or balances) of an
  account the house already knows, in a form the pipeline can keep whole (rule a) and turn into that
  shape (rule c). A source does not write cleansed or curated: the pipeline does.

## Owners

| What | Who writes | Who reads |
| --- | --- | --- |
| Raw of Pluggy (`raw/<entity>/...`) | the `fetch` task of the pipeline | raw2cleansed |
| A bank file as received | the house server (upload) or the owner by hand into the source's folder; never a pipeline script | the source's raw2cleansed task; the backup |
| Cleansed per source, in the transaction shape | the pipeline | the reconciliation (df-lxdb), curated |
| Which file was sent by whom | the house server, in the app database | the server |

## Check

- A test per source writes twice (the same fetch, the same file) and asserts that no earlier row or
  file is gone (rule 1, rule a).
- The cleansed table of each source is declared with the common transaction columns plus `fonte`,
  and a test checks every source's output against that one declaration (rules b and c), like the
  published schemas are checked in `published-tables.md`.
- The reconciliation of df-lxdb reports leftovers on both sides as findings; it never deletes or
  edits a row of either source.

## Left to the implementer

- The column names of the common shape and of `fonte`, and how a bill is named across sources.
- For each bank, which format comes first (OFX over CSV over PDF when the bank gives several,
  df-lxdb) and where its files land.
- Whether the statement PDFs (`cleansed.extrato`) move to the common shape now or with the first
  new source.

## Decision

Lucas, 2026-12-10: rule 1, "ok, isso mesmo"; rule 2, "ok": each source (Pluggy, bill PDF, statement
OFX/CSV) enters by its own path under the three common rules, replacing the first draft's "enters by
the same path as Pluggy". The second source is the bank's own file reconciled against Pluggy
(df-vd2fg, df-lxdb). Lucas, 2026-12-01 (`migration-order.md`): written after the repository walls
(df-8x0m.23.14), so it is built once and in its final place.
