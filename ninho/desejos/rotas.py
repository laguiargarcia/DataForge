"""The routes of the wishlist under ``/api/desejos``. The server mounts this router behind the login,
for people who have the module ``desejos``, and hands each route the person calling, the people
of the house and which of them have the module; here the calls of ``desejos`` are only translated to HTTP. Every route
hands the rules the person calling, so what comes back is what that person sees (the owner never
sees the surprise gift's mark; a list hidden from that person, and its wishes, are a 404 like an id
that does not exist). The routes of the lists come first: ``/listas/{lista_id}``
must not be read as a wish's ``/{id_}/...``."""
import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, StrictBool, StrictInt

from ninho.desejos import desejos
from ninho.servidor.dependencias import Casa, Pessoa, com_modulo, conexao

rotas = APIRouter(prefix="/api/desejos")

Conexao = Annotated[sqlite3.Connection, Depends(conexao)]


class NovoDesejo(BaseModel, extra="forbid"):   # a misspelt field is 422, not silently ignored
    titulo: str
    lista_id: str
    anotacoes: list[str] = []


class Edicao(BaseModel, extra="forbid"):
    titulo: str | None = None
    lista_id: str | None = None
    realizado: StrictBool | None = None   # only JSON true or false
    prioridade: StrictInt | None = None   # 1, 2 or 3; null clears it


class NovaAnotacao(BaseModel, extra="forbid"):
    texto: str


class NovaLista(BaseModel, extra="forbid"):
    nome: str
    icone: str
    cor: str
    tipo: str
    dono: str | None
    escondida_de: str | None = None
    fixada: StrictBool = False
    arquivada: StrictBool = False


class EdicaoLista(BaseModel, extra="forbid"):   # the owner does not change
    nome: str | None = None
    tipo: str | None = None
    icone: str | None = None
    cor: str | None = None
    escondida_de: str | None = None
    fixada: StrictBool | None = None
    arquivada: StrictBool | None = None
    ordem: StrictInt | None = None


def _ausente(mensagem: str = "desejo não encontrado") -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, mensagem)


def _lista_ausente() -> HTTPException:
    return _ausente("lista não encontrada")


def _invalido(erro: desejos.Invalido) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(erro))


def _casa(casa: Casa, com_desejos: Annotated[set[str], Depends(com_modulo("desejos"))]) -> desejos.Casa:
    return desejos.Casa({pessoa["id"]: pessoa["nome"] for pessoa in casa}, com_desejos)


DaCasa = Annotated[desejos.Casa, Depends(_casa)]


@rotas.get("/listas")
def listar_listas(conn: Conexao, quem: Pessoa, casa: DaCasa) -> dict:
    """Every list the person calling sees, in its order."""
    return {"listas": desejos.listar_listas(conn, quem["id"], casa)}


@rotas.post("/listas", status_code=status.HTTP_201_CREATED)
def criar_lista(corpo: NovaLista, conn: Conexao, quem: Pessoa, casa: DaCasa) -> dict:
    try:
        return desejos.criar_lista(conn, corpo.model_dump(), quem["id"], casa)
    except desejos.Invalido as erro:
        raise _invalido(erro) from erro


@rotas.patch("/listas/{lista_id}")
def editar_lista(lista_id: str, corpo: EdicaoLista, conn: Conexao, quem: Pessoa, casa: DaCasa) -> dict:
    """Change the name, icon, colour, type, who it is hidden from, pinned, archived or its place; only
    the fields sent change."""
    try:
        return desejos.editar_lista(conn, lista_id, corpo.model_dump(exclude_unset=True), quem["id"], casa)
    except desejos.Invalido as erro:
        raise _invalido(erro) from erro
    except desejos.Ausente as erro:
        raise _lista_ausente() from erro


@rotas.delete("/listas/{lista_id}", status_code=status.HTTP_204_NO_CONTENT)
def apagar_lista(lista_id: str, conn: Conexao, quem: Pessoa, casa: DaCasa) -> None:
    """Delete an empty list; one with items is 422."""
    try:
        desejos.apagar_lista(conn, lista_id, quem["id"], casa)
    except desejos.Invalido as erro:
        raise _invalido(erro) from erro
    except desejos.Ausente as erro:
        raise _lista_ausente() from erro


@rotas.get("")
def listar(conn: Conexao, quem: Pessoa, casa: DaCasa, lista: str | None = None) -> dict:
    """Every wish with its notes, or those of the list <lista>: the ones not fulfilled first (newest
    on top), then the fulfilled ones."""
    try:
        return {"desejos": desejos.listar(conn, quem["id"], casa, lista)}
    except desejos.Ausente as erro:
        raise _lista_ausente() from erro


@rotas.post("", status_code=status.HTTP_201_CREATED)
def adicionar(corpo: NovoDesejo, conn: Conexao, quem: Pessoa, casa: DaCasa) -> dict:
    """The new wish, with the name of the person logged in as who added it."""
    try:
        return desejos.adicionar(conn, corpo.model_dump(exclude_unset=True), quem["id"], casa)
    except desejos.Invalido as erro:
        raise _invalido(erro) from erro


@rotas.patch("/{id_}")
def editar(id_: str, corpo: Edicao, conn: Conexao, quem: Pessoa, casa: DaCasa) -> dict:
    """Change the title, its list (moving it), whether it is fulfilled or its priority; only the fields
    sent change."""
    try:
        return desejos.editar(conn, id_, corpo.model_dump(exclude_unset=True), quem["id"], casa)
    except desejos.Invalido as erro:
        raise _invalido(erro) from erro
    except desejos.Ausente as erro:
        raise _ausente() from erro


@rotas.delete("/{id_}", status_code=status.HTTP_204_NO_CONTENT)
def apagar(id_: str, conn: Conexao, quem: Pessoa, casa: DaCasa) -> None:
    try:
        desejos.apagar(conn, id_, quem["id"], casa)
    except desejos.Ausente as erro:
        raise _ausente() from erro


@rotas.post("/{id_}/anotacoes", status_code=status.HTTP_201_CREATED)
def anotar(id_: str, corpo: NovaAnotacao, conn: Conexao, quem: Pessoa, casa: DaCasa) -> dict:
    """Add a note at the end of the wish; answers the wish."""
    try:
        return desejos.anotar(conn, id_, corpo.texto, quem["id"], casa)
    except desejos.Invalido as erro:
        raise _invalido(erro) from erro
    except desejos.Ausente as erro:
        raise _ausente() from erro


@rotas.delete("/{id_}/anotacoes/{anotacao_id}", status_code=status.HTTP_204_NO_CONTENT)
def desanotar(id_: str, anotacao_id: str, conn: Conexao, quem: Pessoa, casa: DaCasa) -> None:
    try:
        desejos.desanotar(conn, id_, anotacao_id, quem["id"], casa)
    except desejos.Ausente as erro:
        raise _ausente("anotação não encontrada") from erro


@rotas.put("/{id_}/presente")
def marcar(id_: str, conn: Conexao, quem: Pessoa, casa: DaCasa) -> dict:
    """"Vou dar": the person calling will give this wish of another person; answers the wish. The
    owner's own wish, a wish of both and one of a 'simples' list are 422, the same whether or not
    someone marked it."""
    try:
        return desejos.marcar(conn, id_, quem["id"], casa)
    except desejos.Invalido as erro:
        raise _invalido(erro) from erro
    except desejos.Ausente as erro:
        raise _ausente() from erro
    except desejos.DeOutraPessoa as erro:
        raise HTTPException(status.HTTP_409_CONFLICT, str(erro)) from erro


def _dar(id_: str, dado: bool, conn: sqlite3.Connection, quem: dict, casa: desejos.Casa) -> dict:
    try:
        return desejos.dar(conn, id_, dado, quem["id"], casa)
    except desejos.Invalido as erro:
        raise _invalido(erro) from erro
    except desejos.Ausente as erro:
        raise _ausente() from erro
    except desejos.DeOutraPessoa as erro:
        raise HTTPException(status.HTTP_409_CONFLICT, str(erro)) from erro


@rotas.put("/{id_}/presente/dado")
def dar(id_: str, conn: Conexao, quem: Pessoa, casa: DaCasa) -> dict:
    """"Dei": the second step of the person calling's "vou dar" (marking it, when nobody had); answers
    the wish. The same 422 as marking for the owner, a wish of both and one of a 'simples' list."""
    return _dar(id_, True, conn, quem, casa)


@rotas.delete("/{id_}/presente/dado")
def desfazer_dado(id_: str, conn: Conexao, quem: Pessoa, casa: DaCasa) -> dict:
    """Back from "dei" to "vou dar"; answers the wish."""
    return _dar(id_, False, conn, quem, casa)


@rotas.delete("/{id_}/presente", status_code=status.HTTP_204_NO_CONTENT)
def desmarcar(id_: str, conn: Conexao, quem: Pessoa, casa: DaCasa) -> None:
    """Undo one's own "vou dar"; the owner, a wish of both and one of a 'simples' list get the same
    422 as when marking."""
    try:
        desejos.desmarcar(conn, id_, quem["id"], casa)
    except desejos.Invalido as erro:
        raise _invalido(erro) from erro
    except desejos.Ausente as erro:
        raise _ausente() from erro
    except desejos.DeOutraPessoa as erro:
        raise HTTPException(status.HTTP_409_CONFLICT, str(erro)) from erro
