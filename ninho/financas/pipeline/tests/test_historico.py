"""O histórico das edições (df-1jt6e): cada mudança de categoria, correção ou dono de conta grava quem mudou,
quando, o antes e o depois, na transação da própria mudança, e a tabela só aceita acréscimo."""
import sqlite3
import tempfile
from contextlib import closing, suppress
from datetime import datetime
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ninho.financas.regras.edicao import (
    Recusa,
    abrir,
    excluir_categoria,
    excluir_correcao,
    ler_correcoes,
    ler_historico,
    marcar_dono,
    marcar_sem_dono,
    salvar_categoria,
    salvar_correcao,
)

ANA, BETO, ADMIN = "p-ana", "p-beto", "p-admin"
CONTA = "banco-x-checking-0000"


@pytest.fixture
def conn(tmp_path):
    with closing(abrir(tmp_path / "e.db", [ANA])) as aberta:
        yield aberta


def _sem_quando(linhas: list[dict]) -> list[dict]:
    for linha in linhas:
        assert datetime.fromisoformat(linha["quando"]).tzinfo is not None
    return [{k: v for k, v in linha.items() if k not in ("id", "quando")} for linha in linhas]


def test_criar_mudar_e_apagar_uma_categoria_grava_autor_quando_antes_e_depois_do_mais_novo_ao_mais_velho(conn):
    salvar_categoria(conn, ANA, None, "Mercado", "Alimentação", "Essencial")
    salvar_categoria(conn, ANA, "Mercado", "Feira", "Alimentação", "Essencial")
    excluir_categoria(conn, ANA, "Feira")
    mercado = {"subcategoria": "Mercado", "categoria": "Alimentação", "tipo": "Essencial"}
    feira = {**mercado, "subcategoria": "Feira"}
    assert _sem_quando(ler_historico(conn, ANA)) == [
        {"autor": ANA, "o_que": "categoria", "chave": "Feira", "antes": feira, "depois": None},
        {"autor": ANA, "o_que": "categoria", "chave": "Feira", "antes": mercado, "depois": feira},
        {"autor": ANA, "o_que": "categoria", "chave": "Mercado", "antes": None, "depois": mercado},
    ]
    assert ler_historico(conn, BETO) == []


def test_gravacao_recusada_ou_que_nao_muda_nada_nao_entra_no_historico(conn):
    salvar_categoria(conn, ANA, None, "Mercado", "Alimentação", "Essencial")
    salvar_categoria(conn, ANA, "Mercado", "Mercado", "Alimentação", "Essencial")   # o mesmo valor
    with pytest.raises(Recusa):
        salvar_categoria(conn, ANA, None, "Mercado", "Outra", "Essencial")
    with pytest.raises(Recusa):
        excluir_correcao(conn, ANA, "t-1")
    assert len(ler_historico(conn, ANA)) == 1


def test_uma_correcao_e_o_desfazer_entram_com_a_subcategoria_de_antes_e_a_de_depois(conn):
    for sub in ("Mercado", "Feira"):
        salvar_categoria(conn, ANA, None, sub, "Alimentação", "Essencial")
    salvar_correcao(conn, ANA, "t-1", "Mercado")
    salvar_correcao(conn, ANA, "t-1", "Feira")
    excluir_correcao(conn, ANA, "t-1")
    assert [(h["chave"], h["antes"], h["depois"]) for h in ler_historico(conn, ANA) if h["o_que"] == "correcao"] == [
        ("t-1", {"subcategoria": "Feira"}, None),
        ("t-1", {"subcategoria": "Mercado"}, {"subcategoria": "Feira"}),
        ("t-1", None, {"subcategoria": "Mercado"}),
    ]


def test_trocar_o_dono_entra_no_historico_de_quem_perde_e_de_quem_ganha_com_quem_trocou(conn):
    marcar_dono(conn, CONTA, ANA, ADMIN)
    marcar_dono(conn, CONTA, BETO, ADMIN)
    troca = {"autor": ADMIN, "o_que": "dono", "chave": CONTA, "antes": {"pessoa": ANA}, "depois": {"pessoa": BETO}}
    assert _sem_quando(ler_historico(conn, BETO)) == [troca]
    assert _sem_quando(ler_historico(conn, ANA)) == [
        troca, {"autor": ADMIN, "o_que": "dono", "chave": CONTA, "antes": None, "depois": {"pessoa": ANA}}]


def test_o_comando_que_da_as_contas_sem_dono_entra_sem_autor(conn):
    marcar_sem_dono(conn, [CONTA], ANA)
    assert _sem_quando(ler_historico(conn, ANA)) == [
        {"autor": None, "o_que": "dono", "chave": CONTA, "antes": None, "depois": {"pessoa": ANA}}]


@pytest.mark.parametrize("sql", ["UPDATE financas_historico SET autor = 'outra'", "DELETE FROM financas_historico"])
def test_o_historico_nao_aceita_mudar_nem_apagar_uma_linha(conn, sql):
    salvar_categoria(conn, ANA, None, "Mercado", "Alimentação", "Essencial")
    antes = ler_historico(conn, ANA)
    with pytest.raises(sqlite3.DatabaseError, match="só aceita acréscimo"), conn:
        conn.execute(sql)
    assert ler_historico(conn, ANA) == antes


_PASSOS = st.lists(st.tuples(st.sampled_from(["t-1", "t-2", "t-3"]), st.sampled_from(["Mercado", "Feira", None])), max_size=15)


@settings(max_examples=60, deadline=None)
@given(passos=_PASSOS)
def test_refazer_o_historico_das_correcoes_da_o_que_esta_gravado(passos):
    """Toda correção gravada tem no histórico a sua última mudança: o `depois` mais novo de cada transação é
    o que `ler_correcoes` lê (None: sem correção). Uma gravação recusada não deixa linha. Sem renomear categoria:
    o renomear leva as correções junto e fica só na linha da categoria."""
    with tempfile.TemporaryDirectory() as pasta, closing(abrir(Path(pasta) / "e.db", [ANA])) as conn:
        for sub in ("Mercado", "Feira"):
            salvar_categoria(conn, ANA, None, sub, "Alimentação", "Essencial")
        for transacao, sub in passos:
            with suppress(Recusa):
                salvar_correcao(conn, ANA, transacao, sub) if sub else excluir_correcao(conn, ANA, transacao)
        refeito: dict[str, str | None] = {}
        for linha in reversed(ler_historico(conn, ANA)):
            if linha["o_que"] == "correcao":
                assert linha["antes"] == ({"subcategoria": refeito[linha["chave"]]} if refeito.get(linha["chave"]) else None)
                refeito[linha["chave"]] = linha["depois"] and linha["depois"]["subcategoria"]
        gravado = dict(ler_correcoes(conn, ANA).iter_rows())
        assert {t: s for t, s in refeito.items() if s} == gravado
