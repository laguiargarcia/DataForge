"""The client of Google Calendar (df-8x0m.23.21.2): every call goes through an httpx.MockTransport,
none reaches the network. Ids, tokens and secrets are invented."""
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from ninho.agenda import google

ID, SEGREDO, REDIRECT = "cliente-falso.apps.example", "segredo-falso", "http://localhost:8765/volta"


def _cliente(responder):
    pedidos = []

    def tratar(pedido: httpx.Request) -> httpx.Response:
        assert str(pedido.url) not in {str(p.url) for p in pedidos}, "o mesmo pedido foi feito duas vezes"
        assert pedido.extensions["timeout"]["read"] == google._TIMEOUT
        pedidos.append(pedido)
        return responder(pedido)

    return httpx.Client(transport=httpx.MockTransport(tratar)), pedidos


def _json(corpo, status=200):
    return lambda _pedido: httpx.Response(status, json=corpo)


def test_url_de_autorizacao_pede_so_leitura_e_acesso_offline():
    url = urlparse(google.url_de_autorizacao(ID, REDIRECT, "estado-1"))
    q = {k: v[0] for k, v in parse_qs(url.query).items()}
    assert f"{url.scheme}://{url.netloc}{url.path}" == "https://accounts.google.com/o/oauth2/v2/auth"
    assert q["scope"] == google.ESCOPO == "https://www.googleapis.com/auth/calendar.readonly"
    assert (q["access_type"], q["prompt"], q["response_type"]) == ("offline", "consent", "code")
    assert (q["client_id"], q["redirect_uri"], q["state"]) == (ID, REDIRECT, "estado-1")


def test_trocar_codigo_devolve_o_refresh_token():
    cliente, pedidos = _cliente(_json({"access_token": "a", "refresh_token": "refresh-falso"}))
    assert google.trocar_codigo(ID, SEGREDO, "codigo-falso", REDIRECT, cliente) == "refresh-falso"
    assert str(pedidos[0].url) == "https://oauth2.googleapis.com/token"
    assert pedidos[0].method == "POST"
    assert {k: v[0] for k, v in parse_qs(pedidos[0].content.decode()).items()} == {
        "grant_type": "authorization_code", "code": "codigo-falso", "client_id": ID,
        "client_secret": SEGREDO, "redirect_uri": REDIRECT}


def test_trocar_codigo_sem_refresh_token_falha():
    cliente, _ = _cliente(_json({"access_token": "a"}))
    with pytest.raises(google.ErroGoogle, match="refresh_token"):
        google.trocar_codigo(ID, SEGREDO, "c", REDIRECT, cliente)


def test_trocar_codigo_recusa_o_refresh_token_que_expira():
    cliente, _ = _cliente(_json({"access_token": "a", "refresh_token": "r", "refresh_token_expires_in": 604799}))
    with pytest.raises(google.ErroGoogle, match="604799 s.*modo de teste"):
        google.trocar_codigo(ID, SEGREDO, "c", REDIRECT, cliente)


def test_acesso_renova_com_o_refresh_token():
    cliente, pedidos = _cliente(_json({"access_token": "acesso-falso", "expires_in": 3599}))
    assert google.acesso(ID, SEGREDO, "refresh-falso", cliente) == "acesso-falso"
    assert {k: v[0] for k, v in parse_qs(pedidos[0].content.decode()).items()} == {
        "grant_type": "refresh_token", "refresh_token": "refresh-falso", "client_id": ID, "client_secret": SEGREDO}


@pytest.mark.parametrize("status, corpo, reautorizar", [
    (400, {"error": "invalid_grant", "error_description": "Token has been expired or revoked."}, True),
    (400, {"error": "invalid_request"}, False),
    (500, {"error": {"message": "Backend Error"}}, False),
    (503, None, False)])
def test_so_o_token_morto_pede_para_reautorizar(status, corpo, reautorizar):
    cliente, _ = _cliente(_json(corpo, status) if corpo else lambda _p: httpx.Response(status, text="fora"))
    with pytest.raises(google.ErroGoogle) as erro:
        google.acesso(ID, SEGREDO, "refresh-falso", cliente)
    assert (erro.value.status, erro.value.reautorizar) == (status, reautorizar)


def test_agendas_junta_todas_as_paginas_e_manda_o_acesso():
    paginas = {None: {"items": [{"id": "a@example.test", "summary": "Casa", "accessRole": "owner"}],
                      "nextPageToken": "p2"},
               "p2": {"items": [{"id": "b@example.test", "accessRole": "reader"}]}}
    cliente, pedidos = _cliente(lambda p: httpx.Response(200, json=paginas[p.url.params.get("pageToken")]))
    assert google.agendas("acesso-falso", cliente) == [
        {"id": "a@example.test", "nome": "Casa", "papel": "owner"},
        {"id": "b@example.test", "nome": "", "papel": "reader"}]
    assert len(pedidos) == 2
    assert pedidos[0].url.path == "/calendar/v3/users/me/calendarList"
    assert [p.url.params.get("pageToken") for p in pedidos] == [None, "p2"]
    assert pedidos[0].url.params["maxResults"] == "250"
    assert pedidos[0].headers["authorization"] == "Bearer acesso-falso"


def test_eventos_normaliza_pagina_filtra_cancelados_e_codifica_o_id():
    paginas = {None: {"items": [
        {"id": "e1", "status": "confirmed", "summary": "Dentista", "location": "Rua Falsa 1",
         "start": {"dateTime": "2026-12-12T09:00:00-03:00"}, "end": {"dateTime": "2026-12-12T10:00:00-03:00"}},
        {"id": "e2", "status": "cancelled", "start": {"date": "2026-12-13"}, "end": {"date": "2026-12-14"}}],
        "nextPageToken": "p2"},
        "p2": {"items": [
            {"id": "e3", "status": "confirmed", "start": {"date": "2026-12-15"}, "end": {"date": "2026-12-16"}}]}}
    cliente, pedidos = _cliente(lambda p: httpx.Response(200, json=paginas[p.url.params.get("pageToken")]))
    achados = google.eventos("acesso-falso", "fam#x@group.example.test", "2026-12-03T00:00:00Z",
                             "2027-03-10T00:00:00Z", cliente)
    assert achados == [
        {"id": "e1", "titulo": "Dentista", "inicio": "2026-12-12T09:00:00-03:00",
         "fim": "2026-12-12T10:00:00-03:00", "dia_inteiro": False, "local": "Rua Falsa 1"},
        {"id": "e3", "titulo": "", "inicio": "2026-12-15", "fim": "2026-12-16", "dia_inteiro": True, "local": ""}]
    assert pedidos[0].url.raw_path.startswith(b"/calendar/v3/calendars/fam%23x%40group.example.test/events?")
    q = pedidos[0].url.params
    assert (q["singleEvents"], q["orderBy"], q["timeMin"], q["timeMax"], q["maxResults"]) == (
        "true", "startTime", "2026-12-03T00:00:00Z", "2027-03-10T00:00:00Z", "250")
    assert [p.url.params.get("pageToken") for p in pedidos] == [None, "p2"]


def test_erro_do_google_traz_o_status_e_a_mensagem():
    cliente, _ = _cliente(_json({"error": {"code": 404, "message": "Not Found"}}, 404))
    with pytest.raises(google.ErroGoogle) as erro:
        google.eventos("t", "x", "a", "b", cliente)
    assert erro.value.status == 404
    assert "Not Found" in str(erro.value)
    assert "Calendar API" not in str(erro.value)


def test_403_avisa_para_conferir_a_api_ativada():
    cliente, _ = _cliente(_json({"error": {"code": 403, "message": "Access Not Configured"}}, 403))
    with pytest.raises(google.ErroGoogle) as erro:
        google.agendas("t", cliente)
    assert erro.value.status == 403
    assert "Access Not Configured" in str(erro.value)
    assert "Google Calendar API está ativada" in str(erro.value)


def test_erro_do_endpoint_de_token_e_do_corpo_oauth():
    cliente, _ = _cliente(_json({"error": "invalid_grant", "error_description": "Bad Request"}, 400))
    with pytest.raises(google.ErroGoogle, match="invalid_grant: Bad Request"):
        google.acesso(ID, SEGREDO, "r", cliente)


def test_erro_com_corpo_que_nao_e_json_leva_o_texto_do_status_e_nao_o_corpo():
    cliente, _ = _cliente(lambda _p: httpx.Response(502, text="<html>pagina-do-proxy</html>"))
    with pytest.raises(google.ErroGoogle) as erro:
        google.agendas("t", cliente)
    assert erro.value.status == 502
    assert "Bad Gateway" in str(erro.value)
    assert "pagina-do-proxy" not in str(erro.value)


@pytest.mark.parametrize("resposta", [
    httpx.Response(200, text="<html>portal</html>"),
    httpx.Response(200, json=["lista", "no", "lugar", "do", "objeto"]),
])
def test_sucesso_com_corpo_inesperado_e_erro_do_google(resposta):
    cliente, _ = _cliente(lambda _p: resposta)
    with pytest.raises(google.ErroGoogle, match="JSON esperado"):
        google.agendas("t", cliente)


def test_acesso_sem_access_token_e_erro_do_google():
    cliente, _ = _cliente(_json({}))
    with pytest.raises(google.ErroGoogle, match="access_token"):
        google.acesso(ID, SEGREDO, "refresh-falso", cliente)


def test_rede_que_falha_e_erro_do_google_com_status_zero():
    def cair(pedido):
        raise httpx.ConnectTimeout("sem rede", request=pedido)

    cliente, _ = _cliente(cair)
    with pytest.raises(google.ErroGoogle) as erro:
        google.eventos("t", "x", "a", "b", cliente)
    assert erro.value.status == 0
    assert "ConnectTimeout" in str(erro.value)


def test_sem_cliente_a_chamada_leva_timeout(monkeypatch):
    vistos = {}

    class Falso(httpx.Client):
        def __init__(self, **kw):
            vistos.update(kw)
            super().__init__(transport=httpx.MockTransport(lambda _p: httpx.Response(200, json={"items": []})))

    monkeypatch.setattr(google.httpx, "Client", Falso)
    assert google.agendas("t") == []
    assert vistos["timeout"] == google._TIMEOUT
