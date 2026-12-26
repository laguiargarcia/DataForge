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
    databases, with the last person who logged in (`null` after they left).
- **Built: knowing there is no network** (`src/pedido.ts::semResposta`, in Comum às telas): true for the
  `::SemResposta` that `pedir` throws when the `fetch` rejected or the `prazo` ran out, and for a 5xx; false for a
  refusal and for any other error (a body that is not JSON, a defect of the caller), so a bug never reads as "no
  network".
- **No screen uses any of it yet.** Every screen still needs the network: Lista and Desejos read through
  `ninho/telas/src/dados.ts::useDados`, Finanças through `ninho/telas/src/financas/api.ts::pedir`, all by `fetch`
  (`ninho/telas/src/pedido.ts::pedir`); offline, a change fails and the screen goes back to what it showed
  (`ninho/telas/src/dados.ts::useDados`, df-8x0m.23.22.7).
- Still to build (df-4x4ht): the queue and its sending, the list of refused changes, the "no network" notice, the
  service worker, and each screen reading the copy and queuing its changes.

The signatures other code builds on (`src/guarda/copia.ts`, `src/pedido.ts`):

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
```

## Rules and invariants

The contract's "What crosses": [mobile-client](../architecture-v2/mobile-client.md).

- A person's data is only in that person's database (`src/guarda/copia.ts::guardaDe`).
- `lidaEm` is the phone's clock and only says how old a copy is; the clock that decides a conflict is the server's.
  Whoever writes over a copy the result of a change made without a network passes the `lidaEm` the copy had: the
  data is no newer than that read.
- A value is stored as IndexedDB clones it: what a screen read from the server as JSON, never a function or a class.

## How to run and test

`cd ninho/telas && npx vitest run src/guarda/copia.test.ts src/pedido.test.ts`. The tests run on `fake-indexeddb`:
each one starts on an empty device, and `abrirPagina` loads the module again over the same IndexedDB, as a page
reopened does.

## Known traps

- One connection per database is kept while the page lives (`src/guarda/copia.ts::abrir`). A change of
  `VERSAO_DO_BANCO` (a new object store) reaches a phone where a page with the older screens may still be open: that
  page drops its connection so the newer one does not wait for it, and from then on its own reads and writes fail.
  Whoever calls the copy treats a failure as no copy.
- The record of the device stores `Eu` as it was read (`VERSAO_DE_EU`); a change to the shape of `Eu` raises it.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| Cópia local → Casca (TS import of the type `Eu`) | none |

| Arrow (target) | Contract |
| --- | --- |
| Compras, Desejos → Cópia local (read it and queue changes); Finanças → Cópia local (only reads it) | [mobile-client](../architecture-v2/mobile-client.md), to build in df-4x4ht |
| Cópia local → Comum às telas (`pedir`) | none |
| Cópia local → [Lista de compras](casa.ninho.lista.md), [Desejos](casa.ninho.desejos.md) | [server-modules](../architecture-v2/server-modules.md); [mobile-client](../architecture-v2/mobile-client.md) |
