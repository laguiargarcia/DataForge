"""The people of ninho (docs/architecture-v2/people-and-visibility.md): the table ``pessoas`` of the
app database, created on first use, and the rules on it. No FastAPI here.

There is no password (decision df-szrn9): ninho is reached only inside the house's private network, and
a person says who they are by their name. A name is unique without telling upper from lower case, and
names are compared in Unicode NFC, so the same text typed on two keyboards is the same.
"""
import sqlite3
import unicodedata
import uuid
from datetime import UTC, datetime

from ninho.servidor import sessoes

MODULOS = ("financas", "lista", "desejos", "calendario")
LIMITE_NOME = 50

# Opens a write transaction at once, so what it reads cannot change before it writes.
_ESCRITA = "BEGIN IMMEDIATE"

_TABELA = """
CREATE TABLE IF NOT EXISTS pessoas (
    id TEXT PRIMARY KEY,
    nome TEXT NOT NULL UNIQUE COLLATE NOCASE,
    modulos TEXT NOT NULL DEFAULT '',
    criada_em TEXT NOT NULL,
    admin INTEGER NOT NULL DEFAULT 0
)"""
# The person with the admin mark sees everyone's finances and says which account is whose
# (people-and-visibility.md, "Finances per person"). A database from before the mark gains the column.
_COLUNA_ADMIN = "ALTER TABLE pessoas ADD COLUMN admin INTEGER NOT NULL DEFAULT 0"
# A database from when there was a password loses the column of its hashes (df-szrn9).
_SEM_SENHA = "ALTER TABLE pessoas DROP COLUMN senha_hash"


class Invalido(ValueError):
    """A name or module that cannot be kept."""


class Repetido(ValueError):
    """Someone already has that name, in any case."""


class Ausente(LookupError):
    """Nobody has that name."""


def _colunas(conn: sqlite3.Connection) -> set[str]:
    return {coluna[1] for coluna in conn.execute("PRAGMA table_info(pessoas)")}


def _tabela(conn: sqlite3.Connection) -> None:
    conn.execute(_TABELA)
    colunas = _colunas(conn)
    if "admin" not in colunas:
        conn.execute(_COLUNA_ADMIN)
    if "senha_hash" in colunas:
        try:
            conn.execute(_SEM_SENHA)
        except sqlite3.OperationalError:
            if "senha_hash" in _colunas(conn):   # not dropped meanwhile by another request: a real failure
                raise


def _nfc(texto: str) -> str:
    return unicodedata.normalize("NFC", texto)


def _chave(nome: str) -> str:
    """What two names are compared by: canonical caseless (NFD of the casefold of the NFD)."""
    return unicodedata.normalize("NFD", unicodedata.normalize("NFD", nome.strip()).casefold())


def _proibido(caractere: str) -> bool:
    """Control, format, private or unassigned characters and line or paragraph separators."""
    return unicodedata.category(caractere)[0] == "C" or unicodedata.category(caractere) in ("Zl", "Zp")


def validar_nome(nome: str) -> str:
    """<nome> as it is kept (NFC, no spaces at its ends); Invalido when it cannot be one."""
    nome = _nfc(nome.strip())
    if not nome:
        raise Invalido("o nome não pode ser vazio")
    if len(nome) > LIMITE_NOME:
        raise Invalido(f"o nome passa de {LIMITE_NOME} caracteres")
    if any(_proibido(c) for c in nome):
        raise Invalido("o nome não pode ter tab, quebra de linha nem outro caractere de controle")
    return nome


def modulos_validos(modulos: list[str]) -> list[str]:
    """<modulos> without blanks or repeats, in the order of ``MODULOS``; Invalido for an unknown one."""
    pedidos = {m.strip() for m in modulos if m.strip()}
    desconhecidos = sorted(pedidos - set(MODULOS))
    if desconhecidos:
        raise Invalido(f"módulo desconhecido: {', '.join(desconhecidos)} (os que existem: {', '.join(MODULOS)})")
    return [m for m in MODULOS if m in pedidos]


def _pessoa(linha: tuple) -> dict:
    id_, nome, modulos, criada_em, admin = linha
    # A module that left the code may still be written on a person (the agenda, df-8j22x.2): nobody has it.
    return {"id": id_, "nome": nome, "modulos": [m for m in modulos.split(",") if m in MODULOS], "criada_em": criada_em,
            "admin": bool(admin)}


def _achar(conn: sqlite3.Connection, nome: str) -> tuple | None:
    """The row (id, nome, modulos, criada_em, admin) of <nome>, any case, or None. Compared in
    Python: SQLite's NOCASE folds only ASCII and knows nothing of NFC."""
    chave = _chave(nome)
    for linha in conn.execute("SELECT id, nome, modulos, criada_em, admin FROM pessoas"):
        if _chave(linha[1]) == chave:
            return linha
    return None


def existe(conn: sqlite3.Connection, nome: str) -> bool:
    _tabela(conn)
    return _achar(conn, nome) is not None


def _existente(conn: sqlite3.Connection, nome: str) -> tuple:
    linha = _achar(conn, nome)
    if linha is None:
        raise Ausente(_nfc(nome.strip()))
    return linha


def criar(conn: sqlite3.Connection, nome: str, modulos: list[str]) -> dict:
    """A new person; the name is kept in NFC without the spaces at its ends. The check for the name
    and the insert are one write transaction, so two commands at once cannot both create it."""
    nome, lista = validar_nome(nome), ",".join(modulos_validos(modulos))
    _tabela(conn)
    try:
        with conn:
            conn.execute(_ESCRITA)
            if _achar(conn, nome) is not None:
                raise Repetido(f"já existe alguém com o nome {nome}")
            conn.execute("INSERT INTO pessoas (id, nome, modulos, criada_em) VALUES (?, ?, ?, ?)",
                         (uuid.uuid4().hex, nome, lista, datetime.now(UTC).isoformat()))
    except sqlite3.IntegrityError as erro:
        raise Repetido(f"já existe alguém com o nome {nome}") from erro
    return _pessoa(_existente(conn, nome))


def renomear(conn: sqlite3.Connection, id_: str, nome: str) -> dict:
    """Give the person of <id_> another name, kept like a new one (NFC, no spaces at its ends).
    Changing only the case of one's own name is allowed; Repetido when someone else has the name, in
    any case; Ausente when there is no such person. The check and the update are one write
    transaction, like ``criar``. The sessions are of the id, so they stay."""
    nome = validar_nome(nome)
    _tabela(conn)
    try:
        with conn:
            conn.execute(_ESCRITA)
            dono = _achar(conn, nome)
            if dono is not None and dono[0] != id_:
                raise Repetido(f"já existe alguém com o nome {nome}")
            if conn.execute("UPDATE pessoas SET nome = ? WHERE id = ?", (nome, id_)).rowcount == 0:
                raise Ausente(id_)
    except sqlite3.IntegrityError as erro:
        raise Repetido(f"já existe alguém com o nome {nome}") from erro
    return _pessoa(_existente(conn, nome))


def sair(conn: sqlite3.Connection, nome: str) -> int:
    """End every session of <nome> (a lost phone); how many there were."""
    _tabela(conn)
    sessoes.tabela(conn)
    with conn:
        return sessoes.encerrar_as_de(conn, _existente(conn, nome)[0])


def abrir_sessao(conn: sqlite3.Connection, nome: str) -> str | None:
    """A session for the person of <nome>, any case: its token, or None when nobody has that name.
    Finding the person and the insert are one write transaction, so a session never opens for a
    person deleted meanwhile."""
    _tabela(conn)
    sessoes.tabela(conn)
    with conn:
        conn.execute(_ESCRITA)
        linha = _achar(conn, nome)
        return sessoes.abrir(conn, linha[0]) if linha else None


def definir_modulos(conn: sqlite3.Connection, nome: str, modulos: list[str]) -> dict:
    """Replace the modules of <nome>; an empty list leaves the person with none."""
    lista = ",".join(modulos_validos(modulos))
    with conn:
        _tabela(conn)
        id_ = _existente(conn, nome)[0]
        conn.execute("UPDATE pessoas SET modulos = ? WHERE id = ?", (lista, id_))
    return _pessoa(_existente(conn, nome))


def definir_admin(conn: sqlite3.Connection, nome: str, admin: bool) -> dict:
    """Give <nome> the admin mark, or take it away."""
    with conn:
        _tabela(conn)
        id_ = _existente(conn, nome)[0]
        conn.execute("UPDATE pessoas SET admin = ? WHERE id = ?", (int(admin), id_))
    return _pessoa(_existente(conn, nome))


def achar(conn: sqlite3.Connection, nome: str) -> dict | None:
    """The person of <nome>, any case; None when nobody has that name."""
    _tabela(conn)
    linha = _achar(conn, nome)
    return _pessoa(linha) if linha else None


def por_id(conn: sqlite3.Connection, id_: str) -> dict | None:
    """The person of a session, as stored now; None when there is no such person any more."""
    _tabela(conn)
    linha = conn.execute("SELECT id, nome, modulos, criada_em, admin FROM pessoas WHERE id = ?", (id_,)).fetchone()
    return _pessoa(linha) if linha else None


def listar(conn: sqlite3.Connection) -> list[dict]:
    """Everyone, in the order they were created."""
    _tabela(conn)
    return [_pessoa(linha) for linha in
            conn.execute("SELECT id, nome, modulos, criada_em, admin FROM pessoas ORDER BY criada_em, rowid")]
