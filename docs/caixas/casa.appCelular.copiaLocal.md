---
topic: "Cópia local e fila"
read_when: "When making the ninho app work without network: the on-device copy of what screens show and the queue of offline changes (df-8x0m.23.8)"
code: []
status: pronto
---

# Cópia local e fila

## What it does, and what not

- A target box only: there is no code yet. Today every screen needs the network: no local store, no
  queue (`ninho/telas/src/dados.ts:3-6`); offline, a change fails and the screen goes back to what
  it showed (`ninho/telas/src/dados.ts:56-79`, df-8x0m.23.22.7).
- Planned: keep on the device what the screens show and the queue of changes made offline, and send
  the queue when the network comes back, last write wins per item. The list and the agenda for sure;
  what else (finance edits, an offline session) is the open decision df-8x0m.23.8. Applying always
  needs the network.
- The only device storage today is small and unrelated: the Desejos part and the apply run id
  ([Desejos](casa.telasNinho.desejosTelas.md), [Finanças](casa.telasNinho.financasTelas.md)).

## Rules and invariants

To be set by df-8x0m.23.8.

## How to run and test

Nothing to run yet.

## Known traps

None known yet.

## Who it talks to

| Arrow (target) | Contract |
| --- | --- |
| Compras, Agenda → Cópia local | df-8x0m.23.8 |
| Cópia local → Comum às telas (`pedir`) | none |
| Cópia local → [Lista de compras](casa.ninho.lista.md), [Agenda](casa.servidor.agenda.md) | [server-modules](../architecture-v2/server-modules.md); the client contract is df-8x0m.23.8 |
