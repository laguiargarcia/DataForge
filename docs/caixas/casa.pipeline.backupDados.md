---
topic: "backup"
read_when: "Working on the C4 box casaHoje.pipelineHoje.backupDadosHoje, casaAlvo.pipelineAlvo.backupDadosAlvo or the code it covers"
code:
  - ninho/financas/pipeline/scripts/backup
status: pronto
---

# backup

`scripts/backup/backup_dados.py`, the one task of the `backup` job (df-sgyf): a dated zip of what
cannot be rebuilt.

## What it does, and what not

- Zips `data/raw`, a copy of ninho's `ninho.db` (people, list, wishes and the finance edits;
  df-8x0m.23.20.11), found by the `banco_app` connection, the one name the readers of the edits use
  too (df-our8y, df-mqlg5.1), the `extratos` connection's folder, `ninho-dados/extratos` (the PDFs, df-z4fh.5), the
  Delta folder `data/cleansed/holding_identities` (the identity of each holding, which raw does not
  rebuild: [cleansed2curated](casa.pipeline.cleansed2curated.md); df-jppv.9), and the Delta folder
  `data/curated/fact_investment_position` (the daily positions of the investments, which accumulate and no job
  rebuilds; df-rd0i0).
- Leaves out the rest of cleansed (rebuilt from raw) and of curated (rebuilt every run).
- Restores each new zip into a temp folder to check it, never over the real data; it does not restore
  the data itself and does not copy off this disk: the zips stay on the same disk
  ([Zips do backup](casa.backup.md); a copy off this disk waits until v2 is stable: df-8x0m.19).

## Rules and invariants

- The database is copied with the SQLite backup API from a read-only connection, not a file copy, so
  the copy is consistent while the app writes (`scripts/backup/backup_dados.py::origem`).
- Fails, creating nothing, if raw or `ninho.db` is missing (df-mqlg5.1: the edits are in it). A missing
  statements folder, `holding_identities` or `fact_investment_position` is no error: the output says
  `sem <table>`, and a missing statements folder shows as 0 extratos.
- The two Delta tables go into the zip as a copy of their files, not through a Delta read
  (`scripts/backup/backup_dados.py::arquivos_delta`): the jobs that write them (`finance_daily`, `refazer`) wait for
  the workspace's run lock while the backup runs ([engine](../subsystems/engine.md), "Per-workspace job queue").
- Skips the temp file of a partition write that died (`RAW_PARTITION_TEMP`, `scripts/backup/backup_dados.py::arquivos_raw`;
  df-ahua.10.5).
- Writes `<name>.zip.parcial`, checks it, then renames: a zip with the final name is always complete
  and checked (`scripts/backup/backup_dados.py::parcial`). The check (df-x53m1) extracts the zip into a
  temp folder (which verifies each entry's CRC), compares every file with its origin byte for byte, and
  runs `PRAGMA integrity_check` on the restored `ninho.db`; the zip and its origin come from one map
  (`::conteudo`). The run's output records `conferência ok`; a failure keeps the older zips and fails the job
  with the cause (`::problemas`). Any exit before the rename, foreseen or not, deletes the `.parcial`
  (the `finally` around it): the rotation only sees finished zips.
- Names in UTC (`getfinance-<timestamp>Z.zip`, `scripts/backup/backup_dados.py::nome`) and keeps the last
  zip of each of the newest `--manter` weeks, plus all of the newest week (`::antigos`; df-x6b87).
- After it, the job records how the run ended (df-fghwr): the trip-wire `backup_falhou` (`type: error`)
  makes the run `failed` when the zip failed, and `scripts/backup/registrar_backup.py` runs at the end of
  every run and rewrites `backup.json` under the `avisos` connection. A good run sets `ultimo_sucesso`
  (when, and the size of the newest zip of `--destino`) and clears `falha`; a failed one keeps the last
  success and sets `falha`, which stays until the next good run. The ninho admin panel reads it
  ([Casca](casa.telasNinho.casca.md)).
- `--destino` is relative to the workspace root, not the cwd. The job sets
  `manter: 8` and the prod path (`jobs/backup/job.yaml`).

## How to run and test

`dataforge run GetFinance backup` (job comment, `jobs/backup/job.yaml`). Tests:
`pytest ninho/financas/pipeline/tests/test_backup.py`; the recording with the real engine:
`tests/test_job_wiring.py::test_a_failed_backup_stays_recorded_until_the_next_good_one`.

## Known traps

- Every manual run in prod pushes the oldest weekly zip out (keeps 8) (`docs/commands.md`, "Running a prod job by
  hand"; df-9m6m). Not near the Sunday 10:00 trigger.

## Who it talks to

| Link | Arrow | Contract |
| --- | --- | --- |
| DataForge launches the task | `arquitetura/componentes-pipeline.c4::tasksHoje->backupDadosHoje` | `docs/architecture-v2/engine-interface.md` |
| loads [functions](casa.pipeline.functions.md) by exec (connections) | `arquitetura/componentes-pipeline.c4::backupDadosHoje->functionsHoje` | none |
| reads lake raw, `cleansed/holding_identities` and `curated/fact_investment_position`, `ninho.db`, statements | the three `-[leitura]->` arrows of `arquitetura/componentes-pipeline.c4::backupDadosHoje` | none (read-only copies) |
| writes the [zips](casa.backup.md) and deletes the oldest | `arquitetura/componentes-pipeline.c4::backupDadosHoje->backupHoje` | none |
| writes `backup.json` beside the notices; the ninho admin panel reads it | none | the fields: `functions.py::write_backup_status`, `ninho/financas/avisos.py::backup` |
