"""The routes of the shopping lists under ``/api/lista``. The server mounts this router behind the
login, for people who have the module ``lista``; here the calls of ``itens`` are only translated to HTTP."""
import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, StrictBool, StrictInt

from ninho.lista import itens
from ninho.servidor.dependencias import Pessoa, conexao

rotas = APIRouter(prefix="/api/lista")

Conexao = Annotated[sqlite3.Connection, Depends(conexao)]


class NovoItem(BaseModel):
    texto: str
    lista_id: str | None = None   # without it: the first open list, for the screen from before the lists


class MudancaItem(BaseModel, extra="forbid"):
    comprado: bool | None = None
    categoria: str | None = None   # null takes the item out of its aisle


class Limpeza(BaseModel, extra="forbid"):
    lista_id: str | None = None


class Devolucao(BaseModel, extra="forbid"):
    ids: list[str]


class NovaLista(BaseModel, extra="forbid"):   # a misspelt field is 422, not silently ignored
    nome: str
    icone: str
    cor: str
    fixada: StrictBool = False
    arquivada: StrictBool = False


class EdicaoLista(BaseModel, extra="forbid"):
    nome: str | None = None
    icone: str | None = None
    cor: str | None = None
    fixada: StrictBool | None = None
    arquivada: StrictBool | None = None
    ordem: StrictInt | None = None


def _ausente(mensagem: str = "item não encontrado") -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, mensagem)


def _lista_ausente() -> HTTPException:
    return _ausente("lista não encontrada")


def _invalido(erro: itens.Invalido) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(erro))


@rotas.get("/listas")
def listar_listas(conn: Conexao) -> dict:
    """Every list, in its order."""
    return {"listas": itens.listar_listas(conn)}


@rotas.post("/listas", status_code=status.HTTP_201_CREATED)
def criar_lista(corpo: NovaLista, conn: Conexao) -> dict:
    try:
        return itens.criar_lista(conn, corpo.model_dump())
    except itens.Invalido as erro:
        raise _invalido(erro) from erro


@rotas.patch("/listas/{lista_id}")
def editar_lista(lista_id: str, corpo: EdicaoLista, conn: Conexao) -> dict:
    """Change the name, icon, colour, pinned, archived or its place; only the fields sent change."""
    try:
        return itens.editar_lista(conn, lista_id, corpo.model_dump(exclude_unset=True))
    except itens.Invalido as erro:
        raise _invalido(erro) from erro
    except itens.Ausente as erro:
        raise _lista_ausente() from erro


@rotas.delete("/listas/{lista_id}", status_code=status.HTTP_204_NO_CONTENT)
def apagar_lista(lista_id: str, conn: Conexao) -> None:
    """Delete an empty list; one with items is 422."""
    try:
        itens.apagar_lista(conn, lista_id)
    except itens.Invalido as erro:
        raise _invalido(erro) from erro
    except itens.Ausente as erro:
        raise _lista_ausente() from erro


@rotas.get("/itens")
def listar(conn: Conexao) -> dict:
    """Every item of every list, each with its lista_id: the ones to buy first (newest on top), then
    the bought ones."""
    return {"itens": itens.listar(conn)}


@rotas.post("/itens", status_code=status.HTTP_201_CREATED)
def adicionar(corpo: NovoItem, conn: Conexao, quem: Pessoa) -> dict:
    """The new item on its list, with the name of the person logged in as who added it."""
    try:
        return itens.adicionar(conn, corpo.texto, quem["nome"], corpo.lista_id)
    except itens.Invalido as erro:
        raise _invalido(erro) from erro
    except itens.Ausente as erro:
        raise _lista_ausente() from erro


@rotas.patch("/itens/{id_}")
def mudar_item(id_: str, corpo: MudancaItem, conn: Conexao) -> dict:
    """Mark bought or not (``comprado``) and put in an aisle (``categoria``): what is sent, at least one."""
    if corpo.comprado is None and "categoria" not in corpo.model_fields_set:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "falta comprado ou categoria")
    try:
        # The aisle first, so an aisle that is not one leaves the mark untouched too (422).
        item = itens.categorizar(conn, id_, corpo.categoria) if "categoria" in corpo.model_fields_set else {}
        return itens.marcar(conn, id_, corpo.comprado) if corpo.comprado is not None else item
    except itens.Invalido as erro:
        raise _invalido(erro) from erro
    except itens.Ausente as erro:
        raise _ausente() from erro


@rotas.delete("/itens/{id_}", status_code=status.HTTP_204_NO_CONTENT)
def apagar(id_: str, conn: Conexao) -> None:
    try:
        itens.apagar(conn, id_)
    except itens.Ausente as erro:
        raise _ausente() from erro


@rotas.post("/limpar-comprados")
def limpar_comprados(conn: Conexao, corpo: Limpeza | None = None) -> dict:
    """Move the bought items of the list sent (an unknown one is 404), or of every list without one,
    to the history; answers their ids, which /desfazer-limpeza takes."""
    try:
        return {"limpos": itens.limpar_comprados(conn, corpo.lista_id if corpo else None)}
    except itens.Ausente as erro:
        raise _lista_ausente() from erro


@rotas.post("/desfazer-limpeza")
def desfazer_limpeza(corpo: Devolucao, conn: Conexao) -> dict:
    """Put the cleared items back on their lists; answers how many came back."""
    return {"devolvidos": itens.desfazer_limpeza(conn, corpo.ids)}


@rotas.get("/carimbo")
def carimbo(conn: Conexao) -> dict:
    """What changes when any list or item changes: the screen re-reads only when it differs."""
    return {"carimbo": itens.carimbo(conn)}


@rotas.get("/historico")
def historico(conn: Conexao) -> dict:
    """What each list bought and cleared: each text once, most recently bought first."""
    return {"itens": itens.historico(conn)}
