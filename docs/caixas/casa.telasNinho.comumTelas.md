---
topic: "Comum às telas"
read_when: "When changing how a ninho screen calls the server, reacts to a 401 or a refusal, reads and re-reads its data, shows it loading, applies an optimistic change, offers Desfazer, shows the logo and the gear of the Ajustes, writes a date and time, closes what it opened with the phone's back, fires an action on a held finger, switches between the parts of a screen (the row and sliding the finger), or the index of lists that Compras and Desejos share"
code:
  - ninho/telas/src/Esqueleto.tsx
  - ninho/telas/src/Canto.tsx
  - ninho/telas/src/DoisToques.tsx
  - ninho/telas/src/Logo.tsx
  - ninho/telas/src/dados.ts
  - ninho/telas/src/desfazer.tsx
  - ninho/telas/src/listas.tsx
  - ninho/telas/src/partes.tsx
  - ninho/telas/src/pedido.ts
  - ninho/telas/src/pessoas.ts
  - ninho/telas/src/quando.ts
  - ninho/telas/src/segurar.ts
  - ninho/telas/src/voltar.ts
status: pronto
---

# Comum às telas

## What it does, and what not

- **`pedir`** (`src/pedido.ts::pedir`): one `fetch` with the browser's session cookie, the
  address (`api/...`) counted from the server's root (`::naRaiz`), so a page in another folder, the calendar's `/calendario/`, asks the same; JSON body (a `Blob` goes raw, with its own type: the PDF of a statement); a refusal throws `ErroPedido` with the server's `detail` or the HTTP status. With `prazo` (ms) it gives up on a server that does not answer; only what can send the same request again passes one: the calendar's
  changes, the queue (`src/guarda/fila.ts::enviar`), and the question of who is in and the leave (`src/eu.ts::lerEuOuNinguem`, `::sair`). With no network, with a body that stopped half way, or when the `prazo` runs out, it throws
  `src/pedido.ts::SemResposta`; `::semResposta` is true for that error and for a 5xx (a deploy stops the server and `tailscale
  serve` answers 502), and false for a refusal or any other error. The queue, the shell and the
  reads of the [local copy](casa.appCelular.copiaLocal.md) go by it (df-4x4ht). `::aoResponder` tells a listener of each
  request, answered (a refusal included, and a 5xx that brings the server's `detail`: `::ErroPedido`, `doNinho`) or not: the "no network" notice goes by it (`src/guarda/rede.ts::useSemRede`; what counts: [local copy](casa.appCelular.copiaLocal.md)).
- **401.** Besides refusing, it calls the shell's listener so the screens give way to "Quem é você?"
  (`src/pedido.ts::aoFicarSemSessao`, `::pedir`).
- **`segmento`** encodes an id as one path segment, `.` included (`src/pedido.ts::segmento`).
- **`useDados`** (`src/dados.ts::useDados`): read while the screen is `aberta`, re-read when the page
  becomes visible again and, with a `carimbo` (the Lista's and the calendar's), every `INTERVALO` (10 s) while visible when the
  stamp changed: not while a change is on its way, and a failure there shows nothing (df-7xeyb);
  `alterar` = change then re-read, `tentar` after a failed first load. With a fifth argument, `copia`, the screen
  goes on without a network: what it reads stays in the [local copy](casa.appCelular.copiaLocal.md), which it shows
  (`daCopia`, `lidaEm`) when the server gives no answer and while a change of the person waits in the queue; and
  `alterar` with `antes` and `naFila` shows the change, queues it and does not wait for the server (df-4x4ht.3;
  the shape of `copia` and the rules are in that doc); its `depois` runs once the change is kept in the queue and
  in the copy, or accepted by the server when it went straight to it, which is when a screen closes a form or
  goes back. `src/dados.ts::mandar` takes a `Mudanca` straight to the server: it is the `acao` of a change that
  also goes `naFila`, so the queue and the direct way send the same request. Compras and Desejos pass them
  (df-4x4ht.11 to df-4x4ht.14); the other screens not yet. Used by
  [Compras](casa.telasNinho.listaTelas.md), [Desejos](casa.telasNinho.desejosTelas.md), the
  [calendar](../architecture-v2/calendar.md) and the admin's panel of the [shell](casa.telasNinho.casca.md);
  [Finanças](casa.telasNinho.financasTelas.md) has its own loading.
- **Holding the finger** (`src/segurar.ts::useSegurar`, df-66255, df-2cxyr): half a second still on an element
  fires an action (Finanças' row selection, the edit of a Compras list in its index); the click of the lifting
  finger is not a tap, and a finger that moves is scrolling.
- **The phone's back** (`src/voltar.ts`, df-ezrzv): a screen calls `useVoltar(aberta, fechar)` for
  whatever it opens that has its own Voltar or Fechar (a list, a wish, an editor, a detail), and back
  calls `fechar`, the last opened first (one that returns `false` stays open: a sheet of the calendar while it sends); every change of the address goes through `mudarEndereco`.
  The rules are the shell's: [Casca](casa.telasNinho.casca.md), "The phone's back".
- **The people of the house** (`src/pessoas.ts::lerPessoas`, `GET /api/pessoas`, `{id, nome}` each): read by
  [Desejos](casa.telasNinho.desejosTelas.md) (whose a wish is) and [Finanças](casa.telasNinho.financasTelas.md)
  (the admin's "De quem", read by the shell). The Bancos part of Finanças reads it too, to name whose each bank and account is (df-qrc49.11), and the calendar, for the initial of whose an item is.
- **The parts of a screen** (`src/partes.tsx`, df-75a62): the row of pills (`::LinhaDePartes`: it scrolls sideways when
  it does not fit, the open part kept in view) and `::useTrocaDePartes`, used by [Finanças](casa.telasNinho.financasTelas.md)
  and by Listas ([Casca](casa.telasNinho.casca.md)). Sliding the finger sideways on the content (at least 60 px, more
  across than down: `::ladoDoGesto`) opens the next part (finger to the left) or the previous one, never past the ends.
  It does nothing when it starts in a field or in something that already scrolls sideways, nor while the module has a
  layer open (`src/voltar.ts::temCamada`: an open list, a detail, a part opened by the Ajustes). The gesture (`src/partes.tsx::useDeslizar`) and the
  entrance (`::entrarDeLado`) also serve the days of the [calendar](../architecture-v2/calendar.md), which has no parts. On any change of
  part the page goes back to the top and the content slides in from the side it came from (200 ms, none for
  reduced motion; each shell clips its screens sideways, `overflow-x-clip` in `src/App.tsx` and `src/calendario/Casca.tsx`, so the sliding part
  never widens the page). Tests: `src/partes.test.tsx`, `e2e/tela.spec.ts` "deslizar o dedo de lado…".
- **The index of lists** (`src/listas.tsx`, df-jck71.2), shared by [Compras](casa.telasNinho.listaTelas.md)
  and [Desejos](casa.telasNinho.desejosTelas.md): the page (`::IndiceDeListas`: sections, "+ Nova lista",
  archived ones collapsed, one list edited at a time), the row with its open count and no pencil: the held finger
  opens its edit ("Holding the finger", below; df-2cxyr, df-shar0), the new-list form (`::FormularioNovaLista`, which takes
  the module's extra fields as children and creates one list per tap: with the queue it closes a few milliseconds after the tap, and a second tap in between is ignored), the edit (name, icon and colour; pin, archive, delete an empty list,
  "Fechar"), on a list's screen the icon with a small pencil that opens it (`::IconeQueEdita`, which a screen may turn off while it has nothing to edit) and the edit there
  (`::EdicaoNaTela`: pinning or archiving closes it; closing after a save and going back to the index after a delete are the module's), `::IconeDaLista`,
  `::Voltar`, `::LIMITE_NOME`, and `::CORES`, each with its dark tone, and `::EscolhaDeCor`, which the calendar's tags use too.
  Each module gives its sections, its icons and what saving, marking and deleting a list do (`::AcoesDaLista`, the same for the index and for the edit on a list's screen), and may put an entry on top
  (`topo`: Desejos' "Meus presentes"); under the title goes the row of the types of list (`partes`).
  A change to the lists goes through `::mudarListas`, the one way the index and the screen of a list of both
  modules make it (shown at the tap and redone in the copy with `::comLista` or `::semLista`, queued, or sent
  straight where nothing is kept; df-4x4ht.12, df-4x4ht.14), and the sentence a refused edit shows is `::oQueMudaNaLista`.
- **Near the thumb** (`src/listas.tsx::PertoDoPolegar`, df-8p78f): what a list screen adds with ("+ Nova lista"
  of both indexes, the new-item field of Compras and of a Desejos list) is fixed just above the bottom bar
  and, with the keyboard open, just above it (`::folgaDoTeclado`, from `visualViewport`); the page leaves
  `::classeFolgaDoPolegar` at its end so the last row is not under it. Its height changes (Compras' suggestions
  come and go), so it publishes it as `--altura-do-polegar` on the screen, which that padding and the
  Desfazer notice (below) read. The calendar's sheet uses only the height of the keyboard (`::useFolgaDoTeclado`).
- **Two taps** (`src/DoisToques.tsx::DoisToques`, df-szrn9, df-qrc49.9), for what has no Desfazer (Trocar de pessoa,
  disconnecting a bank): the first tap turns the button into its question ("Trocar?") in the alert tone and tells a
  screen reader what the second does; with no second tap within `::PRAZO_DO_SEGUNDO_TOQUE` (4 s) it goes back.
- **Desfazer instead of confirming** (`src/desfazer.tsx::useDesfazer`, df-ah1t0): `oferecer(mensagem,
  desfazer, fazer?)` shows a notice above the bottom bar and what is near the thumb with "Desfazer" for `::DURACAO` (8 s); a new one
  replaces it. Without `desfazer` the notice only says what happened, with no button (every change of the calendar but a deletion). The time stops while the pointer or the focus is on the notice, and a notice that appears from nothing
  never starts stopped (df-haihx). Without `fazer` the action is already done and undoing is the caller's: [Compras](casa.telasNinho.listaTelas.md)
  (clearing the bought items) and the [calendar](../architecture-v2/calendar.md) (deleting an item). With `fazer` the action waits (df-d0b9v): the screen only hides what it removes, and
  `fazer` runs once when the notice ends without Desfazer (time out, replaced, or the screen leaves), so Desfazer
  loses nothing, not even what another person wrote on the item; a page killed inside the 8 s keeps the item, and a
  refusal that comes after the screen left is not shown (the item is back the next time it opens). Used by
  [Desejos](casa.telasNinho.desejosTelas.md) (deleting a wish) and [Categorias](casa.telasNinho.financasTelas.md)
  (deleting a rule or a category).
- **`Esqueleto`** (`src/Esqueleto.tsx::Esqueleto`, df-3it6m): what every screen shows while its first read is on the way,
  the shell and each part of Finanças included: cream bars the size of the rows to come, in an `output` (role=status) whose
  only text is "Carregando…" for a screen reader. The bars pulse only without `prefers-reduced-motion`. `linhas` sets how many
  rows, `destaque` opens with a big total as Resumo, Investimentos and Conferência do, `className` the surface (a card by default; empty inside a section that is already one).
- **`Logo`** imports `ninho/identidade/logo-ninho.svg` and keeps its ratio, as the identity says
  (no recolour, stretch or split) (`src/Logo.tsx::Logo`).
- **The header's corner** (df-kzeez): every module header ends with `Canto`, the gear that opens the
  shell's Ajustes and the logo (`src/Canto.tsx::Canto`). The shell gives the way in through
  `::AjustesDaCasca` (`abrir`, `voltarAosAjustes`, the part of Finanças the Ajustes asked for, and `alertas` /
  `alertar`, the entries that light the gear's red dot, `::Bolinha`);
  outside the shell (a component test) there is no gear. Below 360 px (the 320 px iPhone) the logo
  leaves the corner, and every module title is `::CLASSE_TITULO` (30 px, down to 24 px on narrow
  screens), so the longest title ("Investimentos") fits beside the corner. A page opened from the Ajustes
  uses `::TituloDosAjustes`: "‹ Ajustes" and the logo on one row (`Canto` with `engrenagem={false}`: no gear on a
  page the Ajustes opened, df-fjyxz), the title on the next.
  The Ajustes page itself and "Meus presentes" end their header with the same `Canto` without the gear.
  While the server does not answer, the logo gives its place to the "no network" notice of the
  [local copy](casa.appCelular.copiaLocal.md), with how many changes wait (`src/guarda/rede.ts::useSemRede`, `::Esperam`;
  below 360 px a crossed-out cloud): the header stays the same size (df-4x4ht.4).
  `src/Canto.tsx::BotaoVoltar` is the header's one back button (the lists' `src/listas.tsx::Voltar` included).
- **When something happened** (`src/quando.ts::diaEHora`, df-xca50): an instant as "10/12 às 14:32"
  in the device's zone, never "há N dias". Used by
  [Finanças](casa.telasNinho.financasTelas.md) (the last good run) and the admin's panel of the
  [shell](casa.telasNinho.casca.md) (backup and deploy).
- A screen that passes no `copia` to `useDados` needs the network; Compras passes one
  (`src/lista/Lista.tsx::Lista`, `src/lista/Indice.tsx::Indice`) and so does Desejos
  (`src/desejos/Desejos.tsx::Desejos`, `src/desejos/Listas.tsx::Listas`).

## Rules and invariants

- A 401 of a request sent under an older session warns nobody (`src/pedido.ts::epoca`, `::sessaoMudou`, `::pedir`).
- Only the latest read counts; a change also invalidates reads in flight (`src/dados.ts::useDados`).
- A failed re-read keeps what is on screen and shows a notice; the error state with "Tentar de novo"
  is for the first load only (`src/dados.ts::useDados`).
- An optimistic change (`antes`) sent straight to the server is undone when both the change and the re-read
  fail, e.g. offline (`src/dados.ts::useDados`, df-8x0m.23.22.7). One that went into the queue (`naFila`, on a
  screen with `copia`) stays: the queue sends it later.

## How to run and test

`npm test` in `ninho/telas` runs `src/pedido.test.ts`, `src/pessoas.test.ts`, `src/desfazer.test.tsx` and `src/dados.test.tsx` (`useDados`: the stamp, the copy and the queue); `useDados` is also covered through the browser
tests of `e2e/tela.spec.ts` "sem rede, na Lista e nos Desejos o apagar espera na fila…" (offline: the queued change stays), "no Safari do iPhone fora da tela de início…" (a change sent straight and refused is undone) and
"na Lista, uma releitura sem resposta mantém os itens, da cópia…" (stale read); the `Logo` by "a página servida mostra o logo do ninho e tem os ícones da identidade"; the `Esqueleto` by "enquanto o Resumo não chega, a tela mostra o esqueleto…". The index of lists is tested through each module's index (`src/lista/Indice.test.tsx`, `src/desejos/Listas.test.tsx`): the fake server and the cases the two have alike (pin, rename and archive; a refused delete; the browser that keeps nothing) are written once, in `src/test/indice.ts`. Commands:
[commands.md, "The ninho screen"](../commands.md).

## Known traps

- `vite.config.ts:10-11`: `npm run dev` must be allowed to read `../identidade`, outside the folder,
  or the logo breaks.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| Casca (with the admin's panel), Compras, Desejos, Finanças, the calendar → Comum (TS import) | none |
| Comum → [Cópia local e fila](casa.appCelular.copiaLocal.md) (`src/dados.ts::useDados` reads through the copy and queues the change a screen marks; `src/listas.tsx::mudarListas` takes the `Mudanca` of a list to it; `src/Canto.tsx::Canto` shows its "no network" notice) | none |

The model draws no HTTP arrow from this box: `pedido.ts` carries the HTTP calls of the other boxes,
whose arrows leave the file that writes the route (`arquitetura/componentes-telas.c4:9`, and the arrows `::cascaHoje->servidorHoje`, `::listaTelasHoje->listaHoje`, `::calendarioTelasHoje->calendarioHoje`, `::desejosTelasHoje->desejosHoje`, `::desejosTelasHoje->servidorHoje`, `::financasTelasHoje->financasNinhoHoje`).

Target (`comumTelasAlvo`): the same.
