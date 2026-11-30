---
topic: "Lista de compras"
read_when: "When changing the shopping list's routes (/api/lista) or the rules and table of its items"
code:
  - ninho/lista
status: pronto
---

# Lista de compras

One shopping list shared by everyone in the house (df-8x0m.23.20). It follows the module contract
(`docs/architecture-v2/server-modules.md:14-17`); the agenda will take the same mould.

## What it does, what it does not

- Lists, adds, marks bought or not, deletes, and clears the bought items
  (`ninho/lista/rotas.py:29-62`, rules in `ninho/lista/itens.py:50-99`).
- `rotas.py` only translates to HTTP; the rules have no FastAPI (`itens.py:1-2`).
- Does not check who calls: the [núcleo](casa.ninho.servidor.md) mounts it behind the login and
  the module `lista` (`ninho/servidor/app.py:155`). No item is anyone's: everyone sees all.
- Uses no lake and asks the engine for nothing.

## Rules and invariants

- An item's text loses the spaces at its ends, must not be empty and has at most 200 characters
  (`itens.py:7`, `60-67`); a bad one is 422 (`rotas.py:35-41`).
- `adicionado_por` is the name of the person logged in, taken from the session, never from the body
  (`rotas.py:39`).
- Marking bought keeps the time; unmarking clears it (`itens.py:75-83`).
- Order: items to buy, newest first; then bought ones, most recently bought first (`itens.py:50-57`).
- The table `lista_itens` of `NINHO_BANCO` is created on first use (`itens.py:9-17`, `33-34`).
- An unknown id is 404 (`rotas.py:25-26`).

## Run and test

Routes and run commands: `docs/commands.md`, "The shopping list".

```bash
pytest tests/ninho/test_lista.py   # fake people from tests/ninho/conftest.py
```

## Known traps

- `adicionado_por` keeps the name as text, not the person's id (`itens.py:71`): an item outlives
  the person who added it with the name they had then.

## Who it talks to

| Arrow (`arquitetura/`) | Contract |
| --- | --- |
| Screen of the list → here (`/api/lista`) | `docs/architecture-v2/server-modules.md` |
| [Núcleo](casa.ninho.servidor.md) → here: mounts the router for module `lista` | `docs/architecture-v2/server-modules.md` |
| Here → núcleo: person of the session, connection (`dependencias`) | `docs/architecture-v2/server-modules.md` |
| Here → [ninho.db](casa.bancoNinho.md): `lista_itens` | `docs/architecture-v2/server-modules.md` (Tables) |

## In the target

Same box as `casaAlvo.servidorAlvo.listaAlvo`; the target adds a phone-side queue that sends
changes made offline when the network comes back (box `copiaLocalAlvo` in
`arquitetura/componentes-alvo.c4`).
