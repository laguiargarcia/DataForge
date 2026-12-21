"""The Pluggy items of the house (df-qrc49.2): the table ``financas_itens`` and its rules
(``ninho.financas.regras.itens``)."""
import sqlite3
from contextlib import closing

import pytest

from ninho.financas.regras import edicao, itens


@pytest.fixture
def conn(tmp_path):
    with closing(sqlite3.connect(tmp_path / "app.db")) as aberta:
        yield aberta


def _resumo(conn) -> list[tuple]:
    return [(i.numero, i.item_id, i.pessoa, i.estado) for i in itens.ler(conn)]


def test_ler_num_banco_sem_a_tabela_responde_vazio_e_nao_a_cria(conn):
    assert itens.ler(conn) == []
    assert conn.execute("SELECT name FROM sqlite_master").fetchall() == []


def test_o_dono_de_cada_conta_e_a_marca_e_sem_ela_a_pessoa_do_item(tmp_path):
    """df-qrc49.5: a marca do admin vence; sem marca vale quem conectou o item, removido também; tirar a marca
    devolve a conta à pessoa do item; a conta de um item que a tabela não tem, ou sem item, não tem dono."""
    item_da_conta = {"conta-a": "item-a", "conta-b": "item-a", "conta-c": "item-velho", "conta-d": "item-de-fora",
                     "conta-e": None}
    with closing(edicao.abrir(tmp_path / "ninho.db")) as conn:
        itens.guardar(conn, "item-a", "ana")
        itens.remover(conn, itens.guardar(conn, "item-velho", "beto"))
        edicao.marcar_dono(conn, "conta-b", "beto")
        edicao.marcar_dono(conn, "conta-f", "ana")   # a mark for an account the lake no longer has stays
        assert itens.donos_das_contas(conn, item_da_conta) == {
            "conta-a": "ana", "conta-b": "beto", "conta-c": "beto", "conta-f": "ana"}
        edicao.marcar_dono(conn, "conta-b", None)
        assert itens.donos_das_contas(conn, item_da_conta)["conta-b"] == "ana"
        assert itens.pelos_itens(conn, item_da_conta) == {"conta-a": "ana", "conta-b": "ana", "conta-c": "beto"}

    vazio = tmp_path / "vazio.db"
    sqlite3.connect(vazio).close()
    with closing(edicao.abrir_leitura(vazio)) as conn:   # neither table yet: nobody owns anything, nothing is created
        assert itens.donos_das_contas(conn, item_da_conta) == {}
        assert conn.execute("SELECT name FROM sqlite_master").fetchall() == []


def test_a_marca_numa_conta_que_e_de_alguem_pelo_item_e_edicao_de_quem_perde_e_de_quem_ganha(tmp_path):
    """df-qrc49.5: quem conectou o item perde a conta que ganha marca para outra pessoa e a recebe de volta
    quando a marca sai; a versão e o histórico são dos dois, e a marca da própria pessoa do item não é de ninguém."""
    with closing(edicao.abrir(tmp_path / "ninho.db")) as conn:
        assert edicao.marcar_dono(conn, "conta-x", "beto", "admin", do_item="ana") is True
        assert edicao.ler_versoes(conn) == {"ana": 1, "beto": 1}
        assert edicao.marcar_dono(conn, "conta-x", None, "admin", do_item="ana") is True
        assert edicao.ler_versoes(conn) == {"ana": 2, "beto": 2}
        historico = conn.execute(
            f"SELECT pessoa, antes, depois FROM {edicao.T_HISTORICO} WHERE o_que = 'dono' ORDER BY id").fetchall()  # noqa: S608 -- tabela é constante do módulo
        assert [(pessoa, "ana" in antes, "beto" in depois) for pessoa, antes, depois in historico] == [
            ("ana", True, True), ("beto", True, True), ("beto", False, False), ("ana", False, False)]
        assert edicao.marcar_dono(conn, "conta-x", "ana", "admin", do_item="ana") is True
        assert edicao.marcar_dono(conn, "conta-x", None, "admin", do_item="ana") is True
        assert edicao.ler_versoes(conn) == {"ana": 2, "beto": 2}


def test_o_etl_le_os_itens_pela_abertura_de_leitura(tmp_path):
    arquivo = tmp_path / "app.db"
    with closing(sqlite3.connect(arquivo)) as escrita:
        itens.guardar(escrita, "item-a", "p-1")
    with closing(edicao.abrir_leitura(arquivo)) as leitura:
        assert _resumo(leitura) == [(1, "item-a", "p-1", itens.ATIVO)]
    with closing(edicao.abrir_leitura(tmp_path / "nao-existe.db")) as leitura:
        assert itens.ler(leitura) == []


def test_guardar_da_um_numero_novo_ao_item_da_pessoa_e_a_conexao_nasce_vazia(conn):
    assert itens.guardar(conn, "item-a", "p-1") == 1
    assert itens.guardar(conn, " item-b ", "p-2") == 2
    assert itens.ler(conn) == [itens.Item(1, "item-a", "p-1", itens.ATIVO, None),
                               itens.Item(2, "item-b", "p-2", itens.ATIVO, None)]


@pytest.mark.parametrize(("item_id", "motivo"), [("", "invalido"), ("   ", "invalido"), ("item-a", "conflito")])
def test_guardar_recusa_item_em_branco_ou_repetido_sem_dizer_o_id(conn, item_id, motivo):
    itens.guardar(conn, "item-a", "p-1")
    with pytest.raises(edicao.Recusa) as recusa:
        itens.guardar(conn, item_id, "p-2")
    assert recusa.value.motivo == motivo
    assert "item-a" not in str(recusa.value)
    assert _resumo(conn) == [(1, "item-a", "p-1", itens.ATIVO)]


def test_trocar_poe_o_novo_no_lugar_do_velho_com_a_mesma_pessoa(conn):
    itens.guardar(conn, "item-a", "p-1")
    itens.marcar_parado(conn, 1, True)
    assert itens.trocar(conn, 1, "item-b") == 2
    assert _resumo(conn) == [(1, "item-a", "p-1", itens.REMOVIDO), (2, "item-b", "p-1", itens.ATIVO)]


def test_trocar_tira_junto_os_outros_velhos_e_sem_um_deles_nao_muda_nada(conn):
    for item_id in ("item-a", "item-b", "item-c"):
        itens.guardar(conn, item_id, "p-1")
    antes = _resumo(conn)
    with pytest.raises(edicao.Recusa) as ausente:
        itens.trocar(conn, 1, "item-d", (2, 9))
    assert ausente.value.motivo == "ausente"
    assert _resumo(conn) == antes
    assert itens.trocar(conn, 1, "item-d", (2,)) == 4
    assert [linha[3] for linha in _resumo(conn)] == [itens.REMOVIDO, itens.REMOVIDO, itens.ATIVO, itens.ATIVO]


def test_trocar_recusado_nao_muda_nada(conn):
    itens.guardar(conn, "item-a", "p-1")
    itens.guardar(conn, "item-b", "p-1")
    antes = _resumo(conn)
    with pytest.raises(edicao.Recusa) as repetido:
        itens.trocar(conn, 1, "item-b")
    assert repetido.value.motivo == "conflito"
    with pytest.raises(edicao.Recusa) as ausente:
        itens.trocar(conn, 9, "item-c")
    assert ausente.value.motivo == "ausente"
    assert _resumo(conn) == antes


def test_parado_segue_na_lista_e_volta_a_ativo(conn):
    itens.guardar(conn, "item-a", "p-1")
    itens.marcar_parado(conn, 1, True)
    assert _resumo(conn) == [(1, "item-a", "p-1", itens.PARADO)]
    itens.marcar_parado(conn, 1, False)
    assert _resumo(conn) == [(1, "item-a", "p-1", itens.ATIVO)]


def test_removido_fica_na_tabela_e_nao_aceita_mais_nada(conn):
    itens.guardar(conn, "item-a", "p-1")
    itens.remover(conn, 1)
    assert _resumo(conn) == [(1, "item-a", "p-1", itens.REMOVIDO)]
    for mexer in (lambda: itens.remover(conn, 1), lambda: itens.marcar_parado(conn, 1, True),
                  lambda: itens.trocar(conn, 1, "item-b")):
        with pytest.raises(edicao.Recusa) as recusa:
            mexer()
        assert recusa.value.motivo == "ausente"
    assert _resumo(conn) == [(1, "item-a", "p-1", itens.REMOVIDO)]


def test_so_o_removido_fica_marcado_para_apagar_e_a_marca_sai(conn):
    itens.guardar(conn, "item-a", "p-1")
    itens.guardar(conn, "item-b", "p-1")
    itens.remover(conn, 1)
    itens.dever_apagar(conn, 1, True)
    itens.dever_apagar(conn, 2, True)   # ativo: segue na coleta, nada a apagar
    assert [(i.numero, i.item_id) for i in itens.a_apagar(conn)] == [(1, "item-a")]
    itens.dever_apagar(conn, 1, False)
    assert itens.a_apagar(conn) == []


def test_a_tabela_de_antes_ganha_a_coluna_na_primeira_gravacao_e_a_leitura_nao_a_cria(conn):
    conn.execute("""CREATE TABLE financas_itens (numero INTEGER PRIMARY KEY AUTOINCREMENT, item_id TEXT NOT NULL UNIQUE,
        pessoa TEXT NOT NULL, estado TEXT NOT NULL, criado_em TEXT NOT NULL, conexao TEXT)""")
    conn.execute("INSERT INTO financas_itens (item_id, pessoa, estado, criado_em) VALUES ('item-a', 'p-1', 'removido', 'x')")
    conn.commit()
    assert itens.a_apagar(conn) == []
    assert _resumo(conn) == [(1, "item-a", "p-1", itens.REMOVIDO)]
    assert "a_apagar" not in [c[1] for c in conn.execute("PRAGMA table_info(financas_itens)")]
    itens.dever_apagar(conn, 1, True)
    assert [i.numero for i in itens.a_apagar(conn)] == [1]
    assert itens.guardar(conn, "item-b", "p-1") == 2


def test_um_numero_nunca_e_reusado_nem_com_a_linha_apagada_a_mao(conn):
    itens.guardar(conn, "item-a", "p-1")
    itens.guardar(conn, "item-b", "p-1")
    with conn:
        conn.execute("DELETE FROM financas_itens WHERE numero = 2")
    assert itens.guardar(conn, "item-c", "p-1") == 3

