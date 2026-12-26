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
  [mobile-client](../architecture-v2/mobile-client.md) (df-8x0m.23.8); df-4x4ht builds it, one child bead per part.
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
- **Built: the queue** (`src/guarda/fila.ts`, df-4x4ht.2), with the signatures below. No screen queues anything
  yet, and nothing calls `::ligarEnvio` yet (df-4x4ht.3 and df-4x4ht.4).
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
- **No screen uses the copy yet.** Every screen still needs the network: Lista and Desejos read through
  `ninho/telas/src/dados.ts::useDados`, Finanças through `ninho/telas/src/financas/api.ts::pedir`, all by `fetch`
  (`ninho/telas/src/pedido.ts::pedir`); offline, a change fails and the screen goes back to what it showed
  (`ninho/telas/src/dados.ts::useDados`, df-8x0m.23.22.7).
- Still to build (df-4x4ht): showing the person the list of refused changes, the "no network" notice, and
  each screen reading the copy and queuing its changes.

The signatures other code builds on (`src/guarda/copia.ts`, `src/guarda/fila.ts`, `src/pedido.ts`):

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

## How to run and test

`cd ninho/telas && npx vitest run src/guarda/copia.test.ts src/pedido.test.ts`. The tests run on `fake-indexeddb`:
each one starts on an empty device, and `abrirPagina` loads the module again over the same IndexedDB, as a page
reopened does.

The queue: `npx vitest run src/guarda/fila.test.ts`, over a fake server (who the cookie says is in, whether the
network is there, the answer to each change) and the same fake IndexedDB.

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
- Not checked on a real phone: the service worker in the iPhone's Safari and inside the Android shell's WebView
  (df-4x4ht.17, df-8x67l).
- The record of the device stores `Eu` as it was read (`VERSAO_DE_EU`); a change to the shape of `Eu` raises it.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| Cópia local → Casca (the type `Eu`; the queue asks who is in the session, `src/eu.ts::lerEuOuNinguem`) | none |
| Casca, App do calendário → Cópia local (each `main.tsx` mounts `Versao`, which registers the service worker; the shell keeps and reads who logged in last; the calendar makes the id of each change with the queue's `novoId`) | none |
| Cópia local → Comum às telas (the button's class, `src/listas.tsx::classeBotao`; the queue sends through `src/pedido.ts::pedir`) | none |

| Arrow (target) | Contract |
| --- | --- |
| Compras, Desejos → Cópia local (read it and queue changes); Finanças → Cópia local (only reads it) | [mobile-client](../architecture-v2/mobile-client.md), to build in df-4x4ht |
| Cópia local → [Lista de compras](casa.ninho.lista.md), [Desejos](casa.ninho.desejos.md) | [server-modules](../architecture-v2/server-modules.md); [mobile-client](../architecture-v2/mobile-client.md) |
