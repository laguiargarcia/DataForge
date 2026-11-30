---
topic: "Tela da lista de compras"
read_when: "When changing the Compras screen of the ninho: adding, marking, deleting or clearing items, or how it re-reads the shared list"
code:
  - ninho/telas/src/lista
status: pronto
---

# Tela da lista de compras

## What it does, and what not

- The screen titled "Compras" (module id `lista`, `src/App.tsx:23`): a field with "Adicionar", the
  items still to buy, then the bought ones struck through; a tap marks or unmarks, ✕ deletes,
  "Limpar comprados" asks once on screen (`src/lista/Lista.tsx:20-40`, `:60-80`, `:109-117`).
- The field clears at once and keeps the focus for the next item; a refusal puts the text back
  (`src/lista/Lista.tsx:48-60`).
- `src/lista/api.ts:19-33` is the client of `/api/lista`; `separar` splits to-buy and bought in the
  server's order.
- Loading, re-reading on open and on page visible, and the optimistic mark/delete come from
  `useDados` ([Comum às telas](casa.telasNinho.comumTelas.md)). The behaviour in full:
  [commands.md, "The ninho screen"](../commands.md).
- Does not work offline today: no local copy, no queue (`src/dados.ts:3-6`).

## Rules and invariants

- `LIMITE` (200) mirrors `LIMITE` of `ninho/lista/itens.py` and caps the field
  (`src/lista/api.ts:16-17`, `src/lista/Lista.tsx:76`).
- The confirmation of "Limpar comprados" is dropped when nothing is bought any more
  (`src/lista/Lista.tsx:63-65`).

## How to run and test

`npm test` runs `src/lista/api.test.ts`; browser tests `e2e/tela.spec.ts:108-166` (add, reload,
mark, clear), `:477-521` (offline) and `:523-588` (failed re-read). Commands:
[commands.md, "The ninho screen"](../commands.md).

## Known traps

- The list is shared: a stale answer must never undo a tap, which `useDados` guards
  (df-8x0m.23.20.7, [Comum às telas](casa.telasNinho.comumTelas.md)).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| [Casca](casa.telasNinho.casca.md) → Compras: mounts the screen (`arquitetura/componentes-telas.c4:67`) | none; TS import |
| Compras → [Lista de compras](casa.ninho.lista.md) (`/api/lista`) | [server-modules](../architecture-v2/server-modules.md) |
| Compras → Comum às telas (TS import) | none |

Target (`listaTelasAlvo`): offline, it shows the [local copy](casa.appCelular.copiaLocal.md) and
queues the changes (df-8x0m.23.8).
