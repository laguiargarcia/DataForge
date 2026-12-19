""" "Apply" through the server (df-8x0m.23.13.4): the route asks the engine for the refazer job
by its command line, the follow-up route answers the run's state, and the corrected category comes
out in the published table the transactions route reads. No DataForge server is up."""
import sqlite3
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
import uuid

import polars as pl
import pytest

from ninho.financas import aplicar, leitura
from tests.ninho.conftest import AUTH

ROTA = "/api/financas/aplicar"


def _corrigir_uma(cliente, workspace) -> tuple[str, str]:
    """Correct the category of one transaction; (its id, the new category)."""
    linha = pl.read_delta(str(workspace / "data" / "curated" / leitura.TABELA)).sort("id").row(0, named=True)
    categorias = cliente.get("/api/financas/edicoes", auth=AUTH).json()["categorias"]
    nova = sorted(c["subcategoria"] for c in categorias if c["subcategoria"] != linha["subcategoria"])[0]
    r = cliente.put("/api/financas/correcoes", json={"transacao_id": linha['id'], "subcategoria": nova}, auth=AUTH)
    assert r.status_code == 200, r.text
    return linha["id"], nova


def test_o_aplicar_e_o_envio_de_extrato_pedem_o_refazer_do_workspace(workspace):
    """df-5exw.13: the apply's job is refazer, the daily without the fetches (its own test in the workspace,
    tests/test_refazer.py), and the workspace has it."""
    assert aplicar.JOB == "refazer"
    assert (workspace / "jobs" / aplicar.JOB / "job.yaml").is_file()


def test_aplicar_devolve_um_id_o_andamento_chega_a_sucesso_e_a_categoria_nova_aparece(cliente, workspace):
    transacao, nova = _corrigir_uma(cliente, workspace)
    assert cliente.get("/api/financas/edicoes", auth=AUTH).json()["pendente"] is True

    pedido = cliente.post(ROTA, auth=AUTH)
    assert pedido.status_code == 202, pedido.text
    run_id = pedido.json()["run_id"]
    assert pedido.json()["job"] == "refazer"

    fim = cliente.get(f"{ROTA}/{run_id}", params={"esperar": 60}, auth=AUTH)
    assert fim.status_code == 200, fim.text
    assert (fim.json()["state"], fim.json()["failed_task"]) == ("success", None)
    agora = cliente.get(f"{ROTA}/{run_id}", auth=AUTH)   # without waiting, the same end state
    assert agora.json()["state"] == "success"

    linhas = cliente.get("/api/financas/transacoes", auth=AUTH).json()["transacoes"]
    corrigida = next(linha for linha in linhas if linha["id"] == transacao)
    assert (corrigida["subcategoria"], corrigida["corrigida"]) == (nova, True)
    assert cliente.get("/api/financas/edicoes", auth=AUTH).json()["pendente"] is False


def test_as_rotas_de_aplicar_pedem_sessao(cliente):
    assert cliente.post(ROTA).status_code == 401
    assert cliente.get(f"{ROTA}/{uuid.uuid4()}").status_code == 401


def test_andamento_de_um_id_desconhecido_e_404(cliente):
    assert cliente.get(f"{ROTA}/{uuid.uuid4()}", auth=AUTH).status_code == 404


@pytest.mark.parametrize("run_id", ["--help", "-x", "--wait", "nao-e-um-id"])
def test_id_que_nao_e_um_uuid_nem_chega_ao_motor(cliente, monkeypatch, run_id):
    """An id from the URL never becomes an option of the engine's command."""
    monkeypatch.setattr("ninho.financas.aplicar._chamar", lambda *a, **k: pytest.fail("chamou o motor"))
    assert cliente.get(f"{ROTA}/{run_id}", auth=AUTH).status_code == 422


def test_esperar_fora_do_limite_e_422(cliente):
    assert cliente.get(f"{ROTA}/{uuid.uuid4()}", params={"esperar": 61}, auth=AUTH).status_code == 422


def test_sem_o_motor_a_resposta_e_502_e_diz_por_que(cliente, monkeypatch, tmp_path):
    monkeypatch.setenv("NINHO_DATAFORGE", str(tmp_path / "nao-existe"))
    pedido = cliente.post(ROTA, auth=AUTH)
    assert pedido.status_code == 502
    assert "DataForge" in pedido.json()["detail"]
    assert str(tmp_path) not in pedido.text   # the path of the machine stays in the server's log
    assert cliente.get(f"{ROTA}/{uuid.uuid4()}", auth=AUTH).status_code == 502


def test_job_que_o_motor_nao_acha_e_502(cliente, workspace):
    (workspace / "jobs" / "refazer" / "job.yaml").unlink()
    assert cliente.post(ROTA, auth=AUTH).status_code == 502


def _trocar_job(workspace, script: str) -> None:
    """Make the apply job one task that runs `script`."""
    (workspace / "scripts" / "t_aplicar.py").write_text(script, encoding="utf-8")
    (workspace / "jobs" / "refazer" / "job.yaml").write_text(
        "name: refazer\ntasks:\n  - name: t\n    retry: {attempts: 1, delay_seconds: 0}\n    script: t_aplicar.py\n",
        encoding="utf-8")


def test_job_que_falha_responde_200_com_o_estado_a_tarefa_e_o_motivo(cliente, workspace):
    _trocar_job(workspace, "import sys\nprint('saldo nao fecha')\nsys.exit(1)\n")
    pedido = cliente.post(ROTA, auth=AUTH)
    assert pedido.status_code == 202, pedido.text
    fim = cliente.get(f"{ROTA}/{pedido.json()['run_id']}", params={"esperar": 60}, auth=AUTH)
    assert fim.status_code == 200
    assert (fim.json()["state"], fim.json()["failed_task"]) == ("failed", "t")
    assert "saldo nao fecha" in fim.json()["reason"]


def test_espera_que_acaba_antes_do_job_responde_o_estado_em_andamento(cliente, workspace):
    # The job ends when the test lets it, not after a fixed sleep: on a busy Windows runner one engine
    # call took longer than the sleep (df-lv8p6).
    script, sinal = _espera_o_sinal(workspace)
    _trocar_job(workspace, script)
    run_id = cliente.post(ROTA, auth=AUTH).json()["run_id"]
    cedo = cliente.get(f"{ROTA}/{run_id}", params={"esperar": 0.3}, auth=AUTH)
    sinal.touch()
    assert cedo.status_code == 200
    assert cedo.json()["finished_at"] is None
    fim = cliente.get(f"{ROTA}/{run_id}", params={"esperar": 60}, auth=AUTH)
    assert fim.json()["state"] == "success"


def _espera_o_sinal(workspace) -> tuple[str, Path]:
    """A script that runs until the test creates the signal file (60 s at most), and that file: the
    run holds the workspace for as long as the test needs, whatever a process start costs."""
    sinal = workspace / "pode-acabar"
    return ("import pathlib, time\nfim = time.monotonic() + 60\n"
            f"while not pathlib.Path({str(sinal)!r}).exists() and time.monotonic() < fim:\n    time.sleep(0.05)\n"), sinal


def _espera_rodar(workspace, run_id: str) -> None:
    """Wait until the run holds the workspace. A request that queues (no `--if-busy refuse`) is
    answered when the detached process has taken the run over, which is before it takes the run
    lock and turns `running`: `pending` is a valid first answer (engine-interface.md, "As built";
    df-04bau), and an apply asked in that gap would find the workspace free."""
    fim = time.monotonic() + 60
    while (estado := aplicar.andamento(workspace, run_id)["state"]) != "running":
        assert estado == "pending", estado
        assert time.monotonic() < fim, "the run never turned running"
        time.sleep(0.05)


def _execucoes(workspace) -> list[tuple[str, str]]:
    """(job, status) of every run of the engine's history, in the order they were asked; a refusal is not a run."""
    with closing(sqlite3.connect(workspace.parents[1] / "dataforge.db")) as banco:
        return banco.execute("select job, status from job_runs where status != 'refused' order by rowid").fetchall()


def test_um_aplicar_com_o_refazer_rodando_pedido_depois_da_ultima_edicao_segue_esse(cliente, workspace):
    """df-8x0m.23.57, against the real engine: the run going reads every edit there is, so a second apply would
    give the same; it follows that run and nothing is queued."""
    script, sinal = _espera_o_sinal(workspace)
    _trocar_job(workspace, script)
    antes = _execucoes(workspace)
    primeiro = cliente.post(ROTA, auth=AUTH).json()
    _espera_rodar(workspace, primeiro["run_id"])
    segundo = cliente.post(ROTA, auth=AUTH)
    sinal.touch()
    assert segundo.status_code == 202, segundo.text
    assert segundo.json()["run_id"] == primeiro["run_id"]
    assert segundo.json()["state"] == "running"
    cliente.get(f"{ROTA}/{primeiro['run_id']}", params={"esperar": 60}, auth=AUTH)
    assert _execucoes(workspace)[len(antes):] == [("refazer", "success")]


def test_uma_edicao_feita_com_o_refazer_rodando_poe_um_na_fila_e_os_seguintes_seguem_esse(cliente, workspace):
    """df-6p3iu, against the real engine: the run going may have read the edits before the new one, so the apply
    is a run queued behind it; a third (a lost answer, another tab) while that one has not started is the same."""
    script, sinal = _espera_o_sinal(workspace)
    _trocar_job(workspace, script)
    antes = _execucoes(workspace)
    primeiro = cliente.post(ROTA, auth=AUTH).json()
    _espera_rodar(workspace, primeiro["run_id"])
    time.sleep(1.1)   # the edit keeps whole seconds: one second after the run was asked, it is surely after
    _corrigir_uma(cliente, workspace)
    segundo, terceiro = cliente.post(ROTA, auth=AUTH), cliente.post(ROTA, auth=AUTH)
    sinal.touch()
    assert (segundo.status_code, terceiro.status_code) == (202, 202), terceiro.text
    assert segundo.json()["run_id"] != primeiro["run_id"]
    assert segundo.json()["state"] in ("pending", "waiting")
    assert terceiro.json()["run_id"] == segundo.json()["run_id"]
    fim = cliente.get(f"{ROTA}/{segundo.json()['run_id']}", params={"esperar": 60}, auth=AUTH)
    assert fim.json()["state"] == "success"
    assert _execucoes(workspace)[len(antes):] == [("refazer", "success"), ("refazer", "success")]


def test_aplicar_com_outro_job_rodando_entra_na_fila_e_roda_quando_ele_acaba(cliente, workspace):
    """Another job (the daily, which stops at a failed fetch) may apply nothing: the apply waits behind it."""
    script, sinal = _espera_o_sinal(workspace)
    _trocar_job(workspace, "print('aplicado')\n")
    antes = _execucoes(workspace)
    (workspace / "scripts" / "t_outro.py").write_text(script, encoding="utf-8")
    (workspace / "jobs" / "outro").mkdir()
    (workspace / "jobs" / "outro" / "job.yaml").write_text(
        "name: outro\ntasks:\n  - name: t\n    script: t_outro.py\n", encoding="utf-8")
    saida, outro = aplicar._chamar(workspace, ["run", "--detach", "--", workspace.name, "outro"])
    assert saida == 0, outro
    _espera_rodar(workspace, outro["run_id"])

    pedido = cliente.post(ROTA, auth=AUTH)
    assert pedido.status_code == 202, pedido.text
    assert pedido.json()["state"] in ("pending", "waiting")
    sinal.touch()
    fim = cliente.get(f"{ROTA}/{pedido.json()['run_id']}", params={"esperar": 60}, auth=AUTH)
    assert fim.json()["state"] == "success"
    assert _execucoes(workspace)[len(antes):] == [("outro", "success"), ("refazer", "success")]


MUDOU = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)


def _motor_ocupado(monkeypatch, dono: dict) -> list[list[str]]:
    """An engine whose workspace is held by ``dono`` (the run-state of the holder): a refusable request is
    refused naming it, a queued one is accepted. The arguments of each call, in order."""
    vistos = []

    def motor(_ws, argumentos, *a):
        vistos.append(argumentos)
        if argumentos[0] == "run-state":
            return 0, dono
        if "refuse" in argumentos:
            return 3, {"run_id": "recusada", "state": "refused", "held_by": {"run_id": dono["run_id"], "job": dono["job"]}}
        return 0, {"run_id": "na-fila", "state": "waiting"}
    monkeypatch.setattr("ninho.financas.aplicar._chamar", motor)
    return vistos


@pytest.mark.parametrize(("dono", "segue"), [(
    {"run_id": "em-curso", "job": job, "state": "success" if fim else "running", "started_at": pedida, "finished_at": fim},
    segue) for job, pedida, fim, segue in [
    ("refazer", "2026-01-01T12:00:01", None, True),               # asked a second after the change: it reads it
    ("refazer", "2026-01-01T12:00:00.900000", None, False),       # within the second the edit keeps
    ("refazer", "2026-01-01T11:59:00", None, False),              # asked before the change
    ("refazer", "2026-01-01T12:00:05", "2026-01-01T12:00:09", False),   # ended while asked
    ("finance_daily", "2026-01-01T12:00:05", None, False),        # may stop at the fetch
]])
def test_o_pedido_segue_a_rodada_em_curso_so_quando_ela_da_o_mesmo(monkeypatch, workspace, dono, segue):
    aplicar._PEDIDA.clear()
    vistos = _motor_ocupado(monkeypatch, dono)
    resposta = aplicar.pedir(workspace, MUDOU)
    assert resposta["run_id"] == ("em-curso" if segue else "na-fila")
    pedidos = [a for a in vistos if a[0] == "run"]
    assert ["refuse" in a for a in pedidos] == ([True] if segue else [True, False])


def test_antes_da_primeira_mudanca_a_rodada_do_refazer_em_curso_basta(monkeypatch, workspace):
    aplicar._PEDIDA.clear()
    _motor_ocupado(monkeypatch, {"run_id": "em-curso", "job": "refazer", "state": "running",
                                 "started_at": "2026-01-01T11:00:00", "finished_at": None})
    assert aplicar.pedir(workspace, None)["run_id"] == "em-curso"


def test_o_aplicar_pede_o_refazer_e_a_coleta_de_um_banco_o_finance_daily_sem_fila(monkeypatch, workspace):
    aplicar._PEDIDA.clear()
    aplicar._COLETA.clear()
    vistos = _motor_ocupado(monkeypatch, {"run_id": "em-curso", "job": "outro", "state": "running", "started_at": "2026-01-01T11:00:00", "finished_at": None})
    assert aplicar.pedir(workspace, MUDOU)["run_id"] == "na-fila"      # the apply waits in the queue
    assert aplicar.coletar(workspace, 1) is None                        # the fetch does not: the bank enters the next one
    assert [(a[-1], "refuse" in a) for a in vistos if a[0] == "run"] == [("refazer", True), ("refazer", False), ("finance_daily", True)]


def test_a_coleta_pedida_para_um_banco_e_seguida_ate_acabar_e_so_por_ele(monkeypatch, workspace):
    aplicar._COLETA.clear()
    estados, pedidas = iter([None, "2026-01-01T12:10:00"]), []

    def motor(_ws, argumentos, *a):
        if argumentos[0] == "run-state":
            fim = next(estados)
            return 0, {"run_id": argumentos[-1], "state": "success" if fim else "running", "finished_at": fim}
        pedidas.append(argumentos[-1])
        return 0, {"run_id": f"r{len(pedidas)}", "state": "pending"}
    monkeypatch.setattr("ninho.financas.aplicar._chamar", motor)
    assert aplicar.coletar(workspace, 1)["run_id"] == "r1"
    assert aplicar.coletar(workspace, 2)["run_id"] == "r2"   # another bank: the run of the first may be past the fetch
    assert aplicar.coletar(workspace, 2)["run_id"] == "r2"   # the same bank again, its run still going: the same
    assert aplicar.coletar(workspace, 2)["run_id"] == "r3"   # that run ended: a new one
    assert pedidas == ["finance_daily"] * 3


def test_a_rodada_na_fila_e_reaproveitada_e_a_que_ja_comecou_nao(monkeypatch, workspace):
    aplicar._PEDIDA.clear()
    estados, vistos = iter(["waiting", "running"]), []

    def motor(_ws, argumentos, *a):
        vistos.append(argumentos[0])
        if argumentos[0] == "run-state":
            return 0, {"run_id": argumentos[-1], "state": next(estados)}
        return 0, {"run_id": f"r{len(vistos)}", "state": "pending"}
    monkeypatch.setattr("ninho.financas.aplicar._chamar", motor)
    assert aplicar.pedir(workspace, MUDOU)["run_id"] == "r1"
    assert aplicar.pedir(workspace, MUDOU)["run_id"] == "r1"   # still waiting: the same
    assert aplicar.pedir(workspace, MUDOU)["run_id"] == "r4"   # r1 started: a new run
    assert vistos == ["run", "run-state", "run-state", "run"]


def test_o_pedido_anterior_que_o_motor_esqueceu_da_lugar_a_um_novo(cliente, monkeypatch):
    def motor(_ws, argumentos, *a):
        if argumentos[0] == "run-state":
            return 2, {"error": "desconhecida"}
        return 0, {"run_id": str(uuid.uuid4()), "state": "pending"}
    monkeypatch.setattr("ninho.financas.aplicar._chamar", motor)
    primeiro = cliente.post(ROTA, auth=AUTH).json()["run_id"]
    assert cliente.post(ROTA, auth=AUTH).json()["run_id"] != primeiro


def test_execucao_cujo_processo_nao_subiu_e_502_e_nao_um_aceite(cliente, monkeypatch):
    nao_subiu = {"run_id": str(uuid.uuid4()), "state": "failed", "started_at": "2026-01-01T00:00:00",
                 "finished_at": "2026-01-01T00:01:00", "failed_task": None, "reason": "did not start"}
    monkeypatch.setattr("ninho.financas.aplicar._chamar", lambda *a, **k: (1, nao_subiu))
    assert cliente.post(ROTA, auth=AUTH).status_code == 502


def test_workspace_dado_como_caminho_relativo_funciona(cliente, workspace, monkeypatch):
    monkeypatch.chdir(workspace.parent)
    monkeypatch.setenv("NINHO_WORKSPACE", workspace.name)
    assert cliente.get(f"{ROTA}/{uuid.uuid4()}", auth=AUTH).status_code == 404


def test_com_o_home_do_motor_configurado_aplica_um_workspace_registrado_fora_de_workspaces(cliente, workspace,
                                                                                         monkeypatch, tmp_path):
    """The workspace sits in a folder the engine's registry names, under a name that is not the
    folder's: ninho takes the home from NINHO_DATAFORGE_HOME and the name from workspace.yaml."""
    home = workspace.parents[1]
    fora = tmp_path / "fora" / "outra-pasta"
    fora.parent.mkdir()
    workspace.rename(fora)
    (home / "ninho-dados").rename(fora.parents[1] / "ninho-dados")   # the banco_app connection is relative to the workspace
    (fora / "workspace.yaml").write_text('name: Registrado\nversion: "1.0"\n', encoding="utf-8")
    (home / "workspaces.yaml").write_text(f"Registrado: {fora.as_posix()}\n", encoding="utf-8")
    monkeypatch.setenv("NINHO_WORKSPACE", str(fora))
    monkeypatch.setenv("NINHO_DATAFORGE_HOME", str(home))

    pedido = cliente.post(ROTA, auth=AUTH)
    assert pedido.status_code == 202, pedido.text
    fim = cliente.get(f"{ROTA}/{pedido.json()['run_id']}", params={"esperar": 60}, auth=AUTH)
    assert (fim.json()["state"], fim.json()["failed_task"]) == ("success", None)
    with closing(sqlite3.connect(home / "dataforge.db")) as banco:
        assert banco.execute("select workspace from job_runs order by rowid desc limit 1").fetchone() == ("Registrado",)
