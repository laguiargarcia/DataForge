"""The rules of the wishlist: validate and save the wishes and their notes in the tables
``desejos_desejos`` and ``desejos_anotacoes`` of the app database, created on first use. No FastAPI
here: the routes only translate.

A wish lives on one list (``lista_id``), and whose it is (``de_quem``) is the owner of that list: the
id of a person, or None for both. The module never reads the people itself: the caller hands it the
person calling (``eu``, an id) and the people of the house (``casa``, a ``Casa``).

The surprise gift (df-8x0m.23.23): a person who is not the owner of a wish may mark "vou dar" on it,
a row of ``desejos_presentes``, at most one per wish, and only on a list of a person; it has
two steps, "vou dar" and then "dei" (``dado_em``, df-yataq), and the owner's own "recebi" stays the
wish's ``realizado``. The owner must never find out, so every wish leaves this module through ``_vista``, which gives the owner
``presente: None`` whatever the mark, and the rules of the mark refuse the owner before they read
it: whatever the owner asks, the answer is the one it would be with no mark. The mark of a person
who no longer has the module counts as no mark: nobody sees it and another person may mark over it
(df-8x0m.23.23.6).

The priority (df-j8t5v): a wish may be "Baixa" (1), "Média" (2) or "Alta" (3), or have none (None,
ordered as "Média"), on every list.

The lists (df-q0f5n): ``desejos_listas`` holds lists, each with a name, icon, colour and an owner (a
person, or None for both). Every list is of one kind (df-rlba6): a database from when a list was
'desejos' or 'simples' loses the column ``tipo``, and the wishes of a 'simples' list show again the
priority they kept. The first use of a database from
before the lists migrates it, once: the three parts become three lists named 'Desejos', one
per owner, every wish gets the ``lista_id`` of its owner's (``_lista_de``) and the column ``de_quem`` of
the wishes is dropped. A wish is added and moved by ``lista_id`` only (df-q0f5n.6).

A list of a person may be hidden from another person of the house (``escondida_de``, df-q0f5n.3): to
that person it is a list that does not exist, and so are its wishes, so that person's mark on one
of them is deleted when it is hidden or the wish moves onto it (df-q0f5n.8). Every read by id of a list, and
of a wish through its list, goes through ``_VISIVEIS``, which takes the person asking as its first
parameter; the other reads of the lists (the migration, ``_lista_de``, the end of the order) never
depend on a hidden list.

A phone without a network sends its changes later (df-4x4ht.10, docs/architecture-v2/mobile-client.md): every
write takes an ``op_id``, which in a creation is also the id of what it creates, and is applied once for the
person who sent it (``desejos_operacoes``). Sent again, a change answers what it changed as that person sees it
now, or None when they no longer do: deleted and hidden from them are one answer."""
import json
import sqlite3
import uuid
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlsplit

from ninho.servidor import campos, operacoes
from ninho.servidor.campos import Invalido
from ninho.servidor.operacoes import Conflito

LIMITE_TITULO = 200
LIMITE_ANOTACAO = 2000
LIMITE_ANOTACOES = 50   # notes per wish
LIMITE_NOME = 60
LIMITE_ICONE = 16       # an emoji joined by U+200D, with skin tones, is about a dozen characters
PRIORIDADES = (1, 2, 3)   # "Baixa", "Média", "Alta"
_QUEM_MARCOU = "SELECT quem FROM desejos_presentes WHERE desejo_id = ?"
_OPERACOES = "desejos_operacoes"   # the changes applied, each with who sent it
COR_DAS_MIGRADAS, ICONE_DAS_MIGRADAS = "#99b2d9", "\U0001F381"   # the brand blue and a gift

_TABELAS = ("""
CREATE TABLE IF NOT EXISTS desejos_desejos (
    id TEXT PRIMARY KEY,
    titulo TEXT NOT NULL,
    de_quem TEXT,
    adicionado_por TEXT NOT NULL DEFAULT '',
    realizado INTEGER NOT NULL DEFAULT 0,
    realizado_em TEXT,
    criado_em TEXT NOT NULL,
    prioridade INTEGER
)""", """
CREATE TABLE IF NOT EXISTS desejos_anotacoes (
    id TEXT PRIMARY KEY,
    desejo_id TEXT NOT NULL,
    texto TEXT NOT NULL,
    criada_em TEXT NOT NULL
)""", "CREATE INDEX IF NOT EXISTS desejos_anotacoes_do_desejo ON desejos_anotacoes (desejo_id)", """
CREATE TABLE IF NOT EXISTS desejos_presentes (
    desejo_id TEXT PRIMARY KEY,
    quem TEXT NOT NULL,
    marcado_em TEXT NOT NULL,
    dado_em TEXT
)""")
_TABELA_LISTAS = """
CREATE TABLE desejos_listas (
    id TEXT PRIMARY KEY,
    nome TEXT NOT NULL,
    icone TEXT NOT NULL,
    cor TEXT NOT NULL,
    dono TEXT,
    escondida_de TEXT,
    fixada INTEGER NOT NULL DEFAULT 0,
    arquivada INTEGER NOT NULL DEFAULT 0,
    ordem INTEGER NOT NULL,
    criada_em TEXT NOT NULL
)"""
_CAMPOS_LISTA = ("id", "nome", "icone", "cor", "dono", "escondida_de", "fixada", "arquivada", "ordem", "criada_em")
_VISIVEIS = "(SELECT rowid, * FROM desejos_listas WHERE escondida_de IS NOT ?)"   # the lists <eu> sees, rowid kept for the order
_LEITURA_LISTAS = f"SELECT {', '.join(_CAMPOS_LISTA)} FROM {_VISIVEIS}"  # noqa: S608 -- fixed column names
_COM_LISTA = f"desejos_desejos d JOIN {_VISIVEIS} l ON l.id = d.lista_id"
# A wish, its list and its mark come in one statement: between two, a move and a new mark could show
# the mark to the new owner (df-8x0m.23.23.3).
_LEITURA = ("SELECT d.id, d.titulo, d.lista_id, l.dono, d.adicionado_por, d.realizado, d.realizado_em, "  # noqa: S608 -- a fixed join
            f"d.criado_em, d.prioridade, p.quem, p.dado_em FROM {_COM_LISTA} LEFT JOIN desejos_presentes p ON p.desejo_id = d.id")


@dataclass(frozen=True)
class Casa:
    """The people of the house, as the caller hands them."""
    nomes: Mapping[str, str]       # id -> name, of everyone
    com_modulo: Collection[str]    # the ids of who has the module ``desejos``


class Ausente(LookupError):
    """No wish (or no note of that wish, or no list) has that id."""


class DeOutraPessoa(ValueError):
    """The mark of the wish is someone else's: only who marked it unmarks it, and a wish has one."""


@contextmanager
def _escrita(conn: sqlite3.Connection) -> Iterator[None]:
    """One write transaction, taken before the first read: what is read inside it cannot change
    before the write (two notes at the limit, two marks on one wish)."""
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        yield


def _aplicar(conn: sqlite3.Connection, eu: str, op_id: str | None, pedido: Mapping[str, object],
             mudar: Callable[[], object]) -> None:
    """Runs <mudar>, inside the write transaction of the caller. With <op_id>, once: sent again by <eu> with the
    same <pedido> it runs nothing, and with another one it is Conflito."""
    if op_id is None:
        mudar()
        return
    operacoes.uma_vez(conn, _OPERACOES, eu, op_id, json.dumps(pedido, sort_keys=True), mudar)


def _ainda(op_id: str | None, ler: Callable[[], dict]) -> dict | None:
    """What a change answers: what <ler> gives. Of a change a phone sent (with <op_id>), None when there is nothing
    to give: sent again, it finds what it changed gone since, deleted or hidden from who sent it."""
    if op_id is None:
        return ler()
    try:
        return ler()
    except Ausente:
        return None


def _agora() -> str:
    return datetime.now(UTC).isoformat()


def _tabelas(conn: sqlite3.Connection, casa: Casa) -> None:
    """The tables, created on first use as they were before the lists, and migrated to the lists.
    Called before any transaction of the caller: the migration takes its own."""
    for comando in _TABELAS:
        conn.execute(comando)
    if _com_tipo(conn):   # first: the migration of _de_antes may add a list, which no longer has a type
        _migrar_tipo(conn)
    if _de_antes(conn):
        _migrar(conn, casa)
    if not _com_prioridade(conn):
        _migrar_prioridade(conn)
    if not _com_dado(conn):
        _migrar_dado(conn)


def _de_antes(conn: sqlite3.Connection) -> bool:
    """Whether the wishes still have the column ``de_quem``: not yet moved to the lists."""
    return "de_quem" in {coluna[1] for coluna in conn.execute("PRAGMA table_info(desejos_desejos)")}


def _com_prioridade(conn: sqlite3.Connection) -> bool:
    """Whether the wishes have the column ``prioridade`` (df-j8t5v)."""
    return "prioridade" in {coluna[1] for coluna in conn.execute("PRAGMA table_info(desejos_desejos)")}


def _migrar_prioridade(conn: sqlite3.Connection) -> None:
    """Add ``prioridade`` to the wishes, empty. Checked again inside the write transaction, so two
    first uses at once add it once."""
    with _escrita(conn):
        if not _com_prioridade(conn):
            conn.execute("ALTER TABLE desejos_desejos ADD COLUMN prioridade INTEGER")


def _com_dado(conn: sqlite3.Connection) -> bool:
    """Whether the marks have the column ``dado_em`` (df-yataq): a database from before has only "vou dar"."""
    return "dado_em" in {coluna[1] for coluna in conn.execute("PRAGMA table_info(desejos_presentes)")}


def _migrar_dado(conn: sqlite3.Connection) -> None:
    """Add ``dado_em`` to the marks, empty: every mark from before is still "vou dar". Checked again
    inside the write transaction, so two first uses at once add it once."""
    with _escrita(conn):
        if not _com_dado(conn):
            conn.execute("ALTER TABLE desejos_presentes ADD COLUMN dado_em TEXT")


def _com_tipo(conn: sqlite3.Connection) -> bool:
    """Whether the lists still have the column ``tipo`` ('desejos' or 'simples', before df-rlba6)."""
    return "tipo" in {coluna[1] for coluna in conn.execute("PRAGMA table_info(desejos_listas)")}


def _migrar_tipo(conn: sqlite3.Connection) -> None:
    """Drop ``tipo`` from the lists. A 'simples' list had no marks, so nothing else changes. Checked
    again inside the write transaction, so two first uses at once drop it once."""
    with _escrita(conn):
        if _com_tipo(conn):
            conn.execute("ALTER TABLE desejos_listas DROP COLUMN tipo")


def _com_listas(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'desejos_listas'").fetchone() is not None


def _migrar(conn: sqlite3.Connection, casa: Casa) -> None:
    """The three parts become three lists named 'Desejos': one per person of the house, in
    the order of <casa>, then one of both (already done when the lists came before the column went,
    df-q0f5n.1). Then every wish with no list, or on a list that is gone or of another owner (moved by
    the code from before the lists, back for a while), goes to the list of its owner, made for an
    owner no longer of the house too, so no wish is left without one, and the column ``de_quem`` goes. One
    write transaction, checked again inside it: two first uses at once migrate once, and a failure
    leaves the database as it was."""
    with _escrita(conn):
        if not _de_antes(conn):
            return
        if not _com_listas(conn):
            conn.execute(_TABELA_LISTAS)
            conn.execute("ALTER TABLE desejos_desejos ADD COLUMN lista_id TEXT")
            for dono in [*casa.nomes, None]:
                _lista_de(conn, dono)
        conn.execute("UPDATE desejos_desejos SET lista_id = NULL WHERE NOT EXISTS (SELECT 1 FROM desejos_listas l "
                     "WHERE l.id = desejos_desejos.lista_id AND l.dono IS desejos_desejos.de_quem)")
        donos = conn.execute("SELECT DISTINCT de_quem FROM desejos_desejos WHERE lista_id IS NULL ORDER BY de_quem").fetchall()
        for (dono,) in donos:
            conn.execute("UPDATE desejos_desejos SET lista_id = ? WHERE lista_id IS NULL AND de_quem IS ?",
                         (_lista_de(conn, dono), dono))
        conn.execute("ALTER TABLE desejos_desejos DROP COLUMN de_quem")


def _inserir_lista(conn: sqlite3.Connection, lista: Mapping[str, object], id_: str | None = None) -> str:
    """A new list with the columns of <lista>, at the end of the order; its id, <id_> or a new one."""
    id_ = id_ or uuid.uuid4().hex
    conn.execute(f"INSERT INTO desejos_listas (id, {', '.join(lista)}, ordem, criada_em) "  # noqa: S608 -- the keys are the rules' own column names
                 f"SELECT ?, {', '.join('?' * len(lista))}, COALESCE(MAX(ordem) + 1, 0), ? FROM desejos_listas",
                 (id_, *lista.values(), _agora()))
    return id_


def _lista_de(conn: sqlite3.Connection, dono: str | None) -> str:
    """The list of <dono> that a wish of the migration goes to: the first in the order
    that is neither archived nor hidden from anyone (the owner of a wish of both must keep seeing it),
    or a new one named 'Desejos' when that owner has none (on migrating, or after it was deleted)."""
    linha = conn.execute("SELECT id FROM desejos_listas WHERE dono IS ? AND NOT arquivada "
                         "AND escondida_de IS NULL ORDER BY ordem, rowid", (dono,)).fetchone()
    if linha is not None:
        return linha[0]
    return _inserir_lista(conn, {"nome": "Desejos", "icone": ICONE_DAS_MIGRADAS, "cor": COR_DAS_MIGRADAS, "dono": dono})


def _titulo(titulo: object) -> str:
    return campos.texto(titulo, LIMITE_TITULO, "o título")


def _anotacao(texto: object) -> str:
    return campos.texto(texto, LIMITE_ANOTACAO, "a anotação")


def _dono(pessoa: object, pessoas: Collection[str], campo: str) -> str | None:
    """The id of a person of the house, or None (empty also) for both; Invalido for anyone else."""
    if pessoa is None or (isinstance(pessoa, str) and not pessoa.strip()):
        return None
    if not isinstance(pessoa, str) or pessoa.strip() not in pessoas:
        raise Invalido(f"{campo} não é uma pessoa da casa")
    return pessoa.strip()


def e_link(texto: str) -> bool:
    """Whether the whole of <texto> is one http or https address (with a host, no spaces)."""
    if any(c.isspace() for c in texto):
        return False
    try:
        partes = urlsplit(texto)
    except ValueError:   # such as a malformed IPv6 host
        return False
    return partes.scheme in ("http", "https") and bool(partes.hostname)


def _anotacoes(conn: sqlite3.Connection, desejo_id: str) -> list[dict]:
    linhas = conn.execute("SELECT id, texto FROM desejos_anotacoes WHERE desejo_id = ? ORDER BY criada_em, rowid",
                          (desejo_id,)).fetchall()
    return [{"id": id_, "texto": texto, "link": e_link(texto)} for id_, texto in linhas]


def _vista(conn: sqlite3.Connection, linha: tuple, eu: str, casa: Casa) -> dict:
    """The one place a wish becomes what <eu> sees, from a row of ``_LEITURA``. The owner of its list
    always gets ``presente: None``, whatever the mark; a wish of a list of both has no mark. Anyone
    else gets who will give it, whether it is <eu> and whether it was given ("dei"), or None when
    nobody who still has the module marked it."""
    id_, titulo, lista_id, dono, adicionado_por, realizado, realizado_em, criado_em, prioridade, quem_da, dado_em = linha
    sem_presente = dono is None or dono == eu or quem_da not in casa.com_modulo
    return {"id": id_, "titulo": titulo, "lista_id": lista_id, "de_quem": dono, "adicionado_por": adicionado_por,
            "realizado": bool(realizado), "realizado_em": realizado_em, "criado_em": criado_em,
            "prioridade": prioridade, "anotacoes": _anotacoes(conn, id_),
            "presente": None if sem_presente else {"de": casa.nomes.get(quem_da, ""), "meu": quem_da == eu,
                                                    "dado": dado_em is not None}}


def _um(conn: sqlite3.Connection, id_: str, eu: str, casa: Casa) -> dict:
    linha = conn.execute(f"{_LEITURA} WHERE d.id = ?", (eu, id_)).fetchone()
    if linha is None:
        raise Ausente(id_)
    return _vista(conn, linha, eu, casa)


def listar(conn: sqlite3.Connection, eu: str, casa: Casa, lista_id: str | None = None) -> list[dict]:
    """Every wish as <eu> sees it, or only those of the list <lista_id> (Ausente when there is no such
    list it sees): the ones not fulfilled first, the highest priority first (none counts as "Média")
    and newest on top within one, then the fulfilled ones, most recently
    fulfilled on top; each with its notes in the order they were written. The order never looks at
    the marks."""
    _tabelas(conn, casa)
    if lista_id is not None:
        _uma_lista(conn, lista_id, eu)
    linhas = conn.execute(
        f"{_LEITURA} WHERE ? IS NULL OR d.lista_id = ? "
        "ORDER BY d.realizado, CASE WHEN NOT d.realizado THEN COALESCE(d.prioridade, 2) END DESC, "
        "CASE WHEN d.realizado THEN d.realizado_em ELSE d.criado_em END DESC, d.rowid DESC",
        (eu, lista_id, lista_id)).fetchall()
    return [_vista(conn, linha, eu, casa) for linha in linhas]


def _inserir_anotacoes(conn: sqlite3.Connection, desejo_id: str, textos: Sequence[str], ids: Sequence[str] | None = None) -> None:
    """The notes <textos> at the end of a wish, each with a new id, or with its one of <ids>, made on the phone."""
    for n, texto in enumerate(textos):
        conn.execute("INSERT INTO desejos_anotacoes (id, desejo_id, texto, criada_em) VALUES (?, ?, ?, ?)",
                     (ids[n] if ids else uuid.uuid4().hex, desejo_id, texto, _agora()))


def _destino(conn: sqlite3.Connection, lista_id: object, eu: str) -> tuple[str, str | None]:
    """The id and owner of the list <lista_id>; Invalido when <eu> sees no such list."""
    linha = conn.execute(f"SELECT id, dono FROM {_VISIVEIS} WHERE id = ?",  # noqa: S608 -- a fixed subquery
                         (eu, lista_id)).fetchone() if isinstance(lista_id, str) else None
    if linha is None:
        raise Invalido("lista_id não é uma lista")
    return linha


def adicionar(conn: sqlite3.Connection, pedido: Mapping[str, object], eu: str, casa: Casa,
              op_id: str | None = None) -> dict | None:
    """A new wish, not fulfilled, added by <eu>, from <pedido>: ``titulo``, ``lista_id`` and,
    optionally, ``anotacoes`` (texts, kept in that order). Titles and notes lose the spaces at their
    ends. With <op_id> its id is that one, made on the phone: Conflito when another wish has it."""
    desconhecidos = sorted(set(pedido) - {"titulo", "lista_id", "anotacoes"})
    if desconhecidos:
        raise Invalido(f"campo desconhecido: {', '.join(desconhecidos)}")
    if "lista_id" not in pedido:
        raise Invalido("falta lista_id")
    titulo = _titulo(pedido.get("titulo"))
    anotacoes = pedido.get("anotacoes") or []
    if not isinstance(anotacoes, list):
        raise Invalido("anotacoes tem de ser uma lista de textos")
    if len(anotacoes) > LIMITE_ANOTACOES:
        raise Invalido(f"um item tem no máximo {LIMITE_ANOTACOES} anotações")
    textos = [_anotacao(texto) for texto in anotacoes]
    id_ = op_id or uuid.uuid4().hex
    _tabelas(conn, casa)

    def inserir() -> None:
        lista_id = _destino(conn, pedido["lista_id"], eu)[0]   # first what <eu> sees: a hidden list is no list, whatever the id
        if conn.execute("SELECT 1 FROM desejos_desejos WHERE id = ?", (id_,)).fetchone() is not None:
            raise Conflito("já há outro item com esse id")
        conn.execute("INSERT INTO desejos_desejos (id, titulo, lista_id, adicionado_por, criado_em) VALUES (?, ?, ?, ?, ?)",
                     (id_, titulo, lista_id, casa.nomes.get(eu, ""), _agora()))
        _inserir_anotacoes(conn, id_, textos)

    with _escrita(conn):
        _aplicar(conn, eu, op_id, {"mudanca": "adicionar", "titulo": titulo, "lista_id": pedido["lista_id"],
                                   "anotacoes": textos}, inserir)
    return _ainda(op_id, lambda: _um(conn, id_, eu, casa))


def editar(conn: sqlite3.Connection, id_: str, mudancas: Mapping[str, object], eu: str,  # noqa: PLR0913 -- the op_id adds to the five of the change
           casa: Casa, op_id: str | None = None) -> dict | None:
    """Change what <mudancas> gives of a wish: ``titulo``, ``lista_id`` (moving it to that list),
    ``realizado`` or ``prioridade`` (one of PRIORIDADES, or None), and only those, so what another person changed
    of it stays. Fulfilling keeps the time (the first one, when it already was); undoing clears it."""
    desconhecidos = sorted(set(mudancas) - {"titulo", "lista_id", "realizado", "prioridade"})
    if desconhecidos:
        raise Invalido(f"campo desconhecido: {', '.join(desconhecidos)}")
    validos: dict[str, object] = {}
    if "titulo" in mudancas:
        validos["titulo"] = _titulo(mudancas["titulo"])
    if "realizado" in mudancas:
        if not isinstance(mudancas["realizado"], bool):
            raise Invalido("realizado tem de ser verdadeiro ou falso")
        validos["realizado"] = int(mudancas["realizado"])
    if "prioridade" in mudancas:
        validos["prioridade"] = _prioridade(mudancas["prioridade"])
    _tabelas(conn, casa)

    def mudar() -> None:
        dono = _da_lista(conn, id_, eu)
        if "lista_id" in mudancas:
            _mover(conn, id_, dono, _destino(conn, mudancas["lista_id"], eu))
        for coluna, valor in validos.items():   # the column names come from the keys above, never from outside
            conn.execute(f"UPDATE desejos_desejos SET {coluna} = ? WHERE id = ?", (valor, id_))  # noqa: S608 -- a fixed column name
        if "realizado" in validos:
            conn.execute("UPDATE desejos_desejos SET realizado_em = CASE WHEN realizado "
                         "THEN COALESCE(realizado_em, ?) END WHERE id = ?", (_agora(), id_))

    with _escrita(conn):
        _aplicar(conn, eu, op_id, {"mudanca": "editar", "id": id_, **mudancas, **validos}, mudar)
    return _ainda(op_id, lambda: _um(conn, id_, eu, casa))


def _prioridade(prioridade: object) -> int | None:
    """One of PRIORIDADES, or None for none; Invalido for anything else (a bool is not a number here)."""
    if prioridade is not None and (isinstance(prioridade, bool) or prioridade not in PRIORIDADES):
        raise Invalido("a prioridade tem de ser 1 (baixa), 2 (média), 3 (alta) ou nada")
    return prioridade


def _da_lista(conn: sqlite3.Connection, id_: str, eu: str) -> str | None:
    """The owner of the list of the wish <id_>; Ausente when <eu> sees no such wish."""
    linha = conn.execute(f"SELECT l.dono FROM {_COM_LISTA} WHERE d.id = ?", (eu, id_)).fetchone()  # noqa: S608 -- a fixed join
    if linha is None:
        raise Ausente(id_)
    return linha[0]


def _mover(conn: sqlite3.Connection, id_: str, dono: str | None, destino: tuple[str, str | None]) -> None:
    """Put the wish <id_> of <dono> on the list <destino> (id, owner). Its mark stays only on a list of
    the same owner (the one who would give it may be the new owner) that is not hidden from who marked
    it (who could no longer see it nor undo it)."""
    lista_id, novo_dono = destino
    if novo_dono != dono:
        conn.execute("DELETE FROM desejos_presentes WHERE desejo_id = ?", (id_,))
    conn.execute("DELETE FROM desejos_presentes WHERE desejo_id = ? "
                 "AND quem = (SELECT escondida_de FROM desejos_listas WHERE id = ?)", (id_, lista_id))
    conn.execute("UPDATE desejos_desejos SET lista_id = ? WHERE id = ?", (lista_id, id_))


def apagar(conn: sqlite3.Connection, id_: str, eu: str, casa: Casa, op_id: str | None = None) -> None:
    """Delete a wish, its notes and its mark."""
    _tabelas(conn, casa)

    def tirar() -> None:
        _da_lista(conn, id_, eu)
        conn.execute("DELETE FROM desejos_desejos WHERE id = ?", (id_,))
        conn.execute("DELETE FROM desejos_anotacoes WHERE desejo_id = ?", (id_,))
        conn.execute("DELETE FROM desejos_presentes WHERE desejo_id = ?", (id_,))

    with _escrita(conn):
        _aplicar(conn, eu, op_id, {"mudanca": "apagar", "id": id_}, tirar)


def anotar(conn: sqlite3.Connection, id_: str, texto: str, eu: str, casa: Casa,  # noqa: PLR0913 -- the op_id adds to the five of the change
           op_id: str | None = None) -> dict | None:
    """Add a note at the end of a wish; answers the wish. The count and the insert are one write
    transaction, so two notes at once cannot pass the limit together. With <op_id> the id of the note is that
    one, made on the phone: Conflito when another note has it."""
    texto = _anotacao(texto)
    anotacao_id = op_id or uuid.uuid4().hex
    _tabelas(conn, casa)

    def inserir() -> None:
        _da_lista(conn, id_, eu)
        if conn.execute("SELECT 1 FROM desejos_anotacoes WHERE id = ?", (anotacao_id,)).fetchone() is not None:
            raise Conflito("já há outra anotação com esse id")
        (quantas,) = conn.execute("SELECT COUNT(*) FROM desejos_anotacoes WHERE desejo_id = ?", (id_,)).fetchone()
        if quantas >= LIMITE_ANOTACOES:
            raise Invalido(f"um item tem no máximo {LIMITE_ANOTACOES} anotações")
        _inserir_anotacoes(conn, id_, [texto], [anotacao_id])

    with _escrita(conn):
        _aplicar(conn, eu, op_id, {"mudanca": "anotar", "id": id_, "texto": texto}, inserir)
    return _ainda(op_id, lambda: _um(conn, id_, eu, casa))


def desanotar(conn: sqlite3.Connection, id_: str, anotacao_id: str, eu: str, casa: Casa,  # noqa: PLR0913 -- the op_id adds to the five of the change
              op_id: str | None = None) -> None:
    """Delete one note of a wish; Ausente when <eu> sees no such wish or it has no such note."""
    _tabelas(conn, casa)

    def tirar() -> None:
        _da_lista(conn, id_, eu)
        cursor = conn.execute("DELETE FROM desejos_anotacoes WHERE id = ? AND desejo_id = ?", (anotacao_id, id_))
        if cursor.rowcount == 0:
            raise Ausente(anotacao_id)

    with _escrita(conn):
        _aplicar(conn, eu, op_id, {"mudanca": "desanotar", "id": id_, "anotacao": anotacao_id}, tirar)


def _marcavel(conn: sqlite3.Connection, id_: str, eu: str) -> None:
    """Ausente when there is no such wish; Invalido when it is <eu>'s own or both's. Asked before the
    mark is read, so what the owner gets never depends on it."""
    dono = _da_lista(conn, id_, eu)
    if dono is None:
        raise Invalido("um item dos dois não tem presente-surpresa")
    if dono == eu:
        raise Invalido("o item é seu: o presente-surpresa é de quem vai dar")


def marcar(conn: sqlite3.Connection, id_: str, eu: str, casa: Casa, op_id: str | None = None) -> dict | None:
    """<eu> will give the wish of another person; answers the wish. Marking again is no change;
    DeOutraPessoa when someone else who still has the module already marked it; the mark of someone
    who lost the module is replaced."""
    _tabelas(conn, casa)

    def por() -> None:
        _marcavel(conn, id_, eu)
        marca = conn.execute(_QUEM_MARCOU, (id_,)).fetchone()
        if marca is None or marca[0] not in casa.com_modulo:
            conn.execute("INSERT OR REPLACE INTO desejos_presentes (desejo_id, quem, marcado_em) VALUES (?, ?, ?)",
                         (id_, eu, _agora()))
        elif marca[0] != eu:
            raise DeOutraPessoa("outra pessoa já vai dar este item")

    with _escrita(conn):
        _aplicar(conn, eu, op_id, {"mudanca": "marcar", "id": id_}, por)
    return _ainda(op_id, lambda: _um(conn, id_, eu, casa))


def dar(conn: sqlite3.Connection, id_: str, dado: bool, eu: str, casa: Casa,  # noqa: PLR0913 -- the op_id adds to the five of the change
        op_id: str | None = None) -> dict | None:
    """The second step of <eu>'s mark: "dei" (<dado> true) or back to "vou dar" (false); answers the
    wish. "Dei" on a wish nobody marked marks it already given; "dei" again keeps the first time.
    Going back with no mark is no change. DeOutraPessoa when the mark is of someone else who still has
    the module; the mark of someone who lost it is replaced, as when marking."""
    _tabelas(conn, casa)

    def passar() -> None:
        _marcavel(conn, id_, eu)
        marca = conn.execute(_QUEM_MARCOU, (id_,)).fetchone()
        if marca is not None and marca[0] != eu and marca[0] in casa.com_modulo:
            raise DeOutraPessoa("só quem vai dar marca que deu")
        if marca is None or marca[0] != eu:
            if dado:
                conn.execute("INSERT OR REPLACE INTO desejos_presentes (desejo_id, quem, marcado_em, dado_em) "
                             "VALUES (?, ?, ?, ?)", (id_, eu, _agora(), _agora()))
        else:
            conn.execute("UPDATE desejos_presentes SET dado_em = CASE WHEN ? THEN COALESCE(dado_em, ?) END "
                         "WHERE desejo_id = ?", (dado, _agora(), id_))

    with _escrita(conn):
        _aplicar(conn, eu, op_id, {"mudanca": "dar", "id": id_, "dado": dado}, passar)
    return _ainda(op_id, lambda: _um(conn, id_, eu, casa))


def desmarcar(conn: sqlite3.Connection, id_: str, eu: str, casa: Casa, op_id: str | None = None) -> None:
    """<eu> will not give it after all. Unmarking a wish with no mark, or with the mark of someone who
    lost the module, is no change; DeOutraPessoa when the mark is of someone else who still has it."""
    _tabelas(conn, casa)

    def tirar() -> None:
        _marcavel(conn, id_, eu)
        cursor = conn.execute("DELETE FROM desejos_presentes WHERE desejo_id = ? AND quem = ?", (id_, eu))
        marca = conn.execute(_QUEM_MARCOU, (id_,)).fetchone()
        if cursor.rowcount == 0 and marca is not None and marca[0] in casa.com_modulo:
            raise DeOutraPessoa("só quem marcou desmarca")

    with _escrita(conn):
        _aplicar(conn, eu, op_id, {"mudanca": "desmarcar", "id": id_}, tirar)


# What a list may change, each with its check; the owner is fixed at creation.
_EDITAVEIS: dict[str, Callable[[object], object]] = {
    "nome": lambda nome: campos.texto(nome, LIMITE_NOME, "o nome"),
    "icone": lambda icone: campos.texto(icone, LIMITE_ICONE, "o ícone"),
    "cor": campos.cor,
    "fixada": lambda fixada: campos.marca(fixada, "fixada"),
    "arquivada": lambda arquivada: campos.marca(arquivada, "arquivada"),
    "ordem": campos.ordem,
}
_NA_CRIACAO = ("nome", "icone", "cor", "fixada", "arquivada")   # a new list goes at the end of the order


def _escondida(escondida_de: object, dono: str | None, eu: str, casa: Casa) -> str | None:
    """A person of the house other than the owner and other than <eu>, who would lose the list on
    hiding it, or None. A list of both is hidden from nobody: both own it."""
    pessoa = _dono(escondida_de, casa.nomes, "escondida_de")
    if pessoa is None:
        return None
    if dono is None:
        raise Invalido("uma lista dos dois não se esconde de ninguém")
    if pessoa == dono:
        raise Invalido("uma lista não se esconde do próprio dono")
    if pessoa == eu:
        raise Invalido("uma lista não se esconde de quem a esconde")
    return pessoa


def _vista_lista(linha: tuple) -> dict:
    lista = dict(zip(_CAMPOS_LISTA, linha, strict=True))
    return lista | {"fixada": bool(lista["fixada"]), "arquivada": bool(lista["arquivada"])}


def _uma_lista(conn: sqlite3.Connection, id_: str, eu: str) -> dict:
    linha = conn.execute(f"{_LEITURA_LISTAS} WHERE id = ?", (eu, id_)).fetchone()
    if linha is None:
        raise Ausente(id_)
    return _vista_lista(linha)


def listar_listas(conn: sqlite3.Connection, eu: str, casa: Casa) -> list[dict]:
    """Every list <eu> sees, in its order (the oldest first among equal ones)."""
    _tabelas(conn, casa)
    return [_vista_lista(linha) for linha in conn.execute(f"{_LEITURA_LISTAS} ORDER BY ordem, criada_em, rowid", (eu,))]


def criar_lista(conn: sqlite3.Connection, pedido: Mapping[str, object], eu: str, casa: Casa,
                op_id: str | None = None) -> dict | None:
    """A new list at the end of the order, from <pedido>: ``nome``, ``icone``, ``cor`` (#rrggbb),
    ``dono`` (an id of <casa.nomes>, or None for both) and,
    optionally, ``escondida_de`` (on a list of a person, another person than the owner and <eu>), ``fixada`` and
    ``arquivada``. With <op_id> its id is that one, made on the phone: Conflito when another list has it."""
    desconhecidos = sorted(set(pedido) - {*_NA_CRIACAO, "dono", "escondida_de"})
    if desconhecidos:
        raise Invalido(f"campo desconhecido: {', '.join(desconhecidos)}")
    pedido = {"fixada": False, "arquivada": False} | dict(pedido)
    dono = _dono(pedido.get("dono"), casa.nomes, "dono")
    lista = {campo: _EDITAVEIS[campo](pedido.get(campo)) for campo in _NA_CRIACAO}
    lista |= {"dono": dono, "escondida_de": _escondida(pedido.get("escondida_de"), dono, eu, casa)}
    id_ = op_id or uuid.uuid4().hex
    _tabelas(conn, casa)

    def inserir() -> None:
        if conn.execute("SELECT 1 FROM desejos_listas WHERE id = ?", (id_,)).fetchone() is not None:
            raise Conflito("já há outra lista com esse id")
        _inserir_lista(conn, lista, id_)

    with _escrita(conn):
        _aplicar(conn, eu, op_id, {"mudanca": "criar_lista", **lista}, inserir)
    return _ainda(op_id, lambda: _uma_lista(conn, id_, eu))


def editar_lista(conn: sqlite3.Connection, id_: str, mudancas: Mapping[str, object], eu: str, casa: Casa,  # noqa: PLR0913 -- the op_id adds to the five of the change
                 op_id: str | None = None) -> dict | None:
    """Change what <mudancas> gives of a list <eu> sees: ``escondida_de`` (so only who is not hidden
    from it changes who is) or any of ``_EDITAVEIS``. In the same transaction, hiding it from a person
    deletes that person's marks on its wishes: they do not come back when it stops being hidden."""
    desconhecidos = sorted(set(mudancas) - {*_EDITAVEIS, "escondida_de"})
    if desconhecidos:
        raise Invalido(f"campo desconhecido ou que não muda: {', '.join(desconhecidos)}")
    validos = {campo: valida(mudancas[campo]) for campo, valida in _EDITAVEIS.items() if campo in mudancas}
    _tabelas(conn, casa)

    def mudar() -> None:
        dono = _uma_lista(conn, id_, eu)["dono"]
        if "escondida_de" in mudancas:
            validos["escondida_de"] = _escondida(mudancas["escondida_de"], dono, eu, casa)
        for coluna, valor in validos.items():   # the column names come from the keys above, never from outside
            conn.execute(f"UPDATE desejos_listas SET {coluna} = ? WHERE id = ?", (valor, id_))  # noqa: S608 -- a fixed column name
        if validos.get("escondida_de") is not None:
            conn.execute("DELETE FROM desejos_presentes WHERE quem = ? "
                         "AND desejo_id IN (SELECT id FROM desejos_desejos WHERE lista_id = ?)", (validos["escondida_de"], id_))

    with _escrita(conn):
        _aplicar(conn, eu, op_id, {"mudanca": "editar_lista", "id": id_, **mudancas, **validos}, mudar)
    return _ainda(op_id, lambda: _uma_lista(conn, id_, eu))


def apagar_lista(conn: sqlite3.Connection, id_: str, eu: str, casa: Casa, op_id: str | None = None) -> None:
    """Delete an empty list <eu> sees; Invalido while a wish is in it, fulfilled or not."""
    _tabelas(conn, casa)

    def tirar() -> None:
        _uma_lista(conn, id_, eu)
        if conn.execute("SELECT 1 FROM desejos_desejos WHERE lista_id = ?", (id_,)).fetchone() is not None:
            raise Invalido("a lista tem itens: só uma lista vazia se apaga")
        conn.execute("DELETE FROM desejos_listas WHERE id = ?", (id_,))

    with _escrita(conn):
        _aplicar(conn, eu, op_id, {"mudanca": "apagar_lista", "id": id_}, tirar)
