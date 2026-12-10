"""Where the server finds the files of the GetFinance workspace (df-8x0m.23.14.13.5).

The workspace folder (``NINHO_WORKSPACE``) holds the code: ``workspace.yaml`` and
``connections/connections.yaml``. Its files of prod (the lake, the notices, the app database the
``banco_app`` connection names) live in the state folder, ``NINHO_FINANCAS_ESTADO``, the folder the
engine passes the pipeline as ``DATAFORGE_WORKSPACE_STATE``. Unset, the state folder is the workspace
itself, as before. Every connection path of ``connections.yaml`` is relative to the state folder,
the same base the pipeline joins it to.
"""
import os
from pathlib import Path

import yaml

ESTADO = "NINHO_FINANCAS_ESTADO"


def _definido() -> str | None:
    """``NINHO_FINANCAS_ESTADO``, or None when unset or empty."""
    return os.environ.get(ESTADO) or None  # noqa: TID251 -- ninho reads its own environment; dataforge.compat is the engine's


def estado(workspace: Path) -> Path:
    """The state folder of ``workspace``: ``NINHO_FINANCAS_ESTADO`` when set, else the workspace."""
    pasta = _definido()
    return Path(pasta) if pasta else workspace


def recusa(workspace: Path, banco_do_app: Path) -> str | None:
    """Why the state folder cannot be used, or None. With ``NINHO_FINANCAS_ESTADO`` set, the folder must
    exist and its ``banco_app`` must be ``banco_do_app`` (the file of ``NINHO_BANCO``): a state folder at
    another depth than the workspace would have the connection name another file, and opening the edits
    would create an empty database there. Every entry that opens the edits asks this first."""
    if _definido() is None:
        return None
    if not estado(workspace).is_dir():
        return f"{ESTADO} não é uma pasta"
    if conexao(workspace, "banco_app").resolve() != banco_do_app.resolve():
        return f"o banco_app das conexões, na pasta de {ESTADO}, não é o arquivo de NINHO_BANCO"
    return None


def conexao(workspace: Path, nome: str) -> Path:
    """The path of the connection ``nome``: read from the workspace's ``connections.yaml``, joined to its state folder."""
    texto = (workspace / "connections" / "connections.yaml").read_text(encoding="utf-8")
    conexoes = yaml.safe_load(texto)["connections"]  # noqa: TID251 -- ninho cannot import dataforge.yamlio; this small file is read once per request
    return estado(workspace) / conexoes[nome]["path"]
