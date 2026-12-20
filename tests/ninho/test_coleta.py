""" The fetch asked by a screen (df-7p0bm.3): POST /api/financas/coleta asks the engine for the coleta job, never
queued; from the Finanças screen opening at most once in aplicar.PISO_DA_TELA, from the Bancos screen's button always.
A fake engine answers: no job runs."""
import uuid
from datetime import UTC, datetime

import pytest

from ninho.financas import aplicar
from tests.ninho.conftest import AUTH

ROTA = "/api/financas/coleta"
RODADA = str(uuid.uuid4())


class Motor:
    """The engine's command line: each call kept; a run accepted, or refused while a ``dono`` holds the workspace."""

    def __init__(self):
        self.chamadas: list[list[str]] = []
        self.dono: str | None = None   # the job of the run that holds the workspace; None: free

    def __call__(self, _workspace, argumentos, *_):
        self.chamadas.append(argumentos)
        if argumentos[0] == "run-state":
            return 0, {"run_id": argumentos[-1], "state": "success", "failed_task": None}
        if self.dono:
            return 3, {"run_id": "recusada", "state": "refused", "held_by": {"run_id": "outra", "job": self.dono}}
        return 0, {"run_id": RODADA, "job": "coleta", "state": "pending"}

    def rodadas(self) -> list[list[str]]:
        return [a for a in self.chamadas if a[0] == "run"]


@pytest.fixture
def motor(monkeypatch):
    falso = Motor()
    monkeypatch.setattr(aplicar, "_chamar", falso)
    return falso


def test_a_tela_pede_o_job_coleta_sem_fila_e_segue_a_rodada_pela_rota_do_aplicar(cliente, motor, workspace):
    r = cliente.post(ROTA, json={"origem": "tela"}, auth=AUTH)
    assert (r.status_code, r.json()["run_id"], r.json()["motivo"]) == (202, RODADA, None)
    assert motor.rodadas() == [["run", "--detach", "--if-busy", "refuse", "--", workspace.name, "coleta"]]
    fim = cliente.get(f"/api/financas/aplicar/{RODADA}", auth=AUTH)
    assert (fim.status_code, fim.json()["state"]) == (200, "success")


def test_a_tela_aberta_de_novo_antes_do_piso_nao_pede_nada_e_segue_a_rodada_de_antes(cliente, motor):
    cliente.post(ROTA, json={"origem": "tela"}, auth=AUTH)
    r = cliente.post(ROTA, json={"origem": "tela"}, auth=AUTH)
    assert r.status_code == 202
    assert (r.json()["run_id"], r.json()["motivo"]) == (RODADA, "recente")
    assert datetime.now(UTC) - datetime.fromisoformat(r.json()["ultima"]) < aplicar.PISO_DA_TELA
    assert len(motor.rodadas()) == 1


def test_passado_o_piso_a_tela_pede_de_novo(cliente, motor, workspace):
    cliente.post(ROTA, json={"origem": "tela"}, auth=AUTH)
    quando, rodada = aplicar._COLETADA[workspace]
    aplicar._COLETADA[workspace] = (quando - aplicar.PISO_DA_TELA, rodada)
    assert cliente.post(ROTA, json={"origem": "tela"}, auth=AUTH).json()["run_id"] == RODADA
    assert len(motor.rodadas()) == 2


def test_o_botao_dos_bancos_nao_tem_piso_e_conta_para_o_piso_da_tela(cliente, motor):
    assert [cliente.post(ROTA, json={"origem": "banco"}, auth=AUTH).json()["run_id"] for _ in range(2)] == [RODADA] * 2
    assert cliente.post(ROTA, json={"origem": "tela"}, auth=AUTH).json()["motivo"] == "recente"
    assert len(motor.rodadas()) == 2


@pytest.mark.parametrize(("origem", "dono", "seguir"), [
    ("tela", "refazer", None), ("banco", "refazer", None),   # the apply's run fetches nothing: nothing to follow
    ("tela", "coleta", "outra"), ("banco", "finance_daily", "outra"),   # a fetch going: the screen follows it
])
def test_com_o_workspace_ocupado_nada_fica_na_fila_e_a_tela_pede_de_novo_depois(cliente, motor, origem, dono, seguir):
    motor.dono = dono
    r = cliente.post(ROTA, json={"origem": origem}, auth=AUTH)
    assert (r.status_code, r.json()) == (202, {"run_id": seguir, "motivo": "ocupado"})
    assert all("refuse" in a for a in motor.rodadas())   # never a second request that would queue
    motor.dono = None
    assert cliente.post(ROTA, json={"origem": "tela"}, auth=AUTH).json()["run_id"] == RODADA   # a refusal starts no floor


def test_sem_o_motor_a_resposta_e_502(cliente, monkeypatch, tmp_path):
    monkeypatch.setenv("NINHO_DATAFORGE", str(tmp_path / "nao-existe"))
    r = cliente.post(ROTA, json={"origem": "tela"}, auth=AUTH)
    assert r.status_code == 502
    assert str(tmp_path) not in r.text


def test_a_rota_pede_sessao_e_uma_origem_conhecida(cliente, motor):
    assert cliente.post(ROTA, json={"origem": "tela"}).status_code == 401
    assert cliente.post(ROTA, json={"origem": "outra"}, auth=AUTH).status_code == 422
    assert cliente.post(ROTA, auth=AUTH).status_code == 422
    assert motor.chamadas == []
