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
from contextlib import contextmanager
from pathlib import Path

from ninho import banco
from ninho.financas import leitura, regras


class Recusa(Exception):
    """A write that was refused, with the message for the screen. ``motivo`` is the rules' own:
    "invalido", "conflito" or "ausente"."""

    def __init__(self, motivo: str, mensagem: str) -> None:
        super().__init__(mensagem)
        self.motivo = motivo


def ler(workspace: Path, pessoa: str, financistas: list[str]) -> dict:
    """What a screen needs to edit: the person's corrections, the categories to choose from, the
    version of her edits and the version the pipeline last applied (``pendente`` when they differ)."""
    edicao = regras.edicao(workspace)
    with _aberto(workspace, financistas) as conn:
        conn.execute("BEGIN")   # one snapshot: a write between the reads would show a version the rows do not match
        try:
            versao = edicao.ler_versao(conn, pessoa)
            correcoes = edicao.ler_correcoes(conn, pessoa).to_dicts()
            categorias = edicao.ler_dicionario(conn, pessoa).rename({"Tipo": "tipo"}).to_dicts()
            regras_da_pessoa = edicao.ler_mapeamento(conn, pessoa).to_dicts()
        finally:
            conn.rollback()
    aplicada = leitura.versao_aplicada(workspace)
    return {"versao": versao, "versao_aplicada": aplicada, "pendente": versao != (aplicada or 0),
            "correcoes": correcoes, "categorias": categorias, "regras": regras_da_pessoa,
            "tipos": list(edicao.TIPOS)}


def efeito_da_regra(workspace: Path, pessoa: str, financistas: list[str], padrao: str) -> dict[str, int] | None:
    """What the person's rule ``padrao`` (already saved) does to the published transactions: how many
    it matches, wins and is barred from; None while the pipeline has published no transactions. The
    transactions are the house's, not filtered by person (df-8x0m.23.6.8.8); the dictionary, rules
    and corrections are the person's, read in one snapshot."""
    edicao = regras.edicao(workspace)
    with _aberto(workspace, financistas) as conn:
        conn.execute("BEGIN")
        try:
            dicionario = edicao.ler_dicionario(conn, pessoa)
            mapeamento = edicao.ler_mapeamento(conn, pessoa)
            correcoes = edicao.ler_correcoes(conn, pessoa)
        finally:
            conn.rollback()
    fatos = leitura.fatos(workspace)
    if fatos is None:
        return None
    return regras.classificacao(workspace).efeito_da_regra(fatos, dicionario, mapeamento, padrao, correcoes)


@contextmanager
def _aberto(workspace: Path, financistas: list[str]) -> Iterator[sqlite3.Connection]:
    """The database open, with the rules' refusal (more than one person to inherit the old rows)
    turned into this module's."""
    try:
        with banco.aberto(workspace, financistas) as conn:
            yield conn
    except regras.edicao(workspace).Recusa as recusa:
        raise Recusa(recusa.motivo, str(recusa)) from recusa


def _gravar(workspace: Path, financistas: list[str], funcao: str, pessoa: str, *args: str | None) -> None:
    with _aberto(workspace, financistas) as conn:
        getattr(regras.edicao(workspace), funcao)(conn, pessoa, *args)


def corrigir(workspace: Path, pessoa: str, financistas: list[str], transacao_id: str, subcategoria: str) -> None:
    """Set the category of one transaction, which must be one the pipeline published."""
    if not leitura.existe(workspace, transacao_id):
        raise Recusa("ausente", "essa transação não existe")
    _gravar(workspace, financistas, "salvar_correcao", pessoa, transacao_id, subcategoria)


def desfazer(workspace: Path, pessoa: str, financistas: list[str], transacao_id: str) -> None:
    _gravar(workspace, financistas, "excluir_correcao", pessoa, transacao_id)


def salvar_categoria(workspace: Path, pessoa: str, financistas: list[str], antiga: str | None,  # noqa: PLR0913 -- the person and the three fields of the record
                     subcategoria: str, categoria: str, tipo: str) -> None:
    """Create (``antiga`` None) or change one category of the person's dictionary."""
    _gravar(workspace, financistas, "salvar_categoria", pessoa, antiga, subcategoria, categoria, tipo)


def excluir_categoria(workspace: Path, pessoa: str, financistas: list[str], subcategoria: str) -> None:
    _gravar(workspace, financistas, "excluir_categoria", pessoa, subcategoria)


def salvar_regra(workspace: Path, pessoa: str, financistas: list[str], antigo: str | None, padrao: str,  # noqa: PLR0913 -- the person and the fields of the record
                 subcategoria: str) -> None:
    """Create (``antigo`` None) or change one classification rule of the person."""
    _gravar(workspace, financistas, "salvar_regra", pessoa, antigo, padrao, subcategoria)


def excluir_regra(workspace: Path, pessoa: str, financistas: list[str], padrao: str) -> None:
    _gravar(workspace, financistas, "excluir_regra", pessoa, padrao)
