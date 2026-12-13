"""The person's decisions on entries of her queue (df-5exw.9): "não é real", "é real" and "são o mesmo",
recorded in the app database with the reason of the case and the status and amount she saw, only on
cases of her own accounts (docs/architecture-v2/edits.md, "The decisions on the queue")."""
import shutil
from datetime import date

import polars as pl
import pytest

from ninho.financas import leitura
from ninho.servidor import banco as banco_do_app
from ninho.servidor import pessoas
from tests.ninho.conftest import AUTH, BETO, IDS
from tests.ninho.test_edicoes import _dar_financas_ao_beto, _versao

ROTA = "/api/financas/decisoes"
SUMIU, UMA = "pendente_que_sumiu", "uma_coleta_so"
CASO = {"transacao_id": "t-ana-1", "motivo": SUMIU}


def _suspeitos(workspace) -> None:
    """The published queue: two cases of ana's (one entry under two reasons) and one of beto's."""
    linhas = [("t-ana-1", IDS["ana"], "PENDING", -12.5, SUMIU), ("t-ana-1", IDS["ana"], "PENDING", -12.5, UMA),
              ("t-ana-2", IDS["ana"], "POSTED", 30.0, UMA), ("t-ana-3", IDS["ana"], None, 5.0, UMA),
              ("t-beto-1", IDS["beto"], "PENDING", -7.0, SUMIU)]
    pl.DataFrame([{"transaction_id": t, "account_uuid": "conta-falsa", "pessoa": p, "date": date(2026, 3, 5),
                   "amount": valor, "description": "LOJA FALSA", "status": status, "motivo": motivo,
                   "primeira_coleta": date(2026, 3, 5), "ultima_coleta": date(2026, 3, 5), "n_coletas": 1}
                  for t, p, status, valor, motivo in linhas]).write_delta(
        str(workspace / "data" / "curated" / leitura.SUSPEITOS), mode="overwrite",
        delta_write_options={"schema_mode": "overwrite"})


@pytest.fixture
def com_fila(workspace):
    _suspeitos(workspace)
    return workspace


def _decisoes(cliente, auth=AUTH) -> list[dict]:
    r = cliente.get(ROTA, auth=auth)
    assert r.status_code == 200, r.text
    return r.json()["decisoes"]


def _uma_transacao_publicada(workspace, dono: str) -> str:
    return leitura.fatos(workspace, dono)["id"][0]


def test_sem_sessao_e_sem_o_modulo_as_rotas_de_decisao_recusam(cliente):
    assert cliente.get(ROTA).status_code == 401
    assert cliente.put(ROTA, json={**CASO, "decisao": "e_real"}).status_code == 401
    assert cliente.get(ROTA, auth=BETO).status_code == 403
    assert cliente.put(ROTA, json={**CASO, "decisao": "e_real"}, auth=BETO).status_code == 403
    assert cliente.request("DELETE", ROTA, json=CASO, auth=BETO).status_code == 403


def test_decidir_grava_o_motivo_e_o_estado_visto_sobe_a_versao_e_aparece_na_leitura(cliente, com_fila):
    antes = _versao(cliente, AUTH)
    assert _decisoes(cliente) == []

    r = cliente.put(ROTA, json={**CASO, "decisao": "nao_e_real"}, auth=AUTH)

    assert r.status_code == 200, r.text
    assert "t-ana-1" not in str(r.request.url)   # the access log keeps the path: the id goes in the body
    gravada = {k: v for k, v in r.json().items() if k != "decidido_em"}
    assert gravada == {"transacao_id": "t-ana-1", "decisao": "nao_e_real", "mesmo_que": None,
                       "motivo_respondido": SUMIU, "status_visto": "PENDING", "valor_visto": -12.5}
    assert _versao(cliente, AUTH) == antes + 1
    assert _decisoes(cliente) == [r.json()]


def test_e_real_e_um_por_motivo_e_troca_o_nao_e_real_do_lancamento(cliente, com_fila):
    cliente.put(ROTA, json={**CASO, "decisao": "nao_e_real"}, auth=AUTH)

    r = cliente.put(ROTA, json={"transacao_id": "t-ana-1", "motivo": UMA, "decisao": "e_real"}, auth=AUTH)

    assert r.status_code == 200, r.text
    assert [(d["decisao"], d["motivo_respondido"]) for d in _decisoes(cliente)] == [("e_real", UMA)]
    assert cliente.put(ROTA, json={**CASO, "decisao": "e_real"}, auth=AUTH).status_code == 200
    assert [(d["decisao"], d["motivo_respondido"]) for d in _decisoes(cliente)] == [("e_real", SUMIU), ("e_real", UMA)]


def test_um_caso_publicado_sem_status_e_decidido_com_o_status_visto_nulo(cliente, com_fila):
    r = cliente.put(ROTA, json={"transacao_id": "t-ana-3", "motivo": UMA, "decisao": "e_real"}, auth=AUTH)

    assert (r.status_code, r.json()["status_visto"], r.json()["valor_visto"]) == (200, None, 5.0)


def test_sao_o_mesmo_aponta_um_lancamento_da_fila_ou_publicado_da_pessoa(cliente, com_fila):
    na_fila = cliente.put(ROTA, json={**CASO, "decisao": "sao_o_mesmo", "mesmo_que": "t-ana-2"}, auth=AUTH)
    publicada = _uma_transacao_publicada(com_fila, IDS["ana"])
    classificada = cliente.put(ROTA, json={"transacao_id": "t-ana-2", "motivo": UMA, "decisao": "sao_o_mesmo",
                                           "mesmo_que": publicada}, auth=AUTH)

    assert (na_fila.status_code, classificada.status_code) == (200, 200)
    assert {(d["transacao_id"], d["mesmo_que"]) for d in _decisoes(cliente)} == {("t-ana-1", "t-ana-2"), ("t-ana-2", publicada)}


@pytest.mark.parametrize("mesmo_que", ["t-beto-1", "t-que-nao-existe"])
def test_decisao_sao_o_mesmo_com_lancamento_de_outro_dono_e_recusada(cliente, com_fila, mesmo_que):
    antes = _versao(cliente, AUTH)

    r = cliente.put(ROTA, json={**CASO, "decisao": "sao_o_mesmo", "mesmo_que": mesmo_que}, auth=AUTH)

    assert r.status_code == 422
    assert (_decisoes(cliente), _versao(cliente, AUTH)) == ([], antes)


@pytest.mark.parametrize("caso", [
    {"transacao_id": "t-beto-1", "motivo": SUMIU},    # beto's case: as if it did not exist
    {"transacao_id": "t-ana-2", "motivo": SUMIU},     # her entry, but not in the queue for this reason
    {"transacao_id": "t-que-nao-existe", "motivo": SUMIU},
])
def test_decisao_sobre_caso_fora_da_fila_da_pessoa_e_404_sem_gravar(cliente, com_fila, caso):
    antes = _versao(cliente, AUTH)

    assert cliente.put(ROTA, json={**caso, "decisao": "nao_e_real"}, auth=AUTH).status_code == 404

    assert (_decisoes(cliente), _versao(cliente, AUTH)) == ([], antes)


def test_quem_nao_e_dono_da_conta_nao_decide_nem_ve_nem_desfaz_a_decisao_de_outro(cliente, com_fila):
    cliente.put(ROTA, json={**CASO, "decisao": "nao_e_real"}, auth=AUTH)   # ana adopts the demo's edits first
    _dar_financas_ao_beto()

    assert cliente.put(ROTA, json={**CASO, "decisao": "e_real"}, auth=BETO).status_code == 404
    assert _decisoes(cliente, BETO) == []
    assert cliente.request("DELETE", ROTA, json=CASO, auth=BETO).status_code == 404
    assert cliente.put(ROTA + f"?pessoa={IDS['ana']}", json={**CASO, "decisao": "e_real"}, auth=BETO).status_code == 403
    assert [d["decisao"] for d in _decisoes(cliente)] == ["nao_e_real"]


def test_desfazer_a_decisao_apaga_sobe_a_versao_e_desfazer_de_novo_e_404(cliente, com_fila):
    cliente.put(ROTA, json={**CASO, "decisao": "nao_e_real"}, auth=AUTH)
    antes = _versao(cliente, AUTH)

    assert cliente.request("DELETE", ROTA, json=CASO, auth=AUTH).status_code == 204

    assert (_decisoes(cliente), _versao(cliente, AUTH)) == ([], antes + 1)
    assert cliente.request("DELETE", ROTA, json=CASO, auth=AUTH).status_code == 404


def test_decisao_fora_da_lista_e_422_e_corpo_fora_da_forma_nao_devolve_o_id(cliente, com_fila):
    assert cliente.put(ROTA, json={**CASO, "decisao": "talvez"}, auth=AUTH).status_code == 422

    r = cliente.put(ROTA, json={"transacao_id": "t-ana-1", "decisao": "e_real"}, auth=AUTH)   # sem o motivo

    assert (r.status_code, r.json()) == (422, {"detail": "lançamento, decisão e motivo fora da forma esperada"})


def test_sem_a_fila_publicada_decidir_e_503_e_ler_as_decisoes_responde(cliente, com_fila):
    shutil.rmtree(com_fila / "data" / "curated" / leitura.SUSPEITOS)

    r = cliente.put(ROTA, json={**CASO, "decisao": "nao_e_real"}, auth=AUTH)

    assert (r.status_code, r.json()) == (503, {"detail": f"tabela publicada ausente: {leitura.SUSPEITOS}"})
    assert _decisoes(cliente) == []


def test_sem_as_transacoes_publicadas_o_503_de_sao_o_mesmo_diz_essa_tabela(cliente, com_fila):
    shutil.rmtree(com_fila / "data" / "curated" / leitura.TABELA)

    r = cliente.put(ROTA, json={**CASO, "decisao": "sao_o_mesmo", "mesmo_que": "t-ana-2"}, auth=AUTH)

    assert (r.status_code, r.json()) == (503, {"detail": f"tabela publicada ausente: {leitura.TABELA}"})


def test_as_linhas_sem_dono_nao_tem_decisoes_e_so_o_admin_as_pede(cliente, banco):
    assert cliente.get(ROTA + "?pessoa=sem-dono", auth=AUTH).status_code == 403
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_admin(conn, "ana", True)
    assert cliente.get(ROTA + "?pessoa=sem-dono", auth=AUTH).json() == {"decisoes": []}
