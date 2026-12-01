---
topic: "Agenda"
read_when: "When building the agenda module of ninho (/api/agenda), which exists only in the target"
code: []
status: pronto
---

# Agenda

A target-only box: there is no code yet. df-8x0m.23.21 builds it (open): events common to both
people, inside the app, no Google at first (a Google study is df-b4d2).

## What it will do, what it will not

- Routes `/api/agenda` and the events, in tables of the app database with the module's prefix,
  built in the mould of the [lista](casa.ninho.lista.md) (df-8x0m.23.21).
- Still open, to ask before splitting the bead: what an event has (time, whole day, repeat,
  reminder) and the view (next days or month) (df-8x0m.23.21).

## Rules it must follow

The module contract, `docs/architecture-v2/server-modules.md`: one router under `/api/agenda/`,
mounted by the server behind the login and a new module `agenda` (which has to join
`MODULOS`, `ninho/servidor/pessoas.py::MODULOS`); its own tables; its screen under
`ninho/telas/src/agenda/`, following `ninho/identidade/README.md` (df-mugj).

## How to run and test

Nothing to run yet.

## Known traps

None yet: no code.

## Who it will talk to

| Arrow (`arquitetura/componentes-alvo.c4`) | Contract |
| --- | --- |
| Núcleo → here: mounts the router for module `agenda` | `docs/architecture-v2/server-modules.md` |
| Here → núcleo: person, connection | `docs/architecture-v2/server-modules.md` |
| Here → app database: events | `docs/architecture-v2/server-modules.md` (Tables) |
| Agenda screen and the phone's offline queue → here | `docs/architecture-v2/server-modules.md` |
