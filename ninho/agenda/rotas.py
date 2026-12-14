"""The route of the agenda under ``/api/agenda``. The server mounts this router behind the login, for
people who have the module ``agenda``; here the calls of ``eventos`` are only translated to HTTP."""
import re
import sqlite3
from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from ninho.agenda import contas, eventos
from ninho.servidor.dependencias import conexao

rotas = APIRouter(prefix="/api/agenda")

Conexao = Annotated[sqlite3.Connection, Depends(conexao)]

PADRAO = timedelta(days=30)   # with no ``ate``, the window ends this long after ``de``
LIMITE = timedelta(days=400)  # the longest window a request may ask for
FORMATO = re.compile(r"\d{4}-\d{2}-\d{2}")  # ``date.fromisoformat`` alone also takes 20261210 and 2026-W50


def _data(texto: str, nome: str) -> date:
    recusa = HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"'{nome}' deve ser uma data AAAA-MM-DD")
    if not FORMATO.fullmatch(texto):
        raise recusa
    try:
        return date.fromisoformat(texto)
    except ValueError as erro:
        raise recusa from erro


def _janela(de: str | None, ate: str | None) -> tuple[date, date]:
    """The days asked for, as dates; today and thirty days after it for what is not given (in UTC: there is
    no time zone database on prod). 422 for a date that is not one, an end before the start or a window too long."""
    hoje = datetime.now(UTC).date()
    inicio = hoje if de is None else _data(de, "de")
    # a ``de`` in the last days of year 9999 has no thirty days after it
    fim = min(inicio, date.max - PADRAO) + PADRAO if ate is None else _data(ate, "ate")
    if fim < inicio:
        antes_de = "'de'" if de is not None else "hoje (sem 'de', o período começa hoje)"
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"'ate' não pode ser antes de {antes_de}")
    if fim - inicio > LIMITE:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"o período pode ter no máximo {LIMITE.days} dias")
    return inicio, fim


@rotas.get("/eventos")
def listar(conn: Conexao, de: Annotated[str | None, Query()] = None, ate: Annotated[str | None, Query()] = None) -> dict:
    """The events of the marked calendars from ``de`` to ``ate`` (``AAAA-MM-DD``), after remaking the copy
    that is older than five minutes: the answer waits for Google. With nobody authorized, an empty list
    and ``sem_conta``. ``reautorizar``: whose account Google stopped taking (``eventos.listar``). When the app database is locked for the refresh, the copy is served as outdated."""
    inicio, fim = _janela(de, ate)
    if not contas.contas(conn):
        return {"eventos": [], "copiado_em": None, "desatualizada": False, "reautorizar": [], "sem_conta": True}
    travado = False
    try:
        eventos.atualizar(conn, datetime.now(UTC))
    except sqlite3.OperationalError:
        travado = True
    copia = eventos.listar(conn, inicio.isoformat(), fim.isoformat())
    return {**copia, "desatualizada": copia["desatualizada"] or travado, "sem_conta": False}
