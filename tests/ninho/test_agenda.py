"""The agenda's route (df-8x0m.23.21.5): GET /api/agenda/eventos, behind the login and the module
``agenda``, answering from the copy of the Google events in the app database named by NINHO_BANCO.
Google is replaced by fakes and the clock is fixed; people, ids, secrets and tokens are invented."""
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from ninho.agenda import contas, eventos, google, rotas
from ninho.servidor import banco as banco_do_app
from ninho.servidor import pessoas
from tests.ninho.conftest import ANA, BETO, Cliente

AGORA = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
A1, A2 = "agenda-1@exemplo.invalid", "agenda-2@exemplo.invalid"
ROTA = "/api/agenda/eventos"
CHAVES_DO_EVENTO = {"fonte", "id", "titulo", "inicio", "fim", "dia_inteiro", "local", "de_quem"}
AGENDAS: dict = {}   # the events the fake Google answers, per calendar
CHAVES = {"eventos", "copiado_em", "desatualizada", "reautorizar", "sem_conta"}


class RelogioFalso(datetime):
    @classmethod
    def now(cls, tz=None):
        return AGORA.astimezone(tz)


def _evento(id_, inicio, **campos):
    dia = inicio[:10]
    return {"id": id_, "titulo": "Reunião", "inicio": inicio, "fim": f"{dia}T23:00:00-03:00", "dia_inteiro": False,
            "local": None, **campos}


@pytest.fixture
def servidor(banco, monkeypatch):
    """The server with ana on the agenda and beto without it, a fixed clock and a fake Google."""
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_modulos(conn, "ana", ["agenda"])
        pessoas.definir_modulos(conn, "beto", ["lista"])
    monkeypatch.setattr(rotas, "datetime", RelogioFalso)
    monkeypatch.setattr(google, "acesso", lambda *_a, **_k: "token-falso")
    monkeypatch.setattr(google, "eventos", lambda _token, id_agenda, *_a, **_k: AGENDAS.get(id_agenda, []))
    AGENDAS.clear()
    return Cliente()


@pytest.fixture
def com_conta(servidor, banco):
    """Ana authorized her account and marked two calendars: hers and the shared one."""
    with banco_do_app.aberto(banco) as conn:
        dona = pessoas.achar(conn, "ana")[0]["id"]
        contas.guardar_conta(conn, dona, "cliente-falso", "segredo-falso", "refresh-falso")
        contas.marcar_fonte(conn, A1, dona, "Ana", dona)
        contas.marcar_fonte(conn, A2, dona, "Casa", contas.CONJUNTO)
    return dona


def _pedir(servidor, consulta="", auth=ANA):
    return servidor.get(f"{ROTA}{consulta}", auth=auth)


def test_pede_a_senha(servidor):
    r = _pedir(servidor, auth=None)
    assert r.status_code == 401
    assert "www-authenticate" not in r.headers


def test_sem_o_modulo_e_403(servidor):
    r = _pedir(servidor, auth=BETO)
    assert r.status_code == 403
    assert "agenda" in r.json()["detail"]


def test_sem_ninho_banco_e_503(servidor, monkeypatch):
    monkeypatch.delenv("NINHO_BANCO")
    assert _pedir(servidor).status_code == 503


def test_sem_conta_autorizada_e_lista_vazia_e_nao_chama_o_google(servidor, monkeypatch):
    chamadas = []
    monkeypatch.setattr(eventos, "atualizar", lambda *_: chamadas.append(1))
    r = _pedir(servidor)
    assert r.status_code == 200
    assert r.json() == {"eventos": [], "copiado_em": None, "desatualizada": False, "reautorizar": [], "sem_conta": True}
    assert chamadas == []


def test_devolve_os_eventos_das_fontes_marcadas_com_de_quem(servidor, com_conta):
    AGENDAS[A1] = [_evento("e1", "2026-12-11T09:00:00-03:00", local="Sala")]
    AGENDAS[A2] = [_evento("e2", "2026-12-12T09:00:00-03:00", titulo="Jantar")]
    r = _pedir(servidor)
    assert r.status_code == 200
    corpo = r.json()
    assert set(corpo) == CHAVES
    assert [(e["id"], e["titulo"], e["de_quem"]) for e in corpo["eventos"]] == [
        ("e1", "Reunião", com_conta), ("e2", "Jantar", contas.CONJUNTO)]
    assert all(set(e) == CHAVES_DO_EVENTO for e in corpo["eventos"])
    assert corpo["eventos"][0]["local"] == "Sala"
    assert corpo["copiado_em"] is not None
    assert (corpo["desatualizada"], corpo["sem_conta"]) == (False, False)


def test_a_janela_padrao_vai_de_hoje_a_trinta_dias(servidor, com_conta):
    AGENDAS[A1] = [_evento("ontem", "2026-12-09T09:00:00-03:00"), _evento("hoje", "2026-12-10T09:00:00-03:00"),
                   _evento("dia30", "2027-01-09T09:00:00-03:00"), _evento("dia31", "2027-01-10T09:00:00-03:00")]
    ids = [e["id"] for e in _pedir(servidor).json()["eventos"]]
    assert ids == ["hoje", "dia30"]


def test_de_e_ate_escolhem_a_janela_e_ate_padrao_e_trinta_dias_depois_de_de(servidor, com_conta):
    AGENDAS[A1] = [_evento("a", "2026-12-01T09:00:00-03:00"), _evento("b", "2026-12-20T09:00:00-03:00"),
                   _evento("c", "2026-12-31T09:00:00-03:00")]
    assert [e["id"] for e in _pedir(servidor, "?de=2026-12-01&ate=2026-12-20").json()["eventos"]] == ["a", "b"]
    assert [e["id"] for e in _pedir(servidor, "?de=2026-12-01").json()["eventos"]] == ["a", "b", "c"]


@pytest.mark.parametrize("consulta", ["?de=ontem", "?ate=2026-13-01", "?de=2026-12-1x", "?de=", "?de=2026-02-30",
                                      "?de=20261210", "?ate=2026-W50", "?de=2026-12-10T10:00"])
def test_data_invalida_e_422(servidor, com_conta, consulta):
    r = _pedir(servidor, consulta)
    assert r.status_code == 422
    assert "AAAA-MM-DD" in r.json()["detail"]


def test_ate_antes_de_de_e_422(servidor, com_conta):
    r = _pedir(servidor, "?de=2026-12-10&ate=2026-12-09")
    assert r.status_code == 422
    assert "antes" in r.json()["detail"]


def test_ate_sozinho_antes_de_hoje_diz_que_o_periodo_comeca_hoje(servidor, com_conta):
    r = _pedir(servidor, "?ate=2000-01-01")
    assert r.status_code == 422
    assert "hoje" in r.json()["detail"]


def test_de_nos_ultimos_dias_do_calendario_nao_quebra(servidor, com_conta):
    r = _pedir(servidor, "?de=9999-12-15")
    assert r.status_code == 200
    assert r.json()["eventos"] == []


def test_janela_maior_que_o_limite_e_422_e_no_limite_passa(servidor, com_conta):
    assert _pedir(servidor, "?de=2026-01-01&ate=2027-02-06").status_code == 422   # 401 days
    assert _pedir(servidor, "?de=2026-01-01&ate=2027-02-05").status_code == 200   # 400 days


def test_banco_travado_no_atualizar_serve_a_copia_como_desatualizada(servidor, com_conta, monkeypatch):
    AGENDAS[A1] = [_evento("e1", "2026-12-11T09:00:00-03:00")]
    assert _pedir(servidor).json()["desatualizada"] is False

    def travado(*_):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(eventos, "atualizar", travado)
    r = _pedir(servidor)
    assert r.status_code == 200
    corpo = r.json()
    assert [e["id"] for e in corpo["eventos"]] == ["e1"]
    assert corpo["desatualizada"] is True
    assert corpo["copiado_em"] is not None


def test_google_que_falha_serve_a_copia_antiga_como_desatualizada_e_nao_mostra_o_erro(servidor, com_conta, monkeypatch):
    AGENDAS[A1] = [_evento("e1", "2026-12-11T09:00:00-03:00")]
    assert _pedir(servidor).status_code == 200

    def cai(*_a, **_k):
        raise google.ErroGoogle(500, "segredo-do-erro-do-google")

    monkeypatch.setattr(google, "eventos", cai)
    monkeypatch.setattr(eventos, "VALIDADE", timedelta(seconds=-1))
    r = _pedir(servidor)
    assert r.status_code == 200
    assert [e["id"] for e in r.json()["eventos"]] == ["e1"]
    assert (r.json()["desatualizada"], r.json()["reautorizar"]) == (True, [])
    assert "segredo" not in r.text


def test_token_morto_serve_a_copia_e_pede_para_reautorizar_a_conta(servidor, com_conta, monkeypatch):
    AGENDAS[A1] = [_evento("e1", "2026-12-11T09:00:00-03:00")]
    assert _pedir(servidor).json()["reautorizar"] == []

    def morto(*_a, **_k):
        raise google.ErroGoogle(400, "invalid_grant: segredo-do-erro", reautorizar=True)

    monkeypatch.setattr(google, "acesso", morto)
    monkeypatch.setattr(eventos, "VALIDADE", timedelta(seconds=-1))
    corpo = _pedir(servidor).json()
    assert [e["id"] for e in corpo["eventos"]] == ["e1"]
    assert (corpo["desatualizada"], corpo["reautorizar"]) == (True, [com_conta])
    assert "segredo" not in str(corpo)


def test_a_resposta_nunca_leva_credencial(servidor, com_conta):
    AGENDAS[A1] = [_evento("e1", "2026-12-11T09:00:00-03:00")]
    texto = _pedir(servidor).text
    for segredo in ("cliente-falso", "segredo-falso", "refresh-falso", "token-falso"):
        assert segredo not in texto
