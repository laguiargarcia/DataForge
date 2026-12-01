---
topic: "Extratos em PDF"
read_when: "Working on the C4 box casaHoje.extratosHoje or the code it covers"
code:
  - workspaces/GetFinance/connections/connections.yaml
  - workspaces/GetFinance/apps/financas/backend/main.py
  - workspaces/GetFinance/scripts/cleansed2curated/cleansed2curated_extrato.py
  - workspaces/GetFinance/scripts/backup/backup_dados.py
status: pronto
---

# Extratos em PDF

The folder `data/extratos/` of the GetFinance workspace (connection `extratos`, type `pdf_dir`,
`connections/connections.yaml:22`). It holds the bank's statement PDFs. The bank exports only PDF,
and a PDF cannot be rebuilt (`connections/connections.yaml:21`, "No rebuild"; df-z4fh.5).

## What it does, and what not

- Written by the owner by hand, or by the Finanças app's `POST /extratos` (df-7xk9.2,
  `apps/financas/backend/main.py:382`); no pipeline script writes here
  (`connections/connections.yaml:19`-`21`).
- Read by the task `extrato` into `curated.extrato`, `extrato_saldos`, `extrato_arquivos`
  (`cleansed2curated_extrato.py:1`), and zipped by the backup (`backup_dados.py:53`).

## Rules and invariants

- An upload must read as a statement of the known layout and match exactly one BANK account, or
  422 (`main.py:296`, `main.py:386`). A duplicate is refused with 409 (`main.py:336-345`):
  the same bytes under any name, or the same account and period among the PDFs the app named
  (`extrato_<de>_<ate>.pdf`; `periodo_do_nome` gives None for another name,
  `scripts/report/extrato.py:269-277`). A PDF of the same period placed by hand under another name
  does not block the upload; the task then reads both, and a day whose balances differ becomes
  `divergente` (`jobs/finance_daily/job.yaml:194-196`).
- Writes are serialised by one lock; the file is named by its period (`main.py:47`, `main.py:348`).
- Partial uploads older than an hour are deleted at the next upload (`main.py:44`, `main.py:328`,
  `main.py:393`); until then the backup zips them, since it zips the whole folder. Only a killed
  process leaves one: `_gravar_pdf` removes its temp in `finally`.
- After saving, the app asks for the job `extrato`; if that fails the PDF stays and the answer is
  502 (`main.py:369`).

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
| Finanças routes → folder, write the PDF, reread for duplicates, clear temps (`arquitetura/componentes-app-financas.c4:280`) | none in v2; the route's responses are in `main.py:55` |
| task `extrato` reads the PDFs (`arquitetura/componentes-pipeline.c4:360`) | `docs/architecture-v2/published-tables.md` for the curated tables it writes |
| backup copies the PDFs (`arquitetura/componentes-pipeline.c4:400`) | see `casa.backup.md` |
| owner → folder, drops the PDFs by hand: missing from the model (df-h60r) | none; the folder rules above |
