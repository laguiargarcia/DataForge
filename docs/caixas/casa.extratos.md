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
`data/extratos/` in df-qut6.1). It holds the bank's statement PDFs and, for a bank that sends its
statement as OFX (Nubank, by e-mail, when asked in its app), the `.ofx` files (df-maqba.2). The first bank exports
only PDF, and a statement file
cannot be rebuilt (the comment over `::extratos`, "No rebuild"; df-z4fh.5). The test
`tests/test_backup.py::test_the_statement_folder_of_prod_sits_beside_the_house_app_database` keeps the
connection beside the `banco_app` connection.

**In the target** (`casaAlvo.extratosAlvo`): the same folder, written by the house
server (the PC Finanças app, another writer, was deleted in df-8x0m.23.61): `POST` and `GET
/api/financas/extratos`, in `ninho/financas/extratos.py`, writing to `extratos` beside `NINHO_BANCO`
([Finanças](casa.ninho.financasNinho.md)), and by the pipeline's task `fetch_extratos`, which keeps the OFX
the bank sent to the owner's mailbox (df-maqba.4; [Caixa de e-mail](email.md)). Who sent a file is kept in the app database, not in the folder. The upload
refuses with the pipeline's own reader before the file is named (unknown layout,
not exactly one BANK account, same period of the account already sent), because a PDF the task cannot read is
left out of every later run, with a data notice, until someone moves it (df-5exw.8); one that was read
before and turned bad keeps the days it had proved (df-5exw.8.1).

## What it does, and what not

- Written by the owner by hand, by the house server's `POST /api/financas/extratos`
  (`ninho/financas/extratos.py::guardar`), or by the task `fetch_extratos` of `finance_daily`, the one
  pipeline script that writes here (`ninho/financas/pipeline/scripts/landing/email2extratos.py`, df-maqba.4;
  the comment over `connections/connections.yaml::extratos`).
- Read by the task `transform_extrato` into `cleansed.extrato`, `extrato_saldos`, `extrato_arquivos`, by
  Pluggy account id (the header of `raw2cleansed_extrato.py`; the task `extrato` copies them to curated with
  the owner), and zipped by the backup (`backup_dados.py::arquivos_extratos`).

## Rules and invariants

- An upload is a PDF, or an OFX when its name ends in `.ofx` (`ninho/financas/extratos.py::TIPOS`: the
  `Content-Type` of each; the Extratos screen still offers only PDF, df-maqba.6). It must read as a statement of the known layout and match exactly one BANK account, or
  422 (`ninho/financas/extratos.py::_ler_extrato`, `::_conta`). A duplicate (the same bytes under any
  name, or the same period of the same account) is a 409 (`::_recusar_igual`, `::_recusar_mesmo_periodo`).
  The same account is the same Pluggy id in the row, or the same agency and account in the kept PDF: a
  reconnection of the Pluggy gives the account a new id and the row keeps the old one (`::_mesma_conta`,
  df-f1uar). The file is written as a temp file and then linked to a free name (`::_gravar`).
- A PDF of the same period placed by hand under another name does not block the upload; the task
  then reads both, and a day whose balances differ becomes `divergente`
  (the comment over `transform_extrato` in `jobs/finance_daily/job.yaml`).
- A statement from the mailbox enters only when it reads as an OFX of the known layout and matches exactly
  one BANK account of `cleansed.accounts`, which is what `transform_extrato` asks of a file; the same bytes
  already in the folder, under any name, are not kept again. Its name is made by the task
  (`email-<first day>-<last day>-<start of the bytes' hash>.ofx`), never the attachment's, which carries the
  account number. It has no row in `financas_extratos_enviados`: nobody lists it on the Extratos screen, and
  an upload of the same period is refused only when its bytes are the same (the header comment of
  `ninho/financas/pipeline/scripts/landing/email2extratos.py`).
- Writes of the server are serialised by one lock (`extratos.py::_TRAVA`); the task takes no lock: it
  links its own name and, like an upload, never over a name that exists (that attachment counts as already kept).
- Partial uploads older than an hour are deleted at the next upload (`extratos.py::VIDA_PARCIAL`,
  `::_limpar_parciais`); until then the backup zips them, since it zips the
  whole folder. Only a killed process leaves one: `_gravar` removes its temp in `finally`.

## How to run and test

- Upload through the ninho Finanças screen; then `dataforge run GetFinance extrato` reads the folder.
- Tests: `tests/ninho/test_extratos.py`, `ninho/financas/pipeline/tests/test_extrato.py`,
  `test_veredito_extrato.py`, `ninho/financas/pipeline/tests/test_email_extratos.py`.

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
| task `fetch_extratos` writes the OFX it found in the mailbox (`arquitetura/componentes-pipeline.c4::landingHoje->extratosHoje`) | none written; the rules above |
| task `transform_extrato` reads the PDFs (`arquitetura/componentes-pipeline.c4::raw2cleansedHoje->extratosHoje`) | none written (cleansed is not read outside the pipeline) |
| backup copies the PDFs (`arquitetura/componentes-pipeline.c4::backupDadosHoje->extratosHoje`) | see `casa.backup.md` |
| owner → folder, drops the PDFs by hand: missing from the model (df-h60r) | none; the folder rules above |
