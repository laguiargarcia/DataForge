"""The split of an expense between two people of the house (df-rzldh.2): who paid marks it on an expense of
her own, with another person who has finances; it is data of ninho only, so no version goes up
(docs/caixas/casa.ninho.financasNinho.md)."""
import os
import shutil
from pathlib import Path

import polars as pl
import pytest

from ninho.financas import divisoes, leitura
from ninho.servidor import banco as banco_do_app
from ninho.servidor import pessoas
from tests.ninho.conftest import AUTH, BETO, IDS
from tests.ninho.test_edicoes import _dar_financas_ao_beto, _versao

ROTA = "/api/financas/divisoes"


def _da_ana(workspace, gasto: bool) -> str:
    """An id of one of ana's published transactions: an expense, or an income."""
    linhas = pl.read_delta(str(workspace / "data" / "curated" / leitura.TABELA)).filter(
        (pl.col("pessoa") == IDS["ana"]) & ((pl.col("amount_signed") < 0) if gasto else (pl.col("amount_signed") > 0)))
    return linhas["id"][0]


def _divisoes() -> list[tuple]:
    with banco_do_app.aberto(os.environ["NINHO_BANCO"]) as conn:
        return conn.execute("SELECT pessoa, transacao_id, modo, outra_pessoa FROM financas_divisoes").fetchall()


@pytest.fixture
def beto_com_financas(cliente):
    """beto has finances once ana's first read adopted the demo's edits (two people with the module before
    that is a 409 of the edits, not of the split)."""
    antes = _versao(cliente, AUTH)
    _dar_financas_ao_beto()
    return antes


def test_dividir_trocar_e_desfazer_um_gasto_proprio_sem_subir_versao(cliente, workspace, beto_com_financas):
    gasto = _da_ana(workspace, gasto=True)

    r = cliente.put(ROTA, json={"transacao_id": gasto, "modo": "metade", "outra_pessoa": IDS["beto"]}, auth=AUTH)

    assert r.status_code == 200, r.text
    assert {k: v for k, v in r.json().items() if k != "dividido_em"} == {
        "transacao_id": gasto, "modo": "metade", "outra_pessoa": IDS["beto"]}
    assert _divisoes() == [(IDS["ana"], gasto, "metade", IDS["beto"])]
    assert cliente.put(ROTA, json={"transacao_id": gasto, "modo": "tudo_do_outro", "outra_pessoa": IDS["beto"]},
                       auth=AUTH).status_code == 200
    assert _divisoes() == [(IDS["ana"], gasto, "tudo_do_outro", IDS["beto"])]
    assert cliente.request("DELETE", ROTA, json={"transacao_id": gasto}, auth=AUTH).status_code == 204
    assert _divisoes() == []
    assert (_versao(cliente, AUTH), _versao(cliente, BETO)) == (beto_com_financas, 0)


def test_transacao_de_outra_pessoa_e_404_igual_a_uma_que_nao_existe(cliente, workspace, beto_com_financas):
    """beto asks for ana's expense: the same bytes as an id nobody published, and nothing is written."""
    def pedir(transacao_id: str):
        return cliente.put(ROTA, json={"transacao_id": transacao_id, "modo": "metade", "outra_pessoa": IDS["ana"]},
                           auth=BETO)

    da_ana, inexistente = pedir(_da_ana(workspace, gasto=True)), pedir("t-que-nao-existe")

    assert (da_ana.status_code, da_ana.content) == (inexistente.status_code, inexistente.content)
    assert da_ana.status_code == 404
    desfazer = cliente.request("DELETE", ROTA, json={"transacao_id": _da_ana(workspace, gasto=True)}, auth=BETO)
    assert desfazer.status_code == 404
    assert _divisoes() == []


def test_entrada_e_outra_pessoa_invalida_sao_422_sem_gravar(cliente, workspace, banco):
    """beto has no finances; caio, who has, is the split that passes once the refusals wrote nothing."""
    gasto = _da_ana(workspace, gasto=True)
    with banco_do_app.aberto(banco) as conn:
        caio = pessoas.criar(conn, "caio", "senha-falsa-do-caio", ["financas"])["id"]

    def pedir(transacao_id: str, outra: str) -> int:
        return cliente.put(ROTA, json={"transacao_id": transacao_id, "modo": "metade", "outra_pessoa": outra},
                           auth=AUTH).status_code

    assert pedir(_da_ana(workspace, gasto=False), IDS["beto"]) == 422   # an income
    assert pedir(gasto, IDS["beto"]) == 422                              # beto has no finances
    assert pedir(gasto, IDS["ana"]) == 422                               # herself
    assert pedir(gasto, "p-ninguem") == 422                              # nobody has this id
    assert cliente.request("DELETE", ROTA, json={"transacao_id": gasto}, auth=AUTH).status_code == 404
    assert _divisoes() == []
    assert pedir(gasto, caio) == 200


def test_um_valor_zero_nao_e_gasto(monkeypatch, banco):
    monkeypatch.setattr(leitura, "valor", lambda *_: 0.0)
    with banco_do_app.aberto(banco) as conn, pytest.raises(divisoes.Recusa, match="só um gasto"):
        divisoes.dividir(conn, Path("ws"), IDS["ana"], "t-zero", "metade", IDS["beto"])


def test_sem_a_tabela_publicada_e_503(cliente, workspace):
    shutil.rmtree(workspace / "data" / "curated" / leitura.TABELA)

    r = cliente.put(ROTA, json={"transacao_id": "t-1", "modo": "metade", "outra_pessoa": IDS["beto"]}, auth=AUTH)

    assert r.status_code == 503


@pytest.mark.parametrize("corpo", [{"transacao_id": "t-secreta", "modo": "um_terco", "outra_pessoa": "p-x"},
                                   {"transacao_id": "t-secreta", "modo": "metade"}])
def test_corpo_fora_da_forma_e_um_422_fixo_que_nao_repete_o_corpo(cliente, corpo):
    r = cliente.put(ROTA, json=corpo, auth=AUTH)

    assert r.status_code == 422
    assert r.json() == {"detail": "transação, divisão e outra pessoa fora da forma esperada"}
