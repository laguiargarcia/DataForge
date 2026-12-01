---
topic: "Tela de finanças"
read_when: "When changing the Finanças screen of the ninho: the month's transactions, correcting a subcategory, the pending-edits notice, or applying and following the run"
code:
  - ninho/telas/src/financas
status: pronto
---

# Tela de finanças

## What it does, and what not

- The month's transactions; `?mes=AAAA-MM` opens a month, else today's
  (`src/financas/Financas.tsx::mesInicial`). `Linha` opens one row to correct or undo its subcategory
  (`src/financas/Linha.tsx::Linha`).
- The month switcher (arrows and a select) offers only the months `GET /api/financas/meses` returns;
  if that read fails the arrows go one calendar month at a time (`src/financas/filtro.ts::vizinho`,
  `::opcoesDeMes`). Moving to another month clears the search and filters.
- Search (description, ignoring case and accents) and the filters by category and by account type are
  applied on the device over the loaded month (`src/financas/filtro.ts::filtrar`, `::categoriasDe`,
  `::contasDe`), as in the PC app (`workspaces/GetFinance/apps/financas/src/transacoes.ts`).
- "Há edições não aplicadas" shows while the edits are pending, nothing is applying and no apply error
  shows (`src/financas/Financas.tsx::Financas`).
- "Aplicar" asks the server for the job and follows it until it ends (`src/financas/aplicar.ts::Aplicador`).
- Client of `/api/financas`: `src/financas/api.ts`, `::lerTransacoes`, `::lerMeses` to `::andamento`. Money arrives in reais as a JSON number
  and is rounded only on screen (`src/financas/api.ts::Transacao`, `src/financas/formato.ts`).
- It has its own loading, not `useDados`; it uses `pedir` and `Logo` from
  [Comum às telas](casa.telasNinho.comumTelas.md). It does not do what the PC Finanças app does
  beyond this (df-8x0m.23.19).

## Rules and invariants

- One apply never becomes two: `iniciar` and `retomar` return `null` while one is running
  (`src/financas/aplicar.ts::Aplicador`), and a follow error retries the same id (its `aoFalhar`,
  called by `seguir`).
- A request whose answer was lost does not become two either: "Tentar de novo" asks again and the
  server answers the run already going, which the screen follows; while another job holds the
  workspace the server's 409 text shows with "Tentar de novo"
  ([Finanças no ninho](casa.ninho.financasNinho.md), df-8x0m.23.57).
- The run id is kept in `localStorage` (`ninho.aplicar.run_id`) until the end, so a reloaded page
  resumes it (`src/financas/Financas.tsx::Financas`, `src/financas/aplicar.ts::guardaLocal`).
- A 401 stops following (no retry without a session); a 404 or 422 forgets the id
  (`src/financas/aplicar.ts::desconhecida`, `::semSessao`). Switching to another module does not stop it: the screen stays
  mounted (`src/App.tsx::App`). Logging out or losing the session stops following; the id stays,
  and the run goes on on the server (`src/financas/Financas.tsx::Financas`, `src/financas/aplicar.ts::Fim`).

## How to run and test

`npm test` runs `src/financas/{api,aplicar,filtro,formato,Linha}.test.ts`; browser test
`e2e/tela.spec.ts:590-636` (correct, apply, see the new category) and `e2e/entrar.spec.ts:191-210`
(after Sair nothing asks about the run). Commands: [commands.md, "The ninho screen"](../commands.md).

## Known traps

- The browser test applies on a scratch copy after `finance_demo` (`playwright.config.ts:49-51`);
  never against prod data.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| [Casca](casa.telasNinho.casca.md) → Finanças: mounts the screen (`arquitetura/componentes-telas.c4::cascaHoje->financasTelasHoje`) | none; TS import |
| Finanças → [ninho server](casa.ninho.servidor.md) (`/api/financas`), which hands it to [Finanças no ninho](casa.ninho.financasNinho.md) (`arquitetura/componentes-ninho.c4::servidorHoje->financasNinhoHoje`) | [server-modules](../architecture-v2/server-modules.md); corrections: [edits](../architecture-v2/edits.md); the run: [engine-interface](../architecture-v2/engine-interface.md) |
| Finanças → Comum às telas (TS import) | none |

Target (`financasTelasAlvo`): the arrow goes straight to the finance module
(`arquitetura/componentes-alvo.c4::financasTelasAlvo->financasNinhoAlvo`); it gets what the PC Finanças app has, in the order the owner chooses
(df-8x0m.23.19); whether edits work offline is df-8x0m.23.8.
