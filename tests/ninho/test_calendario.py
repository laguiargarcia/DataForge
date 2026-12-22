"""The calendar (df-8j22x.16, docs/architecture-v2/calendar.md): its routes under /api/calendario, behind the
login, saving in the app database named by NINHO_BANCO. Items and people are invented."""
import json
import sqlite3
import threading
from contextlib import closing, suppress
from datetime import UTC, date, datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ninho.calendario import itens
from ninho.servidor import banco as banco_do_app
from ninho.servidor import pessoas
from tests.ninho.conftest import ANA, BETO, IDS, Cliente

DIA = "2026-03-10"
ID = "0123456789abcdef0123456789abcdef"
ROTAS = [("get", f"/api/calendario/dias?de={DIA}&ate={DIA}", None), ("get", "/api/calendario/carimbo", None),
         ("post", "/api/calendario/itens", {"tipo": "afazer", "titulo": "regar as plantas"})]


@pytest.fixture
def calendario(banco):
    """The server on an app database of its own, with ana and beto, who both have the calendar."""
    return Cliente()


def _pedir_criar(calendario, auth=ANA, **pedido):
    return calendario.post("/api/calendario/itens", json={"tipo": "afazer", "titulo": "regar as plantas"} | pedido, auth=auth)


def _criar(calendario, auth=ANA, **pedido):
    r = _pedir_criar(calendario, auth, **pedido)
    assert r.status_code == 201, r.text
    return r.json()


def _dias(calendario, de=DIA, ate=DIA, auth=ANA):
    r = calendario.get(f"/api/calendario/dias?de={de}&ate={ate}", auth=auth)
    assert r.status_code == 200, r.text
    return r.json()["dias"]


def _titulos(calendario, de=DIA, ate=DIA, auth=ANA):
    return {dia["dia"]: [i["titulo"] for i in dia["itens"]] for dia in _dias(calendario, de, ate, auth)}


def _carimbo(calendario, auth=ANA):
    r = calendario.get("/api/calendario/carimbo", auth=auth)
    assert r.status_code == 200, r.text
    return r.json()["carimbo"]


@pytest.mark.parametrize(("metodo", "caminho", "corpo"), ROTAS)
def test_toda_rota_pede_sessao_e_o_modulo(calendario, banco, metodo, caminho, corpo):
    assert calendario.request(metodo, caminho, json=corpo).status_code == 401
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_modulos(conn, BETO, ["lista"])
    assert calendario.request(metodo, caminho, json=corpo, auth=BETO).status_code == 403


@pytest.mark.parametrize(("metodo", "caminho", "corpo"), ROTAS)
def test_sem_ninho_banco_e_503(calendario, monkeypatch, metodo, caminho, corpo):
    monkeypatch.delenv("NINHO_BANCO")
    assert calendario.request(metodo, caminho, json=corpo, auth=ANA).status_code == 503


@pytest.mark.parametrize(("pedido", "lido"), [
    ({"tipo": "compromisso", "de": DIA, "inicio": "09:00", "fim": "10:30"}, {"ate": DIA, "inicio": "09:00", "fim": "10:30"}),
    ({"tipo": "compromisso", "de": DIA}, {"ate": DIA, "inicio": None, "fim": None}),   # no hours: the whole day
    ({"tipo": "afazer", "de": DIA}, {"ate": DIA, "inicio": None, "fim": None}),
    ({"tipo": "lembrete", "de": DIA, "ate": "2026-03-12"}, {"ate": "2026-03-12", "inicio": None, "fim": None}),
], ids=["compromisso", "compromisso de dia inteiro", "afazer", "lembrete de período"])
def test_cada_tipo_se_cria_e_se_le(calendario, pedido, lido):
    criado = _criar(calendario, titulo="  consulta  ", **pedido)
    assert criado == {"id": criado["id"], "tipo": pedido["tipo"], "titulo": "consulta", "de": DIA, "dono": IDS["ana"],
                      "escondido": False} | lido
    assert len(criado["id"]) == 32
    assert _dias(calendario) == [{"dia": DIA, "itens": [criado | {"ocorrencia": DIA}]}]


def test_um_dia_sem_nada_vem_vazio_e_um_item_so_vem_no_dia_dele(calendario):
    _criar(calendario, de=DIA)
    assert _titulos(calendario, "2026-03-09", "2026-03-11") == {"2026-03-09": [], DIA: ["regar as plantas"], "2026-03-11": []}


@pytest.mark.parametrize("tipo", itens.TIPOS)
def test_um_item_de_periodo_vem_em_todos_os_dias_dele(calendario, tipo):
    """A Friday to Sunday trip, asked for from the day before to the day after and from its middle."""
    _criar(calendario, tipo=tipo, titulo="viagem", de="2026-03-13", ate="2026-03-15")
    com = [dia["dia"] for dia in _dias(calendario, "2026-03-12", "2026-03-16") if dia["itens"]]
    assert com == ["2026-03-13", "2026-03-14", "2026-03-15"]
    assert [i["ocorrencia"] for i in _dias(calendario, "2026-03-14", "2026-03-14")[0]["itens"]] == ["2026-03-13"]


def test_um_afazer_sem_data_se_cria_e_nao_vem_em_dia_nenhum(calendario):
    criado = _criar(calendario)
    assert (criado["de"], criado["ate"]) == (None, None)
    assert _titulos(calendario) == {DIA: []}


def test_a_ordem_do_dia(calendario):
    """Reminders, to-dos, whole-day compromissos, then the hours: created in the opposite order."""
    _criar(calendario, tipo="compromisso", titulo="jantar", de=DIA, inicio="19:00", fim="21:00")
    _criar(calendario, tipo="compromisso", titulo="dentista", de=DIA, inicio="09:00", fim="10:00")
    _criar(calendario, tipo="compromisso", titulo="viagem", de=DIA, ate="2026-03-11")
    _criar(calendario, tipo="afazer", titulo="pagar a luz", de=DIA)
    _criar(calendario, tipo="lembrete", titulo="aniversário", de=DIA)
    assert _titulos(calendario) == {DIA: ["aniversário", "pagar a luz", "viagem", "dentista", "jantar"]}


@pytest.mark.parametrize(("ate", "fim", "em"), [
    ("2026-03-11", "00:30", [DIA, "2026-03-11"]),
    ("2026-03-11", "20:00", [DIA, "2026-03-11"]),
    ("2026-03-11", "00:00", [DIA]),   # it ends as the day begins: that day is not one of its own
    ("2026-03-12", "00:00", [DIA, "2026-03-11"]),
    ("2026-03-12", "08:00", [DIA, "2026-03-11", "2026-03-12"]),
])
def test_um_compromisso_que_passa_da_meia_noite_vem_em_cada_dia_que_toca(calendario, ate, fim, em):
    criado = _criar(calendario, tipo="compromisso", titulo="jantar", de=DIA, ate=ate, inicio="20:00", fim=fim)
    assert (criado["de"], criado["ate"], criado["inicio"], criado["fim"]) == (DIA, ate, "20:00", fim)
    lidos = _dias(calendario, "2026-03-09", "2026-03-13")
    assert [dia["dia"] for dia in lidos if dia["itens"]] == em
    assert all(dia["itens"] == [criado | {"ocorrencia": DIA}] for dia in lidos if dia["itens"])
    assert [dia["dia"] for dia in _dias(calendario, ate, ate) if dia["itens"]] == [dia for dia in em if dia == ate]


def test_o_que_comecou_num_dia_anterior_vem_antes_dos_que_comecam_no_dia(calendario):
    """After the whole days, and by when each began, not by the hour alone."""
    _criar(calendario, tipo="compromisso", titulo="café", de="2026-03-11", inicio="07:00", fim="08:00")
    _criar(calendario, tipo="compromisso", titulo="voo", de=DIA, ate="2026-03-11", inicio="23:00", fim="06:00")
    _criar(calendario, tipo="compromisso", titulo="plantão", de="2026-03-09", ate="2026-03-11", inicio="23:30", fim="09:00")
    _criar(calendario, tipo="compromisso", titulo="feriado", de="2026-03-11")
    assert _titulos(calendario, DIA, "2026-03-11") == {DIA: ["plantão", "voo"], "2026-03-11": ["feriado", "plantão", "voo", "café"]}


@pytest.mark.parametrize("pedido", [
    {"tipo": "compromisso", "de": DIA, "inicio": "09:00"},
    {"tipo": "compromisso", "de": DIA, "fim": "10:00"},
    {"tipo": "compromisso", "de": DIA, "inicio": "10:00", "fim": "10:00"},
    {"tipo": "compromisso", "de": DIA, "inicio": "10:00", "fim": "09:00"},
    {"tipo": "compromisso", "de": DIA, "inicio": "9:00", "fim": "10:00"},
    {"tipo": "compromisso", "de": DIA, "inicio": "09:00", "fim": "24:00"},
    {"tipo": "compromisso", "de": DIA, "inicio": "09:00", "fim": "1\N{ARABIC-INDIC DIGIT ZERO}:00"},
    {"tipo": "compromisso", "de": DIA, "inicio": "20:00", "fim": "00:00"},   # midnight of which day? without ate, the same one
    {"tipo": "compromisso", "de": DIA, "ate": "2026-03-11", "inicio": "20:00"},
    {"tipo": "compromisso", "de": DIA, "ate": "2026-03-09", "inicio": "09:00", "fim": "10:00"},
    {"tipo": "compromisso"}, {"tipo": "lembrete"},
    {"tipo": "afazer", "de": DIA, "inicio": "09:00", "fim": "10:00"},
    {"tipo": "lembrete", "de": DIA, "inicio": "09:00", "fim": "10:00"},
    {"ate": DIA}, {"de": DIA, "ate": "2026-03-09"},
    {"de": "2026-02-30"}, {"de": "20260310"}, {"de": "2026-W11-2"}, {"de": ""}, {"de": DIA, "ate": "amanhã"},
    {"tipo": "plano"}, {"titulo": ""}, {"titulo": "   "}, {"titulo": "x" * (itens.LIMITE + 1)}, {"titulo": "a\nb"},
    {"dono": "ninguem"}, {"id": "x"}, {"id": ID.upper()}, {"id": f"{ID}0"}, {"prazo": DIA}, {"escondido": 1},
], ids=str)
def test_um_item_que_nao_vale_e_422_e_nada_fica(calendario, pedido):
    vazio = _carimbo(calendario)
    assert _pedir_criar(calendario, **pedido).status_code == 422
    assert _carimbo(calendario) == vazio


def test_a_recusa_de_uma_hora_so_diz_o_que_falta(calendario):
    r = _pedir_criar(calendario, tipo="compromisso", de=DIA, inicio="09:00")
    assert r.json() == {"detail": "um compromisso tem as duas horas, inicio e fim, ou nenhuma (dia inteiro)"}


def test_titulo_com_meio_caractere_e_422(calendario):
    """A lone surrogate, which SQLite cannot store: json.dumps sends it escaped, and it gets as far as the rules."""
    corpo = json.dumps({"tipo": "afazer", "titulo": f"a{chr(0xD800)}b"})
    r = calendario.post("/api/calendario/itens", content=corpo, headers={"Content-Type": "application/json"}, auth=ANA)
    assert r.status_code == 422
    assert r.json() == {"detail": f"o título tem de ter de 1 a {itens.LIMITE} caracteres, numa linha só"}


def test_titulo_no_limite_entra(calendario):
    assert _criar(calendario, titulo="x" * itens.LIMITE)["titulo"] == "x" * itens.LIMITE


@pytest.mark.parametrize(("dono", "de_quem"), [({}, IDS["ana"]), ({"dono": None}, None), ({"dono": IDS["beto"]}, IDS["beto"])],
                         ids=["não diz", "dos dois", "do outro"])
def test_de_quem_e_o_item_e_os_dois_o_veem(calendario, dono, de_quem):
    assert _criar(calendario, de=DIA, **dono)["dono"] == de_quem
    assert _dias(calendario) == _dias(calendario, auth=BETO) != [{"dia": DIA, "itens": []}]


def test_o_dono_tem_de_ter_o_calendario(calendario, banco):
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_modulos(conn, BETO, ["lista"])
    assert _pedir_criar(calendario, dono=IDS["beto"]).status_code == 422


def test_o_item_guarda_o_id_feito_no_celular_e_mandado_duas_vezes_vale_uma(calendario):
    criado = _criar(calendario, id=ID, de=DIA)
    assert criado["id"] == ID
    assert _criar(calendario, id=ID, de=DIA) == criado
    assert _titulos(calendario) == {DIA: ["regar as plantas"]}


def test_o_id_de_outro_item_e_409_e_o_item_fica_como_era(calendario):
    _criar(calendario, id=ID, de=DIA, titulo="dentista")
    assert _pedir_criar(calendario, id=ID, de=DIA, titulo="outro").status_code == 409
    assert _titulos(calendario) == {DIA: ["dentista"]}


def test_um_item_escondido_nao_existe_para_a_outra_pessoa(calendario):
    """Not in the days, not in the stamp, and its id, tried by the other, says nothing of what it is."""
    _criar(calendario, de=DIA, titulo="jantar dos dois", dono=None)
    antes = _dias(calendario, auth=BETO), _carimbo(calendario, auth=BETO)
    de_ana = _carimbo(calendario)
    escondido = _criar(calendario, id=ID, de=DIA, titulo="presente surpresa", escondido=True)
    assert escondido["escondido"] is True
    assert _titulos(calendario) == {DIA: ["jantar dos dois", "presente surpresa"]}
    assert _carimbo(calendario) != de_ana
    depois = _dias(calendario, auth=BETO), _carimbo(calendario, auth=BETO)
    assert depois == antes
    r = _pedir_criar(calendario, BETO, id=ID, de=DIA, titulo="presente surpresa", dono=IDS["ana"])
    assert r.status_code == 409
    assert r.json() == {"detail": "já há outro item com esse id"}


def test_o_que_a_outra_pessoa_escondeu_nao_muda_um_byte_do_que_se_le(calendario, banco, monkeypatch):
    """The same visible items at the same instant, with and without items beto hid before and between them:
    ana gets the same days and the same stamp."""
    monkeypatch.setattr(itens, "_agora", lambda: datetime(2026, 3, 10, 12, tzinfo=UTC))

    def lido(com_escondidos):
        with closing(sqlite3.connect(banco)) as conn:
            conn.execute("DROP TABLE IF EXISTS calendario_itens")
        for n, titulo in enumerate(("dentista", "mercado")):
            if com_escondidos:
                _criar(calendario, BETO, id=f"{n:032x}", de=DIA, titulo="presente surpresa", escondido=True)
            _criar(calendario, id=f"{n + 10:032x}", de=DIA, titulo=titulo)
        return [calendario.get(caminho, auth=ANA).content
                for caminho in (f"/api/calendario/dias?de={DIA}&ate={DIA}", "/api/calendario/carimbo")]

    assert lido(com_escondidos=True) == lido(com_escondidos=False)


def test_o_mesmo_item_mandado_duas_vezes_ao_mesmo_tempo_vale_uma(banco, monkeypatch):
    """Each send waits, just before it writes, for the other to get there too. The write transaction of
    ``criar`` lets only one look for the id at a time, so the second finds the item saved and answers it;
    looked for outside it, both would find nothing and the second would break on the id."""
    juntas = threading.Barrier(2, timeout=1)
    agora = itens._agora

    def agora_depois_da_outra():
        with suppress(threading.BrokenBarrierError):
            juntas.wait()
        return agora()

    with banco_do_app.aberto(banco) as conn:   # the tables exist: the two sends only race for the item
        itens.carimbo(conn, "p1")
    monkeypatch.setattr(itens, "_agora", agora_depois_da_outra)
    respostas: list[object] = []

    def mandar():
        with banco_do_app.aberto(banco) as conn:
            try:
                respostas.append(itens.criar(conn, {"id": ID, "tipo": "afazer", "titulo": "regar as plantas"}, "p1", {"p1"}))
            except Exception as erro:   # noqa: BLE001 -- handed to the main thread
                respostas.append(erro)

    envios = [threading.Thread(target=mandar) for _ in range(2)]
    for envio in envios:
        envio.start()
    for envio in envios:
        envio.join(timeout=30)
    assert [r["id"] if isinstance(r, dict) else r for r in respostas] == [ID, ID]
    assert respostas[0] == respostas[1]
    with banco_do_app.aberto(banco) as conn:
        assert conn.execute("SELECT COUNT(*) FROM calendario_itens").fetchone() == (1,)


@pytest.mark.parametrize("dono", [None, IDS["beto"]], ids=["dos dois", "do outro"])
def test_so_se_esconde_um_item_que_e_so_seu(calendario, dono):
    assert _pedir_criar(calendario, dono=dono, escondido=True).status_code == 422


def test_o_carimbo_muda_com_um_item_novo_e_so_com_ele(calendario):
    antes = _carimbo(calendario), _carimbo(calendario, auth=BETO)
    relido = _carimbo(calendario), _carimbo(calendario, auth=BETO)
    assert relido == antes
    _criar(calendario)
    assert _carimbo(calendario) != antes[0]
    assert _carimbo(calendario, auth=BETO) != antes[1]


@pytest.mark.parametrize(("agora", "hoje"), [
    (datetime(2026, 3, 10, 2, 59, tzinfo=UTC), "2026-03-09"), (datetime(2026, 3, 10, 3, 0, tzinfo=UTC), "2026-03-10")])
def test_hoje_e_o_dia_da_casa_nao_o_de_utc(calendario, monkeypatch, agora, hoje):
    monkeypatch.setattr(itens, "_agora", lambda: agora)
    assert calendario.get(f"/api/calendario/dias?de={DIA}&ate={DIA}", auth=ANA).json()["hoje"] == hoje


def test_o_intervalo_vai_ate_a_grade_de_um_mes(calendario):
    ultimo = (date.fromisoformat(DIA) + timedelta(days=itens.LIMITE_DIAS - 1)).isoformat()
    assert len(_dias(calendario, DIA, ultimo)) == itens.LIMITE_DIAS


@pytest.mark.parametrize("intervalo", [
    "", f"de={DIA}", f"ate={DIA}", f"de={DIA}&ate=2026-03-09", f"de={DIA}&ate=2026-04-21", f"de=hoje&ate={DIA}",
    "de=20260310&ate=20260310", "de=0001-01-01&ate=9999-12-31"])
def test_um_intervalo_que_nao_vale_e_422(calendario, intervalo):
    assert calendario.get(f"/api/calendario/dias?{intervalo}", auth=ANA).status_code == 422


def test_as_tabelas_nascem_no_primeiro_uso_com_as_colunas_do_contrato(calendario, banco):
    _criar(calendario, de=DIA)
    with closing(sqlite3.connect(banco)) as conn:
        tabelas = {nome for (nome,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'") if nome.startswith("calendario_")}
        conn.row_factory = sqlite3.Row
        linha = dict(conn.execute("SELECT * FROM calendario_itens").fetchone())
    assert tabelas == {"calendario_itens", "calendario_feitos"}
    assert (linha["fuso"], linha["origem"], linha["id_externo"]) == ("America/Sao_Paulo", "app", None)
    assert (linha["etiqueta_id"], linha["repeticao"]) == (None, None)


_UM_DIA = st.dates(date(2026, 1, 1), date(2026, 3, 1))


@given(st.tuples(_UM_DIA, _UM_DIA).map(sorted), st.tuples(_UM_DIA, st.integers(0, itens.LIMITE_DIAS - 1)))
def test_um_item_vem_nos_dias_pedidos_que_sao_dele_e_em_nenhum_outro(periodo, pedido):
    (de, ate), (primeiro, mais) = periodo, pedido
    pedidos = [primeiro + timedelta(days=n) for n in range(mais + 1)]
    with closing(sqlite3.connect(":memory:")) as conn:
        itens.criar(conn, {"tipo": "afazer", "titulo": "pintar", "de": de.isoformat(), "ate": ate.isoformat()}, "p1", {"p1"})
        lidos = itens.dias(conn, pedidos[0].isoformat(), pedidos[-1].isoformat(), "p1")["dias"]
    assert [d["dia"] for d in lidos] == [d.isoformat() for d in pedidos]
    assert [bool(d["itens"]) for d in lidos] == [de <= d <= ate for d in pedidos]
