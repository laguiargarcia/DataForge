"""The server's client of Pluggy (df-qrc49.6): the connect token the screen opens Pluggy Connect with, one
item, the accounts of an item, and deleting an item. Plain httpx, no FastAPI and no database. The fetch of
the pipeline has its own client (``scripts/functions/functions.py``), which this one does not replace.

``CLIENT_ID`` and ``CLIENT_SECRET`` come from the ``.env`` of the workspace's state folder, the same the fetch reads.
Keys, item ids and what Pluggy answers are real values: an error of this module says the route and the
status, never a key, an id or a body.
"""
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx
from dotenv import dotenv_values

from ninho.financas import pastas

MEU_PLUGGY = 200   # the connector the house connects: Meu Pluggy, the person's own Open Finance hub
_API = "https://api.pluggy.ai"
_TIMEOUT = 20.0
_AUSENTE = 404


class ErroPluggy(Exception):
    """A call to Pluggy failed: an error status, an answer that is not what was expected, or no answer
    at all (``status`` 0). ``rota`` is the call with the id left out. The only exception this module raises."""

    def __init__(self, rota: str, status: int):
        self.rota = rota
        self.status = status
        super().__init__(f"o Pluggy respondeu {status} a {rota}" if status else f"o Pluggy não respondeu a {rota}")


class SemChaves(Exception):
    """The ``.env`` of the state folder has no ``CLIENT_ID`` or no ``CLIENT_SECRET``."""


def _cliente() -> httpx.Client:
    return httpx.Client(base_url=_API, timeout=_TIMEOUT)


class Pluggy:
    """The calls of one request of the server, under one API key (``aberto``)."""

    def __init__(self, cliente: httpx.Client, chave: str):
        self._cliente = cliente
        self._chave = chave

    def _pedir(self, metodo: str, caminho: str, rota: str, *, aceita_ausente: bool = False, **args) -> dict | None:
        """The JSON object of the answer; None for a 404 when ``aceita_ausente``."""
        try:
            resposta = self._cliente.request(metodo, caminho, headers={"X-API-KEY": self._chave} if self._chave else None, **args)
        except httpx.HTTPError as erro:
            raise ErroPluggy(rota, 0) from erro
        if aceita_ausente and resposta.status_code == _AUSENTE:
            return None
        return _objeto(resposta, rota)

    def connect_token(self, pessoa: str, retorno: str | None) -> str:
        """A token Pluggy Connect opens with, tagged with the person (``clientUserId``), which the item it
        creates keeps. ``retorno``: where the bank's login comes back to on a phone (``oauthRedirectUri``).
        Never ``avoidDuplicates``: with it Pluggy refuses every new Meu Pluggy item while the app has one."""
        opcoes = {"clientUserId": pessoa} | ({"oauthRedirectUri": retorno} if retorno else {})
        rota = "POST /connect_token"
        token = self._pedir("POST", "/connect_token", rota, json={"options": opcoes}).get("accessToken")
        if not isinstance(token, str) or not token:
            raise ErroPluggy(rota, 200)
        return token

    def item(self, item_id: str) -> dict | None:
        """The item as Pluggy has it, or None when it knows no such item."""
        return self._pedir("GET", f"/items/{item_id}", "GET /items/{id}", aceita_ausente=True)

    def contas(self, item_id: str) -> list[dict]:
        """The accounts of an item, as Pluggy has them, each with its ``id``; none for an item Pluggy no longer has."""
        rota = "GET /accounts"
        corpo = self._pedir("GET", "/accounts", rota, aceita_ausente=True, params={"itemId": item_id})
        if corpo is None:
            return []
        linhas = corpo.get("results")
        if not isinstance(linhas, list):
            raise ErroPluggy(rota, 200)
        return [linha for linha in linhas if isinstance(linha, dict) and isinstance(linha.get("id"), str)]

    def apagar(self, item_id: str) -> None:
        """Delete the item at Pluggy; one it no longer has is already deleted. Any success counts, whatever
        the body: nothing of the answer is used."""
        rota = "DELETE /items/{id}"
        try:
            resposta = self._cliente.request("DELETE", f"/items/{item_id}", headers={"X-API-KEY": self._chave})
        except httpx.HTTPError as erro:
            raise ErroPluggy(rota, 0) from erro
        if not resposta.is_success and resposta.status_code != _AUSENTE:
            raise ErroPluggy(rota, resposta.status_code)


def _objeto(resposta: httpx.Response, rota: str) -> dict:
    if not resposta.is_success:
        raise ErroPluggy(rota, resposta.status_code)
    try:
        corpo = resposta.json()
    except ValueError:
        corpo = None
    if not isinstance(corpo, dict):
        raise ErroPluggy(rota, resposta.status_code)
    return corpo


@contextmanager
def aberto(workspace: Path) -> Iterator[Pluggy]:
    """Pluggy for one request: reads the keys of the workspace's state folder and asks for an API key."""
    valores = dotenv_values(pastas.estado(workspace) / ".env")
    client_id, segredo = valores.get("CLIENT_ID"), valores.get("CLIENT_SECRET")
    if not client_id or not segredo:
        raise SemChaves("o .env das finanças não tem CLIENT_ID e CLIENT_SECRET do Pluggy")
    with _cliente() as cliente:
        rota = "POST /auth"
        chave = Pluggy(cliente, "")._pedir("POST", "/auth", rota, json={"clientId": client_id, "clientSecret": segredo}).get("apiKey")
        if not isinstance(chave, str) or not chave:
            raise ErroPluggy(rota, 200)
        yield Pluggy(cliente, chave)
