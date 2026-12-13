---
topic: "Lista de desejos"
read_when: "When changing the wishlist's routes (/api/desejos), its notes, or the surprise gift and what the owner of a wish may see"
code:
  - ninho/desejos
status: pronto
---

# Lista de desejos

The wishlist (df-8x0m.23.22): wishes in three parts, one per person and one of both, seen and edited
by everyone, with the surprise gift that the owner of a wish never sees (df-8x0m.23.23). It is
becoming a list of lists (decision df-q0f5n): the lists exist (`/api/desejos/listas`, df-q0f5n.1),
but the wishes are still read and written by their owner (`de_quem`) until df-q0f5n.2.

## What it does, and what not

- Serves `/api/desejos` (`ninho/desejos/rotas.py::rotas`; what each route takes and answers:
  `docs/commands.md`, "The wishlist"), with the rules in `ninho/desejos/desejos.py`.
- Never reads the people itself: the route hands it the caller's id and the people of the house
  (`desejos.py:5-9`, `rotas.py::_casa`).
- Does not check who calls: mounted behind the login and the module `desejos`
  (`ninho/servidor/app.py:74`).

## Rules and invariants

- **The owner never learns of a gift.** Every wish leaves the module through `_vista`, which gives
  the owner `presente: None` whatever the mark (`ninho/desejos/desejos.py::_vista`); the mark's rules refuse the
  owner before reading the mark (`::_marcavel`). A wish of both has no gift. The contract:
  `docs/architecture-v2/people-and-visibility.md`, "The first hidden data: the surprise gift".
- At most one mark per wish (`desejos_presentes.desejo_id` is the key, `ninho/desejos/desejos.py::_TABELAS`); marking
  a wish someone else marked, or unmarking theirs, is refused (`::marcar`, `::desmarcar`).
- The mark of a person who no longer has the module `desejos` counts as no mark: nobody sees it,
  another person marks over it, and it counts again if the person gets the module back first
  (`desejos.py::Casa`, filled by `ninho/desejos/rotas.py::_casa`).
- Moving a wish to another owner deletes its mark: the giver may be the new owner (`desejos.py::editar`).
- The list order never looks at the marks (`desejos.py::listar`).
- **The lists** (`desejos_listas`): name, icon, colour, a type fixed at creation ('desejos' or
  'simples'), an owner fixed at creation (a person or None for both), `escondida_de` (another person,
  never the owner; kept, not yet enforced: df-q0f5n.3), pinned, archived and a place in the order.
  Only an empty list is deleted (`desejos.py::apagar_lista`).
- **The migration** (`desejos.py::_migrar`): the first use of a database without `desejos_listas`
  creates it, adds `desejos_desejos.lista_id` and makes one 'desejos' list named 'Desejos' per person
  of the house and one of both, then puts each wish on its owner's (making one for an owner who left
  the house). A wish found later with no list (the old code back for a while) is put on its owner's
  the same way. One write transaction, checked again inside it: it runs once, even with two first
  uses at once, changes no wish, note or mark, and a failure halfway leaves the database as it was.
- Until df-q0f5n.2, adding a wish or moving it by `de_quem` puts it on the first 'desejos' list of
  that owner that is neither archived nor hidden (created when the owner has none,
  `desejos.py::_lista_de`); a move to the same owner leaves it where it is.
- What `de_quem`, a link and the limits of title and notes are: `docs/commands.md`, "The wishlist".
  The tables: [ninho.db](casa.bancoNinho.md).

## How to run and test

Routes and shapes: `docs/commands.md`, "The wishlist".

```bash
pytest tests/ninho/test_desejos.py   # fake people ana and beto, tests/ninho/conftest.py
```

## Known traps

- Any new way a wish leaves the module must go through `_vista`, or it leaks the gift.

## Who it talks to

| Arrow (`arquitetura/`) | Contract |
| --- | --- |
| Screen of the wishlist → here (`/api/desejos`) | `docs/architecture-v2/people-and-visibility.md` |
| [Núcleo](casa.ninho.servidor.md) → here: mounts the router for module `desejos` | `docs/architecture-v2/server-modules.md` |
| Here → núcleo: person, people of the house, connection (`dependencias`) | `docs/architecture-v2/server-modules.md` |
| Here → [ninho.db](casa.bancoNinho.md): wishes, notes, marks | `docs/architecture-v2/server-modules.md` (Tables) |

## Target

Same box as `casaAlvo.servidorAlvo.desejosAlvo`, unchanged.
