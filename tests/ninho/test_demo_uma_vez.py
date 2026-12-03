"""tests/ninho/conftest.py::rodar_demo_uma_vez (df-n8ac.75): however many processes of a test run ask
for the synthetic run, one of them runs it and the others wait for it."""
import threading

import pytest

from tests.ninho import conftest


@pytest.fixture
def workspace_falso(tmp_path, monkeypatch):
    origem = tmp_path / "origem"
    origem.mkdir()
    (origem / "workspace.yaml").write_text("name: GetFinance\n", encoding="utf-8")
    monkeypatch.setattr(conftest, "WORKSPACE", origem)
    return tmp_path / "compartilhada"


def test_varios_pedidos_ao_mesmo_tempo_rodam_o_job_uma_vez_e_todos_recebem_o_resultado(workspace_falso, monkeypatch):
    rodadas, largada = [], threading.Barrier(4)

    def rodar(home, job):
        rodadas.append(job)
        (home / "feito.txt").write_text("resultado", encoding="utf-8")

    monkeypatch.setattr(conftest, "rodar_job", rodar)
    recebidos = []

    def pedir():
        largada.wait()
        home = conftest.rodar_demo_uma_vez(workspace_falso)
        recebidos.append((home / "feito.txt").read_text(encoding="utf-8"))

    pedidos = [threading.Thread(target=pedir) for _ in range(4)]
    for pedido in pedidos:
        pedido.start()
    for pedido in pedidos:
        pedido.join(timeout=30)
    assert rodadas == ["finance_demo"]
    assert recebidos == ["resultado"] * 4


def test_quem_espera_falha_junto_quando_a_rodada_falha(workspace_falso, monkeypatch):
    def rodar(home, job):
        raise AssertionError("o job quebrou")

    monkeypatch.setattr(conftest, "rodar_job", rodar)
    with pytest.raises(AssertionError, match="o job quebrou"):
        conftest.rodar_demo_uma_vez(workspace_falso)
    with pytest.raises(AssertionError, match="falhou no processo que o rodou"):
        conftest.rodar_demo_uma_vez(workspace_falso)


def test_quem_espera_desiste_depois_do_limite(workspace_falso, monkeypatch):
    (workspace_falso / "demo-home.trava").mkdir(parents=True)   # someone holds it and never finishes
    monkeypatch.setattr(conftest, "ESPERA_DO_DEMO", 0.3)
    with pytest.raises(AssertionError, match="não terminou"):
        conftest.rodar_demo_uma_vez(workspace_falso)
