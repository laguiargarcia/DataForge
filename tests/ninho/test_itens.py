"""The Pluggy items of the house (df-qrc49.2): the table ``financas_itens`` and its rules
(``ninho.financas.regras.itens``), and the move of the items of the ``.env`` into it when the server starts."""
import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from ninho import banco as banco_de_edicoes
from ninho.financas import pastas
from ninho.financas.regras import edicao, itens
from ninho.servidor import banco as banco_do_app
from ninho.servidor import pessoas
from ninho.servidor.app import app
from tests.ninho.conftest import ANA, BETO, IDS, com_ana_e_beto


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


def test_um_numero_nunca_e_reusado_nem_com_a_linha_apagada_a_mao(conn):
    itens.guardar(conn, "item-a", "p-1")
    itens.guardar(conn, "item-b", "p-1")
    with conn:
        conn.execute("DELETE FROM financas_itens WHERE numero = 2")
    assert itens.guardar(conn, "item-c", "p-1") == 3


def test_importar_so_enche_a_tabela_vazia(conn):
    assert itens.importar(conn, ["item-a", "item-b", "item-a"], ["item-b"], "p-1") == 2
    assert _resumo(conn) == [(1, "item-a", "p-1", itens.ATIVO), (2, "item-b", "p-1", itens.PARADO)]
    assert itens.importar(conn, ["item-c"], [], "p-1") == 0
    assert len(itens.ler(conn)) == 2


# --- the server's start ---------------------------------------------------------------------------

@pytest.fixture
def casa(workspace, banco, monkeypatch):
    """The server's configuration on the test's own workspace, with ana as the one admin."""
    monkeypatch.setenv("NINHO_WORKSPACE", str(workspace))
    with banco_do_app.aberto(banco) as aberta:
        pessoas.definir_admin(aberta, ANA, True)
    return workspace


def _env(workspace, texto: str) -> None:
    (pastas.estado(workspace) / ".env").write_text(texto, encoding="utf-8")


def _subir() -> None:
    with TestClient(app):
        pass


def _itens(workspace) -> list[tuple]:
    with closing(sqlite3.connect(banco_de_edicoes.caminho(workspace))) as aberta:
        return _resumo(aberta)


def test_a_subida_importa_os_itens_do_env_como_do_admin_e_a_segunda_nao_muda_nada(casa):
    _env(casa, "CLIENT_ID=falso\nITEM_IDS=item-a, item-b\nITEM_IDS_PARADOS=item-b")
    _subir()
    esperado = [(1, "item-a", IDS[ANA], itens.ATIVO), (2, "item-b", IDS[ANA], itens.PARADO)]
    assert _itens(casa) == esperado
    _env(casa, "ITEM_IDS=item-a,item-b,item-c\n")
    _subir()
    assert _itens(casa) == esperado


def test_sem_env_ou_sem_item_ids_a_subida_nao_cria_a_tabela(casa):
    _subir()
    _env(casa, "CLIENT_ID=falso\nITEM_IDS=\n")
    _subir()
    assert _itens(casa) == []
    with closing(sqlite3.connect(banco_de_edicoes.caminho(casa))) as aberta:
        assert not aberta.execute("SELECT 1 FROM sqlite_master WHERE name = 'financas_itens'").fetchone()


@pytest.mark.parametrize("admins", [[], [ANA, BETO]])
def test_sem_um_admin_so_a_subida_nao_importa(casa, banco, admins):
    with banco_do_app.aberto(banco) as aberta:
        for nome in (ANA, BETO):
            pessoas.definir_admin(aberta, nome, nome in admins)
    _env(casa, "ITEM_IDS=item-a\n")
    _subir()
    assert _itens(casa) == []


def test_com_o_banco_do_app_errado_o_servidor_sobe_e_nada_e_importado(casa, monkeypatch, tmp_path):
    _env(casa, "ITEM_IDS=item-a\n")
    monkeypatch.setenv("NINHO_BANCO", str(tmp_path / "pasta-que-nao-existe" / "ninho.db"))
    _subir()
    assert _itens(casa) == []


def test_com_uma_pasta_que_nao_e_workspace_o_servidor_sobe_e_nada_e_importado(casa, monkeypatch, tmp_path):
    (tmp_path / ".env").write_text("ITEM_IDS=item-a\n", encoding="utf-8")
    monkeypatch.setenv("NINHO_WORKSPACE", str(tmp_path))
    _subir()
    assert _itens(casa) == []
    assert not (tmp_path / "data").exists()


def test_com_as_conexoes_ilegiveis_o_servidor_sobe_assim_mesmo(casa):
    _env(casa, "ITEM_IDS=item-a\n")
    (casa / "connections" / "connections.yaml").write_text("connections: [", encoding="utf-8")
    _subir()


def test_sem_o_arquivo_do_banco_do_app_a_subida_nao_o_cria(casa):
    """A file made by the import would hold the items alone, and the pipeline would read it for the edits."""
    _env(casa, "ITEM_IDS=item-a\n")
    arquivo = banco_de_edicoes.caminho(casa)
    arquivo.unlink()
    _subir()
    assert not arquivo.exists()


def test_com_a_pasta_de_estado_da_prod_os_itens_entram_no_arquivo_do_ninho_banco(workspace, monkeypatch):
    """As on prod: the state folder is set and its banco_app is the file of NINHO_BANCO, people and items together."""
    arquivo = com_ana_e_beto(banco_de_edicoes.caminho(workspace))
    with banco_do_app.aberto(arquivo) as aberta:
        pessoas.definir_admin(aberta, ANA, True)
    monkeypatch.setenv("NINHO_WORKSPACE", str(workspace))
    monkeypatch.setenv("NINHO_BANCO", str(arquivo))
    monkeypatch.setenv("NINHO_FINANCAS_ESTADO", str(pastas.estado(workspace)))
    _env(workspace, "ITEM_IDS=item-a\n")
    _subir()
    assert _itens(workspace) == [(1, "item-a", IDS[ANA], itens.ATIVO)]


def test_com_a_pasta_de_estado_apontando_para_outro_banco_nada_e_importado(casa, monkeypatch):
    """The banco_app of the state folder is not the file of NINHO_BANCO: the finance routes answer 503, and the start moves nothing."""
    monkeypatch.setenv("NINHO_FINANCAS_ESTADO", str(pastas.estado(casa)))
    _env(casa, "ITEM_IDS=item-a\n")
    _subir()
    assert _itens(casa) == []
