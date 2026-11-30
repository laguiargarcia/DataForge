---
topic: "Lista de desejos"
read_when: "When changing the wishlist's routes (/api/desejos), its notes, or the surprise gift and what the owner of a wish may see"
code:
  - ninho/desejos
status: pronto
---

# Lista de desejos

The wishlist (df-8x0m.23.22): wishes in three parts, one per person and one of both, seen and edited
by everyone, with the surprise gift that the owner of a wish never sees (df-8x0m.23.23).

## What it does, what it does not

- Lists, creates, edits (title, owner, fulfilled) and deletes wishes; adds and removes notes; marks
  and unmarks "vou dar" (`ninho/desejos/rotas.py:48-125`, rules in `ninho/desejos/desejos.py`).
- Never reads the people itself: the route hands it the caller's id and the people of the house
  (`desejos.py:5-9`, `rotas.py:44-51`).
- Does not check who calls: mounted behind the login and the module `desejos`
  (`ninho/servidor/app.py:156`).

## Rules and invariants

- **The owner never learns of a gift.** Every wish leaves the module through `_vista`, which gives
  the owner `presente: None` whatever the mark (`desejos.py:139-148`); the mark's rules refuse the
  owner before reading the mark (`desejos.py:264-273`). A wish of both has no gift. The contract:
  `docs/architecture-v2/people-and-visibility.md`, "The first hidden data: the surprise gift".
- At most one mark per wish (`desejos_presentes.desejo_id` is the key, `desejos.py:42-43`); marking
  a wish someone else marked, or unmarking theirs, is refused (`desejos.py:276-300`).
- Moving a wish to another owner deletes its mark: the giver may be the new owner (`desejos.py:196-227`).
- `de_quem` is a person of the house or empty for both (`desejos.py:113-119`).
- A note that is one whole http or https address with a host is a link (`desejos.py:122-130`).
- Limits: title 200, note 2000 characters, 50 notes per wish (`desejos.py:22-24`).
- The list order never looks at the marks (`desejos.py:158-167`).
- Tables `desejos_desejos`, `desejos_anotacoes`, `desejos_presentes` of `NINHO_BANCO`, created on
  first use (`desejos.py:1-4`, `78-81`).

## Run and test

Routes and shapes: `docs/commands.md`, "The wishlist".

```bash
pytest tests/ninho/test_desejos.py   # fake people ana and beto, tests/ninho/conftest.py
```

## Known traps

- A "vou dar" mark of a person who lost the module `desejos` stays stuck; only the owner, by moving
  or deleting the wish, clears it (df-8x0m.23.23.6, open).
- Any new way a wish leaves the module must go through `_vista`, or it leaks the gift.

## Who it talks to

| Arrow (`arquitetura/`) | Contract |
| --- | --- |
| Screen of the wishlist → here (`/api/desejos`) | `docs/architecture-v2/people-and-visibility.md` |
| [Núcleo](casa.ninho.servidor.md) → here: mounts the router for module `desejos` | `docs/architecture-v2/server-modules.md` |
| Here → núcleo: person, people of the house, connection (`dependencias`) | `docs/architecture-v2/server-modules.md` |
| Here → [ninho.db](casa.bancoNinho.md): wishes, notes, marks | `docs/architecture-v2/server-modules.md` (Tables) |

## In the target

Same box as `casaAlvo.servidorAlvo.desejosAlvo`, unchanged.
