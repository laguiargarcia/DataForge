"""The ninho house server (ADR 0006): ``uvicorn ninho.servidor.app:app``.

Configuration comes from the environment, read on every request:
- ``NINHO_WORKSPACE``: the GetFinance workspace folder, whose ``connections.yaml`` the finance routes
  (``ninho.financas.rotas``) read;
- ``NINHO_FINANCAS_ESTADO`` (optional): the workspace's state folder, where its lake, notices and edits
  live when they are kept apart from the code; unset, the workspace folder (``ninho.financas.pastas``).
  When set, its ``banco_app`` connection must be the file of ``NINHO_BANCO``, or the finance routes answer 503;
- ``NINHO_BANCO``: the app database, a SQLite file whose folder must exist (``ninho.servidor.banco``).
  Its table ``pessoas`` holds the people of the house (``ninho.servidor.pessoas``), so without it every route
  answers 503. Finances keeps its edits in the file of its ``banco_app`` connection.

Who is using ninho is a session per person (``ninho.servidor.dependencias``): ``POST /api/entrar`` takes
a person's name, with no password (decision df-szrn9: ninho is reached only inside the house's private
network), and answers the cookie of a session; ``POST /api/sair`` ends it. ``GET /api/pessoas``, the
people of the house, answers without a session: the screen asks "who are you?" with it. Every other
``/api/`` route answers 401 without a live session. Each module answers only to a person who has it, 403 to
anyone else: the finance router (``/api/financas``, ``ninho.financas.rotas``) needs ``financas``, the list's router (``/api/lista``,
``ninho.lista.rotas``) needs ``lista``, the wishlist's (``/api/desejos``, ``ninho.desejos.rotas``)
needs ``desejos``, the agenda's (``/api/agenda``, ``ninho.agenda.rotas``) needs ``agenda``. ``GET /api/eu`` says whose the session is and which modules they have. The ``/api/admin/`` routes (whose each account is,
also in ``ninho.financas.rotas``, and how the last backup and deploy went, ``ninho.servidor.saude``)
answer only to a person with the admin mark, 403 to anyone else.

The same server hands out the built screen (``ninho/telas/dist``) at ``/`` to anyone: it holds no
data, and the "who are you?" screen is part of it.
"""
import logging
import re
import sqlite3
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from ninho.agenda.rotas import rotas as rotas_agenda
from ninho.desejos.rotas import rotas as rotas_desejos
from ninho.financas import bancos
from ninho.financas.rotas import APELIDO, CONTAS_E_DONOS, CORRECOES, DECISOES, DIVISOES, EXPLICACOES, REVISOES, rotas as rotas_financas, rotas_admin as rotas_contas, workspace_do_ambiente
from ninho.lista.rotas import rotas as rotas_lista
from ninho.servidor import banco, dependencias, pessoas, sessoes
from ninho.servidor.saude import rotas as rotas_saude
from ninho.servidor.dependencias import Casa, Pessoa, conexao, exigir, exigir_admin

TELAS = Path(__file__).resolve().parents[1] / "telas" / "dist"

def importar_itens_do_env() -> int:
    """The Pluggy items still listed in the finance ``.env`` become rows of the one admin
    (``bancos.importar_do_env``, df-qrc49.2). Nothing happens while the finance routes would answer 503
    (the workspace or the state folder is not usable) or the house has no admin, or more than one."""
    try:
        workspace = workspace_do_ambiente()
    except HTTPException:
        return 0
    with banco.aberto(banco.caminho()) as conn:
        admins = [p["id"] for p in pessoas.listar(conn) if p["admin"]]
    return bancos.importar_do_env(workspace, admins[0]) if len(admins) == 1 else 0


_ITEM_NO_ENDERECO = re.compile(r"([?&]itemId=)[^&\s\"]*")


class SemItemNoLog(logging.Filter):
    """Takes the Pluggy item id out of the access log. On a phone the bank's login comes back to the screen as
    ``GET /?itemId=<id>`` (df-qrc49.10), and the access log keeps every address with its query: the id is a real
    value, which no log holds. The line stays, with the id cut."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(_ITEM_NO_ENDERECO.sub(r"\1...", a) if isinstance(a, str) else a for a in record.args)
        return True


_SEM_ITEM_NO_LOG = SemItemNoLog()


@asynccontextmanager
async def _subida(_: FastAPI) -> AsyncIterator[None]:
    # At the start, not at import: uvicorn sets its loggers up before it starts the app. Adding it twice adds it once.
    logging.getLogger("uvicorn.access").addFilter(_SEM_ITEM_NO_LOG)
    try:
        importar_itens_do_env()
    except Exception as erro:  # noqa: BLE001 -- the other modules must still start whatever is wrong with the finance files
        # Only the kind of error is said, never a value of the .env.
        logging.getLogger(__name__).warning("itens do .env não importados: %s", type(erro).__name__)
    yield


# No /docs, /redoc or /openapi.json: they answer without a session and would map every route.
app = FastAPI(title="ninho", docs_url=None, redoc_url=None, openapi_url=None, lifespan=_subida)


@app.middleware("http")
async def renovar_cookie(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """Send the session's cookie again when this request pushed the session forward, on any answer:
    an error of the route must not leave the browser's cookie behind the session it stands for."""
    response = await call_next(request)
    token = getattr(request.state, "sessao_renovada", None)
    if token:
        dependencias.por_cookie(response, token)
    return response


# The fixed 422 of each route whose body carries what must not be said back.
_FORA_DA_FORMA = {
    CONTAS_E_DONOS: "conta e dono fora da forma esperada",
    APELIDO: "investimento e apelido fora da forma esperada",
    CORRECOES: "transação e subcategoria fora da forma esperada",
    DECISOES: "lançamento, decisão e motivo fora da forma esperada",
    DIVISOES: "transação, divisão e outra pessoa fora da forma esperada",
    EXPLICACOES: "conta, fim do intervalo e motivo fora da forma esperada",
    REVISOES: "lançamentos fora da forma esperada",
}


@app.exception_handler(RequestValidationError)
async def corpo_invalido(request: Request, erro: RequestValidationError) -> Response:
    """FastAPI's 422 says back what was sent: at the owners' route that would be an account's id."""
    mensagem = _FORA_DA_FORMA.get(request.url.path)
    if mensagem is not None:
        return JSONResponse({"detail": mensagem}, status.HTTP_422_UNPROCESSABLE_CONTENT)
    return await request_validation_exception_handler(request, erro)



app.include_router(rotas_financas, dependencies=[Depends(exigir("financas"))])
app.include_router(rotas_contas, dependencies=[Depends(exigir_admin)])
app.include_router(rotas_saude, dependencies=[Depends(exigir_admin)])
app.include_router(rotas_lista, dependencies=[Depends(exigir("lista"))])
app.include_router(rotas_desejos, dependencies=[Depends(exigir("desejos"))])
app.include_router(rotas_agenda, dependencies=[Depends(exigir("agenda"))])


def _eu(pessoa: dict) -> dict:
    return {"id": pessoa["id"], "nome": pessoa["nome"], "modulos": pessoa["modulos"], "admin": pessoa["admin"]}


@app.get("/api/eu")
def eu(pessoa: Pessoa) -> dict:
    """Whose the session is (id and name), the modules they may open (the screen's bottom bar shows
    only those) and whether they have the admin mark."""
    return _eu(pessoa)


class Quem(BaseModel):
    nome: str = Field(default="", max_length=200)


@app.put("/api/eu/nome")
def trocar_de_nome(corpo: Quem, pessoa: Pessoa, conn: Annotated[sqlite3.Connection, Depends(conexao)]) -> dict:
    """The person of the session changes their own name (df-szrn9.4): the body of ``GET /api/eu`` with
    the new one. 422 with the reason for a name that cannot be kept, 409 when someone else has it."""
    try:
        return _eu(pessoas.renomear(conn, pessoa["id"], corpo.nome))
    except pessoas.Invalido as erro:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(erro)) from erro
    except pessoas.Repetido as erro:
        raise HTTPException(status.HTTP_409_CONFLICT, str(erro)) from erro
    except pessoas.Ausente as erro:   # deleted between the session check and the write
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "sem sessão: diga quem é você") from erro


@app.get("/api/pessoas")
def pessoas_da_casa(casa: Casa) -> dict:
    """The people of the house, ``{id, nome}`` each, to anyone, with or without a session: the
    screen's "who are you?" and whose a wish is."""
    return {"pessoas": casa}


@app.post("/api/entrar", status_code=status.HTTP_204_NO_CONTENT)
def abrir_sessao(corpo: Quem, request: Request, response: Response, conn: Annotated[sqlite3.Connection, Depends(conexao)]) -> None:
    """Say who you are: the name of a person of the house, in any case, opens a session and answers
    its cookie. An unknown or empty name answers 401."""
    token = pessoas.abrir_sessao(conn, corpo.nome)
    if token is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "ninguém com esse nome")
    anterior = request.cookies.get(sessoes.COOKIE, "")
    if anterior:
        sessoes.encerrar(conn, anterior)   # the session this browser had: its cookie is replaced now
    dependencias.por_cookie(response, token)


@app.post("/api/sair", status_code=status.HTTP_204_NO_CONTENT)
def encerrar_sessao(request: Request, response: Response, conn: Annotated[sqlite3.Connection, Depends(conexao)]) -> None:
    """Leave: end the session of the request, if there is one, and clear the cookie."""
    token = request.cookies.get(sessoes.COOKIE, "")
    if token:
        sessoes.encerrar(conn, token)
    dependencias.tirar_cookie(response)


@app.get("/{caminho:path}", include_in_schema=False)
def tela(caminho: str) -> FileResponse:
    """The built screen: its page at "/" and the files it asks for, open to anyone (the "who are you?"
    screen is in it, and Safari asks for the home-screen icon without cookies). Declared last, so every
    route above answers first; nothing outside the built folder is ever handed out."""
    pasta = TELAS.resolve()
    try:
        arquivo = (pasta / (caminho or "index.html")).resolve()
    except ValueError:  # a path the file system cannot hold, such as one with a null byte
        arquivo = None
    if arquivo is None or caminho.startswith("api/") or not arquivo.is_relative_to(pasta) or not arquivo.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "não encontrado")
    # The page names its files by the hash of their content; the page itself must be asked again.
    cabecalhos = {"Cache-Control": "no-cache"} if arquivo.name == "index.html" else None
    return FileResponse(arquivo, headers=cabecalhos)
