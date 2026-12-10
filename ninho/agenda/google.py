"""The client of Google Calendar: swap an authorization code for a token, renew the access, list the
calendars and the events of a window. Read only (one scope), plain httpx, no FastAPI and no database.
Dates stay the text Google sent: the server converts no time zone."""
from urllib.parse import quote, urlencode

import httpx

ESCOPO = "https://www.googleapis.com/auth/calendar.readonly"
_AUTORIZACAO = "https://accounts.google.com/o/oauth2/v2/auth"
_TOKEN = "https://oauth2.googleapis.com/token"
_API = "https://www.googleapis.com/calendar/v3"
_TIMEOUT = 20.0
_POR_PAGINA = 250
_SEM_PERMISSAO = 403


class ErroGoogle(Exception):
    """Google answered with an error: the status and the message of its body."""

    def __init__(self, status: int, mensagem: str):
        self.status = status
        self.mensagem = mensagem
        super().__init__(f"Google respondeu {status}: {mensagem}")


def url_de_autorizacao(client_id: str, redirect: str, estado: str) -> str:
    """The address where the person authorizes the read access; asks for offline access so Google
    hands out a refresh token."""
    parametros = {"client_id": client_id, "redirect_uri": redirect, "response_type": "code", "scope": ESCOPO,
                  "access_type": "offline", "prompt": "consent", "state": estado}
    return f"{_AUTORIZACAO}?{urlencode(parametros)}"


def _mensagem(resposta: httpx.Response) -> str:
    try:
        corpo = resposta.json()
    except ValueError:
        return resposta.text or resposta.reason_phrase
    erro = corpo.get("error") if isinstance(corpo, dict) else None
    if isinstance(erro, dict):
        return erro.get("message") or str(erro)
    if erro:
        detalhe = corpo.get("error_description")
        return f"{erro}: {detalhe}" if detalhe else str(erro)
    return resposta.text


def _checar(resposta: httpx.Response) -> dict:
    if resposta.is_success:
        return resposta.json()
    mensagem = _mensagem(resposta)
    if resposta.status_code == _SEM_PERMISSAO:
        mensagem += " (confira se a Google Calendar API está ativada no projeto do Google Cloud)"
    raise ErroGoogle(resposta.status_code, mensagem)


def _pedir(cliente: httpx.Client | None, metodo: str, url: str, **args) -> dict:
    if cliente is not None:
        return _checar(cliente.request(metodo, url, timeout=_TIMEOUT, **args))
    with httpx.Client(timeout=_TIMEOUT) as novo:
        return _checar(novo.request(metodo, url, **args))


def _token(cliente: httpx.Client | None, dados: dict) -> dict:
    return _pedir(cliente, "POST", _TOKEN, data=dados)


def trocar_codigo(client_id: str, client_secret: str, codigo: str, redirect: str,
                  cliente: httpx.Client | None = None) -> str:
    """Swap the authorization code for the refresh token."""
    corpo = _token(cliente, {"grant_type": "authorization_code", "code": codigo, "client_id": client_id,
                             "client_secret": client_secret, "redirect_uri": redirect})
    if not corpo.get("refresh_token"):
        raise ErroGoogle(200, "o Google não mandou o refresh token; autorize de novo com a tela de consentimento")
    return corpo["refresh_token"]


def acesso(client_id: str, client_secret: str, refresh_token: str, cliente: httpx.Client | None = None) -> str:
    """A fresh access token from the refresh token."""
    return _token(cliente, {"grant_type": "refresh_token", "refresh_token": refresh_token,
                            "client_id": client_id, "client_secret": client_secret})["access_token"]


def _paginas(cliente: httpx.Client | None, token: str, caminho: str, parametros: dict):
    """Every item of a list of the API, following nextPageToken."""
    pagina = None
    while True:
        consulta = dict(parametros, **({"pageToken": pagina} if pagina else {}))
        corpo = _pedir(cliente, "GET", f"{_API}{caminho}", params=consulta,
                       headers={"Authorization": f"Bearer {token}"})
        yield from corpo.get("items", [])
        pagina = corpo.get("nextPageToken")
        if not pagina:
            return


def agendas(token: str, cliente: httpx.Client | None = None) -> list[dict]:
    """The calendars the account sees: id, nome, papel."""
    itens = _paginas(cliente, token, "/users/me/calendarList", {"maxResults": _POR_PAGINA})
    return [{"id": i["id"], "nome": i.get("summary", ""), "papel": i.get("accessRole", "")} for i in itens]


def _evento(item: dict) -> dict:
    inicio, fim = item.get("start", {}), item.get("end", {})
    return {"id": item["id"], "titulo": item.get("summary", ""),
            "inicio": inicio.get("dateTime") or inicio.get("date", ""),
            "fim": fim.get("dateTime") or fim.get("date", ""),
            "dia_inteiro": "date" in inicio and "dateTime" not in inicio, "local": item.get("location", "")}


def eventos(token: str, id_agenda: str, de: str, ate: str, cliente: httpx.Client | None = None) -> list[dict]:
    """The events of a calendar between two RFC 3339 instants, repetitions expanded by Google,
    cancelled ones left out."""
    parametros = {"singleEvents": "true", "orderBy": "startTime", "timeMin": de, "timeMax": ate,
                  "maxResults": _POR_PAGINA}
    itens = _paginas(cliente, token, f"/calendars/{quote(id_agenda, safe='')}/events", parametros)
    return [_evento(i) for i in itens if i.get("status") != "cancelled"]
