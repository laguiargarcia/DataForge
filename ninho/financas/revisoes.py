"""The mark "revisado" of a person's transactions (df-8ghce; docs/architecture-v2/edits.md, "The mark
'revisado'").

One row of ``financas_revisoes`` per person and transaction, with who made the mark (``origem``: "pessoa"
for her own tap, "triagem" for the command that checks a first load). It is not an edit: it does not raise
the edits version, asks for no "apply" and the pipeline never reads it. The table is made by the first
mark, never by a read, like ``financas_extratos_enviados``."""
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from ninho import banco
from ninho.financas import leitura
from ninho.financas.regras.classificacao import (
    SUB_APLICACAO_AUTOMATICA,
    SUB_INVESTIMENTOS,
    SUB_PAGAMENTO_CARTAO,
    SUB_SEM_CATEGORIA,
    SUB_TRANSFERENCIA,
)

ORIGENS = ("pessoa", "triagem")

_TABELA = """
CREATE TABLE IF NOT EXISTS financas_revisoes (
    pessoa TEXT NOT NULL,
    transacao_id TEXT NOT NULL,
    origem TEXT NOT NULL CHECK (origem IN ('pessoa', 'triagem')),
    revisado_em TEXT NOT NULL,
    PRIMARY KEY (pessoa, transacao_id)
)"""


def _existe(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'financas_revisoes'").fetchone() is not None


def marcar(conn: sqlite3.Connection, pessoa: str, ids: list[str], origem: str) -> None:
    """Mark the transactions as reviewed by <pessoa>; one already marked keeps its row (and its ``origem``)."""
    if origem not in ORIGENS:
        raise ValueError(f"origem desconhecida: {origem}")
    agora = datetime.now(UTC).isoformat(timespec="seconds")
    with conn:
        conn.execute(_TABELA)
        conn.executemany("INSERT OR IGNORE INTO financas_revisoes VALUES (?, ?, ?, ?)",
                         [(pessoa, i, origem, agora) for i in dict.fromkeys(ids)])


def desmarcar(conn: sqlite3.Connection, pessoa: str, ids: list[str]) -> None:
    """Take the mark off the transactions of <pessoa>; one with no mark is left as it is."""
    if not _existe(conn):
        return
    with conn:
        conn.executemany("DELETE FROM financas_revisoes WHERE pessoa = ? AND transacao_id = ?",
                         [(pessoa, i) for i in dict.fromkeys(ids)])


def revisados(conn: sqlite3.Connection, pessoa: str) -> set[str]:
    """The ids <pessoa> reviewed; empty when the table does not exist yet, which a read does not make."""
    if not _existe(conn):
        return set()
    return {linha[0] for linha in conn.execute("SELECT transacao_id FROM financas_revisoes WHERE pessoa = ?", (pessoa,))}


def lidos(workspace: Path, pessoa: str) -> set[str]:
    """``revisados`` for a read route: the app database is opened read-only and, when its file is not there
    yet (nothing was ever written), nobody reviewed anything. A read never creates the file nor the table."""
    arquivo = banco.caminho(workspace)
    if not arquivo.is_file():
        return set()
    with closing(sqlite3.connect(f"{arquivo.as_uri()}?mode=ro", uri=True)) as conn:
        return revisados(conn, pessoa)


# The criteria that leave a transaction in the queue (df-8ghce.3; docs/caixas/casa.ninho.financasNinho.md).
SEM_CATEGORIA = "sem categoria"
FORA_DO_DICIONARIO = "fora do dicionário"
SUSPEITO = "suspeito"
CRITERIOS = (SEM_CATEGORIA, FORA_DO_DICIONARIO, SUSPEITO)
# The subcategories that need no entry in her dictionary: the pipeline gives them, not the bank.
_NEUTRAS = (SUB_INVESTIMENTOS, SUB_APLICACAO_AUTOMATICA, SUB_TRANSFERENCIA, SUB_PAGAMENTO_CARTAO)


@dataclass
class Triagem:
    """What a triage found: ``na_fila`` maps each unmarked transaction it left in the queue to its criteria."""
    marcadas: int = 0
    ja_marcadas: int = 0
    na_fila: list[tuple[dict, list[str]]] = field(default_factory=list)

    def por_criterio(self) -> dict[str, int]:
        return {c: sum(c in criterios for _, criterios in self.na_fila) for c in CRITERIOS}


def _criterios(linha: dict, dicionario: set[str], suspeitos: set[str]) -> list[str]:
    """The criteria the transaction falls in; the dictionary is compared as the classifier's join does:
    the subcategory's text as it is, with no case, accent or blank folding."""
    sub = linha["subcategoria"]
    achados = []
    if sub is None or sub == SUB_SEM_CATEGORIA:
        achados.append(SEM_CATEGORIA)
    elif sub not in dicionario and sub not in _NEUTRAS:
        achados.append(FORA_DO_DICIONARIO)
    if linha["id"] in suspeitos:
        achados.append(SUSPEITO)
    return achados


def ler_do_lago(workspace: Path, pessoa: str) -> tuple[list[dict], set[str]]:
    """What a triage judges: the published transactions of <pessoa> and the ids of her suspects. A table the
    pipeline has not published is ``leitura.TabelaAusente``, never "no suspects": that would mark them all."""
    linhas = leitura.para_triagem(workspace, pessoa)
    suspeitos = leitura.lancamentos_suspeitos(workspace, pessoa)
    if suspeitos is None:
        raise leitura.TabelaAusente(leitura.SUSPEITOS)
    return linhas, {s["transaction_id"] for s in suspeitos}


def triar(conn: sqlite3.Connection, pessoa: str, linhas: list[dict], suspeitos: set[str], dicionario: set[str]) -> Triagem:
    """Mark as reviewed, with origem "triagem", every transaction of <pessoa> in ``linhas`` (``ler_do_lago``)
    that falls in none of the criteria; the rest stays as it is. A mark already there (of any origem) is not
    touched and nothing is ever unmarked, so a second run changes nothing."""
    ja = revisados(conn, pessoa)
    resultado = Triagem()
    novas = []
    for linha in linhas:
        criterios = _criterios(linha, dicionario, suspeitos)
        if linha["id"] in ja:
            resultado.ja_marcadas += 1
        elif criterios:
            resultado.na_fila.append((linha, criterios))
        else:
            novas.append(linha["id"])
    if novas:
        marcar(conn, pessoa, novas, "triagem")
    resultado.marcadas = len(novas)
    return resultado


def relatorio(resultado: Triagem) -> str:
    """The text of the report: how many passed and each transaction left in the queue with its criteria.
    It holds real values (description, amount): the command writes it outside the repository."""
    linhas = [f"marcadas agora: {resultado.marcadas}", f"já marcadas: {resultado.ja_marcadas}",
              f"ficaram na fila: {len(resultado.na_fila)}"]
    linhas += [f"  {c}: {n}" for c, n in resultado.por_criterio().items()]
    linhas += [f"{linha['id']}\t{linha['date']}\t{linha['amount_signed']}\t{linha['description_normalized']}\t"
               f"{linha['subcategoria']}\t{', '.join(criterios)}" for linha, criterios in resultado.na_fila]
    return "\n".join(linhas) + "\n"
