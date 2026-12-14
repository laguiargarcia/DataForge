"""Roteamento E3/E3a (df-cns etapa 1, Task 2) — casos à mão para cada passo e borda (spec §3.1);
correções por transação e efeito de uma regra (df-cns.8.1)."""
from datetime import date

import polars as pl
import pytest

from ninho.financas.regras.classificacao import (TIPOS_ENTRADA, TIPOS_SAIDA, classificar, efeito_da_regra, eh_aplicacao_automatica,
                                                 no_vivo)

DIC = pl.DataFrame(
    [("Groceries", "Alimentação", "Essencial"),
     ("Contas", "Contas", "Essencial"),
     ("Salario", "Salário", "Salário"),
     ("Pagamento cartão", "Pagamento cartão", "Pagamento cartão"),
     ("Estranho", "Estranho", "Outro"),
     ("SemTipo", "", "")],
    schema={"subcategoria": pl.String, "categoria": pl.String, "Tipo": pl.String}, orient="row",
)

_FACT_SCHEMA = {
    "id": pl.String, "date": pl.Date, "account_type": pl.String, "txn_type": pl.String,
    "description_normalized": pl.String, "category": pl.String, "income_source_key": pl.String,
    "etl_tag": pl.String, "netting_applied": pl.Boolean, "amount_signed": pl.Float64,
    "cash_flag": pl.Boolean,
}

SAIDA = ("BANK", "DEBIT")
ENTRADA = ("BANK", "CREDIT")


def _row(id_, lado, desc="", **campos):
    """campos: category, income_source_key, etl_tag, netting_applied (padrão nulo/False)."""
    account_type, txn_type = lado
    row = {"id": id_, "date": date(2026, 6, 15), "account_type": account_type, "txn_type": txn_type,
           "description_normalized": desc, "category": None, "income_source_key": None,
           "etl_tag": None, "netting_applied": False,
           "amount_signed": 10.0 if lado == ENTRADA else -10.0, "cash_flag": True}
    row.update(campos)
    return row


def _rules(*pairs):
    return pl.DataFrame(list(pairs), schema={"padrao": pl.String, "subcategoria": pl.String}, orient="row")


def _corr(*pairs):
    return pl.DataFrame(list(pairs), schema={"transacao_id": pl.String, "subcategoria": pl.String}, orient="row")


def _route(row, rules=None, correcoes=None):
    rules = _rules() if rules is None else rules
    out = classificar(pl.DataFrame([row], schema=_FACT_SCHEMA), DIC, rules, correcoes)
    assert out.height == 1
    return tuple(out.select("subcategoria", "categoria", "Tipo", "lado").row(0))


def test_listas_de_tipo():
    assert TIPOS_SAIDA == ("Essencial", "Não Essencial", "Pagamento cartão")
    assert TIPOS_ENTRADA == ("Salário", "Família", "Reembolso", "Venda", "Rendimento", "Outras entradas")


def test_etl_tag_investimento_vence_regra():
    row = _row("1", SAIDA, "APLICACAO MERCADO", etl_tag="investment")
    assert _route(row, _rules(("MERCADO", "Groceries"))) == (
        "Investimentos", "Investimentos", "Investimentos", "neutro")


@pytest.mark.parametrize("lado", [SAIDA, ENTRADA])
def test_aplicacao_automatica_e_neutra_e_vence_regra(lado):
    # df-7twv.2: movimento conta <-> aplicação automática; nem entrada nem saída, nenhuma regra passa por cima.
    row = _row("1", lado, "APL APLIC AUT FICT", etl_tag="aplicacao_automatica")
    assert _route(row, _rules(("APLIC", "Groceries"))) == (
        "Aplicação automática", "Aplicação automática", "Aplicação automática", "neutro")


@pytest.mark.parametrize("lado", [SAIDA, ENTRADA])
def test_transferencia_e_neutra_e_vence_regra(lado):
    # df-83m8o: perna de transferência entre contas da casa; nenhuma regra passa por cima, só a correção.
    row = _row("1", lado, "PIX MERCADO FICT", etl_tag="transferencia")
    assert _route(row, _rules(("MERCADO", "Groceries"), ("PIX", "Salario"))) == (
        "Transferência", "Transferência", "Transferência", "neutro")


@pytest.mark.parametrize(("lado", "sub", "esperado"), [
    (SAIDA, "Groceries", ("Groceries", "Alimentação", "Essencial", "saida")),
    (ENTRADA, "Salario", ("Salario", "Salário", "Salário", "entrada")),
])
def test_correcao_vence_a_marca_de_transferencia(lado, sub, esperado):
    row = _row("1", lado, "PIX FICT", etl_tag="transferencia")
    assert _route(row, correcoes=_corr(("1", sub))) == esperado


def test_correcao_vence_a_marca_de_aplicacao_automatica():
    row = _row("1", SAIDA, "APL APLIC AUT FICT", etl_tag="aplicacao_automatica")
    assert _route(row, correcoes=_corr(("1", "Groceries"))) == ("Groceries", "Alimentação", "Essencial", "saida")


@pytest.mark.parametrize("descricao,casa", [
    ("APL APLIC AUT FICT", True), ("RES APLIC AUT FICT", True), ("Aplicação APL APLIC AUT FICT", True),
    ("Resgate RES APLIC AUT FICT", True), ("Entrada RES APLIC AUT FICT", True),
    ("REND PAGO APLIC AUT FICT", False), ("RESGATE COFRINHO", False), ("XAPL APLIC AUTOMOVEL", False), (None, False),
])
def test_padrao_da_aplicacao_automatica(descricao, casa):
    df = pl.DataFrame({"description": [descricao]}, schema={"description": pl.String})
    assert df.select(eh_aplicacao_automatica())["description"].to_list() == [casa]


@pytest.mark.parametrize("tag", ["card_payment_bank", "card_payment_card"])
def test_etl_tag_pagamento_cartao(tag):
    assert _route(_row("1", SAIDA, "PAGTO FATURA", etl_tag=tag)) == (
        "Pagamento cartão", "Pagamento cartão", "Pagamento cartão", "saida")


def test_o_debito_que_pagou_o_cartao_de_outra_pessoa_e_classificado_como_linha_sem_tag():
    # df-8x0m.23.6.8.19: it is an expense of the payer, routed like any untagged row.
    assert (_route(_row("1", SAIDA, "PAGTO FATURA", etl_tag="paid_anothers_card"))
            == _route(_row("1", SAIDA, "PAGTO FATURA", etl_tag=None)))
    assert _route(_row("1", SAIDA, "PAGTO FATURA", etl_tag="paid_anothers_card"))[0] != "Pagamento cartão"


def test_regra_mais_longa_vence():
    rules = _rules(("UBER", "Transporte"), ("UBER EATS", "Delivery"))
    assert _route(_row("1", SAIDA, "UBER EATS SP"), rules)[0] == "Delivery"


def test_empate_por_subcategoria_ascendente():
    rules = _rules(("ABC", "Zeta"), ("XYZ", "Alfa"))
    assert _route(_row("1", SAIDA, "ABC XYZ"), rules)[0] == "Alfa"


def test_portao_de_direcao_sem_segunda_chance():
    # A vencedora (MERCADO -> saída) é da direção errada para uma entrada: cai no padrão do lado,
    # não tenta a regra mais curta MERC (que seria de entrada).
    rules = _rules(("MERCADO", "Groceries"), ("MERC", "Salario"))
    row = _row("1", ENTRADA, "MERCADO X", income_source_key="Fulano")
    assert _route(row, rules) == ("Fulano", "Fulano", "Outras entradas", "entrada")


def test_alvo_sem_dicionario_vale_nos_dois_lados():
    rules = _rules(("VIACAO FICTICIA", "Onibus"))
    assert _route(_row("1", SAIDA, "VIACAO FICTICIA SP"), rules) == ("Onibus", "Onibus", "Não Essencial", "saida")
    assert _route(_row("2", ENTRADA, "VIACAO FICTICIA SP"), rules) == ("Onibus", "Onibus", "Outras entradas", "entrada")


def test_alvo_com_tipo_fora_das_listas_nao_se_aplica():
    row = _row("1", SAIDA, "ESTRANHO LTDA", category="Shopping")
    assert _route(row, _rules(("ESTR", "Estranho")))[0] == "Shopping"


def test_entrada_sem_chave_de_origem_usa_category():
    assert _route(_row("1", ENTRADA, "TED", category="Transfer"))[0] == "Transfer"


def test_sem_regra_e_sem_category():
    assert _route(_row("1", SAIDA, "ALGO")) == (
        "(sem categoria)", "(sem categoria)", "Não Essencial", "saida")


def test_padrao_vazio_e_ignorado():
    rules = _rules(("", "Contas"), ("   ", "Contas"))
    assert _route(_row("1", SAIDA, "QUALQUER", category="Shopping"), rules)[0] == "Shopping"


def test_padrao_e_literal():
    rules = _rules(("PIX*", "Contas"))
    assert _route(_row("1", SAIDA, "PAG PIX* LOJA"), rules)[0] == "Contas"
    assert _route(_row("2", SAIDA, "PAG PIXX LOJA", category="Shopping"), rules)[0] == "Shopping"


def test_casamento_ignora_maiusculas():
    assert _route(_row("1", SAIDA, "UBER 123"), _rules(("uber", "Transporte")))[0] == "Transporte"


def test_dicionario_com_tipo_e_categoria_vazios():
    assert _route(_row("1", SAIDA, "SEMTIPO"), _rules(("SEMT", "SemTipo"))) == (
        "SemTipo", "SemTipo", "Não Essencial", "saida")
    assert _route(_row("2", ENTRADA, "SEMTIPO"), _rules(("SEMT", "SemTipo")))[2] == "Outras entradas"


def test_regra_de_saida_com_dicionario():
    assert _route(_row("1", SAIDA, "MERCADO X"), _rules(("MERCADO", "Groceries"))) == (
        "Groceries", "Alimentação", "Essencial", "saida")


def test_descricao_nula():
    assert _route(_row("1", SAIDA, None, category="Shopping"), _rules(("X", "Contas")))[0] == "Shopping"


def test_anuladas_saem_e_anomes_key():
    fact = pl.DataFrame([_row("1", SAIDA, "A", category="Shopping"),
                         _row("2", SAIDA, "B", category="Shopping", netting_applied=True)], schema=_FACT_SCHEMA)
    out = classificar(fact, DIC, _rules())
    assert out["id"].to_list() == ["1"]
    assert out["anomes_key"].to_list() == [202606]
    assert out.schema["anomes_key"] == pl.Int32
    assert set(_FACT_SCHEMA) <= set(out.columns)


# --- correções por transação (passo 0) -------------------------------------------------------------

@pytest.mark.parametrize("tag", ["investment", "card_payment_bank", "card_payment_card"])
def test_correcao_vence_etl_tag(tag):
    row = _row("1", SAIDA, "APLICACAO", etl_tag=tag)
    assert _route(row, correcoes=_corr(("1", "Groceries"))) == ("Groceries", "Alimentação", "Essencial", "saida")


def test_correcao_vence_regra_e_padrao_do_lado():
    row = _row("1", ENTRADA, "MERCADO X", income_source_key="Fulano")
    assert _route(row, _rules(("MERCADO", "Groceries")), _corr(("1", "Salario"))) == (
        "Salario", "Salário", "Salário", "entrada")


def test_correcao_sem_dicionario_usa_o_padrao_do_lado():
    assert _route(_row("1", SAIDA, "X"), correcoes=_corr(("1", "Nova"))) == ("Nova", "Nova", "Não Essencial", "saida")


def test_correcao_para_investimentos_fica_neutra():
    assert _route(_row("1", SAIDA, "X"), correcoes=_corr(("1", "Investimentos")))[2:] == ("Investimentos", "neutro")


def test_correcao_so_na_sua_transacao_e_orfa_ignorada():
    fact = pl.DataFrame([_row("1", SAIDA, "A", category="Shopping"), _row("2", SAIDA, "B", category="Shopping")],
                        schema=_FACT_SCHEMA)
    out = classificar(fact, DIC, _rules(), _corr(("2", "Contas"), ("sumiu", "Groceries")))
    assert out.select("id", "subcategoria", "corrigida").rows() == [("1", "Shopping", False), ("2", "Contas", True)]


def test_correcao_de_linha_anulada_nao_traz_a_linha_de_volta():
    fact = pl.DataFrame([_row("1", SAIDA, "A", netting_applied=True)], schema=_FACT_SCHEMA)
    assert classificar(fact, DIC, _rules(), _corr(("1", "Contas"))).height == 0


def test_sem_correcoes_ninguem_corrigido():
    out = classificar(pl.DataFrame([_row("1", SAIDA, "A")], schema=_FACT_SCHEMA), DIC, _rules())
    assert out["corrigida"].to_list() == [False]


# --- efeito_da_regra ------------------------------------------------------------------------------

def _fact(*rows):
    return pl.DataFrame(list(rows), schema=_FACT_SCHEMA)


def test_efeito_regra_mais_longa_tira_a_vitoria():
    fact = _fact(_row("1", SAIDA, "UBER EATS"), _row("2", SAIDA, "UBER X"), _row("3", SAIDA, "TAXI"))
    rules = _rules(("UBER", "Contas"), ("UBER EATS", "Groceries"))
    assert efeito_da_regra(fact, DIC, rules, "UBER") == {"casa": 2, "vence": 1, "barradas": 0}
    assert efeito_da_regra(fact, DIC, rules, "uber eats") == {"casa": 1, "vence": 1, "barradas": 0}


def test_efeito_conta_as_barradas_pela_direcao():
    fact = _fact(_row("1", ENTRADA, "MERCADO REEMBOLSO"), _row("2", SAIDA, "MERCADO X"))
    assert efeito_da_regra(fact, DIC, _rules(("MERCADO", "Groceries")), "MERCADO") == {
        "casa": 2, "vence": 2, "barradas": 1}


def test_efeito_nao_conta_etl_tag_nem_correcao_nem_anulada():
    fact = _fact(_row("1", SAIDA, "MERCADO", etl_tag="investment"), _row("2", SAIDA, "MERCADO"),
                 _row("3", SAIDA, "MERCADO"), _row("4", SAIDA, "MERCADO", netting_applied=True))
    efeito = efeito_da_regra(fact, DIC, _rules(("MERCADO", "Groceries")), "MERCADO", _corr(("2", "Contas")))
    assert efeito == {"casa": 3, "vence": 1, "barradas": 0}


def test_efeito_de_padrao_que_nao_casa():
    assert efeito_da_regra(_fact(_row("1", SAIDA, "A")), DIC, _rules(("ZZZ", "Contas")), "ZZZ") == {
        "casa": 0, "vence": 0, "barradas": 0}


# --- no_vivo: a correção segue o grupo do lançamento (df-5exw.6) ----------------------------------------

def _vivo_do_id(*linhas):
    return pl.DataFrame(list(linhas), schema={"id": pl.String, "vivo": pl.String, "primeira_coleta": pl.String},
                        orient="row")


def _no_vivo(correcoes, *grupos):
    return dict(no_vivo(_corr(*correcoes), _vivo_do_id(*grupos)).iter_rows())


def test_no_vivo_leva_a_correcao_ao_vivo_e_um_id_fora_do_mapa_fica_com_a_sua():
    tabela = pl.DataFrame({"transacao_id": ["pendente", "fora"], "subcategoria": ["Contas", "Groceries"],
                           "outra": [1, 2]})
    out = no_vivo(tabela, _vivo_do_id(("pendente", "lancado", "2026-06-01")))
    assert out.columns == ["transacao_id", "subcategoria", "outra"]
    assert sorted(out.rows()) == [("fora", "Groceries", 2), ("lancado", "Contas", 1)]


def test_no_vivo_a_correcao_do_proprio_vivo_vence_a_de_coleta_mais_nova():
    assert _no_vivo([("velho", "Contas"), ("v", "Groceries")], ("velho", "v", "2026-06-30")) == {"v": "Groceries"}
    assert _no_vivo([("v", "Groceries"), ("velho", "Contas")], ("velho", "v", "2026-06-30")) == {"v": "Groceries"}


def test_no_vivo_sem_a_do_vivo_vence_a_primeira_coleta_mais_nova_e_a_nula_perde():
    grupos = [("a", "v", "2026-06-01T10:00:00Z"), ("b", "v", "2026-06-01"), ("c", "v", None)]
    assert _no_vivo([("b", "Contas"), ("a", "Groceries"), ("c", "Salario")], *grupos) == {"v": "Groceries"}
    assert _no_vivo([("c", "Salario"), ("b", "Contas")], *grupos) == {"v": "Contas"}


def test_no_vivo_empate_de_coleta_vence_o_maior_id():
    grupos = [("a", "v", "2026-06-02"), ("b", "v", "2026-06-02")]
    assert _no_vivo([("b", "Contas"), ("a", "Groceries")], *grupos) == {"v": "Contas"}
    assert _no_vivo([("a", "Groceries"), ("b", "Contas")], *grupos) == {"v": "Contas"}
