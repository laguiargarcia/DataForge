"""What the modules share to apply a change once (docs/architecture-v2/mobile-client.md, "The queue"): a phone
without a network keeps its changes and sends them later, and sends one again when its answer was lost.

A change has an ``op_id``, made on the phone, that belongs to the person who made it. Each module keeps the ones it
applied in a table of its own, named with its prefix (``lista_operacoes``): no module reads another's. Everything
here runs inside the write transaction of the caller, taken with BEGIN IMMEDIATE before its first read, so the
same change sent twice at once is applied once. The calendar keeps more of each change, to undo it
(``ninho/calendario/operacoes.py``)."""
import re
import sqlite3
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from ninho.servidor.campos import Invalido

GUARDADA = timedelta(days=30)   # how long a change can be sent again


class Conflito(ValueError):
    """What is asked does not fit what is saved now: the id is taken, or someone changed the item since."""


def id_valido(valor: object, campo: str = "id") -> str:
    """The id made on the phone (a UUID in 32 hex digits, as the server makes them), or a new one."""
    if valor is None:
        return uuid.uuid4().hex
    if not isinstance(valor, str) or not re.fullmatch(r"[0-9a-f]{32}", valor):
        raise Invalido(f"{campo} tem de ser um UUID em 32 dígitos hexadecimais")
    return valor


def uma_vez(conn: sqlite3.Connection, tabela: str, pessoa: str, op_id: str, pedido: str,  # noqa: PLR0913 -- one call says the whole change: its table and person and what was asked and how to apply it
            mudar: Callable[[], object]) -> bool:
    """Runs <mudar> and keeps the change in <tabela>, the caller's own, made on first use: True. When <pessoa> already
    sent <op_id> with the same <pedido> (what was asked, as a text), runs nothing: False. Conflito when the op_id is
    of another change of theirs. A change older than GUARDADA is forgotten."""
    if not re.fullmatch(r"[a-z]+_operacoes", tabela):
        raise ValueError(f"a tabela das mudanças de um módulo se chama <módulo>_operacoes, não {tabela!r}")
    if not conn.in_transaction:
        raise RuntimeError("uma_vez roda dentro da transação de escrita de quem chama")
    agora = datetime.now(UTC)
    conn.execute(f"CREATE TABLE IF NOT EXISTS {tabela} (pessoa TEXT NOT NULL, op_id TEXT NOT NULL, pedido TEXT NOT NULL,"
                 " feita_em TEXT NOT NULL, PRIMARY KEY (pessoa, op_id))")
    conn.execute(f"DELETE FROM {tabela} WHERE feita_em < ?", ((agora - GUARDADA).isoformat(),))  # noqa: S608 -- the name was checked above
    salva = conn.execute(f"SELECT pedido FROM {tabela} WHERE pessoa = ? AND op_id = ?", (pessoa, op_id)).fetchone()  # noqa: S608 -- the name was checked above
    if salva is not None:
        if salva[0] != pedido:
            raise Conflito("esse op_id já é de outra mudança")
        return False
    mudar()
    conn.execute(f"INSERT INTO {tabela} (pessoa, op_id, pedido, feita_em) VALUES (?, ?, ?, ?)",  # noqa: S608 -- the name was checked above
                 (pessoa, op_id, pedido, agora.isoformat()))
    return True
