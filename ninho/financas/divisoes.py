"""The split of an expense between two people of the house (df-rzldh; docs/caixas/casa.ninho.financasNinho.md).

Who paid is the owner of the account of the transaction, and only she marks it: half of it is the other
person's ("metade") or all of it ("tudo_do_outro"); "only mine" is no row. The split is data of ninho only,
in the table ``financas_divisoes`` of the app database, made on first use: the pipeline does not read it,
so it is not an edit (no version, no "apply") and counts the moment it is written (Lucas, df-rzldh.1).
"""
import sqlite3
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

from ninho.financas import leitura
from ninho.servidor import pessoas

_TABELA = """
CREATE TABLE IF NOT EXISTS financas_divisoes (
    pessoa TEXT NOT NULL,
    transacao_id TEXT NOT NULL,
    modo TEXT NOT NULL,
    outra_pessoa TEXT NOT NULL,
    dividido_em TEXT NOT NULL,
    PRIMARY KEY (pessoa, transacao_id)
)"""


class Recusa(Exception):
    """A split refused, with the message for the screen; ``motivo`` is "ausente" or "invalido"."""

    def __init__(self, motivo: str, mensagem: str) -> None:
        super().__init__(mensagem)
        self.motivo = motivo


def dividir(conn: sqlite3.Connection, workspace: Path, pessoa: str, transacao_id: str, modo: str,  # noqa: PLR0913 -- the database and the workspace and who and the three fields of the split
            outra: str) -> dict:
    """Split <pessoa>'s expense <transacao_id> with <outra>, replacing the split it had. A transaction she did
    not publish (another person's too) is "ausente"; an income, or an <outra> who is herself or has no finances, "invalido"."""
    valor = leitura.valor(workspace, transacao_id, pessoa)
    if valor is None:
        raise Recusa("ausente", "transação não encontrada")
    if valor >= 0:
        raise Recusa("invalido", "só um gasto se divide")
    a_outra = pessoas.por_id(conn, outra)
    if outra == pessoa or a_outra is None or "financas" not in a_outra["modulos"]:
        raise Recusa("invalido", "divide-se com outra pessoa da casa que tenha finanças")
    dividido_em = datetime.now(UTC).isoformat()
    with conn:
        conn.execute(_TABELA)
        conn.execute("INSERT OR REPLACE INTO financas_divisoes VALUES (?, ?, ?, ?, ?)",
                     (pessoa, transacao_id, modo, outra, dividido_em))
    return {"transacao_id": transacao_id, "modo": modo, "outra_pessoa": outra, "dividido_em": dividido_em}


def desfazer(conn: sqlite3.Connection, pessoa: str, transacao_id: str) -> None:
    """The expense <transacao_id> is <pessoa>'s alone again; "ausente" when she had not split it."""
    with conn:
        conn.execute(_TABELA)
        apagadas = conn.execute("DELETE FROM financas_divisoes WHERE pessoa = ? AND transacao_id = ?",
                                (pessoa, transacao_id)).rowcount
    if not apagadas:
        raise Recusa("ausente", "esta transação não está dividida")


def ver(conn: sqlite3.Connection, workspace: Path, pessoa: str) -> dict:
    """What <pessoa> sees of the splits she is in, as who paid or as the other (the admin too: only his own).

    ``transacoes``, newest first: date, description, ``valor`` (what went out, positive), ``parte`` (the other's:
    half or all of it), who ``pagou``, and ``transacao_id`` only for who paid: the other receives nothing else of
    the payer's accounts. ``saldos``: for each person she has splits with and whose sum is not zero, who ``deve`` how
    much (``valor``) to whom (``a``). A split whose transaction is no longer published as the payer's counts for
    nobody. A read: it never creates the table."""
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'financas_divisoes'").fetchone() is None:
        return {"saldos": [], "transacoes": []}
    registros = conn.execute("SELECT pessoa, transacao_id, modo, outra_pessoa FROM financas_divisoes "
                             "WHERE ? IN (pessoa, outra_pessoa)", (pessoa,)).fetchall()
    publicadas = leitura.divididas(workspace, {(pagou, t) for pagou, t, _, _ in registros}) if registros else {}
    liquido: defaultdict[str, int] = defaultdict(int)   # by the other person: half-cents she owes the one viewing; exact
    transacoes = []
    for pagou, transacao_id, modo, outra in registros:
        linha = publicadas.get((pagou, transacao_id))
        if linha is None:
            continue
        centavos = round(-linha["amount_signed"] * 100)
        meios = centavos if modo == "metade" else 2 * centavos
        if pagou == pessoa:
            liquido[outra] += meios
        else:
            liquido[pagou] -= meios
        transacoes.append({"data": linha["date"], "descricao": linha["description_normalized"], "valor": centavos / 100,
                           "parte": meios / 200, "pagou": pagou} | ({"transacao_id": transacao_id} if pagou == pessoa else {}))
    centavos = {outra: round(meios / 2) for outra, meios in sorted(liquido.items())}   # half to even: the same for both
    saldos = [{"deve": outra, "a": pessoa, "valor": c / 100} if c > 0 else {"deve": pessoa, "a": outra, "valor": -c / 100}
              for outra, c in centavos.items() if c]
    transacoes.sort(key=lambda t: t["data"], reverse=True)
    return {"saldos": saldos, "transacoes": transacoes}
