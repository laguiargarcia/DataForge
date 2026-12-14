"""O que mudou (df-1jt6e): a rota que lê o histórico das edições de uma pessoa, quem mudou cada coisa, e que
nenhuma rota muda nem apaga uma linha dele."""
from datetime import datetime

import pytest

from ninho.financas import leitura
from ninho.servidor import banco as banco_do_app
from ninho.servidor import pessoas
from tests.ninho.conftest import ANA, BETO, IDS

ROTA = "/api/financas/historico"


def _historico(cliente, auth=ANA, **params) -> dict:
    r = cliente.get(ROTA, params=params, auth=auth)
    assert r.status_code == 200, r.text
    return r.json()


def test_uma_edicao_de_categoria_grava_autor_quando_antes_e_depois(cliente):
    nova = {"subcategoria": "Feira falsa", "categoria": "Alimentação", "tipo": "Essencial"}
    assert cliente.post("/api/financas/categorias", json=nova, auth=ANA).status_code == 201
    mudada = {**nova, "categoria": "Casa"}
    assert cliente.put("/api/financas/categorias/Feira falsa", json=mudada, auth=ANA).status_code == 200

    corpo = _historico(cliente)
    mais_nova, criada = corpo["historico"][:2]
    assert {k: mais_nova[k] for k in ("autor", "o_que", "chave", "antes", "depois")} == {
        "autor": IDS["ana"], "o_que": "categoria", "chave": "Feira falsa", "antes": nova, "depois": mudada}
    assert (criada["antes"], criada["depois"]) == (None, nova)
    assert datetime.fromisoformat(mais_nova["quando"]) >= datetime.fromisoformat(criada["quando"])
    assert corpo["pessoas"] == {IDS["ana"]: "ana"}


@pytest.mark.parametrize("metodo", ["POST", "PUT", "PATCH", "DELETE"])
def test_nenhuma_rota_muda_nem_apaga_o_historico(cliente, metodo):
    cliente.post("/api/financas/categorias", json={"subcategoria": "X", "categoria": "Y", "tipo": "Essencial"}, auth=ANA)
    antes = _historico(cliente)
    assert cliente.request(metodo, ROTA, json={}, auth=ANA).status_code == 405
    assert _historico(cliente) == antes


def test_a_troca_de_dono_aparece_para_os_dois_com_o_admin_como_autor_e_o_nome_da_conta(cliente, workspace, banco):
    _historico(cliente)   # ana sozinha adota as edições da semente; depois beto ganha o módulo
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_admin(conn, "ana", True)
        pessoas.definir_modulos(conn, "beto", ["financas"])
    conta = leitura.contas_publicadas(workspace)[0]
    assert cliente.put("/api/admin/contas", json={"account_uuid": conta["account_uuid"], "pessoa_id": IDS["beto"]},
                       auth=ANA).status_code == 200

    do_beto = _historico(cliente, auth=BETO)
    assert [(h["autor"], h["o_que"], h["depois"]) for h in do_beto["historico"]] == [(IDS["ana"], "dono", {"pessoa": IDS["beto"]})]
    assert do_beto["contas"] == {conta["account_uuid"]: conta["nome"]}
    assert do_beto["pessoas"] == {IDS["ana"]: "ana", IDS["beto"]: "beto"}
    assert _historico(cliente, pessoa=IDS["beto"]) == do_beto   # o admin lê o de outra pessoa


def test_quem_nao_e_admin_nao_le_o_historico_de_outra_pessoa_e_sem_dono_nao_tem(cliente, banco):
    _historico(cliente)
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_modulos(conn, "beto", ["financas"])
    assert cliente.get(ROTA, params={"pessoa": IDS["ana"]}, auth=BETO).status_code == 403
    assert cliente.get(ROTA).status_code == 401
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_admin(conn, "ana", True)
    assert cliente.get(ROTA, params={"pessoa": "sem-dono"}, auth=ANA).status_code == 422
