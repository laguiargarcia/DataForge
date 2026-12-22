---
topic: "Caixa de e-mail"
read_when: "Working on the C4 box emailHoje, emailAlvo or the code it covers"
code:
  - ninho/financas/pipeline/scripts/landing/email2extratos.py
status: pronto
---

# Caixa de e-mail

An **external system**: the owner's Gmail mailbox. A bank that has no scheduled statement (Nubank, for a
person's account) sends the statement by e-mail when the owner asks for it in the bank's app ("Pedir
extrato"), with the PDF, the CSV and the OFX. The pipeline reads that mailbox and keeps the
OFX (df-maqba.4; the decision is df-azrmi, the choice of IMAP df-maqba.3).

## What it does, and what not

- The task `fetch_extratos` of `finance_daily` (`ninho/financas/pipeline/scripts/landing/email2extratos.py`)
  logs in by IMAP at `imap.gmail.com` with a Google app password, opens the "all mail" folder (the one
  flagged `\All`; the inbox when there is none) read-only, and searches with Gmail's own syntax
  (`ninho/financas/pipeline/scripts/landing/email2extratos.py::BUSCA`: the bank's sender, an `.ofx` attachment, the last 60 days).
- It only reads: the folder is selected read-only and each message is fetched with `BODY.PEEK`, so
  nothing is marked as read, moved or deleted.
- What it does with each attachment: [Extratos em PDF](casa.extratos.md).
- It does not ask the bank for a statement: asking is the owner's tap in the app. Which month to ask
  for is in the balance check's notice (df-maqba.5).

## Rules and invariants

- The credentials are `EXTRATO_IMAP_USUARIO` and `EXTRATO_IMAP_SENHA`, in the `.env` of prod's
  workspace state folder (`.env.example` names them). Without both, the task opens no connection and
  ends well: dev, CI and `finance_demo` never reach a mailbox (the comment at the top of
  `email2extratos.py`).
- A mailbox that cannot be read (login refused, server out of reach) is a suspicious finding
  (`scripts/functions/functions.py::EXTRATOS_EMAIL_RULES`), which becomes the notice on the Finanças
  screen; the task ends well and the run goes on with the statements already in the folder.
- The connection checks the server's certificate (`imaplib` alone does not): the app password opens the
  whole mailbox (the header comment of `ninho/financas/pipeline/scripts/landing/email2extratos.py`).
- A message counts only when its `From` address is of the bank's domain or a subdomain of it
  (`ninho/financas/pipeline/scripts/landing/email2extratos.py::REMETENTE`) and Gmail recorded in it that the
  domain's DMARC passed (`::CONFERE`, the first `Authentication-Results` header): a forged `From` is not
  enough.
- The log carries counts only: never the mailbox address, a file name or an account. It counts the messages
  the search returned and the ones ignored, so a sender or a check that never matches shows in the first run.

## How to run and test

- Runs only in prod, inside `finance_daily`.
- Tests with a fake mailbox, no network: `ninho/financas/pipeline/tests/test_email_extratos.py`.

## Known traps

- **Not yet checked against a real message** (df-maqba.4): the sender's domain, that the files come attached
  (not as a link) and what Gmail writes in `Authentication-Results` for the bank are assumed. The first prod
  run with the credentials says: "0 mensagem(ns) na busca" or every message ignored means one is wrong.
- An app password gives access to the whole mailbox; the code only reads, and only what the search
  returns. Revoking it at the Google account stops the task (it then leaves the notice above).
- The search uses `X-GM-RAW`, an IMAP extension only Gmail has: another mail provider needs another
  search.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| landing → mailbox, reads the statements the bank sent (`arquitetura/componentes-pipeline.c4::landingHoje->emailHoje`) | IMAP, read-only; the rules above |
