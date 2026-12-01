---
topic: "report"
read_when: "Working on the C4 box casaHoje.pipelineHoje.reportHoje, casaAlvo.pipelineAlvo.reportAlvo or the code it covers"
code:
  - workspaces/GetFinance/scripts/report
status: pronto
---

# report

The `classify` and `report` tasks (in `finance_daily`, `finance_demo` and `reclassificar`) and the
demo's seed `seed_edicao`. Paths below are under `workspaces/GetFinance/scripts/report/`. The folder
holds two other boxes too: [regras](casa.pipeline.regras.md) (`classificacao.py`, `edicao.py`) and
[conferencias](casa.pipeline.conferencias.md) (the check rules).

| Task | Script | Reads | Writes `curated.` |
| --- | --- | --- | --- |
| `classify` | `classify.py` | `fact_transaction`, `edicao.db` | `fact_transaction_classified`, `edicao_aplicada` |
| `report` | `report_curated.py` | six curated tables (`:24-29`) | `report_saude`, `report_saude_categoria`, `report_parcelas`, `report_fatura_itens`, `report_liquidity`, `report_cartao`, `report_investimentos` (`:41-51`) |
| `seed_edicao` (demo only) | `carga_inicial_edicao.py` | `config/edicao/*.csv` | `edicao.db` |

## What it does, and what not

- `classify` routes every live transaction to a category with the dictionary, the rules and the
  per-transaction corrections of `edicao.db` (`classify.py:24-30`), then records the edits version
  it used (`:37-41`, df-cns.8) so the screen can say "edits not applied yet".
- `report` derives the app's numbers and lists with `report_lib.py`, `cartao_listas.py` and
  `saude.py`, every table rewritten whole (`report_curated.py:2`, `:50-51`).
- It does not write the edits: `classify` opens `edicao.db` read-only (`abrir_leitura`,
  `edicao.py:78`). Only the seed writes, and only to empty tables (`carga_inicial_edicao.py:1-3`).

## Rules and invariants

- One classified row per live transaction (not netted), none lost or repeated: two `validate()`
  calls before the write (`classify.py:31-35`, df-ahua.22).
- `edicao_aplicada` is written after the classification, so a failed classify keeps the old version
  and the screen keeps warning (`classify.py:37`).
- The seed runs only in `finance_demo`, after `fetch`, so it does not run where the demo's fetch
  refused (`jobs/finance_demo/job.yaml:157-165`); it never runs in prod.

## How to run and test

- After an edit in the Finanças app, "Aplicar" runs `reclassificar` (classify, report, the balance check and
  the suspects, `jobs/reclassificar/job.yaml`), with no Pluggy call.
- Tests: `tests/test_classify_script.py`, `tests/test_report_curated_script.py`,
  `tests/test_report_v3.py`, `tests/test_report_v3_propriedades.py`, `tests/test_report_paridade.py`,
  `tests/test_cartao_listas.py`, `tests/test_saude.py`, `tests/test_report_build.py`.
- `report_*` tables are read by the Finanças screens: after a change, check them served by prod
  (CLAUDE.md, df-p0pu).

## Known traps

- A change to a task must be made in `finance_daily` and `finance_demo` alike;
  `tests/test_finance_demo.py` keeps them equal (`jobs/finance_demo/job.yaml:4-6`).
- The seed resolves relative CSV paths from the workspace root, not the caller's directory
  (`carga_inicial_edicao.py:24-27`).
- `classify` fails when `edicao.db` is missing or its `categorias` table is empty: `ler_tabelas`
  raises `RuntimeError` (`edicao.py:123-131`, called at `classify.py:24-25`), and `report` and the
  balance check after it are skipped, so the run fails (through `job_failed`,
  `jobs/finance_daily/job.yaml:328`). The seed never runs in prod, so a prod
  workspace without its `edicao.db` (a new machine, `data/` restored without it) fails every daily run.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| DataForge tasks → report: launches `classify`, `report`, the seed | [engine-interface.md](../architecture-v2/engine-interface.md) |
| report → functions: `exec` | [scripts-conventions.md](../scripts-conventions.md) |
| report → regras: imports `classificacao`, `edicao` | [edits.md](../architecture-v2/edits.md), "The rules" |
| report → edicao.db: reads (classify), seeds (demo) | [edits.md](../architecture-v2/edits.md) |
| report → lake: reads and rewrites curated | [published-tables.md](../architecture-v2/published-tables.md) |
| report → achados: `validate()` in `classify.py` | [achados](casa.pipeline.achados.md) |
| report → arquivosWorkspace: the seed reads the `config/edicao` CSVs (demo only) | none written ([arquivosWorkspace](casa.pipeline.arquivosWorkspace.md)) |

## Target

`reportAlvo`: the seed leaves the pipeline, which only reads the app database (df-8x0m.23.14,
[edits.md](../architecture-v2/edits.md) "What crosses"). Not built yet.
