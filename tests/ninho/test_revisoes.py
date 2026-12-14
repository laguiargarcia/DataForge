"""The mark "revisado" (df-8ghce.1): PUT and DELETE /api/financas/revisoes write the logged person's own
marks in the app database, not an edit: the edits version does not move."""
import sqlite3
from contextlib import closing

import pytest

from ninho import banco as banco_de_edicoes
from ninho.financas import leitura, revisoes
from tests.ninho.conftest import AUTH, BETO, IDS
from tests.ninho.test_edicoes import _dar_financas_ao_beto, _versao

ROTA = "/api/financas/revisoes"


def _ids(workspace, dono: str, quantos: int) -> list[str]:
    return list(leitura.fatos(workspace, dono)["id"][:quantos])


def _marcados(workspace, pessoa: str) -> set[str]:
    with closing(sqlite3.connect(banco_de_edicoes.caminho(workspace))) as conn:
        return revisoes.revisados(conn, pessoa)


def _linhas(workspace) -> list[tuple]:
    with closing(sqlite3.connect(banco_de_edicoes.caminho(workspace))) as conn:
        return conn.execute("SELECT pessoa, transacao_id, origem FROM financas_revisoes ORDER BY transacao_id").fetchall()


def _apagar(cliente, corpo, auth=AUTH, **params):
    return cliente.request("DELETE", ROTA, json=corpo, auth=auth, params=params)


def test_sem_sessao_e_sem_o_modulo_as_rotas_recusam(cliente):
    corpo = {"transacao_ids": ["x"]}
    assert cliente.put(ROTA, json=corpo).status_code == 401
    assert cliente.put(ROTA, json=corpo, auth=BETO).status_code == 403
    assert _apagar(cliente, corpo, BETO).status_code == 403


def test_marcar_um_grava_com_origem_pessoa_e_nao_mexe_na_versao_das_edicoes(cliente, workspace):
    (um,) = _ids(workspace, IDS["ana"], 1)
    antes = _versao(cliente, AUTH)

    r = cliente.put(ROTA, json={"transacao_ids": [um]}, auth=AUTH)

    assert r.status_code == 204, r.text
    assert um not in str(r.request.url)   # the access log keeps the path: the id goes in the body
    assert _linhas(workspace) == [(IDS["ana"], um, "pessoa")]
    assert _versao(cliente, AUTH) == antes


def test_marcar_varios_e_marcar_de_novo_nao_duplica(cliente, workspace):
    tres = _ids(workspace, IDS["ana"], 3)

    assert cliente.put(ROTA, json={"transacao_ids": tres}, auth=AUTH).status_code == 204
    assert cliente.put(ROTA, json={"transacao_ids": [*tres[:2], tres[0]]}, auth=AUTH).status_code == 204

    assert _marcados(workspace, IDS["ana"]) == set(tres)
    assert len(_linhas(workspace)) == 3


def test_desmarcar_tira_so_os_pedidos_e_desmarcar_de_novo_passa(cliente, workspace):
    a, b = _ids(workspace, IDS["ana"], 2)
    cliente.put(ROTA, json={"transacao_ids": [a, b]}, auth=AUTH)

    assert _apagar(cliente, {"transacao_ids": [a]}).status_code == 204
    assert _apagar(cliente, {"transacao_ids": [a]}).status_code == 204

    assert _marcados(workspace, IDS["ana"]) == {b}


def test_desmarcar_sem_nenhuma_marca_nao_cria_a_tabela(cliente, workspace):
    (um,) = _ids(workspace, IDS["ana"], 1)

    assert _apagar(cliente, {"transacao_ids": [um]}).status_code == 204

    with closing(sqlite3.connect(banco_de_edicoes.caminho(workspace))) as conn:
        assert revisoes.revisados(conn, IDS["ana"]) == set()
        assert conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'financas_revisoes'").fetchone() is None


@pytest.mark.parametrize("metodo", ["PUT", "DELETE"])
def test_lancamento_que_nao_e_dela_ou_nao_foi_publicado_e_404_e_nada_muda(cliente, workspace, metodo):
    (dela,) = _ids(workspace, IDS["ana"], 1)
    for alheio in ("nao-existe", *_ids(workspace, IDS["beto"], 1)):
        r = cliente.request(metodo, ROTA, json={"transacao_ids": [dela, alheio]}, auth=AUTH)
        assert r.status_code == 404, (metodo, alheio)
    assert _marcados(workspace, IDS["ana"]) == set()


def test_o_404_de_desmarcar_nao_tira_marca_nenhuma(cliente, workspace):
    (dela,) = _ids(workspace, IDS["ana"], 1)
    cliente.put(ROTA, json={"transacao_ids": [dela]}, auth=AUTH)

    assert _apagar(cliente, {"transacao_ids": [dela, "nao-existe"]}).status_code == 404

    assert _marcados(workspace, IDS["ana"]) == {dela}


def test_pessoa_de_outro_e_403_inclusive_para_o_admin(cliente, workspace):
    _dar_financas_ao_beto()
    (dela,) = _ids(workspace, IDS["ana"], 1)

    assert cliente.put(ROTA, json={"transacao_ids": [dela]}, auth=AUTH, params={"pessoa": IDS["beto"]}).status_code == 403
    assert _apagar(cliente, {"transacao_ids": [dela]}, AUTH, pessoa=IDS["beto"]).status_code == 403
    assert cliente.put(ROTA, json={"transacao_ids": [dela]}, auth=BETO, params={"pessoa": IDS["ana"]}).status_code == 403
    assert _marcados(workspace, IDS["ana"]) == set()


def test_cada_pessoa_marca_so_as_suas_linhas(cliente, workspace):
    (dela,) = _ids(workspace, IDS["ana"], 1)
    assert cliente.put(ROTA, json={"transacao_ids": [dela]}, auth=AUTH).status_code == 204
    _dar_financas_ao_beto()

    assert cliente.put(ROTA, json={"transacao_ids": [dela]}, auth=BETO).status_code == 404
    assert _marcados(workspace, IDS["beto"]) == set()


@pytest.mark.parametrize("corpo", [{}, {"transacao_ids": []}, {"transacao_ids": [1]}, {"transacao_ids": "x"}])
@pytest.mark.parametrize("metodo", ["PUT", "DELETE"])
def test_corpo_fora_da_forma_e_422_fixo_que_nao_devolve_o_corpo(cliente, metodo, corpo):
    r = cliente.request(metodo, ROTA, json=corpo, auth=AUTH)

    assert r.status_code == 422
    assert r.json() == {"detail": "lançamentos fora da forma esperada"}


def test_varios_ids_leem_o_lago_uma_vez_so(cliente, workspace, monkeypatch):
    tres = _ids(workspace, IDS["ana"], 3)
    leituras = []
    original = leitura._ler
    monkeypatch.setattr(leitura, "_ler", lambda *args: leituras.append(args[1]) or original(*args))

    assert cliente.put(ROTA, json={"transacao_ids": tres}, auth=AUTH).status_code == 204

    assert leituras == [leitura.TABELA]


def test_a_leitura_de_quem_nao_tem_a_tabela_e_vazia_e_nao_a_cria(tmp_path):
    with closing(sqlite3.connect(tmp_path / "x.db")) as conn:
        assert revisoes.revisados(conn, "p") == set()
        assert conn.execute("SELECT count(*) FROM sqlite_master").fetchone() == (0,)


def test_origem_desconhecida_e_recusada(tmp_path):
    with closing(sqlite3.connect(tmp_path / "x.db")) as conn, pytest.raises(ValueError, match="origem"):
        revisoes.marcar(conn, "p", ["a"], "outra")
