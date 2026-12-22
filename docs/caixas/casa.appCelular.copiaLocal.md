---
topic: "Cópia local e fila"
read_when: "When making the ninho app work without network: the on-device copy of what screens show and the queue of offline changes (df-8x0m.23.8)"
code: []
status: pronto
---

# Cópia local e fila

## What it does, and what not

- A target box only: there is no code yet. Today every screen needs the network, with no local copy
  of the data and no queue: Lista and Desejos read through `ninho/telas/src/dados.ts::useDados`, Finanças
  through `ninho/telas/src/financas/api.ts::pedir`, all by `fetch` (`ninho/telas/src/pedido.ts::pedir`); offline, a change fails and the screen goes back to what
  it showed (`ninho/telas/src/dados.ts::useDados`, df-8x0m.23.22.7).
- It is the part of [Comum às telas](casa.telasNinho.comumTelas.md) that works without a network, drawn as its own
  box, and the one owner of the local copy, the queue and its sending, the list of refused changes and the
  service worker.
- What it will hold, how the queue syncs and which screens join is decided in
  [mobile-client](../architecture-v2/mobile-client.md) (df-8x0m.23.8).
- The only device storage today is small and unrelated: the Desejos part and the apply run id
  ([Desejos](casa.telasNinho.desejosTelas.md), [Finanças](casa.telasNinho.financasTelas.md)).

## Rules and invariants

The contract's "What crosses": [mobile-client](../architecture-v2/mobile-client.md).

## How to run and test

Nothing to run yet.

## Known traps

None known yet.

## Who it talks to

| Arrow (target) | Contract |
| --- | --- |
| Compras, Desejos → Cópia local (read it and queue changes); Finanças → Cópia local (only reads it) | [mobile-client](../architecture-v2/mobile-client.md), to build in df-4x4ht |
| Cópia local → Comum às telas (`pedir`) | none |
| Cópia local → [Lista de compras](casa.ninho.lista.md), [Desejos](casa.ninho.desejos.md) | [server-modules](../architecture-v2/server-modules.md); [mobile-client](../architecture-v2/mobile-client.md) |
