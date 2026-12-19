"""Conferência pelo saldo (df-z4fh.1): por conta BANK e por intervalo entre dois snapshots seguidos de
raw/accounts, a variação do saldo menos a soma dos lançamentos de cleansed.transactions do intervalo.

A função pura (ninho/financas/conferencias/conferencia_saldo.py) e a task que grava curated.conferencia_saldo.
Dados falsos: nenhum id, nome ou valor vem do dado real.
"""
import itertools
import json
from datetime import date, datetime, timedelta, timezone

import polars as pl
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tests import _delta_util

from ninho.financas.conferencias.conferencia_saldo import (EM_ABERTO, ESTADOS, EXPLICADO, FECHA, FECHA_COM_VIZINHO, NAO_FECHA, TOLERANCIA,
                                                           aplicar_explicacoes, conferencia_saldo, instante)
from ninho.financas.conferencias.conferencia_saldo import _estados as estados_da_conta
from ninho.financas.regras.edicao import SCHEMA_EXPLICACOES, abrir, salvar_explicacao

BANK, OUTRA, CARTAO = "p-bank-1", "p-bank-2", "p-card-1"


def _snap(account, updated_at, balance, type_="BANK", ingested_at=None):
    # raw/accounts é todo texto, como o landing2raw grava.
    return {"id": account, "type": type_, "balance": str(balance), "updatedAt": updated_at,
            "ingested_at": ingested_at or updated_at[:10]}


def _utc(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)


def _accounts(*rows):
    return pl.DataFrame(list(rows), schema={c: pl.Utf8 for c in rows[0]})


def _txn(id_, account, day, amount, quando=None, **campos):
    # Como em cleansed: `quando` é o instante (UTC); sem ele, a meia-noite UTC do dia, como um `date` sem hora.
    # campos: status (POSTED) e description (uma compra fictícia).
    return {"id": id_, "accountId": account, "date": date.fromisoformat(day), "amount": amount,
            "instante": _utc(quando or f"{day}T00:00:00Z"), "status": "POSTED", "description": "COMPRA FICTICIA",
            **campos}


_TXN_SCHEMA = {"id": pl.Utf8, "accountId": pl.Utf8, "date": pl.Date, "amount": pl.Float64,
               "instante": pl.Datetime("us", "UTC"), "status": pl.Utf8, "description": pl.Utf8}


def _transactions(*rows):
    return pl.DataFrame(list(rows), schema=_TXN_SCHEMA)


def _conferir(accounts, transactions):
    return conferencia_saldo(accounts, transactions)


# Dois snapshots de um dia de diferença, às 19h UTC (a hora típica do sync).
DE, ATE = "2026-06-01T19:00:00.000Z", "2026-06-02T19:00:00.000Z"


def _serie(*saldos):
    # Snapshots diários da conta BANK às 19h UTC a partir de 01/06, com os saldos dados.
    return _accounts(*[_snap(BANK, f"2026-06-{d:02d}T19:00:00.000Z", s) for d, s in enumerate(saldos, 1)])


def test_intervalo_que_fecha():
    out = _conferir(_accounts(_snap(BANK, DE, 100.0), _snap(BANK, ATE, 70.0)),
                    _transactions(_txn("t1", BANK, "2026-06-02", -30.0)))
    assert out.to_dicts() == [{
        "account_id": BANK, "de": _utc(DE), "ate": _utc(ATE), "coletado_em": date(2026, 6, 2),
        "saldo_de": 100.0, "saldo_ate": 70.0,
        "variacao_saldo": -30.0, "soma_lancamentos": -30.0, "n_lancamentos": 1, "diferenca": 0.0,
        "diferenca_acumulada": 0.0, "estado": FECHA, "saldo_contraditorio": False, "saldo_calculado": 70.0,
    }]


def _snap_cheque(day, balance, usado="0", acima="0"):
    # Um snapshot BANK com o bankData do Pluggy (o texto do dict, como o raw guarda): o cheque especial usado e o
    # valor acima do limite; None quando o banco não manda o campo.
    return {**_snap(BANK, f"2026-06-{day:02d}T19:00:00.000Z", balance),
            "bankData": f"{{'closingBalance': {balance}, 'overdraftContractedLimit': 100, "
                        f"'overdraftUsedLimit': {usado}, 'unarrangedOverdraftAmount': {acima}}}"}


def _calculo(*snaps, txns=()):
    out = _conferir(_accounts(*snaps), _transactions(*txns))
    return out.select("saldo_ate", "saldo_contraditorio", "saldo_calculado").rows()


def test_saldo_negativo_sem_cheque_especial_usado_e_contraditorio():
    # df-27rx1, o caso de 14/12/2026 com valores falsos: os lançamentos zeram a conta, o banco manda -40 e diz que
    # não usou cheque especial. O saldo calculado é o anterior mais os lançamentos: zero.
    assert _calculo(_snap_cheque(1, 90.0), _snap_cheque(2, -40.0),
                    txns=[_txn("t1", BANK, "2026-06-02", -90.0, quando="2026-06-02T12:00:00Z")]) == [(-40.0, True, 0.0)]


def test_saldo_negativo_coberto_pelo_cheque_especial_vale():
    # A conta ficou mesmo negativa: o cheque especial usado (dentro e acima do limite) cobre o negativo.
    assert _calculo(_snap_cheque(1, 90.0), _snap_cheque(2, -40.0, usado="30", acima="10"),
                    txns=[_txn("t1", BANK, "2026-06-02", -130.0, quando="2026-06-02T12:00:00Z")]) == [(-40.0, False, -40.0)]


def test_sem_os_campos_do_cheque_especial_o_saldo_vale_como_veio():
    # Outro banco, ou um registro sem os campos: não há como saber.
    assert _calculo(_snap_cheque(1, 90.0), _snap_cheque(2, -40.0, usado="None", acima="None")) == [(-40.0, False, -40.0)]
    assert _calculo(_snap(BANK, DE, 90.0), _snap(BANK, ATE, -40.0)) == [(-40.0, False, -40.0)]


def test_saldo_calculado_segue_enquanto_o_banco_contradiz():
    # Dois snapshots seguidos contraditórios: o segundo parte do calculado do primeiro, não do saldo do banco.
    assert _calculo(_snap_cheque(1, 90.0), _snap_cheque(2, -40.0), _snap_cheque(3, -40.0), _snap_cheque(4, 15.0),
                    txns=[_txn("t1", BANK, "2026-06-02", -90.0, quando="2026-06-02T12:00:00Z"),
                          _txn("t2", BANK, "2026-06-03", 20.0, quando="2026-06-03T12:00:00Z")]) == [
        (-40.0, True, 0.0), (-40.0, True, 20.0), (15.0, False, 15.0)]


def test_sem_saldo_bom_antes_nao_ha_saldo_calculado():
    # O primeiro snapshot da conta já é contraditório: não há de onde partir até chegar um saldo que o banco não
    # contradiz; daí em diante o cálculo volta.
    assert _calculo(_snap_cheque(1, -40.0), _snap_cheque(2, -40.0), _snap_cheque(3, 15.0), _snap_cheque(4, -5.0),
                    txns=[_txn("t1", BANK, "2026-06-04", -20.0, quando="2026-06-04T12:00:00Z")]) == [
        (-40.0, True, None), (15.0, False, 15.0), (-5.0, True, -5.0)]


@settings(max_examples=60, deadline=None)
@given(saldos=st.lists(st.floats(-500, 500, allow_nan=False).map(lambda v: round(v, 2)), min_size=2, max_size=6))
def test_sem_contradicao_o_calculado_e_o_saldo_do_banco(saldos):
    # Propriedade: o saldo calculado só difere do banco num snapshot contraditório.
    snaps = [_snap_cheque(d, v, usado=str(max(-v, 0.0))) for d, v in enumerate(saldos, 1)]
    for saldo, contraditorio, calculado in _calculo(*snaps):
        assert not contraditorio
        assert calculado == saldo


def test_linha_de_aplicacao_automatica_nao_entra_na_soma():
    # df-7twv.2: o saldo é o total (conta + aplicação); aplicar ou resgatar automático não o muda.
    out = _conferir(_accounts(_snap(BANK, DE, 100.0), _snap(BANK, ATE, 70.0)),
                    _transactions(_txn("t1", BANK, "2026-06-02", -30.0),
                                  _txn("a1", BANK, "2026-06-02", -500.0, description="APL APLIC AUT FICT"),
                                  _txn("r1", BANK, "2026-06-02", 200.0, description="Resgate RES APLIC AUT FICT")))
    assert out.select("soma_lancamentos", "n_lancamentos", "diferenca", "estado").row(0) == (-30.0, 1, 0.0, FECHA)


def test_intervalo_com_lancamento_faltando():
    # O saldo caiu 50 e só 30 de lançamentos explicam: falta um lançamento de -20. O intervalo seguinte
    # fecha, então este não tem par.
    out = _conferir(_serie(100.0, 50.0, 50.0), _transactions(_txn("t1", BANK, "2026-06-02", -30.0)))
    r = out.row(0, named=True)
    assert (r["variacao_saldo"], r["soma_lancamentos"], r["diferenca"]) == (-50.0, -30.0, -20.0)
    assert out["estado"].to_list() == [NAO_FECHA, FECHA]


def test_intervalo_com_lancamento_sobrando():
    # O saldo caiu 30 e os lançamentos somam -50: sobra um lançamento de -20.
    out = _conferir(_serie(100.0, 70.0, 70.0), _transactions(_txn("t1", BANK, "2026-06-02", -30.0),
                                                             _txn("t2", BANK, "2026-06-02", -20.0)))
    r = out.row(0, named=True)
    assert (r["soma_lancamentos"], r["n_lancamentos"], r["diferenca"]) == (-50.0, 2, 20.0)
    assert out["estado"].to_list() == [NAO_FECHA, FECHA]


def test_lancamento_na_borda_do_updated_at():
    # Um lançamento cujo instante é o updatedAt de um snapshot entra no intervalo que termina nele
    # (de < instante <= ate) e não no seguinte.
    accounts = _accounts(_snap(BANK, "2026-06-01T00:00:00.000Z", 100.0),
                         _snap(BANK, "2026-06-02T00:00:00.000Z", 90.0),
                         _snap(BANK, "2026-06-03T00:00:00.000Z", 90.0))
    out = _conferir(accounts, _transactions(_txn("t1", BANK, "2026-06-02", -10.0, "2026-06-02T00:00:00.000Z")))
    assert out.select("n_lancamentos", "soma_lancamentos", "estado").rows() == [
        (1, -10.0, FECHA), (0, 0.0, FECHA)]


def test_a_hora_vem_do_instante():
    # O dia não basta: o lançamento de 02/06 às 21h é depois do sync das 19h e vai para o intervalo seguinte.
    # Sem hora (o instante à meia-noite UTC), entra antes do sync.
    accounts = _serie(100.0, 100.0, 90.0)
    com_hora = _conferir(accounts, _transactions(_txn("t1", BANK, "2026-06-02", -10.0, "2026-06-02T21:00:00.000Z")))
    assert com_hora.select("n_lancamentos", "diferenca").rows() == [(0, 0.0), (1, 0.0)]
    sem_hora = _conferir(accounts, _transactions(_txn("t1", BANK, "2026-06-02", -10.0)))
    assert sem_hora.select("n_lancamentos", "diferenca").rows() == [(1, 10.0), (0, -10.0)]


def test_lancamento_do_dia_do_snapshot_anterior_fica_fora():
    # Um lançamento do dia de `de`, à meia-noite UTC, é anterior ao sync das 19h: não é do intervalo.
    out = _conferir(_accounts(_snap(BANK, DE, 100.0), _snap(BANK, ATE, 100.0)),
                    _transactions(_txn("t1", BANK, "2026-06-01", -10.0)))
    assert out.select("n_lancamentos", "diferenca").rows() == [(0, 0.0)]


def test_conta_com_um_so_snapshot_nao_tem_intervalo():
    # Coletas repetidas com o mesmo updatedAt são um snapshot só.
    accounts = _accounts(_snap(BANK, DE, 100.0, ingested_at="2026-06-02"),
                         _snap(BANK, DE, 100.0, ingested_at="2026-06-03"))
    out = _conferir(accounts, _transactions(_txn("t1", BANK, "2026-06-02", -10.0)))
    assert out.is_empty()
    assert "estado" in out.columns


def test_updated_at_repetido_vale_o_saldo_da_coleta_mais_nova():
    # Duas coletas com o mesmo updatedAt são um snapshot: o saldo é o da mais nova, e coletado_em é o dia
    # da primeira (a segunda não trouxe snapshot novo).
    accounts = _accounts(_snap(BANK, DE, 100.0), _snap(BANK, ATE, 80.0, ingested_at="2026-06-02"),
                         _snap(BANK, ATE, 70.0, ingested_at="2026-06-03"))
    r = _conferir(accounts, _transactions(_txn("t1", BANK, "2026-06-02", -30.0))).row(0, named=True)
    assert (r["saldo_ate"], r["diferenca"], r["coletado_em"]) == (70.0, 0.0, date(2026, 6, 2))


def test_conta_credit_fica_fora():
    accounts = _accounts(_snap(CARTAO, DE, 500.0, "CREDIT"), _snap(CARTAO, ATE, 800.0, "CREDIT"),
                         _snap(BANK, DE, 100.0), _snap(BANK, ATE, 100.0))
    out = _conferir(accounts, _transactions(_txn("c1", CARTAO, "2026-06-02", 300.0)))
    assert out["account_id"].to_list() == [BANK]


def test_lancamento_de_outra_conta_nao_entra():
    accounts = _accounts(_snap(BANK, DE, 100.0), _snap(BANK, ATE, 100.0),
                         _snap(OUTRA, DE, 10.0), _snap(OUTRA, ATE, 5.0))
    out = _conferir(accounts, _transactions(_txn("t1", OUTRA, "2026-06-02", -5.0)))
    assert out.sort("account_id").select("account_id", "n_lancamentos", "diferenca").rows() == [
        (BANK, 0, 0.0), (OUTRA, 1, 0.0)]


def test_diferenca_acumulada_soma_os_intervalos_em_ordem():
    # Snapshots fora de ordem (as partições não chegam ordenadas); lançamentos fora de toda janela
    # (antes do primeiro snapshot, depois do último) não entram em intervalo nenhum.
    accounts = _accounts(_snap(BANK, "2026-06-03T19:00:00.000Z", 75.0),
                         _snap(BANK, DE, 100.0), _snap(BANK, ATE, 90.0))
    txns = _transactions(_txn("antes", BANK, "2026-05-30", -1.0), _txn("t1", BANK, "2026-06-02", -5.0),
                         _txn("t2", BANK, "2026-06-03", -5.0), _txn("depois", BANK, "2026-06-05", -1.0))
    out = _conferir(accounts, txns)
    assert out.select("diferenca", "diferenca_acumulada").rows() == [(-5.0, -5.0), (-10.0, -15.0)]


def test_diferenca_arredonda_ao_centavo():
    r = _conferir(_accounts(_snap(BANK, DE, 0.3), _snap(BANK, ATE, 0.1)),
                  _transactions(_txn("t1", BANK, "2026-06-02", -0.1),
                                _txn("t2", BANK, "2026-06-02", -0.1))).row(0, named=True)
    assert r["diferenca"] == 0.0
    assert r["variacao_saldo"] == -0.2


@pytest.mark.parametrize("delta,estado", [(0.0, FECHA), (TOLERANCIA, FECHA), (-TOLERANCIA, FECHA),
                                          (TOLERANCIA + 0.01, EM_ABERTO), (-TOLERANCIA - 0.01, EM_ABERTO)])
def test_fecha_dentro_da_tolerancia(delta, estado):
    out = _conferir(_accounts(_snap(BANK, DE, 100.0), _snap(BANK, ATE, 100.0 + delta)), _transactions())
    assert out["estado"].to_list() == [estado]


# --- os estados: o par de horário e o intervalo em aberto -----------------------------------------

def _estados(*diferencas):
    # Uma série cujos intervalos têm exatamente estas diferenças (sem lançamentos: diferença = variação).
    saldos = [100.0]
    for d in diferencas:
        saldos.append(round(saldos[-1] + d, 2))
    return _conferir(_serie(*saldos), _transactions())["estado"].to_list()


def test_par_de_horario_fecha_com_vizinho():
    # O banco moveu o saldo uma coleta antes da data do lançamento: -8,70 num intervalo, +8,70 no seguinte.
    assert _estados(0.0, -8.70, 8.72, 0.0) == [FECHA, FECHA_COM_VIZINHO, FECHA_COM_VIZINHO, FECHA]


def test_cada_intervalo_entra_em_um_par_so():
    assert _estados(-10.0, 10.0, -10.0, 0.0) == [FECHA_COM_VIZINHO, FECHA_COM_VIZINHO, NAO_FECHA, FECHA]


def test_vizinho_que_fecha_sozinho_nao_forma_par():
    assert _estados(-1.5, 0.9, 0.0) == [NAO_FECHA, FECHA, FECHA]


def test_par_com_um_intervalo_que_fecha_no_meio():
    # df-ssrnq: uma coleta sem diferença entre os dois que se anulam não desfaz o par.
    assert _estados(0.0, -80.50, 0.0, 80.43, 0.0) == [FECHA, FECHA_COM_VIZINHO, FECHA, FECHA_COM_VIZINHO, FECHA]
    # O que fecha no meio conta na soma: com ele o par passa da tolerância.
    assert _estados(-80.50, 0.9, 80.70, 0.0) == [NAO_FECHA, FECHA, NAO_FECHA, FECHA]
    # O par é com o próximo que não fecha, não com um mais adiante.
    assert _estados(-80.50, 30.0, 80.50, 0.0) == [NAO_FECHA, NAO_FECHA, NAO_FECHA, FECHA]


def test_vizinhos_que_nao_se_anulam_nao_fecham():
    assert _estados(-20.0, -15.0, 0.0) == [NAO_FECHA, NAO_FECHA, FECHA]


def test_o_mais_novo_que_nao_fecha_sozinho_fica_em_aberto():
    # Ainda não há vizinho seguinte; se o anterior o completa, o par já fecha.
    assert _estados(0.0, -8.70) == [FECHA, EM_ABERTO]
    assert _estados(0.0, -8.70, 8.70) == [FECHA, FECHA_COM_VIZINHO, FECHA_COM_VIZINHO]
    assert _estados(-20.0, -8.70) == [NAO_FECHA, EM_ABERTO]


def test_estados_sao_os_cinco():
    assert set(ESTADOS) == {FECHA, FECHA_COM_VIZINHO, EXPLICADO, EM_ABERTO, NAO_FECHA}


# --- as divergências que o dono explicou (df-y26v) -----------------------------------------------

MOTIVO = "seguro debitado antes da primeira coleta"


def _explicacoes(*linhas):
    # (conta, ate ISO, diferença marcada, motivo)
    return pl.DataFrame(list(linhas), schema=SCHEMA_EXPLICACOES, orient="row")


def _explicar(conf, *linhas):
    return aplicar_explicacoes(conf.with_columns(pl.col("account_id").alias("account_uuid")), _explicacoes(*linhas))


# Três intervalos: 01->02 não fecha (-20), 02->03 fecha, 03->04 em aberto (-5).
TRES = _conferir(_serie(100.0, 80.0, 80.0, 75.0), _transactions())
ATE_1, ATE_3 = "2026-06-02T19:00:00+00:00", "2026-06-04T19:00:00.000Z"


def test_intervalo_marcado_com_a_mesma_diferenca_fica_explicado():
    out = _explicar(TRES, (BANK, ATE_1, -20.0, MOTIVO), (BANK, ATE_3, -5.0, "outro motivo"))
    assert out.select("estado", "explicacao").rows() == [(EXPLICADO, MOTIVO), (FECHA, None), (EXPLICADO, "outro motivo")]
    # A diferença e a acumulada continuam as de verdade.
    assert out["diferenca"].to_list() == TRES["diferenca"].to_list()
    assert out["diferenca_acumulada"].to_list() == TRES["diferenca_acumulada"].to_list()


def test_marca_cuja_diferenca_mudou_nao_vale():
    out = _explicar(TRES, (BANK, ATE_1, -9.90, MOTIVO))
    assert out.select("estado", "explicacao").row(0) == (NAO_FECHA, None)
    assert _explicar(TRES, (BANK, ATE_1, -20.01, MOTIVO))["estado"][0] == NAO_FECHA


def test_marca_de_outro_intervalo_ou_conta_ou_de_intervalo_que_fecha_nao_muda_nada():
    for linha in [(OUTRA, ATE_1, -20.0, MOTIVO), (BANK, "2026-06-02T19:00:01+00:00", -20.0, MOTIVO),
                  (BANK, "2026-06-03T19:00:00+00:00", 0.0, MOTIVO), (BANK, "não é data", -20.0, MOTIVO)]:
        out = _explicar(TRES, linha)
        assert out["estado"].to_list() == TRES["estado"].to_list()
        assert out["explicacao"].to_list() == [None, None, None]


def test_sem_marcas_so_ganha_a_coluna():
    out = _explicar(TRES)
    assert out["estado"].to_list() == TRES["estado"].to_list()
    assert out["explicacao"].to_list() == [None, None, None]


def test_intervalo_explicado_nao_avisa():
    conf = _explicar(_conferir(QUEBRA_ANTIGA, _transactions()), (BANK, ATE_1, -20.0, MOTIVO))
    regra = F["new_balance_break_rule"](conf, today=JUN[4])[2]
    assert F["_offenders"](conf, regra, ["ate"]) == (0, [])


# --- o aviso: o terceiro intervalo mais novo, na rodada que trouxe snapshot novo -------------------

F = _delta_util.exec_functions({"__file__": str(_delta_util.FUNCTIONS)})


def _achados(accounts, txns, today):
    # (contagem, ates) do aviso sobre a conferência destes dados, numa rodada do dia `today`.
    conf = _conferir(accounts, txns).rename({"account_id": "account_uuid"})
    return F["_offenders"](conf, F["new_balance_break_rule"](conf, today=today)[2], ["ate"])


JUN = {d: date(2026, 6, d) for d in range(1, 7)}
QUEBRA_ANTIGA = _serie(100.0, 80.0, 80.0, 80.0)   # o intervalo de 01/06 a 02/06 não fecha (-20)


def test_aviso_sai_para_o_terceiro_mais_novo_na_rodada_da_coleta():
    assert _achados(QUEBRA_ANTIGA, _transactions(), JUN[4]) == (1, ["2026-06-02 19:00:00+00:00"])


def test_aviso_nomeia_os_meses_do_extrato_a_pedir_no_relogio_do_banco():
    # df-maqba.5: a quebra de 31/05 21h a 01/06 02h (UTC) é toda de maio em São Paulo; a de 30/06 a 01/07 pega os dois.
    def conf(de, ate):
        return pl.DataFrame({"account_uuid": ["a"] * 3, "estado": [NAO_FECHA, FECHA, FECHA],
                             "de": [de] * 3, "ate": [ate + timedelta(days=d) for d in range(3)],
                             "coletado_em": [JUN[4]] * 3})
    utc = timezone.utc
    nome = lambda de, ate: F["new_balance_break_rule"](conf(de, ate), today=JUN[4])[0]
    assert nome(datetime(2026, 5, 31, 21, tzinfo=utc), datetime(2026, 6, 1, 2, tzinfo=utc)).endswith(
        "statement of 2026-05 (Pedir extrato)")
    assert nome(datetime(2026, 6, 30, 12, tzinfo=utc), datetime(2026, 7, 1, 12, tzinfo=utc)).endswith(
        "statement of 2026-06, 2026-07 (Pedir extrato)")


def test_segunda_rodada_sem_snapshot_novo_nao_repete_o_aviso():
    assert _achados(QUEBRA_ANTIGA, _transactions(), JUN[5]) == (0, [])
    # Uma coleta de 05/06 que só repete o updatedAt de 04/06 não é snapshot novo.
    repete = pl.concat([QUEBRA_ANTIGA, _accounts(_snap(BANK, "2026-06-04T19:00:00.000Z", 80.0,
                                                       ingested_at="2026-06-05"))])
    assert _achados(repete, _transactions(), JUN[5]) == (0, [])


def test_quebra_fora_do_terceiro_lugar_nao_avisa():
    assert _achados(_serie(100.0, 80.0, 80.0), _transactions(), JUN[3]) == (0, [])          # 2º mais novo
    assert _achados(_serie(100.0, 80.0, 80.0, 80.0, 80.0), _transactions(), JUN[5]) == (0, [])   # 4º


def test_lancamento_que_chega_uma_coleta_depois_nao_avisa():
    # O banco posta depois do fim de semana: na rodada de 03/06 o lançamento de 02/06 ainda não veio
    # (o intervalo é o 2º mais novo, sem aviso); na de 04/06 ele chegou e o intervalo fecha.
    serie = _serie(100.0, 70.0, 70.0, 70.0)
    assert _achados(serie.head(3), _transactions(), JUN[3]) == (0, [])
    assert _achados(serie, _transactions(_txn("t1", BANK, "2026-06-02", -30.0)), JUN[4]) == (0, [])
    # Se não chega nunca, a rodada de 04/06 avisa.
    assert _achados(serie, _transactions(), JUN[4]) == (1, ["2026-06-02 19:00:00+00:00"])


def test_aviso_por_conta():
    # As duas contas têm a quebra no 3º intervalo mais novo; só avisa a conta cujo snapshot mais novo
    # chegou na rodada.
    outra = _accounts(*[_snap(OUTRA, f"2026-{d}T19:00:00.000Z", s)
                        for d, s in [("05-31", 10.0), ("06-01", 5.0), ("06-02", 5.0), ("06-03", 5.0)]])
    duas = pl.concat([QUEBRA_ANTIGA, outra])
    assert _achados(duas, _transactions(), JUN[4]) == (1, ["2026-06-02 19:00:00+00:00"])
    assert _achados(duas, _transactions(), JUN[3]) == (1, ["2026-06-01 19:00:00+00:00"])


# --- a task -------------------------------------------------------------------------------------

def _seed_partition(tmp_path, day, frame):
    part = tmp_path / "raw" / "accounts" / f"ingestion_date={day}"
    part.mkdir(parents=True, exist_ok=True)
    frame.write_parquet(part / "data.parquet")


TXNS = [_txn("t1", BANK, "2026-06-02", -30.0, "2026-06-02T03:00:00.000Z"),
        _txn("t2", BANK, "2026-06-03", -10.0, "2026-06-03T03:00:00.000Z")]


def _seed(tmp_path, *saldos, dono=None):
    # Uma coleta da conta BANK por dia a partir de 01/06 (100 e 50 nas duas primeiras, depois `saldos`) e
    # duas do cartão. O intervalo de 01/06 a 02/06 não fecha: falta -20.
    for d, s in enumerate((100.0, 50.0, *saldos), 1):
        rows = [_snap(BANK, f"2026-06-{d:02d}T19:00:00.000Z", s)]
        if d <= 2:
            rows.append(_snap(CARTAO, f"2026-06-{d:02d}T19:00:00.000Z", 500.0 + 100 * d, "CREDIT"))
        _seed_partition(tmp_path, f"2026-06-{d:02d}", _accounts(*rows))
    _delta_util.seed(tmp_path, "cleansed", "transactions", _transactions(*TXNS))
    _delta_util.seed(tmp_path, "curated", "dim_account", pl.DataFrame(
        {"pluggy_account_id": [BANK, CARTAO], "account_uuid": ["banco-conta-0001", "banco-cartao-0002"],
         "pessoa": [dono, None]}, schema_overrides={"pessoa": pl.String}))


def _run(tmp_path, day):
    return _delta_util.run_script("cleansed2curated", "cleansed2curated_conferencia_saldo",
                                  ["--source", "raw", "--target", "curated"], tmp_path,
                                  overrides={"run_day": lambda: JUN[day]})


def _findings(tmp_path):
    return json.loads((tmp_path / "validation" / "curated.conferencia_saldo.json").read_text())["findings"]


def test_task_grava_por_account_uuid_e_avisa_a_quebra(tmp_path):
    _seed(tmp_path, 40.0, 40.0)
    _run(tmp_path, 4)
    out = _delta_util.read(tmp_path, "curated", "conferencia_saldo").sort("ate")
    assert "account_id" not in out.columns
    assert out.select("account_uuid", "coletado_em", "diferenca", "diferenca_acumulada", "estado").rows() == [
        ("banco-conta-0001", JUN[2], -20.0, -20.0, NAO_FECHA), ("banco-conta-0001", JUN[3], 0.0, -20.0, FECHA),
        ("banco-conta-0001", JUN[4], 0.0, -20.0, FECHA)]
    (finding,) = _findings(tmp_path)
    assert finding["rule"] == ("the third-newest interval of an account does not close: ask the bank's app "
                               "for the statement of 2026-06 (Pedir extrato)")
    assert (finding["count"], finding["keys"]) == (1, ["2026-06-02 19:00:00+00:00"])


@pytest.mark.parametrize("dono", ["pessoa-ana", None])
def test_task_carimba_o_dono_da_conta_e_conta_sem_dono_fica_nula_sem_perder_linha(tmp_path, dono):
    # df-8x0m.23.6.8.4: o dono vem do dim_account; os mesmos três intervalos com ou sem ele.
    _seed(tmp_path, 40.0, 40.0, dono=dono)
    _run(tmp_path, 4)
    out = _delta_util.read(tmp_path, "curated", "conferencia_saldo")
    assert out.columns[:2] == ["account_uuid", "pessoa"]
    assert out["pessoa"].to_list() == [dono] * 3


def test_task_sem_snapshot_novo_nao_avisa(tmp_path):
    _seed(tmp_path, 40.0, 40.0)
    _run(tmp_path, 5)
    assert _findings(tmp_path) == []


def test_task_quebra_antiga_nao_avisa(tmp_path):
    _seed(tmp_path, 40.0, 40.0, 40.0)
    _run(tmp_path, 5)
    assert _findings(tmp_path) == []


def test_task_imprime_contagens_e_os_mais_novos_sem_valores(tmp_path, capsys):
    # O mais novo não fecha sozinho e ainda não tem vizinho: em_aberto. O log não leva valor nenhum.
    _seed(tmp_path, 40.0, 40.0, 30.0)
    _run(tmp_path, 5)
    printed = capsys.readouterr().out
    assert ("conferencia_saldo: 4 intervalos (tolerância 1.00): fecha 2, fecha_com_vizinho 0, explicado 0, "
            "em_aberto 1, nao_fecha 1") in printed
    assert "entre os 3 mais novos, 2026-06-04 19:00 -> 2026-06-05 19:00 não fecha (em_aberto)" in printed
    # O intervalo de 01/06 não está entre os 3 mais novos; nenhum valor sai no log.
    assert "2026-06-01 19:00 ->" not in printed
    assert not any(v in printed for v in ("-20", "-10", "20.00", "10.00"))


def test_task_le_as_explicacoes_do_banco_de_edicao(tmp_path):
    # df-y26v: a marca feita no app chega à tabela; o aviso da quebra não sai para ela.
    _seed(tmp_path, 40.0, 40.0, dono="p-ana")
    conn = abrir(tmp_path / "banco_app")   # a conexão banco_app do teste é o próprio arquivo
    salvar_explicacao(conn, "p-ana", "banco-conta-0001", "2026-06-02T19:00:00+00:00", -20.0, MOTIVO)
    conn.close()
    _run(tmp_path, 4)
    out = _delta_util.read(tmp_path, "curated", "conferencia_saldo").sort("ate")
    assert out.select("estado", "explicacao").rows() == [(EXPLICADO, MOTIVO), (FECHA, None), (FECHA, None)]
    assert _findings(tmp_path) == []


@pytest.mark.parametrize("dono", ["p-beto", None])
def test_task_so_usa_a_explicacao_do_dono_da_conta(tmp_path, dono):
    # df-8x0m.23.6.8.5: a marca de outra pessoa na mesma conta não vale, nem numa conta sem dono.
    _seed(tmp_path, 40.0, 40.0, dono=dono)
    conn = abrir(tmp_path / "banco_app")
    salvar_explicacao(conn, "p-ana", "banco-conta-0001", "2026-06-02T19:00:00+00:00", -20.0, MOTIVO)
    conn.close()
    _run(tmp_path, 4)
    out = _delta_util.read(tmp_path, "curated", "conferencia_saldo").sort("ate")
    assert out.select("pessoa", "estado").rows() == [(dono, NAO_FECHA), (dono, FECHA), (dono, FECHA)]


# --- propriedades (df-xkhx.4) -------------------------------------------------------------------

def _nao_fecha_sozinho(d):
    return abs(d) > TOLERANCIA


@settings(max_examples=300, deadline=None)
@given(diferencas=st.lists(st.integers(-300, 300).map(lambda c: c / 100), max_size=10))
def test_propriedade_estados_de_uma_conta(diferencas):
    estados = estados_da_conta(diferencas)
    assert len(estados) == len(diferencas)
    # fecha é só o intervalo dentro da tolerância; em_aberto só o último; nao_fecha nunca o último.
    assert [e == FECHA for e in estados] == [not _nao_fecha_sozinho(d) for d in diferencas]
    assert EM_ABERTO not in estados[:-1]
    assert estados[-1:] != [NAO_FECHA]
    # Os pares: entre os que não fecham sozinhos, vizinhos imediatos (só intervalos que fecham no meio), cada
    # intervalo em um par só, e a soma de um ao outro na tolerância.
    nao_fecham = [i for i, e in enumerate(estados) if e != FECHA]
    k = 0
    while k < len(nao_fecham):
        if estados[nao_fecham[k]] == FECHA_COM_VIZINHO:
            i, j = nao_fecham[k], nao_fecham[k + 1]
            assert estados[j] == FECHA_COM_VIZINHO
            assert abs(sum(diferencas[i:j + 1])) <= TOLERANCIA
            k += 2
        else:
            k += 1
    # Nenhum par possível fica sem formar: dois soltos seguidos não somam dentro da tolerância.
    soltos = (NAO_FECHA, EM_ABERTO)
    for i, j in itertools.pairwise(nao_fecham):
        if estados[i] in soltos and estados[j] in soltos:
            assert abs(sum(diferencas[i:j + 1])) > TOLERANCIA


# Lançamentos em centavos, todos acima da tolerância: a falta de qualquer um quebra o intervalo dele.
_centavos = st.integers(round(TOLERANCIA * 100) + 1, 50_000).flatmap(lambda c: st.sampled_from([c, -c]))


@settings(max_examples=60, deadline=None)
@given(dias=st.lists(st.lists(_centavos, min_size=1, max_size=4), min_size=1, max_size=6), data=st.data())
def test_propriedade_lancamento_que_falta_quebra_so_o_seu_intervalo(dias, data):
    # O saldo de cada dia é o anterior mais os lançamentos do dia: tudo fecha com diferença zero.
    saldos, lanc = [100_000], []
    for d, valores in enumerate(dias, start=2):
        saldos.append(saldos[-1] + sum(valores))
        lanc += [_txn(f"t{d}-{n}", BANK, f"2026-06-{d:02d}", v / 100) for n, v in enumerate(valores)]
    contas = _serie(*[s / 100 for s in saldos])
    out = _conferir(contas, _transactions(*lanc))
    assert out["estado"].to_list() == [FECHA] * len(dias)
    assert out["diferenca"].to_list() == [0.0] * len(dias)
    assert out["n_lancamentos"].to_list() == [len(v) for v in dias]

    # Sem um deles: a diferença do intervalo é o valor que falta, e só ele (e a acumulada dali em diante) muda.
    falta = data.draw(st.sampled_from(lanc))
    k = falta["date"].day - 2
    out = _conferir(contas, _transactions(*[t for t in lanc if t is not falta]))
    assert out["diferenca"].to_list() == [falta["amount"] if i == k else 0.0 for i in range(len(dias))]
    assert out["diferenca_acumulada"].to_list() == [falta["amount"] if i >= k else 0.0 for i in range(len(dias))]
    assert out["estado"].to_list() == [
        FECHA if i != k else EM_ABERTO if k == len(dias) - 1 else NAO_FECHA for i in range(len(dias))]


@settings(max_examples=100, deadline=None)
@given(saldos=st.lists(st.integers(0, 12).map(lambda n: n / 2), min_size=2, max_size=7), data=st.data())
def test_propriedade_explicacao_so_vale_no_intervalo_solto_e_com_a_diferenca_marcada(saldos, data):
    conf = _conferir(_serie(*saldos), _transactions())
    # Para cada intervalo: sem marca, ou marca com a diferença dele mais um desvio (até 0,004 ainda vale).
    desvios = data.draw(st.lists(st.sampled_from([None, 0.0, 0.004, -0.004, 0.01, 5.0]),
                                 min_size=conf.height, max_size=conf.height))
    marcas = [(BANK, r["ate"].isoformat(), r["diferenca"] + desvio, MOTIVO)
              for r, desvio in zip(conf.iter_rows(named=True), desvios, strict=True) if desvio is not None]
    out = _explicar(conf, *marcas)
    assert out.drop("estado", "explicacao", "account_uuid").equals(conf.drop("estado"))
    for antes, depois, desvio in zip(conf["estado"], out.iter_rows(named=True), desvios, strict=True):
        vale = antes in (NAO_FECHA, EM_ABERTO) and desvio is not None and abs(desvio) < 0.005
        assert depois["estado"] == (EXPLICADO if vale else antes)
        assert depois["explicacao"] == (MOTIVO if vale else None)


def test_task_segue_a_conta_que_o_pluggy_recriou_sob_id_nova(tmp_path):
    # df-plnmm: a conta chega sob "p-velha" em 01 e 02/06 e sob BANK de 03/06 em diante (mesmo banco e
    # número). dim_account só tem a id atual; os saldos da id velha são da mesma conta, então todo
    # intervalo tem account_uuid, inclusive o que atravessa a reconexão.
    conta = {"itemId": "item", "subtype": "CHECKING_ACCOUNT", "number": "12345123-6",
             "bankData": "{'transferNumber': '901/0001/12345123-6'}"}
    for d, (id_, saldo) in enumerate([("p-velha", 100.0), ("p-velha", 70.0), (BANK, 60.0), (BANK, 60.0)], 1):
        _seed_partition(tmp_path, f"2026-06-{d:02d}",
                        _accounts({**_snap(id_, f"2026-06-{d:02d}T19:00:00.000Z", saldo), **conta}))
    _delta_util.seed(tmp_path, "cleansed", "transactions", _transactions(*TXNS))
    _delta_util.seed(tmp_path, "curated", "dim_account", pl.DataFrame(
        {"pluggy_account_id": [BANK], "account_uuid": ["banco-conta-0001"], "pessoa": [None]},
        schema_overrides={"pessoa": pl.String}))
    _run(tmp_path, 4)
    out = _delta_util.read(tmp_path, "curated", "conferencia_saldo").sort("ate")
    assert out.select("account_uuid", "coletado_em", "diferenca").rows() == [
        ("banco-conta-0001", JUN[2], 0.0), ("banco-conta-0001", JUN[3], 0.0), ("banco-conta-0001", JUN[4], 0.0)]


_FORMAS = {
    "Z": lambda m: m.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
    "Z sem fração": lambda m: m.replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "+00:00": lambda m: m.isoformat(),
    "-03:00": lambda m: m.astimezone(timezone(timedelta(hours=-3))).isoformat(),
    "sem fuso": lambda m: m.replace(tzinfo=None).isoformat(sep=" "),
    "só o dia": lambda m: m.date().isoformat(),
}


def _lido(forma: str, momento: datetime) -> datetime:
    if forma == "só o dia":
        return datetime(momento.year, momento.month, momento.day, tzinfo=timezone.utc)
    return momento.replace(microsecond=0) if forma == "Z sem fração" else momento


@settings(max_examples=60, deadline=None)
@given(st.lists(st.tuples(st.sampled_from(sorted(_FORMAS)),
                          st.datetimes(min_value=datetime(2020, 1, 1), max_value=datetime(2030, 1, 1),
                                       timezones=st.just(timezone.utc))), min_size=1, max_size=6))
def test_o_instante_de_cada_texto_nao_depende_das_outras_formas_da_coluna(textos):
    # Sem formato explícito o polars adivinha pelo primeiro valor e anula os outros (df-5exw.4).
    lidos = pl.DataFrame({"t": [_FORMAS[f](m) for f, m in textos]}).select(instante("t"))["t"].to_list()
    assert lidos == [_lido(f, m) for f, m in textos]
