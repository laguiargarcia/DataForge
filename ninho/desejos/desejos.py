"""The rules of the wishlist: validate and save the wishes and their notes in the tables
``desejos_desejos`` and ``desejos_anotacoes`` of the app database, created on first use. No FastAPI
here: the routes only translate.

Whose a wish is (``de_quem``) is the id of a person, or None for both. The module never reads the
people itself: the caller hands it the person calling (``eu``, an id) and the people of the house
(``casa``, a ``Casa``).

The surprise gift (df-8x0m.23.23): a person who is not the owner of a wish may mark "vou dar" on it,
a row of ``desejos_presentes``, at most one per wish. The owner must never find out, so every wish
leaves this module through ``_vista``, which gives the owner ``presente: None`` whatever the mark,
and the rules of the mark refuse the owner before they read it: whatever the owner asks, the
answer is the one it would be with no mark. The mark of a person who no longer has the module
counts as no mark: nobody sees it and another person may mark over it (df-8x0m.23.23.6).

The lists (df-q0f5n): ``desejos_listas`` holds lists, each with a name, icon, colour, a fixed type
('desejos' or 'simples') and an owner (a person, or None for both). The first use of a database from
before the lists migrates it, once: the three parts become three 'desejos' lists named 'Desejos', one
per owner, and every wish gets the ``lista_id`` of its owner's. Until the wishes move to the lists
(df-q0f5n.2) they are still read and written by ``de_quem``, and every write keeps ``lista_id`` on a
'desejos' list of that owner."""
import re
import sqlite3
import unicodedata
import uuid
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlsplit

LIMITE_TITULO = 200
LIMITE_ANOTACAO = 2000
LIMITE_ANOTACOES = 50   # notes per wish
LIMITE_NOME = 60
LIMITE_ORDEM = 1_000_000   # a place in the order, either way: SQLite keeps it an integer
LIMITE_ICONE = 16       # an emoji joined by U+200D, with skin tones, is about a dozen characters
TIPOS = ("desejos", "simples")
COR_DAS_MIGRADAS, ICONE_DAS_MIGRADAS = "#99b2d9", "\U0001F381"   # the brand blue and a gift

_TABELAS = ("""
CREATE TABLE IF NOT EXISTS desejos_desejos (
    id TEXT PRIMARY KEY,
    titulo TEXT NOT NULL,
    de_quem TEXT,
    adicionado_por TEXT NOT NULL DEFAULT '',
    realizado INTEGER NOT NULL DEFAULT 0,
    realizado_em TEXT,
    criado_em TEXT NOT NULL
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
    marcado_em TEXT NOT NULL
)""")
_TABELA_LISTAS = """
CREATE TABLE desejos_listas (
    id TEXT PRIMARY KEY,
    nome TEXT NOT NULL,
    icone TEXT NOT NULL,
    cor TEXT NOT NULL,
    tipo TEXT NOT NULL,
    dono TEXT,
    escondida_de TEXT,
    fixada INTEGER NOT NULL DEFAULT 0,
    arquivada INTEGER NOT NULL DEFAULT 0,
    ordem INTEGER NOT NULL,
    criada_em TEXT NOT NULL
)"""
_CAMPOS_LISTA = ("id", "nome", "icone", "cor", "tipo", "dono", "escondida_de", "fixada", "arquivada", "ordem",
                 "criada_em")
_LEITURA_LISTAS = f"SELECT {', '.join(_CAMPOS_LISTA)} FROM desejos_listas"  # noqa: S608 -- fixed column names
# A wish and its mark come in one statement: between two, a change of owner and a new mark could
# show the mark to the new owner (df-8x0m.23.23.3).
_LEITURA = ("SELECT d.id, d.titulo, d.de_quem, d.adicionado_por, d.realizado, d.realizado_em, d.criado_em, p.quem "
            "FROM desejos_desejos d LEFT JOIN desejos_presentes p ON p.desejo_id = d.id")


@dataclass(frozen=True)
class Casa:
    """The people of the house, as the caller hands them."""
    nomes: Mapping[str, str]       # id -> name, of everyone
    com_modulo: Collection[str]    # the ids of who has the module ``desejos``


class Invalido(ValueError):
    """A title, note, owner or list field that cannot be kept, or a list that cannot be deleted."""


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


def _agora() -> str:
    return datetime.now(UTC).isoformat()


def _tabelas(conn: sqlite3.Connection, casa: Casa) -> None:
    """The tables, created on first use, and the lists migrated when they are not yet or a wish has
    no list. Called before any transaction of the caller: the migration takes its own."""
    for comando in _TABELAS:
        conn.execute(comando)
    if not _com_listas(conn) or _sem_lista(conn):
        _migrar(conn, casa)


def _com_listas(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'desejos_listas'").fetchone() is not None


def _sem_lista(conn: sqlite3.Connection) -> bool:
    """Whether a wish has no list: written by the code from before the lists after they were made
    (a deploy undone and done again)."""
    return conn.execute("SELECT 1 FROM desejos_desejos WHERE lista_id IS NULL LIMIT 1").fetchone() is not None


def _migrar(conn: sqlite3.Connection, casa: Casa) -> None:
    """The three parts become three 'desejos' lists named 'Desejos': one per person of the house, in
    the order of <casa>, then one of both. Then every wish with no list goes to the list of its owner,
    made for an owner no longer of the house too, so no wish is left without one. One write
    transaction, checked again inside it: two first uses at once migrate once, and a failure leaves
    the database as it was."""
    with _escrita(conn):
        if not _com_listas(conn):
            conn.execute(_TABELA_LISTAS)
            conn.execute("ALTER TABLE desejos_desejos ADD COLUMN lista_id TEXT")
            for dono in [*casa.nomes, None]:
                _lista_de(conn, dono)
        donos = conn.execute("SELECT DISTINCT de_quem FROM desejos_desejos WHERE lista_id IS NULL ORDER BY de_quem").fetchall()
        for (dono,) in donos:
            conn.execute("UPDATE desejos_desejos SET lista_id = ? WHERE lista_id IS NULL AND de_quem IS ?",
                         (_lista_de(conn, dono), dono))


def _inserir_lista(conn: sqlite3.Connection, lista: Mapping[str, object]) -> str:
    """A new list with the columns of <lista>, at the end of the order; its id."""
    id_ = uuid.uuid4().hex
    conn.execute(f"INSERT INTO desejos_listas (id, {', '.join(lista)}, ordem, criada_em) "  # noqa: S608 -- the keys are the rules' own column names
                 f"SELECT ?, {', '.join('?' * len(lista))}, COALESCE(MAX(ordem) + 1, 0), ? FROM desejos_listas",
                 (id_, *lista.values(), _agora()))
    return id_


def _lista_de(conn: sqlite3.Connection, dono: str | None) -> str:
    """The 'desejos' list of <dono> that a wish written by ``de_quem`` goes to: the first in the order
    that is neither archived nor hidden from anyone (the owner of a wish of both must keep seeing it),
    or a new one named 'Desejos' when that owner has none (on migrating, or after it was deleted)."""
    linha = conn.execute("SELECT id FROM desejos_listas WHERE tipo = 'desejos' AND dono IS ? AND NOT arquivada "
                         "AND escondida_de IS NULL ORDER BY ordem, rowid", (dono,)).fetchone()
    if linha is not None:
        return linha[0]
    return _inserir_lista(conn, {"nome": "Desejos", "icone": ICONE_DAS_MIGRADAS, "cor": COR_DAS_MIGRADAS,
                                 "tipo": "desejos", "dono": dono})


def _proibido(caractere: str) -> bool:
    """Control characters (tab, line break, NUL...) and line or paragraph separators. Format,
    private and unassigned characters pass: an emoji joined by U+200D, a soft hyphen or an emoji
    newer than Python's table are what a phone keyboard types."""
    return unicodedata.category(caractere) in ("Cc", "Zl", "Zp")


def _texto(texto: object, limite: int, o_que: str) -> str:
    """<texto> without the spaces at its ends; Invalido when empty, longer than <limite> or with a
    control character."""
    if not isinstance(texto, str):
        raise Invalido(f"{o_que} tem de ser um texto")
    texto = texto.strip()
    if not texto:
        raise Invalido(f"{o_que} não pode ser vazio")
    if len(texto) > limite:
        raise Invalido(f"{o_que} passa de {limite} caracteres")
    if any(_proibido(c) for c in texto):
        raise Invalido(f"{o_que} não pode ter tab, quebra de linha nem outro caractere de controle")
    return texto


def _titulo(titulo: object) -> str:
    return _texto(titulo, LIMITE_TITULO, "o título")


def _anotacao(texto: object) -> str:
    return _texto(texto, LIMITE_ANOTACAO, "a anotação")


def _dono(de_quem: object, pessoas: Collection[str], campo: str = "de_quem") -> str | None:
    """The id of a person of the house, or None (empty also) for both; Invalido for anyone else."""
    if de_quem is None or (isinstance(de_quem, str) and not de_quem.strip()):
        return None
    if not isinstance(de_quem, str) or de_quem.strip() not in pessoas:
        raise Invalido(f"{campo} não é uma pessoa da casa")
    return de_quem.strip()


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
    """The one place a wish becomes what <eu> sees, from a row of ``_LEITURA``. The owner always gets
    ``presente: None``, whatever the mark; a wish of both has no mark. Anyone else gets who will give
    it and whether it is <eu>, or None when nobody who still has the module marked it."""
    id_, titulo, de_quem, adicionado_por, realizado, realizado_em, criado_em, quem_da = linha
    sem_presente = de_quem is None or de_quem == eu or quem_da not in casa.com_modulo
    return {"id": id_, "titulo": titulo, "de_quem": de_quem, "adicionado_por": adicionado_por,
            "realizado": bool(realizado), "realizado_em": realizado_em, "criado_em": criado_em,
            "anotacoes": _anotacoes(conn, id_),
            "presente": None if sem_presente else {"de": casa.nomes.get(quem_da, ""), "meu": quem_da == eu}}


def _um(conn: sqlite3.Connection, id_: str, eu: str, casa: Casa) -> dict:
    linha = conn.execute(f"{_LEITURA} WHERE d.id = ?", (id_,)).fetchone()
    if linha is None:
        raise Ausente(id_)
    return _vista(conn, linha, eu, casa)


def listar(conn: sqlite3.Connection, eu: str, casa: Casa) -> list[dict]:
    """Every wish as <eu> sees it: the ones not fulfilled first, newest on top, then the fulfilled
    ones, most recently fulfilled on top; each with its notes in the order they were written. The
    order never looks at the marks."""
    _tabelas(conn, casa)
    linhas = conn.execute(
        f"{_LEITURA} "
        "ORDER BY d.realizado, CASE WHEN d.realizado THEN d.realizado_em ELSE d.criado_em END DESC, d.rowid DESC"
    ).fetchall()
    return [_vista(conn, linha, eu, casa) for linha in linhas]


def _inserir_anotacoes(conn: sqlite3.Connection, desejo_id: str, textos: Iterable[str]) -> None:
    for texto in textos:
        conn.execute("INSERT INTO desejos_anotacoes (id, desejo_id, texto, criada_em) VALUES (?, ?, ?, ?)",
                     (uuid.uuid4().hex, desejo_id, texto, _agora()))


def adicionar(conn: sqlite3.Connection, pedido: Mapping[str, object], eu: str, casa: Casa) -> dict:
    """A new wish, not fulfilled, added by <eu>, from <pedido>: ``titulo``, ``de_quem`` (one of the
    ids of <casa.nomes>, or None for both) and, optionally, ``anotacoes`` (texts, kept in that order).
    Titles and notes lose the spaces at their ends."""
    titulo, dono = _titulo(pedido.get("titulo")), _dono(pedido.get("de_quem"), casa.nomes)
    anotacoes = pedido.get("anotacoes") or []
    if not isinstance(anotacoes, list):
        raise Invalido("anotacoes tem de ser uma lista de textos")
    if len(anotacoes) > LIMITE_ANOTACOES:
        raise Invalido(f"um desejo tem no máximo {LIMITE_ANOTACOES} anotações")
    textos = [_anotacao(texto) for texto in anotacoes]
    id_ = uuid.uuid4().hex
    _tabelas(conn, casa)
    with _escrita(conn):
        conn.execute("INSERT INTO desejos_desejos (id, titulo, de_quem, adicionado_por, criado_em, lista_id) "
                     "VALUES (?, ?, ?, ?, ?, ?)", (id_, titulo, dono, casa.nomes.get(eu, ""), _agora(), _lista_de(conn, dono)))
        _inserir_anotacoes(conn, id_, textos)
    return _um(conn, id_, eu, casa)


def editar(conn: sqlite3.Connection, id_: str, mudancas: Mapping[str, object], eu: str,
           casa: Casa) -> dict:
    """Change what <mudancas> gives of a wish: ``titulo``, ``de_quem`` (moving it to another part)
    or ``realizado``. Fulfilling keeps the time (the first one, when it already was); undoing clears it.
    Moving it to another owner deletes its mark (the one who would give it may be the new owner) and
    puts it on a 'desejos' list of the new owner."""
    desconhecidos = sorted(set(mudancas) - {"titulo", "de_quem", "realizado"})
    if desconhecidos:
        raise Invalido(f"campo desconhecido: {', '.join(desconhecidos)}")
    validos: dict[str, object] = {}
    if "titulo" in mudancas:
        validos["titulo"] = _titulo(mudancas["titulo"])
    if "de_quem" in mudancas:
        validos["de_quem"] = _dono(mudancas["de_quem"], casa.nomes)
    if "realizado" in mudancas:
        if not isinstance(mudancas["realizado"], bool):
            raise Invalido("realizado tem de ser verdadeiro ou falso")
        validos["realizado"] = int(mudancas["realizado"])
    _tabelas(conn, casa)
    with _escrita(conn):
        if conn.execute("SELECT 1 FROM desejos_desejos WHERE id = ?", (id_,)).fetchone() is None:
            raise Ausente(id_)
        if "de_quem" in validos:
            conn.execute("DELETE FROM desejos_presentes WHERE desejo_id = ? AND EXISTS "
                         "(SELECT 1 FROM desejos_desejos WHERE id = ? AND de_quem IS NOT ?)",
                         (id_, id_, validos["de_quem"]))
            conn.execute("UPDATE desejos_desejos SET lista_id = ? WHERE id = ? AND de_quem IS NOT ?",
                         (_lista_de(conn, validos["de_quem"]), id_, validos["de_quem"]))
        for coluna, valor in validos.items():   # the column names come from the keys above, never from outside
            conn.execute(f"UPDATE desejos_desejos SET {coluna} = ? WHERE id = ?", (valor, id_))  # noqa: S608 -- a fixed column name
        if "realizado" in validos:
            conn.execute("UPDATE desejos_desejos SET realizado_em = CASE WHEN realizado "
                         "THEN COALESCE(realizado_em, ?) END WHERE id = ?", (_agora(), id_))
    return _um(conn, id_, eu, casa)


def apagar(conn: sqlite3.Connection, id_: str, casa: Casa) -> None:
    """Delete a wish, its notes and its mark."""
    _tabelas(conn, casa)
    with conn:
        cursor = conn.execute("DELETE FROM desejos_desejos WHERE id = ?", (id_,))
        conn.execute("DELETE FROM desejos_anotacoes WHERE desejo_id = ?", (id_,))
        conn.execute("DELETE FROM desejos_presentes WHERE desejo_id = ?", (id_,))
    if cursor.rowcount == 0:
        raise Ausente(id_)


def anotar(conn: sqlite3.Connection, id_: str, texto: str, eu: str, casa: Casa) -> dict:
    """Add a note at the end of a wish; answers the wish. The count and the insert are one write
    transaction, so two notes at once cannot pass the limit together."""
    texto = _anotacao(texto)
    _tabelas(conn, casa)
    with _escrita(conn):
        if conn.execute("SELECT 1 FROM desejos_desejos WHERE id = ?", (id_,)).fetchone() is None:
            raise Ausente(id_)
        (quantas,) = conn.execute("SELECT COUNT(*) FROM desejos_anotacoes WHERE desejo_id = ?", (id_,)).fetchone()
        if quantas >= LIMITE_ANOTACOES:
            raise Invalido(f"um desejo tem no máximo {LIMITE_ANOTACOES} anotações")
        _inserir_anotacoes(conn, id_, [texto])
    return _um(conn, id_, eu, casa)


def desanotar(conn: sqlite3.Connection, id_: str, anotacao_id: str, casa: Casa) -> None:
    """Delete one note of a wish; Ausente when that wish has no such note."""
    _tabelas(conn, casa)
    with conn:
        cursor = conn.execute("DELETE FROM desejos_anotacoes WHERE id = ? AND desejo_id = ?", (anotacao_id, id_))
    if cursor.rowcount == 0:
        raise Ausente(anotacao_id)


def _marcavel(conn: sqlite3.Connection, id_: str, eu: str) -> None:
    """Ausente when there is no such wish; Invalido when it is <eu>'s own or both's. Asked before the
    mark is read, so what the owner gets never depends on it."""
    linha = conn.execute("SELECT de_quem FROM desejos_desejos WHERE id = ?", (id_,)).fetchone()
    if linha is None:
        raise Ausente(id_)
    if linha[0] is None:
        raise Invalido("um desejo dos dois não tem presente-surpresa")
    if linha[0] == eu:
        raise Invalido("o desejo é seu: o presente-surpresa é de quem vai dar")


def marcar(conn: sqlite3.Connection, id_: str, eu: str, casa: Casa) -> dict:
    """<eu> will give the wish of another person; answers the wish. Marking again is no change;
    DeOutraPessoa when someone else who still has the module already marked it; the mark of someone
    who lost the module is replaced."""
    _tabelas(conn, casa)
    with _escrita(conn):
        _marcavel(conn, id_, eu)
        marca = conn.execute("SELECT quem FROM desejos_presentes WHERE desejo_id = ?", (id_,)).fetchone()
        if marca is None or marca[0] not in casa.com_modulo:
            conn.execute("INSERT OR REPLACE INTO desejos_presentes (desejo_id, quem, marcado_em) VALUES (?, ?, ?)",
                         (id_, eu, _agora()))
        elif marca[0] != eu:
            raise DeOutraPessoa("outra pessoa já vai dar este desejo")
    return _um(conn, id_, eu, casa)


def desmarcar(conn: sqlite3.Connection, id_: str, eu: str, casa: Casa) -> None:
    """<eu> will not give it after all. Unmarking a wish with no mark, or with the mark of someone who
    lost the module, is no change; DeOutraPessoa when the mark is of someone else who still has it."""
    _tabelas(conn, casa)
    with _escrita(conn):
        _marcavel(conn, id_, eu)
        cursor = conn.execute("DELETE FROM desejos_presentes WHERE desejo_id = ? AND quem = ?", (id_, eu))
        marca = conn.execute("SELECT quem FROM desejos_presentes WHERE desejo_id = ?", (id_,)).fetchone()
        if cursor.rowcount == 0 and marca is not None and marca[0] in casa.com_modulo:
            raise DeOutraPessoa("só quem marcou desmarca")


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


# What a list may change, each with its check; the type and the owner are fixed at creation.
_EDITAVEIS: dict[str, Callable[[object], object]] = {
    "nome": lambda nome: _texto(nome, LIMITE_NOME, "o nome"),
    "icone": lambda icone: _texto(icone, LIMITE_ICONE, "o ícone"),
    "cor": _cor,
    "fixada": lambda fixada: _marca(fixada, "fixada"),
    "arquivada": lambda arquivada: _marca(arquivada, "arquivada"),
    "ordem": _ordem,
}
_NA_CRIACAO = ("nome", "icone", "cor", "fixada", "arquivada")   # a new list goes at the end of the order


def _escondida(escondida_de: object, dono: str | None, casa: Casa) -> str | None:
    """A person of the house other than the owner, or None; the list is kept but not yet hidden
    (df-q0f5n.3)."""
    pessoa = _dono(escondida_de, casa.nomes, "escondida_de")
    if pessoa is not None and pessoa == dono:
        raise Invalido("uma lista não se esconde do próprio dono")
    return pessoa


def _vista_lista(linha: tuple) -> dict:
    lista = dict(zip(_CAMPOS_LISTA, linha, strict=True))
    return lista | {"fixada": bool(lista["fixada"]), "arquivada": bool(lista["arquivada"])}


def _uma_lista(conn: sqlite3.Connection, id_: str) -> dict:
    linha = conn.execute(f"{_LEITURA_LISTAS} WHERE id = ?", (id_,)).fetchone()
    if linha is None:
        raise Ausente(id_)
    return _vista_lista(linha)


def listar_listas(conn: sqlite3.Connection, casa: Casa) -> list[dict]:
    """Every list, in its order (the oldest first among equal ones)."""
    _tabelas(conn, casa)
    return [_vista_lista(linha) for linha in conn.execute(f"{_LEITURA_LISTAS} ORDER BY ordem, criada_em, rowid")]


def criar_lista(conn: sqlite3.Connection, pedido: Mapping[str, object], casa: Casa) -> dict:
    """A new list at the end of the order, from <pedido>: ``nome``, ``icone``, ``cor`` (#rrggbb),
    ``tipo`` ('desejos' or 'simples', fixed from then on), ``dono`` (an id of <casa.nomes>, or None for
    both) and, optionally, ``escondida_de`` (another person of the house), ``fixada`` and ``arquivada``."""
    desconhecidos = sorted(set(pedido) - {*_NA_CRIACAO, "tipo", "dono", "escondida_de"})
    if desconhecidos:
        raise Invalido(f"campo desconhecido: {', '.join(desconhecidos)}")
    if pedido.get("tipo") not in TIPOS:
        raise Invalido("o tipo tem de ser desejos ou simples")
    pedido = {"fixada": False, "arquivada": False} | dict(pedido)
    dono = _dono(pedido.get("dono"), casa.nomes, "dono")
    lista = {campo: _EDITAVEIS[campo](pedido.get(campo)) for campo in _NA_CRIACAO}
    lista |= {"tipo": pedido["tipo"], "dono": dono, "escondida_de": _escondida(pedido.get("escondida_de"), dono, casa)}
    _tabelas(conn, casa)
    with _escrita(conn):
        id_ = _inserir_lista(conn, lista)
    return _uma_lista(conn, id_)


def editar_lista(conn: sqlite3.Connection, id_: str, mudancas: Mapping[str, object], casa: Casa) -> dict:
    """Change what <mudancas> gives of a list: ``escondida_de`` or any of ``_EDITAVEIS``."""
    desconhecidos = sorted(set(mudancas) - {*_EDITAVEIS, "escondida_de"})
    if desconhecidos:
        raise Invalido(f"campo desconhecido ou que não muda: {', '.join(desconhecidos)}")
    validos = {campo: valida(mudancas[campo]) for campo, valida in _EDITAVEIS.items() if campo in mudancas}
    _tabelas(conn, casa)
    with _escrita(conn):
        linha = conn.execute("SELECT dono FROM desejos_listas WHERE id = ?", (id_,)).fetchone()
        if linha is None:
            raise Ausente(id_)
        if "escondida_de" in mudancas:
            validos["escondida_de"] = _escondida(mudancas["escondida_de"], linha[0], casa)
        for coluna, valor in validos.items():   # the column names come from the keys above, never from outside
            conn.execute(f"UPDATE desejos_listas SET {coluna} = ? WHERE id = ?", (valor, id_))  # noqa: S608 -- a fixed column name
    return _uma_lista(conn, id_)


def apagar_lista(conn: sqlite3.Connection, id_: str, casa: Casa) -> None:
    """Delete an empty list; Invalido while a wish is in it, fulfilled or not."""
    _tabelas(conn, casa)
    with _escrita(conn):
        if conn.execute("SELECT 1 FROM desejos_listas WHERE id = ?", (id_,)).fetchone() is None:
            raise Ausente(id_)
        if conn.execute("SELECT 1 FROM desejos_desejos WHERE lista_id = ?", (id_,)).fetchone() is not None:
            raise Invalido("a lista tem itens: só uma lista vazia se apaga")
        conn.execute("DELETE FROM desejos_listas WHERE id = ?", (id_,))
