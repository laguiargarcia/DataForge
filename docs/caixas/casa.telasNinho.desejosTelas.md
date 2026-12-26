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
  "Dei" / "Ainda não dei". It uses the index's data (no read of its own); the step goes into the queue and the row
  shows what was asked in the button's place until the server answers ("Without a network", below).
- The screen of one list (`src/desejos/Desejos.tsx::Desejos`) gets the list the index opened and
  `aoVoltar`; it reads what the index reads (`src/desejos/api.ts::lerTudo`: the wishes of every list, the lists
  and the people, `/api/desejos`, `/api/desejos/listas`, `/api/pessoas`), shows the wishes of its list, and
  shows the list as the server sends it now, else as the index gave it. Whoever mounts it keys it by the list id,
  so another list starts afresh.
- "Mover para" offers this list and the others not archived (`src/desejos/api.ts::destinos`), each
  with its owner (`::donoDaLista`); a moved wish leaves the screen on the tap.
- Create, edit title, move to another list, mark fulfilled, delete, add and delete notes, mark, give and unmark the
  gift: the client is `src/desejos/api.ts`, `::lerDesejos` to `::pedidoDoPresente`; the screen's description is
  `src/desejos/Desejos.tsx:19-33`. The behaviour in full: [commands.md, "The ninho screen"](../commands.md).
- Loading and re-reading come from `useDados` ([Comum às telas](casa.telasNinho.comumTelas.md)).
- **Without a network** (df-4x4ht.13, df-4x4ht.14, df-4x4ht.18, [Cópia local e fila](casa.appCelular.copiaLocal.md)): the index and the
  screen of one list pass the same `copia` (`src/desejos/api.ts::PARTES`: the wishes, the lists and the people,
  each a whole resource) and show it when the server does not answer; a page reopened without a network reaches a
  list through the index. On the screen of one list every change to a wish shows at the touch and waits in the
  queue: creating one and adding a note (each with the id made on the phone, `src/guarda/fila.ts::novoId`), the
  title, moving, fulfilling, the priority, deleting a note and deleting the wish (queued when its Desfazer notice
  ends). Each is one `Mudanca` written in `src/desejos/api.ts` (`::adicionar` to `::desanotar`; a `PATCH`
  carries the one field changed), with the function that does it over the value the screen shows and over the copy
  (`::comDesejo`, `::mudado`, `::semDesejo`, `::comAnotacao`, `::semAnotacao`). A change the server refuses
  shows in the shell's refused list. The lists themselves go the same way, from the index and from the edit on top
  of a list's screen, as in [Compras](casa.telasNinho.listaTelas.md): creating (the list gets an id made on the
  phone, its owner and whom it is hidden from, and goes to the end of its owner's group), changing name, icon and
  colour, pinning, archiving and deleting the empty one show at the tap and wait in the queue
  (`src/desejos/api.ts::criarLista`, `::editarLista`, `::apagarLista`; what the screen and the copy show and
  the one way both screens change a list are the shared `src/listas.tsx::comLista`, `::semLista` and
  `::mudarListas`). Each edit carries only the fields the person changed. A list created without a network opens
  and takes wishes before the network is back: the queue sends the list first, then its wishes. The new-list form
  closes and the edit on a list's screen closes or goes back to the index with the change kept in the queue and in
  the copy; in a browser that keeps nothing, only when the server did it, so a refusal there leaves the form open
  with the notice.
- **The gift without a network** (df-4x4ht.18): "Vou dar este", "Não vou mais dar", "Dei" and "Ainda não dei", on
  the card and in "Meus presentes", go into the queue like any change (`src/desejos/api.ts::VOU_DAR`,
  `::NAO_VOU_MAIS_DAR`, `::DEI`, `::AINDA_NAO_DEI`, each a button label and its `Mudanca`), but the screen does
  not show them done: the wish on the screen and in the copy keeps the mark the server last sent and gains the
  request, the label of the button (`::pedidoDoPresente`, the field `pedido` of `Desejo`, which only the device
  writes). With a request on it, the card and the row of "Meus presentes" say what was asked, "Vou dar este: a
  enviar", in the place of the gift buttons, and "Meus presentes" keeps its count. A reloaded page says the same,
  since the request is in the copy. It stays until a read the server answered, which comes only with the person's
  queue empty (`src/dados.ts::useDados`): a request that already left the queue does not bring the old button
  back, also when the network drops with other changes still waiting. Then the screen shows the mark the server
  decided; a request it refused (the other person marked first: 409) shows in the refused list with its sentence ("Marcar que
  vou dar <title>") and the server's reason. Why not at the touch: the answer depends on what the other person did
  meanwhile, and a guessed mark could show the wrong person giving. In a browser that keeps nothing the request
  goes straight to the server, and a refusal shows as the notice of the screen, "Meus presentes" included (the
  index's notice is hidden under it).

## Rules and invariants

- A note is a link only when the server says so, and its text goes in `href` as text, never as built
  HTML (`src/desejos/Desejos.tsx::TextoDaAnotacao`). Until the server answers, a note just added shows in the part
  the same rule gives it on the phone (`src/desejos/api.ts::eLink`, the mirror of
  `ninho/desejos/desejos.py::e_link`); the next read of the server decides.
- A change shown at the touch leaves the wish where the next read will leave it: `src/desejos/api.ts::ordenar` is
  the order of `ninho/desejos/desejos.py::listar`.
- The copy is what the server answered to that person, kept in that person's database: a gift mark the person does
  not see is never in it, and a wish moved to a list of another owner loses the mark the screen showed, as on the
  server (`src/desejos/api.ts::movido`, `ninho/desejos/desejos.py::_mover`). The server also drops the mark of a
  wish moved to a list hidden from who marked it; the screen learns that at the next read.
- The gift goes into the queue behind what already waits (`src/desejos/Desejos.tsx::Desejos`, `marcar`): a wish
  created a moment ago is on the server when its mark arrives. The queue is the person's and goes out only in that
  person's session (`src/guarda/fila.ts::enviar`): a request for a gift never leaves in the session of someone who
  logged in on the same phone afterwards, and that person does not see it waiting.
- The new-item field takes no text and the pencil opens no edit until the list is on the screen: without it the
  change could not go into the queue and would go straight to the server, with no deadline (as in Compras).
- A closed wish shows its title and its marks (priority, gift), never its notes (df-haihx, asked by Lucas on
  2026-12-19: the list was too crowded). Open, it only shows (df-zfrqh, asked by Lucas on 2026-12-19): the notes in
  two parts (`src/desejos/Desejos.tsx::Parte`), "Descrição" (the notes that are not links) and "Link" (the ones the
  server says are links), each link showing at most 40 characters of its address without "https://" (the full
  address stays in `href`; `src/desejos/api.ts::linkCurto`), plus "Realizado" and the gift buttons. Its "Editar"
  brings the rest: a field per part, deleting a note, the title, "Mover para", the priority and deleting the wish;
  the phone's back or closing the wish puts them away. The link field adds "https://" to an address typed without it and sends nothing with a space inside
  (`src/desejos/api.ts::comoLink`); the server still stores one kind of note and decides which part each one is in.
- The gift mark only shows what the server sends (`presente` is null for the owner) and is never
  optimistic, in the queue included; "Vou dar este", then "Dei", show only on a list of another person (`src/desejos/Desejos.tsx::MarcaDoPresente`, `src/desejos/api.ts::passoDoPresente`); the secret is the
  server's ([people-and-visibility](../architecture-v2/people-and-visibility.md), "The first hidden
  data").
- The priority shows with its stars and its label in text ("Prioridade alta", média, baixa), never by colour
  alone, on every list (`src/desejos/Desejos.tsx::MarcaDaPrioridade`, `src/desejos/api.ts::PRIORIDADES`, df-gbrq9).
- What a list holds is called an item on the screen ("Novo item", "Apagar item", "Nenhum item…"): every list
  is of one kind (df-rlba6).
- The limits mirror `ninho/desejos/desejos.py` (`src/desejos/api.ts::LIMITE_TITULO` and the two after it).

## How to run and test

`npm test` runs `src/desejos/api.test.ts` and `src/desejos/Listas.test.tsx` (the index and the screen of a
list over a fake server, the real queue and the copy on a fake IndexedDB: a list created, edited, pinned, archived
and deleted without a network, the gift waiting in the queue without its mark on the card and in "Meus presentes",
still said, with no button, after it left the queue and until the server answers a read (the network dropping
half way through the queue included), refused when the other person marked first and never sent in another
person's session, and the same in a browser
that keeps nothing); browser tests `e2e/tela.spec.ts` "nas Listas, cria um desejo dos dois…"
(create, link, move to another list, fulfil, delete), "nas Listas, cria uma lista dos dois…" (create,
pin, open, add, back, archive), "o presente-surpresa…" (the gift in its two steps, seen by two people), "nas Listas, um item de prioridade alta…" (the priority), "nas Listas, o campo
do item novo espera os desejos da lista chegarem…" (the field before the load), "nas Listas, um título recusado…"
(a queued title the server refuses, long text, collapsed Realizados), "no Safari do iPhone fora da tela de início…"
(where nothing is queued: a refused title and a refused description stay in their fields, with the notice),
"sem rede, na Lista e nos Desejos o apagar espera na fila…" (a delete queued with the server silent) and "nas Listas, \"Meus presentes\" no alto…" (the entry, its count and the two steps there). Commands: [commands.md, "The ninho screen"](../commands.md).

Without a network, with the service worker on: `npm run build && npx playwright test e2e/semrede-desejos.spec.ts`
(a wish created, noted, given a priority and another fulfilled with the network cut, the page reloaded, the
network back and the server holding it all; a second person on the same phone, who sees nothing of the copy
of the first, the gift marked for her included; and the index: a list hidden from a person created with the
network cut, opened and given a wish, another archived, the page reloaded, the network back, the server holding
it all and that person not seeing the hidden list; and the gift: "Vou dar este" on two wishes of another person
and "Dei" in "Meus presentes" with the network cut, the page reloaded saying the same, the network back with the
server holding two and the one another person marked first in the refused list).

## Known traps

- The headless Chromium of Linux (dev, CI) has no emoji font: the list icons show as empty boxes in
  its screenshots, while the phone draws them.
- An open card is keyed by id and fulfilled state, so a wish fulfilled by the other person closes
  instead of opening inside the collapsed archive (`src/desejos/Desejos.tsx::Desejos`).
- A gift request can go on saying "a enviar" when it is no longer waiting to be sent (df-4x4ht.18): the line leaves
  only with a read the server answered. When the read that follows the last change of the queue gets no answer,
  it stays with nothing left in the queue until the next read (the screen coming back to the front, or reopened);
  nothing re-reads when the network returns with the screen open and the queue empty. And when the server refused
  the request (409) and the network dropped before the rest of the queue went, the refused list already says "Não
  foi feito" while the card still says "a enviar", until the queue empties. No request is lost and no wrong mark
  shows in either case.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| [Casca](casa.telasNinho.casca.md) → Desejos: mounts the screen (`arquitetura/componentes-telas.c4::cascaHoje->desejosTelasHoje`) | none; TS import |
| Desejos → [Desejos](casa.ninho.desejos.md) (`/api/desejos`) | [server-modules](../architecture-v2/server-modules.md); the gift: [people-and-visibility](../architecture-v2/people-and-visibility.md) |
| Desejos → [ninho server](casa.ninho.servidor.md) (`/api/pessoas`) | [people-and-visibility](../architecture-v2/people-and-visibility.md) |
| Desejos → Comum às telas, Casca (`Eu`) | none; TS import |
| Desejos → [Cópia local e fila](casa.appCelular.copiaLocal.md) (the `copia` of the index and of one list, the `Mudanca` of each change to a wish, to a list and to the gift, `src/guarda/fila.ts::novoId`) | [mobile-client](../architecture-v2/mobile-client.md) |
