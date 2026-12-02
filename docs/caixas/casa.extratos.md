---
topic: "Extratos em PDF"
read_when: "Working on the C4 box casaHoje.extratosHoje or casaAlvo.extratosAlvo, or the code it covers"
code:
  - workspaces/GetFinance/connections/connections.yaml
  - workspaces/GetFinance/apps/financas/backend/main.py
  - workspaces/GetFinance/scripts/cleansed2curated/cleansed2curated_extrato.py
  - workspaces/GetFinance/scripts/backup/backup_dados.py
status: pronto
---

# Extratos em PDF

The folder `ninho-dados/extratos/` of prod, beside the house app's database (`ninho-dados/ninho.db`) and
outside the GetFinance workspace (connection `extratos`, type `pdf_dir`, path `../../ninho-dados/extratos/`,
`connections/connections.yaml::extratos`; Lucas, 2026-11-30, df-8x0m.23.35; moved from the workspace's
`data/extratos/` in df-qut6.1). It holds the bank's statement PDFs. The bank exports only PDF, and a PDF
cannot be rebuilt (the comment over `::extratos`, "No rebuild"; df-z4fh.5). The test
`tests/test_backup.py::test_the_statement_folder_of_prod_sits_beside_the_house_app_database` keeps the
connection beside the backup job's `ninho` param.

**In the target** (`casaAlvo.extratosAlvo`): the same folder; what changes is who writes it, the house
server instead of today's Finanças backend. The server already does (df-8x0m.23.19.8): `POST` and `GET
/api/financas/extratos`, in `ninho/financas/extratos.py`, writing to `extratos` beside `NINHO_BANCO`
([Finanças](casa.ninho.financasNinho.md)). Who sent a file is kept in the app database, not in the folder. The upload
repeats the Finanças app's refusals with the pipeline's own reader before the file is named (unknown layout,
not exactly one BANK account, same period of the account already sent), because a PDF the task cannot read fails
every later run of `extrato` and `finance_daily`.

## What it does, and what not

- Written by the owner by hand, by the house server's `POST /api/financas/extratos`
  (`ninho/financas/extratos.py::guardar`), or by the Finanças app's `POST /extratos` (df-7xk9.2,
  `apps/financas/backend/main.py::_guardar_extrato`; it leaves with the app, df-8x0m.23.61); no pipeline script writes here
  (the comment over `connections/connections.yaml::extratos`).
- Read by the task `extrato` into `curated.extrato`, `extrato_saldos`, `extrato_arquivos`
  (`cleansed2curated_extrato.py:1`), and zipped by the backup (`backup_dados.py::arquivos_extratos`).

## Rules and invariants

- An upload must read as a statement of the known layout and match exactly one BANK account, or
  422 (`apps/financas/backend/main.py::_ler_extrato`, `::_guardar_extrato`). When it is a duplicate
  (409), how it is written (a temp file, then a free name) and the 502 when the `extrato` job cannot
  be asked: [Rotas](casa.financas.rotasFinancas.md), "Rules and invariants".
- A PDF of the same period placed by hand under another name does not block the upload; the task
  then reads both, and a day whose balances differ becomes `divergente`
  (`jobs/finance_daily/job.yaml:194-195`).
- Writes are serialised by one lock; the file is named by its period (`main.py::_TRAVA_EXTRATOS`, `::_gravar_pdf`).
- Partial uploads older than an hour are deleted at the next upload (`main.py::VIDA_PARCIAL`,
  `::_limpar_parciais`, `::_guardar_extrato`); until then the backup zips them, since it zips the
  whole folder. Only a killed process leaves one: `_gravar_pdf` removes its temp in `finally`.

## How to run and test

- Upload through the Finanças screen; then `dataforge run GetFinance extrato` reads the folder.
- Tests: `workspaces/GetFinance/tests/test_backend_extratos.py`, `test_extrato.py`,
  `test_veredito_extrato.py`.

## Known traps

- Real PDFs are read-only from here; never copy them into a test or the repo (CLAUDE.md, "No real
  value leaves the machine"). Code that only reveals which bank the layout is, is allowed
  (memory `getfinance-banco-pode-ser-identificado`, df-mdkf).
- Matching Pluggy against the statement needs raw instants converted from UTC to local time
  (memory `getfinance-extrato-e-veredito-como-funciona`).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| Finanças routes → folder, write the PDF, reread for duplicates, clear temps (`arquitetura/componentes-app-financas.c4::rotasFinancasHoje->extratosHoje`) | none in v2; the route's responses are in `main.py::_RECUSA_EXTRATO` |
| ninho finance module → folder, write the PDF, reread for duplicates, list (`arquitetura/componentes-ninho.c4::financasNinhoHoje->extratosHoje`) | `docs/architecture-v2/server-modules.md`; the refusals are the pipeline's own (`ninho/financas/extratos.py::guardar`) |
| task `extrato` reads the PDFs (`arquitetura/componentes-pipeline.c4::cleansed2curatedHoje->extratosHoje`) | `docs/architecture-v2/published-tables.md` for the curated tables it writes |
| backup copies the PDFs (`arquitetura/componentes-pipeline.c4::backupDadosHoje->extratosHoje`) | see `casa.backup.md` |
| owner → folder, drops the PDFs by hand: missing from the model (df-h60r) | none; the folder rules above |
