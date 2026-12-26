"""The repetition of the calendar's items (df-8j22x.25, docs/architecture-v2/calendar.md, "Repetition"). Items and people are invented."""
import sqlite3
from calendar import monthrange
from contextlib import closing, suppress
from datetime import UTC, date, datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ninho.calendario import etiquetas, itens, repeticao
from ninho.calendario.operacoes import NaoExiste
from ninho.servidor.campos import Invalido
from ninho.servidor.operacoes import Conflito
from tests.ninho.conftest import ANA, Cliente

SEMANA = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
COMECOS = st.dates(date(2023, 1, 1), date(2029, 12, 31))   # with a leap year on each side


@st.composite
def _regras(draw):
    """A rule as the screen sends it, and the day chosen for it."""
    partes = [f"FREQ={draw(st.sampled_from(('DAILY', 'WEEKLY', 'MONTHLY', 'YEARLY')))}"]
    de = draw(COMECOS)
    if draw(st.booleans()):
        partes.append(f"INTERVAL={draw(st.integers(1, 5))}")
    if partes[0] == "FREQ=WEEKLY" and draw(st.booleans()):
        partes.append(f"BYDAY={','.join(draw(st.lists(st.sampled_from(SEMANA), min_size=1, unique=True)))}")
    if draw(st.booleans()):
        partes.append(f"UNTIL={de + timedelta(days=draw(st.integers(6, 900))):%Y%m%d}")   # 6: the first chosen day of the week fits
    return ";".join(partes), de


def _cai(regra, de, dia):
    """Whether the series has <dia>, told without the library: what each frequency means, one day at a time."""
    partes = dict(parte.split("=") for parte in regra.split(";"))
    cada = int(partes.get("INTERVAL", "1"))
    if dia < de or ("UNTIL" in partes and dia > date.fromisoformat(partes["UNTIL"])):
        return False
    if partes["FREQ"] == "DAILY":
        return (dia - de).days % cada == 0
    if partes["FREQ"] == "WEEKLY":
        domingo, domingo_de = (d - timedelta(days=d.isoweekday() % 7) for d in (dia, de))
        return SEMANA[dia.weekday()] in partes["BYDAY"].split(",") and (domingo - domingo_de).days // 7 % cada == 0
    meses = (dia.year - de.year) * 12 + dia.month - de.month
    return meses % (cada * (12 if partes["FREQ"] == "YEARLY" else 1)) == 0 and dia.day == min(de.day, monthrange(dia.year, dia.month)[1])


@given(_regras(), st.integers(-30, 1500), st.integers(0, 60))
def test_os_dias_de_um_intervalo_sao_os_que_a_regra_quer_dizer(pedida, depois, quantos):
    regra, de = repeticao.valida(*pedida)
    primeiro = de + timedelta(days=depois)
    intervalo = [primeiro + timedelta(days=n) for n in range(quantos + 1)]
    certos = [dia for dia in intervalo if _cai(regra, de, dia)]
    assert repeticao.dias(regra, de, primeiro, intervalo[-1]) == certos
    if certos:
        assert repeticao.ultima(regra, de, intervalo[-1]) == certos[-1]


@given(_regras())
def test_a_regra_guardada_comeca_no_primeiro_dia_e_lida_de_novo_e_a_mesma(pedida):
    regra, de = repeticao.valida(*pedida)
    assert pedida[1] <= de < pedida[1] + timedelta(days=7)
    assert repeticao.dias(regra, de, de, de) == [de]
    assert repeticao.valida(regra, de) == (regra, de)


@given(_regras(), st.integers(1, 800))
def test_uma_serie_partida_num_dia_dela_da_os_mesmos_dias(pedida, depois):
    """The day of the month too: the 31st that is split on 28 February is still the 31st in March."""
    regra, de = repeticao.valida(*pedida)
    fim = de + timedelta(days=2500)
    parte = repeticao.ultima(regra, de, de + timedelta(days=depois))
    if parte == de:
        return
    antes = repeticao.ate(regra, parte - timedelta(days=1))
    assert repeticao.dias(antes, de, de, fim) + repeticao.dias(*repeticao.valida(regra, parte), parte, fim) == repeticao.dias(regra, de, de, fim)


@pytest.mark.parametrize(("regra", "de", "dias"), [
    ("FREQ=MONTHLY", "2027-01-31", ["2027-01-31", "2027-02-28", "2027-03-31", "2027-04-30", "2027-05-31"]),
    ("FREQ=MONTHLY", "2028-01-30", ["2028-01-30", "2028-02-29", "2028-03-30", "2028-04-30"]),
    ("FREQ=YEARLY", "2024-02-29", ["2024-02-29", "2025-02-28", "2026-02-28", "2027-02-28", "2028-02-29"]),
    ("FREQ=WEEKLY;INTERVAL=2;BYDAY=WE,MO", "2026-12-21", ["2026-12-21", "2026-12-23", "2027-01-04", "2027-01-06", "2027-01-18"]),
    ("FREQ=WEEKLY;INTERVAL=2;BYDAY=MO", "2026-12-25", ["2026-12-28", "2027-01-11"]),   # a Friday: from the next Monday on
    ("FREQ=DAILY;INTERVAL=3;UNTIL=20270103", "2026-12-28", ["2026-12-28", "2026-12-31", "2027-01-03"]),
], ids=["dia 31", "dia 30", "29 de fevereiro", "a cada 2 semanas na virada do ano", "começa no dia escolhido", "o último dia entra"])
def test_os_casos_do_contrato(regra, de, dias):
    guardada, primeiro = repeticao.valida(regra, date.fromisoformat(de))
    lidos = repeticao.dias(guardada, primeiro, primeiro, date.fromisoformat(dias[-1]))
    assert [dia.isoformat() for dia in lidos] == dias


@pytest.mark.parametrize("regra", [
    "", "FREQ", "FREQ=HOURLY", "INTERVAL=2", "FREQ=DAILY;INTERVAL=0", "FREQ=DAILY;INTERVAL=100", "FREQ=DAILY;INTERVAL=٢",
    "FREQ=DAILY;COUNT=3", "FREQ=DAILY;FREQ=WEEKLY", "FREQ=DAILY;BYDAY=MO", "FREQ=WEEKLY;BYDAY=", "FREQ=WEEKLY;BYDAY=2MO",
    "FREQ=MONTHLY;BYDAY=MO", "FREQ=MONTHLY;BYMONTHDAY=32", "FREQ=DAILY;WKST=MO", "FREQ=DAILY;UNTIL=20270230", "FREQ=DAILY;UNTIL=20261224",
    "FREQ=DAILY;UNTIL=22000101", "FREQ=DAILY\nDTSTART:20200101", "FREQ=DAILY;"], ids=str)
def test_uma_regra_que_nao_vale_e_recusada(regra):
    with pytest.raises(Invalido):
        repeticao.valida(regra, date(2026, 12, 25))


def test_o_dia_do_mes_da_regra_cede_ao_primeiro_dia():
    assert repeticao.valida("FREQ=MONTHLY;BYMONTHDAY=10", date(2026, 3, 15))[0] == "FREQ=MONTHLY;BYMONTHDAY=15;WKST=SU"


@given(_regras(), st.integers(0, 30), st.integers(-40, 40), st.sets(st.integers(0, 30), max_size=4), st.booleans())
def test_a_serie_movida_tem_um_dia_para_cada_um_que_tinha_e_nenhum_a_mais(pedida, qual, andou, fora, do_comeco):
    """Told apart from how each day goes: as many days as before but for two that met, none that had left, the touched one where it was taken."""
    regra, de = repeticao.valida(*pedida)
    todos = repeticao.dias(regra, de, de, min(repeticao.fim(regra), de + timedelta(days=9000)))[:60]
    fora = {todos[n] for n in fora if n < len(todos)}
    vivos = [dia for dia in todos if dia not in fora]
    if not vivos:
        return
    tocada = vivos[qual % len(vivos)]
    inicio = de if do_comeco else tocada
    para = tocada + timedelta(days=andou)
    nova, primeiro, saiu = repeticao.movida(regra, inicio, (tocada, para), {dia for dia in fora if dia >= inicio})
    assert repeticao.valida(nova, primeiro)[1] == primeiro
    nova, _ = repeticao.valida(nova, primeiro)
    depois = [dia for dia in repeticao.dias(nova, primeiro, primeiro, max(repeticao.dias(regra, de, de, repeticao.fim(regra) if "UNTIL" in regra else todos[-1]))
                                            + timedelta(days=andou + 40)) if dia not in saiu]
    assert para in depois
    eram = [dia for dia in vivos if dia >= inicio]
    if "BYDAY" not in regra or "," not in regra:   # one day of the week: none meets another
        assert depois[:len(eram)] == sorted(depois)[:len(eram)]
        assert len(depois) >= len(eram)
        if "UNTIL" in regra and len(todos) < 60:
            assert len(depois) == len(eram)


def test_uma_serie_de_antes_de_1900_e_recusada():
    with pytest.raises(Invalido):
        repeticao.valida("FREQ=DAILY", date(1899, 12, 31))


# --- The series of the calendar: each test speaks to the rules, on a database in memory ---

SEGUNDA = "2026-03-02"   # a Monday
CASA = {"p1", "p2"}


@pytest.fixture
def conn():
    with closing(sqlite3.connect(":memory:")) as conexao:
        yield conexao


@pytest.fixture
def hoje(monkeypatch):
    """A clock the test moves to noon of a day."""
    def acertar(dia):
        monkeypatch.setattr(itens, "_agora", lambda: datetime.combine(date.fromisoformat(dia), datetime.min.time(), UTC) + timedelta(hours=15))
    acertar(SEGUNDA)
    return acertar


def _criar(conn, **pedido):
    return itens.criar(conn, {"tipo": "afazer", "titulo": "tirar o lixo", "de": SEGUNDA, "repete": "FREQ=WEEKLY"} | pedido, "p1", CASA)


def _mudar(conn, item, alcance, ocorrencia, quem="p1", **novos):
    return itens.mudar(conn, item["id"], {"alcance": alcance, "ocorrencia": ocorrencia} | novos, quem, CASA)


def _apagar(conn, item, alcance, ocorrencia, quem="p1"):
    return itens.apagar(conn, item["id"], {"alcance": alcance, "ocorrencia": ocorrencia}, quem)


def _marcar(conn, item, ocorrencia, quem="p1", feito=True):
    return itens.marcar(conn, item["id"], {"ocorrencia": ocorrencia}, feito, quem)


def _lidos(conn, de, ate, quem="p1"):
    """(day, title, occurrence, done) of all that shows."""
    return [(dia["dia"], i["titulo"], i["ocorrencia"], i["feito"]) for dia in itens.dias(conn, de, ate, quem)["dias"] for i in dia["itens"]]


def _marco(conn, quem="p1"):
    """The days of March 2026 with each title."""
    return [(dia[8:], titulo) for dia, titulo, _, _ in _lidos(conn, "2026-03-01", "2026-03-31", quem)]


def _atrasados(conn, hoje):
    return [i["ocorrencia"] for i in itens.dias(conn, hoje, hoje, "p1")["atrasados"]]


def _linhas(conn):
    return [conn.execute(comando).fetchall() for comando in (
        "SELECT * FROM calendario_itens ORDER BY 1", "SELECT * FROM calendario_feitos ORDER BY 1, 2", "SELECT * FROM calendario_excecoes ORDER BY 1, 2")]


def test_a_serie_vem_em_cada_dia_dela_com_a_ocorrencia_nos_dias_dela(conn, hoje):
    item = _criar(conn, tipo="compromisso", ate="2026-03-03", inicio="22:00", fim="06:00", repete="FREQ=WEEKLY;INTERVAL=2;UNTIL=20260320")
    assert item["repete"] == "FREQ=WEEKLY;INTERVAL=2;BYDAY=MO;WKST=SU;UNTIL=20260320"
    assert [dia for dia, *_ in _lidos(conn, "2026-03-01", "2026-03-31")] == [SEGUNDA, "2026-03-03", "2026-03-16", "2026-03-17"]
    [no_meio] = itens.dias(conn, "2026-03-17", "2026-03-17", "p1")["dias"][0]["itens"]
    assert (no_meio["de"], no_meio["ate"], no_meio["ocorrencia"]) == ("2026-03-16", "2026-03-17", "2026-03-16")


def test_o_primeiro_dia_vai_ao_primeiro_dia_da_semana_escolhido(conn, hoje):
    item = _criar(conn, ate="2026-03-03", repete="FREQ=WEEKLY;BYDAY=WE")
    assert (item["de"], item["ate"]) == ("2026-03-04", "2026-03-05")


@pytest.mark.parametrize("pedido", [
    {"repete": "FREQ=HOURLY"}, {"de": None}, {"depois_de_feito": 3}, {"repete": None, "depois_de_feito": 0},
    {"repete": None, "depois_de_feito": 1000}, {"repete": None, "depois_de_feito": 3, "tipo": "lembrete"},
    {"repete": None, "depois_de_feito": 3, "de": None}, {"ate": "2026-04-13"}, {"de": "0001-01-01"}], ids=str)
def test_uma_repeticao_que_nao_vale_e_recusada(conn, hoje, pedido):
    with pytest.raises(Invalido):
        _criar(conn, **pedido)


def test_so_este_sai_da_serie_como_um_item_e_os_outros_ficam(conn, hoje):
    serie = _criar(conn)
    novo = _mudar(conn, serie, "so", "2026-03-09", titulo="lixo grande", de="2026-03-10")
    assert (novo["id"], novo["repete"], novo["de"], novo["ate"]) == (novo["op_id"], None, "2026-03-10", "2026-03-10")
    assert _marco(conn) == [("02", "tirar o lixo"), ("10", "lixo grande"), ("16", "tirar o lixo"), ("23", "tirar o lixo"), ("30", "tirar o lixo")]


def test_este_e_os_proximos_comeca_outra_serie_e_a_de_antes_acaba_na_vespera(conn, hoje):
    serie = _criar(conn, repete="FREQ=WEEKLY;BYDAY=MO,TH")
    _apagar(conn, serie, "so", "2026-03-19")
    nova = _mudar(conn, serie, "proximos", "2026-03-12", titulo="lixo")
    assert nova["de"] == "2026-03-12"
    assert _marco(conn) == [("02", "tirar o lixo"), ("05", "tirar o lixo"), ("09", "tirar o lixo"),
                            ("12", "lixo"), ("16", "lixo"), ("23", "lixo"), ("26", "lixo"), ("30", "lixo")]


@pytest.mark.parametrize(("pedido", "tocada", "para", "dias"), [
    ({"repete": "FREQ=WEEKLY;BYDAY=MO,WE"}, "2026-03-11", "2026-03-12", ["02", "05", "09", "12", "16", "19", "23", "26", "30"]),   # only that day of the week
    ({"repete": "FREQ=WEEKLY;BYDAY=MO,WE"}, "2026-03-09", "2026-03-12", ["04", "05", "11", "12", "18", "19", "25", "26"]),
    ({"repete": "FREQ=WEEKLY;BYDAY=MO,WE"}, "2026-03-09", "2026-03-11", ["04", "11", "18", "25"]),
    ({"repete": "FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,SA"}, "2026-03-07", "2026-03-08", ["08", "09", "22", "23"]),   # another week: all go to it
    ({"repete": "FREQ=WEEKLY;BYDAY=MO,FR;UNTIL=20260324"}, "2026-03-20", "2026-03-21", ["02", "07", "09", "14", "16", "21", "23"]),
    ({"repete": "FREQ=DAILY;INTERVAL=5;UNTIL=20260318"}, "2026-03-07", "2026-03-06", ["01", "06", "11", "16"]),   # as many as before
    ({"repete": "FREQ=WEEKLY;UNTIL=20260320"}, "2026-03-16", "2026-03-17", ["03", "10", "17"]),
    ({"de": "2026-01-30", "repete": "FREQ=MONTHLY"}, "2026-04-30", "2026-05-01", ["01"]),
    ({"de": "2026-01-15", "repete": "FREQ=MONTHLY"}, "2026-02-15", "2026-03-01", ["01"]),
    ({"de": "2026-01-31", "repete": "FREQ=MONTHLY"}, "2026-02-28", "2026-02-27", ["27"]),
    ({"de": "2025-02-28", "repete": "FREQ=YEARLY"}, "2026-02-28", "2026-03-31", ["31"]),
], ids=str)
@pytest.mark.usefixtures("hoje")
def test_todos_com_outro_dia_leva_a_serie_junto(conn, pedido, tocada, para, dias):
    _mudar(conn, _criar(conn, **pedido), "todos", tocada, de=para)
    assert [dia for dia, _ in _marco(conn)] == dias
    assert para in [ocorrencia for _, _, ocorrencia, _ in _lidos(conn, para, para)]


@pytest.mark.parametrize("alcance", ["proximos", "todos"])
def test_o_que_saiu_da_serie_nao_volta_quando_ela_muda_de_dia(conn, hoje, alcance):
    serie = _criar(conn)
    _apagar(conn, serie, "so", "2026-03-16")
    _mudar(conn, serie, "so", "2026-03-23", titulo="lixo grande", de="2026-03-26")
    _mudar(conn, serie, alcance, "2026-03-09", de="2026-03-10")
    assert _marco(conn)[1:] == [("10", "tirar o lixo"), ("26", "lixo grande"), ("31", "tirar o lixo")]


@pytest.mark.parametrize(("regra", "tocada", "para", "dias"), [
    ("FREQ=WEEKLY;BYDAY=TU,TH", "2026-03-12", "2026-03-09", ["03", "05", "09", "10", "16", "17", "23", "24", "30", "31"]),
    ("FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,SA", "2026-03-07", "2026-03-08", ["02", "08", "22", "23"]),
    ("FREQ=WEEKLY;BYDAY=MO,FR;UNTIL=20260324", "2026-03-16", "2026-03-21", ["02", "06", "09", "13", "20", "21", "28"]),
], ids=str)
@pytest.mark.usefixtures("hoje")
def test_os_proximos_com_outro_dia_nao_ganham_dia_nenhum(conn, regra, tocada, para, dias):
    _mudar(conn, _criar(conn, repete=regra), "proximos", tocada, de=para)
    assert [dia for dia, _ in _marco(conn)] == dias


def test_a_regra_nova_so_guarda_o_que_saiu_dos_dias_dela(conn, hoje):
    cortada = _criar(conn)
    _apagar(conn, cortada, "proximos", "2026-03-16")
    _mudar(conn, cortada, "todos", SEGUNDA, repete="FREQ=WEEKLY")
    assert [dia for dia, _ in _marco(conn)] == ["02", "09", "16", "23", "30"]
    _apagar(conn, cortada, "so", "2026-03-16")
    _apagar(conn, cortada, "so", "2026-03-30")
    _mudar(conn, cortada, "todos", SEGUNDA, repete="FREQ=WEEKLY;INTERVAL=4")
    assert [dia for dia, _ in _marco(conn)] == ["02"]
    hoje("2026-03-20")
    assert _atrasados(conn, "2026-03-20") == [SEGUNDA]


@pytest.mark.parametrize("alcance", ["so", "proximos"])
def test_o_que_sai_da_serie_leva_a_etiqueta_que_volta_com_ela(conn, hoje, alcance):
    etiquetas.criar(conn, {"id": "e" * 32, "nome": "casa", "cor": etiquetas.CORES[0]}, "p1")
    serie = _criar(conn, etiqueta_id="e" * 32)
    apagada = etiquetas.apagar(conn, "e" * 32, {}, "p1")
    assert _mudar(conn, serie, alcance, "2026-03-09", titulo="x")["etiqueta_id"] is None
    itens.desfazer(conn, apagada["op_id"], "p1")
    assert {item["etiqueta_id"] for dia in itens.dias(conn, SEGUNDA, "2026-03-20", "p1")["dias"] for item in dia["itens"]} == {"e" * 32}


def test_o_que_saiu_nao_conta_mais_quando_a_serie_para_e_volta_a_se_repetir(conn, hoje):
    serie = _criar(conn)
    _apagar(conn, serie, "so", "2026-03-09")
    _mudar(conn, serie, "todos", SEGUNDA, repete=None)
    itens.mudar(conn, serie["id"], {"repete": "FREQ=WEEKLY"}, "p1", CASA)
    assert [dia for dia, _ in _marco(conn)] == ["02", "09", "16", "23", "30"]


def test_a_ocorrencia_levada_para_um_dia_que_tinha_saido_fica_nele(conn, hoje):
    serie = _criar(conn, repete="FREQ=WEEKLY;BYDAY=MO,WE")
    _apagar(conn, serie, "so", "2026-03-11")
    _mudar(conn, serie, "todos", "2026-03-09", de="2026-03-11")
    assert [dia for dia, _ in _marco(conn)] == ["04", "11", "18", "25"]


@pytest.mark.parametrize("de", ["0001-01-01", "9999-12-31"])
@pytest.mark.parametrize("novos", [{}, {"repete": "FREQ=DAILY"}], ids=str)
def test_a_serie_nao_vai_para_longe_demais(conn, hoje, de, novos):
    serie = _criar(conn)
    with pytest.raises(Invalido):
        _mudar(conn, serie, "todos", "2026-03-09", de=de, **novos)


def test_o_ultimo_dia_do_calendario_se_le_com_uma_serie_sem_fim(conn, hoje):
    _criar(conn, ate="2026-03-04")
    assert _lidos(conn, "9999-12-20", "9999-12-31") == []


def test_todos_com_outros_dias_da_semana_recomeca_no_primeiro_deles(conn, hoje):
    serie = _criar(conn)
    _mudar(conn, serie, "todos", "2026-03-16", repete="FREQ=WEEKLY;BYDAY=FR")
    assert [dia for dia, _ in _marco(conn)] == ["06", "13", "20", "27"]


@pytest.mark.parametrize(("alcance", "dias"), [("proximos", ["02", "09", "16"]), ("todos", ["16"])])
def test_parar_de_repetir_deixa_o_item_na_ocorrencia_tocada(conn, hoje, alcance, dias):
    serie = _criar(conn)
    assert _mudar(conn, serie, alcance, "2026-03-16", repete=None)["repete"] is None
    assert [dia for dia, _ in _marco(conn)] == dias


def test_partida_em_28_de_fevereiro_a_serie_do_dia_31_segue_no_dia_31(conn, hoje):
    serie = _criar(conn, de="2026-01-31", repete="FREQ=MONTHLY")
    _mudar(conn, serie, "proximos", "2026-02-28", titulo="aluguel")
    assert _marco(conn) == [("31", "aluguel")]


@pytest.mark.parametrize(("alcance", "dias"), [("so", ["02", "16", "23", "30"]), ("proximos", ["02"]), ("todos", [])])
def test_apagar_com_cada_alcance(conn, hoje, alcance, dias):
    _apagar(conn, _criar(conn), alcance, "2026-03-09")
    assert [dia for dia, _ in _marco(conn)] == dias


def test_a_serie_que_perde_a_ultima_ocorrencia_some_e_desfazer_a_traz(conn, hoje):
    serie = _criar(conn, repete="FREQ=WEEKLY;UNTIL=20260309")
    _apagar(conn, serie, "so", SEGUNDA)
    ultima = _apagar(conn, serie, "so", "2026-03-09")
    with pytest.raises(NaoExiste):
        itens.mudar(conn, serie["id"], {"titulo": "x"}, "p1", CASA)
    itens.desfazer(conn, ultima["op_id"], "p1")
    assert _marco(conn) == [("09", "tirar o lixo")]


def test_uma_mudanca_na_serie_pede_o_alcance_e_uma_ocorrencia_que_ela_tem(conn, hoje):
    serie = _criar(conn)
    for faltando in ({}, {"alcance": "so"}, {"ocorrencia": SEGUNDA}, {"alcance": "este", "ocorrencia": SEGUNDA}):
        with pytest.raises(Invalido):
            itens.mudar(conn, serie["id"], {"titulo": "x"} | faltando, "p1", CASA)
        with pytest.raises(Invalido):
            itens.apagar(conn, serie["id"], faltando, "p1")
    _apagar(conn, serie, "so", "2026-03-09")
    for dia in ("2026-03-09", "2026-03-10", "2026-02-23"):
        with pytest.raises(Conflito):
            _mudar(conn, serie, "so", dia, titulo="x")
        with pytest.raises(Conflito):
            _marcar(conn, serie, dia)
    parado = _criar(conn, repete=None)
    with pytest.raises(Conflito):   # the other person made it stop repeating
        _mudar(conn, parado, "so", SEGUNDA, titulo="x")
    with pytest.raises(Invalido):
        _mudar(conn, serie, "so", SEGUNDA, repete="FREQ=DAILY")


def test_a_mesma_mudanca_mandada_de_novo_responde_o_mesmo_item(conn, hoje):
    serie = _criar(conn, repete="FREQ=WEEKLY;UNTIL=20260302")   # its only occurrence leaves it, and it is gone
    pedido = {"alcance": "so", "ocorrencia": SEGUNDA, "titulo": "lixo", "op_id": "f" * 32}
    primeira = itens.mudar(conn, serie["id"], pedido, "p1", CASA)
    assert itens.mudar(conn, serie["id"], pedido, "p1", CASA) == primeira
    assert _marco(conn) == [("02", "lixo")]


def test_o_op_id_que_e_de_outro_item_e_recusado(conn, hoje):
    outro, item, serie = _criar(conn, repete=None), _criar(conn, repete=None), _criar(conn)
    salvo = _linhas(conn)
    with pytest.raises(Conflito):
        _mudar(conn, serie, "so", SEGUNDA, quem="p2", titulo="x", op_id=outro["id"])
    with pytest.raises(Conflito):
        itens.mudar(conn, item["id"], {"titulo": "x", "op_id": outro["id"]}, "p2", CASA)
    assert _linhas(conn) == salvo


def test_cada_ocorrencia_se_marca_sozinha_e_a_marca_vai_com_ela(conn, hoje):
    serie = _criar(conn)
    hoje("2026-03-09")
    _marcar(conn, serie, "2026-03-09")
    assert [feito for *_, feito in _lidos(conn, "2026-03-01", "2026-03-31")] == [False, True, False, False, False]
    for alcance in ("so", "proximos", "todos"):   # its day does not change once it is done
        with pytest.raises(Conflito):
            _mudar(conn, serie, alcance, "2026-03-09", de="2026-03-10")
    nova = _mudar(conn, serie, "proximos", "2026-03-09", titulo="lixo")
    _mudar(conn, nova, "so", "2026-03-09", titulo="lixo grande")
    assert [(titulo, feito) for _, titulo, _, feito in _lidos(conn, "2026-03-01", "2026-03-16")] == [
        ("tirar o lixo", False), ("lixo grande", True), ("lixo", False)]


def test_a_ocorrencia_feita_depois_aparece_tambem_no_dia_em_que_foi_feita(conn, hoje):
    serie = _criar(conn, repete="FREQ=MONTHLY")
    hoje("2026-03-20")
    _marcar(conn, serie, SEGUNDA)
    assert _lidos(conn, "2026-03-19", "2026-03-21") == [("2026-03-20", "tirar o lixo", SEGUNDA, True)]


def test_a_serie_diaria_perdida_tres_vezes_nao_da_atrasado(conn, hoje):
    serie = _criar(conn, repete="FREQ=DAILY")
    hoje("2026-03-05")
    assert _atrasados(conn, "2026-03-05") == []
    _marcar(conn, serie, "2026-03-05")   # it does not bring up yesterday's
    assert _atrasados(conn, "2026-03-05") == []


@pytest.mark.parametrize("sair", ["marcar", "apagar", "mudar", "apagar os próximos"])
def test_a_mensal_perdida_da_um_atrasado_so_e_nao_puxa_o_do_mes_antes(conn, hoje, sair):
    serie = _criar(conn, de="2026-01-10", repete="FREQ=MONTHLY")
    hoje("2026-03-20")
    assert _atrasados(conn, "2026-03-20") == ["2026-03-10"]
    {"marcar": lambda: _marcar(conn, serie, "2026-03-10"), "apagar": lambda: _apagar(conn, serie, "so", "2026-03-10"),
     "mudar": lambda: _mudar(conn, serie, "so", "2026-03-10", de="2026-03-25"),
     "apagar os próximos": lambda: _apagar(conn, serie, "proximos", "2026-03-10")}[sair]()
    assert _atrasados(conn, "2026-03-20") == []


def test_uma_serie_partida_da_os_mesmos_atrasados_que_inteira(conn, hoje):
    """The half that ended counts only until the day the other one starts."""
    serie = _criar(conn, repete="FREQ=WEEKLY")
    hoje("2026-03-04")
    _mudar(conn, serie, "proximos", "2026-03-09", titulo="lixo")
    for dia, atrasados in (("2026-03-08", [SEGUNDA]), ("2026-03-09", []), ("2026-03-12", ["2026-03-09"])):
        hoje(dia)
        assert _atrasados(conn, dia) == atrasados


def test_a_serie_que_virou_compromisso_nao_mostra_o_que_foi_feito(conn, hoje):
    serie = _criar(conn, ate="2026-03-04")
    _marcar(conn, serie, SEGUNDA)
    _mudar(conn, serie, "todos", "2026-03-09", tipo="compromisso")
    assert _lidos(conn, SEGUNDA, "2026-03-05") == [(dia, "tirar o lixo", SEGUNDA, False) for dia in (SEGUNDA, "2026-03-03", "2026-03-04")]


def test_depois_de_feito_vai_para_hoje_mais_os_dias_e_desmarcar_o_traz_de_volta(conn, hoje):
    item = _criar(conn, ate="2026-03-03", repete=None, depois_de_feito=3)
    hoje("2026-03-06")
    assert _atrasados(conn, "2026-03-06") == [SEGUNDA]
    feito = _marcar(conn, item, SEGUNDA)
    assert feito["mudou"] is True
    assert _lidos(conn, "2026-03-01", "2026-03-31") == [
        ("2026-03-06", "tirar o lixo", "2026-03-06", True), ("2026-03-09", "tirar o lixo", "2026-03-09", False), ("2026-03-10", "tirar o lixo", "2026-03-09", False)]
    with pytest.raises(Conflito):   # the other phone still showed the old day
        _marcar(conn, item, SEGUNDA, quem="p2")
    with pytest.raises(Conflito):   # two of it on the same day
        itens.mudar(conn, item["id"], {"de": "2026-03-06"}, "p1", CASA)
    assert _marcar(conn, item, "2026-03-09", feito=False)["mudou"] is False
    _marcar(conn, item, "2026-03-06", feito=False)
    assert _lidos(conn, "2026-03-01", "2026-03-31") == [(dia, "tirar o lixo", "2026-03-06", False) for dia in ("2026-03-06", "2026-03-07")]


def test_depois_de_feito_so_a_ultima_vez_se_desmarca_e_desfazer_devolve_o_dia(conn, hoje):
    item = _criar(conn, repete=None, depois_de_feito=2)
    _marcar(conn, item, SEGUNDA)
    hoje("2026-03-04")
    salvo = _linhas(conn)
    segunda_vez = _marcar(conn, item, "2026-03-04")
    with pytest.raises(Conflito):
        _marcar(conn, item, SEGUNDA, feito=False)
    itens.desfazer(conn, segunda_vez["op_id"], "p1")
    assert _linhas(conn) == salvo


def test_a_serie_escondida_nao_chega_ao_outro_e_o_carimbo_dele_nao_muda(conn, hoje):
    visivel = _criar(conn, titulo="mercado")

    def visto():
        return _marco(conn, "p2"), itens.carimbo(conn, "p2")
    antes = visto()
    serie = _criar(conn, escondido=True)
    _marcar(conn, serie, SEGUNDA)
    _apagar(conn, serie, "so", "2026-03-09")
    _mudar(conn, serie, "proximos", "2026-03-16", titulo="x")
    assert visto() == antes
    for mudar in (lambda: _mudar(conn, serie, "so", SEGUNDA, "p2", titulo="x"), lambda: _apagar(conn, serie, "todos", SEGUNDA, "p2")):
        with pytest.raises(NaoExiste):
            mudar()
    for alcance in ("so", "proximos"):   # and what is seen moves the stamp
        _apagar(conn, visivel, alcance, "2026-03-23" if alcance == "so" else "2026-03-30")
        assert itens.carimbo(conn, "p2") != antes[1]


def test_o_item_que_o_outro_escondeu_depois_de_sair_da_serie_nao_se_desfaz(conn, hoje):
    """404, and not that it changed: for who made the change it is no longer there."""
    novo = _mudar(conn, _criar(conn, dono=None), "so", SEGUNDA, titulo="x")
    itens.mudar(conn, novo["id"], {"dono": "p2", "escondido": True}, "p2", CASA)
    with pytest.raises(NaoExiste):
        itens.desfazer(conn, novo["op_id"], "p1")


def test_as_rotas_levam_a_repeticao_e_o_alcance(banco):
    casa = Cliente()
    serie = casa.post("/api/calendario/itens", json={"tipo": "afazer", "titulo": "lixo", "de": SEGUNDA, "repete": "FREQ=WEEKLY"}, auth=ANA).json()
    url = f"/api/calendario/itens/{serie['id']}"
    assert casa.patch(url, json={"titulo": "x"}, auth=ANA).status_code == 422
    novo = casa.patch(url, json={"titulo": "x", "alcance": "so", "ocorrencia": SEGUNDA}, auth=ANA)
    assert (novo.status_code, novo.json()["repete"]) == (200, None)
    assert casa.patch(url, json={"titulo": "x", "alcance": "so", "ocorrencia": SEGUNDA}, auth=ANA).status_code == 409
    assert casa.delete(url, params={"alcance": "proximos", "ocorrencia": "2026-03-16"}, auth=ANA).status_code == 200
    dias = casa.get(f"/api/calendario/dias?de={SEGUNDA}&ate=2026-03-31", auth=ANA).json()["dias"]
    assert [(dia["dia"], i["titulo"]) for dia in dias for i in dia["itens"]] == [(SEGUNDA, "x"), ("2026-03-09", "lixo")]
    volta = {"tipo": "afazer", "titulo": "regar", "de": SEGUNDA, "depois_de_feito": 3}
    assert casa.post("/api/calendario/itens", json=volta, auth=ANA).json()["depois_de_feito"] == 3
    assert casa.post("/api/calendario/itens", json=volta | {"depois_de_feito": "3"}, auth=ANA).status_code == 422


# --- Whatever the series and what was done to it before ---

_MUDANCAS = st.lists(st.tuples(st.sampled_from(["marcar", "so", "proximos", "todos", "tirar so", "tirar proximos"]), st.integers(0, 40),
                               st.sampled_from([{"titulo": "outro"}, {"de": 1}, {"de": -2}, {"repete": "FREQ=DAILY;INTERVAL=2"}, {"repete": None}])), max_size=4)


@st.composite
def _series(draw):
    regra, de = draw(_regras().filter(lambda pedida: pedida[1].year == 2026))
    tipo = draw(st.sampled_from(itens.TIPOS))
    return {"tipo": tipo, "titulo": "série", "de": de.isoformat(), "ate": (de + timedelta(days=draw(st.integers(0, 3)))).isoformat(), "repete": regra}


def _uma_ocorrencia(conn, qual):
    """An item that repeats and one of its first occurrences, or None when nothing repeats any more."""
    series = [linha for linha in conn.execute("SELECT id, de, repeticao FROM calendario_itens WHERE repeticao LIKE 'FREQ=%' ORDER BY id")]
    if not series:
        return None
    item_id, de, regra = series[qual % len(series)]
    primeiro = date.fromisoformat(de)
    fora = {dia for (dia,) in conn.execute("SELECT ocorrencia FROM calendario_excecoes WHERE item_id = ?", (item_id,))}
    dias = [dia.isoformat() for dia in repeticao.dias(regra, primeiro, primeiro, primeiro + timedelta(days=12000)) if dia.isoformat() not in fora]
    return {"id": item_id}, dias[qual % min(len(dias), 5)]


def _fazer(conn, mudanca):
    """The change, when it is not refused, and the occurrence it was asked on."""
    como, qual, novos = mudanca
    achada = _uma_ocorrencia(conn, qual)
    if achada is None:
        return None
    item, dia = achada
    if "de" in novos:
        novos = {"de": (date.fromisoformat(dia) + timedelta(days=novos["de"])).isoformat()}
    if como == "so":
        novos = {campo: valor for campo, valor in novos.items() if campo != "repete"} or {"titulo": "só este"}
    with suppress(Conflito, Invalido):
        if como == "marcar":
            return _marcar(conn, item, dia), dia
        if como.startswith("tirar"):
            return _apagar(conn, item, como.removeprefix("tirar "), dia), dia
        return _mudar(conn, item, como, dia, **novos), dia
    return None


@given(_series(), _MUDANCAS, st.integers(-5, 60), st.integers(0, itens.LIMITE_DIAS - 1))
def test_um_intervalo_e_a_uniao_dos_dias_dele(pedido, mudancas, depois, quantos):
    with closing(sqlite3.connect(":memory:")) as conn:
        itens.criar(conn, pedido, "p1", CASA)
        for mudanca in mudancas:
            _fazer(conn, mudanca)
        dias = [(date.fromisoformat(pedido["de"]) + timedelta(days=depois + n)).isoformat() for n in range(quantos + 1)]
        assert itens.dias(conn, dias[0], dias[-1], "p1")["dias"] == [itens.dias(conn, dia, dia, "p1")["dias"][0] for dia in dias]


@given(_series(), _MUDANCAS, _MUDANCAS.filter(bool))
def test_desfazer_devolve_a_serie_igual(pedido, antes, mudancas):
    with closing(sqlite3.connect(":memory:")) as conn:
        itens.criar(conn, pedido, "p1", CASA)
        for mudanca in antes:
            _fazer(conn, mudanca)
        salvo, feita = _linhas(conn), _fazer(conn, mudancas[0])
        if feita is not None:
            itens.desfazer(conn, feita[0]["op_id"], "p1")
        assert _linhas(conn) == salvo


@given(_series(), _MUDANCAS, st.integers(0, 40), st.sampled_from([{"titulo": "outro"}, {"de": 3}, {"repete": "FREQ=DAILY"}, {"repete": None}, "tirar"]))
def test_este_e_os_proximos_nao_muda_nada_do_que_vem_antes(pedido, antes, qual, novos):
    """Read as the days show it, but for the rule, which now has an end."""
    with closing(sqlite3.connect(":memory:")) as conn:
        itens.criar(conn, pedido, "p1", CASA)
        for mudanca in antes:
            _fazer(conn, mudanca)
        achada = _uma_ocorrencia(conn, qual)
        if achada is None:
            return
        vespera = date.fromisoformat(achada[1]) - timedelta(days=1)

        def lido():
            dias = itens.dias(conn, (vespera - timedelta(days=40)).isoformat(), vespera.isoformat(), "p1")["dias"]
            return [(dia["dia"], [i | {"repete": None} for i in dia["itens"]]) for dia in dias]

        salvo = lido()
        _fazer(conn, ("tirar proximos", qual, {}) if novos == "tirar" else ("proximos", qual, novos))
        assert lido() == salvo


@given(_series(), _MUDANCAS, st.integers(0, 40), st.integers(-40, 40), st.sampled_from(["proximos", "todos"]))
def test_a_ocorrencia_levada_para_outro_dia_esta_nele(pedido, antes, qual, andou, alcance):
    with closing(sqlite3.connect(":memory:")) as conn:
        itens.criar(conn, pedido, "p1", CASA)
        for mudanca in antes:
            _fazer(conn, mudanca)
        achada = _uma_ocorrencia(conn, qual)
        if achada is None:
            return
        item, dia = achada
        para = (date.fromisoformat(dia) + timedelta(days=andou)).isoformat()
        try:
            novo = _mudar(conn, item, alcance, dia, de=para, tipo="compromisso", titulo="levado")
        except Conflito:   # it was done
            return
        assert ("levado", para, novo["id"]) in [(i["titulo"], i["ocorrencia"], i["id"]) for i in itens.dias(conn, para, para, "p1")["dias"][0]["itens"]]
