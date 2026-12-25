"""The rules of the calendar's items (docs/architecture-v2/calendar.md): validate, save, change, delete, mark as done and read
them, in the tables ``calendario_itens`` and ``calendario_feitos`` of the app database, created on first use. No FastAPI
here: the routes only translate. Every write is a change that is applied once and can be undone (``operacoes``).

An item is one record with a type: a compromisso takes up time (from an hour to another, which may be of a later
day, or whole days with no hours), an afazer is something to do (a day, a period or no date) and a lembrete
only informs (a day or a period). One that repeats is a single record too, a series: ``repeticao`` gives the days of its
occurrences, each named by the day it starts, and ``calendario_excecoes`` the ones that left it. It belongs to a person (``dono``, an id) or, with None, to both. The module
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

from ninho.calendario import etiquetas, operacoes, repeticao
from ninho.calendario.operacoes import Conflito, NaoExiste, Operacao
from ninho.servidor import campos
from ninho.servidor.campos import Invalido

TIPOS = ("compromisso", "afazer", "lembrete")
LIMITE = 200        # characters of a title
LIMITE_DIAS = 42    # a month's grid: six weeks
FUSO = "America/Sao_Paulo"

# repeticao is the rule of a series (an RRULE) or, for one that comes back after it is done, after how many days ("3").
# id_externo waits for the bead that brings Google.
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
)""", """
CREATE TABLE IF NOT EXISTS calendario_excecoes (
    item_id TEXT NOT NULL,
    ocorrencia TEXT NOT NULL,
    PRIMARY KEY (item_id, ocorrencia)
)""", etiquetas.TABELA, operacoes.TABELA)
_ALCANCES = ("so", "proximos", "todos")   # how far a change to an occurrence of a series reaches
_DO_ALCANCE = ("alcance", "ocorrencia")
_DEPOIS_MAXIMO = 999   # days
_CAMPOS = ("id", "tipo", "titulo", "de", "ate", "inicio", "fim", "dono", "etiqueta_id", "escondido_por", "repeticao")
_COLUNAS = ", ".join(_CAMPOS)
# The items <eu> sees; one whose tag was deleted has none.
_VISIVEIS = """(SELECT i.rowid, i.criado_em, i.id, tipo, titulo, de, ate, inicio, fim, dono, e.id AS etiqueta_id, escondido_por, repeticao
    FROM calendario_itens i LEFT JOIN calendario_etiquetas e ON e.id = etiqueta_id
    WHERE escondido_por IS NULL OR escondido_por = ?)"""
_SEM_DATA = ""   # the occurrence of an afazer with no date, in the tables: a mark hangs on a day, and it has none
_COM_FEITO = f"{_VISIVEIS} LEFT JOIN calendario_feitos ON item_id = id AND ocorrencia = coalesce(de, '{_SEM_DATA}')"   # with the mark of when each was done
_COM_REGRA = "repeticao LIKE 'FREQ=%'"   # the series; what comes back after it is done has one day at a time, like the rest
_SEM_REGRA = "(repeticao IS NULL OR repeticao NOT LIKE 'FREQ=%')"
_LIDAS = (*_CAMPOS, "criado_em", "rowid", "ocorrencia", "feito_em")


def _ler(onde: str, de: str = _COM_FEITO) -> str:
    """The query of ``_lidos`` for the items that fit <onde>. Only for the constants below: what a person sends is a value of theirs."""
    return f"SELECT {', '.join(_LIDAS)} FROM {de} WHERE {onde} ORDER BY criado_em, rowid"  # noqa: S608 -- constants


_NOS_DIAS = _ler(f"((de <= ? AND ate >= ?) OR feito_em >= ?) AND {_SEM_REGRA}")
_SERIES = _ler(_COM_REGRA)
_VOLTAS = _ler(f"repeticao IS NOT NULL AND {_SEM_REGRA} AND ocorrencia <> '{_SEM_DATA}' AND feito_em >= ?",
               f"{_VISIVEIS} JOIN calendario_feitos ON item_id = id")
_ATRASADOS = _ler(f"tipo = 'afazer' AND ate < ? AND feito_em IS NULL AND {_SEM_REGRA}")
_SERIES_DE_AFAZER = _ler(f"tipo = 'afazer' AND {_COM_REGRA}")
_SEM_DIA = _ler("de IS NULL AND (feito_em IS NULL OR feito_em >= ?)")
_NO_DIA = ("lembrete", "afazer", "compromisso")   # the order of a day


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


def _entre(de: str, ate: str) -> int:
    return (date.fromisoformat(ate) - date.fromisoformat(de)).days


def _mais(dia: str, dias: int) -> str:
    return (date.fromisoformat(dia) + timedelta(days=dias)).isoformat()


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


def _repeticao(pedido: Mapping[str, object], tipo: str, de: str | None, ate: str | None) -> tuple[str | None, str | None, str | None]:
    """How the item repeats, as it is saved, and its first and last day: on a series they go to the first day its rule gives."""
    regra, depois = pedido.get("repete"), pedido.get("depois_de_feito")
    if regra is None and depois is None:
        return None, de, ate
    if regra is not None and depois is not None:
        raise Invalido("um item se repete por uma regra (repete) ou depois de feito (depois_de_feito), não pelos dois")
    if de is None or ate is None:
        raise Invalido("falta o dia (de): um afazer sem data não se repete")
    if _entre(de, ate) >= LIMITE_DIAS:
        raise Invalido(f"o que se repete dura até {LIMITE_DIAS} dias")
    if regra is None:
        if tipo != "afazer":
            raise Invalido("só um afazer se repete depois de feito")
        if not 1 <= depois <= _DEPOIS_MAXIMO:
            raise Invalido(f"depois_de_feito vai de 1 a {_DEPOIS_MAXIMO} dias")
        return str(depois), de, ate
    regra, primeiro = repeticao.valida(regra, date.fromisoformat(de))
    return regra, primeiro.isoformat(), _mais(ate, _entre(de, primeiro.isoformat()))


def _valido(pedido: Mapping[str, object], eu: str, com_modulo: Collection[str]) -> dict:
    """The columns (``_CAMPOS``) but the id of the item <pedido> describes. Without ``dono`` it is of <eu>."""
    tipo = _tipo(pedido.get("tipo"))
    titulo = campos.texto(pedido.get("titulo"), LIMITE, "o título")
    de, ate = _dias(pedido, tipo)
    repete, de, ate = _repeticao(pedido, tipo, de, ate)
    inicio, fim = _horas(pedido, tipo, de, ate)
    dono = pedido.get("dono", eu)
    if dono is not None and dono not in com_modulo:
        raise Invalido("dono tem de ser uma pessoa da casa que tem o calendário, ou nulo (dos dois)")
    escondido = pedido.get("escondido", False)
    if escondido and dono != eu:
        raise Invalido("só se esconde um item que é só seu")
    return {"tipo": tipo, "titulo": titulo, "de": de, "ate": ate, "inicio": inicio,
            "fim": fim, "dono": dono, "etiqueta_id": pedido.get("etiqueta_id"), "escondido_por": eu if escondido else None, "repeticao": repete}


def _conferir_etiqueta(conn: sqlite3.Connection, etiqueta_id: str | None) -> None:
    """A new or changed item has no tag or one that is there now: the other person may have just deleted it."""
    if etiqueta_id is not None and not conn.execute("SELECT 1 FROM calendario_etiquetas WHERE id = ?", (etiqueta_id,)).fetchone():
        raise Invalido("essa etiqueta não existe mais")


def _regra(item: Mapping[str, object]) -> str | None:
    """The rule of a series; None for an item that is not one, also the one that comes back after it is done."""
    return None if _depois(item) else item["repeticao"]


def _depois(item: Mapping[str, object]) -> int | None:
    """After how many days an afazer comes back once it is done."""
    return int(item["repeticao"]) if item["repeticao"] and item["repeticao"].isdecimal() else None


def _vista(item: Mapping[str, object]) -> dict:
    """An item as the person who sees it gets it: hidden only ever means hidden by themselves."""
    return {campo: item[campo] for campo in _CAMPOS if campo not in ("escondido_por", "repeticao")} | {
        "escondido": item["escondido_por"] is not None, "repete": _regra(item), "depois_de_feito": _depois(item)}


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


def _excecoes(conn: sqlite3.Connection, item_id: str) -> set[str]:
    return {dia for (dia,) in conn.execute("SELECT ocorrencia FROM calendario_excecoes WHERE item_id = ?", (item_id,))}


def _na_ocorrencia(item: Mapping[str, object], dia: str) -> dict:
    """The series <item> on the days of its occurrence that starts on <dia>."""
    return {**item, "de": dia, "ate": _mais(dia, _entre(item["de"], item["ate"]))}


def _tem(conn: sqlite3.Connection, item: Mapping[str, object], dia: str) -> bool:
    """Whether the series <item> has an occurrence that starts on <dia>."""
    data = date.fromisoformat(dia)
    return bool(repeticao.dias(_regra(item), date.fromisoformat(item["de"]), data, data)) and dia not in _excecoes(conn, item["id"])


def _feito(conn: sqlite3.Connection, item_id: str, ocorrencia: str) -> bool:
    return conn.execute("SELECT 1 FROM calendario_feitos WHERE item_id = ? AND ocorrencia = ?", (item_id, ocorrencia)).fetchone() is not None


def _alcance(conn: sqlite3.Connection, item: Mapping[str, object], pedido: Mapping[str, object]) -> tuple[str | None, str | None]:
    """How far a change to <item> reaches and the occurrence it was asked on: both on a series, neither elsewhere."""
    alcance, ocorrencia = (pedido.get(campo) for campo in _DO_ALCANCE)
    if alcance is None and ocorrencia is None:
        if _regra(item) is not None:
            raise Invalido("um item que se repete pede o alcance (so, proximos ou todos) e a ocorrencia")
        return None, None
    if alcance not in _ALCANCES:
        raise Invalido("alcance tem de ser so, proximos ou todos")
    dia = _dia(ocorrencia, "ocorrencia").isoformat()
    if _regra(item) is None or not _tem(conn, item, dia):
        raise Conflito("a série não tem mais esse dia")
    return alcance, dia


def _tirar(conn: sqlite3.Connection, item_id: str) -> None:
    """The item is gone, with its done marks and what left it."""
    conn.execute("DELETE FROM calendario_itens WHERE id = ?", (item_id,))
    conn.execute("DELETE FROM calendario_feitos WHERE item_id = ?", (item_id,))
    conn.execute("DELETE FROM calendario_excecoes WHERE item_id = ?", (item_id,))


def _encurtar(conn: sqlite3.Connection, item: Mapping[str, object], alcance: str, dia: str) -> None:
    """The occurrence of <dia> (``so``), or it and the next ones (``proximos``), leaves the series <item>, which is gone when none is left.
    In both it is kept as one that left: from that day on, the ones before it are not overdue."""
    regra = _regra(item)
    conn.execute("INSERT INTO calendario_excecoes (item_id, ocorrencia) VALUES (?, ?)", (item["id"], dia))
    if alcance == "proximos":
        regra = repeticao.ate(regra, date.fromisoformat(dia) - timedelta(days=1))
        conn.execute("UPDATE calendario_itens SET repeticao = ? WHERE id = ?", (regra, item["id"]))
    if not repeticao.tem_outro_dia(regra, date.fromisoformat(item["de"]), _excecoes(conn, item["id"])):
        _tirar(conn, item["id"])


def _conferir_livre(conn: sqlite3.Connection, item_id: str) -> None:
    """No item has the id of a new one, or of the change that may make one."""
    if conn.execute("SELECT 1 FROM calendario_itens WHERE id = ?", (item_id,)).fetchone():
        raise Conflito("já há outro item com esse id")


def criar(conn: sqlite3.Connection, pedido: Mapping[str, object], eu: str, com_modulo: Collection[str]) -> dict:
    """A new item from <pedido>: ``tipo``, ``titulo`` and, optionally, ``id`` (made on the phone), ``de``, ``ate``,
    ``inicio``, ``fim``, ``dono``, ``etiqueta_id``, ``escondido`` and ``repete`` (the rule) or ``depois_de_feito`` (days). Its id is also the ``op_id`` of the creation: sent again, the same item
    is the one already saved, as it is now; an id another item has is Conflito."""
    item = {"id": operacoes.id_valido(pedido.get("id"))} | _valido(pedido, eu, com_modulo)
    op = Operacao(eu, item["id"], item["id"], f"criar {json.dumps(item)}")
    _tabelas(conn)
    with operacoes.escrita(conn):
        if not operacoes.ja_aplicada(conn, op):
            _conferir_livre(conn, item["id"])
            _conferir_etiqueta(conn, item["etiqueta_id"])
            agora = _agora()
            operacoes.aplicar(conn, op, agora, lambda: conn.execute(
                f"INSERT INTO calendario_itens ({_COLUNAS}, criado_em) VALUES ({'?, ' * len(_CAMPOS)}?)",  # noqa: S608 -- the columns are a constant
                (*item.values(), agora.isoformat())))
        return _vista(_achar(conn, item["id"], eu)) | {"op_id": op.op_id}


def _pedido_na_serie(item: Mapping[str, object], quer: dict, corte: tuple[str, str], fora: set[str]) -> tuple[dict, set[str] | None]:
    """What was asked of the occurrence of the <corte> (<quer>, on its days), as it is for all that the reach takes; and, when a new day of
    it took the others along, what became of the days that had left the series (<fora>). When all of it stops repeating, it is
    the item of that occurrence."""
    alcance, dia = corte
    regra = _regra(item)
    if alcance == "so":
        if quer["repete"] != regra or quer["depois_de_feito"] is not None:
            raise Invalido("uma ocorrência só não se repete: para mudar a repetição, o alcance é proximos ou todos")
        return quer | {"repete": None}, None
    if quer["repete"] is None or quer["de"] is None:
        return quer, None
    de, ate = _dias(quer, _tipo(quer["tipo"]))
    repeticao.conferir_ano(date.fromisoformat(de))
    primeiro = dia if alcance == "proximos" else item["de"]
    if quer["repete"] != regra or de == dia:
        primeiro = _mais(primeiro, _entre(dia, de))
        return quer | {"de": primeiro, "ate": _mais(primeiro, _entre(de, ate))}, None
    regra, novo, novas = repeticao.movida(regra, date.fromisoformat(primeiro), (date.fromisoformat(dia), date.fromisoformat(de)),
                                          {date.fromisoformat(d) for d in fora if d >= primeiro})
    primeiro = novo.isoformat()
    return quer | {"repete": regra, "de": primeiro, "ate": _mais(primeiro, _entre(de, ate))}, {d.isoformat() for d in novas}


def _fora_da_nova_regra(item: Mapping[str, object], mudado: Mapping[str, object], fora: set[str]) -> set[str]:
    """Of the days that had left the series <item>, the ones that are still days of it with the rule of <mudado>. What is past the end it
    had only said where it was cut."""
    de, fim = date.fromisoformat(mudado["de"]), repeticao.fim(_regra(item)).isoformat()
    return {dia for dia in fora if dia <= fim and repeticao.dias(_regra(mudado), de, date.fromisoformat(dia), date.fromisoformat(dia))}


def _trocar_excecoes(conn: sqlite3.Connection, item_id: str, fora: set[str]) -> None:
    conn.execute("DELETE FROM calendario_excecoes WHERE item_id = ?", (item_id,))
    conn.executemany("INSERT INTO calendario_excecoes (item_id, ocorrencia) VALUES (?, ?)", [(item_id, dia) for dia in sorted(fora)])


def _separar(conn: sqlite3.Connection, item: Mapping[str, object], mudado: Mapping[str, object], novo_id: str, corte: tuple[str, str]) -> None:
    """What the <corte> (the reach and the occurrence) takes from the series becomes the item <mudado>, with the marks it has."""
    alcance, dia = corte
    copiadas = ", ".join({"etiqueta_id", "criado_em"} - mudado.keys())
    conn.execute(f"INSERT INTO calendario_itens (id, {', '.join(mudado)}, {copiadas})"  # noqa: S608 -- the columns of _valido
                 f" SELECT ?, {'?, ' * len(mudado)}{copiadas} FROM calendario_itens WHERE id = ?", (novo_id, *mudado.values(), item["id"]))
    quais = "ocorrencia = ?" if alcance == "so" else "ocorrencia >= ?"
    for tabela in ("calendario_feitos", "calendario_excecoes"):
        conn.execute(f"UPDATE {tabela} SET item_id = ? WHERE item_id = ? AND {quais}", (novo_id, item["id"], dia))  # noqa: S608 -- constants
    _encurtar(conn, item, alcance, dia)


def _conferir_feito(conn: sqlite3.Connection, antes: Mapping[str, object], quer: Mapping[str, object], mudado: Mapping[str, object]) -> None:
    """An afazer already done keeps its type and days: the mark hangs on them, and the other person may have just made it. One that comes
    back after it is done is never on a day it was done."""
    mexeu = (quer["tipo"], quer["de"], quer["ate"] or quer["de"]) != (antes["tipo"], antes["de"], antes["ate"])
    if (mexeu and _feito(conn, antes["id"], antes["de"] or _SEM_DATA)) or (_depois(mudado) and _feito(conn, antes["id"], mudado["de"])):
        raise Conflito("o afazer já foi marcado como feito")


def _mudanca(conn: sqlite3.Connection, item: Mapping[str, object], novos: Mapping[str, object], corte: tuple[str | None, str | None],
             pessoas: tuple[str, Collection[str]]) -> tuple[dict, set[str] | None]:
    """The columns of the item <novos> makes of <item>, or of what the <corte> (the reach and the occurrence, on a series) takes from it; and
    the days that are not in its series, None when they stay as they are. <pessoas>: who asks, and who may have an item."""
    _, dia = corte
    antes = _na_ocorrencia(item, dia) if dia else item
    quer = _vista(antes) | ({"ate": None} if "de" in novos else {}) | novos
    fora = _excecoes(conn, item["id"])
    pedido, novas = _pedido_na_serie(item, quer, corte, fora) if dia else (quer, None)
    mudado = _valido(pedido, *pessoas)
    if "etiqueta_id" in novos:
        _conferir_etiqueta(conn, mudado["etiqueta_id"])
    else:
        del mudado["etiqueta_id"]  # a deleted one reads as none: written, undoing its deletion would not give it back
    _conferir_feito(conn, antes, quer, mudado)
    if novas is None and _regra(mudado) != _regra(item):
        novas = _fora_da_nova_regra(item, mudado, {d for d in fora if d >= mudado["de"]}) if _regra(item) and _regra(mudado) else set()
    return mudado, novas


def _gravar_mudanca(conn: sqlite3.Connection, item: Mapping[str, object], novo_id: str, corte: tuple[str | None, str | None],
                    mudanca: tuple[dict, set[str] | None]) -> None:
    mudado, novas = mudanca
    separado = corte[0] in ("so", "proximos")
    if separado:
        _separar(conn, item, mudado, novo_id, corte)
    else:
        conn.execute(f"UPDATE calendario_itens SET {', '.join(f'{campo} = ?' for campo in mudado)} WHERE id = ?",  # noqa: S608 -- the columns of _valido
                     (*mudado.values(), item["id"]))
    if novas is not None:
        _trocar_excecoes(conn, novo_id if separado else item["id"], novas)


def mudar(conn: sqlite3.Connection, item_id: str, pedido: Mapping[str, object], eu: str, com_modulo: Collection[str]) -> dict:
    """The item with what <pedido> says in place of what it had: any field of a new one but the id; ``de`` alone is only that
    day; ``op_id`` is optional. On a series <pedido> speaks of the ``ocorrencia``, and ``alcance`` says how far it goes: ``so`` and
    ``proximos`` answer the new item it became. What is already done may not change type or day: Conflito."""
    novos = {campo: valor for campo, valor in pedido.items() if campo not in ("op_id", *_DO_ALCANCE)}
    if not novos:
        raise Invalido("falta dizer o que muda")
    pedidos = novos | {campo: pedido[campo] for campo in _DO_ALCANCE if pedido.get(campo) is not None}
    op = Operacao(eu, operacoes.id_valido(pedido.get("op_id"), "op_id"), item_id, f"mudar {json.dumps(pedidos, sort_keys=True)}")
    _tabelas(conn)
    with operacoes.escrita(conn):
        if not operacoes.ja_aplicada(conn, op):
            item = _achar(conn, item_id, eu)
            _conferir_livre(conn, op.op_id)
            corte = _alcance(conn, item, pedido)
            # Whose it already is stays valid, also when that person no longer has the module.
            mudanca = _mudanca(conn, item, novos, corte, (eu, {*com_modulo, item["dono"]}))
            operacoes.aplicar(conn, op, _agora(), lambda: _gravar_mudanca(conn, item, op.op_id, corte, mudanca))
        return _vista(_achar(conn, operacoes.item_que_ficou(conn, op), eu)) | {"op_id": op.op_id}


def apagar(conn: sqlite3.Connection, item_id: str, pedido: Mapping[str, object], eu: str) -> dict:
    """The item is gone, with its done marks; on a series, what the ``alcance`` takes from the ``ocorrencia``. ``op_id`` is optional. Sent
    again, it answers the same."""
    pedidos = " ".join(["apagar", *(str(pedido[campo]) for campo in _DO_ALCANCE if pedido.get(campo) is not None)])
    op = Operacao(eu, operacoes.id_valido(pedido.get("op_id"), "op_id"), item_id, pedidos)
    _tabelas(conn)
    with operacoes.escrita(conn):
        if not operacoes.ja_aplicada(conn, op):
            item = _achar(conn, item_id, eu)
            alcance, dia = _alcance(conn, item, pedido)
            operacoes.aplicar(conn, op, _agora(), lambda: (
                _encurtar(conn, item, alcance, dia) if alcance in ("so", "proximos") else _tirar(conn, item_id)))
        return {"op_id": op.op_id}


def _conferir_marca(conn: sqlite3.Connection, item: Mapping[str, object], ocorrencia: str) -> None:
    """A done mark is only for an afazer and a day it has, or for none when it has none: elsewhere it would show nowhere, until
    the item came back to it."""
    if item["tipo"] != "afazer":
        raise Conflito("o item não é mais um afazer")
    if _regra(item) is not None:
        if ocorrencia == _SEM_DATA or not _tem(conn, item, ocorrencia):
            raise Conflito("a série não tem mais esse dia")
    elif (item["de"] or _SEM_DATA) != ocorrencia:
        raise Conflito("o afazer mudou de dia")


def _marcar_dia(conn: sqlite3.Connection, item_id: str, dia: str, agora: datetime, eu: str) -> None:
    conn.execute("INSERT INTO calendario_feitos (item_id, ocorrencia, feito_em, feito_por) VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING",
                 (item_id, dia, agora.isoformat(), eu))


def _desmarcar_dia(conn: sqlite3.Connection, item_id: str, dia: str) -> None:
    conn.execute("DELETE FROM calendario_feitos WHERE item_id = ? AND ocorrencia = ?", (item_id, dia))


def _ir_para(conn: sqlite3.Connection, item: Mapping[str, object], dia: str) -> None:
    conn.execute("UPDATE calendario_itens SET de = ?, ate = ? WHERE id = ?", (dia, _na_ocorrencia(item, dia)["ate"], item["id"]))


def _marcar_e_adiar(conn: sqlite3.Connection, item: Mapping[str, object], dia: str, agora: datetime, eu: str) -> None:
    """Done, an afazer that comes back N days after goes to N days from today, and the mark hangs on today, the day it was done."""
    _conferir_marca(conn, item, dia)
    agora_na_casa = _dia_da_casa(agora)
    _marcar_dia(conn, item["id"], agora_na_casa, agora, eu)
    _ir_para(conn, item, _mais(agora_na_casa, _depois(item)))


def _desmarcar_e_voltar(conn: sqlite3.Connection, item: Mapping[str, object], dia: str) -> None:
    """Without its last mark, an afazer that comes back after it is done is again on the day of the mark."""
    if dia == item["de"]:   # the day it is on now has no mark: nothing to take away
        return
    if conn.execute("SELECT max(ocorrencia) FROM calendario_feitos WHERE item_id = ?", (item["id"],)).fetchone() != (dia,):
        raise Conflito("só a última vez que o afazer foi feito se desmarca")
    _desmarcar_dia(conn, item["id"], dia)
    _ir_para(conn, item, dia)


def marcar(conn: sqlite3.Connection, item_id: str, pedido: Mapping[str, object], feito: bool, eu: str) -> dict:
    """Marks the ``ocorrencia`` of an afazer (its first day, None without a date) as done, or takes the mark away; ``op_id`` is optional. One
    already as asked stays as it is, with who marked it first, and ``mudou`` is false: there is nothing to undo."""
    ocorrencia = pedido.get("ocorrencia")
    dia = _SEM_DATA if ocorrencia is None else _dia(ocorrencia, "ocorrencia").isoformat()
    op_id = operacoes.id_valido(pedido.get("op_id"), "op_id")
    _tabelas(conn)
    with operacoes.escrita(conn):
        item = _achar(conn, item_id, eu)
        if item["tipo"] != "afazer":
            raise Invalido("só um afazer se marca como feito")
        # What comes back after it is done changes day with the mark: the change is of the whole item.
        op = Operacao(eu, op_id, item_id, f"{'marcar' if feito else 'desmarcar'} {dia}", None if _depois(item) else dia)
        if not operacoes.ja_aplicada(conn, op):
            agora = _agora()
            if _depois(item):
                operacoes.aplicar(conn, op, agora, lambda: (
                    _marcar_e_adiar(conn, item, dia, agora, eu) if feito else _desmarcar_e_voltar(conn, item, dia)))
            else:
                _conferir_marca(conn, item, dia)
                operacoes.aplicar(conn, op, agora, lambda: (
                    _marcar_dia(conn, item_id, dia, agora, eu) if feito else _desmarcar_dia(conn, item_id, dia)))
        return {"op_id": op.op_id, "mudou": operacoes.mudou(conn, op)}


def desfazer(conn: sqlite3.Connection, op_id: str, eu: str) -> dict:
    """What the change <op_id> of <eu> replaced is back as it was, once however many times it is asked. Conflito when
    someone changed the same rows since, and nothing is touched; NaoExiste when <eu> no longer sees the item."""
    op_id = operacoes.id_valido(op_id, "op_id")
    _tabelas(conn)
    with operacoes.escrita(conn):
        op = operacoes.por_desfazer(conn, eu, op_id)
        if op is not None:
            if op.ocorrencia is not None:
                _conferir_marca(conn, _achar(conn, op.item_id, eu), op.ocorrencia)
            else:
                for item_id in operacoes.itens_que_ficaram(conn, op):   # not what <eu> deleted, which is not there to be found
                    _achar(conn, item_id, eu)
            operacoes.desfazer(conn, op, _agora())
    return {"op_id": op_id}


def _lidos(conn: sqlite3.Connection, consulta: str, valores: tuple[str, ...]) -> list[dict]:
    """The items a query of ``_ler`` gives, the first of <valores> being who sees them: with when each was made (``criado_em``, ``rowid``), the
    ``ocorrencia`` that is done and when (``feito_em``)."""
    return [dict(zip(_LIDAS, linha, strict=True)) for linha in conn.execute(consulta, valores)]


def _da_serie(conn: sqlite3.Connection, serie: Mapping[str, object], primeiro: date, ultimo: date) -> list[dict]:
    """The occurrences of <serie> that may show from <primeiro> to <ultimo>: the ones that touch those days and the ones done since."""
    regra, de = _regra(serie), date.fromisoformat(serie["de"])
    duracao = timedelta(days=_entre(serie["de"], serie["ate"]))
    comecos = set(repeticao.dias(regra, de, max(primeiro, de + duracao) - duracao, ultimo))
    # Only an afazer is done: a series that was one may still have marks.
    feitos = {date.fromisoformat(dia): feito_em for dia, feito_em in conn.execute(
        "SELECT ocorrencia, feito_em FROM calendario_feitos WHERE item_id = ? AND ocorrencia <> ?", (serie["id"], _SEM_DATA))} if serie["tipo"] == "afazer" else {}
    desde = [dia for dia, feito_em in feitos.items() if feito_em >= _comeco(primeiro)]
    if desde:
        comecos |= set(desde).intersection(repeticao.dias(regra, de, min(desde), max(desde)))
    fora = _excecoes(conn, serie["id"])
    return [_na_ocorrencia(serie, dia.isoformat()) | {"feito_em": feitos.get(dia)} for dia in comecos if dia.isoformat() not in fora]


def _voltas_feitas(conn: sqlite3.Connection, eu: str, primeiro: date) -> list[dict]:
    """The times an afazer that comes back after it is done was done since <primeiro>, each on the day it was."""
    return [_na_ocorrencia(feita, feita["ocorrencia"]) for feita in _lidos(conn, _VOLTAS, (eu, _comeco(primeiro)))]


def _atrasados(conn: sqlite3.Connection, eu: str, agora: str) -> list[dict]:
    """The afazeres whose last day is before today and are not done, the one that waits longest first. Of a series only the last
    occurrence up to today counts, whatever became of it: neither marking nor deleting it brings up an older one."""
    atrasados = _lidos(conn, _ATRASADOS, (eu, agora))
    for serie in _lidos(conn, _SERIES_DE_AFAZER, (eu,)):
        ultima = repeticao.ultima(_regra(serie), date.fromisoformat(serie["de"]), date.fromisoformat(agora))
        if ultima is None or any(ultima.isoformat() <= dia <= agora for dia in _excecoes(conn, serie["id"])):
            continue
        ocorrencia = _na_ocorrencia(serie, ultima.isoformat())
        if ocorrencia["ate"] < agora and not _feito(conn, serie["id"], ocorrencia["de"]):
            atrasados.append(ocorrencia)
    return sorted(atrasados, key=lambda item: (item["ate"], item["criado_em"], item["rowid"]))


def _ordem(item: Mapping[str, object]) -> tuple:
    """Reminders, to-dos, then the compromissos: whole days first, then by when each starts, so one that began on an earlier
    day comes before those of the day."""
    horas = (item["de"] + item["inicio"], item["ate"] + item["fim"]) if item["inicio"] else ("", "")
    return (_NO_DIA.index(item["tipo"]), *horas, item["criado_em"], item["rowid"], item["de"] or "")


def _na_tela(lido: Mapping[str, object]) -> tuple[dict, str | None]:
    """An item as a day shows it: with the day that names its occurrence and whether it is done; and the day of the house on which it was."""
    feito_no = lido["feito_em"] and _dia_da_casa(datetime.fromisoformat(lido["feito_em"]))
    return _vista(lido) | {"ocorrencia": lido["de"], "feito": feito_no is not None}, feito_no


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
    of the days, also the overdue ones (``atrasados``)."""
    primeiro, ultimo = _dia(de, "de"), _dia(ate, "ate")
    quantos = (ultimo - primeiro).days + 1
    if not 1 <= quantos <= LIMITE_DIAS:
        raise Invalido(f"o intervalo de de a ate tem de ter de 1 a {LIMITE_DIAS} dias")
    _tabelas(conn)
    lidos = _lidos(conn, _NOS_DIAS, (eu, ate, de, _comeco(primeiro))) + _voltas_feitas(conn, eu, primeiro)
    for serie in _lidos(conn, _SERIES, (eu,)):
        lidos += _da_serie(conn, serie, primeiro, ultimo)
    com_periodos = [(item, _periodos(item, feito_no)) for item, feito_no in map(_na_tela, sorted(lidos, key=_ordem))]
    do_intervalo = [(primeiro + timedelta(days=n)).isoformat() for n in range(quantos)]
    agora = hoje()
    resposta = {"hoje": agora,
                "dias": [{"dia": dia, "itens": [item for item, periodos in com_periodos if any(a <= dia <= b for a, b in periodos)]}
                         for dia in do_intervalo]}
    if de <= agora <= ate:
        resposta["atrasados"] = [_na_tela(item)[0] for item in _atrasados(conn, eu, agora)]
    return resposta


def sem_data(conn: sqlite3.Connection, eu: str) -> dict:
    """The afazeres with no date that <eu> sees, the oldest first: the ones to do and those done today, which on another day
    are only on the one they were done. And what day today is."""
    _tabelas(conn)
    agora = hoje()
    lidos = _lidos(conn, _SEM_DIA, (eu, _comeco(date.fromisoformat(agora))))
    return {"hoje": agora, "itens": [_na_tela(item)[0] for item in lidos]}


def carimbo(conn: sqlite3.Connection, eu: str) -> str:
    """A short digest of every item <eu> sees, of what is done of them and of the tags: it changes with any change to them and never with
    an item hidden from <eu>, so an open screen asks for it and re-reads only when it changed. The rowid stays out: it
    counts the hidden items too."""
    _tabelas(conn)
    resumo = hashlib.blake2b(repr(etiquetas.todas(conn)).encode(), digest_size=8)
    for consulta in (f"SELECT {_COLUNAS}, criado_em FROM {_VISIVEIS} ORDER BY id",  # noqa: S608 -- constants
                     f"SELECT f.* FROM {_VISIVEIS} JOIN calendario_feitos f ON f.item_id = id ORDER BY 1, 2",  # noqa: S608 -- constants
                     f"SELECT e.* FROM {_VISIVEIS} JOIN calendario_excecoes e ON e.item_id = id ORDER BY 1, 2"):  # noqa: S608 -- constants
        resumo.update(repr(conn.execute(consulta, (eu,)).fetchall()).encode())
    return resumo.hexdigest()
