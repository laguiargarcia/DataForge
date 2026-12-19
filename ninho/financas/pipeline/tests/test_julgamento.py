"""julgar() e gemeos() (df-5exw.2, df-5exw.10): o juízo de cada id do Pluggy em vivos e saídas, com grupos de
identidade (gêmeos de conta recriada, substituição do pendente, "são o mesmo" da pessoa), as decisões de existência
da pessoa ("não é real", "é real") e pendente vencido.

A função pura é ninho/financas/conferencias/julgamento.py. Dados falsos: nenhum id, nome ou valor vem do dado real.
"""
from datetime import UTC, date, datetime, timedelta

import polars as pl
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ninho.financas.conferencias.julgamento import (CONFLITO_DECISAO, COPIA_NA_FATURA, GEMEO_DE_CONTA, MESMO_QUE,
                                                    PENDENTE_VENCIDO, SUBSTITUIDO, gemeos, julgar)
from ninho.financas.regras.edicao import E_REAL, NAO_E_REAL, SAO_O_MESMO, SCHEMA_DECISOES

CONTA, VELHA, MAIS_VELHA = "conta-nova", "conta-velha", "conta-mais-velha"
INICIO = date(2026, 1, 1)
_SCHEMA = {"id": pl.Utf8, "accountId": pl.Utf8, "original_account": pl.Utf8, "date": pl.Date,
           "instante": pl.Datetime("us", "UTC"), "amount": pl.Float64, "description": pl.Utf8, "status": pl.Utf8,
           "ingested_at": pl.Utf8}


def _coleta(dia):
    # A coleta do dia (contado de INICIO) às 09:00 UTC.
    return f"{INICIO + timedelta(days=dia)}T09:00:00Z"


def _antiga(dia):
    # Uma coleta do raw antigo: só o dia, todas as rodadas do dia juntas.
    return str(INICIO + timedelta(days=dia))


def _vem(id_, coletas, dia, status="POSTED", **campos):
    # As linhas de um id que veio nas coletas dadas (um dia, contado de INICIO, é a coleta dele às 09:00 UTC;
    # um texto é o ingested_at); `campos` troca amount, original_account ou description.
    d = INICIO + timedelta(days=dia)
    return [{"id": id_, "accountId": CONTA, "original_account": CONTA, "date": d,
             "instante": datetime(d.year, d.month, d.day, 15, tzinfo=UTC), "amount": -10.0,
             "description": "Compra", "status": status, "ingested_at": c if isinstance(c, str) else _coleta(c)}
            | campos for c in coletas]


def _fundo(coletas):
    # Um lançado que vem em toda coleta: dá à conta as suas coletas.
    return _vem("fundo", coletas, 0, amount=-999.0)


def _decide(id_, decisao, status_visto="PENDING", valor_visto=-10.0, motivo=PENDENTE_VENCIDO):
    # A resposta da pessoa ao caso de `id_`, vendo o lançamento com status_visto e valor_visto.
    return {"transacao_id": id_, "decisao": decisao, "mesmo_que": None, "motivo_respondido": motivo,
            "status_visto": status_visto, "valor_visto": valor_visto, "decidido_em": "2026-01-01T00:00:00+00:00"}


def _mesmo(id_, fica):
    # A pessoa diz, num caso ambíguo, que `id_` é o mesmo lançamento que `fica`.
    return _decide(id_, SAO_O_MESMO, motivo="ambiguo") | {"mesmo_que": fica}


def _julgar(linhas, decisoes=()):
    versoes = pl.DataFrame(linhas, schema=_SCHEMA)
    return julgar(versoes, pl.DataFrame(list(decisoes), schema=SCHEMA_DECISOES), versoes["ingested_at"].max())


def _saidas(linhas, decisoes=()):
    return {r["id"]: (r["saida"], r["vale_como"]) for r in _julgar(linhas, decisoes)[1].iter_rows(named=True)}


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


@pytest.mark.parametrize("linhas", [
    _vem("p1", [0, 1], 0, "PENDING") + _vem("p2", [2, 3], 0, "PENDING") + _vem("l", [4, 5], 1),
    _vem("p1", [0], 0, "PENDING") + _vem("p2", [1], 0, "PENDING") + _vem("p3", [2, 3], 0, "PENDING")
    + _vem("l", [4, 5], 1),
], ids=["recriado_e_lancado", "recriado_duas_vezes_e_lancado"])
def test_a_cadeia_de_pendentes_recriados_casa_elo_por_elo_com_o_sucessor_imediato(linhas):
    vivos, saidas = _julgar(_fundo(range(6)) + linhas)
    assert vivos["id"].to_list() == ["fundo", "l"]
    assert set(saidas["saida"]) == {SUBSTITUIDO}
    assert set(saidas["vale_como"]) == {"l"}


def test_o_pendente_parado_casa_com_o_lancado_e_nao_com_a_copia_dele_na_conta_recriada():
    linhas = (_vem("f-velho", [0, 1, 2], 0, amount=-999.0, original_account=VELHA)
              + _vem("fundo", [3, 4], 0, amount=-999.0)
              + _vem("p", [0, 1], 2, "PENDING", original_account=VELHA)
              + _vem("l", [2], 2, original_account=VELHA) + _vem("lr", [3, 4], 2))
    assert _saidas(linhas) == {"f-velho": (GEMEO_DE_CONTA, "fundo"), "l": (GEMEO_DE_CONTA, "lr"),
                               "p": (SUBSTITUIDO, "lr")}


def test_a_copia_da_conta_velha_e_gemea_do_id_que_a_recriacao_trouxe_e_nao_do_pendente_recriado_depois():
    linhas = (_vem("f-velho", [0, 1], 0, amount=-999.0, original_account=VELHA) + _vem("fundo", [2, 3, 4], 0, amount=-999.0)
              + _vem("velho", [0, 1], 2, "PENDING", original_account=VELHA)
              + _vem("p", [2], 2, "PENDING") + _vem("p2", [3, 4], 2, "PENDING"))
    vivos = _julgar(linhas)[0]
    assert _saidas(linhas) == {"f-velho": (GEMEO_DE_CONTA, "fundo"), "velho": (GEMEO_DE_CONTA, "p2"),
                               "p": (SUBSTITUIDO, "p2")}
    assert vivos["id"].to_list() == ["fundo", "p2"]


def test_o_pendente_recriado_no_dia_em_que_o_outro_parou_e_o_gemeo_do_lancado_da_conta_recriada():
    # df-3hne2: no raw antigo, p2 (p recriado) veio no último dia de p; a conta recriada trouxe o lançado dele.
    # O gêmeo de lr é p2, o que apareceu depois, e p sai substituído: a compra conta uma vez.
    dias = [_antiga(d) for d in range(5)]
    linhas = (_vem("f-velho", dias[:3], 0, amount=-999.0, original_account=VELHA)
              + _vem("fundo", dias[3:], 0, amount=-999.0)
              + _vem("p", dias[:3], 0, "PENDING", original_account=VELHA)
              + _vem("p2", dias[2:3], 0, "PENDING", original_account=VELHA) + _vem("lr", dias[3:], 0))
    vivos = _julgar(linhas)[0]
    assert _saidas(linhas) == {"f-velho": (GEMEO_DE_CONTA, "fundo"), "p": (SUBSTITUIDO, "lr"),
                               "p2": (GEMEO_DE_CONTA, "lr")}
    assert vivos["id"].to_list() == ["fundo", "lr"]


def test_o_pendente_da_conta_velha_substituido_pelo_lancado_da_atual_e_substituido_e_nao_gemeo():
    linhas = (_vem("f-velho", [0, 1], 0, amount=-999.0, original_account=VELHA) + _vem("fundo", [2, 3], 0, amount=-999.0)
              + _vem("p", [0, 1], 2, "PENDING", original_account=VELHA) + _vem("l", [2, 3], 4))
    assert _saidas(linhas)["p"] == (SUBSTITUIDO, "l")


def test_o_que_veio_junto_na_ultima_coleta_do_pendente_e_outro_lancamento():
    # x (outra compra, mesmo valor) apareceu na última coleta de p; o lançado de p veio na seguinte.
    linhas = (_fundo(range(5)) + _vem("x", [3, 4], 2) + _vem("p", [3], 3, "PENDING") + _vem("lp", [4], 3))
    assert _saidas(linhas) == {"p": (SUBSTITUIDO, "lp")}


def test_numa_coleta_antiga_o_mesmo_dia_conta_como_depois():
    # A coleta antiga juntava as rodadas do dia: p e l no mesmo dia não provam que coexistiram.
    dias = [_antiga(0), _antiga(1), _antiga(2)]
    linhas = _fundo(dias) + _vem("p", dias[:2], 0, "PENDING") + _vem("l", dias[1:], 0)
    assert _saidas(linhas) == {"p": (SUBSTITUIDO, "l")}


def test_compras_iguais_todo_dia_nao_se_juntam_na_duvida():
    # Passagem de mesmo valor todo dia, cada pendente lançado com id novo no dia seguinte: o primeiro a
    # aparecer depois de cada pendente são dois (o lançado dele e o pendente do dia), então nada se junta; só
    # o último, que não tem pendente do dia seguinte, casa com o seu lançado.
    linhas = _fundo(range(5))
    for d in range(4):
        linhas += _vem(f"p{d}", [d], d, "PENDING") + _vem(f"l{d}", range(d + 1, 5), d)
    assert _saidas(linhas) == {"p3": (SUBSTITUIDO, "l3")}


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


def test_duas_coletas_no_mesmo_dia_contam_como_um_dia_sem_o_pendente():
    linhas = _fundo([0, 1, 9]) + _vem("p", [0, 1], 0, "PENDING")
    linhas += [dict(linhas[-3], ingested_at="2026-01-10T10:00:00Z")]   # segunda coleta do dia 9
    assert _saidas(linhas) == {}


def test_o_grupo_cujo_vivo_vence_sai_inteiro_e_a_cadeia_termina_no_vencido():
    linhas = _fundo([0, 1, 2, 3, 6, 12]) + _vem("p1", [0, 1], 0, "PENDING") + _vem("p2", [2, 3], 0, "PENDING")
    assert _saidas(linhas) == {"p1": (SUBSTITUIDO, "p2"), "p2": (PENDENTE_VENCIDO, None)}


def test_o_lancado_da_conta_velha_nao_some_por_um_pendente_igual_da_conta_nova():
    # O Pluggy largou l-velho (fica, R1); a conta recriada traz um pendente de mesma chave que nunca liquida.
    # Lançado não volta a ser pendente: o vivo é l-velho, e ele segue vivo depois que o pendente venceria.
    linhas = (_vem("f-velho", [0], 0, amount=-999.0, original_account=VELHA) + _fundo([2, 3, 6, 13])
              + _vem("l-velho", [0], 1, original_account=VELHA) + _vem("q", [2, 3], 1, "PENDING"))
    vivos = _julgar(linhas)[0]
    assert _saidas(linhas)["q"] == (GEMEO_DE_CONTA, "l-velho")
    assert "l-velho" in vivos["id"].to_list()


@pytest.mark.parametrize("pendente", ["a-pend", "z-pend"])
def test_o_par_do_lancado_velho_e_o_lancado_que_a_recriacao_trouxe_qualquer_que_seja_o_id(pendente):
    linhas = (_vem("f-velho", [0, 1], 0, amount=-999.0, original_account=VELHA) + _fundo([2, 3])
              + _vem("l-velho", [0, 1], 1, original_account=VELHA)
              + _vem("m-novo", [2, 3], 1) + _vem(pendente, [2, 3], 1, "PENDING"))
    assert dict(gemeos(pl.DataFrame(linhas, schema=_SCHEMA)).iter_rows())["l-velho"] == "m-novo"


def test_o_vivo_do_grupo_e_o_da_conta_atual_antes_do_visto_por_ultimo():
    # Dois lançados de mesma chave: l-velho veio pela conta velha até depois de m aparecer; vale m, da atual.
    linhas = (_fundo(range(4)) + _vem("f-velho", [1, 3], 0, amount=-999.0, original_account=VELHA)
              + _vem("l-velho", [1, 3], 1, original_account=VELHA) + _vem("m", [2], 1))
    assert _saidas(linhas)["l-velho"] == (GEMEO_DE_CONTA, "m")


def test_o_vivo_do_grupo_e_o_posted_antes_da_primeira_coleta_mais_nova():
    # Vale o POSTED, mesmo tendo vindo antes.
    linhas = (_fundo(range(4)) + _vem("a", [0], 3, original_account=MAIS_VELHA)
              + _vem("b", [1], 3, "PENDING", original_account=VELHA))
    assert _saidas(linhas) == {"b": (GEMEO_DE_CONTA, "a")}


_DIAS_ANTIGOS = [_antiga(d) for d in range(3)]


def test_o_vivo_do_grupo_e_o_visto_por_ultimo_antes_da_primeira_coleta():
    # Coleta antiga: a apareceu no dia em que b parou e ainda vem; a fica, mesmo empatando na primeira coleta
    # e com id menor.
    coletas = [*_DIAS_ANTIGOS, *range(3, 13)]
    linhas = _fundo(coletas) + _vem("b", coletas[1:2], 0, "PENDING") + _vem("a", coletas[1:], 0, "PENDING")
    vivos = _julgar(linhas)[0]
    assert _saidas(linhas) == {"b": (SUBSTITUIDO, "a")}
    assert "a" in vivos["id"].to_list()


def test_o_vivo_do_grupo_e_o_de_primeira_coleta_mais_nova_e_no_empate_o_maior_id():
    d0, d1, _ = _DIAS_ANTIGOS
    # l apareceu no dia em que p parou e os dois pararam juntos: vale o de primeira coleta mais nova (l).
    assert _saidas(_fundo(_DIAS_ANTIGOS) + _vem("p", [d0, d1], 0, "PENDING") + _vem("l", [d1], 0, "PENDING")) == {
        "p": (SUBSTITUIDO, "l")}
    # a e b vieram só no mesmo dia: vale o maior id.
    assert _saidas(_fundo(_DIAS_ANTIGOS) + _vem("b", [d1], 0, "PENDING") + _vem("a", [d1], 0, "PENDING")) == {
        "a": (SUBSTITUIDO, "b")}


def test_o_gemeo_empatado_na_ultima_coleta_da_conta_velha_e_o_lancado_e_nao_o_pendente():
    # A conta velha trouxe até o fim um pendente e um lançado de mesma chave; a nova traz um lançado.
    linhas = (_vem("f-velho", [0, 1], 0, amount=-999.0, original_account=VELHA) + _vem("fundo", [2, 3], 0, amount=-999.0)
              + _vem("a-pendente", [0, 1], 3, "PENDING", original_account=VELHA)
              + _vem("b-lancado", [0, 1], 3, original_account=VELHA) + _vem("novo", [2, 3], 3))
    assert dict(gemeos(pl.DataFrame(linhas, schema=_SCHEMA)).iter_rows()) == {"f-velho": "fundo", "b-lancado": "novo"}


def test_o_pendente_da_conta_velha_e_gemeo_do_pendente_recriado_e_nao_do_lancado_que_veio_junto():
    # Contra-exemplo do CI (df-5exw.17): a recriação trouxe juntos o pendente de novo (p) e o lançado dele (l).
    d0, d1, d2, d3 = (_antiga(d) for d in range(4))
    linhas = (_vem("f-velho", [d0, d1], 0, amount=-999.0, original_account=VELHA) + _vem("fundo", [d2, d3], 0, amount=-999.0)
              + _vem("p-velho", [d1], 1, "PENDING", original_account=VELHA) + _vem("p", [d2], 1, "PENDING")
              + _vem("l", [d2, d3], 1))
    assert _saidas(linhas) == {"f-velho": (GEMEO_DE_CONTA, "fundo"), "p-velho": (GEMEO_DE_CONTA, "l"),
                               "p": (SUBSTITUIDO, "l")}


def test_o_pendente_que_ja_tinha_parado_na_conta_velha_nao_e_gemeo_do_lancado_que_veio_depois():
    # Contra-exemplo do CI (df-iymta): na conta velha, a (pendente) virou b (pendente, id novo); a recriação
    # trouxe b de novo (br) e depois veio o lançado l. a já tinha parado: a recriação não o traz, então ele não
    # é gêmeo de l e se liga pela substituição (a -> b -> br -> l); a compra conta uma vez, como l.
    linhas = (_fundo(range(6)) + _vem("f-velho", [0, 1], 0, amount=-999.0, original_account=VELHA)
              + _vem("a", [0], 0, "PENDING", original_account=VELHA) + _vem("b", [1], 0, "PENDING", original_account=VELHA)
              + _vem("br", [2], 0, "PENDING") + _vem("l", [3, 4, 5], 0))
    assert _saidas(linhas) == {"f-velho": (GEMEO_DE_CONTA, "fundo"), "a": (SUBSTITUIDO, "l"),
                               "b": (GEMEO_DE_CONTA, "l"), "br": (SUBSTITUIDO, "l")}


def test_com_tres_geracoes_o_pendente_substituido_na_conta_do_meio_se_liga_e_a_compra_conta_uma_vez():
    # Revisão de df-iymta (df-mlv8r): a conta foi recriada duas vezes. p2 veio pela mais velha; a do meio o
    # trouxe de novo (p1a), que virou p1b; a atual trouxe p1b de novo (p0), que virou o lançado l. Cada cópia
    # vale como o par da geração seguinte à dela, não da atual: a classe de p2 não herda a coleta 0 na de p0.
    linhas = (_fundo(range(5, 9)) + _vem("f1", [2, 3, 4], 0, amount=-998.0, original_account=VELHA)
              + _vem("f2", [0, 1], 0, amount=-997.0, original_account=MAIS_VELHA)
              + _vem("p2", [0, 1], 0, "PENDING", original_account=MAIS_VELHA)
              + _vem("p1a", [2, 3], 0, "PENDING", original_account=VELHA)
              + _vem("p1b", [4], 0, "PENDING", original_account=VELHA)
              + _vem("p0", [5], 0, "PENDING") + _vem("l", [6, 7, 8], 0))
    vivos, saidas = _julgar(linhas)
    assert set(vivos["id"]) == {"fundo", "f1", "f2", "l"}
    assert set(saidas["vale_como"]) == {"l"}


def test_o_lancado_que_o_pluggy_largou_na_conta_velha_segue_gemeo_da_copia_da_recriacao():
    # Revisão de df-iymta: o Pluggy largou l-velho (lançado) antes da última coleta da conta velha, e a
    # recriação o trouxe de novo (q). Só o pendente que parou fica sem gêmeo (a substituição o liga); o lançado
    # parado segue gêmeo, senão contaria duas vezes para sempre (a substituição não liga lançado).
    linhas = (_vem("f-velho", [0, 1], 0, amount=-999.0, original_account=VELHA) + _fundo([2, 3, 6, 13])
              + _vem("l-velho", [0], 1, original_account=VELHA) + _vem("q", [2, 3, 6, 13], 1))
    assert _saidas(linhas) == {"f-velho": (GEMEO_DE_CONTA, "fundo"), "l-velho": (GEMEO_DE_CONTA, "q")}


def test_o_pendente_que_o_pluggy_largou_na_conta_velha_se_liga_ao_recriado_pela_substituicao():
    linhas = (_vem("f-velho", [0, 1], 0, amount=-999.0, original_account=VELHA) + _fundo([2, 3, 6, 13])
              + _vem("p-velho", [0], 1, "PENDING", original_account=VELHA) + _vem("p", [2, 3, 6, 13], 1, "PENDING"))
    assert _saidas(linhas) == {"f-velho": (GEMEO_DE_CONTA, "fundo"), "p-velho": (SUBSTITUIDO, "p")}


# --- decisões da pessoa (df-5exw.10) ---------------------------------------------------------------------

def _vivo(vivos, id_):
    return vivos.filter(pl.col("id") == id_).row(0, named=True)


@pytest.mark.parametrize("decidido", ["p1", "p2"])
def test_nao_e_real_num_pendente_tira_tambem_o_pendente_recriado_com_id_novo(decidido):
    linhas = _fundo(range(4)) + _vem("p1", [0, 1], 0, "PENDING") + _vem("p2", [2, 3], 0, "PENDING")
    vivos = _julgar(linhas, [_decide(decidido, NAO_E_REAL)])[0]
    assert _saidas(linhas, [_decide(decidido, NAO_E_REAL)]) == {"p1": (SUBSTITUIDO, "p2"), "p2": (NAO_E_REAL, None)}
    assert vivos["id"].to_list() == ["fundo"]


@pytest.mark.parametrize(("depois", "vivo"), [
    (_vem("p", [2, 3], 0), "p"),                          # o mesmo id foi lançado
    (_vem("l", [2, 3], 1), "l"),                          # o lançado veio com id novo e substituiu o pendente
    (_vem("p", [2, 3], 0, "PENDING", amount=-12.0), "p"),  # o valor mudou
], ids=["lancado", "lancado_com_id_novo", "outro_valor"])
def test_nao_e_real_com_o_estado_mudado_nao_vale_e_o_caso_vai_para_a_fila(depois, vivo):
    linhas = _fundo(range(4)) + _vem("p", [0, 1], 0, "PENDING") + depois
    vivos, saidas = _julgar(linhas, [_decide("p", NAO_E_REAL)])
    assert NAO_E_REAL not in set(saidas["saida"])
    assert _vivo(vivos, vivo)[CONFLITO_DECISAO]
    assert not _vivo(vivos, "fundo")[CONFLITO_DECISAO]


def test_e_real_num_pendente_nao_impede_o_lancado_de_substitui_lo():
    linhas = _fundo(range(4)) + _vem("p", [0, 1], 0, "PENDING") + _vem("l", [2, 3], 1)
    vivos, _ = _julgar(linhas, [_decide("p", E_REAL)])
    assert _saidas(linhas, [_decide("p", E_REAL)]) == {"p": (SUBSTITUIDO, "l")}
    assert vivos["id"].to_list() == ["fundo", "l"]
    assert _vivo(vivos, "l")["protegido_de"] == []   # o estado mudou: o "é real" do pendente não vale para o lançado


@pytest.mark.parametrize(("decisao", "vence"), [
    (_decide("p", E_REAL), False),
    (_decide("p", E_REAL, motivo=COPIA_NA_FATURA), True),   # protege só do motivo a que respondeu
    (_decide("p", E_REAL, valor_visto=-12.0), True),        # com outro estado, não protege
])
def test_e_real_protege_o_grupo_so_do_motivo_respondido_e_no_estado_visto(decisao, vence):
    linhas = _fundo([0, 1, 5, 9]) + _vem("p", [0, 1], 0, "PENDING")
    vivos, _ = _julgar(linhas, [decisao])
    assert _saidas(linhas, [decisao]) == ({"p": (PENDENTE_VENCIDO, None)} if vence else {})
    assert ("p" in vivos["id"].to_list()) is not vence
    assert not vivos[CONFLITO_DECISAO].any()   # é real barrando ou não, nada vai para a fila por conflito


def test_e_real_no_id_que_saiu_protege_o_vivo_do_grupo():
    linhas = _fundo([0, 1, 2, 3, 6, 12]) + _vem("p1", [0, 1], 0, "PENDING") + _vem("p2", [2, 3], 0, "PENDING")
    assert _saidas(linhas, [_decide("p1", E_REAL)]) == {"p1": (SUBSTITUIDO, "p2")}


@pytest.mark.parametrize(("sai", "fica"), [("a", "b"), ("b", "a")])
@pytest.mark.parametrize("status_de_a", ["PENDING", "POSTED"])
def test_sao_o_mesmo_junta_dois_ids_e_o_vivo_e_o_escolhido_mas_o_lancado_vence_o_pendente(sai, fica, status_de_a):
    # a e b (pendente) ainda vêm, de valores diferentes: só a pessoa os junta. Entre dois pendentes vale a escolha
    # dela; um lançado fica mesmo que ela tenha escolhido o pendente (lançado não volta a ser pendente).
    linhas = _fundo(range(4)) + _vem("a", range(4), 0, status_de_a) + _vem("b", range(4), 1, "PENDING", amount=-11.0)
    vivo = "a" if status_de_a == "POSTED" else fica
    decisao = _mesmo(sai, fica)
    vivos = _julgar(linhas, [decisao])[0]
    assert _saidas(linhas, [decisao]) == {({"a", "b"} - {vivo}).pop(): (MESMO_QUE, vivo)}
    assert vivos["id"].to_list() == sorted(["fundo", vivo])


def test_o_escolhido_pela_pessoa_ainda_e_substituido_pelo_lancado_dele():
    linhas = (_fundo(range(4)) + _vem("x", range(4), 0, amount=-11.0) + _vem("p", [0, 1], 0, "PENDING")
              + _vem("l", [2, 3], 1))
    decisao = _mesmo("x", "p")
    assert _saidas(linhas, [decisao]) == {"x": (MESMO_QUE, "l"), "p": (MESMO_QUE, "l")}


@pytest.mark.parametrize("coletas_de_l", [[0, 1, 5, 9], [0, 1]], ids=["l_ainda_vem", "l_parou"])
def test_o_lancado_fica_quando_a_pessoa_escolhe_o_pendente_parado_que_e_o_mesmo(coletas_de_l):
    # p veio junto com l (não o substitui) e parou; a pessoa diz que l é o mesmo que p, e escolhe p. O lançado
    # fica, venha ainda ou não (R1): a compra não vence.
    linhas = _fundo([0, 1, 5, 9]) + _vem("l", coletas_de_l, 0) + _vem("p", [0, 1], 0, "PENDING")
    vivos = _julgar(linhas, [_mesmo("l", "p")])[0]
    assert _saidas(linhas, [_mesmo("l", "p")]) == {"p": (MESMO_QUE, "l")}
    assert vivos["id"].to_list() == ["fundo", "l"]


def test_entre_pendentes_o_ultimo_visto_do_grupo_segura_o_escolhido_parado():
    # O vencido conta a última aparição do grupo: q ainda vem, então p (escolhido, parado) não vence.
    linhas = _fundo([0, 1, 5, 9]) + _vem("q", [0, 1, 5, 9], 0, "PENDING", amount=-11.0) + _vem("p", [0, 1], 0, "PENDING")
    vivos = _julgar(linhas, [_mesmo("q", "p")])[0]
    assert vivos["id"].to_list() == ["fundo", "p"]


def test_sao_o_mesmo_com_um_id_que_o_raw_nao_tem_nao_junta_nada():
    linhas = _fundo(range(4)) + _vem("a", range(4), 0)
    assert _saidas(linhas, [_mesmo("a", "sumido")]) == {}


def test_nao_e_real_no_grupo_de_um_sao_o_mesmo_tira_os_dois():
    linhas = _fundo(range(4)) + _vem("a", range(4), 0) + _vem("b", range(4), 1, amount=-11.0)
    decisoes = [_mesmo("a", "b"),
                _decide("b", NAO_E_REAL, status_visto="POSTED", valor_visto=-11.0)]
    assert _saidas(linhas, decisoes) == {"a": (MESMO_QUE, "b"), "b": (NAO_E_REAL, None)}


# --- gemeos -----------------------------------------------------------------------------------------------

# Um lançamento: (geração do id de conta por que veio: 0 a atual, 1 e 2 mais velhas; dia; valor).
_TXNS = st.lists(st.tuples(st.integers(0, 2), st.integers(1, 3), st.sampled_from([-10.0, -20.0])), max_size=12)


@settings(max_examples=300, deadline=None)
@given(txns=_TXNS)
def test_os_gemeos_deixam_cada_compra_tantas_vezes_quanto_um_id_de_conta_a_mostra(txns):
    # Depois que os gêmeos saem, uma compra (dia, valor, descrição) fica tantas vezes quanto o id de conta que
    # mais a mostra, nunca menos (a repetição real fica) nem mais (nenhuma cópia sobra); uma linha do id atual
    # nunca sai; cada gêmeo vale como um id de mesma compra de uma geração mais nova.
    rows = [{"id": f"t-{n:02d}", "accountId": "acc-0", "original_account": f"acc-{g}",
             "date": date(2026, 1, day), "amount": amount, "description": "Compra", "status": "POSTED",
             "ingested_at": f"2026-01-{20 - g:02d}"} for n, (g, day, amount) in enumerate(txns)]
    frame = pl.DataFrame(rows, schema={k: _SCHEMA[k] for k in ("id", "accountId", "original_account", "date",
                                                                "amount", "description", "status", "ingested_at")})
    pares = dict(gemeos(frame).iter_rows())
    compra = {r["id"]: (r["date"], r["amount"]) for r in rows}

    assert not any(r["id"] in pares for r in rows if r["original_account"] == "acc-0")
    geracao = {r["id"]: r["original_account"] for r in rows}
    assert all(compra[v] == compra[t] and geracao[v] < geracao[t] for t, v in pares.items())
    for purchase in set(compra.values()):
        same = [r for r in rows if (r["date"], r["amount"]) == purchase]
        most = max(sum(r["original_account"] == f"acc-{g}" for r in same) for g in range(3))
        assert sum(r["id"] not in pares for r in same) == most


# --- propriedade com oráculo --------------------------------------------------------------------------------

_COLETAS = 8   # coletas da história
# Uma fase da compra: (status, id novo, quantas coletas, o id anterior ainda vem na primeira coleta do novo).
# Depois de um POSTED, tudo é POSTED, com o mesmo id.
_FASE = st.tuples(st.sampled_from(["PENDING", "POSTED"]), st.booleans(), st.integers(1, 3), st.booleans())
# Uma compra: (coleta em que aparece, dias antes dela, valor, fases, o lançado some, dias que o lançado anda).
_COMPRA = st.tuples(st.integers(0, _COLETAS - 1), st.integers(0, 2), st.sampled_from([-10.0, -20.0]),
                    st.lists(_FASE, min_size=1, max_size=3), st.booleans(), st.integers(0, 3))


def _historia(compras, gaps, recriacoes, folga, antiga=False):
    # As linhas do raw e, por compra, os ids dela e se ela é real (chegou a POSTED); `recriacoes` são as coletas
    # em que o Pluggy recriou a conta (até duas: três gerações, df-mlv8r); depois da história, uma
    # coleta no dia seguinte (o que veio até o fim já parou) ou, com folga, duas, 5 e 10 dias depois. Um
    # intervalo 0 é outra coleta no mesmo dia, uma hora depois; antiga é o raw antigo, uma coleta por dia, só
    # com o dia.
    dias = [sum(gaps[:i]) for i in range(_COLETAS)]
    dias += [dias[-1] + 5, dias[-1] + 10] if folga else [dias[-1] + 1]
    hora = [sum(1 for d in dias[:i] if d == dias[i]) for i in range(len(dias))]
    stamp = [_antiga(d) if antiga else f"{INICIO + timedelta(days=d)}T{9 + h:02d}:00:00Z"
             for d, h in zip(dias, hora, strict=True)]
    linhas, ids, real = [], {}, {}
    fundo = (0, 0, -999.0, [("POSTED", False, 99, False)], False, 0)
    for n, (inicio, antes, valor, fases, some, anda) in enumerate([fundo, *compras]):
        passos, k, lancado, c = [], 0, False, inicio
        for i, (status, novo, dur, junto) in enumerate(fases):
            troca = i > 0 and novo and not lancado   # só o pendente volta com id novo
            if troca and junto and c < _COLETAS:
                passos.append((c, f"c{n}-{k}", "PENDING"))
            k += troca
            lancado = lancado or status == "POSTED"
            for _ in range(dur):
                if c < _COLETAS:
                    passos.append((c, f"c{n}-{k}", "POSTED" if lancado else "PENDING"))
                    c += 1
        real[n] = lancado and passos[-1][2] == "POSTED"
        if real[n] and not some:
            passos += [(x, passos[-1][1], "POSTED") for x in range(c, len(dias))]
        for c, id_, status in passos:
            geracao = sum(c >= r for r in recriacoes)
            nome, conta = id_ + "r" * geracao, [CONTA, VELHA, MAIS_VELHA][len(recriacoes) - geracao]
            linhas += _vem(nome, [stamp[c]], dias[inicio] - antes + (anda if status == "POSTED" else 0), status,
                           amount=valor, original_account=conta, description=f"Compra {n}")
            ids.setdefault(n, set()).add(nome)
    return linhas, ids, real


_GAPS = st.lists(st.integers(0, 9), min_size=_COLETAS, max_size=_COLETAS)
_RECRIACOES = st.lists(st.integers(1, _COLETAS - 1), max_size=2, unique=True).map(sorted)


def _fins(vivo, saida):
    # O fim da cadeia vale_como de cada saída; falha num ciclo.
    def fim(id_):
        for _ in range(len(saida) + 1):
            if id_ in vivo or saida[id_][1] is None:
                return id_
            id_ = saida[id_][1]
        raise AssertionError(f"ciclo em vale_como a partir de {id_}")
    return {i: fim(i) for i in saida}


def _gaps_antigos(gaps, antiga):
    # O raw antigo tem uma coleta por dia.
    return [max(g, 1) for g in gaps] if antiga else gaps


@settings(max_examples=400, deadline=None)
@given(compras=st.lists(_COMPRA, max_size=6), gaps=_GAPS, recriacoes=_RECRIACOES, antiga=st.booleans())
def test_sem_compra_que_se_confunda_cada_compra_real_conta_uma_vez_antes_de_vencer(compras, gaps, recriacoes,
                                                                                    antiga):
    # Cada compra com o seu valor: nenhum candidato de outra compra. Logo no fim da história, sem esperar o
    # vencido, cada compra real conta exatamente uma vez (o pendente que virou outro id foi substituído), e toda
    # saída vale como um id da mesma compra. O pendente só vem junto com o id novo no raw antigo, onde o mesmo
    # dia conta como depois; com instantes ele não se junta e conta até vencer (o custo aceito de "na dúvida,
    # não junta", que a outra propriedade cobre).
    compras = [(c[0], c[1], -10.0 * (n + 1), [(*f[:3], antiga and f[3]) for f in c[3]], *c[4:])
               for n, c in enumerate(compras)]
    linhas, ids, real = _historia(compras, _gaps_antigos(gaps, antiga), recriacoes, folga=False, antiga=antiga)
    vivos, saidas = _julgar(linhas)
    vivo = set(vivos["id"])
    dona = {i: n for n, dela in ids.items() for i in dela}
    for n, dela in ids.items():
        if real[n]:
            assert len(dela & vivo) == 1, (n, sorted(dela), sorted(vivo))
    assert all(dona[r["vale_como"]] == dona[r["id"]] for r in saidas.iter_rows(named=True) if r["vale_como"])


@settings(max_examples=400, deadline=None)
@given(compras=st.lists(_COMPRA, max_size=6), gaps=_GAPS, recriacoes=_RECRIACOES, antiga=st.booleans())
def test_cada_compra_real_conta_uma_vez_e_a_que_nunca_liquidou_sai(compras, gaps, recriacoes, antiga):
    # Histórias por compra: aparece (pendente ou lançada), vira lançado com id novo ou o mesmo (às vezes vindo
    # junto com o pendente numa coleta), é recriada como pendente, a conta é recriada, o lançado some, o
    # pendente nunca liquida; várias coletas no dia ou o raw antigo. Cada compra tem a sua descrição:
    # duas compras iguais no mesmo dia são intercambiáveis, e a contagem delas é a propriedade dos gêmeos acima.
    # Depois de duas coletas de folga (o ambíguo já venceu), cada compra real conta uma vez entre os vivos, a que
    # nunca liquidou não conta, e toda cadeia vale_como termina num vivo ou numa saída com vale_como nulo.
    linhas, ids, real = _historia(compras, _gaps_antigos(gaps, antiga), recriacoes, folga=True, antiga=antiga)
    vivos, saidas = _julgar(linhas)
    vivo = set(vivos["id"])
    saida = {r["id"]: (r["saida"], r["vale_como"]) for r in saidas.iter_rows(named=True)}
    assert not vivo & set(saida)
    assert vivo | set(saida) == {r["id"] for r in linhas}
    assert all(f in vivo or saida[f][1] is None for f in _fins(vivo, saida).values())
    for n, dela in ids.items():
        assert len(dela & vivo) == (1 if real[n] else 0), (n, sorted(dela), saida)


_DECISAO = st.sampled_from([None, NAO_E_REAL, E_REAL, SAO_O_MESMO])


@settings(max_examples=400, deadline=None)
@given(compras=st.lists(_COMPRA, min_size=1, max_size=6), gaps=_GAPS, recriacoes=_RECRIACOES,
       antiga=st.booleans(), data=st.data())
def test_a_decisao_da_pessoa_vale_para_a_compra_inteira_enquanto_o_estado_e_o_visto(compras, gaps, recriacoes,
                                                                                     antiga, data):
    # As histórias da propriedade acima, cada compra com o seu valor, e a pessoa decide sobre um id qualquer de
    # cada compra: "não é real" ou "é real" (contra o vencido) vendo o estado final da compra ou outro, ou que o
    # último id dela "é o mesmo" que um id qualquer de outra compra. Depois de duas coletas de folga: "não é real"
    # no estado final tira a compra; noutro estado não vale e o vivo dela vai para a fila; "é real" no estado
    # final segura o pendente que nunca liquidou; as duas compras que são a mesma contam uma vez juntas se uma
    # delas liquidou (lançado não volta a ser pendente, nem pela escolha) e pelo id da escolhida quando é ela.
    compras = [(c[0], c[1], -10.0 * (n + 1), [(*f[:3], antiga and f[3]) for f in c[3]], *c[4:])
               for n, c in enumerate(compras)]
    linhas, ids, real = _historia(compras, _gaps_antigos(gaps, antiga), recriacoes, folga=True, antiga=antiga)
    ultimo = {}
    for linha in sorted(linhas, key=lambda r: r["ingested_at"]):
        ultimo[linha["description"]] = linha["id"]
    decisoes, esperado, juntas, em_conflito = [], {n: int(real[n]) for n in ids}, [], set()
    livres = set(ids) - {0}
    for n in sorted(livres):
        if n not in livres:
            continue
        decisao, id_, bate = data.draw(_DECISAO), data.draw(st.sampled_from(sorted(ids[n]))), data.draw(st.booleans())
        final = "POSTED" if real[n] else "PENDING"
        visto = final if bate else {"POSTED": "PENDING", "PENDING": "POSTED"}[final]
        outras = sorted(livres - {n})
        livres.discard(n)
        if decisao == SAO_O_MESMO and outras:
            m = data.draw(st.sampled_from(outras))
            livres.discard(m)
            decisoes.append(_mesmo(ultimo[f"Compra {n}"], data.draw(st.sampled_from(sorted(ids[m])))))
            juntas.append((n, m))
        elif decisao in (NAO_E_REAL, E_REAL):
            decisoes.append(_decide(id_, decisao, status_visto=visto, valor_visto=-10.0 * n))
            if bate:
                esperado[n] = int(decisao == E_REAL)
            elif decisao == NAO_E_REAL and real[n]:
                em_conflito.add(n)
    vivos, saidas = _julgar(linhas, decisoes)
    vivo = set(vivos["id"])
    saida = {r["id"]: (r["saida"], r["vale_como"]) for r in saidas.iter_rows(named=True)}
    assert not vivo & set(saida)
    assert vivo | set(saida) == {r["id"] for r in linhas}
    assert all(f in vivo or saida[f][1] is None for f in _fins(vivo, saida).values())
    conta = {n: len(dela & vivo) for n, dela in ids.items()}
    for n, m in juntas:
        assert conta.pop(n) + conta.pop(m) == int(real[n] or real[m]), (n, m, saida)
        # Sem conta recriada, os outros ids da compra que sai são pendentes: o lançado da escolhida é o vivo.
        assert not (real[m] and not recriacoes) or ids[m] & vivo, (n, m, saida)
    assert conta == {n: esperado[n] for n in conta}, (decisoes, saida)
    assert set(vivos.filter(CONFLITO_DECISAO)["id"]) == {i for n in em_conflito for i in ids[n] & vivo}
