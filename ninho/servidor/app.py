"""The ninho house server (ADR 0006): ``uvicorn ninho.servidor.app:app``.

Configuration comes from the environment, read on every request:
- ``NINHO_WORKSPACE``: the GetFinance workspace folder, whose ``connections.yaml`` the finance routes
  (``ninho.financas.rotas``) read;
- ``NINHO_FINANCAS_ESTADO`` (optional): the workspace's state folder, where its lake, notices and edits
  live when they are kept apart from the code; unset, the workspace folder (``ninho.financas.pastas``).
  When set, its ``banco_app`` connection must be the file of ``NINHO_BANCO``, or the finance routes answer 503;
- ``NINHO_BANCO``: the app database, a SQLite file whose folder must exist (``ninho.servidor.banco``).
  Its table ``pessoas`` holds who may log in (``ninho.servidor.pessoas``), so without it every route
  answers 503. Finances keeps its edits in the file of its ``banco_app`` connection.

Login is a session per person (``ninho.servidor.dependencias``): ``POST /api/entrar`` checks a name
and a password and answers the cookie of a session; ``POST /api/sair`` ends it. Every other ``/api/``
route answers 401 without a live session. Each module answers only to a person who has it, 403 to
anyone else: the finance router (``/api/financas``, ``ninho.financas.rotas``) needs ``financas``, the list's router (``/api/lista``,
``ninho.lista.rotas``) needs ``lista``, the wishlist's (``/api/desejos``, ``ninho.desejos.rotas``)
needs ``desejos``, the agenda's (``/api/agenda``, ``ninho.agenda.rotas``) needs ``agenda``. ``GET /api/eu`` says who is logged in and which modules they have;
``GET /api/pessoas``, the people of the house. The ``/api/admin/`` routes (whose each account is,
also in ``ninho.financas.rotas``, and how the last backup and deploy went, ``ninho.servidor.saude``)
answer only to a person with the admin mark, 403 to anyone else.

The same server hands out the built screen (``ninho/telas/dist``) at ``/`` to anyone: it holds no
data, and the login form is part of it.
"""
import sqlite3
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from ninho.agenda.rotas import rotas as rotas_agenda
from ninho.desejos.rotas import rotas as rotas_desejos
from ninho.financas.rotas import APELIDO, CONTAS_E_DONOS, CORRECOES, DECISOES, DIVISOES, EXPLICACOES, REVISOES, rotas as rotas_financas, rotas_admin as rotas_contas
from ninho.lista.rotas import rotas as rotas_lista
from ninho.servidor import dependencias, sessoes
from ninho.servidor.saude import rotas as rotas_saude
from ninho.servidor.dependencias import Casa, Pessoa, conexao, entrar, exigir, exigir_admin

TELAS = Path(__file__).resolve().parents[1] / "telas" / "dist"

# No /docs, /redoc or /openapi.json: they answer without a login and would map every route.
app = FastAPI(title="ninho", docs_url=None, redoc_url=None, openapi_url=None)
ENTRAR = "/api/entrar"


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
    ENTRAR: "nome e senha fora da forma esperada",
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
    """FastAPI's 422 says back what was sent: at the login that would be the password, at the
    owners' route an account's id."""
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


@app.get("/api/eu")
def eu(pessoa: Pessoa) -> dict:
    """Who is logged in (id and name), the modules they may open (the screen's bottom bar shows
    only those) and whether they have the admin mark."""
    return {"id": pessoa["id"], "nome": pessoa["nome"], "modulos": pessoa["modulos"], "admin": pessoa["admin"]}


@app.get("/api/pessoas", dependencies=[Depends(entrar)])
def pessoas_da_casa(casa: Casa) -> dict:
    """The people of the house, ``{id, nome}`` each, to anyone logged in: whose a wish is."""
    return {"pessoas": casa}


class Credenciais(BaseModel):
    nome: str = Field(default="", max_length=200)
    senha: str = Field(default="", max_length=1000)


@app.post(ENTRAR, status_code=status.HTTP_204_NO_CONTENT)
def abrir_sessao(corpo: Credenciais, request: Request, response: Response, conn: Annotated[sqlite3.Connection, Depends(conexao)]) -> None:
    """Log in: a right name and password open a session and answer its cookie. A wrong password, an
    unknown name and an empty field all answer the same 401; a body out of shape, a fixed 422."""
    token = dependencias.abrir_sessao(conn, corpo.nome, corpo.senha)
    if token is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "nome ou senha errados")
    anterior = request.cookies.get(sessoes.COOKIE, "")
    if anterior:
        sessoes.encerrar(conn, anterior)   # the session this browser had: its cookie is replaced now
    dependencias.por_cookie(response, token)


@app.post("/api/sair", status_code=status.HTTP_204_NO_CONTENT)
def encerrar_sessao(request: Request, response: Response, conn: Annotated[sqlite3.Connection, Depends(conexao)]) -> None:
    """Log out: end the session of the request, if there is one, and clear the cookie."""
    token = request.cookies.get(sessoes.COOKIE, "")
    if token:
        sessoes.encerrar(conn, token)
    dependencias.tirar_cookie(response)


@app.get("/{caminho:path}", include_in_schema=False)
def tela(caminho: str) -> FileResponse:
    """The built screen: its page at "/" and the files it asks for, open to anyone (the login form
    is in it, and Safari asks for the home-screen icon without cookies). Declared last, so every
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
