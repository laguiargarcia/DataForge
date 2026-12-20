"""Whose each account is (docs/architecture-v2/people-and-visibility.md, "Finances per person").

The mark lives in the table ``contas_donos`` of the edits database, one row per account the admin
marked; an account without one is of the person who connected the item that brought it (df-qrc49.5).
The accounts themselves are the published ``dim_account``. Only the admin's routes and the
one-time command write it. Setting, changing or clearing a mark is an edit of the person who gets
the account and of the one who loses it (the item's person, when the account had or is left with no
mark): it adds 1 to the version of each, so "apply" publishes it.

An ``account_uuid`` carries real digits: no message or log of this module holds one.
"""
from pathlib import Path

from ninho.financas import edicoes, leitura
from ninho.financas.regras import edicao, itens


def listar(workspace: Path, financistas: list[str]) -> dict:
    """``contas``: every published account with ``pessoa_id``, the id of its owner (the mark, else the
    person of the item that brought it), or None when it has neither, and ``pessoa_do_item``, the person the
    account goes back to when its mark is taken away (None: nobody connected its item); ``pendente``: some account's owner
    differs from the one the pipeline last stamped on it, so it waits for a run (the daily one, or an
    "apply")."""
    contas = leitura.contas_publicadas(workspace)
    publicados = leitura.donos_publicados(workspace)
    do_item = leitura.itens_das_contas(workspace)
    with edicoes.aberto(workspace, financistas) as conn:
        donos = itens.donos_das_contas(conn, do_item)
        dos_itens = itens.pelos_itens(conn, do_item)
    listadas = [{**conta, "pessoa_id": donos.get(conta["account_uuid"]), "pessoa_do_item": dos_itens.get(conta["account_uuid"])}
                for conta in contas]
    return {"contas": listadas,
            "pendente": any(c["pessoa_id"] != publicados.get(c["account_uuid"]) for c in listadas)}


def marcar(workspace: Path, financistas: list[str], conta: str, pessoa: str | None, autor: str) -> str | None:
    """Mark the account as the person's, or take the mark away (None): the account is then of the person
    who connected the item that brought it, or nobody's when no one did. ``autor`` is who said it, for the
    history. Answers the owner the account has now. The account must be a published one; whether the
    person exists is the caller's to check, this module does not know the people."""
    if conta not in {c["account_uuid"] for c in leitura.contas_publicadas(workspace)}:
        raise edicoes.Recusa("ausente", "essa conta não existe")
    do_item = leitura.itens_das_contas(workspace).get(conta)
    with edicoes.aberto(workspace, financistas) as conn:
        da_pessoa_do_item = itens.pelos_itens(conn, {conta: do_item}).get(conta)
        edicao.marcar_dono(conn, conta, pessoa, autor, da_pessoa_do_item)
    return pessoa or da_pessoa_do_item


def marcar_sem_dono(workspace: Path, financistas: list[str], pessoa: str) -> int:
    """The one-time step: every published account nobody owns (no mark, and no item of a person brought
    it) becomes the person's. How many did."""
    contas = [c["account_uuid"] for c in leitura.contas_publicadas(workspace)]
    do_item = leitura.itens_das_contas(workspace)
    with edicoes.aberto(workspace, financistas) as conn:
        com_dono = itens.pelos_itens(conn, do_item)
        return edicao.marcar_sem_dono(conn, [conta for conta in contas if conta not in com_dono], pessoa)
