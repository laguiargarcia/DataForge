"""The bank connections of the house (df-qrc49): the Pluggy items kept in the table ``financas_itens`` of
the app database (``ninho.financas.regras.itens``), which the fetch reads instead of ``ITEM_IDS``.

An item id is a real value: no message or log of this module holds one.
"""
import sqlite3
from contextlib import closing
from pathlib import Path

from dotenv import dotenv_values

from ninho import banco
from ninho.financas import pastas
from ninho.financas.regras import itens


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
