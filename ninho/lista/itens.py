"""The rules of the shopping lists: validate and save the lists in ``lista_listas`` and their items in
``lista_itens`` of the app database, created on first use. No FastAPI here: the routes only translate.

Every item lives on one list (``lista_id``, df-jck71). The first use of a database from before the
lists migrates it, once: it makes the lists Mercado and Diversos and puts every item in Mercado.

Clearing the bought items moves them to the history (``limpo_em``, df-ah1t0): they leave the list, stay as
past purchases and come back with ``desfazer_limpeza``.

A phone without a network sends its changes later, and one again when its answer was lost (df-4x4ht.9): a write
that comes with an ``Envio`` is applied once, kept in ``lista_operacoes`` (``ninho/servidor/operacoes.py``)."""
import hashlib
import json
import sqlite3
import unicodedata
import uuid
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import NamedTuple

from ninho.servidor import campos, operacoes
from ninho.servidor.campos import Invalido
from ninho.servidor.operacoes import Conflito

LIMITE = 200
LIMITE_NOME = 60
LIMITE_ICONE = 16       # an emoji joined by U+200D, with skin tones, is about a dozen characters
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
_COLUNAS_NOVAS = ("limpo_em",)   # added on first use to a database from before them
_COLUNA_QUE_SAIU = "categoria"   # the aisle of df-mjn1g, dropped on first use (df-chygb)
_NA_LISTA = "limpo_em IS NULL"   # an item not cleared to the history
_CAMPOS_LISTA = ("id", "nome", "icone", "cor", "fixada", "arquivada", "ordem", "criada_em")
_LEITURA_LISTAS = f"SELECT {', '.join(_CAMPOS_LISTA)} FROM lista_listas"  # noqa: S608 -- fixed column names


_OPERACOES = "lista_operacoes"   # the changes applied, each with who sent it


class Ausente(LookupError):
    """No item (or no list) has that id."""


class Envio(NamedTuple):
    """A change the phone may send again: the id of who sent it and the ``op_id`` the phone gave it (of a
    creation, the id of what it creates), a UUID in 32 hex digits."""
    pessoa: str
    op_id: str


@contextmanager
def _escrita(conn: sqlite3.Connection) -> Iterator[None]:
    """One write transaction, taken before the first read: what is read inside it cannot change
    before the write (a list deleted while an item goes into it)."""
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        yield


def _aplicar(conn: sqlite3.Connection, envio: Envio | None, pedido: Mapping[str, object], mudar: Callable[[], object]) -> None:
    """Runs <mudar>, inside the write transaction of the caller. With <envio>, once: sent again with the same
    <pedido> it runs nothing, and with another one it is Conflito."""
    if envio is None:
        mudar()
        return
    operacoes.uma_vez(conn, _OPERACOES, envio.pessoa, envio.op_id, json.dumps(pedido, sort_keys=True), mudar)


def _ainda(ler: Callable[[sqlite3.Connection, str], dict], conn: sqlite3.Connection, id_: str) -> dict | None:
    """What <ler> gives of <id_>, or None: a change sent again finds what it changed deleted since."""
    try:
        return ler(conn, id_)
    except Ausente:
        return None


def _agora() -> str:
    return datetime.now(UTC).isoformat()


def _com_listas(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'lista_listas'").fetchone() is not None


def _alteracoes(conn: sqlite3.Connection) -> list[str]:
    """The ALTERs that take lista_itens to the columns of today: add those of ``_COLUNAS_NOVAS``, drop
    ``_COLUNA_QUE_SAIU``."""
    existentes = {coluna[1] for coluna in conn.execute("PRAGMA table_info(lista_itens)")}
    return ([f"ALTER TABLE lista_itens ADD COLUMN {coluna} TEXT" for coluna in _COLUNAS_NOVAS if coluna not in existentes]
            + [f"ALTER TABLE lista_itens DROP COLUMN {_COLUNA_QUE_SAIU}"] * (_COLUNA_QUE_SAIU in existentes))


def _tabelas(conn: sqlite3.Connection) -> None:
    """The tables, created on first use as they were before the lists, and migrated to the lists and
    the columns after them. Called before any transaction of the caller: each migration takes its own."""
    conn.execute(_TABELA)
    if not _com_listas(conn):
        _migrar(conn)
    if _alteracoes(conn):
        with _escrita(conn):
            for alteracao in _alteracoes(conn):   # checked again inside: two first uses at once alter once
                conn.execute(alteracao)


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


def _inserir_lista(conn: sqlite3.Connection, lista: Mapping[str, object], id_: str | None = None) -> str:
    """A new list with the columns of <lista>, at the end of the order; its id, <id_> when the phone made it."""
    id_ = id_ or uuid.uuid4().hex
    conn.execute(f"INSERT INTO lista_listas (id, {', '.join(lista)}, ordem, criada_em) "  # noqa: S608 -- the keys are the rules' own column names
                 f"SELECT ?, {', '.join('?' * len(lista))}, COALESCE(MAX(ordem) + 1, 0), ? FROM lista_listas",
                 (id_, *lista.values(), _agora()))
    return id_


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
    the bought ones, most recently bought first. The history is not here (``historico``)."""
    _tabelas(conn)
    linhas = conn.execute(
        f"SELECT {_COLUNAS} FROM lista_itens WHERE {_NA_LISTA} "  # noqa: S608 -- the columns are a constant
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


def adicionar(conn: sqlite3.Connection, texto: str, adicionado_por: str, lista_id: str | None = None,
              envio: Envio | None = None) -> dict | None:
    """A new item, not bought, on the list <lista_id> (see ``_destino``). With <envio> its id is the one the phone
    made: Conflito when another item has it. Sent again, the item as it is now, or None when deleted since."""
    texto = campos.texto(texto, LIMITE, "o item")
    id_ = envio.op_id if envio else uuid.uuid4().hex
    _tabelas(conn)

    def inserir() -> None:
        if conn.execute("SELECT 1 FROM lista_itens WHERE id = ?", (id_,)).fetchone() is not None:
            raise Conflito("já há outro item com esse id")
        conn.execute("INSERT INTO lista_itens (id, texto, adicionado_por, criado_em, lista_id) VALUES (?, ?, ?, ?, ?)",
                     (id_, texto, adicionado_por, _agora(), _destino(conn, lista_id)))

    with _escrita(conn):
        _aplicar(conn, envio, {"mudanca": "adicionar", "texto": texto, "lista_id": lista_id}, inserir)
    return _ainda(_um, conn, id_)


def marcar(conn: sqlite3.Connection, id_: str, comprado: bool, envio: Envio | None = None) -> dict | None:
    """Mark an item bought (with the time) or not bought; one in the history is Ausente. Sent again, the item as
    it is now, or None when deleted since."""
    _tabelas(conn)

    def mudar() -> None:
        cursor = conn.execute(f"UPDATE lista_itens SET comprado = ?, comprado_em = ? WHERE id = ? AND {_NA_LISTA}",  # noqa: S608 -- a constant
                              (int(comprado), _agora() if comprado else None, id_))
        if cursor.rowcount == 0:
            raise Ausente(id_)

    with _escrita(conn):
        _aplicar(conn, envio, {"mudanca": "marcar", "id": id_, "comprado": comprado}, mudar)
    return _ainda(_um, conn, id_)


def apagar(conn: sqlite3.Connection, id_: str, envio: Envio | None = None) -> None:
    """Delete an item of a list; one in the history is Ausente."""
    _tabelas(conn)

    def tirar() -> None:
        cursor = conn.execute(f"DELETE FROM lista_itens WHERE id = ? AND {_NA_LISTA}", (id_,))  # noqa: S608 -- a constant
        if cursor.rowcount == 0:
            raise Ausente(id_)

    with _escrita(conn):
        _aplicar(conn, envio, {"mudanca": "apagar", "id": id_}, tirar)


def limpar_comprados(conn: sqlite3.Connection, lista_id: str | None = None, ids: list[str] | None = None,
                     envio: Envio | None = None) -> list[str]:
    """Move to the history the bought items of the list <lista_id> (Ausente when there is none), or of every list
    without it; with <ids>, only those among them: the ones the person saw, so an item bought since stays.
    Answers the ids that went, for ``desfazer_limpeza``: none when sent again."""
    _tabelas(conn)
    limpos: list[str] = []

    def limpar() -> None:
        if lista_id is not None:
            _uma_lista(conn, lista_id)
        agora = _agora()
        for so_este in [None] if ids is None else ids:
            limpos.extend(id_ for (id_,) in conn.execute(
                f"UPDATE lista_itens SET limpo_em = ? WHERE comprado = 1 AND {_NA_LISTA} "  # noqa: S608 -- a constant
                "AND (? IS NULL OR lista_id = ?) AND (? IS NULL OR id = ?) RETURNING id",
                (agora, lista_id, lista_id, so_este, so_este)))

    with _escrita(conn):
        _aplicar(conn, envio, {"mudanca": "limpar", "lista_id": lista_id, "ids": ids}, limpar)
    return limpos


def desfazer_limpeza(conn: sqlite3.Connection, ids: list[str], envio: Envio | None = None) -> int:
    """Put the items <ids> back on their lists, bought, as they were before the clearing; answers how
    many came back (an id not in the history, or of a list deleted since, is skipped): none when sent again."""
    _tabelas(conn)
    devolvidos = 0

    def devolver() -> None:
        nonlocal devolvidos
        devolvidos = conn.executemany("UPDATE lista_itens SET limpo_em = NULL WHERE id = ? AND limpo_em IS NOT NULL",
                                      [(id_,) for id_ in ids]).rowcount

    with _escrita(conn):
        _aplicar(conn, envio, {"mudanca": "devolver", "ids": ids}, devolver)
    return devolvidos


def chave(texto: str) -> str:
    """<texto> compared without accents nor case: "Açúcar" and "acucar" are the same item."""
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)).casefold()


def carimbo(conn: sqlite3.Connection) -> str:
    """A short digest of every list and item, history included: it changes with any change to them (a
    mark undone leaves no time behind), so a screen asks for it and re-reads only when it
    changed (df-7xeyb)."""
    _tabelas(conn)
    resumo = hashlib.blake2b(digest_size=8)
    for tabela in ("lista_listas", "lista_itens"):
        for linha in conn.execute(f"SELECT * FROM {tabela} ORDER BY rowid"):  # noqa: S608 -- the two names above
            resumo.update(repr(linha).encode())
    return resumo.hexdigest()


def historico(conn: sqlite3.Connection) -> list[dict]:
    """What was bought and cleared, per list: each item once (its texts compared by ``chave``), with
    the spelling and time of its last purchase and how many times it was bought (``vezes``, for the
    frequent items, df-w96xp); the most recent first."""
    _tabelas(conn)
    linhas = conn.execute("SELECT lista_id, texto, comprado_em FROM lista_itens WHERE limpo_em IS NOT NULL "
                          "ORDER BY comprado_em DESC, rowid DESC")
    itens: dict[tuple[str, str], dict] = {}
    for lista_id, texto, comprado_em in linhas:
        item = itens.setdefault((lista_id, chave(texto)),
                                {"lista_id": lista_id, "texto": texto, "comprado_em": comprado_em, "vezes": 0})
        item["vezes"] += 1
    return list(itens.values())


# What a list may change, each with its check.
_EDITAVEIS: dict[str, Callable[[object], object]] = {
    "nome": lambda nome: campos.texto(nome, LIMITE_NOME, "o nome"),
    "icone": lambda icone: campos.texto(icone, LIMITE_ICONE, "o ícone"),
    "cor": campos.cor,
    "fixada": lambda fixada: campos.marca(fixada, "fixada"),
    "arquivada": lambda arquivada: campos.marca(arquivada, "arquivada"),
    "ordem": campos.ordem,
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


def criar_lista(conn: sqlite3.Connection, pedido: Mapping[str, object], envio: Envio | None = None) -> dict | None:
    """A new list at the end of the order, from <pedido>: ``nome``, ``icone``, ``cor`` (#rrggbb) and,
    optionally, ``fixada`` and ``arquivada``. With <envio> its id is the one the phone made: Conflito when another
    list has it. Sent again, the list as it is now, or None when deleted since."""
    if "ordem" in pedido:
        raise Invalido("campo desconhecido: ordem")
    lista = _validos({"fixada": False, "arquivada": False} | dict(pedido))
    faltam = [campo for campo in _NA_CRIACAO if campo not in lista]
    if faltam:
        raise Invalido(f"falta {', '.join(faltam)}")
    id_ = envio.op_id if envio else uuid.uuid4().hex
    _tabelas(conn)

    def inserir() -> None:
        if conn.execute("SELECT 1 FROM lista_listas WHERE id = ?", (id_,)).fetchone() is not None:
            raise Conflito("já há outra lista com esse id")
        _inserir_lista(conn, lista, id_)

    with _escrita(conn):
        _aplicar(conn, envio, {"mudanca": "criar_lista", **lista}, inserir)
    return _ainda(_uma_lista, conn, id_)


def editar_lista(conn: sqlite3.Connection, id_: str, mudancas: Mapping[str, object], envio: Envio | None = None) -> dict | None:
    """Change what <mudancas> gives of a list: any of ``_EDITAVEIS``, and only those, so what another person
    changed of it stays. Sent again, the list as it is now, or None when deleted since."""
    validos = _validos(mudancas)
    _tabelas(conn)

    def mudar() -> None:
        _uma_lista(conn, id_)
        for coluna, valor in validos.items():   # the column names come from the keys above, never from outside
            conn.execute(f"UPDATE lista_listas SET {coluna} = ? WHERE id = ?", (valor, id_))  # noqa: S608 -- a fixed column name

    with _escrita(conn):
        _aplicar(conn, envio, {"mudanca": "editar_lista", "id": id_, **validos}, mudar)
    return _ainda(_uma_lista, conn, id_)


def apagar_lista(conn: sqlite3.Connection, id_: str, envio: Envio | None = None) -> None:
    """Delete an empty list, with its history; Invalido while an item is in it, bought or not."""
    _tabelas(conn)

    def tirar() -> None:
        _uma_lista(conn, id_)
        if conn.execute(f"SELECT 1 FROM lista_itens WHERE lista_id = ? AND {_NA_LISTA}", (id_,)).fetchone() is not None:  # noqa: S608 -- a constant
            raise Invalido("a lista tem itens: só uma lista vazia se apaga")
        conn.execute("DELETE FROM lista_itens WHERE lista_id = ?", (id_,))
        conn.execute("DELETE FROM lista_listas WHERE id = ?", (id_,))

    with _escrita(conn):
        _aplicar(conn, envio, {"mudanca": "apagar_lista", "id": id_}, tirar)
