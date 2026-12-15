"""The holdings and their aliases (df-jppv.5): the list the Investimentos screen reads and the alias
the person logged in gives a holding, an edit that the "apply" job publishes as the holding's name."""
import shutil

import polars as pl
import pytest

from ninho.financas import leitura
from ninho.financas.publicadas import PUBLICADAS
from tests.ninho.conftest import AUTH, BETO, IDS, rodar_job

ROTA = "/api/financas/investimentos"
APELIDO = "/api/financas/investimentos/apelido"
CAMPOS = {"holding_uuid", "nome", "apelido", "instituicao", "subtipo", "vencimento", "valor"}


def _lista(cliente) -> dict:
    r = cliente.get(ROTA, auth=AUTH)
    assert r.status_code == 200, r.text
    return r.json()


def _edicoes(cliente) -> dict:
    return cliente.get("/api/financas/edicoes", auth=AUTH).json()


def test_sem_sessao_e_sem_o_modulo_as_rotas_recusam(cliente):
    assert cliente.get(ROTA).status_code == 401
    assert cliente.put(APELIDO, json={"holding_uuid": "x", "apelido": "y"}).status_code == 401
    assert cliente.request("DELETE", APELIDO, json={"holding_uuid": "x"}).status_code == 401
    assert cliente.get(ROTA, auth=BETO).status_code == 403
    assert cliente.put(APELIDO, json={"holding_uuid": "x", "apelido": "y"}, auth=BETO).status_code == 403
    assert cliente.request("DELETE", APELIDO, json={"holding_uuid": "x"}, auth=BETO).status_code == 403


def test_a_lista_tem_cada_holding_ativo_e_a_soma_e_o_investido_do_resumo(cliente, workspace):
    lista = _lista(cliente)
    holdings = lista["holdings"]
    assert len(holdings) > 1
    assert all(set(h) == CAMPOS for h in holdings)
    assert [h["apelido"] for h in holdings] == [None] * len(holdings)
    assert sorted(h["holding_uuid"] for h in holdings) == sorted(
        h["holding_uuid"] for h in leitura.holdings_ativos(workspace, IDS["ana"]))
    assert [h["valor"] for h in holdings] == sorted((h["valor"] for h in holdings), reverse=True)
    assert lista["investido"] == pytest.approx(sum(h["valor"] for h in holdings))
    mes = cliente.get("/api/financas/meses", auth=AUTH).json()["meses"][0]
    assert lista["investido"] == pytest.approx(cliente.get(f"/api/financas/resumo?mes={mes}", auth=AUTH).json()["investido"])


def test_o_que_nao_conta_no_investido_ou_vale_zero_fica_fora_da_lista_e_nao_ganha_apelido(cliente, workspace):
    antes = _lista(cliente)
    inativo = {"name": "Inativo", "institution": None, "subtype": "CDB", "due_date": None, "snapshot_date": None,
               "pessoa": IDS["ana"]}
    pl.DataFrame([{**inativo, "holding_uuid": "resgatado-todo", "current_value": 0.0, "conta_no_investido": True},
                  {**inativo, "holding_uuid": "fora-do-investido", "current_value": 50.0, "conta_no_investido": False}],
                 schema=PUBLICADAS[leitura.HOLDINGS]).write_delta(
        workspace / "data" / "curated" / leitura.HOLDINGS, mode="append")
    assert _lista(cliente) == antes
    for holding_uuid in ("resgatado-todo", "fora-do-investido"):
        assert cliente.put(APELIDO, json={"holding_uuid": holding_uuid, "apelido": "x"}, auth=AUTH).status_code == 404


def test_sem_a_tabela_publicada_a_lista_e_o_apelido_respondem_503(cliente, workspace):
    shutil.rmtree(workspace / "data" / "curated" / leitura.HOLDINGS)
    assert cliente.get(ROTA, auth=AUTH).status_code == 503
    assert cliente.put(APELIDO, json={"holding_uuid": "x", "apelido": "y"}, auth=AUTH).status_code == 503


def test_o_apelido_e_gravado_sobe_a_versao_e_o_aplicar_o_publica_como_nome(cliente, workspace):
    alvo = _lista(cliente)["holdings"][0]
    antes = _edicoes(cliente)

    r = cliente.put(APELIDO, json={"holding_uuid": alvo["holding_uuid"], "apelido": "  Reserva da casa "}, auth=AUTH)
    assert alvo["holding_uuid"] not in str(r.request.url)   # the access log keeps the path: the holding goes in the body
    assert (r.status_code, r.json()) == (200, {"holding_uuid": alvo["holding_uuid"], "apelido": "Reserva da casa"})
    depois = _edicoes(cliente)
    assert (depois["versao"], depois["pendente"]) == (antes["versao"] + 1, True)
    gravado = {h["holding_uuid"]: h for h in _lista(cliente)["holdings"]}[alvo["holding_uuid"]]
    assert (gravado["apelido"], gravado["nome"]) == ("Reserva da casa", alvo["nome"])   # saved, not yet published

    # the same alias again is not an edit
    assert cliente.put(APELIDO, json={"holding_uuid": alvo["holding_uuid"], "apelido": "Reserva da casa"},
                       auth=AUTH).status_code == 200
    assert _edicoes(cliente)["versao"] == depois["versao"]

    rodar_job(workspace.parents[1], "reclassificar")
    publicado = {h["holding_uuid"]: h for h in _lista(cliente)["holdings"]}[alvo["holding_uuid"]]
    assert (publicado["apelido"], publicado["nome"]) == ("Reserva da casa", "Reserva da casa")
    assert _edicoes(cliente)["pendente"] is False


def test_tirar_o_apelido_sobe_a_versao_e_tirar_o_que_nao_existe_e_404(cliente):
    alvo = _lista(cliente)["holdings"][0]["holding_uuid"]
    cliente.put(APELIDO, json={"holding_uuid": alvo, "apelido": "Reserva"}, auth=AUTH)
    versao = _edicoes(cliente)["versao"]

    assert cliente.request("DELETE", APELIDO, json={"holding_uuid": alvo}, auth=AUTH).status_code == 204
    assert _edicoes(cliente)["versao"] == versao + 1
    assert {h["holding_uuid"]: h["apelido"] for h in _lista(cliente)["holdings"]}[alvo] is None
    assert cliente.request("DELETE", APELIDO, json={"holding_uuid": alvo}, auth=AUTH).status_code == 404
    assert _edicoes(cliente)["versao"] == versao + 1


def test_holding_que_nao_esta_publicado_e_404_e_nada_e_gravado(cliente):
    versao = _edicoes(cliente)["versao"]
    r = cliente.put(APELIDO, json={"holding_uuid": "nao-existe", "apelido": "Reserva"}, auth=AUTH)
    assert r.status_code == 404
    assert _edicoes(cliente)["versao"] == versao


@pytest.mark.parametrize("apelido", ["", "   ", "x" * 81])
def test_apelido_vazio_ou_longo_e_422_e_nada_e_gravado(cliente, apelido):
    alvo = _lista(cliente)["holdings"][0]["holding_uuid"]
    versao = _edicoes(cliente)["versao"]
    assert cliente.put(APELIDO, json={"holding_uuid": alvo, "apelido": apelido}, auth=AUTH).status_code == 422
    assert _edicoes(cliente)["versao"] == versao


@pytest.mark.parametrize("corpo", [{"holding_uuid": "segredo-do-corpo"}, {"apelido": "segredo-do-corpo"},
                                   {"holding_uuid": 7, "apelido": "segredo-do-corpo"}])
def test_corpo_fora_da_forma_e_422_fixo_que_nao_devolve_o_que_veio(cliente, corpo):
    r = cliente.put(APELIDO, json=corpo, auth=AUTH)
    assert (r.status_code, r.json()) == (422, {"detail": "investimento e apelido fora da forma esperada"})
    assert "segredo-do-corpo" not in r.text
