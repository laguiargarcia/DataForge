---
topic: Reading contract (the tables the pipeline publishes for the server to read)
read_when: Adding, renaming or changing a table or column a screen reads; changing how the server reads the lake; adding a per-person view of the data
related_issues: [df-8x0m.23.4, df-8x0m.23.6, df-8x0m.23]
code:
  - ninho/financas/leitura.py
status: pronto
---

# Reading contract: lake → house server

A starting plan, not a frozen spec (see `README.md`). Today the Finanças screens ask DataForge's
generic route for whole tables of the curated layer (`/api/workspaces/<ws>/tables/<table>`):
`fact_transaction_classified`, `report_saude`, `report_saude_categoria`, `report_cartao`,
`report_investimentos`, `report_liquidity`, `conferencia_saldo`, `lancamentos_suspeitos`. The
Finanças backend also reads curated tables straight from the Delta files: `fact_transaction`,
`fact_transaction_classified`, `edicao_aplicada` (the edits version the pipeline last used),
`conferencia_saldo`, `dim_account`, `extrato`, `extrato_saldos`, `extrato_arquivos`
(every call of `workspaces/GetFinance/apps/financas/backend/main.py::_curated`). It also reads one internal table,
`cleansed.accounts` (`workspaces/GetFinance/apps/financas/backend/main.py::_guardar_extrato`), against the "never an internal table" rule below; that read
ends when the backend leaves (df-8x0m.23.19; `arquitetura/alvo.c4::financasAlvo->lagoAlvo`). No schema is declared anywhere: a renamed column is found when a screen breaks.

Format, today and in the target (Lucas, 2026-11-30, df-sgo8): raw is Parquet, one partition per
UTC fetch day; cleansed and curated are Delta Lake tables, rebuilt from raw, except
`fact_investment_position`, which accumulates one snapshot per day; no code rebuilds it, though
the raw daily `investments` partitions hold it (df-0xtw).

## What crosses

- **Published tables.** The pipeline publishes a named list of tables for the server. The list
  starts as every table the screens and the backend read today (the two lists above). Any other table of the lake is internal and may
  change freely.
- **A declared schema.** Each published table has its columns and types written in one place, in
  the finance module.
- **Domain routes.** The server reads the published tables, read-only, and answers the screens
  through routes that say what they mean ("transactions of this month"), not by handing over a
  whole table by name.

## Routes of the house server

- `GET /api/financas/conferencia` hands out `conferencia_saldo` and `lancamentos_suspeitos` whole (the
  columns the screen reads, listed in `leitura.py` as `COLUNAS_CONFERENCIA` and `COLUNAS_SUSPEITOS`; a date or an
  instant as ISO text; an instant keeps its UTC offset, never converted to another zone), each null when the pipeline has not published
  it. Not filtered by person yet (df-8x0m.23.6.8.8). The explanations come from the app database, not the lake.
  The interval an explanation covers is read from `conferencia_saldo` on the write (`ninho/financas/leitura.py::intervalo`).

## Owners

- The pipeline is the only writer of the lake and owns the published list and its schema.
- The server only reads. It never writes to the lake and never reads an internal table.
- A schema change is made in the declaration, the pipeline and the server's route in the same change.

## Check

- Each job that writes a published table (the daily job, "apply" and the statement job `extrato`)
  ends with a task that
  compares the tables with their declared schema and fails the run when they differ.
- A test of the server reads every published table of the synthetic run through its routes.
- A quality-gate rule, still to be written, refuses a server route that reads a table outside the
  published list.

**Covered by (walking skeleton, df-8x0m.23.13.6, 2026-11-24).** Read so far:
`fact_transaction_classified`, by `GET /api/financas/transacoes?mes=AAAA-MM`, `GET /api/financas/meses` and the cash lines of the summary; `report_saude`, `report_saude_categoria`, `report_liquidity` (`caixa_saldo`), `report_investimentos` (`posicao`) and `report_cartao` (`proxima_fatura`), by `GET /api/financas/resumo?mes=AAAA-MM` (df-8x0m.23.19.2; the phone's summary needs all five, as the PC's does: totals, by category, and the three single figures); plus
`edicao_aplicada` for the version applied; `conferencia_saldo` and `lancamentos_suspeitos`, by `GET /api/financas/conferencia` (df-8x0m.23.19.6). Tests in `tests/ninho/test_leitura.py` unless said otherwise:

- the server reads the table of the synthetic run through its route: `test_transacoes_do_mes_com_a_senha`,
  `test_transacoes_vem_da_mais_recente_para_a_mais_antiga`, `test_mes_sem_transacao_devolve_lista_vazia`,
  `test_sem_a_tabela_publicada_responde_503`; the months that exist: `test_meses_sao_os_que_existem_do_mais_recente_ao_mais_antigo`; with the server as a process over HTTP,
  `tests/ninho/test_esqueleto.py`.
- the summary of a month: `test_resumo_do_mes_confere_com_a_conta_feita_a_mao` (fake rows, hand arithmetic), `test_resumo_de_mes_sem_dados_responde_vazio`, `test_resumo_sem_uma_tabela_publicada_responde_503_nomeando_a_tabela` (each of the six tables), `test_resumo_com_coluna_faltando_falha_a_leitura` (the error names the table), `test_resumo_empate_de_valor_segue_a_ordem_de_leitura_dos_nomes`.
- the server only reads: `test_a_leitura_nao_escreve_no_lago`.
- a column the route hands out that the pipeline stops writing fails the read, not a smaller answer
  (`COLUNAS` in `ninho/financas/leitura.py`); no test pins it by name yet.

Left for later: the declared schema and the task that checks it at the end of each job that writes
a published table (neither exists: there is no published list yet, only the one table the route
reads); a route, and its test, for every other table of the list; the gate rule.

## Left to the implementer

The format of the schema declaration, whether the server reads the Delta files directly or a copy
made for it, the routes and their shapes, caching.

## Decision

Lucas, 2026-11-23: the server only reads. Lucas, 2026-12-01: the product's data stops going
through DataForge's generic tables route, which is deleted (`engine-scope.md`, df-8x0m.23.63). Lucas, 2026-12-01: inside finances each person sees only
their own, with no "shared" (`people-and-visibility.md`). **Open:** where the owner's mark lives
(df-8x0m.23.6.8). Until it is built, every person who has the finance module sees everything; the
mark enters this contract when its place is decided.
