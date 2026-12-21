"""The bank connections of the house (df-qrc49): the Pluggy items kept in the table ``financas_itens`` of
the app database (``ninho.financas.regras.itens``), which the fetch reads.

Connecting one (df-qrc49.6): the screen opens Pluggy Connect with a token tagged with the person logged in
(``pluggy.Pluggy.connect_token``) and hands the item it created to ``registrar``, which believes nothing the
screen said: it asks Pluggy what the item is and whose.

The connections of a person (df-qrc49.7): ``listar`` says how each one is from what the latest fetch
published, never by asking Pluggy; ``parar`` is the person saying she knows one stopped; ``desconectar``
deletes the item at Pluggy and takes it out of the fetch. An item taken out that Pluggy failed to delete stays
marked in the table and is tried again at the next connection or disconnection (``apagar_pendentes``, df-qrc49.15).

Refreshing one by hand (df-qrc49.13): Pluggy refuses the refresh of a Meu Pluggy item through the API, so the
person does it on the connection's page there (``pagina``), whose link she gives once (``ligar``).

An item id is a real value: no message, log or answer of this module holds one.
"""
import logging
import re
import sqlite3
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from ninho import banco
from ninho.financas import leitura
from ninho.financas.pluggy import MEU_PLUGGY, ErroPluggy, Pluggy
from ninho.financas.regras import contas as regras_contas
from ninho.financas.regras import edicao, itens

_log = logging.getLogger("ninho")
_NAO_E_SEU = "o Pluggy não tem um item seu com esse id"
_ATUALIZANDO, _ATUALIZADO = "UPDATING", "UPDATED"   # the status of an item at Pluggy while it loads and once it has its data
_ESPERA_DO_ITEM = 20.0     # seconds ``pronto`` waits for an item still updating
MEU_PLUGGY_PAGINAS = "https://passport.pluggy.ai"   # where a person sees and refreshes her connections of Meu Pluggy
_LINK_DA_CONEXAO = re.compile(r"https://passport\.pluggy\.ai/connections/([0-9A-Za-z-]{8,64})/?(?:[?#]\S*)?")
_PASSO_DA_ESPERA = 2.0     # seconds between two questions to Pluggy meanwhile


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
    one that exists: a file made here would hold this table alone, and the pipeline, finding a file, would read
    it for the edits tables it lacks."""
    arquivo = banco.caminho(workspace)
    if not arquivo.is_file():
        raise SemBanco("o banco do app ainda não existe")
    with closing(sqlite3.connect(arquivo)) as conn:
        yield conn


def _apagar_no_pluggy(api: Pluggy, item_id: str, quem: str) -> bool:
    """Delete an item the house does not keep, and say whether Pluggy did. A failure does not undo what was
    decided: it is logged (``quem`` names the item by its number, never its id), and the item stays at Pluggy,
    out of the fetch."""
    try:
        api.apagar(item_id)
    except ErroPluggy as erro:
        _log.warning("bancos: %s ficou no Pluggy, fora da coleta (%s)", quem, erro)
        return False
    return True


def _apagar_removido(conn: sqlite3.Connection, api: Pluggy, item: itens.Item, quem: str) -> bool:
    """Delete at Pluggy an item the table holds as removed, and keep in its row whether that is still owed."""
    apagou = _apagar_no_pluggy(api, item.item_id, quem)
    itens.dever_apagar(conn, item.numero, not apagou)
    return apagou


def apagar_pendentes(conn: sqlite3.Connection, api: Pluggy) -> None:
    """Try again the removed items Pluggy failed to delete (df-qrc49.15): they hold real data there, out of the
    fetch, and nothing else lists them. Stops at the first that fails again: Pluggy is not answering."""
    for item in itens.a_apagar(conn):
        if not _apagar_removido(conn, api, item, f"o item {item.numero}, removido antes"):
            return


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
    return {"numero": ja.numero, "trocou": False, "novo": False}


def registrar(conn: sqlite3.Connection, workspace: Path, api: Pluggy, item_id: str, pessoa: str) -> dict:
    """Keep the item Pluggy Connect created for ``pessoa``: ``{numero, trocou, novo}``, ``novo`` false when the
    table already had it and nothing was written.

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
    item is refused and the new item deleted at Pluggy. An old item of hers that Pluggy no longer
    has lists no account to compare, and is recognized by the accounts it had published (``_do_mesmo_banco``).

    The same item of the same person again answers its number, ``trocou`` false: the phone hands the id
    twice (the address of the return and the widget of the tab that stayed open), one after the other or
    both at once."""
    ja = _ja_guardado(conn, item_id, pessoa)
    if ja is not None:
        return ja
    _conferir(api, item_id, pessoa)
    apagar_pendentes(conn, api)   # Pluggy has just answered
    velhos = _com_as_mesmas_contas(api, item_id, pessoa, leitura.contas_por_item(workspace),
                                   [item for item in itens.ler(conn) if item.estado != itens.REMOVIDO])
    try:
        if not velhos:
            return {"numero": itens.guardar(conn, item_id, pessoa), "trocou": False, "novo": True}
        numero = itens.trocar(conn, velhos[0].numero, item_id, tuple(velho.numero for velho in velhos[1:]))
    except edicao.Recusa as recusa:
        # The other request of the same item wrote first, while this one was asking Pluggy.
        ja = _ja_guardado(conn, item_id, pessoa)
        if ja is not None:
            return ja
        raise Recusa(recusa.motivo, str(recusa)) from recusa
    for velho in velhos:
        _apagar_removido(conn, api, velho, f"o item {velho.numero}, trocado por outro")
    return {"numero": numero, "trocou": True, "novo": True}


def pronto(api: Pluggy, item_id: str) -> bool:
    """Whether the item just kept has its data at Pluggy, to be fetched now. Right after the bank's login it is
    still updating for some seconds (df-qrc49.1): the answer waits for it, up to ``_ESPERA_DO_ITEM``, since a fetch
    before that would bring the bank by halves. Any other state than updated (a failed login, an item gone) is no."""
    limite = time.monotonic() + _ESPERA_DO_ITEM
    while True:
        status = (api.item(item_id) or {}).get("status")
        if status != _ATUALIZANDO or time.monotonic() >= limite:
            return status == _ATUALIZADO
        time.sleep(_PASSO_DA_ESPERA)


def _conferir(api: Pluggy, item_id: str, pessoa: str) -> None:
    """Refuse an item that is not one Pluggy Connect created for ``pessoa``. An item of someone else
    answers as one Pluggy does not know: the screen learns nothing about another person's item."""
    no_pluggy = api.item(item_id)
    if no_pluggy is None or no_pluggy.get("clientUserId") != pessoa:
        raise Recusa("ausente", _NAO_E_SEU)
    if (no_pluggy.get("connector") or {}).get("id") != MEU_PLUGGY:
        raise Recusa("invalido", "o item não é do Meu Pluggy")


def _do_mesmo_banco(novas: list[dict], publicadas: list[dict]) -> bool:
    """Whether an account of the new item is one of ``publicadas``, by kind and last 4 digits: a bank connected again
    after its item was deleted brings its accounts under new ids (df-26imq). The bank itself is not compared: another
    bank of hers with the same kind and digits (1 in 10,000) would take the gone item out of the fetch, which brought
    nothing any more; what it had published stays."""
    finais = {regras_contas.final(conta) for conta in novas} - {None}
    return any(regras_contas.final_do_uuid(conta["account_uuid"]) in finais for conta in publicadas)


def _com_as_mesmas_contas(api: Pluggy, item_id: str, pessoa: str, publicadas: dict[str, list[dict]],
                          na_coleta: list[itens.Item]) -> list[itens.Item]:
    """The items of the fetch that hold an account of the new item, all of ``pessoa``; one of another
    person refuses the new item and deletes it at Pluggy. An item of hers that Pluggy no longer has is
    compared by the accounts it had ``publicadas``; another person's is not, since 4 digits are too little to refuse
    a bank on, nor one still alive there, since they are too little to delete it on."""
    contas = api.contas(item_id)
    if not contas:
        raise Recusa("cedo", "o banco ainda está carregando as contas: tente de novo em instantes")
    ids = {conta["id"] for conta in contas}
    velhos = [outro for outro in na_coleta
              if ids & {conta["id"] for conta in api.contas(outro.item_id)}
              or (outro.pessoa == pessoa and _do_mesmo_banco(contas, publicadas.get(outro.item_id, []))
                  and api.item(outro.item_id) is None)]
    if any(velho.pessoa != pessoa for velho in velhos):
        _apagar_no_pluggy(api, item_id, "um item recusado, com conta de outra pessoa")
        raise Recusa("conflito", "uma conta desse banco já está conectada por outra pessoa da casa")
    return velhos


# How a connection is, for the screen. "esperando": no fetch saw it yet, or it had brought no data when one
# did (a bank just connected is still loading). "reconectar": Pluggy says the login failed, or no longer has the item
# (the pipeline's ITEM_GONE). "sem_atualizar": it brought nothing for more than a week (the pipeline's ``stale_item``).
# "parado": the same, and the person said she knows. "atualizado": none of those.
_PEDE_ATENCAO = {"sem_atualizar", "reconectar"}
_PEDE_RECONECTAR = {"LOGIN_ERROR", "NOT_FOUND"}


def _estado(item: itens.Item, coletado: dict | None) -> str:
    if coletado is None:
        return "esperando"
    if coletado["status"] in _PEDE_RECONECTAR:
        return "reconectar"
    if coletado["last_updated_at"] is None:
        return "esperando"
    if coletado["stale"]:
        return "parado" if item.estado == itens.PARADO else "sem_atualizar"
    return "atualizado"


def listar(conn: sqlite3.Connection, workspace: Path, pessoa: dict) -> dict:
    """``{bancos, atencao}``: the connections of ``pessoa`` in the fetch (every person's for the admin, to read),
    each with its number, whose it is, the bank's name, how it is (``_estado``), whether the person
    marked it as stopped, when it last brought data, whether its page at Meu Pluggy is known (``link``) and its accounts
    with the owner of each. ``atencao``:
    one of her own asks for her (``_PEDE_ATENCAO``). The state and the accounts are the latest run's."""
    coletados, contas = leitura.itens_coletados(workspace), leitura.contas_por_item(workspace)
    donos = itens.donos_das_contas(conn, {conta["account_uuid"]: item_id for item_id, do_item in contas.items() for conta in do_item})
    bancos = []
    for item in itens.ler(conn):
        if item.estado == itens.REMOVIDO or not (pessoa["admin"] or item.pessoa == pessoa["id"]):
            continue
        coletado, do_item = coletados.get(item.numero), contas.get(item.item_id, [])
        bancos.append({
            "numero": item.numero, "pessoa_id": item.pessoa, "banco": do_item[0]["institution"] if do_item else None,
            "estado": _estado(item, coletado), "parado_aceito": item.estado == itens.PARADO,
            "atualizado_em": coletado and coletado["last_updated_at"], "link": item.conexao is not None,
            "contas": [{"account_uuid": c["account_uuid"], "nome": c["name"], "pessoa_id": donos.get(c["account_uuid"])} for c in do_item],
        })
    return {"bancos": bancos,
            "atencao": any(b["pessoa_id"] == pessoa["id"] and b["estado"] in _PEDE_ATENCAO for b in bancos)}


def da_pessoa(conn: sqlite3.Connection, numero: int, pessoa: dict) -> itens.Item:
    """The item ``numero`` of the fetch, which must be of ``pessoa``. Another person's answers as one that is
    not there, the admin too: only who connected a bank stops or disconnects it."""
    item = next((item for item in itens.ler(conn) if item.numero == numero and item.estado != itens.REMOVIDO), None)
    if item is None or item.pessoa != pessoa["id"]:
        raise Recusa("ausente", "esse banco não está conectado")
    return item


def parar(conn: sqlite3.Connection, numero: int, parado: bool, pessoa: dict) -> None:
    """The person says she knows the connection stopped updating (or that it is back): it stays in the fetch."""
    da_pessoa(conn, numero, pessoa)
    try:
        itens.marcar_parado(conn, numero, parado)
    except edicao.Recusa as recusa:   # disconnected meanwhile
        raise Recusa(recusa.motivo, str(recusa)) from recusa


def ligar(conn: sqlite3.Connection, numero: int, link: str | None, pessoa: dict) -> None:
    """Keep the page of this connection at Meu Pluggy, which the person pasted once (df-qrc49.13): only the id of the
    link is kept (a real value, never in an answer or a log). None, or blank, forgets it. Refused when the link is not
    a connection's page there."""
    da_pessoa(conn, numero, pessoa)
    conexao = None
    if link and link.strip():
        achado = _LINK_DA_CONEXAO.fullmatch(link.strip())
        if achado is None:
            raise Recusa("invalido", "esse não é o link de uma conexão do Meu Pluggy")
        conexao = achado.group(1)
    try:
        itens.ligar(conn, numero, conexao)
    except edicao.Recusa as recusa:   # disconnected meanwhile
        raise Recusa(recusa.motivo, str(recusa)) from recusa


def pagina(conn: sqlite3.Connection, numero: int, pessoa: dict) -> str:
    """Where the person refreshes this connection by hand at Meu Pluggy: its own page when she gave the link, else the
    page that lists her connections."""
    conexao = da_pessoa(conn, numero, pessoa).conexao
    return f"{MEU_PLUGGY_PAGINAS}/connections/{conexao}" if conexao else f"{MEU_PLUGGY_PAGINAS}/"


def desconectar(conn: sqlite3.Connection, api: Pluggy, item: itens.Item) -> None:
    """Delete the item (one ``da_pessoa`` gave) at Pluggy and only then take it out of the fetch: a failure of
    Pluggy leaves it as it was (``ErroPluggy``). One Pluggy no longer has is already deleted. What the raw holds stays."""
    api.apagar(item.item_id)
    try:
        itens.remover(conn, item.numero)
    except edicao.Recusa:   # disconnected meanwhile: it is out, as asked
        return
    apagar_pendentes(conn, api)
