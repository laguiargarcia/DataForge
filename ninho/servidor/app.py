"""The ninho house server (ADR 0006): ``uvicorn ninho.servidor.app:app``.

Configuration comes from the environment, read on every request:
- ``NINHO_WORKSPACE``: the GetFinance workspace folder, whose ``data/curated`` holds the published tables;
- ``NINHO_BANCO``: the app database, a SQLite file whose folder must exist (``ninho.servidor.banco``).
  Its table ``pessoas`` holds who may log in (``ninho.servidor.pessoas``), so without it every route
  answers 503. Finances keeps its edits in the workspace, not here.

Login is a session per person (``ninho.servidor.dependencias``): ``POST /api/entrar`` checks a name
and a password and answers the cookie of a session; ``POST /api/sair`` ends it. Every other ``/api/``
route answers 401 without a live session. Each module answers only to a person who has it, 403 to
anyone else: the finance routes below need ``financas``, the list's router (``/api/lista``,
``ninho.lista.rotas``) needs ``lista``, the wishlist's (``/api/desejos``, ``ninho.desejos.rotas``)
needs ``desejos``. ``GET /api/eu`` says who is logged in and which modules they have;
``GET /api/pessoas``, the people of the house. The ``/api/admin/`` routes (whose each account is)
answer only to a person with the admin mark, 403 to anyone else.

The same server hands out the built screen (``ninho/telas/dist``) at ``/`` to anyone: it holds no
data, and the login form is part of it.
"""
import logging
import os
import sqlite3
import uuid
from collections.abc import Awaitable, Callable
from datetime import date
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from ninho.desejos.rotas import rotas as rotas_desejos
from ninho.financas import aplicar, avisos, donos, edicoes, extratos, investimentos, leitura
from ninho.lista.rotas import rotas as rotas_lista
from ninho.servidor import banco, dependencias, pessoas, sessoes
from ninho.servidor.dependencias import Casa, Pessoa, conexao, entrar, exigir, exigir_admin

TELAS = Path(__file__).resolve().parents[1] / "telas" / "dist"
MES = r"^\d{4}-(0[1-9]|1[0-2])$"

_STATUS = {"invalido": 422, "conflito": 409, "ausente": 404}

# No /docs, /redoc or /openapi.json: they answer without a login and would map every route.
app = FastAPI(title="ninho", docs_url=None, redoc_url=None, openapi_url=None)
_log = logging.getLogger("ninho")
_FINANCAS = [Depends(exigir("financas"))]
ENTRAR = "/api/entrar"
CONTAS_E_DONOS = "/api/admin/contas"
APELIDO = "/api/financas/investimentos/apelido"


@app.middleware("http")
async def renovar_cookie(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """Send the session's cookie again when this request pushed the session forward, on any answer:
    an error of the route must not leave the browser's cookie behind the session it stands for."""
    response = await call_next(request)
    token = getattr(request.state, "sessao_renovada", None)
    if token:
        dependencias.por_cookie(response, token)
    return response


@app.exception_handler(RequestValidationError)
async def corpo_invalido(request: Request, erro: RequestValidationError) -> Response:
    """FastAPI's 422 says back what was sent: at the login that would be the password, at the
    owners' route an account's id."""
    if request.url.path == ENTRAR:
        return JSONResponse({"detail": "nome e senha fora da forma esperada"}, status.HTTP_422_UNPROCESSABLE_CONTENT)
    if request.url.path == CONTAS_E_DONOS:
        return JSONResponse({"detail": "conta e dono fora da forma esperada"}, status.HTTP_422_UNPROCESSABLE_CONTENT)
    if request.url.path == APELIDO:
        return JSONResponse({"detail": "investimento e apelido fora da forma esperada"}, status.HTTP_422_UNPROCESSABLE_CONTENT)
    return await request_validation_exception_handler(request, erro)


def _workspace() -> Path:
    pasta = os.environ.get("NINHO_WORKSPACE")  # noqa: TID251 -- ninho reads its own environment; dataforge.compat is the engine's
    if not pasta:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "NINHO_WORKSPACE não definida")
    if not (Path(pasta) / "workspace.yaml").is_file():
        # A wrong folder must not be answered as "no data", nor get an app database created in it.
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "NINHO_WORKSPACE não é um workspace")
    return Path(pasta).resolve()


@app.get("/api/financas/transacoes", dependencies=_FINANCAS)
def transacoes(mes: Annotated[str, Query(pattern=MES)], workspace: Annotated[Path, Depends(_workspace)]) -> dict:
    """The classified transactions of one month (``mes=AAAA-MM``), newest first."""
    ano, numero = map(int, mes.split("-"))
    try:
        linhas = leitura.transacoes_do_mes(workspace, date(ano, numero, 1))
    except leitura.TabelaAusente as erro:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"tabela publicada ausente: {leitura.TABELA}") from erro
    return {"mes": mes, "transacoes": linhas}


@app.get("/api/financas/meses", dependencies=_FINANCAS)
def meses(workspace: Annotated[Path, Depends(_workspace)]) -> dict:
    """The months (``AAAA-MM``) that have transactions, newest first."""
    try:
        return {"meses": leitura.meses(workspace)}
    except leitura.TabelaAusente as erro:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"tabela publicada ausente: {leitura.TABELA}") from erro


@app.get("/api/financas/resumo", dependencies=_FINANCAS)
def resumo(mes: Annotated[str, Query(pattern=MES)], workspace: Annotated[Path, Depends(_workspace)]) -> dict:
    """The summary of one month (``mes=AAAA-MM``): totals, the single figures and the outgoings by
    category, ready to show. A month with no data answers 200 with empty figures."""
    ano, numero = map(int, mes.split("-"))
    try:
        corpo = leitura.resumo(workspace, date(ano, numero, 1))
    except leitura.TabelaAusente as erro:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            f"tabela publicada ausente: {Path(str(erro)).name}") from erro
    return {"mes": mes, **corpo}


class Correcao(BaseModel):
    subcategoria: str


def _recusada(recusa: edicoes.Recusa) -> HTTPException:
    return HTTPException(_STATUS[recusa.motivo], str(recusa))


def _financistas(conn: Annotated[sqlite3.Connection, Depends(conexao)]) -> list[str]:
    """The ids of the people who have the finance module: who may inherit the edits from before they had owners."""
    return [p["id"] for p in pessoas.listar(conn) if "financas" in p["modulos"]]


Financistas = Annotated[list[str], Depends(_financistas)]


@app.get("/api/financas/edicoes")
def ler_edicoes(pessoa: Annotated[dict, Depends(exigir("financas"))], financistas: Financistas,
                workspace: Annotated[Path, Depends(_workspace)]) -> dict:
    """The person's corrections, the categories to choose from and whether there are edits not applied yet."""
    try:
        return edicoes.ler(workspace, pessoa["id"], financistas)
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa


@app.put("/api/financas/correcoes/{transacao_id:path}")
def corrigir(transacao_id: str, corpo: Correcao, pessoa: Annotated[dict, Depends(exigir("financas"))],
             financistas: Financistas, workspace: Annotated[Path, Depends(_workspace)]) -> dict:
    """Set the category of one transaction; the published tables change at the next "apply"."""
    try:
        edicoes.corrigir(workspace, pessoa["id"], financistas, transacao_id, corpo.subcategoria)
    except leitura.TabelaAusente as erro:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"tabela publicada ausente: {leitura.TABELA}") from erro
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa
    return {"transacao_id": transacao_id, "subcategoria": corpo.subcategoria.strip()}


@app.delete("/api/financas/correcoes/{transacao_id:path}", status_code=status.HTTP_204_NO_CONTENT)
def desfazer_correcao(transacao_id: str, pessoa: Annotated[dict, Depends(exigir("financas"))],
                      financistas: Financistas, workspace: Annotated[Path, Depends(_workspace)]) -> None:
    try:
        edicoes.desfazer(workspace, pessoa["id"], financistas, transacao_id)
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa


class Categoria(BaseModel):
    subcategoria: str
    categoria: str
    tipo: str


class Regra(BaseModel):
    padrao: str
    subcategoria: str


def _escrever(workspace: Path, funcao: str, pessoa: dict, financistas: list[str], *args: str | None) -> None:
    """One write of the dictionary or the rules, on behalf of the person logged in."""
    try:
        getattr(edicoes, funcao)(workspace, pessoa["id"], financistas, *args)
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa


def _com_efeito(regra: Regra, pessoa: dict, financistas: list[str], workspace: Path) -> dict:
    """The answer of a saved rule: the rule and what it does to the published transactions (null while there are none)."""
    try:
        efeito = edicoes.efeito_da_regra(workspace, pessoa["id"], financistas, regra.padrao)
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa
    return {"regra": regra, "efeito": efeito}


@app.post("/api/financas/categorias", status_code=status.HTTP_201_CREATED)
def criar_categoria(corpo: Categoria, pessoa: Annotated[dict, Depends(exigir("financas"))], financistas: Financistas,
                    workspace: Annotated[Path, Depends(_workspace)]) -> Categoria:
    _escrever(workspace, "salvar_categoria", pessoa, financistas, None, corpo.subcategoria, corpo.categoria, corpo.tipo)
    return corpo


@app.put("/api/financas/categorias/{subcategoria:path}")
def alterar_categoria(subcategoria: str, corpo: Categoria, pessoa: Annotated[dict, Depends(exigir("financas"))],
                      financistas: Financistas, workspace: Annotated[Path, Depends(_workspace)]) -> Categoria:
    _escrever(workspace, "salvar_categoria", pessoa, financistas, subcategoria, corpo.subcategoria, corpo.categoria, corpo.tipo)
    return corpo


@app.delete("/api/financas/categorias/{subcategoria:path}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_categoria(subcategoria: str, pessoa: Annotated[dict, Depends(exigir("financas"))],
                      financistas: Financistas, workspace: Annotated[Path, Depends(_workspace)]) -> None:
    _escrever(workspace, "excluir_categoria", pessoa, financistas, subcategoria)


@app.post("/api/financas/regras", status_code=status.HTTP_201_CREATED)
def criar_regra(corpo: Regra, pessoa: Annotated[dict, Depends(exigir("financas"))], financistas: Financistas,
                workspace: Annotated[Path, Depends(_workspace)]) -> dict:
    _escrever(workspace, "salvar_regra", pessoa, financistas, None, corpo.padrao, corpo.subcategoria)
    return _com_efeito(corpo, pessoa, financistas, workspace)


@app.put("/api/financas/regras/{padrao:path}")
def alterar_regra(padrao: str, corpo: Regra, pessoa: Annotated[dict, Depends(exigir("financas"))],
                  financistas: Financistas, workspace: Annotated[Path, Depends(_workspace)]) -> dict:
    _escrever(workspace, "salvar_regra", pessoa, financistas, padrao, corpo.padrao, corpo.subcategoria)
    return _com_efeito(corpo, pessoa, financistas, workspace)


@app.delete("/api/financas/regras/{padrao:path}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_regra(padrao: str, pessoa: Annotated[dict, Depends(exigir("financas"))], financistas: Financistas,
                  workspace: Annotated[Path, Depends(_workspace)]) -> None:
    _escrever(workspace, "excluir_regra", pessoa, financistas, padrao)


class Explicacao(BaseModel):
    motivo: str


@app.get("/api/financas/conferencia")
def conferencia(pessoa: Annotated[dict, Depends(exigir("financas"))], financistas: Financistas,
                workspace: Annotated[Path, Depends(_workspace)]) -> dict:
    """The balance check: the intervals by account (``intervalos``), the suspect entries (``suspeitos``)
    and the explanations the person marked (``explicacoes``). A table the pipeline has not published
    is null, so the screen says which one is missing. The two tables are the house's, not filtered by person."""
    try:
        explicacoes = edicoes.explicacoes(workspace, pessoa["id"], financistas)
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa
    return {"intervalos": leitura.conferencia_saldo(workspace), "suspeitos": leitura.lancamentos_suspeitos(workspace),
            "explicacoes": explicacoes}


@app.get("/api/financas/avisos", dependencies=_FINANCAS)
def avisos_do_pipeline(workspace: Annotated[Path, Depends(_workspace)]) -> dict:
    """What the pipeline left pending (a data warning, a failed run), for the top of the finance
    screens; an empty list after a good run. The server only reads: the pipeline clears it.
    ``ultima_rodada_boa`` is when the last good run ended (null when none is recorded): a run that
    never starts leaves no notice, and the screen says how old the data is."""
    return {"avisos": avisos.pendentes(workspace), "ultima_rodada_boa": avisos.ultima_rodada_boa(workspace)}


@app.put("/api/financas/explicacoes/{conta}/{ate:path}")
def explicar(conta: str, ate: str, corpo: Explicacao, pessoa: Annotated[dict, Depends(exigir("financas"))],  # noqa: PLR0913 -- the path parts and the body and the person and the list and the workspace
             financistas: Financistas, workspace: Annotated[Path, Depends(_workspace)]) -> dict:
    """Mark an interval that does not close as a difference the person explains."""
    try:
        return edicoes.explicar(workspace, pessoa["id"], financistas, conta, ate, corpo.motivo)
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa


@app.delete("/api/financas/explicacoes/{conta}/{ate:path}", status_code=status.HTTP_204_NO_CONTENT)
def desfazer_explicacao(conta: str, ate: str, pessoa: Annotated[dict, Depends(exigir("financas"))],
                        financistas: Financistas, workspace: Annotated[Path, Depends(_workspace)]) -> None:
    try:
        edicoes.desfazer_explicacao(workspace, pessoa["id"], financistas, conta, ate)
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa


def _sem_motor(erro: aplicar.SemMotor) -> HTTPException:
    """The reason goes to the server's log, not to the screen: it can carry paths of this machine."""
    _log.error("o DataForge não respondeu: %s", erro)
    return HTTPException(status.HTTP_502_BAD_GATEWAY, "o DataForge não respondeu; o motivo está no log do servidor")


@app.post("/api/financas/aplicar", status_code=status.HTTP_202_ACCEPTED, dependencies=_FINANCAS)
def pedir_aplicar(workspace: Annotated[Path, Depends(_workspace)]) -> dict:
    """Ask the engine to redo the categories and the numbers; answers the run to follow, which is
    the apply already running when there is one. 409 while another job holds the workspace."""
    try:
        return aplicar.pedir(workspace)
    except aplicar.Ocupado as ocupado:
        qual = f"o job {ocupado.job}" if ocupado.job else "outra execução"
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"{qual} está rodando; tente de novo quando acabar") from ocupado
    except aplicar.SemMotor as erro:
        raise _sem_motor(erro) from erro


@app.get("/api/financas/aplicar/{run_id}", dependencies=_FINANCAS)
def andamento_aplicar(run_id: uuid.UUID, workspace: Annotated[Path, Depends(_workspace)],
                      esperar: Annotated[float, Query(ge=0, le=60)] = 0) -> dict:
    """The state of an apply run; ``esperar`` (seconds, up to 60) holds the answer until it ends."""
    try:
        return aplicar.andamento(workspace, str(run_id), esperar)
    except aplicar.Desconhecida as erro:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "execução não encontrada") from erro
    except aplicar.SemMotor as erro:
        raise _sem_motor(erro) from erro


_STATUS_EXTRATO = {"grande": 413, "nome": 422, "invalido": 422, "conflito": 409}


def _pasta_extratos() -> Path:
    """The folder of the statement PDFs, ``extratos`` beside the app database; it is made by the first upload."""
    try:
        return banco.caminho().parent / "extratos"
    except banco.SemBanco as erro:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(erro)) from erro


def _extrato_pedido(workspace: Path) -> dict:
    """The engine's answer to the ``extrato`` job. 409 while another job holds the workspace; 502 when the engine fails."""
    try:
        return extratos.pedir(workspace)
    except aplicar.Ocupado as ocupado:
        qual = f"o job {ocupado.job}" if ocupado.job else "outra execução"
        raise HTTPException(status.HTTP_409_CONFLICT, f"{qual} está rodando; tente de novo quando acabar") from ocupado
    except aplicar.SemMotor as erro:
        raise _sem_motor(erro) from erro


@app.post("/api/financas/extratos", status_code=status.HTTP_201_CREATED)
async def enviar_extrato(request: Request, nome: Annotated[str, Query()],  # noqa: PLR0913 -- the request and the name and the person and the connection and the folder and the workspace
                         pessoa: Annotated[dict, Depends(exigir("financas"))],
                         conn: Annotated[sqlite3.Connection, Depends(conexao)],
                         pasta: Annotated[Path, Depends(_pasta_extratos)],
                         workspace: Annotated[Path, Depends(_workspace)]) -> dict:
    """Keep the PDF of a bank statement (the raw body, ``Content-Type: application/pdf``, its file name in
    ``nome``) as sent by the person, and ask the engine for the ``extrato`` job. The PDF stays even
    when the job cannot be asked: ``execucao`` is then null and ``aviso`` says why (502 when the engine fails)."""
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/pdf":
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "o corpo deve ser o PDF (Content-Type: application/pdf)")
    try:
        dados = await extratos.ler_corpo(request.stream(), request.headers.get("content-length", ""))
        guardado = await run_in_threadpool(extratos.guardar, conn, pasta, workspace, pessoa["id"], nome, dados)
    except extratos.Recusa as recusa:
        raise HTTPException(_STATUS_EXTRATO[recusa.motivo], str(recusa)) from recusa
    try:
        return {**guardado, "execucao": await run_in_threadpool(_extrato_pedido, workspace), "aviso": None}
    except HTTPException as erro:
        if erro.status_code == status.HTTP_409_CONFLICT:
            return {**guardado, "execucao": None, "aviso": erro.detail}
        raise HTTPException(erro.status_code, f"o PDF foi guardado como {guardado['arquivo']}, mas o job extrato "
                                              f"não foi pedido: {erro.detail}") from erro


@app.get("/api/financas/extratos")
def listar_extratos(pessoa: Annotated[dict, Depends(exigir("financas"))],
                    conn: Annotated[sqlite3.Connection, Depends(conexao)],
                    pasta: Annotated[Path, Depends(_pasta_extratos)]) -> dict:
    """The PDFs the person logged in sent, the newest first; nobody sees the ones of another person."""
    return {"arquivos": extratos.listar(conn, pasta, pessoa["id"])}


@app.post("/api/financas/extratos/job", status_code=status.HTTP_202_ACCEPTED, dependencies=_FINANCAS)
def pedir_extrato(workspace: Annotated[Path, Depends(_workspace)]) -> dict:
    """Ask the engine for the ``extrato`` job again (when an upload found the workspace busy); the run to follow."""
    return _extrato_pedido(workspace)


@app.get("/api/financas/extratos/{run_id}", dependencies=_FINANCAS)
def andamento_extrato(run_id: uuid.UUID, workspace: Annotated[Path, Depends(_workspace)],
                      esperar: Annotated[float, Query(ge=0, le=60)] = 0) -> dict:
    """The state of an ``extrato`` run; ``esperar`` (seconds, up to 60) holds the answer until it ends."""
    return andamento_aplicar(run_id, workspace, esperar)


class Investimento(BaseModel):
    holding_uuid: str   # in the body, never in the path: the access log keeps every path


class Apelido(Investimento):
    apelido: str


_HOLDINGS_AUSENTES = HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"tabela publicada ausente: {leitura.HOLDINGS}")


@app.get("/api/financas/investimentos")
def listar_investimentos(pessoa: Annotated[dict, Depends(exigir("financas"))], financistas: Financistas,
                         workspace: Annotated[Path, Depends(_workspace)]) -> dict:
    """Every holding the pipeline published (``holding_uuid``, ``nome``, ``instituicao``, ``subtipo``,
    ``vencimento``, ``valor``, ``conta_no_investido``) with ``apelido``, the alias the person saved
    (applied or not) or null, and ``investido``, the sum of the ones that count."""
    try:
        return investimentos.listar(workspace, pessoa["id"], financistas)
    except leitura.TabelaAusente as erro:
        raise _HOLDINGS_AUSENTES from erro
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa


@app.put(APELIDO)
def apelidar_investimento(corpo: Apelido, pessoa: Annotated[dict, Depends(exigir("financas"))], financistas: Financistas,
                          workspace: Annotated[Path, Depends(_workspace)]) -> Apelido:
    """Give a holding the alias of the person logged in; the published name changes at the next "apply".
    A holding that was not published is 404."""
    try:
        investimentos.apelidar(workspace, pessoa["id"], financistas, corpo.holding_uuid, corpo.apelido)
    except leitura.TabelaAusente as erro:
        raise _HOLDINGS_AUSENTES from erro
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa
    return Apelido(holding_uuid=corpo.holding_uuid, apelido=corpo.apelido.strip())


@app.delete(APELIDO, status_code=status.HTTP_204_NO_CONTENT)
def tirar_apelido_do_investimento(corpo: Investimento, pessoa: Annotated[dict, Depends(exigir("financas"))],
                                  financistas: Financistas, workspace: Annotated[Path, Depends(_workspace)]) -> None:
    """Remove the alias of the person logged in; 404 when the holding has none of hers."""
    try:
        investimentos.tirar_apelido(workspace, pessoa["id"], financistas, corpo.holding_uuid)
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa


class Dono(BaseModel):
    account_uuid: str       # in the body, never in the path: the access log keeps every path, and this id carries real digits
    pessoa_id: str | None   # required: null says "nobody's", a missing field is a mistake


_CONTAS_AUSENTES = HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"tabela publicada ausente: {leitura.CONTAS}")


@app.get(CONTAS_E_DONOS, dependencies=[Depends(exigir_admin)])
def contas_e_donos(financistas: Financistas, workspace: Annotated[Path, Depends(_workspace)]) -> dict:
    """Every account the pipeline published (``account_uuid``, ``nome``, ``instituicao``, ``tipo``)
    with ``pessoa_id``, its owner's id, or null when nobody was marked. Admin only."""
    try:
        return {"contas": donos.listar(workspace, financistas)}
    except leitura.TabelaAusente as erro:
        raise _CONTAS_AUSENTES from erro
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa


@app.put(CONTAS_E_DONOS, dependencies=[Depends(exigir_admin)])
def marcar_dono(corpo: Dono, financistas: Financistas, conn: Annotated[sqlite3.Connection, Depends(conexao)],
                workspace: Annotated[Path, Depends(_workspace)]) -> Dono:
    """Say whose an account is (``{"account_uuid": ..., "pessoa_id": <id>}``) or that it is nobody's
    (``"pessoa_id": null``). Admin only. An account that was not published or a person who does not
    exist is 404. It is an edit: the published tables change at the next "apply"."""
    if corpo.pessoa_id is not None and pessoas.por_id(conn, corpo.pessoa_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "essa pessoa não existe")
    try:
        donos.marcar(workspace, financistas, corpo.account_uuid, corpo.pessoa_id)
    except leitura.TabelaAusente as erro:
        raise _CONTAS_AUSENTES from erro
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa
    return corpo


app.include_router(rotas_lista, dependencies=[Depends(exigir("lista"))])
app.include_router(rotas_desejos, dependencies=[Depends(exigir("desejos"))])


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
