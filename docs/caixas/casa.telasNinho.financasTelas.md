---
topic: "Tela de finanças"
read_when: "When changing the Finanças screen of the ninho: the month's transactions, correcting a subcategory, the pending-edits notice, or applying and following the run"
code:
  - ninho/telas/src/financas
status: pronto
---

# Tela de finanças

## What it does, and what not

- The month's transactions with month arrows; `?mes=AAAA-MM` opens a month, else today's
  (`src/financas/Financas.tsx:13-17`). `Linha` opens one row to correct or undo its subcategory
  (`src/financas/Linha.tsx:44`, `:58-80`).
- "Há edições não aplicadas" shows while the edits are pending, nothing is applying and no apply error
  shows (`src/financas/Financas.tsx:123-125`).
- "Aplicar" asks the server for the job and follows it until it ends (`src/financas/aplicar.ts:1-4`).
- Client of `/api/financas`: `src/financas/api.ts:39-51`. Money arrives in reais as a JSON number
  and is rounded only on screen (`src/financas/api.ts:7-9`, `src/financas/formato.ts`).
- It has its own loading, not `useDados`; it uses `pedir` and `Logo` from
  [Comum às telas](casa.telasNinho.comumTelas.md). It does not do what the PC Finanças app does
  beyond this (df-8x0m.23.19).

## Rules and invariants

- One apply never becomes two: `iniciar` and `retomar` return `null` while one is running
  (`src/financas/aplicar.ts:64-85`, `:94-99`), and a follow error retries the same id
  (`src/financas/aplicar.ts:101-124`).
- The run id is kept in `localStorage` (`ninho.aplicar.run_id`) until the end, so a reloaded page
  resumes it (`src/financas/Financas.tsx:36`, `:81-86`, `src/financas/aplicar.ts:136-147`).
- A 401 stops following (no retry without a session); a 404 or 422 forgets the id
  (`src/financas/aplicar.ts:46-50`). Switching to another module does not stop it: the screen stays
  mounted (`src/App.tsx:109-113`). Logging out or losing the session stops following; the id stays,
  and the run goes on on the server (`src/financas/Financas.tsx:81-86`, `src/financas/aplicar.ts:36-38`).

## How to run and test

`npm test` runs `src/financas/{api,aplicar,formato,Linha}.test.ts`; browser test
`e2e/tela.spec.ts:590-636` (correct, apply, see the new category) and `e2e/entrar.spec.ts:191-210`
(after Sair nothing asks about the run). Commands: [commands.md, "The ninho screen"](../commands.md).

## Known traps

- The browser test applies on a scratch copy after `finance_demo` (`playwright.config.ts:49-51`);
  never against prod data.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| [Casca](casa.telasNinho.casca.md) → Finanças: mounts the screen (`arquitetura/componentes-telas.c4:77`) | none; TS import |
| Finanças → [ninho server](casa.ninho.servidor.md) (`/api/financas`), which hands it to [Finanças no ninho](casa.ninho.financasNinho.md) (`arquitetura/componentes-ninho.c4:77`) | [server-modules](../architecture-v2/server-modules.md); corrections: [edits](../architecture-v2/edits.md); the run: [engine-interface](../architecture-v2/engine-interface.md) |
| Finanças → Comum às telas (TS import) | none |

Target (`financasTelasAlvo`): the arrow goes straight to the finance module
(`arquitetura/componentes-alvo.c4:751`); it gets what the PC Finanças app has, in the order the owner chooses
(df-8x0m.23.19); whether edits work offline is df-8x0m.23.8.
