---
topic: "backup"
read_when: "Working on the C4 box casaHoje.pipelineHoje.backupDadosHoje, casaAlvo.pipelineAlvo.backupDadosAlvo or the code it covers"
code:
  - workspaces/GetFinance/scripts/backup
status: pronto
---

# backup

`scripts/backup/backup_dados.py`, the one task of the `backup` job (df-sgyf): a dated zip of what
cannot be rebuilt.

## What it does, and what not

- Zips `data/raw`, a copy of `data/edicao.db`, `data/extratos` (the PDFs, df-z4fh.5) and, when the
  file exists, ninho's `ninho.db` (df-8x0m.23.20.11) (`scripts/backup/backup_dados.py:41-60`).
- Leaves out cleansed (rebuilt from raw) and curated (`:2-4`). Curated is rebuilt each run, all but
  `fact_investment_position`, which accumulates and no job rebuilds: a restore loses its history
  (df-0xtw; zip it or rebuild it from raw is df-nuyz).
- Does not restore and does not copy off this disk: the zips stay on the same disk
  ([Zips do backup](casa.backup.md); target to be decided in df-8x0m.23.9).

## Rules and invariants

- SQLite files are copied with the SQLite backup API from a read-only connection, not a file copy, so
  a copy is consistent while the app writes (`:42-49`).
- Fails, creating nothing, if raw or `edicao.db` is missing (`:28-31`); a missing statements folder
  or `ninho.db` is no error: the output says `sem ninho.db`, and a missing statements folder shows
  as 0 extratos (`:33-34`, `:53`, `:74-76`).
- Skips the temp file of a partition write that died (`RAW_PARTITION_TEMP`, `:52`; df-ahua.10.5).
- Writes `<name>.zip.parcial`, checks it with `testzip`, then renames: a zip with the final name is
  always complete (`:62-67`).
- Names in UTC (`getfinance-<timestamp>Z.zip`) and keeps the newest `--manter` (`:38`, `:69-71`).
- `--destino` and `--ninho` are relative to the workspace root, not the cwd (`:33`, `:36`). The job
  sets `manter: 8` and the prod paths (`jobs/backup/job.yaml`).

## How to run and test

`dataforge run GetFinance backup` (job comment, `jobs/backup/job.yaml`). Tests:
`pytest workspaces/GetFinance/tests/test_backup.py`.

## Known traps

- Every manual run in prod pushes the oldest weekly zip out (keeps 8) (CLAUDE.md, "GetFinance";
  df-9m6m). Not near the Sunday 10:00 trigger.

## Who it talks to

| Link | Arrow | Contract |
| --- | --- | --- |
| DataForge launches the task | `arquitetura/componentes-pipeline.c4:198` | `docs/architecture-v2/engine-interface.md` |
| loads [functions](casa.pipeline.functions.md) by exec (connections) | `arquitetura/componentes-pipeline.c4:245` | none |
| reads lake raw, `edicao.db`, `ninho.db`, statements | `:385-400` | none (read-only copies) |
| writes the [zips](casa.backup.md) and deletes the oldest | `:405` | none |
