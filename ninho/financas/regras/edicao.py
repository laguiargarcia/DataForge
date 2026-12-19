"""edicao.py — as tabelas que o usuário edita (dicionário de categorias, mapeamento, correções por
transação e divergências da conferência pelo saldo marcadas como explicadas), em SQLite, e a versão delas.

O banco é o do app da casa (conexão `banco_app` do connections.yaml, fora do workspace): é ambiente, nenhum deploy o leva,
então uma edição nunca é sobrescrita. O ETL só lê, por `abrir_leitura`; quem escreve é o
servidor do ninho (e é ele quem migra), a carga inicial (uma vez), pelas funções de escrita no fim deste módulo. Cada uma valida, grava e soma 1 em `versao` numa transação só; uma
gravação recusada levanta `Recusa` e não muda nada.

As edições são de uma pessoa (df-8x0m.23.6.8.2): categorias e mapeamento têm a pessoa na chave, correções
e explicações têm a pessoa na chave também, e a versão é uma por pessoa. A pessoa é o id da tabela
`pessoas` do banco do ninho (texto); este banco não aponta para lá. Toda função de leitura e de escrita
recebe a pessoa. Um banco no esquema de antes das pessoas migra, numa transação só, na abertura de
escrita (`abrir`): todas as linhas vão para a única pessoa com o módulo finanças, e com mais de uma
`abrir` recusa e diz. O ETL, que só lê, lê as edições de cada pessoa para as transações das contas dela
(df-8x0m.23.6.8.5), e as de ninguém (`pessoa` None) para as contas sem dono: num banco migrado, nada; num
ainda no esquema antigo, tudo, como antes (tudo é de uma pessoa só, e nenhuma conta tem dono).

O dono de cada conta (df-8x0m.23.6.8.3) é a tabela `contas_donos` (account_uuid -> pessoa), que o admin
do ninho marca. Marcar, trocar ou tirar um dono é uma edição: soma 1 na versão de quem ganha e de quem
perde a conta. Conta sem linha não tem dono. O account_uuid traz dígitos reais: nunca vai para mensagem
de erro nem para log. A semente do finance_demo dá as contas ao dono provisório, e a adoção as passa
com as edições dele, para que o dicionário e as contas sigam da mesma pessoa.

O apelido de um investimento (df-jppv.2) é a tabela `apelidos_investimento` (pessoa, holding_uuid ->
apelido): o nome que a pessoa dá a um holding, no lugar do que o banco manda. É uma edição dela como as
outras: sobe a versão dela, faz dela dona de edições e passa na adoção; só não existia antes das pessoas.

As decisões de existência (df-5exw.9) são a tabela `decisoes`: a resposta da pessoa a um caso da fila de
lançamentos suspeitos ("não é real", "é real", "são o mesmo"), com o motivo do caso e o estado (status e
valor) que ela viu. "É real" vale só contra o motivo respondido, então um lançamento pode ter um por motivo;
"não é real" e "são o mesmo" são um só por lançamento e trocam o que ele tinha. São edições dela como as
outras; o pipeline as lê com `ler_decisoes`.

O histórico (df-1jt6e) é a tabela `historico`: quem mudou o quê, com o antes e o depois, em cada mudança de
categoria, correção ou dono de conta, na mesma transação da mudança. Só se acrescenta (gatilhos do SQLite).
"""
import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import polars as pl

from ninho.financas.regras.classificacao import TIPOS_ENTRADA, TIPOS_SAIDA

# Os Tipos que uma categoria pode ter (df-8uck): um Tipo fora das listas faria a regra não se
# aplicar a nenhuma linha, sem aviso.
TIPOS = TIPOS_SAIDA + TIPOS_ENTRADA

# No banco do app cada módulo põe o seu prefixo nas tabelas (server-modules.md, "Tables"; df-oh8va).
PREFIXO = "financas_"
T_CATEGORIAS = f"{PREFIXO}categorias"
T_MAPEAMENTO = f"{PREFIXO}mapeamento"
T_CORRECOES = f"{PREFIXO}correcoes"
T_EXPLICACOES = f"{PREFIXO}explicacoes"
T_VERSAO = f"{PREFIXO}versao"
T_DONOS = f"{PREFIXO}contas_donos"
T_APELIDOS = f"{PREFIXO}apelidos_investimento"
T_DECISOES = f"{PREFIXO}decisoes"
T_HISTORICO = f"{PREFIXO}historico"
APELIDO_MAXIMO = 80

# O que a pessoa decide sobre um lançamento da fila (df-5exw, R4): que ele não existe, que existe (vale só
# contra o motivo a que respondeu) ou que é o mesmo que outro lançamento (`mesmo_que`, o que fica).
NAO_E_REAL, E_REAL, SAO_O_MESMO = "nao_e_real", "e_real", "sao_o_mesmo"
DECISOES = (NAO_E_REAL, E_REAL, SAO_O_MESMO)
SCHEMA_DECISOES = {"transacao_id": pl.String, "decisao": pl.String, "mesmo_que": pl.String,
                   "motivo_respondido": pl.String, "status_visto": pl.String, "valor_visto": pl.Float64,
                   "decidido_em": pl.String}

# Colunas no banco -> colunas no DataFrame (o v3 chama a coluna de "Tipo").
COLS_DICIONARIO = {"subcategoria": "subcategoria", "categoria": "categoria", "tipo": "Tipo"}
COLS_MAPEAMENTO = {"padrao": "padrao", "subcategoria": "subcategoria"}
COLS_CORRECOES = {"transacao_id": "transacao_id", "subcategoria": "subcategoria"}
SCHEMA_EXPLICACOES = {"conta": pl.String, "ate": pl.String, "diferenca": pl.Float64, "motivo": pl.String}

# Um dono que ninguém escolheu: quem escreve sem conhecer pessoas (`pessoa` None) grava num banco que ainda não tem dono (esquema antigo, ou vazio), e a carga inicial do finance_demo
# semeia um banco sem ninho. As linhas ficam deste dono até o ninho abrir o banco com a pessoa que tem o
# módulo finanças: a abertura passa tudo para ela (`_adotar`).
DONO_PROVISORIO = "provisorio"
_ESCRITA = "BEGIN IMMEDIATE"  # a trava de escrita vem antes de ler, para ninguém gravar no meio

_TABELAS = (
    f"""CREATE TABLE IF NOT EXISTS {T_CATEGORIAS} (
    pessoa       TEXT NOT NULL,
    subcategoria TEXT NOT NULL,
    categoria    TEXT,
    tipo         TEXT,
    PRIMARY KEY (pessoa, subcategoria)
)""",
    f"""CREATE TABLE IF NOT EXISTS {T_MAPEAMENTO} (
    pessoa       TEXT NOT NULL,
    padrao       TEXT NOT NULL,
    subcategoria TEXT NOT NULL,
    PRIMARY KEY (pessoa, padrao)
)""",
    f"""CREATE TABLE IF NOT EXISTS {T_CORRECOES} (
    pessoa       TEXT NOT NULL,
    transacao_id TEXT NOT NULL,
    subcategoria TEXT NOT NULL,
    PRIMARY KEY (pessoa, transacao_id)
)""",
    # Divergências da conferência pelo saldo que o dono explicou (df-y26v): um intervalo (conta = account_uuid,
    # ate = o fim do intervalo em ISO UTC), a diferença que ele tinha na marcação e o motivo. A conferência só o
    # mostra como explicado enquanto a diferença for essa: dinheiro novo no intervalo volta a acusar.
    f"""CREATE TABLE IF NOT EXISTS {T_EXPLICACOES} (
    pessoa    TEXT NOT NULL,
    conta     TEXT NOT NULL,
    ate       TEXT NOT NULL,
    diferenca REAL NOT NULL,
    motivo    TEXT NOT NULL,
    PRIMARY KEY (pessoa, conta, ate)
)""",
    # Uma linha por pessoa: quem grava nas tabelas acima soma 1 em `numero` na mesma transação. O classify
    # grava a versão que leu em curated.edicao_aplicada; a tela compara as duas (df-cns.8).
    f"""CREATE TABLE IF NOT EXISTS {T_VERSAO} (
    pessoa     TEXT PRIMARY KEY NOT NULL,
    numero     INTEGER NOT NULL,
    editado_em TEXT
)""",
    # De quem é cada conta (df-8x0m.23.6.8.3): nasceu já com pessoas, então não entra na migração
    # (`_NOMES`), e ter contas não faz de ninguém o dono das edições (`dono_unico`). A adoção passa as do
    # dono provisório (`_ADOTADAS`).
    f"""CREATE TABLE IF NOT EXISTS {T_DONOS} (
    account_uuid TEXT PRIMARY KEY NOT NULL,
    pessoa       TEXT NOT NULL
)""",
    # O apelido que a pessoa deu a um holding (df-jppv.2). Nasceu já com pessoas: não entra na migração.
    f"""CREATE TABLE IF NOT EXISTS {T_APELIDOS} (
    pessoa       TEXT NOT NULL,
    holding_uuid TEXT NOT NULL,
    apelido      TEXT NOT NULL,
    PRIMARY KEY (pessoa, holding_uuid)
)""",
    # A decisão da pessoa sobre um caso da fila (df-5exw.9): o lançamento e o motivo a que respondeu. Um
    # lançamento tem ou um "é real" por motivo ou um só "não é real"/"são o mesmo" (`salvar_decisao`).
    # O estado visto (status, valor) é o do caso quando ela decidiu: se mudar, a decisão deixa de valer.
    # O status pode faltar (o raw só acusa status nulo como suspeito).
    # Nasceu com prefixo e com pessoas: fora da migração e do prefixo (`_TODAS`).
    f"""CREATE TABLE IF NOT EXISTS {T_DECISOES} (
    pessoa            TEXT NOT NULL,
    transacao_id      TEXT NOT NULL,
    decisao           TEXT NOT NULL,
    mesmo_que         TEXT,
    motivo_respondido TEXT NOT NULL,
    status_visto      TEXT,
    valor_visto       REAL NOT NULL,
    decidido_em       TEXT NOT NULL,
    PRIMARY KEY (pessoa, transacao_id, motivo_respondido)
)""",
    # Quem mudou o quê (df-1jt6e): uma linha por mudança de categoria, correção ou dono de conta, gravada na
    # transação da própria mudança. `pessoa` é de quem são os dados mudados; `autor`, o id de quem mudou (None:
    # o comando do servidor); sem chave estrangeira, a linha fica se a pessoa sair. `antes` e `depois` são
    # JSON (None: não existia, ou deixou de existir). Só se acrescenta: os gatilhos recusam mudar ou apagar.
    # Não é uma edição (não sobe versão nem faz dono) e a adoção não a passa (`_ADOTADAS`).
    f"""CREATE TABLE IF NOT EXISTS {T_HISTORICO} (
    id     INTEGER PRIMARY KEY,
    pessoa TEXT NOT NULL,
    autor  TEXT,
    quando TEXT NOT NULL,
    o_que  TEXT NOT NULL,
    chave  TEXT NOT NULL,
    antes  TEXT,
    depois TEXT
)""",
    *(f"""CREATE TRIGGER IF NOT EXISTS {T_HISTORICO}_sem_{acao} BEFORE {acao.upper()} ON {T_HISTORICO}
BEGIN SELECT RAISE(ABORT, 'o histórico só aceita acréscimo'); END""" for acao in ("update", "delete")),
)
_NOMES = (T_CATEGORIAS, T_MAPEAMENTO, T_CORRECOES, T_EXPLICACOES, T_VERSAO)
_TODAS = (*_NOMES, T_DONOS, T_APELIDOS)
# As tabelas com as edições de uma pessoa: ter linha numa delas faz dela dona de edições.
_EDITAVEIS = (*_NOMES[:-1], T_APELIDOS, T_DECISOES)
# O que a adoção passa do dono provisório para a pessoa (a versão, à parte: a soma mais 1).
_ADOTADAS = (*_EDITAVEIS, T_DONOS)
# As colunas de cada tabela no esquema de antes das pessoas, na ordem em que eram lidas.
_ANTIGAS = {
    T_CATEGORIAS: ("subcategoria", "categoria", "tipo"),
    T_MAPEAMENTO: ("padrao", "subcategoria"),
    T_CORRECOES: ("transacao_id", "subcategoria"),
    T_EXPLICACOES: ("conta", "ate", "diferenca", "motivo"),
    T_VERSAO: ("numero", "editado_em"),
}


class Recusa(ValueError):
    """Gravação recusada, com a mensagem para a tela. `motivo`: "invalido" (o pedido em si está
    errado), "conflito" (choca com o que já está no banco) ou "ausente" (a linha não existe)."""

    def __init__(self, motivo: str, mensagem: str) -> None:
        super().__init__(mensagem)
        self.motivo = motivo


def _criar(conn: sqlite3.Connection) -> None:
    for tabela in _TABELAS:
        conn.execute(tabela)


def _tem_tabela(conn: sqlite3.Connection, tabela: str) -> bool:
    achada = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (tabela,))
    return achada.fetchone() is not None


def _tem_pessoa(conn: sqlite3.Connection, tabela: str) -> bool:
    """Se a tabela já é a de depois das pessoas (a tabela que falta não é nem antiga nem nova)."""
    return any(coluna[1] == "pessoa" for coluna in conn.execute(f"PRAGMA table_info({tabela})"))


def _sem_prefixo(conn: sqlite3.Connection) -> list[str]:
    """As tabelas das edições que o banco ainda tem com o nome de antes do prefixo."""
    return [t for t in _TODAS if _tem_tabela(conn, t.removeprefix(PREFIXO))]


def _prefixar(conn: sqlite3.Connection) -> None:
    """Dá o prefixo do módulo às tabelas que ainda não o têm, numa transação só. Um banco com a mesma
    tabela nos dois nomes não tem como juntar sem escolher: recusa e fica como estava."""
    with conn:
        conn.execute(_ESCRITA)
        for tabela in _sem_prefixo(conn):
            if _tem_tabela(conn, tabela):
                raise Recusa("conflito", f"o banco tem a tabela {tabela} com e sem o prefixo {PREFIXO}")
            conn.execute(f"ALTER TABLE {tabela.removeprefix(PREFIXO)} RENAME TO {tabela}")


def _antigo(conn: sqlite3.Connection) -> bool:
    """Se alguma tabela ainda é a de antes das pessoas: existe e não tem a coluna `pessoa`."""
    return any(not _tem_pessoa(conn, t) and conn.execute(f"PRAGMA table_info({t})").fetchone()
               for t in _NOMES)


def _herdeiro(financistas: list[str] | None, o_que: str) -> str:
    """A pessoa que fica com as linhas que ainda não têm dono: sem lista (quem não conhece pessoas) é o
    dono provisório; com a lista, a única pessoa com o módulo finanças, e com outro número recusa."""
    if financistas is None:
        return DONO_PROVISORIO
    if len(financistas) != 1:
        raise Recusa("conflito", f"{o_que}, mas há {len(financistas)} pessoas com o módulo finanças e ele só "
                                 "passa para uma: deixe só uma com o módulo (python -m ninho pessoas modulos "
                                 "<nome> ...) até o banco ser adotado")
    return financistas[0]


def _migrar(conn: sqlite3.Connection, herdeiro: str) -> None:
    """Do esquema de antes das pessoas para o de agora, numa transação só: um erro não deixa nada pela
    metade. Todas as linhas passam a ser de `herdeiro`; a linha única de `versao` é a versão dele."""
    with conn:
        conn.execute(_ESCRITA)
        if not _antigo(conn):   # outro abridor migrou enquanto esperávamos o bloqueio
            return
        existentes = [t for t in _NOMES if conn.execute(f"PRAGMA table_info({t})").fetchone()]
        for tabela in existentes:
            conn.execute(f"ALTER TABLE {tabela} RENAME TO {tabela}_antiga")
        _criar(conn)
        for tabela in existentes:
            colunas = ", ".join(_ANTIGAS[tabela])
            conn.execute(f"INSERT INTO {tabela} (pessoa, {colunas}) SELECT ?, {colunas} FROM {tabela}_antiga ORDER BY rowid",  # noqa: S608 -- nomes constantes do módulo
                         (herdeiro,))
            conn.execute(f"DROP TABLE {tabela}_antiga")


def _adotar(conn: sqlite3.Connection, herdeiro: str) -> None:
    """As linhas do dono provisório passam para `herdeiro`, numa transação só. A versão dele vira a soma
    das duas mais 1: maior que a de antes dele, então nunca igual à que o pipeline aplicou para ele, e as
    edições juntas não são as de nenhuma das duas, então a aplicada deixa de valer. Sem o mais 1, uma
    semente do provisório (versão 0, a do finance_demo) deixaria a versão dele igual à aplicada e nada
    pediria aplicar, com as tabelas publicadas ainda do provisório (df-8x0m.23.6.8.26). Se ele já tem
    linhas com a mesma chave não há como juntar sem escolher, e recusa."""
    try:
        with conn:
            conn.execute(_ESCRITA)
            for tabela in _ADOTADAS:
                conn.execute(f"UPDATE {tabela} SET pessoa = ? WHERE pessoa = ?", (herdeiro, DONO_PROVISORIO))  # noqa: S608 -- tabela é constante do módulo
            conn.execute(
                f"INSERT INTO {T_VERSAO} (pessoa, numero, editado_em) "  # noqa: S608 -- tabela é constante do módulo
                f"SELECT ?, coalesce(max(numero), 0) + 1, max(editado_em) FROM {T_VERSAO} WHERE pessoa = ? "
                "ON CONFLICT(pessoa) DO UPDATE SET numero = numero + excluded.numero, "
                "editado_em = coalesce(max(editado_em, excluded.editado_em), editado_em, excluded.editado_em)",
                (herdeiro, DONO_PROVISORIO))
            conn.execute(f"DELETE FROM {T_VERSAO} WHERE pessoa = ?", (DONO_PROVISORIO,))  # noqa: S608 -- tabela é constante do módulo
    except sqlite3.IntegrityError as erro:
        raise Recusa("conflito", "o dono provisório e a pessoa têm linhas com a mesma chave: "
                                 "as edições de uma não cabem nas da outra sem escolher") from erro


def _tem_dono(conn: sqlite3.Connection, dono: str) -> bool:
    return any(conn.execute(f"SELECT 1 FROM {t} WHERE pessoa = ? LIMIT 1", (dono,)).fetchone()  # noqa: S608 -- tabela é constante do módulo
               for t in (*_ADOTADAS, T_VERSAO))


def abrir(caminho: Path, financistas: list[str] | None = None) -> sqlite3.Connection:
    """Abre o banco para escrita, criando o arquivo e o esquema se faltarem, dá o prefixo do módulo às
    tabelas que ainda não o têm e migra um banco no esquema de antes das pessoas. `financistas`: os ids das pessoas com o módulo finanças, para quem conhece
    pessoas (o servidor do ninho); com ela, as linhas sem dono vão para a única pessoa da lista, e com
    outro número `Recusa` (as linhas ficam como estavam; o prefixo, já dado, fica). Sem ela (a carga inicial), as linhas
    antigas ficam do dono provisório."""
    Path(caminho).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(caminho)
    try:
        if _sem_prefixo(conn):   # só então a trava de escrita: uma leitura do servidor não espera por ela
            _prefixar(conn)
        if _antigo(conn):
            _migrar(conn, _herdeiro(financistas, "o banco de edições ainda é de antes das pessoas"))
        else:
            with conn:
                _criar(conn)
        if financistas is not None and _tem_dono(conn, DONO_PROVISORIO):
            _adotar(conn, _herdeiro(financistas, "o banco tem edições do app do PC, sem dono"))
    except BaseException:
        conn.close()
        raise
    return conn


def abrir_leitura(caminho: Path) -> sqlite3.Connection:
    """Abre o banco só para leitura: é a abertura do ETL, que nunca escreve nele (df-8x0m.23.13.3).
    Uma gravação por esta conexão levanta sqlite3.OperationalError. Sem arquivo ainda (ninguém
    editou nem semeou), devolve um banco vazio em memória com o mesmo esquema: nada a ler, e nada
    é criado em disco."""
    caminho = Path(caminho)
    if not caminho.is_file():
        conn = sqlite3.connect(":memory:")
        _criar(conn)
        conn.execute("PRAGMA query_only = ON")
        return conn
    # absolute(), não resolve(): resolve() troca uma unidade mapeada pelo caminho de rede, e o SQLite
    # recusa um URI com servidor.
    conn = sqlite3.connect(f"{caminho.absolute().as_uri()}?mode=ro", uri=True)
    if _sem_prefixo(conn):   # ler pelos nomes novos daria "sem edições", em silêncio
        conn.close()
        raise RuntimeError(f"as tabelas das edições em {caminho} ainda estão sem o prefixo {PREFIXO}: "
                           "quem as renomeia é a abertura de escrita (abra as finanças no ninho uma vez)")
    return conn


class VariasPessoas(Recusa):
    """O banco tem edições de mais de uma pessoa e quem pergunta ainda não sabe de quem é cada coisa
    (quem escreve sem conhecer pessoas, e os apelidos do dim_investment até df-8x0m.23.6.8.13)."""

    def __init__(self, donos: list[str]) -> None:
        super().__init__("conflito", f"o banco de edições tem edições de {len(donos)} pessoas e este passo "
                                     "ainda trabalha com uma só")


def dono_unico(conn: sqlite3.Connection) -> str | None:
    """A única pessoa que tem linhas nas tabelas editáveis (a versão sozinha não faz dono: quem apagou tudo
    deixa só a linha dela); None se ninguém tem, ou se o banco ainda é o de antes das
    pessoas (lê-se como antes, tudo de uma pessoa só). Com duas ou mais levanta `VariasPessoas`."""
    donos = sorted({dono for tabela in _EDITAVEIS if _tem_pessoa(conn, tabela)
                    for (dono,) in conn.execute(f"SELECT DISTINCT pessoa FROM {tabela}")})  # noqa: S608 -- tabela é constante do módulo
    if len(donos) > 1:
        raise VariasPessoas(donos)
    return donos[0] if donos else None


def dono_ou_provisorio(conn: sqlite3.Connection) -> str:
    """Para quem escreve sem conhecer pessoas: a única pessoa que o banco tem, ou o dono provisório."""
    return dono_unico(conn) or DONO_PROVISORIO


@contextmanager
def retrato(conn: sqlite3.Connection) -> Iterator[None]:
    """Uma leitura num instante só: até sair, tudo o que se ler vem do mesmo retrato do banco. Sem isso
    uma migração, adoção ou edição no meio das leituras daria donos, edições e versões que não andam
    juntos, em silêncio."""
    conn.execute("BEGIN")
    try:
        yield
    finally:
        conn.rollback()


@contextmanager
def leitura_consistente(conn: sqlite3.Connection) -> Iterator[str | None]:
    """O `retrato`, entregando `dono_unico`: para quem ainda lê as edições de uma pessoa só."""
    with retrato(conn):
        yield dono_unico(conn)


def _de(conn: sqlite3.Connection, tabela: str, pessoa: str | None) -> tuple[str, tuple]:
    """O filtro de uma leitura: as linhas da pessoa; num banco ainda no esquema antigo, todas."""
    return (" WHERE pessoa = ?", (pessoa,)) if _tem_pessoa(conn, tabela) else ("", ())


def _ler(conn: sqlite3.Connection, tabela: str, colunas: dict[str, str], pessoa: str | None) -> pl.DataFrame:
    filtro, args = _de(conn, tabela, pessoa)
    sql = f"SELECT {', '.join(colunas)} FROM {tabela}{filtro} ORDER BY rowid"  # noqa: S608 -- nomes vêm das constantes do módulo
    rows = conn.execute(sql, args).fetchall()
    return pl.DataFrame(rows, schema={alvo: pl.String for alvo in colunas.values()}, orient="row")


def ler_dicionario(conn: sqlite3.Connection, pessoa: str | None) -> pl.DataFrame:
    return _ler(conn, T_CATEGORIAS, COLS_DICIONARIO, pessoa)


def ler_mapeamento(conn: sqlite3.Connection, pessoa: str | None) -> pl.DataFrame:
    return _ler(conn, T_MAPEAMENTO, COLS_MAPEAMENTO, pessoa)


def ler_correcoes(conn: sqlite3.Connection, pessoa: str | None) -> pl.DataFrame:
    return _ler(conn, T_CORRECOES, COLS_CORRECOES, pessoa)


def ler_explicacoes(conn: sqlite3.Connection, pessoa: str | None) -> pl.DataFrame:
    filtro, args = _de(conn, T_EXPLICACOES, pessoa)
    rows = conn.execute(f"SELECT {', '.join(SCHEMA_EXPLICACOES)} FROM {T_EXPLICACOES}{filtro} ORDER BY rowid", args).fetchall()  # noqa: S608 -- nomes vêm das constantes do módulo
    return pl.DataFrame(rows, schema=SCHEMA_EXPLICACOES, orient="row")


def ler_versao(conn: sqlite3.Connection, pessoa: str | None) -> int:
    """Quantas gravações as tabelas editáveis da pessoa já tiveram (0 antes da primeira). No esquema
    antigo, a versão única do banco."""
    if _tem_pessoa(conn, T_VERSAO):
        row = conn.execute(f"SELECT numero FROM {T_VERSAO} WHERE pessoa = ?", (pessoa,)).fetchone()  # noqa: S608 -- tabela é constante do módulo
    else:
        row = conn.execute(f"SELECT numero FROM {T_VERSAO} WHERE id = 1").fetchone()  # noqa: S608 -- tabela é constante do módulo
    return row[0] if row else 0


def ler_versoes(conn: sqlite3.Connection) -> dict[str | None, int]:
    """pessoa -> a versão dela, de toda pessoa que já gravou. No esquema antigo, a versão única do banco,
    de ninguém (None)."""
    if _tem_pessoa(conn, T_VERSAO):
        return dict(conn.execute(f"SELECT pessoa, numero FROM {T_VERSAO} ORDER BY pessoa"))  # noqa: S608 -- tabela é constante do módulo
    row = conn.execute(f"SELECT numero FROM {T_VERSAO} WHERE id = 1").fetchone()  # noqa: S608 -- tabela é constante do módulo
    return {None: row[0]} if row else {}


def exigir_categorias(conn: sqlite3.Connection) -> None:
    """Erro se ninguém tem categoria: a carga inicial não rodou, e rotear sem dicionário classificaria
    tudo pelo padrão do lado, em silêncio. A lista de uma pessoa nova, essa sim, começa vazia."""
    if conn.execute(f"SELECT 1 FROM {T_CATEGORIAS} LIMIT 1").fetchone() is None:  # noqa: S608 -- tabela é constante do módulo
        raise RuntimeError(
            f"tabela {T_CATEGORIAS!r} vazia — rode carga_inicial_edicao.py neste workspace"
        )


def _inserir_se_vazia(conn: sqlite3.Connection, pessoa: str, tabela: str, colunas: dict[str, str],
                      df: pl.DataFrame) -> int:
    if conn.execute(f"SELECT COUNT(*) FROM {tabela} WHERE pessoa = ?", (pessoa,)).fetchone()[0] > 0:  # noqa: S608 -- tabela é constante do módulo
        return 0
    sql = f"INSERT INTO {tabela} (pessoa, {', '.join(colunas)}) VALUES (?, {', '.join('?' * len(colunas))})"  # noqa: S608 -- nomes constantes e valores por parâmetro
    conn.executemany(sql, [(pessoa, *linha) for linha in df.select(list(colunas.values())).rows()])
    return df.height


def carga_inicial(conn: sqlite3.Connection, pessoa: str, dicionario: pl.DataFrame,
                  mapeamento: pl.DataFrame) -> tuple[int, int]:
    """Grava cada tabela da pessoa só se estiver vazia (nunca sobrescreve edição). Devolve quantas linhas
    entraram em cada uma. Tudo numa transação: um erro não deixa carga pela metade."""
    with conn:
        n_dic = _inserir_se_vazia(conn, pessoa, T_CATEGORIAS, COLS_DICIONARIO, dicionario)
        n_map = _inserir_se_vazia(conn, pessoa, T_MAPEAMENTO, COLS_MAPEAMENTO, mapeamento)
    return n_dic, n_map


# --- escrita (servidor do ninho, carga inicial) --------------------------------------------------------

_CAMPO_SUBCATEGORIA = "a subcategoria"


def _texto(valor: str | None, campo: str) -> str:
    texto = (valor or "").strip()
    if not texto:
        raise Recusa("invalido", f"{campo} não pode ficar vazio")
    return texto


def _subir_versao(conn: sqlite3.Connection, pessoa: str) -> None:
    conn.execute(
        f"INSERT INTO {T_VERSAO} (pessoa, numero, editado_em) VALUES (?, 1, ?) "  # noqa: S608 -- tabela é constante do módulo
        "ON CONFLICT(pessoa) DO UPDATE SET numero = numero + 1, editado_em = excluded.editado_em",
        (pessoa, datetime.now(UTC).isoformat(timespec="seconds")),
    )


@contextmanager
def _gravacao(conn: sqlite3.Connection, pessoa: str | None) -> Iterator[str]:
    """Uma gravação da pessoa: BEGIN IMMEDIATE (a checagem e a escrita não deixam outro escritor entrar no
    meio), o corpo e a versão dela somada; uma exceção desfaz tudo. `pessoa` None é quem não conhece
    pessoas (a carga inicial): a única que o banco tem, escolhida já dentro da transação, para que uma
    adoção do ninho não caia entre a escolha e a escrita. Entrega a pessoa da gravação."""
    with conn:
        conn.execute(_ESCRITA)
        pessoa = dono_ou_provisorio(conn) if pessoa is None else pessoa
        yield pessoa
        _subir_versao(conn, pessoa)


def _registrar(conn: sqlite3.Connection, pessoa: str, autor: str | None, o_que: str, chave: str,  # noqa: PLR0913 -- os campos da linha do histórico
               antes: dict | None, depois: dict | None) -> None:
    """Uma linha do histórico, na transação da gravação; nada quando o valor não mudou."""
    if antes == depois:
        return
    conn.execute(
        f"INSERT INTO {T_HISTORICO} (pessoa, autor, quando, o_que, chave, antes, depois) VALUES (?, ?, ?, ?, ?, ?, ?)",  # noqa: S608 -- tabela é constante do módulo
        (pessoa, autor, datetime.now(UTC).isoformat(timespec="seconds"), o_que, chave,
         *(None if valor is None else json.dumps(valor, ensure_ascii=False) for valor in (antes, depois))))


def ler_historico(conn: sqlite3.Connection, pessoa: str) -> list[dict]:
    """O que mudou nos dados da pessoa, do mais novo ao mais velho (`id`, `quando`, `autor`, `o_que`, `chave`,
    `antes`, `depois`). Só o servidor lê, depois da abertura de escrita que cria a tabela."""
    linhas = conn.execute(f"SELECT id, quando, autor, o_que, chave, antes, depois FROM {T_HISTORICO} "  # noqa: S608 -- tabela é constante do módulo
                          "WHERE pessoa = ? ORDER BY id DESC", (pessoa,))
    return [{"id": id_, "quando": quando, "autor": autor, "o_que": o_que, "chave": chave,
             "antes": antes and json.loads(antes), "depois": depois and json.loads(depois)}
            for id_, quando, autor, o_que, chave, antes, depois in linhas]


def _categoria(conn: sqlite3.Connection, pessoa: str, subcategoria: str) -> dict | None:
    linha = conn.execute(f"SELECT categoria, tipo FROM {T_CATEGORIAS} WHERE pessoa = ? AND subcategoria = ?",  # noqa: S608 -- tabela é constante do módulo
                         (pessoa, subcategoria)).fetchone()
    return linha and {"subcategoria": subcategoria, "categoria": linha[0], "tipo": linha[1]}


def _correcao(conn: sqlite3.Connection, pessoa: str, transacao_id: str) -> dict | None:
    linha = conn.execute(f"SELECT subcategoria FROM {T_CORRECOES} WHERE pessoa = ? AND transacao_id = ?",  # noqa: S608 -- tabela é constante do módulo
                         (pessoa, transacao_id)).fetchone()
    return linha and {"subcategoria": linha[0]}


def _existe(conn: sqlite3.Connection, pessoa: str, tabela: str, coluna: str, valor: str) -> bool:
    sql = f"SELECT 1 FROM {tabela} WHERE pessoa = ? AND {coluna} = ?"  # noqa: S608 -- nomes constantes do módulo
    return conn.execute(sql, (pessoa, valor)).fetchone() is not None


def _exigir_subcategoria(conn: sqlite3.Connection, pessoa: str, subcategoria: str) -> None:
    if not _existe(conn, pessoa, T_CATEGORIAS, "subcategoria", subcategoria):
        raise Recusa("invalido", f"a subcategoria {subcategoria!r} não está no dicionário")


def salvar_categoria(conn: sqlite3.Connection, pessoa: str | None, antiga: str | None, subcategoria: str,  # noqa: PLR0913 -- a pessoa se soma às cinco do registro
                     categoria: str, tipo: str) -> None:
    """Cria (antiga None) ou altera a categoria `antiga` da pessoa. Renomear leva junto as regras e as
    correções dela que apontam para ela."""
    subcategoria = _texto(subcategoria, _CAMPO_SUBCATEGORIA)
    categoria = _texto(categoria, "a categoria")
    if tipo not in TIPOS:
        raise Recusa("invalido", f"Tipo {tipo!r} fora da lista: {', '.join(TIPOS)}")
    with _gravacao(conn, pessoa) as pessoa:
        anterior = None if antiga is None else _categoria(conn, pessoa, antiga)
        if antiga is not None and anterior is None:
            raise Recusa("ausente", f"a subcategoria {antiga!r} não existe")
        if subcategoria != antiga and _existe(conn, pessoa, T_CATEGORIAS, "subcategoria", subcategoria):
            raise Recusa("conflito", f"a subcategoria {subcategoria!r} já existe")
        if antiga is None:
            conn.execute(f"INSERT INTO {T_CATEGORIAS} (pessoa, subcategoria, categoria, tipo) VALUES (?, ?, ?, ?)",  # noqa: S608 -- tabela é constante do módulo
                         (pessoa, subcategoria, categoria, tipo))
        else:
            conn.execute(f"UPDATE {T_CATEGORIAS} SET subcategoria = ?, categoria = ?, tipo = ? "  # noqa: S608 -- tabela é constante do módulo
                         "WHERE pessoa = ? AND subcategoria = ?", (subcategoria, categoria, tipo, pessoa, antiga))
            for tabela in (T_MAPEAMENTO, T_CORRECOES):
                conn.execute(f"UPDATE {tabela} SET subcategoria = ? WHERE pessoa = ? AND subcategoria = ?",  # noqa: S608 -- tabela é constante do módulo
                             (subcategoria, pessoa, antiga))
        _registrar(conn, pessoa, pessoa, "categoria", subcategoria, anterior,
                   {"subcategoria": subcategoria, "categoria": categoria, "tipo": tipo})


def excluir_categoria(conn: sqlite3.Connection, pessoa: str | None, subcategoria: str) -> None:
    """Recusa excluir uma subcategoria que alguma regra ou correção da pessoa usa."""
    with _gravacao(conn, pessoa) as pessoa:
        anterior = _categoria(conn, pessoa, subcategoria)
        if anterior is None:
            raise Recusa("ausente", f"a subcategoria {subcategoria!r} não existe")
        usos = []
        for tabela, nome in ((T_MAPEAMENTO, "regra(s)"), (T_CORRECOES, "correção(ões)")):
            n = conn.execute(f"SELECT COUNT(*) FROM {tabela} WHERE pessoa = ? AND subcategoria = ?",  # noqa: S608 -- tabela é constante do módulo
                             (pessoa, subcategoria)).fetchone()[0]
            if n:
                usos.append(f"{n} {nome}")
        if usos:
            raise Recusa("conflito", f"a subcategoria {subcategoria!r} está em uso: {' e '.join(usos)}")
        conn.execute(f"DELETE FROM {T_CATEGORIAS} WHERE pessoa = ? AND subcategoria = ?", (pessoa, subcategoria))  # noqa: S608 -- tabela é constante do módulo
        _registrar(conn, pessoa, pessoa, "categoria", subcategoria, anterior, None)


def salvar_regra(conn: sqlite3.Connection, pessoa: str | None, antigo: str | None, padrao: str, subcategoria: str) -> None:
    """Cria (antigo None) ou altera a regra `antigo` da pessoa. O padrão é único sem diferenciar maiúsculas,
    porque o ETL compara em maiúsculas: duas regras iguais assim empatariam em silêncio."""
    if not (padrao or "").strip():
        raise Recusa("invalido", "o padrão não pode ficar vazio")
    if padrao != padrao.strip():
        raise Recusa("invalido", "o padrão não pode começar nem terminar com espaço")
    subcategoria = _texto(subcategoria, _CAMPO_SUBCATEGORIA)
    with _gravacao(conn, pessoa) as pessoa:
        if antigo is not None and not _existe(conn, pessoa, T_MAPEAMENTO, "padrao", antigo):
            raise Recusa("ausente", f"a regra {antigo!r} não existe")
        _exigir_subcategoria(conn, pessoa, subcategoria)
        outros = [p for (p,) in conn.execute(f"SELECT padrao FROM {T_MAPEAMENTO} WHERE pessoa = ?", (pessoa,)) if p != antigo]  # noqa: S608 -- tabela é constante do módulo
        igual = next((p for p in outros if p.upper() == padrao.upper()), None)
        if igual is not None:
            raise Recusa("conflito", f"já existe a regra {igual!r} (maiúsculas não contam)")
        if antigo is None:
            conn.execute(f"INSERT INTO {T_MAPEAMENTO} (pessoa, padrao, subcategoria) VALUES (?, ?, ?)",  # noqa: S608 -- tabela é constante do módulo
                         (pessoa, padrao, subcategoria))
        else:
            conn.execute(f"UPDATE {T_MAPEAMENTO} SET padrao = ?, subcategoria = ? WHERE pessoa = ? AND padrao = ?",  # noqa: S608 -- tabela é constante do módulo
                         (padrao, subcategoria, pessoa, antigo))


def excluir_regra(conn: sqlite3.Connection, pessoa: str | None, padrao: str) -> None:
    with _gravacao(conn, pessoa) as pessoa:
        if conn.execute(f"DELETE FROM {T_MAPEAMENTO} WHERE pessoa = ? AND padrao = ?", (pessoa, padrao)).rowcount == 0:  # noqa: S608 -- tabela é constante do módulo
            raise Recusa("ausente", f"a regra {padrao!r} não existe")


def salvar_correcao(conn: sqlite3.Connection, pessoa: str | None, transacao_id: str, subcategoria: str) -> None:
    """Cria ou troca a correção de uma transação da pessoa. Se a transação existe é o backend que confere:
    este módulo não lê o curated."""
    transacao_id = _texto(transacao_id, "o id da transação")
    subcategoria = _texto(subcategoria, _CAMPO_SUBCATEGORIA)
    with _gravacao(conn, pessoa) as pessoa:
        _exigir_subcategoria(conn, pessoa, subcategoria)
        anterior = _correcao(conn, pessoa, transacao_id)
        conn.execute(
            f"INSERT INTO {T_CORRECOES} (pessoa, transacao_id, subcategoria) VALUES (?, ?, ?) "  # noqa: S608 -- tabela é constante do módulo
            "ON CONFLICT(pessoa, transacao_id) DO UPDATE SET subcategoria = excluded.subcategoria",
            (pessoa, transacao_id, subcategoria),
        )
        _registrar(conn, pessoa, pessoa, "correcao", transacao_id, anterior, {"subcategoria": subcategoria})


def excluir_correcao(conn: sqlite3.Connection, pessoa: str | None, transacao_id: str) -> None:
    with _gravacao(conn, pessoa) as pessoa:
        anterior = _correcao(conn, pessoa, transacao_id)
        if anterior is None:
            raise Recusa("ausente", "essa transação não tem correção")
        conn.execute(f"DELETE FROM {T_CORRECOES} WHERE pessoa = ? AND transacao_id = ?", (pessoa, transacao_id))  # noqa: S608 -- tabela é constante do módulo
        _registrar(conn, pessoa, pessoa, "correcao", transacao_id, anterior, None)


def salvar_explicacao(conn: sqlite3.Connection, pessoa: str | None, conta: str, ate: str, diferenca: float,  # noqa: PLR0913 -- a pessoa se soma às cinco do registro
                      motivo: str) -> None:
    """Marca (ou remarca) o intervalo (conta, ate) da conferência pelo saldo como divergência explicada pela
    pessoa. Se o intervalo existe, e qual a diferença dele, é o backend que confere: este módulo não lê o curated."""
    conta = _texto(conta, "a conta")
    ate = _texto(ate, "o fim do intervalo")
    motivo = _texto(motivo, "o motivo")
    with _gravacao(conn, pessoa) as pessoa:
        conn.execute(
            f"INSERT INTO {T_EXPLICACOES} (pessoa, conta, ate, diferenca, motivo) VALUES (?, ?, ?, ?, ?) "  # noqa: S608 -- tabela é constante do módulo
            "ON CONFLICT(pessoa, conta, ate) DO UPDATE SET diferenca = excluded.diferenca, motivo = excluded.motivo",
            (pessoa, conta, ate, diferenca, motivo),
        )


def excluir_explicacao(conn: sqlite3.Connection, pessoa: str | None, conta: str, ate: str) -> None:
    with _gravacao(conn, pessoa) as pessoa:
        if conn.execute(f"DELETE FROM {T_EXPLICACOES} WHERE pessoa = ? AND conta = ? AND ate = ?", (pessoa, conta, ate)).rowcount == 0:  # noqa: S608 -- tabela é constante do módulo
            raise Recusa("ausente", "esse intervalo não está marcado como explicado")


# --- apelido de um investimento ------------------------------------------------------------------------


def ler_apelidos(conn: sqlite3.Connection, pessoa: str | None) -> dict[str, str]:
    """holding_uuid -> apelido, dos holdings a que a pessoa deu um. Vazio também num banco que ainda não
    tem a tabela (o ETL só lê e não a cria: ela nasce na primeira abertura de escrita do servidor)."""
    if not _tem_pessoa(conn, T_APELIDOS):
        return {}
    return dict(conn.execute(f"SELECT holding_uuid, apelido FROM {T_APELIDOS} WHERE pessoa = ? ORDER BY holding_uuid",  # noqa: S608 -- tabela é constante do módulo
                             (pessoa,)))


def salvar_apelido(conn: sqlite3.Connection, pessoa: str | None, holding_uuid: str, apelido: str) -> bool:
    """Dá (ou troca) o apelido da pessoa para o holding. Devolve se algo mudou: o apelido que ele já tem
    não grava nem sobe versão. Se o holding existe é o backend que confere: este módulo não lê o curated."""
    holding_uuid = _texto(holding_uuid, "o investimento")
    apelido = _texto(apelido, "o apelido")
    if len(apelido) > APELIDO_MAXIMO:
        raise Recusa("invalido", f"o apelido passa de {APELIDO_MAXIMO} caracteres")
    with conn:
        conn.execute(_ESCRITA)
        pessoa = dono_ou_provisorio(conn) if pessoa is None else pessoa
        linha = conn.execute(f"SELECT apelido FROM {T_APELIDOS} WHERE pessoa = ? AND holding_uuid = ?",  # noqa: S608 -- tabela é constante do módulo
                             (pessoa, holding_uuid)).fetchone()
        if linha and linha[0] == apelido:
            return False
        conn.execute(
            f"INSERT INTO {T_APELIDOS} (pessoa, holding_uuid, apelido) VALUES (?, ?, ?) "  # noqa: S608 -- tabela é constante do módulo
            "ON CONFLICT(pessoa, holding_uuid) DO UPDATE SET apelido = excluded.apelido",
            (pessoa, holding_uuid, apelido),
        )
        _subir_versao(conn, pessoa)
    return True


def apagar_apelido(conn: sqlite3.Connection, pessoa: str | None, holding_uuid: str) -> None:
    """Tira o apelido: o holding volta ao nome que o banco manda."""
    with _gravacao(conn, pessoa) as pessoa:
        if conn.execute(f"DELETE FROM {T_APELIDOS} WHERE pessoa = ? AND holding_uuid = ?", (pessoa, holding_uuid)).rowcount == 0:  # noqa: S608 -- tabela é constante do módulo
            raise Recusa("ausente", "esse investimento não tem apelido")


# --- decisão de existência de um lançamento (df-5exw.9) ------------------------------------------------


def ler_decisoes(conn: sqlite3.Connection, pessoa: str | None) -> pl.DataFrame:
    """As decisões da pessoa, uma linha por caso respondido (`SCHEMA_DECISOES`). Vazio também num banco que
    ainda não tem a tabela (o ETL só lê e não a cria: ela nasce na primeira abertura de escrita do servidor)."""
    if not _tem_pessoa(conn, T_DECISOES):
        return pl.DataFrame(schema=SCHEMA_DECISOES)
    rows = conn.execute(f"SELECT {', '.join(SCHEMA_DECISOES)} FROM {T_DECISOES} WHERE pessoa = ? ORDER BY transacao_id, motivo_respondido",  # noqa: S608 -- nomes vêm das constantes do módulo
                        (pessoa,)).fetchall()
    return pl.DataFrame(rows, schema=SCHEMA_DECISOES, orient="row")


def salvar_decisao(conn: sqlite3.Connection, pessoa: str | None, transacao_id: str, decisao: str,  # noqa: PLR0913 -- a pessoa se soma aos cinco campos da decisão
                   mesmo_que: str | None, motivo_respondido: str, status_visto: str | None, valor_visto: float) -> None:
    """Grava a resposta da pessoa ao caso (o lançamento e `motivo_respondido`). "É real" troca só a resposta
    a esse motivo e tira um "não é real" ou "são o mesmo" do lançamento; "não é real" e "são o mesmo" tiram
    tudo o que o lançamento tinha. `mesmo_que` só com "são o mesmo", e é o lançamento que fica. Se o caso
    está na fila dela, e se o outro lançamento é dela, é o backend que confere: este módulo não lê o curated."""
    transacao_id = _texto(transacao_id, "o id do lançamento")
    if decisao not in DECISOES:
        raise Recusa("invalido", f"decisão {decisao!r} fora da lista: {', '.join(DECISOES)}")
    if decisao == SAO_O_MESMO:
        mesmo_que = _texto(mesmo_que, "o outro lançamento")
        if mesmo_que == transacao_id:
            raise Recusa("invalido", "um lançamento não é o mesmo que ele próprio")
    elif mesmo_que is not None:
        raise Recusa("invalido", "só 'são o mesmo' aponta outro lançamento")
    motivo_respondido = _texto(motivo_respondido, "o motivo")
    with _gravacao(conn, pessoa) as pessoa:
        apagar = f"DELETE FROM {T_DECISOES} WHERE pessoa = ? AND transacao_id = ?"  # noqa: S608 -- tabela é constante do módulo
        if decisao == E_REAL:
            conn.execute(f"{apagar} AND (decisao <> ? OR motivo_respondido = ?)", (pessoa, transacao_id, E_REAL, motivo_respondido))
        else:
            conn.execute(apagar, (pessoa, transacao_id))
        conn.execute(
            f"INSERT INTO {T_DECISOES} (pessoa, {', '.join(SCHEMA_DECISOES)}) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",  # noqa: S608 -- nomes constantes e valores por parâmetro
            (pessoa, transacao_id, decisao, mesmo_que, motivo_respondido, status_visto, valor_visto,
             datetime.now(UTC).isoformat(timespec="seconds")),
        )


def excluir_decisao(conn: sqlite3.Connection, pessoa: str | None, transacao_id: str, motivo_respondido: str) -> None:
    """Desfaz a resposta ao caso: por esse motivo o lançamento volta a ser julgado só pelo pipeline."""
    with _gravacao(conn, pessoa) as pessoa:
        if conn.execute(f"DELETE FROM {T_DECISOES} WHERE pessoa = ? AND transacao_id = ? AND motivo_respondido = ?",  # noqa: S608 -- tabela é constante do módulo
                        (pessoa, transacao_id, motivo_respondido)).rowcount == 0:
            raise Recusa("ausente", "esse caso não tem decisão")


# --- dono de cada conta (admin do ninho) ---------------------------------------------------------------


def ler_donos(conn: sqlite3.Connection) -> dict[str, str]:
    """account_uuid -> pessoa, de toda conta que tem dono. Vazio também num banco que ainda não tem a
    tabela (o ETL só lê e não a cria: ela nasce na primeira abertura de escrita do servidor)."""
    if not _tem_tabela(conn, T_DONOS):
        return {}
    return dict(conn.execute(f"SELECT account_uuid, pessoa FROM {T_DONOS} ORDER BY account_uuid"))  # noqa: S608 -- tabela é constante do módulo


def marcar_dono(conn: sqlite3.Connection, conta: str, pessoa: str | None, autor: str | None = None,
                do_item: str | None = None) -> bool:
    """Marca a conta como da pessoa, ou tira a marca (None); `autor` é quem marcou (o admin). `do_item` é a
    pessoa que conectou o item que trouxe a conta: é dela a conta sem marca (df-qrc49.5), então é ela quem
    perde a conta que ganha uma marca para outra pessoa e quem a recebe de volta quando a marca sai. Devolve
    se a marca mudou: marcar a pessoa que a conta já tem marcada não grava nada. A versão e o histórico são
    de quem deixa de ser e de quem passa a ser o dono; uma marca que não muda o dono (a da própria pessoa do
    item) não é edição de ninguém. Se a conta e a pessoa existem é o backend que confere: este módulo não lê
    o curated nem o banco das pessoas."""
    conta = _texto(conta, "a conta")
    with conn:
        conn.execute(_ESCRITA)
        linha = conn.execute(f"SELECT pessoa FROM {T_DONOS} WHERE account_uuid = ?", (conta,)).fetchone()  # noqa: S608 -- tabela é constante do módulo
        anterior = linha[0] if linha else None
        if anterior == pessoa:
            return False
        if pessoa is None:
            conn.execute(f"DELETE FROM {T_DONOS} WHERE account_uuid = ?", (conta,))  # noqa: S608 -- tabela é constante do módulo
        else:
            conn.execute(f"INSERT INTO {T_DONOS} (account_uuid, pessoa) VALUES (?, ?) "  # noqa: S608 -- tabela é constante do módulo
                         "ON CONFLICT(account_uuid) DO UPDATE SET pessoa = excluded.pessoa", (conta, pessoa))
        antes, depois = anterior or do_item, pessoa or do_item
        for afetada in (antes, depois) if antes != depois else ():
            if afetada is not None:
                _subir_versao(conn, afetada)
                _registrar(conn, afetada, autor, "dono", conta, antes and {"pessoa": antes}, depois and {"pessoa": depois})
    return True


def semear_donos(conn: sqlite3.Connection, donos: dict[str, str]) -> int:
    """A carga inicial dos donos (account_uuid -> pessoa), só num banco em que nenhuma conta tem dono.
    Como `carga_inicial`, é o ponto de partida e não uma edição: não sobe versão. Devolve quantas
    contas ganharam dono."""
    with conn:
        conn.execute(_ESCRITA)
        if conn.execute(f"SELECT 1 FROM {T_DONOS} LIMIT 1").fetchone() is not None:  # noqa: S608 -- tabela é constante do módulo
            return 0
        conn.executemany(f"INSERT INTO {T_DONOS} (account_uuid, pessoa) VALUES (?, ?)", donos.items())  # noqa: S608 -- tabela é constante do módulo
    return len(donos)


def marcar_sem_dono(conn: sqlite3.Connection, contas: list[str], pessoa: str) -> int:
    """O passo único: cada conta de `contas` que ainda não tem dono passa a ser da pessoa, numa transação
    só. Devolve quantas ganharam dono; a versão dela sobe uma vez, e só se alguma ganhou. O histórico diz
    que foi o comando (autor None)."""
    with conn:
        conn.execute(_ESCRITA)
        marcadas = 0
        for conta in contas:
            if conn.execute(f"INSERT OR IGNORE INTO {T_DONOS} (account_uuid, pessoa) VALUES (?, ?)", (conta, pessoa)).rowcount:  # noqa: S608 -- tabela é constante do módulo
                marcadas += 1
                _registrar(conn, pessoa, None, "dono", conta, None, {"pessoa": pessoa})
        if marcadas:
            _subir_versao(conn, pessoa)
    return marcadas
