"""The routes of the shopping lists under ``/api/lista``. The server mounts this router behind the
login, for people who have the module ``lista``; here the calls of ``itens`` are only translated to HTTP.

A phone without a network sends its changes later (docs/architecture-v2/mobile-client.md, "The queue"): a
creation takes the ``id`` the phone made (and the same value as ``op_id``, which the queue sends with every
change), and every other write an ``op_id``, in the body or, in a DELETE, in the query. Sent again, a change is applied once and answers 2xx: with nothing to show (204) when what it changed is
gone since."""
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, StrictBool, StrictInt

from ninho.lista import itens
from ninho.servidor.dependencias import Pessoa, conexao
from ninho.servidor.operacoes import id_valido

rotas = APIRouter(prefix="/api/lista")

Conexao = Annotated[sqlite3.Connection, Depends(conexao)]


class NovoItem(BaseModel, extra="forbid"):   # a misspelt field is 422, not silently ignored
    texto: str
    lista_id: str | None = None   # without it: the first open list, for the screen from before the lists
    id: str | None = None         # made on the phone
    op_id: str | None = None      # the phone's queue sends it with every change: of a creation, the id again


class Marca(BaseModel, extra="forbid"):
    comprado: bool
    op_id: str | None = None      # made on the phone


class Limpeza(BaseModel, extra="forbid"):
    lista_id: str | None = None
    ids: list[str] | None = None  # only these, among the bought ones: the ones the person saw
    op_id: str | None = None


class Devolucao(BaseModel, extra="forbid"):
    ids: list[str]
    op_id: str | None = None


class NovaLista(BaseModel, extra="forbid"):
    nome: str
    icone: str
    cor: str
    fixada: StrictBool = False
    arquivada: StrictBool = False
    id: str | None = None         # made on the phone
    op_id: str | None = None      # of a creation, the id again


class EdicaoLista(BaseModel, extra="forbid"):
    nome: str | None = None
    icone: str | None = None
    cor: str | None = None
    fixada: StrictBool | None = None
    arquivada: StrictBool | None = None
    ordem: StrictInt | None = None
    op_id: str | None = None


@contextmanager
def _recusas(ausente: str = "item não encontrado") -> Iterator[None]:
    """What the rules refuse, as HTTP."""
    try:
        yield
    except itens.Invalido as erro:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(erro)) from erro
    except itens.Ausente as erro:
        raise HTTPException(status.HTTP_404_NOT_FOUND, ausente) from erro
    except itens.Conflito as erro:
        raise HTTPException(status.HTTP_409_CONFLICT, str(erro)) from erro


_LISTA_AUSENTE = "lista não encontrada"


def _envio(quem: dict, valor: str | None, campo: str = "op_id") -> itens.Envio | None:
    """The change as the phone may send it again, when it came with an id; a bad one is Invalido."""
    return None if valor is None else itens.Envio(quem["id"], id_valido(valor, campo))


def _criacao(quem: dict, corpo: NovoItem | NovaLista) -> itens.Envio | None:
    """A creation as the phone may send it again: its ``id`` is its op_id, so an ``op_id`` that is not the id
    (or comes without one) is Invalido."""
    if corpo.op_id is not None and corpo.op_id != corpo.id:
        raise itens.Invalido("numa criação o op_id é o id")
    return _envio(quem, corpo.id, "id")


def _ou_nada(coisa: dict | None) -> dict | Response:
    """What a change answers; sent again with what it changed gone since, nothing (204)."""
    return Response(status_code=status.HTTP_204_NO_CONTENT) if coisa is None else coisa


@rotas.get("/listas")
def listar_listas(conn: Conexao) -> dict:
    """Every list, in its order."""
    return {"listas": itens.listar_listas(conn)}


@rotas.post("/listas", status_code=status.HTTP_201_CREATED, response_model=None)
def criar_lista(corpo: NovaLista, conn: Conexao, quem: Pessoa) -> dict | Response:
    """The new list; with an ``id`` made on the phone and sent again, the one already saved."""
    with _recusas():
        return _ou_nada(itens.criar_lista(conn, corpo.model_dump(exclude={"id", "op_id"}), _criacao(quem, corpo)))


@rotas.patch("/listas/{lista_id}", response_model=None)
def editar_lista(lista_id: str, corpo: EdicaoLista, conn: Conexao, quem: Pessoa) -> dict | Response:
    """Change the name, icon, colour, pinned, archived or its place; only the fields sent change."""
    mudancas = corpo.model_dump(exclude_unset=True, exclude={"op_id"})
    with _recusas(_LISTA_AUSENTE):
        return _ou_nada(itens.editar_lista(conn, lista_id, mudancas, _envio(quem, corpo.op_id)))


@rotas.delete("/listas/{lista_id}", status_code=status.HTTP_204_NO_CONTENT)
def apagar_lista(lista_id: str, conn: Conexao, quem: Pessoa, op_id: str | None = None) -> None:
    """Delete an empty list; one with items is 422."""
    with _recusas(_LISTA_AUSENTE):
        itens.apagar_lista(conn, lista_id, _envio(quem, op_id))


@rotas.get("/itens")
def listar(conn: Conexao) -> dict:
    """Every item of every list, each with its lista_id: the ones to buy first (newest on top), then
    the bought ones."""
    return {"itens": itens.listar(conn)}


@rotas.post("/itens", status_code=status.HTTP_201_CREATED, response_model=None)
def adicionar(corpo: NovoItem, conn: Conexao, quem: Pessoa) -> dict | Response:
    """The new item on its list, with the name of the person logged in as who added it; with an ``id`` made on
    the phone and sent again, the one already saved."""
    with _recusas(_LISTA_AUSENTE):
        return _ou_nada(itens.adicionar(conn, corpo.texto, quem["nome"], corpo.lista_id, _criacao(quem, corpo)))


@rotas.patch("/itens/{id_}", response_model=None)
def marcar(id_: str, corpo: Marca, conn: Conexao, quem: Pessoa) -> dict | Response:
    with _recusas():
        return _ou_nada(itens.marcar(conn, id_, corpo.comprado, _envio(quem, corpo.op_id)))


@rotas.delete("/itens/{id_}", status_code=status.HTTP_204_NO_CONTENT)
def apagar(id_: str, conn: Conexao, quem: Pessoa, op_id: str | None = None) -> None:
    with _recusas():
        itens.apagar(conn, id_, _envio(quem, op_id))


@rotas.post("/limpar-comprados")
def limpar_comprados(conn: Conexao, quem: Pessoa, corpo: Limpeza | None = None) -> dict:
    """Move the bought items of the list sent (an unknown one is 404), or of every list without one,
    to the history, and with ``ids`` only those; answers the ids that went, which /desfazer-limpeza takes."""
    pedido = corpo or Limpeza()
    with _recusas(_LISTA_AUSENTE):
        return {"limpos": itens.limpar_comprados(conn, pedido.lista_id, pedido.ids, _envio(quem, pedido.op_id))}


@rotas.post("/desfazer-limpeza")
def desfazer_limpeza(corpo: Devolucao, conn: Conexao, quem: Pessoa) -> dict:
    """Put the cleared items back on their lists; answers how many came back."""
    with _recusas():
        return {"devolvidos": itens.desfazer_limpeza(conn, corpo.ids, _envio(quem, corpo.op_id))}


@rotas.get("/carimbo")
def carimbo(conn: Conexao) -> dict:
    """What changes when any list or item changes: the screen re-reads only when it differs."""
    return {"carimbo": itens.carimbo(conn)}


@rotas.get("/historico")
def historico(conn: Conexao) -> dict:
    """What each list bought and cleared: each text once, most recently bought first."""
    return {"itens": itens.historico(conn)}
