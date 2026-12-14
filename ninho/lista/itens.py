"""The rules of the shopping lists: validate and save the lists in ``lista_listas`` and their items in
``lista_itens`` of the app database, created on first use. No FastAPI here: the routes only translate.

Every item lives on one list (``lista_id``, df-jck71). The first use of a database from before the
lists migrates it, once: it makes the lists Mercado and Diversos and puts every item in Mercado."""
import re
import sqlite3
import unicodedata
import uuid
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime

LIMITE = 200
LIMITE_NOME = 60
LIMITE_ICONE = 16       # an emoji joined by U+200D, with skin tones, is about a dozen characters
LIMITE_ORDEM = 1_000_000
MIGRADAS = (("Mercado", "🛒", "#addcaa"), ("Diversos", "📦", "#99b2d9"))   # the first takes the items from before

_TABELA = """
CREATE TABLE IF NOT EXISTS lista_itens (
    id TEXT PRIMARY KEY,
    texto TEXT NOT NULL,
    comprado INTEGER NOT NULL DEFAULT 0,
    adicionado_por TEXT NOT NULL DEFAULT '',
    criado_em TEXT NOT NULL,
    comprado_em TEXT
)"""
_TABELA_LISTAS = """
CREATE TABLE lista_listas (
    id TEXT PRIMARY KEY,
    nome TEXT NOT NULL,
    icone TEXT NOT NULL,
    cor TEXT NOT NULL,
    fixada INTEGER NOT NULL DEFAULT 0,
    arquivada INTEGER NOT NULL DEFAULT 0,
    ordem INTEGER NOT NULL,
    criada_em TEXT NOT NULL
)"""
_COLUNAS = "id, texto, comprado, adicionado_por, criado_em, comprado_em, lista_id"
_CAMPOS_LISTA = ("id", "nome", "icone", "cor", "fixada", "arquivada", "ordem", "criada_em")
_LEITURA_LISTAS = f"SELECT {', '.join(_CAMPOS_LISTA)} FROM lista_listas"  # noqa: S608 -- fixed column names


class Invalido(ValueError):
    """A text, name, icon or list field that cannot be kept, or a list that cannot be deleted."""


class Ausente(LookupError):
    """No item (or no list) has that id."""


@contextmanager
def _escrita(conn: sqlite3.Connection) -> Iterator[None]:
    """One write transaction, taken before the first read: what is read inside it cannot change
    before the write (a list deleted while an item goes into it)."""
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        yield


def _agora() -> str:
    return datetime.now(UTC).isoformat()


def _com_listas(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'lista_listas'").fetchone() is not None


def _tabelas(conn: sqlite3.Connection) -> None:
    """The tables, created on first use as they were before the lists, and migrated to the lists.
    Called before any transaction of the caller: the migration takes its own."""
    conn.execute(_TABELA)
    if not _com_listas(conn):
        _migrar(conn)


def _migrar(conn: sqlite3.Connection) -> None:
    """Make the lists of ``MIGRADAS`` and put every item in the first. One write transaction,
    checked again inside it: two first uses at once migrate once, and a failure leaves the database
    as it was."""
    with _escrita(conn):
        if _com_listas(conn):
            return
        conn.execute(_TABELA_LISTAS)
        conn.execute("ALTER TABLE lista_itens ADD COLUMN lista_id TEXT")
        ids = [_inserir_lista(conn, {"nome": nome, "icone": icone, "cor": cor}) for nome, icone, cor in MIGRADAS]
        conn.execute("UPDATE lista_itens SET lista_id = ?", (ids[0],))


def _inserir_lista(conn: sqlite3.Connection, lista: Mapping[str, object]) -> str:
    """A new list with the columns of <lista>, at the end of the order; its id."""
    id_ = uuid.uuid4().hex
    conn.execute(f"INSERT INTO lista_listas (id, {', '.join(lista)}, ordem, criada_em) "  # noqa: S608 -- the keys are the rules' own column names
                 f"SELECT ?, {', '.join('?' * len(lista))}, COALESCE(MAX(ordem) + 1, 0), ? FROM lista_listas",
                 (id_, *lista.values(), _agora()))
    return id_


def _texto(texto: object, limite: int, o_que: str) -> str:
    """<texto> without the spaces at its ends; Invalido when empty, longer than <limite> or with a
    line break, tab, NUL or other control character (format characters such as the joiner of an
    emoji stay)."""
    if not isinstance(texto, str):
        raise Invalido(f"{o_que} tem de ser um texto")
    texto = texto.strip()
    if not texto:
        raise Invalido(f"{o_que} não pode ser vazio")
    if len(texto) > limite:
        raise Invalido(f"{o_que} passa de {limite} caracteres")
    if any(unicodedata.category(c) in ("Cc", "Zl", "Zp") for c in texto):
        raise Invalido(f"{o_que} não pode ter quebra de linha, tab nem outro caractere de controle")
    return texto


def _item(linha: tuple) -> dict:
    id_, texto, comprado, adicionado_por, criado_em, comprado_em, lista_id = linha
    return {"id": id_, "texto": texto, "comprado": bool(comprado), "adicionado_por": adicionado_por,
            "criado_em": criado_em, "comprado_em": comprado_em, "lista_id": lista_id}


def _um(conn: sqlite3.Connection, id_: str) -> dict:
    linha = conn.execute(f"SELECT {_COLUNAS} FROM lista_itens WHERE id = ?", (id_,)).fetchone()  # noqa: S608 -- the columns are a constant
    if linha is None:
        raise Ausente(id_)
    return _item(linha)


def listar(conn: sqlite3.Connection) -> list[dict]:
    """The items of every list, each with its ``lista_id``: the ones still to buy, newest first, then
    the bought ones, most recently bought first."""
    _tabelas(conn)
    linhas = conn.execute(
        f"SELECT {_COLUNAS} FROM lista_itens "  # noqa: S608 -- the columns are a constant
        "ORDER BY comprado, CASE WHEN comprado THEN comprado_em ELSE criado_em END DESC, rowid DESC"
    ).fetchall()
    return [_item(linha) for linha in linhas]


def _destino(conn: sqlite3.Connection, lista_id: str | None) -> str:
    """The list a new item goes to: <lista_id> (Ausente when there is none), or, without it, the first
    list in the order that is not archived, so a screen from before the lists keeps adding."""
    if lista_id is not None:
        _uma_lista(conn, lista_id)
        return lista_id
    linha = conn.execute("SELECT id FROM lista_listas WHERE NOT arquivada ORDER BY ordem, criada_em, rowid").fetchone()
    if linha is None:
        raise Invalido("não há lista aberta para o item")
    return linha[0]


def adicionar(conn: sqlite3.Connection, texto: str, adicionado_por: str, lista_id: str | None = None) -> dict:
    """A new item, not bought, on the list <lista_id> (see ``_destino``)."""
    texto = _texto(texto, LIMITE, "o item")
    id_ = uuid.uuid4().hex
    _tabelas(conn)
    with _escrita(conn):
        conn.execute("INSERT INTO lista_itens (id, texto, adicionado_por, criado_em, lista_id) VALUES (?, ?, ?, ?, ?)",
                     (id_, texto, adicionado_por, _agora(), _destino(conn, lista_id)))
    return _um(conn, id_)


def marcar(conn: sqlite3.Connection, id_: str, comprado: bool) -> dict:
    """Mark an item bought (with the time) or not bought."""
    _tabelas(conn)
    with conn:
        cursor = conn.execute("UPDATE lista_itens SET comprado = ?, comprado_em = ? WHERE id = ?",
                              (int(comprado), _agora() if comprado else None, id_))
    if cursor.rowcount == 0:
        raise Ausente(id_)
    return _um(conn, id_)


def apagar(conn: sqlite3.Connection, id_: str) -> None:
    _tabelas(conn)
    with conn:
        cursor = conn.execute("DELETE FROM lista_itens WHERE id = ?", (id_,))
    if cursor.rowcount == 0:
        raise Ausente(id_)


def limpar_comprados(conn: sqlite3.Connection, lista_id: str | None = None) -> int:
    """Delete every bought item of the list <lista_id> (Ausente when there is none), or of every list
    without it; answers how many went."""
    _tabelas(conn)
    with _escrita(conn):
        if lista_id is not None:
            _uma_lista(conn, lista_id)
        cursor = conn.execute("DELETE FROM lista_itens WHERE comprado = 1 AND (? IS NULL OR lista_id = ?)",
                              (lista_id, lista_id))
    return cursor.rowcount


def _cor(cor: object) -> str:
    if not isinstance(cor, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", cor.strip()):
        raise Invalido("a cor tem de ser #rrggbb")
    return cor.strip().lower()


def _marca(valor: object, campo: str) -> int:
    if not isinstance(valor, bool):
        raise Invalido(f"{campo} tem de ser verdadeiro ou falso")
    return int(valor)


def _ordem(ordem: object) -> int:
    if not isinstance(ordem, int) or isinstance(ordem, bool) or abs(ordem) > LIMITE_ORDEM:
        raise Invalido(f"ordem tem de ser um número inteiro entre -{LIMITE_ORDEM} e {LIMITE_ORDEM}")
    return ordem


# What a list may change, each with its check.
_EDITAVEIS: dict[str, Callable[[object], object]] = {
    "nome": lambda nome: _texto(nome, LIMITE_NOME, "o nome"),
    "icone": lambda icone: _texto(icone, LIMITE_ICONE, "o ícone"),
    "cor": _cor,
    "fixada": lambda fixada: _marca(fixada, "fixada"),
    "arquivada": lambda arquivada: _marca(arquivada, "arquivada"),
    "ordem": _ordem,
}
_NA_CRIACAO = ("nome", "icone", "cor", "fixada", "arquivada")   # a new list goes at the end of the order


def _validos(campos: Mapping[str, object]) -> dict[str, object]:
    desconhecidos = sorted(set(campos) - set(_EDITAVEIS))
    if desconhecidos:
        raise Invalido(f"campo desconhecido: {', '.join(desconhecidos)}")
    return {campo: valida(campos[campo]) for campo, valida in _EDITAVEIS.items() if campo in campos}


def _vista_lista(linha: tuple) -> dict:
    lista = dict(zip(_CAMPOS_LISTA, linha, strict=True))
    return lista | {"fixada": bool(lista["fixada"]), "arquivada": bool(lista["arquivada"])}


def _uma_lista(conn: sqlite3.Connection, id_: str) -> dict:
    linha = conn.execute(f"{_LEITURA_LISTAS} WHERE id = ?", (id_,)).fetchone()
    if linha is None:
        raise Ausente(id_)
    return _vista_lista(linha)


def listar_listas(conn: sqlite3.Connection) -> list[dict]:
    """Every list, in its order (the oldest first among equal ones)."""
    _tabelas(conn)
    return [_vista_lista(linha) for linha in conn.execute(f"{_LEITURA_LISTAS} ORDER BY ordem, criada_em, rowid")]


def criar_lista(conn: sqlite3.Connection, pedido: Mapping[str, object]) -> dict:
    """A new list at the end of the order, from <pedido>: ``nome``, ``icone``, ``cor`` (#rrggbb) and,
    optionally, ``fixada`` and ``arquivada``."""
    if "ordem" in pedido:
        raise Invalido("campo desconhecido: ordem")
    lista = _validos({"fixada": False, "arquivada": False} | dict(pedido))
    faltam = [campo for campo in _NA_CRIACAO if campo not in lista]
    if faltam:
        raise Invalido(f"falta {', '.join(faltam)}")
    _tabelas(conn)
    with _escrita(conn):
        id_ = _inserir_lista(conn, lista)
    return _uma_lista(conn, id_)


def editar_lista(conn: sqlite3.Connection, id_: str, mudancas: Mapping[str, object]) -> dict:
    """Change what <mudancas> gives of a list: any of ``_EDITAVEIS``."""
    validos = _validos(mudancas)
    _tabelas(conn)
    with _escrita(conn):
        _uma_lista(conn, id_)
        for coluna, valor in validos.items():   # the column names come from the keys above, never from outside
            conn.execute(f"UPDATE lista_listas SET {coluna} = ? WHERE id = ?", (valor, id_))  # noqa: S608 -- a fixed column name
    return _uma_lista(conn, id_)


def apagar_lista(conn: sqlite3.Connection, id_: str) -> None:
    """Delete an empty list; Invalido while an item is in it, bought or not."""
    _tabelas(conn)
    with _escrita(conn):
        _uma_lista(conn, id_)
        if conn.execute("SELECT 1 FROM lista_itens WHERE lista_id = ?", (id_,)).fetchone() is not None:
            raise Invalido("a lista tem itens: só uma lista vazia se apaga")
        conn.execute("DELETE FROM lista_listas WHERE id = ?", (id_,))
