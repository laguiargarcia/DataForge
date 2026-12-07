"""``python -m ninho financas migrar-edicoes`` (df-8x0m.23.14.10.2): the finance edits go from the
workspace's data/edicao.db into the app database and, with ``--volta``, come back
(docs/architecture-v2/migration-order.md, "The data sub-step: the way back")."""
import shutil
import sqlite3
from contextlib import closing

import polars as pl
import pytest

from ninho import banco as banco_das_edicoes
from ninho.__main__ import main
from ninho.financas import leitura
from ninho.financas.regras import edicao
from tests.ninho.conftest import AUTH, rodar_job

TABELAS = ("apelidos_investimento", "categorias", "contas_donos", "correcoes", "explicacoes", "mapeamento", "versao")


@pytest.fixture
def arquivos(workspace, banco, monkeypatch):
    """The app database where the workspace's ``banco_app`` connection names it, as on prod: one
    file for NINHO_BANCO and for the pipeline. Gives (app database, data/edicao.db)."""
    do_app, antigo = banco_das_edicoes.arquivos(workspace)
    do_app.parent.mkdir()
    shutil.copyfile(banco, do_app)
    monkeypatch.setenv("NINHO_BANCO", str(do_app))
    monkeypatch.setenv("NINHO_WORKSPACE", str(workspace))
    return do_app, antigo


def _linhas(arquivo) -> dict[str, list]:
    """Every row of every edits table the file has."""
    with closing(sqlite3.connect(arquivo)) as conn:
        tem = {nome for (nome,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        return {t: sorted(conn.execute(f"SELECT * FROM {t}").fetchall()) for t in TABELAS if t in tem}  # noqa: S608 -- nomes fixos do teste


def _pessoas(arquivo) -> int:
    with closing(sqlite3.connect(arquivo)) as conn:
        return conn.execute("SELECT count(*) FROM pessoas").fetchone()[0]


def test_a_ida_copia_as_sete_tabelas_e_deixa_o_edicao_db_como_estava(arquivos, workspace, capsys):
    do_app, antigo = arquivos
    antes, bytes_antes = _linhas(antigo), antigo.read_bytes()
    assert set(antes) == set(TABELAS)
    assert antes["categorias"]

    assert main(["financas", "migrar-edicoes"]) == 0

    assert _linhas(do_app) == antes
    assert antigo.read_bytes() == bytes_antes
    assert _pessoas(do_app) == 2
    assert banco_das_edicoes.caminho(workspace).samefile(do_app)
    saida = capsys.readouterr().out
    assert f"categorias {len(antes['categorias'])}" in saida
    assert f"mapeamento {len(antes['mapeamento'])}" in saida
    assert not any(str(valor) in saida for (_, valor, *_resto) in antes["mapeamento"])   # counts, never a value


def test_um_segundo_uso_recusa_e_nao_poe_as_edicoes_de_antes_por_cima_das_novas(arquivos, cliente, capsys):
    do_app, _ = arquivos
    assert main(["financas", "migrar-edicoes"]) == 0
    assert cliente.get("/api/financas/edicoes", auth=AUTH).status_code == 200   # ana adopts the seed: an edit after the move
    depois = _linhas(do_app)

    assert main(["financas", "migrar-edicoes"]) == 1
    assert "já tem as edições" in capsys.readouterr().err
    assert _linhas(do_app) == depois


def test_a_ida_recusa_um_edicao_db_de_antes_das_pessoas(arquivos, capsys):
    do_app, antigo = arquivos
    antigo.unlink()
    with closing(sqlite3.connect(antigo)) as conn, conn:
        conn.execute("CREATE TABLE categorias (subcategoria TEXT PRIMARY KEY, categoria TEXT, tipo TEXT)")

    assert main(["financas", "migrar-edicoes"]) == 1
    assert "antes das pessoas" in capsys.readouterr().err
    assert _linhas(do_app) == {}


def test_o_comando_recusa_um_banco_do_app_que_nao_e_o_da_conexao_do_workspace(arquivos, banco, capsys):
    do_app, _ = arquivos

    assert main(["financas", "migrar-edicoes", "--banco", str(banco)]) == 1   # the people's file of the fixture, elsewhere
    assert "conexão banco_app" in capsys.readouterr().err
    assert _linhas(do_app) == _linhas(banco) == {}


def test_uma_copia_que_falha_no_meio_nao_deixa_tabela_nenhuma_no_banco_do_app(arquivos, monkeypatch):
    do_app, antigo = arquivos

    def falhar(*_):
        raise sqlite3.OperationalError("disco cheio")

    monkeypatch.setattr(edicao, "_copiar", falhar)
    assert main(["financas", "migrar-edicoes"]) == 1
    assert _linhas(do_app) == {}
    assert edicao.onde(do_app, antigo) == antigo


def test_a_volta_sem_edicoes_no_banco_do_app_recusa(arquivos, capsys):
    _, antigo = arquivos
    antes = antigo.read_bytes()

    assert main(["financas", "migrar-edicoes", "--volta"]) == 1
    assert "não tem as edições" in capsys.readouterr().err
    assert antigo.read_bytes() == antes


def test_a_volta_traz_a_edicao_feita_depois_da_mudanca_e_tira_as_tabelas_do_banco_do_app(arquivos, cliente, workspace):
    do_app, antigo = arquivos
    assert main(["financas", "migrar-edicoes"]) == 0
    classificada = workspace / "data" / "curated" / leitura.TABELA
    linha = pl.read_delta(str(classificada)).sort("id").row(0, named=True)
    nova = sorted(c["subcategoria"] for c in cliente.get("/api/financas/edicoes", auth=AUTH).json()["categorias"]
                  if c["subcategoria"] != linha["subcategoria"])[0]
    correcao = {"transacao_id": linha["id"], "subcategoria": nova}
    assert cliente.put("/api/financas/correcoes", json=correcao, auth=AUTH).status_code == 200
    no_app = _linhas(do_app)
    assert len(no_app["correcoes"]) == 1
    assert _linhas(antigo)["correcoes"] == []

    assert main(["financas", "migrar-edicoes", "--volta"]) == 0

    assert _linhas(antigo) == no_app
    assert _linhas(do_app) == {}
    assert _pessoas(do_app) == 2
    assert banco_das_edicoes.caminho(workspace) == antigo
    assert correcao in cliente.get("/api/financas/edicoes", auth=AUTH).json()["correcoes"]   # the server reads data/edicao.db again
    rodar_job(workspace.parents[1], "reclassificar")                                          # and so does the pipeline
    assert pl.read_delta(str(classificada)).filter(pl.col("id") == linha["id"])["subcategoria"][0] == nova
    assert main(["financas", "migrar-edicoes"]) == 0                                          # and the move can be done again
    assert _linhas(do_app) == no_app
