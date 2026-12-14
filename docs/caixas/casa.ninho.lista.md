---
topic: "Lista de compras"
read_when: "When changing the shopping lists' routes (/api/lista) or the rules and tables of the lists and their items"
code:
  - ninho/lista
status: pronto
---

# Lista de compras

Shopping lists shared by everyone in the house (df-8x0m.23.20; lists df-jck71.1): Mercado, Diversos
and any the house makes. It follows the module contract (`docs/architecture-v2/server-modules.md:14-17`).

## What it does, and what not

- Serves `/api/lista` (`ninho/lista/rotas.py::rotas`; what each route takes and answers:
  `docs/commands.md`, "The shopping lists"), with the rules in `ninho/lista/itens.py`: the items
  (`::listar` to `::historico`) and the lists (`::listar_listas` to `::apagar_lista`).
- `rotas.py` only translates to HTTP; the rules have no FastAPI (`itens.py:1-2`).
- Does not check who calls: the [núcleo](casa.ninho.servidor.md) mounts it behind the login and
  the module `lista` (`ninho/servidor/app.py:88`). No list or item is anyone's: everyone sees all.
- Uses no lake and asks the engine for nothing.

## Rules and invariants

- An item's text loses the spaces at its ends, must not be empty, has at most 200 characters and
  no line break, tab, NUL or other control character (an emoji's joiner stays)
  (`ninho/lista/itens.py::LIMITE`, `::_texto`); a bad one is 422 (`ninho/lista/rotas.py::adicionar`).
- `adicionado_por` is the name of the person logged in, taken from the session, never from the body
  (`ninho/lista/rotas.py::adicionar`).
- An item may be in an aisle (`categoria`), one of the fixed `ninho/lista/itens.py::CORREDORES`, or in
  none (null); another is 422, checked before the mark of the same request (`::categorizar`,
  `ninho/lista/rotas.py::mudar_item`, df-mjn1g). A new item takes the aisle the same item (`ninho/lista/itens.py::chave`)
  last had on its list, on it or in its history (`ninho/lista/itens.py::_categoria_de`).
- Marking bought keeps the time; unmarking clears it. An item in the history is not marked nor
  deleted: 404, as an unknown one (`ninho/lista/itens.py::marcar`, `::apagar`).
- Order: items to buy, newest first; then bought ones, most recently bought first; the history is not
  among them (`ninho/lista/itens.py::listar`).
- Every item is on one list (`lista_id`). A new item without `lista_id` goes to the first list not
  archived, so a screen from before the lists keeps adding; with none, 422 (`ninho/lista/itens.py::_destino`).
- A list has a name (at most 60 characters), an icon (at most 16), a colour `#rrggbb`, pinned,
  archived and a place in the order; only a list with no item on it is deleted, and its history goes with it
  (`ninho/lista/itens.py::_EDITAVEIS`, `::apagar_lista`).
- The first use of a database from before the lists makes Mercado and Diversos and puts every item
  in Mercado, once, in one write transaction checked again inside it (`ninho/lista/itens.py::_migrar`).
- "Limpar comprados" clears one list (an unknown one is 404), or every list without `lista_id`: the
  bought items go to the history (`limpo_em` set), nothing is deleted, and it answers their ids
  (`ninho/lista/itens.py::limpar_comprados`, df-ah1t0). Those ids come back, bought, with
  `::desfazer_limpeza`.
- `/carimbo` is a short digest of every list and item, history included (`::carimbo`, df-7xeyb): any
  change gives another one, even one that leaves no time behind (unmarking, an aisle, a rename), and
  undoing a change brings the old one back. The screen asks for it every ~10 s and re-reads only when
  it changed.
- The history has each item once per list, its texts compared without accents nor case
  (`ninho/lista/itens.py::chave`: "Açúcar" is "acucar"), with the spelling and time of its last purchase
  and how many times it was bought (`vezes`), most recent first (`ninho/lista/itens.py::historico`,
  df-w96xp). "Comprar de novo" and a tap on a frequent item are a plain new item.
- A database from before the history gets the column `limpo_em` on first use, once (`ninho/lista/itens.py::_tabelas`).
- Its tables: [ninho.db](casa.bancoNinho.md); an unknown id is 404: `docs/commands.md`, "The shopping lists".

## How to run and test

Routes and run commands: `docs/commands.md`, "The shopping lists".

```bash
pytest tests/ninho/test_lista.py   # fake people from tests/ninho/conftest.py
```

## Known traps

- `adicionado_por` keeps the name as text, not the person's id (`ninho/lista/itens.py::adicionar`): an item outlives
  the person who added it with the name they had then.

## Who it talks to

| Arrow (`arquitetura/`) | Contract |
| --- | --- |
| Screen of the list → here (`/api/lista`) | `docs/architecture-v2/server-modules.md` |
| [Núcleo](casa.ninho.servidor.md) → here: mounts the router for module `lista` | `docs/architecture-v2/server-modules.md` |
| Here → núcleo: person of the session, connection (`dependencias`) | `docs/architecture-v2/server-modules.md` |
| Here → [ninho.db](casa.bancoNinho.md): `lista_listas`, `lista_itens` | `docs/architecture-v2/server-modules.md` (Tables) |

## Target

Same box as `casaAlvo.servidorAlvo.listaAlvo`; the target adds a phone-side queue that sends
changes made offline when the network comes back (box `copiaLocalAlvo` in
`arquitetura/componentes-alvo.c4`).
