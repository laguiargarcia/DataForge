---
topic: "Zips do backup"
read_when: "Working on the C4 box casaHoje.backupHoje, casaAlvo.backupAlvo or the code it covers"
code:
  - ninho/financas/pipeline/scripts/backup/backup_dados.py
  - ninho/financas/pipeline/jobs/backup
status: pronto
---

# Zips do backup

A folder of zip files, outside any repository, written only by the `backup` job of GetFinance
(df-sgyf). It holds what cannot be rebuilt. It exists only in prod; there is no code in it.

## What it does, and what not

- Each run writes one `getfinance-<UTC instant>.zip`. What goes in it and what is left out
  (the rest of cleansed and curated):
  [backup](casa.pipeline.backupDados.md).
- Keeps the last zip of each of the 8 newest weeks that have one (Monday to Sunday, in UTC), plus every
  zip of the week of the run, and deletes the rest (`scripts/backup/backup_dados.py::antigos`; `manter: 8` in
  `jobs/backup/job.yaml::tasks.params.manter`; df-x6b87).
- It does **not** leave the disk: the folder is `../../../_backups/GetFinance` from the workspace,
  same disk as prod (`jobs/backup/job.yaml`). Moving it off the disk waits until v2 is stable (Lucas,
  2026-12-01; `docs/architecture-v2/operations.md`, df-8x0m.19).
- Restoring is unzipping by hand: the backup job only checks each new zip by restoring it into a temp
  folder, never over the real data ([backup](casa.pipeline.backupDados.md), "Rules and invariants"; df-x53m1).
  Besides the zips it writes `backup.json`, how its last run ended (`registrar_backup.py`; df-fghwr).

## Rules and invariants

- How a zip is written (complete or absent, what a missing part does to it): [backup](casa.pipeline.backupDados.md),
  "Rules and invariants".

## How to run and test

- Weekly by its trigger, a prod-only file under `triggers/` (Sunday, CLAUDE.md); by hand before touching raw:
  `dataforge run GetFinance backup` (`jobs/backup/job.yaml`).
- Tests: `ninho/financas/pipeline/tests/test_backup.py`.

## Known traps

- A zip taken by hand goes away at the first run of a later week, unless it was the last of its own week. To
  keep one longer, copy it with another name: the job deletes only names it wrote.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| backup task → this folder, writes the zip and deletes old ones (`arquitetura/componentes-pipeline.c4::backupDadosHoje->backupHoje`) | `docs/architecture-v2/operations.md`: stays on this disk for now (df-8x0m.19) |
| backup task reads the PDFs that also go in the zip (`arquitetura/componentes-pipeline.c4::backupDadosHoje->extratosHoje`) | see `casa.extratos.md` |
