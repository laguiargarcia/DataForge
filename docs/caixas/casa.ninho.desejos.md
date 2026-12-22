---
topic: "Lista de desejos"
read_when: "When changing the wishlist's routes (/api/desejos), its notes, or the surprise gift and what the owner of a wish may see"
code:
  - ninho/desejos
status: pronto
---

# Lista de desejos

The wishlist (df-8x0m.23.22), becoming a list of lists (decision df-q0f5n): lists
(`/api/desejos/listas`, df-q0f5n.1), each with an owner (a person or both), and wishes that each
live on one list (df-q0f5n.2), seen and edited by everyone but the person a list is hidden from
(df-q0f5n.3), with the surprise gift that the owner of a wish never sees (df-8x0m.23.23).

## What it does, and what not

- Serves `/api/desejos` (`ninho/desejos/rotas.py::rotas`; what each route takes and answers:
  `docs/commands.md`, "The wishlist"), with the rules in `ninho/desejos/desejos.py`.
- Never reads the people itself: the route hands it the caller's id and the people of the house
  (`desejos.py:5-9`, `rotas.py::_casa`).
- Does not check who calls: mounted behind the login and the module `desejos`
  (`ninho/servidor/app.py:117`).

## Rules and invariants

- **The owner never learns of a gift.** Every wish leaves the module through `_vista`, which gives
  the owner `presente: None` whatever the mark (`ninho/desejos/desejos.py::_vista`); the mark's rules refuse the
  owner before reading the mark (`::_marcavel`). The owner of a wish is the owner of its list
  (`::_LEITURA`). Only a wish of a list of a person has a gift: one of a list of both has none. The contract:
  `docs/architecture-v2/people-and-visibility.md`, "The first hidden data: the surprise gift".
- **A list hidden from a person never reaches that person** (df-q0f5n.3): every read by id of a list,
  or of a wish through its list, goes through `desejos.py::_VISIVEIS`, which takes the person asking; to that
  person the list and its wishes are ids that do not exist (the same 404, or the same 422 as a
  `lista_id` that does not exist). The contract: `docs/architecture-v2/people-and-visibility.md`,
  "Lists hidden from one person".
- At most one mark per wish (`desejos_presentes.desejo_id` is the key, `ninho/desejos/desejos.py::_TABELAS`); marking
  a wish someone else marked, or unmarking theirs, is refused (`::marcar`, `::desmarcar`). The mark has two
  steps, "vou dar" and "dei" (`desejos_presentes.dado_em`, `::dar`, df-yataq), both hidden from the owner
  alike; a database from before gets the column on first use, its marks still "vou dar" (`::_migrar_dado`).
- The mark of a person who no longer has the module `desejos` counts as no mark: nobody sees it,
  another person marks over it, and it counts again if the person gets the module back first
  (`desejos.py::Casa`, filled by `ninho/desejos/rotas.py::_casa`).
- Moving a wish (`lista_id`) keeps its mark only on a list of the same owner; to a list of another owner
  it deletes it: the giver may be the new owner (`desejos.py::_mover`). The mark of a person goes too when the wish's list is hidden from that person,
  or the wish moves onto such a list (df-q0f5n.8, `::editar_lista`, `::_mover`): that person could
  neither see it nor undo it, while the others kept seeing it.
- The list order never looks at the marks (`desejos.py::listar`). On every list the open wishes come
  highest priority first (`desejos_desejos.prioridade`, 1 baixa to 3 alta, none counting as 2; df-j8t5v).
- **The lists** (`desejos_listas`): name, icon, colour, an owner fixed at creation (a person or None for both), `escondida_de` (only on a list of a
  person: another person, never the owner nor who hides it; `desejos.py::_escondida`), pinned, archived and a place in the order.
  Only an empty list is deleted (`desejos.py::apagar_lista`).
- **The migration** (`desejos.py::_migrar`): the first use of a database without `desejos_listas`
  creates it, adds `desejos_desejos.lista_id` and makes one list named 'Desejos' per person
  of the house and one of both, then puts each wish on its owner's (making one for an owner who left
  the house), then drops the column `desejos_desejos.de_quem`. A database whose lists were made
  before the column went (df-q0f5n.1, prod until df-q0f5n.2) only gets the wishes with no list, or on
  a list that is gone or of another owner than `de_quem`, put on their owner's, and loses the column. Every new database goes the same way: the tables are created as
  they were before the lists. One write transaction, checked again inside it: it runs once, even
  with two first uses at once, changes no wish, note or mark, and a failure halfway leaves the
  database as it was. It needs SQLite 3.35 (`DROP COLUMN`); prod's Python had 3.53.1 on 2026-12-13.
- **Every list is of one kind** (decision df-qot9z, df-rlba6): a database from when a list was 'desejos' or
  'simples' loses the column `desejos_listas.tipo` on first use (`desejos.py::_migrar_tipo`, once, checked
  inside its write transaction). A 'simples' list had no marks, and its wishes show the priority they kept.
- A wish is added and moved by `lista_id` only; `de_quem` in a body is 422 (df-q0f5n.6). It is only
  in what a wish answers: the owner of its list.
- What `de_quem`, a link and the limits of title and notes are: `docs/commands.md`, "The wishlist".
  The tables: [ninho.db](casa.bancoNinho.md).

## How to run and test

Routes and shapes: `docs/commands.md`, "The wishlist".

```bash
pytest tests/ninho/test_desejos.py   # fake people ana and beto, tests/ninho/conftest.py
```

## Known traps

- Any new way a wish leaves the module must go through `_vista`, or it leaks the gift.
- The code from before df-q0f5n.2 cannot run on a database it migrated: it reads and writes
  `de_quem`, which is gone. Undoing the deploy breaks the wishlist until it is done again.

## Who it talks to

| Arrow (`arquitetura/`) | Contract |
| --- | --- |
| Screen of the wishlist → here (`/api/desejos`) | `docs/architecture-v2/people-and-visibility.md` |
| [Núcleo](casa.ninho.servidor.md) → here: mounts the router for module `desejos` | `docs/architecture-v2/server-modules.md` |
| Here → núcleo: person, people of the house, connection (`dependencias`) | `docs/architecture-v2/server-modules.md` |
| Here → [ninho.db](casa.bancoNinho.md): wishes, notes, marks | `docs/architecture-v2/server-modules.md` (Tables) |

## Target

Same box as `casaAlvo.servidorAlvo.desejosAlvo`. What is left: it accepts an id made on the phone and keeps the
`op_id` of each change it applied, for the queue of changes made without a network (df-4x4ht,
[mobile-client](../architecture-v2/mobile-client.md)).
