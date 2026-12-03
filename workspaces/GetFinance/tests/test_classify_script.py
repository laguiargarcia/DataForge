"""As tasks `seed_edicao` (carga_inicial_edicao.py) e `classify` (classify.py) rodadas inteiras, com
lançamentos inventados (df-g4z7).

test_report_scripts roda os mesmos scripts sobre uma cópia do curated real e por isso só existe na
máquina que tem o dado; aqui nada é real: o fact_transaction é montado à mão e o dicionário e as
regras são os CSVs de tests/fixtures.
"""
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import polars as pl
import pytest

from tests._delta_util import SCRIPTS, read, run_script, seed
from tests.test_classificacao import _FACT_SCHEMA, ENTRADA, SAIDA, _row

sys.path.insert(0, str(SCRIPTS / "report"))

from edicao import abrir, dono_unico, ler_dicionario, marcar_dono

_FIXTURES = Path(__file__).parent / "fixtures"
_CARGA = ["--dicionario", str(_FIXTURES / "dicionario_v3.csv"), "--mapeamento", str(_FIXTURES / "mapeamento_v3.csv")]
_ARGV = ["--source", "curated", "--target", "curated"]


CONTA_MARCADA, CONTA_SEM_DONO = "banco-x-checking-0001", "banco-y-checking-0002"


def _fact(tmp_path):
    seed(tmp_path, "curated", "fact_transaction", pl.DataFrame(
        [_row("1", SAIDA, "padaria inventada", category="Groceries", account_uuid=CONTA_MARCADA),
         _row("2", ENTRADA, "empresa inventada", account_uuid=CONTA_SEM_DONO),
         _row("3", SAIDA, "compensada", netting_applied=True, account_uuid=CONTA_MARCADA)],
        schema={**_FACT_SCHEMA, "account_uuid": pl.String}))


def test_a_carga_inicial_e_a_classificacao_rodam_sobre_lancamentos_inventados(tmp_path):
    _fact(tmp_path)

    run_script("report", "carga_inicial_edicao", _CARGA, tmp_path)
    run_script("report", "classify", _ARGV, tmp_path)

    with closing(abrir(tmp_path / "edicao")) as conn:
        assert ler_dicionario(conn, dono_unico(conn)).height > 0
    classificada = read(tmp_path, "curated", "fact_transaction_classified")
    assert sorted(classificada["id"]) == ["1", "2"]   # a linha compensada (netting_applied) não entra
    assert classificada["subcategoria"].null_count() == 0
    assert read(tmp_path, "curated", "edicao_aplicada")["versao"].to_list() == [0]


def test_classify_carimba_o_dono_que_le_no_banco_de_edicoes_e_conta_sem_dono_fica_nula(tmp_path):
    """df-8x0m.23.6.8.4: o dono vem de contas_donos na mesma leitura da versão aplicada, não do
    fact_transaction (que o Aplicar não refaz); nenhuma linha some por não ter dono."""
    _fact(tmp_path)
    run_script("report", "carga_inicial_edicao", _CARGA, tmp_path)
    with closing(abrir(tmp_path / "edicao")) as conn:
        marcar_dono(conn, CONTA_MARCADA, "pessoa-ana")

    run_script("report", "classify", _ARGV, tmp_path)

    classificada = read(tmp_path, "curated", "fact_transaction_classified")
    assert dict(classificada.select("id", "pessoa").iter_rows()) == {"1": "pessoa-ana", "2": None}


def test_classify_sem_a_carga_inicial_falha_dizendo_o_que_rodar(tmp_path):
    """E fecha o banco de edição: a conexão aberta numa falha é o que a regra de vazamento acusa."""
    _fact(tmp_path)

    with pytest.raises(RuntimeError, match="carga_inicial_edicao"):
        run_script("report", "classify", _ARGV, tmp_path)

    assert not (tmp_path / "curated" / "fact_transaction_classified").exists()


def test_classify_com_edicoes_de_duas_pessoas_recusa_rodar_e_nao_publica_nada(tmp_path):
    """Até classificar por pessoa (df-8x0m.23.6.8): o pipeline não sabe de quem é cada transação."""
    _fact(tmp_path)
    run_script("report", "carga_inicial_edicao", _CARGA, tmp_path)
    with closing(abrir(tmp_path / "edicao")) as conn, conn:
        conn.execute("INSERT INTO categorias VALUES ('p-beto', 'Mercado', 'Compras', 'Essencial')")

    with pytest.raises(ValueError, match="2 pessoas"):
        run_script("report", "classify", _ARGV, tmp_path)

    assert not (tmp_path / "curated" / "fact_transaction_classified").exists()


def test_classify_le_um_banco_ainda_no_esquema_antigo_como_antes(tmp_path):
    _fact(tmp_path)
    run_script("report", "carga_inicial_edicao", _CARGA, tmp_path)
    with closing(abrir(tmp_path / "edicao")) as conn:
        dicionario = ler_dicionario(conn, dono_unico(conn))
    (tmp_path / "edicao").unlink()
    with closing(sqlite3.connect(tmp_path / "edicao")) as antigo, antigo:
        antigo.executescript(
            "CREATE TABLE categorias (subcategoria TEXT PRIMARY KEY NOT NULL, categoria TEXT, tipo TEXT);"
            "CREATE TABLE mapeamento (padrao TEXT PRIMARY KEY NOT NULL, subcategoria TEXT NOT NULL);"
            "CREATE TABLE correcoes (transacao_id TEXT PRIMARY KEY NOT NULL, subcategoria TEXT NOT NULL);"
            "CREATE TABLE versao (id INTEGER PRIMARY KEY CHECK (id = 1), numero INTEGER NOT NULL, editado_em TEXT);"
            "INSERT INTO versao VALUES (1, 3, NULL);")
        antigo.executemany("INSERT INTO categorias VALUES (?, ?, ?)", dicionario.rows())

    run_script("report", "classify", _ARGV, tmp_path)

    assert sorted(read(tmp_path, "curated", "fact_transaction_classified")["id"]) == ["1", "2"]
    assert read(tmp_path, "curated", "edicao_aplicada")["versao"].to_list() == [3]
