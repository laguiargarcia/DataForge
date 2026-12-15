"""The ninho server reads the published table fact_transaction_classified of the synthetic run
(df-8x0m.23.13.2): `dataforge run GetFinance finance_demo` on a scratch copy writes the lake, and the
route of the transactions (all months, each with its bank; df-65be2) answers from it, read-only, only to a
person logged in who has finances.
"""

import shutil
from datetime import date

import polars as pl
import pytest

from ninho.financas import leitura
from tests.ninho.conftest import AUTH, IDS, Cliente

ROTA = "/api/financas/transacoes"


@pytest.fixture
def cliente(workspace_demo, banco, monkeypatch):
    monkeypatch.setenv("NINHO_WORKSPACE", str(workspace_demo))
    return Cliente()


def _tabela(workspace):
    return pl.read_delta(str(workspace / "data" / "curated" / leitura.TABELA))


def _um_mes(workspace):
    anomes = _tabela(workspace)["anomes_key"].max()
    return f"{anomes // 100}-{anomes % 100:02d}", anomes


def test_transacoes_de_todos_os_meses_com_sessao(cliente, workspace_demo):
    r = cliente.get(ROTA, auth=AUTH)
    assert r.status_code == 200
    transacoes = r.json()["transacoes"]
    esperadas = _tabela(workspace_demo)
    assert esperadas["anomes_key"].n_unique() > 1
    assert len(transacoes) == esperadas.height
    assert {t["id"] for t in transacoes} == set(esperadas["id"].to_list())
    assert all(set(t) == {*leitura.COLUNAS, "banco", "revisado"} for t in transacoes)


def test_cada_transacao_traz_o_banco_da_conta_dela(cliente, monkeypatch, workspace):
    # The demo has one bank: each account gets its own invented one, so a wrong join shows.
    caminho = workspace / "data" / "curated" / leitura.CONTAS
    contas = pl.read_delta(str(caminho)).with_columns(institution=pl.lit("Banco ") + pl.col("account_uuid"))
    contas.write_delta(str(caminho), mode="overwrite")
    banco_de = dict(contas.select("account_uuid", "institution").iter_rows())
    conta_de = dict(_tabela(workspace).select("id", "account_uuid").iter_rows())
    assert len(set(conta_de.values())) > 1
    monkeypatch.setenv("NINHO_WORKSPACE", str(workspace))
    transacoes = cliente.get(ROTA, auth=AUTH).json()["transacoes"]
    assert [t["banco"] for t in transacoes] == [banco_de[conta_de[t["id"]]] for t in transacoes]


def test_conta_que_o_dim_account_nao_tem_vem_sem_banco(cliente, monkeypatch, workspace):
    contas = workspace / "data" / "curated" / leitura.CONTAS
    pl.read_delta(str(contas)).head(0).write_delta(str(contas), mode="overwrite")
    monkeypatch.setenv("NINHO_WORKSPACE", str(workspace))
    transacoes = cliente.get(ROTA, auth=AUTH).json()["transacoes"]
    assert transacoes
    assert all(t["banco"] is None for t in transacoes)


def test_transacoes_vem_da_mais_recente_para_a_mais_antiga(cliente):
    datas = [t["date"] for t in cliente.get(ROTA, auth=AUTH).json()["transacoes"]]
    assert datas == sorted(datas, reverse=True)


@pytest.mark.parametrize("auth", [None, "ninguem", ""])
def test_sem_sessao_responde_401(cliente, auth):
    r = cliente.get(ROTA, auth=auth)
    assert r.status_code == 401
    assert "www-authenticate" not in r.headers   # nothing that makes a browser show its own box
    assert "transacoes" not in r.json()


def test_sem_ninho_banco_ninguem_entra(cliente, monkeypatch):
    """The people are in the app database: without it nobody can be checked, finances included."""
    monkeypatch.delenv("NINHO_BANCO")
    assert cliente.get(ROTA, auth=AUTH).status_code == 503


def test_sem_a_tabela_publicada_responde_503(cliente, monkeypatch, tmp_path):
    monkeypatch.setenv("NINHO_WORKSPACE", str(tmp_path))
    assert cliente.get(ROTA, auth=AUTH).status_code == 503


def test_a_leitura_nao_escreve_no_lago(cliente, workspace_demo):
    curated = workspace_demo / "data" / "curated"
    antes = sorted((p.relative_to(curated), p.stat().st_mtime_ns) for p in curated.rglob("*"))
    cliente.get(ROTA, auth=AUTH)
    assert sorted((p.relative_to(curated), p.stat().st_mtime_ns) for p in curated.rglob("*")) == antes


MESES = "/api/financas/meses"


def test_meses_sao_os_que_existem_do_mais_recente_ao_mais_antigo(cliente, workspace_demo):
    r = cliente.get(MESES, auth=AUTH)
    assert r.status_code == 200
    esperados = sorted(_tabela(workspace_demo)["anomes_key"].unique().to_list(), reverse=True)
    assert len(esperados) > 1
    assert r.json() == {"meses": [f"{a // 100}-{a % 100:02d}" for a in esperados]}


def test_meses_sem_sessao_responde_401(cliente):
    assert cliente.get(MESES).status_code == 401


def test_meses_sem_a_tabela_publicada_responde_503(cliente, monkeypatch, tmp_path):
    (tmp_path / "workspace.yaml").write_text("name: GetFinance\n", encoding="utf-8")
    monkeypatch.setenv("NINHO_WORKSPACE", str(tmp_path))
    r = cliente.get(MESES, auth=AUTH)
    assert r.status_code == 503
    assert leitura.TABELA in r.json()["detail"]


@pytest.mark.parametrize("ausente", [leitura.TABELA, leitura.CONTAS])
def test_transacoes_sem_uma_tabela_publicada_responde_503_nomeando_a_tabela(cliente, monkeypatch, workspace, ausente):
    shutil.rmtree(workspace / "data" / "curated" / ausente)
    monkeypatch.setenv("NINHO_WORKSPACE", str(workspace))
    r = cliente.get(ROTA, auth=AUTH)
    assert r.status_code == 503
    assert r.json()["detail"] == f"tabela publicada ausente: {ausente}"


RESUMO = "/api/financas/resumo"
TABELAS_DO_RESUMO = ("report_saude", "report_saude_categoria", "report_liquidity", "report_investimentos",
                     "report_cartao", leitura.TABELA)


def _workspace_falso(tmp_path):
    """A workspace with invented rows of 2026-03 (and one of 2026-02, left out of the month's summary), whose figures
    are small enough to add up by hand."""
    (tmp_path / "workspace.yaml").write_text("name: GetFinance\n", encoding="utf-8")
    curated = tmp_path / "data" / "curated"

    def gravar(nome, linhas):
        pl.DataFrame(linhas, schema_overrides={c: pl.Float64 for c in ("posicao",) if c in linhas}
                     | {c: pl.String for c in ("etl_merchant_key",) if c in linhas}).with_columns(
            pessoa=pl.lit(IDS["ana"])).write_delta(str(curated / nome))

    gravar("report_saude", {"anomes_key": [202602, 202603], "entradas": [1000.0, 5000.0],
                            "saidas_total": [10.0, 400.0], "sobra": [990.0, 4600.0]})
    gravar("report_saude_categoria", {
        "anomes_key": [202603] * 5 + [202602],
        "grupo": ["Entradas", "Essencial", "Essencial", "Não Essencial", "Não Essencial", "Essencial"],
        "categoria": ["Salário", "Mercado", "Transporte", "Lazer", "Compras", "Mercado"],
        "valor": [5000.0, 200.0, 100.0, 50.0, 50.0, 10.0]})
    gravar("report_liquidity", {"anomes_key": [202603], "caixa_saldo": [1234.5], "caixa_corrigido": [False],
                                "caixa_nao_fecha": [False]})
    gravar("report_investimentos", {"anomes_key": [202603], "posicao": [None]})
    gravar("report_cartao", {"anomes_key": [202603], "proxima_fatura": [321.0]})
    gravar(leitura.TABELA, {
        "id": ["a", "b", "c", "d", "e", "f", "g", "h"],
        "date": [date(2026, 3, 5), date(2026, 3, 9), date(2026, 3, 9), date(2026, 3, 2), date(2026, 3, 3),
                 date(2026, 3, 4), date(2026, 3, 6), date(2026, 2, 28)],
        "anomes_key": [202603] * 7 + [202602],   # h: the month before, same category, left out
        "etl_merchant_key": ["feira", "mercadao", None, "onibus", "cinema", "loja", "mercadinho", "padaria"],
        "amount_signed": [-120.0, -50.0, -30.0, -100.0, -50.0, -50.0, -999.0, -77.0],
        "account_type": ["CREDIT", "BANK", "BANK", "BANK", "CREDIT", "BANK", "BANK", "BANK"],
        "cash_flag": [True, True, True, True, True, True, False, True],
        "Tipo": ["Essencial"] * 4 + ["Não Essencial"] * 2 + ["Essencial"] * 2,
        "categoria": ["Mercado", "Mercado", "Mercado", "Transporte", "Lazer", "Compras", "Mercado", "Mercado"]})
    return tmp_path


def test_resumo_do_mes_confere_com_a_conta_feita_a_mao(cliente, monkeypatch, tmp_path):
    monkeypatch.setenv("NINHO_WORKSPACE", str(_workspace_falso(tmp_path)))
    r = cliente.get(RESUMO, params={"mes": "2026-03"}, auth=AUTH)
    assert r.status_code == 200
    corpo = r.json()
    assert {k: v for k, v in corpo.items() if k != "categorias"} == {
        "mes": "2026-03", "entrou": 5000.0, "saiu": 400.0, "sobrou": 4600.0,
        "fatura": 321.0, "na_conta": 1234.5, "na_conta_corrigido": False, "na_conta_nao_fecha": False, "investido": None}
    assert [(c["grupo"], c["categoria"], c["valor"], c["parcela"], c["largura"]) for c in corpo["categorias"]] == [
        ("Essencial", "Mercado", 200.0, 0.5, 1.0),
        ("Essencial", "Transporte", 100.0, 0.25, 0.5),
        ("Não Essencial", "Compras", 50.0, 0.125, 0.25),   # ties go by name: Compras before Lazer
        ("Não Essencial", "Lazer", 50.0, 0.125, 0.25)]
    mercado = corpo["categorias"][0]["transacoes"]   # cash lines only; newest first, same day by id
    assert mercado == [
        {"id": "b", "date": "2026-03-09", "nome": "mercadao", "valor": 50.0, "conta": "BANK"},
        {"id": "c", "date": "2026-03-09", "nome": None, "valor": 30.0, "conta": "BANK"},
        {"id": "a", "date": "2026-03-05", "nome": "feira", "valor": 120.0, "conta": "CREDIT"}]
    assert [t["id"] for t in corpo["categorias"][3]["transacoes"]] == ["e"]


def test_resumo_de_um_periodo_soma_os_meses_e_traz_os_saldos_do_ultimo(cliente, monkeypatch, tmp_path):
    # df-ynlyt: fevereiro e março de _workspace_falso. Os saldos só existem em março, o último mês.
    monkeypatch.setenv("NINHO_WORKSPACE", str(_workspace_falso(tmp_path)))
    r = cliente.get(RESUMO, params={"mes": "2026-02", "ate": "2026-03"}, auth=AUTH)
    assert r.status_code == 200
    corpo = r.json()
    assert {k: v for k, v in corpo.items() if k != "categorias"} == {
        "mes": "2026-02", "entrou": 6000.0, "saiu": 410.0, "sobrou": 5590.0,
        "fatura": 321.0, "na_conta": 1234.5, "na_conta_corrigido": False, "na_conta_nao_fecha": False, "investido": None}
    assert [(c["grupo"], c["categoria"], c["valor"], c["parcela"], c["largura"]) for c in corpo["categorias"]] == [
        ("Essencial", "Mercado", 210.0, 210 / 410, 1.0),
        ("Essencial", "Transporte", 100.0, 100 / 410, 100 / 210),
        ("Não Essencial", "Compras", 50.0, 50 / 410, 50 / 210),
        ("Não Essencial", "Lazer", 50.0, 50 / 410, 50 / 210)]
    assert [t["id"] for t in corpo["categorias"][0]["transacoes"]] == ["b", "c", "a", "h"]   # newest first, over the months


def test_resumo_de_um_periodo_traz_os_saldos_do_ultimo_mes_e_nao_de_outro(cliente, monkeypatch, tmp_path):
    # O último mês do período não tem saldo: a figura fica vazia, não a de março.
    monkeypatch.setenv("NINHO_WORKSPACE", str(_workspace_falso(tmp_path)))
    corpo = cliente.get(RESUMO, params={"mes": "2026-02", "ate": "2026-04"}, auth=AUTH).json()
    assert (corpo["entrou"], corpo["na_conta"], corpo["fatura"]) == (6000.0, None, None)
    um_mes = cliente.get(RESUMO, params={"mes": "2026-03", "ate": "2026-03"}, auth=AUTH).json()
    assert um_mes == cliente.get(RESUMO, params={"mes": "2026-03"}, auth=AUTH).json()


@pytest.mark.parametrize("ate", ["2026-02", "2026-13"], ids=["antes-do-mes", "invalido"])
def test_resumo_com_ate_antes_do_mes_ou_invalido_responde_422(cliente, ate):
    assert cliente.get(RESUMO, params={"mes": "2026-03", "ate": ate}, auth=AUTH).status_code == 422


def test_resumo_diz_quando_o_na_conta_e_o_saldo_calculado(cliente, monkeypatch, tmp_path):
    # df-27rx1: o banco contradisse o saldo de uma conta e o caixa do mês conta o calculado; a tela avisa.
    workspace = _workspace_falso(tmp_path)
    pl.DataFrame({"anomes_key": [202604], "caixa_saldo": [0.0], "caixa_corrigido": [True], "caixa_nao_fecha": [False],
                  "pessoa": [IDS["ana"]]}).write_delta(str(workspace / "data" / "curated" / "report_liquidity"),
                                                       mode="append")
    monkeypatch.setenv("NINHO_WORKSPACE", str(workspace))
    corpo = cliente.get(RESUMO, params={"mes": "2026-04"}, auth=AUTH).json()
    assert (corpo["na_conta"], corpo["na_conta_corrigido"], corpo["na_conta_nao_fecha"]) == (0.0, True, False)


def test_resumo_diz_quando_um_saldo_do_na_conta_nao_fecha(cliente, monkeypatch, tmp_path):
    # df-19vnu: um saldo não fecha com os lançamentos e não foi corrigido; a tela só avisa.
    workspace = _workspace_falso(tmp_path)
    pl.DataFrame({"anomes_key": [202604], "caixa_saldo": [500.0], "caixa_corrigido": [False], "caixa_nao_fecha": [True],
                  "pessoa": [IDS["ana"]]}).write_delta(str(workspace / "data" / "curated" / "report_liquidity"),
                                                       mode="append")
    monkeypatch.setenv("NINHO_WORKSPACE", str(workspace))
    corpo = cliente.get(RESUMO, params={"mes": "2026-04"}, auth=AUTH).json()
    assert (corpo["na_conta"], corpo["na_conta_corrigido"], corpo["na_conta_nao_fecha"]) == (500.0, False, True)


@pytest.mark.parametrize("colunas", [{}, {"caixa_corrigido": [True]}], ids=["antes-df-27rx1", "antes-df-19vnu"])
def test_resumo_de_tabela_de_antes_da_coluna_nao_falha(cliente, monkeypatch, tmp_path, colunas):
    # Do deploy até a rodada seguinte, report_liquidity ainda não tem a marca nova (df-27rx1, df-19vnu): falsa.
    workspace = _workspace_falso(tmp_path)
    pl.DataFrame({"anomes_key": [202603], "caixa_saldo": [1234.5], "pessoa": [IDS["ana"]]} | colunas).write_delta(
        str(workspace / "data" / "curated" / "report_liquidity"), mode="overwrite",
        delta_write_options={"schema_mode": "overwrite"})
    monkeypatch.setenv("NINHO_WORKSPACE", str(workspace))
    corpo = cliente.get(RESUMO, params={"mes": "2026-03"}, auth=AUTH).json()
    assert (corpo["na_conta"], corpo["na_conta_corrigido"], corpo["na_conta_nao_fecha"]) == (1234.5, bool(colunas), False)


def test_resumo_nao_traz_transacao_de_outro_mes(cliente, monkeypatch, tmp_path):
    monkeypatch.setenv("NINHO_WORKSPACE", str(_workspace_falso(tmp_path)))
    corpo = cliente.get(RESUMO, params={"mes": "2026-03"}, auth=AUTH).json()
    todas = [t["id"] for c in corpo["categorias"] for t in c["transacoes"]]
    assert "h" not in todas
    assert all(t["valor"] != 77.0 for c in corpo["categorias"] for t in c["transacoes"])


def test_resumo_largura_nunca_fica_negativa(cliente, monkeypatch, tmp_path):
    workspace = _workspace_falso(tmp_path)
    pl.DataFrame({"anomes_key": [202605], "entradas": [0.0], "saidas_total": [60.0], "sobra": [-60.0], "pessoa": [IDS["ana"]]}).write_delta(
        str(workspace / "data" / "curated" / "report_saude"), mode="append")
    pl.DataFrame({"anomes_key": [202605] * 2, "grupo": ["Essencial"] * 2, "categoria": ["Mercado", "Estorno"],
                  "valor": [60.0, -20.0], "pessoa": [IDS["ana"]] * 2}).write_delta(
        str(workspace / "data" / "curated" / "report_saude_categoria"), mode="append")
    monkeypatch.setenv("NINHO_WORKSPACE", str(workspace))
    corpo = cliente.get(RESUMO, params={"mes": "2026-05"}, auth=AUTH).json()
    assert [(c["categoria"], c["largura"]) for c in corpo["categorias"]] == [("Mercado", 1.0), ("Estorno", 0)]


def test_resumo_de_mes_sem_dados_responde_vazio(cliente, monkeypatch, tmp_path):
    monkeypatch.setenv("NINHO_WORKSPACE", str(_workspace_falso(tmp_path)))
    r = cliente.get(RESUMO, params={"mes": "1999-01"}, auth=AUTH)
    assert r.status_code == 200
    assert r.json() == {"mes": "1999-01", "entrou": None, "saiu": None, "sobrou": None, "fatura": None,
                        "na_conta": None, "na_conta_corrigido": False, "na_conta_nao_fecha": False, "investido": None, "categorias": []}


def test_resumo_sem_saida_nao_divide_por_zero(cliente, monkeypatch, tmp_path):
    workspace = _workspace_falso(tmp_path)
    pl.DataFrame({"anomes_key": [202604], "entradas": [10.0], "saidas_total": [0.0], "sobra": [10.0], "pessoa": [IDS["ana"]]}).write_delta(
        str(workspace / "data" / "curated" / "report_saude"), mode="append")
    pl.DataFrame({"anomes_key": [202604], "grupo": ["Essencial"], "categoria": ["Mercado"], "valor": [0.0], "pessoa": [IDS["ana"]]}).write_delta(
        str(workspace / "data" / "curated" / "report_saude_categoria"), mode="append")
    monkeypatch.setenv("NINHO_WORKSPACE", str(workspace))
    corpo = cliente.get(RESUMO, params={"mes": "2026-04"}, auth=AUTH).json()
    assert [(c["parcela"], c["largura"], c["transacoes"]) for c in corpo["categorias"]] == [(None, 0, [])]


def test_resumo_com_coluna_faltando_falha_a_leitura(cliente, monkeypatch, tmp_path):
    workspace = _workspace_falso(tmp_path)
    pl.DataFrame({"anomes_key": [202603], "entradas": [1.0]}).write_delta(
        str(workspace / "data" / "curated" / "report_saude"), mode="overwrite", delta_write_options={"schema_mode": "overwrite"})
    monkeypatch.setenv("NINHO_WORKSPACE", str(workspace))
    with pytest.raises(pl.exceptions.ColumnNotFoundError, match="^report_saude: "):
        cliente.get(RESUMO, params={"mes": "2026-03"}, auth=AUTH)


def test_resumo_empate_de_valor_segue_a_ordem_de_leitura_dos_nomes(cliente, monkeypatch, tmp_path):
    workspace = _workspace_falso(tmp_path)
    nomes = ["Bar", "academia", "Água", "agua"]   # by code point: Bar, academia, agua, Água
    pl.DataFrame({"anomes_key": [202603] * 4, "grupo": ["Essencial"] * 4, "categoria": nomes,
                  "valor": [50.0] * 4, "pessoa": [IDS["ana"]] * 4}).write_delta(
        str(workspace / "data" / "curated" / "report_saude_categoria"), mode="overwrite")
    monkeypatch.setenv("NINHO_WORKSPACE", str(workspace))
    corpo = cliente.get(RESUMO, params={"mes": "2026-03"}, auth=AUTH).json()
    assert [c["categoria"] for c in corpo["categorias"]] == ["academia", "agua", "Água", "Bar"]


@pytest.mark.parametrize("ausente", TABELAS_DO_RESUMO)
def test_resumo_sem_uma_tabela_publicada_responde_503_nomeando_a_tabela(cliente, monkeypatch, tmp_path, ausente):
    workspace = _workspace_falso(tmp_path)
    shutil.rmtree(workspace / "data" / "curated" / ausente)
    monkeypatch.setenv("NINHO_WORKSPACE", str(workspace))
    r = cliente.get(RESUMO, params={"mes": "2026-03"}, auth=AUTH)
    assert r.status_code == 503
    assert r.json()["detail"] == f"tabela publicada ausente: {ausente}"


def test_resumo_sem_sessao_responde_401(cliente):
    assert cliente.get(RESUMO, params={"mes": "2026-03"}).status_code == 401


def test_resumo_mes_invalido_responde_422(cliente):
    assert cliente.get(RESUMO, params={"mes": "2026-13"}, auth=AUTH).status_code == 422


def test_resumo_da_rodada_sintetica_fecha_com_as_tabelas(cliente, workspace_demo):
    mes, anomes = _um_mes(workspace_demo)
    corpo = cliente.get(RESUMO, params={"mes": mes}, auth=AUTH).json()
    saude = pl.read_delta(str(workspace_demo / "data" / "curated" / "report_saude")).filter(pl.col("anomes_key") == anomes)
    assert corpo["saiu"] == saude["saidas_total"][0]
    assert corpo["categorias"]
    assert sum(c["valor"] for c in corpo["categorias"]) == pytest.approx(corpo["saiu"])
