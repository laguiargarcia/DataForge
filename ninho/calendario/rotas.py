"""The routes of the calendar under ``/api/calendario``. The server mounts this router behind the login,
for people who have the module ``calendario``; here the calls of ``itens`` are only translated to HTTP. Every
route hands the rules the person calling, so what comes back is what that person sees."""
import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, StrictBool

from ninho.calendario import itens
from ninho.servidor.dependencias import Pessoa, com_modulo, conexao

rotas = APIRouter(prefix="/api/calendario")

Conexao = Annotated[sqlite3.Connection, Depends(conexao)]
ComCalendario = Annotated[set[str], Depends(com_modulo("calendario"))]


class NovoItem(BaseModel, extra="forbid"):   # a misspelt field is 422, not silently ignored
    tipo: str
    titulo: str
    id: str | None = None       # made on the phone
    de: str | None = None
    ate: str | None = None
    inicio: str | None = None
    fim: str | None = None
    dono: str | None = None     # not sent: who creates it; null: both
    escondido: StrictBool = False


def _invalido(erro: itens.Invalido) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(erro))


@rotas.get("/dias")
def dias(de: str, ate: str, conn: Conexao, quem: Pessoa) -> dict:
    """Each day of the interval with its items, and what day today is."""
    try:
        return itens.dias(conn, de, ate, quem["id"])
    except itens.Invalido as erro:
        raise _invalido(erro) from erro


@rotas.post("/itens", status_code=status.HTTP_201_CREATED)
def criar(corpo: NovoItem, conn: Conexao, quem: Pessoa, com_calendario: ComCalendario) -> dict:
    """The new item; sent again with the same id, the one already saved."""
    try:
        return itens.criar(conn, corpo.model_dump(exclude_unset=True), quem["id"], com_calendario)
    except itens.Invalido as erro:
        raise _invalido(erro) from erro
    except itens.Repetido as erro:
        raise HTTPException(status.HTTP_409_CONFLICT, str(erro)) from erro


@rotas.get("/carimbo")
def carimbo(conn: Conexao, quem: Pessoa) -> dict:
    """Another value after any change to what the person sees: the screen re-reads only then."""
    return {"carimbo": itens.carimbo(conn, quem["id"])}
