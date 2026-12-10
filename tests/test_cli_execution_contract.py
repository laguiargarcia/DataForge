"""The execution contract (docs/architecture-v2/engine-interface.md, df-8x0m.23.13.1): what a product
calls through the CLI. `run --detach` answers a run id at once and the run goes on by itself;
`run-state` answers the run's state by id; a program reads one JSON object with fixed fields."""
import json
import os
import signal
import subprocess
import sys
import time
from unittest.mock import patch

import pytest
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from datetime import timedelta

from dataforge import engine, orphans, run_request
from dataforge.cli import app, run
from dataforge.compat import global_db_url
from dataforge.api.routers.workspaces import _get_last_run_status
from dataforge.db import JobRunORM, ScheduleORM, init_db
from dataforge.liveness import current_owner_text, parse_owner
from dataforge.runlock import workspace_run_lock
from tests.process_owners import dead_owner_text

runner = CliRunner()
FIELDS = {"run_id", "workspace", "job", "state", "started_at", "finished_at", "failed_task", "reason"}
CLI = [sys.executable, "-m", "dataforge.cli"]


def _workspace(home, monkeypatch, script="print('ok')\n"):
    ws = _build(home / "workspaces" / "ws", script)
    monkeypatch.setenv("DATAFORGE_HOME", str(home))
    return ws


def _build(ws, script="print('ok')\n"):
    for d in ("jobs/j", "scripts", "logs"):
        (ws / d).mkdir(parents=True)
    (ws / "workspace.yaml").write_text("name: ws\n")
    (ws / "scripts" / "t.py").write_text(script)
    (ws / "jobs" / "j" / "job.yaml").write_text(
        "name: j\ntasks:\n  - name: t\n    retry: {attempts: 1, delay_seconds: 0}\n    script: t.py\n")
    return ws


def _registered(tmp_path, monkeypatch, folder):
    """A home whose registry (df-7cyk) names workspace 'fin' at ../projetos/fin; returns the home."""
    home = tmp_path / "home"
    home.mkdir()
    (home / "workspaces.yaml").write_text(f"fin: {folder}\n")
    monkeypatch.setenv("DATAFORGE_HOME", str(home))
    return home


def _json(result):
    assert result.stdout.count("\n") == 1, result.stdout
    return json.loads(result.stdout)


def _state(run_id):
    result = runner.invoke(app, ["run-state", run_id])
    assert result.exit_code == 0, result.stdout
    return _json(result)


def _wait_end(run_id, seconds=60):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        state = _state(run_id)
        if state["finished_at"] is not None:
            return state
        time.sleep(0.2)
    raise AssertionError(f"run never ended: {_state(run_id)}")


def _rows():
    with Session(init_db(global_db_url())) as session:
        return [(r.id, r.status) for r in session.query(JobRunORM).all()]


def test_o_pedido_responde_o_id_antes_de_o_job_terminar_e_a_execucao_segue_sozinha(tmp_path, monkeypatch):
    """The caller is a process that exits right after asking: the run still reaches its end."""
    marker = tmp_path / "ran"
    _workspace(tmp_path, monkeypatch, f"import time, pathlib\ntime.sleep(1.5)\npathlib.Path({str(marker)!r}).write_text('x')\n")
    asked = subprocess.run([*CLI, "run", "ws", "j", "--detach"], capture_output=True, text=True, timeout=60, check=False)
    assert asked.returncode == 0, asked.stderr
    answer = json.loads(asked.stdout)
    assert set(answer) == FIELDS
    assert (answer["workspace"], answer["job"]) == ("ws", "j")
    assert answer["state"] in ("pending", "running")
    assert answer["finished_at"] is None
    assert not marker.exists()  # answered before the job ended

    end = _wait_end(answer["run_id"])
    assert set(end) == FIELDS
    assert (end["state"], end["failed_task"], end["reason"]) == ("success", None, None)
    assert marker.exists()


def test_uma_execucao_que_falha_diz_a_tarefa_e_o_motivo(tmp_path, monkeypatch):
    _workspace(tmp_path, monkeypatch, "import sys\nprint('saldo nao fecha')\nsys.exit(1)\n")
    asked = subprocess.run([*CLI, "run", "ws", "j", "--detach"], capture_output=True, text=True, timeout=60, check=False)
    assert asked.returncode in (0, 1), asked.stderr  # 1 only if the job already failed when it answered
    end = _wait_end(json.loads(asked.stdout)["run_id"])
    assert (end["state"], end["failed_task"]) == ("failed", "t")
    assert "saldo nao fecha" in end["reason"]


@pytest.mark.parametrize("args", [["run", "ws", "nao_existe", "--detach"], ["run", "outro_ws", "j", "--detach"]])
def test_pedido_invalido_sai_com_2_e_nao_deixa_execucao_no_historico(tmp_path, monkeypatch, args):
    _workspace(tmp_path, monkeypatch)
    result = runner.invoke(app, args)
    assert result.exit_code == run_request.EXIT_INVALID_REQUEST == 2
    assert set(_json(result)) == {"error"}
    assert not (tmp_path / "dataforge.db").exists() or _rows() == []


def test_workspace_registrado_em_outra_pasta_roda_e_o_scheduled_run_o_acha(tmp_path, monkeypatch):
    """The contract's Check (engine-interface.md): a workspace registered in another folder runs."""
    folder = _build(tmp_path / "projetos" / "fin")
    (folder / "triggers").mkdir()
    (folder / "triggers" / "daily.yaml").write_text(
        "name: daily\ncron: '0 9 * * *'\nenabled: true\njobs:\n  - {workspace: fin, job: j, params: {}}\n")
    home = _registered(tmp_path, monkeypatch, "../projetos/fin")
    asked = subprocess.run([*CLI, "run", "fin", "j", "--detach"], capture_output=True, text=True, timeout=60, check=False)
    assert asked.returncode == 0, asked.stderr
    answer = json.loads(asked.stdout)
    assert (answer["workspace"], answer["job"]) == ("fin", "j")
    assert _wait_end(answer["run_id"])["state"] == "success"
    with patch("httpx.post"):
        scheduled = runner.invoke(app, ["scheduled-run", "fin", "daily"])
    assert scheduled.exit_code == 0, scheduled.output
    assert [status for _, status in _rows()] == ["success", "success"]
    assert (folder / "dataforge.db").is_file()        # the run's tasks are stored with the workspace
    assert (home / "locks" / "fin.lock").exists()     # and its lock in the home, by its registered name
    assert not (home / "workspaces").exists()


def test_com_pasta_de_estado_o_motor_le_e_grava_o_que_e_do_workspace_nela_e_nada_na_pasta_do_codigo(tmp_path, monkeypatch):
    """df-8x0m.23.14.13.3: a {folder, state} entry. The trigger, the env file and the run history are
    the state folder's; the task is told where it is; the code folder only gets read."""
    seen = tmp_path / "seen.txt"
    folder = _build(tmp_path / "codigo" / "fin", "import os, pathlib\n"
                    f"pathlib.Path({str(seen)!r}).write_text(os.environ['DATAFORGE_WORKSPACE_STATE'] + '|' + os.environ['SEGREDO'])\n")
    (folder / "jobs" / "j" / "job.yaml").write_text(
        "name: j\nenv_file: .env\ntasks:\n  - name: t\n    retry: {attempts: 1, delay_seconds: 0}\n    script: t.py\n")
    state = tmp_path / "dados" / "fin"
    (state / "triggers").mkdir(parents=True)
    (state / "triggers" / "daily.yaml").write_text(
        "name: daily\ncron: '0 9 * * *'\nenabled: true\njobs:\n  - {workspace: fin, job: j, params: {}}\n")
    (state / ".env").write_text("SEGREDO=do-estado\n")
    home = tmp_path / "home"
    home.mkdir()
    (home / "workspaces.yaml").write_text("fin: {folder: ../codigo/fin, state: ../dados/fin}\n")
    monkeypatch.setenv("DATAFORGE_HOME", str(home))
    before = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*"))

    asked = subprocess.run([*CLI, "run", "fin", "j", "--detach"], capture_output=True, text=True, timeout=60, check=False)
    assert asked.returncode == 0, asked.stderr
    assert _wait_end(json.loads(asked.stdout)["run_id"])["state"] == "success"
    assert seen.read_text() == f"{state.resolve()}|do-estado"
    seen.unlink()
    with patch("httpx.post"):
        scheduled = runner.invoke(app, ["scheduled-run", "fin", "daily"])
    assert scheduled.exit_code == 0, scheduled.output
    assert [status for _, status in _rows()] == ["success", "success"]
    assert seen.read_text() == f"{state.resolve()}|do-estado"
    assert (state / "dataforge.db").is_file()
    assert sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if "__pycache__" not in p.parts) == before


def test_com_pasta_de_estado_uma_execucao_que_falha_diz_a_tarefa_e_o_motivo(tmp_path, monkeypatch):
    """The failure is read from the run history in the state folder (run_request._failure)."""
    _build(tmp_path / "codigo" / "fin", "import sys\nprint('saldo nao fecha')\nsys.exit(1)\n")
    (tmp_path / "dados" / "fin").mkdir(parents=True)
    home = tmp_path / "home"
    home.mkdir()
    (home / "workspaces.yaml").write_text("fin: {folder: ../codigo/fin, state: ../dados/fin}\n")
    monkeypatch.setenv("DATAFORGE_HOME", str(home))
    asked = subprocess.run([*CLI, "run", "fin", "j", "--detach"], capture_output=True, text=True, timeout=60, check=False)
    assert asked.returncode in (0, 1), asked.stderr
    end = _wait_end(json.loads(asked.stdout)["run_id"])
    assert (end["state"], end["failed_task"]) == ("failed", "t")
    assert "saldo nao fecha" in end["reason"]
    assert (tmp_path / "dados" / "fin" / "dataforge.db").is_file()
    assert not (tmp_path / "codigo" / "fin" / "dataforge.db").exists()


def test_workspace_nao_registrado_e_achado_em_workspaces(tmp_path, monkeypatch):
    """With a registry naming another workspace, one that is not registered is workspaces/<name>."""
    _build(tmp_path / "projetos" / "fin")
    home = _registered(tmp_path, monkeypatch, "../projetos/fin")
    _workspace(home, monkeypatch)
    result = runner.invoke(app, ["run", "ws", "j"])
    assert result.exit_code == 0, result.output
    assert [status for _, status in _rows()] == ["success"]
    assert (home / "workspaces" / "ws" / "dataforge.db").is_file()


@pytest.mark.parametrize("detach", [True, False])
def test_pasta_registrada_ausente_sai_com_2_e_nao_deixa_execucao_inacabada(tmp_path, monkeypatch, detach):
    """A registered folder that is missing is an invalid request: exit 2 and nothing in the history."""
    _registered(tmp_path, monkeypatch, "../projetos/sumiu")
    result = runner.invoke(app, ["run", "fin", "j", *(["--detach"] if detach else [])])
    assert result.exit_code == run_request.EXIT_INVALID_REQUEST
    assert "fin" in " ".join(result.output.split())
    if detach:
        assert set(_json(result)) == {"error"}
    assert _rows() == []


def test_job_com_yaml_invalido_e_pedido_invalido(tmp_path, monkeypatch):
    ws = _workspace(tmp_path, monkeypatch)
    (ws / "jobs" / "j" / "job.yaml").write_text("name: j\ntasks:\n  - {nome_errado: t}\n")
    result = runner.invoke(app, ["run", "ws", "j", "--detach"])
    assert result.exit_code == 2
    assert "error" in _json(result)


def test_estado_de_um_id_desconhecido_sai_com_2(tmp_path, monkeypatch):
    _workspace(tmp_path, monkeypatch)
    result = runner.invoke(app, ["run-state", "nao-existe"])
    assert result.exit_code == 2
    assert set(_json(result)) == {"error"}


def test_os_codigos_de_saida_estao_fixados():
    """0 answered, 1 the job failed, 2 invalid request, 3 refused because the workspace is busy (df-8x0m.23.56), 4 still running."""
    assert (run_request.EXIT_INVALID_REQUEST, run_request.EXIT_BUSY, run_request.EXIT_STILL_RUNNING) == (2, 3, 4)


def _slow(tmp_path, monkeypatch, seconds):
    _workspace(tmp_path, monkeypatch, f"import time\ntime.sleep({seconds})\n")
    asked = subprocess.run([*CLI, "run", "ws", "j", "--detach"], capture_output=True, text=True, timeout=90, check=False)
    assert asked.returncode == 0, asked.stderr
    return json.loads(asked.stdout)["run_id"]


def _wait_state(run_id, wanted, seconds=30):
    deadline = time.monotonic() + seconds
    while _state(run_id)["state"] != wanted:
        assert time.monotonic() < deadline, _state(run_id)
        time.sleep(0.1)


def test_o_estado_passa_por_running_e_uma_varredura_de_orfaos_nao_derruba_a_execucao_viva(tmp_path, monkeypatch):
    """The requester has exited; the history is swept (as every API history read does): the run,
    owned by its live detached process, goes on."""
    run_id = _slow(tmp_path, monkeypatch, 3)
    assert orphans.reconcile() == []
    _wait_state(run_id, "running")
    assert orphans.reconcile() == []
    assert _wait_end(run_id)["state"] == "success"


def test_execucao_cujo_processo_morreu_termina_como_falha_ao_perguntar_o_estado(tmp_path, monkeypatch):
    run_id = _slow(tmp_path, monkeypatch, 60)
    _wait_state(run_id, "running")
    with Session(init_db(global_db_url())) as session:
        owner = parse_owner(session.get(JobRunORM, run_id).owner_process)
    os.kill(owner.pid, signal.SIGTERM)
    end = _wait_end(run_id)
    assert end["state"] == "failed"
    assert end["reason"]


def test_processo_que_nunca_assume_a_execucao_vira_falha_com_motivo(tmp_path, monkeypatch):
    _workspace(tmp_path, monkeypatch)
    monkeypatch.setattr(run_request.instance, "spawn_detached", lambda cmd, log: None)
    answer = run_request.request_run("ws", "j", ["nao-importa"], start_seconds=0.3)
    assert answer["state"] == "failed"
    assert "did not start" in answer["reason"]
    assert answer["finished_at"] is not None


def test_o_processo_solto_nao_roda_uma_execucao_que_ja_terminou(tmp_path, monkeypatch):
    """A late detached process finds its run already ended (as never started): it must not revive it."""
    marker = tmp_path / "ran"
    _workspace(tmp_path, monkeypatch, f"import pathlib\npathlib.Path({str(marker)!r}).write_text('x')\n")
    monkeypatch.setattr(run_request.instance, "spawn_detached", lambda cmd, log: None)
    run_id = run_request.request_run("ws", "j", ["nao-importa"], start_seconds=0.2)["run_id"]
    run_request.execute_requested("ws", "j", run_id)
    assert not marker.exists()
    assert _state(run_id)["state"] == "failed"


def test_a_saida_e_so_o_json_mesmo_quando_a_pasta_de_dados_e_criada_na_hora(tmp_path, monkeypatch):
    monkeypatch.delenv("DATAFORGE_HOME", raising=False)
    monkeypatch.setattr("dataforge.compat._data_dir", None, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    result = runner.invoke(app, ["run-state", "nao-existe"])
    assert set(json.loads(result.stdout)) == {"error"}


def test_com_o_workspace_ocupado_o_pedido_espera_na_fila_e_o_estado_diz(tmp_path, monkeypatch):
    """Today's rule (df-8x0m.23.15 may change it): the second request waits, and says so."""
    ws = _workspace(tmp_path, monkeypatch)
    with workspace_run_lock(ws, "outro-run"):
        asked = subprocess.run([*CLI, "run", "ws", "j", "--detach"], capture_output=True, text=True, timeout=60, check=False)
        run_id = json.loads(asked.stdout)["run_id"]
        deadline = time.monotonic() + 30
        while _state(run_id)["state"] != "waiting":
            assert time.monotonic() < deadline, _state(run_id)
            time.sleep(0.2)
        assert _state(run_id)["reason"] is None  # the queue marker is not shown as a failure reason
    assert _wait_end(run_id)["state"] == "success"


def test_com_a_opcao_e_o_workspace_ocupado_o_pedido_e_recusado_dizendo_quem_ocupa(tmp_path, monkeypatch):
    ws = _workspace(tmp_path, monkeypatch)
    with Session(init_db(global_db_url())) as session:
        session.add(JobRunORM(id="outro-run", workspace="ws", job="diario", status="running",
                              started_at=run_request.utcnow(), owner_id="system", trigger="manual"))
        session.commit()
    with workspace_run_lock(ws, "outro-run"):
        asked = subprocess.run([*CLI, "run", "ws", "j", "--detach", "--if-busy", "refuse"],
                               capture_output=True, text=True, timeout=60, check=False)
        answer = json.loads(asked.stdout)
        assert asked.returncode == run_request.EXIT_BUSY == 3
        assert set(answer) == FIELDS | {"held_by"}
        assert answer["finished_at"] is not None
        assert (answer["state"], answer["held_by"]) == ("refused", {"run_id": "outro-run", "job": "diario"})
        assert "outro-run" in answer["reason"]
        assert _state(answer["run_id"]) == answer
        assert dict(_rows())[answer["run_id"]] == "refused"
    assert [status for _, status in _rows() if status in ("pending", "running", "success")] == ["running"]


def _running_row(run_id, owner, started_at, job="diario"):
    with Session(init_db(global_db_url())) as session:
        session.add(JobRunORM(id=run_id, workspace="ws", job=job, status="running", started_at=started_at,
                              owner_id="system", trigger="manual", owner_process=owner))
        session.commit()


def _holder_asked(ws):
    with workspace_run_lock(ws, "vivo"):
        asked = subprocess.run([*CLI, "run", "ws", "j", "--detach", "--if-busy", "refuse"],
                               capture_output=True, text=True, timeout=60, check=False)
    return json.loads(asked.stdout)["held_by"]


def test_o_titular_nunca_e_uma_execucao_morta_ainda_nao_varrida_mesmo_a_mais_nova(tmp_path, monkeypatch):
    """A `running` row left by a killed process, newer than the live one and not yet swept: only the
    sweep keeps it from being named."""
    ws = _workspace(tmp_path, monkeypatch)
    now = run_request.utcnow()
    _running_row("vivo", current_owner_text(), now - timedelta(hours=1))
    _running_row("morto", dead_owner_text(), now - timedelta(minutes=1), job="velho")
    assert _holder_asked(ws) == {"run_id": "vivo", "job": "diario"}


def test_com_duas_execucoes_vivas_o_titular_e_a_mais_nova(tmp_path, monkeypatch):
    """Two live-looking `running` rows (the older one's process outlived its lock): the newest holds."""
    ws = _workspace(tmp_path, monkeypatch)
    now = run_request.utcnow()
    _running_row("antigo", current_owner_text(), now - timedelta(hours=1), job="velho")
    _running_row("vivo", current_owner_text(), now - timedelta(minutes=1))
    assert _holder_asked(ws) == {"run_id": "vivo", "job": "diario"}


def test_sem_titular_conhecido_held_by_e_null_no_json(tmp_path, monkeypatch):
    """The holder has no job_runs row (`dataforge jobs run`): the answer says refused, held_by null."""
    ws = _workspace(tmp_path, monkeypatch)
    monkeypatch.setattr(run_request, "_HOLDER_SECONDS", 0.05)
    with workspace_run_lock(ws, "sem-linha"):
        answer = run_request.request_run("ws", "j", CLI, start_seconds=60, if_busy="refuse")
    assert answer["state"] == "refused"
    assert "held_by" in answer
    assert answer["held_by"] is None
    assert "another run holds" in answer["reason"]


def test_um_pedido_recusado_nunca_aparece_running_nem_marca_o_agendamento(tmp_path, monkeypatch):
    ws = _workspace(tmp_path, monkeypatch)
    with Session(init_db(global_db_url())) as session:
        session.add(ScheduleORM(id="ws:j", workspace="ws", job="j", cron="0 5 * * *"))
        session.commit()
    seen = []
    monkeypatch.setattr(engine, "_set_run_status", lambda _e, run_id, status, finished=False: seen.append(status))
    monkeypatch.setattr(run_request, "_HOLDER_SECONDS", 0.05)
    run_id = _requested(monkeypatch, if_busy="refuse")
    with workspace_run_lock(ws, "outro-run"):
        run_request.execute_requested("ws", "j", run_id, "refuse")
    assert seen == []   # the run never went running (nor finished): the row went pending to refused
    assert dict(_rows())[run_id] == "refused"
    with Session(init_db(global_db_url())) as session:
        assert session.get(ScheduleORM, "ws:j").last_run_at is None
        # and a refused request is not the job's last status
        assert _get_last_run_status(session, "ws", "j") is None


def test_o_agendamento_e_marcado_quando_a_execucao_com_a_opcao_comeca(tmp_path, monkeypatch):
    _workspace(tmp_path, monkeypatch)
    with Session(init_db(global_db_url())) as session:
        session.add(ScheduleORM(id="ws:j", workspace="ws", job="j", cron="0 5 * * *"))
        session.commit()
    assert runner.invoke(app, ["run", "ws", "j", "--if-busy", "refuse"]).exit_code == 0
    with Session(init_db(global_db_url())) as session:
        assert session.get(ScheduleORM, "ws:j").last_run_at is not None


def test_com_a_opcao_e_o_workspace_livre_o_pedido_roda_normalmente(tmp_path, monkeypatch):
    _workspace(tmp_path, monkeypatch)
    asked = subprocess.run([*CLI, "run", "ws", "j", "--detach", "--if-busy", "refuse"],
                           capture_output=True, text=True, timeout=60, check=False)
    assert asked.returncode == 0
    assert _wait_end(json.loads(asked.stdout)["run_id"])["state"] == "success"


def test_run_em_primeiro_plano_com_a_opcao_e_o_workspace_ocupado_sai_com_3_e_nao_roda(tmp_path, monkeypatch):
    ws = _workspace(tmp_path, monkeypatch)
    with workspace_run_lock(ws, "outro-run"):
        monkeypatch.setattr(run_request, "_HOLDER_SECONDS", 0.05)
        result = runner.invoke(app, ["run", "ws", "j", "--if-busy", "refuse"])
    assert result.exit_code == 3
    assert [status for _, status in _rows()] == ["refused"]


def test_valor_desconhecido_de_if_busy_e_pedido_invalido(tmp_path, monkeypatch):
    _workspace(tmp_path, monkeypatch)
    assert runner.invoke(app, ["run", "ws", "j", "--if-busy", "talvez"]).exit_code == 2
    detached = runner.invoke(app, ["run", "ws", "j", "--detach", "--if-busy", "talvez"])
    assert detached.exit_code == 2
    assert set(_json(detached)) == {"error"}
    assert _rows() == []


@pytest.mark.parametrize(("ws", "job", "says"), [
    ("ws", "nao_existe", "Job 'nao_existe' not found in workspace 'ws'."),
    ("nao_existe", "j", "nao_existe"),
])
def test_run_de_um_job_ou_workspace_que_nao_existe_e_pedido_invalido_e_nao_fica_no_historico(
        tmp_path, monkeypatch, ws, job, says):
    """df-8x0m.23.16: refused like `--detach` (exit 2, a message, no traceback), before a pending row
    in job_runs that nothing would ever end."""
    _workspace(tmp_path, monkeypatch)
    result = runner.invoke(app, ["run", ws, job])
    assert result.exit_code == 2
    assert result.exception is None or isinstance(result.exception, SystemExit)
    assert says in " ".join(result.output.split())
    assert _rows() == []


def test_run_sem_a_opcao_nao_muda(tmp_path, monkeypatch):
    """`dataforge run <ws> <job>` (what the OS scheduler calls) still waits and prints text."""
    _workspace(tmp_path, monkeypatch)
    result = runner.invoke(app, ["run", "ws", "j"])
    assert result.exit_code == 0
    assert "t: OK" in result.stdout
    assert "run_id" not in result.stdout
    assert [status for _, status in _rows()] == ["success"]


def test_run_chamado_como_funcao_sem_a_opcao_roda_e_espera(tmp_path, monkeypatch):
    """Tests and the crash sweep call `run(workspace, job)` as a plain function."""
    _workspace(tmp_path, monkeypatch)
    run("ws", "j")
    assert [status for _, status in _rows()] == ["success"]


def _requested(monkeypatch, if_busy="wait"):
    """A recorded run that no process has taken over: the test plays the detached process itself,
    in this process and in sequence, so coverage sees that code."""
    monkeypatch.setattr(run_request.instance, "spawn_detached", lambda cmd, log: None)
    monkeypatch.setattr(run_request, "_never_started", lambda run_id, requester: None)
    return run_request.request_run("ws", "j", ["dataforge"], start_seconds=0.05, if_busy=if_busy)["run_id"]


def test_o_comando_do_processo_solto_roda_a_execucao_pedida(tmp_path, monkeypatch):
    _workspace(tmp_path, monkeypatch)
    run_id = _requested(monkeypatch)
    assert _state(run_id)["state"] == "pending"
    assert runner.invoke(app, ["run-requested", "ws", "j", run_id]).exit_code == 0
    end = _state(run_id)
    assert (end["state"], end["failed_task"], end["reason"]) == ("success", None, None)


def test_falha_diz_tarefa_e_motivo(tmp_path, monkeypatch):
    _workspace(tmp_path, monkeypatch, "import sys\nprint('saldo nao fecha')\nsys.exit(1)\n")
    run_id = _requested(monkeypatch)
    run_request.execute_requested("ws", "j", run_id)
    end = _state(run_id)
    assert (end["state"], end["failed_task"]) == ("failed", "t")
    assert "saldo nao fecha" in end["reason"]


def test_pedido_cujo_processo_nao_sobe_sai_com_1(tmp_path, monkeypatch):
    _workspace(tmp_path, monkeypatch)
    monkeypatch.setattr(run_request.instance, "spawn_detached", lambda cmd, log: None)
    monkeypatch.setattr(run_request, "START_SECONDS", 0.2)
    result = runner.invoke(app, ["run", "ws", "j", "--detach"])
    assert result.exit_code == 1
    assert _json(result)["state"] == "failed"


def test_job_que_some_depois_do_pedido_termina_como_falha_com_motivo(tmp_path, monkeypatch):
    ws = _workspace(tmp_path, monkeypatch)
    run_id = _requested(monkeypatch)
    (ws / "jobs" / "j" / "job.yaml").unlink()
    with pytest.raises(run_request.InvalidRequest):
        run_request.execute_requested("ws", "j", run_id)
    end = _state(run_id)
    assert end["state"] == "failed"
    assert "InvalidRequest" in end["reason"]


def test_estado_de_execucao_cujo_workspace_sumiu_ainda_responde(tmp_path, monkeypatch):
    ws = _workspace(tmp_path, monkeypatch, "import sys\nsys.exit(1)\n")
    run_id = _requested(monkeypatch)
    run_request.execute_requested("ws", "j", run_id)
    (ws / "workspace.yaml").unlink()
    end = _state(run_id)
    assert (end["state"], end["failed_task"]) == ("failed", None)


def test_wait_so_responde_depois_do_fim_com_o_estado_final(tmp_path, monkeypatch):
    run_id = _slow(tmp_path, monkeypatch, 2)
    result = runner.invoke(app, ["run-state", run_id, "--wait"])
    assert result.exit_code == 0
    end = _json(result)
    assert set(end) == FIELDS
    assert end["state"] == "success"
    assert end["finished_at"] is not None


def test_wait_com_timeout_curto_responde_o_estado_em_andamento_e_sai_com_4(tmp_path, monkeypatch):
    run_id = _slow(tmp_path, monkeypatch, 5)
    result = runner.invoke(app, ["run-state", run_id, "--wait", "--timeout", "0.3"])
    assert result.exit_code == 4
    assert _json(result)["finished_at"] is None
    assert _wait_end(run_id)["state"] == "success"


def test_wait_de_um_id_desconhecido_sai_com_2_sem_esperar(tmp_path, monkeypatch):
    _workspace(tmp_path, monkeypatch)
    result = runner.invoke(app, ["run-state", "nao-existe", "--wait"])
    assert result.exit_code == 2
