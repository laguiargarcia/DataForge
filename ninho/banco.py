"""The app database: everything a person typed. Only the house server writes to it (ADR 0006,
docs/architecture-v2/edits.md).

Here: the finance edits, each with an owner (a person's id). They are in the file the workspace's
pipeline reads them from, so the pipeline sees an edit without a copy: the app database of the house
(the ``banco_app`` connection: on prod, the file of ``NINHO_BANCO``) once it holds their tables, and
``data/edicao.db`` (the ``edicao`` connection) until they are moved there (df-8x0m.23.14.10). The server
creates the file and its tables on first use; the pipeline opens it read-only.
"""
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import yaml

from ninho.financas.regras import edicao


def arquivos(workspace: Path) -> tuple[Path, Path]:
    """The two files the finance edits may be in, named by the workspace's connections: ``banco_app``
    (the app database) and ``edicao`` (``data/edicao.db``). The same two entries the pipeline reads,
    so the server and the pipeline can never name two different files."""
    texto = (workspace / "connections" / "connections.yaml").read_text(encoding="utf-8")
    conexoes = yaml.safe_load(texto)["connections"]  # noqa: TID251 -- ninho cannot import dataforge.yamlio; this small file is read once per request
    return workspace / conexoes["banco_app"]["path"], workspace / conexoes["edicao"]["path"]


def caminho(workspace: Path) -> Path:
    """The file where the finance edits are: the app database once it holds their tables, the
    ``edicao`` connection until then (``edicao.onde``)."""
    return edicao.onde(*arquivos(workspace))


@contextmanager
def aberto(workspace: Path, financistas: list[str]) -> Iterator[sqlite3.Connection]:
    """A connection of the server to the app database, created with its tables when missing.
    ``financistas`` are the ids of the people who have the finance module: a database still from before
    the edits had owners is migrated here, in one transaction, to the one person of the list, and the
    open is refused (``edicao.Recusa``, nothing changed) when there is not exactly one."""
    conn = edicao.abrir(caminho(workspace), financistas)
    try:
        yield conn
    finally:
        conn.close()
