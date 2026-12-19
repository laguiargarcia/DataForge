"""The bank statements, in PDF or in OFX (a name ending in .ofx, df-maqba.2), sent by a person
(df-8x0m.23.19.8; docs/caixas/casa.extratos.md). What is said of a PDF below holds for an OFX.

The server writes the PDF into the folder ``extratos`` beside the app database, where the pipeline's
``refazer`` job (the apply's) reads it as input. The job leaves out a PDF it cannot read, on every run and with a data
notice, so the upload refuses before the file gets its name in the folder, with the
pipeline's own statement reader (``ninho.financas.conferencias.extrato``, one copy of the rules): the layout must be
known, exactly one BANK account of ``cleansed.accounts`` that the person may send for must match
(hers, or one nobody owns for the admin; df-8x0m.23.6.8.8), and no earlier upload may hold the same
period of that account. Another person's account is not even counted: its refusal is the one of an
account that matches nothing, and the checks after it never run. Who sent each file is a row of the table ``financas_extratos_enviados``
of the app database, so the folder stays as the pipeline reads it and a person lists only their own.

A PDF reaches the folder only whole: written to a temporary of the same folder (a name the job does
not read) and linked to its name; a name that exists is never overwritten. The job is asked of the
engine by its command line, like the apply (``aplicar``).
"""
import hashlib
import io
import os
import re
import sqlite3
import tempfile
import threading
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import polars as pl
from pypdf import PdfReader

from ninho.financas import leitura
from ninho.financas.conferencias import extrato

LIMITE = 20 * 1024 * 1024      # bytes: the biggest body an upload may have
VIDA_PARCIAL = 3600            # seconds a temporary file of a dead upload stays before the next upload deletes it
_CABECALHO = b"%PDF-"
_PREFIXO, _SUFIXO = ".subindo-", ".parcial"   # the temporary of an upload; the job reads only *.pdf and *.ofx
_NOME = re.compile(r"[a-z0-9][a-z0-9._ -]{0,95}\.(?:pdf|ofx)", re.IGNORECASE | re.ASCII)
TIPOS = {".pdf": "application/pdf", ".ofx": "application/x-ofx"}   # the Content-Type an upload of each kind has
_RESERVADOS = {"con", "prn", "aux", "nul", *(f"com{n}" for n in range(1, 10)), *(f"lpt{n}" for n in range(1, 10))}
_TRAVA = threading.Lock()

_TABELA = """
CREATE TABLE IF NOT EXISTS financas_extratos_enviados (
    arquivo TEXT PRIMARY KEY,
    pessoa_id TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    tamanho INTEGER NOT NULL,
    enviado_em TEXT NOT NULL,
    periodo_de TEXT NOT NULL,
    periodo_ate TEXT NOT NULL,
    conta_id TEXT NOT NULL
)"""


class Recusa(Exception):
    """An upload that was refused, with the message for the screen. ``motivo`` is "grande", "nome",
    "invalido", "conflito" or "sem_donos" (the owners of the accounts are not published)."""

    def __init__(self, motivo: str, mensagem: str) -> None:
        super().__init__(mensagem)
        self.motivo = motivo


def conferir_nome(nome: str) -> str:
    """<nome> when it is a plain file name of a PDF: no folder, no ``..``, nothing a path could be made of,
    and no Windows device name before the first dot (``con.x.pdf`` is the console there)."""
    ok = (_NOME.fullmatch(nome) and ".." not in nome
          and nome.split(".", 1)[0].strip().lower() not in _RESERVADOS)
    if not ok:
        raise Recusa("nome", "o nome do arquivo deve ser só letras, números, espaço, ponto, hífen ou sublinhado, "
                             "terminar em .pdf ou .ofx e ter até 100 caracteres")
    return nome


async def ler_corpo(corpo: AsyncIterator[bytes], tamanho_dito: str) -> bytes:
    """The body of the request, up to ``LIMITE`` bytes: the limit is checked on the declared length before
    anything is read and again on what arrives, so a body is never read past it."""
    grande = Recusa("grande", f"arquivo grande demais: o limite é {LIMITE // 2**20} MB")
    if tamanho_dito.isdigit() and int(tamanho_dito) > LIMITE:
        raise grande
    partes, total = [], 0
    async for parte in corpo:
        total += len(parte)
        if total > LIMITE:
            raise grande
        partes.append(parte)
    return b"".join(partes)


def _conferir_pdf(dados: bytes) -> None:
    if not dados.startswith(_CABECALHO) or b"%%EOF" not in dados[-1024:]:
        raise Recusa("invalido", "o arquivo não é um PDF")


def _ofx(nome: str) -> bool:
    return nome.lower().endswith(".ofx")


def _ler_extrato(dados: bytes, ofx: bool) -> tuple:
    """The statement read from the PDF (or from the OFX text) and its period, or ``Recusa``; the text of a
    reader's error is not sent on (it can carry content of the file)."""
    try:
        paginas = dados.decode("utf-8") if ofx else [p.extract_text() for p in PdfReader(io.BytesIO(dados)).pages]
    except Exception as erro:   # pypdf raises many kinds of error on bytes that are not a readable PDF
        raise Recusa("invalido", f"o arquivo não é um {'OFX' if ofx else 'PDF'} legível") from erro
    layout = "o arquivo não é um extrato do banco no layout conhecido"
    try:
        lido = extrato.ler_ofx(paginas) if ofx else extrato.ler(paginas)
        return lido, extrato.periodo(lido)
    except extrato.LayoutDesconhecido as erro:   # its messages carry only dates and fixed texts
        raise Recusa("invalido", f"{layout}: {erro}") from erro
    except ValueError as erro:   # another ValueError, such as an impossible date
        raise Recusa("invalido", layout) from erro


def _conta(workspace: Path, lido, pessoa: dict) -> str:
    """The one account of the statement among the ones <pessoa> may send for: her own, and for the admin
    also the ones nobody owns, by the owner ``dim_account`` gives the account's id. An id ``dim_account`` does not
    have is nobody's to send for, the admin's neither: its owner is unknown, not nobody. Without the owners
    published no account is anyone's (fails closed)."""
    donos = leitura.donos_pelo_id_pluggy(workspace)
    if donos is None:
        raise Recusa("sem_donos", "o dono das contas não está publicado (dim_account): nenhum extrato é aceito "
                                  "até o pipeline rodar")
    contas = leitura.contas(workspace)
    suas = [conta for conta in ([] if contas is None else contas["id"].to_list())
            if conta in donos and (donos[conta] == pessoa["id"] or (pessoa["admin"] and donos[conta] is None))]
    ids = [] if contas is None else extrato.contas_do_extrato(lido, contas.filter(pl.col("id").is_in(suas)))
    if len(ids) != 1:
        raise Recusa("invalido", f"a agência e a conta do extrato casam com {len(ids)} contas BANK dos dados "
                                 "(precisa ser 1)")
    return ids[0]


def _recusar_igual(pasta: Path, resumo: str, tamanho: int) -> None:
    """409 when the folder already has a statement with the same bytes, under any name."""
    if not pasta.is_dir():
        return
    for arquivo in pasta.iterdir():
        if arquivo.suffix.lower() in TIPOS and arquivo.is_file() and arquivo.stat().st_size == tamanho \
                and hashlib.sha256(arquivo.read_bytes()).hexdigest() == resumo:
            raise Recusa("conflito", "este arquivo já está guardado")


def _agencia_e_conta(lido) -> tuple[str, ...]:
    """The statement's own agency and account, digits only and without leading zeros."""
    return tuple(re.sub(r"\D", "", parte).lstrip("0") for parte in (lido.agencia, lido.conta))


def _mesma_conta(arquivo: Path, lido) -> bool:
    """Whether the statement kept in <arquivo> is of the account of <lido>."""
    try:
        guardado, _ = _ler_extrato(arquivo.read_bytes(), _ofx(arquivo.name))
    except Recusa:   # a kept file that no longer reads in today's layout has no account to compare
        return False
    return _agencia_e_conta(guardado) == _agencia_e_conta(lido)


def _recusar_mesmo_periodo(conn: sqlite3.Connection, pasta: Path, lido, conta: str) -> None:
    """409 when an earlier upload still in the folder holds the same period of the same account: the same
    Pluggy id, or the same agency and account in its PDF, since a reconnection gives the account a new id
    and the row keeps the old one (df-f1uar)."""
    conn.execute(_TABELA)
    periodo = extrato.periodo(lido)
    linhas = conn.execute("SELECT arquivo, conta_id FROM financas_extratos_enviados WHERE periodo_de = ? "
                          "AND periodo_ate = ?", (periodo[0].isoformat(), periodo[1].isoformat())).fetchall()
    for nome, conta_id in linhas:
        arquivo = pasta / nome
        if arquivo.is_file() and (conta_id == conta or _mesma_conta(arquivo, lido)):
            raise Recusa("conflito", "já há um extrato desta conta guardado para esse período")


def _limpar_parciais(pasta: Path) -> None:
    """Delete the temporaries of uploads that died before becoming a PDF (the backup zips the whole folder)."""
    limite = time.time() - VIDA_PARCIAL
    for arquivo in pasta.glob(f"{_PREFIXO}*{_SUFIXO}"):
        if arquivo.stat().st_mtime < limite:
            arquivo.unlink(missing_ok=True)


def _gravar(conn: sqlite3.Connection, pasta: Path, nome: str, dados: bytes, linha: tuple) -> None:
    """Write <dados> as <nome> in the folder and its row in the table, together: the row waits for the
    link and the commit, and a failure of either leaves neither the file nor the row."""
    pasta.mkdir(exist_ok=True)
    descritor, caminho = tempfile.mkstemp(dir=pasta, prefix=_PREFIXO, suffix=_SUFIXO)
    temporario, destino, ligado = Path(caminho), pasta / nome, False
    try:
        with os.fdopen(descritor, "wb") as saida:
            saida.write(dados)
        conn.execute("INSERT OR REPLACE INTO financas_extratos_enviados VALUES (?, ?, ?, ?, ?, ?, ?, ?)", linha)
        ligado = True   # from here the name may be ours, even if the link call itself fails half way
        try:
            os.link(temporario, destino)   # never over a name that exists, on any system
        except FileExistsError as erro:
            ligado = False   # the name belongs to someone else's file: not ours to remove
            raise Recusa("conflito", "já existe um arquivo com esse nome") from erro
        conn.commit()
    except BaseException:
        conn.rollback()
        if ligado:
            destino.unlink(missing_ok=True)
        raise
    finally:
        temporario.unlink(missing_ok=True)


def guardar(conn: sqlite3.Connection, pasta: Path, workspace: Path, pessoa: dict, nome: str,  # noqa: PLR0913 -- the database and the folder and the workspace and who and the name and the bytes
            dados: bytes) -> dict:
    """Keep the statement <dados> (a PDF, or an OFX when the name ends in .ofx) as <nome> in <pasta>, sent by <pessoa> (``id`` and ``admin``); what the screen shows of it. ``Recusa``
    otherwise, before the folder is made or any file written. Blocking: the route runs it off the event loop."""
    conferir_nome(nome)
    if not _ofx(nome):
        _conferir_pdf(dados)
    lido, periodo = _ler_extrato(dados, _ofx(nome))
    conta = _conta(workspace, lido, pessoa)
    resumo = hashlib.sha256(dados).hexdigest()
    enviado = datetime.now(UTC).isoformat()
    with _TRAVA:
        _recusar_igual(pasta, resumo, len(dados))
        _recusar_mesmo_periodo(conn, pasta, lido, conta)
        if pasta.is_dir():
            _limpar_parciais(pasta)
        _gravar(conn, pasta, nome, dados, (nome, pessoa["id"], resumo, len(dados), enviado,
                                           periodo[0].isoformat(), periodo[1].isoformat(), conta))
    return {"arquivo": nome, "tamanho": len(dados), "enviado_em": enviado,
            "periodo": {"de": periodo[0].isoformat(), "ate": periodo[1].isoformat()}}


def listar(conn: sqlite3.Connection, pasta: Path, pessoa: str) -> list[dict]:
    """The PDFs <pessoa> sent that are still in the folder, the newest first; a read, so it creates nothing."""
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'financas_extratos_enviados'").fetchone() is None:
        return []
    linhas = conn.execute("SELECT arquivo, tamanho, enviado_em, periodo_de, periodo_ate FROM financas_extratos_enviados "
                          "WHERE pessoa_id = ? ORDER BY enviado_em DESC, arquivo", (pessoa,)).fetchall()
    return [{"arquivo": a, "tamanho": t, "enviado_em": e, "periodo": {"de": de, "ate": ate}}
            for a, t, e, de, ate in linhas if (pasta / a).is_file()]


def enviado_em(conn: sqlite3.Connection) -> str | None:
    """When the last statement was kept; None before the first."""
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'financas_extratos_enviados'").fetchone() is None:
        return None   # made by the first upload
    return conn.execute("SELECT max(enviado_em) FROM financas_extratos_enviados").fetchone()[0]
