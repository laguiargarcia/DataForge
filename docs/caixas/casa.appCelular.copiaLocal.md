---
topic: "Cópia local e fila"
read_when: "When making the ninho app work without network: the on-device copy of what screens show and the queue of offline changes (df-8x0m.23.8)"
code:
  - ninho/telas/src/guarda
status: pronto
---

# Cópia local e fila

## What it does, and what not

- It is the part of [Comum às telas](casa.telasNinho.comumTelas.md) that works without a network, drawn as its own
  box (`ninho/telas/src/guarda/`), and the one owner of the local copy, the queue and its sending, the list of
  refused changes and the service worker. What it holds, how the queue syncs and which screens join is decided in
  [mobile-client](../architecture-v2/mobile-client.md) (df-8x0m.23.8); df-4x4ht built it, one child bead per part.
- **Built: the local copy** (`src/guarda/copia.ts`, df-4x4ht.1), with the signatures below.
  - `::guardaDe` gives a person's store: one IndexedDB database per person, the person's id in its name, so two
    people on one phone never read each other's copy. The database is opened by the first read or write, so a
    browser that refuses IndexedDB shows there, as a rejected `ler` or `gravar`.
  - `::Guarda` writes a value under a key with the version of its shape and the time it was read from the server
    (`gravar`: now, unless the caller passes `lidaEm`), and reads it back with that time (`ler`). A value written
    under an older version goes through the caller's `migrar`; with no `migrar`, one that returns `undefined`, or
    a value written under a newer version, `ler` answers `undefined`.
  - The first write of a page asks the browser once to keep the storage (`navigator.storage.persist()`,
    `::pedirParaManter`); refused, failing or absent, the write goes on.
  - `::quemEntrouPorUltimo` and `::lembrarQuemEntrou`: a record of the device, outside the per-person
    databases, with the last person who logged in (`null` after they left). The shell writes it at each answer
    about who is in and reads it when the server gives none (`src/sessao.tsx::useSessao`, df-4x4ht.6;
    [Casca](casa.telasNinho.casca.md)).
- **Built: knowing there is no network** (`src/pedido.ts::semResposta`, in Comum às telas): true for the
  `::SemResposta` that `pedir` throws when the `fetch` rejected or the `prazo` ran out, and for a 5xx; false for a
  refusal and for any other error (a body that is not JSON, a defect of the caller), so a bug never reads as "no
  network".
- **Built: the service worker** (df-4x4ht.5). The build writes `dist/sw.js` (Workbox, through `vite-plugin-pwa` in
  `ninho/telas/vite.config.ts`) with the list of the build's files of both pages (HTML, JS, CSS, fonts, icons, the
  calendar's manifest). Once a page has opened with a network, the same address opens without one: `/` and
  `/calendario/` each get their own page, whatever the query (`?tela=`). It answers nothing else: a request to
  `/api` always goes to the network, and no answer of the server is ever kept by it. There is one service worker,
  at the root (`/sw.js`, scope `/`), registered by both pages through `src/guarda/Versao.tsx::Versao`, which
  `src/main.tsx` and `src/calendario/main.tsx` mount beside the app. A new build is downloaded in the background and
  waits: `src/guarda/Versao.tsx::Versao` then shows "Há uma versão nova." with "Depois" and "Atualizar" at the top
  of the page, over the header, away from the field and the buttons each screen keeps at the bottom. Only the
  touch on "Atualizar" swaps the version and reloads the page, so an open form is not lost. "Depois" takes the
  notice away until the page opens again; without the touch, the new version comes in the next time the app is
  opened with no page of the old one left. The service worker is one for every open page (ninho, the calendar,
  another tab), so the swap asked in one reaches all of them: only the page that got the touch reloads, and the
  others keep the notice, where the touch then only reloads. A page the service worker does not control yet (the
  first opening on a device) is not told of the swap: there the touch asks for it and reloads at once.
- **Built: the queue** (`src/guarda/fila.ts`, df-4x4ht.2), with the signatures below. The shell turns the sending on for who is in (below).
  - `::enfileirar` keeps a change in the person's database, beside the copy (the object stores `fila` and
    `recusadas`, `src/guarda/copia.ts::FILA`), with who made it, when, the sentence the person reads if it is
    refused (`descricao`) and an `op_id`: the `id` the body of a creation (a `POST`) carries, else a new
    `src/guarda/fila.ts::novoId`. The key the database gives each entry grows, and that is the order. The two stores came with
    `src/guarda/copia.ts::VERSAO_DO_BANCO` 2: a database the older screens made keeps its copy. The device's
    record has no queue and stays at version 1 (`::VERSAO_DO_APARELHO`), so a page with the older screens goes
    on writing who logged in.
  - `src/guarda/fila.ts::enviar` sends the entries of who is in, oldest first, one at a time, each with a deadline of 15 s. The
    `op_id` goes as `/api/calendario` already takes it: in the JSON body of a `POST`, `PATCH` or `PUT`, and in
    the query (`?op_id=`) of a `DELETE`, which has no body. Sent again with the same `op_id` (the answer was
    lost), the server applies it once.
  - Before each change it asks `GET /api/eu`, with its own deadline, and goes on only when the id is the
    person's: who the server sees is the cookie, which belongs to the whole browser, and another tab may have
    changed person, in the middle of a sending too. With an empty queue it asks nothing.
  - No answer (no network, the deadline, a 5xx) or a 401: the entry stays and the sending stops at it. Any other
    refusal (403, 404, 409, 422) takes the entry out of the queue into the refused ones, with the status and the
    server's message, in one transaction, and the sending goes on. A `DELETE` answered 404 counts as done.
  - One sending at a time in a page: a request that arrives while one runs waits for it and makes one more pass.
    Two tabs may still send the same entry at once: the `op_id` makes the server apply it once, and one
    refused to both goes to the refused ones once (`::tirar`).
  - The first `enfileirar` of a page asks the browser to keep the storage, as the first write of the copy does
    (`src/guarda/copia.ts::pedirParaManter`): the queue is what cannot be read again from the server.
  - `src/guarda/fila.ts::ligarEnvio` sends when the app opens, when the page comes back to the front (`visibilitychange`), when the
    network comes back (`online`) and after each `enfileirar`; with the app closed nothing is sent. It returns how
    to turn it off (the person left).
  - `::pendentes` and `::recusadas` read the two lists, `::dispensar` takes a refused one out, and
    `::aoMudarAFila` tells a listener of each change made in this page.
- **Built: a screen that reads the copy and queues its changes** (`src/guarda/leitura.ts` and
  `ninho/telas/src/dados.ts::useDados`, df-4x4ht.3).
  - `src/guarda/leitura.ts::lerComCopia` reads from the server and writes the answer in the copy. With no answer
    (`src/pedido.ts::semResposta`) it gives the copy, with `daCopia` true and the time the copy left the server;
    with no copy, or on a refusal, it throws the error of the read. A read that has a copy waits the server for
    `src/guarda/leitura.ts::PRAZO` (4 s), so a mute server (Tailscale off) falls to the copy in seconds; a read
    with no copy has no deadline, as before. A device that cannot read or write the copy is a device without one.
  - `ninho/telas/src/dados.ts::useDados` takes a fifth argument, `copia` (`src/guarda/leitura.ts::Copia`): whose
    the data is and, for each part of the value its `ler` gives, the resource of the server that part is. It is
    stable, as `ler` is (a `useMemo` on the person's id). The screen of one shopping list, whose `ler` gives
    `{ itens, listas, historico }`, passes (`src/lista/api.ts::PARTES`):

    ```ts
    { pessoa: eu.id, partes: {
      itens: { chave: 'lista/itens', versao: 1 },
      listas: { chave: 'lista/listas', versao: 1 },
      historico: { chave: 'lista/historico', versao: 1 },
    } }
    ```

  - The copy is by resource of the server, not by screen: the index of the lists and the screen of one list are
    two `useDados` of different shapes that give the same `chave` and `versao` for the items, and each shows what
    the other stored. A part is a whole resource, never a piece of it: the screen reads all the wishes and filters
    the ones of its list, so a list created without a network opens with no error.
  - `src/guarda/leitura.ts::lerPartes` makes one `ler` for the whole value and keeps each part under its key.
    With no answer every part comes from the copy, and one part with no copy is the error of today. The value is a
    copy when any part is, and as old as its oldest part.
  - **Send before reading again.** While the person has a change in the queue, the screen shows the copy and does
    not read the server: the copy holds the result of the change, the server does not yet, and after a reload
    nothing can apply the change again over a fresh read (the `antes` is a function, and the queue does not keep
    it). An answer of the server that crossed a change of the person is not written in the copy: the server may
    have read before it applied the change. Crossed with the queue (it arrives with a change in the queue, or its
    request left before the queue of this page changed), the copy is what comes back, since it has the result of
    the change. Crossed only with a change that went straight to the server (one still on its way, or one that
    came back after the request left), the answer itself comes back, as a screen with no copy would show it: the
    copy may not have that change. With a change in the queue and no whole copy to show, the screen shows what
    the server has and writes nothing.
  - `alterar(acao, antes?, naFila?, depois?)`: with `naFila` (a `src/guarda/fila.ts::Mudanca`) and `antes`, on a screen
    with `copia`, the change shows at the touch, goes into the queue and is done again over the copy
    (`src/guarda/leitura.ts::mudarPartes` runs `antes` on what the copy holds and writes each part it changed,
    with the `lidaEm` that part had), without waiting for the server; `acao` is not called, and the screen is not
    `ocupado`. The changes go into the queue and the copy one at a time, in the order of the touches, and a read
    asked meanwhile waits for them: it is newer than the touch and would find the change neither in the queue nor
    in the copy, and the screen would lose it until the queue left (df-4x4ht.20). With a part of the screen missing from the copy there is nothing to run `antes` over, and nothing
    is written: another screen of the same resource sees the change after the queue leaves. So `antes` runs twice, on the screen's value and on the copy's, and must depend only on the value
    it is given. The queue is written before the copy: a
    page that dies between the two still sends a change the copy does not show, never the other way round. A queue
    that cannot keep the change (IndexedDB refused) sends it as a screen with no copy does, through `acao`. With
    no `naFila`, no `antes` or no `copia`, the change goes straight to the server, as it always did.
  - A change that goes straight to the server on a screen with `copia` is done again over the copy, with its
    `antes`, when the server accepts it (`src/guarda/leitura.ts::mudarDireto`): a later read that falls to the
    copy (the phone unlocked with no network, the stamp with a change still in the queue) still shows it. One with
    no `antes` cannot be done again: the copy has it only after the next read of the server. The read that closes
    such a change does not swap the screen for the copy: with no answer the screen keeps what it shows and says
    the re-read failed, as a screen with no copy does (`src/guarda/leitura.ts::Lida` carries the `erro` of the
    read that fell to the copy); with another change of the person still in the queue, the screen stays as it is
    and reads when the queue empties. One that fails shows the copy, which does not have it.
  - With a `carimbo`, a read that fell to the copy does not count the stamp as seen: the next round reads again.
  - When the queue of the person empties (the last change was sent, or refused), the screen reads the server
    again (`src/guarda/fila.ts::aoMudarAFila`). A change refused while others still wait stays on the screen until
    they leave too.
  - `src/guarda/leitura.ts::podeGuardar` says whether this browser keeps the copy and the queue. It is false
    in the Safari of an iPhone or iPad with ninho not installed on the home screen (`navigator.standalone` is
    `false` only there; installed it is `true`, and the Android shell and a PC browser do not have it): Safari
    erases what a site stored after 7 days without use, and the queue would be lost (df-4x4ht.7). False, `copia`
    and `naFila` change nothing: no copy is read or written, a change goes straight to the server and fails
    without a network, as before, and the screen says nothing of its own about it (Lucas, 2026-12-26).
- **Built: what the person sees of it** (df-4x4ht.4): the "no network" notice, the refused changes, and the shell
  turning the sending on.
  - `src/guarda/rede.ts::useSemRede` is true after a request with no answer or after the browser's `offline`, and
    false after an answered request, a refusal included. `src/pedido.ts::aoResponder` tells of each request of
    `::pedir`. No answer: the `fetch` rejected, the body stopped half way (`::pedir` throws `::SemResposta` for it
    too), the `prazo` ran out, or a 5xx came
    without the ninho's `detail` (the 502 of `tailscale serve` in a deploy). A 5xx with the `detail` is the ninho
    answering (Pluggy is down, `ninho/financas/rotas.py`): the network is fine, though `src/pedido.ts::semResposta` still
    reads it as no answer for whoever decides to show the copy or to send again. A request left with no answer
    says nothing when an answer arrived after it left: a read left hanging with the network off gives up minutes
    after the network is back, and is older news than the answer. Never by `navigator.onLine`:
    with Tailscale off the browser says there is a network and the ninho server does not answer. The browser's
    `online` only makes it ask who is in (`src/eu.ts::lerEuOuNinguem`) when it is true, and the answer decides;
    without that, a notice would stay on a screen that asks nothing until the person's next touch.
  - **The notice** sits in the corner of every screen's header, in the place of the logo, which comes back with
    the network (`src/Canto.tsx::Canto`, of Comum às telas; the Ajustes and "Meus presentes" included, and a test
    keeps any screen but the entry one, where nobody is in, from drawing the logo outside it): "Sem rede" and, when changes of the person wait,
    "N a enviar". The header is stuck to the top of every screen, so the notice is always in sight, moves nothing
    (the logo keeps its room under it) and covers nothing. Below 360 px, where the logo does not fit either, a
    crossed-out cloud. A screen reader hears "Sem rede. N mudanças esperam o envio." from a polite live region.
    How many wait comes from the shell, which counts the queue of who is in (`src/guarda/rede.ts::useEsperam`,
    again at each change of the queue, `::useDaFila`) and gives it to the screens (`::Esperam`). Turned down: a band over the
    whole page (the headers are stuck to the top and would go under it), a strip over the bottom bar (the field
    and the buttons of each screen sit there, at a height four files write down) and a toast like the new
    version's (that one is a question with two buttons; this is a state that may last a whole trip).
  - **The refused changes** show at the top of the page, over the header, where the new-version notice shows
    (which goes over it when both are there): `src/guarda/Recusadas.tsx::Recusadas`, mounted by the shell for
    who is in. One at a time, the oldest first: the sentence of the change (`descricao`), "Não foi feito:" with
    the server's message, "E mais N." when others wait behind it, and "Dispensar", which takes it out
    (`src/guarda/fila.ts::dispensar`) and shows the next. In the alert colours of the identity, said at once to a
    screen reader (an assertive live region). It stays until dismissed, across reloads.
  - **The sending** is on while somebody is in: the shell calls `src/guarda/rede.ts::useEnvio` with who is in,
    which turns `src/guarda/fila.ts::ligarEnvio` on for that person and off when they leave or another comes in.
    The calendar's page turns nothing on: it queues nothing (its changes have their own resend).
- **Built: Compras without a network** (df-4x4ht.11, df-4x4ht.12, [Tela da lista de compras](casa.telasNinho.listaTelas.md)):
  the index and the screen of one list pass their `copia`, and the changes to the lists and to the items of a
  list go into the queue. It is the screen to copy from: each change is one `Mudanca` written in the screen's `api.ts`, which the
  queue sends, or the screen itself where nothing is kept.
- **Built: Desejos without a network** (df-4x4ht.13, df-4x4ht.14, df-4x4ht.18, [Tela dos desejos](casa.telasNinho.desejosTelas.md)):
  the index and the screen of one list pass their `copia` (`src/desejos/api.ts::PARTES`), and the changes to the
  lists and to the wishes of a list go into the queue. The gift goes into the queue too, and its `antes` writes
  the request on the wish, never a mark (`src/desejos/api.ts::pedidoDoPresente`): the screen says what was asked
  until a server read replaces the copy, since only the server decides the mark.
- **Built: Finanças reads its copy** (df-4x4ht.15, [Tela de finanças](casa.telasNinho.financasTelas.md)): every read
  that fills a part goes through `ninho/telas/src/financas/leitura.ts::lerGuardando`, which calls `lerComCopia` with the
  store of who logged in, one key for each route with what the read asks for (`src/financas/api.ts::COPIA`), and
  writes to an older copy the answer that came after the deadline, which `lerComCopia` drops, and hands it to the
  part, which shows it in place of the copy (df-4x4ht.16). After a write the part
  does not show the copy until the server answers a read: with no answer it is a failed re-read. It does
  not use `useDados` nor the queue: a change of another module waiting in the queue does not hold a Finanças read on
  the copy.
- **Built: Finanças only reads without a network** (df-4x4ht.16): a part whose read came from the copy, or opened
  while `src/guarda/rede.ts::useSemRede` says there is no network, shows a notice with the time of the copy and has
  what writes off, except the editor already open, which stays to say its own failed save; when the notice of the
  shell goes off the parts read again, at most once in 10 s
  (`ninho/telas/src/financas/leitura.ts::useRede`, `::ENTRE_VOLTAS`).

The signatures other code builds on (`src/guarda/copia.ts`, `src/guarda/fila.ts`, `src/guarda/leitura.ts`,
`src/guarda/rede.ts`, `src/dados.ts`, `src/pedido.ts`):

```ts
guardaDe(pessoaId: string): Guarda
type Guarda = {
  gravar<T>(chave: string, versao: number, valor: T, lidaEm?: string): Promise<void>
  ler<T>(chave: string, versao: number, migrar?: (antigo: unknown, de: number) => T | undefined): Promise<Lido<T> | undefined>
}
type Lido<T> = { valor: T; lidaEm: string }   // lidaEm: when it was read from the server, an ISO instant by the phone's clock
quemEntrouPorUltimo(): Promise<Eu | null>
lembrarQuemEntrou(eu: Eu | null): Promise<void>
semResposta(e: unknown): boolean              // src/pedido.ts
aoResponder(ouvinte: (respondido: boolean) => void): () => void   // src/pedido.ts: each request of pedir, answered or not
class ErroPedido { status: number; doNinho: boolean }             // doNinho: the message is the server's detail

// src/guarda/rede.ts
useSemRede(): boolean                         // any screen may ask: the header's corner does, for the notice
useEnvio(eu: Eu | null): void                 // the shell only
useEsperam(pessoaId: string | null): number   // the shell only; the screens read the context Esperam
useRecusadas(pessoaId: string): Recusada[]    // for Recusadas

// src/guarda/fila.ts
type Mudanca = { metodo: string; rota: string; corpo?: object; descricao: string }   // rota as pedir takes it: "api/lista/itens/abc"
type Pendente = Mudanca & { op_id: string; pessoa: string; feitaEm: string }
type Recusada = Pendente & { status: number; mensagem: string }
novoId(): string                              // a UUID in 32 hex digits
enfileirar(pessoaId: string, mudanca: Mudanca): Promise<void>
enviar(eu: Eu): Promise<void>
ligarEnvio(eu: Eu): () => void
pendentes(pessoaId: string): Promise<Pendente[]>
recusadas(pessoaId: string): Promise<Recusada[]>
dispensar(pessoaId: string, op_id: string): Promise<void>
aoMudarAFila(ouvinte: () => void): () => void

// src/guarda/leitura.ts
type Lida<T> = { valor: T; daCopia: boolean; lidaEm: string; erro?: unknown }   // erro: of the read with no answer, when that is why the copy came
type Parte = { chave: string; versao: number }            // the server's resource ('lista/itens') and the version of its shape
type Copia<T> = { pessoa: string; partes: { [P in keyof T]: Parte } }
podeGuardar(): boolean
lerComCopia<T>(guarda: Guarda, chave: string, versao: number, ler: () => Promise<T>): Promise<Lida<T>>
lerPartes<T>(copia: Copia<T>, ler: () => Promise<T>): Promise<Lida<T>>
mudarPartes<T>(copia: Copia<T>, mudar: (valor: T) => T): Promise<void>   // does a change of the person again over the copy
mudarDireto<T>(copia: Copia<T>, acao: () => Promise<unknown>, mudar?: (valor: T) => T): Promise<void>   // acao, then mudarPartes

// src/dados.ts
useDados<T>(aberta, ler, oQue, carimbo?, copia?: Copia<T>)
  // gives, besides what it gave: daCopia: boolean, lidaEm: string | null (null until the first read)
  // alterar(acao: () => Promise<unknown>, antes?: (valor: T) => T, naFila?: Mudanca, depois?: () => void): void
  // depois: what the screen does once the change is made (close a form, go back): kept in the queue and in the
  // copy, or accepted by the server when it went straight to it; never after a refusal
```

## Rules and invariants

The contract's "What crosses": [mobile-client](../architecture-v2/mobile-client.md).

- A person's data is only in that person's database (`src/guarda/copia.ts::guardaDe`).
- `lidaEm` is the phone's clock and only says how old a copy is; the clock that decides a conflict is the server's.
  Whoever writes over a copy the result of a change made without a network passes the `lidaEm` the copy had: the
  data is no newer than that read.
- A value is stored as IndexedDB clones it: what a screen read from the server as JSON, never a function or a class.
- A person's queue leaves only in that person's session, in the order the changes were made, one at a time
  (`src/guarda/fila.ts::enviar`).
- No queued change disappears in silence: it is applied, it waits, or it is in the refused list until the person
  dismisses it (`src/guarda/fila.ts::dispensar`).
- A route a screen queues must take the `op_id` and apply it once (`ninho/servidor/operacoes.py::uma_vez`).
- An answer of the server never goes over the copy while the person has a change in the queue
  (`src/guarda/leitura.ts::lerPartes`), and the queue is written before the copy
  (`ninho/telas/src/dados.ts::useDados`).
- The copy holds what the server last said plus the changes of the person that are in the queue or that the server
  accepted since, each done again over it, one at a time (`src/guarda/leitura.ts::mudarPartes`); never a change
  still on its way straight to the server, which may fail.
- A change that goes into the queue does not run its `acao`: what a screen did after the server answered (closing
  a form, offering Desfazer with the ids the server gave) it does itself when it queues.

## How to run and test

`cd ninho/telas && npx vitest run src/guarda/copia.test.ts src/pedido.test.ts`. The tests run on `fake-indexeddb`:
each one starts on an empty device, and `abrirPagina` loads the module again over the same IndexedDB, as a page
reopened does.

The queue: `npx vitest run src/guarda/fila.test.ts`, over a fake server (who the cookie says is in, whether the
network is there, the answer to each change) and the same fake IndexedDB.

The reading with the copy and the screen that queues: `npx vitest run src/guarda/leitura.test.ts src/dados.test.tsx`.
The deadline tests fake only `setTimeout` (the fake IndexedDB runs on `setImmediate`) and do not wait with Testing
Library's `waitFor`, which itself waits on `setTimeout`. A test that loads the modules again (`abrirPagina`) makes
its errors from the `../pedido` it loaded then: the `SemResposta` of a static import is another class, and
`semResposta` does not know it. `dados.test.tsx` cannot load modules again (React would be loaded twice): each
test has a new person, whose database is an empty device.

The notice, the refused changes and the sending: `npx vitest run src/guarda/rede.test.ts
src/guarda/Recusadas.test.tsx`, over a fake server and the real queue on the fake IndexedDB. What the requests said
stays in the module (`rede.test.ts` cannot load it again, React would be loaded twice): each test starts from an
answered request. In a browser, `e2e/semrede.spec.ts` cuts the network with a change in the queue (the notice and
its count), brings it back (the server refuses the change, which shows until dismissed) and leaves a capture of
each in `test-results/`. A whole screen without a network: `e2e/semrede-compras.spec.ts`, `e2e/semrede-desejos.spec.ts` and `e2e/semrede-financas.spec.ts`, with the service worker
on (the reloaded page comes from it, the data from the copy).

The service worker: `npx vitest run src/guarda/Versao.test.tsx` (the notice, over a fake registration), and in a
browser `npm run build && npx playwright test e2e/semrede.spec.ts` (open, cut the network, reload: the page mounts
from the service worker, and a request to `/api` fails; and a new version: the notice covers nothing at the bottom,
"Depois" takes it away, "Atualizar" reloads only the page that got the touch. To play a deploy the test changes
`dist/sw.js` and puts it back, since the browser's own request for it does not pass through `page.route`). That the server hands out `sw.js` with `no-cache`:
`tests/ninho/test_telas.py`.

## Known traps

- One connection per database is kept while the page lives (`src/guarda/copia.ts::abrir`). A change of
  `VERSAO_DO_BANCO` (a new object store) reaches a phone where a page with the older screens may still be open: that
  page drops its connection so the newer one does not wait for it, and from then on its own reads and writes fail.
  Whoever calls the copy treats a failure as no copy.
- Playwright's `page.route` does not see a request a service worker answers, and the browser tests fake `/api`
  with it: every spec runs with service workers blocked, except `e2e/semrede*.spec.ts`, which run in a project of
  their own with it on (`ninho/telas/playwright.config.ts`). A browser test of a screen without a network is a new
  `e2e/semrede-<screen>.spec.ts`.
- The screens are built with `base: './'`, and the plugin would register `./sw.js`, which from `/calendario/` is
  another file with a narrower scope: `vite.config.ts` gives the plugin a `base` of `/`.
- With the service worker on, a deploy reaches an open phone only after the touch on "Atualizar" or a reopen: until
  then the old screens talk to the new server. `sw.js` is served with `no-cache`
  (`ninho/servidor/app.py::tela`), so the browser sees the new one at the next load.
- `npm run dev` registers no service worker; only the build has one.
- A service worker stays on a phone until another replaces it. To take it out of every phone, deploy a build with
  `selfDestroying: true` in the plugin's options (`vite.config.ts`): the new `sw.js` unregisters itself and drops
  its caches.
- The pages have no manifest and no `apple-mobile-web-app-capable`: on the iPhone the icon of the home screen opens
  ninho as a web app (`navigator.standalone` true) because iOS 26 and later do so for any site ("Open as Web
  App", on by default). An icon that opens with Safari's bar is plain Safari, and there nothing is kept
  (`src/guarda/leitura.ts::podeGuardar`). Not checked on a real phone.
- Not checked on a real phone: the service worker in the iPhone's Safari and inside the Android shell's WebView
  (df-4x4ht.17, df-8x67l).
- A 5xx without the ninho's `detail` counts as no answer (a deploy stops the server), so a route that breaks with
  a bare 500 also lights "Sem rede" until the next answered request.
- A request left with no answer does not light the notice when an answer arrived after it left
  (`src/pedido.ts::pedir`, `respostas`). So a real drop that catches a request sent before the last answer
  (Finanças opens with several reads, the months are answered, Tailscale drops, the transactions fail) shows only
  when the next request fails.
- With Tailscale turned back on while the app stays in front, the browser fires no `online`: the notice leaves
  and the queue goes at the next request, the next change, or when the app comes back to the front.
- A change in the queue is written in two steps, the queue and then the copy. A re-read that lands in the few
  milliseconds between them (the page coming back to the front at the tap) sees a change in the queue and shows
  the copy, which does not have it yet: the item of that tap leaves the screen until the next read. Seen only in a
  test that fired the re-read by hand. A screen that leaves at the change (the screen of a list, deleted from its
  own edit, goes back to the index, which reads) must not land there: it leaves in the `depois` of `alterar`,
  which runs after both steps.
- A change shows on the screen at the touch, before the queue has written it (an IndexedDB write, tens of
  milliseconds). A page closed or reloaded in that window loses the change: neither the queue nor the server has
  it. Seen in a browser test that reloaded right after the tap (df-4x4ht.13); such a test waits for the server to
  have the change before it reloads.
- The record of the device stores `Eu` as it was read (`VERSAO_DE_EU`); a change to the shape of `Eu` raises it.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| Cópia local → Casca (the type `Eu`; the queue, and the notice when the browser says the network is back, ask who is in the session, `src/eu.ts::lerEuOuNinguem`) | none |
| Casca, App do calendário → Cópia local (each `main.tsx` mounts `Versao`, which registers the service worker; the shell keeps and reads who logged in last, turns the sending on, counts what waits and mounts the refused changes, `src/App.tsx::App`; the calendar makes the id of each change with the queue's `novoId`) | none |
| Cópia local → Comum às telas (the buttons' classes, `src/listas.tsx::classeBotao`, `::classeDiscreto`; the queue sends through `src/pedido.ts::pedir`; the reading knows there is no network by `src/pedido.ts::semResposta`, the notice by `::aoResponder`) | none |
| Comum às telas → Cópia local (`src/dados.ts::useDados` reads through `src/guarda/leitura.ts::lerPartes` and queues with `src/guarda/fila.ts::enfileirar`; `src/listas.tsx::mudarListas` gives it the `Mudanca` of a list; the header's corner shows the notice, `src/Canto.tsx::Canto`) | none |
| [Compras](casa.telasNinho.listaTelas.md) → Cópia local (the `copia` of the index and of one list, the `Mudanca` of each change to the lists and to the items, `src/guarda/fila.ts::novoId`, `src/guarda/leitura.ts::podeGuardar`) | [mobile-client](../architecture-v2/mobile-client.md) |
| Cópia local → [Lista de compras](casa.ninho.lista.md) (the queue sends the changes to `/api/lista`, each with its `op_id`) | [server-modules](../architecture-v2/server-modules.md); [mobile-client](../architecture-v2/mobile-client.md) |
| [Desejos](casa.telasNinho.desejosTelas.md) → Cópia local (the `copia` of the index and of one list, the `Mudanca` of each change to a wish, to a list and to the gift, `src/guarda/fila.ts::novoId`) | [mobile-client](../architecture-v2/mobile-client.md) |
| Cópia local → [Lista de desejos](casa.ninho.desejos.md) (the queue sends the changes to `/api/desejos`, each with its `op_id`) | [server-modules](../architecture-v2/server-modules.md); [mobile-client](../architecture-v2/mobile-client.md) |
| [Finanças](casa.telasNinho.financasTelas.md) → Cópia local (each read through `src/guarda/leitura.ts::lerComCopia`, a read value the screen changes through `::mudarPartes`, and `::podeGuardar`; the store is `src/guarda/copia.ts::guardaDe`; whether there is a network, to turn off what writes, is `src/guarda/rede.ts::useSemRede`) | [mobile-client](../architecture-v2/mobile-client.md) |
