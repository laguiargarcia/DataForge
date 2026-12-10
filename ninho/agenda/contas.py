"""The Google accounts of the agenda and the calendars that enter ninho: the tables ``agenda_contas``
(one row per person: OAuth client, refresh token) and ``agenda_fontes`` (one row per marked
calendar), created on first use in the app database, and the one-time authorization of an account
through a local address (the "loopback" of a Google Desktop-app client). No FastAPI here."""
import json
import sqlite3
import time
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

CONJUNTO = "conjunto"
ESPERA = 300.0   # seconds the command waits for the browser to come back
MUDA = 5.0       # seconds a connection that opened and sends nothing may hold that wait
_TABELAS = (
    """CREATE TABLE IF NOT EXISTS agenda_contas (
        pessoa TEXT PRIMARY KEY,
        client_id TEXT NOT NULL,
        client_secret TEXT NOT NULL,
        refresh_token TEXT NOT NULL,
        autorizado_em TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS agenda_fontes (
        id_agenda TEXT PRIMARY KEY,
        conta TEXT NOT NULL,
        nome TEXT NOT NULL,
        de_quem TEXT NOT NULL
    )""",
)
_PAGINA_OK = "Pronto: a agenda foi autorizada. Pode fechar esta janela e voltar ao terminal."
_PAGINA_RECUSA = "Não deu: a autorização foi recusada ou o link veio incompleto. Volte ao terminal."


class ErroConta(Exception):
    """Something the person running the command has to fix; its text is shown as it is."""


def _agora() -> str:
    return datetime.now(UTC).isoformat()


def _tabelas(conn: sqlite3.Connection) -> None:
    for tabela in _TABELAS:
        conn.execute(tabela)


def guardar_conta(conn: sqlite3.Connection, pessoa: str, client_id: str, client_secret: str,
                  refresh_token: str) -> None:
    """Keep the account of a person (a person's id); authorizing again replaces the row."""
    with conn:
        _tabelas(conn)
        conn.execute("INSERT OR REPLACE INTO agenda_contas (pessoa, client_id, client_secret, refresh_token, "
                     "autorizado_em) VALUES (?, ?, ?, ?, ?)", (pessoa, client_id, client_secret, refresh_token, _agora()))


def contas(conn: sqlite3.Connection) -> list[dict]:
    """Who authorized and when, oldest first; never the secret nor the token."""
    _tabelas(conn)
    return [{"pessoa": pessoa, "autorizado_em": em} for pessoa, em in
            conn.execute("SELECT pessoa, autorizado_em FROM agenda_contas ORDER BY autorizado_em, rowid")]


def credenciais(conn: sqlite3.Connection, pessoa: str) -> dict | None:
    """The client id, client secret and refresh token of a person's account; None when none."""
    _tabelas(conn)
    linha = conn.execute("SELECT client_id, client_secret, refresh_token FROM agenda_contas WHERE pessoa = ?",
                         (pessoa,)).fetchone()
    return dict(zip(("client_id", "client_secret", "refresh_token"), linha, strict=True)) if linha else None


def marcar_fonte(conn: sqlite3.Connection, id_agenda: str, conta: str, nome: str, de_quem: str) -> None:
    """Let a calendar in, read with the token of <conta>, as <de_quem>'s (a person's id or ``conjunto``);
    marking it again changes its owner."""
    with conn:
        _tabelas(conn)
        if conn.execute("SELECT 1 FROM agenda_contas WHERE pessoa = ?", (conta,)).fetchone() is None:
            raise ErroConta("essa pessoa ainda não autorizou a conta do Google")
        conn.execute("INSERT OR REPLACE INTO agenda_fontes (id_agenda, conta, nome, de_quem) VALUES (?, ?, ?, ?)",
                     (id_agenda, conta, nome, de_quem))


def desmarcar_fonte(conn: sqlite3.Connection, id_agenda: str) -> None:
    with conn:
        _tabelas(conn)
        cursor = conn.execute("DELETE FROM agenda_fontes WHERE id_agenda = ?", (id_agenda,))
    if cursor.rowcount == 0:
        raise ErroConta("essa agenda não estava marcada")


def fontes(conn: sqlite3.Connection) -> list[dict]:
    """The marked calendars, by name."""
    _tabelas(conn)
    return [{"id_agenda": i, "conta": c, "nome": n, "de_quem": d} for i, c, n, d in
            conn.execute("SELECT id_agenda, conta, nome, de_quem FROM agenda_fontes ORDER BY nome, id_agenda")]


def ler_cliente(arquivo: Path) -> tuple[str, str]:
    """The client id and secret of the JSON Google's console hands out for a Desktop app
    (``{"installed": {...}}``); any other file is refused without echoing what it holds."""
    try:
        corpo = json.loads(Path(arquivo).read_text(encoding="utf-8"))   # NOSONAR S8707: the path the operator typed on the server's own command line
    except (OSError, ValueError) as erro:
        raise ErroConta("não consegui ler o arquivo do cliente como JSON") from erro
    instalado = corpo.get("installed") if isinstance(corpo, dict) else None
    if not isinstance(instalado, dict):
        raise ErroConta('o arquivo não é de um cliente "App para computador" (Desktop app): falta a chave "installed"; '
                        "crie esse tipo de cliente no console do Google")
    client_id, segredo = instalado.get("client_id"), instalado.get("client_secret")
    if not (isinstance(client_id, str) and client_id and isinstance(segredo, str) and segredo):
        raise ErroConta("o arquivo do cliente não traz client_id e client_secret")
    return client_id, segredo


def _volta(estado: str):
    """A handler class that records what the browser brings back: the code when the ``state`` is the
    one that was asked, otherwise a refusal; requests without ``code``, ``error`` or ``state`` (a
    favicon) are answered 404 and do not count."""

    class Volta(BaseHTTPRequestHandler):
        timeout = MUDA

        def do_GET(self):
            consulta = parse_qs(urlsplit(self.path).query)
            if not {"code", "error", "state"} & consulta.keys():
                self._responder(404, "Nada aqui.")
                return
            codigo = consulta.get("code", [""])[0]
            if consulta.get("state") == [estado] and codigo and "error" not in consulta:
                self.server.codigo = codigo
                self._responder(200, _PAGINA_OK)
            else:
                self.server.recusada = True
                self._responder(400, _PAGINA_RECUSA)

        def _responder(self, status: int, texto: str) -> None:
            corpo = texto.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)

        def log_message(self, *_):
            """Silent: the request line carries the code."""

    return Volta


class _Servidor(HTTPServer):
    """Refuses a port already in use: with HTTPServer's address reuse, Windows would bind it anyway
    and the browser's return could land on the other program."""
    allow_reuse_address = False


def esperar_volta(porta: int, estado: str, ao_pronto, espera: float = ESPERA) -> tuple[str, str]:
    """Listen on 127.0.0.1:<porta> (0 picks a free one), call ``ao_pronto(redirect)`` once it listens
    and serve one callback. Answers ``(codigo, redirect)``; a wrong or missing ``state``, a refusal
    or the wait (<espera> seconds) running out is an ``ErroConta``."""
    try:
        servidor = _Servidor(("127.0.0.1", porta), _volta(estado))
    except (OSError, OverflowError) as erro:
        raise ErroConta(f"não consegui abrir a porta {porta} deste computador ({erro})") from erro
    with servidor:
        servidor.codigo, servidor.recusada, servidor.timeout = None, False, 1.0
        redirect = f"http://127.0.0.1:{servidor.server_address[1]}/"
        ao_pronto(redirect)
        limite = time.monotonic() + espera
        while servidor.codigo is None and not servidor.recusada and time.monotonic() < limite:
            servidor.handle_request()
    if servidor.recusada:
        raise ErroConta("a autorização foi recusada, ou o link foi copiado incompleto (o terminal pode cortar o "
                        "fim): copie o link inteiro e tente de novo; nada mudou")
    if servidor.codigo is None:
        raise ErroConta("o navegador não voltou a tempo; nada mudou")
    return servidor.codigo, redirect
