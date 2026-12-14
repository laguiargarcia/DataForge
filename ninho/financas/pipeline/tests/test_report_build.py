import polars as pl
import pytest
from datetime import date, datetime, time, timezone
from ninho.financas.relatorio.report_lib import liquidity_per_month
from ninho.financas.publicadas import PUBLICADAS

# Nenhum saldo contraditório: o caixa é o do banco (df-27rx1).
SEM_CONFERENCIA = pl.DataFrame(schema=PUBLICADAS["conferencia_saldo"])

def test_latest_snapshot_per_account_summed():
    # two snapshots same month/account → only the latest counts
    snap = pl.DataFrame({
        "account_uuid": ["bank","bank","card"],
        "snapshot_date": [date(2026,6,2), date(2026,6,20), date(2026,6,20)],
        "account_type": ["BANK","BANK","CREDIT"],
        "available": [10.0, 2874.15, 0.0],
        "balance": [10.0, 2874.15, 115.40],
        "card_outstanding": [0.0, 0.0, 115.40],
    })
    fact = pl.DataFrame({"date": [date(2026,6,5)], "account_type": ["BANK"], "amount_signed": [-1245.43]})
    out = liquidity_per_month(snap, fact, SEM_CONFERENCIA).filter(pl.col("anomes_key")==202606).row(0, named=True)
    assert out["cash_disponivel"] == 2874.15
    assert out["caixa_saldo"] == 2874.15
    assert out["card_outstanding"] == 115.40
    assert round(out["saldo_disponivel"],2) == 2758.75   # cash − card_outstanding
    assert round(out["saidas_conta"],2) == 1245.43        # −Σ BANK outflows

def test_no_snapshot_month_blank():
    snap = pl.DataFrame({"account_uuid":["bank"],"snapshot_date":[date(2026,6,20)],
                         "account_type":["BANK"],"available":[100.0],"balance":[100.0],
                         "card_outstanding":[0.0]})
    fact = pl.DataFrame({"date": [date(2026,5,1)], "account_type":["BANK"], "amount_signed":[-5.0]})
    out = liquidity_per_month(snap, fact, SEM_CONFERENCIA)
    assert 202605 not in out["anomes_key"].to_list()   # no fabricated carry-forward

def test_snapshot_month_no_bank_outflow_saidas_zero():
    # snapshot month exists but no BANK transactions → saidas_conta must be 0, not null
    snap = pl.DataFrame({
        "account_uuid": ["bank"],
        "snapshot_date": [date(2026,3,31)],
        "account_type": ["BANK"],
        "available": [500.0],
        "balance": [500.0],
        "card_outstanding": [0.0],
    })
    fact = pl.DataFrame({"date": pl.Series([], dtype=pl.Date),
                         "account_type": pl.Series([], dtype=pl.String),
                         "amount_signed": pl.Series([], dtype=pl.Float64)})
    out = liquidity_per_month(snap, fact, SEM_CONFERENCIA).row(0, named=True)
    assert out["saidas_conta"] == 0.0

def test_empty_snap_returns_empty_with_schema():
    snap = pl.DataFrame({
        "account_uuid": pl.Series([], dtype=pl.String),
        "snapshot_date": pl.Series([], dtype=pl.Date),
        "account_type": pl.Series([], dtype=pl.String),
        "available": pl.Series([], dtype=pl.Float64),
        "balance": pl.Series([], dtype=pl.Float64),
        "card_outstanding": pl.Series([], dtype=pl.Float64),
    })
    fact = pl.DataFrame({"date": [date(2026,6,1)], "account_type": ["BANK"], "amount_signed": [-10.0]})
    out = liquidity_per_month(snap, fact, SEM_CONFERENCIA)
    assert len(out) == 0
    assert set(out.columns) == {"anomes_key","mes_ano","cash_disponivel","caixa_saldo","card_outstanding","saldo_disponivel","saidas_conta","caixa_corrigido","caixa_nao_fecha"}


def _conferencia(*linhas):
    # Intervalos de conferencia_saldo: (conta, coletado_em, saldo_ate, saldo_contraditorio, saldo_calculado[, hora
    # de ate[, estado]]); o estado padrão é fecha.
    base = {c: None for c in SEM_CONFERENCIA.columns}
    return pl.DataFrame([base | {"account_uuid": conta, "coletado_em": dia, "saldo_ate": saldo,
                                 "saldo_contraditorio": contraditorio, "saldo_calculado": calculado,
                                 "ate": datetime.combine(dia, time(hora), tzinfo=timezone.utc), "estado": estado}
                         for conta, dia, saldo, contraditorio, calculado, *resto in linhas
                         for hora, estado in [(*resto, 19, "fecha")[:2] if len(resto) < 2 else resto]],
                        schema=SEM_CONFERENCIA.schema)


def _caixa(saldos, conferencia):
    # saldos: (conta, dia, saldo) de snapshots BANK; o caixa e a marca de corrigido do mês de junho.
    snap = pl.DataFrame([{"account_uuid": c, "snapshot_date": d, "account_type": "BANK", "available": v,
                          "balance": v, "card_outstanding": None} for c, d, v in saldos],
                        schema={"account_uuid": pl.String, "snapshot_date": pl.Date, "account_type": pl.String,
                                "available": pl.Float64, "balance": pl.Float64, "card_outstanding": pl.Float64})
    fact = pl.DataFrame({"date": pl.Series([], dtype=pl.Date), "account_type": pl.Series([], dtype=pl.String),
                         "amount_signed": pl.Series([], dtype=pl.Float64)})
    out = liquidity_per_month(snap, fact, conferencia).row(0, named=True)
    return out["caixa_saldo"], out["cash_disponivel"], out["caixa_corrigido"]


def test_saldo_contraditorio_conta_pelo_calculado():
    # df-27rx1, com valores falsos: o banco manda -40 numa conta e a conferência calcula 0; a outra conta soma 25.
    conf = _conferencia(("a", date(2026, 6, 14), 90.0, False, 90.0), ("a", date(2026, 6, 15), -40.0, True, 0.0))
    assert _caixa([("a", date(2026, 6, 15), -40.0), ("b", date(2026, 6, 15), 25.0)], conf) == (25.0, 25.0, True)


def test_dia_que_repete_o_snapshot_contraditorio_tambem_corrige():
    # Sem snapshot novo no dia 16, a coleta repete o de 15: o intervalo mais novo ainda é o dele.
    conf = _conferencia(("a", date(2026, 6, 15), -40.0, True, 0.0))
    assert _caixa([("a", date(2026, 6, 16), -40.0)], conf) == (0.0, 0.0, True)


def test_snapshot_que_a_conferencia_nao_viu_vale_como_veio():
    # A conferência falhou na rodada: o snapshot do dia tem outro saldo que o do intervalo mais novo.
    conf = _conferencia(("a", date(2026, 6, 15), -40.0, True, 0.0))
    assert _caixa([("a", date(2026, 6, 16), -55.0)], conf) == (-55.0, -55.0, False)


def test_intervalo_novo_que_nao_contradiz_vence_o_antigo():
    # Um contraditório antigo com o mesmo saldo não vale para um snapshot mais novo que o banco não contradiz.
    conf = _conferencia(("a", date(2026, 6, 10), -40.0, True, 0.0), ("a", date(2026, 6, 15), -40.0, False, -40.0))
    assert _caixa([("a", date(2026, 6, 15), -40.0)], conf) == (-40.0, -40.0, False)


def test_dois_snapshots_no_mesmo_dia_vale_o_mais_novo():
    # Uma coleta à mão e a diária trazem dois snapshots no mesmo dia; o do dia é o da última coleta (o contraditório).
    conf = _conferencia(("a", date(2026, 6, 15), -40.0, True, 0.0, 20), ("a", date(2026, 6, 15), 90.0, False, 90.0, 10))
    assert _caixa([("a", date(2026, 6, 15), -40.0)], conf) == (0.0, 0.0, True)


def test_contraditorio_sem_saldo_calculado_vale_como_veio():
    # Sem base para calcular (conferencia_saldo deixa o calculado nulo), o saldo do banco fica e não há aviso.
    conf = _conferencia(("a", date(2026, 6, 15), -40.0, True, None))
    assert _caixa([("a", date(2026, 6, 15), -40.0)], conf) == (-40.0, -40.0, False)


def _aviso(saldos, conferencia):
    # (caixa_saldo, caixa_corrigido, caixa_nao_fecha) do mês de junho.
    snap = pl.DataFrame([{"account_uuid": c, "snapshot_date": d, "account_type": "BANK", "available": v,
                          "balance": v, "card_outstanding": None} for c, d, v in saldos],
                        schema={"account_uuid": pl.String, "snapshot_date": pl.Date, "account_type": pl.String,
                                "available": pl.Float64, "balance": pl.Float64, "card_outstanding": pl.Float64})
    fact = pl.DataFrame({"date": pl.Series([], dtype=pl.Date), "account_type": pl.Series([], dtype=pl.String),
                         "amount_signed": pl.Series([], dtype=pl.Float64)})
    out = liquidity_per_month(snap, fact, conferencia).row(0, named=True)
    return out["caixa_saldo"], out["caixa_corrigido"], out["caixa_nao_fecha"]


@pytest.mark.parametrize(("estado", "avisa"), [("em_aberto", True), ("nao_fecha", True), ("explicado", False),
                                               ("fecha", False), ("fecha_com_vizinho", False)])
def test_saldo_que_nao_fecha_so_avisa(estado, avisa):
    # df-19vnu: o saldo positivo que não fecha com os lançamentos fica o do banco; só o explicado e o que fecha calam.
    conf = _conferencia(("a", date(2026, 6, 15), 500.0, False, 500.0, 19, estado))
    assert _aviso([("a", date(2026, 6, 15), 500.0)], conf) == (500.0, False, avisa)


def test_saldo_corrigido_nao_avisa_que_nao_fecha_mas_outra_conta_avisa():
    # Uma conta corrigida (df-27rx1) e outra que não fecha no mesmo mês: as duas marcas.
    conf = _conferencia(("a", date(2026, 6, 15), -40.0, True, 0.0, 19, "em_aberto"),
                        ("b", date(2026, 6, 15), 30.0, False, 30.0, 19, "em_aberto"))
    assert _aviso([("a", date(2026, 6, 15), -40.0), ("b", date(2026, 6, 15), 30.0)], conf) == (30.0, True, True)
    so_a = _conferencia(("a", date(2026, 6, 15), -40.0, True, 0.0, 19, "em_aberto"))
    assert _aviso([("a", date(2026, 6, 15), -40.0)], so_a) == (0.0, True, False)


def test_snapshot_que_a_conferencia_nao_viu_nao_avisa():
    conf = _conferencia(("a", date(2026, 6, 15), 500.0, False, 500.0, 19, "em_aberto"))
    assert _aviso([("a", date(2026, 6, 16), 480.0)], conf) == (480.0, False, False)
