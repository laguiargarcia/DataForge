---
topic: "functions"
read_when: "Working on the C4 box casaHoje.pipelineHoje.functionsHoje or the code it covers"
code:
  - workspaces/GetFinance/scripts/functions
status: pronto
---

# functions

`scripts/functions/functions.py`: the library every task loads by `exec`
([scripts-conventions.md](../scripts-conventions.md)), so its names land in the script's globals. It
is not a module and nothing imports it.

## What it holds

The Pluggy HTTP client (credentials from `.env`, `load_dotenv` at load; `scripts/functions/functions.py::get_api_token`), the
workspace root and connections (`scripts/functions/functions.py::_connection_root`), the raw write
(`scripts/functions/functions.py::write_parquet_partition`), the transform rules shared by the raw2cleansed scripts
(`scripts/functions/functions.py::latest_by_key`, `scripts/functions/functions.py::gone_from_latest_fetch`, df-75ol; `scripts/functions/functions.py::kept_bill_ids`, df-hog), the
data checks (`scripts/functions/functions.py::validate` and the rule lists after it) and the Delta helpers
(`scripts/functions/functions.py::write_delta_overwrite`, `scripts/functions/functions.py::upsert_delta_table`).

It does not hold business rules of classification or edits: those are [regras](casa.pipeline.regras.md).

## Rules and invariants

- The raw write is atomic: temp file, `fsync`, `os.replace` (`scripts/functions/functions.py::write_parquet_partition`; df-ahua.10.5).
- `validate` raises `DataValidationError` on any `impossible` finding and writes the suspicious ones
  to the check's findings file: what that file holds and why it quotes only ids and dates is
  [achados](casa.pipeline.achados.md).
- Paths resolve from the workspace root, whatever the script depth (`scripts/functions/functions.py::_workspace_root`).

## How to run and test

`pytest workspaces/GetFinance/tests/test_validation.py test_pluggy_client.py test_functions_delta.py
test_list_transactions_cursor.py test_latest_by_key.py` (paths under the workspace's `tests/`).

## Known traps

- The `exec` puts every name in the script's globals: a script name that clashes with one here
  silently replaces it.
- On Windows `os.replace` fails while another process holds `data.parquet` open; the task then fails
  (the comment in `write_parquet_partition`).

## Who it talks to

Every task script loads it (the arrows into `arquitetura/componentes-pipeline.c4::functionsHoje`); it reads
`connections.yaml` ([arquivosWorkspace](casa.pipeline.arquivosWorkspace.md), `scripts/functions/functions.py::CONNECTIONS_FILE`) and holds the
Pluggy client that the landing task runs once it loaded this file by `exec`: the model draws that
call as landing → Pluggy (`arquitetura/componentes-pipeline.c4::casaHoje.pipelineHoje.landingHoje->pluggyHoje`), not from here. No contract:
all inside the pipeline.
