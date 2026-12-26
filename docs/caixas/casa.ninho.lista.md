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
  the module `lista` (`ninho/servidor/app.py:116`). No list or item is anyone's: everyone sees all.
- Uses no lake and asks the engine for nothing.

## Rules and invariants

- An item's text has at most 200 characters (`ninho/lista/itens.py::LIMITE`) and passes the check of a text all the
  modules share ([núcleo](casa.ninho.servidor.md), `ninho/servidor/campos.py::texto`); a bad one is 422 (`ninho/lista/rotas.py::adicionar`).
- `adicionado_por` is the name of the person logged in, taken from the session, never from the body
  (`ninho/lista/rotas.py::adicionar`).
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
  (`ninho/lista/itens.py::limpar_comprados`, df-ah1t0). With `ids` it clears only those among the bought
  ones: the phone sends the items the person saw, so one bought since on another phone stays on the list.
  The ids a clearing answered come back, bought, with `::desfazer_limpeza`.
- **What a phone without a network sends later** ([mobile-client](../architecture-v2/mobile-client.md), "The
  queue"; df-4x4ht.9):
  - `POST /itens` and `POST /listas` take an `id` made on the phone (a UUID in 32 hex digits,
    `ninho/servidor/operacoes.py::id_valido`): it is the id of what is created and the `op_id` of the creation.
    The queue sends an `op_id` with every change: in a creation it has to be the `id`, else 422
    (`ninho/lista/rotas.py::_criacao`). An id another item or list already has is 409. Every other write
    takes an `op_id`, in the body or, in a `DELETE`, in the query (`ninho/lista/rotas.py::_envio`); a bad one
    is 422. Without either, each route does what it did before.
  - A change with an `op_id` is applied once (`ninho/lista/itens.py::_aplicar`, over
    `ninho/servidor/operacoes.py::uma_vez`): the module keeps it in `lista_operacoes`, with the person who sent
    it, for 30 days, in the same write transaction as the change (`ninho/lista/itens.py::_escrita`), so two at
    once are one too. A change that is refused (404, 422) is not kept.
  - Sent again with the same `op_id` (the answer was lost), a change answers 2xx and changes nothing: the item
    or the list as it is now, 204 with nothing when it was deleted since, 204 for a `DELETE`, no id from a
    clearing and 0 from its undoing. The same `op_id` with another request is 409.
  - Who wins: the last change to reach the server, by field. Editing a list writes only the fields sent
    (`ninho/lista/itens.py::editar_lista`), so a rename and a new colour from two phones both stay; a change to
    what was deleted is 404.
- `/carimbo` is a short digest of every list and item, history included (`::carimbo`, df-7xeyb): any
  change gives another one, even one that leaves no time behind (unmarking, a rename), and
  undoing a change brings the old one back. The screen asks for it every ~10 s and re-reads only when
  it changed.
- The history has each item once per list, its texts compared without accents nor case
  (`ninho/lista/itens.py::chave`: "Açúcar" is "acucar"), with the spelling and time of its last purchase
  and how many times it was bought (`vezes`), most recent first (`ninho/lista/itens.py::historico`,
  df-w96xp). "Comprar de novo" and a tap on a frequent item are a plain new item.
- A database from before the history gets the column `limpo_em` on first use, once; one with the aisle column
  `categoria` of df-mjn1g, taken out by df-chygb, loses it the same way (`ninho/lista/itens.py::_alteracoes`).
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
| [Cópia local e fila](casa.appCelular.copiaLocal.md) → here: the queue sends the changes made on the phone, each with its `op_id` (`/api/lista`) | `docs/architecture-v2/server-modules.md`; `docs/architecture-v2/mobile-client.md` ("The queue") |
| [Núcleo](casa.ninho.servidor.md) → here: mounts the router for module `lista` | `docs/architecture-v2/server-modules.md` |
| Here → núcleo: person of the session, connection (`dependencias`); the id made on the phone and the change applied once (`operacoes`) | `docs/architecture-v2/server-modules.md`; `docs/architecture-v2/mobile-client.md` ("The queue") |
| Here → [ninho.db](casa.bancoNinho.md): `lista_listas`, `lista_itens`, `lista_operacoes` | `docs/architecture-v2/server-modules.md` (Tables) |

## Target

Same box as `casaAlvo.servidorAlvo.listaAlvo`: nothing of it is left to build. The ids and `op_id`s come from
the phone-side queue ([Cópia local e fila](casa.appCelular.copiaLocal.md)), which sends the changes to the items made on
the screen of a list (df-4x4ht.11) and the changes to the lists themselves, made on the index or on top of a
list's screen (df-4x4ht.12). Only the plain Safari of an iPhone, which keeps no queue, sends them with no `op_id`.
