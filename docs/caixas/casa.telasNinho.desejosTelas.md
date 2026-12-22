---
topic: "Tela dos desejos"
read_when: "When changing the Desejos screens of the ninho (the part Desejos of 'Listas' in the bar): the index of lists by owner, creating and editing a list, the screen of one list (back, title, moving to another list), editing a wish, notes and links, or the surprise gift"
code:
  - ninho/telas/src/desejos
status: pronto
---

# Tela dos desejos

## What it does, and what not

- The module opens on the index (`src/desejos/Listas.tsx::Listas`, titled "Desejos": the part "Desejos" of Listas
  in the bar, `src/TelaDeListas.tsx`, [Casca](casa.telasNinho.casca.md); the module id stays `desejos`): pinned lists on top, then one group per owner and "Dos dois", archived
  ones collapsed at the end (`src/desejos/api.ts::indice`), each with its icon, colour, name, the
  person it is hidden from and its open items (`::contagem`, from `GET /api/desejos` of every list).
  "+ Nova lista" (at the bottom, near the thumb) asks name, icon, colour, type, owner and whom it is hidden from (`::escondivelDe`:
  never on a list of both). The index has no pencil (df-shar0): holding the finger on a row for half a
  second opens its edit (name, icon and colour, pin, archive, delete an empty list, "Fechar"), and on a
  list's screen the icon with a small pencil, "Editar <name>", opens the same edit above the items
  (`src/listas.tsx::IconeQueEdita`, `::EdicaoNaTela`; deleting goes back to the index). The index stays mounted and hidden while a list
  is open and re-reads on coming back. The page, the row, the form and the edit are shared with
  Compras (`src/listas.tsx`, [Comum às telas](casa.telasNinho.comumTelas.md)).
- "Meus presentes" (df-pgm5t), the fixed entry on top of the index (`src/desejos/Listas.tsx::EntradaDosPresentes`),
  says how many of my marks are still to give and opens `src/desejos/MeusPresentes.tsx::MeusPresentes`: the
  wishes I marked, grouped "Para <name>" by the list's owner, the ones still to give first
  (`src/desejos/api.ts::meusPresentes`, `::resumoDosPresentes`), each with "Falta dar" or "Dei", its list and
  "Dei" / "Ainda não dei". It uses the index's data (no read of its own); the step changes optimistically.
- The screen of one list (`src/desejos/Desejos.tsx::Desejos`) gets the list the index opened and
  `aoVoltar`; it reads that list's wishes, the lists and the people together (`/api/desejos?lista=`,
  `/api/desejos/listas`, `/api/pessoas`) and shows the list as the server sends it now, else as the
  index gave it. Whoever mounts it keys it by the list id, so another list starts afresh.
- "Mover para" offers this list and the others not archived (`src/desejos/api.ts::destinos`), each
  with its owner (`::donoDaLista`); a moved wish leaves the screen on the tap.
- Create, edit title, move to another list, mark fulfilled, delete, add and delete notes, mark, give and unmark the
  gift: the client is `src/desejos/api.ts`, `::lerDesejos` to `::desfazerDado`; the screen's description is
  `src/desejos/Desejos.tsx:16-27`. The behaviour in full: [commands.md, "The ninho screen"](../commands.md).
- Loading and re-reading come from `useDados` ([Comum às telas](casa.telasNinho.comumTelas.md)).

## Rules and invariants

- A note is a link only when the server says so, and its text goes in `href` as text, never as built
  HTML (`src/desejos/Desejos.tsx::TextoDaAnotacao`).
- A closed wish shows its title and its marks (priority, gift), never its notes (df-haihx, asked by Lucas on
  2026-12-19: the list was too crowded). Open, it only shows (df-zfrqh, asked by Lucas on 2026-12-19): the notes in
  two parts (`src/desejos/Desejos.tsx::Parte`), "Descrição" (the notes that are not links) and "Link" (the ones the
  server says are links), each link showing at most 40 characters of its address without "https://" (the full
  address stays in `href`; `src/desejos/api.ts::linkCurto`), plus "Realizado" and the gift buttons. Its "Editar"
  brings the rest: a field per part, deleting a note, the title, "Mover para", the priority and deleting the wish;
  the phone's back or closing the wish puts them away. The link field adds "https://" to an address typed without it and sends nothing with a space inside
  (`src/desejos/api.ts::comoLink`); the server still stores one kind of note and decides which part each one is in.
- The gift mark only shows what the server sends (`presente` is null for the owner) and is never
  optimistic; "Vou dar este", then "Dei", show only on a list of another person (`src/desejos/Desejos.tsx::MarcaDoPresente`, `src/desejos/api.ts::passoDoPresente`); the secret is the
  server's ([people-and-visibility](../architecture-v2/people-and-visibility.md), "The first hidden
  data").
- The priority shows with its stars and its label in text ("Prioridade alta", média, baixa), never by colour
  alone, on every list (`src/desejos/Desejos.tsx::MarcaDaPrioridade`, `src/desejos/api.ts::PRIORIDADES`, df-gbrq9).
- What a list holds is called an item on the screen ("Novo item", "Apagar item", "Nenhum item…"): every list
  is of one kind (df-rlba6).
- The limits mirror `ninho/desejos/desejos.py` (`src/desejos/api.ts::LIMITE_TITULO` and the two after it).

## How to run and test

`npm test` runs `src/desejos/api.test.ts`; browser tests `e2e/tela.spec.ts` "nas Listas, cria um desejo dos dois…"
(create, link, move to another list, fulfil, delete), "nas Listas, cria uma lista dos dois…" (create,
pin, open, add, back, archive), "o presente-surpresa…" (the gift in its two steps, seen by two people), "nas Listas, um item de prioridade alta…" (the priority), "nas Listas, o Enter
antes de os desejos da lista chegarem…" (an Enter before the load) and "nas Listas, um título recusado…"
(refused title, long text, collapsed Realizados), and "nas Listas, \"Meus presentes\" no alto…" (the entry, its count and the two steps there). Commands: [commands.md, "The ninho screen"](../commands.md).

## Known traps

- The headless Chromium of Linux (dev, CI) has no emoji font: the list icons show as empty boxes in
  its screenshots, while the phone draws them.
- An open card is keyed by id and fulfilled state, so a wish fulfilled by the other person closes
  instead of opening inside the collapsed archive (`src/desejos/Desejos.tsx::Desejos`).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| [Casca](casa.telasNinho.casca.md) → Desejos: mounts the screen (`arquitetura/componentes-telas.c4::cascaHoje->desejosTelasHoje`) | none; TS import |
| Desejos → [Desejos](casa.ninho.desejos.md) (`/api/desejos`) | [server-modules](../architecture-v2/server-modules.md); the gift: [people-and-visibility](../architecture-v2/people-and-visibility.md) |
| Desejos → [ninho server](casa.ninho.servidor.md) (`/api/pessoas`) | [people-and-visibility](../architecture-v2/people-and-visibility.md) |
| Desejos → Comum às telas, Casca (`Eu`) | none; TS import |

Target (`desejosTelasAlvo`): without a network it shows the [local copy](casa.appCelular.copiaLocal.md) and
queues its changes (df-4x4ht).
