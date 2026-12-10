"""The copy of the Google events in the app database: the tables ``agenda_eventos`` (one row per event
of a marked calendar) and ``agenda_copias`` (one row per calendar: when it was last copied and the
error of the last try), created on first use. The copy is remade by window, calendar by calendar, when
it is older than five minutes, and keeps serving the old rows when Google fails. No FastAPI here, and
no time zone: a date stays the text Google sent."""
import sqlite3
from datetime import datetime, timedelta

from ninho.agenda import contas, google

ANTES = timedelta(days=7)     # the window starts this long before now
DEPOIS = timedelta(days=90)   # and ends this long after
VALIDADE = timedelta(minutes=5)
_TABELAS = (
    """CREATE TABLE IF NOT EXISTS agenda_eventos (
        fonte TEXT NOT NULL,
        id_evento TEXT NOT NULL,
        titulo TEXT NOT NULL,
        inicio TEXT NOT NULL,
        fim TEXT NOT NULL,
        dia_inteiro INTEGER NOT NULL,
        local TEXT,
        PRIMARY KEY (fonte, id_evento)
    )""",
    """CREATE TABLE IF NOT EXISTS agenda_copias (
        fonte TEXT PRIMARY KEY,
        copiado_em TEXT,
        erro TEXT
    )""",
)


def _tabelas(conn: sqlite3.Connection) -> None:
    for tabela in _TABELAS:
        conn.execute(tabela)


def _instante(momento: datetime) -> str:
    """RFC 3339 in UTC, the way Google takes the ends of a window."""
    return momento.strftime("%Y-%m-%dT%H:%M:%SZ")


def _velha(conn: sqlite3.Connection, fonte: str, agora: datetime) -> bool:
    linha = conn.execute("SELECT copiado_em FROM agenda_copias WHERE fonte = ?", (fonte,)).fetchone()
    return linha is None or linha[0] is None or agora - datetime.fromisoformat(linha[0]) > VALIDADE


def _anotar_erro(conn: sqlite3.Connection, fonte: str, erro: str) -> None:
    """Keep the error beside the old copy: the old rows and the old ``copiado_em`` stay."""
    with conn:
        conn.execute("INSERT INTO agenda_copias (fonte, copiado_em, erro) VALUES (?, NULL, ?) "
                     "ON CONFLICT(fonte) DO UPDATE SET erro = excluded.erro", (fonte, erro))


def _trocar(conn: sqlite3.Connection, fonte: str, eventos: list[dict], agora: datetime) -> None:
    """Replace the rows of a calendar by the events, in one transaction: a failure leaves the old copy."""
    with conn:
        conn.execute("DELETE FROM agenda_eventos WHERE fonte = ?", (fonte,))
        conn.executemany(
            "INSERT OR REPLACE INTO agenda_eventos (fonte, id_evento, titulo, inicio, fim, dia_inteiro, local) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(fonte, e["id"], e["titulo"], e["inicio"], e["fim"], int(bool(e["dia_inteiro"])), e["local"])
             for e in eventos])
        conn.execute("INSERT OR REPLACE INTO agenda_copias (fonte, copiado_em, erro) VALUES (?, ?, NULL)",
                     (fonte, agora.isoformat()))


def _esquecer_desmarcadas(conn: sqlite3.Connection, marcadas: set[str]) -> None:
    with conn:
        copiadas = {f for (f,) in conn.execute("SELECT fonte FROM agenda_copias UNION SELECT fonte FROM agenda_eventos")}
        for fonte in copiadas - marcadas:
            conn.execute("DELETE FROM agenda_eventos WHERE fonte = ?", (fonte,))
            conn.execute("DELETE FROM agenda_copias WHERE fonte = ?", (fonte,))


def _token(conn: sqlite3.Connection, conta: str, tokens: dict) -> str:
    """The access token of an account, asked once per ``atualizar`` (a failure is remembered too);
    raises ``google.ErroGoogle`` when it cannot be had."""
    if conta not in tokens:
        credenciais = contas.credenciais(conn, conta)
        if credenciais is None:
            tokens[conta] = google.ErroGoogle(0, "essa pessoa não autorizou a conta do Google")
        else:
            try:
                tokens[conta] = google.acesso(**credenciais)
            except google.ErroGoogle as erro:
                tokens[conta] = erro
    if isinstance(tokens[conta], google.ErroGoogle):
        raise tokens[conta]
    return tokens[conta]


def _atualizar_fonte(conn: sqlite3.Connection, fonte: dict, agora: datetime, tokens: dict) -> None:
    try:
        token = _token(conn, fonte["conta"], tokens)
        eventos = google.eventos(token, fonte["id_agenda"], _instante(agora - ANTES), _instante(agora + DEPOIS))
    except google.ErroGoogle as erro:
        _anotar_erro(conn, fonte["id_agenda"], str(erro))
        return
    _trocar(conn, fonte["id_agenda"], eventos, agora)


def atualizar(conn: sqlite3.Connection, agora: datetime) -> None:
    """Remake the copy of every marked calendar whose copy is missing or older than five minutes, from
    seven days before ``agora`` (a timezone-aware UTC datetime) to ninety days after. A calendar that
    Google fails on keeps its old rows and gets the error noted; the others go on. A calendar that
    was unmarked loses its rows."""
    _tabelas(conn)
    marcadas = contas.fontes(conn)
    _esquecer_desmarcadas(conn, {f["id_agenda"] for f in marcadas})
    tokens: dict = {}
    for fonte in marcadas:
        if _velha(conn, fonte["id_agenda"], agora):
            _atualizar_fonte(conn, fonte, agora, tokens)


def listar(conn: sqlite3.Connection, de: str, ate: str) -> dict:
    """The copied events that touch the days ``de`` to ``ate`` (``AAAA-MM-DD``, both included), each with
    the ``de_quem`` of its calendar, plus ``copiado_em`` (the oldest copy among the calendars, None when
    one was never copied) and ``desatualizada`` (a calendar whose last try failed). The days are
    compared as the first ten characters Google wrote, with no time zone; the end of an all-day event is
    exclusive. The order is by the written start text, so across different offsets it is not exact."""
    _tabelas(conn)
    marcadas = contas.fontes(conn)
    eventos = [{"fonte": f, "id": i, "titulo": t, "inicio": ini, "fim": fim, "dia_inteiro": bool(d), "local": loc,
                "de_quem": q} for f, i, t, ini, fim, d, loc, q in conn.execute(
        "SELECT e.fonte, e.id_evento, e.titulo, e.inicio, e.fim, e.dia_inteiro, e.local, f.de_quem "
        "FROM agenda_eventos e JOIN agenda_fontes f ON f.id_agenda = e.fonte "
        "WHERE substr(e.inicio, 1, 10) <= ? "
        "AND (CASE WHEN e.dia_inteiro THEN substr(e.fim, 1, 10) > ? ELSE substr(e.fim, 1, 10) >= ? END) "
        "ORDER BY e.inicio, e.fonte, e.id_evento", (ate, de, de))]
    copias = {f: (em, erro) for f, em, erro in conn.execute("SELECT fonte, copiado_em, erro FROM agenda_copias")}
    datas = [copias.get(f["id_agenda"], (None, None))[0] for f in marcadas]
    return {"eventos": eventos,
            "copiado_em": None if None in datas or not datas else min(datas, key=datetime.fromisoformat),
            "desatualizada": any(copias.get(f["id_agenda"], (None, None))[1] for f in marcadas)}
