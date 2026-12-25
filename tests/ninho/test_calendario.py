"""The calendar (df-8j22x.16, df-8j22x.20, docs/architecture-v2/calendar.md): its routes under /api/calendario, behind the
login, saving in the app database named by NINHO_BANCO. Items and people are invented."""
import sqlite3
import threading
from contextlib import closing, suppress
from datetime import UTC, date, datetime, timedelta

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from ninho.calendario import etiquetas, itens
from ninho.calendario.rotas import rotas
from ninho.servidor import banco as banco_do_app
from ninho.servidor import pessoas
from tests.ninho.conftest import ANA, BETO, IDS, Cliente

DIA = "2026-03-10"
ID = "0123456789abcdef0123456789abcdef"
OP = "f" * 32
TABELAS = {"calendario_itens", "calendario_feitos", "calendario_excecoes", "calendario_etiquetas", "calendario_operacoes"}
AZUL, VERDE = etiquetas.CORES[:2]
ROTAS = [("get", f"/api/calendario/dias?de={DIA}&ate={DIA}", None), ("get", "/api/calendario/carimbo", None),
         ("get", "/api/calendario/sem-data", None),
         ("post", "/api/calendario/itens", {"tipo": "afazer", "titulo": "regar as plantas"}),
         ("patch", f"/api/calendario/itens/{ID}", {"de": DIA}), ("delete", f"/api/calendario/itens/{ID}", None),
         ("put", f"/api/calendario/itens/{ID}/feito", {"ocorrencia": DIA}),
         ("delete", f"/api/calendario/itens/{ID}/feito?ocorrencia={DIA}", None),
         ("get", "/api/calendario/etiquetas", None), ("post", "/api/calendario/etiquetas", {"nome": "casa", "cor": AZUL}),
         ("patch", f"/api/calendario/etiquetas/{ID}", {"nome": "casa"}), ("delete", f"/api/calendario/etiquetas/{ID}", None),
         ("post", "/api/calendario/desfazer", {"op_id": ID})]


@pytest.fixture
def calendario(banco):
    """The server on an app database of its own, with ana and beto, who both have the calendar."""
    return Cliente()


def _pedir_criar(calendario, auth=ANA, **pedido):
    return calendario.post("/api/calendario/itens", json={"tipo": "afazer", "titulo": "regar as plantas"} | pedido, auth=auth)


def _criar(calendario, auth=ANA, **pedido):
    r = _pedir_criar(calendario, auth, **pedido)
    assert r.status_code == 201, r.text
    item = r.json()
    assert item.pop("op_id") == item["id"]
    return item


def _dias(calendario, de=DIA, ate=DIA, auth=ANA):
    r = calendario.get(f"/api/calendario/dias?de={de}&ate={ate}", auth=auth)
    assert r.status_code == 200, r.text
    return r.json()["dias"]


def _sem_data(calendario, auth=ANA):
    r = calendario.get("/api/calendario/sem-data", auth=auth)
    assert r.status_code == 200, r.text
    return r.json()["itens"]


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
                      "etiqueta_id": None, "escondido": False, "repete": None, "depois_de_feito": None} | lido
    assert len(criado["id"]) == 32
    assert _dias(calendario) == [{"dia": DIA, "itens": [criado | {"ocorrencia": DIA, "feito": False}]}]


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


def test_os_sem_data_vem_do_mais_velho_ao_mais_novo_so_os_que_a_pessoa_ve(calendario, monkeypatch):
    monkeypatch.setattr(itens, "_agora", lambda: datetime(2026, 3, 11, 1, tzinfo=UTC))   # still the 10th in the house
    velho = _criar(calendario, titulo="pintar")
    _criar(calendario, titulo="dentista", de=DIA)
    _criar(calendario, titulo="presente surpresa", escondido=True)
    _criar(calendario, BETO, titulo="arrumar a gaveta")
    r = calendario.get("/api/calendario/sem-data", auth=BETO).json()
    assert (r["hoje"], [i["titulo"] for i in r["itens"]]) == (DIA, ["pintar", "arrumar a gaveta"])
    assert r["itens"][0] == velho | {"ocorrencia": None, "feito": False}
    assert [i["titulo"] for i in _sem_data(calendario)] == ["pintar", "presente surpresa", "arrumar a gaveta"]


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
    assert all(dia["itens"] == [criado | {"ocorrencia": DIA, "feito": False}] for dia in lidos if dia["itens"])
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
            for tabela in TABELAS:
                conn.execute(f"DROP TABLE IF EXISTS {tabela}")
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
    assert tabelas == TABELAS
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


# --- Done, overdue, another day and undo (df-8j22x.20) ---

@pytest.fixture
def relogio(monkeypatch):
    """A clock the test moves: ``relogio(day, hour)``, in the time of the house (UTC-3)."""
    def acertar(dia, hora=12):
        instante = datetime.combine(date.fromisoformat(dia), datetime.min.time(), UTC) + timedelta(hours=hora + 3)
        monkeypatch.setattr(itens, "_agora", lambda: instante)
    acertar(DIA)
    return acertar


def _marcar(calendario, item, auth=ANA, **corpo):
    return calendario.put(f"/api/calendario/itens/{item['id']}/feito", json={"ocorrencia": item["de"]} | corpo, auth=auth)


def _desmarcar(calendario, item, auth=ANA, op_id=None):
    params = {campo: valor for campo, valor in (("ocorrencia", item["de"]), ("op_id", op_id)) if valor}
    return calendario.delete(f"/api/calendario/itens/{item['id']}/feito", params=params, auth=auth)


def _mudar_item(calendario, item, auth=ANA, **corpo):
    return calendario.patch(f"/api/calendario/itens/{item['id']}", json=corpo, auth=auth)


def _apagar(calendario, item, auth=ANA, op_id=None):
    return calendario.delete(f"/api/calendario/itens/{item['id']}", params={"op_id": op_id} if op_id else {}, auth=auth)


def _desfazer(calendario, op_id, auth=ANA):
    return calendario.post("/api/calendario/desfazer", json={"op_id": op_id}, auth=auth)


def _op(resposta):
    assert resposta.status_code == 200, resposta.text
    return resposta.json()["op_id"]


def _atrasados(calendario, auth=ANA, de=DIA, ate=DIA):
    corpo = calendario.get(f"/api/calendario/dias?de={de}&ate={ate}", auth=auth).json()
    return [i["titulo"] for i in corpo["atrasados"]] if "atrasados" in corpo else None


def _feitos(calendario, de="2026-03-06", ate="2026-03-14"):
    """In which days there is something done, and in which something still to do."""
    lidos = _dias(calendario, de, ate)
    return [[dia["dia"][-2:] for dia in lidos if any(i["feito"] is feito for i in dia["itens"])] for feito in (True, False)]


def _linhas(conn):
    return [conn.execute(comando).fetchall()
            for comando in ("SELECT * FROM calendario_itens ORDER BY id", "SELECT * FROM calendario_feitos ORDER BY item_id, ocorrencia")]


def _salvo(banco):
    """Every row of the calendar but the changes themselves."""
    with closing(sqlite3.connect(banco)) as conn:
        return _linhas(conn)


def test_atrasado_de_um_dia_e_de_periodo(calendario, relogio):
    """Each from the day after its last one, the one that waits longest first, and with the date it always had."""
    _criar(calendario, titulo="ontem", de="2026-03-09")
    _criar(calendario, titulo="período", de="2026-03-05", ate="2026-03-08")
    _criar(calendario, titulo="acaba hoje", de="2026-03-07", ate=DIA)
    _criar(calendario, titulo="hoje", de=DIA)
    _criar(calendario, titulo="sem data")
    _criar(calendario, tipo="compromisso", titulo="consulta", de="2026-03-09")
    _criar(calendario, tipo="lembrete", titulo="feira", de="2026-03-09")
    assert _atrasados(calendario) == ["período", "ontem"]
    assert _titulos(calendario) == {DIA: ["acaba hoje", "hoje"]}
    relogio("2026-03-08")
    assert _atrasados(calendario, ate="2026-03-10", de="2026-03-08") == []
    relogio("2026-03-11")
    corpo = calendario.get("/api/calendario/dias?de=2026-03-11&ate=2026-03-11", auth=ANA).json()
    assert [(i["titulo"], i["de"], i["ate"], i["ocorrencia"], i["feito"]) for i in corpo["atrasados"]] == [
        ("período", "2026-03-05", "2026-03-08", "2026-03-05", False), ("ontem", "2026-03-09", "2026-03-09", "2026-03-09", False),
        ("acaba hoje", "2026-03-07", DIA, "2026-03-07", False), ("hoje", DIA, DIA, DIA, False)]


@pytest.mark.parametrize(("de", "ate"), [("2026-03-11", "2026-03-12"), ("2026-03-08", "2026-03-09")])
def test_os_atrasados_so_vem_com_hoje_entre_os_dias(calendario, relogio, de, ate):
    _criar(calendario, de="2026-03-01")
    assert _atrasados(calendario, de=de, ate=ate) is None


@pytest.mark.parametrize(("periodo", "feito_em", "feito"), [
    (("2026-03-10", "2026-03-10"), "2026-03-10", ["10"]),
    (("2026-03-08", "2026-03-08"), "2026-03-10", ["08", "10"]),   # overdue: on its day and on the one it was done
    (("2026-03-12", "2026-03-12"), "2026-03-10", ["12"]),         # done ahead of its day
    (("2026-03-08", "2026-03-12"), "2026-03-10", ["10"]),         # a period leaves the other days
    (("2026-03-07", "2026-03-08"), "2026-03-10", ["10"]),
    (("2026-03-11", "2026-03-13"), "2026-03-10", ["11"]),
])
def test_em_que_dias_fica_um_afazer_feito(calendario, relogio, periodo, feito_em, feito):
    item = _criar(calendario, de=periodo[0], ate=periodo[1])
    relogio(feito_em, 23)   # already the next day in UTC
    _op(_marcar(calendario, item))
    assert _feitos(calendario) == [feito, []]
    assert _atrasados(calendario) == []
    relogio("2026-03-13")
    assert _feitos(calendario) == [feito, []]   # and there it stays


def test_o_sem_data_feito_fica_no_dia_em_que_se_fez_e_na_lista_dele_so_nesse_dia(calendario, relogio):
    item = _criar(calendario)
    relogio(DIA, 23)   # already the next day in UTC
    marca = _op(_marcar(calendario, item))
    assert [i["feito"] for i in _sem_data(calendario)] == [True]
    assert _feitos(calendario) == [["10"], []]
    assert _mudar_item(calendario, item, de="2026-03-12").status_code == 409   # as any other already done
    relogio("2026-03-11", 0)
    assert _sem_data(calendario) == []
    assert _feitos(calendario) == [["10"], []]
    _op(_desfazer(calendario, marca))
    assert [i["feito"] for i in _sem_data(calendario)] == [False]
    _op(_marcar(calendario, item))
    _op(_desmarcar(calendario, item, BETO))
    assert [i["feito"] for i in _sem_data(calendario)] == [False]
    assert _feitos(calendario) == [[], []]


def test_dar_um_dia_a_um_sem_data_o_tira_da_lista_e_tirar_o_dia_o_devolve(calendario, relogio):
    item = _criar(calendario)
    r = _mudar_item(calendario, item, de="2026-03-12")
    assert r.json() == item | {"de": "2026-03-12", "ate": "2026-03-12", "op_id": _op(r)}
    assert (_sem_data(calendario), _feitos(calendario)) == ([], [[], ["12"]])
    assert _marcar(calendario, item).status_code == 409   # the screen still showed it without a date
    _op(_mudar_item(calendario, item, de=None))
    assert ([i["id"] for i in _sem_data(calendario)], _feitos(calendario)) == ([item["id"]], [[], []])


def test_feito_em_outra_semana_vem_so_no_dia_em_que_foi_feito(calendario, relogio):
    """The item's own days are out of the interval asked for: the day it was done brings it."""
    _op(_marcar(calendario, _criar(calendario, de="2026-02-01")))
    assert _feitos(calendario, DIA, DIA) == [["10"], []]
    assert _feitos(calendario, "2026-03-09", "2026-03-09") == [[], []]
    assert _feitos(calendario, "2026-03-11", "2026-03-12") == [[], []]


def test_desmarcar_devolve_o_afazer(calendario, relogio):
    item = _criar(calendario, de="2026-03-09")
    _op(_marcar(calendario, item))
    assert _atrasados(calendario) == []
    _op(_desmarcar(calendario, item, BETO))   # either person
    assert _atrasados(calendario) == ["regar as plantas"]
    assert _feitos(calendario) == [[], ["09"]]


@pytest.mark.parametrize("tipo", ["compromisso", "lembrete"])
def test_so_um_afazer_se_marca(calendario, tipo):
    assert _marcar(calendario, _criar(calendario, tipo=tipo, de=DIA)).status_code == 422


@pytest.mark.parametrize(("corpo", "status"), [
    ({"ocorrencia": "2026-03-09"}, 409),   # the item moved since the screen read it
    ({"ocorrencia": None}, 409),   # it had no date then
    ({"ocorrencia": "ontem"}, 422), ({"ocorrencia": ""}, 422), ({"op_id": "x"}, 422), ({"outro": 1}, 422)])
def test_uma_marca_que_nao_vale_e_recusada_e_nada_fica(calendario, banco, corpo, status):
    item = _criar(calendario, de=DIA)
    antes = _salvo(banco)
    assert _marcar(calendario, item, **corpo).status_code == status
    assert _salvo(banco) == antes


def test_remarcar_leva_o_item_a_outro_dia_ou_a_outros_dias(calendario, relogio):
    item = _criar(calendario, de="2026-03-05", ate="2026-03-08")
    r = _mudar_item(calendario, item, de="2026-03-12")
    assert r.json() == item | {"de": "2026-03-12", "ate": "2026-03-12", "op_id": _op(r)}
    assert _atrasados(calendario) == []
    assert _feitos(calendario) == [[], ["12"]]
    _op(_mudar_item(calendario, item, de="2026-03-12", ate="2026-03-13"))
    assert _feitos(calendario) == [[], ["12", "13"]]


@pytest.mark.parametrize("corpo", [{}, {"de": None, "ate": DIA}, {"de": None, "tipo": "lembrete"}, {"de": "amanhã"}, {"de": ""}, {"de": DIA, "ate": "2026-03-09"},
                                   {"de": DIA, "op_id": "x"}, {"op_id": OP}, {"titulo": " "}, {"titulo": None}, {"tipo": "plano"}, {"tipo": None},
                                   {"tipo": "compromisso", "inicio": "09:00"}, {"inicio": "09:00", "fim": "10:00"}, {"ate": "2026-03-09"},
                                   {"dono": "ninguem"}, {"dono": None, "escondido": True}, {"dono": IDS["beto"], "escondido": True},
                                   {"escondido": 1}, {"escondido": None}, {"id": ID}, {"prazo": DIA}], ids=str)
def test_uma_mudanca_que_nao_vale_e_422_e_o_item_fica(calendario, banco, corpo):
    item = _criar(calendario, de=DIA)
    antes = _salvo(banco)
    assert _mudar_item(calendario, item, **corpo).status_code == 422
    assert _salvo(banco) == antes


def test_editar_muda_so_o_que_foi_mandado(calendario):
    item = _criar(calendario, de=DIA, ate="2026-03-12", dono=IDS["beto"])
    r = _mudar_item(calendario, item, titulo="regar tudo")
    assert r.json() == item | {"titulo": "regar tudo", "op_id": _op(r)}
    mudado = {"tipo": "compromisso", "titulo": "dentista", "de": DIA, "ate": DIA, "inicio": "09:00", "fim": "10:00", "dono": IDS["ana"], "escondido": True}
    r = _mudar_item(calendario, item, **mudado)
    assert r.json() == {"id": item["id"], "op_id": _op(r), "etiqueta_id": None, "repete": None, "depois_de_feito": None} | mudado
    assert _titulos(calendario, auth=BETO) == {DIA: []}


def test_so_se_esconde_o_que_e_so_seu_e_o_escondido_so_muda_de_dono_se_aparecer(calendario):
    item = _criar(calendario, de=DIA)
    assert _mudar_item(calendario, item, BETO, escondido=True).status_code == 422   # ana's, not his
    _op(_mudar_item(calendario, item, escondido=True))
    assert _mudar_item(calendario, item, dono=IDS["beto"]).status_code == 422
    _op(_mudar_item(calendario, item, dono=IDS["beto"], escondido=False))
    assert _titulos(calendario, auth=BETO) == {DIA: [item["titulo"]]}


def test_o_dono_que_perdeu_o_modulo_nao_impede_de_mudar_o_resto(calendario, banco):
    item = _criar(calendario, de=DIA, dono=IDS["beto"])
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_modulos(conn, BETO, ["lista"])
    _op(_mudar_item(calendario, item, titulo="regar tudo"))
    _op(_mudar_item(calendario, item, dono=IDS["ana"]))
    assert _mudar_item(calendario, item, dono=IDS["beto"]).status_code == 422


def test_o_afazer_feito_muda_de_nome_mas_nao_de_tipo_e_a_marca_nao_volta_no_que_mudou_de_tipo(calendario):
    item = _criar(calendario, de=DIA)
    marca = _op(_marcar(calendario, item))
    assert _mudar_item(calendario, item, tipo="lembrete").status_code == 409
    assert _mudar_item(calendario, item, tipo="afazer", de=DIA, titulo="regar tudo").status_code == 200
    tirada = _op(_desmarcar(calendario, item))
    _op(_mudar_item(calendario, item, tipo="lembrete"))
    assert [_desfazer(calendario, op).status_code for op in (tirada, marca)] == [409, 409]


def test_apagar_leva_as_marcas_junto_e_o_apagado_nao_existe_mais(calendario, banco):
    item = _criar(calendario, de=DIA)
    _op(_marcar(calendario, item, BETO))
    _op(_apagar(calendario, item, BETO))
    assert _salvo(banco) == [[], []]
    assert _apagar(calendario, item).status_code == _mudar_item(calendario, item, titulo="x").status_code == 404


def test_remarcar_um_compromisso_nao_deixa_o_fim_antes_do_inicio(calendario):
    jantar = _criar(calendario, tipo="compromisso", de=DIA, ate="2026-03-11", inicio="20:00", fim="00:30")
    assert _mudar_item(calendario, jantar, de="2026-03-12").status_code == 422
    assert _mudar_item(calendario, jantar, de="2026-03-12", ate="2026-03-13").status_code == 200


def test_o_que_a_outra_pessoa_ja_fez_nao_se_remarca(calendario, banco):
    """With the sheet open on one phone the other marks it: moving it now would lose the mark in silence."""
    item = _criar(calendario, de=DIA)
    _op(_marcar(calendario, item, BETO))
    antes = _salvo(banco)
    r = _mudar_item(calendario, item, de="2026-03-12")
    assert (r.status_code, r.json()) == (409, {"detail": "o afazer já foi marcado como feito"})
    assert _salvo(banco) == antes


def _mudancas(calendario, item, auth=ANA):
    """Each kind of change to a saved afazer, by its name: what sends it with an op_id."""
    return {"marcar": lambda op_id: _marcar(calendario, item, auth, op_id=op_id),
            "desmarcar": lambda op_id: _desmarcar(calendario, item, auth, op_id=op_id),
            "remarcar": lambda op_id: _mudar_item(calendario, item, auth, de="2026-03-12", op_id=op_id),
            "tirar a data": lambda op_id: _mudar_item(calendario, item, auth, de=None, op_id=op_id),
            "editar": lambda op_id: _mudar_item(calendario, item, auth, titulo="regar tudo", dono=None, op_id=op_id),
            "apagar": lambda op_id: _apagar(calendario, item, auth, op_id=op_id)}


MUDANCAS = ["marcar", "desmarcar", "remarcar", "tirar a data", "editar", "apagar"]


@pytest.mark.parametrize("qual", MUDANCAS)
def test_desfazer_devolve_as_linhas_como_eram(calendario, banco, relogio, qual):
    item = _criar(calendario, de="2026-03-05", ate="2026-03-08")
    if qual == "desmarcar":
        _op(_marcar(calendario, item, BETO))
        relogio("2026-03-11")   # who marked it and when come back too
    antes = _salvo(banco), _carimbo(calendario), _carimbo(calendario, BETO)
    op_id = _op(_mudancas(calendario, item)[qual](None))
    assert _salvo(banco) != antes[0]
    assert _carimbo(calendario) != antes[1]
    assert _carimbo(calendario, BETO) != antes[2]
    assert _desfazer(calendario, op_id).json() == {"op_id": op_id}
    depois = (_salvo(banco), _carimbo(calendario), _carimbo(calendario, BETO))
    assert depois == antes


@pytest.mark.parametrize("qual", MUDANCAS)
def test_o_mesmo_op_id_duas_vezes_vale_uma(calendario, banco, qual):
    """Sent again after its answer was lost: also when the change was undone, or something else came, in between."""
    item = _criar(calendario, de=DIA)
    if qual == "desmarcar":
        _op(_marcar(calendario, item))
    inicio = _salvo(banco)
    mandar = _mudancas(calendario, item)[qual]
    assert _op(mandar(OP)) == OP
    depois = _salvo(banco)
    assert _op(mandar(OP)) == OP
    assert _salvo(banco) == depois
    _op(_desfazer(calendario, OP))
    assert _op(mandar(OP)) == OP
    assert _salvo(banco) == inicio


@pytest.mark.parametrize("mandar", [_marcar, _desmarcar], ids=["marcar", "desmarcar"])
def test_a_marca_diz_quando_nada_mudou_e_a_repetida_diz_o_mesmo_que_a_primeira(calendario, banco, mandar):
    """beto did it just before: ana's changes nothing, so there is nothing of hers to undo."""
    item = _criar(calendario, de=DIA)
    if mandar is _desmarcar:
        _op(_marcar(calendario, item))
    assert mandar(calendario, item, BETO, op_id=OP).json() == {"op_id": OP, "mudou": True}
    antes = _salvo(banco)
    assert mandar(calendario, item, op_id=ID).json() == {"op_id": ID, "mudou": False}
    assert _salvo(banco) == antes
    assert mandar(calendario, item, BETO, op_id=OP).json() == {"op_id": OP, "mudou": True}
    assert mandar(calendario, item, op_id=ID).json() == {"op_id": ID, "mudou": False}


def test_desfazer_duas_vezes_vale_uma(calendario, banco):
    item = _criar(calendario, de=DIA)
    op_id = _op(_marcar(calendario, item))
    _op(_desfazer(calendario, op_id))
    _op(_marcar(calendario, item, BETO))
    antes = _salvo(banco)
    assert _op(_desfazer(calendario, op_id)) == op_id   # the same undo again, not one of what beto did
    assert _salvo(banco) == antes


def test_dois_dias_novos_se_desfazem_do_ultimo_ao_primeiro(calendario, banco):
    """What the sheet Remarcar does when the first answer was lost; one that never arrived is 404."""
    item = _criar(calendario, de="2026-03-05", ate="2026-03-08")
    antes = _salvo(banco)
    _op(_mudar_item(calendario, item, de=DIA, op_id=OP))
    _op(_mudar_item(calendario, item, de="2026-03-12", op_id=ID))
    assert _desfazer(calendario, OP).status_code == 409   # not over the newer one
    assert [_desfazer(calendario, op).status_code for op in (ID, "d" * 32, OP)] == [200, 404, 200]
    assert _salvo(banco) == antes


def test_um_op_id_de_outra_mudanca_e_409(calendario, banco):
    item, outro = _criar(calendario, de=DIA), _criar(calendario, de=DIA)
    _op(_marcar(calendario, item, op_id=OP))
    antes = _salvo(banco)
    assert _marcar(calendario, outro, op_id=OP).status_code == 409
    assert _desmarcar(calendario, item, op_id=OP).status_code == 409
    assert _mudar_item(calendario, item, de=DIA, op_id=OP).status_code == 409
    assert _salvo(banco) == antes


def test_o_op_id_e_de_quem_fez_a_mudanca(calendario, banco):
    """The other person neither undoes it nor learns that it is there."""
    item = _criar(calendario, de=DIA)
    _op(_marcar(calendario, item, op_id=OP))
    antes = _salvo(banco)
    assert _desfazer(calendario, OP, BETO).status_code == 404
    assert _op(_desmarcar(calendario, item, BETO, op_id=OP)) == OP
    assert _salvo(banco) != antes


def _beto_remarca(calendario, item):
    return _mudar_item(calendario, item, BETO, de="2026-03-14")


def _beto_marca(calendario, item):
    return _marcar(calendario, item, BETO)


def _beto_desmarca(calendario, item):
    return _desmarcar(calendario, item, BETO)


@pytest.mark.parametrize(("qual", "do_outro"), [
    ("criar", [_beto_marca]), ("criar", [_beto_remarca]), ("marcar", [_beto_desmarca]), ("marcar", [_beto_desmarca, _beto_marca]),
    ("marcar", [_beto_desmarca, _beto_remarca]), ("desmarcar", [_beto_marca]), ("desmarcar", [_beto_remarca]),
    ("remarcar", [_beto_remarca]), ("remarcar", [_beto_marca])])
def test_desfazer_nao_passa_por_cima_do_que_a_outra_pessoa_mudou_depois(calendario, banco, relogio, qual, do_outro):
    item = _criar(calendario, de=DIA)
    if qual == "desmarcar":
        _op(_marcar(calendario, item))
    op_id = item["id"] if qual == "criar" else _op(_mudancas(calendario, item)[qual](None))
    relogio(DIA, 13)
    for mudar in do_outro:
        _op(mudar(calendario, _como_esta(banco, item)))
    antes = _salvo(banco)
    assert _desfazer(calendario, op_id).status_code == 409
    assert _salvo(banco) == antes


def _como_esta(banco, item):
    """The item as it is saved now: the other person sees it on the day it has."""
    with closing(sqlite3.connect(banco)) as conn:
        return item | {"de": conn.execute("SELECT de FROM calendario_itens WHERE id = ?", (item["id"],)).fetchone()[0]}


def test_desfazer_a_criacao_tira_o_item_e_manda_lo_de_novo_nao_o_traz(calendario, banco):
    item = _criar(calendario, id=ID, de=DIA)
    assert _op(_desfazer(calendario, item["id"])) == ID
    assert _salvo(banco) == [[], []]
    assert _pedir_criar(calendario, id=ID, de=DIA).status_code == 404
    assert _salvo(banco) == [[], []]


def test_a_criacao_mandada_de_novo_depois_de_o_outro_mudar_o_item_responde_como_ele_esta(calendario):
    item = _criar(calendario, id=ID, de=DIA)
    _op(_mudar_item(calendario, item, BETO, de="2026-03-12"))
    assert _criar(calendario, id=ID, de=DIA) == item | {"de": "2026-03-12", "ate": "2026-03-12"}


@pytest.mark.parametrize("mudar", ["marcar", "desmarcar", "remarcar", "apagar", "desfazer"])
def test_a_mesma_mudanca_duas_vezes_ao_mesmo_tempo_vale_uma(banco, monkeypatch, mudar):
    """As in the creation: each send waits for the other just before it writes, and the write transaction lets one in at a time."""
    juntas = threading.Barrier(2, timeout=1)
    com_calendario = {"p1"}
    with banco_do_app.aberto(banco) as conn:
        itens.criar(conn, {"id": ID, "tipo": "afazer", "titulo": "regar as plantas", "de": DIA}, "p1", com_calendario)
        if mudar in ("desmarcar", "desfazer"):
            itens.marcar(conn, ID, {"ocorrencia": DIA, "op_id": "a" * 32}, True, "p1")
    acoes = {"marcar": lambda conn: itens.marcar(conn, ID, {"ocorrencia": DIA, "op_id": OP}, True, "p1"),
             "desmarcar": lambda conn: itens.marcar(conn, ID, {"ocorrencia": DIA, "op_id": OP}, False, "p1"),
             "remarcar": lambda conn: itens.mudar(conn, ID, {"de": "2026-03-12", "op_id": OP}, "p1", com_calendario),
             "apagar": lambda conn: itens.apagar(conn, ID, {"op_id": OP}, "p1"),
             "desfazer": lambda conn: itens.desfazer(conn, "a" * 32, "p1")}
    agora = itens._agora

    def agora_depois_da_outra():
        with suppress(threading.BrokenBarrierError):
            juntas.wait()
        return agora()

    monkeypatch.setattr(itens, "_agora", agora_depois_da_outra)
    respostas: list[object] = []

    def mandar():
        with banco_do_app.aberto(banco) as conn:
            try:
                respostas.append(acoes[mudar](conn))
            except Exception as erro:   # noqa: BLE001 -- handed to the main thread
                respostas.append(erro)

    envios = [threading.Thread(target=mandar) for _ in range(2)]
    for envio in envios:
        envio.start()
    for envio in envios:
        envio.join(timeout=30)
    assert respostas[0] == respostas[1]
    assert isinstance(respostas[0], dict)


def test_uma_mudanca_velha_nao_se_desfaz_mais(calendario, relogio):
    item = _criar(calendario, de=DIA)
    op_id = _op(_marcar(calendario, item))
    relogio("2026-04-08")
    _criar(calendario)
    assert _desfazer(calendario, op_id).status_code == 200
    relogio("2026-05-20")
    _criar(calendario)   # each change forgets the old ones
    assert _desfazer(calendario, op_id).status_code == 404


def _respostas(calendario, item_id, op_id):
    """What beto gets from every route that names the item, or a change to it."""
    item = {"id": item_id, "de": DIA}
    return [(r.status_code, r.json()) for r in (
        _marcar(calendario, item, BETO), _desmarcar(calendario, item, BETO), _mudar_item(calendario, item, BETO, de=DIA),
        _apagar(calendario, item, BETO), _desfazer(calendario, op_id, BETO))]


def test_no_que_esta_escondido_o_outro_nao_mexe(calendario, banco):
    """The same answers as for an id that does not exist, and nothing changes."""
    escondido = _criar(calendario, id=ID, de=DIA, titulo="presente surpresa", escondido=True)
    _op(_marcar(calendario, escondido, op_id=OP))
    antes = _salvo(banco)
    respostas = _respostas(calendario, ID, OP)
    assert [status for status, _ in respostas] == [404] * 5
    assert respostas == _respostas(calendario, "e" * 32, "d" * 32)
    assert _salvo(banco) == antes


@pytest.mark.parametrize("qual", ["marcar", "desmarcar", "remarcar", "editar"])
def test_o_que_foi_escondido_depois_da_mudanca_do_outro_e_404_para_ele(calendario, qual):
    """beto changed an item of ana and she hid it: neither undoing nor sending the change again tells him it is there."""
    item = _criar(calendario, de=DIA)
    if qual == "desmarcar":
        _op(_marcar(calendario, item))
    mandar = _mudancas(calendario, item, BETO)[qual]
    _op(mandar(OP))
    _op(_mudar_item(calendario, item, dono=IDS["ana"], escondido=True))
    for r in (mandar(OP), _desfazer(calendario, OP, BETO)):
        assert (r.status_code, r.json()) == (404, {"detail": "esse item não existe"})


_DIA_PERTO = st.dates(date(2026, 3, 6), date(2026, 3, 14)).map(date.isoformat)
# What each kind of edit sends, given the day drawn.
_CAMPOS_MUDADOS = {"remarcar": lambda dia: {"de": dia}, "tirar a data": lambda _: {"de": None}, "editar": lambda dia: {"titulo": f"pintar no dia {dia}"},
                   "tipo": lambda dia: {"tipo": "lembrete", "de": dia}, "dar": lambda _: {"dono": None}, "esconder": lambda _: {"escondido": True}}
_MUDANCA = st.tuples(st.sampled_from(["marcar", "desmarcar", "desfazer", "apagar", *_CAMPOS_MUDADOS]), _DIA_PERTO, st.integers(0, 9))


def _mudar(conn, item_id, mudanca, eu, ops):
    """One change of <eu> to the item, on the day it has; answers whether it was accepted."""
    qual, dia, n = mudanca
    try:
        if qual == "desfazer":
            itens.desfazer(conn, ops[n % len(ops)], eu)
            return True
        if qual == "apagar":
            ops.append(itens.apagar(conn, item_id, {}, eu)["op_id"])
            return True
        if qual in _CAMPOS_MUDADOS:
            ops.append(itens.mudar(conn, item_id, _CAMPOS_MUDADOS[qual](dia), eu, {"p1", "p2"})["op_id"])
            return True
        de = conn.execute("SELECT de FROM calendario_itens WHERE id = ?", (item_id,)).fetchone()
        ops.append(itens.marcar(conn, item_id, {"ocorrencia": de[0] if de else dia}, qual == "marcar", eu)["op_id"])
    except (itens.Conflito, itens.NaoExiste, itens.Invalido):
        return False
    return True


@given(st.lists(st.tuples(_MUDANCA, st.sampled_from(["p1", "p2"])), max_size=8), _MUDANCA)
def test_desfazer_a_ultima_mudanca_devolve_as_linhas_exatamente(antes, ultima):
    """Whatever came before it, of either person; a change refused leaves everything as it was."""
    with closing(sqlite3.connect(":memory:")) as conn:
        item = itens.criar(conn, {"tipo": "afazer", "titulo": "pintar", "de": DIA}, "p1", {"p1", "p2"})
        ops = {"p1": [item["id"]], "p2": [OP]}
        for mudanca, quem in antes:
            _mudar(conn, item["id"], mudanca, quem, ops[quem])
        salvo = _linhas(conn)
        ja = len(ops["p1"])
        aceita = _mudar(conn, item["id"], ultima, "p1", ops["p1"])
        if not aceita:
            assert _linhas(conn) == salvo
        elif len(ops["p1"]) > ja:
            itens.desfazer(conn, ops["p1"][-1], "p1")
            assert _linhas(conn) == salvo


@given(st.lists(_MUDANCA, max_size=8), _DIA_PERTO)
def test_nada_do_que_se_faz_num_item_escondido_chega_ao_outro(mudancas, de):
    """At every step the other person reads the same days, overdue ones, dateless ones and stamp as if the item had never been."""
    def lido(conn):
        return itens.dias(conn, "2026-03-06", "2026-03-14", "p2"), itens.sem_data(conn, "p2"), itens.carimbo(conn, "p2")

    with closing(sqlite3.connect(":memory:")) as conn:
        visivel = itens.criar(conn, {"tipo": "afazer", "titulo": "pintar", "de": "2026-03-07"}, "p1", {"p1", "p2"})
        itens.marcar(conn, visivel["id"], {"ocorrencia": "2026-03-07"}, True, "p2")
        antes = lido(conn)
        item = itens.criar(conn, {"tipo": "afazer", "titulo": "surpresa", "de": de, "escondido": True}, "p1", {"p1", "p2"})
        ops = [item["id"]]
        for mudanca in mudancas:
            _mudar(conn, item["id"], mudanca, "p1", ops)
            assert lido(conn) == antes
            assert _mudar(conn, item["id"], mudanca, "p2", list(ops)) is False


def _pedido_de_cada_rota(item_id, op_id):
    """How the other person asks each route of the calendar about the item; a route added without a line here fails the test."""
    corpos = {("GET", "/dias"): {"params": {"de": "2026-03-01", "ate": "2026-03-31"}}, ("GET", "/carimbo"): {}, ("GET", "/sem-data"): {},
              ("POST", "/itens"): {"json": {"id": item_id, "tipo": "afazer", "titulo": "pintar"}},
              ("PATCH", "/itens/{id_}"): {"json": {"titulo": "pintar"}}, ("DELETE", "/itens/{id_}"): {},
              ("PUT", "/itens/{id_}/feito"): {"json": {"ocorrencia": DIA}}, ("DELETE", "/itens/{id_}/feito"): {"params": {"ocorrencia": DIA}},
              ("GET", "/etiquetas"): {}, ("POST", "/etiquetas"): {"json": {"nome": "casa", "cor": AZUL}},
              ("PATCH", "/etiquetas/{id_}"): {"json": {"nome": "casa"}}, ("DELETE", "/etiquetas/{id_}"): {},
              ("POST", "/desfazer"): {"json": {"op_id": op_id}}}
    for rota in rotas.routes:
        for metodo in rota.methods:
            yield metodo, rota.path.format(id_=item_id), corpos[metodo, rota.path.removeprefix("/api/calendario")]


@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])   # each example has an item of its own
@given(st.lists(st.sampled_from([*MUDANCAS, "esconder", "mostrar", "desfazer"]), max_size=6))
def test_nenhuma_rota_devolve_ao_outro_o_titulo_ou_o_id_de_um_item_escondido(calendario, mudancas):
    item = _criar(calendario, de=DIA, titulo="presente surpresa", escondido=True)
    op_id = item["id"]
    for qual in ["", *mudancas]:
        if qual == "desfazer":
            _desfazer(calendario, op_id)
        elif qual:
            mandar = _mudancas(calendario, item) | {
                "editar": lambda op: _mudar_item(calendario, item, titulo="outra surpresa", op_id=op),
                "esconder": lambda op: _mudar_item(calendario, item, escondido=True, op_id=op),
                "mostrar": lambda op: _mudar_item(calendario, item, escondido=False, op_id=op)}
            op_id = mandar[qual](None).json().get("op_id", op_id)
        por_dia = [i for dia in _dias(calendario, "2026-03-01", "2026-03-31") for i in dia["itens"]]
        lido = [i for i in por_dia + _sem_data(calendario) if i["id"] == item["id"]]
        if lido and lido[0]["escondido"]:
            for metodo, rota, pedido in _pedido_de_cada_rota(item["id"], op_id):
                r = calendario.request(metodo, rota, auth=BETO, **pedido)
                assert [dito for dito in (item["id"], "surpresa") if dito in r.text] == [], (metodo, rota)
    _apagar(calendario, item)   # one left shown would be read by the next example


@given(_DIA_PERTO, st.integers(0, 3), _DIA_PERTO, st.booleans(), _DIA_PERTO)
def test_um_afazer_aberto_esta_no_dia_ou_atrasado_e_nunca_nos_dois(de, dura, hoje, feito, marcado_em):
    """Never lost: from its first day on, today shows it, to do or overdue, until it is done."""
    def meio_dia(dia):
        return datetime.combine(date.fromisoformat(dia), datetime.min.time(), UTC) + timedelta(hours=15)

    ate = (date.fromisoformat(de) + timedelta(days=dura)).isoformat()
    with closing(sqlite3.connect(":memory:")) as conn, pytest.MonkeyPatch.context() as troca:
        troca.setattr(itens, "_agora", lambda: meio_dia(marcado_em))
        item = itens.criar(conn, {"tipo": "afazer", "titulo": "pintar", "de": de, "ate": ate}, "p1", {"p1"})
        if feito:
            itens.marcar(conn, item["id"], {"ocorrencia": de}, True, "p1")
        troca.setattr(itens, "_agora", lambda: meio_dia(hoje))
        lido = itens.dias(conn, hoje, hoje, "p1")
    abertos = [i for i in lido["dias"][0]["itens"] if not i["feito"]]
    assert (bool(abertos), bool(lido["atrasados"])) == (not feito and de <= hoje <= ate, not feito and ate < hoje)


def _etiquetar(calendario, auth=ANA, **pedido):
    r = calendario.post("/api/calendario/etiquetas", json={"nome": "casa", "cor": AZUL} | pedido, auth=auth)
    assert r.status_code == 201, r.text
    etiqueta = r.json()
    assert etiqueta.pop("op_id") == etiqueta["id"]
    return etiqueta


def _etiquetas(calendario, auth=ANA):
    r = calendario.get("/api/calendario/etiquetas", auth=auth)
    assert r.status_code == 200, r.text
    return r.json()["etiquetas"]


def _mudar_etiqueta(calendario, etiqueta, auth=ANA, **corpo):
    return calendario.patch(f"/api/calendario/etiquetas/{etiqueta['id']}", json=corpo, auth=auth)


def _apagar_etiqueta(calendario, etiqueta, auth=ANA, **params):
    return calendario.delete(f"/api/calendario/etiquetas/{etiqueta['id']}", params=params, auth=auth)


def _etiqueta_do_item(calendario, auth=ANA):
    [item] = _dias(calendario, auth=auth)[0]["itens"]
    return item["etiqueta_id"]


def test_a_etiqueta_e_da_casa_e_uma_em_uso_muda_de_nome_e_de_cor(calendario):
    etiqueta = _etiquetar(calendario, nome=" casa ", id=ID)
    assert etiqueta == {"id": ID, "nome": "casa", "cor": AZUL}
    item = _criar(calendario, de=DIA, etiqueta_id=ID)
    assert item["etiqueta_id"] == ID
    r = _mudar_etiqueta(calendario, etiqueta, BETO, nome="lar")
    assert r.json() == {"id": ID, "nome": "lar", "cor": AZUL, "op_id": _op(r)}
    _op(_mudar_etiqueta(calendario, etiqueta, BETO, cor=VERDE.upper()))
    outra = _etiquetar(calendario, BETO, nome="trabalho")
    assert _etiquetas(calendario) == _etiquetas(calendario, BETO) == [{"id": ID, "nome": "lar", "cor": VERDE}, outra]
    assert _etiqueta_do_item(calendario) == ID


def test_apagar_a_etiqueta_deixa_os_itens_sem_ela_e_desfazer_a_devolve_a_todos(calendario):
    """Also to the item the other person cannot see, and with one changed in between."""
    etiqueta = _etiquetar(calendario)
    item = _criar(calendario, de=DIA, etiqueta_id=etiqueta["id"])
    antes = _dias(calendario), _etiquetas(calendario), _carimbo(calendario)
    op_id = _op(_apagar_etiqueta(calendario, etiqueta, BETO))
    assert (_etiqueta_do_item(calendario), _etiquetas(calendario)) == (None, [])
    assert _carimbo(calendario) != antes[2]
    _op(_desfazer(calendario, _op(_marcar(calendario, item))))
    assert _desfazer(calendario, op_id, ANA).status_code == 404   # beto's to undo
    _op(_desfazer(calendario, op_id, BETO))
    depois = _dias(calendario), _etiquetas(calendario), _carimbo(calendario)
    assert depois == antes


def test_editar_o_item_com_a_etiqueta_apagada_nao_a_perde_se_ela_voltar(calendario):
    etiqueta = _etiquetar(calendario)
    item = _criar(calendario, de=DIA, etiqueta_id=etiqueta["id"])
    op_id = _op(_apagar_etiqueta(calendario, etiqueta))
    _op(_mudar_item(calendario, item, BETO, titulo="outro"))
    assert _desfazer(calendario, op_id).status_code == 200
    assert _etiqueta_do_item(calendario) == etiqueta["id"]


def test_o_item_de_uma_etiqueta_apagada_se_edita_e_so_ganha_uma_que_exista(calendario, banco):
    etiqueta = _etiquetar(calendario)
    item = _criar(calendario, de=DIA, etiqueta_id=etiqueta["id"])
    _op(_apagar_etiqueta(calendario, etiqueta))
    antes = _salvo(banco)
    for r in (_mudar_item(calendario, item, etiqueta_id=etiqueta["id"]), _pedir_criar(calendario, etiqueta_id=etiqueta["id"])):
        assert (r.status_code, r.json()) == (422, {"detail": "essa etiqueta não existe mais"})
    assert _salvo(banco) == antes
    _op(_mudar_item(calendario, item, titulo="regar tudo"))
    nova = _etiquetar(calendario, nome="jardim")
    _op(_mudar_item(calendario, item, etiqueta_id=nova["id"]))
    assert _etiqueta_do_item(calendario, BETO) == nova["id"]
    _op(_mudar_item(calendario, item, etiqueta_id=None))
    assert _etiqueta_do_item(calendario) is None


@pytest.mark.parametrize("corpo", [{}, {"nome": " "}, {"nome": None}, {"nome": "a" * (etiquetas.LIMITE + 1)}, {"cor": "#123456"},
                                   {"cor": "azul"}, {"cor": None}, {"id": OP}, {"nome": "lar", "op_id": "x"}], ids=str)
def test_uma_etiqueta_que_nao_vale_e_422_e_nada_muda(calendario, corpo):
    etiqueta = _etiquetar(calendario)
    assert _mudar_etiqueta(calendario, etiqueta, **corpo).status_code == 422
    if "id" not in corpo and corpo:
        novo = {"nome": "casa", "cor": AZUL} | corpo
        assert calendario.post("/api/calendario/etiquetas", json=novo, auth=ANA).status_code == 422
    assert _etiquetas(calendario) == [etiqueta]


def test_a_etiqueta_mandada_duas_vezes_vale_uma_e_o_id_de_outra_e_409(calendario):
    etiqueta = _etiquetar(calendario, id=ID)
    assert _etiquetar(calendario, id=ID) == etiqueta
    r = calendario.post("/api/calendario/etiquetas", json={"nome": "lar", "cor": VERDE, "id": ID}, auth=BETO)
    assert r.status_code == 409
    for _ in range(2):
        assert _op(_mudar_etiqueta(calendario, etiqueta, nome="lar", op_id=OP)) == OP
    assert _apagar_etiqueta(calendario, etiqueta, op_id=OP).status_code == 409   # the op_id of another change
    for _ in range(2):
        assert _op(_apagar_etiqueta(calendario, etiqueta, op_id="a" * 32)) == "a" * 32
    assert _etiquetas(calendario) == []
    assert _apagar_etiqueta(calendario, etiqueta).status_code == _mudar_etiqueta(calendario, etiqueta, nome="x").status_code == 404


def test_desfazer_a_etiqueta_nao_passa_por_cima_do_que_a_outra_pessoa_mudou_depois(calendario):
    etiqueta = _etiquetar(calendario)
    op_id = _op(_mudar_etiqueta(calendario, etiqueta, nome="lar"))
    _op(_mudar_etiqueta(calendario, etiqueta, BETO, cor=VERDE))
    r = _desfazer(calendario, op_id)
    assert (r.status_code, r.json()) == (409, {"detail": "a etiqueta mudou depois disso"})
    assert _etiquetas(calendario) == [etiqueta | {"nome": "lar", "cor": VERDE}]


def test_a_etiqueta_de_um_item_escondido_nao_diz_nada_dele(calendario):
    etiqueta = _etiquetar(calendario)
    antes = _dias(calendario, auth=BETO), _etiquetas(calendario, BETO), _carimbo(calendario, BETO)
    item = _criar(calendario, de=DIA, escondido=True)
    _op(_mudar_item(calendario, item, etiqueta_id=etiqueta["id"]))
    depois = _dias(calendario, auth=BETO), _etiquetas(calendario, BETO), _carimbo(calendario, BETO)
    assert depois == antes


_MUDANCA_DE_ETIQUETA = st.one_of(
    st.tuples(st.just("mudar"), st.fixed_dictionaries({"nome": st.sampled_from(["casa", "lar"]), "cor": st.sampled_from(etiquetas.CORES)})),
    st.tuples(st.sampled_from(["apagar", "por", "tirar", "desfazer"]), st.just({})))


@given(st.lists(_MUDANCA_DE_ETIQUETA, max_size=8))
def test_desfazer_tudo_do_ultimo_ao_primeiro_devolve_as_etiquetas_e_a_cor_do_item(mudancas):
    """And at every step the item has no tag or one that is in the list."""
    with closing(sqlite3.connect(":memory:")) as conn:
        def lido():
            return etiquetas.todas(conn), itens.dias(conn, DIA, DIA, "p1")["dias"], itens.carimbo(conn, "p1")

        etiquetas.criar(conn, {"id": ID, "nome": "casa", "cor": AZUL}, "p1")
        itens.criar(conn, {"id": OP, "tipo": "afazer", "titulo": "pintar", "de": DIA, "etiqueta_id": ID}, "p1", {"p1"})
        fazer = {"mudar": lambda novos: etiquetas.mudar(conn, ID, novos, "p1"), "apagar": lambda _: etiquetas.apagar(conn, ID, {}, "p1"),
                 "por": lambda _: itens.mudar(conn, OP, {"etiqueta_id": ID}, "p1", {"p1"}),
                 "tirar": lambda _: itens.mudar(conn, OP, {"etiqueta_id": None}, "p1", {"p1"})}
        feitas = []
        for qual, novos in mudancas:
            antes = lido()
            if qual == "desfazer":
                if feitas:
                    op_id, como_era = feitas.pop()
                    itens.desfazer(conn, op_id, "p1")
                    assert lido() == como_era
                continue
            with suppress(itens.NaoExiste, itens.Invalido):
                feitas.append((fazer[qual](novos)["op_id"], antes))
            todas, [dia], _ = lido()
            assert dia["itens"][0]["etiqueta_id"] in {None, *(e["id"] for e in todas)}
        for op_id, como_era in reversed(feitas):
            itens.desfazer(conn, op_id, "p1")
            assert lido() == como_era
