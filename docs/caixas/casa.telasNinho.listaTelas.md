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
  the items still to buy, then the bought ones struck through; a tap marks or unmarks, ✕ deletes,
  "Limpar comprados" moves this list's bought items to its history at once, with "Desfazer" for a few
  seconds (`src/desfazer.tsx::useDesfazer`); the history, collapsed at the end, has "Comprar de novo" on
  each text not already on the list (`src/lista/Lista.tsx::Linha`, `::Lista`, df-ah1t0).
- The field clears at once and keeps the focus for the next item, and the item shows at the top of the ones to
  buy at the tap, with an id made on the phone (`src/lista/Lista.tsx::Lista`, `src/guarda/fila.ts::novoId`).
- Who added an item goes on the item's own line, smaller, and only when it is not the person looking
  (`src/lista/Lista.tsx::Linha`): every row is one line, so more items fit on the first screen.
- `src/lista/api.ts`, `::lerListas` to `::lerHistorico`, is the client of `/api/lista`; `::separar` keeps one
  list's items and splits to-buy and bought in the server's order.
- Loading, re-reading on open and on page visible, and every ~10 s while visible when `/api/lista/carimbo`
  changed (another person's change shows up without leaving the screen, df-7xeyb), and the optimistic mark/delete come from
  `useDados` ([Comum às telas](casa.telasNinho.comumTelas.md)). The behaviour in full:
  [commands.md, "The ninho screen"](../commands.md).
- **Without a network** (df-4x4ht.11, df-4x4ht.12, [Cópia local e fila](casa.appCelular.copiaLocal.md)): the index and the
  screen of one list give `useDados` their `copia` (`src/lista/api.ts::PARTES`: the lists, the items and the
  history, each a resource of the server), so both open from what the phone read last, a reloaded page included.
  On the screen of one list, adding (the field, a frequent item, "Comprar de novo"), marking, unmarking, deleting,
  "Limpar comprados" and its "Desfazer" show at the tap and wait in the queue, which sends them when the network
  is there: none waits for the server, and the screen is never busy with them. Each is written once, as the
  queue's `Mudanca` with the sentence the person reads if the server refuses it ("Acrescentar pão", "Marcar leite
  como comprado", "Limpar os comprados de Mercado"; `src/lista/api.ts::adicionar` to `::desfazerLimpeza`). One
  the server refuses shows in the shell's refused changes, and the next read takes it off the screen.
  - "Limpar comprados" sends the ids of the bought items the person saw, so one that the other person marks
    before the change reaches the server stays on the list; "Desfazer" is offered at the tap, with those items.
  - The history in the copy changes only with a read of the server: an item cleared without a network shows in
    "Comprar de novo" after the queue leaves.
  - In a browser that keeps nothing (the iPhone's plain Safari, `src/guarda/leitura.ts::podeGuardar`) the same
    changes go straight to the server (`src/dados.ts::mandar`): a refused item puts its text back in the
    field, and "Desfazer" of a clearing is offered when the server answers, with the items it cleared.
  - The lists themselves go the same way (df-4x4ht.12), from the index and from the edit on top of a list's
    screen: creating (the list gets an id made on the phone and goes to the end of the lists), changing name, icon and colour, pinning, archiving and deleting show at the tap and wait in the
    queue (`src/lista/api.ts::criarLista`, `::editarLista`, `::apagarLista`; what the screen and the copy show
    is `src/listas.tsx::comLista` and `::semLista`, shared with Desejos). Each edit carries only the fields the person changed, so the other
    person's change to the same list stays. A list created without a network opens and takes items before the
    network is back: the queue sends the list first, then its items. Deleting a list the other person put an
    item in is refused by the server: it shows in the refused changes and the list comes back at the next read.
  - What the screen does once a change of a list is made (close the form, close the edit, go back to the index)
    is the `depois` of `useDados`'s `alterar` (`src/listas.tsx::mudarListas`, the one way the screens of Compras and of Desejos change
    a list): it runs with the change kept in the queue and in the copy, a few milliseconds after the tap, so the
    index a deleted list's screen goes back to reads the copy already without it; where nothing is kept, only
    when the server did it, so a refusal there leaves the form open with the notice.
  - The index reads the history too, which it does not show (`src/lista/api.ts::lerCompras`, the one read of
    both screens): the screen of a list shows its copy whole, so a list opens without a network on a phone that
    only ever opened the index.

## Rules and invariants

- `LIMITE` (200) mirrors `LIMITE` of `ninho/lista/itens.py` and caps the field
  (`src/lista/api.ts::LIMITE`, `src/lista/Lista.tsx::Lista`).
- The history, the frequent items and the suggestions leave out what is already on the list, compared
  without accents nor case (`src/lista/api.ts::chave`, `::foraDaLista`); the history shows the 30
  bought last (`src/lista/Lista.tsx::LIMITE_HISTORICO`).
- Under the field, a row of one-tap buttons (df-w96xp): with the field empty, "Frequentes", the items
  bought most often; while typing, "Sugestões", the history's items that contain what was typed, without
  accents nor case ("acucar" finds "açúcar"), most bought first, 8 at most (`src/lista/api.ts::sugerir`).
  A tap adds the item as it was written: it goes on the list at the tap and so leaves the row, and two quick
  taps add it once.
- An item is added to the open list (`lista_id`), never to the server's default
  (`src/lista/api.ts::adicionar`).

## How to run and test

`npm test` runs `src/lista/api.test.ts`, `src/lista/Lista.test.tsx` and `src/lista/Indice.test.tsx` (the screen
of a list and the index over a fake server and the real copy and queue on `fake-indexeddb`: reopened without a
network, each change in the queue, the clearing and its undo, a list created and opened without a network, a
refused delete that brings the list back, the plain Safari); `npm run build && npx playwright test
e2e/semrede-compras.spec.ts` is the browser test of the contract, one test for the items and one for the lists
(cut the network, change, reload, bring it back, see the server and the refused change); browser tests `e2e/tela.spec.ts` "Compras abre no índice…" (the index, a new
list, an item that stays in its list, the counts, holding a row opens its edit, the pencil of a list's screen
renames it, deleting an empty list from its screen), "na Lista, adiciona um item…" (add, reload,
mark, clear, undo, buy again from the history), "na Lista, o campo vazio mostra os mais comprados…" (frequent items, a
suggestion without accents), "na Lista, um item que a outra sessão põe…" (the ~10 s re-read, with the field kept), "sem rede, na Lista o apagar espera na fila…" (a delete with no answer stays done and leaves when the network
is back), "na Lista, uma releitura sem resposta mantém os itens, da cópia…" (the notice of no network; a stale
read) and "na Lista, a primeira leitura que falha oferece Tentar de novo…" (a refused item shows in the refused
changes; two adds do not wait for the server). Commands:
[commands.md, "The ninho screen"](../commands.md).

## Known traps

- The list is shared: a stale answer must never undo a tap, which `useDados` guards
  (df-8x0m.23.20.7, [Comum às telas](casa.telasNinho.comumTelas.md)).
- A change is written as a `Mudanca` in `src/lista/api.ts` and sent by the queue or by `src/dados.ts::mandar`, never by a
  second function with the same route: the two ways would drift apart.
- The undo of a clearing that went through the queue carries every id the person saw, not the ones the server
  cleared (the answer comes later). Ana clears "leite" without a network, Beto clears it with one, Ana taps
  "Desfazer": her clearing does nothing on the server, and her undo brings back the "leite" Beto cleared.
- A mark made on the phone gets the phone's time (`comprado_em`) to place the item as the server will
  (`src/lista/api.ts::ordenar`); the next read brings the server's.
- The field takes no text before the list is on screen (`src/lista/Lista.tsx::Lista`): with nothing to change,
  `useDados` would send the item straight to the server, with no queue and no deadline.
- A refused add does not put the text back in the field when it went through the queue: the answer comes later,
  maybe on another screen, and the refused changes of the shell say it.
- The pencil of a list's screen, like its field, is off until the list is on screen
  (`src/listas.tsx::IconeQueEdita`): with nothing to change, `useDados` would send the edit straight to the
  server, with no queue and no deadline.
- When the server refuses a list created without a network, every item put in it is refused after it (the list
  does not exist there): one refused change for each.
- `src/listas.tsx::EdicaoNaTela` closes itself only for pinning and archiving. Closing after a save and going
  back after a delete are the module's (`::AcoesDaLista`): Compras does them when the change is kept in the queue, Desejos when the server
  answers.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| [Casca](casa.telasNinho.casca.md) → Compras: mounts the screen (`arquitetura/componentes-telas.c4::cascaHoje->listaTelasHoje`) | none; TS import |
| Compras → [Lista de compras](casa.ninho.lista.md) (`/api/lista`) | [server-modules](../architecture-v2/server-modules.md) |
| Compras → Comum às telas (TS import) | none |
| Compras → [Cópia local e fila](casa.appCelular.copiaLocal.md) (the `copia` of the index and of a list; the `Mudanca` of each change to the lists and to the items, `src/guarda/fila.ts::novoId`, `src/guarda/leitura.ts::podeGuardar`) | [mobile-client](../architecture-v2/mobile-client.md) |

Target: same box as `listaTelasAlvo`; nothing of it is left to build.
