---
topic: "Tela dos desejos"
read_when: "When changing the Desejos screen of the ninho: its parts per person and Nós dois, editing a wish, notes and links, or the surprise gift"
code:
  - ninho/telas/src/desejos
status: pronto
---

# Tela dos desejos

## What it does, and what not

- Reads `/api/desejos` and `/api/pessoas` together (`src/desejos/Desejos.tsx::lerDados`); the parts are
  one per person and "Nós dois" (`src/desejos/api.ts::partes`, `::DOS_DOIS`).
- Opens on the last part used on this device, else the part of who logged in, else Nós dois
  (`src/desejos/api.ts::parteInicial`); the part is kept in `localStorage` key `ninho.desejos.parte`, and the
  screen just forgets without storage (`src/desejos/api.ts::lerParteGuardada`, `::guardarParte`).
- Create, edit title, move part, mark fulfilled, delete, add and delete notes, mark and unmark the
  gift: the client is `src/desejos/api.ts`, `::lerDesejos` to `::desmarcarPresente`; the screen's description is
  `src/desejos/Desejos.tsx:11-17`. The behaviour in full: [commands.md, "The ninho screen"](../commands.md).
- Loading and re-reading come from `useDados` ([Comum às telas](casa.telasNinho.comumTelas.md)).

## Rules and invariants

- A note is a link only when the server says so, and its text goes in `href` as text, never as built
  HTML (`src/desejos/Desejos.tsx::TextoDaAnotacao`).
- The gift mark only shows what the server sends (`presente` is null for the owner) and is never
  optimistic (`src/desejos/Desejos.tsx::MarcaDoPresente`, `src/desejos/api.ts::acaoDoPresente`); the secret is the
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
