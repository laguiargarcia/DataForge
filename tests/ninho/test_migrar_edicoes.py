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
    with closing(sqlite3.connect(do_app)) as conn, conn:   # what else lives in the app database
        conn.execute("CREATE TABLE lista_itens (texto TEXT)")
        conn.execute("CREATE TABLE desejos_itens (texto TEXT, preco REAL)")
        conn.execute("INSERT INTO lista_itens VALUES ('leite')")
        conn.execute("INSERT INTO desejos_itens VALUES ('bicicleta', 1234.5)")
    with closing(sqlite3.connect(antigo)) as conn, conn:   # every table with rows, two people, awkward REALs and a NULL
        conn.executemany("INSERT INTO versao VALUES (?, ?, ?)", [("p-um", 3, "2026-11-01T10:00:00Z"), ("p-dois", 7, None)])
        conn.executemany("INSERT INTO correcoes VALUES (?, ?, ?)", [("p-um", "t-1", "mercado"), ("p-dois", "t-1", "lazer")])
        conn.executemany("INSERT INTO explicacoes VALUES (?, ?, ?, ?, ?)",
                         [("p-um", "c-1", "2026-10-31T00:00:00Z", 0.1 + 0.2, "ajuste"), ("p-dois", "c-2", "2026-10-31T00:00:00Z", -1234.56, "taxa"),
                          ("p-dois", "c-3", "2026-10-31T00:00:00Z", 5, "inteiro")])
        conn.execute("INSERT INTO apelidos_investimento VALUES ('p-um', 'h-1', 'reserva')")
    monkeypatch.setenv("NINHO_BANCO", str(do_app))
    monkeypatch.setenv("NINHO_WORKSPACE", str(workspace))
    return do_app, antigo


def _linhas(arquivo) -> dict[str, list]:
    """Every row of every edits table the file has."""
    with closing(sqlite3.connect(arquivo)) as conn:
        tem = {nome for (nome,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        return {t: sorted(conn.execute(f"SELECT * FROM {t}").fetchall()) for t in TABELAS if t in tem}  # noqa: S608 -- nomes fixos do teste


def _resto(arquivo) -> dict[str, list]:
    """Every row of every other table of the app database: people, list, wishes."""
    with closing(sqlite3.connect(arquivo)) as conn:
        outras = sorted(nome for (nome,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'") if nome not in TABELAS)
        return {t: sorted(conn.execute(f"SELECT * FROM {t}").fetchall(), key=repr) for t in outras}  # noqa: S608 -- nomes lidos do próprio banco de teste


def test_a_ida_copia_as_sete_tabelas_e_deixa_o_edicao_db_como_estava(arquivos, workspace, capsys):
    do_app, antigo = arquivos
    antes, bytes_antes, resto = _linhas(antigo), antigo.read_bytes(), _resto(do_app)
    assert all(antes[tabela] for tabela in TABELAS)
    assert len(antes["versao"]) == 2
    assert {"lista_itens", "desejos_itens", "pessoas"} <= set(resto)

    assert main(["financas", "migrar-edicoes"]) == 0

    assert _linhas(do_app) == antes
    with closing(sqlite3.connect(do_app)) as conn:
        assert sorted(conn.execute("SELECT typeof(diferenca), diferenca FROM explicacoes")) == [
            ("real", -1234.56), ("real", 0.1 + 0.2), ("real", 5.0)]
    assert antigo.read_bytes() == bytes_antes
    assert _resto(do_app) == resto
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


def _falhar_depois_de_copiar(monkeypatch):
    copiar = edicao._copiar

    def falhar(*args):
        copiar(*args)
        raise sqlite3.OperationalError("disco cheio")

    monkeypatch.setattr(edicao, "_copiar", falhar)


def test_uma_ida_que_falha_depois_de_copiar_nao_deixa_tabela_nenhuma_no_banco_do_app(arquivos, monkeypatch, capsys):
    do_app, antigo = arquivos
    _falhar_depois_de_copiar(monkeypatch)

    assert main(["financas", "migrar-edicoes"]) == 1
    assert "um dos dois bancos" in capsys.readouterr().err
    assert _linhas(do_app) == {}
    assert edicao.onde(do_app, antigo) == antigo


def test_uma_volta_que_falha_depois_de_copiar_deixa_os_dois_arquivos_como_estavam(arquivos, monkeypatch):
    do_app, antigo = arquivos
    assert main(["financas", "migrar-edicoes"]) == 0
    with closing(sqlite3.connect(do_app)) as conn, conn:   # an edit after the move
        conn.execute("UPDATE versao SET numero = numero + 1 WHERE pessoa = 'p-um'")
        conn.execute("DELETE FROM correcoes WHERE pessoa = 'p-um'")
    no_app, no_antigo, resto = _linhas(do_app), _linhas(antigo), _resto(do_app)
    _falhar_depois_de_copiar(monkeypatch)

    assert main(["financas", "migrar-edicoes", "--volta"]) == 1
    assert (_linhas(do_app), _linhas(antigo), _resto(do_app)) == (no_app, no_antigo, resto)
    assert edicao.onde(do_app, antigo) == do_app


def test_um_edicao_db_de_antes_de_uma_tabela_existir_vai_e_volta_com_ela_vazia(arquivos):
    do_app, antigo = arquivos
    with closing(sqlite3.connect(antigo)) as conn, conn:
        conn.execute("DROP TABLE apelidos_investimento")
    antes = _linhas(antigo) | {"apelidos_investimento": []}

    assert main(["financas", "migrar-edicoes"]) == 0
    assert _linhas(do_app) == antes
    assert main(["financas", "migrar-edicoes", "--volta"]) == 0
    assert _linhas(antigo) == antes


def test_a_volta_recusa_um_banco_do_app_sem_as_sete_tabelas_e_nao_esvazia_o_edicao_db(arquivos, capsys):
    """What a second --volta finds when it runs right after another one took the tables away; a table
    that is missing there must never be read as "no rows"."""
    do_app, antigo = arquivos
    antes = _linhas(antigo)
    with closing(sqlite3.connect(do_app)) as conn, conn:
        conn.execute("CREATE TABLE versao (pessoa TEXT PRIMARY KEY NOT NULL, numero INTEGER NOT NULL, editado_em TEXT)")

    assert main(["financas", "migrar-edicoes", "--volta"]) == 1
    assert "não tem as edições" in capsys.readouterr().err
    assert _linhas(antigo) == antes


def test_a_volta_recusa_tabelas_recriadas_vazias_no_banco_do_app_depois_de_uma_volta(arquivos, capsys):
    """A server request that asked where the edits are just before a --volta opens the app database
    afterwards and creates the tables again, empty: they are not the ones the forward took there."""
    do_app, antigo = arquivos
    assert main(["financas", "migrar-edicoes"]) == 0
    assert main(["financas", "migrar-edicoes", "--volta"]) == 0
    antes = _linhas(antigo)
    edicao.abrir(do_app).close()
    assert edicao.onde(do_app, antigo) == do_app

    assert main(["financas", "migrar-edicoes", "--volta"]) == 1
    assert "mais novas" in capsys.readouterr().err
    assert _linhas(antigo) == antes


@pytest.mark.parametrize("volta", [[], ["--volta"]])
def test_com_um_banco_em_wal_o_comando_recusa(arquivos, capsys, volta):
    """One transaction over two files is all-or-nothing only when neither is in WAL mode."""
    do_app, antigo = arquivos
    if volta:
        assert main(["financas", "migrar-edicoes"]) == 0
    with closing(sqlite3.connect(do_app)) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
    no_app, no_antigo = _linhas(do_app), _linhas(antigo)

    assert main(["financas", "migrar-edicoes", *volta]) == 1
    assert "WAL" in capsys.readouterr().err
    assert (_linhas(do_app), _linhas(antigo)) == (no_app, no_antigo)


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
    no_app, resto = _linhas(do_app), _resto(do_app)
    assert len(no_app["correcoes"]) == len(_linhas(antigo)["correcoes"]) + 1

    assert main(["financas", "migrar-edicoes", "--volta"]) == 0

    assert _linhas(antigo) == no_app
    assert _linhas(do_app) == {}
    assert _resto(do_app) == resto
    assert banco_das_edicoes.caminho(workspace) == antigo
    assert correcao in cliente.get("/api/financas/edicoes", auth=AUTH).json()["correcoes"]   # the server reads data/edicao.db again
    rodar_job(workspace.parents[1], "reclassificar")                                          # and so does the pipeline
    assert pl.read_delta(str(classificada)).filter(pl.col("id") == linha["id"])["subcategoria"][0] == nova
    assert main(["financas", "migrar-edicoes"]) == 0                                          # and the move can be done again
    assert _linhas(do_app) == no_app
