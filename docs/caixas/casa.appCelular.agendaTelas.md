---
topic: "Tela da agenda"
read_when: "When building the agenda screen of the ninho app (df-8x0m.23.21)"
code: []
status: pronto
---

# Tela da agenda

## What it does, and what not

- A target box only: there is no code yet. `ninho/telas/src/App.tsx::MODULOS` has no agenda module. The bead that
  builds it is df-8x0m.23.21 (open): the two see and create common events inside the app, no Google,
  in the mould of the list module.

## Rules and invariants

- To follow when built: an entry in `MODULOS` (`ninho/telas/src/App.tsx::MODULOS`), loading through `useDados`
  ([Comum às telas](casa.telasNinho.comumTelas.md)), the identity in `ninho/identidade/README.md`.

## How to run and test

Nothing to run yet.

## Known traps

None known yet.

## Who it talks to

| Arrow (target) | Contract |
| --- | --- |
| Casca → Agenda (mounts it) | none; df-8x0m.23.21 |
| Agenda → Comum às telas | none; df-8x0m.23.21 |
| Agenda → [Agenda](casa.servidor.agenda.md) (`/api/agenda`) | [server-modules](../architecture-v2/server-modules.md) |
| Agenda → [Cópia local e fila](casa.appCelular.copiaLocal.md) | df-8x0m.23.8 (open) |
