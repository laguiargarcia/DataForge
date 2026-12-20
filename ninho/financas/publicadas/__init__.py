"""The tables the pipeline publishes for the house server, with their declared schema (df-8x0m.23.45.1).

Reading contract: docs/architecture-v2/published-tables.md. A table of ``data/curated`` outside
``PUBLICADAS`` is internal and may change freely; a published one changes here, in the pipeline
and in the server's route in the same change. ``conferir`` says where the lake differs from this
declaration, one line per difference. Columns are compared by name: their order does not count.
``pessoa`` is the owner of the row's account, or for ``report_investimentos_holdings`` the one owner of the
accounts of the holding's bank connection; in the other ``report_*`` it is the person whose rows the month's
row sums, null for the rows of accounts nobody owns (published-tables.md, "The owner of each row").
"""
from collections.abc import Iterable
from pathlib import Path

import polars as pl
from deltalake.exceptions import DeltaError

UTC = pl.Datetime("us", "UTC")

# The columns of fact_transaction, which fact_transaction_classified carries and extends.
_FATO = {
    "id": pl.String, "date": pl.Date, "account_uuid": pl.String, "account_type": pl.String,
    "etl_merchant_key": pl.String, "description_normalized": pl.String, "amount": pl.Float64,
    "amount_signed": pl.Float64, "category": pl.String, "categoryId": pl.String,
    "counterparty_document": pl.String, "payment_method": pl.String, "cc_bill_id": pl.String,
    "cc_installment_number": pl.Int64, "cc_total_installments": pl.Int64, "cc_purchase_date": pl.Date,
    "status": pl.String, "txn_type": pl.String, "operation_type": pl.String, "cash_flag": pl.Boolean,
    "etl_tag": pl.String, "netting_applied": pl.Boolean, "income_source_key": pl.String, "pessoa": pl.String,
}

PUBLICADAS = {
    "fact_transaction": _FATO,
    "fact_transaction_classified": _FATO | {
        "subcategoria": pl.String, "anomes_key": pl.Int32, "categoria": pl.String, "Tipo": pl.String,
        "lado": pl.String, "corrigida": pl.Boolean,
    },
    "dim_account": {
        "account_uuid": pl.String, "pluggy_account_id": pl.String, "pluggy_item_id": pl.String,
        "name": pl.String, "institution": pl.String, "type": pl.String, "currency": pl.String,
        "pessoa": pl.String,
    },
    "dim_item": {
        "item": pl.Int64, "status": pl.String, "last_updated_at": UTC, "fetched_at": UTC, "stale": pl.Boolean,
    },
    "edicao_aplicada": {"pessoa": pl.String, "versao": pl.Int64, "aplicada_em": UTC},
    "report_saude": {
        "anomes_key": pl.Int32, "mes_ano": pl.String, "entradas": pl.Float64, "saidas_essencial": pl.Float64,
        "saidas_nao_essencial": pl.Float64, "saidas_pagamento_cartao": pl.Float64, "saidas_total": pl.Float64,
        "sobra": pl.Float64, "pessoa": pl.String,
    },
    "report_saude_categoria": {
        "anomes_key": pl.Int32, "grupo": pl.String, "categoria": pl.String, "valor": pl.Float64,
        "pessoa": pl.String,
    },
    "report_cartao": {
        "anomes_key": pl.Int32, "mes_ano": pl.String, "limite": pl.Float64, "saldo_total": pl.Float64,
        "disponivel_limite": pl.Float64, "proxima_fatura": pl.Float64, "comprometido_parcelas": pl.Float64,
        "pessoa": pl.String,
    },
    "report_investimentos": {
        "anomes_key": pl.Int32, "mes_ano": pl.String, "aplicado": pl.Float64, "resgatado": pl.Float64,
        "rendimento_conta": pl.Float64, "liquido": pl.Float64, "posicao": pl.Float64, "principal": pl.Float64,
        "rentabilidade": pl.Float64, "pessoa": pl.String,
    },
    "report_investimentos_holdings": {
        "holding_uuid": pl.String, "name": pl.String, "institution": pl.String, "subtype": pl.String,
        "due_date": pl.Date, "snapshot_date": pl.Date, "current_value": pl.Float64,
        "conta_no_investido": pl.Boolean, "pessoa": pl.String,
    },
    "report_liquidity": {
        "anomes_key": pl.Int32, "mes_ano": pl.String, "cash_disponivel": pl.Float64,
        "card_outstanding": pl.Float64, "saldo_disponivel": pl.Float64, "saidas_conta": pl.Float64,
        "caixa_saldo": pl.Float64, "proxima_fatura": pl.Float64, "investimentos_posicao": pl.Float64,
        "disponivel_gastar": pl.Float64, "patrimonio": pl.Float64, "caixa_corrigido": pl.Boolean,
        "caixa_nao_fecha": pl.Boolean, "pessoa": pl.String,
    },
    "conferencia_saldo": {
        "account_uuid": pl.String, "pessoa": pl.String, "de": UTC, "ate": UTC, "coletado_em": pl.Date, "saldo_de": pl.Float64,
        "saldo_ate": pl.Float64, "variacao_saldo": pl.Float64, "soma_lancamentos": pl.Float64,
        "n_lancamentos": pl.Int64, "diferenca": pl.Float64, "diferenca_acumulada": pl.Float64,
        "estado": pl.String, "explicacao": pl.String, "saldo_contraditorio": pl.Boolean,
        "saldo_calculado": pl.Float64,
    },
    "lancamentos_suspeitos": {
        "transaction_id": pl.String, "account_uuid": pl.String, "pessoa": pl.String, "date": pl.Date, "amount": pl.Float64,
        "description": pl.String, "status": pl.String, "motivo": pl.String, "primeira_coleta": pl.Date,
        "ultima_coleta": pl.Date, "n_coletas": pl.Int64, "intervalo_de": UTC, "intervalo_ate": UTC,
        "intervalo_estado": pl.String,
    },
}


def conferir(curated: Path, tabelas: Iterable[str] = tuple(PUBLICADAS)) -> list[str]:
    """Each difference between the published ``tabelas`` (all of them when not given) under ``curated``
    and their declared schema, one line naming the table (and the column); an empty list when they
    agree. Only those tables are read: one a job does not write cannot fail its check."""
    diferencas = []
    for tabela in tabelas:
        declarado = PUBLICADAS[tabela]
        caminho = curated / tabela
        if not (caminho / "_delta_log").is_dir():
            diferencas.append(f"{tabela}: a tabela publicada não existe em {curated}")
            continue
        try:
            no_lago = pl.scan_delta(str(caminho)).collect_schema()  # noqa: DF006, TID251 -- the pipeline's task calls this and not the server
        # A _delta_log with no commit (a write cut in the middle) is a DeltaError; a file of the log that
        # Windows holds locked for an instant, or that this user may not read, an OSError (df-8x0m.23.45.5).
        except (DeltaError, OSError) as erro:
            diferencas.append(f"{tabela}: a tabela publicada não se lê em {curated}: {str(erro).splitlines()[0]}")
            continue
        for coluna, tipo in declarado.items():
            if coluna not in no_lago:
                diferencas.append(f"{tabela}.{coluna}: declarada como {tipo}, falta no lago")
            elif no_lago[coluna] != tipo:
                diferencas.append(f"{tabela}.{coluna}: declarada como {tipo}, no lago é {no_lago[coluna]}")
        diferencas.extend(f"{tabela}.{coluna}: no lago como {tipo}, fora da declaração"
                          for coluna, tipo in no_lago.items() if coluna not in declarado)
    return diferencas
