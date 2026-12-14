---
topic: "Extratos em PDF"
read_when: "Working on the C4 box casaHoje.extratosHoje or casaAlvo.extratosAlvo, or the code it covers"
code:
  - ninho/financas/pipeline/connections/connections.yaml
  - ninho/financas/extratos.py
  - ninho/financas/pipeline/scripts/raw2cleansed/raw2cleansed_extrato.py
  - ninho/financas/pipeline/scripts/backup/backup_dados.py
status: pronto
---

# Extratos em PDF

The folder `ninho-dados/extratos/` of prod, beside the house app's database (`ninho-dados/ninho.db`) and
outside the GetFinance workspace (connection `extratos`, type `pdf_dir`, path `../../ninho-dados/extratos/`,
`connections/connections.yaml::extratos`; Lucas, 2026-11-30, df-8x0m.23.35; moved from the workspace's
`data/extratos/` in df-qut6.1). It holds the bank's statement PDFs. The bank exports only PDF, and a PDF
cannot be rebuilt (the comment over `::extratos`, "No rebuild"; df-z4fh.5). The test
`tests/test_backup.py::test_the_statement_folder_of_prod_sits_beside_the_house_app_database` keeps the
connection beside the `banco_app` connection.

**In the target** (`casaAlvo.extratosAlvo`): the same folder, written only by the house
server (the PC Finanças app, the other writer, was deleted in df-8x0m.23.61): `POST` and `GET
/api/financas/extratos`, in `ninho/financas/extratos.py`, writing to `extratos` beside `NINHO_BANCO`
([Finanças](casa.ninho.financasNinho.md)). Who sent a file is kept in the app database, not in the folder. The upload
refuses with the pipeline's own reader before the file is named (unknown layout,
not exactly one BANK account, same period of the account already sent), because a PDF the task cannot read is
left out of every later run, with a data notice, until someone moves it (df-5exw.8); one that was read
before and turned bad keeps the days it had proved (df-5exw.8.1).

## What it does, and what not

- Written by the owner by hand, or by the house server's `POST /api/financas/extratos`
  (`ninho/financas/extratos.py::guardar`); no pipeline script writes here
  (the comment over `connections/connections.yaml::extratos`).
- Read by the task `transform_extrato` into `cleansed.extrato`, `extrato_saldos`, `extrato_arquivos`, by
  Pluggy account id (the header of `raw2cleansed_extrato.py`; the task `extrato` copies them to curated with
  the owner), and zipped by the backup (`backup_dados.py::arquivos_extratos`).

## Rules and invariants

- An upload must read as a statement of the known layout and match exactly one BANK account, or
  422 (`ninho/financas/extratos.py::_ler_extrato`, `::_conta`). A duplicate (the same bytes under any
  name, or the same period of the same account) is a 409 (`::_recusar_igual`, `::_recusar_mesmo_periodo`).
  The same account is the same Pluggy id in the row, or the same agency and account in the kept PDF: a
  reconnection of the Pluggy gives the account a new id and the row keeps the old one (`::_mesma_conta`,
  df-f1uar). The file is written as a temp file and then linked to a free name (`::_gravar`).
- The upload counts only the sender's accounts, the task all of `cleansed.accounts`. A joint account
  connected in the Pluggy by both people is two BANK accounts with the same agency and account: the task
  puts an uploaded PDF on the account its row of `financas_extratos_enviados` names when that one matches,
  so both ends land on the sender's account; the same PDF placed by hand matches two and is left out
  (`raw2cleansed_extrato.py`, df-vbd5o).
- A PDF of the same period placed by hand under another name does not block the upload; the task
  then reads both, and a day whose balances differ becomes `divergente`
  (the comment over `transform_extrato` in `jobs/finance_daily/job.yaml`).
- Writes are serialised by one lock (`extratos.py::_TRAVA`).
- Partial uploads older than an hour are deleted at the next upload (`extratos.py::VIDA_PARCIAL`,
  `::_limpar_parciais`); until then the backup zips them, since it zips the
  whole folder. Only a killed process leaves one: `_gravar` removes its temp in `finally`.

## How to run and test

- Upload through the ninho Finanças screen; then `dataforge run GetFinance extrato` reads the folder.
- Tests: `tests/ninho/test_extratos.py`, `ninho/financas/pipeline/tests/test_extrato.py`,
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
| ninho finance module → folder, write the PDF, reread for duplicates, list (`arquitetura/componentes-ninho.c4::financasNinhoHoje->extratosHoje`) | `docs/architecture-v2/server-modules.md`; the refusals are the pipeline's own (`ninho/financas/extratos.py::guardar`) |
| task `transform_extrato` reads the PDFs (`arquitetura/componentes-pipeline.c4::raw2cleansedHoje->extratosHoje`) | none written (cleansed is not read outside the pipeline) |
| backup copies the PDFs (`arquitetura/componentes-pipeline.c4::backupDadosHoje->extratosHoje`) | see `casa.backup.md` |
| owner → folder, drops the PDFs by hand: missing from the model (df-h60r) | none; the folder rules above |
