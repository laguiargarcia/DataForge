"""The people of ninho (df-8x0m.23.6.1, df-szrn9): the table ``pessoas``, with no password, and the
command ``python -m ninho pessoas``. People are invented."""
import sqlite3
import subprocess
import sys
import unicodedata

import pytest

from ninho import __main__ as comando
from ninho.servidor import banco, pessoas, sessoes


@pytest.fixture
def arquivo(tmp_path):
    return tmp_path / "ninho.db"


@pytest.fixture
def conn(arquivo):
    with banco.aberto(arquivo) as c:
        yield c


def test_criar_guarda_a_pessoa(conn):
    ana = pessoas.criar(conn, "  ana ", ["lista"])
    assert ana["nome"] == "ana"
    assert ana["modulos"] == ["lista"]
    assert set(ana) == {"id", "nome", "modulos", "criada_em", "admin"}
    assert pessoas.achar(conn, " ANA ") == ana
    assert pessoas.achar(conn, "beto") is None


@pytest.mark.parametrize("repetido", ["ana", "ANA", " Ana "])
def test_nome_repetido_e_recusado_sem_diferenciar_maiusculas(conn, repetido):
    pessoas.criar(conn, "ana", [])
    with pytest.raises(pessoas.Repetido):
        pessoas.criar(conn, repetido, [])
    assert len(pessoas.listar(conn)) == 1


def test_nome_repetido_com_acento_e_recusado(conn):
    pessoas.criar(conn, "élis", [])
    with pytest.raises(pessoas.Repetido):
        pessoas.criar(conn, "ÉLIS", [])


def test_mesmo_nome_em_nfc_e_nfd_e_uma_pessoa_so(conn):
    nfc, nfd = unicodedata.normalize("NFC", "élis"), unicodedata.normalize("NFD", "élis")
    assert nfc != nfd
    assert pessoas.criar(conn, nfd, [])["nome"] == nfc
    with pytest.raises(pessoas.Repetido):
        pessoas.criar(conn, nfc, [])
    assert pessoas.achar(conn, nfc)["nome"] == nfc
    assert pessoas.achar(conn, nfd)["nome"] == nfc


@pytest.mark.parametrize("nome", ["", "   ", "x" * (pessoas.LIMITE_NOME + 1), "a\tb", "a\nb", "a\x00b", "a\x1bb",
                                  "a\u2028b", "a\u200bb"])
def test_nome_invalido_e_recusado(conn, nome):
    with pytest.raises(pessoas.Invalido):
        pessoas.criar(conn, nome, [])
    assert pessoas.listar(conn) == []


def test_achar_num_banco_novo_nao_quebra(conn):
    assert pessoas.achar(conn, "ana") is None


def test_abrir_sessao_pelo_nome_em_qualquer_grafia_e_de_ninguem_nao_abre(conn):
    ana = pessoas.criar(conn, "ana", [])
    token = pessoas.abrir_sessao(conn, " ANA ")
    assert sessoes.usar(conn, token) == (ana["id"], False)
    assert pessoas.abrir_sessao(conn, "beto") is None
    assert pessoas.abrir_sessao(conn, "") is None
    assert conn.execute("SELECT count(*) FROM sessoes").fetchone() == (1,)
    assert not conn.in_transaction


def test_renomear_troca_o_nome_e_guarda_o_resto_e_as_sessoes(conn):
    ana = pessoas.criar(conn, "ana", ["financas", "lista"])
    pessoas.definir_admin(conn, "ana", True)
    token = pessoas.abrir_sessao(conn, "ana")
    nova = pessoas.renomear(conn, ana["id"], "  Ana Clara ")
    assert nova == {**ana, "nome": "Ana Clara", "admin": True}
    assert pessoas.achar(conn, "ana") is None
    assert pessoas.achar(conn, "ANA CLARA")["id"] == ana["id"]
    assert sessoes.usar(conn, token)[0] == ana["id"]


def test_renomear_aceita_trocar_so_a_caixa_do_proprio_nome(conn):
    ana = pessoas.criar(conn, "ana", [])
    assert pessoas.renomear(conn, ana["id"], "Ana")["nome"] == "Ana"
    assert pessoas.renomear(conn, ana["id"], "Ana")["nome"] == "Ana"   # the same name again changes nothing


# The accented ones are what SQLite's NOCASE lets through: only the check in Python refuses them.
@pytest.mark.parametrize("repetido", ["élis", "ÉLIS", " Élis ", unicodedata.normalize("NFD", "élis"),
                                      unicodedata.normalize("NFD", "ÉLIS")])
def test_renomear_para_o_nome_de_outra_pessoa_e_recusado(conn, repetido):
    ana = pessoas.criar(conn, "ana", [])
    pessoas.criar(conn, "élis", [])
    with pytest.raises(pessoas.Repetido):
        pessoas.renomear(conn, ana["id"], repetido)
    assert pessoas.por_id(conn, ana["id"])["nome"] == "ana"


def test_renomear_aceita_trocar_so_a_caixa_de_um_nome_com_acento(conn):
    elis = pessoas.criar(conn, "élis", [])
    assert pessoas.renomear(conn, elis["id"], "Élis")["nome"] == "Élis"
    assert pessoas.renomear(conn, elis["id"], unicodedata.normalize("NFD", "ÉLIS"))["nome"] == "ÉLIS"
    assert [p["nome"] for p in pessoas.listar(conn)] == ["ÉLIS"]


@pytest.mark.parametrize("nome", ["", "   ", "a" * 51, "ana\tclara", "ana\nclara"])
def test_renomear_para_um_nome_invalido_e_recusado(conn, nome):
    ana = pessoas.criar(conn, "ana", [])
    with pytest.raises(pessoas.Invalido):
        pessoas.renomear(conn, ana["id"], nome)
    assert pessoas.por_id(conn, ana["id"])["nome"] == "ana"


def test_renomear_quem_nao_existe(conn):
    with pytest.raises(pessoas.Ausente):
        pessoas.renomear(conn, "id-de-ninguem", "caio")


def test_definir_modulos_substitui_em_ordem_e_sem_repetir(conn):
    pessoas.criar(conn, "ana", ["financas"])
    assert pessoas.definir_modulos(conn, "ana", ["lista", " financas", "lista", ""])["modulos"] == ["financas", "lista"]
    assert pessoas.definir_modulos(conn, "ana", [])["modulos"] == []
    assert pessoas.listar(conn)[0]["modulos"] == []


def test_modulo_desconhecido_e_recusado(conn):
    pessoas.criar(conn, "ana", ["lista"])
    with pytest.raises(pessoas.Invalido, match="inexistente"):
        pessoas.definir_modulos(conn, "ana", ["lista", "inexistente"])
    with pytest.raises(pessoas.Invalido):
        pessoas.criar(conn, "beto", ["inexistente"])
    assert [p["nome"] for p in pessoas.listar(conn)] == ["ana"]
    assert pessoas.listar(conn)[0]["modulos"] == ["lista"]


def test_modulo_gravado_que_saiu_do_codigo_nao_e_de_ninguem(conn):
    """A database from when ninho had the agenda (df-8j22x.2): the module is still written on the person,
    who keeps the ones the code knows."""
    pessoas.criar(conn, "ana", ["lista"])
    conn.execute("UPDATE pessoas SET modulos = 'lista,agenda' WHERE nome = 'ana'")
    assert pessoas.achar(conn, "ana")["modulos"] == ["lista"]
    assert pessoas.listar(conn)[0]["modulos"] == ["lista"]
    assert pessoas.definir_modulos(conn, "ana", ["financas"])["modulos"] == ["financas"]


def test_definir_modulos_de_inexistente(conn):
    with pytest.raises(pessoas.Ausente):
        pessoas.definir_modulos(conn, "beto", ["lista"])


def test_listar_em_ordem_de_criacao(conn):
    assert pessoas.listar(conn) == []
    pessoas.criar(conn, "beto", ["financas", "lista"])
    pessoas.criar(conn, "ana", ["lista"])
    todas = pessoas.listar(conn)
    assert [p["nome"] for p in todas] == ["beto", "ana"]
    assert all(set(p) == {"id", "nome", "modulos", "criada_em", "admin"} for p in todas)


def test_ninguem_nasce_admin_e_a_marca_se_da_e_se_tira(conn):
    pessoas.criar(conn, "ana", ["financas"])
    pessoas.criar(conn, "beto", ["lista"])
    assert [p["admin"] for p in pessoas.listar(conn)] == [False, False]
    assert pessoas.definir_admin(conn, "ANA", True)["admin"] is True
    assert {p["nome"]: p["admin"] for p in pessoas.listar(conn)} == {"ana": True, "beto": False}
    assert pessoas.achar(conn, "ana")["admin"] is True
    assert pessoas.por_id(conn, pessoas.achar(conn, "ana")["id"])["admin"] is True
    assert pessoas.definir_admin(conn, "ana", False)["admin"] is False
    with pytest.raises(pessoas.Ausente):
        pessoas.definir_admin(conn, "ninguem", True)


# The table as it was while there was a password, before and after the admin mark.
_COM_SENHA = ("CREATE TABLE pessoas (id TEXT PRIMARY KEY, nome TEXT NOT NULL UNIQUE COLLATE NOCASE, "
              "senha_hash TEXT NOT NULL, modulos TEXT NOT NULL DEFAULT '', criada_em TEXT NOT NULL{admin})")
_COM_ADMIN = ", admin INTEGER NOT NULL DEFAULT 0"
_ANA_ANTIGA = {"id": "p1", "nome": "ana", "modulos": ["financas"], "criada_em": "2026-01-01T00:00:00+00:00"}


def test_banco_de_antes_da_marca_de_admin_ganha_a_coluna_e_guarda_as_pessoas(arquivo):
    with banco.aberto(arquivo) as antigo:
        antigo.execute(_COM_SENHA.format(admin=""))
        antigo.execute("INSERT INTO pessoas VALUES ('p1', 'ana', 'um-hash-antigo', 'financas', '2026-01-01T00:00:00+00:00')")
        antigo.commit()
    with banco.aberto(arquivo) as conn:
        assert pessoas.achar(conn, "ana") == _ANA_ANTIGA | {"admin": False}
        assert pessoas.definir_admin(conn, "ana", True) == _ANA_ANTIGA | {"admin": True}


def test_banco_de_quando_havia_senha_perde_a_coluna_e_guarda_as_pessoas_e_as_sessoes(arquivo):
    """Prod's database on the first request after the deploy (df-szrn9): the hashes go; the people,
    their modules, the admin mark and the open sessions stay."""
    with banco.aberto(arquivo) as antigo:
        antigo.execute(_COM_SENHA.format(admin=_COM_ADMIN))
        antigo.execute("INSERT INTO pessoas VALUES ('p1', 'ana', 'um-hash-antigo', 'financas', '2026-01-01T00:00:00+00:00', 1)")
        antigo.execute("INSERT INTO pessoas VALUES ('p2', 'beto', 'outro-hash-antigo', '', '2026-01-02T00:00:00+00:00', 0)")
        sessoes.tabela(antigo)
        token = sessoes.abrir(antigo, "p1")
        antigo.commit()
    with banco.aberto(arquivo) as conn:
        assert pessoas.listar(conn) == [
            _ANA_ANTIGA | {"admin": True},
            {"id": "p2", "nome": "beto", "modulos": [], "criada_em": "2026-01-02T00:00:00+00:00", "admin": False}]
        assert [coluna[1] for coluna in conn.execute("PRAGMA table_info(pessoas)")] == ["id", "nome", "modulos", "criada_em", "admin"]
        assert sessoes.usar(conn, token) == ("p1", False)
        assert pessoas.criar(conn, "caio", ["lista"])["modulos"] == ["lista"]
        with pytest.raises(pessoas.Repetido):
            pessoas.criar(conn, "ANA", [])


def test_a_coluna_da_senha_apagada_por_outro_pedido_no_meio_nao_e_erro(arquivo, monkeypatch):
    """Two requests open the old database at once: the one that loses the race finds the column gone."""
    with banco.aberto(arquivo) as antigo:
        antigo.execute(_COM_SENHA.format(admin=_COM_ADMIN))
        antigo.commit()
    with banco.aberto(arquivo) as conn, banco.aberto(arquivo) as outro:
        original = pessoas._colunas
        vistas = []

        def colunas(c):
            achadas = original(c)
            if not vistas:
                outro.execute(pessoas._SEM_SENHA)   # the other request drops it right after this one looked
            vistas.append(achadas)
            return achadas

        monkeypatch.setattr(pessoas, "_colunas", colunas)
        assert pessoas.listar(conn) == []
        assert "senha_hash" in vistas[0]
        assert "senha_hash" not in vistas[1]


def test_a_pessoa_sobrevive_a_reabrir_o_banco(conn, arquivo):
    pessoas.criar(conn, "ana", ["lista"])
    with banco.aberto(arquivo) as outra:
        assert pessoas.achar(outra, "ana")["nome"] == "ana"


def test_a_tabela_tem_nome_unico_no_banco(conn):
    """A second writer that skips the rules still cannot repeat a name in ASCII case."""
    pessoas.criar(conn, "ana", [])
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO pessoas (id, nome, criada_em) VALUES ('x', 'ANA', 't')")


def test_criar_confere_o_nome_dentro_da_transacao_de_escrita(conn, arquivo, monkeypatch):
    """The name is checked after BEGIN IMMEDIATE: another writer that slips in between the caller's
    own check and the insert is seen, never a second row."""
    pessoas.listar(conn)   # the table exists
    original = pessoas._achar
    vistos = []

    def achar(c, nome):
        vistos.append(c.in_transaction)
        return original(c, nome)

    monkeypatch.setattr(pessoas, "_achar", achar)
    pessoas.criar(conn, "ana", [])
    assert vistos[0] is True
    with banco.aberto(arquivo) as outro:
        outro.execute("INSERT INTO pessoas (id, nome, criada_em) VALUES ('x', 'Élis', 't')")
        outro.commit()
    with pytest.raises(pessoas.Repetido):
        pessoas.criar(conn, "élis", [])
    assert len(pessoas.listar(conn)) == 2


def test_integrity_error_no_insert_vira_repetido(conn, monkeypatch):
    """When the check misses a name the UNIQUE column catches (ASCII case), the error is Repetido."""
    pessoas.criar(conn, "ana", [])
    monkeypatch.setattr(pessoas, "_achar", lambda c, nome: None)
    with pytest.raises(pessoas.Repetido):
        pessoas.criar(conn, "ANA", [])
    assert not conn.in_transaction


# The command, end to end.

def _rodar(*args):
    return comando.main(["pessoas", *args])


def test_comando_admin_da_e_tira_a_marca_e_o_listar_mostra(arquivo, capsys):
    with banco.aberto(arquivo) as conn:
        pessoas.criar(conn, "ana", ["financas"])
    assert _rodar("admin", "ana", "--banco", str(arquivo)) == 0
    assert capsys.readouterr().out.startswith("admin dado: ana\tfinancas\tadmin\t")
    assert _rodar("listar", "--banco", str(arquivo)) == 0
    assert capsys.readouterr().out.startswith("ana\tfinancas\tadmin\t")
    assert _rodar("admin", "ana", "--tirar", "--banco", str(arquivo)) == 0
    assert capsys.readouterr().out.startswith("admin tirado: ana\tfinancas\t2")
    assert _rodar("admin", "ninguem", "--banco", str(arquivo)) == 1
    assert "ninguém com o nome ninguem" in capsys.readouterr().err


def test_comando_criar_modulos_e_listar_sem_pedir_nada(arquivo, monkeypatch, capsys):
    monkeypatch.setattr(comando.sys, "stdin", None)   # nothing is asked: no terminal is needed
    assert _rodar("criar", "ana", "--modulos", "financas,lista", "--banco", str(arquivo)) == 0
    assert capsys.readouterr().out.startswith("criada: ana\tfinancas,lista\t")
    assert _rodar("modulos", "ANA", "lista", "--banco", str(arquivo)) == 0
    capsys.readouterr()
    assert _rodar("listar", "--banco", str(arquivo)) == 0
    assert capsys.readouterr().out.startswith("ana\tlista\t")


def test_comando_le_ninho_banco_do_ambiente(arquivo, monkeypatch, capsys):
    monkeypatch.setenv("NINHO_BANCO", str(arquivo))
    assert _rodar("criar", "beto") == 0
    capsys.readouterr()
    assert _rodar("listar") == 0
    assert capsys.readouterr().out.startswith("beto\t(nenhum módulo)\t")


def test_comando_banco_vence_ninho_banco(arquivo, tmp_path, monkeypatch):
    outro = tmp_path / "outro.db"
    monkeypatch.setenv("NINHO_BANCO", str(outro))
    assert _rodar("criar", "ana", "--banco", str(arquivo)) == 0
    assert not outro.exists()
    with banco.aberto(arquivo) as conn:
        assert [p["nome"] for p in pessoas.listar(conn)] == ["ana"]


def test_comando_nome_repetido_falha(arquivo, capsys):
    with banco.aberto(arquivo) as conn:
        pessoas.criar(conn, "ana", [])
    assert _rodar("criar", "Ana", "--banco", str(arquivo)) == 1
    assert "já existe" in capsys.readouterr().err


@pytest.mark.parametrize("nome", ["", "x" * (pessoas.LIMITE_NOME + 1), "a\tb"])
def test_comando_nome_invalido_falha(arquivo, capsys, nome):
    assert _rodar("criar", nome, "--banco", str(arquivo)) == 1
    assert capsys.readouterr().err.startswith("erro: o nome")
    with banco.aberto(arquivo) as conn:
        assert pessoas.listar(conn) == []


def test_comando_modulo_desconhecido_falha(arquivo, capsys):
    assert _rodar("criar", "ana", "--modulos", "inexistente", "--banco", str(arquivo)) == 1
    assert "módulo desconhecido: inexistente" in capsys.readouterr().err
    with banco.aberto(arquivo) as conn:
        assert pessoas.listar(conn) == []


@pytest.mark.parametrize("palavra", ["nenhum", "Nenhum", ""])
def test_comando_modulos_nenhum_deixa_sem_modulos(arquivo, palavra):
    assert _rodar("criar", "ana", "--modulos", palavra or "lista", "--banco", str(arquivo)) == 0
    assert _rodar("modulos", "ana", palavra, "--banco", str(arquivo)) == 0
    with banco.aberto(arquivo) as conn:
        assert pessoas.listar(conn)[0]["modulos"] == []


def test_comando_sem_banco_falha_e_nao_cria_pasta(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("NINHO_BANCO", raising=False)
    assert _rodar("listar") == 1
    assert "NINHO_BANCO" in capsys.readouterr().err
    assert _rodar("listar", "--banco", str(tmp_path / "nao-existe" / "ninho.db")) == 1
    assert not (tmp_path / "nao-existe").exists()


def test_comando_banco_invalido_da_erro_em_portugues(tmp_path, capsys):
    """--banco naming a folder: sqlite cannot open it; the command says so and exits 1."""
    assert _rodar("listar", "--banco", str(tmp_path)) == 1
    assert capsys.readouterr().err.startswith("erro: não deu para usar o banco do app")


def test_comando_sem_acao_e_erro_de_uso():
    with pytest.raises(SystemExit) as saida:
        comando.main(["pessoas"])
    assert saida.value.code != 0


def _processo(*args):
    return subprocess.run([sys.executable, "-m", "ninho", "pessoas", *args],
                          capture_output=True, text=True, encoding="utf-8", timeout=60, check=False)


def test_python_m_ninho_roda_como_processo(arquivo):
    r = _processo("criar", "ana", "--modulos", "lista", "--banco", str(arquivo))
    assert r.returncode == 0, r.stderr
    r = _processo("listar", "--banco", str(arquivo))
    assert r.returncode == 0, r.stderr
    assert r.stdout.startswith("ana\tlista\t")


def test_processo_banco_invalido_falha_sem_traceback(tmp_path):
    r = _processo("listar", "--banco", str(tmp_path))
    assert r.returncode == 1
    assert "Traceback" not in r.stderr
    assert r.stderr.startswith("erro: não deu para usar o banco do app")
