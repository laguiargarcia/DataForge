"""The bank statements in PDF, sent by a person (df-8x0m.23.19.8; docs/caixas/casa.extratos.md).

The server writes the PDF into the folder ``extratos`` beside the app database, where the pipeline's
``extrato`` job reads it as input; the PDF is not read here (the job reads the layout and the
account). Who sent each file is a row of the table ``extratos_enviados`` of the app database, so the
folder stays as the pipeline reads it and a person lists only their own.

A PDF reaches the folder only whole: the body is streamed into a temporary file of the same folder
(a name the job does not read), checked, and linked to its name; a name that exists is never
overwritten. The job is asked of the engine by its command line, like the apply (``aplicar``).
"""
import hashlib
import os
import re
import sqlite3
import tempfile
import threading
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

from ninho.financas import aplicar

JOB = "extrato"
LIMITE = 20 * 1024 * 1024      # bytes: the biggest body an upload may have
VIDA_PARCIAL = 3600            # seconds a temporary file of a dead upload stays before the next upload deletes it
_CABECALHO = b"%PDF-"
_PREFIXO, _SUFIXO = ".subindo-", ".parcial"   # the temporary of an upload; the job reads only *.pdf
_NOME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,95}\.pdf$", re.IGNORECASE)
_RESERVADOS = {"con", "prn", "aux", "nul", *(f"com{n}" for n in range(1, 10)), *(f"lpt{n}" for n in range(1, 10))}
_TRAVA = threading.Lock()

_TABELA = """
CREATE TABLE IF NOT EXISTS extratos_enviados (
    arquivo TEXT PRIMARY KEY,
    pessoa_id TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    tamanho INTEGER NOT NULL,
    enviado_em TEXT NOT NULL
)"""


class Recusa(Exception):
    """An upload that was refused, with the message for the screen. ``motivo`` is "grande", "tipo",
    "nome", "invalido" or "conflito"."""

    def __init__(self, motivo: str, mensagem: str) -> None:
        super().__init__(mensagem)
        self.motivo = motivo


def conferir_nome(nome: str) -> str:
    """<nome> when it is a plain file name of a PDF: no folder, no ``..``, nothing a path could be made of."""
    ok = _NOME.fullmatch(nome) and ".." not in nome and nome.rsplit(".", 1)[0].strip().lower() not in _RESERVADOS
    if not ok or nome != nome.strip():
        raise Recusa("nome", "o nome do arquivo deve ser só letras, números, espaço, ponto, hífen ou sublinhado, "
                             "terminar em .pdf e ter até 100 caracteres")
    return nome


async def _receber(corpo: AsyncIterator[bytes], tamanho_dito: str, temporario: Path) -> tuple[str, int]:
    """Stream the body into <temporario>; its SHA-256 and size. The limit is checked on the declared
    length and again on what arrives, so a body is never read past it."""
    grande = Recusa("grande", f"arquivo grande demais: o limite é {LIMITE // 2**20} MB")
    if tamanho_dito.isdigit() and int(tamanho_dito) > LIMITE:
        raise grande
    resumo, total, inicio, fim = hashlib.sha256(), 0, b"", b""
    with temporario.open("wb") as saida:
        async for parte in corpo:
            total += len(parte)
            if total > LIMITE:
                raise grande
            if len(inicio) < len(_CABECALHO):
                inicio += parte[:len(_CABECALHO) - len(inicio)]
            fim = (fim + parte)[-1024:]
            resumo.update(parte)
            saida.write(parte)
    if not inicio.startswith(_CABECALHO) or b"%%EOF" not in fim:
        raise Recusa("invalido", "o arquivo não é um PDF")
    return resumo.hexdigest(), total


def _limpar_parciais(pasta: Path) -> None:
    """Delete the temporaries of uploads that died before becoming a PDF (the backup zips the whole folder)."""
    limite = time.time() - VIDA_PARCIAL
    for arquivo in pasta.glob(f"{_PREFIXO}*{_SUFIXO}"):
        if arquivo.stat().st_mtime < limite:
            arquivo.unlink(missing_ok=True)


def _recusar_igual(pasta: Path, resumo: str, tamanho: int) -> None:
    """409 when the folder already has a PDF with the same bytes, under any name."""
    for arquivo in pasta.iterdir():
        if arquivo.suffix.lower() == ".pdf" and arquivo.is_file() and arquivo.stat().st_size == tamanho \
                and hashlib.sha256(arquivo.read_bytes()).hexdigest() == resumo:
            raise Recusa("conflito", "este arquivo já está guardado")


def _temporario(pasta: Path) -> Path:
    """A new empty temporary in <pasta>, made when the folder is missing (its parent must exist)."""
    pasta.mkdir(exist_ok=True)
    descritor, caminho = tempfile.mkstemp(dir=pasta, prefix=_PREFIXO, suffix=_SUFIXO)
    os.close(descritor)
    return Path(caminho)


def _descartar(temporario: Path) -> None:
    temporario.unlink(missing_ok=True)


async def guardar(conn: sqlite3.Connection, pasta: Path, pessoa: str, nome: str,  # noqa: PLR0913 -- the database and the folder and who and the name and the body and its declared size
                  corpo: AsyncIterator[bytes], tamanho_dito: str) -> dict:
    """Keep the PDF as <nome> in <pasta>, sent by <pessoa>; what the screen shows of it. ``Recusa`` otherwise.
    The folder is made on the first upload (its parent, beside the app database, must exist)."""
    conferir_nome(nome)
    temporario = _temporario(pasta)
    try:
        resumo, tamanho = await _receber(corpo, tamanho_dito, temporario)
        with _TRAVA:
            _limpar_parciais(pasta)
            _recusar_igual(pasta, resumo, tamanho)
            try:
                os.link(temporario, pasta / nome)   # never over a name that exists, on any system
            except FileExistsError as erro:
                raise Recusa("conflito", f"já existe um arquivo chamado {nome}") from erro
            conn.execute(_TABELA)
            enviado = datetime.now(UTC).isoformat()
            conn.execute("INSERT OR REPLACE INTO extratos_enviados VALUES (?, ?, ?, ?, ?)",
                         (nome, pessoa, resumo, tamanho, enviado))
            conn.commit()
    finally:
        _descartar(temporario)
    return {"arquivo": nome, "tamanho": tamanho, "enviado_em": enviado}


def listar(conn: sqlite3.Connection, pasta: Path, pessoa: str) -> list[dict]:
    """The PDFs <pessoa> sent that are still in the folder, the newest first."""
    conn.execute(_TABELA)
    linhas = conn.execute("SELECT arquivo, tamanho, enviado_em FROM extratos_enviados WHERE pessoa_id = ? "
                          "ORDER BY enviado_em DESC, arquivo", (pessoa,)).fetchall()
    return [{"arquivo": a, "tamanho": t, "enviado_em": e} for a, t, e in linhas if (pasta / a).is_file()]


def pedir(workspace: Path) -> dict:
    """Ask the engine for the ``extrato`` job (``aplicar.pedir_job``)."""
    return aplicar.pedir_job(workspace, JOB)
