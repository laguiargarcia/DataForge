"""The rules of the calendar's items (docs/architecture-v2/calendar.md): validate, save and read them, in the
tables ``calendario_itens`` and ``calendario_feitos`` of the app database, created on first use. No FastAPI
here: the routes only translate.

An item is one record with a type: a compromisso takes up time (from an hour to another, which may be of a later
day, or whole days with no hours), an afazer is something to do (a day, a period or no date) and a lembrete
only informs (a day or a period). It belongs to a person (``dono``, an id) or, with None, to both. The module
never reads the people itself: the caller hands it the person calling (``eu``) and who has the module.

A hidden item (``escondido_por``) exists only for who hid it: every read goes through ``_VISIVEIS``, which
takes the person asking as its first parameter. The one read outside it is the check of a new item's id
(``criar``), which answers the same whoever has the id."""
import hashlib
import re
import sqlite3
import unicodedata
import uuid
from collections.abc import Collection, Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from ninho.servidor.campos import Invalido

TIPOS = ("compromisso", "afazer", "lembrete")
LIMITE = 200        # characters of a title
LIMITE_DIAS = 42    # a month's grid: six weeks
FUSO = "America/Sao_Paulo"

# etiqueta_id, repeticao and id_externo wait for the beads that bring tags, repetition and Google.
_TABELAS = (f"""
CREATE TABLE IF NOT EXISTS calendario_itens (
    id TEXT PRIMARY KEY,
    tipo TEXT NOT NULL,
    titulo TEXT NOT NULL,
    de TEXT,
    ate TEXT,
    inicio TEXT,
    fim TEXT,
    fuso TEXT NOT NULL DEFAULT '{FUSO}',
    dono TEXT,
    escondido_por TEXT,
    etiqueta_id TEXT,
    repeticao TEXT,
    origem TEXT NOT NULL DEFAULT 'app',
    id_externo TEXT,
    criado_em TEXT NOT NULL
)""", """
CREATE TABLE IF NOT EXISTS calendario_feitos (
    item_id TEXT NOT NULL,
    ocorrencia TEXT NOT NULL,
    feito_em TEXT NOT NULL,
    feito_por TEXT NOT NULL,
    PRIMARY KEY (item_id, ocorrencia)
)""")
_CAMPOS = ("id", "tipo", "titulo", "de", "ate", "inicio", "fim", "dono", "escondido_por")
_COLUNAS = ", ".join(_CAMPOS)
_VISIVEIS = "(SELECT rowid, * FROM calendario_itens WHERE escondido_por IS NULL OR escondido_por = ?)"   # the items <eu> sees
# Reminders, to-dos, then the compromissos: whole days first (without hours the text is NULL, which sorts before
# any other), then by when each starts, so one that began on an earlier day comes before those of the day.
_ORDEM = "CASE tipo WHEN 'lembrete' THEN 0 WHEN 'afazer' THEN 1 ELSE 2 END, de || inicio, ate || fim, criado_em, rowid"


class Repetido(ValueError):
    """Another item already has the id a new one came with."""


@contextmanager
def _escrita(conn: sqlite3.Connection) -> Iterator[None]:
    """One write transaction, taken before the first read: what is read inside it cannot change
    before the write (the same new item sent twice at once)."""
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        yield


def _agora() -> datetime:
    return datetime.now(UTC)


def hoje() -> str:
    """What day today is in the house, whatever the clock of the server or of the phone says."""
    return _agora().astimezone(ZoneInfo(FUSO)).date().isoformat()


def _tabelas(conn: sqlite3.Connection) -> None:
    for comando in _TABELAS:
        conn.execute(comando)


def _id(valor: object) -> str:
    """The id made on the phone (a UUID in 32 hex digits, as the server makes them), or a new one."""
    if valor is None:
        return uuid.uuid4().hex
    if not isinstance(valor, str) or not re.fullmatch(r"[0-9a-f]{32}", valor):
        raise Invalido("id tem de ser um UUID em 32 dígitos hexadecimais")
    return valor


def _tipo(valor: object) -> str:
    if valor not in TIPOS:
        raise Invalido(f"tipo tem de ser {', '.join(TIPOS[:-1])} ou {TIPOS[-1]}")
    return str(valor)


def _titulo(valor: object) -> str:
    """<valor> without the spaces at its ends; Invalido when empty, too long or with a line break or
    another character a title cannot hold (the joiner of an emoji stays)."""
    titulo = valor.strip() if isinstance(valor, str) else ""
    if not 0 < len(titulo) <= LIMITE or any(unicodedata.category(c) in ("Cc", "Cs", "Zl", "Zp") for c in titulo):
        raise Invalido(f"o título tem de ter de 1 a {LIMITE} caracteres, numa linha só")
    return titulo


def _dia(valor: object, campo: str) -> date:
    try:
        dia = date.fromisoformat(valor) if isinstance(valor, str) else None
    except ValueError:
        dia = None
    if dia is None or dia.isoformat() != valor:   # Python also reads 20261225 and 2026-W52-5
        raise Invalido(f"{campo} tem de ser um dia que existe, como 2026-12-25")
    return dia


def _hora(valor: object, campo: str) -> str:
    if not isinstance(valor, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", valor, re.ASCII):
        raise Invalido(f"{campo} tem de ser uma hora, como 09:30")
    return valor


def _dias(pedido: Mapping[str, object], tipo: str) -> tuple[str | None, str | None]:
    """The first and the last day of a new item: the same one when only ``de`` comes, none for an afazer
    without a date."""
    de, ate = pedido.get("de"), pedido.get("ate")
    if de is None:
        if ate is not None or tipo != "afazer":
            raise Invalido("falta o dia (de): só um afazer fica sem data")
        return None, None
    primeiro = _dia(de, "de")
    ultimo = primeiro if ate is None else _dia(ate, "ate")
    if ultimo < primeiro:
        raise Invalido("o último dia (ate) vem antes do primeiro (de)")
    return primeiro.isoformat(), ultimo.isoformat()


def _horas(pedido: Mapping[str, object], tipo: str, de: str | None, ate: str | None) -> tuple[str | None, str | None]:
    """The hour a compromisso starts on <de> and the one it ends on <ate>, or neither: whole days."""
    if pedido.get("inicio") is None and pedido.get("fim") is None:
        return None, None
    if tipo != "compromisso":
        raise Invalido("só um compromisso tem horas")
    if pedido.get("inicio") is None or pedido.get("fim") is None:
        raise Invalido("um compromisso tem as duas horas, inicio e fim, ou nenhuma (dia inteiro)")
    inicio, fim = _hora(pedido["inicio"], "inicio"), _hora(pedido["fim"], "fim")
    if (ate, fim) <= (de, inicio):
        raise Invalido("o fim tem de vir depois do inicio: se for em outro dia, diga qual (ate)")
    return inicio, fim


def _novo(pedido: Mapping[str, object], eu: str, com_modulo: Collection[str]) -> dict:
    """The columns (``_CAMPOS``) of the item <pedido> asks for. Without ``dono`` it is of who creates it."""
    tipo = _tipo(pedido.get("tipo"))
    titulo = _titulo(pedido.get("titulo"))
    de, ate = _dias(pedido, tipo)
    inicio, fim = _horas(pedido, tipo, de, ate)
    dono = pedido.get("dono", eu)
    if dono is not None and dono not in com_modulo:
        raise Invalido("dono tem de ser uma pessoa da casa que tem o calendário, ou nulo (dos dois)")
    escondido = pedido.get("escondido", False)
    if escondido and dono != eu:
        raise Invalido("só se esconde um item que é só seu")
    return {"id": _id(pedido.get("id")), "tipo": tipo, "titulo": titulo, "de": de, "ate": ate, "inicio": inicio,
            "fim": fim, "dono": dono, "escondido_por": eu if escondido else None}


def _vista(item: Mapping[str, object]) -> dict:
    """An item as the person who sees it gets it: hidden only ever means hidden by themselves."""
    return {campo: item[campo] for campo in _CAMPOS if campo != "escondido_por"} | {"escondido": item["escondido_por"] is not None}


def _ultimo_dia(item: Mapping[str, str]) -> str:
    """The last day <item> is on: the one before ``ate`` when it ends at 00:00, as that day begins."""
    if item["fim"] != "00:00":
        return item["ate"]
    return (date.fromisoformat(item["ate"]) - timedelta(days=1)).isoformat()


def criar(conn: sqlite3.Connection, pedido: Mapping[str, object], eu: str, com_modulo: Collection[str]) -> dict:
    """A new item from <pedido>: ``tipo``, ``titulo`` and, optionally, ``id`` (made on the phone), ``de``, ``ate``,
    ``inicio``, ``fim``, ``dono`` and ``escondido``. The same item sent again with its id is the one already
    saved, once; an id another item has is Repetido."""
    item = _novo(pedido, eu, com_modulo)
    _tabelas(conn)
    with _escrita(conn):
        salvo = conn.execute(f"SELECT {_COLUNAS} FROM calendario_itens WHERE id = ?", (item["id"],)).fetchone()  # noqa: S608 -- the columns are a constant
        if salvo is None:
            conn.execute(f"INSERT INTO calendario_itens ({_COLUNAS}, criado_em) VALUES ({'?, ' * len(_CAMPOS)}?)",  # noqa: S608 -- the columns are a constant
                         (*item.values(), _agora().isoformat()))
        elif salvo != tuple(item.values()):
            raise Repetido("já há outro item com esse id")
    return _vista(item)


def dias(conn: sqlite3.Connection, de: str, ate: str, eu: str) -> dict:
    """Each day from <de> to <ate> with the items <eu> sees on it, in order, and what day today is. An item of
    several days is on each one it touches, with the day that names its occurrence (``ocorrencia``)."""
    primeiro, ultimo = _dia(de, "de"), _dia(ate, "ate")
    quantos = (ultimo - primeiro).days + 1
    if not 1 <= quantos <= LIMITE_DIAS:
        raise Invalido(f"o intervalo de de a ate tem de ter de 1 a {LIMITE_DIAS} dias")
    _tabelas(conn)
    linhas = conn.execute(f"SELECT {_COLUNAS} FROM {_VISIVEIS} WHERE de <= ? AND ate >= ? ORDER BY {_ORDEM}",  # noqa: S608 -- constants
                          (eu, ate, de)).fetchall()
    itens = [_vista(dict(zip(_CAMPOS, linha, strict=True))) for linha in linhas]
    com_o_ultimo = [(item | {"ocorrencia": item["de"]}, _ultimo_dia(item)) for item in itens]
    do_intervalo = [(primeiro + timedelta(days=n)).isoformat() for n in range(quantos)]
    return {"hoje": hoje(),
            "dias": [{"dia": dia, "itens": [item for item, fica_ate in com_o_ultimo if item["de"] <= dia <= fica_ate]}
                     for dia in do_intervalo]}


def carimbo(conn: sqlite3.Connection, eu: str) -> str:
    """A short digest of every item <eu> sees: it changes with any change to them and never with an item
    hidden from <eu>, so an open screen asks for it and re-reads only when it changed. The rowid stays out: it
    counts the hidden items too."""
    _tabelas(conn)
    resumo = hashlib.blake2b(digest_size=8)
    for linha in conn.execute(f"SELECT {_COLUNAS}, criado_em FROM {_VISIVEIS} ORDER BY id", (eu,)):  # noqa: S608 -- constants
        resumo.update(repr(linha).encode())
    return resumo.hexdigest()
