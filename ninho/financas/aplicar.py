""" "Apply": ask the engine for the job that redoes the categories and the numbers after an edit,
and follow that run (docs/architecture-v2/engine-interface.md). Also the fetch (``coletar``): what a bank just
connected, the Bancos screen's button and the Finanças screen opening ask for (``coletar_pela_tela``).

ninho talks to DataForge only through its command line: `run --detach` answers a run id, and
`run-state --wait` follows the run with one process. Starting the command costs about a second on
Windows, so a caller asks to wait instead of asking again and again (df-8x0m.23.17).

A request never runs what the run going already gives (df-8x0m.23.57): when the run that holds the
workspace is the apply's own job and was asked after the last edit or statement, the request follows it.
Else the request waits in the engine's queue, so its run reads everything saved before it; requests while
that run has not started share it (df-6p3iu).

The engine's home is ``NINHO_DATAFORGE_HOME`` when set, and the engine knows the workspace by the
name its ``workspace.yaml`` gives (the name it is registered under, df-7cyk); unset, the default
layout holds: the workspace is <home>/workspaces/<its folder's name> (df-8x0m.23.14.1).
"""
import json
import os
import subprocess
import sys
import sysconfig
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import yaml

JOB = "refazer"   # the daily job without the fetch (df-5exw.13): the apply and the statement upload ask for it
JOB_COLETA = "coleta"   # the fetch, only when Pluggy has something new, and all that follows it (df-7p0bm): what a bank
                         # just connected (df-qrc49.8), the Bancos screen's button and the Finanças screen opening ask for
# The Finanças screen asks for the fetch each time it opens: at most once in this time, since each check asks Pluggy and
# starts the engine (about a second on Windows). The Bancos button and a bank just connected have no floor.
PISO_DA_TELA = timedelta(minutes=10)
_JOBS_QUE_COLETAM = (JOB_COLETA, "finance_daily")   # a run of these holding the workspace is a fetch going on
_SAIDA_PEDIDO_INVALIDO = 2      # the engine's exit code for an invalid request or an unknown run id
_SAIDA_AINDA_RODANDO = 4        # `run-state --wait --timeout`: the time ran out before the run ended
_SEGUNDOS_DO_COMANDO = 120      # the command itself answering, beyond any wait asked of it
_AINDA_NA_FILA = ("pending", "waiting")   # the states of a run that has not started
_PEDIDA: dict[Path, str] = {}   # per workspace, the run of JOB last asked here
# Per workspace, when a fetch run last started from here, and its id. In this server's memory: a restart forgets it,
# which costs at most one check more, of seconds.
_COLETADA: dict[Path, tuple[datetime, str]] = {}
_FOLGA = timedelta(seconds=1)   # the edits keep whole seconds (``editado_em``): within that second, it may be after
_TRAVA = threading.Lock()


class SemMotor(Exception):
    """The engine did not answer as the contract says: not installed, crashed, or not JSON."""


class Desconhecida(Exception):
    """The engine knows no run with that id."""


def _comando() -> list[str]:
    """The tokens that start DataForge: ``NINHO_DATAFORGE`` when set, else the `dataforge` installed
    next to this interpreter."""
    definido = os.environ.get("NINHO_DATAFORGE")  # noqa: TID251 -- ninho reads its own environment; dataforge.compat is the engine's
    if definido:
        return [definido]
    script = Path(sysconfig.get_path("scripts")) / ("dataforge.exe" if os.name == "nt" else "dataforge")
    return [str(script)] if script.is_file() else [sys.executable, "-m", "dataforge.cli"]


def _motor(workspace: Path) -> tuple[Path, str]:
    """The engine's home and the name it knows the workspace by: ``NINHO_DATAFORGE_HOME`` and the
    name the workspace's ``workspace.yaml`` gives, when that variable is set."""
    home = os.environ.get("NINHO_DATAFORGE_HOME")  # noqa: TID251 -- ninho reads its own environment; dataforge.compat is the engine's
    if not home:
        return workspace.parents[1], workspace.name   # the default layout: <home>/workspaces/<folder name>
    declarado = yaml.safe_load((workspace / "workspace.yaml").read_text(encoding="utf-8"))  # noqa: TID251 -- ninho cannot import dataforge.yamlio; this small file is read once per request
    return Path(home), declarado["name"]


def _chamar(workspace: Path, argumentos: list[str], espera: float = 0) -> tuple[int, dict]:
    """Run one engine command for this workspace; its exit code and the JSON object it printed."""
    ambiente = {**os.environ, "DATAFORGE_HOME": str(_motor(workspace)[0])}  # noqa: TID251 -- the child gets this process's environment plus the engine's home
    try:
        feito = subprocess.run([*_comando(), *argumentos], env=ambiente, capture_output=True, text=True,
                               encoding="utf-8", timeout=_SEGUNDOS_DO_COMANDO + espera, check=False)
        resposta = json.loads(feito.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError) as erro:
        raise SemMotor(f"{type(erro).__name__}: {erro}") from erro
    if not isinstance(resposta, dict):
        raise SemMotor(f"resposta inesperada: {resposta!r}")
    return feito.returncode, resposta


def pedir(workspace: Path, mudou_em: datetime | None) -> dict:
    """Ask for the apply job; the engine's answer, with the run id to follow: a run that reads everything saved
    until ``mudou_em`` (the last edit or statement; None before the first). The run that holds the workspace
    when it does the apply's work and was asked after that, since a new run would give the same (df-8x0m.23.57;
    the answer is then ``run-state``'s); the run asked here before, while it has not started; else a new run,
    which waits in the engine's queue while another one holds the workspace (df-6p3iu)."""
    with _TRAVA:
        anterior = _PEDIDA.get(workspace)
        if anterior:
            estado = _estado(workspace, anterior)
            if estado["state"] in _AINDA_NA_FILA:
                return estado
        saida, resposta = _chamar(workspace, ["run", "--detach", "--if-busy", "refuse", "--", _motor(workspace)[1], JOB])
        if resposta.get("state") == "refused":
            em_curso = _em_curso_que_basta(workspace, resposta.get("held_by") or {}, mudou_em)
            if em_curso:
                return em_curso
            saida, resposta = _chamar(workspace, ["run", "--detach", "--", _motor(workspace)[1], JOB])
        resposta = _aceite(saida, resposta)
        _PEDIDA[workspace] = resposta["run_id"]
        return resposta


def coletar(workspace: Path, job: str = JOB_COLETA) -> dict | None:
    """Ask for a fetch job, never queued: the engine's answer, with the run id to follow (``andamento``), or None
    when another run holds the workspace. What was to be fetched then enters the next fetch (Lucas, 2026-12-19,
    df-qrc49). ``pedir`` is not this with another job: it queues and follows a run that gives the same."""
    with _TRAVA:
        resposta = _coletar(workspace, job)
    return None if resposta["motivo"] else resposta


def coletar_pela_tela(workspace: Path, com_piso: bool) -> dict:
    """The fetch a screen asks for (df-7p0bm.3): the Finanças screen opening (``com_piso``) or the Bancos screen's
    button. Always ``run_id``, the run to follow by ``andamento`` or None, and ``motivo``: None for a run started now
    (the engine's answer); "recente" when, with the floor, a fetch run started here less than PISO_DA_TELA ago (that
    run, and ``ultima``, when it started); "ocupado" when another run holds the workspace (nothing queued; the
    holder when it is a fetch, whose end the screen can wait for, else None)."""
    with _TRAVA:
        quando, rodada = _COLETADA.get(workspace, (None, None))
        if com_piso and quando and datetime.now(UTC) - quando < PISO_DA_TELA:
            return {"run_id": rodada, "motivo": "recente", "ultima": quando.isoformat()}
        return _coletar(workspace, JOB_COLETA)


def _coletar(workspace: Path, job: str) -> dict:
    """Ask for a fetch run now, under the lock its caller holds: ``coletar_pela_tela``'s answer. ``coletar`` (a bank just
    connected) goes through here too, so its run counts for the screen's floor."""
    saida, resposta = _chamar(workspace, ["run", "--detach", "--if-busy", "refuse", "--", _motor(workspace)[1], job])
    if resposta.get("state") == "refused":
        dono = resposta.get("held_by") or {}
        return {"run_id": dono.get("run_id") if dono.get("job") in _JOBS_QUE_COLETAM else None, "motivo": "ocupado"}
    resposta = {**_aceite(saida, resposta), "motivo": None}
    _COLETADA[workspace] = (datetime.now(UTC), resposta["run_id"])
    return resposta


def _estado(workspace: Path, run_id: str) -> dict:
    """``andamento``, with a run the engine's history lost as one with no state."""
    try:
        return andamento(workspace, run_id)
    except Desconhecida:
        return {"run_id": run_id, "state": None}


def _em_curso_que_basta(workspace: Path, dono: dict, mudou_em: datetime | None) -> dict | None:
    """The state of the run that holds the workspace when it gives what a new apply would: a run of JOB, not
    ended, asked at least ``_FOLGA`` after ``mudou_em`` (the engine's ``started_at`` is when it was asked, before
    it read anything); else None. The daily is never that run: its tasks stop at a failed fetch, so it may
    apply nothing."""
    if dono.get("job") != JOB or not dono.get("run_id"):
        return None
    estado = _estado(workspace, dono["run_id"])
    if estado["state"] is None or estado.get("finished_at") or not estado.get("started_at"):
        return None
    pedida = datetime.fromisoformat(estado["started_at"])
    pedida = pedida if pedida.tzinfo else pedida.replace(tzinfo=UTC)   # the engine keeps UTC without the zone
    return estado if mudou_em is None or pedida >= mudou_em + _FOLGA else None


def _aceite(saida: int, resposta: dict) -> dict:
    """The answer to `run --detach` of a run that was recorded; ``SemMotor`` when it was not, or when its
    process never started."""
    if saida == _SAIDA_PEDIDO_INVALIDO or "run_id" not in resposta:
        raise SemMotor(str(resposta.get("error", resposta)))
    if resposta.get("started_at") and resposta.get("state") == "failed" and resposta.get("failed_task") is None:
        # Ended as failed with no task behind it: the run's process never started.
        raise SemMotor(str(resposta.get("reason")))
    return resposta


def andamento(workspace: Path, run_id: str, esperar: float = 0) -> dict:
    """The state of a run. With ``esperar`` > 0 the engine answers when the run has ended, or after
    that many seconds with the state so far."""
    opcoes = ["--wait", "--timeout", str(esperar)] if esperar > 0 else []
    # "--" ends the options: the id comes from a URL and must never be read as one.
    saida, resposta = _chamar(workspace, ["run-state", *opcoes, "--", run_id], esperar)
    if saida == _SAIDA_PEDIDO_INVALIDO:
        raise Desconhecida(run_id)
    if saida not in (0, _SAIDA_AINDA_RODANDO) or "state" not in resposta:
        raise SemMotor(str(resposta))
    return resposta
