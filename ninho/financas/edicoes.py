"""The finance edits a person makes on a screen, kept in the app database (ninho/banco.py).

The skeleton handles one kind of edit, the correction of one transaction's category; the rest of
today's edits (categories, rules, explanations) come with the screens that need them. Every write
goes through the rules module, which validates, writes and adds 1 to the version in one transaction.

The edits are a person's own (docs/architecture-v2/people-and-visibility.md, "Finances per person"):
every function takes the id of the person logged in, and ``financistas``, the ids of the people who
have the finance module, which the database opens with to migrate a database from before the owners.
"""
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path

import polars as pl

from ninho import banco
from ninho.financas import leitura
from ninho.financas.conferencias import conferencia_saldo
from ninho.financas.regras import classificacao, edicao


class Recusa(Exception):
    """A write that was refused, with the message for the screen. ``motivo`` is the rules' own:
    "invalido", "conflito" or "ausente"."""

    def __init__(self, motivo: str, mensagem: str) -> None:
        super().__init__(mensagem)
        self.motivo = motivo


def ler(workspace: Path, pessoa: str, financistas: list[str]) -> dict:
    """What a screen needs to edit: the person's corrections, the categories to choose from, the
    version of her edits and the version of hers the pipeline last applied (``pendente`` when they
    differ: another person's edits never make it true)."""
    with aberto(workspace, financistas) as conn:
        conn.execute("BEGIN")   # one snapshot: a write between the reads would show a version the rows do not match
        try:
            versao = edicao.ler_versao(conn, pessoa)
            correcoes = edicao.ler_correcoes(conn, pessoa).to_dicts()
            categorias = edicao.ler_dicionario(conn, pessoa).rename({"Tipo": "tipo"}).to_dicts()
            regras_da_pessoa = edicao.ler_mapeamento(conn, pessoa).to_dicts()
        finally:
            conn.rollback()
    aplicada = leitura.versao_aplicada(workspace, pessoa)
    return {"versao": versao, "versao_aplicada": aplicada, "pendente": versao != (aplicada or 0),
            "correcoes": correcoes, "categorias": categorias, "regras": regras_da_pessoa,
            "tipos": list(edicao.TIPOS)}


def efeito_da_regra(workspace: Path, pessoa: str, financistas: list[str], padrao: str) -> dict[str, int] | None:
    """What the person's rule ``padrao`` (already saved) does to her published transactions: how many
    it matches, wins and is barred from; None while the pipeline has published no transactions. The
    dictionary, rules and corrections are hers too, read in one snapshot."""
    with aberto(workspace, financistas) as conn:
        conn.execute("BEGIN")
        try:
            dicionario = edicao.ler_dicionario(conn, pessoa)
            mapeamento = edicao.ler_mapeamento(conn, pessoa)
            correcoes = edicao.ler_correcoes(conn, pessoa)
        finally:
            conn.rollback()
    fatos = leitura.fatos(workspace, pessoa)
    if fatos is None:
        return None
    return classificacao.efeito_da_regra(fatos, dicionario, mapeamento, padrao, correcoes)


def editado_em(workspace: Path) -> str | None:
    """When the last edit of anyone was saved (the newest ``editado_em`` of the versions); None before the first,
    or with no database yet. Read only (``edicao.abrir_leitura``): nothing is created or migrated."""
    with closing(edicao.abrir_leitura(banco.caminho(workspace))) as conn:
        if not _tem_tabela(conn, edicao.T_VERSAO):   # made by the server's first open of the edits
            return None
        return conn.execute(f"SELECT max(editado_em) FROM {edicao.T_VERSAO}").fetchone()[0]  # noqa: S608 -- the table is the rules' constant


def _tem_tabela(conn: sqlite3.Connection, tabela: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (tabela,)).fetchone() is not None


@contextmanager
def aberto(workspace: Path, financistas: list[str]) -> Iterator[sqlite3.Connection]:
    """The database open, with the rules' refusal (more than one person to inherit the old rows)
    turned into this module's."""
    try:
        with banco.aberto(workspace, financistas) as conn:
            yield conn
    except edicao.Recusa as recusa:
        raise Recusa(recusa.motivo, str(recusa)) from recusa


def gravar(workspace: Path, financistas: list[str], funcao: str, pessoa: str, *args: str | float | None) -> None:
    """One write of the person through the rules module (``funcao`` is its function), with its refusal
    turned into this module's."""
    with aberto(workspace, financistas) as conn:
        getattr(edicao, funcao)(conn, pessoa, *args)


def corrigir(workspace: Path, pessoa: str, financistas: list[str], transacao_id: str, subcategoria: str) -> None:
    """Set the category of one transaction, which must be one of hers the pipeline published: another
    person's is refused as if it did not exist."""
    if not leitura.existe(workspace, transacao_id, pessoa):
        raise Recusa("ausente", "essa transação não existe")
    gravar(workspace, financistas, "salvar_correcao", pessoa, transacao_id, subcategoria)


def desfazer(workspace: Path, pessoa: str, financistas: list[str], transacao_id: str) -> None:
    gravar(workspace, financistas, "excluir_correcao", pessoa, transacao_id)


def salvar_categoria(workspace: Path, pessoa: str, financistas: list[str], antiga: str | None,  # noqa: PLR0913 -- the person and the three fields of the record
                     subcategoria: str, categoria: str, tipo: str) -> None:
    """Create (``antiga`` None) or change one category of the person's dictionary."""
    gravar(workspace, financistas, "salvar_categoria", pessoa, antiga, subcategoria, categoria, tipo)


def excluir_categoria(workspace: Path, pessoa: str, financistas: list[str], subcategoria: str) -> None:
    gravar(workspace, financistas, "excluir_categoria", pessoa, subcategoria)


def salvar_regra(workspace: Path, pessoa: str, financistas: list[str], antigo: str | None, padrao: str,  # noqa: PLR0913 -- the person and the fields of the record
                 subcategoria: str) -> None:
    """Create (``antigo`` None) or change one classification rule of the person."""
    gravar(workspace, financistas, "salvar_regra", pessoa, antigo, padrao, subcategoria)


def excluir_regra(workspace: Path, pessoa: str, financistas: list[str], padrao: str) -> None:
    gravar(workspace, financistas, "excluir_regra", pessoa, padrao)


def explicacoes(workspace: Path, pessoa: str, financistas: list[str]) -> list[dict]:
    """The explanations of differences the person marked (account, end of the interval as ISO text,
    the difference then, the reason). Another person's are never in it."""
    with aberto(workspace, financistas) as conn:
        return edicao.ler_explicacoes(conn, pessoa).to_dicts()


def _instante(ate: str) -> datetime:
    """The end of an interval as the balance check holds it (UTC), read the way the pipeline reads it,
    or a refusal if the text is not an instant."""
    valor = pl.DataFrame({"ate": [ate]}).select(conferencia_saldo.instante("ate"))["ate"][0]  # the pipeline's one reading of an instant, not copied here
    if valor is None:
        raise Recusa("invalido", "o fim do intervalo não é um instante")
    return valor


def explicar(workspace: Path, pessoa: str, financistas: list[str], conta: str, ate: str, motivo: str) -> dict:  # noqa: PLR0913 -- the person and the three fields of the record
    """Mark the interval as a difference the person explains, with the difference it has now in the
    published table; only an interval of her accounts that does not close can be explained (another
    person's is "not found", as one that does not exist). Returns the record."""
    instante = _instante(ate)
    linha = leitura.intervalo(workspace, conta, instante, pessoa)
    if linha is None:
        raise Recusa("invalido", "intervalo não encontrado na conferência")
    if linha["estado"] not in (conferencia_saldo.NAO_FECHA, conferencia_saldo.EM_ABERTO, conferencia_saldo.EXPLICADO):
        raise Recusa("invalido", "esse intervalo já fecha: não há divergência a explicar")
    gravar(workspace, financistas, "salvar_explicacao", pessoa, conta, instante.isoformat(), linha["diferenca"], motivo)
    return {"conta": conta, "ate": instante.isoformat(), "diferenca": linha["diferenca"], "motivo": motivo.strip()}


def historico(workspace: Path, pessoa: str, financistas: list[str]) -> list[dict]:
    """What changed in the person's edits, newest first (``edicao.ler_historico``). Another person's never."""
    with aberto(workspace, financistas) as conn:
        return edicao.ler_historico(conn, pessoa)


def decisoes(workspace: Path, pessoa: str, financistas: list[str]) -> list[dict]:
    """The person's decisions on entries of her queue (``edicao.SCHEMA_DECISOES``). Another person's are
    never in it."""
    with aberto(workspace, financistas) as conn:
        return edicao.ler_decisoes(conn, pessoa).to_dicts()


def decidir(workspace: Path, pessoa: str, financistas: list[str], transacao_id: str, decisao: str,  # noqa: PLR0913 -- the person and the four fields of the decision
            motivo: str, mesmo_que: str | None) -> dict:
    """Record the person's answer to one case of her queue (the entry and the ``motivo`` it is there for),
    with the status and amount the case has now: the decision holds while the entry stays that way. A
    case that is not in her queue is "not found" (another person's too); ``mesmo_que`` must be an entry of
    hers (the same owner, so also of the same account). Returns the record."""
    caso = leitura.caso_da_fila(workspace, transacao_id, motivo, pessoa)
    if caso is None:
        raise Recusa("ausente", "esse caso não está na fila")
    if mesmo_que is not None and not leitura.lancamento_de(workspace, mesmo_que, pessoa):
        raise Recusa("invalido", "o outro lançamento não está nas suas contas")
    gravar(workspace, financistas, "salvar_decisao", pessoa, transacao_id, decisao, mesmo_que, motivo,
           caso["status"], caso["amount"])
    with aberto(workspace, financistas) as conn:
        gravada = edicao.ler_decisoes(conn, pessoa).filter(
            (pl.col("transacao_id") == transacao_id) & (pl.col("motivo_respondido") == motivo))
    return gravada.row(0, named=True)


def desfazer_decisao(workspace: Path, pessoa: str, financistas: list[str], transacao_id: str, motivo: str) -> None:
    gravar(workspace, financistas, "excluir_decisao", pessoa, transacao_id, motivo)


def desfazer_explicacao(workspace: Path, pessoa: str, financistas: list[str], conta: str, ate: str) -> None:
    gravar(workspace, financistas, "excluir_explicacao", pessoa, conta, _instante(ate).isoformat())
