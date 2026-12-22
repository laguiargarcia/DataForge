---
topic: "report"
read_when: "Working on the C4 box casaHoje.pipelineHoje.reportHoje, casaAlvo.pipelineAlvo.reportAlvo or the code it covers"
code:
  - ninho/financas/pipeline/scripts/report
  - ninho/financas/relatorio
status: pronto
---

# report

The `classify` and `report` tasks (in `finance_daily`, `finance_demo` and `refazer`) and the
demo's seed `seed_edicao`. Bare file names below are under `ninho/financas/pipeline/scripts/report/`. The
functions the `report` task calls are the package `ninho/financas/relatorio` (df-8x0m.23.14.4); the
[regras](casa.pipeline.regras.md) it imports are the package `ninho/financas/regras`.

| Task | Script | Reads | Writes `curated.` |
| --- | --- | --- | --- |
| `classify` | `classify.py` | `fact_transaction`, the edits (`ninho.db`) | `fact_transaction_classified`, `edicao_aplicada` |
| `report` | `report_curated.py` | eight curated tables (the reads at the top of `report_curated.py`) | the `report_*` tables (`report_curated.py::saidas`) |
| `seed_edicao` (demo only) | `carga_inicial_edicao.py` | `config/edicao/*.csv` (`donos.csv`: the owner of each synthetic account) | the edits (`ninho.db`) |

## What it does, and what not

- `classify` routes every live transaction to a category with the dictionary, the rules and the
  per-transaction corrections (the edits) of the owner of its account (`classify.py::classificada`,
  `functions.py::per_owner`; df-8x0m.23.6.8.5): the same description may fall in different categories for
  two people, and one person's correction never reaches another's transaction. A correction follows the group
  of its transaction (`curated.vivo_do_id`, `ninho/financas/regras/classificacao.py::no_vivo`, DataForge df-5exw.6):
  one made on a pending that a posted one replaced, or on the old id of a recreated account, applies to the live
  id; with corrections on two ids of a group, the live id's wins, else the one of the newer `primeira_coleta`, else
  the larger id. Until the first daily run writes `vivo_do_id`, each correction applies to its own id only. The
  screens and the rule-effect count of the server do not follow the group yet. A transaction of an account
  nobody owns gets nobody's edits (only the pipeline's tags and the side's default). It then records, per
  person, the edits version it used, never past the one `dim_accounts`, the run's first reader, read and wrote to
  `curated.edicao_lida` (`classify.py::aplicada`, df-cns.8, df-5exw.13), so the screen can say "edits not applied
  yet" to that person only ([edits](../architecture-v2/edits.md), "Edits per person").
  In the same read it takes the owner of each account (`ninho/financas/regras/itens.py::donos_das_contas`: the mark, else the
  person of the item `dim_account.pluggy_item_id` names, df-qrc49.5) and stamps it on every row as
  `pessoa`, null for an account nobody owns (`classify.py::fact`, df-8x0m.23.6.8.4): the version it records
  covers the owners it stamped, which an "apply" does not get from `fact_transaction`.
- `report` derives the app's numbers and lists with `ninho/financas/relatorio/report_lib.py`, `ninho/financas/relatorio/cartao_listas.py` and
  `ninho/financas/relatorio/saude.py`, every table rewritten whole (header of `report_curated.py`), per person: each function runs
  once per owner on that owner's rows and the result carries `pessoa` (`ninho/financas/relatorio/report_lib.py::por_pessoa`,
  df-8x0m.23.6.8.6); the rows of accounts nobody owns are a block of their own, `pessoa` null. What each
  input's owner is: [published-tables.md](../architecture-v2/published-tables.md), "The month's sums per person".
- It does not write the edits: `classify` opens the edits read-only ([regras](casa.pipeline.regras.md)).
  Only the seed writes, and only to empty tables (header of `carga_inicial_edicao.py`).

## Rules and invariants

- `report_investimentos_holdings` (df-jppv.4) has one row per holding of `dim_investment`: its name, institution,
  subtype, maturity, owner (`pessoa`, from `dim_investment`; null from a dim written before it, df-8x0m.23.6.8.13),
  latest snapshot and value, and `conta_no_investido`, whether it is in the `posicao` of the last
  month that has snapshots. The values of the rows that count add up to that `posicao`: both take the month's rows
  from `ninho/financas/relatorio/report_lib.py::_posicao_por_mes`, so the list of the Investimentos screen and the Investido
  cannot disagree (`tests/test_report_v3_propriedades.py::test_the_holdings_that_count_add_up_to_the_investido_of_the_last_month`).
  A holding that stopped arriving before that month, or was redeemed at maturity (df-dsy4), is listed with its last
  value and does not count.
- The cash of `report_liquidity` (`caixa_saldo`, `cash_disponivel`) counts a BANK balance the bank contradicts
  (negative, with no overdraft in use covering it) by the `saldo_calculado` of `conferencia_saldo`, and marks the
  month `caixa_corrigido` (`ninho/financas/relatorio/report_lib.py::_saldo_calculado`, df-27rx1). So `conferencia_saldo` runs
  before `report` in the three jobs; a snapshot the check has not seen (it failed) keeps the bank's balance. Any other
  balance whose interval is `em_aberto` or `nao_fecha` stays the bank's and marks the month `caixa_nao_fecha`: only
  a notice, since the balance or a late transaction may be the wrong side (df-19vnu).
- One classified row per live transaction (not netted), none lost or repeated: two `validate()`
  calls before the write (`classify.py`, df-ahua.22).
- `edicao_aplicada` is written after the classification, so a failed classify keeps the old version
  and the screen keeps warning (its comment in `classify.py`). One row per person who owns an account or
  has a version; the table of before people (one number) is replaced whole (`write_delta_overwrite`).
- The seed runs only in `finance_demo`, after `fetch`, so it does not run where the demo's fetch
  refused (the comment over `seed_edicao` in `jobs/finance_demo/job.yaml`); it never runs in prod.

## How to run and test

- After an edit in the ninho Finanças screen, "Aplicar" runs `refazer`, the daily job without the fetch (`jobs/refazer/job.yaml`, df-5exw.13): every table is
  rebuilt from the cleansed layer, with no Pluggy call.
- Tests: `tests/test_classify_script.py`, `tests/test_report_curated_script.py`,
  `tests/test_report_v3.py`, `tests/test_report_v3_propriedades.py`, `tests/test_report_paridade.py`,
  `tests/test_cartao_listas.py`, `tests/test_saude.py`, `tests/test_report_build.py`.
- `report_*` tables are read by the Finanças screens: after a change, check them served by prod
  (CLAUDE.md, df-p0pu).

## Known traps

- A change to a task must be made in `finance_daily` and `finance_demo` alike;
  `tests/test_finance_demo.py` keeps them equal (header of `jobs/finance_demo/job.yaml`).
- The seed resolves relative CSV paths from the workspace root, not the caller's directory
  (`carga_inicial_edicao.py::_caminho`).
- `classify` fails when the app database is missing or nobody has a category: `exigir_categorias`
  raises `RuntimeError` (`ninho/financas/regras/edicao.py::exigir_categorias`; a person with no category yet is fine), and `report` and the
  balance check after it are skipped, so the run fails (through `job_failed`,
  `jobs/finance_daily/job.yaml`). The seed never runs in prod, so a prod
  workspace without its `ninho.db` (a new machine, restored without it) fails every daily run.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| DataForge tasks → report: launches `classify`, `report`, the seed | [engine-interface.md](../architecture-v2/engine-interface.md) |
| report → functions: `exec` | [scripts-conventions.md](../scripts-conventions.md) |
| report → regras: imports `classificacao`, `edicao` | [edits.md](../architecture-v2/edits.md), "The rules" |
| report → ninho.db: reads (classify), seeds (demo) | [edits.md](../architecture-v2/edits.md) |
| report → lake: reads and rewrites curated | [published-tables.md](../architecture-v2/published-tables.md) |
| report → achados: `validate()` in `classify.py` | [achados](casa.pipeline.achados.md) |
| report → arquivosWorkspace: the seed reads the `config/edicao` CSVs (demo only) | none written ([arquivosWorkspace](casa.pipeline.arquivosWorkspace.md)) |

## Target

`reportAlvo`: the seed leaves the pipeline, which only reads the app database (df-8x0m.23.77,
[edits.md](../architecture-v2/edits.md) "What crosses"). Not built yet.
