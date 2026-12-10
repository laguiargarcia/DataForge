"""The workspace's state folder at the server (df-8x0m.23.14.13.5): with ``NINHO_FINANCAS_ESTADO`` the lake,
the notices and the edits are found there, ``connections.yaml`` still in the workspace; unset, in the
workspace as before; and a state folder whose ``banco_app`` is not the file of ``NINHO_BANCO`` is refused."""
import shutil

import pytest

from ninho import banco as banco_de_edicoes
from ninho.__main__ import main
from ninho.financas import avisos, leitura, pastas
from tests.ninho.conftest import AUTH, IDS, com_ana_e_beto

ROTAS = ("/api/financas/meses", "/api/financas/avisos", "/api/financas/edicoes")


def test_without_a_state_folder_everything_is_in_the_workspace(workspace, monkeypatch):
    monkeypatch.delenv(pastas.ESTADO, raising=False)
    assert pastas.estado(workspace) == workspace
    assert avisos.caminho(workspace) == workspace / "data" / "avisos" / "pendentes.jsonl"
    assert banco_de_edicoes.caminho(workspace) == workspace / "../../ninho-dados/ninho.db"
    assert leitura.meses(workspace, IDS["ana"])


def test_with_a_state_folder_the_lake_notices_and_edits_are_read_there(workspace, tmp_path, monkeypatch):
    estado = tmp_path / "estado"
    shutil.move(workspace / "data", estado / "data")
    monkeypatch.setenv(pastas.ESTADO, str(estado))
    assert avisos.caminho(workspace) == estado / "data" / "avisos" / "pendentes.jsonl"
    assert banco_de_edicoes.caminho(workspace) == estado / "../../ninho-dados/ninho.db"
    assert leitura.meses(workspace, IDS["ana"])   # the lake is no longer in the workspace


def _estado_ao_lado(workspace, monkeypatch):
    """A state folder beside the workspace, at its depth: its ``banco_app`` is the same file, made the app database."""
    estado = workspace.parent / "estado"
    shutil.move(workspace / "data", estado / "data")
    monkeypatch.setenv(pastas.ESTADO, str(estado))
    monkeypatch.setenv("NINHO_BANCO", str(com_ana_e_beto(banco_de_edicoes.caminho(workspace).resolve())))
    return estado


def test_the_routes_answer_from_the_state_folder(cliente, workspace, monkeypatch):
    _estado_ao_lado(workspace, monkeypatch)
    for rota in ROTAS:
        assert cliente.get(rota, auth=AUTH).status_code == 200, rota
    assert cliente.get("/api/financas/meses", auth=AUTH).json()["meses"]
    assert not (workspace / "data").exists()


def test_a_state_folder_at_another_depth_is_refused_and_creates_nothing(cliente, workspace, tmp_path, monkeypatch):
    """At <home>/estado, one level above the workspace's depth, ../../ninho-dados/ninho.db is outside <home>."""
    estado = _estado_ao_lado(workspace, monkeypatch)
    raso = workspace.parents[1] / "raso"
    shutil.move(estado, raso)
    monkeypatch.setenv(pastas.ESTADO, str(raso))
    errado = banco_de_edicoes.caminho(workspace).resolve()
    assert errado.parent.name == "ninho-dados"
    assert not errado.parent.exists()
    for rota in ROTAS:
        r = cliente.get(rota, auth=AUTH)
        assert (r.status_code, "NINHO_BANCO" in r.json()["detail"]) == (503, True), rota
    assert main(["financas", "contas-sem-dono", "ana", "--workspace", str(workspace)]) == 1   # the command too
    assert not errado.parent.exists()


def test_an_empty_variable_is_the_same_as_unset(cliente, workspace, monkeypatch):
    monkeypatch.setenv(pastas.ESTADO, "")
    assert pastas.estado(workspace) == workspace
    assert cliente.get("/api/financas/meses", auth=AUTH).status_code == 200


@pytest.mark.parametrize("pasta", ["nao-existe", "arquivo"])
def test_a_state_folder_that_is_not_a_folder_is_refused(cliente, workspace, tmp_path, monkeypatch, pasta):
    (tmp_path / "arquivo").write_text("x", encoding="utf-8")
    monkeypatch.setenv(pastas.ESTADO, str(tmp_path / pasta))
    r = cliente.get("/api/financas/meses", auth=AUTH)
    assert (r.status_code, r.json()["detail"]) == (503, f"{pastas.ESTADO} não é uma pasta")
    assert not (tmp_path / "nao-existe").exists()
