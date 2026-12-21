---
topic: Reading contract (the tables the pipeline publishes for the server to read)
read_when: Adding, renaming or changing a table or column a screen reads; changing how the server reads the lake; adding a per-person view of the data
related_issues: [df-8x0m.23.4, df-8x0m.23.6, df-8x0m.23]
code:
  - ninho/financas/leitura.py
  - ninho/financas/publicadas/__init__.py
  - ninho/financas/pipeline/scripts/validation/conferir_publicadas.py
status: pronto
---

# Reading contract: lake → house server

A starting plan, not a frozen spec (see `README.md`). Until df-8x0m.23.61 the PC Finanças screens asked DataForge's
generic route for whole tables of the curated layer (`/api/workspaces/<ws>/tables/<table>`):
`fact_transaction_classified`, `report_saude`, `report_saude_categoria`, `report_cartao`,
`report_investimentos`, `report_liquidity`, `conferencia_saldo`, `lancamentos_suspeitos`.

`report_investimentos_holdings` (df-jppv.4, 2026-12-02) is published for the Investimentos screen of ninho and read by
`GET /api/financas/investimentos` (df-jppv.5): one row per holding, columns `holding_uuid`, `name`, `institution`, `subtype`,
`due_date`, `snapshot_date`, `current_value`, `conta_no_investido`, `pessoa`.

Format, today and in the target (Lucas, 2026-11-30, df-sgo8): raw is Parquet, one partition per
UTC fetch day; cleansed and curated are Delta Lake tables, rebuilt from raw, except
`fact_investment_position`, which accumulates one snapshot per day; no code rebuilds it, though
the raw daily `investments` partitions hold it (df-0xtw).

## The owner of each row (`pessoa`)

Since df-8x0m.23.6.8.4 the tables per account or per transaction carry a column `pessoa` (text): the id
of the ninho person who owns the row's account, or null for an account without an owner. Rows without
an owner are written like the others: nothing is dropped. The decision is in
[people-and-visibility.md](people-and-visibility.md), "Finances per person".

| Table | Where its `pessoa` comes from |
| --- | --- |
| `dim_account` | the admin's mark in `contas_donos` of the app database; without one, the person who connected the item that brought the account (`financas_itens`, by the row's `pluggy_item_id`; df-qrc49.5). `cleansed2curated_accounts.py`, through `ninho/financas/regras/itens.py::donos_das_contas` |
| `fact_transaction_classified` | the same rule as `dim_account`, read with the edits version it records as applied (`classify.py`); each row is classified with its owner's edits (df-8x0m.23.6.8.5) |
| `edicao_aplicada` | one row per person who owns an account or has an edits version, never past the version the run's first reader of the edits read (`curated.edicao_lida`, internal; `classify.py::aplicada`; df-8x0m.23.6.8.5, df-5exw.13) |
| `conferencia_saldo`, `lancamentos_suspeitos`, `extrato`, `extrato_saldos`, `extrato_arquivos` | `dim_account`, by `account_uuid` |
| `dim_investment`, `fact_investment_position`, `report_investimentos_holdings` | the holding's bank connection (item): the one owner of all the item's accounts in `dim_account`, null when an account of the item has no owner, the item has accounts of two people, or none at all (df-8x0m.23.6.8.13) |
| `report_saude`, `report_saude_categoria`, `report_cartao`, `report_liquidity`, `report_investimentos` (and the internal `report_parcelas`, `report_fatura_itens`) | the person whose rows the row sums (df-8x0m.23.6.8.6): below, "The month's sums per person" |

`fact_transaction`, published too (the server reads it whole, `ninho/financas/leitura.py::fatos`), carries it
from `dim_account`; the declared schema (below, "What crosses") lists `pessoa` as `String` in the twelve of them
that are published (all but the three `extrato*` and the two investment tables of the lake), in the position the
pipeline writes it. The helpers are `ninho/financas/pipeline/scripts/functions/functions.py::with_owner`,
`::account_owners` and, for the investments, `::item_owners`. `dim_investment` stamps the owner
(`cleansed2curated_investments.py`); `fact_investment_position` and `report_investimentos_holdings` take it from
`dim_investment` by `holding_uuid`. `fact_investment_position` accumulates (df-0xtw), so each daily run also sets
the holding's owner of today on the snapshots of past days (`functions.py::update_delta_columns`), writing only the
rows whose owner changes, so a day without a change leaves the files of past days untouched; a table written
before the column gains it there, its old rows rewritten once with every other value kept; a holding `dim_investment` no longer has keeps the owner its rows had, null on a
table from before the column. An "apply"
(`refazer`, the daily job without the fetch; df-5exw.13) rebuilds every table from the cleansed layer, so an owner
marked in the app reaches every table above, `fact_investment_position` and the pairing of the two legs of a card
payment in `fact_transaction` (its `etl_tag`, made within one owner: `cleansed2curated.py`, df-8x0m.23.6.8.7)
included. The server answers
each person her rows (below, "Routes of the house server"; df-8x0m.23.6.8.8).

### The month's sums per person

Each `report_*` above has `pessoa` in its key (df-8x0m.23.6.8.6): `report_saude`, `report_cartao`,
`report_liquidity` and `report_investimentos` one row per (`anomes_key`, `pessoa`), `report_saude_categoria`
one per (`anomes_key`, `grupo`, `categoria`, `pessoa`), and the two lists of the last month one block per
person. Each person's rows are what the report computed before for everyone, over that person's rows only
(`ninho/financas/relatorio/report_lib.py::por_pessoa`, called by `report_curated.py`): the Saúde and the bill items over
the rows of `fact_transaction_classified` with her `pessoa`; balances, bills and transactions with the owner
`dim_account` gives their account (`report_curated.py::donos`, so after an apply they follow the new owner
even while `fact_transaction` still has the old one); the position with the `pessoa` of
`fact_investment_position`. The rows of an account nobody owns, and of a holding with no owner, are in no
person's sums: they form their own rows, with `pessoa` null, which the admin sees. So nothing is dropped: the
rows of a month added up give the number of before, for every column that is a plain sum. Three are not:
`proxima_fatura` (and the bill items) is each person's first bill with something pending, which can be a
different month for two people; `patrimonio` is null in a month when that person's position is unknown (a person with no holding at all
has a known position, zero: `posicao` 0 and `patrimonio` cash minus card, df-8x0m.23.6.8.28); and
the lists are of each person's own last card month. With one owner every table is the one of before, plus
`pessoa` (`ninho/financas/pipeline/tests/test_report_curated_script.py`).

## What crosses

- **Published tables.** The pipeline publishes a named list of tables for the server. The list
  starts as every table the screens and the backend read today (the two lists above). Any other table of the lake is internal and may
  change freely.
- **A declared schema.** Each published table has its columns and types written in one place, in
  the finance module: `ninho/financas/publicadas/__init__.py::PUBLICADAS` (df-8x0m.23.45.1),
  which names the list too. `publicadas.conferir(curated)` gives one line per difference (a table
  missing, a column more or less, a type changed); column order does not count. The list:
  `fact_transaction`, `fact_transaction_classified`, `dim_account`, `edicao_aplicada`, `report_saude`,
  `report_saude_categoria`, `report_cartao`, `report_investimentos`, `report_investimentos_holdings`,
  `report_liquidity`, `conferencia_saldo`, `lancamentos_suspeitos`, `dim_item`.
- **`dim_item`** (df-qrc49.7): each bank connection (Pluggy item) as the latest fetch saw it, for the Bancos
  screen. Its key is `item`, the item's number in the app's items table, never its Pluggy id; `status` is what Pluggy
  said (`NOT_FOUND`, ours, when it no longer has the item), `last_updated_at` when it last brought data, `fetched_at` the fetch's instant, and `stale` the pipeline's
  own rule for "brought nothing for more than 7 days" (`scripts/functions/functions.py::stale_item`, the one the
  data notice uses). It has no `pessoa`: whose a connection is lives in the app database. `transform_accounts` keeps
  the latest fetch of `raw/items` as `cleansed.items` and `dim_accounts` publishes it; a connection made after
  the latest fetch is not in it.
- **Domain routes.** The server reads the published tables, read-only, and answers the screens
  through routes that say what they mean ("transactions of this month"), not by handing over a
  whole table by name.

## Routes of the house server

- **Per person** (df-8x0m.23.6.8.8). Every read of rows filters on `pessoa` inside the Delta scan
  (`ninho/financas/leitura.py::_de`): a person receives only the rows whose `pessoa` is her id, in
  `GET /api/financas/transacoes`, `/meses`, `/resumo` (each `report_*` has one row of hers per month, so
  the summary's figures are hers alone), `/conferencia` and `/investimentos`; `/edicoes` reads her
  row of `edicao_aplicada`. `?pessoa=<id>` on these six is for the admin only (`ninho/financas/rotas.py::_de_quem`):
  he receives that person's answer, byte for byte the one she receives (404 for an id nobody has);
  `?pessoa=sem-dono` gives him the rows with `pessoa` null, of the accounts and holdings nobody owns
  (`/edicoes` answers 422 there: those rows have no edits). Anyone else asking for another person's is 403;
  asking for one's own id is the same as not asking. Without the parameter the admin too receives his
  own rows only. The writes are always of the person logged in and only on her rows: correcting
  another person's transaction is 404 (`leitura.py::existe`), explaining an interval of another
  person's account 422 "intervalo não encontrado" (`::intervalo`), naming another person's holding
  404 (`::holdings_ativos`), splitting another person's expense 404 (`::valor`), and a rule's effect counts only her `fact_transaction` (`::fatos`).
  The bank connections (`GET /api/financas/bancos`) are hers by the app database's items table, not by `pessoa`: the
  route reads `dim_item` and the accounts of `dim_account` whole (`leitura.py::itens_coletados`, `::contas_por_item`) and keeps those of
  her items, every item for the admin; stopping or disconnecting another person's is 404, the admin's too (df-qrc49.7).
  A write (and `GET /api/financas/extratos`, her list of uploads) carrying `?pessoa=` of anyone else is 403,
  the admin's too (`rotas.py::_propria`): it never lands on the person logged in in silence.
  The statement upload (`POST /api/financas/extratos`) is per person too: the PDF's account must be one of hers
  in `dim_account`, or for the admin one nobody owns; the account of `cleansed.accounts` is found in `dim_account`
  by `pluggy_account_id`, not `account_uuid` (`leitura.py::donos_pelo_id_pluggy`). Another person's account is
  not counted at all, so the refusal is the one of an account that matches nothing (422 "casam com 0 contas"),
  never the 409 of a period or a file already sent (`ninho/financas/extratos.py::_conta`). An id `dim_account`
  does not have (the connector made the account again under a new id, before the next run) is nobody's to send
  for, the admin's neither: its owner is unknown. Without `dim_account`, or without its `pessoa` or
  `pluggy_account_id`, no upload is accepted (503, it fails closed). The owner checked is the one of the last
  run that wrote `dim_account` (the daily job or an apply), not a mark made after it.
  One read crosses people on purpose: `GET /api/financas/divisoes` reads the payer's rows of the splits the person
  is in, and hands the other person only date, description, value, her part and who paid (`leitura.py::divididas`;
  `people-and-visibility.md`, "The first finance data both people see").
  Not per person: `GET /api/financas/avisos` (the pipeline's notices about its run), `POST /aplicar`,
  `POST /extratos/job` and the run states (one job of the house runs over everyone's rows), and
  `GET /api/admin/contas` (the admin's list of every account).
  The owner a route checks is the `pessoa` of the published row, so it follows a new mark only after the apply:
  between the admin changing an account's owner and the apply, the old owner still reads and edits that account
  (edits that then stay inert, since the pipeline applies each person's edits only to her rows). The apply
  runs `fact_investment_position` too (df-5exw.13, was df-8x0m.23.6.8.22): `/investimentos` and the summary's
  `investido` move to the new owner together (`tests/ninho/test_donos.py::test_depois_do_aplicar_a_posicao_dos_investimentos_e_do_dono_novo`). With one owner of everything, as in prod
  in 2026-12, each answer is the one from before the filter
  (`tests/ninho/test_por_pessoa.py::test_com_um_dono_so_cada_rota_responde_o_mesmo_que_a_leitura_sem_filtro`).
- `GET /api/financas/conferencia` hands out `conferencia_saldo` and `lancamentos_suspeitos` whole (the
  columns the screen reads, listed in `leitura.py` as `COLUNAS_CONFERENCIA` and `COLUNAS_SUSPEITOS`; a date or an
  instant as ISO text; an instant keeps its UTC offset, never converted to another zone), each null when the pipeline has not published
  it, only the rows of the person asked (above). The explanations come from the app database, not the lake.
  The interval an explanation covers is read from `conferencia_saldo` on the write (`ninho/financas/leitura.py::intervalo`).

## Owners

- The pipeline is the only writer of the lake and owns the published list and its schema.
- The server only reads. It never writes to the lake and never reads an internal table.
- Both find the lake in the workspace's state folder: the pipeline in `DATAFORGE_WORKSPACE_STATE`,
  the server in `NINHO_FINANCAS_ESTADO`; unset, the workspace folder (`ninho/financas/pastas.py`).
- A schema change is made in the declaration, the pipeline and the server's route in the same change.

## Check

- Each job that writes a published table (the daily job, its demo and "apply") ends with a task,
  `conferir_publicadas` (df-8x0m.23.45.2), that compares the tables the job rebuilds with their
  declared schema and fails the run when they differ, naming table and column. "Apply" leaves out
  `fact_transaction`, which only the daily job writes. The task opens only the tables it checks, and
  a table whose log cannot be read (a write cut in the middle, or a file Windows holds locked for an
  instant) is one line like any other difference; it is tried three times, 10 s apart, so a passing
  lock does not fail an apply (df-8x0m.23.45.5).
- A test of the server reads every published table of the synthetic run through its routes:
  `tests/ninho/test_publicadas.py::test_cada_tabela_publicada_e_lida_por_uma_rota` (fact_transaction
  through the effect of a new rule, `POST /api/financas/regras`; edicao_aplicada through `GET /api/financas/edicoes`).
- The quality gate refuses a server read of a table outside the published list (rule DF006,
  `docs/quality-gate.md`; df-8x0m.23.45.3): in `ninho/` the lake is read only in
  `ninho/financas/leitura.py::_ler`, each call naming a table constant of that module whose value is a key of
  `PUBLICADAS`, in `data/curated`. One known exception, suppressed on its line: `leitura.py::contas`
  reads `cleansed/accounts` for the statement upload until df-br03u publishes what it needs.

**Covered by (walking skeleton, df-8x0m.23.13.6, 2026-11-24).** Read so far:
`fact_transaction_classified`, by `GET /api/financas/transacoes` (over all months, df-65be2), `GET /api/financas/meses` and the cash lines of the summary; `report_saude`, `report_saude_categoria`, `report_liquidity` (`caixa_saldo`, and `caixa_corrigido`: whether it counts a balance the bank contradicted by its calculated one, df-27rx1; `caixa_nao_fecha`: whether a balance it counts does not close with its transactions, df-19vnu), `report_investimentos` (`posicao`) and `report_cartao` (`proxima_fatura`), by `GET /api/financas/resumo?mes=AAAA-MM` (df-8x0m.23.19.2; the phone's summary needs all five, as the PC's does: totals, by category, and the three single figures); plus
the command `python -m ninho financas triagem <nome>` (df-8ghce.4) is its own reader: `fact_transaction_classified` (`id`, `date`, `description_normalized`, `amount_signed`, `subcategoria` of the person, over all months, `leitura.py::para_triagem`) and `lancamentos_suspeitos` (`transaction_id`; a table not published refuses the command); `edicao_aplicada` for the version applied, the row of the person asking (`leitura.py::versao_aplicada`; a table still in the shape from before people counts for everyone until the next run); `conferencia_saldo` and `lancamentos_suspeitos`, by `GET /api/financas/conferencia` (df-8x0m.23.19.6); `dim_account` (`account_uuid`, `name`, `institution`, `type`, and `pessoa` for `pendente`), by `GET /api/admin/contas` (df-8x0m.23.6.8.3; `tests/ninho/test_donos.py`), and its `account_uuid` and `institution` as the `banco` of each transaction of `GET /api/financas/transacoes` (`leitura.py::transacoes`, df-65be2). Tests in `tests/ninho/test_leitura.py` unless said otherwise:

- the server reads the table of the synthetic run through its route: `test_transacoes_de_todos_os_meses_com_sessao`,
  `test_cada_transacao_traz_o_banco_da_conta_dela`, `test_conta_que_o_dim_account_nao_tem_vem_sem_banco`,
  `test_transacoes_vem_da_mais_recente_para_a_mais_antiga`, `test_sem_a_tabela_publicada_responde_503`,
  `test_transacoes_sem_uma_tabela_publicada_responde_503_nomeando_a_tabela`; the months that exist: `test_meses_sao_os_que_existem_do_mais_recente_ao_mais_antigo`; with the server as a process over HTTP,
  `tests/ninho/test_esqueleto.py`.
- the summary of a month: `test_resumo_do_mes_confere_com_a_conta_feita_a_mao` (fake rows, hand arithmetic), `test_resumo_de_mes_sem_dados_responde_vazio`, `test_resumo_sem_uma_tabela_publicada_responde_503_nomeando_a_tabela` (each of the six tables), `test_resumo_com_coluna_faltando_falha_a_leitura` (the error names the table), `test_resumo_empate_de_valor_segue_a_ordem_de_leitura_dos_nomes`.
- the server only reads: `test_a_leitura_nao_escreve_no_lago`.
- per person, in `tests/ninho/test_por_pessoa.py`: on lakes where beto and nobody have copies of ana's rows with
  other ids and amounts, each person's answer on every reading route is byte-equal with and without the others' rows,
  `?pessoa=` of another is 403 to a person who is not the admin, the admin receives the asked person's answer and,
  with `sem-dono`, only nobody's rows; correcting, explaining or naming another person's row is refused; with one
  owner each answer equals the read without the filter.
- a column the route hands out that the pipeline stops writing fails the read, not a smaller answer
  (`COLUNAS` in `ninho/financas/leitura.py`); each (table, column) of `leitura.py`'s constants is declared in
  `PUBLICADAS`: `tests/ninho/test_publicadas.py::test_cada_coluna_que_a_leitura_nomeia_esta_declarada_em_publicadas`,
  which names the table and the column.

The check at the end of each job: `ninho/financas/pipeline/tests/test_conferir_publicadas.py` (a column
more or less fails the task and the run, naming table and column) and
`test_job_wiring.py::test_each_job_that_writes_a_published_table_checks_exactly_those_after_the_last_writer`.

## Left to the implementer

Whether the server reads the Delta files directly or a copy
made for it, the routes and their shapes, caching.

## Decision

Lucas, 2026-11-23: the server only reads. Lucas, 2026-12-01: the product's data stops going
through DataForge's generic tables route, which is deleted (`engine-scope.md`, df-8x0m.23.63). Lucas, 2026-12-01: inside finances each person sees only
their own, with no "shared" (`people-and-visibility.md`). Lucas, 2026-12-01 (df-8x0m.23.6.8): the
owner's mark is per account, in the edits database, and the pipeline stamps it as the column `pessoa`
(above), and the routes answer each person her own rows, the admin any person's and nobody's on asking
(df-8x0m.23.6.8.8).
