"""Whose each account is (df-8x0m.23.6.8.3; docs/architecture-v2/people-and-visibility.md, "Finances
per person"): the admin lists the published accounts with their owners and marks them, a mark is an
edit of the people it touches, and the one-time command gives every account nobody owns to a person."""
import sqlite3

import polars as pl
import pytest

from ninho import banco as banco_de_edicoes
from ninho.__main__ import main
from ninho.financas import aplicar, leitura
from ninho.financas.regras import edicao, itens
from ninho.servidor import banco as banco_do_app
from ninho.servidor import pessoas
from tests.ninho.conftest import ANA, BETO, rodar_job

ROTA = "/api/admin/contas"


@pytest.fixture(autouse=True)
def sem_donos(workspace):
    """Still needed: the synthetic run gives its accounts to the placeholder owner (config/edicao/donos.csv),
    and ana's first request adopts them with the dictionary (df-8x0m.23.6.8.5), so every account would
    already be hers. These tests mark accounts nobody owns, as prod had before the one-time command;
    the demo as it comes is tested in test_edicoes.py and test_esqueleto.py."""
    with sqlite3.connect(banco_de_edicoes.caminho(workspace)) as conn:
        conn.execute("DELETE FROM financas_contas_donos")
    conn.close()


@pytest.fixture
def ids(banco):
    """ana becomes the admin; the ids of the two people."""
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_admin(conn, "ana", True)
        return {p["nome"]: p["id"] for p in pessoas.listar(conn)}


def _contas(cliente) -> list[dict]:
    r = cliente.get(ROTA, auth=ANA)
    assert r.status_code == 200, r.text
    return r.json()["contas"]


def _versao(workspace, pessoa: str) -> int:
    conn = edicao.abrir_leitura(banco_de_edicoes.caminho(workspace))
    try:
        return edicao.ler_versao(conn, pessoa)
    finally:
        conn.close()


def _edicoes(cliente) -> dict:
    return cliente.get("/api/financas/edicoes", auth=ANA).json()


def test_o_admin_lista_toda_conta_publicada_sem_dono_e_depois_com(cliente, workspace, ids):
    contas = _contas(cliente)
    publicadas = leitura.contas_publicadas(workspace)
    assert len(publicadas) > 1
    assert [{c: conta[c] for c in ("account_uuid", "nome", "instituicao", "tipo")} for conta in contas] == publicadas
    assert all(set(conta) == {"account_uuid", "nome", "instituicao", "tipo", "pessoa_id", "pessoa_do_item"} for conta in contas)
    assert [conta["pessoa_id"] for conta in contas] == [None] * len(contas)

    marcada = contas[0]["account_uuid"]
    r = cliente.put(ROTA, json={"account_uuid": marcada, "pessoa_id": ids["beto"]}, auth=ANA)
    assert marcada not in str(r.request.url)   # the access log keeps the path: the account goes in the body
    assert (r.status_code, r.json()) == (200, {"account_uuid": marcada, "pessoa_id": ids["beto"]})
    assert {c["account_uuid"]: c["pessoa_id"] for c in _contas(cliente)} == {
        marcada: ids["beto"], **{c["account_uuid"]: None for c in contas[1:]}}


def test_a_conta_sem_marca_aparece_com_a_pessoa_do_item_e_a_marca_a_mao_vence(cliente, workspace, ids):
    """df-qrc49.5: the list shows what the next run will stamp: the mark, else who connected the item that
    brought the account; clearing the mark gives the account back to the item's person."""
    do_item = leitura.itens_das_contas(workspace)
    um_item = next(iter(do_item.values()))
    do_mesmo_item = sorted(conta for conta, item in do_item.items() if item == um_item)
    with sqlite3.connect(banco_de_edicoes.caminho(workspace)) as conn:
        itens.guardar(conn, um_item, ids["beto"])
    conn.close()
    assert {c["account_uuid"]: c["pessoa_id"] for c in _contas(cliente)} == {
        conta: ids["beto"] if conta in do_mesmo_item else None for conta in do_item}

    # A mark for another person is an edit of both: beto loses the account his item brought, ana gets it.
    marcada = do_mesmo_item[0]

    def versoes() -> tuple[int, int]:
        return _versao(workspace, ids["ana"]), _versao(workspace, ids["beto"])

    da_ana, do_beto = versoes()
    r = cliente.put(ROTA, json={"account_uuid": marcada, "pessoa_id": ids["ana"]}, auth=ANA)
    assert r.json() == {"account_uuid": marcada, "pessoa_id": ids["ana"]}
    assert {c["account_uuid"]: (c["pessoa_id"], c["pessoa_do_item"]) for c in _contas(cliente)}[marcada] == (ids["ana"], ids["beto"])
    assert versoes() == (da_ana + 1, do_beto + 1)
    # Taking the mark away gives it back to beto, and the route says so: again an edit of both.
    r = cliente.put(ROTA, json={"account_uuid": marcada, "pessoa_id": None}, auth=ANA)
    assert r.json() == {"account_uuid": marcada, "pessoa_id": ids["beto"]}
    assert {c["account_uuid"]: c["pessoa_id"] for c in _contas(cliente)}[marcada] == ids["beto"]
    assert versoes() == (da_ana + 2, do_beto + 2)
    # A mark for the item's own person changes no owner: nobody's edit.
    cliente.put(ROTA, json={"account_uuid": marcada, "pessoa_id": ids["beto"]}, auth=ANA)
    cliente.put(ROTA, json={"account_uuid": marcada, "pessoa_id": None}, auth=ANA)
    assert versoes() == (da_ana + 2, do_beto + 2)

    rodar_job(workspace.parents[1], aplicar.JOB)
    assert {conta: dono for conta, dono in leitura.donos_publicados(workspace).items() if conta in do_mesmo_item} == dict.fromkeys(
        do_mesmo_item, ids["beto"])
    assert cliente.get(ROTA, auth=ANA).json()["pendente"] is False


def test_num_lago_de_antes_da_coluna_do_item_nenhuma_conta_ganha_dono_pelo_item(workspace):
    tabela = workspace / "data" / "curated" / "dim_account"
    pl.read_delta(str(tabela)).drop("pluggy_item_id").write_delta(
        str(tabela), mode="overwrite", delta_write_options={"schema_mode": "overwrite"})
    assert leitura.itens_das_contas(workspace) == {}


def test_marcar_o_dono_sobe_a_versao_dele_e_a_pendencia_pede_aplicar(cliente, workspace, ids):
    antes = _edicoes(cliente)
    assert antes["pendente"] is False
    conta = _contas(cliente)[0]["account_uuid"]

    assert cliente.put(ROTA, json={"account_uuid": conta, "pessoa_id": ids["ana"]}, auth=ANA).status_code == 200
    depois = _edicoes(cliente)
    assert (depois["versao"], depois["pendente"]) == (antes["versao"] + 1, True)
    assert _versao(workspace, ids["beto"]) == 0

    # the owner the account already has: nothing is written
    assert cliente.put(ROTA, json={"account_uuid": conta, "pessoa_id": ids["ana"]}, auth=ANA).status_code == 200
    assert _edicoes(cliente)["versao"] == antes["versao"] + 1


def test_a_lista_diz_pendente_enquanto_uma_marca_difere_do_dono_publicado(cliente, workspace, ids):
    """``pendente`` comes from the marks against the owner the last run stamped on dim_account, not from
    the screen: a second read (a reload, another device) still says it (df-8x0m.23.6.8.12)."""
    def pendente() -> bool:
        r = cliente.get(ROTA, auth=ANA)
        assert r.status_code == 200, r.text
        return r.json()["pendente"]

    publicados = leitura.donos_publicados(workspace)
    assert set(publicados.values()) == {ids["ana"]}   # the demo stamped every account as ana's
    assert pendente() is True   # the fixture took the marks away: the next run would stamp nobody
    for conta in publicados:
        cliente.put(ROTA, json={"account_uuid": conta, "pessoa_id": ids["ana"]}, auth=ANA)
    assert pendente() is False

    conta = next(iter(publicados))
    cliente.put(ROTA, json={"account_uuid": conta, "pessoa_id": ids["beto"]}, auth=ANA)
    assert (pendente(), pendente()) == (True, True)
    cliente.put(ROTA, json={"account_uuid": conta, "pessoa_id": None}, auth=ANA)
    assert pendente() is True
    cliente.put(ROTA, json={"account_uuid": conta, "pessoa_id": ids["ana"]}, auth=ANA)   # back to what is published
    assert pendente() is False


def test_trocar_o_dono_sobe_a_versao_de_quem_perde_e_de_quem_ganha_e_tirar_so_a_de_quem_perde(cliente, workspace, ids):
    conta = _contas(cliente)[0]["account_uuid"]
    cliente.put(ROTA, json={"account_uuid": conta, "pessoa_id": ids["ana"]}, auth=ANA)
    da_ana = _versao(workspace, ids["ana"])

    assert cliente.put(ROTA, json={"account_uuid": conta, "pessoa_id": ids["beto"]}, auth=ANA).status_code == 200
    assert _contas(cliente)[0]["pessoa_id"] == ids["beto"]
    assert (_versao(workspace, ids["ana"]), _versao(workspace, ids["beto"])) == (da_ana + 1, 1)

    r = cliente.put(ROTA, json={"account_uuid": conta, "pessoa_id": None}, auth=ANA)
    assert (r.status_code, r.json()) == (200, {"account_uuid": conta, "pessoa_id": None})
    assert _contas(cliente)[0]["pessoa_id"] is None
    assert (_versao(workspace, ids["ana"]), _versao(workspace, ids["beto"])) == (da_ana + 1, 2)


def test_quem_perde_e_quem_ganha_veem_a_pendencia_ate_o_aplicar_de_cada_um(cliente, workspace, banco, ids):
    """The applied version is one per person (edicao_aplicada, df-8x0m.23.6.8.5): moving an account
    raises the version of who loses it and of who gets it, so each sees it pending until an apply."""
    conta = _contas(cliente)[0]["account_uuid"]   # ana alone adopts the seed's edits; then beto gets the module
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_modulos(conn, "beto", ["financas", "lista", "desejos"])
    cliente.put(ROTA, json={"account_uuid": conta, "pessoa_id": ids["ana"]}, auth=ANA)
    cliente.put(ROTA, json={"account_uuid": conta, "pessoa_id": ids["beto"]}, auth=ANA)
    assert _edicoes(cliente)["pendente"] is True
    do_beto = cliente.get("/api/financas/edicoes", auth=BETO).json()
    assert (do_beto["versao"], do_beto["pendente"]) == (1, True)


def test_depois_do_aplicar_a_posicao_dos_investimentos_e_do_dono_novo(cliente, workspace, ids):
    """The apply's job rebuilds every table (df-5exw.13): after every account goes to beto, the position of the
    holdings and the investment report are summed by him, not by the owner of the last daily run (was
    df-8x0m.23.6.8.22, when the apply did not run fact_investment_position)."""
    for conta in _contas(cliente):
        assert cliente.put(ROTA, json={"account_uuid": conta["account_uuid"], "pessoa_id": ids["beto"]},
                           auth=ANA).status_code == 200

    rodar_job(workspace.parents[1], aplicar.JOB)

    curated = workspace / "data" / "curated"
    for tabela in ("fact_investment_position", "report_investimentos"):
        posicao = pl.read_delta(str(curated / tabela))
        assert posicao.height > 0, tabela
        assert posicao["pessoa"].unique().to_list() == [ids["beto"]], tabela


def test_banco_de_edicoes_de_antes_das_pessoas_com_dois_financistas_recusa_com_409(cliente, workspace, banco, ids, capsys):
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_modulos(conn, "beto", ["financas"])
    arquivo = banco_de_edicoes.caminho(workspace)
    arquivo.unlink()
    conn = sqlite3.connect(arquivo)
    conn.execute("CREATE TABLE financas_categorias (subcategoria TEXT PRIMARY KEY, categoria TEXT, tipo TEXT)")
    conn.commit()
    conn.close()
    conta = leitura.contas_publicadas(workspace)[0]["account_uuid"]
    assert cliente.get(ROTA, auth=ANA).status_code == 409
    assert cliente.put(ROTA, json={"account_uuid": conta, "pessoa_id": ids["ana"]}, auth=ANA).status_code == 409
    assert main(["financas", "contas-sem-dono", "ana", "--banco", str(banco), "--workspace", str(workspace)]) == 1
    assert "nada mudou" in capsys.readouterr().err


def test_quem_nao_e_admin_recebe_403_e_sem_sessao_401(cliente, workspace, ids):
    conta = leitura.contas_publicadas(workspace)[0]["account_uuid"]
    assert cliente.get(ROTA, auth=BETO).status_code == 403
    assert cliente.put(ROTA, json={"account_uuid": conta, "pessoa_id": ids["beto"]}, auth=BETO).status_code == 403
    assert cliente.get(ROTA).status_code == 401
    assert cliente.put(ROTA, json={"account_uuid": conta, "pessoa_id": ids["beto"]}).status_code == 401
    assert [c["pessoa_id"] for c in _contas(cliente)] == [None] * len(_contas(cliente))


def test_o_modulo_financas_sem_a_marca_de_admin_nao_basta(cliente, banco):
    """ana has the finance module; without the admin mark the control panel's routes refuse her."""
    assert cliente.get("/api/financas/edicoes", auth=ANA).status_code == 200
    assert cliente.get(ROTA, auth=ANA).status_code == 403


def test_conta_ou_pessoa_que_nao_existe_da_404_e_nada_muda(cliente, workspace, ids):
    conta = _contas(cliente)[0]["account_uuid"]
    versao = _versao(workspace, ids["ana"])
    assert cliente.put(ROTA, json={"account_uuid": "conta-que-nao-existe", "pessoa_id": ids["ana"]}, auth=ANA).status_code == 404
    assert cliente.put(ROTA, json={"account_uuid": "conta-que-nao-existe", "pessoa_id": None}, auth=ANA).status_code == 404
    assert cliente.put(ROTA, json={"account_uuid": conta, "pessoa_id": "pessoa-que-nao-existe"}, auth=ANA).status_code == 404
    sem_dono = cliente.put(ROTA, json={"account_uuid": conta}, auth=ANA)   # no field is not "nobody's"
    assert (sem_dono.status_code, conta in sem_dono.text) == (422, False)   # and the answer does not say the account back
    assert cliente.put(ROTA, json={"pessoa_id": ids["ana"]}, auth=ANA).status_code == 422
    assert [c["pessoa_id"] for c in _contas(cliente)] == [None] * len(_contas(cliente))
    assert _versao(workspace, ids["ana"]) == versao


def test_sem_a_tabela_publicada_as_rotas_respondem_503(cliente, workspace, ids):
    (workspace / "data" / "curated" / leitura.CONTAS).rename(workspace / "data" / "curated" / "fora")
    assert cliente.get(ROTA, auth=ANA).status_code == 503
    assert cliente.put(ROTA, json={"account_uuid": "x", "pessoa_id": None}, auth=ANA).status_code == 503


def test_o_pipeline_le_os_donos_e_um_banco_sem_a_tabela_le_vazio(cliente, workspace, ids, tmp_path):
    conta = _contas(cliente)[0]["account_uuid"]
    cliente.put(ROTA, json={"account_uuid": conta, "pessoa_id": ids["beto"]}, auth=ANA)
    conn = edicao.abrir_leitura(banco_de_edicoes.caminho(workspace))
    try:
        assert edicao.ler_donos(conn) == {conta: ids["beto"]}
        assert edicao.dono_unico(conn) == ids["ana"]   # owning an account does not make an owner of edits
    finally:
        conn.close()

    antigo = tmp_path / "sem-a-tabela.db"
    sqlite3.connect(antigo).close()
    conn = edicao.abrir_leitura(antigo)
    try:
        assert edicao.ler_donos(conn) == {}
    finally:
        conn.close()


def test_o_comando_marca_toda_conta_sem_dono_uma_vez_e_nao_mostra_nenhuma(cliente, workspace, banco, ids, capsys):
    contas = _contas(cliente)
    cliente.put(ROTA, json={"account_uuid": contas[0]['account_uuid'], "pessoa_id": ids["beto"]}, auth=ANA)
    versao = _versao(workspace, ids["ana"])
    comando = ["financas", "contas-sem-dono", "ANA", "--banco", str(banco), "--workspace", str(workspace)]

    assert main(comando) == 0
    saida = capsys.readouterr().out
    assert saida == f"contas que ganharam dono: {len(contas) - 1} (de ana); falta aplicar\n"
    assert not any(c["account_uuid"] in saida for c in contas)
    assert [c["pessoa_id"] for c in _contas(cliente)] == [ids["beto"]] + [ids["ana"]] * (len(contas) - 1)
    assert _versao(workspace, ids["ana"]) == versao + 1

    assert main(comando) == 0   # a second run finds nothing to mark and is not an edit
    assert capsys.readouterr().out == "contas que ganharam dono: 0 (de ana)\n"
    assert _versao(workspace, ids["ana"]) == versao + 1


def test_o_comando_nao_toma_a_conta_que_ja_e_de_alguem_pelo_item(cliente, workspace, banco, ids, capsys):
    """df-qrc49.5: an account without a mark whose item a person connected is hers, not "nobody's"."""
    do_item = leitura.itens_das_contas(workspace)
    um_item = next(iter(do_item.values()))
    with sqlite3.connect(banco_de_edicoes.caminho(workspace)) as conn:
        itens.guardar(conn, um_item, ids["beto"])
    conn.close()
    do_beto = {conta for conta, item in do_item.items() if item == um_item}
    assert main(["financas", "contas-sem-dono", "ana", "--banco", str(banco), "--workspace", str(workspace)]) == 0
    assert f"contas que ganharam dono: {len(do_item) - len(do_beto)} " in capsys.readouterr().out
    assert {c["account_uuid"]: c["pessoa_id"] for c in _contas(cliente)} == {
        conta: ids["beto"] if conta in do_beto else ids["ana"] for conta in do_item}


def test_o_comando_recusa_pessoa_workspace_ou_tabela_que_nao_existe(workspace, banco, tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("NINHO_WORKSPACE", raising=False)
    base = ["financas", "contas-sem-dono"]
    assert main([*base, "ninguem", "--banco", str(banco), "--workspace", str(workspace)]) == 1
    assert "ninguém com o nome ninguem" in capsys.readouterr().err
    assert main([*base, "ana", "--banco", str(banco)]) == 1
    assert "NINHO_WORKSPACE" in capsys.readouterr().err
    assert main([*base, "ana", "--banco", str(banco), "--workspace", str(tmp_path)]) == 1
    assert "workspace.yaml" in capsys.readouterr().err
    (workspace / "data" / "curated" / leitura.CONTAS).rename(workspace / "data" / "curated" / "fora")
    assert main([*base, "ana", "--banco", str(banco), "--workspace", str(workspace)]) == 1
    assert leitura.CONTAS in capsys.readouterr().err
