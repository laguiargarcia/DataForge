"""The routes of the calendar under ``/api/calendario``. The server mounts this router behind the login,
for people who have the module ``calendario``; here the calls of ``itens`` and ``etiquetas`` are only translated to HTTP. Every
route hands the rules the person calling, so what comes back is what that person sees."""
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, StrictBool, StrictInt

from ninho.calendario import etiquetas, itens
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
    etiqueta_id: str | None = None
    escondido: StrictBool = False
    repete: str | None = None                  # an RRULE: a series
    depois_de_feito: StrictInt | None = None   # days: an afazer that comes back after it is done


class Mudado(BaseModel, extra="forbid"):   # a field not sent stays as it is
    tipo: str = ""
    titulo: str = ""
    de: str | None = None       # null: no date
    ate: str | None = None      # not sent with ``de``: the item is only on that day
    inicio: str | None = None
    fim: str | None = None
    dono: str | None = None     # null: both
    etiqueta_id: str | None = None   # null: none
    escondido: StrictBool = False
    repete: str | None = None                  # null: does not repeat
    depois_de_feito: StrictInt | None = None
    alcance: str | None = None      # on a series: so, proximos or todos, from the ``ocorrencia`` on
    ocorrencia: str | None = None
    op_id: str | None = None    # made on the phone


class NovaEtiqueta(BaseModel, extra="forbid"):
    nome: str
    cor: str
    id: str | None = None       # made on the phone


class EtiquetaMudada(BaseModel, extra="forbid"):   # a field not sent stays as it is
    nome: str = ""
    cor: str = ""
    op_id: str | None = None


class Apagado(BaseModel, extra="forbid"):
    op_id: str | None = None
    alcance: str | None = None      # as in Mudado
    ocorrencia: str | None = None


class Feito(BaseModel, extra="forbid"):
    ocorrencia: str | None      # null: an afazer without a date
    op_id: str | None = None


class Desfeito(BaseModel, extra="forbid"):
    op_id: str


@contextmanager
def _recusas() -> Iterator[None]:
    """What the rules refuse, as HTTP."""
    try:
        yield
    except itens.Invalido as erro:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(erro)) from erro
    except itens.NaoExiste as erro:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(erro)) from erro
    except itens.Conflito as erro:
        raise HTTPException(status.HTTP_409_CONFLICT, str(erro)) from erro


@rotas.get("/dias")
def dias(de: str, ate: str, conn: Conexao, quem: Pessoa) -> dict:
    """Each day of the interval with its items, the overdue ones when today is among them, and what day today is."""
    with _recusas():
        return itens.dias(conn, de, ate, quem["id"])


@rotas.get("/sem-data")
def sem_data(conn: Conexao, quem: Pessoa) -> dict:
    """The afazeres without a date, to do or done today, and what day today is."""
    return itens.sem_data(conn, quem["id"])


@rotas.post("/itens", status_code=status.HTTP_201_CREATED)
def criar(corpo: NovoItem, conn: Conexao, quem: Pessoa, com_calendario: ComCalendario) -> dict:
    """The new item; sent again with the same id, the one already saved."""
    with _recusas():
        return itens.criar(conn, corpo.model_dump(exclude_unset=True), quem["id"], com_calendario)


@rotas.patch("/itens/{id_}")
def mudar(id_: str, corpo: Mudado, conn: Conexao, quem: Pessoa, com_calendario: ComCalendario) -> dict:
    """The item with the fields sent in place of the ones it had."""
    with _recusas():
        return itens.mudar(conn, id_, corpo.model_dump(exclude_unset=True), quem["id"], com_calendario)


@rotas.delete("/itens/{id_}")
def apagar(id_: str, pedido: Annotated[Apagado, Query()], conn: Conexao, quem: Pessoa) -> dict:
    with _recusas():
        return itens.apagar(conn, id_, pedido.model_dump(), quem["id"])


@rotas.put("/itens/{id_}/feito")
def marcar(id_: str, corpo: Feito, conn: Conexao, quem: Pessoa) -> dict:
    with _recusas():
        return itens.marcar(conn, id_, corpo.model_dump(), True, quem["id"])


@rotas.delete("/itens/{id_}/feito")
def desmarcar(id_: str, conn: Conexao, quem: Pessoa, ocorrencia: str | None = None, op_id: str | None = None) -> dict:
    """Without ``ocorrencia``, the mark of an afazer without a date."""
    with _recusas():
        return itens.marcar(conn, id_, {"ocorrencia": ocorrencia, "op_id": op_id}, False, quem["id"])


@rotas.get("/etiquetas")
def ler_etiquetas(conn: Conexao, _: Pessoa) -> dict:
    """The tags of the house, the same for everyone."""
    return {"etiquetas": etiquetas.todas(conn)}


@rotas.post("/etiquetas", status_code=status.HTTP_201_CREATED)
def criar_etiqueta(corpo: NovaEtiqueta, conn: Conexao, quem: Pessoa) -> dict:
    """The new tag; sent again with the same id, the one already saved."""
    with _recusas():
        return etiquetas.criar(conn, corpo.model_dump(exclude_unset=True), quem["id"])


@rotas.patch("/etiquetas/{id_}")
def mudar_etiqueta(id_: str, corpo: EtiquetaMudada, conn: Conexao, quem: Pessoa) -> dict:
    with _recusas():
        return etiquetas.mudar(conn, id_, corpo.model_dump(exclude_unset=True), quem["id"])


@rotas.delete("/etiquetas/{id_}")
def apagar_etiqueta(id_: str, conn: Conexao, quem: Pessoa, op_id: str | None = None) -> dict:
    """The tag is gone; its items stay, without a colour."""
    with _recusas():
        return etiquetas.apagar(conn, id_, {"op_id": op_id}, quem["id"])


@rotas.post("/desfazer")
def desfazer(corpo: Desfeito, conn: Conexao, quem: Pessoa) -> dict:
    """What a change replaced is back; 409 when someone changed the same thing since."""
    with _recusas():
        return itens.desfazer(conn, corpo.op_id, quem["id"])


@rotas.get("/carimbo")
def carimbo(conn: Conexao, quem: Pessoa) -> dict:
    """Another value after any change to what the person sees: the screen re-reads only then."""
    return {"carimbo": itens.carimbo(conn, quem["id"])}
