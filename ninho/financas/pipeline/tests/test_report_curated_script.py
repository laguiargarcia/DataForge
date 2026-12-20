"""A task `report` (report_curated.py) rodada inteira, com um curated inventado (df-qwta).

test_report_scripts roda o mesmo script sobre uma cópia do curated real e por isso só existe na
máquina que tem o dado; aqui nada é real: contas de banco e cartões com compras parceladas e
aplicações, montados à mão. O dicionário e as regras são os CSVs de tests/fixtures.

Por pessoa (df-8x0m.23.6.8.6): cada report_* soma por (mês, pessoa). "Antes" é o que o report fazia
antes disso, as mesmas funções sobre as tabelas inteiras (`_antes`).
"""
from contextlib import closing
from datetime import date
from pathlib import Path

import polars as pl
import pytest
from polars.testing import assert_frame_equal

from tests._delta_util import read, run_script, seed

from ninho.financas.publicadas import PUBLICADAS
from ninho.financas.relatorio.cartao_listas import itens_proxima_fatura, parcelas_ativas, ultimo_mes
from ninho.financas.regras.edicao import abrir, semear_donos
from ninho.financas.relatorio.report_lib import cartao_per_month, extend_liquidity_v3, investimentos_per_month, liquidity_per_month
from ninho.financas.relatorio.saude import saude_por_categoria, saude_por_mes

_FIXTURES = Path(__file__).parent / "fixtures"
_CARGA = ["--dicionario", str(_FIXTURES / "dicionario_v3.csv"), "--mapeamento", str(_FIXTURES / "mapeamento_v3.csv")]
_ARGV = ["--source", "curated", "--target", "curated"]
_SAIDAS = ["report_saude", "report_saude_categoria", "report_parcelas", "report_fatura_itens",
           "report_liquidity", "report_cartao", "report_investimentos", "report_investimentos_holdings"]
# As tabelas do mês e a chave de cada uma, sem a pessoa.
_CHAVE = {"report_saude": ["anomes_key"], "report_saude_categoria": ["anomes_key", "grupo", "categoria"],
          "report_cartao": ["anomes_key"], "report_liquidity": ["anomes_key"], "report_investimentos": ["anomes_key"]}
_LISTAS = ["report_parcelas", "report_fatura_itens"]

_FACT = {"id": pl.String, "date": pl.Date, "account_uuid": pl.String, "account_type": pl.String,
         "txn_type": pl.String, "description_normalized": pl.String, "category": pl.String,
         "income_source_key": pl.String, "etl_tag": pl.String, "operation_type": pl.String,
         "netting_applied": pl.Boolean, "cash_flag": pl.Boolean, "amount": pl.Float64,
         "amount_signed": pl.Float64, "cc_bill_id": pl.String, "cc_installment_number": pl.Int64,
         "cc_total_installments": pl.Int64, "cc_purchase_date": pl.Date}
_SNAP = {"account_uuid": pl.String, "snapshot_date": pl.Date, "account_type": pl.String,
         "balance": pl.Float64, "available": pl.Float64, "card_outstanding": pl.Float64,
         "credit_limit": pl.Float64, "available_credit_limit": pl.Float64}
_FATURA = {"account_uuid": pl.String, "anomes_key": pl.Int64, "statement_id": pl.String,
           "valor_fatura": pl.Float64, "valor_pago": pl.Float64, "valor_pendente": pl.Float64,
           "is_open": pl.Boolean}
_POS = {"holding_uuid": pl.String, "snapshot_date": pl.Date, "invested_amount": pl.Float64,
        "current_value": pl.Float64, "return": pl.Float64, "pessoa": pl.String}
_HOLD = {"holding_uuid": pl.String, "pluggy_holding_id": pl.String, "name": pl.String, "type": pl.String,
         "subtype": pl.String, "issuer": pl.String, "institution": pl.String, "due_date": pl.Date,
         "pessoa": pl.String}
# A conferência pelo saldo sem nenhum saldo contraditório: o caixa é o do banco (df-27rx1).
SEM_CONFERENCIA = pl.DataFrame(schema=PUBLICADAS["conferencia_saldo"])
_CONTA = {"account_uuid": pl.String, "pluggy_account_id": pl.String, "pluggy_item_id": pl.String, "name": pl.String,
          "institution": pl.String, "type": pl.String, "currency": pl.String, "pessoa": pl.String}


def _lanc(id_, conta, tipo, desc, valor, **campos):
    """valor com sinal (negativo = saída). campos: date, etl_tag, operation_type, cc_* e category."""
    cartao = conta.startswith("cartao")
    row = {"id": id_, "date": date(2026, 6, 10), "account_uuid": conta,
           "account_type": "CREDIT" if cartao else "BANK", "txn_type": tipo,
           "description_normalized": desc, "category": None, "income_source_key": None, "etl_tag": None,
           "operation_type": None, "netting_applied": False, "cash_flag": not cartao,
           "amount": abs(valor), "amount_signed": valor, "cc_bill_id": None, "cc_installment_number": None,
           "cc_total_installments": None, "cc_purchase_date": None}
    row.update(campos)
    return row


def _dim_account(donos):
    return pl.DataFrame([(conta, f"pluggy-{conta}", f"item-{conta}", conta, "Banco Fictício", "CREDIT" if conta.startswith("cartao")
                          else "BANK", "BRL", dono) for conta, dono in donos.items()], schema=_CONTA, orient="row")


def _semear(tmp_path, tabelas, donos):
    """O curated, o dicionário das fixtures e o dono de cada conta (no banco de edições, que o classify lê, e no
    dim_account, que o report lê), como a diária deixa os dois."""
    for tabela, df in ({"conferencia_saldo": SEM_CONFERENCIA} | tabelas | {"dim_account": _dim_account(donos)}).items():
        seed(tmp_path, "curated", tabela, df)
    run_script("report", "carga_inicial_edicao", _CARGA, tmp_path)
    with closing(abrir(tmp_path / "banco_app")) as conn:
        semear_donos(conn, {conta: dono for conta, dono in donos.items() if dono is not None})


def _curated(tmp_path):
    parcela = {"cc_bill_id": "fatura-06", "cc_installment_number": 1, "cc_total_installments": 3,
               "cc_purchase_date": date(2026, 6, 10)}
    tabelas = {
        "fact_transaction": pl.DataFrame([
            _lanc("1", "banco", "CREDIT", "empresa inventada", 1000.0),
            _lanc("2", "banco", "DEBIT", "padaria inventada", -50.0, category="Groceries"),
            _lanc("3", "banco", "DEBIT", "aplicacao inventada", -200.0, etl_tag="investment",
                  operation_type="APLIC_FINANCEIRA"),
            _lanc("4", "cartao", "DEBIT", "loja inventada 01/03", -90.0, **parcela),
        ], schema=_FACT),
        "fact_balance_snapshot": pl.DataFrame([
            ("banco", date(2026, 6, 30), "BANK", 750.0, 750.0, None, None, None),
            ("cartao", date(2026, 6, 30), "CREDIT", None, None, 90.0, 1000.0, 910.0),
        ], schema=_SNAP, orient="row"),
        "fact_fatura_mes": pl.DataFrame([("cartao", 202606, "fatura-06", 90.0, 0.0, 90.0, True)],
                                        schema=_FATURA, orient="row"),
        "fact_investment_position": pl.DataFrame([("cdb", date(2026, 6, 30), 200.0, 202.0, 2.0, "pessoa-ana")],
                                                 schema=_POS, orient="row"),
        "dim_investment": pl.DataFrame(
            [("cdb", "inv-1", "CDB Fictício", "FIXED_INCOME", "CDB", None, "Banco Fictício", None, "pessoa-ana")],
            schema=_HOLD, orient="row"),
    }
    _semear(tmp_path, tabelas, {"banco": "pessoa-ana", "cartao": "pessoa-ana"})


def test_o_report_conta_o_saldo_calculado_da_conferencia_gravada(tmp_path):
    """df-27rx1, a task inteira: a conferência gravada em Delta diz que o saldo de 750 da conta é contraditório e
    calcula 0; o report_liquidity da dona conta 0 e marca o mês corrigido."""
    _curated(tmp_path)
    linha = {c: None for c in SEM_CONFERENCIA.columns} | {
        "account_uuid": "banco", "pessoa": "pessoa-ana", "coletado_em": date(2026, 6, 30), "saldo_ate": 750.0,
        "saldo_contraditorio": True, "saldo_calculado": 0.0}
    seed(tmp_path, "curated", "conferencia_saldo", pl.DataFrame([linha], schema=SEM_CONFERENCIA.schema))
    run_script("report", "classify", _ARGV, tmp_path)
    run_script("report", "report_curated", _ARGV, tmp_path)
    liq = read(tmp_path, "curated", "report_liquidity").filter(pl.col("anomes_key") == 202606)
    assert liq.select("pessoa", "caixa_saldo", "caixa_corrigido", "caixa_nao_fecha").rows() == [("pessoa-ana", 0.0, True, False)]


def test_o_report_avisa_o_saldo_que_nao_fecha_da_conferencia_gravada(tmp_path):
    """df-19vnu, a task inteira: o intervalo do saldo de 750 está em aberto; o report_liquidity da dona conta os 750
    do banco e marca o mês caixa_nao_fecha."""
    _curated(tmp_path)
    linha = {c: None for c in SEM_CONFERENCIA.columns} | {
        "account_uuid": "banco", "pessoa": "pessoa-ana", "coletado_em": date(2026, 6, 30), "saldo_ate": 750.0,
        "saldo_contraditorio": False, "saldo_calculado": 750.0, "estado": "em_aberto"}
    seed(tmp_path, "curated", "conferencia_saldo", pl.DataFrame([linha], schema=SEM_CONFERENCIA.schema))
    run_script("report", "classify", _ARGV, tmp_path)
    run_script("report", "report_curated", _ARGV, tmp_path)
    liq = read(tmp_path, "curated", "report_liquidity").filter(pl.col("anomes_key") == 202606)
    assert liq.select("pessoa", "caixa_saldo", "caixa_corrigido", "caixa_nao_fecha").rows() == [("pessoa-ana", 750.0, False, True)]


def test_o_report_grava_as_tabelas_do_resumo_sobre_um_curated_inventado(tmp_path, capsys):
    _curated(tmp_path)
    run_script("report", "classify", _ARGV, tmp_path)
    capsys.readouterr()

    run_script("report", "report_curated", _ARGV, tmp_path)

    classificada = read(tmp_path, "curated", "fact_transaction_classified")
    saude = read(tmp_path, "curated", "report_saude")
    assert saude.drop("pessoa").equals(saude_por_mes(classificada))
    assert saude["pessoa"].to_list() == ["pessoa-ana"]
    parcelas = read(tmp_path, "curated", "report_parcelas")
    assert parcelas.select("pagas", "restam", "pessoa").rows() == [("1/3", 2, "pessoa-ana")]
    assert read(tmp_path, "curated", "report_fatura_itens")["valor"].to_list() == [90.0]
    junho = read(tmp_path, "curated", "report_investimentos").filter(pl.col("anomes_key") == 202606)
    assert junho["posicao"].to_list() == [202.0]
    assert read(tmp_path, "curated", "report_investimentos_holdings").to_dicts() == [
        {"holding_uuid": "cdb", "name": "CDB Fictício", "institution": "Banco Fictício", "subtype": "CDB",
         "due_date": None, "snapshot_date": date(2026, 6, 30), "current_value": 202.0, "conta_no_investido": True,
         "pessoa": "pessoa-ana"}]
    saida = capsys.readouterr().out
    assert all(f"{t}: " in saida for t in _SAIDAS)
    assert saida.strip().endswith("último mês: 202606")


# Três donos de conta: duas pessoas e ninguém (None). Cada um tem um banco e um cartão e um investimento.
_DONOS = ["pessoa-ana", "pessoa-bia", None]
_NOME = {"pessoa-ana": "ana", "pessoa-bia": "bia", None: "solto"}
# Por dono: (entrada, padaria, aplicação, parcela do cartão, saldo do banco, posição do investimento).
_VALORES = {"ana": (1000.0, -50.0, -200.0, -90.0, 750.0, 202.0),
            "bia": (2000.0, -70.0, -100.0, -60.0, 1830.0, 101.0),
            "solto": (300.0, -20.0, -30.0, -30.0, 250.0, 31.0)}


def _tabelas_de_tres_donos():
    """Dois meses (maio e junho de 2026) de cada dono, com valores diferentes, para uma soma trocada de dono
    aparecer. Os investimentos levam o dono da conta: o do solto, nenhum."""
    lancamentos, saldos, faturas, posicoes, investimentos = [], [], [], [], []
    for dono in _DONOS:
        nome = _NOME[dono]
        entrada, padaria, aplicacao, parcela, saldo, posicao = _VALORES[nome]
        banco, cartao = f"banco-{nome}", f"cartao-{nome}"
        for mes, dia in ((5, date(2026, 5, 10)), (6, date(2026, 6, 10))):
            lancamentos += [
                _lanc(f"{nome}-{mes}-1", banco, "CREDIT", "empresa inventada", entrada, date=dia),
                _lanc(f"{nome}-{mes}-2", banco, "DEBIT", "padaria inventada", padaria * mes, date=dia,
                      category="Groceries"),
                _lanc(f"{nome}-{mes}-3", banco, "DEBIT", "aplicacao inventada", aplicacao, date=dia,
                      etl_tag="investment", operation_type="APLIC_FINANCEIRA"),
                _lanc(f"{nome}-{mes}-4", cartao, "DEBIT", f"loja {nome} 0{mes - 4}/03", parcela, date=dia,
                      cc_bill_id=f"fatura-{nome}-{mes}", cc_installment_number=mes - 4, cc_total_installments=3,
                      cc_purchase_date=date(2026, 5, 10)),
            ]
            fim = date(2026, mes, 31 if mes == 5 else 30)
            saldos += [(banco, fim, "BANK", saldo * mes, saldo * mes - 10, None, None, None),
                       (cartao, fim, "CREDIT", None, None, -parcela * mes, 1000.0, 1000.0 + parcela * mes)]
            pendente = -parcela if mes == 6 else 0.0
            faturas.append((cartao, 202600 + mes, f"fatura-{nome}-{mes}", -parcela, -parcela - pendente, pendente,
                            mes == 6))
            posicoes.append((f"cdb-{nome}", fim, posicao - 2, posicao + mes, 2.0 + mes, dono))
        investimentos.append((f"cdb-{nome}", f"inv-{nome}", f"CDB {nome}", "FIXED_INCOME", "CDB", None,
                              "Banco Fictício", None, dono))
    return {
        "fact_transaction": pl.DataFrame(lancamentos, schema=_FACT),
        "fact_balance_snapshot": pl.DataFrame(saldos, schema=_SNAP, orient="row"),
        "fact_fatura_mes": pl.DataFrame(faturas, schema=_FATURA, orient="row"),
        "fact_investment_position": pl.DataFrame(posicoes, schema=_POS, orient="row"),
        "dim_investment": pl.DataFrame(investimentos, schema=_HOLD, orient="row"),
    }


def _donos_das_contas(donos_de=lambda dono: dono):
    return {f"{tipo}-{_NOME[dono]}": donos_de(dono) for dono in _DONOS for tipo in ("banco", "cartao")}


def _antes(tabelas, classificada):
    """O report de antes das pessoas: as mesmas funções sobre as tabelas inteiras (report_curated.py até
    df-8x0m.23.6.8.5)."""
    fact, snap, fatura = tabelas["fact_transaction"], tabelas["fact_balance_snapshot"], tabelas["fact_fatura_mes"]
    conferencia = tabelas.get("conferencia_saldo", SEM_CONFERENCIA).drop("pessoa")
    cartao = cartao_per_month(snap, fatura, fact)
    corrigidas = classificada.filter(pl.col("corrigida")).select("id", "subcategoria")
    invest = investimentos_per_month(fact, tabelas["fact_investment_position"], corrigidas, tabelas["dim_investment"])
    mes = ultimo_mes(cartao)
    return {
        "report_saude": saude_por_mes(classificada),
        "report_saude_categoria": saude_por_categoria(classificada),
        "report_parcelas": parcelas_ativas(fact, classificada, fatura, mes),
        "report_fatura_itens": itens_proxima_fatura(classificada, fatura, mes),
        "report_liquidity": extend_liquidity_v3(liquidity_per_month(snap, fact, conferencia), cartao, invest),
        "report_cartao": cartao,
        "report_investimentos": invest,
    }


def _rodar(tmp_path, tabelas, donos):
    _semear(tmp_path, tabelas, donos)
    run_script("report", "classify", _ARGV, tmp_path)
    run_script("report", "report_curated", _ARGV, tmp_path)
    classificada = read(tmp_path, "curated", "fact_transaction_classified")
    return classificada, {t: read(tmp_path, "curated", t) for t in [*_CHAVE, *_LISTAS]}


def test_com_um_dono_so_cada_report_e_o_de_antes_mais_a_coluna_pessoa(tmp_path):
    """A prod tem um dono só: depois do refazer e da diária, cada número tem de sair igual ao de antes,
    só com a coluna nova, a mesma em toda linha."""
    tabelas = _tabelas_de_tres_donos()
    tabelas["fact_investment_position"] = tabelas["fact_investment_position"].with_columns(
        pl.lit("pessoa-ana").alias("pessoa"))
    tabelas["dim_investment"] = tabelas["dim_investment"].with_columns(pl.lit("pessoa-ana").alias("pessoa"))
    classificada, depois = _rodar(tmp_path, tabelas, _donos_das_contas(lambda _: "pessoa-ana"))

    antes = _antes(tabelas, classificada)
    for tabela, df in depois.items():
        assert df["pessoa"].unique().to_list() == ["pessoa-ana"], tabela
        assert df.drop("pessoa").equals(antes[tabela]), tabela
        assert df.height, tabela


def test_com_duas_pessoas_cada_report_tem_uma_linha_por_mes_e_pessoa_e_a_soma_e_a_de_antes(tmp_path):
    tabelas = _tabelas_de_tres_donos()
    classificada, depois = _rodar(tmp_path, tabelas, _donos_das_contas())

    antes = _antes(tabelas, classificada)
    for tabela, chave in _CHAVE.items():
        df = depois[tabela]
        assert df.select(*chave, "pessoa").is_duplicated().sum() == 0, tabela
        assert set(df["pessoa"].unique().to_list()) == set(_DONOS), tabela
        numeros = [c for c, tipo in df.schema.items() if tipo == pl.Float64]
        somado = df.group_by(chave).agg(pl.col(numeros).sum()).sort(chave)
        assert_frame_equal(somado, antes[tabela].select(*chave, *numeros).sort(chave), check_dtypes=False)
    for tabela in _LISTAS:
        df = depois[tabela]
        assert set(df["pessoa"].unique().to_list()) == set(_DONOS), tabela
        assert df.drop("pessoa").sort(pl.all()).equals(antes[tabela].sort(pl.all())), tabela


@pytest.mark.parametrize("dono", _DONOS)
def test_o_bloco_de_cada_dono_e_o_report_das_contas_dele_e_nada_de_outro(tmp_path, dono):
    """O bloco de uma pessoa é o report de antes feito só com as contas e os investimentos dela; as linhas da
    conta sem dono (pessoa nula) não entram na soma de pessoa nenhuma: são um bloco só delas."""
    tabelas = _tabelas_de_tres_donos()
    donos = _donos_das_contas()
    classificada, depois = _rodar(tmp_path, tabelas, donos)

    contas = [conta for conta, de_quem in donos.items() if de_quem == dono]
    so_dele = {
        "fact_transaction": tabelas["fact_transaction"].filter(pl.col("account_uuid").is_in(contas)),
        "fact_balance_snapshot": tabelas["fact_balance_snapshot"].filter(pl.col("account_uuid").is_in(contas)),
        "fact_fatura_mes": tabelas["fact_fatura_mes"].filter(pl.col("account_uuid").is_in(contas)),
        "fact_investment_position": tabelas["fact_investment_position"].filter(pl.col("pessoa").eq_missing(dono)),
        "dim_investment": tabelas["dim_investment"].filter(pl.col("pessoa").eq_missing(dono)),
    }
    antes = _antes(so_dele, classificada.filter(pl.col("pessoa").eq_missing(dono)))
    for tabela, df in depois.items():
        bloco = df.filter(pl.col("pessoa").eq_missing(dono))
        assert bloco.height, tabela
        assert_frame_equal(bloco.drop("pessoa"), antes[tabela], check_exact=False)


def test_a_entrada_da_conta_sem_dono_fica_fora_das_pessoas(tmp_path):
    _, depois = _rodar(tmp_path, _tabelas_de_tres_donos(), _donos_das_contas())

    entradas = dict(depois["report_saude"].filter(pl.col("anomes_key") == 202606).select("pessoa", "entradas").rows())
    assert entradas == {"pessoa-ana": 1000.0, "pessoa-bia": 2000.0, None: 300.0}


def test_pessoa_sem_investimento_tem_posicao_zero_e_patrimonio_de_caixa_menos_cartao(tmp_path):
    """Só a ana tem investimento: a posição da bia é conhecida, zero, e o patrimônio dela é caixa menos cartão
    em todo mês, em vez de nulo (df-8x0m.23.6.8.28)."""
    tabelas = _tabelas_de_tres_donos()
    for t in ("fact_investment_position", "dim_investment"):
        tabelas[t] = tabelas[t].filter(pl.col("pessoa") == "pessoa-ana")
    _, depois = _rodar(tmp_path, tabelas, _donos_das_contas())

    liquidez = depois["report_liquidity"]
    bia = liquidez.filter(pl.col("pessoa") == "pessoa-bia")
    assert bia["investimentos_posicao"].to_list() == [0.0, 0.0]
    assert bia["patrimonio"].to_list() == (bia["caixa_saldo"] - bia["card_outstanding"]).to_list()
    assert liquidez.filter(pl.col("pessoa") == "pessoa-ana")["investimentos_posicao"].to_list() == [207.0, 208.0]
    invest_bia = depois["report_investimentos"].filter(pl.col("pessoa") == "pessoa-bia")
    assert invest_bia["posicao"].to_list() == [0.0, 0.0]
