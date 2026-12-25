"""The rules of the calendar's items (docs/architecture-v2/calendar.md): validate, save, change, delete, mark as done and read
them, in the tables ``calendario_itens`` and ``calendario_feitos`` of the app database, created on first use. No FastAPI
here: the routes only translate. Every write is a change that is applied once and can be undone (``operacoes``).

An item is one record with a type: a compromisso takes up time (from an hour to another, which may be of a later
day, or whole days with no hours), an afazer is something to do (a day, a period or no date) and a lembrete
only informs (a day or a period). It belongs to a person (``dono``, an id) or, with None, to both. The module
never reads the people itself: the caller hands it the person calling (``eu``) and who has the module.

A hidden item (``escondido_por``) exists only for who hid it: every read goes through ``_VISIVEIS``, which
takes the person asking as its first parameter, and every write to a saved item finds it there first (``_achar``).
The one read outside it is the check of a new item's id (``criar``), which answers the same whoever has the id."""
import hashlib
import json
import re
import sqlite3
from collections.abc import Collection, Mapping
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from ninho.calendario import etiquetas, operacoes
from ninho.calendario.operacoes import Conflito, NaoExiste, Operacao
from ninho.servidor import campos
from ninho.servidor.campos import Invalido

TIPOS = ("compromisso", "afazer", "lembrete")
LIMITE = 200        # characters of a title
LIMITE_DIAS = 42    # a month's grid: six weeks
FUSO = "America/Sao_Paulo"

# repeticao and id_externo wait for the beads that bring repetition and Google.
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
)""", etiquetas.TABELA, operacoes.TABELA)
_APAGAR = "apagar"   # what the change that deletes an item asked for
_CAMPOS = ("id", "tipo", "titulo", "de", "ate", "inicio", "fim", "dono", "etiqueta_id", "escondido_por")
_COLUNAS = ", ".join(_CAMPOS)
# The items <eu> sees; one whose tag was deleted has none.
_VISIVEIS = """(SELECT i.rowid, i.criado_em, i.id, tipo, titulo, de, ate, inicio, fim, dono, e.id AS etiqueta_id, escondido_por
    FROM calendario_itens i LEFT JOIN calendario_etiquetas e ON e.id = etiqueta_id
    WHERE escondido_por IS NULL OR escondido_por = ?)"""
_SEM_DATA = ""   # the occurrence of an afazer with no date, in the tables: a mark hangs on a day, and it has none
_COM_FEITO = f"{_VISIVEIS} LEFT JOIN calendario_feitos ON item_id = id AND ocorrencia = coalesce(de, '{_SEM_DATA}')"   # with the mark of when each was done
# Reminders, to-dos, then the compromissos: whole days first (without hours the text is NULL, which sorts before
# any other), then by when each starts, so one that began on an earlier day comes before those of the day.
_ORDEM = "CASE tipo WHEN 'lembrete' THEN 0 WHEN 'afazer' THEN 1 ELSE 2 END, de || inicio, ate || fim, criado_em, rowid"


def _agora() -> datetime:
    return datetime.now(UTC)


def _dia_da_casa(instante: datetime) -> str:
    return instante.astimezone(ZoneInfo(FUSO)).date().isoformat()


def hoje() -> str:
    """What day today is in the house, whatever the clock of the server or of the phone says."""
    return _dia_da_casa(_agora())


def _comeco(dia: date) -> str:
    """The instant <dia> begins in the house, as ``feito_em`` is saved."""
    return datetime.combine(dia, time(), ZoneInfo(FUSO)).astimezone(UTC).isoformat()


def _tabelas(conn: sqlite3.Connection) -> None:
    for comando in _TABELAS:
        conn.execute(comando)


def _tipo(valor: object) -> str:
    if valor not in TIPOS:
        raise Invalido(f"tipo tem de ser {', '.join(TIPOS[:-1])} ou {TIPOS[-1]}")
    return str(valor)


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


def _valido(pedido: Mapping[str, object], eu: str, com_modulo: Collection[str]) -> dict:
    """The columns (``_CAMPOS``) but the id of the item <pedido> describes. Without ``dono`` it is of <eu>."""
    tipo = _tipo(pedido.get("tipo"))
    titulo = campos.texto(pedido.get("titulo"), LIMITE, "o título")
    de, ate = _dias(pedido, tipo)
    inicio, fim = _horas(pedido, tipo, de, ate)
    dono = pedido.get("dono", eu)
    if dono is not None and dono not in com_modulo:
        raise Invalido("dono tem de ser uma pessoa da casa que tem o calendário, ou nulo (dos dois)")
    escondido = pedido.get("escondido", False)
    if escondido and dono != eu:
        raise Invalido("só se esconde um item que é só seu")
    return {"tipo": tipo, "titulo": titulo, "de": de, "ate": ate, "inicio": inicio,
            "fim": fim, "dono": dono, "etiqueta_id": pedido.get("etiqueta_id"), "escondido_por": eu if escondido else None}


def _conferir_etiqueta(conn: sqlite3.Connection, etiqueta_id: str | None) -> None:
    """A new or changed item has no tag or one that is there now: the other person may have just deleted it."""
    if etiqueta_id is not None and not conn.execute("SELECT 1 FROM calendario_etiquetas WHERE id = ?", (etiqueta_id,)).fetchone():
        raise Invalido("essa etiqueta não existe mais")


def _vista(item: Mapping[str, object]) -> dict:
    """An item as the person who sees it gets it: hidden only ever means hidden by themselves."""
    return {campo: item[campo] for campo in _CAMPOS if campo != "escondido_por"} | {"escondido": item["escondido_por"] is not None}


def _ultimo_dia(item: Mapping[str, str]) -> str:
    """The last day <item> is on: the one before ``ate`` when it ends at 00:00, as that day begins."""
    if item["fim"] != "00:00":
        return item["ate"]
    return (date.fromisoformat(item["ate"]) - timedelta(days=1)).isoformat()


def _achar(conn: sqlite3.Connection, item_id: str, eu: str) -> dict:
    """The columns of an item <eu> sees; NaoExiste, the same for one that is not there and one hidden from <eu>."""
    linha = conn.execute(f"SELECT {_COLUNAS} FROM {_VISIVEIS} WHERE id = ?", (eu, item_id)).fetchone()  # noqa: S608 -- constants
    if linha is None:
        raise NaoExiste("esse item não existe")
    return dict(zip(_CAMPOS, linha, strict=True))


def criar(conn: sqlite3.Connection, pedido: Mapping[str, object], eu: str, com_modulo: Collection[str]) -> dict:
    """A new item from <pedido>: ``tipo``, ``titulo`` and, optionally, ``id`` (made on the phone), ``de``, ``ate``,
    ``inicio``, ``fim``, ``dono``, ``etiqueta_id`` and ``escondido``. Its id is also the ``op_id`` of the creation: sent again, the same item
    is the one already saved, as it is now; an id another item has is Conflito."""
    item = {"id": operacoes.id_valido(pedido.get("id"))} | _valido(pedido, eu, com_modulo)
    op = Operacao(eu, item["id"], item["id"], f"criar {json.dumps(item)}")
    _tabelas(conn)
    with operacoes.escrita(conn):
        if not operacoes.ja_aplicada(conn, op):
            if conn.execute("SELECT 1 FROM calendario_itens WHERE id = ?", (item["id"],)).fetchone():
                raise Conflito("já há outro item com esse id")
            _conferir_etiqueta(conn, item["etiqueta_id"])
            agora = _agora()
            operacoes.aplicar(conn, op, agora, lambda: conn.execute(
                f"INSERT INTO calendario_itens ({_COLUNAS}, criado_em) VALUES ({'?, ' * len(_CAMPOS)}?)",  # noqa: S608 -- the columns are a constant
                (*item.values(), agora.isoformat())))
        return _vista(_achar(conn, item["id"], eu)) | {"op_id": op.op_id}


def mudar(conn: sqlite3.Connection, item_id: str, pedido: Mapping[str, object], eu: str, com_modulo: Collection[str]) -> dict:
    """The item with what <pedido> says in place of what it had: any field of a new one but the id; ``de`` alone is only that
    day; ``op_id`` is optional. One already done keeps its type and days, else Conflito: the mark hangs on them, and the
    other person may have just made it."""
    novos = {campo: valor for campo, valor in pedido.items() if campo != "op_id"}
    if not novos:
        raise Invalido("falta dizer o que muda")
    op = Operacao(eu, operacoes.id_valido(pedido.get("op_id"), "op_id"), item_id, f"mudar {json.dumps(novos, sort_keys=True)}")
    _tabelas(conn)
    with operacoes.escrita(conn):
        item = _achar(conn, item_id, eu)
        if not operacoes.ja_aplicada(conn, op):
            so_o_dia = {"ate": None} if "de" in novos else {}
            # Whose it already is stays valid, also when that person no longer has the module.
            mudado = _valido(_vista(item) | so_o_dia | novos, eu, {*com_modulo, item["dono"]})
            if "etiqueta_id" in novos:
                _conferir_etiqueta(conn, mudado["etiqueta_id"])
            else:
                del mudado["etiqueta_id"]  # a deleted one reads as none: written, undoing its deletion would not give it back
            if any(mudado[campo] != item[campo] for campo in ("tipo", "de", "ate")) and conn.execute(
                    "SELECT 1 FROM calendario_feitos WHERE item_id = ? AND ocorrencia = ?", (item_id, item["de"] or _SEM_DATA)).fetchone():
                raise Conflito("o afazer já foi marcado como feito")
            operacoes.aplicar(conn, op, _agora(), lambda: conn.execute(
                f"UPDATE calendario_itens SET {', '.join(f'{campo} = ?' for campo in mudado)} WHERE id = ?",  # noqa: S608 -- the columns of _valido
                (*mudado.values(), item_id)))
        return _vista(_achar(conn, item_id, eu)) | {"op_id": op.op_id}


def apagar(conn: sqlite3.Connection, item_id: str, pedido: Mapping[str, object], eu: str) -> dict:
    """The item is gone, with its done marks; ``op_id`` is optional. Sent again, it finds no item and answers the same."""
    op = Operacao(eu, operacoes.id_valido(pedido.get("op_id"), "op_id"), item_id, _APAGAR)
    _tabelas(conn)
    with operacoes.escrita(conn):
        if not operacoes.ja_aplicada(conn, op):
            _achar(conn, item_id, eu)

            def tirar() -> None:
                conn.execute("DELETE FROM calendario_itens WHERE id = ?", (item_id,))
                conn.execute("DELETE FROM calendario_feitos WHERE item_id = ?", (item_id,))
            operacoes.aplicar(conn, op, _agora(), tirar)
        return {"op_id": op.op_id}


def _conferir_marca(item: Mapping[str, object], ocorrencia: str) -> None:
    """A done mark is only for an afazer and the day it has, or for none when it has none: elsewhere it would show nowhere, until
    the item came back to it."""
    if item["tipo"] != "afazer":
        raise Conflito("o item não é mais um afazer")
    if (item["de"] or _SEM_DATA) != ocorrencia:
        raise Conflito("o afazer mudou de dia")


def marcar(conn: sqlite3.Connection, item_id: str, pedido: Mapping[str, object], feito: bool, eu: str) -> dict:
    """Marks the ``ocorrencia`` of an afazer (its first day, None without a date) as done, or takes the mark away; ``op_id`` is optional. One
    already as asked stays as it is, with who marked it first, and ``mudou`` is false: there is nothing to undo."""
    ocorrencia = pedido.get("ocorrencia")
    dia = _SEM_DATA if ocorrencia is None else _dia(ocorrencia, "ocorrencia").isoformat()
    op = Operacao(eu, operacoes.id_valido(pedido.get("op_id"), "op_id"), item_id, f"{'marcar' if feito else 'desmarcar'} {dia}", dia)
    _tabelas(conn)
    with operacoes.escrita(conn):
        item = _achar(conn, item_id, eu)
        if item["tipo"] != "afazer":
            raise Invalido("só um afazer se marca como feito")
        if not operacoes.ja_aplicada(conn, op):
            _conferir_marca(item, dia)
            agora = _agora()
            comando = ("INSERT INTO calendario_feitos (item_id, ocorrencia, feito_em, feito_por) VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING",
                       (item_id, dia, agora.isoformat(), eu))
            if not feito:
                comando = ("DELETE FROM calendario_feitos WHERE item_id = ? AND ocorrencia = ?", (item_id, dia))
            operacoes.aplicar(conn, op, agora, lambda: conn.execute(*comando))
        return {"op_id": op.op_id, "mudou": operacoes.mudou(conn, op)}


def desfazer(conn: sqlite3.Connection, op_id: str, eu: str) -> dict:
    """What the change <op_id> of <eu> replaced is back as it was, once however many times it is asked. Conflito when
    someone changed the same rows since, and nothing is touched; NaoExiste when <eu> no longer sees the item."""
    op_id = operacoes.id_valido(op_id, "op_id")
    _tabelas(conn)
    with operacoes.escrita(conn):
        op = operacoes.por_desfazer(conn, eu, op_id)
        if op is not None:
            if op.pedido != _APAGAR and not op.de_etiqueta:   # what <eu> deleted is not there to be found, and a tag is no item
                item = _achar(conn, op.item_id, eu)
                if op.ocorrencia is not None:
                    _conferir_marca(item, op.ocorrencia)
            operacoes.desfazer(conn, op, _agora())
    return {"op_id": op_id}


def _na_tela(linha: tuple) -> tuple[dict, str | None]:
    """An item as a day shows it, from a row of ``_COM_FEITO``: with the day that names its occurrence and whether it is
    done; and the day of the house on which it was."""
    *colunas, feito_em = linha
    item = _vista(dict(zip(_CAMPOS, colunas, strict=True)))
    feito_no = feito_em and _dia_da_casa(datetime.fromisoformat(feito_em))
    return item | {"ocorrencia": item["de"], "feito": feito_em is not None}, feito_no


def _periodos(item: Mapping[str, str], feito_no: str | None) -> list[tuple[str, str]]:
    """From which day to which <item> shows. Done, it leaves the days still ahead: it stays on the day it was done (the first
    one, when that was before it) and, when it is of a single day, also on that one. One with no date is only on the day it was done."""
    if feito_no is None:
        return [(item["de"], _ultimo_dia(item))]
    if item["de"] is None:
        return [(feito_no, feito_no)]
    quando = max(feito_no, item["de"])
    return [(quando, quando)] + ([(item["de"], item["de"])] if item["de"] == item["ate"] else [])


def dias(conn: sqlite3.Connection, de: str, ate: str, eu: str) -> dict:
    """Each day from <de> to <ate> with the items <eu> sees on it, in order, and what day today is. An item of
    several days is on each one it touches, with the day that names its occurrence (``ocorrencia``). When today is one
    of the days, also the overdue ones (``atrasados``): the afazeres whose last day is before today and are not done."""
    primeiro, ultimo = _dia(de, "de"), _dia(ate, "ate")
    quantos = (ultimo - primeiro).days + 1
    if not 1 <= quantos <= LIMITE_DIAS:
        raise Invalido(f"o intervalo de de a ate tem de ter de 1 a {LIMITE_DIAS} dias")
    _tabelas(conn)
    linhas = conn.execute(f"SELECT {_COLUNAS}, feito_em FROM {_COM_FEITO} WHERE (de <= ? AND ate >= ?) OR feito_em >= ? ORDER BY {_ORDEM}",  # noqa: S608 -- constants
                          (eu, ate, de, _comeco(primeiro))).fetchall()
    com_periodos = [(item, _periodos(item, feito_no)) for item, feito_no in map(_na_tela, linhas)]
    do_intervalo = [(primeiro + timedelta(days=n)).isoformat() for n in range(quantos)]
    agora = hoje()
    resposta = {"hoje": agora,
                "dias": [{"dia": dia, "itens": [item for item, periodos in com_periodos if any(a <= dia <= b for a, b in periodos)]}
                         for dia in do_intervalo]}
    if de <= agora <= ate:
        atrasados = conn.execute(f"SELECT {_COLUNAS}, feito_em FROM {_COM_FEITO} WHERE tipo = 'afazer' AND ate < ? AND feito_em IS NULL"  # noqa: S608 -- constants
                                 " ORDER BY ate, criado_em, rowid", (eu, agora))
        resposta["atrasados"] = [_na_tela(linha)[0] for linha in atrasados]
    return resposta


def sem_data(conn: sqlite3.Connection, eu: str) -> dict:
    """The afazeres with no date that <eu> sees, the oldest first: the ones to do and those done today, which on another day
    are only on the one they were done. And what day today is."""
    _tabelas(conn)
    agora = hoje()
    linhas = conn.execute(f"SELECT {_COLUNAS}, feito_em FROM {_COM_FEITO} WHERE de IS NULL AND (feito_em IS NULL OR feito_em >= ?)"  # noqa: S608 -- constants
                          " ORDER BY criado_em, rowid", (eu, _comeco(date.fromisoformat(agora))))
    return {"hoje": agora, "itens": [_na_tela(linha)[0] for linha in linhas]}


def carimbo(conn: sqlite3.Connection, eu: str) -> str:
    """A short digest of every item <eu> sees, of what is done of them and of the tags: it changes with any change to them and never with
    an item hidden from <eu>, so an open screen asks for it and re-reads only when it changed. The rowid stays out: it
    counts the hidden items too."""
    _tabelas(conn)
    resumo = hashlib.blake2b(repr(etiquetas.todas(conn)).encode(), digest_size=8)
    for linha in conn.execute(f"SELECT {_COLUNAS}, criado_em, feito_em, feito_por FROM {_COM_FEITO} ORDER BY id", (eu,)):  # noqa: S608 -- constants
        resumo.update(repr(linha).encode())
    return resumo.hexdigest()
