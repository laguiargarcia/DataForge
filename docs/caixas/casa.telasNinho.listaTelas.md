---
topic: "Tela da lista de compras"
read_when: "When changing the Compras screens of the ninho: the index of shopping lists (creating, editing, pinning, archiving, deleting a list), the screen of one list, adding, marking, deleting or clearing its items, or how it re-reads"
code:
  - ninho/telas/src/lista
status: pronto
---

# Tela da lista de compras

## What it does, and what not

- The module (server id `lista`, the part "Compras" of Listas in the bar, `src/TelaDeListas.tsx`; [Casca](casa.telasNinho.casca.md)) opens on the index of the
  shopping lists (`src/lista/Indice.tsx::Indice`, df-jck71.2): pinned lists on top, then the others,
  archived ones collapsed at the end (`src/lista/api.ts::indice`), each with its icon, colour, name and
  how many items are still to buy. "+ Nova lista" asks name, icon and colour. The index has no pencil
  (df-2cxyr): holding the finger on a row for half a second (`src/segurar.ts::useSegurar`) opens its edit,
  which changes them, pins, archives, deletes an empty list and closes with "Fechar"; the click of the finger
  lifting does not open the list. No owners: the lists are everyone's. The page, the row,
  the form and the edit are shared with Desejos ([Comum às telas](casa.telasNinho.comumTelas.md),
  `src/listas.tsx`). The index stays mounted and hidden while a list is open and re-reads on coming back.
- A tap on a list opens its screen (`src/lista/Lista.tsx::Lista`): "Voltar para as listas", its icon
  and name on top (as the server sends it now, else as the index gave it); the icon carries a small pencil
  and is the button "Editar <name>" (df-2cxyr), which opens the same edit as the index above the items:
  saving or pinning or archiving closes it, deleting the empty list goes back to the index, and the phone's back closes it; a field with "Adicionar" at the
  bottom, near the thumb (`src/listas.tsx::PertoDoPolegar`, df-8p78f);
  the items still to buy, by aisle in the order of `CORREDORES`, each aisle with how many are still to buy
  and those without one at the end (no headings while no item has an aisle; `src/lista/api.ts::porCorredor`,
  df-mjn1g), each row with its aisle to change; then the bought ones struck through; a tap marks or unmarks, ✕ deletes,
  "Limpar comprados" moves this list's bought items to its history at once, with "Desfazer" for a few
  seconds (`src/desfazer.tsx::useDesfazer`); the history, collapsed at the end, has "Comprar de novo" on
  each text not already on the list (`src/lista/Lista.tsx::Linha`, `::Lista`, df-ah1t0).
- The field clears at once and keeps the focus for the next item; a refusal puts the text back
  (`src/lista/Lista.tsx::Lista`).
- Who added an item goes on the item's own line, smaller, and only when it is not the person looking
  (`src/lista/Lista.tsx::Linha`): every row is one line, so more items fit on the first screen.
- `src/lista/api.ts`, `::lerListas` to `::lerHistorico`, is the client of `/api/lista`; `::separar` keeps one
  list's items and splits to-buy and bought in the server's order.
- Loading, re-reading on open and on page visible, and every ~10 s while visible when `/api/lista/carimbo`
  changed (another person's change shows up without leaving the screen, df-7xeyb), and the optimistic mark/delete come from
  `useDados` ([Comum às telas](casa.telasNinho.comumTelas.md)). The behaviour in full:
  [commands.md, "The ninho screen"](../commands.md).
- Does not work offline today: no local copy, no queue (`src/dados.ts:3-6`).

## Rules and invariants

- `LIMITE` (200) mirrors `LIMITE` of `ninho/lista/itens.py` and caps the field
  (`src/lista/api.ts::LIMITE`, `src/lista/Lista.tsx::Lista`).
- The history, the frequent items and the suggestions leave out what is already on the list, compared
  without accents nor case (`src/lista/api.ts::chave`, `::foraDaLista`); the history shows the 30
  bought last (`src/lista/Lista.tsx::LIMITE_HISTORICO`).
- Under the field, a row of one-tap buttons (df-w96xp): with the field empty, "Frequentes", the items
  bought most often; while typing, "Sugestões", the history's items that contain what was typed, without
  accents nor case ("acucar" finds "açúcar"), most bought first, 8 at most (`src/lista/api.ts::sugerir`).
  A tap adds the item as it was written; it waits while a change is on its way, so two quick taps add it once.
- An item is added to the open list (`lista_id`), never to the server's default
  (`src/lista/api.ts::adicionar`).

## How to run and test

`npm test` runs `src/lista/api.test.ts`; browser tests `e2e/tela.spec.ts` "Compras abre no índice…" (the index, a new
list, an item that stays in its list, the counts, holding a row opens its edit, the pencil of a list's screen
renames it, deleting an empty list from its screen), "na Lista, adiciona um item…" (add, reload,
mark, clear, undo, buy again from the history), "na Lista, o campo vazio mostra os mais comprados…" (frequent items, a
suggestion without accents), "na Lista, cada item vai para um corredor…" (aisles and their counts), "na Lista, um item que a outra sessão põe…" (the ~10 s re-read, with the field kept), "sem rede, apagar falha e a releitura também…" (offline and failed re-read) and "na Lista, uma
releitura que falha mantém os itens…" (a failed re-read keeps the items; a stale read). Commands:
[commands.md, "The ninho screen"](../commands.md).

## Known traps

- The list is shared: a stale answer must never undo a tap, which `useDados` guards
  (df-8x0m.23.20.7, [Comum às telas](casa.telasNinho.comumTelas.md)).

## Who it talks to

| Arrow | Contract |
| --- | --- |
| [Casca](casa.telasNinho.casca.md) → Compras: mounts the screen (`arquitetura/componentes-telas.c4::cascaHoje->listaTelasHoje`) | none; TS import |
| Compras → [Lista de compras](casa.ninho.lista.md) (`/api/lista`) | [server-modules](../architecture-v2/server-modules.md) |
| Compras → Comum às telas (TS import) | none |

Target (`listaTelasAlvo`): offline, it shows the [local copy](casa.appCelular.copiaLocal.md) and
queues the changes (df-8x0m.23.8).
