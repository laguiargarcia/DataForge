"""Reading the finance tables the pipeline publishes, read-only (docs/architecture-v2/published-tables.md).

The server never writes to the lake and reads only published tables, straight from their Delta files
under ``<workspace>/data/curated``. Every read runs on a pool whose threads live as long as the
process: on Windows a Delta read on a thread that then ends crashes the process tens of reads later
(df-5lk8), and the server's request threads end when idle.
"""
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path

import polars as pl

TABELA = "fact_transaction_classified"
# The columns the route hands out, as the pipeline names them: what a screen needs to show a
# transaction and correct its category. The declared schema of the published tables is still to be
# written (published-tables.md); a column missing here fails the read instead of answering less.
COLUNAS = (
    "id", "date", "anomes_key", "description_normalized", "amount_signed", "account_type",
    "categoria", "subcategoria", "corrigida",
)

# What the month's summary reads, as the pipeline names them: (table, column) of each single figure.
SAUDE = "report_saude"
SAUDE_CATEGORIA = "report_saude_categoria"
FATURA = ("report_cartao", "proxima_fatura")
NA_CONTA = ("report_liquidity", "caixa_saldo")
INVESTIDO = ("report_investimentos", "posicao")
GRUPO_ENTRADAS = "Entradas"   # the group of the incomes in report_saude_categoria; the others are the outgoings' Tipo

CONFERENCIA = "conferencia_saldo"
SUSPEITOS = "lancamentos_suspeitos"
# What the balance check's screen reads of the two tables, as the pipeline names them; a column
# missing here fails the read instead of reaching the screen as a missing field.
COLUNAS_CONFERENCIA = (
    "account_uuid", "de", "ate", "coletado_em", "saldo_de", "saldo_ate", "variacao_saldo", "soma_lancamentos",
    "n_lancamentos", "diferenca", "diferenca_acumulada", "estado", "explicacao",
)
COLUNAS_SUSPEITOS = (
    "transaction_id", "account_uuid", "date", "amount", "description", "status", "motivo", "primeira_coleta",
    "ultima_coleta", "n_coletas", "intervalo_de", "intervalo_ate", "intervalo_estado",
)

# The accounts the admin's control panel lists: the published column and the name the route gives it.
CONTAS = "dim_account"
COLUNAS_CONTAS = {"account_uuid": "account_uuid", "name": "nome", "institution": "instituicao", "type": "tipo"}

# The holdings the Investimentos screen lists: the published column and the name the route gives it.
HOLDINGS = "report_investimentos_holdings"
COLUNAS_HOLDINGS = {"holding_uuid": "holding_uuid", "name": "nome", "institution": "instituicao", "subtype": "subtipo",
                    "due_date": "vencimento", "current_value": "valor", "conta_no_investido": "conta_no_investido"}

_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ninho-delta")


class TabelaAusente(LookupError):
    """The published table does not exist yet: the pipeline has not run in this workspace."""


def transacoes_do_mes(workspace: Path, mes: date) -> list[dict]:
    """The transactions of the month of ``mes`` (its ``anomes_key``), newest first."""
    anomes = mes.year * 100 + mes.month

    linhas = _ler(workspace / "data" / "curated" / TABELA, lambda tabela: (
        tabela.filter(pl.col("anomes_key") == anomes).select(COLUNAS).sort(["date", "id"], descending=True)))
    return linhas.to_dicts()


def meses(workspace: Path) -> list[str]:
    """The months (``AAAA-MM``) that have transactions, newest first."""
    anomes = _ler(workspace / "data" / "curated" / TABELA, lambda tabela: (
        tabela.select("anomes_key").unique().sort("anomes_key", descending=True)))["anomes_key"].to_list()
    return [f"{a // 100}-{a % 100:02d}" for a in anomes]


def resumo(workspace: Path, mes: date) -> dict:
    """The summary of the month of ``mes``: totals, the single figures and the outgoings by category.

    ``parcela`` is the category's fraction of
    what went out (None when nothing went out), ``largura`` its fraction of the biggest category.
    Money is in the published unit, as in the transactions route; a figure the month has no row for
    is None. Categories come biggest first, ties by name as a person reads it (accents and case do
    not count); each lists its cash transactions, newest first (``valor`` positive: what went out).
    """
    anomes = mes.year * 100 + mes.month
    curated = workspace / "data" / "curated"

    def do_mes(tabela, colunas):
        return _ler(curated / tabela, lambda t: t.filter(pl.col("anomes_key") == anomes).select(colunas))

    def figura(par):
        linhas = do_mes(par[0], par[1])
        return linhas[par[1]][0] if linhas.height else None

    saude = do_mes(SAUDE, ["entradas", "saidas_total", "sobra"]).to_dicts()
    saude = saude[0] if saude else {"entradas": None, "saidas_total": None, "sobra": None}
    saidas = sorted(do_mes(SAUDE_CATEGORIA, ["grupo", "categoria", "valor"]).filter(
        pl.col("grupo") != GRUPO_ENTRADAS).to_dicts(), key=lambda c: (-c["valor"], _alfabetica(c["categoria"])))
    caixa = _ler(curated / TABELA, lambda t: t.filter((pl.col("anomes_key") == anomes) & pl.col("cash_flag")).select(
        "id", "date", "etl_merchant_key", "amount_signed", "account_type", "Tipo", "categoria"
    ).sort(["date", "id"], descending=[True, False])).to_dicts()

    total = saude["saidas_total"]
    maior = saidas[0]["valor"] if saidas else 0
    categorias = [{
        "grupo": c["grupo"], "categoria": c["categoria"], "valor": c["valor"],
        "parcela": c["valor"] / total if total else None,
        "largura": max(c["valor"] / maior, 0) if maior > 0 else 0,
        "transacoes": [{"id": t["id"], "date": t["date"], "nome": t["etl_merchant_key"],
                        "valor": -t["amount_signed"], "conta": t["account_type"]}
                       for t in caixa if t["Tipo"] == c["grupo"] and t["categoria"] == c["categoria"]],
    } for c in saidas]
    return {"entrou": saude["entradas"], "saiu": total, "sobrou": saude["sobra"], "fatura": figura(FATURA),
            "na_conta": figura(NA_CONTA), "investido": figura(INVESTIDO), "categorias": categorias}


def _alfabetica(nome: str) -> tuple[str, str]:
    """The sort key of a name in reading order: without accents and case first, the name itself to
    settle what is left."""
    sem_acento = "".join(c for c in unicodedata.normalize("NFD", nome) if not unicodedata.combining(c))
    return sem_acento.casefold(), nome


def _ler(caminho: Path, consulta) -> pl.DataFrame:
    if not (caminho / "_delta_log").is_dir():
        raise TabelaAusente(str(caminho))
    try:
        return _POOL.submit(lambda: consulta(pl.scan_delta(str(caminho))).collect()).result()  # noqa: TID251 -- ninho cannot import dataforge.delta_pool; this pool is its own
    except pl.exceptions.ColumnNotFoundError as erro:   # still a failed read; the error names the table
        raise pl.exceptions.ColumnNotFoundError(f"{caminho.name}: {erro}") from erro


def existe(workspace: Path, transacao_id: str) -> bool:
    """Whether the pipeline published a transaction with this id."""
    tabela = workspace / "data" / "curated" / TABELA
    return _ler(tabela, lambda t: t.filter(pl.col("id") == transacao_id).select("id")).height > 0


def versao_aplicada(workspace: Path, pessoa: str) -> int | None:
    """The version of the person's edits the pipeline last classified with (0 for a person it found
    no edits of); None before its first run. The table is one row per person (df-8x0m.23.6.8.5); one
    still in the shape from before people (one number, no ``pessoa``) is the version of the one person
    the pipeline classified for, and counts for everyone until the next run replaces it."""
    def da_pessoa(tabela: pl.LazyFrame) -> pl.LazyFrame:
        if "pessoa" not in tabela.collect_schema().names():
            return tabela.select("versao")
        return tabela.filter(pl.col("pessoa") == pessoa).select("versao")

    try:
        linhas = _ler(workspace / "data" / "curated" / "edicao_aplicada", da_pessoa)
    except TabelaAusente:
        return None
    return linhas["versao"][0] if linhas.height else 0


def fatos(workspace: Path) -> pl.DataFrame | None:
    """The published ``fact_transaction`` (every column, as the classification reads it); None when
    the pipeline has not published it yet. Not filtered by person: the table is the house's
    (df-8x0m.23.6.8.8)."""
    try:
        return _ler(workspace / "data" / "curated" / "fact_transaction", lambda t: t)
    except TabelaAusente:
        return None


def contas(workspace: Path) -> pl.DataFrame | None:
    """``cleansed.accounts`` (id, type, number, transfer_number: what a statement's account is matched
    against); None when the pipeline has not published it yet."""
    try:
        return _ler(workspace / "data" / "cleansed" / "accounts", lambda t: t)
    except TabelaAusente:
        return None


def contas_publicadas(workspace: Path) -> list[dict]:
    """Every account of the published ``dim_account`` (``account_uuid``, ``nome``, ``instituicao``,
    ``tipo``), by institution and name. Not filtered by person: it is what the admin marks owners on."""
    return _ler(workspace / "data" / "curated" / CONTAS, lambda t: (
        t.select(list(COLUNAS_CONTAS)).rename(COLUNAS_CONTAS).sort(["instituicao", "nome", "account_uuid"]))).to_dicts()


def holdings_publicados(workspace: Path) -> list[dict]:
    """Every holding of the published ``report_investimentos_holdings`` (``holding_uuid``, ``nome``,
    ``instituicao``, ``subtipo``, ``vencimento``, ``valor``, ``conta_no_investido``): the ones in the
    Investido first, larger value first. Not filtered by person: the table is the house's."""
    return _ler(workspace / "data" / "curated" / HOLDINGS, lambda t: (
        t.select(list(COLUNAS_HOLDINGS)).rename(COLUNAS_HOLDINGS)
        .sort(["conta_no_investido", "valor", "holding_uuid"], descending=[True, True, False], nulls_last=True))).to_dicts()


def conferencia_saldo(workspace: Path) -> list[dict] | None:
    """The balance check, one row per account and interval, as the pipeline publishes it; None when
    the pipeline has not published it yet. Not filtered by person: the table is the house's
    (df-8x0m.23.6.8.8). Dates and instants come as ISO text."""
    return _publicada(workspace, CONFERENCIA, COLUNAS_CONFERENCIA)


def lancamentos_suspeitos(workspace: Path) -> list[dict] | None:
    """The suspect entries, one row per entry and reason; None when not published yet. Same as above."""
    return _publicada(workspace, SUSPEITOS, COLUNAS_SUSPEITOS)


def _publicada(workspace: Path, tabela: str, colunas: tuple[str, ...]) -> list[dict] | None:
    try:
        linhas = _ler(workspace / "data" / "curated" / tabela, lambda t: t.select(colunas)).to_dicts()
    except TabelaAusente:
        return None
    return [{coluna: _iso(valor) for coluna, valor in linha.items()} for linha in linhas]


def _iso(valor):
    """A date or instant as ISO text. An instant keeps the offset the table holds it with (UTC): it is
    written, never converted to another zone (polars hands it back with the UTC zone, which needs the
    ``tzdata`` package on Windows, a dependency since df-i4vo)."""
    return valor.isoformat() if isinstance(valor, date | datetime) else valor


def intervalo(workspace: Path, conta: str, ate: datetime) -> dict | None:
    """The interval of the account ending at ``ate`` (an instant, UTC), or None when the table or
    the interval does not exist."""
    try:
        linhas = _ler(workspace / "data" / "curated" / CONFERENCIA, lambda t: t.filter(
            (pl.col("account_uuid") == conta) & (pl.col("ate") == ate)).select("estado", "diferenca"))
    except TabelaAusente:
        return None
    return linhas.row(0, named=True) if linhas.height else None
