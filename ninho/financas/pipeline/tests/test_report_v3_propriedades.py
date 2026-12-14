"""Propriedade de investimentos_per_month (df-xkhx.4): só o fluxo estrutural conta, e a posição do mês é
o último snapshot de cada aplicação.

Fica fora dos alvos de mutação do testloop.toml (df-2edm), como test_classificacao_propriedades.py.
"""
from datetime import date

from hypothesis import given, settings
from hypothesis import strategies as st

import polars as pl
from ninho.financas.relatorio.report_lib import investimentos_per_month, investimentos_por_holding
from tests.test_report_v3 import _dim, _inv_fact, _positions

# Valores inteiros: as somas em float saem exatas em qualquer ordem.
_dias = st.dates(date(2026, 5, 1), date(2026, 7, 31))
_fluxos = st.lists(st.tuples(
    _dias, st.just("BANK"), st.integers(-1000, 1000).map(float), st.sampled_from(["investment", None, "outra"]),
    st.sampled_from([True, True, False, None]),
    st.sampled_from(["APLIC_FINANCEIRA", "RESGATE_APLIC_FINANCEIRA", "RENDIMENTO_APLIC_FINANCEIRA", "OUTROS", None]),
), max_size=12)
_valor = st.none() | st.integers(0, 1000).map(float)
_snapshots = st.dictionaries(st.tuples(st.sampled_from(["h1", "h2", "h3"]), _dias),
                             st.tuples(_valor, st.none() | st.integers(-100, 100).map(float)), max_size=10)


def _anomes(d):
    return d.year * 100 + d.month


@settings(max_examples=150, deadline=None)
@given(fluxos=_fluxos, snapshots=_snapshots)
def test_propriedade_investimentos_fluxo_estrutural_e_posicao_do_ultimo_snapshot(fluxos, snapshots):
    pos = _positions([(h, d, 0.0, valor, retorno) for (h, d), (valor, retorno) in snapshots.items()])
    out = investimentos_per_month(_inv_fact(fluxos), pos)
    # Só a linha de investimento que passou pela conta conta; as outras não mudam nada.
    estruturais = [f for f in fluxos if f[3] == "investment" and f[4]]
    assert investimentos_per_month(_inv_fact(estruturais), pos).equals(out)
    assert out["anomes_key"].to_list() == sorted({_anomes(f[0]) for f in estruturais}
                                                 | {_anomes(d) for _, d in snapshots})
    for r in out.iter_rows(named=True):
        do_mes = [f for f in estruturais if _anomes(f[0]) == r["anomes_key"]]
        assert r["aplicado"] == -sum(f[2] for f in do_mes if f[2] < 0)
        assert r["resgatado"] == sum(f[2] for f in do_mes if f[2] > 0 and f[5] != "RENDIMENTO_APLIC_FINANCEIRA")
        assert r["rendimento_conta"] == sum(
            f[2] for f in do_mes if f[2] > 0 and f[5] == "RENDIMENTO_APLIC_FINANCEIRA")
        assert r["liquido"] == r["aplicado"] - r["resgatado"]
        # Posição: o último snapshot de cada aplicação no mês; mês sem snapshot fica nulo, sem carregar o anterior;
        # sem snapshot nenhum não há aplicação, e a posição é zero (df-8x0m.23.6.8.28).
        ultimo = {}
        for (h, d), (valor, retorno) in sorted(snapshots.items()):
            if _anomes(d) == r["anomes_key"]:
                ultimo[h] = (valor or 0.0, retorno or 0.0)
        if not ultimo:
            vazio = (0.0, 0.0, 0.0) if not snapshots else (None, None, None)
            assert (r["posicao"], r["principal"], r["rentabilidade"]) == vazio
            continue
        assert r["posicao"] == sum(valor for valor, _ in ultimo.values())
        assert r["rentabilidade"] == sum(retorno for _, retorno in ultimo.values())
        assert r["posicao"] == r["principal"] + r["rentabilidade"]


# df-jppv.4: a lista da tela Investimentos e o Investido são um número só.
_DIAS = st.dates(date(2026, 6, 1), date(2026, 11, 30))
_VALOR = st.floats(0, 50_000, allow_nan=False).map(lambda v: round(v, 2))
_NOMES = ["a", "b", "c", "d"]


@settings(max_examples=200, deadline=None)
@given(
    snapshots=st.lists(st.tuples(st.sampled_from(_NOMES), _DIAS, _VALOR), max_size=20,
                       unique_by=lambda s: (s[0], s[1])),
    vencimentos=st.fixed_dictionaries({n: st.none() | _DIAS for n in _NOMES}),
    creditos=st.lists(st.tuples(_DIAS, _VALOR), max_size=4),
    resgatados=st.lists(st.sampled_from(_NOMES), max_size=2, unique=True),
)
def test_the_holdings_that_count_add_up_to_the_investido_of_the_last_month(snapshots, vencimentos, creditos,
                                                                           resgatados):
    """Whatever arrives, matures and is redeemed: the screen's list and the Investido are one number."""
    pos = _positions([(h, dia, valor, valor, 0.0) for h, dia, valor in snapshots])
    # um crédito no dia do vencimento, maior que qualquer posição: prova o resgate daquele holding
    creditos = creditos + [(vencimentos[h], 60_000.0) for h in resgatados if vencimentos[h]]
    fact = _inv_fact([(dia, "BANK", valor, "investment", True, "OUTROS") for dia, valor in creditos])
    dim = _dim(list(vencimentos.items()))

    out = investimentos_por_holding(fact, pos, dim)
    por_mes = investimentos_per_month(fact, pos, holdings=dim.select("holding_uuid", "due_date"))

    assert out["holding_uuid"].to_list() == sorted(_NOMES)
    soma = out.filter(pl.col("conta_no_investido"))["current_value"].sum()
    com_posicao = por_mes.filter(pl.col("posicao").is_not_null())
    investido = com_posicao.sort("anomes_key")["posicao"][-1] if com_posicao.height else 0.0
    assert abs(soma - investido) < 0.005

