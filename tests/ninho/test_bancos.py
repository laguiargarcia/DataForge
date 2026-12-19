"""Connecting a bank (df-qrc49.6): the connect token of the person logged in and the registration of the
item Pluggy Connect created, over the server's routes, with a fake Pluggy behind an httpx.MockTransport.
Every id and key is invented."""
import json
import sqlite3
from contextlib import closing

import httpx
import pytest

from ninho import banco as banco_de_edicoes
from ninho.financas import pastas, pluggy
from ninho.financas.regras import itens
from tests.ninho.conftest import ANA, BETO, IDS

TOKEN = "/api/financas/bancos/token"
BANCOS = "/api/financas/bancos"
ORIGEM = "https://testserver"
NOVO, VELHO, OUTRO, DO_BETO = (f"aaaaaaaa-0000-4000-8000-00000000000{n}" for n in range(1, 5))   # invented item ids


class PluggyFalso:
    """Pluggy as the server's client sees it: items with their connector, tag and accounts."""

    def __init__(self):
        self.itens: dict[str, dict] = {}
        self.pedidos: list[tuple[str, str, dict | None]] = []
        self.apagados: list[str] = []
        self.falha: tuple[str, str] | None = None   # (method, start of the path) that answers 500
        self.ao_pedir_contas = None                 # called once, at the first GET /accounts: "meanwhile, another request..."

    def por(self, item_id: str, pessoa: str | None, contas: list[str], conector: int = pluggy.MEU_PLUGGY, status: str = "UPDATED"):
        self.itens[item_id] = {"id": item_id, "connector": {"id": conector}, "clientUserId": pessoa, "status": status, "contas": contas}

    def tratar(self, pedido: httpx.Request) -> httpx.Response:   # noqa: PLR0911 -- one return per route of the fake
        caminho, metodo = pedido.url.path, pedido.method
        corpo = json.loads(pedido.content) if pedido.content else None
        self.pedidos.append((metodo, caminho, corpo))
        if self.falha and metodo == self.falha[0] and caminho.startswith(self.falha[1]):
            return httpx.Response(500, json={"message": "segredo-do-corpo"})
        if caminho == "/auth":
            return httpx.Response(200, json={"apiKey": "chave-falsa"})
        assert pedido.headers["X-API-KEY"] == "chave-falsa"
        if caminho == "/connect_token":
            return httpx.Response(200, json={"accessToken": "token-falso"})
        if caminho == "/accounts":
            if self.ao_pedir_contas:
                agora, self.ao_pedir_contas = self.ao_pedir_contas, None
                agora()
            item = self.itens.get(pedido.url.params["itemId"])
            return httpx.Response(200, json={"results": [{"id": c} for c in item["contas"]]}) if item else httpx.Response(404, json={})
        item_id = caminho.removeprefix("/items/")
        if item_id not in self.itens:
            return httpx.Response(404, json={})
        if metodo == "DELETE":
            del self.itens[item_id]
            self.apagados.append(item_id)
            return httpx.Response(200, json={"count": 1})
        return httpx.Response(200, json={k: v for k, v in self.itens[item_id].items() if k != "contas"})


@pytest.fixture
def falso(cliente, workspace, monkeypatch):
    """The fake Pluggy behind the server's client, and the house's keys in the state folder's .env."""
    (pastas.estado(workspace) / ".env").write_text("CLIENT_ID=id-falso\nCLIENT_SECRET=segredo-falso\n", encoding="utf-8")
    pluggy_falso = PluggyFalso()
    monkeypatch.setattr(pluggy, "_cliente", lambda: httpx.Client(base_url="https://pluggy.falso", transport=httpx.MockTransport(pluggy_falso.tratar)))
    return pluggy_falso


def _guardados(workspace) -> list[tuple]:
    with closing(sqlite3.connect(banco_de_edicoes.caminho(workspace))) as conn:
        return [(i.numero, i.item_id, i.pessoa, i.estado) for i in itens.ler(conn)]


def _ja_na_coleta(workspace, item_id: str, pessoa: str) -> int:
    with closing(sqlite3.connect(banco_de_edicoes.caminho(workspace))) as conn:
        return itens.guardar(conn, item_id, pessoa)


def _na_tabela(workspace, funcao, *args):
    with closing(sqlite3.connect(banco_de_edicoes.caminho(workspace))) as conn:
        return funcao(conn, *args)


# --- the token -------------------------------------------------------------------------------------

def test_o_token_e_pedido_com_o_id_de_quem_esta_logado_e_sem_avoid_duplicates(cliente, falso):
    r = cliente.post(TOKEN, json={}, auth=ANA)
    assert (r.status_code, r.json()) == (200, {"connect_token": "token-falso"})
    assert falso.pedidos[0] == ("POST", "/auth", {"clientId": "id-falso", "clientSecret": "segredo-falso"})
    assert falso.pedidos[1] == ("POST", "/connect_token", {"options": {"clientUserId": IDS[ANA]}})


def test_o_retorno_vai_no_token_quando_e_um_endereco_https_da_propria_tela(cliente, falso):
    retorno = f"{ORIGEM}/?tela=ajustes"
    r = cliente.post(TOKEN, json={"retorno": retorno}, auth=ANA, headers={"Origin": ORIGEM})
    assert r.status_code == 200
    assert falso.pedidos[1][2] == {"options": {"clientUserId": IDS[ANA], "oauthRedirectUri": retorno}}


@pytest.mark.parametrize(("retorno", "origem"), [
    ("https://outro.exemplo/", ORIGEM),                # somebody else's address
    (f"{ORIGEM}.outro.exemplo/", ORIGEM),              # an address that only starts like the screen's
    ("http://testserver/", "http://testserver"),       # not HTTPS
    (f"{ORIGEM}/", None),                              # no Origin to compare with
])
def test_um_retorno_que_nao_e_da_propria_tela_em_https_e_recusado_sem_pedir_nada_ao_pluggy(cliente, falso, retorno, origem):
    r = cliente.post(TOKEN, json={"retorno": retorno}, auth=ANA, headers={"Origin": origem} if origem else {})
    assert r.status_code == 422
    assert falso.pedidos == []


def test_sem_as_chaves_do_pluggy_o_token_responde_503(cliente, falso, workspace):
    (pastas.estado(workspace) / ".env").write_text("CLIENT_ID=id-falso\n", encoding="utf-8")
    assert cliente.post(TOKEN, json={}, auth=ANA).status_code == 503


def test_uma_falha_do_pluggy_responde_502_com_a_rota_e_o_status_e_nada_do_corpo(cliente, falso):
    falso.falha = ("POST", "/connect_token")
    r = cliente.post(TOKEN, json={}, auth=ANA)
    assert r.status_code == 502
    assert r.json()["detail"] == "o Pluggy respondeu 500 a POST /connect_token"


@pytest.mark.parametrize(("metodo_e_rota", "corpo"), [(TOKEN, {}), (BANCOS, {"item_id": NOVO})])
def test_quem_nao_tem_o_modulo_financas_recebe_403(cliente, falso, metodo_e_rota, corpo):
    assert cliente.post(metodo_e_rota, json=corpo, auth=BETO).status_code == 403   # beto has no finances
    assert falso.pedidos == []


# --- the registration ------------------------------------------------------------------------------

def test_registrar_grava_o_item_com_a_pessoa_da_sessao(cliente, falso, workspace):
    falso.por(NOVO, IDS[ANA], ["conta-1", "conta-2"])
    r = cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA)
    assert (r.status_code, r.json()) == (200, {"numero": 1, "trocou": False})
    assert _guardados(workspace) == [(1, NOVO, IDS[ANA], itens.ATIVO)]
    assert falso.apagados == []


def test_um_item_ainda_atualizando_e_registrado(cliente, falso, workspace):
    falso.por(NOVO, IDS[ANA], ["conta-1"], status="UPDATING")
    assert cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA).status_code == 200
    assert len(_guardados(workspace)) == 1


def test_o_mesmo_item_da_mesma_pessoa_de_novo_responde_o_mesmo_numero_sem_perguntar_ao_pluggy(cliente, falso, workspace):
    falso.por(NOVO, IDS[ANA], ["conta-1"])
    primeira = cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA).json()
    falso.pedidos.clear()
    r = cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA)
    assert (r.status_code, r.json()["numero"]) == (200, primeira["numero"])
    assert [p[:2] for p in falso.pedidos] == [("POST", "/auth")]
    assert len(_guardados(workspace)) == 1


@pytest.mark.parametrize("dono_no_pluggy", [IDS[BETO], None, "nao-existe"])
def test_item_de_outra_pessoa_ou_que_o_pluggy_nao_conhece_e_recusado_sem_gravar_nem_apagar(cliente, falso, workspace, dono_no_pluggy):
    if dono_no_pluggy != "nao-existe":
        falso.por(NOVO, dono_no_pluggy, ["conta-1"])
    r = cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA)
    assert r.status_code == 404
    assert _guardados(workspace) == []
    assert falso.apagados == []


def test_item_de_outro_conector_e_recusado_sem_gravar(cliente, falso, workspace):
    falso.por(NOVO, IDS[ANA], ["conta-1"], conector=201)
    assert cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA).status_code == 422
    assert _guardados(workspace) == []


def test_item_com_as_contas_de_um_item_ativo_da_mesma_pessoa_troca_o_velho_e_o_apaga_no_pluggy(cliente, falso, workspace):
    falso.por(VELHO, None, ["conta-1", "conta-2"])   # connected by hand, before the screen: no tag
    falso.por(OUTRO, None, ["conta-9"])
    _ja_na_coleta(workspace, VELHO, IDS[ANA])
    _ja_na_coleta(workspace, OUTRO, IDS[ANA])
    falso.por(NOVO, IDS[ANA], ["conta-2", "conta-1"])
    r = cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA)
    assert (r.status_code, r.json()) == (200, {"numero": 3, "trocou": True})
    assert _guardados(workspace) == [(1, VELHO, IDS[ANA], itens.REMOVIDO), (2, OUTRO, IDS[ANA], itens.ATIVO),
                                     (3, NOVO, IDS[ANA], itens.ATIVO)]
    assert falso.apagados == [VELHO]


def test_a_troca_vale_mesmo_quando_o_pluggy_falha_ao_apagar_o_velho(cliente, falso, workspace):
    falso.por(VELHO, None, ["conta-1"])
    _ja_na_coleta(workspace, VELHO, IDS[ANA])
    falso.por(NOVO, IDS[ANA], ["conta-1"])
    falso.falha = ("DELETE", "/items/")
    r = cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA)
    assert (r.status_code, r.json()["trocou"]) == (200, True)
    assert [linha[3] for linha in _guardados(workspace)] == [itens.REMOVIDO, itens.ATIVO]


def test_um_item_removido_nao_conta_como_as_mesmas_contas(cliente, falso, workspace):
    falso.por(VELHO, None, ["conta-1"])
    _na_tabela(workspace, itens.remover, _ja_na_coleta(workspace, VELHO, IDS[ANA]))
    falso.por(NOVO, IDS[ANA], ["conta-1"])
    assert cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA).json() == {"numero": 2, "trocou": False}
    assert falso.apagados == []


def test_item_com_conta_de_um_item_ativo_de_outra_pessoa_e_recusado_e_apagado_no_pluggy(cliente, falso, workspace):
    falso.por(DO_BETO, None, ["conta-1", "conta-2"])
    _ja_na_coleta(workspace, DO_BETO, IDS[BETO])
    falso.por(NOVO, IDS[ANA], ["conta-2", "conta-3"])
    r = cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA)
    assert r.status_code == 409
    assert _guardados(workspace) == [(1, DO_BETO, IDS[BETO], itens.ATIVO)]
    assert falso.apagados == [NOVO]


def test_uma_falha_do_pluggy_ao_comparar_as_contas_nao_grava_nada(cliente, falso, workspace):
    falso.por(NOVO, IDS[ANA], ["conta-1"])
    falso.falha = ("GET", "/accounts")
    assert cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA).status_code == 502
    assert _guardados(workspace) == []


def test_nenhuma_resposta_nem_log_do_registro_leva_o_id_do_item(cliente, falso, workspace, caplog):
    falso.por(DO_BETO, None, ["conta-1"])
    _ja_na_coleta(workspace, DO_BETO, IDS[BETO])
    falso.por(NOVO, IDS[ANA], ["conta-1"])
    falso.falha = ("DELETE", "/items/")
    r = cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA)
    assert r.status_code == 409
    assert NOVO not in r.text + caplog.text
    assert DO_BETO not in r.text + caplog.text


@pytest.mark.parametrize("item_id", [NOVO + "#x", "x/../../auth", f"{NOVO}/../{VELHO}", "", " "])
def test_um_id_que_nao_e_um_uuid_e_recusado_sem_pedir_nada_ao_pluggy(cliente, falso, workspace, item_id):
    falso.por(NOVO, IDS[ANA], ["conta-1"])
    assert cliente.post(BANCOS, json={"item_id": item_id}, auth=ANA).status_code == 422
    assert falso.pedidos == []
    assert _guardados(workspace) == []


def test_um_item_que_ainda_nao_lista_contas_e_recusado_como_cedo_sem_gravar(cliente, falso, workspace):
    falso.por(VELHO, None, ["conta-1"])
    _ja_na_coleta(workspace, VELHO, IDS[ANA])
    falso.por(NOVO, IDS[ANA], [], status="UPDATING")
    assert cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA).status_code == 425
    assert [linha[1:] for linha in _guardados(workspace)] == [(VELHO, IDS[ANA], itens.ATIVO)]
    assert falso.apagados == []


def test_um_item_ja_guardado_para_outra_pessoa_responde_como_um_que_o_pluggy_nao_conhece(cliente, falso, workspace):
    _ja_na_coleta(workspace, DO_BETO, IDS[BETO])
    desconhecido = cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA)
    do_beto = cliente.post(BANCOS, json={"item_id": DO_BETO}, auth=ANA)
    assert (do_beto.status_code, do_beto.json()) == (404, desconhecido.json())
    assert falso.apagados == []


def test_um_item_que_a_pessoa_desconectou_nao_volta_pelo_mesmo_id(cliente, falso, workspace):
    falso.por(NOVO, IDS[ANA], ["conta-1"])
    _na_tabela(workspace, itens.remover, _ja_na_coleta(workspace, NOVO, IDS[ANA]))
    assert cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA).status_code == 409
    assert _guardados(workspace) == [(1, NOVO, IDS[ANA], itens.REMOVIDO)]


def test_sem_o_banco_do_app_o_registro_responde_503_sem_criar_o_arquivo(cliente, falso, workspace):
    arquivo = banco_de_edicoes.caminho(workspace)
    arquivo.unlink()
    assert cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA).status_code == 503
    assert not arquivo.exists()


def test_um_velho_parado_e_todo_velho_com_as_mesmas_contas_saem_na_troca(cliente, falso, workspace):
    falso.por(VELHO, None, ["conta-1"])
    falso.por(OUTRO, None, ["conta-2"])
    _na_tabela(workspace, itens.marcar_parado, _ja_na_coleta(workspace, VELHO, IDS[ANA]), True)
    _ja_na_coleta(workspace, OUTRO, IDS[ANA])
    falso.por(NOVO, IDS[ANA], ["conta-1", "conta-2"])
    assert cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA).json() == {"numero": 3, "trocou": True}
    assert [linha[3] for linha in _guardados(workspace)] == [itens.REMOVIDO, itens.REMOVIDO, itens.ATIVO]
    assert sorted(falso.apagados) == sorted([VELHO, OUTRO])


def test_dois_registros_do_mesmo_item_ao_mesmo_tempo_respondem_o_mesmo_numero(cliente, falso, workspace):
    """The phone hands the id twice; here the other request writes while this one is asking Pluggy."""
    falso.por(NOVO, IDS[ANA], ["conta-1"])
    falso.ao_pedir_contas = lambda: _ja_na_coleta(workspace, NOVO, IDS[ANA])
    r = cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA)
    assert (r.status_code, r.json()) == (200, {"numero": 1, "trocou": False})
    assert len(_guardados(workspace)) == 1


def test_duas_reconexoes_do_mesmo_item_ao_mesmo_tempo_respondem_o_mesmo_numero(cliente, falso, workspace):
    falso.por(VELHO, None, ["conta-1"])
    _ja_na_coleta(workspace, VELHO, IDS[ANA])
    falso.por(NOVO, IDS[ANA], ["conta-1"])
    falso.ao_pedir_contas = lambda: _na_tabela(workspace, itens.trocar, 1, NOVO)
    r = cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA)
    assert (r.status_code, r.json()["numero"]) == (200, 2)
    assert [linha[3] for linha in _guardados(workspace)] == [itens.REMOVIDO, itens.ATIVO]
