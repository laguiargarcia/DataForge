"""The mark "revisado" of a person's transactions (df-8ghce; docs/architecture-v2/edits.md, "The mark
'revisado'").

One row of ``financas_revisoes`` per person and transaction, with who made the mark (``origem``: "pessoa"
for her own tap, "triagem" for the command that checks a first load). It is not an edit: it does not raise
the edits version, asks for no "apply" and the pipeline never reads it. The table is made by the first
mark, never by a read, like ``financas_extratos_enviados``."""
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from ninho import banco

ORIGENS = ("pessoa", "triagem")

_TABELA = """
CREATE TABLE IF NOT EXISTS financas_revisoes (
    pessoa TEXT NOT NULL,
    transacao_id TEXT NOT NULL,
    origem TEXT NOT NULL CHECK (origem IN ('pessoa', 'triagem')),
    revisado_em TEXT NOT NULL,
    PRIMARY KEY (pessoa, transacao_id)
)"""


def _existe(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'financas_revisoes'").fetchone() is not None


def marcar(conn: sqlite3.Connection, pessoa: str, ids: list[str], origem: str) -> None:
    """Mark the transactions as reviewed by <pessoa>; one already marked keeps its row (and its ``origem``)."""
    if origem not in ORIGENS:
        raise ValueError(f"origem desconhecida: {origem}")
    agora = datetime.now(UTC).isoformat(timespec="seconds")
    with conn:
        conn.execute(_TABELA)
        conn.executemany("INSERT OR IGNORE INTO financas_revisoes VALUES (?, ?, ?, ?)",
                         [(pessoa, i, origem, agora) for i in dict.fromkeys(ids)])


def desmarcar(conn: sqlite3.Connection, pessoa: str, ids: list[str]) -> None:
    """Take the mark off the transactions of <pessoa>; one with no mark is left as it is."""
    if not _existe(conn):
        return
    with conn:
        conn.executemany("DELETE FROM financas_revisoes WHERE pessoa = ? AND transacao_id = ?",
                         [(pessoa, i) for i in dict.fromkeys(ids)])


def revisados(conn: sqlite3.Connection, pessoa: str) -> set[str]:
    """The ids <pessoa> reviewed; empty when the table does not exist yet, which a read does not make."""
    if not _existe(conn):
        return set()
    return {linha[0] for linha in conn.execute("SELECT transacao_id FROM financas_revisoes WHERE pessoa = ?", (pessoa,))}


def lidos(workspace: Path, pessoa: str) -> set[str]:
    """``revisados`` for a read route: the app database is opened read-only and, when its file is not there
    yet (nothing was ever written), nobody reviewed anything. A read never creates the file nor the table."""
    arquivo = banco.caminho(workspace)
    if not arquivo.is_file():
        return set()
    with closing(sqlite3.connect(f"{arquivo.as_uri()}?mode=ro", uri=True)) as conn:
        return revisados(conn, pessoa)
