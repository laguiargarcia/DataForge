"""The routes of the wishlist under ``/api/desejos``. The server mounts this router behind the login,
for people who have the module ``desejos``, and hands each route the person calling, the people
of the house and which of them have the module; here the calls of ``desejos`` are only translated to HTTP. Every route
hands the rules the person calling, so what comes back is what that person sees (the owner never
sees the surprise gift's mark; a list hidden from that person, and its wishes, are a 404 like an id
that does not exist). The routes of the lists come first: ``/listas/{lista_id}``
must not be read as a wish's ``/{id_}/...``.

A phone without a network sends its changes later (docs/architecture-v2/mobile-client.md, "The queue"): a
creation takes the ``id`` the phone made (and the same value as ``op_id``, which the queue sends with every
change), and every other write an ``op_id``, in the body or, in a DELETE, in the query. Sent again, a change is
applied once and answers 2xx: with nothing to show (204) when the person no longer sees what it changed, deleted
or hidden from them alike."""
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, StrictBool, StrictInt

from ninho.desejos import desejos
from ninho.servidor.dependencias import Casa, Pessoa, com_modulo, conexao
from ninho.servidor.operacoes import id_valido

rotas = APIRouter(prefix="/api/desejos")

Conexao = Annotated[sqlite3.Connection, Depends(conexao)]


class NovoDesejo(BaseModel, extra="forbid"):   # a misspelt field is 422, not silently ignored
    titulo: str
    lista_id: str
    anotacoes: list[str] = []
    id: str | None = None         # made on the phone
    op_id: str | None = None      # the phone's queue sends it with every change: of a creation, the id again


class Edicao(BaseModel, extra="forbid"):
    titulo: str | None = None
    lista_id: str | None = None
    realizado: StrictBool | None = None   # only JSON true or false
    prioridade: StrictInt | None = None   # 1, 2 or 3; null clears it
    op_id: str | None = None              # made on the phone


class NovaAnotacao(BaseModel, extra="forbid"):
    texto: str
    id: str | None = None         # of the note
    op_id: str | None = None      # of a creation, the id again


class Presente(BaseModel, extra="forbid"):   # the body of "vou dar" and "dei", which say all in the address
    op_id: str | None = None


class NovaLista(BaseModel, extra="forbid"):
    nome: str
    icone: str
    cor: str
    dono: str | None
    escondida_de: str | None = None
    fixada: StrictBool = False
    arquivada: StrictBool = False
    id: str | None = None
    op_id: str | None = None


class EdicaoLista(BaseModel, extra="forbid"):   # the owner does not change
    nome: str | None = None
    icone: str | None = None
    cor: str | None = None
    escondida_de: str | None = None
    fixada: StrictBool | None = None
    arquivada: StrictBool | None = None
    ordem: StrictInt | None = None
    op_id: str | None = None


_LISTA_AUSENTE = "lista não encontrada"


@contextmanager
def _recusas(ausente: str = "item não encontrado") -> Iterator[None]:
    """What the rules refuse, as HTTP."""
    try:
        yield
    except desejos.Invalido as erro:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(erro)) from erro
    except desejos.Ausente as erro:
        raise HTTPException(status.HTTP_404_NOT_FOUND, ausente) from erro
    except (desejos.DeOutraPessoa, desejos.Conflito) as erro:
        raise HTTPException(status.HTTP_409_CONFLICT, str(erro)) from erro


def _op(valor: str | None, campo: str = "op_id") -> str | None:
    """The id the phone gave the change, when it came with one; a bad one is Invalido."""
    return None if valor is None else id_valido(valor, campo)


def _criacao(corpo: NovoDesejo | NovaAnotacao | NovaLista) -> str | None:
    """The id of a creation as the phone may send it again: its ``id`` is its op_id, so an ``op_id`` that is not
    the id (or comes without one) is Invalido."""
    if corpo.op_id is not None and corpo.op_id != corpo.id:
        raise desejos.Invalido("numa criação o op_id é o id")
    return _op(corpo.id, "id")


def _ou_nada(coisa: dict | None) -> dict | Response:
    """What a change answers; sent again when the person no longer sees what it changed, nothing (204)."""
    return Response(status_code=status.HTTP_204_NO_CONTENT) if coisa is None else coisa


def _casa(casa: Casa, com_desejos: Annotated[set[str], Depends(com_modulo("desejos"))]) -> desejos.Casa:
    return desejos.Casa({pessoa["id"]: pessoa["nome"] for pessoa in casa}, com_desejos)


DaCasa = Annotated[desejos.Casa, Depends(_casa)]


@rotas.get("/listas")
def listar_listas(conn: Conexao, quem: Pessoa, casa: DaCasa) -> dict:
    """Every list the person calling sees, in its order."""
    return {"listas": desejos.listar_listas(conn, quem["id"], casa)}


@rotas.post("/listas", status_code=status.HTTP_201_CREATED, response_model=None)
def criar_lista(corpo: NovaLista, conn: Conexao, quem: Pessoa, casa: DaCasa) -> dict | Response:
    """The new list; with an ``id`` made on the phone and sent again, the one already saved."""
    with _recusas():
        return _ou_nada(desejos.criar_lista(conn, corpo.model_dump(exclude={"id", "op_id"}), quem["id"], casa, _criacao(corpo)))


@rotas.patch("/listas/{lista_id}", response_model=None)
def editar_lista(lista_id: str, corpo: EdicaoLista, conn: Conexao, quem: Pessoa, casa: DaCasa) -> dict | Response:
    """Change the name, icon, colour, type, who it is hidden from, pinned, archived or its place; only
    the fields sent change."""
    mudancas = corpo.model_dump(exclude_unset=True, exclude={"op_id"})
    with _recusas(_LISTA_AUSENTE):
        return _ou_nada(desejos.editar_lista(conn, lista_id, mudancas, quem["id"], casa, _op(corpo.op_id)))


@rotas.delete("/listas/{lista_id}", status_code=status.HTTP_204_NO_CONTENT)
def apagar_lista(lista_id: str, conn: Conexao, quem: Pessoa, casa: DaCasa, op_id: str | None = None) -> None:
    """Delete an empty list; one with items is 422."""
    with _recusas(_LISTA_AUSENTE):
        desejos.apagar_lista(conn, lista_id, quem["id"], casa, _op(op_id))


@rotas.get("")
def listar(conn: Conexao, quem: Pessoa, casa: DaCasa, lista: str | None = None) -> dict:
    """Every wish with its notes, or those of the list <lista>: the ones not fulfilled first (newest
    on top), then the fulfilled ones."""
    with _recusas(_LISTA_AUSENTE):
        return {"desejos": desejos.listar(conn, quem["id"], casa, lista)}


@rotas.post("", status_code=status.HTTP_201_CREATED, response_model=None)
def adicionar(corpo: NovoDesejo, conn: Conexao, quem: Pessoa, casa: DaCasa) -> dict | Response:
    """The new wish, with the name of the person logged in as who added it; with an ``id`` made on the phone
    and sent again, the one already saved."""
    pedido = corpo.model_dump(exclude_unset=True, exclude={"id", "op_id"})
    with _recusas():
        return _ou_nada(desejos.adicionar(conn, pedido, quem["id"], casa, _criacao(corpo)))


@rotas.patch("/{id_}", response_model=None)
def editar(id_: str, corpo: Edicao, conn: Conexao, quem: Pessoa, casa: DaCasa) -> dict | Response:
    """Change the title, its list (moving it), whether it is fulfilled or its priority; only the fields
    sent change."""
    mudancas = corpo.model_dump(exclude_unset=True, exclude={"op_id"})
    with _recusas():
        return _ou_nada(desejos.editar(conn, id_, mudancas, quem["id"], casa, _op(corpo.op_id)))


@rotas.delete("/{id_}", status_code=status.HTTP_204_NO_CONTENT)
def apagar(id_: str, conn: Conexao, quem: Pessoa, casa: DaCasa, op_id: str | None = None) -> None:
    with _recusas():
        desejos.apagar(conn, id_, quem["id"], casa, _op(op_id))


@rotas.post("/{id_}/anotacoes", status_code=status.HTTP_201_CREATED, response_model=None)
def anotar(id_: str, corpo: NovaAnotacao, conn: Conexao, quem: Pessoa, casa: DaCasa) -> dict | Response:
    """Add a note at the end of the wish, with the ``id`` the phone made or a new one; answers the wish."""
    with _recusas():
        return _ou_nada(desejos.anotar(conn, id_, corpo.texto, quem["id"], casa, _criacao(corpo)))


@rotas.delete("/{id_}/anotacoes/{anotacao_id}", status_code=status.HTTP_204_NO_CONTENT)
def desanotar(id_: str, anotacao_id: str, conn: Conexao, quem: Pessoa, casa: DaCasa, op_id: str | None = None) -> None:  # noqa: PLR0913 -- the op_id adds to what the route is handed
    with _recusas("anotação não encontrada"):
        desejos.desanotar(conn, id_, anotacao_id, quem["id"], casa, _op(op_id))


@rotas.put("/{id_}/presente", response_model=None)
def marcar(id_: str, conn: Conexao, quem: Pessoa, casa: DaCasa, corpo: Presente | None = None) -> dict | Response:
    """"Vou dar": the person calling will give this wish of another person; answers the wish. The
    owner's own wish and a wish of both are 422, the same whether or not someone marked it."""
    with _recusas():
        return _ou_nada(desejos.marcar(conn, id_, quem["id"], casa, _op(corpo and corpo.op_id)))


def _dar(id_: str, dado: bool, conn: sqlite3.Connection, quem: dict, casa: desejos.Casa, op_id: str | None) -> dict | Response:  # noqa: PLR0913 -- the op_id adds to what the route is handed
    with _recusas():
        return _ou_nada(desejos.dar(conn, id_, dado, quem["id"], casa, _op(op_id)))


@rotas.put("/{id_}/presente/dado", response_model=None)
def dar(id_: str, conn: Conexao, quem: Pessoa, casa: DaCasa, corpo: Presente | None = None) -> dict | Response:
    """"Dei": the second step of the person calling's "vou dar" (marking it, when nobody had); answers
    the wish. The same 422 as marking for the owner and a wish of both."""
    return _dar(id_, True, conn, quem, casa, corpo and corpo.op_id)


@rotas.delete("/{id_}/presente/dado", response_model=None)
def desfazer_dado(id_: str, conn: Conexao, quem: Pessoa, casa: DaCasa, op_id: str | None = None) -> dict | Response:
    """Back from "dei" to "vou dar"; answers the wish."""
    return _dar(id_, False, conn, quem, casa, op_id)


@rotas.delete("/{id_}/presente", status_code=status.HTTP_204_NO_CONTENT)
def desmarcar(id_: str, conn: Conexao, quem: Pessoa, casa: DaCasa, op_id: str | None = None) -> None:
    """Undo one's own "vou dar"; the owner and a wish of both get the same 422 as when marking."""
    with _recusas():
        desejos.desmarcar(conn, id_, quem["id"], casa, _op(op_id))
