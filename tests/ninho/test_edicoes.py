"""The app database and the finance edits (df-8x0m.23.13.3, docs/architecture-v2/edits.md): only the
server writes; a correction is saved at once and adds 1 to the version; the pipeline reads the same
database, read-only, and its next "apply" (the refazer job) publishes the corrected category."""
import os
import shutil
import sqlite3
from contextlib import closing

import polars as pl
import pytest
import yaml

from ninho import banco
from ninho.__main__ import main
from ninho.financas import leitura
from ninho.financas.regras import edicao
from ninho.servidor import banco as banco_do_app
from ninho.servidor import pessoas
from tests.ninho.conftest import AUTH, BETO, WORKSPACE, rodar_job



def _classificada(workspace) -> pl.DataFrame:
    return pl.read_delta(str(workspace / "data" / "curated" / leitura.TABELA))


def _alvo(cliente, workspace) -> tuple[str, str]:
    """A transaction and a category it does not have."""
    linha = _classificada(workspace).sort("id").row(0, named=True)
    outras = [c["subcategoria"] for c in cliente.get("/api/financas/edicoes", auth=AUTH).json()["categorias"]
              if c["subcategoria"] != linha["subcategoria"]]
    return linha["id"], sorted(outras)[0]


def test_as_rotas_de_edicao_pedem_sessao(cliente):
    assert cliente.get("/api/financas/edicoes").status_code == 401
    assert cliente.put("/api/financas/correcoes", json={"transacao_id": "x", "subcategoria": "y"}).status_code == 401
    assert cliente.request("DELETE", "/api/financas/correcoes", json={"transacao_id": "x"}).status_code == 401


def test_uma_correcao_e_gravada_soma_1_na_versao_e_o_aplicar_a_publica(cliente, workspace):
    _corrigir_e_aplicar(cliente, workspace)


def test_com_as_pessoas_e_as_edicoes_no_mesmo_arquivo_a_correcao_e_o_aplicar_passam_por_ele(cliente, workspace, monkeypatch):
    """As on prod: NINHO_BANCO is the file of the workspace's banco_app connection, one file for the
    people and the edits (df-8x0m.23.14.10.1, df-mqlg5.1)."""
    do_app = banco.caminho(workspace)
    with closing(sqlite3.connect(os.environ["NINHO_BANCO"])) as origem, closing(sqlite3.connect(do_app)) as destino:
        destino.executescript("\n".join(origem.iterdump()))
    monkeypatch.setenv("NINHO_BANCO", str(do_app))

    _corrigir_e_aplicar(cliente, workspace)


def _corrigir_e_aplicar(cliente, workspace):
    antes = cliente.get("/api/financas/edicoes", auth=AUTH).json()
    assert antes["pendente"] is False
    assert antes["categorias"]
    transacao, nova = _alvo(cliente, workspace)

    r = cliente.put("/api/financas/correcoes", json={"transacao_id": transacao, "subcategoria": nova}, auth=AUTH)
    assert r.status_code == 200, r.text
    depois = cliente.get("/api/financas/edicoes", auth=AUTH).json()
    assert depois["versao"] == antes["versao"] + 1
    assert depois["pendente"] is True
    assert {"transacao_id": transacao, "subcategoria": nova} in depois["correcoes"]
    # saved in the app database, not yet in the published table
    assert _classificada(workspace).filter(pl.col("id") == transacao)["subcategoria"][0] != nova

    rodar_job(workspace.parents[1], "refazer")   # the pipeline reads the app database
    linha = _classificada(workspace).filter(pl.col("id") == transacao).row(0, named=True)
    assert (linha["subcategoria"], linha["corrigida"]) == (nova, True)
    assert cliente.get("/api/financas/edicoes", auth=AUTH).json()["pendente"] is False


def test_o_apelido_de_um_investimento_chega_ao_dim_pelo_aplicar(cliente, workspace):
    """df-jppv.3: the alias is an edit like a correction: saved in the app database, published by the
    apply job, and the pending notice goes away with it."""
    dim = workspace / "data" / "curated" / "dim_investment"
    holding = pl.read_delta(str(dim)).sort("holding_uuid")["holding_uuid"][0]
    eu = _id(cliente, AUTH)
    with banco.aberto(workspace, [eu]) as conn:
        edicao.salvar_apelido(conn, eu, holding, "Reserva da casa")
    assert cliente.get("/api/financas/edicoes", auth=AUTH).json()["pendente"] is True
    antes = pl.read_delta(str(dim))
    assert "Reserva da casa" not in antes["name"].to_list()

    rodar_job(workspace.parents[1], "refazer")
    depois = pl.read_delta(str(dim))
    assert depois.filter(pl.col("holding_uuid") == holding)["name"].to_list() == ["Reserva da casa"]
    assert depois["holding_uuid"].sort().to_list() == antes["holding_uuid"].sort().to_list()
    assert cliente.get("/api/financas/edicoes", auth=AUTH).json()["pendente"] is False


def test_desfazer_tira_a_correcao_e_soma_1_na_versao(cliente, workspace):
    transacao, nova = _alvo(cliente, workspace)
    cliente.put("/api/financas/correcoes", json={"transacao_id": transacao, "subcategoria": nova}, auth=AUTH)
    versao = cliente.get("/api/financas/edicoes", auth=AUTH).json()["versao"]
    assert cliente.request("DELETE", "/api/financas/correcoes", json={"transacao_id": transacao}, auth=AUTH).status_code == 204
    depois = cliente.get("/api/financas/edicoes", auth=AUTH).json()
    assert depois["versao"] == versao + 1
    assert transacao not in [c["transacao_id"] for c in depois["correcoes"]]
    assert cliente.request("DELETE", "/api/financas/correcoes", json={"transacao_id": transacao}, auth=AUTH).status_code == 404


def test_correcoes_recusadas_nao_mudam_a_versao(cliente, workspace):
    transacao, nova = _alvo(cliente, workspace)
    versao = cliente.get("/api/financas/edicoes", auth=AUTH).json()["versao"]
    assert cliente.put("/api/financas/correcoes", json={"transacao_id": "nao-existe", "subcategoria": nova}, auth=AUTH).status_code == 404
    assert cliente.put("/api/financas/correcoes", json={"transacao_id": transacao, "subcategoria": "categoria que nao existe"},
                       auth=AUTH).status_code == 422
    assert cliente.put("/api/financas/correcoes", json={"transacao_id": transacao, "subcategoria": "  "}, auth=AUTH).status_code == 422
    assert cliente.get("/api/financas/edicoes", auth=AUTH).json()["versao"] == versao


@pytest.mark.parametrize("corpo", [{"subcategoria": "x"}, {"transacao_id": 1, "subcategoria": "x"}, {"transacao_id": "t"}])
def test_corpo_da_correcao_fora_da_forma_da_422_sem_devolver_o_id(cliente, corpo):
    r = cliente.put("/api/financas/correcoes", json=corpo, auth=AUTH)

    assert (r.status_code, r.json()) == (422, {"detail": "transação e subcategoria fora da forma esperada"})


def test_a_abertura_do_pipeline_nao_consegue_escrever(workspace):
    conn = edicao.abrir_leitura(banco.caminho(workspace))
    try:
        assert edicao.ler_versao(conn, None) >= 0
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("INSERT INTO financas_correcoes (transacao_id, subcategoria) VALUES ('x', 'y')")
    finally:
        conn.close()


def test_a_abertura_do_pipeline_sem_arquivo_le_vazio_e_nao_cria_nada(workspace, tmp_path):
    ausente = tmp_path / "ninho-dados" / "ninho.db"
    conn = edicao.abrir_leitura(ausente)
    try:
        assert edicao.ler_correcoes(conn, None).is_empty()
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("INSERT INTO financas_correcoes (transacao_id, subcategoria) VALUES ('x', 'y')")
    finally:
        conn.close()
    assert not ausente.exists()
    assert not ausente.parent.exists()


@pytest.mark.parametrize("script", ["report/classify.py", "cleansed2curated/cleansed2curated_conferencia_saldo.py",
                                    "cleansed2curated/cleansed2curated_investments.py", "raw2cleansed/raw2cleansed.py"])
def test_os_scripts_do_pipeline_abrem_o_banco_de_edicoes_so_para_leitura(script):
    """Until a gate rule says it (docs/architecture-v2/edits.md): no pipeline script that reads the
    edits goes back to the open that creates and can write."""
    fonte = (WORKSPACE / "scripts" / script).read_text(encoding="utf-8")
    assert "abrir_leitura(" in fonte
    assert " abrir(" not in fonte
    assert "import abrir," not in fonte


SCRIPTS_QUE_ABREM_AS_EDICOES = ["report/classify.py", "report/carga_inicial_edicao.py",
                                "cleansed2curated/cleansed2curated_accounts.py",
                                "cleansed2curated/cleansed2curated_conferencia_saldo.py",
                                "cleansed2curated/cleansed2curated_investments.py",
                                "raw2cleansed/raw2cleansed.py"]


def test_todo_script_do_pipeline_que_abre_as_edicoes_as_acha_pela_conexao_banco_app():
    """df-mqlg5.1: one name for the file, the one the server reads too (ninho/banco.py::caminho)."""
    nomeiam = {s.relative_to(WORKSPACE / "scripts").as_posix()
               for s in (WORKSPACE / "scripts").rglob("*.py") if '_connection_root("banco_app")' in s.read_text(encoding="utf-8")}
    # functions.py reads the Pluggy items there, read only (pluggy_items, df-qrc49.3).
    assert nomeiam == {*SCRIPTS_QUE_ABREM_AS_EDICOES, "backup/backup_dados.py", "functions/functions.py"}
    assert "edicao" not in yaml.safe_load((WORKSPACE / "connections" / "connections.yaml").read_text(encoding="utf-8"))["connections"]


def test_pasta_que_nao_e_um_workspace_nao_ganha_banco(cliente, tmp_path, monkeypatch):
    vazia = tmp_path / "vazia"
    vazia.mkdir()
    monkeypatch.setenv("NINHO_WORKSPACE", str(vazia))
    assert cliente.get("/api/financas/edicoes", auth=AUTH).status_code == 503
    assert list(vazia.iterdir()) == []


def test_as_edicoes_sao_o_arquivo_da_conexao_banco_app_do_workspace(workspace):
    assert banco.caminho(workspace).resolve() == workspace.parents[1] / "ninho-dados" / "ninho.db"


def _dar_financas_ao_beto() -> None:
    with banco_do_app.aberto(os.environ["NINHO_BANCO"]) as conn:
        pessoas.definir_modulos(conn, "beto", ["financas", "lista", "desejos"])


def _id(cliente, auth) -> str:
    return cliente.get("/api/eu", auth=auth).json()["id"]


def _donos(workspace) -> list[str]:
    conn = edicao.abrir_leitura(banco.caminho(workspace))
    try:
        return sorted(d for (d,) in conn.execute("SELECT DISTINCT pessoa FROM financas_categorias"))
    finally:
        conn.close()


def test_as_edicoes_semeadas_sem_dono_passam_para_a_unica_pessoa_com_financas(cliente, workspace):
    assert _donos(workspace) == [edicao.DONO_PROVISORIO]
    assert cliente.get("/api/financas/edicoes", auth=AUTH).json()["categorias"]
    assert _donos(workspace) == [_id(cliente, AUTH)]


def test_no_demo_o_comando_contas_sem_dono_nao_marca_nenhuma_porque_a_abertura_ja_as_deu(cliente, workspace, capsys):
    """df-8x0m.23.6.8.14: the demo gives its accounts to the placeholder owner, and the command's own
    opening of the edits adopts them, with the dictionary, for the one person with the finance module,
    whoever the command names; no account is then left without an owner, and it says 0."""
    assert main(["financas", "contas-sem-dono", BETO]) == 0   # NINHO_BANCO and NINHO_WORKSPACE: the fixture's
    assert capsys.readouterr().out == f"contas que ganharam dono: 0 (de {BETO})\n"
    ana = _id(cliente, AUTH)
    conn = edicao.abrir_leitura(banco.caminho(workspace))
    try:
        assert edicao.ler_donos(conn)
        assert (set(edicao.ler_donos(conn).values()), edicao.dono_unico(conn)) == ({ana}, ana)
    finally:
        conn.close()


def test_com_duas_pessoas_com_financas_o_banco_sem_dono_nao_abre_e_diz_por_que(cliente, workspace):
    transacao, nova = _classificada(workspace)["id"][0], "Groceries"
    _dar_financas_ao_beto()
    antes = banco.caminho(workspace).read_bytes()
    r = cliente.get("/api/financas/edicoes", auth=AUTH)
    assert r.status_code == 409
    assert "2 pessoas com o módulo finanças" in r.json()["detail"]
    assert cliente.put("/api/financas/correcoes", json={"transacao_id": transacao, "subcategoria": nova}, auth=AUTH).status_code == 409
    assert banco.caminho(workspace).read_bytes() == antes


def test_o_demo_adotado_pelo_servidor_sem_aplicar_depois_fica_pendente(cliente, workspace):
    """df-8x0m.23.6.8.26: um servidor rodado à mão sobre um finance_demo. O lago foi aplicado só para o
    dono provisório; a primeira leitura adota a semente (versão 0) para a ana, e ela tem que ver que falta
    aplicar, porque as tabelas publicadas ainda dizem o provisório."""
    tabela = workspace / "data" / "curated" / leitura.APLICADA
    pl.read_delta(str(tabela)).with_columns(pessoa=pl.lit(edicao.DONO_PROVISORIO)).write_delta(str(tabela), mode="overwrite")
    ana = cliente.get("/api/financas/edicoes", auth=AUTH).json()
    assert (ana["versao"], ana["versao_aplicada"], ana["pendente"]) == (1, 0, True)


def test_a_edicao_de_uma_pessoa_nao_aparece_nem_vira_pendente_para_a_outra(cliente, workspace):
    transacao, nova = _alvo(cliente, workspace)   # ana tem o dicionario semeado
    _dar_financas_ao_beto()
    assert cliente.put("/api/financas/correcoes", json={"transacao_id": transacao, "subcategoria": nova}, auth=AUTH).status_code == 200
    ana = cliente.get("/api/financas/edicoes", auth=AUTH).json()
    beto = cliente.get("/api/financas/edicoes", auth=BETO).json()
    assert ana["pendente"] is True
    assert (beto["versao"], beto["correcoes"], beto["categorias"]) == (0, [], [])   # a lista de quem chega começa vazia
    with banco.aberto(workspace, [_id(cliente, AUTH), _id(cliente, BETO)]) as conn:
        edicao.salvar_categoria(conn, _id(cliente, AUTH), None, "Mercado", "Alimentação", "Essencial")
        edicao.salvar_categoria(conn, _id(cliente, BETO), None, "Mercado", "Compras", "Essencial")
    assert cliente.get("/api/financas/edicoes", auth=AUTH).json()["versao"] == ana["versao"] + 1   # só a dela
    depois = cliente.get("/api/financas/edicoes", auth=BETO).json()
    assert (depois["versao"], [c["subcategoria"] for c in depois["categorias"]]) == (1, ["Mercado"])
    dela = cliente.get("/api/financas/edicoes", auth=AUTH).json()["categorias"]
    assert [c["categoria"] for c in dela if c["subcategoria"] == "Mercado"] == ["Alimentação"]
    assert [c["categoria"] for c in depois["categorias"]] == ["Compras"]
    # a transação dela não é dele: corrigi-la é 404, como uma que não existe (df-8x0m.23.6.8.8)
    assert cliente.put("/api/financas/correcoes", json={"transacao_id": transacao, "subcategoria": "Mercado"}, auth=BETO).status_code == 404


def test_o_aplicar_publica_a_versao_de_cada_pessoa_e_a_pendencia_de_uma_nao_aparece_para_a_outra(cliente, workspace):
    """df-8x0m.23.6.8.5: edicao_aplicada is one row per person, so her edit is "not applied" for her alone."""
    transacao, nova = _alvo(cliente, workspace)   # ana adopts the seed: its dictionary and its accounts
    _dar_financas_ao_beto()
    assert cliente.post("/api/financas/categorias", json={"subcategoria": "Mercado", "categoria": "Compras",
                                                           "tipo": "Essencial"}, auth=BETO).status_code == 201
    assert cliente.get("/api/financas/edicoes", auth=BETO).json()["pendente"] is True

    rodar_job(workspace.parents[1], "refazer")   # two people with edits: it classifies each one's own

    ana, beto = (cliente.get("/api/financas/edicoes", auth=quem).json() for quem in (AUTH, BETO))
    assert (ana["pendente"], beto["pendente"], beto["versao_aplicada"]) == (False, False, 1)
    aplicada = pl.read_delta(str(workspace / "data" / "curated" / "edicao_aplicada")).select("pessoa", "versao")
    assert sorted(aplicada.rows()) == sorted([(_id(cliente, AUTH), ana["versao"]), (_id(cliente, BETO), 1)])
    assert cliente.put("/api/financas/correcoes", json={"transacao_id": transacao, "subcategoria": nova}, auth=AUTH).status_code == 200
    assert cliente.get("/api/financas/edicoes", auth=AUTH).json()["pendente"] is True
    assert cliente.get("/api/financas/edicoes", auth=BETO).json()["pendente"] is False


def test_a_versao_aplicada_ainda_no_formato_de_antes_das_pessoas_vale_para_todas(workspace):
    """Between the deploy and the first run after it, the table on disk is one number with no person:
    it reads as before (the version of the one person the pipeline classified for), not as an error."""
    tabela = workspace / "data" / "curated" / "edicao_aplicada"
    pl.DataFrame({"versao": [4]}).write_delta(str(tabela), mode="overwrite",
                                              delta_write_options={"schema_mode": "overwrite"})
    assert (leitura.versao_aplicada(workspace, "p-ana"), leitura.versao_aplicada(workspace, "p-beto")) == (4, 4)
    pl.DataFrame({"pessoa": ["p-ana"], "versao": [4]}).write_delta(
        str(tabela), mode="overwrite", delta_write_options={"schema_mode": "overwrite"})
    assert (leitura.versao_aplicada(workspace, "p-ana"), leitura.versao_aplicada(workspace, "p-beto")) == (4, 0)
    shutil.rmtree(tabela)
    assert leitura.versao_aplicada(workspace, "p-ana") is None


def test_uma_pessoa_nao_desfaz_a_correcao_da_outra(cliente, workspace):
    transacao, nova = _alvo(cliente, workspace)
    assert cliente.put("/api/financas/correcoes", json={"transacao_id": transacao, "subcategoria": nova}, auth=AUTH).status_code == 200
    _dar_financas_ao_beto()
    ana = cliente.get("/api/financas/edicoes", auth=AUTH).json()

    assert cliente.request("DELETE", "/api/financas/correcoes", json={"transacao_id": transacao}, auth=BETO).status_code == 404

    assert cliente.get("/api/financas/edicoes", auth=AUTH).json() == ana
    assert cliente.get("/api/financas/edicoes", auth=BETO).json()["versao"] == 0


def _versao(cliente, auth) -> int:
    return cliente.get("/api/financas/edicoes", auth=auth).json()["versao"]


def _regras(workspace, cliente, auth) -> list[tuple[str, str]]:
    conn = edicao.abrir_leitura(banco.caminho(workspace))
    try:
        return conn.execute("SELECT padrao, subcategoria FROM financas_mapeamento WHERE pessoa = ? ORDER BY padrao",
                            (_id(cliente, auth),)).fetchall()
    finally:
        conn.close()


def test_categorias_criar_mudar_e_apagar_somam_1_na_versao(cliente):
    versao = _versao(cliente, AUTH)
    nova = {"subcategoria": "Pets", "categoria": "Casa", "tipo": "Essencial"}
    r = cliente.post("/api/financas/categorias", json=nova, auth=AUTH)
    assert (r.status_code, r.json()) == (201, nova)
    mudada = {**nova, "subcategoria": "Bichos", "categoria": "Animais"}
    assert cliente.put("/api/financas/categorias/Pets", json=mudada, auth=AUTH).json() == mudada
    dicionario = cliente.get("/api/financas/edicoes", auth=AUTH).json()["categorias"]
    assert mudada in dicionario
    assert "Pets" not in [c["subcategoria"] for c in dicionario]
    assert cliente.delete("/api/financas/categorias/Bichos", auth=AUTH).status_code == 204
    assert "Bichos" not in [c["subcategoria"] for c in cliente.get("/api/financas/edicoes", auth=AUTH).json()["categorias"]]
    assert _versao(cliente, AUTH) == versao + 3
    assert cliente.get("/api/financas/edicoes", auth=AUTH).json()["pendente"] is True


def test_regras_criar_mudar_e_apagar_somam_1_na_versao(cliente, workspace):
    versao = _versao(cliente, AUTH)
    sub = cliente.get("/api/financas/edicoes", auth=AUTH).json()["categorias"][0]["subcategoria"]
    r = cliente.post("/api/financas/regras", json={"padrao": "PADARIA XYZ", "subcategoria": sub}, auth=AUTH)
    assert (r.status_code, r.json()["regra"]) == (201, {"padrao": "PADARIA XYZ", "subcategoria": sub})
    assert ("PADARIA XYZ", sub) in _regras(workspace, cliente, AUTH)
    r = cliente.put("/api/financas/regras/PADARIA XYZ", json={"padrao": "PADARIA ABC", "subcategoria": sub}, auth=AUTH)
    assert r.status_code == 200
    assert "PADARIA XYZ" not in [p for p, _ in _regras(workspace, cliente, AUTH)]
    assert ("PADARIA ABC", sub) in _regras(workspace, cliente, AUTH)
    assert cliente.delete("/api/financas/regras/PADARIA ABC", auth=AUTH).status_code == 204
    assert "PADARIA ABC" not in [p for p, _ in _regras(workspace, cliente, AUTH)]
    assert _versao(cliente, AUTH) == versao + 3


def test_escritas_de_categoria_e_regra_pedem_sessao(cliente):
    corpo = {"subcategoria": "a", "categoria": "b", "tipo": "Essencial"}
    assert cliente.post("/api/financas/categorias", json=corpo).status_code == 401
    assert cliente.put("/api/financas/categorias/a", json=corpo).status_code == 401
    assert cliente.delete("/api/financas/categorias/a").status_code == 401
    assert cliente.post("/api/financas/regras", json={"padrao": "a", "subcategoria": "b"}).status_code == 401
    assert cliente.put("/api/financas/regras/a", json={"padrao": "a", "subcategoria": "b"}).status_code == 401
    assert cliente.delete("/api/financas/regras/a").status_code == 401


def test_escritas_invalidas_ou_de_algo_ausente_sao_recusadas_sem_mexer_na_versao(cliente):
    categorias = cliente.get("/api/financas/edicoes", auth=AUTH).json()["categorias"]
    existente = categorias[0]
    versao = _versao(cliente, AUTH)
    ruim = {"subcategoria": "Nova", "categoria": "X", "tipo": "Inexistente"}
    assert cliente.post("/api/financas/categorias", json=ruim, auth=AUTH).status_code == 422
    assert cliente.post("/api/financas/categorias", json={**ruim, "tipo": existente["tipo"], "subcategoria": " "},
                        auth=AUTH).status_code == 422
    assert cliente.post("/api/financas/categorias", json=existente, auth=AUTH).status_code == 409
    assert cliente.put("/api/financas/categorias/nao-existe", json=existente, auth=AUTH).status_code == 404
    assert cliente.delete("/api/financas/categorias/nao-existe", auth=AUTH).status_code == 404
    sub = existente["subcategoria"]
    assert cliente.post("/api/financas/regras", json={"padrao": "  ", "subcategoria": sub}, auth=AUTH).status_code == 422
    assert cliente.post("/api/financas/regras", json={"padrao": "LOJA", "subcategoria": "nao-existe"},
                        auth=AUTH).status_code == 422
    assert cliente.put("/api/financas/regras/nao-existe", json={"padrao": "LOJA", "subcategoria": sub},
                       auth=AUTH).status_code == 404
    assert cliente.delete("/api/financas/regras/nao-existe", auth=AUTH).status_code == 404
    assert _versao(cliente, AUTH) == versao


def test_uma_regra_repetida_sem_contar_maiusculas_e_uma_categoria_em_uso_sao_recusadas(cliente, workspace):
    sub = cliente.get("/api/financas/edicoes", auth=AUTH).json()["categorias"][0]["subcategoria"]
    cliente.post("/api/financas/regras", json={"padrao": "LOJA", "subcategoria": sub}, auth=AUTH)
    assert cliente.post("/api/financas/regras", json={"padrao": "loja", "subcategoria": sub}, auth=AUTH).status_code == 409
    assert cliente.delete(f"/api/financas/categorias/{sub}", auth=AUTH).status_code == 409


def test_uma_pessoa_nao_ve_nao_muda_e_nao_apaga_categoria_nem_regra_da_outra(cliente, workspace):
    sub = cliente.get("/api/financas/edicoes", auth=AUTH).json()["categorias"][0]
    cliente.post("/api/financas/regras", json={"padrao": "LOJA", "subcategoria": sub["subcategoria"]}, auth=AUTH)
    _dar_financas_ao_beto()
    ana = cliente.get("/api/financas/edicoes", auth=AUTH).json()
    beto = cliente.get("/api/financas/edicoes", auth=BETO).json()
    assert beto["categorias"] == []

    assert cliente.put(f"/api/financas/categorias/{sub['subcategoria']}", json=sub, auth=BETO).status_code == 404
    assert cliente.delete(f"/api/financas/categorias/{sub['subcategoria']}", auth=BETO).status_code == 404
    assert cliente.put("/api/financas/regras/LOJA", json={"padrao": "LOJA", "subcategoria": sub["subcategoria"]},
                       auth=BETO).status_code == 404
    assert cliente.delete("/api/financas/regras/LOJA", auth=BETO).status_code == 404
    assert cliente.get("/api/financas/edicoes", auth=AUTH).json() == ana
    assert cliente.get("/api/financas/edicoes", auth=BETO).json() == beto
    assert ("LOJA", sub["subcategoria"]) in _regras(workspace, cliente, AUTH)


def test_a_escrita_de_uma_pessoa_nao_sobe_a_versao_da_outra_e_cada_uma_tem_o_seu_mercado(cliente, workspace):
    ana = _versao(cliente, AUTH)   # she adopts the seeded rows before the second person has the module
    _dar_financas_ao_beto()
    beto = _versao(cliente, BETO)
    mercado = {"subcategoria": "Mercado", "categoria": "Alimentação", "tipo": "Essencial"}
    assert cliente.post("/api/financas/categorias", json=mercado, auth=BETO).status_code == 201
    assert (_versao(cliente, AUTH), _versao(cliente, BETO)) == (ana, beto + 1)
    cliente.post("/api/financas/categorias", json={**mercado, "subcategoria": "Pets"}, auth=AUTH)
    assert cliente.post("/api/financas/regras", json={"padrao": "SUPER", "subcategoria": "Mercado"}, auth=BETO).status_code == 201
    assert (_versao(cliente, BETO)) == beto + 2
    assert ("SUPER", "Mercado") not in _regras(workspace, cliente, AUTH)


def _fatos(workspace) -> pl.DataFrame:
    return pl.read_delta(str(workspace / "data" / "curated" / "fact_transaction"))


def test_a_leitura_traz_as_regras_e_os_tipos_da_pessoa_e_nao_as_da_outra(cliente, workspace):
    ana = cliente.get("/api/financas/edicoes", auth=AUTH).json()
    assert ana["regras"]
    assert set(ana["regras"][0]) == {"padrao", "subcategoria"}
    assert ana["tipos"] == list(edicao.TIPOS)
    assert all({"subcategoria", "categoria", "tipo"} <= set(c) for c in ana["categorias"])
    _dar_financas_ao_beto()
    sub = ana["categorias"][0]
    cliente.post("/api/financas/categorias", json={**sub, "subcategoria": "Pets"}, auth=BETO)
    cliente.post("/api/financas/regras", json={"padrao": "SO DO BETO", "subcategoria": "Pets"}, auth=BETO)
    beto = cliente.get("/api/financas/edicoes", auth=BETO).json()
    assert beto["regras"] == [{"padrao": "SO DO BETO", "subcategoria": "Pets"}]
    assert "SO DO BETO" not in [r["padrao"] for r in cliente.get("/api/financas/edicoes", auth=AUTH).json()["regras"]]


def test_uma_regra_nova_responde_o_efeito_sobre_as_transacoes_publicadas(cliente, workspace):
    casa = _fatos(workspace).filter(~pl.col("netting_applied").fill_null(False)
                                    & pl.col("description_normalized").str.to_uppercase().str.contains("LIVRARIA CULTURA", literal=True)).height
    assert casa > 0
    sub = cliente.get("/api/financas/edicoes", auth=AUTH).json()["categorias"][0]["subcategoria"]
    r = cliente.post("/api/financas/regras", json={"padrao": "LIVRARIA CULTURA", "subcategoria": sub}, auth=AUTH)
    assert r.status_code == 201
    efeito = r.json()["efeito"]
    assert efeito["casa"] == casa
    assert 0 <= efeito["barradas"] <= efeito["vence"] <= casa
    r = cliente.put("/api/financas/regras/LIVRARIA CULTURA", json={"padrao": "LIVRARIA CULT", "subcategoria": sub}, auth=AUTH)
    assert (r.json()["regra"]["padrao"], r.json()["efeito"]["casa"]) == ("LIVRARIA CULT", casa)


def test_sem_tabela_publicada_o_efeito_da_regra_e_nulo(cliente, workspace):
    sub = cliente.get("/api/financas/edicoes", auth=AUTH).json()["categorias"][0]["subcategoria"]
    shutil.rmtree(workspace / "data" / "curated" / "fact_transaction")
    r = cliente.post("/api/financas/regras", json={"padrao": "LOJA NOVA", "subcategoria": sub}, auth=AUTH)
    assert (r.status_code, r.json()["efeito"]) == (201, None)
