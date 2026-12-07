"""A person's holdings and the alias she gives each one (df-jppv.5).

The holdings are her rows of the published ``report_investimentos_holdings``; the alias lives in the table
``apelidos_investimento`` of the edits database, a row per person and holding. Giving, changing or
removing one is an edit of the person logged in: it adds 1 to her version and "apply" publishes it
as the holding's name.
"""
from pathlib import Path

from ninho.financas import edicoes, leitura
from ninho.financas.regras import edicao


def listar(workspace: Path, dono: str | None, financistas: list[str]) -> dict:
    """Every published holding of ``dono`` with ``apelido``, the alias she saved (applied or not), or None;
    ``nome`` is the published name. ``investido`` is the sum of the ones that count in the Investido.
    ``dono`` None lists the holdings nobody owns, which have no alias."""
    holdings = leitura.holdings_publicados(workspace, dono)
    apelidos = {}
    if dono is not None:
        with edicoes.aberto(workspace, financistas) as conn:
            apelidos = edicao.ler_apelidos(conn, dono)
    return {
        "holdings": [{**h, "apelido": apelidos.get(h["holding_uuid"])} for h in holdings],
        "investido": sum(h["valor"] or 0.0 for h in holdings if h["conta_no_investido"]),
    }


def apelidar(workspace: Path, pessoa: str, financistas: list[str], holding_uuid: str, apelido: str) -> None:
    """Give the holding the person's alias. The holding must be a published one of hers."""
    _publicado(workspace, holding_uuid, pessoa)
    edicoes.gravar(workspace, financistas, "salvar_apelido", pessoa, holding_uuid, apelido)


def tirar_apelido(workspace: Path, pessoa: str, financistas: list[str], holding_uuid: str) -> None:
    """Remove the person's alias: the holding goes back to the name the bank sends."""
    edicoes.gravar(workspace, financistas, "apagar_apelido", pessoa, holding_uuid)


def _publicado(workspace: Path, holding_uuid: str, pessoa: str) -> None:
    if holding_uuid not in {h["holding_uuid"] for h in leitura.holdings_publicados(workspace, pessoa)}:
        raise edicoes.Recusa("ausente", "esse investimento não existe")
