"""The split of an expense between two people of the house (df-rzldh.2): who paid marks it on an expense of
her own, with another person who has finances; it is data of ninho only, so no version goes up
(docs/caixas/casa.ninho.financasNinho.md). Both people see it, and what each owes (df-rzldh.3): the other only
the date, description, value, her part and who paid (docs/architecture-v2/people-and-visibility.md)."""
import os
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import polars as pl
import pytest
from hypothesis import given, strategies as st

from ninho.financas import divisoes, leitura
from ninho.financas.rotas import DIVISOES, rotas
from ninho.servidor import banco as banco_do_app
from ninho.servidor import pessoas
from tests.ninho.conftest import AUTH, BETO, IDS
from tests.ninho.test_edicoes import _dar_financas_ao_beto, _versao
from tests.ninho.test_por_pessoa import _mes, lagos  # noqa: F401 -- lagos is a fixture of the byte check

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


def _publicar(workspace, transacao_id: str, **colunas) -> None:
    """The published row of <transacao_id> with <colunas> changed (an amount, its owner, its id)."""
    tabela = str(workspace / "data" / "curated" / leitura.TABELA)
    pl.read_delta(tabela).with_columns(**{c: pl.when(pl.col("id") == transacao_id).then(pl.lit(v)).otherwise(pl.col(c))
                                          for c, v in colunas.items()}).write_delta(tabela, mode="overwrite")


def _dividir(cliente, transacao_id: str, modo: str) -> None:
    r = cliente.put(ROTA, json={"transacao_id": transacao_id, "modo": modo, "outra_pessoa": IDS["beto"]}, auth=AUTH)
    assert r.status_code == 200, r.text


@pytest.fixture
def de_100(workspace, beto_com_financas) -> str:
    """An expense of ana's of R$ 100, published."""
    gasto = _da_ana(workspace, gasto=True)
    _publicar(workspace, gasto, amount_signed=-100.0)
    return gasto


@pytest.mark.parametrize(("modo", "parte"), [("metade", 50.0), ("tudo_do_outro", 100.0)])
def test_o_gasto_de_ana_dividido_da_o_mesmo_saldo_as_duas(cliente, de_100, modo, parte):
    _dividir(cliente, de_100, modo)

    ana, beto = (cliente.get(ROTA, auth=quem).json() for quem in (AUTH, BETO))

    saldo = [{"deve": IDS["beto"], "a": IDS["ana"], "valor": parte}]
    assert (ana["saldos"], beto["saldos"]) == (saldo, saldo)
    linha = {k: v for k, v in ana["transacoes"][0].items() if k not in ("data", "descricao")}
    assert linha == {"valor": 100.0, "parte": parte, "pagou": IDS["ana"], "transacao_id": de_100}


def test_a_outra_recebe_so_data_descricao_valor_parte_e_quem_pagou(cliente, de_100):
    _dividir(cliente, de_100, "metade")

    r = cliente.get(ROTA, auth=BETO)

    [linha] = r.json()["transacoes"]
    assert set(linha) == {"data", "descricao", "valor", "parte", "pagou"}
    assert de_100.encode() not in r.content
    dela = cliente.get(ROTA, auth=AUTH).json()["transacoes"][0]
    assert linha == {k: v for k, v in dela.items() if k != "transacao_id"}


@pytest.mark.parametrize("mudanca", [{"id": "t-com-outro-id"}, {"pessoa": IDS["beto"]}], ids=["id-mudou", "conta-mudou-de-dono"])
def test_a_divisao_cuja_transacao_nao_e_mais_publicada_como_de_quem_pagou_nao_conta(cliente, workspace, de_100, mudanca):
    _dividir(cliente, de_100, "metade")
    _publicar(workspace, de_100, **mudanca)

    for quem in (AUTH, BETO):
        assert cliente.get(ROTA, auth=quem).json() == {"saldos": [], "transacoes": []}


def test_sem_divisao_nenhuma_e_vazio_e_a_leitura_nao_cria_a_tabela(cliente, beto_com_financas):
    assert cliente.get(ROTA, auth=BETO).json() == {"saldos": [], "transacoes": []}
    with banco_do_app.aberto(os.environ["NINHO_BANCO"]) as conn:
        assert conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'financas_divisoes'").fetchone() is None


def test_o_admin_ve_so_as_proprias_e_pedir_as_de_outra_e_403(cliente, banco, de_100):
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_admin(conn, "beto", True)
    _dividir(cliente, de_100, "metade")

    assert cliente.get(ROTA, params={"pessoa": IDS["ana"]}, auth=BETO).status_code == 403
    assert cliente.get(ROTA, params={"pessoa": IDS["beto"]}, auth=BETO).json() == cliente.get(ROTA, auth=BETO).json()


DIVISAO = st.tuples(st.sampled_from(["ana", "beto"]), st.sampled_from(["metade", "tudo_do_outro"]),
                    st.integers(min_value=1, max_value=10**7))


def _vistas(lista: list[tuple[str, str, int]]) -> list[dict]:
    """``divisoes.ver`` for ana and for beto over splits between them (who paid, how, cents), every transaction
    published as the payer's."""
    publicadas = {}
    with closing(sqlite3.connect(":memory:")) as conn, pytest.MonkeyPatch.context() as mp:
        conn.execute(divisoes._TABELA)
        for n, (pagou, modo, centavos) in enumerate(lista):
            outra = "beto" if pagou == "ana" else "ana"
            conn.execute("INSERT INTO financas_divisoes VALUES (?, ?, ?, ?, 'x')", (pagou, f"t{n}", modo, outra))
            publicadas[(pagou, f"t{n}")] = {"date": n, "description_normalized": "LOJA", "amount_signed": -centavos / 100}
        mp.setattr(leitura, "divididas", lambda _w, pares: {p: publicadas[p] for p in pares})
        return [divisoes.ver(conn, Path("ws"), q) for q in ("ana", "beto")]


@given(st.lists(DIVISAO, max_size=8))
def test_o_saldo_e_o_mesmo_para_as_duas_e_e_a_soma_das_partes(lista):
    """Any splits between ana and beto (who paid, how, cents): both see the same balance, the net of the parts."""
    ana, beto = _vistas(lista)

    meios = sum((c if m == "metade" else 2 * c) * (1 if p == "ana" else -1) for p, m, c in lista)
    liquido = round(meios / 2)   # cents; an odd half-cent goes to the even cent
    assert ana["saldos"] == beto["saldos"]
    esperado = [] if not liquido else [
        {"deve": "beto", "a": "ana", "valor": liquido / 100} if liquido > 0 else {"deve": "ana", "a": "beto", "valor": -liquido / 100}]
    assert ana["saldos"] == esperado
    assert len(ana["transacoes"]) == len(beto["transacoes"]) == len(lista)


@pytest.mark.parametrize(("lista", "saldos"), [
    ([("ana", "metade", 1)], []),                                            # half a cent: to the even cent, 0
    ([("ana", "metade", 1)] * 3, [{"deve": "beto", "a": "ana", "valor": 0.02}]),   # 1.5 cents: to 2
    ([("ana", "metade", 1000), ("beto", "tudo_do_outro", 300)], [{"deve": "beto", "a": "ana", "valor": 2.0}]),
], ids=["meio-centavo", "um-centavo-e-meio", "liquido"])
def test_o_saldo_de_casos_fixos(lista, saldos):
    assert _vistas(lista)[0]["saldos"] == saldos


def test_quem_nao_esta_na_divisao_nao_ve_nada_dela_e_cada_par_tem_seu_saldo():
    """caio and ana split, and ana and beto: beto never sees the split of the other two, and ana has one balance each."""
    publicadas = {("ana", "t0"): {"date": 1, "description_normalized": "LOJA", "amount_signed": -6.0},
                  ("beto", "t1"): {"date": 2, "description_normalized": "FEIRA", "amount_signed": -4.0}}
    with closing(sqlite3.connect(":memory:")) as conn, pytest.MonkeyPatch.context() as mp:
        conn.execute(divisoes._TABELA)
        conn.executemany("INSERT INTO financas_divisoes VALUES (?, ?, 'metade', ?, 'x')",
                         [("ana", "t0", "caio"), ("beto", "t1", "ana")])
        mp.setattr(leitura, "divididas", lambda _w, pares: {p: publicadas[p] for p in pares})
        ana, beto, caio = (divisoes.ver(conn, Path("ws"), q) for q in ("ana", "beto", "caio"))
    assert ana["saldos"] == [{"deve": "ana", "a": "beto", "valor": 2.0}, {"deve": "caio", "a": "ana", "valor": 3.0}]
    assert [t["descricao"] for t in beto["transacoes"]] == ["FEIRA"]
    assert [t["descricao"] for t in caio["transacoes"]] == ["LOJA"]
    assert beto["saldos"] == [{"deve": "ana", "a": "beto", "valor": 2.0}]


def _outras_leituras(cliente, workspace, monkeypatch) -> dict[str, tuple[int, bytes]]:
    """Every other GET of /api/financas without a path parameter, as beto (the month for those that take it)."""
    monkeypatch.setenv("NINHO_WORKSPACE", str(workspace))
    caminhos = sorted(r.path for r in rotas.routes if "GET" in r.methods and "{" not in r.path and r.path != DIVISOES)
    respostas = {c: cliente.get(c, params={"mes": _mes(workspace)}, auth=BETO) for c in caminhos}
    return {c: (r.status_code, r.content) for c, r in respostas.items()}


def test_as_outras_rotas_respondem_a_beto_o_mesmo_com_e_sem_as_transacoes_e_divisoes_de_ana(cliente, lagos, monkeypatch):  # noqa: F811 -- the fixture imported above
    """The surprise gift's check (people-and-visibility.md): ana's rows and her split with beto change nothing beto
    receives elsewhere."""
    _dar_financas_ao_beto()
    sem_ana = _outras_leituras(cliente, lagos["sem_ana"], monkeypatch)
    assert {status for status, _ in sem_ana.values()} == {200}, sem_ana
    monkeypatch.setenv("NINHO_WORKSPACE", str(lagos["todos"]))
    gasto = pl.read_delta(str(lagos["todos"] / "data" / "curated" / leitura.TABELA)).filter(
        (pl.col("pessoa") == IDS["ana"]) & (pl.col("amount_signed") < 0))["id"][0]
    _dividir(cliente, gasto, "metade")
    assert cliente.get(ROTA, auth=BETO).json()["transacoes"]

    assert _outras_leituras(cliente, lagos["todos"], monkeypatch) == sem_ana
