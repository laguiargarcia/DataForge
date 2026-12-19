"""Whose each account is (docs/architecture-v2/people-and-visibility.md, "Finances per person").

The mark lives in the table ``contas_donos`` of the edits database, one row per account the admin
marked; an account without one is of the person who connected the item that brought it (df-qrc49.5).
The accounts themselves are the published ``dim_account``. Only the admin's routes and the
one-time command write it. Setting, changing or clearing an owner is an edit: it adds 1 to the
version of the person who gets the account and of the one who loses it, so "apply" publishes it.

An ``account_uuid`` carries real digits: no message or log of this module holds one.
"""
from pathlib import Path

from ninho.financas import edicoes, leitura
from ninho.financas.regras import edicao, itens


def listar(workspace: Path, financistas: list[str]) -> dict:
    """``contas``: every published account with ``pessoa_id``, the id of its owner (the mark, else the
    person of the item that brought it), or None when it has neither; ``pendente``: some account's owner
    differs from the one the pipeline last stamped on it, so it waits for a run (the daily one, or an
    "apply")."""
    contas = leitura.contas_publicadas(workspace)
    publicados = leitura.donos_publicados(workspace)
    with edicoes.aberto(workspace, financistas) as conn:
        donos = itens.donos_das_contas(conn, leitura.itens_das_contas(workspace))
    listadas = [{**conta, "pessoa_id": donos.get(conta["account_uuid"])} for conta in contas]
    return {"contas": listadas,
            "pendente": any(c["pessoa_id"] != publicados.get(c["account_uuid"]) for c in listadas)}


def marcar(workspace: Path, financistas: list[str], conta: str, pessoa: str | None, autor: str) -> None:
    """Say the account is the person's (None: nobody's); ``autor`` is who said it, for the history. The
    account must be a published one; whether the person exists is the caller's to check, this module does
    not know the people."""
    if conta not in {c["account_uuid"] for c in leitura.contas_publicadas(workspace)}:
        raise edicoes.Recusa("ausente", "essa conta não existe")
    with edicoes.aberto(workspace, financistas) as conn:
        edicao.marcar_dono(conn, conta, pessoa, autor)


def marcar_sem_dono(workspace: Path, financistas: list[str], pessoa: str) -> int:
    """The one-time step: every published account nobody owns becomes the person's. How many did."""
    contas = [c["account_uuid"] for c in leitura.contas_publicadas(workspace)]
    with edicoes.aberto(workspace, financistas) as conn:
        return edicao.marcar_sem_dono(conn, contas, pessoa)
