---
topic: "functions"
read_when: "Working on the C4 box casaHoje.pipelineHoje.functionsHoje or the code it covers"
code:
  - workspaces/GetFinance/scripts/functions
status: pronto
---

# functions

`scripts/functions/functions.py`: the library every task loads with
`exec((Path(__file__).parent.parent / "functions" / "functions.py").read_text(...))`
(`scripts/backup/backup_dados.py:15`), so its names land in the script's globals. It is not a module
and nothing imports it.

## What it holds

| Part | Where |
| --- | --- |
| Pluggy HTTP client, credentials from `.env` (`load_dotenv` at load) | `functions.py:17-185` |
| workspace root and connections | `_workspace_root`, `_connection_config`, `_connection_root` (`:188-212`) |
| raw write (one parquet per entity and ingestion day, all text) | `write_parquet_partition` (`:218`) |
| transform rules: latest row per id, ids gone from the latest fetch (df-75ol), the bill kept per statement (df-hog) | `latest_by_key`, `gone_from_latest_fetch`, `kept_bill_ids` (`:245-330`) |
| data checks: rules, `validate`, findings | `:333-555`, rule lists from `:577` |
| Delta helpers and the reprocess subprocess | `run_transform_subprocess` (`:986`), `delta_table_path` (`:996`) |

It does not hold business rules of classification or edits: those are [regras](casa.pipeline.regras.md).

## Rules and invariants

- The raw write is atomic: temp file, `fsync`, `os.replace` (`:236-242`; df-ahua.10.5).
- `validate` writes the check's findings file every time (an empty list when clean, so a fixed
  problem clears) and raises `DataValidationError` on any `impossible` finding (`:518-544`).
- Findings quote only ids and dates, never amounts, names or `account_uuid` (`:520-522`).
- Paths resolve from the workspace root, whatever the script depth (`:188-199`).

## How to run and test

`pytest workspaces/GetFinance/tests/test_validation.py test_pluggy_client.py test_functions_delta.py
test_list_transactions_cursor.py test_latest_by_key.py` (paths under the workspace's `tests/`).

## Known traps

- The `exec` puts every name in the script's globals: a script name that clashes with one here
  silently replaces it (the `exec` is at `scripts/backup/backup_dados.py:15`, the same in every task script).
- On Windows `os.replace` fails while another process holds `data.parquet` open; the task then fails
  (`functions.py:235-236`).

## Who it talks to

Every task script loads it (`arquitetura/componentes-pipeline.c4:216-255`); it reads
`connections.yaml` ([arquivosWorkspace](casa.pipeline.arquivosWorkspace.md), `functions.py:203`, constant at `:36`) and holds the
Pluggy client that the landing task runs once it loaded this file by `exec`: the model draws that
call as landing → Pluggy (`arquitetura/componentes-pipeline.c4:330`), not from here. No contract:
all inside the pipeline.
