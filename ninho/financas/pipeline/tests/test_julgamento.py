"""julgar() e gemeos() (df-5exw.2): o juízo de cada id do Pluggy em vivos e saídas, com grupos de identidade
(gêmeos de conta recriada, substituição do pendente) e pendente vencido.

A função pura é ninho/financas/conferencias/julgamento.py. Dados falsos: nenhum id, nome ou valor vem do dado real.
"""
from datetime import UTC, date, datetime, timedelta

import polars as pl
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ninho.financas.conferencias.julgamento import GEMEO_DE_CONTA, PENDENTE_VENCIDO, SUBSTITUIDO, gemeos, julgar

CONTA, VELHA, MAIS_VELHA = "conta-nova", "conta-velha", "conta-mais-velha"
INICIO = date(2026, 1, 1)
_SCHEMA = {"id": pl.Utf8, "accountId": pl.Utf8, "original_account": pl.Utf8, "date": pl.Date,
           "instante": pl.Datetime("us", "UTC"), "amount": pl.Float64, "description": pl.Utf8, "status": pl.Utf8,
           "ingested_at": pl.Utf8}


def _vem(id_, coletas, dia, status="POSTED", **campos):
    # As linhas de um id que veio nas coletas dadas (cada coleta é o dia, contado de INICIO, às 09:00 UTC);
    # `campos` troca amount ou original_account.
    d = INICIO + timedelta(days=dia)
    return [{"id": id_, "accountId": CONTA, "original_account": CONTA, "date": d,
             "instante": datetime(d.year, d.month, d.day, 15, tzinfo=UTC), "amount": -10.0,
             "description": "Compra", "status": status, "ingested_at": f"{INICIO + timedelta(days=c)}T09:00:00Z"}
            | campos for c in coletas]


def _fundo(coletas):
    # Um lançado que vem em toda coleta: dá à conta as suas coletas.
    return _vem("fundo", coletas, 0, amount=-999.0)


def _julgar(linhas):
    versoes = pl.DataFrame(linhas, schema=_SCHEMA)
    return julgar(versoes, versoes["ingested_at"].max())


def _saidas(linhas):
    return {r["id"]: (r["saida"], r["vale_como"]) for r in _julgar(linhas)[1].iter_rows(named=True)}


def test_o_lancado_que_aparece_depois_que_o_pendente_parou_o_substitui():
    linhas = _fundo(range(4)) + _vem("p", [0, 1], 0, "PENDING") + _vem("l", [2, 3], 2)
    vivos = _julgar(linhas)[0]
    assert _saidas(linhas) == {"p": (SUBSTITUIDO, "l")}
    assert vivos["id"].to_list() == ["fundo", "l"]
    assert vivos.filter(pl.col("id") == "l")["primeira_coleta"].to_list() == ["2026-01-03T09:00:00Z"]


@pytest.mark.parametrize(("dia_l", "substitui"), [(-1, True), (8, True), (-2, False), (9, False)])
def test_a_substituicao_so_vale_com_o_lancado_entre_um_dia_antes_e_oito_depois(dia_l, substitui):
    linhas = _fundo(range(4)) + _vem("p", [0, 1], 10, "PENDING") + _vem("l", [2, 3], 10 + dia_l)
    assert _saidas(linhas) == ({"p": (SUBSTITUIDO, "l")} if substitui else {})


def test_o_dia_da_janela_e_o_do_fuso_do_banco():
    # 01:00 UTC de 10/01 é 09/01 no banco: dois dias antes do pendente de 11/01, fora da janela (em UTC seria um).
    linhas = _fundo(range(4)) + _vem("p", [0, 1], 10, "PENDING") + _vem("l", [2, 3], 9)
    linhas[-1]["instante"] = linhas[-2]["instante"] = datetime(2026, 1, 10, 1, tzinfo=UTC)
    assert _saidas(linhas) == {}


@pytest.mark.parametrize("linhas", [
    _vem("p", [0, 1], 0, "PENDING") + _vem("l1", [2, 3], 1) + _vem("l2", [2, 3], 2),
    _vem("p1", [0, 1], 0, "PENDING") + _vem("p2", [0, 1], 1, "PENDING") + _vem("l", [2, 3], 2),
], ids=["dois_lancados", "dois_pendentes"])
def test_o_ambiguo_nao_casa_e_conta_ate_vencer(linhas):
    vivos, saidas = _julgar(_fundo(range(4)) + linhas)
    assert saidas.is_empty()
    assert len(vivos) == 4


def test_o_pendente_recriado_com_id_novo_substitui_o_que_parou():
    linhas = _fundo(range(4)) + _vem("p1", [0, 1], 0, "PENDING") + _vem("p2", [2, 3], 0, "PENDING")
    assert _saidas(linhas) == {"p1": (SUBSTITUIDO, "p2")}


def test_o_lancado_que_apareceu_antes_do_pendente_parar_nao_o_substitui():
    linhas = _fundo(range(4)) + _vem("p", [0, 1, 2], 0, "PENDING") + _vem("l", [1, 2, 3], 1)
    assert _saidas(linhas) == {}


def test_o_pendente_que_ainda_vem_nao_e_substituido():
    linhas = _fundo(range(4)) + _vem("p", [0, 1, 2, 3], 0, "PENDING") + _vem("l", [3], 1)
    assert _saidas(linhas) == {}


def test_o_gemeo_da_conta_recriada_vale_como_o_id_da_conta_atual():
    linhas = (_vem("f-velho", [0, 1], 0, amount=-999.0, original_account=VELHA) + _vem("fundo", [2, 3], 0, amount=-999.0)
              + _vem("t-velho", [0, 1], 3, original_account=VELHA) + _vem("t", [2, 3], 3)
              + _vem("so-no-velho", [0, 1], 1, amount=-5.0, original_account=VELHA))
    vivos = _julgar(linhas)[0]
    assert _saidas(linhas) == {"f-velho": (GEMEO_DE_CONTA, "fundo"), "t-velho": (GEMEO_DE_CONTA, "t")}
    assert vivos["id"].to_list() == ["fundo", "so-no-velho", "t"]


@pytest.mark.parametrize(("depois", "vence"), [
    ([5, 9], True),        # 2 coletas sem ele, 8 dias desde a última aparição (dia 1)
    ([9], False),          # 8 dias, mas 1 coleta só
    ([5, 8], False),       # 2 coletas, mas 7 dias
    ([3, 4, 5, 6, 7, 8], False),
])
def test_o_pendente_vence_com_oito_dias_e_duas_coletas_desde_a_ultima_aparicao(depois, vence):
    linhas = _fundo([0, 1, *depois]) + _vem("p", [0, 1], 0, "PENDING")
    vivos, _ = _julgar(linhas)
    assert _saidas(linhas) == ({"p": (PENDENTE_VENCIDO, None)} if vence else {})
    assert ("p" in vivos["id"].to_list()) is not vence


def test_o_grupo_cujo_vivo_vence_sai_inteiro_e_a_cadeia_termina_no_vencido():
    linhas = _fundo([0, 1, 2, 3, 6, 12]) + _vem("p1", [0, 1], 0, "PENDING") + _vem("p2", [2, 3], 0, "PENDING")
    assert _saidas(linhas) == {"p1": (SUBSTITUIDO, "p2"), "p2": (PENDENTE_VENCIDO, None)}


def test_o_vivo_do_grupo_e_o_da_conta_atual_antes_do_posted():
    linhas = (_fundo(range(4)) + _vem("t-velho", [0, 1], 3, original_account=VELHA)
              + _vem("t", [2, 3], 3, "PENDING") + _vem("f", [0, 1], 0, amount=-999.0, original_account=VELHA))
    assert _saidas(linhas)["t-velho"] == (GEMEO_DE_CONTA, "t")


def test_o_vivo_do_grupo_e_o_posted_antes_da_primeira_coleta_mais_nova():
    # Nenhum dos dois veio pela conta atual: vale o POSTED, mesmo tendo vindo antes.
    linhas = (_fundo(range(4)) + _vem("a", [0], 3, original_account=MAIS_VELHA)
              + _vem("b", [1], 3, "PENDING", original_account=VELHA))
    assert _saidas(linhas) == {"b": (GEMEO_DE_CONTA, "a")}


def test_o_vivo_do_grupo_e_o_de_primeira_coleta_mais_nova_e_no_empate_o_maior_id():
    # a e b na mesma primeira coleta (a apareceu na última de b): vale o maior id.
    linhas = _fundo(range(3)) + _vem("b", [1], 0, "PENDING") + _vem("a", [1, 2], 0, "PENDING")
    assert _saidas(linhas) == {"a": (SUBSTITUIDO, "b")}


def test_o_gemeo_empatado_na_ultima_coleta_da_conta_velha_e_o_lancado_e_nao_o_pendente():
    # A conta velha trouxe até o fim um pendente e um lançado de mesma chave; a nova traz um lançado.
    linhas = (_vem("f-velho", [0, 1], 0, amount=-999.0, original_account=VELHA) + _vem("fundo", [2, 3], 0, amount=-999.0)
              + _vem("a-pendente", [0, 1], 3, "PENDING", original_account=VELHA)
              + _vem("b-lancado", [0, 1], 3, original_account=VELHA) + _vem("novo", [2, 3], 3))
    assert dict(gemeos(pl.DataFrame(linhas, schema=_SCHEMA)).iter_rows()) == {"f-velho": "fundo", "b-lancado": "novo"}


# --- gemeos -----------------------------------------------------------------------------------------------

# Um lançamento: (geração do id de conta por que veio: 0 a atual, 1 e 2 mais velhas; dia; valor).
_TXNS = st.lists(st.tuples(st.integers(0, 2), st.integers(1, 3), st.sampled_from([-10.0, -20.0])), max_size=12)


@settings(max_examples=300, deadline=None)
@given(txns=_TXNS)
def test_os_gemeos_deixam_cada_compra_tantas_vezes_quanto_um_id_de_conta_a_mostra(txns):
    # Depois que os gêmeos saem, uma compra (dia, valor, descrição) fica tantas vezes quanto o id de conta que
    # mais a mostra, nunca menos (a repetição real fica) nem mais (nenhuma cópia sobra); uma linha do id atual
    # nunca sai; cada gêmeo vale como um id de mesma compra que não é gêmeo.
    rows = [{"id": f"t-{n:02d}", "accountId": "acc-0", "original_account": f"acc-{g}",
             "date": date(2026, 1, day), "amount": amount, "description": "Compra", "status": "POSTED",
             "ingested_at": f"2026-01-{20 - g:02d}"} for n, (g, day, amount) in enumerate(txns)]
    frame = pl.DataFrame(rows, schema={k: _SCHEMA[k] for k in ("id", "accountId", "original_account", "date",
                                                                "amount", "description", "status", "ingested_at")})
    pares = dict(gemeos(frame).iter_rows())
    compra = {r["id"]: (r["date"], r["amount"]) for r in rows}

    assert not any(r["id"] in pares for r in rows if r["original_account"] == "acc-0")
    assert all(v not in pares and compra[v] == compra[t] for t, v in pares.items())
    for purchase in set(compra.values()):
        same = [r for r in rows if (r["date"], r["amount"]) == purchase]
        most = max(sum(r["original_account"] == f"acc-{g}" for r in same) for g in range(3))
        assert sum(r["id"] not in pares for r in same) == most


# --- propriedade com oráculo --------------------------------------------------------------------------------

_COLETAS = 8   # coletas da história; depois dela vêm duas de folga, 5 e 10 dias depois
# Uma fase da compra: (status, id novo, quantas coletas). Depois de um POSTED, tudo é POSTED, com o mesmo id.
_FASE = st.tuples(st.sampled_from(["PENDING", "POSTED"]), st.booleans(), st.integers(1, 3))
# Uma compra: (coleta em que aparece, dias antes dela, valor, fases, o lançado some, dias que o lançado anda).
_COMPRA = st.tuples(st.integers(0, _COLETAS - 1), st.integers(0, 2), st.sampled_from([-10.0, -20.0]),
                    st.lists(_FASE, min_size=1, max_size=3), st.booleans(), st.integers(0, 3))


def _historia(compras, gaps, recriada_em):
    # As linhas do raw e, por compra, os ids dela e se ela é real (chegou a POSTED).
    dias = [sum(gaps[:i]) for i in range(_COLETAS)]
    dias += [dias[-1] + 5, dias[-1] + 10]
    linhas, ids, real = [], {}, {}
    for n, (inicio, antes, valor, fases, some, anda) in enumerate([(0, 0, -999.0, [("POSTED", False, 99)], False, 0),
                                                                   *compras]):
        passos, k, lancado, c = [], 0, False, inicio
        for i, (status, novo, dur) in enumerate(fases):
            k += i > 0 and novo and not lancado   # só o pendente volta com id novo
            lancado = lancado or status == "POSTED"
            for _ in range(dur):
                if c < _COLETAS:
                    passos.append((c, f"c{n}-{k}", "POSTED" if lancado else "PENDING"))
                    c += 1
        real[n] = lancado and passos[-1][2] == "POSTED"
        if real[n] and not some:
            passos += [(x, passos[-1][1], "POSTED") for x in range(c, len(dias))]
        for c, id_, status in passos:
            velha = recriada_em is not None and c < recriada_em
            nome = id_ if recriada_em is None or velha else f"{id_}r"
            linhas += _vem(nome, [dias[c]], dias[inicio] - antes + (anda if status == "POSTED" else 0), status,
                           amount=valor, original_account=VELHA if velha else CONTA, description=f"Compra {n}")
            ids.setdefault(n, set()).add(nome)
    return linhas, ids, real


@settings(max_examples=400, deadline=None)
@given(compras=st.lists(_COMPRA, max_size=6), gaps=st.lists(st.integers(1, 3), min_size=_COLETAS, max_size=_COLETAS),
       recriada_em=st.one_of(st.none(), st.integers(1, _COLETAS - 1)))
def test_cada_compra_real_conta_uma_vez_ou_esta_na_fila(compras, gaps, recriada_em):
    # Histórias por compra: aparece (pendente ou lançada), vira lançado com id novo ou o mesmo, é recriada como
    # pendente, a conta é recriada, o lançado some, o pendente nunca liquida. Cada compra tem a sua descrição:
    # duas compras iguais no mesmo dia são intercambiáveis, e a contagem delas é a propriedade dos gêmeos acima.
    # Depois de duas coletas de folga,
    # cada compra real conta uma vez entre os vivos, ou a cadeia de um id dela termina na fila (vencido); a que
    # nunca liquidou não conta; e toda cadeia vale_como termina num vivo ou numa saída com vale_como nulo.
    linhas, ids, real = _historia(compras, gaps, recriada_em)
    vivos, saidas = _julgar(linhas)
    vivo = set(vivos["id"])
    saida = {r["id"]: (r["saida"], r["vale_como"]) for r in saidas.iter_rows(named=True)}
    assert not vivo & set(saida)
    assert vivo | set(saida) == {r["id"] for r in linhas}

    def fim(id_):
        for _ in range(len(saida) + 1):
            if id_ in vivo or saida[id_][1] is None:
                return id_
            id_ = saida[id_][1]
        raise AssertionError(f"ciclo em vale_como a partir de {id_}")

    fins = {i: fim(i) for i in saida}
    assert all(f in vivo or saida[f][1] is None for f in fins.values())
    for n, dela in ids.items():
        contados = len(dela & vivo)
        if real[n]:
            na_fila = any(saida.get(fins.get(i), (None,))[0] == PENDENTE_VENCIDO for i in dela)
            assert contados == 1 or (contados == 0 and na_fila), (n, sorted(dela), saida)
        else:
            assert contados == 0, (n, sorted(dela), saida)
