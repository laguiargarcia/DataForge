"""The copy of the Google events in the app database: the tables ``agenda_eventos`` (one row per event
of a marked calendar) and ``agenda_copias`` (one row per calendar: when it was last copied, when it was last tried
, the error of that try and whether it asks to authorize the account again), created on first use. The copy is remade by window, calendar by calendar,
when its last try, good or failed, is older than five minutes, and keeps serving the old rows when
Google fails. No FastAPI here, and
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
        tentado_em TEXT NOT NULL,
        erro TEXT,
        reautorizar INTEGER NOT NULL DEFAULT 0
    )""",
)


def _tabelas(conn: sqlite3.Connection) -> None:
    for tabela in _TABELAS:
        conn.execute(tabela)
    if "reautorizar" not in {coluna[1] for coluna in conn.execute("PRAGMA table_info(agenda_copias)")}:   # made before df-5zh6l
        conn.execute("ALTER TABLE agenda_copias ADD COLUMN reautorizar INTEGER NOT NULL DEFAULT 0")


def _instante(momento: datetime) -> str:
    """RFC 3339 in UTC, the way Google takes the ends of a window."""
    return momento.strftime("%Y-%m-%dT%H:%M:%SZ")


def _velha(conn: sqlite3.Connection, fonte: str, agora: datetime) -> bool:
    """Whether the last try of a calendar, good or failed, is older than the five minutes: a failure
    waits them too, so a Google that hangs is not asked again by every request."""
    linha = conn.execute("SELECT tentado_em FROM agenda_copias WHERE fonte = ?", (fonte,)).fetchone()
    return linha is None or agora - datetime.fromisoformat(linha[0]) > VALIDADE


def _anotar_erro(conn: sqlite3.Connection, fonte: str, erro: str, reautorizar: bool, agora: datetime) -> None:
    """Keep the error beside the old copy: the old rows and the old ``copiado_em`` stay. A try that
    began before a newer one ended (two requests at once) notes nothing over it."""
    with conn:
        conn.execute("INSERT INTO agenda_copias (fonte, copiado_em, tentado_em, erro, reautorizar) "
                     "VALUES (?, NULL, ?, ?, ?) ON CONFLICT(fonte) DO UPDATE SET erro = excluded.erro, "
                     "tentado_em = excluded.tentado_em, reautorizar = excluded.reautorizar "
                     "WHERE agenda_copias.tentado_em <= excluded.tentado_em",
                     (fonte, agora.isoformat(), erro, reautorizar))


def _trocar(conn: sqlite3.Connection, fonte: str, eventos: list[dict], agora: datetime) -> None:
    """Replace the rows of a calendar by the events, in one transaction: a failure leaves the old copy."""
    with conn:
        conn.execute("DELETE FROM agenda_eventos WHERE fonte = ?", (fonte,))
        conn.executemany(
            "INSERT OR REPLACE INTO agenda_eventos (fonte, id_evento, titulo, inicio, fim, dia_inteiro, local) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(fonte, e["id"], e["titulo"], e["inicio"], e["fim"], int(bool(e["dia_inteiro"])), e["local"])
             for e in eventos])
        conn.execute("INSERT OR REPLACE INTO agenda_copias (fonte, copiado_em, tentado_em, erro) "
                     "VALUES (?, ?, ?, NULL)", (fonte, agora.isoformat(), agora.isoformat()))


def _esquecer_desmarcadas(conn: sqlite3.Connection, marcadas: set[str]) -> None:
    with conn:
        copiadas = {f for (f,) in conn.execute("SELECT fonte FROM agenda_copias UNION SELECT fonte FROM agenda_eventos")}
        for fonte in copiadas - marcadas:
            conn.execute("DELETE FROM agenda_eventos WHERE fonte = ?", (fonte,))
            conn.execute("DELETE FROM agenda_copias WHERE fonte = ?", (fonte,))


def _token(conn: sqlite3.Connection, conta: str, tokens: dict) -> tuple[str | None, str | None, bool]:
    """The access token of an account, or the error that kept it from coming and whether it asks to
    authorize again; asked once per ``atualizar``, and a failure is remembered too."""
    if conta not in tokens:
        credenciais = contas.credenciais(conn, conta)
        if credenciais is None:
            tokens[conta] = (None, "essa pessoa não autorizou a conta do Google", True)
        else:
            try:
                tokens[conta] = (google.acesso(**credenciais), None, False)
            except google.ErroGoogle as erro:
                tokens[conta] = (None, str(erro), erro.reautorizar)
    return tokens[conta]


def _atualizar_fonte(conn: sqlite3.Connection, fonte: dict, agora: datetime, tokens: dict) -> None:
    token, erro, reautorizar = _token(conn, fonte["conta"], tokens)
    if token is None:
        _anotar_erro(conn, fonte["id_agenda"], erro, reautorizar, agora)
        return
    try:
        eventos = google.eventos(token, fonte["id_agenda"], _instante(agora - ANTES), _instante(agora + DEPOIS))
    except google.ErroGoogle as falha:
        _anotar_erro(conn, fonte["id_agenda"], str(falha), falha.reautorizar, agora)
        return
    _trocar(conn, fonte["id_agenda"], eventos, agora)


def atualizar(conn: sqlite3.Connection, agora: datetime) -> None:
    """Remake the copy of every marked calendar never tried or last tried more than five minutes ago,
    from seven days before ``agora`` (a timezone-aware UTC datetime) to ninety days after. A calendar
    that Google fails on keeps its old rows and gets the error noted, and waits the five minutes like
    any other; the others go on. A calendar that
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
    one was never copied), ``desatualizada`` (a calendar whose last try failed) and ``reautorizar`` (the
    ids of the people whose account must be authorized again, by the last try of their calendars). The days are
    compared as the first ten characters Google wrote, with no time zone; the end is exclusive: an
    all-day event's end date, and an event that ends at midnight sharp, do not touch that day. The order is by the written start text, so across different offsets it is not exact."""
    _tabelas(conn)
    marcadas = contas.fontes(conn)
    eventos = [{"fonte": f, "id": i, "titulo": t, "inicio": ini, "fim": fim, "dia_inteiro": bool(d), "local": loc,
                "de_quem": q} for f, i, t, ini, fim, d, loc, q in conn.execute(
        "SELECT e.fonte, e.id_evento, e.titulo, e.inicio, e.fim, e.dia_inteiro, e.local, f.de_quem "
        "FROM agenda_eventos e JOIN agenda_fontes f ON f.id_agenda = e.fonte "
        "WHERE substr(e.inicio, 1, 10) <= :ate AND (substr(e.inicio, 1, 10) >= :de OR substr(e.fim, 1, 10) > :de "
        "OR (substr(e.fim, 1, 10) = :de AND NOT e.dia_inteiro AND substr(e.fim, 12, 8) <> '00:00:00')) "
        "ORDER BY e.inicio, e.fonte, e.id_evento", {"de": de, "ate": ate})]
    copias = {f: linha for f, *linha in conn.execute("SELECT fonte, copiado_em, erro, reautorizar FROM agenda_copias")}
    linhas = [copias.get(f["id_agenda"], (None, None, 0)) for f in marcadas]
    datas = [em for em, _, _ in linhas]
    return {"eventos": eventos,
            "copiado_em": None if None in datas or not datas else min(datas, key=datetime.fromisoformat),
            "desatualizada": any(erro for _, erro, _ in linhas),
            "reautorizar": sorted({f["conta"] for f, (_, _, morto) in zip(marcadas, linhas, strict=True) if morto})}
