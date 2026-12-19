"""As tasks `seed_edicao` (carga_inicial_edicao.py) e `classify` (classify.py) rodadas inteiras, com
lançamentos inventados (df-g4z7).

test_report_scripts roda os mesmos scripts sobre uma cópia do curated real e por isso só existe na
máquina que tem o dado; aqui nada é real: o fact_transaction é montado à mão e o dicionário e as
regras são os CSVs de tests/fixtures.
"""
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import polars as pl
import pytest

from tests._delta_util import read, run_script, seed
from tests.test_classificacao import _FACT_SCHEMA, ENTRADA, SAIDA, _row

from ninho.financas.regras import itens
from ninho.financas.regras.classificacao import classificar
from ninho.financas.regras.edicao import (DONO_PROVISORIO, abrir, carga_inicial, ler_correcoes, ler_dicionario, ler_mapeamento,
                                          marcar_dono, salvar_correcao)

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

    with closing(abrir(tmp_path / "banco_app")) as conn:
        assert ler_dicionario(conn, DONO_PROVISORIO).height > 0
    classificada = read(tmp_path, "curated", "fact_transaction_classified")
    assert sorted(classificada["id"]) == ["1", "2"]   # a linha compensada (netting_applied) não entra
    assert classificada["subcategoria"].null_count() == 0
    # nobody owns an account and nobody edited: no person has a version to apply
    assert read(tmp_path, "curated", "edicao_aplicada").height == 0


def test_classify_carimba_o_dono_que_le_no_banco_de_edicoes_e_conta_sem_dono_fica_nula(tmp_path):
    """df-8x0m.23.6.8.4: o dono vem de contas_donos na mesma leitura da versão aplicada, não do
    fact_transaction (que o Aplicar não refaz); nenhuma linha some por não ter dono."""
    _fact(tmp_path)
    run_script("report", "carga_inicial_edicao", _CARGA, tmp_path)
    with closing(abrir(tmp_path / "banco_app")) as conn:
        marcar_dono(conn, CONTA_MARCADA, "pessoa-ana")

    run_script("report", "classify", _ARGV, tmp_path)

    classificada = read(tmp_path, "curated", "fact_transaction_classified")
    assert dict(classificada.select("id", "pessoa").iter_rows()) == {"1": "pessoa-ana", "2": None}


def test_classify_da_a_conta_sem_marca_a_pessoa_do_item_que_a_trouxe_e_a_marca_vence(tmp_path):
    """df-qrc49.5: a mesma regra do dim_account (regras/itens.py::donos_das_contas), com o item de cada conta
    lido do dim_account da rodada."""
    _fact(tmp_path)
    seed(tmp_path, "curated", "dim_account", pl.DataFrame(
        {"account_uuid": [CONTA_MARCADA, CONTA_SEM_DONO], "pluggy_item_id": ["item-a", "item-a"]}))
    run_script("report", "carga_inicial_edicao", _CARGA, tmp_path)
    with closing(abrir(tmp_path / "banco_app")) as conn:
        itens.guardar(conn, "item-a", "pessoa-bia")
        marcar_dono(conn, CONTA_MARCADA, "pessoa-ana")

    run_script("report", "classify", _ARGV, tmp_path)

    classificada = read(tmp_path, "curated", "fact_transaction_classified")
    assert dict(classificada.select("id", "pessoa").iter_rows()) == {"1": "pessoa-ana", "2": "pessoa-bia"}


def test_classify_sem_a_carga_inicial_falha_dizendo_o_que_rodar(tmp_path):
    """E fecha o banco de edição: a conexão aberta numa falha é o que a regra de vazamento acusa."""
    _fact(tmp_path)

    with pytest.raises(RuntimeError, match="carga_inicial_edicao"):
        run_script("report", "classify", _ARGV, tmp_path)

    assert not (tmp_path / "curated" / "fact_transaction_classified").exists()


def test_classify_le_um_banco_ainda_no_esquema_antigo_como_antes(tmp_path):
    _fact(tmp_path)
    run_script("report", "carga_inicial_edicao", _CARGA, tmp_path)
    with closing(abrir(tmp_path / "banco_app")) as conn:
        dicionario = ler_dicionario(conn, DONO_PROVISORIO)
    (tmp_path / "banco_app").unlink()
    with closing(sqlite3.connect(tmp_path / "banco_app")) as antigo, antigo:
        antigo.executescript(
            "CREATE TABLE financas_categorias (subcategoria TEXT PRIMARY KEY NOT NULL, categoria TEXT, tipo TEXT);"
            "CREATE TABLE financas_mapeamento (padrao TEXT PRIMARY KEY NOT NULL, subcategoria TEXT NOT NULL);"
            "CREATE TABLE financas_correcoes (transacao_id TEXT PRIMARY KEY NOT NULL, subcategoria TEXT NOT NULL);"
            "CREATE TABLE financas_versao (id INTEGER PRIMARY KEY CHECK (id = 1), numero INTEGER NOT NULL, editado_em TEXT);"
            "INSERT INTO financas_versao VALUES (1, 3, NULL);")
        antigo.executemany("INSERT INTO financas_categorias VALUES (?, ?, ?)", dicionario.rows())

    run_script("report", "classify", _ARGV, tmp_path)

    # no account has an owner in the old schema, and its edits are everybody's, as before
    classificada = read(tmp_path, "curated", "fact_transaction_classified")
    assert sorted(classificada["id"]) == ["1", "2"]
    assert classificada.filter(pl.col("id") == "1")["categoria"].to_list() == ["Alimentação"]
    assert read(tmp_path, "curated", "edicao_aplicada").select("pessoa", "versao").rows() == [(None, 3)]


# --- per person (df-8x0m.23.6.8.5) -------------------------------------------------------------------

ANA, BETO, CAIO = "p-ana", "p-beto", "p-caio"
CONTA_ANA, CONTA_BETO = CONTA_MARCADA, "banco-z-checking-0003"
_DIC_SCHEMA = {"subcategoria": pl.String, "categoria": pl.String, "Tipo": pl.String}
_MAP_SCHEMA = {"padrao": pl.String, "subcategoria": pl.String}


def _duas_pessoas(tmp_path):
    """The same description in an account of ana, one of beto and one nobody owns; each person has a
    dictionary and a rule of her own for it."""
    seed(tmp_path, "curated", "fact_transaction", pl.DataFrame(
        [_row("1", SAIDA, "padaria inventada", category="Bakery", account_uuid=CONTA_ANA),
         _row("2", SAIDA, "padaria inventada", category="Bakery", account_uuid=CONTA_BETO),
         _row("3", SAIDA, "padaria inventada", category="Bakery", account_uuid=CONTA_SEM_DONO),
         _row("4", SAIDA, "posto inventado", account_uuid=CONTA_BETO)],
        schema={**_FACT_SCHEMA, "account_uuid": pl.String}))
    with closing(abrir(tmp_path / "banco_app")) as conn:
        carga_inicial(conn, ANA, pl.DataFrame([("Mercado", "Alimentação", "Essencial")], schema=_DIC_SCHEMA, orient="row"),
                      pl.DataFrame([("PADARIA", "Mercado")], schema=_MAP_SCHEMA, orient="row"))
        carga_inicial(conn, BETO, pl.DataFrame([("Padaria", "Lazer", "Não Essencial"),
                                                ("Carro", "Transporte", "Essencial")], schema=_DIC_SCHEMA, orient="row"),
                      pl.DataFrame([("PADARIA", "Padaria")], schema=_MAP_SCHEMA, orient="row"))
        marcar_dono(conn, CONTA_ANA, ANA)
        marcar_dono(conn, CONTA_BETO, BETO)


def _por_id(tmp_path, *colunas):
    classificada = read(tmp_path, "curated", "fact_transaction_classified")
    return {linha[0]: linha[1:] for linha in classificada.select("id", *colunas).iter_rows()}


def test_a_mesma_descricao_cai_na_categoria_de_cada_dono_e_conta_sem_dono_em_nenhuma(tmp_path):
    _duas_pessoas(tmp_path)

    run_script("report", "classify", _ARGV, tmp_path)

    por_id = _por_id(tmp_path, "pessoa", "subcategoria", "categoria", "Tipo")
    assert por_id["1"] == (ANA, "Mercado", "Alimentação", "Essencial")
    assert por_id["2"] == (BETO, "Padaria", "Lazer", "Não Essencial")
    # nobody's rule, nobody's dictionary: the side's default, marked as nobody's
    assert por_id["3"] == (None, "Bakery", "Bakery", "Não Essencial")


def test_a_correcao_de_uma_pessoa_nao_atinge_a_transacao_da_outra(tmp_path):
    _duas_pessoas(tmp_path)
    with closing(abrir(tmp_path / "banco_app")) as conn:
        salvar_correcao(conn, ANA, "2", "Mercado")    # ana's correction of beto's transaction
        salvar_correcao(conn, BETO, "4", "Carro")     # beto's correction of his own

    run_script("report", "classify", _ARGV, tmp_path)

    por_id = _por_id(tmp_path, "subcategoria", "corrigida")
    assert (por_id["2"], por_id["4"], por_id["1"]) == (("Padaria", False), ("Carro", True), ("Mercado", False))


def test_edicao_aplicada_tem_uma_linha_por_pessoa_com_a_versao_de_cada_uma(tmp_path):
    _duas_pessoas(tmp_path)
    with closing(abrir(tmp_path / "banco_app")) as conn:
        salvar_correcao(conn, BETO, "4", "Carro")
        marcar_dono(conn, CONTA_SEM_DONO, CAIO)   # caio gets an account and loses it: a version, no account
        marcar_dono(conn, CONTA_SEM_DONO, None)
    seed(tmp_path, "curated", "edicao_aplicada", pl.DataFrame(   # the shape before people, as prod has it
        {"versao": [7], "aplicada_em": [datetime(2026, 6, 1, tzinfo=UTC)]}))

    run_script("report", "classify", _ARGV, tmp_path)

    aplicada = read(tmp_path, "curated", "edicao_aplicada")
    assert aplicada.schema == {"pessoa": pl.String, "versao": pl.Int64, "aplicada_em": pl.Datetime("us", "UTC")}
    assert aplicada.select("pessoa", "versao").rows() == [(ANA, 1), (BETO, 2), (CAIO, 2)]


def test_a_versao_aplicada_nao_passa_da_que_o_primeiro_leitor_da_rodada_leu(tmp_path):
    """df-5exw.13: dim_accounts, the first task of the run that reads the edits, records each person's version
    (curated.edicao_lida). An edit saved after it (beto's, and all of caio's) may have missed a reader
    before classify, so it stays pending: the version applied is the smaller one."""
    _duas_pessoas(tmp_path)
    with closing(abrir(tmp_path / "banco_app")) as conn:
        salvar_correcao(conn, BETO, "4", "Carro")
        marcar_dono(conn, CONTA_SEM_DONO, CAIO)
        marcar_dono(conn, CONTA_SEM_DONO, None)
    seed(tmp_path, "curated", "edicao_lida", pl.DataFrame({"pessoa": [ANA, BETO], "versao": [1, 1]}))

    run_script("report", "classify", _ARGV, tmp_path)

    assert read(tmp_path, "curated", "edicao_aplicada").select("pessoa", "versao").rows() == [(ANA, 1), (BETO, 1), (CAIO, 0)]


def test_com_um_dono_so_a_classificacao_e_a_de_antes_das_pessoas(tmp_path):
    """Prod today: every account is one person's. The table is the one classificar gives the whole fact
    with her edits, row for row and in order, plus her id in pessoa."""
    _fact(tmp_path)
    run_script("report", "carga_inicial_edicao", _CARGA, tmp_path)
    with closing(abrir(tmp_path / "banco_app")) as conn:
        for conta in (CONTA_MARCADA, CONTA_SEM_DONO):
            marcar_dono(conn, conta, DONO_PROVISORIO)
        salvar_correcao(conn, DONO_PROVISORIO, "2", "Groceries")
        edicoes = (ler_dicionario(conn, DONO_PROVISORIO), ler_mapeamento(conn, DONO_PROVISORIO),
                   ler_correcoes(conn, DONO_PROVISORIO))

    run_script("report", "classify", _ARGV, tmp_path)

    classificada = read(tmp_path, "curated", "fact_transaction_classified")
    antes = classificar(read(tmp_path, "curated", "fact_transaction"), *edicoes)
    assert classificada.drop("pessoa").equals(antes)
    assert classificada["pessoa"].to_list() == [DONO_PROVISORIO] * antes.height
    assert read(tmp_path, "curated", "edicao_aplicada").select("pessoa", "versao").rows() == [(DONO_PROVISORIO, 3)]


# --- the correction follows the group of the transaction (df-5exw.6) --------------------------------

_SUBS = ("Mercado", "Padaria", "Carro", "Farmacia")


def _grupos(tmp_path, vivos, vivo_do_id):
    """ana's account holds the live ids `vivos`; curated.vivo_do_id maps the ids that left to their live one."""
    seed(tmp_path, "curated", "fact_transaction", pl.DataFrame(
        [_row(v, SAIDA, "loja inventada", account_uuid=CONTA_ANA) for v in vivos],
        schema={**_FACT_SCHEMA, "account_uuid": pl.String}))
    seed(tmp_path, "curated", "vivo_do_id", pl.DataFrame(
        vivo_do_id, schema={"id": pl.String, "vivo": pl.String, "primeira_coleta": pl.String}, orient="row"))
    with closing(abrir(tmp_path / "banco_app")) as conn:
        carga_inicial(conn, ANA, pl.DataFrame([(s, s, "Essencial") for s in _SUBS], schema=_DIC_SCHEMA, orient="row"),
                      pl.DataFrame(schema=_MAP_SCHEMA))
        marcar_dono(conn, CONTA_ANA, ANA)


def _corrigir(tmp_path, *pares):
    with closing(abrir(tmp_path / "banco_app")) as conn:
        for transacao_id, subcategoria in pares:
            salvar_correcao(conn, ANA, transacao_id, subcategoria)


def test_a_correcao_do_pendente_vale_para_o_lancado_que_o_substituiu(tmp_path):
    _grupos(tmp_path, ["lancado"], [("pendente", "lancado", "2026-06-10T09:00:00Z")])
    _corrigir(tmp_path, ("pendente", "Farmacia"))

    run_script("report", "classify", _ARGV, tmp_path)

    assert _por_id(tmp_path, "subcategoria", "corrigida")["lancado"] == ("Farmacia", True)


def test_a_correcao_do_id_antigo_de_conta_recriada_vale_para_o_novo(tmp_path):
    _grupos(tmp_path, ["novo"], [("antigo", "novo", "2026-05-01")])
    _corrigir(tmp_path, ("antigo", "Carro"))

    run_script("report", "classify", _ARGV, tmp_path)

    assert _por_id(tmp_path, "subcategoria", "corrigida")["novo"] == ("Carro", True)


def test_com_correcoes_em_dois_ids_do_grupo_vale_a_do_vivo_senao_a_mais_nova_senao_a_do_maior_id(tmp_path):
    # Three ids per group, the winner saved in the middle: neither the first nor the last saved wins.
    _grupos(tmp_path, ["v1", "v2", "v3"], [
        ("a1", "v1", "2026-06-20T00:00:00Z"), ("a2", "v1", "2026-06-21T00:00:00Z"),    # newer than v1: v1 still wins
        ("b1", "v2", "2026-06-01T00:00:00Z"), ("b2", "v2", "2026-06-03T00:00:00Z"),    # the newer first fetch wins
        ("b3", "v2", "2026-06-02T00:00:00Z"),
        ("c1", "v3", "2026-06-02T00:00:00Z"), ("c2", "v3", "2026-06-02T00:00:00Z"),    # a tie: the larger id wins
        ("c3", "v3", "2026-06-02T00:00:00Z"),
    ])
    _corrigir(tmp_path, ("a1", "Padaria"), ("v1", "Mercado"), ("a2", "Carro"),
              ("b1", "Padaria"), ("b2", "Carro"), ("b3", "Farmacia"),
              ("c1", "Mercado"), ("c3", "Farmacia"), ("c2", "Padaria"))

    run_script("report", "classify", _ARGV, tmp_path)

    por_id = _por_id(tmp_path, "subcategoria")
    assert (por_id["v1"], por_id["v2"], por_id["v3"]) == (("Mercado",), ("Carro",), ("Farmacia",))
