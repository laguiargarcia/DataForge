import json
import sys
from datetime import date, datetime, timedelta, timezone

import polars as pl

from tests import _delta_util

sys.path.insert(0, str(_delta_util.SCRIPTS / "report"))

from cartao_listas import itens_proxima_fatura
from report_lib import _proxima_fatura


# Mirrors curated.fact_card_statement output schema (fact_card_statement.py).
STMT_SCHEMA = {
    "account_uuid": pl.Utf8, "statement_id": pl.Utf8, "due_date": pl.Date,
    "anomes_key": pl.Int64, "statement_amount": pl.Float64, "minimum_payment": pl.Float64,
    "paid_amount": pl.Float64, "paid_date": pl.Date, "payment_type": pl.Utf8,
    "paid_in_full": pl.Boolean, "finance_charges": pl.Float64,
    "allows_installments": pl.Boolean, "currency": pl.Utf8, "updated_at": pl.Utf8,
}

# Mirrors curated.fact_transaction schema (cleansed2curated.py, post-Task-2) — only the
# columns fact_fatura_mes.py reads, plus id/date for realism.
FACT_SCHEMA = {
    "id": pl.Utf8, "date": pl.Date, "account_uuid": pl.Utf8, "account_type": pl.Utf8,
    "amount": pl.Float64, "amount_signed": pl.Float64, "cc_bill_id": pl.Utf8,
    "cc_installment_number": pl.Int64, "cc_total_installments": pl.Int64,
    "cc_purchase_date": pl.Date, "etl_tag": pl.Utf8, "description_normalized": pl.Utf8,
    "netting_applied": pl.Boolean, "status": pl.Utf8,
}


def _seed(tmp_path, stmts, txns):
    s = pl.DataFrame({c: [r.get(c) for r in stmts] for c in STMT_SCHEMA}, schema=STMT_SCHEMA)
    t = pl.DataFrame({c: [r.get(c) for r in txns] for c in FACT_SCHEMA}, schema=FACT_SCHEMA)
    _delta_util.seed(tmp_path, "curated", "fact_card_statement", s)
    _delta_util.seed(tmp_path, "curated", "fact_transaction", t)
    # dim_account holds every account the facts carry (the script checks it, df-ahua.4.9).
    uuids = sorted({r["account_uuid"] for r in stmts + txns if r.get("account_uuid")})
    _delta_util.seed(tmp_path, "curated", "dim_account",
                     pl.DataFrame({"account_uuid": uuids, "pluggy_account_id": uuids},
                                  schema={"account_uuid": pl.Utf8, "pluggy_account_id": pl.Utf8}))


def _run(tmp_path):
    _delta_util.run_script("cleansed2curated", "fact_fatura_mes",
                           ["--source", "cleansed", "--target", "curated"], tmp_path)
    return _delta_util.read(tmp_path, "curated", "fact_fatura_mes")


def test_closed_bill_paid_in_full_has_zero_pendente(tmp_path):
    _seed(tmp_path, stmts=[{
        "account_uuid": "u1", "statement_id": "b1", "due_date": date(2026, 5, 17),
        "anomes_key": 202605, "statement_amount": 318.45, "paid_amount": 318.45,
        "paid_in_full": True,
    }], txns=[])
    out = _run(tmp_path)
    row = out.row(0, named=True)
    assert (row["anomes_key"], row["mes_inicio"]) == (202605, date(2026, 5, 1))
    assert row["valor_fatura"] == 318.45
    assert row["valor_pendente"] == 0.0
    assert row["is_open"] is False


def test_unpaid_closed_bill_pendente_equals_valor(tmp_path):
    _seed(tmp_path, stmts=[{
        "account_uuid": "u1", "statement_id": "b1", "due_date": date(2026, 5, 17),
        "anomes_key": 202605, "statement_amount": 200.0, "paid_amount": None,
    }], txns=[])
    out = _run(tmp_path)
    assert out.row(0, named=True)["valor_pendente"] == 200.0


def test_zero_bill_yields_zero_row(tmp_path):
    _seed(tmp_path, stmts=[{
        "account_uuid": "u1", "statement_id": "b1", "due_date": date(2025, 9, 17),
        "anomes_key": 202509, "statement_amount": 0.0, "paid_amount": None,
    }], txns=[])
    out = _run(tmp_path)
    row = out.row(0, named=True)
    assert (row["valor_fatura"], row["valor_pendente"]) == (0.0, 0.0)


def test_open_row_assigned_month_after_last_closed_bill(tmp_path):
    _seed(tmp_path,
          stmts=[{"account_uuid": "u1", "statement_id": "b1", "due_date": date(2026, 5, 17),
                  "anomes_key": 202605, "statement_amount": 318.45, "paid_amount": 318.45}],
          txns=[
              {"id": "t1", "date": date(2026, 5, 19), "account_uuid": "u1",
               "account_type": "CREDIT", "amount": 463.85, "cc_bill_id": None},
              {"id": "t2", "date": date(2026, 6, 2), "account_uuid": "u1",
               "account_type": "CREDIT", "amount": 100.0, "cc_bill_id": None},
              # billed charge — belongs to b1, must NOT enter the open row
              {"id": "t3", "date": date(2026, 4, 24), "account_uuid": "u1",
               "account_type": "CREDIT", "amount": 52.65, "cc_bill_id": "b1"},
          ])
    out = _run(tmp_path)
    open_row = out.filter(pl.col("is_open")).row(0, named=True)
    assert open_row["anomes_key"] == 202606
    assert open_row["mes_inicio"] == date(2026, 6, 1)
    assert open_row["due_date"] is None
    assert open_row["statement_id"] is None
    assert abs(open_row["valor_fatura"] - 563.85) < 0.001
    assert abs(open_row["valor_pendente"] - 563.85) < 0.001


def test_refund_reduces_open_sum(tmp_path):
    _seed(tmp_path,
          stmts=[{"account_uuid": "u1", "statement_id": "b1", "due_date": date(2026, 5, 17),
                  "anomes_key": 202605, "statement_amount": 10.0, "paid_amount": 10.0}],
          txns=[
              {"id": "t1", "date": date(2026, 5, 20), "account_uuid": "u1",
               "account_type": "CREDIT", "amount": 100.0, "cc_bill_id": None},
              {"id": "t2", "date": date(2026, 5, 21), "account_uuid": "u1",
               "account_type": "CREDIT", "amount": -30.0, "cc_bill_id": None},  # estorno
          ])
    out = _run(tmp_path)
    assert abs(out.filter(pl.col("is_open")).row(0, named=True)["valor_fatura"] - 70.0) < 0.001


def _compra(id_, conta, valor, **campos):
    """Um lançamento de cartão já lançado e sem fatura; `campos` troca bill, tag ou status."""
    return {"id": id_, "date": date(2026, 5, 20), "account_uuid": conta, "account_type": "CREDIT",
            "amount": valor, "cc_bill_id": campos.get("bill"), "etl_tag": campos.get("tag"),
            "netting_applied": False, "status": campos.get("status", "POSTED")}


def _pagamento_pendente(id_, conta, valor):
    return _compra(id_, conta, valor, tag="card_payment_card", status="PENDING")


def test_pagamento_de_fatura_sem_bill_nao_reduz_a_aberta(tmp_path):
    # df-ves7: enquanto o banco mostra o pagamento como pendente ele vem sem billId; ele quita a
    # fatura fechada (b1), não o ciclo aberto.
    _seed(tmp_path,
          stmts=[{"account_uuid": "u1", "statement_id": "b1", "due_date": date(2026, 5, 17),
                  "anomes_key": 202605, "statement_amount": 445.0, "paid_amount": 445.0}],
          txns=[_compra("t1", "u1", 100.0), _compra("t2", "u1", 117.0),
                _pagamento_pendente("p1", "u1", -445.0)])
    aberta = _run(tmp_path).filter(pl.col("is_open")).row(0, named=True)
    assert (aberta["valor_fatura"], aberta["valor_pendente"]) == (217.0, 217.0)


def test_so_pagamento_sem_bill_nao_abre_fatura(tmp_path):
    _seed(tmp_path,
          stmts=[{"account_uuid": "u1", "statement_id": "b1", "due_date": date(2026, 5, 17),
                  "anomes_key": 202605, "statement_amount": 445.0, "paid_amount": 445.0}],
          txns=[_pagamento_pendente("p1", "u1", -445.0)])
    assert _run(tmp_path).filter(pl.col("is_open")).height == 0


def test_pagamento_lancado_sem_bill_tambem_fica_fora(tmp_path):
    # O pagamento é linha do ciclo seguinte e quita a fatura anterior, qualquer que seja o status (df-ghcuc).
    _seed(tmp_path, stmts=[],
          txns=[_compra("t1", "u1", 100.0), _compra("p1", "u1", -40.0, tag="card_payment_card"),
                _compra("t2", "u1", 5.0, status="PENDING")])
    assert _run(tmp_path).filter(pl.col("is_open")).row(0, named=True)["valor_fatura"] == 105.0


def _achados_da_fatura_paga(tmp_path, pagamento):
    """Os achados de uma fatura paga há 10 dias, com o lançamento `pagamento` no ciclo aberto."""
    pago_em = datetime.now(timezone.utc).date() - timedelta(days=10)
    _seed(tmp_path,
          stmts=[{"account_uuid": "u1", "statement_id": "b1", "due_date": pago_em,
                  "anomes_key": 202605, "statement_amount": 445.0, "paid_amount": 445.0, "paid_date": pago_em}],
          txns=[_compra("t1", "u1", 100.0), {**pagamento, "date": pago_em}])
    _run(tmp_path)
    achados = json.loads((tmp_path / "validation" / "curated.fact_fatura_mes.json").read_text(encoding="utf-8"))
    return [(a["rule"], a["keys"]) for a in achados["findings"]]


def test_fatura_paga_sem_pagamento_marcado_vira_achado(tmp_path):
    # df-ghcuc: o pagamento sem a marca abate a fatura aberta; o achado suspeito avisa.
    assert _achados_da_fatura_paga(tmp_path, _compra("p1", "u1", -445.0, status="PENDING")) == [
        ("the card payment legs of a paid bill do not add up to its paid amount", ["202605"])]


def test_fatura_paga_com_pagamento_marcado_nao_tem_achado(tmp_path):
    assert _achados_da_fatura_paga(tmp_path, _pagamento_pendente("p1", "u1", -445.0)) == []


def test_itens_da_proxima_fatura_somam_a_proxima_fatura(tmp_path):
    # A regra do relatório (B11) de ponta a ponta, com o que já a quebrou no dado real: pagamento
    # pendente sem billId, estorno, dois cartões no mesmo mês (um aberto, um fechado e não pago),
    # compra já faturada e fatura futura.
    txns = [_compra("a1", "u1", 100.0), _compra("a2", "u1", 117.0), _compra("a3", "u1", -30.0),
            _pagamento_pendente("pg", "u1", -445.0),
            _compra("f1", "u2", 60.0, bill="c6"), _compra("f2", "u2", 40.5, bill="c6"),
            _compra("v1", "u1", 445.0, bill="b1"), _compra("x1", "u2", 9.0, bill="c7")]
    _seed(tmp_path,
          stmts=[{"account_uuid": "u1", "statement_id": "b1", "due_date": date(2026, 5, 17),
                  "anomes_key": 202605, "statement_amount": 445.0, "paid_amount": 445.0},
                 {"account_uuid": "u2", "statement_id": "c6", "due_date": date(2026, 6, 10),
                  "anomes_key": 202606, "statement_amount": 100.5, "paid_amount": None},
                 {"account_uuid": "u2", "statement_id": "c7", "due_date": date(2026, 7, 10),
                  "anomes_key": 202607, "statement_amount": 9.0, "paid_amount": None}],
          txns=txns)
    fatura = _run(tmp_path)
    classificada = _delta_util.read(tmp_path, "curated", "fact_transaction").with_columns(
        pl.lit("cat").alias("categoria"))
    itens = itens_proxima_fatura(classificada, fatura, 202605)
    assert itens["anomes_key"].unique().to_list() == [202606]
    assert itens.height == 5
    assert abs(itens["valor"].sum() - 287.5) < 0.001
    assert abs(_proxima_fatura(fatura, 202605) - 287.5) < 0.001


def test_unmatched_bill_id_rows_are_dropped(tmp_path):
    _seed(tmp_path,
          stmts=[{"account_uuid": "u1", "statement_id": "b1", "due_date": date(2026, 5, 17),
                  "anomes_key": 202605, "statement_amount": 10.0, "paid_amount": 10.0}],
          txns=[{"id": "t1", "date": date(2026, 5, 20), "account_uuid": "u1",
                 "account_type": "CREDIT", "amount": 100.0, "cc_bill_id": "ghost-bill"}])
    out = _run(tmp_path)
    assert out.filter(pl.col("is_open")).height == 0  # not unbilled, not known — dropped


def test_no_open_row_when_nothing_unbilled(tmp_path):
    _seed(tmp_path,
          stmts=[{"account_uuid": "u1", "statement_id": "b1", "due_date": date(2026, 5, 17),
                  "anomes_key": 202605, "statement_amount": 10.0, "paid_amount": 10.0}],
          txns=[{"id": "t1", "date": date(2026, 4, 1), "account_uuid": "u1",
                 "account_type": "CREDIT", "amount": 10.0, "cc_bill_id": "b1"}])
    out = _run(tmp_path)
    assert out.filter(pl.col("is_open")).height == 0
    assert out.height == 1


def test_open_fallback_when_account_has_no_closed_bills(tmp_path):
    _seed(tmp_path, stmts=[],
          txns=[{"id": "t1", "date": date(2026, 6, 5), "account_uuid": "u1",
                 "account_type": "CREDIT", "amount": 50.0, "cc_bill_id": None}])
    out = _run(tmp_path)
    assert out.row(0, named=True)["anomes_key"] == 202607  # latest txn month + 1


def test_december_wraps_to_january(tmp_path):
    _seed(tmp_path,
          stmts=[{"account_uuid": "u1", "statement_id": "b1", "due_date": date(2025, 12, 17),
                  "anomes_key": 202512, "statement_amount": 10.0, "paid_amount": 10.0}],
          txns=[{"id": "t1", "date": date(2025, 12, 20), "account_uuid": "u1",
                 "account_type": "CREDIT", "amount": 5.0, "cc_bill_id": None}])
    out = _run(tmp_path)
    assert out.filter(pl.col("is_open")).row(0, named=True)["anomes_key"] == 202601


def test_bank_account_rows_ignored(tmp_path):
    _seed(tmp_path, stmts=[],
          txns=[{"id": "t1", "date": date(2026, 6, 5), "account_uuid": "u9",
                 "account_type": "BANK", "amount": 50.0, "cc_bill_id": None}])
    out = _run(tmp_path)
    assert out.height == 0


def test_null_due_date_statement_is_skipped_not_crashed(tmp_path):
    _seed(tmp_path, stmts=[{
        "account_uuid": "u1", "statement_id": "b-null", "due_date": None,
        "anomes_key": None, "statement_amount": 100.0, "paid_amount": None,
    }], txns=[])
    out = _run(tmp_path)
    # NULL-anomes rows must not appear in output; script must not crash
    assert out.height == 0


def test_null_anomes_statement_open_row_uses_txn_date_fallback(tmp_path):
    # C2: account whose only statement has NULL anomes_key AND has one unbilled CREDIT txn
    # → txn-date fallback must produce an open row with anomes_key 202607
    _seed(tmp_path, stmts=[{
        "account_uuid": "u1", "statement_id": "b-null", "due_date": None,
        "anomes_key": None, "statement_amount": 100.0, "paid_amount": None,
    }], txns=[{
        "id": "t1", "date": date(2026, 6, 5), "account_uuid": "u1",
        "account_type": "CREDIT", "amount": 50.0, "cc_bill_id": None,
    }])
    out = _run(tmp_path)
    assert out.height == 1
    row = out.row(0, named=True)
    assert row["is_open"] is True
    assert row["anomes_key"] == 202607
