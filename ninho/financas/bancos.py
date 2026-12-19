"""The bank connections of the house (df-qrc49): the Pluggy items kept in the table ``financas_itens`` of
the app database (``ninho.financas.regras.itens``), which the fetch reads instead of ``ITEM_IDS``.

Connecting one (df-qrc49.6): the screen opens Pluggy Connect with a token tagged with the person logged in
(``pluggy.Pluggy.connect_token``) and hands the item it created to ``registrar``, which believes nothing the
screen said: it asks Pluggy what the item is and whose.

An item id is a real value: no message or log of this module holds one.
"""
import logging
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from dotenv import dotenv_values

from ninho import banco
from ninho.financas import pastas
from ninho.financas.pluggy import MEU_PLUGGY, ErroPluggy, Pluggy
from ninho.financas.regras import itens
from ninho.financas.regras import edicao

_log = logging.getLogger("ninho")
_NAO_E_SEU = "o Pluggy não tem um item seu com esse id"


def _lista(valor: str | None) -> list[str]:
    return [parte.strip() for parte in (valor or "").split(",") if parte.strip()]


def importar_do_env(workspace: Path, pessoa: str) -> int:
    """The move from the ``.env`` to the table, asked at every start of the server: while the table has
    no row, each item of ``ITEM_IDS`` in the ``.env`` of the state folder becomes a row of ``pessoa``, one
    of ``ITEM_IDS_PARADOS`` as stopped. How many came in. Only into an app database that already exists:
    a file made here would hold this table alone, and the pipeline, finding a file, would read it for the
    edits tables it lacks. Leaves when the lines leave the ``.env`` (df-qrc49.12)."""
    arquivo = banco.caminho(workspace)
    if not arquivo.is_file():
        return 0
    valores = dotenv_values(pastas.estado(workspace) / ".env")
    ids = _lista(valores.get("ITEM_IDS"))
    if not ids:
        return 0
    with closing(sqlite3.connect(arquivo)) as conn:
        return itens.importar(conn, ids, _lista(valores.get("ITEM_IDS_PARADOS")), pessoa)


class Recusa(Exception):
    """A bank that cannot be connected, with the message for the screen. ``motivo``: "invalido", "conflito"
    or "ausente", as in the rules (``edicao.Recusa``), or "cedo" (the item lists no account yet: ask again)."""

    def __init__(self, motivo: str, mensagem: str):
        super().__init__(mensagem)
        self.motivo = motivo


class SemBanco(Exception):
    """The app database the workspace's ``banco_app`` names is not there yet."""


@contextmanager
def aberto(workspace: Path) -> Iterator[sqlite3.Connection]:
    """A connection for writing the items, to the file the fetch reads them from (``banco_app``). Only to
    one that exists, as in ``importar_do_env``."""
    arquivo = banco.caminho(workspace)
    if not arquivo.is_file():
        raise SemBanco("o banco do app ainda não existe")
    with closing(sqlite3.connect(arquivo)) as conn:
        yield conn


def _apagar_no_pluggy(api: Pluggy, item_id: str, quem: str) -> None:
    """Delete an item the house does not keep. A failure does not undo what was decided: it is logged
    (``quem`` names the item by its number, never its id), and the item stays at Pluggy, out of the fetch."""
    try:
        api.apagar(item_id)
    except ErroPluggy as erro:
        _log.warning("bancos: %s ficou no Pluggy, fora da coleta (%s)", quem, erro)


def _ja_guardado(conn: sqlite3.Connection, item_id: str, pessoa: str) -> dict | None:
    """The answer for an item the table already has, or None. Kept for ``pessoa``: its number, as the first
    time. Kept for someone else: refused as one Pluggy does not know, so nobody learns of another person's
    item. One she disconnected: refused, a bank comes back by connecting it again."""
    ja = next((item for item in itens.ler(conn) if item.item_id == item_id), None)
    if ja is None:
        return None
    if ja.pessoa != pessoa:
        raise Recusa("ausente", _NAO_E_SEU)
    if ja.estado == itens.REMOVIDO:
        raise Recusa("conflito", "esse item foi desconectado: conecte o banco de novo")
    return {"numero": ja.numero, "trocou": False}


def registrar(conn: sqlite3.Connection, api: Pluggy, item_id: str, pessoa: str) -> dict:
    """Keep the item Pluggy Connect created for ``pessoa``: ``{numero, trocou}``.

    The id reaches here from the screen (on a phone, from the address the bank's login came back to), so
    Pluggy is asked (``_conferir``): the item must exist, be of Meu Pluggy and carry the person's id as
    ``clientUserId``, else it is refused with nothing written and nothing deleted (it is not hers to delete).
    It need not be done updating (right after the login it still is), but it must already list its accounts:
    one with none is refused as too early ("cedo"), for the screen to ask again, since it could not be compared.

    Its accounts are then compared with those of every item in the fetch, asked to Pluggy now (the
    published tables may be a day old, and a bank connected twice would be read as two sets of accounts
    forever, df-plnmm). Authorizing a bank again creates a new item with the same accounts while the old
    one lives on, so: an account of an item of the same person makes it a reconnection (the new takes
    the old one's place, ``trocou``, and the old is deleted at Pluggy); an account of another person's
    item is refused and the new item deleted at Pluggy.

    The same item of the same person again answers its number, ``trocou`` false: the phone hands the id
    twice (the address of the return and the widget of the tab that stayed open), one after the other or
    both at once."""
    ja = _ja_guardado(conn, item_id, pessoa)
    if ja is not None:
        return ja
    _conferir(api, item_id, pessoa)
    velhos = _com_as_mesmas_contas(api, item_id, pessoa, [item for item in itens.ler(conn) if item.estado != itens.REMOVIDO])
    try:
        if not velhos:
            return {"numero": itens.guardar(conn, item_id, pessoa), "trocou": False}
        numero = itens.trocar(conn, velhos[0].numero, item_id, tuple(velho.numero for velho in velhos[1:]))
    except edicao.Recusa as recusa:
        # The other request of the same item wrote first, while this one was asking Pluggy.
        ja = _ja_guardado(conn, item_id, pessoa)
        if ja is not None:
            return ja
        raise Recusa(recusa.motivo, str(recusa)) from recusa
    for velho in velhos:
        _apagar_no_pluggy(api, velho.item_id, f"o item {velho.numero}, trocado por outro")
    return {"numero": numero, "trocou": True}


def _conferir(api: Pluggy, item_id: str, pessoa: str) -> None:
    """Refuse an item that is not one Pluggy Connect created for ``pessoa``. An item of someone else
    answers as one Pluggy does not know: the screen learns nothing about another person's item."""
    no_pluggy = api.item(item_id)
    if no_pluggy is None or no_pluggy.get("clientUserId") != pessoa:
        raise Recusa("ausente", _NAO_E_SEU)
    if (no_pluggy.get("connector") or {}).get("id") != MEU_PLUGGY:
        raise Recusa("invalido", "o item não é do Meu Pluggy")


def _com_as_mesmas_contas(api: Pluggy, item_id: str, pessoa: str, na_coleta: list[itens.Item]) -> list[itens.Item]:
    """The items of the fetch that hold an account of the new item, all of ``pessoa``; one of another
    person refuses the new item and deletes it at Pluggy."""
    contas = api.contas(item_id)
    if not contas:
        raise Recusa("cedo", "o banco ainda está carregando as contas: tente de novo em instantes")
    velhos = [outro for outro in na_coleta if contas & api.contas(outro.item_id)]
    if any(velho.pessoa != pessoa for velho in velhos):
        _apagar_no_pluggy(api, item_id, "um item recusado, com conta de outra pessoa")
        raise Recusa("conflito", "uma conta desse banco já está conectada por outra pessoa da casa")
    return velhos
