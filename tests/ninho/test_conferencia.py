"""The balance check at the server (df-8x0m.23.19.6): the two published tables as the pipeline writes
them, and the explanation of a difference, which is the person's own (docs/architecture-v2/edits.md)."""
import shutil
from datetime import date, datetime

import polars as pl
import pytest

from ninho.financas import leitura
from tests.ninho.conftest import AUTH, BETO, IDS
from tests.ninho.test_edicoes import _dar_financas_ao_beto, _versao

CONTA = "conta-falsa-1"
ATE = "2026-03-10T12:00:00+00:00"
ROTA = "/api/financas/explicacoes"
INTERVALO = {"conta": CONTA, "ate": ATE}
FECHA = "2026-04-10T12:00:00+00:00"


def _instante(texto: str) -> datetime:
    return datetime.fromisoformat(texto)


def _publicar(workspace, tabela: str, linhas: list[dict], schema: dict) -> None:
    pl.DataFrame(linhas, schema=schema).write_delta(str(workspace / "data" / "curated" / tabela), mode="overwrite")


def _conferencia(workspace, ate: str = ATE) -> None:
    tz = pl.Datetime("us", "UTC")
    base = {"account_uuid": CONTA, "pessoa": IDS["ana"], "de": _instante("2026-03-01T12:00:00+00:00"), "coletado_em": date(2026, 3, 10),
            "saldo_de": 100.0, "saldo_ate": 150.0, "variacao_saldo": 50.0, "soma_lancamentos": 40.0,
            "n_lancamentos": 3, "diferenca_acumulada": 10.0, "explicacao": None, "saldo_contraditorio": False,
            "saldo_calculado": 150.0}
    linhas = [{**base, "ate": _instante(ate), "diferenca": 10.0, "estado": "nao_fecha"},
              {**base, "ate": _instante(FECHA), "diferenca": 0.0, "estado": "fecha"}]
    esquema = {"account_uuid": pl.String, "pessoa": pl.String, "de": tz, "ate": tz, "coletado_em": pl.Date, "saldo_de": pl.Float64,
               "saldo_ate": pl.Float64, "variacao_saldo": pl.Float64, "soma_lancamentos": pl.Float64,
               "n_lancamentos": pl.Int64, "diferenca": pl.Float64, "diferenca_acumulada": pl.Float64,
               "estado": pl.String, "explicacao": pl.String, "saldo_contraditorio": pl.Boolean,
               "saldo_calculado": pl.Float64}
    _publicar(workspace, "conferencia_saldo", linhas, esquema)
    _publicar(workspace, "lancamentos_suspeitos", [{
        "transaction_id": "t-falsa", "account_uuid": CONTA, "pessoa": IDS["ana"], "date": date(2026, 3, 5), "amount": -12.5,
        "description": "LOJA FALSA", "status": "POSTED", "motivo": "uma_coleta_so", "primeira_coleta": date(2026, 3, 5),
        "ultima_coleta": date(2026, 3, 5), "n_coletas": 1, "intervalo_de": _instante("2026-03-01T12:00:00+00:00"),
        "intervalo_ate": _instante(ATE), "intervalo_estado": "nao_fecha"}],
        {"transaction_id": pl.String, "account_uuid": pl.String, "pessoa": pl.String, "date": pl.Date, "amount": pl.Float64,
         "description": pl.String, "status": pl.String, "motivo": pl.String, "primeira_coleta": pl.Date,
         "ultima_coleta": pl.Date, "n_coletas": pl.Int64, "intervalo_de": tz, "intervalo_ate": tz,
         "intervalo_estado": pl.String})


@pytest.fixture
def com_conferencia(workspace):
    _conferencia(workspace)
    return workspace


def test_a_conferencia_traz_as_duas_tabelas_com_datas_e_instantes_em_texto_iso(cliente, com_conferencia):
    r = cliente.get("/api/financas/conferencia", auth=AUTH)

    assert r.status_code == 200
    corpo = r.json()
    assert [(i["ate"], i["estado"], i["coletado_em"]) for i in corpo["intervalos"]] == [
        (ATE, "nao_fecha", "2026-03-10"), (FECHA, "fecha", "2026-03-10")]
    assert corpo["suspeitos"][0]["intervalo_ate"] == ATE
    assert corpo["suspeitos"][0]["date"] == "2026-03-05"
    assert corpo["explicacoes"] == []


def test_sem_as_tabelas_publicadas_cada_uma_vem_nula_e_a_rota_responde_200(cliente, workspace):
    shutil.rmtree(workspace / "data" / "curated" / "conferencia_saldo")
    shutil.rmtree(workspace / "data" / "curated" / "lancamentos_suspeitos")

    r = cliente.get("/api/financas/conferencia", auth=AUTH)

    assert (r.status_code, r.json()) == (200, {"intervalos": None, "suspeitos": None, "explicacoes": []})
    assert leitura.conferencia_saldo(workspace, IDS["ana"]) is None


def test_explicar_grava_a_diferenca_de_agora_sobe_a_versao_e_aparece_na_leitura(cliente, com_conferencia):
    antes = _versao(cliente, AUTH)

    r = cliente.put(ROTA, json={**INTERVALO, "motivo": "  tarifa antiga  "}, auth=AUTH)

    assert (r.status_code, r.json()) == (200, {"conta": CONTA, "ate": ATE, "diferenca": 10.0, "motivo": "tarifa antiga"})
    assert _versao(cliente, AUTH) == antes + 1
    assert cliente.get("/api/financas/conferencia", auth=AUTH).json()["explicacoes"] == [
        {"conta": CONTA, "ate": ATE, "diferenca": 10.0, "motivo": "tarifa antiga"}]


def test_explicar_de_novo_troca_o_motivo_e_desfazer_apaga(cliente, com_conferencia):
    cliente.put(ROTA, json={**INTERVALO, "motivo": "um"}, auth=AUTH)
    cliente.put(ROTA, json={**INTERVALO, "motivo": "dois"}, auth=AUTH)
    assert [e["motivo"] for e in cliente.get("/api/financas/conferencia", auth=AUTH).json()["explicacoes"]] == ["dois"]

    assert cliente.request("DELETE", ROTA, json=INTERVALO, auth=AUTH).status_code == 204

    assert cliente.get("/api/financas/conferencia", auth=AUTH).json()["explicacoes"] == []
    assert cliente.request("DELETE", ROTA, json=INTERVALO, auth=AUTH).status_code == 404


@pytest.mark.parametrize("corpo", [
    {"conta": CONTA, "ate": FECHA, "motivo": "x"},                         # fecha: nada a explicar
    {"conta": CONTA, "ate": "2026-03-11T12:00:00+00:00", "motivo": "x"},   # intervalo que não existe
    {"conta": "outra-conta", "ate": ATE, "motivo": "x"},
    {"conta": CONTA, "ate": "nao-e-instante", "motivo": "x"},
    {**INTERVALO, "motivo": "   "},
])
def test_explicacoes_recusadas_dao_422_e_nao_mexem_na_versao(cliente, com_conferencia, corpo):
    antes = _versao(cliente, AUTH)

    assert cliente.put(ROTA, json=corpo, auth=AUTH).status_code == 422

    assert _versao(cliente, AUTH) == antes


@pytest.mark.parametrize("corpo", [{"motivo": "x"}, {"conta": CONTA, "motivo": "x"}, {"conta": 1, "ate": ATE, "motivo": "x"}])
def test_corpo_fora_da_forma_da_422_sem_devolver_a_conta(cliente, com_conferencia, corpo):
    r = cliente.put(ROTA, json=corpo, auth=AUTH)

    assert (r.status_code, r.json()) == (422, {"detail": "conta, fim do intervalo e motivo fora da forma esperada"})


def test_sem_a_tabela_da_conferencia_explicar_e_recusado(cliente, workspace):
    shutil.rmtree(workspace / "data" / "curated" / "conferencia_saldo")

    assert cliente.put(ROTA, json={**INTERVALO, "motivo": "x"}, auth=AUTH).status_code == 422


def test_desfazer_com_instante_invalido_da_422(cliente, com_conferencia):
    assert cliente.request("DELETE", ROTA, json={"conta": CONTA, "ate": "nao-e-instante"}, auth=AUTH).status_code == 422


def test_uma_pessoa_nao_ve_nem_apaga_a_explicacao_da_outra_e_a_escrita_nao_sobe_a_versao_dela(cliente, com_conferencia):
    assert cliente.put(ROTA, json={**INTERVALO, "motivo": "da ana"}, auth=AUTH).status_code == 200   # the first write adopts the old rows
    _dar_financas_ao_beto()
    versao_ana, versao_beto = _versao(cliente, AUTH), _versao(cliente, BETO)

    assert cliente.get("/api/financas/conferencia", auth=BETO).json()["explicacoes"] == []
    assert cliente.request("DELETE", ROTA, json=INTERVALO, auth=BETO).status_code == 404
    assert _versao(cliente, BETO) == versao_beto
    assert [e["motivo"] for e in cliente.get("/api/financas/conferencia", auth=AUTH).json()["explicacoes"]] == ["da ana"]

    r = cliente.put(ROTA, json={**INTERVALO, "motivo": "do beto"}, auth=BETO)   # her account's interval is not his (df-8x0m.23.6.8.8)
    assert (r.status_code, r.json()["detail"]) == (422, "intervalo não encontrado na conferência")
    assert [e["motivo"] for e in cliente.get("/api/financas/conferencia", auth=AUTH).json()["explicacoes"]] == ["da ana"]
    assert (_versao(cliente, AUTH), _versao(cliente, BETO)) == (versao_ana, versao_beto)


def test_a_conferencia_pede_login(cliente):
    assert cliente.get("/api/financas/conferencia").status_code == 401
    assert cliente.put(ROTA, json={**INTERVALO, "motivo": "x"}).status_code == 401
    assert cliente.request("DELETE", ROTA, json=INTERVALO).status_code == 401


@pytest.mark.parametrize("forma", ["2026-03-10T12:00:00Z", "2026-03-10T09:00:00-03:00", "2026-03-10T12:00:00.000000+00:00"])
def test_o_instante_em_outra_forma_acha_o_mesmo_registro(cliente, com_conferencia, forma):
    intervalo = {"conta": CONTA, "ate": forma}
    assert cliente.put(ROTA, json={**intervalo, "motivo": "x"}, auth=AUTH).json()["ate"] == ATE

    assert cliente.request("DELETE", ROTA, json=intervalo, auth=AUTH).status_code == 204
    assert cliente.get("/api/financas/conferencia", auth=AUTH).json()["explicacoes"] == []


def test_o_instante_com_fracao_de_segundo_como_na_prod(cliente, workspace):
    fim = "2026-03-10T12:00:00.123456+00:00"
    _conferencia(workspace, fim)
    intervalo = {"conta": CONTA, "ate": fim}

    assert cliente.put(ROTA, json={**intervalo, "motivo": "x"}, auth=AUTH).json()["ate"] == fim
    assert cliente.put(ROTA, json={"conta": CONTA, "ate": "2026-03-10T09:00:00.123456-03:00", "motivo": "y"},
                       auth=AUTH).status_code == 200
    assert [e["motivo"] for e in cliente.get("/api/financas/conferencia", auth=AUTH).json()["explicacoes"]] == ["y"]
    assert cliente.request("DELETE", ROTA, json=intervalo, auth=AUTH).status_code == 204
