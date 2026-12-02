"""The pending notices of the pipeline, read-only (docs/architecture-v2/operations.md, "Notice of a failure").

The pipeline writes one JSON line per notice in ``pendentes.jsonl`` under the workspace's ``avisos``
connection and is the only one that writes or clears it (the file and its format:
docs/caixas/casa.pipeline.validation.md, "The pending notices file"). The server only reads it, and
hands out only the fields below, so nothing else a line may carry reaches a screen.
"""
import json
from datetime import datetime
from pathlib import Path

import yaml

ARQUIVO = "pendentes.jsonl"
ULTIMA_BOA = "ultima_rodada_boa.json"   # beside it: when the last run where nothing failed ended
# What a notice is made of: the kind and the stable key always; the rest is optional: a data notice
# adds its check, rule and count, a failed run's adds the tasks that failed.
TEXTOS = ("kind", "key", "check", "rule", "tasks", "date")
OBRIGATORIOS = ("kind", "key")


def caminho(workspace: Path, arquivo: str = ARQUIVO) -> Path:
    """A file of the ``avisos`` entry of the workspace's connections, the one the pipeline writes: the notices by default."""
    texto = (workspace / "connections" / "connections.yaml").read_text(encoding="utf-8")
    conexoes = yaml.safe_load(texto)  # noqa: TID251 -- ninho cannot import dataforge.yamlio; this small file is read once per request
    return workspace / conexoes["connections"]["avisos"]["path"] / arquivo


def _aviso(linha: str) -> dict | None:
    """The notice of one line, or None for a line that is not one (blank, cut short, of another shape)."""
    try:
        bruto = json.loads(linha)
    except ValueError:
        return None
    if not isinstance(bruto, dict) or not all(isinstance(bruto.get(c), str) for c in OBRIGATORIOS):
        return None
    aviso = {c: bruto[c] for c in TEXTOS if isinstance(bruto.get(c), str)}
    if isinstance(bruto.get("count"), int) and not isinstance(bruto["count"], bool):
        aviso["count"] = bruto["count"]
    return aviso


def pendentes(workspace: Path) -> list[dict]:
    """The notices pending now, in the file's order; none when no run has written the file yet."""
    arquivo = caminho(workspace)
    if not arquivo.is_file():
        return []
    linhas = arquivo.read_text(encoding="utf-8", errors="replace").splitlines()
    return [aviso for aviso in map(_aviso, linhas) if aviso is not None]


def ultima_rodada_boa(workspace: Path) -> str | None:
    """The instant the last good run of the pipeline ended, as ISO text with its time zone; None when
    no run has recorded one, when the file does not hold such an instant, or when it cannot be read
    right now (on Windows, while the pipeline moves a new one onto it): the notices still go out. A run
    that never starts leaves no notice, so this is how a screen tells that the data is old (df-8x0m.23.69)."""
    arquivo = caminho(workspace, ULTIMA_BOA)
    if not arquivo.is_file():
        return None
    try:
        instante = datetime.fromisoformat(json.loads(arquivo.read_text(encoding="utf-8", errors="replace"))["finished_at"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return instante.isoformat() if instante.tzinfo else None
