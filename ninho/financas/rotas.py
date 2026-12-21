"""The finance routes: ``/api/financas`` (``rotas``), which the server mounts behind the login for
people who have the module ``financas``, and ``/api/admin/contas`` (``rotas_admin``), whose each
account is, which it mounts for people with the admin mark. Here the calls of the finance modules
are only translated to HTTP.

The routes read the GetFinance workspace named by ``NINHO_WORKSPACE`` on every request; its files of
prod (``data/curated`` with the published tables, the notices, the edits) are in its state folder,
``NINHO_FINANCAS_ESTADO`` or the workspace itself (``ninho.financas.pastas``); finances keeps its edits there until they are moved into the app database (``ninho/banco.py``).
"""
import logging
import os
import sqlite3
import uuid
from contextlib import suppress
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from ninho.financas import aplicar, avisos, bancos, divisoes, donos, edicoes, extratos, investimentos, leitura, pastas, pluggy, revisoes
from ninho.servidor import banco, pessoas
from ninho.servidor.dependencias import Pessoa, conexao

rotas = APIRouter(prefix="/api/financas")
rotas_admin = APIRouter(prefix="/api/admin")

MES = r"^\d{4}-(0[1-9]|1[0-2])$"
_APELIDO = "/investimentos/apelido"
APELIDO = rotas.prefix + _APELIDO
_CORRECOES = "/correcoes"
CORRECOES = rotas.prefix + _CORRECOES
_EXPLICACOES = "/explicacoes"
EXPLICACOES = rotas.prefix + _EXPLICACOES
_DECISOES = "/decisoes"
DECISOES = rotas.prefix + _DECISOES
_REVISOES = "/revisoes"
REVISOES = rotas.prefix + _REVISOES
_DIVISOES = "/divisoes"
DIVISOES = rotas.prefix + _DIVISOES
CONTAS = "/contas"
CONTAS_E_DONOS = rotas_admin.prefix + CONTAS

_STATUS = {"invalido": 422, "conflito": 409, "ausente": 404}
_log = logging.getLogger("ninho")

Conexao = Annotated[sqlite3.Connection, Depends(conexao)]


def workspace_do_ambiente() -> Path:
    pasta = os.environ.get("NINHO_WORKSPACE")  # noqa: TID251 -- ninho reads its own environment; dataforge.compat is the engine's
    if not pasta:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "NINHO_WORKSPACE não definida")
    if not (Path(pasta) / "workspace.yaml").is_file():
        # A wrong folder must not be answered as "no data", nor get an app database created in it.
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "NINHO_WORKSPACE não é um workspace")
    workspace = Path(pasta).resolve()
    _confere_estado(workspace)
    return workspace


def _confere_estado(workspace: Path) -> None:
    """503 when the state folder cannot be used (``pastas.recusa``, df-8x0m.23.14.13.5)."""
    try:
        motivo = pastas.recusa(workspace, banco.caminho())
    except banco.SemBanco as erro:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(erro)) from erro
    if motivo:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, motivo)


Workspace = Annotated[Path, Depends(workspace_do_ambiente)]

SEM_DONO = "sem-dono"   # ``?pessoa=`` of the rows of the accounts nobody owns; never a person's id (32 hex digits)


def _de_quem(pessoa: Pessoa, conn: Conexao, pedida: Annotated[str | None, Query(alias="pessoa")] = None) -> str | None:
    """Whose rows a read answers: the person logged in's, or, for the admin only, the person of
    ``?pessoa=<id>`` (404 when nobody has that id) or, with ``?pessoa=sem-dono``, the rows of the accounts
    nobody owns (None). Anyone else asking for another person's is 403 (people-and-visibility.md,
    "Finances per person")."""
    if pedida is None or pedida == pessoa["id"]:
        return pessoa["id"]
    if not pessoa["admin"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "só quem administra o ninho vê as finanças de outra pessoa")
    if pedida == SEM_DONO:
        return None
    if pessoas.por_id(conn, pedida) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "essa pessoa não existe")
    return pedida


DeQuem = Annotated[str | None, Depends(_de_quem)]


def _propria(pessoa: Pessoa, pedida: Annotated[str | None, Query(alias="pessoa")] = None) -> dict:
    """The person logged in, for a route that acts only on her own data (every write, and her list of
    statements): ``?pessoa=`` of anyone else is 403, the admin's too, so a write never lands on a person
    other than the one the screen shows."""
    if pedida is not None and pedida != pessoa["id"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "esta rota é só de quem entrou: sem ?pessoa= de outra pessoa")
    return pessoa


Propria = Annotated[dict, Depends(_propria)]


def _primeiro_dia(mes: str) -> date:
    ano, numero = map(int, mes.split("-"))
    return date(ano, numero, 1)


@rotas.get("/transacoes")
def transacoes(dono: DeQuem, workspace: Workspace) -> dict:
    """The classified transactions of every month, newest first, each with the bank of its account (``banco``):
    about 300 bytes each, so the screen reads them all at once and filters on the device (df-65be2)."""
    try:
        linhas = leitura.transacoes(workspace, dono)
    except leitura.TabelaAusente as erro:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            f"tabela publicada ausente: {Path(str(erro)).name}") from erro
    marcadas = revisoes.lidos(workspace, dono) if dono else set()
    return {"transacoes": [{**linha, "revisado": linha["id"] in marcadas} for linha in linhas]}


@rotas.get("/meses")
def meses(dono: DeQuem, workspace: Workspace) -> dict:
    """The months (``AAAA-MM``) that have transactions, newest first."""
    try:
        return {"meses": leitura.meses(workspace, dono)}
    except leitura.TabelaAusente as erro:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"tabela publicada ausente: {leitura.TABELA}") from erro


@rotas.get("/resumo")
def resumo(mes: Annotated[str, Query(pattern=MES)], dono: DeQuem, workspace: Workspace,
           ate: Annotated[str | None, Query(pattern=MES)] = None) -> dict:
    """The summary of one month (``mes=AAAA-MM``): totals, the single figures and the outgoings by
    category, ready to show. A month with no data answers 200 with empty figures. With ``ate=AAAA-MM``,
    the summary of the months from ``mes`` to ``ate`` (``leitura.resumo``); an ``ate`` before ``mes`` is 422."""
    if ate is not None and ate < mes:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "ate vem antes de mes")
    try:
        corpo = leitura.resumo(workspace, _primeiro_dia(mes), dono, _primeiro_dia(ate) if ate else None)
    except leitura.TabelaAusente as erro:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            f"tabela publicada ausente: {Path(str(erro)).name}") from erro
    return {"mes": mes, **corpo}


class Transacao(BaseModel):
    transacao_id: str   # in the body, never in the path: the access log keeps every path, and this is the aggregator's id


class Correcao(Transacao):
    subcategoria: str


def _recusada(recusa: edicoes.Recusa) -> HTTPException:
    return HTTPException(_STATUS[recusa.motivo], str(recusa))


def _financistas(conn: Conexao) -> list[str]:
    """The ids of the people who have the finance module: who may inherit the edits from before they had owners."""
    return [p["id"] for p in pessoas.listar(conn) if "financas" in p["modulos"]]


Financistas = Annotated[list[str], Depends(_financistas)]


@rotas.get("/edicoes")
def ler_edicoes(dono: DeQuem, financistas: Financistas,
                workspace: Workspace) -> dict:
    """The person's corrections, the categories to choose from and whether there are edits not applied yet.
    The rows nobody owns have no edits: 422."""
    if dono is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "as linhas sem dono não têm edições")
    try:
        return edicoes.ler(workspace, dono, financistas)
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa


@rotas.get("/historico")
def historico(dono: DeQuem, financistas: Financistas, conn: Conexao, workspace: Workspace) -> dict:
    """What changed in the person's edits, newest first, with who changed it (no route changes or deletes
    a line: the history only grows). ``pessoas`` names the ids the lines cite (an id that left the house
    is missing), ``contas`` the published name of each account they cite. The rows nobody owns have no
    edits: 422."""
    if dono is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "as linhas sem dono não têm edições")
    try:
        linhas = edicoes.historico(workspace, dono, financistas)
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa
    citadas = {linha[lado]["pessoa"] for linha in linhas if linha["o_que"] == "dono"
               for lado in ("antes", "depois") if linha[lado]} | {linha["autor"] for linha in linhas}
    contas = {linha["chave"] for linha in linhas if linha["o_que"] == "dono"}
    publicadas = {}
    if contas:
        with suppress(leitura.TabelaAusente):
            publicadas = {c["account_uuid"]: c["nome"] for c in leitura.contas_publicadas(workspace) if c["account_uuid"] in contas}
    return {"historico": linhas, "contas": publicadas,
            "pessoas": {p["id"]: p["nome"] for p in pessoas.listar(conn) if p["id"] in citadas}}


@rotas.put(_CORRECOES)
def corrigir(corpo: Correcao, pessoa: Propria, financistas: Financistas, workspace: Workspace) -> dict:
    """Set the category of one transaction; the published tables change at the next "apply"."""
    try:
        edicoes.corrigir(workspace, pessoa["id"], financistas, corpo.transacao_id, corpo.subcategoria)
    except leitura.TabelaAusente as erro:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"tabela publicada ausente: {leitura.TABELA}") from erro
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa
    return {"transacao_id": corpo.transacao_id, "subcategoria": corpo.subcategoria.strip()}


@rotas.delete(_CORRECOES, status_code=status.HTTP_204_NO_CONTENT)
def desfazer_correcao(corpo: Transacao, pessoa: Propria, financistas: Financistas, workspace: Workspace) -> None:
    try:
        edicoes.desfazer(workspace, pessoa["id"], financistas, corpo.transacao_id)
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


@rotas.post("/categorias", status_code=status.HTTP_201_CREATED)
def criar_categoria(corpo: Categoria, pessoa: Propria, financistas: Financistas,
                    workspace: Workspace) -> Categoria:
    _escrever(workspace, "salvar_categoria", pessoa, financistas, None, corpo.subcategoria, corpo.categoria, corpo.tipo)
    return corpo


@rotas.put("/categorias/{subcategoria:path}")
def alterar_categoria(subcategoria: str, corpo: Categoria, pessoa: Propria,
                      financistas: Financistas, workspace: Workspace) -> Categoria:
    _escrever(workspace, "salvar_categoria", pessoa, financistas, subcategoria, corpo.subcategoria, corpo.categoria, corpo.tipo)
    return corpo


@rotas.delete("/categorias/{subcategoria:path}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_categoria(subcategoria: str, pessoa: Propria,
                      financistas: Financistas, workspace: Workspace) -> None:
    _escrever(workspace, "excluir_categoria", pessoa, financistas, subcategoria)


@rotas.post("/regras", status_code=status.HTTP_201_CREATED)
def criar_regra(corpo: Regra, pessoa: Propria, financistas: Financistas,
                workspace: Workspace) -> dict:
    _escrever(workspace, "salvar_regra", pessoa, financistas, None, corpo.padrao, corpo.subcategoria)
    return _com_efeito(corpo, pessoa, financistas, workspace)


@rotas.put("/regras/{padrao:path}")
def alterar_regra(padrao: str, corpo: Regra, pessoa: Propria,
                  financistas: Financistas, workspace: Workspace) -> dict:
    _escrever(workspace, "salvar_regra", pessoa, financistas, padrao, corpo.padrao, corpo.subcategoria)
    return _com_efeito(corpo, pessoa, financistas, workspace)


@rotas.delete("/regras/{padrao:path}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_regra(padrao: str, pessoa: Propria, financistas: Financistas,
                  workspace: Workspace) -> None:
    _escrever(workspace, "excluir_regra", pessoa, financistas, padrao)


class Intervalo(BaseModel):
    conta: str   # in the body, never in the path: the access log keeps every path, and this id carries real digits
    ate: str


class Explicacao(Intervalo):
    motivo: str


@rotas.get("/conferencia")
def conferencia(dono: DeQuem, financistas: Financistas,
                workspace: Workspace) -> dict:
    """The balance check of the person's accounts: the intervals by account (``intervalos``), the suspect
    entries (``suspeitos``) and the explanations she marked (``explicacoes``; none for the rows nobody
    owns). A table the pipeline has not published is null, so the screen says which one is missing."""
    try:
        explicacoes = [] if dono is None else edicoes.explicacoes(workspace, dono, financistas)
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa
    return {"intervalos": leitura.conferencia_saldo(workspace, dono),
            "suspeitos": leitura.lancamentos_suspeitos(workspace, dono), "explicacoes": explicacoes}


@rotas.get("/avisos")
def avisos_do_pipeline(workspace: Workspace) -> dict:
    """What the pipeline left pending (a data warning, a failed run), for the top of the finance
    screens; an empty list after a good run. The server only reads: the pipeline clears it.
    ``ultima_rodada_boa`` is when the last good run ended (null when none is recorded): a run that
    never starts leaves no notice, and the screen says how old the data is."""
    return {"avisos": avisos.pendentes(workspace), "ultima_rodada_boa": avisos.ultima_rodada_boa(workspace)}


@rotas.put(_EXPLICACOES)
def explicar(corpo: Explicacao, pessoa: Propria, financistas: Financistas, workspace: Workspace) -> dict:
    """Mark an interval that does not close (``conta``, ``ate``: its end) as a difference the person explains."""
    try:
        return edicoes.explicar(workspace, pessoa["id"], financistas, corpo.conta, corpo.ate, corpo.motivo)
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa


@rotas.delete(_EXPLICACOES, status_code=status.HTTP_204_NO_CONTENT)
def desfazer_explicacao(corpo: Intervalo, pessoa: Propria, financistas: Financistas, workspace: Workspace) -> None:
    try:
        edicoes.desfazer_explicacao(workspace, pessoa["id"], financistas, corpo.conta, corpo.ate)
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa


class Caso(Transacao):
    motivo: str   # the reason the entry is in the queue: which case of it the person answers


class Decisao(Caso):
    decisao: str
    mesmo_que: str | None = None   # only with "sao_o_mesmo": the entry that stays


@rotas.get(_DECISOES)
def ler_decisoes(dono: DeQuem, financistas: Financistas, workspace: Workspace) -> dict:
    """The person's decisions on entries of her queue (``transacao_id``, ``decisao``, ``mesmo_que``,
    ``motivo_respondido``, ``status_visto``, ``valor_visto``, ``decidido_em``); none for the rows nobody owns."""
    try:
        return {"decisoes": [] if dono is None else edicoes.decisoes(workspace, dono, financistas)}
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa


@rotas.put(_DECISOES)
def decidir(corpo: Decisao, pessoa: Propria, financistas: Financistas, workspace: Workspace) -> dict:
    """Record the person's answer to one case of her queue ("nao_e_real", "e_real" or "sao_o_mesmo"): an
    "e_real" is one per reason, the other two one per entry and replace what it had; the published tables
    change at the next "apply". A case not in her queue is 404."""
    try:
        return edicoes.decidir(workspace, pessoa["id"], financistas, corpo.transacao_id, corpo.decisao,
                               corpo.motivo, corpo.mesmo_que)
    except leitura.TabelaAusente as erro:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            f"tabela publicada ausente: {Path(str(erro)).name}") from erro
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa


@rotas.delete(_DECISOES, status_code=status.HTTP_204_NO_CONTENT)
def desfazer_decisao(corpo: Caso, pessoa: Propria, financistas: Financistas, workspace: Workspace) -> None:
    """Undo the person's answer to one case (the entry and the reason); 404 when the case has none of hers."""
    try:
        edicoes.desfazer_decisao(workspace, pessoa["id"], financistas, corpo.transacao_id, corpo.motivo)
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa


class Lancamentos(BaseModel):
    transacao_ids: Annotated[list[str], Field(min_length=1)]   # in the body, never in the path (the access log keeps it)


def _lancamentos_dela(workspace: Path, pessoa: str, ids: list[str]) -> None:
    """404 when any of the transactions is not one of hers the pipeline published (then none is changed)."""
    try:
        ausentes = set(ids) - leitura.existentes(workspace, ids, pessoa)
    except leitura.TabelaAusente as erro:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"tabela publicada ausente: {leitura.TABELA}") from erro
    if ausentes:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "lançamento que não é seu ou não foi publicado")


def _revisar(corpo: Lancamentos, pessoa: dict, financistas: list[str], workspace: Path, marca: bool) -> None:
    _lancamentos_dela(workspace, pessoa["id"], corpo.transacao_ids)
    try:
        with edicoes.aberto(workspace, financistas) as conn:
            if marca:
                revisoes.marcar(conn, pessoa["id"], corpo.transacao_ids, "pessoa")
            else:
                revisoes.desmarcar(conn, pessoa["id"], corpo.transacao_ids)
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa


@rotas.put(_REVISOES, status_code=status.HTTP_204_NO_CONTENT)
def revisar(corpo: Lancamentos, pessoa: Propria, financistas: Financistas, workspace: Workspace) -> None:
    """Mark transactions of the person logged in as reviewed (not an edit: no new version, nothing to apply);
    marking again changes nothing. One that is not hers or not published is 404 and none is marked."""
    _revisar(corpo, pessoa, financistas, workspace, True)


@rotas.delete(_REVISOES, status_code=status.HTTP_204_NO_CONTENT)
def desrevisar(corpo: Lancamentos, pessoa: Propria, financistas: Financistas, workspace: Workspace) -> None:
    """Take the reviewed mark off transactions of the person logged in; 404 as the mark's route."""
    _revisar(corpo, pessoa, financistas, workspace, False)


class Divisao(Transacao):
    modo: Literal["metade", "tudo_do_outro"]   # the part of the other person: half or all of it
    outra_pessoa: str


@rotas.get(_DIVISOES)
def ver_divisoes(pessoa: Propria, conn: Conexao, workspace: Workspace) -> dict:
    """The splits the person logged in is in, as who paid or as the other, and what each owes (``divisoes.ver``).
    Only her own, the admin's too: ``?pessoa=`` of anyone else is 403."""
    try:
        return divisoes.ver(conn, workspace, pessoa["id"])
    except leitura.TabelaAusente as erro:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"tabela publicada ausente: {leitura.TABELA}") from erro


@rotas.put(_DIVISOES)
def dividir(corpo: Divisao, pessoa: Propria, conn: Conexao, workspace: Workspace) -> dict:
    """Split an expense of the person logged in with another person of the house who has finances. Not an
    edit: it counts at once, with no "apply". Another person's transaction is 404, as one that does not exist."""
    try:
        return divisoes.dividir(conn, workspace, pessoa["id"], corpo.transacao_id, corpo.modo, corpo.outra_pessoa)
    except leitura.TabelaAusente as erro:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"tabela publicada ausente: {leitura.TABELA}") from erro
    except divisoes.Recusa as recusa:
        raise HTTPException(_STATUS[recusa.motivo], str(recusa)) from recusa


@rotas.delete(_DIVISOES, status_code=status.HTTP_204_NO_CONTENT)
def desfazer_divisao(corpo: Transacao, pessoa: Propria, conn: Conexao) -> None:
    """The expense is the person's alone again; 404 when she had not split it."""
    try:
        divisoes.desfazer(conn, pessoa["id"], corpo.transacao_id)
    except divisoes.Recusa as recusa:
        raise HTTPException(_STATUS[recusa.motivo], str(recusa)) from recusa


def _sem_motor(erro: aplicar.SemMotor) -> HTTPException:
    """The reason goes to the server's log, not to the screen: it can carry paths of this machine."""
    _log.error("o DataForge não respondeu: %s", erro)
    return HTTPException(status.HTTP_502_BAD_GATEWAY, "o DataForge não respondeu; o motivo está no log do servidor")


def _pedido(workspace: Path, conn: sqlite3.Connection, agora: datetime | None = None) -> dict:
    """The engine's answer to the apply's job (``refazer``): a run that reads every edit and statement saved
    until now (``aplicar.pedir``); 502 when the engine fails. ``agora``: a change just saved (an upload, whose
    ``enviado_em`` is taken before the file is in the folder)."""
    mudancas = [datetime.fromisoformat(m) for m in (edicoes.editado_em(workspace), extratos.enviado_em(conn)) if m]
    mudancas += [agora] if agora else []
    try:
        return aplicar.pedir(workspace, max(mudancas, default=None))
    except aplicar.SemMotor as erro:
        raise _sem_motor(erro) from erro


@rotas.post("/aplicar", status_code=status.HTTP_202_ACCEPTED)
def pedir_aplicar(workspace: Workspace, conn: Conexao) -> dict:
    """Ask the engine to redo the categories and the numbers; answers the run to follow (``_pedido``)."""
    return _pedido(workspace, conn)


@rotas.get("/aplicar/{run_id}")
def andamento_aplicar(run_id: uuid.UUID, workspace: Workspace,
                      esperar: Annotated[float, Query(ge=0, le=60)] = 0) -> dict:
    """The state of a run this server asked for (the apply, a statement's, a fetch); ``esperar`` (seconds, up to 60)
    holds the answer until it ends."""
    try:
        return aplicar.andamento(workspace, str(run_id), esperar)
    except aplicar.Desconhecida as erro:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "execução não encontrada") from erro
    except aplicar.SemMotor as erro:
        raise _sem_motor(erro) from erro


class PedidoDeColeta(BaseModel):
    origem: Literal["tela", "banco"]   # the Finanças screen opening (with the floor) or the Bancos screen's button


@rotas.post("/coleta", status_code=status.HTTP_202_ACCEPTED)
def pedir_coleta(corpo: PedidoDeColeta, workspace: Workspace) -> dict:
    """Ask for the fetch job, never queued (df-7p0bm): ``run_id``, the run to follow by ``GET /aplicar/{run_id}`` or
    null, and ``motivo`` (``aplicar.coletar_pela_tela``)."""
    try:
        return aplicar.coletar_pela_tela(workspace, com_piso=corpo.origem == "tela")
    except aplicar.SemMotor as erro:
        raise _sem_motor(erro) from erro


_STATUS_EXTRATO = {"grande": 413, "nome": 422, "invalido": 422, "conflito": 409, "sem_donos": 503}


def _pasta_extratos() -> Path:
    """The folder of the statement PDFs, ``extratos`` beside the app database; it is made by the first upload."""
    try:
        return banco.caminho().parent / "extratos"
    except banco.SemBanco as erro:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(erro)) from erro


@rotas.post("/extratos", status_code=status.HTTP_201_CREATED)
async def enviar_extrato(request: Request, nome: Annotated[str, Query()],  # noqa: PLR0913 -- the request and the name and the person and the connection and the folder and the workspace
                         pessoa: Propria,
                         conn: Conexao,
                         pasta: Annotated[Path, Depends(_pasta_extratos)],
                         workspace: Workspace) -> dict:
    """Keep a bank statement (the raw body, a PDF with ``Content-Type: application/pdf`` or, when the name
    ends in .ofx, an OFX with ``application/x-ofx``; its file name in ``nome``) as sent by the person, and ask
    the engine for the apply's job (``refazer``), a run that reads it (``execucao``). The file stays even
    when the job cannot be asked: the answer is then 502, saying so."""
    tipo = extratos.TIPOS.get(Path(nome).suffix.lower(), extratos.TIPOS[".pdf"])
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != tipo:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, f"o corpo deve ser o arquivo (Content-Type: {tipo})")
    try:
        dados = await extratos.ler_corpo(request.stream(), request.headers.get("content-length", ""))
        guardado = await run_in_threadpool(extratos.guardar, conn, pasta, workspace, pessoa, nome, dados)
    except extratos.Recusa as recusa:
        raise HTTPException(_STATUS_EXTRATO[recusa.motivo], str(recusa)) from recusa
    try:
        return {**guardado, "execucao": await run_in_threadpool(_pedido, workspace, conn, datetime.now(UTC))}
    except HTTPException as erro:
        raise HTTPException(erro.status_code, f"o arquivo foi guardado como {guardado['arquivo']}, mas o job refazer "
                                              f"não foi pedido: {erro.detail}") from erro


@rotas.get("/extratos")
def listar_extratos(pessoa: Propria,
                    conn: Conexao,
                    pasta: Annotated[Path, Depends(_pasta_extratos)]) -> dict:
    """The PDFs the person logged in sent, the newest first; nobody sees the ones of another person."""
    return {"arquivos": extratos.listar(conn, pasta, pessoa["id"])}


@rotas.post("/extratos/job", status_code=status.HTTP_202_ACCEPTED)
def pedir_extrato(workspace: Workspace, conn: Conexao) -> dict:
    """Ask the engine for the apply's job again (when the one an upload asked did not start); the run to follow."""
    return _pedido(workspace, conn)


@rotas.get("/extratos/{run_id}")
def andamento_extrato(run_id: uuid.UUID, workspace: Workspace,
                      esperar: Annotated[float, Query(ge=0, le=60)] = 0) -> dict:
    """The state of a run asked by an upload; ``esperar`` (seconds, up to 60) holds the answer until it ends."""
    return andamento_aplicar(run_id, workspace, esperar)


class Investimento(BaseModel):
    holding_uuid: str   # in the body, never in the path: the access log keeps every path


class Apelido(Investimento):
    apelido: str


_HOLDINGS_AUSENTES = HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"tabela publicada ausente: {leitura.HOLDINGS}")


@rotas.get("/investimentos")
def listar_investimentos(dono: DeQuem, financistas: Financistas,
                         workspace: Workspace) -> dict:
    """Every active holding of the person the pipeline published (``holding_uuid``, ``nome``, ``instituicao``,
    ``subtipo``, ``vencimento``, ``valor``) with ``apelido``, the alias the person saved (applied or not) or
    null, and ``investido``, their sum."""
    try:
        return investimentos.listar(workspace, dono, financistas)
    except leitura.TabelaAusente as erro:
        raise _HOLDINGS_AUSENTES from erro
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa


@rotas.put(_APELIDO)
def apelidar_investimento(corpo: Apelido, pessoa: Propria, financistas: Financistas,
                          workspace: Workspace) -> Apelido:
    """Give a holding the alias of the person logged in; the published name changes at the next "apply".
    A holding that was not published is 404."""
    try:
        investimentos.apelidar(workspace, pessoa["id"], financistas, corpo.holding_uuid, corpo.apelido)
    except leitura.TabelaAusente as erro:
        raise _HOLDINGS_AUSENTES from erro
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa
    return Apelido(holding_uuid=corpo.holding_uuid, apelido=corpo.apelido.strip())


@rotas.delete(_APELIDO, status_code=status.HTTP_204_NO_CONTENT)
def tirar_apelido_do_investimento(corpo: Investimento, pessoa: Propria,
                                  financistas: Financistas, workspace: Workspace) -> None:
    """Remove the alias of the person logged in; 404 when the holding has none of hers."""
    try:
        investimentos.tirar_apelido(workspace, pessoa["id"], financistas, corpo.holding_uuid)
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa


class Retorno(BaseModel):
    retorno: str | None = None   # the address of the screen, where the bank's login comes back to on a phone


class ItemConectado(BaseModel):
    # In the body, never in the path: the access log keeps every path, and this is the aggregator's id. A UUID, as
    # Pluggy's are: the id goes into the address of the calls to Pluggy, where a "#" or a "/" would name another one.
    item_id: uuid.UUID


_STATUS_BANCO = {**_STATUS, "cedo": 425}
_RODADA_DO_BANCO: dict[tuple[Path, int], str] = {}   # the run each bank's registration asked for, while this server lives


def _pluggy_falhou(erro: Exception) -> HTTPException:
    """502 when Pluggy failed (the route and the status, never a body); 503 when the house has no Pluggy keys or
    no app database yet."""
    codigo = status.HTTP_502_BAD_GATEWAY if isinstance(erro, pluggy.ErroPluggy) else status.HTTP_503_SERVICE_UNAVAILABLE
    return HTTPException(codigo, str(erro))


@rotas.post("/bancos/token")
def token_para_conectar(corpo: Retorno, request: Request, pessoa: Propria, workspace: Workspace) -> dict:
    """The token the screen opens Pluggy Connect with, tagged with the person logged in. ``retorno`` is sent
    by a screen served over HTTPS, and must be an address of the screen itself (the request's ``Origin``):
    Pluggy sends the person there with the item's id, so it is never an address someone else chose. 422 otherwise."""
    retorno = corpo.retorno
    if retorno is not None:
        origem = request.headers.get("origin", "")
        if not origem.startswith("https://") or not (retorno == origem or retorno.startswith(origem + "/")):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "o retorno precisa ser um endereço HTTPS desta tela")
    try:
        with pluggy.aberto(workspace) as api:
            return {"connect_token": api.connect_token(pessoa["id"], retorno)}
    except (pluggy.SemChaves, pluggy.ErroPluggy) as erro:
        raise _pluggy_falhou(erro) from erro


@rotas.post("/bancos")
def registrar_banco(corpo: ItemConectado, pessoa: Propria, workspace: Workspace) -> dict:
    """Keep the item Pluggy Connect created as a bank of the person logged in (``bancos.registrar``) and ask for
    the fetch at once (``_coleta``): ``{numero, trocou, coleta}``, ``trocou`` true when it took the place of an
    item with the same accounts, ``coleta`` the run to follow (``{run_id}``, by ``GET /aplicar/{run_id}``) or
    ``"depois"`` when the bank enters the next fetch. 404 for an item Pluggy does not have as hers, 422 for one
    that is not of Meu Pluggy, 409 for an account another person of the house already connected, 425 while the
    item lists no account yet (ask again). A refusal asks for no fetch."""
    item_id = str(corpo.item_id)
    try:
        with pluggy.aberto(workspace) as api:
            with bancos.aberto(workspace) as conn:
                guardado = bancos.registrar(conn, workspace, api, item_id, pessoa["id"])
            novo = guardado.pop("novo")
            return {**guardado, "coleta": _coleta(workspace, api, item_id, guardado["numero"], novo)}
    except bancos.Recusa as recusa:
        raise HTTPException(_STATUS_BANCO[recusa.motivo], str(recusa)) from recusa
    except (bancos.SemBanco, pluggy.SemChaves, pluggy.ErroPluggy) as erro:
        raise _pluggy_falhou(erro) from erro


def _coleta(workspace: Path, api: pluggy.Pluggy, item_id: str, numero: int, novo: bool) -> dict | str:
    """The fetch of a bank just kept: ``{run_id}`` of the run, or ``"depois"`` when it enters the next one.

    Only an item kept now asks for a run. One the table already had (the phone hands the id twice, a page is
    reloaded with the id still in its address) answers the run its registration asked for, when this server
    remembers one, and never starts another: each would be a whole fetch at that hour.

    "depois" because the item did not get its data at Pluggy in time (``bancos.pronto``), another run holds the
    workspace (``aplicar.coletar``) or Pluggy or the engine failed: the bank is kept either way, so none of that
    fails the request."""
    if not novo:
        rodada = _RODADA_DO_BANCO.get((workspace, numero))
        return {"run_id": rodada} if rodada else "depois"
    try:
        rodada = aplicar.coletar(workspace) if bancos.pronto(api, item_id) else None
    except pluggy.ErroPluggy as erro:
        # A warning, with no traceback: the bank is kept, and the chain of a Pluggy error holds the address with the item's id.
        _log.warning("o banco %s fica para a próxima coleta: %s", numero, erro)
        return "depois"
    except aplicar.SemMotor as erro:
        _log.warning("o banco %s fica para a próxima coleta, o DataForge não respondeu: %s", numero, erro)
        return "depois"
    if rodada is None:
        return "depois"
    _RODADA_DO_BANCO[(workspace, numero)] = rodada["run_id"]
    return {"run_id": rodada["run_id"]}


@rotas.get("/bancos")
def listar_bancos(pessoa: Propria, workspace: Workspace) -> dict:
    """The bank connections of the person logged in, every person's for the admin to read (``bancos.listar``), with no
    id of Pluggy. None while the house has no app database."""
    try:
        with bancos.aberto(workspace) as conn:
            return bancos.listar(conn, workspace, pessoa)
    except bancos.SemBanco:
        return {"bancos": [], "atencao": False}


class Parado(BaseModel):
    parado: bool


@rotas.put("/bancos/{numero}/parado", status_code=status.HTTP_204_NO_CONTENT)
def marcar_banco_parado(numero: int, corpo: Parado, pessoa: Propria, workspace: Workspace) -> None:
    """The person says she knows this connection stopped updating, or takes it back. 404 for one that is
    not hers, the admin's too."""
    try:
        with bancos.aberto(workspace) as conn:
            bancos.parar(conn, numero, corpo.parado, pessoa)
    except bancos.Recusa as recusa:
        raise HTTPException(_STATUS_BANCO[recusa.motivo], str(recusa)) from recusa
    except bancos.SemBanco as erro:
        raise _pluggy_falhou(erro) from erro


_LINK_DO_BANCO = "/bancos/{numero}/conexao"
LINK_DO_BANCO = rotas.prefix + _LINK_DO_BANCO


class LinkDaConexao(BaseModel):
    link: str | None = Field(max_length=300)


@rotas.put(_LINK_DO_BANCO, status_code=status.HTTP_204_NO_CONTENT)
def ligar_banco(numero: int, corpo: LinkDaConexao, pessoa: Propria, workspace: Workspace) -> None:
    """Keep the link of this connection's page at Meu Pluggy (``bancos.ligar``), null to forget it. 404 for one that
    is not hers, 422 for a link that is not such a page."""
    try:
        with bancos.aberto(workspace) as conn:
            bancos.ligar(conn, numero, corpo.link, pessoa)
    except bancos.Recusa as recusa:
        raise HTTPException(_STATUS_BANCO[recusa.motivo], str(recusa)) from recusa
    except bancos.SemBanco as erro:
        raise _pluggy_falhou(erro) from erro


@rotas.get("/bancos/{numero}/pluggy", status_code=status.HTTP_303_SEE_OTHER)
def abrir_no_pluggy(numero: int, pessoa: Propria, workspace: Workspace) -> RedirectResponse:
    """Send the browser to where this connection is refreshed by hand (``bancos.pagina``): the screen opens this
    address in a new tab, so the connection's id is never in an answer the screen reads. 404 for one that is not hers."""
    try:
        with bancos.aberto(workspace) as conn:
            return RedirectResponse(bancos.pagina(conn, numero, pessoa), status.HTTP_303_SEE_OTHER,
                                    headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
    except bancos.Recusa as recusa:
        raise HTTPException(_STATUS_BANCO[recusa.motivo], str(recusa)) from recusa
    except bancos.SemBanco as erro:
        raise _pluggy_falhou(erro) from erro


@rotas.delete("/bancos/{numero}", status_code=status.HTTP_204_NO_CONTENT)
def desconectar_banco(numero: int, pessoa: Propria, workspace: Workspace) -> None:
    """Disconnect a bank: its item is deleted at Pluggy and leaves the fetch (``bancos.desconectar``). 404 for
    one that is not hers, before anything is asked of Pluggy; 502 when Pluggy failed (the connection stays)."""
    try:
        with bancos.aberto(workspace) as conn:
            item = bancos.da_pessoa(conn, numero, pessoa)
            with pluggy.aberto(workspace) as api:
                bancos.desconectar(conn, api, item)
    except bancos.Recusa as recusa:
        raise HTTPException(_STATUS_BANCO[recusa.motivo], str(recusa)) from recusa
    except (bancos.SemBanco, pluggy.SemChaves, pluggy.ErroPluggy) as erro:
        raise _pluggy_falhou(erro) from erro


class Dono(BaseModel):
    account_uuid: str       # in the body, never in the path: the access log keeps every path, and this id carries real digits
    pessoa_id: str | None   # required: null says "no mark", a missing field is a mistake


_CONTAS_AUSENTES = HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"tabela publicada ausente: {leitura.CONTAS}")


@rotas_admin.get(CONTAS)
def contas_e_donos(financistas: Financistas, workspace: Workspace) -> dict:
    """Every account the pipeline published (``account_uuid``, ``nome``, ``instituicao``, ``tipo``)
    with ``pessoa_id``, its owner's id (the mark, else who connected the item that brought it), or null
    when it has neither; and ``pendente``, true while some owner is not yet in the published tables (the
    next run applies it). Admin only."""
    try:
        return donos.listar(workspace, financistas)
    except leitura.TabelaAusente as erro:
        raise _CONTAS_AUSENTES from erro
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa


@rotas_admin.put(CONTAS)
def marcar_dono(corpo: Dono, admin: Pessoa, financistas: Financistas, conn: Conexao,
                workspace: Workspace) -> Dono:
    """Mark whose an account is (``{"account_uuid": ..., "pessoa_id": <id>}``) or take the mark away
    (``"pessoa_id": null``): the account goes back to who connected the item that brought it, and is
    nobody's when no one did. Answers the owner the account has now. Admin only. An account that was not
    published or a person who does not exist is 404. It is an edit: the published tables change at the
    next "apply"."""
    if corpo.pessoa_id is not None and pessoas.por_id(conn, corpo.pessoa_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "essa pessoa não existe")
    try:
        dono = donos.marcar(workspace, financistas, corpo.account_uuid, corpo.pessoa_id, admin["id"])
    except leitura.TabelaAusente as erro:
        raise _CONTAS_AUSENTES from erro
    except edicoes.Recusa as recusa:
        raise _recusada(recusa) from recusa
    return Dono(account_uuid=corpo.account_uuid, pessoa_id=dono)

