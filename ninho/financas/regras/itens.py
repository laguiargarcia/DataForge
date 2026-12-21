"""itens.py — os itens do Pluggy que a casa conectou (df-qrc49.2): a tabela `financas_itens` do banco do app
(conexão `banco_app`), uma linha por item, com a pessoa que o conectou.

É a lista que a coleta percorre, no lugar da que o .env guardava. Quem escreve é o servidor do ninho; o
pipeline só lê (`ler`, por uma conexão de `edicao.abrir_leitura`). A tabela nasce na primeira gravação,
nunca numa leitura. Não é uma edição: não sobe a versão de ninguém nem pede o "aplicar".

O `numero` é como o resto do sistema conhece o item (a tela, o `raw.items`): nunca é reusado, nem depois de
uma remoção. O `item_id` e a `conexao` são valores reais do Pluggy: nunca vão para mensagem de erro nem
para log. Um item removido fica na tabela, para a conta que ele trouxe não perder de quem era. O removido
que o Pluggy não conseguiu apagar fica marcado (`a_apagar`), para ser apagado numa tentativa seguinte (df-qrc49.15).
"""
import sqlite3
from datetime import UTC, datetime
from typing import NamedTuple

from ninho.financas.regras.edicao import Recusa, ler_donos

T_ITENS = "financas_itens"
# ativo: coletado; parado: coletado, e a pessoa sabe que ele não atualiza (o aviso de item sem atualizar
# se cala); removido: fora da coleta.
ATIVO, PARADO, REMOVIDO = "ativo", "parado", "removido"
_ESCRITA = "BEGIN IMMEDIATE"  # a trava de escrita vem antes de ler, para ninguém gravar no meio

# AUTOINCREMENT, e não só a chave inteira: sem ele o SQLite reusa o número da última linha apagada.
# conexao: o id da conexão do item no Pluggy (outro id, não o item_id), que a pessoa dá pela tela (`ligar`).
# a_apagar: 1 no item removido que segue vivo no Pluggy, porque o pedido de apagar falhou (`dever_apagar`).
_TABELA = f"""CREATE TABLE IF NOT EXISTS {T_ITENS} (
    numero    INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id   TEXT NOT NULL UNIQUE,
    pessoa    TEXT NOT NULL,
    estado    TEXT NOT NULL CHECK (estado IN ('{ATIVO}', '{PARADO}', '{REMOVIDO}')),
    criado_em TEXT NOT NULL,
    conexao   TEXT,
    a_apagar  INTEGER NOT NULL DEFAULT 0
)"""
_COLUNA_A_APAGAR = f"ALTER TABLE {T_ITENS} ADD COLUMN a_apagar INTEGER NOT NULL DEFAULT 0"


class Item(NamedTuple):
    numero: int
    item_id: str
    pessoa: str
    estado: str
    conexao: str | None


def _existe(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (T_ITENS,)).fetchone() is not None


def _tem_a_apagar(conn: sqlite3.Connection) -> bool:
    return any(coluna[1] == "a_apagar" for coluna in conn.execute(f"PRAGMA table_info({T_ITENS})"))


def _preparar(conn: sqlite3.Connection) -> None:
    """A tabela, e nela a coluna que a de antes da df-qrc49.15 não tem. Dentro da transação de quem grava."""
    conn.execute(_TABELA)
    if not _tem_a_apagar(conn):
        conn.execute(_COLUNA_A_APAGAR)


def _inserir(conn: sqlite3.Connection, item_id: str, pessoa: str, estado: str) -> int:
    item_id = (item_id or "").strip()
    if not item_id:
        raise Recusa("invalido", "o item não pode ficar em branco")
    if conn.execute(f"SELECT 1 FROM {T_ITENS} WHERE item_id = ?", (item_id,)).fetchone():  # noqa: S608 -- tabela é constante do módulo
        raise Recusa("conflito", "esse item já foi conectado")
    agora = datetime.now(UTC).isoformat(timespec="seconds")
    return conn.execute(f"INSERT INTO {T_ITENS} (item_id, pessoa, estado, criado_em) VALUES (?, ?, ?, ?)",  # noqa: S608 -- tabela é constante do módulo
                        (item_id, pessoa, estado, agora)).lastrowid


def _vivo(conn: sqlite3.Connection, numero: int) -> tuple[str, str]:
    """A pessoa e o estado do item `numero`, que precisa existir e não estar removido."""
    linha = conn.execute(f"SELECT pessoa, estado FROM {T_ITENS} WHERE numero = ?", (numero,)).fetchone()  # noqa: S608 -- tabela é constante do módulo
    if linha is None or linha[1] == REMOVIDO:
        raise Recusa("ausente", "esse banco não está conectado")
    return linha


def _mudar_estado(conn: sqlite3.Connection, numero: int, estado: str) -> None:
    conn.execute(f"UPDATE {T_ITENS} SET estado = ? WHERE numero = ?", (estado, numero))  # noqa: S608 -- tabela é constante do módulo


def ler(conn: sqlite3.Connection) -> list[Item]:
    """Todo item, em ordem de `numero`, os removidos também. Vazio num banco que ainda não tem a tabela:
    uma leitura não a cria."""
    if not _existe(conn):
        return []
    return [Item(*linha) for linha in
            conn.execute(f"SELECT numero, item_id, pessoa, estado, conexao FROM {T_ITENS} ORDER BY numero")]  # noqa: S608 -- tabela é constante do módulo


def donos_das_contas(conn: sqlite3.Connection, item_da_conta: dict[str, str | None]) -> dict[str, str]:
    """account_uuid -> pessoa, de toda conta que tem dono (df-qrc49.5): a marca do admin (`contas_donos`) e,
    para a conta sem marca, a pessoa do item que a trouxe. `item_da_conta` dá o item_id de cada conta. Vale
    o item removido também: a conta de um item trocado ou desconectado não perde de quem era. Tirar a marca
    devolve a conta à pessoa do item; a conta de um item que a tabela não tem segue sem dono."""
    return pelos_itens(conn, item_da_conta) | ler_donos(conn)


def pelos_itens(conn: sqlite3.Connection, item_da_conta: dict[str, str | None]) -> dict[str, str]:
    """account_uuid -> a pessoa que conectou o item que trouxe a conta: o dono dela enquanto não tem marca."""
    do_item = {item.item_id: item.pessoa for item in ler(conn)}
    return {conta: do_item[item] for conta, item in item_da_conta.items() if item in do_item}


def guardar(conn: sqlite3.Connection, item_id: str, pessoa: str) -> int:
    """Um item novo, ativo, da pessoa que o conectou. Devolve o `numero` dele."""
    with conn:
        conn.execute(_ESCRITA)
        _preparar(conn)
        return _inserir(conn, item_id, pessoa, ATIVO)


def trocar(conn: sqlite3.Connection, numero_velho: int, item_id_novo: str, outros: tuple[int, ...] = ()) -> int:
    """A reconexão: o item novo nasce ativo, da mesma pessoa, e o velho sai da coleta, numa transação só.
    Os dois numa mesma coleta seriam lidos como contas diferentes para sempre (df-plnmm). `outros`: mais
    itens que trazem as mesmas contas e saem junto. Devolve o `numero` do novo."""
    with conn:
        conn.execute(_ESCRITA)
        _preparar(conn)
        pessoa, _ = _vivo(conn, numero_velho)
        for outro in outros:
            _vivo(conn, outro)
        novo = _inserir(conn, item_id_novo, pessoa, ATIVO)
        for numero in (numero_velho, *outros):
            _mudar_estado(conn, numero, REMOVIDO)
        return novo


def marcar_parado(conn: sqlite3.Connection, numero: int, parado: bool) -> None:
    """A pessoa diz que sabe que o item parou de atualizar (ou que voltou): ele segue na coleta."""
    with conn:
        conn.execute(_ESCRITA)
        _preparar(conn)
        _vivo(conn, numero)
        _mudar_estado(conn, numero, PARADO if parado else ATIVO)


def ligar(conn: sqlite3.Connection, numero: int, conexao: str | None) -> None:
    """Guarda o id da conexão do item no Pluggy (df-qrc49.13), ou o tira com None."""
    with conn:
        conn.execute(_ESCRITA)
        _preparar(conn)
        _vivo(conn, numero)
        conn.execute(f"UPDATE {T_ITENS} SET conexao = ? WHERE numero = ?", (conexao, numero))  # noqa: S608 -- tabela é constante do módulo


def remover(conn: sqlite3.Connection, numero: int) -> None:
    """Tira o item da coleta. A linha fica, como removida."""
    with conn:
        conn.execute(_ESCRITA)
        _preparar(conn)
        _vivo(conn, numero)
        _mudar_estado(conn, numero, REMOVIDO)



def dever_apagar(conn: sqlite3.Connection, numero: int, deve: bool) -> None:
    """Marca o item removido que o Pluggy não apagou (ou tira a marca, quando apagou)."""
    with conn:
        conn.execute(_ESCRITA)
        _preparar(conn)
        conn.execute(f"UPDATE {T_ITENS} SET a_apagar = ? WHERE numero = ? AND estado = ?", (int(deve), numero, REMOVIDO))  # noqa: S608 -- tabela é constante do módulo


def a_apagar(conn: sqlite3.Connection) -> list[Item]:
    """Os itens removidos que seguem vivos no Pluggy. Vazio enquanto nada foi marcado: uma leitura não cria a
    tabela nem a coluna."""
    if not _existe(conn) or not _tem_a_apagar(conn):
        return []
    return [Item(*linha) for linha in conn.execute(
        f"SELECT numero, item_id, pessoa, estado, conexao FROM {T_ITENS} WHERE a_apagar = 1 AND estado = ? ORDER BY numero", (REMOVIDO,))]  # noqa: S608 -- tabela é constante do módulo
