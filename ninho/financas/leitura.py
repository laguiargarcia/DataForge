"""Reading the finance tables the pipeline publishes, read-only (docs/architecture-v2/published-tables.md).

The server never writes to the lake and reads only published tables, straight from their Delta files
under ``data/curated`` of the workspace's state folder (``ninho.financas.pastas``). Every read goes through ``_ler``, given one of the table constants
below: the quality gate refuses a table outside the pipeline's published list (rule DF006,
docs/quality-gate.md). Every read runs on a pool whose threads live as long as the
process: on Windows a Delta read on a thread that then ends crashes the process tens of reads later
(df-5lk8), and the server's request threads end when idle.
"""
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path

import polars as pl

from ninho.financas import pastas

TABELA = "fact_transaction_classified"
# The columns the route hands out, as the pipeline names them: what a screen needs to show a
# transaction and correct its category; a column missing here fails the read instead of answering less.
COLUNAS = (
    "id", "date", "anomes_key", "description_normalized", "amount_signed", "account_type",
    "categoria", "subcategoria", "corrigida",
)

# What the month's summary reads, as the pipeline names them: (table, column) of each single figure.
SAUDE = "report_saude"
SAUDE_CATEGORIA = "report_saude_categoria"
FATURA = ("report_cartao", "proxima_fatura")
NA_CONTA = ("report_liquidity", "caixa_saldo")
# Whether that figure counts an account by its calculated balance, because the bank's contradicted itself (df-27rx1).
NA_CONTA_CORRIGIDO = ("report_liquidity", "caixa_corrigido")
# Whether an account's balance in that figure does not close with its transactions (df-19vnu): only a notice.
NA_CONTA_NAO_FECHA = ("report_liquidity", "caixa_nao_fecha")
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

# The accounts the admin lists to say whose each one is: the published column and the name the route gives it.
CONTAS = "dim_account"
ITENS = "dim_item"   # each bank connection as the latest fetch saw it, by its number (df-qrc49.7)
COLUNAS_CONTAS = {"account_uuid": "account_uuid", "name": "nome", "institution": "instituicao", "type": "tipo"}

# The holdings the Investimentos screen lists: the published column and the name the route gives it.
HOLDINGS = "report_investimentos_holdings"
COLUNAS_HOLDINGS = {"holding_uuid": "holding_uuid", "name": "nome", "institution": "instituicao", "subtype": "subtipo",
                    "due_date": "vencimento", "current_value": "valor"}

# What the classification reads whole, and the version of the edits the pipeline last applied.
FATOS = "fact_transaction"
APLICADA = "edicao_aplicada"

# The accounts a statement is matched against: an internal table of the cleansed layer, outside the
# published list (df-br03u).
CONTAS_DO_EXTRATO = "accounts"

_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ninho-delta")


class TabelaAusente(LookupError):
    """The published table does not exist yet: the pipeline has not run in this workspace."""


def _de(dono: str | None) -> pl.Expr:
    """The rows of ``dono`` (the column ``pessoa`` of a published table, df-8x0m.23.6.8.4): a person's
    id, or None for the rows of an account nobody owns. Every read of rows below takes it, so the
    filter goes into the Delta scan."""
    return pl.col("pessoa").is_null() if dono is None else pl.col("pessoa") == dono


def transacoes(workspace: Path, dono: str | None) -> list[dict]:
    """The transactions of ``dono`` over all months, newest first, each with ``banco``: the institution of its
    account in the published ``dim_account`` (None for an account the table does not have). Two reads."""
    bancos = _ler(workspace, CONTAS, lambda t: t.select("account_uuid", pl.col("institution").alias("banco")).unique("account_uuid"))
    linhas = _ler(workspace, TABELA, lambda t: t.filter(_de(dono)).select(*COLUNAS, "account_uuid"))
    return (linhas.join(bancos, on="account_uuid", how="left").drop("account_uuid")
            .sort(["date", "id"], descending=True).to_dicts())


def meses(workspace: Path, dono: str | None) -> list[str]:
    """The months (``AAAA-MM``) in which ``dono`` has transactions, newest first."""
    anomes = _ler(workspace, TABELA, lambda tabela: (
        tabela.filter(_de(dono)).select("anomes_key").unique().sort("anomes_key", descending=True)))["anomes_key"].to_list()
    return [f"{a // 100}-{a % 100:02d}" for a in anomes]


def resumo(workspace: Path, mes: date, dono: str | None, ate: date | None = None) -> dict:
    """The summary of ``dono`` in the month of ``mes``: totals, the single figures and the outgoings by
    category, from her rows of each table (each ``report_*`` has one row of hers per month and figure).

    With ``ate``, the summary of the months from ``mes`` to ``ate``, both included (df-ynlyt): what came
    in, went out and was left, and each category with its transactions, add up over the months; the
    single figures (cash, invested, next card bill) are balances, so they are the ones of ``ate``.

    ``parcela`` is the category's fraction of
    what went out (None when nothing went out), ``largura`` its fraction of the biggest category.
    Money is in the published unit, as in the transactions route; a figure the month has no row for
    is None. Categories come biggest first, ties by name as a person reads it (accents and case do
    not count); each lists its cash transactions, newest first (``valor`` positive: what went out).
    """
    primeiro = mes.year * 100 + mes.month
    ultimo = primeiro if ate is None else ate.year * 100 + ate.month
    no_periodo = pl.col("anomes_key").is_between(primeiro, ultimo) & _de(dono)

    def do_periodo(*colunas):
        return lambda t: t.filter(no_periodo).select(colunas)

    def do_mes(*colunas):
        return lambda t: t.filter((pl.col("anomes_key") == ultimo) & _de(dono)).select(colunas)

    def figura(linhas, coluna):
        return linhas[coluna][0] if linhas.height else None

    def soma(valores: pl.Series):
        return None if valores.null_count() == valores.len() else valores.sum()

    saude = _ler(workspace, SAUDE, do_periodo("entradas", "saidas_total", "sobra"))
    saude = {coluna: soma(saude[coluna]) for coluna in saude.columns}
    saidas = sorted(_ler(workspace, SAUDE_CATEGORIA, do_periodo("grupo", "categoria", "valor")).filter(
        pl.col("grupo") != GRUPO_ENTRADAS).group_by("grupo", "categoria", maintain_order=True).agg(pl.col("valor").sum()).to_dicts(),
        key=lambda c: (-c["valor"], _alfabetica(c["categoria"])))
    fatura = figura(_ler(workspace, FATURA[0], do_mes(FATURA[1])), FATURA[1])
    # A report_liquidity written before df-27rx1 or df-19vnu lacks their flag until the next run: False.
    marcas = (NA_CONTA_CORRIGIDO[1], NA_CONTA_NAO_FECHA[1])

    def com_marcas(t):
        faltam = [m for m in marcas if m not in t.collect_schema()]
        return do_mes(NA_CONTA[1], *marcas)(t.with_columns(pl.lit(False).alias(m) for m in faltam))

    conta = _ler(workspace, NA_CONTA[0], com_marcas)
    na_conta = figura(conta, NA_CONTA[1])
    na_conta_corrigido = bool(figura(conta, NA_CONTA_CORRIGIDO[1]))
    na_conta_nao_fecha = bool(figura(conta, NA_CONTA_NAO_FECHA[1]))
    investido = figura(_ler(workspace, INVESTIDO[0], do_mes(INVESTIDO[1])), INVESTIDO[1])
    caixa = _ler(workspace, TABELA, lambda t: t.filter(no_periodo & pl.col("cash_flag")).select(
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
    return {"entrou": saude["entradas"], "saiu": total, "sobrou": saude["sobra"], "fatura": fatura,
            "na_conta": na_conta, "na_conta_corrigido": na_conta_corrigido, "na_conta_nao_fecha": na_conta_nao_fecha,
            "investido": investido,
            "categorias": categorias}


def _alfabetica(nome: str) -> tuple[str, str]:
    """The sort key of a name in reading order: without accents and case first, the name itself to
    settle what is left."""
    sem_acento = "".join(c for c in unicodedata.normalize("NFD", nome) if not unicodedata.combining(c))
    return sem_acento.casefold(), nome


def _ler(workspace: Path, tabela: str, consulta, camada: str = "curated") -> pl.DataFrame:
    """The table of the lake, under ``consulta``. The only read of the lake in ninho: the quality gate
    (DF006) refuses a ``tabela`` that is not one of this module's constants naming a published table,
    and a ``camada`` other than curated."""
    caminho = pastas.estado(workspace) / "data" / camada / tabela
    if not (caminho / "_delta_log").is_dir():
        raise TabelaAusente(str(caminho))
    try:
        return _POOL.submit(lambda: consulta(pl.scan_delta(str(caminho))).collect()).result()  # noqa: TID251 -- ninho cannot import dataforge.delta_pool; this pool is its own
    except pl.exceptions.ColumnNotFoundError as erro:   # still a failed read; the error names the table
        raise pl.exceptions.ColumnNotFoundError(f"{caminho.name}: {erro}") from erro


def existe(workspace: Path, transacao_id: str, dono: str) -> bool:
    """Whether the pipeline published a transaction of ``dono`` with this id."""
    return _ler(workspace, TABELA, lambda t: t.filter((pl.col("id") == transacao_id) & _de(dono)).select("id")).height > 0


def existentes(workspace: Path, transacao_ids: list[str], dono: str) -> set[str]:
    """Which of ``transacao_ids`` the pipeline published for ``dono``: ``existe`` for many ids, one read."""
    achadas = _ler(workspace, TABELA, lambda t: t.filter(pl.col("id").is_in(transacao_ids) & _de(dono)).select("id"))
    return set(achadas["id"].to_list())


def para_triagem(workspace: Path, dono: str) -> list[dict]:
    """What the triage of ``dono`` judges and reports, over all months: each published transaction's ``id``,
    ``date``, ``description_normalized``, ``amount_signed`` and ``subcategoria``, one read."""
    colunas = ("id", "date", "description_normalized", "amount_signed", "subcategoria")
    return _ler(workspace, TABELA, lambda t: t.filter(_de(dono)).select(colunas).sort(["date", "id"])).to_dicts()


def valor(workspace: Path, transacao_id: str, dono: str) -> float | None:
    """The ``amount_signed`` of the transaction of ``dono`` the pipeline published with this id; None when she has none."""
    linhas = _ler(workspace, TABELA, lambda t: t.filter((pl.col("id") == transacao_id) & _de(dono)).select("amount_signed"))
    return linhas["amount_signed"][0] if linhas.height else None


def divididas(workspace: Path, pares: set[tuple[str, str]]) -> dict[tuple[str, str], dict]:
    """The ``date``, ``description_normalized`` and ``amount_signed`` of each published transaction (owner, id) of
    <pares>, whoever owns it (a split is seen by two people): one read. A pair whose id is no longer published, or
    whose account has another owner now, is absent."""
    linhas = _ler(workspace, TABELA, lambda t: t.filter(pl.col("id").is_in([i for _, i in pares])).select(
        "pessoa", "id", "date", "description_normalized", "amount_signed"))
    return {(linha["pessoa"], linha["id"]): linha for linha in linhas.to_dicts() if (linha["pessoa"], linha["id"]) in pares}


def caso_da_fila(workspace: Path, transacao_id: str, motivo: str, dono: str) -> dict | None:
    """The row of ``dono`` in the published ``lancamentos_suspeitos`` for this entry and reason (its
    ``status`` and ``amount``), or None when the queue has no such case of hers."""
    linhas = _ler(workspace, SUSPEITOS, lambda t: t.filter(
        (pl.col("transaction_id") == transacao_id) & (pl.col("motivo") == motivo) & _de(dono)).select("status", "amount"))
    return linhas.row(0, named=True) if linhas.height else None


def lancamento_de(workspace: Path, transacao_id: str, dono: str) -> bool:
    """Whether the entry is one of ``dono``'s the pipeline published: a classified transaction or a
    case of her queue (an entry the pipeline took out is only in the queue)."""
    if existe(workspace, transacao_id, dono):
        return True
    return _ler(workspace, SUSPEITOS, lambda t: t.filter(
        (pl.col("transaction_id") == transacao_id) & _de(dono)).select("transaction_id")).height > 0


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
        linhas = _ler(workspace, APLICADA, da_pessoa)
    except TabelaAusente:
        return None
    return linhas["versao"][0] if linhas.height else 0


def fatos(workspace: Path, dono: str) -> pl.DataFrame | None:
    """The rows of ``dono`` in the published ``fact_transaction`` (every column, as the classification
    reads it); None when the pipeline has not published it yet."""
    try:
        return _ler(workspace, FATOS, lambda t: t.filter(_de(dono)))
    except TabelaAusente:
        return None


def contas(workspace: Path) -> pl.DataFrame | None:
    """``cleansed.accounts`` (id, type, number, transfer_number: what a statement's account is matched
    against); None when the pipeline has not published it yet."""
    try:
        return _ler(workspace, CONTAS_DO_EXTRATO, lambda t: t, camada="cleansed")  # noqa: DF006 -- internal table read until df-br03u publishes what the statement needs
    except TabelaAusente:
        return None


def contas_publicadas(workspace: Path) -> list[dict]:
    """Every account of the published ``dim_account`` (``account_uuid``, ``nome``, ``instituicao``,
    ``tipo``), by institution and name. Not filtered by person: it is what the admin marks owners on."""
    return _ler(workspace, CONTAS, lambda t: (
        t.select(list(COLUNAS_CONTAS)).rename(COLUNAS_CONTAS).sort(["instituicao", "nome", "account_uuid"]))).to_dicts()


def donos_publicados(workspace: Path) -> dict[str, str | None]:
    """The owner the pipeline last stamped on each account of the published ``dim_account`` (its
    ``pessoa``, None when nobody's), by ``account_uuid``: what the marks looked like at the last run."""
    return dict(_ler(workspace, CONTAS, lambda t: t.select("account_uuid", "pessoa")).iter_rows())


def itens_das_contas(workspace: Path) -> dict[str, str | None]:
    """The item that brought each account of the published ``dim_account`` (its ``pluggy_item_id``), by
    ``account_uuid``. Empty while the table still has no such column (a lake from before df-qrc49.5, until
    the next run): no account is then given to the person of its item."""
    try:
        return dict(_ler(workspace, CONTAS, lambda t: t.select("account_uuid", "pluggy_item_id")).iter_rows())
    except pl.exceptions.ColumnNotFoundError:
        return {}


def contas_por_item(workspace: Path) -> dict[str, list[dict]]:
    """The accounts each item brought, by the item's id (``pluggy_item_id`` of the published ``dim_account``):
    each one's ``account_uuid``, ``name`` and ``institution``. Empty while the table is not published or has
    no such column yet."""
    try:
        contas = _ler(workspace, CONTAS, lambda t: t.select("pluggy_item_id", "account_uuid", "name", "institution").sort("account_uuid"))
    except (TabelaAusente, pl.exceptions.ColumnNotFoundError):
        return {}
    por_item: dict[str, list[dict]] = {}
    for conta in contas.to_dicts():
        por_item.setdefault(conta.pop("pluggy_item_id"), []).append(conta)
    return por_item


def itens_coletados(workspace: Path) -> dict[int, dict]:
    """What the latest fetch saw of each bank connection, by its number in the app's items table (the
    published ``dim_item``): ``status``, ``last_updated_at`` and ``stale``. Empty before the first run that
    publishes it; an item connected after the latest fetch is not in it."""
    try:
        itens = _ler(workspace, ITENS, lambda t: t.select("item", "status", "last_updated_at", "stale"))
    except TabelaAusente:
        return {}
    return {item.pop("item"): item for item in itens.to_dicts()}


def donos_pelo_id_pluggy(workspace: Path) -> dict[str, str | None] | None:
    """The owner of each account of the published ``dim_account`` (its ``pessoa``, None when nobody's), by
    ``pluggy_account_id``, the ``id`` the account has in ``cleansed.accounts`` (not ``account_uuid``). None
    while the table is not published or lacks one of the two columns: owners unknown, not nobody's."""
    try:
        return dict(_ler(workspace, CONTAS, lambda t: t.select("pluggy_account_id", "pessoa")).iter_rows())
    except (TabelaAusente, pl.exceptions.ColumnNotFoundError):
        return None


def holdings_ativos(workspace: Path, dono: str | None) -> list[dict]:
    """The active holdings of ``dono`` in the published ``report_investimentos_holdings`` (``holding_uuid``, ``nome``,
    ``instituicao``, ``subtipo``, ``vencimento``, ``valor``), larger value first: the ones that count in the
    Investido and are worth more than zero (the bank keeps sending a fully withdrawn holding, worth 0; df-5tb8h)."""
    return _ler(workspace, HOLDINGS, lambda t: (
        t.filter(_de(dono) & pl.col("conta_no_investido") & (pl.col("current_value") > 0))
        .select(list(COLUNAS_HOLDINGS)).rename(COLUNAS_HOLDINGS)
        .sort(["valor", "holding_uuid"], descending=[True, False]))).to_dicts()


def conferencia_saldo(workspace: Path, dono: str | None) -> list[dict] | None:
    """The balance check of ``dono``'s accounts, one row per account and interval, as the pipeline
    publishes it; None when the pipeline has not published it yet. Dates and instants come as ISO text."""
    try:
        return _em_iso(_ler(workspace, CONFERENCIA, lambda t: t.filter(_de(dono)).select(COLUNAS_CONFERENCIA)))
    except TabelaAusente:
        return None


def lancamentos_suspeitos(workspace: Path, dono: str | None) -> list[dict] | None:
    """The suspect entries of ``dono``'s accounts, one row per entry and reason; None when not published
    yet. Same as above."""
    try:
        return _em_iso(_ler(workspace, SUSPEITOS, lambda t: t.filter(_de(dono)).select(COLUNAS_SUSPEITOS)))
    except TabelaAusente:
        return None


def _em_iso(linhas: pl.DataFrame) -> list[dict]:
    return [{coluna: _iso(valor) for coluna, valor in linha.items()} for linha in linhas.to_dicts()]


def _iso(valor):
    """A date or instant as ISO text. An instant keeps the offset the table holds it with (UTC): it is
    written, never converted to another zone (polars hands it back with the UTC zone, which needs the
    ``tzdata`` package on Windows, a dependency since df-i4vo)."""
    return valor.isoformat() if isinstance(valor, date | datetime) else valor


def intervalo(workspace: Path, conta: str, ate: datetime, dono: str) -> dict | None:
    """The interval of ``dono``'s account ending at ``ate`` (an instant, UTC), or None when the table or
    such an interval does not exist."""
    try:
        linhas = _ler(workspace, CONFERENCIA, lambda t: t.filter(
            (pl.col("account_uuid") == conta) & (pl.col("ate") == ate) & _de(dono)).select("estado", "diferenca"))
    except TabelaAusente:
        return None
    return linhas.row(0, named=True) if linhas.height else None
