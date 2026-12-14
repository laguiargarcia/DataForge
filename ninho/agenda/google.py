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
_TOKEN_MORTO = "invalid_grant"   # the token endpoint's code for a refresh token expired or revoked


class ErroGoogle(Exception):
    """A call to Google failed: an error status with the message of its body, an answer that is not
    what was expected, or no answer at all (``status`` 0). The only exception this module raises.
    ``reautorizar``: the refresh token is dead and only authorizing again brings the account back;
    any other failure may pass by itself."""

    def __init__(self, status: int, mensagem: str, reautorizar: bool = False):
        self.status = status
        self.mensagem = mensagem
        self.reautorizar = reautorizar
        super().__init__(f"Google respondeu {status}: {mensagem}")


def url_de_autorizacao(client_id: str, redirect: str, estado: str) -> str:
    """The address where the person authorizes the read access; asks for offline access so Google
    hands out a refresh token."""
    parametros = {"client_id": client_id, "redirect_uri": redirect, "response_type": "code", "scope": ESCOPO,
                  "access_type": "offline", "prompt": "consent", "state": estado}
    return f"{_AUTORIZACAO}?{urlencode(parametros)}"


def _mensagem(resposta: httpx.Response) -> str:
    """What Google said went wrong; a body that is not its JSON error (a proxy's HTML page) is left
    out, and the status text stands in."""
    try:
        corpo = resposta.json()
    except ValueError:
        return resposta.reason_phrase
    erro = corpo.get("error") if isinstance(corpo, dict) else None
    if isinstance(erro, dict):
        return erro.get("message") or resposta.reason_phrase
    if erro:
        detalhe = corpo.get("error_description")
        return f"{erro}: {detalhe}" if detalhe else str(erro)
    return resposta.reason_phrase


def _checar(resposta: httpx.Response) -> dict:
    if resposta.is_success:
        try:
            corpo = resposta.json()
        except ValueError:
            corpo = None
        if not isinstance(corpo, dict):
            raise ErroGoogle(resposta.status_code, "a resposta não é o JSON esperado")
        return corpo
    mensagem = _mensagem(resposta)
    if resposta.status_code == _SEM_PERMISSAO:
        mensagem += " (confira se a Google Calendar API está ativada no projeto do Google Cloud)"
    raise ErroGoogle(resposta.status_code, mensagem, mensagem.startswith(_TOKEN_MORTO))


def _pedir(cliente: httpx.Client | None, metodo: str, url: str, **args) -> dict:
    try:
        if cliente is not None:
            return _checar(cliente.request(metodo, url, timeout=_TIMEOUT, **args))
        with httpx.Client(timeout=_TIMEOUT) as novo:
            return _checar(novo.request(metodo, url, **args))
    except httpx.HTTPError as erro:
        raise ErroGoogle(0, f"sem resposta ({type(erro).__name__})") from erro


def _campo(corpo: dict, campo: str) -> str:
    """One field of the answer of the token endpoint, which must come."""
    valor = corpo.get(campo)
    if not valor:
        raise ErroGoogle(200, f"o Google não mandou o {campo}")
    return valor


def trocar_codigo(client_id: str, client_secret: str, codigo: str, redirect: str,
                  cliente: httpx.Client | None = None) -> str:
    """Swap the authorization code for the refresh token. Refuses one that expires: Google sends
    refresh_token_expires_in only when the project is in 'Testing', whose token dies in 7 days."""
    corpo = _pedir(cliente, "POST", _TOKEN, data={"grant_type": "authorization_code", "code": codigo,
                                                  "client_id": client_id, "client_secret": client_secret,
                                                  "redirect_uri": redirect})
    if "refresh_token_expires_in" in corpo:
        raise ErroGoogle(200, f"o refresh token expira em {corpo['refresh_token_expires_in']} s: o projeto do Google"
                              " está em modo de teste; passe-o para Personal mode ou 'In production' e autorize de novo")
    return _campo(corpo, "refresh_token")


def acesso(client_id: str, client_secret: str, refresh_token: str, cliente: httpx.Client | None = None) -> str:
    """A fresh access token from the refresh token."""
    return _campo(_pedir(cliente, "POST", _TOKEN, data={"grant_type": "refresh_token", "refresh_token": refresh_token,
                                                         "client_id": client_id, "client_secret": client_secret}),
                  "access_token")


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
