"""The tags of the calendar (docs/architecture-v2/calendar.md), in the table ``calendario_etiquetas`` of the app
database: a name and one of six colours. They belong to the house: whoever has the calendar sees, makes, renames,
recolours and deletes any of them. No FastAPI here: the routes only translate. Every write is a change
that is applied once and can be undone (``operacoes``; the undoing itself is ``itens.desfazer``).

Deleting a tag does not touch the items that have it, also the ones hidden from who deletes it: ``itens`` reads a tag
that is not here as none, so undoing the deletion gives them their colour back."""
import json
import sqlite3
from collections.abc import Mapping
from datetime import UTC, datetime

from ninho.calendario import operacoes
from ninho.calendario.operacoes import NaoExiste, Operacao
from ninho.servidor import campos
from ninho.servidor.campos import Invalido
from ninho.servidor.operacoes import Conflito, id_valido

CORES = ("#99b2d9", "#addcaa", "#f2c6c2", "#f3dc9b", "#cfc3e8", "#bfe0e3")   # those of ninho/telas/src/listas.tsx::CORES
LIMITE = 24   # characters of a name

TABELA = """
CREATE TABLE IF NOT EXISTS calendario_etiquetas (
    id TEXT PRIMARY KEY,
    nome TEXT NOT NULL,
    cor TEXT NOT NULL,
    criada_em TEXT NOT NULL
)"""


def _tabelas(conn: sqlite3.Connection) -> None:
    conn.execute(TABELA)
    conn.execute(operacoes.TABELA)


def _valida(pedido: Mapping[str, object]) -> dict[str, str]:
    cor = campos.cor(pedido.get("cor"))
    if cor not in CORES:
        raise Invalido("a cor tem de ser uma das seis das etiquetas")
    return {"nome": campos.texto(pedido.get("nome"), LIMITE, "o nome"), "cor": cor}


def _achar(conn: sqlite3.Connection, etiqueta_id: str) -> dict[str, str]:
    linha = conn.execute("SELECT id, nome, cor FROM calendario_etiquetas WHERE id = ?", (etiqueta_id,)).fetchone()
    if linha is None:
        raise NaoExiste("essa etiqueta não existe")
    return dict(zip(("id", "nome", "cor"), linha, strict=True))


def todas(conn: sqlite3.Connection) -> list[dict[str, str]]:
    """Every tag of the house, the oldest first."""
    _tabelas(conn)
    linhas = conn.execute("SELECT id, nome, cor FROM calendario_etiquetas ORDER BY criada_em, id")
    return [{"id": id_, "nome": nome, "cor": cor} for id_, nome, cor in linhas]


def criar(conn: sqlite3.Connection, pedido: Mapping[str, object], eu: str) -> dict:
    """A new tag from ``nome``, ``cor`` and, optionally, ``id`` (made on the phone), which is also the ``op_id`` of the
    creation: sent again, the same tag is the one already saved, as it is now; an id another tag has is Conflito."""
    etiqueta = {"id": id_valido(pedido.get("id"))} | _valida(pedido)
    op = Operacao(eu, etiqueta["id"], etiqueta["id"], f"{operacoes.DE_ETIQUETA}criar {json.dumps(etiqueta)}")
    _tabelas(conn)
    with operacoes.escrita(conn):
        if not operacoes.ja_aplicada(conn, op):
            if conn.execute("SELECT 1 FROM calendario_etiquetas WHERE id = ?", (etiqueta["id"],)).fetchone():
                raise Conflito("já há outra etiqueta com esse id")
            agora = datetime.now(UTC)
            operacoes.aplicar(conn, op, agora, lambda: conn.execute(
                "INSERT INTO calendario_etiquetas (id, nome, cor, criada_em) VALUES (?, ?, ?, ?)", (*etiqueta.values(), agora.isoformat())))
        return _achar(conn, etiqueta["id"]) | {"op_id": op.op_id}


def mudar(conn: sqlite3.Connection, etiqueta_id: str, pedido: Mapping[str, object], eu: str) -> dict:
    """The tag with the ``nome``, the ``cor`` or both that <pedido> brings; ``op_id`` is optional."""
    novos = {campo: valor for campo, valor in pedido.items() if campo != "op_id"}
    if not novos:
        raise Invalido("falta dizer o que muda")
    op = Operacao(eu, id_valido(pedido.get("op_id"), "op_id"), etiqueta_id,
                  f"{operacoes.DE_ETIQUETA}mudar {json.dumps(novos, sort_keys=True)}")
    _tabelas(conn)
    with operacoes.escrita(conn):
        etiqueta = _achar(conn, etiqueta_id)
        if not operacoes.ja_aplicada(conn, op):
            nova = _valida(etiqueta | novos)
            operacoes.aplicar(conn, op, datetime.now(UTC), lambda: conn.execute(
                "UPDATE calendario_etiquetas SET nome = ?, cor = ? WHERE id = ?", (nova["nome"], nova["cor"], etiqueta_id)))
        return _achar(conn, etiqueta_id) | {"op_id": op.op_id}


def apagar(conn: sqlite3.Connection, etiqueta_id: str, pedido: Mapping[str, object], eu: str) -> dict:
    """The tag is gone, and its items have none; ``op_id`` is optional. Sent again, it finds no tag and answers the same."""
    op = Operacao(eu, id_valido(pedido.get("op_id"), "op_id"), etiqueta_id, f"{operacoes.DE_ETIQUETA}apagar")
    _tabelas(conn)
    with operacoes.escrita(conn):
        if not operacoes.ja_aplicada(conn, op):
            _achar(conn, etiqueta_id)
            operacoes.aplicar(conn, op, datetime.now(UTC),
                              lambda: conn.execute("DELETE FROM calendario_etiquetas WHERE id = ?", (etiqueta_id,)))
        return {"op_id": op.op_id}
