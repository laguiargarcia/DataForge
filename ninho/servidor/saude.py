"""How the house's machinery last ran, for the admin panel (df-fghwr): ``GET /api/admin/saude``.

Two files written elsewhere and only read here, each on every request:
- the backup job's ``backup.json``, beside the pipeline's notices (``ninho.financas.avisos.backup``);
- ``NINHO_DEPLOY``, the ``deploy.json`` that ``scripts/prod/deploy.sh`` rewrites at the start and the end of
  each deploy (``scripts/prod/deploy_status.py record``); ``start-ninho.ps1`` sets it in prod.

The route hands out what each file says; how old is too old is the screen's (``ninho/telas/src/admin/saudeLogica.ts``).
A file that is missing or not readable right now is ``null``, never an error: the panel still shows the rest.
"""
import json
import os
from pathlib import Path

from fastapi import APIRouter

from ninho.financas import avisos
from ninho.financas.rotas import Workspace

rotas = APIRouter(prefix="/api/admin")

TAMANHO_SHA = 40


def _sha(texto: object) -> str | None:
    if not isinstance(texto, str) or len(texto) != TAMANHO_SHA:
        return None
    return texto if all(c in "0123456789abcdef" for c in texto) else None


def _momento(gravado: object) -> dict | None:
    """``{sha, em}`` of a deploy, or None when the record is not one."""
    if not isinstance(gravado, dict):
        return None
    sha, em = _sha(gravado.get("sha")), avisos.instante(gravado.get("em"))
    return {"sha": sha, "em": em} if sha and em else None


def _com_codigo(gravado: object) -> dict | None:
    """``{sha, em, codigo}`` of a try; ``codigo`` null while it runs or when it never reached its end."""
    momento = _momento(gravado)
    if momento is None or not isinstance(gravado, dict):
        return None
    codigo = gravado.get("codigo")
    return {**momento, "codigo": codigo if isinstance(codigo, int) and not isinstance(codigo, bool) else None}


def deploy() -> dict | None:
    """What ``deploy.json`` says: ``sucesso`` (the last deploy that went through), ``tentativa`` (the last
    try), ``falha`` (the last try that failed and is not tried again, until a deploy goes through) and
    ``pendente_desde`` (since when prod has not followed main). None without the file or ``NINHO_DEPLOY``."""
    arquivo = os.environ.get("NINHO_DEPLOY")  # noqa: TID251 -- ninho reads its own environment; dataforge.compat is the engine's
    try:
        gravado = json.loads(Path(arquivo).read_text(encoding="utf-8", errors="replace")) if arquivo else None
    except (OSError, ValueError):
        return None
    if not isinstance(gravado, dict):
        return None
    return {"sucesso": _momento(gravado.get("sucesso")), "tentativa": _com_codigo(gravado.get("tentativa")),
            "falha": _com_codigo(gravado.get("falha")), "pendente_desde": avisos.instante(gravado.get("pendente_desde"))}


@rotas.get("/saude")
def saude(workspace: Workspace) -> dict:
    """The last backup and the last deploy, each as its file says, null when there is none. Admin only."""
    return {"backup": avisos.backup(workspace), "deploy": deploy()}
