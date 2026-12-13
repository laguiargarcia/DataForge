---
topic: "Tela dos desejos"
read_when: "When changing the Desejos screens of the ninho: the screen of one list (back, title, moving to another list), editing a wish, notes and links, or the surprise gift"
code:
  - ninho/telas/src/desejos
status: pronto
---

# Tela dos desejos

## What it does, and what not

- The screen of one list (`src/desejos/Desejos.tsx::Desejos`) gets the list the index opened and
  `aoVoltar`; it reads that list's wishes, the lists and the people together (`/api/desejos?lista=`,
  `/api/desejos/listas`, `/api/pessoas`) and shows the list as the server sends it now, else as the
  index gave it. Whoever mounts it keys it by the list id, so another list starts afresh.
- "Mover para" offers this list and the others not archived (`src/desejos/api.ts::destinos`), each
  with its owner (`::donoDaLista`); a moved wish leaves the screen on the tap.
- Create, edit title, move to another list, mark fulfilled, delete, add and delete notes, mark and unmark the
  gift: the client is `src/desejos/api.ts`, `::lerDesejos` to `::desmarcarPresente`; the screen's description is
  `src/desejos/Desejos.tsx:11-18`. The behaviour in full: [commands.md, "The ninho screen"](../commands.md).
- Loading and re-reading come from `useDados` ([Comum às telas](casa.telasNinho.comumTelas.md)).

## Rules and invariants

- A note is a link only when the server says so, and its text goes in `href` as text, never as built
  HTML (`src/desejos/Desejos.tsx::TextoDaAnotacao`).
- The gift mark only shows what the server sends (`presente` is null for the owner) and is never
  optimistic; "Vou dar este" shows only on a 'desejos' list of another person (`src/desejos/Desejos.tsx::MarcaDoPresente`, `src/desejos/api.ts::acaoDoPresente`); the secret is the
  server's ([people-and-visibility](../architecture-v2/people-and-visibility.md), "The first hidden
  data").
- The limits mirror `ninho/desejos/desejos.py` (`src/desejos/api.ts::LIMITE_TITULO` and the two after it).

## How to run and test

`npm test` runs `src/desejos/api.test.ts`; browser tests `e2e/tela.spec.ts` "nos Desejos, cria um desejo dos dois…"
(create, link, move, fulfil, delete), "o presente-surpresa…" (the gift, seen by two people), "nos Desejos,
o Enter antes de os desejos chegarem…" (an Enter before the load) and "nos Desejos, um título recusado…"
(refused title, long text, collapsed Realizados). Commands: [commands.md, "The ninho screen"](../commands.md).

## Known traps

- An open card is keyed by id and fulfilled state, so a wish fulfilled by the other person closes
  instead of opening inside the collapsed archive (`src/desejos/Desejos.tsx::Desejos`).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| [Casca](casa.telasNinho.casca.md) → Desejos: mounts the screen (`arquitetura/componentes-telas.c4::cascaHoje->desejosTelasHoje`) | none; TS import |
| Desejos → [Desejos](casa.ninho.desejos.md) (`/api/desejos`) | [server-modules](../architecture-v2/server-modules.md); the gift: [people-and-visibility](../architecture-v2/people-and-visibility.md) |
| Desejos → [ninho server](casa.ninho.servidor.md) (`/api/pessoas`) | [people-and-visibility](../architecture-v2/people-and-visibility.md) |
| Desejos → Comum às telas, Casca (`Eu`) | none; TS import |

Target (`desejosTelasAlvo`): the same.
