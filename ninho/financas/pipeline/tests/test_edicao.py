"""Banco das tabelas editáveis (df-cns etapa 1, Task 1): categorias + mapeamento em SQLite; correções
e versão (df-cns.8.1)."""
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import polars as pl
import pytest

from ninho.financas.regras.edicao import (
    DONO_PROVISORIO,
    SCHEMA_DECISOES,
    Recusa,
    VariasPessoas,
    abrir,
    abrir_leitura,
    apagar_apelido,
    carga_inicial,
    dono_ou_provisorio,
    dono_unico,
    exigir_categorias,
    excluir_categoria,
    excluir_correcao,
    excluir_decisao,
    excluir_regra,
    ler_apelidos,
    ler_correcoes,
    ler_decisoes,
    ler_dicionario,
    ler_donos,
    ler_explicacoes,
    ler_mapeamento,
    ler_versao,
    ler_versoes,
    leitura_consistente,
    marcar_dono,
    marcar_sem_dono,
    retrato,
    salvar_apelido,
    salvar_categoria,
    salvar_correcao,
    salvar_decisao,
    salvar_explicacao,
    salvar_regra,
    semear_donos,
)

DIC = pl.DataFrame({"subcategoria": ["Groceries", "Salario"],
                    "categoria": ["Alimentação", "Salário"],
                    "Tipo": ["Essencial", "Salário"]})
RULES = pl.DataFrame({"padrao": ["viacao ficticia"], "subcategoria": ["Onibus"]})
ANA, BETO = "p-ana", "p-beto"


@pytest.fixture
def aberto(tmp_path):
    """abrir() no e.db do teste; cada conexão que o teste abriu é fechada quando ele termina."""
    conexoes = []

    def _abrir():
        conexoes.append(abrir(tmp_path / "e.db"))
        return conexoes[-1]

    yield _abrir
    for conexao in conexoes:
        conexao.close()


def test_abrir_cria_esquema(aberto):
    aberto().close()
    conn = aberto()
    dic = ler_dicionario(conn, ANA)
    assert dic.height == 0
    assert dic.columns == ["subcategoria", "categoria", "Tipo"]


def test_carga_inicial_insere(aberto):
    conn = aberto()
    assert carga_inicial(conn, ANA, DIC, RULES) == (2, 1)
    dic, rules = ler_dicionario(conn, ANA), ler_mapeamento(conn, ANA)
    assert dic.sort("subcategoria").equals(DIC.sort("subcategoria"))
    assert rules.equals(RULES)


def test_carga_inicial_nao_sobrescreve(aberto):
    conn = aberto()
    carga_inicial(conn, ANA, DIC, RULES)
    with conn:
        conn.execute("UPDATE financas_categorias SET categoria = 'Editada' WHERE subcategoria = 'Groceries'")
    assert carga_inicial(conn, ANA, DIC, RULES) == (0, 0)
    dic = ler_dicionario(conn, ANA)
    assert dic.filter(pl.col("subcategoria") == "Groceries")["categoria"].item() == "Editada"


def test_exigir_categorias_falha_sem_carga_e_basta_alguem_ter_categorias(aberto):
    """Sem nenhuma categoria a carga não rodou; a lista de uma pessoa nova começa vazia (df-8x0m.23.6.8)."""
    conn = aberto()
    with pytest.raises(RuntimeError, match="carga_inicial_edicao"):
        exigir_categorias(conn)
    carga_inicial(conn, BETO, DIC, RULES)
    exigir_categorias(conn)
    assert ler_dicionario(conn, ANA).is_empty()


def test_subcategoria_duplicada_rejeitada(aberto):
    conn = aberto()
    dup = pl.concat([DIC, DIC.head(1)])
    with pytest.raises(sqlite3.IntegrityError):
        carga_inicial(conn, ANA, dup, RULES)
    assert ler_dicionario(conn, ANA).height == 0


def test_chaves_nao_aceitam_nulo(aberto):
    conn = aberto()
    sem_sub = pl.DataFrame({"subcategoria": [None], "categoria": ["X"], "Tipo": ["Essencial"]},
                           schema={"subcategoria": pl.String, "categoria": pl.String, "Tipo": pl.String})
    with pytest.raises(sqlite3.IntegrityError):
        carga_inicial(conn, ANA, sem_sub, RULES)
    sem_padrao = pl.DataFrame({"padrao": [None], "subcategoria": ["Onibus"]},
                              schema={"padrao": pl.String, "subcategoria": pl.String})
    with pytest.raises(sqlite3.IntegrityError):
        carga_inicial(conn, ANA, DIC, sem_padrao)


def test_correcoes_e_versao_vazias_num_banco_novo(aberto):
    conn = aberto()
    assert ler_correcoes(conn, ANA).columns == ["transacao_id", "subcategoria"]
    assert ler_correcoes(conn, ANA).height == 0
    assert ler_versao(conn, ANA) == 0


ANTIGO = """
CREATE TABLE financas_categorias (subcategoria TEXT PRIMARY KEY NOT NULL, categoria TEXT, tipo TEXT);
CREATE TABLE financas_mapeamento (padrao TEXT PRIMARY KEY NOT NULL, subcategoria TEXT NOT NULL);
CREATE TABLE financas_correcoes (transacao_id TEXT PRIMARY KEY NOT NULL, subcategoria TEXT NOT NULL);
CREATE TABLE financas_explicacoes (conta TEXT NOT NULL, ate TEXT NOT NULL, diferenca REAL NOT NULL, motivo TEXT NOT NULL,
                          PRIMARY KEY (conta, ate));
CREATE TABLE financas_versao (id INTEGER PRIMARY KEY CHECK (id = 1), numero INTEGER NOT NULL, editado_em TEXT);
INSERT INTO financas_categorias VALUES ('Groceries', 'Alimentação', 'Essencial'), ('Salario', 'Salário', 'Salário');
INSERT INTO financas_mapeamento VALUES ('viacao ficticia', 'Groceries');
INSERT INTO financas_correcoes VALUES ('tx1', 'Salario');
INSERT INTO financas_explicacoes VALUES ('conta-ficticia', '2026-05-28T19:00:00+00:00', 9.93, 'seguro');
INSERT INTO financas_versao VALUES (1, 7, '2026-11-20T12:00:00Z');
"""


@pytest.fixture
def antigo(tmp_path):
    """Um edicao.db no esquema de antes das pessoas, com uma linha de cada tabela (duas categorias)."""
    caminho = tmp_path / "e.db"
    conn = sqlite3.connect(caminho)
    conn.executescript(ANTIGO)
    conn.close()
    return caminho


def _tudo(conn, pessoa):
    return (ler_dicionario(conn, pessoa).rows(), ler_mapeamento(conn, pessoa).rows(),
            ler_correcoes(conn, pessoa).rows(), ler_explicacoes(conn, pessoa).rows(), ler_versao(conn, pessoa))


def test_um_banco_antigo_migra_com_todas_as_linhas_para_a_unica_pessoa_com_financas(antigo):
    conn = abrir(antigo, [ANA])
    assert _tudo(conn, ANA) == (
        [("Groceries", "Alimentação", "Essencial"), ("Salario", "Salário", "Salário")],
        [("viacao ficticia", "Groceries")], [("tx1", "Salario")],
        [("conta-ficticia", "2026-05-28T19:00:00+00:00", 9.93, "seguro")], 7)
    assert _tudo(conn, BETO) == ([], [], [], [], 0)
    assert dono_unico(conn) == ANA
    assert not [t for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE name LIKE '%antiga'")]
    conn.close()


def test_com_mais_de_uma_pessoa_com_financas_a_migracao_recusa_e_nada_muda(antigo):
    antes = antigo.read_bytes()
    with pytest.raises(Recusa, match="2 pessoas com o módulo finanças"):
        abrir(antigo, [ANA, BETO])
    with pytest.raises(Recusa, match="0 pessoas"):
        abrir(antigo, [])
    assert antigo.read_bytes() == antes


def test_uma_migracao_que_falha_no_meio_nao_deixa_nada_pela_metade(antigo):
    conn = sqlite3.connect(antigo)
    conn.execute("DROP TABLE financas_explicacoes")
    conn.execute("CREATE TABLE financas_explicacoes (conta TEXT, ate TEXT, diferenca REAL, motivo TEXT)")
    conn.execute("INSERT INTO financas_explicacoes VALUES ('c', 'a', NULL, 'm')")   # o esquema novo não aceita nulo
    conn.commit()
    conn.close()
    with pytest.raises(sqlite3.IntegrityError):
        abrir(antigo, [ANA])
    conn = sqlite3.connect(antigo)
    assert [c[1] for c in conn.execute("PRAGMA table_info(financas_categorias)")] == ["subcategoria", "categoria", "tipo"]
    assert conn.execute("SELECT COUNT(*) FROM financas_categorias").fetchone()[0] == 2
    conn.close()


def test_o_banco_antigo_lido_so_para_leitura_e_de_uma_pessoa_so_como_antes(antigo):
    conn = abrir_leitura(antigo)
    assert dono_unico(conn) is None
    assert _tudo(conn, None)[0:3] == ([("Groceries", "Alimentação", "Essencial"), ("Salario", "Salário", "Salário")],
                                      [("viacao ficticia", "Groceries")], [("tx1", "Salario")])
    assert ler_versao(conn, None) == 7
    conn.close()
    with closing(sqlite3.connect(antigo)) as bruto:   # a leitura não migra
        assert "pessoa" not in [c[1] for c in bruto.execute("PRAGMA table_info(financas_categorias)")]


def test_quem_nao_conhece_pessoas_migra_para_o_dono_provisorio_e_o_ninho_o_adota(antigo):
    abrir(antigo).close()
    leitura = abrir_leitura(antigo)
    assert dono_unico(leitura) == DONO_PROVISORIO
    leitura.close()
    conn = abrir(antigo, [ANA])
    assert dono_unico(conn) == ANA
    assert _tudo(conn, ANA)[4] == 8   # a do provisório mais 1
    conn.close()


def test_adotar_com_duas_pessoas_ou_chaves_repetidas_recusa(antigo):
    abrir(antigo).close()
    with pytest.raises(Recusa, match="2 pessoas"):
        abrir(antigo, [ANA, BETO])
    conn = sqlite3.connect(antigo)
    conn.execute("INSERT INTO financas_categorias VALUES ('p-ana', 'Groceries', 'x', 'y')")
    conn.commit()
    conn.close()
    with pytest.raises(Recusa, match="mesma chave"):
        abrir(antigo, [ANA])
    conn = abrir_leitura(antigo)
    assert sorted(d for (d,) in conn.execute("SELECT DISTINCT pessoa FROM financas_categorias")) == sorted([DONO_PROVISORIO, ANA])
    conn.close()


def test_duas_pessoas_tem_cada_uma_o_seu_mercado(aberto):
    conn = aberto()
    salvar_categoria(conn, ANA, None, "Mercado", "Alimentação", "Essencial")
    salvar_categoria(conn, BETO, None, "Mercado", "Compras", "Não Essencial")
    salvar_regra(conn, BETO, None, "padaria ficticia", "Mercado")
    assert ler_dicionario(conn, ANA).rows() == [("Mercado", "Alimentação", "Essencial")]
    assert ler_dicionario(conn, BETO).rows() == [("Mercado", "Compras", "Não Essencial")]
    assert ler_mapeamento(conn, ANA).is_empty()
    salvar_categoria(conn, ANA, "Mercado", "Supermercado", "Alimentação", "Essencial")   # renomear não toca o dele
    assert ler_dicionario(conn, BETO).rows() == [("Mercado", "Compras", "Não Essencial")]
    assert ler_mapeamento(conn, BETO).rows() == [("padaria ficticia", "Mercado")]
    with pytest.raises(Recusa) as recusa:   # a regra dele aponta para uma subcategoria que ela não tem
        salvar_regra(conn, ANA, None, "padaria ficticia", "Mercado")
    assert recusa.value.motivo == "invalido"


def test_a_edicao_de_uma_pessoa_nao_sobe_a_versao_da_outra(aberto):
    conn = aberto()
    salvar_categoria(conn, ANA, None, "Mercado", "Alimentação", "Essencial")
    salvar_categoria(conn, ANA, None, "Lazer", "Lazer", "Não Essencial")
    salvar_categoria(conn, BETO, None, "Mercado", "Compras", "Não Essencial")
    assert (ler_versao(conn, ANA), ler_versao(conn, BETO)) == (2, 1)
    salvar_correcao(conn, BETO, "tx1", "Mercado")
    excluir_correcao(conn, BETO, "tx1")
    salvar_explicacao(conn, BETO, "conta-ficticia", "2026-05-28T19:00:00+00:00", 1.0, "motivo")
    assert (ler_versao(conn, ANA), ler_versao(conn, BETO)) == (2, 4)
    with pytest.raises(Recusa):
        excluir_categoria(conn, BETO, "Lazer")   # é da ana
    assert (ler_versao(conn, ANA), ler_versao(conn, BETO)) == (2, 4)
    assert ler_correcoes(conn, ANA).is_empty()
    assert ler_explicacoes(conn, ANA).is_empty()


def test_dono_unico_recusa_com_edicoes_de_duas_pessoas(aberto):
    conn = aberto()
    salvar_categoria(conn, ANA, None, "Mercado", "Alimentação", "Essencial")
    assert dono_unico(conn) == ANA
    salvar_categoria(conn, BETO, None, "Mercado", "Compras", "Não Essencial")
    with pytest.raises(VariasPessoas, match="2 pessoas"):
        dono_unico(conn)
    with pytest.raises(VariasPessoas):
        dono_ou_provisorio(conn)


def test_ler_correcoes_e_versao(aberto):
    conn = aberto()
    with conn:
        conn.execute("INSERT INTO financas_correcoes VALUES ('p-ana', 'tx1', 'Groceries')")
        conn.execute("INSERT INTO financas_versao (pessoa, numero, editado_em) VALUES ('p-ana', 7, '2026-11-20T12:00:00Z')")
    assert ler_correcoes(conn, ANA).rows() == [("tx1", "Groceries")]
    assert ler_versao(conn, ANA) == 7


def test_ler_versoes_da_a_versao_de_cada_pessoa(aberto):
    conn = aberto()
    assert ler_versoes(conn) == {}
    salvar_categoria(conn, BETO, None, "Mercado", "Compras", "Não Essencial")
    marcar_dono(conn, "banco-x-checking-0001", ANA)
    marcar_dono(conn, "banco-x-checking-0001", BETO)
    assert ler_versoes(conn) == {ANA: 2, BETO: 2}


def test_ler_versoes_no_esquema_antigo_e_a_unica_versao_de_ninguem(antigo):
    with closing(abrir_leitura(antigo)) as conn:
        assert ler_versoes(conn) == {None: 7}


def test_versao_tem_uma_linha_por_pessoa(aberto):
    conn = aberto()
    conn.execute("INSERT INTO financas_versao (pessoa, numero) VALUES ('p-ana', 1)")
    conn.execute("INSERT INTO financas_versao (pessoa, numero) VALUES ('p-beto', 1)")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO financas_versao (pessoa, numero) VALUES ('p-ana', 2)")


# --- divergências explicadas da conferência pelo saldo (df-y26v) ----------------------------------

def test_explicacao_grava_troca_e_desfaz_subindo_a_versao(aberto):
    from ninho.financas.regras.edicao import excluir_explicacao
    conn = aberto()
    assert ler_explicacoes(conn, ANA).is_empty()
    salvar_explicacao(conn, ANA, "conta-ficticia", "2026-05-28T19:00:00+00:00", 9.93, "  seguro antes da coleta ")
    salvar_explicacao(conn, ANA, "conta-ficticia", "2026-05-28T19:00:00+00:00", 9.93, "seguro do cartão")
    assert ler_explicacoes(conn, ANA).rows() == [("conta-ficticia", "2026-05-28T19:00:00+00:00", 9.93, "seguro do cartão")]
    assert ler_versao(conn, ANA) == 2
    excluir_explicacao(conn, ANA, "conta-ficticia", "2026-05-28T19:00:00+00:00")
    assert ler_explicacoes(conn, ANA).is_empty()
    assert ler_versao(conn, ANA) == 3
    with pytest.raises(Recusa) as recusa:
        excluir_explicacao(conn, ANA, "conta-ficticia", "2026-05-28T19:00:00+00:00")
    assert recusa.value.motivo == "ausente"
    with pytest.raises(Recusa) as recusa:
        salvar_explicacao(conn, ANA, "conta-ficticia", "2026-05-28T19:00:00+00:00", 9.93, "   ")
    assert recusa.value.motivo == "invalido"
    assert ler_versao(conn, ANA) == 3   # recusa não muda nada


# --- as corridas e os cantos que a revisão achou (df-8x0m.23.6.8.2, rodada 1) ---------------------

def _provisorio_e_ana(caminho):
    """O estado da corrida: quem não conhece pessoas gravou como provisório num banco que o ninho já adotou."""
    conn = abrir(caminho)
    with conn:
        conn.execute("INSERT INTO financas_categorias VALUES ('provisorio', 'Mercado', 'Alimentação', 'Essencial')")
        conn.execute("INSERT INTO financas_versao VALUES ('provisorio', 2, '2026-11-20T12:00:00Z')")
        conn.execute("INSERT INTO financas_categorias VALUES ('p-ana', 'Lazer', 'Lazer', 'Não Essencial')")
        conn.execute("INSERT INTO financas_versao VALUES ('p-ana', 3, '2026-11-21T12:00:00Z')")
    conn.close()


def test_um_banco_com_linhas_do_provisorio_e_da_pessoa_se_cura_na_abertura_do_ninho(tmp_path):
    caminho = tmp_path / "e.db"
    _provisorio_e_ana(caminho)
    conn = abrir(caminho, [ANA])
    assert sorted(ler_dicionario(conn, ANA)["subcategoria"]) == ["Lazer", "Mercado"]
    assert ler_versao(conn, ANA) == 6   # a soma mais 1: maior que a dela, então difere da aplicada
    assert dono_unico(conn) == ANA
    assert conn.execute("SELECT editado_em FROM financas_versao").fetchone()[0] == "2026-11-21T12:00:00Z"
    assert conn.execute("SELECT COUNT(*) FROM financas_versao").fetchone()[0] == 1
    conn.close()


def _escrever_sem_pessoa(caminho):
    with closing(abrir(caminho)) as conn:
        salvar_categoria(conn, None, None, "Mercado", "Alimentação", "Essencial")


def test_quem_nao_conhece_pessoas_grava_como_a_unica_que_o_banco_tem_mesmo_se_o_ninho_adota_no_meio(tmp_path):
    """A pessoa é escolhida dentro da transação: o ninho adota enquanto o escritor espera o bloqueio."""
    caminho = tmp_path / "e.db"
    with closing(abrir(caminho)) as conn, conn:
        conn.execute("INSERT INTO financas_categorias VALUES ('provisorio', 'Lazer', 'Lazer', 'Não Essencial')")
    adotando = sqlite3.connect(caminho)
    adotando.execute("BEGIN IMMEDIATE")   # o ninho está no meio da adoção
    with ThreadPoolExecutor(1) as pool:
        escrita = pool.submit(_escrever_sem_pessoa, caminho)
        time.sleep(0.3)
        adotando.execute("UPDATE financas_categorias SET pessoa = 'p-ana'")
        adotando.commit()
        escrita.result(timeout=10)
    adotando.close()
    with closing(abrir(caminho)) as conn:
        assert sorted(ler_dicionario(conn, ANA)["subcategoria"]) == ["Lazer", "Mercado"]
        assert dono_unico(conn) == ANA
        assert ler_versao(conn, ANA) == 1


def test_a_leitura_consistente_segura_a_migracao_ate_acabar(antigo):
    leitura = abrir_leitura(antigo)
    escritor = sqlite3.connect(antigo, timeout=0.1)
    with leitura_consistente(leitura) as pessoa:
        assert pessoa is None
        escritor.execute("BEGIN IMMEDIATE")
        escritor.execute("ALTER TABLE financas_categorias RENAME TO outra")
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            escritor.commit()
    escritor.rollback()
    escritor.close()
    leitura.close()


def test_o_retrato_segura_a_escrita_ate_acabar(tmp_path):
    caminho = tmp_path / "e.db"
    abrir(caminho).close()
    leitura = abrir_leitura(caminho)
    escritor = sqlite3.connect(caminho, timeout=0.1)
    with retrato(leitura):
        assert ler_versoes(leitura) == {}
        escritor.execute("BEGIN IMMEDIATE")
        escritor.execute("INSERT INTO financas_versao VALUES ('p-ana', 1, NULL)")
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            escritor.commit()
    escritor.rollback()
    escritor.close()
    leitura.close()


def test_a_versao_sozinha_nao_faz_dono(aberto):
    conn = aberto()
    salvar_categoria(conn, ANA, None, "Mercado", "Alimentação", "Essencial")
    excluir_categoria(conn, ANA, "Mercado")   # sobra só a linha da versão dela
    salvar_categoria(conn, BETO, None, "Lazer", "Lazer", "Não Essencial")
    assert dono_unico(conn) == BETO
    assert ler_versao(conn, ANA) == 2


def _abrir_e_ler(caminho, financistas, dono):
    with closing(abrir(caminho, financistas)) as conn:
        return ler_dicionario(conn, dono).height, ler_versao(conn, dono), dono_unico(conn)


def test_dois_abridores_ao_mesmo_tempo_migram_uma_vez_com_e_sem_a_lista(antigo, tmp_path):
    for financistas in ([ANA], None):
        caminho = tmp_path / f"{financistas}.db"
        caminho.write_bytes(antigo.read_bytes())
        dono = ANA if financistas else DONO_PROVISORIO
        with ThreadPoolExecutor(4) as pool:
            lidos = [f.result(timeout=30) for f in [pool.submit(_abrir_e_ler, caminho, financistas, dono) for _ in range(4)]]
        assert lidos == [(2, 7, dono)] * 4


def test_um_banco_antigo_so_com_parte_das_tabelas_migra_e_ganha_as_outras(tmp_path):
    caminho = tmp_path / "e.db"
    with closing(sqlite3.connect(caminho)) as antigo, antigo:
        antigo.executescript("CREATE TABLE financas_categorias (subcategoria TEXT PRIMARY KEY NOT NULL, categoria TEXT, tipo TEXT);"
                             "CREATE TABLE financas_mapeamento (padrao TEXT PRIMARY KEY NOT NULL, subcategoria TEXT NOT NULL);"
                             "INSERT INTO financas_categorias VALUES ('Groceries', 'Alimentação', 'Essencial');")
    conn = abrir(caminho, [ANA])
    assert ler_dicionario(conn, ANA).height == 1
    assert ler_correcoes(conn, ANA).is_empty()
    assert ler_versao(conn, ANA) == 0
    conn.close()


def test_a_recusa_diz_a_saida_que_existe(antigo):
    with pytest.raises(Recusa, match="python -m ninho pessoas modulos"):
        abrir(antigo, [ANA, BETO])


# --- as validações das gravações (antes cobertas só pelas rotas do backend do app do PC, apagado) -----

REGRAS_DA_PESSOA = pl.DataFrame({"padrao": ["MERCADO"], "subcategoria": ["Groceries"]})


@pytest.fixture
def semeado(aberto):
    conn = aberto()
    carga_inicial(conn, ANA, DIC, REGRAS_DA_PESSOA)
    return conn


@pytest.mark.parametrize(("subcategoria", "categoria", "tipo", "trecho"), [
    ("Lazer", "Lazer", "Lazer", "fora da lista"),
    ("  ", "Lazer", "Essencial", "subcategoria não pode ficar vazio"),
    ("Lazer", "", "Essencial", "categoria não pode ficar vazio"),
])
def test_categoria_invalida_e_recusada(semeado, subcategoria, categoria, tipo, trecho):
    with pytest.raises(Recusa, match=trecho) as erro:
        salvar_categoria(semeado, ANA, None, subcategoria, categoria, tipo)
    assert erro.value.motivo == "invalido"
    assert ler_dicionario(semeado, ANA).height == 2


def test_categoria_repetida_ou_ausente_e_recusada(semeado):
    with pytest.raises(Recusa, match="já existe") as repetida:
        salvar_categoria(semeado, ANA, None, "Groceries", "x", "Essencial")
    with pytest.raises(Recusa, match="já existe"):
        salvar_categoria(semeado, ANA, "Groceries", "Salario", "x", "Essencial")
    with pytest.raises(Recusa, match="não existe") as ausente:
        salvar_categoria(semeado, ANA, "Nada", "Lazer", "Lazer", "Essencial")
    assert (repetida.value.motivo, ausente.value.motivo) == ("conflito", "ausente")


def test_renomear_categoria_leva_as_regras_e_as_correcoes(semeado):
    salvar_correcao(semeado, ANA, "t1", "Groceries")
    salvar_categoria(semeado, ANA, "Groceries", "Mercado", "Alimentação", "Essencial")
    assert "Groceries" not in ler_dicionario(semeado, ANA)["subcategoria"].to_list()
    assert ler_mapeamento(semeado, ANA).to_dicts() == [{"padrao": "MERCADO", "subcategoria": "Mercado"}]
    assert ler_correcoes(semeado, ANA)["subcategoria"].to_list() == ["Mercado"]


def test_subcategoria_com_barra_vale_como_qualquer_outra(semeado):
    salvar_categoria(semeado, ANA, None, "Casa/Reforma", "Casa", "Essencial")
    salvar_categoria(semeado, ANA, "Casa/Reforma", "Casa/Reforma", "Casa nova", "Essencial")
    excluir_categoria(semeado, ANA, "Casa/Reforma")
    assert ler_dicionario(semeado, ANA).height == 2


def test_excluir_categoria_em_uso_ausente_e_livre(semeado):
    salvar_correcao(semeado, ANA, "t1", "Groceries")
    with pytest.raises(Recusa, match=r"em uso: 1 regra\(s\) e 1 correção\(ões\)"):
        excluir_categoria(semeado, ANA, "Groceries")
    excluir_categoria(semeado, ANA, "Salario")
    with pytest.raises(Recusa, match="não existe"):
        excluir_categoria(semeado, ANA, "Salario")


@pytest.mark.parametrize(("padrao", "motivo", "trecho"), [
    ("", "invalido", "não pode ficar vazio"),
    (" MERC", "invalido", "espaço"),
    ("mercado", "conflito", "já existe a regra 'MERCADO'"),
])
def test_regra_invalida_ou_repetida_e_recusada(semeado, padrao, motivo, trecho):
    with pytest.raises(Recusa, match=trecho) as erro:
        salvar_regra(semeado, ANA, None, padrao, "Salario")
    assert erro.value.motivo == motivo


def test_regra_para_subcategoria_fora_do_dicionario_e_recusada(semeado):
    with pytest.raises(Recusa, match="não está no dicionário"):
        salvar_regra(semeado, ANA, None, "UBER", "Transporte")


def test_alterar_regra_pode_mudar_so_a_caixa_do_padrao(semeado):
    salvar_regra(semeado, ANA, "MERCADO", "Mercado", "Groceries")
    assert ler_mapeamento(semeado, ANA).to_dicts() == [{"padrao": "Mercado", "subcategoria": "Groceries"}]


def test_excluir_regra_apaga_e_recusa_a_que_nao_existe(semeado):
    excluir_regra(semeado, ANA, "MERCADO")
    assert ler_mapeamento(semeado, ANA).is_empty()
    with pytest.raises(Recusa, match="não existe") as erro:
        excluir_regra(semeado, ANA, "MERCADO")
    assert erro.value.motivo == "ausente"


def test_correcao_para_subcategoria_fora_do_dicionario_e_recusada_e_trocar_vale(semeado):
    with pytest.raises(Recusa):
        salvar_correcao(semeado, ANA, "t1", "Nada")
    salvar_correcao(semeado, ANA, "t3", "Salario")
    salvar_correcao(semeado, ANA, "t3", "Groceries")
    assert ler_correcoes(semeado, ANA).to_dicts() == [{"transacao_id": "t3", "subcategoria": "Groceries"}]


# --- o dono de cada conta (df-8x0m.23.6.8.3) ----------------------------------------------------------

CONTA_A, CONTA_B = "banco-x-checking-0000", "banco-x-credit-0001"


def test_marcar_trocar_e_tirar_o_dono_sobe_a_versao_de_quem_ganha_e_de_quem_perde(tmp_path):
    with closing(abrir(tmp_path / "edicao.db")) as conn:
        assert ler_donos(conn) == {}
        assert marcar_dono(conn, CONTA_A, ANA) is True
        assert (ler_donos(conn), ler_versao(conn, ANA), ler_versao(conn, BETO)) == ({CONTA_A: ANA}, 1, 0)

        assert marcar_dono(conn, CONTA_A, ANA) is False   # o dono que a conta já tem: nada é gravado
        assert ler_versao(conn, ANA) == 1

        assert marcar_dono(conn, CONTA_A, BETO) is True
        assert (ler_donos(conn), ler_versao(conn, ANA), ler_versao(conn, BETO)) == ({CONTA_A: BETO}, 2, 1)

        assert marcar_dono(conn, CONTA_A, None) is True
        assert (ler_donos(conn), ler_versao(conn, ANA), ler_versao(conn, BETO)) == ({}, 2, 2)
        assert marcar_dono(conn, CONTA_A, None) is False   # conta sem dono continua sem dono, sem gravar
        assert ler_versao(conn, BETO) == 2


def test_marcar_dono_recusa_conta_vazia_sem_gravar(tmp_path):
    with closing(abrir(tmp_path / "edicao.db")) as conn:
        with pytest.raises(Recusa) as recusa:
            marcar_dono(conn, "  ", ANA)
        assert recusa.value.motivo == "invalido"
        assert (ler_donos(conn), ler_versao(conn, ANA)) == ({}, 0)


def test_o_passo_unico_marca_so_as_contas_sem_dono_e_sobe_a_versao_uma_vez(tmp_path):
    with closing(abrir(tmp_path / "edicao.db")) as conn:
        marcar_dono(conn, CONTA_A, BETO)
        assert marcar_sem_dono(conn, [CONTA_A, CONTA_B, "banco-y-checking-0002"], ANA) == 2
        assert ler_donos(conn) == {CONTA_A: BETO, CONTA_B: ANA, "banco-y-checking-0002": ANA}
        assert (ler_versao(conn, ANA), ler_versao(conn, BETO)) == (1, 1)

        assert marcar_sem_dono(conn, [CONTA_A, CONTA_B], ANA) == 0   # nada a marcar não é uma edição
        assert ler_versao(conn, ANA) == 1


def test_a_semente_dos_donos_grava_so_num_banco_sem_donos_e_nao_sobe_versao(tmp_path):
    """A carga do finance_demo: o ponto de partida, como carga_inicial, não uma edição."""
    with closing(abrir(tmp_path / "edicao.db")) as conn:
        assert semear_donos(conn, {CONTA_A: ANA, CONTA_B: BETO}) == 2
        assert (ler_donos(conn), ler_versoes(conn)) == ({CONTA_A: ANA, CONTA_B: BETO}, {})
        assert semear_donos(conn, {"banco-y-checking-0002": ANA}) == 0
        assert ler_donos(conn) == {CONTA_A: ANA, CONTA_B: BETO}


def test_a_adocao_passa_as_contas_do_provisorio_com_as_edicoes(tmp_path):
    """df-8x0m.23.6.8.5: o dicionário e as contas do finance_demo são da mesma pessoa também depois que o
    ninho adota, senão as correções dela não valeriam para as transações das contas."""
    caminho = tmp_path / "edicao.db"
    with closing(abrir(caminho)) as conn:
        carga_inicial(conn, DONO_PROVISORIO, DIC, RULES)
        semear_donos(conn, {CONTA_A: DONO_PROVISORIO})
        marcar_dono(conn, CONTA_B, BETO)
    with closing(abrir(caminho, [ANA])) as conn:
        assert ler_donos(conn) == {CONTA_A: ANA, CONTA_B: BETO}
        assert ler_versoes(conn) == {ANA: 1, BETO: 1}


@pytest.mark.parametrize("versao_dela", [None, 0, 4])
def test_a_adocao_da_semente_deixa_a_versao_de_quem_adota_acima_da_de_antes(tmp_path, versao_dela):
    """df-8x0m.23.6.8.26: a semente do finance_demo tem versão 0 (ou nenhuma linha de versão); a soma
    sozinha deixaria a versão de quem adota igual à que o pipeline aplicou para ela, e nada pediria
    aplicar com as tabelas publicadas ainda do provisório."""
    caminho = tmp_path / "edicao.db"
    with closing(abrir(caminho)) as conn:
        carga_inicial(conn, DONO_PROVISORIO, DIC, RULES)
        semear_donos(conn, {CONTA_A: DONO_PROVISORIO})
        if versao_dela is not None:
            with conn:
                conn.execute("INSERT INTO financas_versao (pessoa, numero) VALUES (?, ?)", (ANA, versao_dela))
        assert DONO_PROVISORIO not in ler_versoes(conn)
    with closing(abrir(caminho, [ANA])) as conn:
        assert ler_versoes(conn) == {ANA: (versao_dela or 0) + 1}


def test_so_as_contas_do_provisorio_tambem_sao_adotadas(tmp_path):
    caminho = tmp_path / "edicao.db"
    with closing(abrir(caminho)) as conn:
        semear_donos(conn, {CONTA_A: DONO_PROVISORIO})
    with closing(abrir(caminho, [ANA])) as conn:
        assert ler_donos(conn) == {CONTA_A: ANA}


@pytest.mark.parametrize("financistas", [[ANA], [BETO], [ANA, BETO]])
def test_sem_linha_do_provisorio_a_abertura_do_ninho_nao_muda_nada(tmp_path, financistas):
    """df-8x0m.23.6.8.14: a adoção já rodou no banco de edições real da prod. Num banco só de pessoas de
    verdade, em toda tabela, abrir com a lista não move linha nem soma versão (nem recusa com duas)."""
    caminho = tmp_path / "edicao.db"
    with closing(abrir(caminho)) as conn:
        carga_inicial(conn, ANA, DIC, RULES)
        carga_inicial(conn, BETO, DIC, RULES)
        salvar_correcao(conn, ANA, "tx-ficticia-1", "Groceries")
        salvar_explicacao(conn, BETO, CONTA_B, "2026-05-28T19:00:00+00:00", 1.0, "motivo")
        salvar_apelido(conn, ANA, HOLDING_A, "Reserva")
        marcar_dono(conn, CONTA_A, ANA)
        marcar_dono(conn, CONTA_B, BETO)
        antes = list(conn.iterdump())
    assert DONO_PROVISORIO not in "\n".join(antes)
    with closing(abrir(caminho, financistas)) as conn:
        assert list(conn.iterdump()) == antes


def test_ter_contas_nao_faz_de_ninguem_o_dono_das_edicoes(tmp_path):
    with closing(abrir(tmp_path / "edicao.db")) as conn:
        carga_inicial(conn, ANA, DIC, RULES)
        marcar_dono(conn, CONTA_A, BETO)
        assert dono_unico(conn) == ANA


def test_o_etl_le_os_donos_e_um_banco_sem_a_tabela_le_vazio(tmp_path):
    caminho = tmp_path / "edicao.db"
    with closing(abrir(caminho)) as conn:
        marcar_dono(conn, CONTA_A, ANA)
    with closing(abrir_leitura(caminho)) as conn:
        assert ler_donos(conn) == {CONTA_A: ANA}
    sem_tabela = tmp_path / "antes.db"
    sqlite3.connect(sem_tabela).close()
    with closing(abrir_leitura(sem_tabela)) as conn:
        assert ler_donos(conn) == {}


def test_banco_de_antes_das_pessoas_ganha_a_tabela_de_donos_na_migracao(tmp_path):
    caminho = tmp_path / "edicao.db"
    with closing(sqlite3.connect(caminho)) as conn, conn:
        conn.execute("CREATE TABLE financas_categorias (subcategoria TEXT PRIMARY KEY, categoria TEXT, tipo TEXT)")
        conn.execute("INSERT INTO financas_categorias VALUES ('Groceries', 'Alimentação', 'Essencial')")
    with closing(abrir(caminho, [ANA])) as conn:
        assert marcar_dono(conn, CONTA_A, ANA) is True
        assert (ler_donos(conn), dono_unico(conn)) == ({CONTA_A: ANA}, ANA)


# --- o apelido de um investimento (df-jppv.2) ---------------------------------------------------------

HOLDING_A, HOLDING_B = "banco-x-cdb-2030-01-15", "banco-x-cdb-2031-07-22"


def test_dar_trocar_e_tirar_um_apelido_sobe_so_a_versao_de_quem_editou(tmp_path):
    with closing(abrir(tmp_path / "edicao.db")) as conn:
        assert ler_apelidos(conn, ANA) == {}
        assert salvar_apelido(conn, ANA, HOLDING_A, "  Reserva  ") is True
        assert (ler_apelidos(conn, ANA), ler_versao(conn, ANA), ler_versao(conn, BETO)) == ({HOLDING_A: "Reserva"}, 1, 0)

        assert salvar_apelido(conn, ANA, HOLDING_A, "Reserva") is False   # o apelido que já tem: nada é gravado
        assert ler_versao(conn, ANA) == 1

        assert salvar_apelido(conn, ANA, HOLDING_A, "Viagem") is True
        assert (ler_apelidos(conn, ANA), ler_versao(conn, ANA)) == ({HOLDING_A: "Viagem"}, 2)

        apagar_apelido(conn, ANA, HOLDING_A)
        assert (ler_apelidos(conn, ANA), ler_versao(conn, ANA), ler_versao(conn, BETO)) == ({}, 3, 0)


def test_cada_pessoa_tem_o_seu_apelido_para_o_mesmo_investimento(tmp_path):
    with closing(abrir(tmp_path / "edicao.db")) as conn:
        salvar_apelido(conn, ANA, HOLDING_A, "Reserva")
        salvar_apelido(conn, BETO, HOLDING_A, "CDB do Beto")
        salvar_apelido(conn, BETO, HOLDING_B, "Outro")
        assert ler_apelidos(conn, ANA) == {HOLDING_A: "Reserva"}
        assert ler_apelidos(conn, BETO) == {HOLDING_A: "CDB do Beto", HOLDING_B: "Outro"}
        with pytest.raises(Recusa) as recusa:
            apagar_apelido(conn, ANA, HOLDING_B)   # o apelido é do Beto: para a Ana não existe
        assert recusa.value.motivo == "ausente"
        assert (ler_apelidos(conn, BETO)[HOLDING_B], ler_versao(conn, ANA)) == ("Outro", 1)


@pytest.mark.parametrize(("holding", "apelido"), [
    (HOLDING_A, ""), (HOLDING_A, "   "), (HOLDING_A, None), (HOLDING_A, "x" * 81), ("  ", "Reserva"),
])
def test_apelido_vazio_longo_ou_sem_investimento_e_recusado_sem_gravar(tmp_path, holding, apelido):
    with closing(abrir(tmp_path / "edicao.db")) as conn:
        with pytest.raises(Recusa) as recusa:
            salvar_apelido(conn, ANA, holding, apelido)
        assert recusa.value.motivo == "invalido"
        assert (ler_apelidos(conn, ANA), ler_versao(conn, ANA)) == ({}, 0)


def test_apelido_de_80_caracteres_cabe(tmp_path):
    with closing(abrir(tmp_path / "edicao.db")) as conn:
        assert salvar_apelido(conn, ANA, HOLDING_A, "x" * 80) is True


def test_o_etl_le_os_apelidos_e_um_banco_sem_a_tabela_le_vazio(tmp_path):
    caminho = tmp_path / "edicao.db"
    with closing(abrir(caminho)) as conn:
        salvar_apelido(conn, ANA, HOLDING_A, "Reserva")
    with closing(abrir_leitura(caminho)) as conn:
        assert ler_apelidos(conn, ANA) == {HOLDING_A: "Reserva"}
        with pytest.raises(sqlite3.OperationalError):
            salvar_apelido(conn, ANA, HOLDING_B, "Outro")
    sem_tabela = tmp_path / "antes.db"
    sqlite3.connect(sem_tabela).close()
    with closing(abrir_leitura(sem_tabela)) as conn:
        assert (ler_apelidos(conn, ANA), dono_unico(conn)) == ({}, None)


def test_so_apelidos_ja_fazem_da_pessoa_a_dona_das_edicoes_e_duas_pessoas_recusam(tmp_path):
    """O pipeline lê os apelidos de `dono_unico`: quem só deu apelidos precisa ser achada."""
    with closing(abrir(tmp_path / "edicao.db")) as conn:
        salvar_apelido(conn, ANA, HOLDING_A, "Reserva")
        assert dono_unico(conn) == ANA
        salvar_apelido(conn, BETO, HOLDING_A, "CDB do Beto")
        with pytest.raises(VariasPessoas):
            dono_unico(conn)


def test_o_apelido_de_quem_nao_conhece_pessoas_fica_do_provisorio_e_o_ninho_o_adota(tmp_path):
    caminho = tmp_path / "edicao.db"
    with closing(abrir(caminho)) as conn:
        salvar_apelido(conn, None, HOLDING_A, "Reserva")   # a semente do finance_demo
        assert ler_apelidos(conn, DONO_PROVISORIO) == {HOLDING_A: "Reserva"}
    with closing(abrir(caminho, [ANA])) as conn:
        assert (ler_apelidos(conn, ANA), ler_apelidos(conn, DONO_PROVISORIO), dono_unico(conn)) == (
            {HOLDING_A: "Reserva"}, {}, ANA)
        assert ler_versao(conn, ANA) == 2   # a do apelido gravado, mais 1 da adoção


def test_banco_de_antes_das_pessoas_ganha_a_tabela_de_apelidos_na_migracao(tmp_path):
    caminho = tmp_path / "edicao.db"
    with closing(sqlite3.connect(caminho)) as conn, conn:
        conn.execute("CREATE TABLE financas_categorias (subcategoria TEXT PRIMARY KEY, categoria TEXT, tipo TEXT)")
        conn.execute("INSERT INTO financas_categorias VALUES ('Groceries', 'Alimentação', 'Essencial')")
    with closing(abrir(caminho, [ANA])) as conn:
        assert salvar_apelido(conn, ANA, HOLDING_A, "Reserva") is True
        assert (ler_apelidos(conn, ANA), dono_unico(conn)) == ({HOLDING_A: "Reserva"}, ANA)


# ---------------------------------------------------------------------------- o prefixo do módulo (df-oh8va)
_SETE = ["apelidos_investimento", "categorias", "contas_donos", "correcoes", "explicacoes", "mapeamento", "versao"]
# As de um banco aberto agora: as sete e as que já nasceram com o prefixo (df-5exw.9).
_PREFIXADAS = sorted(f"financas_{t}" for t in [*_SETE, "decisoes", "historico"])


def _tabelas(caminho):
    with closing(sqlite3.connect(caminho)) as conn:
        return sorted(nome for (nome,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'"))


def _sem_prefixo(caminho, tabelas=_SETE):
    """Um banco do app de antes do prefixo: as edições de Ana, com os nomes antigos, e a lista de compras."""
    conn = abrir(caminho)
    salvar_categoria(conn, ANA, None, "Mercado", "Alimentação", "Essencial")
    salvar_regra(conn, ANA, None, "padaria ficticia", "Mercado")
    marcar_dono(conn, "conta-1", ANA)
    salvar_correcao(conn, ANA, "tx1", "Mercado")
    salvar_explicacao(conn, ANA, "conta-1", "2026-05-28T19:00:00+00:00", 9.93, "seguro")
    salvar_apelido(conn, ANA, "holding-1", "Reserva")
    conn.execute("CREATE TABLE lista_itens (texto TEXT)")
    for tabela in tabelas:
        conn.execute(f"ALTER TABLE financas_{tabela} RENAME TO {tabela}")
    conn.commit()
    conn.close()
    return caminho


def _linhas(caminho, prefixo):
    with closing(sqlite3.connect(caminho)) as conn:
        return {t: conn.execute(f"SELECT * FROM {prefixo}{t} ORDER BY 1, 2").fetchall() for t in _SETE}  # noqa: S608 -- nomes da lista acima


def test_um_banco_novo_so_tem_tabelas_com_o_prefixo_do_modulo(tmp_path):
    abrir(tmp_path / "e.db").close()
    assert _tabelas(tmp_path / "e.db") == _PREFIXADAS


def test_a_abertura_de_escrita_da_o_prefixo_as_tabelas_antigas_sem_perder_linha(tmp_path):
    caminho = _sem_prefixo(tmp_path / "e.db")
    antes = _linhas(caminho, "")
    assert all(antes.values())   # uma linha em cada uma das sete
    abrir(caminho, [ANA]).close()
    assert _tabelas(caminho) == [*_PREFIXADAS, "lista_itens"]
    assert _linhas(caminho, "financas_") == antes


def test_um_banco_de_antes_do_prefixo_e_das_pessoas_ganha_os_dois(tmp_path):
    """A forma de um backup antigo: renomeia e depois migra, e tudo fica da única pessoa com finanças."""
    caminho = tmp_path / "e.db"
    with closing(sqlite3.connect(caminho)) as bruto:
        bruto.executescript(ANTIGO.replace("financas_", ""))
    conn = abrir(caminho, [ANA])
    assert _tabelas(caminho) == _PREFIXADAS
    assert _tudo(conn, ANA) == ([("Groceries", "Alimentação", "Essencial"), ("Salario", "Salário", "Salário")],
                                [("viacao ficticia", "Groceries")], [("tx1", "Salario")],
                                [("conta-ficticia", "2026-05-28T19:00:00+00:00", 9.93, "seguro")], 7)
    conn.close()


def test_a_mesma_tabela_com_e_sem_o_prefixo_recusa_e_nada_muda(tmp_path):
    caminho = _sem_prefixo(tmp_path / "e.db")
    with closing(sqlite3.connect(caminho)) as conn:
        conn.execute("CREATE TABLE financas_versao (pessoa TEXT)")
        conn.commit()
    antes = _tabelas(caminho)
    with pytest.raises(Recusa, match="financas_versao com e sem o prefixo") as recusa:
        abrir(caminho, [ANA])
    assert recusa.value.motivo == "conflito"
    assert _tabelas(caminho) == antes   # as que vinham antes na ordem não ficaram renomeadas


def test_a_leitura_recusa_um_banco_sem_o_prefixo_em_vez_de_ler_vazio(tmp_path):
    caminho = _sem_prefixo(tmp_path / "e.db", ["apelidos_investimento"])   # basta uma
    antes = _tabelas(caminho)
    with pytest.raises(RuntimeError, match="sem o prefixo financas_"):
        abrir_leitura(caminho)
    assert _tabelas(caminho) == antes


# --- a decisão de existência de um lançamento (df-5exw.9) -----------------------------------------------

TX_A, TX_B = "tx-ficticia-a", "tx-ficticia-b"


def _decisoes(conn, pessoa) -> list[tuple]:
    return ler_decisoes(conn, pessoa).drop("decidido_em").rows()


def test_gravar_trocar_e_desfazer_cada_decisao_sobe_so_a_versao_de_quem_decidiu(tmp_path):
    with closing(abrir(tmp_path / "edicao.db")) as conn:
        assert _decisoes(conn, ANA) == []
        salvar_decisao(conn, ANA, TX_A, "nao_e_real", None, "pendente_que_sumiu", "PENDING", -12.5)
        salvar_decisao(conn, ANA, TX_B, "e_real", None, "uma_coleta_so", "POSTED", 30.0)
        assert _decisoes(conn, ANA) == [(TX_A, "nao_e_real", None, "pendente_que_sumiu", "PENDING", -12.5),
                                        (TX_B, "e_real", None, "uma_coleta_so", "POSTED", 30.0)]
        assert (ler_versao(conn, ANA), ler_versao(conn, BETO)) == (2, 0)

        salvar_decisao(conn, ANA, TX_A, "sao_o_mesmo", TX_B, "pendente_que_sumiu", "PENDING", -12.5)   # decidir de novo troca
        assert _decisoes(conn, ANA)[0] == (TX_A, "sao_o_mesmo", TX_B, "pendente_que_sumiu", "PENDING", -12.5)
        assert ler_decisoes(conn, ANA)["decidido_em"].str.ends_with("+00:00").all()

        excluir_decisao(conn, ANA, TX_A, "pendente_que_sumiu")
        assert [d[0] for d in _decisoes(conn, ANA)] == [TX_B]
        assert ler_versao(conn, ANA) == 4


def test_e_real_e_um_por_motivo_e_nao_e_real_ou_sao_o_mesmo_tiram_tudo_o_que_o_lancamento_tinha(tmp_path):
    """"É real" protege só contra o motivo respondido (df-5exw): o mesmo lançamento na fila por dois motivos
    precisa das duas respostas, senão a primeira voltaria à fila quando a segunda a trocasse."""
    with closing(abrir(tmp_path / "edicao.db")) as conn:
        salvar_decisao(conn, ANA, TX_A, "nao_e_real", None, "pendente_que_sumiu", "PENDING", -1.0)
        salvar_decisao(conn, ANA, TX_A, "e_real", None, "uma_coleta_so", "PENDING", -1.0)   # tira o "não é real"
        salvar_decisao(conn, ANA, TX_A, "e_real", None, "pendente_que_sumiu", "PENDING", -1.0)
        assert [(d[1], d[3]) for d in _decisoes(conn, ANA)] == [("e_real", "pendente_que_sumiu"), ("e_real", "uma_coleta_so")]

        excluir_decisao(conn, ANA, TX_A, "uma_coleta_so")   # desfazer é por caso
        assert [(d[1], d[3]) for d in _decisoes(conn, ANA)] == [("e_real", "pendente_que_sumiu")]

        salvar_decisao(conn, ANA, TX_A, "e_real", None, "uma_coleta_so", "PENDING", -1.0)
        salvar_decisao(conn, ANA, TX_A, "nao_e_real", None, "uma_coleta_so", "PENDING", -1.0)
        assert [(d[1], d[3]) for d in _decisoes(conn, ANA)] == [("nao_e_real", "uma_coleta_so")]
        with pytest.raises(Recusa) as recusa:
            excluir_decisao(conn, ANA, TX_A, "pendente_que_sumiu")
        assert recusa.value.motivo == "ausente"


def test_um_caso_sem_status_publicado_tambem_e_decidido(tmp_path):
    """O raw só acusa status nulo como suspeito: o caso chega à fila assim e a pessoa decide."""
    with closing(abrir(tmp_path / "edicao.db")) as conn:
        salvar_decisao(conn, ANA, TX_A, "e_real", None, "uma_coleta_so", None, 5.0)
        assert _decisoes(conn, ANA) == [(TX_A, "e_real", None, "uma_coleta_so", None, 5.0)]


def test_cada_pessoa_tem_as_suas_decisoes_e_a_de_outra_nao_existe_para_ela(tmp_path):
    with closing(abrir(tmp_path / "edicao.db")) as conn:
        salvar_decisao(conn, BETO, TX_A, "nao_e_real", None, "pendente_que_sumiu", "PENDING", -1.0)
        assert _decisoes(conn, ANA) == []
        with pytest.raises(Recusa) as recusa:
            excluir_decisao(conn, ANA, TX_A, "pendente_que_sumiu")
        assert recusa.value.motivo == "ausente"
        assert (len(_decisoes(conn, BETO)), ler_versao(conn, ANA)) == (1, 0)


@pytest.mark.parametrize(("transacao", "decisao", "mesmo_que", "motivo"), [
    (TX_A, "talvez", None, "uma_coleta_so"),           # fora da lista
    (TX_A, "sao_o_mesmo", None, "uma_coleta_so"),      # "são o mesmo" sem o outro
    (TX_A, "sao_o_mesmo", "  ", "uma_coleta_so"),
    (TX_A, "sao_o_mesmo", TX_A, "uma_coleta_so"),      # o mesmo que ele próprio
    (TX_A, "e_real", TX_B, "uma_coleta_so"),           # só "são o mesmo" aponta outro
    (TX_A, "nao_e_real", None, " "),                   # sem motivo
    ("  ", "nao_e_real", None, "uma_coleta_so"),
])
def test_decisao_fora_da_forma_e_recusada_sem_gravar(tmp_path, transacao, decisao, mesmo_que, motivo):
    with closing(abrir(tmp_path / "edicao.db")) as conn:
        with pytest.raises(Recusa) as recusa:
            salvar_decisao(conn, ANA, transacao, decisao, mesmo_que, motivo, "POSTED", 1.0)
        assert recusa.value.motivo == "invalido"
        assert (_decisoes(conn, ANA), ler_versao(conn, ANA)) == ([], 0)


def test_o_etl_le_as_decisoes_e_um_banco_sem_a_tabela_le_vazio_com_o_esquema(tmp_path):
    caminho = tmp_path / "edicao.db"
    with closing(abrir(caminho)) as conn:
        salvar_decisao(conn, ANA, TX_A, "nao_e_real", None, "pendente_que_sumiu", "PENDING", -12.5)
    with closing(abrir_leitura(caminho)) as conn:
        assert ler_decisoes(conn, ANA).height == 1
        assert dono_unico(conn) == ANA   # uma decisão é uma edição: faz da pessoa dona de edições
        with pytest.raises(sqlite3.OperationalError):
            salvar_decisao(conn, ANA, TX_B, "e_real", None, "uma_coleta_so", "POSTED", 1.0)
    sem_tabela = tmp_path / "antes.db"
    sqlite3.connect(sem_tabela).close()
    with closing(abrir_leitura(sem_tabela)) as conn:
        vazio = ler_decisoes(conn, ANA)
    assert (vazio.height, vazio.schema) == (0, pl.Schema(SCHEMA_DECISOES))
