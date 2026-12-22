---
topic: "functions"
read_when: "Working on the C4 box casaHoje.pipelineHoje.functionsHoje, casaAlvo.pipelineAlvo.functionsAlvo or the code it covers"
code:
  - ninho/financas/pipeline/scripts/functions
status: pronto
---

# functions

`scripts/functions/functions.py`: the library every task loads by `exec`
([scripts-conventions.md](../scripts-conventions.md)), so its names land in the script's globals. It
is not a module and nothing imports it.

## What it holds

The Pluggy HTTP client (credentials from `.env`, `load_dotenv` at load; `scripts/functions/functions.py::get_api_token`), the
Pluggy items the fetch walks and the stopped ones, read from the items table of the app database
(`::pluggy_items`, `::stopped_items`, df-qrc49.3), the
workspace root and connections (`::_connection_root`), the raw write
(`::write_parquet_partition`), the transform rules
(`::latest_by_key`; `::kept_bill_ids`, df-hog), the
data checks (`::validate` and the rule lists after it) and the Delta helpers
(`::write_delta_overwrite`, `::upsert_delta_table`).

It does not hold business rules of classification or edits: those are [regras](casa.pipeline.regras.md).

## Rules and invariants

- The raw write is atomic: temp file, `fsync`, `os.replace` (`scripts/functions/functions.py::write_parquet_partition`; df-ahua.10.5).
- A raw write to a day partition that already exists is appended after the rows already there, over
  the union of their columns (`scripts/functions/functions.py::write_parquet_partition`; df-5exw.1).
- `validate` raises `DataValidationError` on any `impossible` finding and writes the suspicious ones
  to the check's findings file: what that file holds and why it quotes only ids and dates is
  [achados](casa.pipeline.achados.md).
- Paths resolve from the workspace root, whatever the script depth (`scripts/functions/functions.py::_workspace_root`).

## How to run and test

`pytest ninho/financas/pipeline/tests/test_validation.py test_pluggy_client.py test_functions_delta.py
test_list_transactions_cursor.py test_latest_by_key.py` (paths under the workspace's `tests/`).

## Known traps

- The `exec` puts every name in the script's globals: a script name that clashes with one here
  silently replaces it.
- `upsert_delta_table` lets an accumulating table only grow: a column new in the source is added
  (older rows null); a column the source lacks, or one whose type changed, stops the upsert with an
  error, since the MERGE would keep stale values or truncate a float into an integer with no error.
  Removing or retyping a column takes a rebuild (df-ahua.3.5).
- On Windows `os.replace` fails while another process holds `data.parquet` open; the task then fails
  (the comment in `write_parquet_partition`).

## Who it talks to

Every task script loads it (the arrows into `arquitetura/componentes-pipeline.c4::functionsHoje`); it reads
`connections.yaml` ([arquivosWorkspace](casa.pipeline.arquivosWorkspace.md), `scripts/functions/functions.py::CONNECTIONS_FILE`) and holds the
Pluggy client that the landing task runs once it loaded this file by `exec`: the model draws that
call as landing → Pluggy (`arquitetura/componentes-pipeline.c4::landingHoje->pluggyHoje`), not from here. No contract:
all inside the pipeline.
