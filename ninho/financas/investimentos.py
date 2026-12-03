"""The holdings of the house and the alias a person gives each one (df-jppv.5).

The holdings are the published ``report_investimentos_holdings``; the alias lives in the table
``apelidos_investimento`` of the edits database, a row per person and holding. Giving, changing or
removing one is an edit of the person logged in: it adds 1 to her version and "apply" publishes it
as the holding's name.
"""
from pathlib import Path

from ninho.financas import edicoes, leitura, regras


def listar(workspace: Path, pessoa: str, financistas: list[str]) -> dict:
    """Every published holding with ``apelido``, the alias the person saved (applied or not), or None;
    ``nome`` is the published name. ``investido`` is the sum of the ones that count in the Investido."""
    holdings = leitura.holdings_publicados(workspace)
    with edicoes.aberto(workspace, financistas) as conn:
        apelidos = regras.edicao(workspace).ler_apelidos(conn, pessoa)
    return {
        "holdings": [{**h, "apelido": apelidos.get(h["holding_uuid"])} for h in holdings],
        "investido": sum(h["valor"] or 0.0 for h in holdings if h["conta_no_investido"]),
    }


def apelidar(workspace: Path, pessoa: str, financistas: list[str], holding_uuid: str, apelido: str) -> None:
    """Give the holding the person's alias. The holding must be a published one."""
    _publicado(workspace, holding_uuid)
    edicoes.gravar(workspace, financistas, "salvar_apelido", pessoa, holding_uuid, apelido)


def tirar_apelido(workspace: Path, pessoa: str, financistas: list[str], holding_uuid: str) -> None:
    """Remove the person's alias: the holding goes back to the name the bank sends."""
    edicoes.gravar(workspace, financistas, "apagar_apelido", pessoa, holding_uuid)


def _publicado(workspace: Path, holding_uuid: str) -> None:
    if holding_uuid not in {h["holding_uuid"] for h in leitura.holdings_publicados(workspace)}:
        raise edicoes.Recusa("ausente", "esse investimento não existe")
