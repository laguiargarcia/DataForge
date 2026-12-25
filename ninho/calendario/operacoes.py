"""What each change of the calendar replaced, so that it is applied once and can be undone
(docs/architecture-v2/calendar.md, "Undo"), in the table ``calendario_operacoes`` of the app database.

A change has an ``op_id``, made on the phone or here, that belongs to the person who made it. It keeps the rows
it touches as they were before (``antes``) and after it (``depois``): undoing puts the first back only while the
second are still what is saved, so it never takes away a newer change. Everything here runs inside the write
transaction of the caller (``itens``, ``etiquetas``), which also says who may see what it touches."""
import json
import re
import sqlite3
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta

from ninho.servidor.campos import Invalido

TABELA = """
CREATE TABLE IF NOT EXISTS calendario_operacoes (
    pessoa TEXT NOT NULL,
    op_id TEXT NOT NULL,
    item_id TEXT NOT NULL,
    ocorrencia TEXT,
    pedido TEXT NOT NULL,
    antes TEXT NOT NULL,
    depois TEXT NOT NULL,
    feita_em TEXT NOT NULL,
    desfeita_em TEXT,
    PRIMARY KEY (pessoa, op_id)
)"""
GUARDADA = timedelta(days=30)   # how long a change can be sent again or undone
DE_ETIQUETA = "etiqueta: "      # how what is asked of a tag begins: its ``item_id`` is the tag's


class Conflito(ValueError):
    """What is asked does not fit what is saved now: the id is taken, or someone changed the item since."""


class NaoExiste(LookupError):
    """No such item, tag or change for the person asking: also what the other person hid."""


@contextmanager
def escrita(conn: sqlite3.Connection) -> Iterator[None]:
    """One write transaction, taken before the first read: what is read inside it cannot change
    before the write (the same change sent twice at once)."""
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        yield


def id_valido(valor: object, campo: str = "id") -> str:
    """The id made on the phone (a UUID in 32 hex digits, as the server makes them), or a new one."""
    if valor is None:
        return uuid.uuid4().hex
    if not isinstance(valor, str) or not re.fullmatch(r"[0-9a-f]{32}", valor):
        raise Invalido(f"{campo} tem de ser um UUID em 32 dígitos hexadecimais")
    return valor


@dataclass(frozen=True)
class Operacao:
    pessoa: str
    op_id: str
    item_id: str
    pedido: str                     # what was asked: the same op_id with something else is refused
    ocorrencia: str | None = None   # the one done mark it touches; None: the item with all its marks and what left it

    @property
    def de_etiqueta(self) -> bool:
        return self.pedido.startswith(DE_ETIQUETA)


def _escopo(op: Operacao) -> list[tuple[str, str, tuple[str, ...]]]:
    """The rows <op> touches, as (table, condition, its values). A change to the item takes its done marks along:
    they hang on its day, so taking the item to another one would hide a mark made since. What leaves a series becomes
    an item with the ``op_id`` as its id, so it is one of them."""
    if op.de_etiqueta:
        return [("calendario_etiquetas", "id = ?", (op.item_id,))]
    if op.ocorrencia is not None:
        return [("calendario_feitos", "item_id = ? AND ocorrencia = ?", (op.item_id, op.ocorrencia))]
    ids = (op.item_id, op.op_id)
    return [("calendario_itens", "id IN (?, ?)", ids), ("calendario_feitos", "item_id IN (?, ?)", ids),
            ("calendario_excecoes", "item_id IN (?, ?)", ids)]


def _foto(conn: sqlite3.Connection, op: Operacao) -> dict[str, list[dict]]:
    foto = {}
    for tabela, condicao, valores in _escopo(op):
        linhas = conn.execute(f"SELECT * FROM {tabela} WHERE {condicao} ORDER BY 1, 2", valores)  # noqa: S608 -- constants of _escopo
        foto[tabela] = [dict(zip([coluna[0] for coluna in linhas.description], linha, strict=True)) for linha in linhas]
    return foto


def ja_aplicada(conn: sqlite3.Connection, op: Operacao) -> bool:
    """Whether the person already sent <op>, also when it was undone since; Conflito when its op_id is of another change."""
    salva = conn.execute("SELECT item_id, pedido FROM calendario_operacoes WHERE pessoa = ? AND op_id = ?",
                         (op.pessoa, op.op_id)).fetchone()
    if salva is not None and salva != (op.item_id, op.pedido):
        raise Conflito("esse op_id já é de outra mudança")
    return salva is not None


def aplicar(conn: sqlite3.Connection, op: Operacao, agora: datetime, mudar: Callable[[], object]) -> None:
    """Runs <mudar> and keeps what it replaced; forgets the changes older than GUARDADA."""
    antes = _foto(conn, op)
    mudar()
    conn.execute("DELETE FROM calendario_operacoes WHERE feita_em < ?", ((agora - GUARDADA).isoformat(),))
    conn.execute("INSERT INTO calendario_operacoes (pessoa, op_id, item_id, ocorrencia, pedido, antes, depois, feita_em)"
                 " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 (op.pessoa, op.op_id, op.item_id, op.ocorrencia, op.pedido, json.dumps(antes), json.dumps(_foto(conn, op)),
                  agora.isoformat()))


def mudou(conn: sqlite3.Connection, op: Operacao) -> bool:
    """Whether <op>, already applied, changed anything: the same answer each time it is sent."""
    antes, depois = conn.execute("SELECT antes, depois FROM calendario_operacoes WHERE pessoa = ? AND op_id = ?",
                                 (op.pessoa, op.op_id)).fetchone()
    return antes != depois


def itens_que_ficaram(conn: sqlite3.Connection, op: Operacao) -> list[str]:
    """The ids of the items <op>, already applied, changed or made: none when it deleted the item or is of a tag."""
    (depois,) = conn.execute("SELECT depois FROM calendario_operacoes WHERE pessoa = ? AND op_id = ?", (op.pessoa, op.op_id)).fetchone()
    return [linha["id"] for linha in json.loads(depois).get("calendario_itens", [])]


def item_que_ficou(conn: sqlite3.Connection, op: Operacao) -> str:
    """The id of the item <op>, already applied to one, answers: the one that left the series, else the one it changed."""
    return op.op_id if op.op_id in itens_que_ficaram(conn, op) else op.item_id


def por_desfazer(conn: sqlite3.Connection, pessoa: str, op_id: str) -> Operacao | None:
    """The change <op_id> of <pessoa>, or None when it is already undone."""
    salva = conn.execute("SELECT item_id, pedido, ocorrencia, desfeita_em FROM calendario_operacoes WHERE pessoa = ? AND op_id = ?",
                         (pessoa, op_id)).fetchone()
    if salva is None:
        raise NaoExiste("não há essa mudança para desfazer")
    *campos, desfeita_em = salva
    return Operacao(pessoa, op_id, *campos) if desfeita_em is None else None


def desfazer(conn: sqlite3.Connection, op: Operacao, agora: datetime) -> None:
    """Puts the rows <op> touched back as they were; Conflito when they are no longer as it left them."""
    antes, depois = map(json.loads, conn.execute(
        "SELECT antes, depois FROM calendario_operacoes WHERE pessoa = ? AND op_id = ?", (op.pessoa, op.op_id)).fetchone())
    if _foto(conn, op) != depois:
        raise Conflito(f"{'a etiqueta' if op.de_etiqueta else 'o item'} mudou depois disso")
    for tabela, condicao, valores in _escopo(op):
        conn.execute(f"DELETE FROM {tabela} WHERE {condicao}", valores)  # noqa: S608 -- constants of _escopo
        for linha in antes[tabela]:
            conn.execute(f"INSERT INTO {tabela} ({', '.join(linha)}) VALUES ({', '.join('?' * len(linha))})", tuple(linha.values()))  # noqa: S608 -- the columns of the table itself
    conn.execute("UPDATE calendario_operacoes SET desfeita_em = ? WHERE pessoa = ? AND op_id = ?", (agora.isoformat(), op.pessoa, op.op_id))
