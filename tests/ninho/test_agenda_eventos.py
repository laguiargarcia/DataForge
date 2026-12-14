"""The copy of the Google events (df-8x0m.23.21.4): window, five minutes, a failing calendar, the
unmarked ones and the days that ``listar`` takes. Google is replaced by fakes, ``agora`` is always
given, nothing sleeps; the people, ids, secrets and tokens are invented."""
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given, settings, strategies as st

from ninho.agenda import contas, eventos, google

AGORA = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
ANA, BETO = "p-ana-falsa", "p-beto-falso"
A1, A2, A3 = "agenda-1@exemplo.invalid", "agenda-2@exemplo.invalid", "agenda-3@exemplo.invalid"


def _evento(id_, inicio="2026-12-11T09:00:00-03:00", fim="2026-12-11T10:00:00-03:00", **campos):
    return {"id": id_, "titulo": "Reunião", "inicio": inicio, "fim": fim, "dia_inteiro": False, "local": None,
            **campos}


class GoogleFalso:
    """Answers per calendar: a list of events or an ``ErroGoogle``; records every call."""

    def __init__(self, monkeypatch):
        self.agendas: dict = {}
        self.tokens: list = []
        self.janelas: list = []
        self.sem_acesso: set = set()
        monkeypatch.setattr(google, "acesso", self.acesso)
        monkeypatch.setattr(google, "eventos", self.eventos)

    def acesso(self, client_id, client_secret, refresh_token, cliente=None):
        self.tokens.append(client_id)
        if client_id in self.sem_acesso:
            raise google.ErroGoogle(400, "invalid_grant", reautorizar=True)
        return f"token-de-{client_id}"

    def eventos(self, token, id_agenda, de, ate, cliente=None):
        self.janelas.append((token, id_agenda, de, ate))
        resposta = self.agendas.get(id_agenda, [])
        if isinstance(resposta, google.ErroGoogle):
            raise resposta
        return resposta


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    contas.guardar_conta(c, ANA, "cliente-ana", "segredo-falso", "refresh-falso")
    contas.guardar_conta(c, BETO, "cliente-beto", "segredo-falso", "refresh-falso")
    contas.marcar_fonte(c, A1, ANA, "Ana", ANA)
    contas.marcar_fonte(c, A2, ANA, "Casa", contas.CONJUNTO)
    contas.marcar_fonte(c, A3, BETO, "Beto", BETO)
    yield c
    c.close()


@pytest.fixture
def g(monkeypatch):
    return GoogleFalso(monkeypatch)


def _linhas(conn, fonte):
    return sorted(conn.execute("SELECT id_evento, titulo, inicio, fim, dia_inteiro, local FROM agenda_eventos "
                               "WHERE fonte = ?", (fonte,)))


def _esperado(lista):
    return sorted((e["id"], e["titulo"], e["inicio"], e["fim"], int(e["dia_inteiro"]), e["local"]) for e in lista)


def test_atualizar_copia_a_janela_de_7_dias_atras_a_90_a_frente(conn, g):
    g.agendas[A1] = [_evento("e1")]
    eventos.atualizar(conn, AGORA)
    assert next((a, d, t) for _, a, d, t in g.janelas if a == A1) == (
        A1, "2026-12-03T12:00:00Z", "2027-03-10T12:00:00Z")
    assert _linhas(conn, A1) == _esperado(g.agendas[A1])
    assert conn.execute("SELECT copiado_em, erro FROM agenda_copias WHERE fonte = ?", (A1,)).fetchone() == (
        AGORA.isoformat(), None)


def test_um_token_por_conta_e_nao_por_fonte(conn, g):
    eventos.atualizar(conn, AGORA)
    assert sorted(g.tokens) == ["cliente-ana", "cliente-beto"]
    assert {t for t, *_ in g.janelas} == {"token-de-cliente-ana", "token-de-cliente-beto"}


def test_so_refaz_a_copia_com_mais_de_cinco_minutos(conn, g):
    eventos.atualizar(conn, AGORA)
    n = len(g.janelas)
    eventos.atualizar(conn, AGORA + timedelta(minutes=5))
    assert len(g.janelas) == n
    eventos.atualizar(conn, AGORA + timedelta(minutes=5, seconds=1))
    assert len(g.janelas) == 2 * n


def test_falha_do_token_marca_as_fontes_da_conta_e_guarda_as_linhas_antigas(conn, g):
    g.agendas[A1] = [_evento("e1")]
    g.agendas[A3] = [_evento("e3")]
    eventos.atualizar(conn, AGORA)
    g.sem_acesso.add("cliente-ana")
    g.agendas[A3] = [_evento("e3b")]
    eventos.atualizar(conn, AGORA + timedelta(minutes=10))
    assert [r[0] for r in _linhas(conn, A1)] == ["e1"]
    assert [r[0] for r in _linhas(conn, A3)] == ["e3b"]
    assert g.tokens.count("cliente-ana") == 2   # once in each call, not once per calendar of the account
    for fonte in (A1, A2):
        assert conn.execute("SELECT copiado_em, tentado_em, erro FROM agenda_copias WHERE fonte = ?",
                            (fonte,)).fetchone() == (AGORA.isoformat(), (AGORA + timedelta(minutes=10)).isoformat(),
                                                     "Google respondeu 400: invalid_grant")
    resultado = eventos.listar(conn, "2026-12-01", "2026-12-31")
    assert resultado["desatualizada"] is True
    assert resultado["reautorizar"] == [ANA]
    assert resultado["copiado_em"] == AGORA.isoformat()
    g.sem_acesso.clear()
    eventos.atualizar(conn, AGORA + timedelta(minutes=20))
    assert eventos.listar(conn, "2026-12-01", "2026-12-31")["reautorizar"] == []


def test_copias_de_antes_ganham_a_coluna_reautorizar_e_guardam_o_que_tinham(conn, g):
    conn.execute("CREATE TABLE agenda_copias (fonte TEXT PRIMARY KEY, copiado_em TEXT, tentado_em TEXT NOT NULL, erro TEXT)")
    conn.execute("INSERT INTO agenda_copias VALUES (?, ?, ?, 'caiu')", (A1, AGORA.isoformat(), AGORA.isoformat()))
    resultado = eventos.listar(conn, "2026-12-01", "2026-12-31")
    assert (resultado["desatualizada"], resultado["reautorizar"]) == (True, [])


def test_falha_de_uma_fonte_nao_para_as_outras_e_o_erro_sai_ao_dar_certo(conn, g):
    g.agendas[A1] = google.ErroGoogle(403, "Google Calendar API desativada")
    g.agendas[A2] = [_evento("e2")]
    eventos.atualizar(conn, AGORA)
    assert _linhas(conn, A1) == []
    assert _linhas(conn, A2) == _esperado(g.agendas[A2])
    assert conn.execute("SELECT erro FROM agenda_copias WHERE fonte = ?", (A1,)).fetchone()[0].count("desativada")
    assert eventos.listar(conn, "2026-12-01", "2026-12-31")["desatualizada"] is True
    assert eventos.listar(conn, "2026-12-01", "2026-12-31")["reautorizar"] == []
    g.agendas[A1] = [_evento("e1")]
    eventos.atualizar(conn, AGORA + timedelta(minutes=5, seconds=1))
    assert conn.execute("SELECT erro FROM agenda_copias WHERE fonte = ?", (A1,)).fetchone()[0] is None
    assert eventos.listar(conn, "2026-12-01", "2026-12-31")["desatualizada"] is False


def test_uma_fonte_que_falhou_espera_os_cinco_minutos_como_as_outras(conn, g):
    g.agendas[A1] = google.ErroGoogle(0, "sem resposta (ConnectTimeout)")
    g.sem_acesso.add("cliente-beto")
    eventos.atualizar(conn, AGORA)
    tokens, janelas = len(g.tokens), len(g.janelas)
    for segundos in (1, 60, 300):
        eventos.atualizar(conn, AGORA + timedelta(seconds=segundos))
    assert len(g.tokens) == tokens
    assert len(g.janelas) == janelas
    eventos.atualizar(conn, AGORA + timedelta(seconds=301))
    assert len(g.tokens) == 2 * tokens
    assert len(g.janelas) == 2 * janelas


def test_uma_falha_que_comecou_antes_nao_cobre_uma_copia_mais_nova(conn, g):
    g.agendas[A1] = [_evento("e1")]
    eventos.atualizar(conn, AGORA + timedelta(seconds=1))   # the request that began later ended first
    eventos._anotar_erro(conn, A1, "Google respondeu 0: sem resposta (ReadTimeout)", False, AGORA)
    assert conn.execute("SELECT copiado_em, erro FROM agenda_copias WHERE fonte = ?", (A1,)).fetchone() == (
        (AGORA + timedelta(seconds=1)).isoformat(), None)


def test_fonte_sem_credenciais_e_erro_da_fonte_nao_um_estouro(conn, g):
    conn.execute("DELETE FROM agenda_contas WHERE pessoa = ?", (BETO,))
    g.agendas[A1] = [_evento("e1")]
    eventos.atualizar(conn, AGORA)
    assert conn.execute("SELECT erro FROM agenda_copias WHERE fonte = ?", (A3,)).fetchone()[0] == (
        "essa pessoa não autorizou a conta do Google")
    assert [r[0] for r in _linhas(conn, A1)] == ["e1"]


def test_o_erro_guardado_nao_leva_segredo(conn, g):
    g.sem_acesso.add("cliente-ana")
    eventos.atualizar(conn, AGORA)
    erros = " ".join(e for (e,) in conn.execute("SELECT erro FROM agenda_copias WHERE erro IS NOT NULL"))
    assert erros
    assert "segredo-falso" not in erros
    assert "refresh-falso" not in erros


def test_fonte_desmarcada_perde_as_linhas_e_a_copia(conn, g):
    g.agendas[A1] = [_evento("e1")]
    eventos.atualizar(conn, AGORA)
    contas.desmarcar_fonte(conn, A1)
    eventos.atualizar(conn, AGORA + timedelta(seconds=1))
    assert _linhas(conn, A1) == []
    assert conn.execute("SELECT 1 FROM agenda_copias WHERE fonte = ?", (A1,)).fetchone() is None


def test_a_troca_de_uma_fonte_e_uma_transacao_so(conn, g):
    g.agendas[A1] = [_evento("e1")]
    eventos.atualizar(conn, AGORA)
    g.agendas[A1] = [_evento("novo"), {"id": "quebrado"}]   # the second one cannot be stored
    depois = AGORA + timedelta(minutes=10)
    with pytest.raises(KeyError):
        eventos.atualizar(conn, depois)
    assert [r[0] for r in _linhas(conn, A1)] == ["e1"]
    assert conn.execute("SELECT copiado_em FROM agenda_copias WHERE fonte = ?", (A1,)).fetchone()[0] == AGORA.isoformat()


_texto = st.text(alphabet="abcxyz", min_size=1, max_size=4)
_evento_gerado = st.builds(_evento, _texto, titulo=_texto, local=st.none() | _texto, dia_inteiro=st.booleans())
_lista = st.lists(_evento_gerado, max_size=5, unique_by=lambda e: e["id"])


@settings(max_examples=40, deadline=None)
@given(antes=_lista, depois=_lista)
def test_depois_de_atualizar_as_linhas_sao_as_que_o_google_devolveu(antes, depois):
    c = sqlite3.connect(":memory:")
    contas.guardar_conta(c, ANA, "cliente-ana", "s", "r")
    contas.marcar_fonte(c, A1, ANA, "Ana", ANA)
    resposta = {"lista": antes}
    mp = pytest.MonkeyPatch()
    try:
        mp.setattr(google, "acesso", lambda *a, **k: "token")
        mp.setattr(google, "eventos", lambda *a, **k: resposta["lista"])
        eventos.atualizar(c, AGORA)
        resposta["lista"] = depois
        eventos.atualizar(c, AGORA + timedelta(minutes=10))
        assert _linhas(c, A1) == _esperado(depois)
    finally:
        mp.undo()
        c.close()


def _com(conn, g, lista, fonte=A1):
    g.agendas[fonte] = lista
    eventos.atualizar(conn, AGORA)


def _ids(conn, de, ate):
    return [e["id"] for e in eventos.listar(conn, de, ate)["eventos"]]


def test_listar_traz_de_quem_e_ordena_pelo_texto_do_inicio(conn, g):
    g.agendas[A1] = [_evento("tarde", inicio="2026-12-11T15:00:00-03:00", fim="2026-12-11T16:00:00-03:00"),
                     _evento("cedo", inicio="2026-12-11T08:00:00-03:00", fim="2026-12-11T09:00:00-03:00")]
    g.agendas[A2] = [_evento("casa", inicio="2026-12-11", fim="2026-12-12", dia_inteiro=True)]
    eventos.atualizar(conn, AGORA)
    resultado = eventos.listar(conn, "2026-12-11", "2026-12-11")
    assert [(e["id"], e["de_quem"], e["fonte"]) for e in resultado["eventos"]] == [
        ("casa", "conjunto", A2), ("cedo", ANA, A1), ("tarde", ANA, A1)]
    assert resultado["eventos"][0]["dia_inteiro"] is True


@pytest.mark.parametrize("de, ate, entra", [
    ("2026-12-15", "2026-12-15", True),    # the day itself
    ("2026-12-14", "2026-12-14", False),   # the day before
    ("2026-12-16", "2026-12-16", False),   # the exclusive end of an all-day event
    ("2026-12-10", "2026-12-20", True)])
def test_evento_de_dia_inteiro_tem_fim_exclusivo(conn, g, de, ate, entra):
    _com(conn, g, [_evento("d", inicio="2026-12-15", fim="2026-12-16", dia_inteiro=True)])
    assert (_ids(conn, de, ate) == ["d"]) is entra


@pytest.mark.parametrize("de, ate, entra", [
    ("2026-12-14", "2026-12-14", True),    # starts on the 14th
    ("2026-12-15", "2026-12-15", True),    # ends on the 15th
    ("2026-12-13", "2026-12-13", False),
    ("2026-12-16", "2026-12-16", False)])
def test_evento_com_hora_entra_pelo_dia_do_inicio_ao_dia_do_fim(conn, g, de, ate, entra):
    _com(conn, g, [_evento("h", inicio="2026-12-14T22:00:00-03:00", fim="2026-12-15T02:00:00-03:00")])
    assert (_ids(conn, de, ate) == ["h"]) is entra


@pytest.mark.parametrize("inicio, fim, de, entra", [
    ("2026-12-14T23:00:00-03:00", "2026-12-15T00:00:00-03:00", "2026-12-14", True),
    ("2026-12-14T23:00:00-03:00", "2026-12-15T00:00:00-03:00", "2026-12-15", False),   # ends at midnight sharp
    ("2026-12-14T23:00:00-03:00", "2026-12-15T00:00:01-03:00", "2026-12-15", True),
    ("2026-12-15T00:00:00-03:00", "2026-12-15T00:00:00-03:00", "2026-12-15", True)])   # no length, at midnight
def test_evento_que_acaba_a_meia_noite_em_ponto_nao_toca_o_dia_seguinte(conn, g, inicio, fim, de, entra):  # noqa: PLR0913 -- one case per column
    _com(conn, g, [_evento("m", inicio=inicio, fim=fim)])
    assert (_ids(conn, de, de) == ["m"]) is entra


def test_listar_sem_copia_nao_tem_data_e_com_copias_traz_a_mais_antiga(conn, g):
    assert eventos.listar(conn, "2026-12-01", "2026-12-31") == {"eventos": [], "copiado_em": None,
                                                                "desatualizada": False, "reautorizar": []}
    eventos.atualizar(conn, AGORA)
    g.agendas[A1] = [_evento("e1")]
    contas.desmarcar_fonte(conn, A2)
    contas.desmarcar_fonte(conn, A3)
    eventos.atualizar(conn, AGORA + timedelta(minutes=6))
    assert eventos.listar(conn, "2026-12-01", "2026-12-31")["copiado_em"] == (AGORA + timedelta(minutes=6)).isoformat()


def test_listar_nao_mostra_fonte_desmarcada_antes_da_proxima_atualizacao(conn, g):
    _com(conn, g, [_evento("e1")])
    contas.desmarcar_fonte(conn, A1)
    assert _ids(conn, "2026-12-01", "2026-12-31") == []
