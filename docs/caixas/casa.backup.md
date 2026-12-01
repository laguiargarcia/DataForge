---
topic: "Zips do backup"
read_when: "Working on the C4 box casaHoje.backupHoje or the code it covers"
code:
  - workspaces/GetFinance/scripts/backup/backup_dados.py
  - workspaces/GetFinance/jobs/backup
status: pronto
---

# Zips do backup

A folder of zip files, outside any repository, written only by the `backup` job of GetFinance
(df-sgyf). It holds what cannot be rebuilt, except
`fact_investment_position` (below). It exists only in prod; there is no code in it.

## What it does, and what not

- Each run writes one `getfinance-<UTC instant>.zip` with `data/raw`, a consistent copy of
  `edicao.db` and `ninho.db`, and `extratos/` (`backup_dados.py:38`, `:44`, `:59`). Cleansed and
  curated are left out: they rebuild from raw (`backup_dados.py:3`), all but
  `fact_investment_position`. That curated table accumulates and no job rebuilds it, so a restore
  loses its history until it can be rebuilt from raw (df-0xtw). Whether the zip takes it or the
  code rebuilds it is df-nuyz.
- Keeps the 8 newest and deletes the rest (`backup_dados.py:69`; `manter: 8` in
  `jobs/backup/job.yaml`).
- It does **not** leave the disk: the folder is `../../../_backups/GetFinance` from the workspace,
  same disk as prod (`jobs/backup/job.yaml`). Moving it off the disk is open: df-8x0m.19, and the
  planned `docs/architecture-v2/operations.md` (df-8x0m.23.9).
- Restoring is unzipping by hand: the backup job writes zips only (`backup_dados.py`).

## Rules and invariants

- A zip appears under its final name only when complete and `testzip` passed; a corrupt one is
  not written (`backup_dados.py:62`-`67`).
- The raw partition's temp file is not zipped (`backup_dados.py:52`); a missing `extratos` folder
  or `ninho.db` (dev) only drops that part (`backup_dados.py:34`, `:43`, `:53`); the output shows the
  extrato count and says `sem ninho.db` (`backup_dados.py:74`-`75`).

## How to run and test

- Weekly by its trigger, a prod-only file under `triggers/` (Sunday, CLAUDE.md); by hand before touching raw:
  `dataforge run GetFinance backup` (`jobs/backup/job.yaml`).
- Tests: `workspaces/GetFinance/tests/test_backup.py`.

## Known traps

- Each manual run pushes the oldest weekly zip out (8 kept): CLAUDE.md, "Any session may run any
  prod job".

## Who it talks to

| Arrow | Contract |
| --- | --- |
| backup task → this folder, writes the zip and deletes old ones (`arquitetura/componentes-pipeline.c4:405`) | no v2 contract yet; df-8x0m.23.9 (`operations.md`) |
| backup task reads the PDFs that also go in the zip (`arquitetura/componentes-pipeline.c4:400`) | see `casa.extratos.md` |
