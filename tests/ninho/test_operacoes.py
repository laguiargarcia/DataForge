"""A change sent with an ``op_id`` is applied once, for any module (df-4x4ht.8, ``ninho/servidor/operacoes.py``).
People and changes are invented."""
import sqlite3
import threading
from datetime import UTC, datetime, timedelta

import pytest

from ninho.servidor import operacoes
from ninho.servidor.campos import Invalido

TABELA = "lista_operacoes"
OP = "0123456789abcdef0123456789abcdef"


@pytest.fixture
def conn(tmp_path):
    conexao = sqlite3.connect(tmp_path / "ninho.db")
    yield conexao
    conexao.close()


def enviar(conn, pessoa="ana", op_id=OP, pedido="marcar pão", tabela=TABELA) -> list[str]:
    """Sends the change in a write transaction of its own, as a module does; what it applied."""
    aplicadas = []
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        operacoes.uma_vez(conn, tabela, pessoa, op_id, pedido, lambda: aplicadas.append(pedido))
    return aplicadas


def test_o_mesmo_op_id_da_mesma_pessoa_roda_a_mudanca_uma_vez(conn):
    assert enviar(conn) == ["marcar pão"]
    assert enviar(conn) == []


def test_diz_se_aplicou(conn):
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        assert operacoes.uma_vez(conn, TABELA, "ana", OP, "marcar pão", lambda: None) is True
        assert operacoes.uma_vez(conn, TABELA, "ana", OP, "marcar pão", lambda: None) is False


def test_o_mesmo_op_id_com_outro_pedido_e_conflito(conn):
    enviar(conn)
    with pytest.raises(operacoes.Conflito, match="esse op_id já é de outra mudança"):
        enviar(conn, pedido="apagar pão")


def test_o_op_id_de_uma_pessoa_nao_vale_para_a_outra(conn):
    enviar(conn, pessoa="ana")
    assert enviar(conn, pessoa="beto", pedido="apagar pão") == ["apagar pão"]
    assert enviar(conn, pessoa="ana") == []


def test_cada_modulo_guarda_na_sua_tabela(conn):
    enviar(conn, tabela="lista_operacoes")
    assert enviar(conn, tabela="desejos_operacoes") == ["marcar pão"]


def test_uma_mudanca_mais_velha_que_o_prazo_e_esquecida(conn):
    enviar(conn)
    velha = datetime.now(UTC) - operacoes.GUARDADA - timedelta(minutes=1)
    with conn:
        conn.execute("UPDATE lista_operacoes SET feita_em = ?", (velha.isoformat(),))
    assert enviar(conn) == ["marcar pão"]


def test_uma_mudanca_dentro_do_prazo_segue_guardada(conn):
    enviar(conn)
    quase = datetime.now(UTC) - operacoes.GUARDADA + timedelta(minutes=1)
    with conn:
        conn.execute("UPDATE lista_operacoes SET feita_em = ?", (quase.isoformat(),))
    assert enviar(conn) == []


def test_a_mudanca_que_falha_nao_fica_guardada(conn):
    def falhar():
        raise Invalido("não pode")

    with pytest.raises(Invalido), conn:
        conn.execute("BEGIN IMMEDIATE")
        operacoes.uma_vez(conn, TABELA, "ana", OP, "marcar pão", falhar)
    assert enviar(conn) == ["marcar pão"]


def test_dois_envios_ao_mesmo_tempo_aplicam_uma_vez(tmp_path):
    banco, aplicadas, largada = tmp_path / "ninho.db", [], threading.Barrier(2)

    def enviar_de_outra_conexao():
        conexao = sqlite3.connect(banco, timeout=30)
        largada.wait()
        with conexao:
            conexao.execute("BEGIN IMMEDIATE")
            operacoes.uma_vez(conexao, TABELA, "ana", OP, "marcar pão", lambda: aplicadas.append(1))
        conexao.close()

    envios = [threading.Thread(target=enviar_de_outra_conexao) for _ in range(2)]
    for envio in envios:
        envio.start()
    for envio in envios:
        envio.join()
    assert aplicadas == [1]


def test_fora_de_uma_transacao_de_escrita_recusa(conn):
    with pytest.raises(RuntimeError, match="transação de escrita"):
        operacoes.uma_vez(conn, TABELA, "ana", OP, "marcar pão", lambda: None)


@pytest.mark.parametrize("tabela", ["operacoes", "lista_itens", "lista_operacoes; DROP TABLE x", "Lista_operacoes"])
def test_a_tabela_tem_de_ser_a_das_mudancas_de_um_modulo(conn, tabela):
    with pytest.raises(ValueError, match="<módulo>_operacoes"), conn:
        conn.execute("BEGIN IMMEDIATE")
        operacoes.uma_vez(conn, tabela, "ana", OP, "marcar pão", lambda: None)


def test_sem_id_faz_um_novo_em_32_digitos_hexadecimais():
    novo = operacoes.id_valido(None)
    assert operacoes.id_valido(novo) == novo
    assert operacoes.id_valido(None) != novo


@pytest.mark.parametrize("valor", ["", "abc", OP.upper(), OP + "0", OP[:-1], "0123456789abcdef-0123456789abcdef", 7, ["a"], f"{OP}\n"])
def test_um_id_fora_de_32_digitos_hexadecimais_e_invalido(valor):
    with pytest.raises(Invalido, match="op_id tem de ser um UUID em 32 dígitos hexadecimais"):
        operacoes.id_valido(valor, "op_id")
