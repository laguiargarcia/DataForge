"""The app database: everything a person typed. Only the house server writes to it (ADR 0006,
docs/architecture-v2/edits.md).

For now it holds the finance edits, each with an owner (a person's id), and is the SQLite file the workspace's pipeline reads as its
``edicao`` connection, so the pipeline sees an edit without a copy. The server creates the file and
its tables on first use; the pipeline opens it read-only.
"""
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import yaml

from ninho.financas import regras


def caminho(workspace: Path) -> Path:
    """The file of the workspace's ``edicao`` connection: the same entry the pipeline reads, so the
    server and the pipeline can never name two different files."""
    texto = (workspace / "connections" / "connections.yaml").read_text(encoding="utf-8")
    conexoes = yaml.safe_load(texto)  # noqa: TID251 -- ninho cannot import dataforge.yamlio; this small file is read once per request
    return workspace / conexoes["connections"]["edicao"]["path"]


@contextmanager
def aberto(workspace: Path, financistas: list[str]) -> Iterator[sqlite3.Connection]:
    """A connection of the server to the app database, created with its tables when missing.
    ``financistas`` are the ids of the people who have the finance module: a database still from before
    the edits had owners is migrated here, in one transaction, to the one person of the list, and the
    open is refused (``edicao.Recusa``, nothing changed) when there is not exactly one."""
    conn = regras.edicao(workspace).abrir(caminho(workspace), financistas)
    try:
        yield conn
    finally:
        conn.close()
