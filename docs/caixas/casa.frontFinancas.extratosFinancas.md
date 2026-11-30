---
topic: "Extratos"
read_when: "When changing the bank statement PDF upload on the Finanças app or its texts"
code:
  - workspaces/GetFinance/apps/financas/src/extratos.ts
status: pronto
---

# Extratos

`src/extratos.ts`: sends the bank statement PDF and lists the stored ones through `pedir()` of the
[Cliente](casa.frontFinancas.clienteBackendFinancas.md); the texts of the upload, the period and the
`extrato` job. The backend side is `POST/GET /extratos` ([Rotas](casa.financas.rotasFinancas.md)).

## What it does, and what not

- `enviarExtrato(arquivo)`: posts the file as `application/pdf`; 409/413/422 is `recusado`, 502 is
  `guardado` (the PDF stayed, the job did not start), anything else `erro` (`src/extratos.ts:41`, `:77-86`).
- `listarExtratos`, `rotuloGuardado`, `rotuloPeriodo` (`src/extratos.ts:47-57`).
- `textoEnvio`, `etapaDoJob`, `textoJob` (`src/extratos.ts:88-115`); `TelaExtratos` polls the run
  (`src/components/TelaExtratos.tsx:39`).
- It does not read the PDF: the backend and the `extrato` task do (df-7xk9.2).

## Rules and invariants

- The Blob is resliced with type `application/pdf` whatever the browser guessed (`src/extratos.ts:79`).

## How to run and test

`npm test` (`src/extratos.test.ts`); the backend half: `pytest workspaces/GetFinance/tests/test_backend_extratos.py`.

## Known traps

- After a 502 nothing asks for the `extrato` job again; the verdict comes with the next daily run
  (`src/extratos.ts:94`, df-ye8f).
- How the statement and the verdict work: `bd memories getfinance-extrato-e-veredito-como-funciona`.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| Telas → Extratos: sends and lists | none; TS import |
| Extratos → Cliente: `pedir()` | none; TS import |
| Extratos → Transações: date format | none; TS import |
