"""The published tables and their declared schema (df-8x0m.23.45.1): ``conferir`` names each
difference between the lake and the declaration. That the synthetic run agrees with it is checked
where the run already happens: test_finance_demo::test_the_demo_job_runs_to_the_end_on_a_fresh_copy."""
import shutil
import sys
from pathlib import Path

import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "report"))
from publicadas import PUBLICADAS, conferir

TABELAS = sorted(PUBLICADAS)


@pytest.fixture(scope="module")
def lago_conforme(tmp_path_factory):
    """Every published table, empty, written with its declared schema."""
    curated = tmp_path_factory.mktemp("conforme") / "curated"
    for tabela, esquema in PUBLICADAS.items():
        pl.DataFrame(schema=esquema).write_delta(str(curated / tabela))
    return curated


@pytest.fixture
def lago(lago_conforme, tmp_path):
    curated = tmp_path / "curated"
    shutil.copytree(lago_conforme, curated)
    return curated


def _reescreve(curated, tabela, quadro):
    shutil.rmtree(curated / tabela)
    quadro.write_delta(str(curated / tabela))


def _vazia(tabela):
    return pl.DataFrame(schema=PUBLICADAS[tabela])


def test_a_lista_publicada_e_a_que_o_servidor_le():
    # A table leaving the list stops being checked, and the server keeps reading it: that is a
    # change of the contract (published-tables.md), made here on purpose.
    assert set(PUBLICADAS) == {
        "conferencia_saldo", "dim_account", "edicao_aplicada", "fact_transaction", "fact_transaction_classified",
        "lancamentos_suspeitos", "report_cartao", "report_investimentos", "report_investimentos_holdings",
        "report_liquidity", "report_saude", "report_saude_categoria",
    }


def test_o_lago_escrito_como_declarado_nao_tem_diferenca(lago_conforme):
    assert conferir(lago_conforme) == []


@pytest.mark.parametrize("tabela", TABELAS)
def test_uma_coluna_a_mais_e_nomeada(lago, tabela):
    _reescreve(lago, tabela, _vazia(tabela).with_columns(pl.lit(None, dtype=pl.String).alias("coluna_nova")))
    assert conferir(lago) == [f"{tabela}.coluna_nova: no lago como String, fora da declaração"]


@pytest.mark.parametrize("tabela", TABELAS)
def test_uma_coluna_a_menos_e_nomeada(lago, tabela):
    coluna, tipo = next(iter(PUBLICADAS[tabela].items()))
    _reescreve(lago, tabela, _vazia(tabela).drop(coluna))
    assert conferir(lago) == [f"{tabela}.{coluna}: declarada como {tipo}, falta no lago"]


@pytest.mark.parametrize("tabela", TABELAS)
def test_um_tipo_trocado_e_nomeado(lago, tabela):
    coluna, tipo = list(PUBLICADAS[tabela].items())[-1]
    outro = pl.Int16 if tipo != pl.Int16 else pl.String
    _reescreve(lago, tabela, _vazia(tabela).with_columns(pl.col(coluna).cast(outro)))
    assert conferir(lago) == [f"{tabela}.{coluna}: declarada como {tipo}, no lago é {outro}"]


@pytest.mark.parametrize("tabela", TABELAS)
def test_uma_tabela_publicada_que_falta_e_nomeada(lago, tabela):
    shutil.rmtree(lago / tabela)
    assert conferir(lago) == [f"{tabela}: a tabela publicada não existe em {lago}"]


def test_a_ordem_das_colunas_nao_conta(lago):
    tabela = "report_saude_categoria"
    _reescreve(lago, tabela, _vazia(tabela).select(reversed(PUBLICADAS[tabela])))
    assert conferir(lago) == []


def test_uma_tabela_fora_da_lista_e_interna_e_nao_e_conferida(lago):
    pl.DataFrame({"qualquer": [1]}).write_delta(str(lago / "tabela_interna"))
    assert conferir(lago) == []


def test_varias_diferencas_saem_todas(lago):
    shutil.rmtree(lago / "dim_account")
    _reescreve(lago, "report_saude", _vazia("report_saude").drop("sobra"))
    assert sorted(conferir(lago)) == sorted([
        f"dim_account: a tabela publicada não existe em {lago}",
        "report_saude.sobra: declarada como Float64, falta no lago",
    ])


def test_um_delta_log_vazio_da_uma_linha_e_as_outras_tabelas_seguem_conferidas(lago):
    # A write cut in the middle leaves the table's _delta_log without a commit (df-8x0m.23.45.2).
    shutil.rmtree(lago / "dim_account")
    (lago / "dim_account" / "_delta_log").mkdir(parents=True)
    _reescreve(lago, "report_saude", _vazia("report_saude").drop("sobra"))
    (ilegivel, faltando) = sorted(conferir(lago))
    assert ilegivel.startswith(f"dim_account: a tabela publicada não se lê em {lago}: ")
    assert "\n" not in ilegivel
    assert faltando == "report_saude.sobra: declarada como Float64, falta no lago"


def test_so_as_tabelas_pedidas_sao_lidas(lago):
    # A job confers what it writes: a table outside the list is not even opened, so its trouble
    # neither shows nor stops the check (df-8x0m.23.45.5).
    shutil.rmtree(lago / "fact_transaction")
    (lago / "fact_transaction" / "_delta_log").mkdir(parents=True)
    _reescreve(lago, "report_saude", _vazia("report_saude").drop("sobra"))
    assert conferir(lago, ["dim_account", "report_cartao"]) == []
    assert conferir(lago, ["dim_account", "report_saude"]) == [
        "report_saude.sobra: declarada como Float64, falta no lago"]


def test_um_arquivo_do_log_que_nao_se_le_da_uma_linha_e_as_outras_tabelas_seguem_conferidas(lago, monkeypatch):
    # Windows holds a file of the _delta_log locked for an instant: an OSError, not a DeltaError.
    ler = pl.scan_delta

    def travada(caminho, *a, **k):
        if Path(caminho).name == "dim_account":
            raise PermissionError(13, "The process cannot access the file\nbecause it is being used")
        return ler(caminho, *a, **k)

    monkeypatch.setattr(pl, "scan_delta", travada)
    _reescreve(lago, "report_saude", _vazia("report_saude").drop("sobra"))
    (ilegivel, faltando) = sorted(conferir(lago))
    assert ilegivel.startswith(f"dim_account: a tabela publicada não se lê em {lago}: ")
    assert "\n" not in ilegivel
    assert faltando == "report_saude.sobra: declarada como Float64, falta no lago"
