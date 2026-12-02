"""Whose each account is (df-8x0m.23.6.8.3; docs/architecture-v2/people-and-visibility.md, "Finances
per person"): the admin lists the published accounts with their owners and marks them, a mark is an
edit of the people it touches, and the one-time command gives every account nobody owns to a person."""
import sqlite3

import pytest

from ninho import banco
from ninho.__main__ import main
from ninho.financas import leitura, regras
from ninho.servidor import banco as banco_do_app
from ninho.servidor import pessoas
from tests.ninho.conftest import ANA, BETO

ROTA = "/api/admin/contas"


@pytest.fixture
def ids(banco):
    """ana becomes the admin; the ids of the two people."""
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_admin(conn, "ana", True)
        return {p["nome"]: p["id"] for p in pessoas.listar(conn)}


def _contas(cliente) -> list[dict]:
    r = cliente.get(ROTA, auth=ANA)
    assert r.status_code == 200, r.text
    return r.json()["contas"]


def _versao(workspace, pessoa: str) -> int:
    edicao = regras.edicao(workspace)
    conn = edicao.abrir_leitura(banco.caminho(workspace))
    try:
        return edicao.ler_versao(conn, pessoa)
    finally:
        conn.close()


def _edicoes(cliente) -> dict:
    return cliente.get("/api/financas/edicoes", auth=ANA).json()


def test_o_admin_lista_toda_conta_publicada_sem_dono_e_depois_com(cliente, workspace, ids):
    contas = _contas(cliente)
    publicadas = leitura.contas_publicadas(workspace)
    assert len(publicadas) > 1
    assert [{c: conta[c] for c in ("account_uuid", "nome", "instituicao", "tipo")} for conta in contas] == publicadas
    assert all(set(conta) == {"account_uuid", "nome", "instituicao", "tipo", "pessoa_id"} for conta in contas)
    assert [conta["pessoa_id"] for conta in contas] == [None] * len(contas)

    marcada = contas[0]["account_uuid"]
    r = cliente.put(f"{ROTA}/{marcada}", json={"pessoa_id": ids["beto"]}, auth=ANA)
    assert (r.status_code, r.json()) == (200, {"account_uuid": marcada, "pessoa_id": ids["beto"]})
    assert {c["account_uuid"]: c["pessoa_id"] for c in _contas(cliente)} == {
        marcada: ids["beto"], **{c["account_uuid"]: None for c in contas[1:]}}


def test_marcar_o_dono_sobe_a_versao_dele_e_a_pendencia_pede_aplicar(cliente, workspace, ids):
    antes = _edicoes(cliente)
    assert antes["pendente"] is False
    conta = _contas(cliente)[0]["account_uuid"]

    assert cliente.put(f"{ROTA}/{conta}", json={"pessoa_id": ids["ana"]}, auth=ANA).status_code == 200
    depois = _edicoes(cliente)
    assert (depois["versao"], depois["pendente"]) == (antes["versao"] + 1, True)
    assert _versao(workspace, ids["beto"]) == 0

    # the owner the account already has: nothing is written
    assert cliente.put(f"{ROTA}/{conta}", json={"pessoa_id": ids["ana"]}, auth=ANA).status_code == 200
    assert _edicoes(cliente)["versao"] == antes["versao"] + 1


def test_trocar_o_dono_sobe_a_versao_de_quem_perde_e_de_quem_ganha_e_tirar_so_a_de_quem_perde(cliente, workspace, ids):
    conta = _contas(cliente)[0]["account_uuid"]
    cliente.put(f"{ROTA}/{conta}", json={"pessoa_id": ids["ana"]}, auth=ANA)
    da_ana = _versao(workspace, ids["ana"])

    assert cliente.put(f"{ROTA}/{conta}", json={"pessoa_id": ids["beto"]}, auth=ANA).status_code == 200
    assert _contas(cliente)[0]["pessoa_id"] == ids["beto"]
    assert (_versao(workspace, ids["ana"]), _versao(workspace, ids["beto"])) == (da_ana + 1, 1)

    r = cliente.put(f"{ROTA}/{conta}", json={"pessoa_id": None}, auth=ANA)
    assert (r.status_code, r.json()) == (200, {"account_uuid": conta, "pessoa_id": None})
    assert _contas(cliente)[0]["pessoa_id"] is None
    assert (_versao(workspace, ids["ana"]), _versao(workspace, ids["beto"])) == (da_ana + 1, 2)


def test_quem_nao_e_admin_recebe_403_e_sem_sessao_401(cliente, workspace, ids):
    conta = leitura.contas_publicadas(workspace)[0]["account_uuid"]
    assert cliente.get(ROTA, auth=BETO).status_code == 403
    assert cliente.put(f"{ROTA}/{conta}", json={"pessoa_id": ids["beto"]}, auth=BETO).status_code == 403
    assert cliente.get(ROTA).status_code == 401
    assert cliente.put(f"{ROTA}/{conta}", json={"pessoa_id": ids["beto"]}).status_code == 401
    assert [c["pessoa_id"] for c in _contas(cliente)] == [None] * len(_contas(cliente))


def test_o_modulo_financas_sem_a_marca_de_admin_nao_basta(cliente, banco):
    """ana has the finance module; without the admin mark the control panel's routes refuse her."""
    assert cliente.get("/api/financas/edicoes", auth=ANA).status_code == 200
    assert cliente.get(ROTA, auth=ANA).status_code == 403


def test_conta_ou_pessoa_que_nao_existe_da_404_e_nada_muda(cliente, workspace, ids):
    conta = _contas(cliente)[0]["account_uuid"]
    versao = _versao(workspace, ids["ana"])
    assert cliente.put(f"{ROTA}/conta-que-nao-existe", json={"pessoa_id": ids["ana"]}, auth=ANA).status_code == 404
    assert cliente.put(f"{ROTA}/conta-que-nao-existe", json={"pessoa_id": None}, auth=ANA).status_code == 404
    assert cliente.put(f"{ROTA}/{conta}", json={"pessoa_id": "pessoa-que-nao-existe"}, auth=ANA).status_code == 404
    assert cliente.put(f"{ROTA}/{conta}", json={}, auth=ANA).status_code == 422   # no field is not "nobody's"
    assert [c["pessoa_id"] for c in _contas(cliente)] == [None] * len(_contas(cliente))
    assert _versao(workspace, ids["ana"]) == versao


def test_sem_a_tabela_publicada_as_rotas_respondem_503(cliente, workspace, ids):
    (workspace / "data" / "curated" / leitura.CONTAS).rename(workspace / "data" / "curated" / "fora")
    assert cliente.get(ROTA, auth=ANA).status_code == 503
    assert cliente.put(f"{ROTA}/x", json={"pessoa_id": None}, auth=ANA).status_code == 503


def test_o_pipeline_le_os_donos_e_um_banco_sem_a_tabela_le_vazio(cliente, workspace, ids, tmp_path):
    edicao = regras.edicao(workspace)
    conta = _contas(cliente)[0]["account_uuid"]
    cliente.put(f"{ROTA}/{conta}", json={"pessoa_id": ids["beto"]}, auth=ANA)
    conn = edicao.abrir_leitura(banco.caminho(workspace))
    try:
        assert edicao.ler_donos(conn) == {conta: ids["beto"]}
        assert edicao.dono_unico(conn) == ids["ana"]   # owning an account does not make an owner of edits
    finally:
        conn.close()

    antigo = tmp_path / "sem-a-tabela.db"
    sqlite3.connect(antigo).close()
    conn = edicao.abrir_leitura(antigo)
    try:
        assert edicao.ler_donos(conn) == {}
    finally:
        conn.close()


def test_o_comando_marca_toda_conta_sem_dono_uma_vez_e_nao_mostra_nenhuma(cliente, workspace, banco, ids, capsys):
    contas = _contas(cliente)
    cliente.put(f"{ROTA}/{contas[0]['account_uuid']}", json={"pessoa_id": ids["beto"]}, auth=ANA)
    versao = _versao(workspace, ids["ana"])
    comando = ["financas", "contas-sem-dono", "ANA", "--banco", str(banco), "--workspace", str(workspace)]

    assert main(comando) == 0
    saida = capsys.readouterr().out
    assert saida == f"contas que ganharam dono: {len(contas) - 1} (de ana); falta aplicar\n"
    assert not any(c["account_uuid"] in saida for c in contas)
    assert [c["pessoa_id"] for c in _contas(cliente)] == [ids["beto"]] + [ids["ana"]] * (len(contas) - 1)
    assert _versao(workspace, ids["ana"]) == versao + 1

    assert main(comando) == 0   # a second run finds nothing to mark and is not an edit
    assert capsys.readouterr().out.startswith("contas que ganharam dono: 0 ")
    assert _versao(workspace, ids["ana"]) == versao + 1


def test_o_comando_recusa_pessoa_workspace_ou_tabela_que_nao_existe(workspace, banco, tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("NINHO_WORKSPACE", raising=False)
    base = ["financas", "contas-sem-dono"]
    assert main([*base, "ninguem", "--banco", str(banco), "--workspace", str(workspace)]) == 1
    assert "ninguém com o nome ninguem" in capsys.readouterr().err
    assert main([*base, "ana", "--banco", str(banco)]) == 1
    assert "NINHO_WORKSPACE" in capsys.readouterr().err
    assert main([*base, "ana", "--banco", str(banco), "--workspace", str(tmp_path)]) == 1
    assert "workspace.yaml" in capsys.readouterr().err
    (workspace / "data" / "curated" / leitura.CONTAS).rename(workspace / "data" / "curated" / "fora")
    assert main([*base, "ana", "--banco", str(banco), "--workspace", str(workspace)]) == 1
    assert leitura.CONTAS in capsys.readouterr().err
