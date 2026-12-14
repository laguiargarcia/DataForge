"""report_lib.py — Pure Polars helpers for GetFinance report v2 (df-dgu).

Task 1 (df-u6r): liquidity_per_month — semi-additive liquidity aggregate per month.
"""

from datetime import timedelta

import polars as pl

from ninho.financas.conferencias.conferencia_saldo import EM_ABERTO, NAO_FECHA
from ninho.financas.publicadas import PUBLICADAS
from ninho.financas.regras.classificacao import SUB_INVESTIMENTOS

MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]

# Two balances that differ by less than this are the same snapshot's (they are rounded to the cent).
_MEIO_CENTAVO = 0.005

# The owner of a row (published-tables.md, "The owner of each row"); functions.py::OWNER in the scripts.
PESSOA = "pessoa"


def por_pessoa(calcular, *tabelas: pl.DataFrame) -> pl.DataFrame:
    """`calcular(*tabelas)` once per owner, on that owner's rows of each table (df-8x0m.23.6.8.6): its
    result with the column `pessoa` added last, one block per owner, by owner, the rows nobody owns
    (pessoa null) last, as a block of their own. Each table must have `pessoa`; `calcular` gets them
    without it, so what it computes for one owner is what it computed before for everyone. With no
    rows at all it runs once, on the empty tables, as nobody's."""
    donos = pl.concat([t.select(PESSOA) for t in tabelas])[PESSOA]
    ordem = donos.drop_nulls().unique().sort().to_list() + ([None] if donos.null_count() or donos.is_empty() else [])
    blocos = [
        calcular(*(t.filter(pl.col(PESSOA).eq_missing(dono)).drop(PESSOA) for t in tabelas))
        .with_columns(pl.lit(dono, dtype=pl.String).alias(PESSOA))
        for dono in ordem
    ]
    return pl.concat(blocos)

_OUTPUT_SCHEMA = {
    "anomes_key": pl.Int32,
    "mes_ano": pl.String,
    "cash_disponivel": pl.Float64,
    "card_outstanding": pl.Float64,
    "saldo_disponivel": pl.Float64,
    "saidas_conta": pl.Float64,
    # caixa_saldo appends AFTER the v2 columns: Excel Csv.Document may pin Columns=<count at
    # authoring>, so a mid-table insert would displace the v2 columns out of the read window.
    "caixa_saldo": pl.Float64,
    # True when an account's balance in the month is the calculated one, not the bank's (df-27rx1).
    "caixa_corrigido": pl.Boolean,
    # True when an account's balance in the month does not close with its transactions and was not corrected:
    # the bank's balance or a transaction still to arrive may be wrong, nobody knows which (df-19vnu).
    "caixa_nao_fecha": pl.Boolean,
}


def _empty_result() -> pl.DataFrame:
    return pl.DataFrame({col: pl.Series([], dtype=dtype) for col, dtype in _OUTPUT_SCHEMA.items()})


def _saldo_calculado(snap: pl.DataFrame, conferencia: pl.DataFrame) -> pl.DataFrame:
    """The BANK snapshots with the calculated balance where the bank's contradicts itself (df-27rx1).

    A snapshot takes the conferência interval of the same account that ended last on or before its day
    (`coletado_em`), and only when that interval's `saldo_ate` is the snapshot's balance: the same bank
    snapshot (a day that repeats it, too). When that interval is `saldo_contraditorio`, `available` and
    `balance` become its `saldo_calculado` and `caixa_corrigido` is True; with no calculated balance (no base to
    start from) the bank's stays. Otherwise, when that interval is `em_aberto` or `nao_fecha` (not explained),
    the balance stays the bank's and `caixa_nao_fecha` is True: only a notice, since nobody knows whether the
    balance or a transaction is wrong (df-19vnu). A snapshot the conferência has not seen (it failed this run)
    keeps the bank's balance, with no notice.
    """
    # Two snapshots that first arrived the same day (a run by hand and the daily one): by `ate`, so the
    # backward as-of takes the later one, the day's last fetch, as fact_balance_snapshot does.
    intervalos = (conferencia.sort("coletado_em", "ate")
                  .select("account_uuid", pl.col("coletado_em").alias("snapshot_date"), "saldo_ate",
                          "saldo_contraditorio", "saldo_calculado", "estado"))
    mesmo_snapshot = (pl.col("saldo_ate") - pl.col("balance")).abs() < _MEIO_CENTAVO
    corrigido = (pl.col("saldo_contraditorio") & pl.col("saldo_calculado").is_not_null() & mesmo_snapshot).fill_null(False)
    nao_fecha = (~pl.col("caixa_corrigido") & mesmo_snapshot
                 & pl.col("estado").is_in([EM_ABERTO, NAO_FECHA])).fill_null(False)
    return (
        snap.sort("snapshot_date")
        .join_asof(intervalos, on="snapshot_date", by="account_uuid", strategy="backward", check_sortedness=False)
        .with_columns(corrigido.alias("caixa_corrigido"))
        .with_columns(nao_fecha.alias("caixa_nao_fecha"))
        .with_columns(
            pl.when("caixa_corrigido").then("saldo_calculado").otherwise("available").alias("available"),
            pl.when("caixa_corrigido").then("saldo_calculado").otherwise("balance").alias("balance"),
        )
        .drop("saldo_ate", "saldo_contraditorio", "saldo_calculado", "estado")
    )


def liquidity_per_month(snap: pl.DataFrame, fact: pl.DataFrame, conferencia: pl.DataFrame) -> pl.DataFrame:
    """Return one row per snapshot month with semi-additive liquidity figures.

    Args:
        snap: fact_balance_snapshot rows. Required columns:
              account_uuid (Utf8), snapshot_date (Date), account_type (Utf8),
              available (Float64, nullable), balance (Float64, nullable),
              card_outstanding (Float64, nullable).
        fact: fact_transaction rows. Required columns:
              date (Date), account_type (Utf8), amount_signed (Float64).
        conferencia: conferencia_saldo rows (account_uuid, coletado_em, ate, saldo_ate, saldo_contraditorio,
              saldo_calculado, estado): a BANK balance the bank contradicts counts as calculated, and one
              that does not close otherwise only marks caixa_nao_fecha (_saldo_calculado).

    Returns:
        DataFrame with columns: anomes_key, mes_ano, cash_disponivel,
        card_outstanding, saldo_disponivel, saidas_conta, caixa_saldo (appended, v3), caixa_corrigido, caixa_nao_fecha.
        One row per snapshot month, sorted by anomes_key ascending.
    """
    if snap.is_empty():
        return _empty_result()

    # --- Step 1: derive snapshot month key ---
    snap = snap.with_columns(
        (
            pl.col("snapshot_date").dt.year() * 100 + pl.col("snapshot_date").dt.month()
        ).cast(pl.Int32).alias("anomes_key")
    )

    # --- Step 2: latest snapshot per (anomes_key, account_uuid) ---
    latest_dates = (
        snap
        .group_by(["anomes_key", "account_uuid"])
        .agg(pl.col("snapshot_date").max().alias("latest_date"))
    )
    snap_latest = _saldo_calculado(
        snap
        .join(latest_dates, on=["anomes_key", "account_uuid"], how="inner")
        .filter(pl.col("snapshot_date") == pl.col("latest_date"))
        .drop("latest_date"),
        conferencia,
    )

    # --- Step 3: aggregate cash and card per month ---
    bank = (
        snap_latest
        .filter(pl.col("account_type") == "BANK")
        .group_by("anomes_key")
        .agg(
            pl.col("available").fill_null(0.0).sum().alias("cash_disponivel"),
            pl.col("balance").fill_null(0.0).sum().alias("caixa_saldo"),
            pl.col("caixa_corrigido").any(),
            pl.col("caixa_nao_fecha").any(),
        )
    )
    card = (
        snap_latest
        .filter(pl.col("account_type") == "CREDIT")
        .group_by("anomes_key")
        .agg(
            pl.col("card_outstanding").fill_null(0.0).sum().alias("card_outstanding")
        )
    )

    # All snapshot months (union of BANK + CREDIT months, driven by snap)
    all_months = snap_latest.select("anomes_key").unique()

    liquidity = (
        all_months
        .join(bank, on="anomes_key", how="left")
        .join(card, on="anomes_key", how="left")
        .with_columns([
            pl.col("cash_disponivel").fill_null(0.0),
            pl.col("caixa_saldo").fill_null(0.0),
            pl.col("caixa_corrigido").fill_null(False),
            pl.col("caixa_nao_fecha").fill_null(False),
            pl.col("card_outstanding").fill_null(0.0),
        ])
        .with_columns(
            (pl.col("cash_disponivel") - pl.col("card_outstanding")).alias("saldo_disponivel")
        )
    )

    # --- Step 4: saidas_conta — BANK outflows per month from fact ---
    outflows = (
        fact
        .filter(
            (pl.col("account_type") == "BANK") & (pl.col("amount_signed") < 0)
        )
        .with_columns(
            (
                pl.col("date").dt.year() * 100 + pl.col("date").dt.month()
            ).cast(pl.Int32).alias("anomes_key")
        )
        .group_by("anomes_key")
        .agg(
            (-pl.col("amount_signed").sum()).alias("saidas_conta")
        )
    )

    # --- Step 5: left-join outflows onto snapshot months ---
    result = (
        liquidity
        .join(outflows, on="anomes_key", how="left")
        .with_columns(pl.col("saidas_conta").fill_null(0.0))
    )

    # --- Step 6: derive mes_ano label ---
    result = result.with_columns(
        pl.col("anomes_key").map_elements(
            lambda k: f"{MESES[(k % 100) - 1]}/{k // 100}",
            return_dtype=pl.String,
        ).alias("mes_ano")
    )

    # --- Step 7: final column order, sort ---
    return (
        result
        .select(["anomes_key", "mes_ano", "cash_disponivel", "card_outstanding",
                 "saldo_disponivel", "saidas_conta", "caixa_saldo", "caixa_corrigido", "caixa_nao_fecha"])
        .sort("anomes_key")
    )


_CARTAO_SCHEMA = {
    "anomes_key": pl.Int32,
    "mes_ano": pl.String,
    "limite": pl.Float64,
    "saldo_total": pl.Float64,
    "disponivel_limite": pl.Float64,
    "proxima_fatura": pl.Float64,
    "comprometido_parcelas": pl.Float64,
}


def _mes_ano_expr():
    return pl.col("anomes_key").map_elements(
        lambda k: f"{MESES[(k % 100) - 1]}/{k // 100}", return_dtype=pl.String
    ).alias("mes_ano")


def _anomes_expr(col):
    return (pl.col(col).dt.year() * 100 + pl.col(col).dt.month()).cast(pl.Int32).alias("anomes_key")


def _proxima_fatura(fatura: pl.DataFrame, anomes: int) -> float:
    """Σ valor_pendente of the smallest anomes_key >= anomes whose pendente-sum > 0 (E5).

    fact_fatura_mes carries CURRENT payment state, so this is exact for the current month and
    degrades gracefully for past months (already-settled bills contribute 0).
    """
    if fatura.is_empty():
        return 0.0
    pend = (
        fatura.filter(pl.col("anomes_key") >= anomes)
        .group_by("anomes_key")
        .agg(pl.col("valor_pendente").fill_null(0.0).sum().alias("pend"))
        .filter(pl.col("pend") > 0.0)
        .sort("anomes_key")
    )
    return float(pend["pend"][0]) if pend.height else 0.0


_SUFIXO_PARCELA = len("NN/NN")   # "04/12" no fim da descrição de uma parcela


def _strip_parcela_suffix(s: str | None) -> str:
    """Strip a trailing 'NN/NN' installment marker from a description (mirrors the workbook's
    StripTail). 'LOJA EXEMPLO03/10' -> 'LOJA EXEMPLO'."""
    if s is None:
        return ""
    t = s.rstrip()
    if len(t) >= _SUFIXO_PARCELA:
        tail = t[-_SUFIXO_PARCELA:]
        if tail[2] == "/" and tail[:2].isdigit() and tail[3:].isdigit():
            return t[:-_SUFIXO_PARCELA].rstrip()
    return t


def _comprometido_parcelas(fact: pl.DataFrame, anomes: int, fatura: pl.DataFrame | None = None) -> float:
    """Remaining-installment projection as-of month `anomes` (spec §4 Cartão; df-668.3).

    Series key: (account_uuid, stripped description, cc_purchase_date, n, ANCHOR) where
    anchor = bill-month-index − k (falling back to txn-date-month − k when the bill is unknown).
    The anchor is constant per series and is the only reliable discriminator for INTERLEAVED
    same-merchant series (QA, 2026-07-02: two same-description 3× purchases with
    NULL cc_purchase_date and per-parcela centavo drift — amount can't key, description alone
    merges them and hides the newer series' remaining installments). `fatura` maps
    statement_id → due-month for the bill anchor; without it every row uses the date fallback.
    Per-installment value = the latest observed amount. A series with ANY netted row is VOIDED
    entirely (df-0fc: the estorno cancels the whole future series).
    """
    if fact.is_empty():
        return 0.0
    obs = fact.filter(
        (pl.col("account_type") == "CREDIT")
        & (pl.col("cc_total_installments") > 1)
        & pl.col("cc_installment_number").is_not_null()
    ).with_columns(_anomes_expr("date").alias("_m"))
    obs = obs.filter(pl.col("_m") <= anomes)
    if obs.is_empty():
        return 0.0
    if fatura is not None and not fatura.is_empty() and "statement_id" in fatura.columns:
        bill_months = fatura.select(
            pl.col("statement_id").alias("cc_bill_id"),
            pl.col("anomes_key").cast(pl.Int64).alias("_bill_anomes"),
        ).drop_nulls("cc_bill_id").unique(subset="cc_bill_id")
        obs = obs.join(bill_months, on="cc_bill_id", how="left")
    else:
        obs = obs.with_columns(pl.lit(None, dtype=pl.Int64).alias("_bill_anomes"))
    _midx = lambda c: (pl.col(c) // 100) * 12 + (pl.col(c) % 100)
    obs = obs.with_columns(
        pl.col("description_normalized").map_elements(
            lambda s: _strip_parcela_suffix(s).upper(), return_dtype=pl.String
        ).alias("_serie"),
        (pl.coalesce(_midx("_bill_anomes"), _midx("_m"))
         - pl.col("cc_installment_number")).alias("_anchor"),
    )
    series = obs.group_by(
        ["account_uuid", "_serie", "cc_purchase_date", "cc_total_installments", "_anchor"]
    ).agg(
        pl.col("cc_installment_number").max().alias("k_max"),
        pl.col("netting_applied").fill_null(False).any().alias("netted"),
        pl.col("amount").sort_by("date").last().alias("valor_parcela"),
    )
    active = series.filter(
        ~pl.col("netted") & (pl.col("k_max") < pl.col("cc_total_installments"))
    )
    if active.is_empty():
        return 0.0
    remaining = (active["cc_total_installments"] - active["k_max"]) * active["valor_parcela"]
    return float(remaining.sum())


def cartao_per_month(snap: pl.DataFrame, fatura: pl.DataFrame, fact: pl.DataFrame) -> pl.DataFrame:
    """One row per CREDIT-snapshot month: limite/saldo/disponível (semi-additive, latest snapshot
    per account per month) + próxima fatura + comprometido em parcelas. Spec §11 E5/E6."""
    if snap.is_empty():
        return pl.DataFrame({c: pl.Series([], dtype=t) for c, t in _CARTAO_SCHEMA.items()})
    credit = snap.filter(pl.col("account_type") == "CREDIT").with_columns(
        _anomes_expr("snapshot_date")
    )
    if credit.is_empty():
        return pl.DataFrame({c: pl.Series([], dtype=t) for c, t in _CARTAO_SCHEMA.items()})
    latest = (
        credit.group_by(["anomes_key", "account_uuid"])
        .agg(pl.col("snapshot_date").max().alias("latest_date"))
    )
    credit_latest = (
        credit.join(latest, on=["anomes_key", "account_uuid"], how="inner")
        .filter(pl.col("snapshot_date") == pl.col("latest_date"))
    )
    agg = credit_latest.group_by("anomes_key").agg(
        pl.col("credit_limit").fill_null(0.0).sum().alias("limite"),
        pl.col("card_outstanding").fill_null(0.0).sum().alias("saldo_total"),
        pl.col("available_credit_limit").fill_null(0.0).sum().alias("disponivel_limite"),
    )
    rows = []
    for r in agg.sort("anomes_key").iter_rows(named=True):
        rows.append((
            r["anomes_key"],
            f"{MESES[(r['anomes_key'] % 100) - 1]}/{r['anomes_key'] // 100}",
            r["limite"], r["saldo_total"], r["disponivel_limite"],
            _proxima_fatura(fatura, r["anomes_key"]),
            _comprometido_parcelas(fact, r["anomes_key"], fatura),
        ))
    return pl.DataFrame(rows, schema=_CARTAO_SCHEMA, orient="row")


_INVEST_SCHEMA = {
    "anomes_key": pl.Int32,
    "mes_ano": pl.String,
    "aplicado": pl.Float64,
    "resgatado": pl.Float64,
    "rendimento_conta": pl.Float64,
    "liquido": pl.Float64,
    "posicao": pl.Float64,
    "principal": pl.Float64,
    "rentabilidade": pl.Float64,
}


def _is_investment(corrections: pl.DataFrame | None) -> pl.Expr:
    """etl_tag == investment, unless the user corrected the row: then its subcategory decides."""
    tagged = pl.col("etl_tag") == "investment"
    if corrections is None or corrections.is_empty():
        return tagged
    by_id = dict(corrections.select("id", "subcategoria").iter_rows())
    corrected_in = [i for i, sub in by_id.items() if sub == SUB_INVESTIMENTOS]
    return (pl.when(pl.col("id").is_in(list(by_id))).then(pl.col("id").is_in(corrected_in))
            .otherwise(tagged.fill_null(False)))


# df-dsy4: a bank may keep sending a matured holding as ACTIVE with its last balance, frozen (a Tesouro
# kept the same balance for months after it was redeemed at maturity). Such a holding leaves the position only
# once the redemption is proven in the account: an investment credit on the maturity day or up to
# RESGATE_JANELA_DIAS later, of at least RESGATE_FRACAO_MINIMA of the holding's value at maturity (the
# credit can be gross of tax, so it may be larger). Without that credit the holding keeps counting.
RESGATE_JANELA_DIAS = 10
RESGATE_FRACAO_MINIMA = 0.95


def _resgates_no_vencimento(fact: pl.DataFrame, positions: pl.DataFrame, holdings: pl.DataFrame | None,
                            corrections: pl.DataFrame | None) -> dict[str, object]:
    """holding_uuid -> the day its redemption at maturity reached the account (df-dsy4).

    Each credit proves one holding at most; holdings are matched in maturity order."""
    # A dim_investment written before df-dsy4 has no due_date until dim_investments runs again.
    if (holdings is None or "due_date" not in holdings.columns or holdings.is_empty()
            or fact.is_empty() or positions.is_empty()):
        return {}
    venc = holdings.filter(pl.col("due_date").is_not_null()).select("holding_uuid", "due_date")
    valor_no_vencimento = (
        positions.join(venc, on="holding_uuid", how="inner")
        .filter(pl.col("snapshot_date") <= pl.col("due_date"))
        .sort("snapshot_date")
        .group_by("holding_uuid").agg(pl.col("current_value").last().alias("valor"))
    )
    alvos = (venc.join(valor_no_vencimento, on="holding_uuid", how="inner")
             .filter(pl.col("valor") > 0).sort("due_date", "holding_uuid"))
    creditos = (
        fact.filter(_is_investment(corrections) & pl.col("cash_flag").fill_null(False)
                    & (pl.col("amount_signed") > 0)
                    & pl.col("operation_type").ne_missing("RENDIMENTO_APLIC_FINANCEIRA"))
        .with_row_index("_credito")
        .select("_credito", "date", "amount_signed")
        .sort("date", "_credito")
    )
    usados: set[int] = set()
    resgatados: dict[str, object] = {}
    for alvo in alvos.iter_rows(named=True):
        fim = alvo["due_date"] + timedelta(days=RESGATE_JANELA_DIAS)
        for c in creditos.iter_rows(named=True):
            if (c["_credito"] not in usados and alvo["due_date"] <= c["date"] <= fim
                    and c["amount_signed"] >= RESGATE_FRACAO_MINIMA * alvo["valor"]):
                usados.add(c["_credito"])
                resgatados[alvo["holding_uuid"]] = c["date"]
                break
    return resgatados


def _posicao_por_mes(fact: pl.DataFrame, positions: pl.DataFrame, holdings: pl.DataFrame | None,
                     corrections: pl.DataFrame | None) -> pl.DataFrame:
    """The position rows that count in each month: the latest snapshot of each holding in the month
    (anomes_key added), plus `fora`: the holding was redeemed at maturity by then, so it is worth 0."""
    pos = positions.with_columns(_anomes_expr("snapshot_date"))
    latest = pos.group_by(["anomes_key", "holding_uuid"]).agg(
        pl.col("snapshot_date").max().alias("latest_date")
    )
    pos_latest = pos.join(latest, on=["anomes_key", "holding_uuid"], how="inner").filter(
        pl.col("snapshot_date") == pl.col("latest_date")
    )
    # The month's latest snapshot decides: a holding redeemed during the month is worth 0 in that
    # month (zeroed, not dropped, so a month whose holdings were all redeemed shows 0, not "no data").
    resgatados = _resgates_no_vencimento(fact, positions, holdings, corrections)
    resgate = pl.DataFrame({"holding_uuid": list(resgatados), "resgatado_em": list(resgatados.values())},
                           schema={"holding_uuid": pl.String, "resgatado_em": pl.Date})
    fora = pl.col("resgatado_em").is_not_null() & (pl.col("snapshot_date") >= pl.col("resgatado_em"))
    return (pos_latest.join(resgate, on="holding_uuid", how="left")
            .with_columns(fora.alias("fora")).drop("resgatado_em"))


_HOLDINGS_SCHEMA = PUBLICADAS["report_investimentos_holdings"]


def investimentos_por_holding(fact: pl.DataFrame, positions: pl.DataFrame, holdings: pl.DataFrame,
                              corrections: pl.DataFrame | None = None) -> pl.DataFrame:
    """One row per holding of dim_investment (df-jppv.4): its latest snapshot and whether it is in
    the Investido of the last month that has snapshots (`conta_no_investido`). The current_value
    of the rows that count adds up to that month's `posicao` of investimentos_per_month: both take
    the month's rows from _posicao_por_mes. A holding that stopped arriving before that month, or
    was redeemed at maturity, does not count and keeps the value of its last snapshot."""
    dim = holdings.select("holding_uuid", "name", "institution", "subtype",
                          pl.col("due_date") if "due_date" in holdings.columns
                          else pl.lit(None, dtype=pl.Date).alias("due_date"),
                          # The holding's owner (df-8x0m.23.6.8.13); a dim from before it has none.
                          pl.col("pessoa") if "pessoa" in holdings.columns
                          else pl.lit(None, dtype=pl.String).alias("pessoa"))
    if positions.is_empty():
        ultimo = pl.DataFrame(schema={"holding_uuid": pl.String, "snapshot_date": pl.Date,
                                      "current_value": pl.Float64})
        no_mes = pl.DataFrame(schema={"holding_uuid": pl.String, "conta_no_investido": pl.Boolean})
    else:
        ultimo = (positions.sort("snapshot_date").group_by("holding_uuid", maintain_order=True)
                  .agg(pl.col("snapshot_date").last(), pl.col("current_value").last()))
        por_mes = _posicao_por_mes(fact, positions, holdings, corrections)
        no_mes = (por_mes.filter(pl.col("anomes_key") == por_mes["anomes_key"].max())
                  .select("holding_uuid", (~pl.col("fora")).alias("conta_no_investido")))
    return (
        dim.join(ultimo, on="holding_uuid", how="left").join(no_mes, on="holding_uuid", how="left")
        .with_columns(pl.col("conta_no_investido").fill_null(False))
        .select(list(_HOLDINGS_SCHEMA)).cast(_HOLDINGS_SCHEMA)
        .sort("holding_uuid")
    )


def investimentos_per_month(fact: pl.DataFrame, positions: pl.DataFrame,
                            corrections: pl.DataFrame | None = None,
                            holdings: pl.DataFrame | None = None) -> pl.DataFrame:
    """Per-month investment flows (structural: etl_tag + cash_flag, E2b/E4) + semi-additive
    position figures (latest snapshot per holding per month). Position columns are NULL on
    months without a snapshot — no fabricated carry-forward.

    `corrections` (id, subcategoria) are the user's per-transaction corrections (df-cns.8): a
    corrected row is an investment flow only when corrected to "Investimentos", whatever its
    etl_tag, so the correction reaches this report as it reaches the Saúde.

    `holdings` (holding_uuid, due_date) is dim_investment: a matured holding whose redemption reached
    the account leaves the position from that day on (df-dsy4, _resgates_no_vencimento)."""
    flows_agg = None
    if not fact.is_empty():
        flows = fact.filter(
            _is_investment(corrections) & pl.col("cash_flag").fill_null(False)
        ).with_columns(_anomes_expr("date"))
        if not flows.is_empty():
            flows_agg = flows.group_by("anomes_key").agg(
                (-pl.col("amount_signed").clip(upper_bound=0.0).sum()).alias("aplicado"),
                # Every credit that is not a yield: the bank sends redemptions as OUTROS too (df-re9f).
                pl.col("amount_signed").filter(
                    (pl.col("amount_signed") > 0)
                    & pl.col("operation_type").ne_missing("RENDIMENTO_APLIC_FINANCEIRA")
                ).sum().fill_null(0.0).alias("resgatado"),
                pl.col("amount_signed").filter(
                    (pl.col("amount_signed") > 0)
                    & (pl.col("operation_type") == "RENDIMENTO_APLIC_FINANCEIRA")
                ).sum().fill_null(0.0).alias("rendimento_conta"),
            )

    pos_agg = None
    if not positions.is_empty():
        pos_latest = _posicao_por_mes(fact, positions, holdings, corrections).with_columns(
            [pl.when(pl.col("fora")).then(0.0).otherwise(pl.col(c)).alias(c) for c in ("current_value", "return")])
        # principal = posição − rentabilidade (df-9uv), NOT Σ invested_amount: on some banks,
        # invested_amount is gross-ever-deposited (partial withdrawals never subtract), so the
        # raw sum overstates the capital actually still invested. Derived this way the panel
        # identity posicao == principal + rentabilidade holds by construction.
        pos_agg = pos_latest.group_by("anomes_key").agg(
            pl.col("current_value").fill_null(0.0).sum().alias("posicao"),
            (pl.col("current_value").fill_null(0.0) - pl.col("return").fill_null(0.0))
            .sum().alias("principal"),
            pl.col("return").fill_null(0.0).sum().alias("rentabilidade"),
        )

    if flows_agg is None and pos_agg is None:
        return pl.DataFrame({c: pl.Series([], dtype=t) for c, t in _INVEST_SCHEMA.items()})

    frames = [f.select("anomes_key") for f in (flows_agg, pos_agg) if f is not None]
    months = pl.concat(frames).unique()
    out = months
    if flows_agg is not None:
        out = out.join(flows_agg, on="anomes_key", how="left")
    else:
        out = out.with_columns([pl.lit(0.0).alias(c) for c in ("aplicado", "resgatado", "rendimento_conta")])
    out = out.with_columns(
        [pl.col(c).fill_null(0.0) for c in ("aplicado", "resgatado", "rendimento_conta")]
    ).with_columns((pl.col("aplicado") - pl.col("resgatado")).alias("liquido"))
    if pos_agg is not None:
        out = out.join(pos_agg, on="anomes_key", how="left")   # nulls stay null (semi-additive)
    else:   # no holding at all: the position is known, zero (df-8x0m.23.6.8.28)
        out = out.with_columns([pl.lit(0.0).alias(c) for c in ("posicao", "principal", "rentabilidade")])
    return (
        out.with_columns(_mes_ano_expr())
        .select(list(_INVEST_SCHEMA))
        .sort("anomes_key")
    )


def extend_liquidity_v3(liq: pl.DataFrame, cartao: pl.DataFrame, invest: pl.DataFrame) -> pl.DataFrame:
    """v3 Tier-3 columns (spec §4, E6). Additive: existing columns keep their order.

    patrimonio = caixa_saldo + investimentos_posicao − card_outstanding; NULL when the position
    is unknown for the month (a fabricated 0 would misstate net worth). An owner whose position is
    never above zero has no holding: the position is 0 in every month (df-8x0m.23.6.8.28).
    """
    sem_investimento = invest["posicao"].drop_nulls().eq(0.0).all()
    return (
        liq
        .join(cartao.select("anomes_key", "proxima_fatura"), on="anomes_key", how="left")
        .join(
            invest.select("anomes_key", pl.col("posicao").alias("investimentos_posicao")),
            on="anomes_key", how="left",
        )
        .with_columns(pl.col("proxima_fatura").fill_null(0.0),
                      pl.col("investimentos_posicao").fill_null(pl.lit(0.0 if sem_investimento else None, pl.Float64)))
        .with_columns(
            (pl.col("caixa_saldo") - pl.col("proxima_fatura")).alias("disponivel_gastar"),
            (pl.col("caixa_saldo") + pl.col("investimentos_posicao")
             - pl.col("card_outstanding")).alias("patrimonio"),
        )
    )
