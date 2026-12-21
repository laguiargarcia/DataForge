"""Connecting a bank (df-qrc49.6) and the connections a person has (df-qrc49.7): the connect token of the
person logged in, the registration of the item Pluggy Connect created, the list with how each connection
is, marking one as stopped and disconnecting, over the server's routes, with a fake Pluggy behind an httpx.MockTransport.
Every id and key is invented."""
import json
import shutil
import sqlite3
from contextlib import closing
from datetime import UTC, datetime

import httpx
import polars as pl
import pytest

from ninho import banco as banco_de_edicoes
from ninho.financas import aplicar, bancos, pastas, pluggy
from ninho.financas.publicadas import PUBLICADAS
from ninho.financas.regras import itens
from ninho.servidor import banco as banco_do_app
from ninho.servidor import pessoas
from tests.ninho.conftest import ANA, BETO, IDS

TOKEN = "/api/financas/bancos/token"
BANCOS = "/api/financas/bancos"
ORIGEM = "https://testserver"
NOVO, VELHO, OUTRO, DO_BETO = (f"aaaaaaaa-0000-4000-8000-00000000000{n}" for n in range(1, 5))   # invented item ids
COLETA = {"run_id": "rodada-falsa"}   # the run the fake engine starts


class PluggyFalso:
    """Pluggy as the server's client sees it: items with their connector, tag and accounts."""

    def __init__(self):
        self.itens: dict[str, dict] = {}
        self.pedidos: list[tuple[str, str, dict | None]] = []
        self.apagados: list[str] = []
        self.falha: tuple[str, str] | None = None   # (method, start of the path) that answers 500
        self.ao_pedir_contas = None                 # called once, at the first GET /accounts: "meanwhile, another request..."
        self.ao_motor: list[list[str]] = []         # the arguments of each call to the engine
        self.ocupado = False                        # the engine's workspace is held by another run
        self.atualiza_em: dict[str, int] = {}       # item -> how many more GET /items answer UPDATING before UPDATED

    def motor(self, _workspace, argumentos, *_):
        """The engine: a run asked with refuse is accepted, or refused while ``ocupado``."""
        self.ao_motor.append(argumentos)
        if self.ocupado:
            return 3, {"run_id": "recusada", "state": "refused", "held_by": {"run_id": "outra", "job": "refazer"}}
        return 0, {**COLETA, "state": "pending"}

    def por(self, item_id: str, pessoa: str | None, contas: list[str | dict], conector: int = pluggy.MEU_PLUGGY, status: str = "UPDATED"):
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
            return httpx.Response(200, json={"results": [c if isinstance(c, dict) else {"id": c} for c in item["contas"]]}) if item else httpx.Response(404, json={})
        item_id = caminho.removeprefix("/items/")
        if item_id not in self.itens:
            return httpx.Response(404, json={})
        if metodo == "DELETE":
            del self.itens[item_id]
            self.apagados.append(item_id)
            return httpx.Response(204)   # no body: nothing of the answer is used
        if self.atualiza_em.get(item_id):
            self.atualiza_em[item_id] -= 1
            return httpx.Response(200, json={k: v for k, v in self.itens[item_id].items() if k != "contas"} | {"status": "UPDATING"})
        return httpx.Response(200, json={k: v for k, v in self.itens[item_id].items() if k != "contas"})


@pytest.fixture
def falso(cliente, workspace, monkeypatch):
    """The fake Pluggy behind the server's client, and the house's keys in the state folder's .env."""
    (pastas.estado(workspace) / ".env").write_text("CLIENT_ID=id-falso\nCLIENT_SECRET=segredo-falso\n", encoding="utf-8")
    pluggy_falso = PluggyFalso()
    monkeypatch.setattr(pluggy, "_cliente", lambda: httpx.Client(base_url="https://pluggy.falso", transport=httpx.MockTransport(pluggy_falso.tratar)))
    monkeypatch.setattr(aplicar, "_chamar", pluggy_falso.motor)   # no test here starts a real job
    monkeypatch.setattr(bancos, "_PASSO_DA_ESPERA", 0)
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
    assert (r.status_code, r.json()) == (200, {"numero": 1, "trocou": False, "coleta": COLETA})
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
    assert (r.status_code, r.json()) == (200, {"numero": 3, "trocou": True, "coleta": COLETA})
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
    assert [i.numero for i in _na_tabela(workspace, itens.a_apagar)] == [1]   # owed, to be tried again


def _removido_vivo_no_pluggy(cliente, falso, workspace) -> None:
    """VELHO taken out of the fetch by a swap whose delete Pluggy failed: removed here, alive there."""
    falso.por(VELHO, None, ["conta-1"])
    _ja_na_coleta(workspace, VELHO, IDS[ANA])
    falso.por(NOVO, IDS[ANA], ["conta-1"])
    falso.falha = ("DELETE", "/items/")
    assert cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA).status_code == 200
    assert VELHO in falso.itens


def _removidos_vivos(falso, workspace) -> list[str]:
    return [item_id for _, item_id, _, estado in _guardados(workspace) if estado == itens.REMOVIDO and item_id in falso.itens]


def test_o_removido_que_o_pluggy_nao_apagou_e_apagado_no_proximo_registro(cliente, falso, workspace):
    _removido_vivo_no_pluggy(cliente, falso, workspace)
    falso.falha = None
    falso.por(OUTRO, IDS[ANA], ["conta-2"])
    assert cliente.post(BANCOS, json={"item_id": OUTRO}, auth=ANA).status_code == 200
    assert falso.apagados == [VELHO]
    assert _removidos_vivos(falso, workspace) == []
    assert _na_tabela(workspace, itens.a_apagar) == []


def test_o_removido_que_o_pluggy_nao_apagou_e_apagado_na_proxima_desconexao(cliente, falso, workspace):
    _removido_vivo_no_pluggy(cliente, falso, workspace)
    falso.falha = None
    assert cliente.delete(f"{BANCOS}/2", auth=ANA).status_code == 204
    assert falso.apagados == [NOVO, VELHO]
    assert _removidos_vivos(falso, workspace) == []
    assert _na_tabela(workspace, itens.a_apagar) == []


def test_enquanto_o_pluggy_falha_o_removido_segue_devido_e_o_registro_seguinte_vale(cliente, falso, workspace):
    _removido_vivo_no_pluggy(cliente, falso, workspace)
    falso.por(OUTRO, IDS[ANA], ["conta-2"])
    assert cliente.post(BANCOS, json={"item_id": OUTRO}, auth=ANA).status_code == 200   # the delete still fails
    assert [i.numero for i in _na_tabela(workspace, itens.a_apagar)] == [1]
    assert [linha[3] for linha in _guardados(workspace)] == [itens.REMOVIDO, itens.ATIVO, itens.ATIVO]


def test_o_removido_que_o_pluggy_ja_nao_tem_deixa_de_ser_devido(cliente, falso, workspace):
    _removido_vivo_no_pluggy(cliente, falso, workspace)
    falso.falha = None
    del falso.itens[VELHO]   # deleted there by hand meanwhile: Pluggy answers 404
    falso.por(OUTRO, IDS[ANA], ["conta-2"])
    assert cliente.post(BANCOS, json={"item_id": OUTRO}, auth=ANA).status_code == 200
    assert _na_tabela(workspace, itens.a_apagar) == []


def test_um_item_removido_nao_conta_como_as_mesmas_contas(cliente, falso, workspace):
    falso.por(VELHO, None, ["conta-1"])
    _na_tabela(workspace, itens.remover, _ja_na_coleta(workspace, VELHO, IDS[ANA]))
    falso.por(NOVO, IDS[ANA], ["conta-1"])
    assert cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA).json() == {"numero": 2, "trocou": False, "coleta": COLETA}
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
    assert cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA).json() == {"numero": 3, "trocou": True, "coleta": COLETA}
    assert [linha[3] for linha in _guardados(workspace)] == [itens.REMOVIDO, itens.REMOVIDO, itens.ATIVO]
    assert sorted(falso.apagados) == sorted([VELHO, OUTRO])


def test_dois_registros_do_mesmo_item_ao_mesmo_tempo_respondem_o_mesmo_numero(cliente, falso, workspace):
    """The phone hands the id twice; here the other request writes while this one is asking Pluggy."""
    falso.por(NOVO, IDS[ANA], ["conta-1"])
    falso.ao_pedir_contas = lambda: _ja_na_coleta(workspace, NOVO, IDS[ANA])
    r = cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA)
    assert (r.status_code, r.json()) == (200, {"numero": 1, "trocou": False, "coleta": "depois"})   # the one that wrote asks for the run
    assert len(_guardados(workspace)) == 1


def test_duas_reconexoes_do_mesmo_item_ao_mesmo_tempo_respondem_o_mesmo_numero(cliente, falso, workspace):
    falso.por(VELHO, None, ["conta-1"])
    _ja_na_coleta(workspace, VELHO, IDS[ANA])
    falso.por(NOVO, IDS[ANA], ["conta-1"])
    falso.ao_pedir_contas = lambda: _na_tabela(workspace, itens.trocar, 1, NOVO)
    r = cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA)
    assert (r.status_code, r.json()["numero"]) == (200, 2)
    assert [linha[3] for linha in _guardados(workspace)] == [itens.REMOVIDO, itens.ATIVO]


# --- the fetch right after the registration (df-qrc49.8) -------------------------------------------

def _pedidos_de_rodada(falso) -> list[list[str]]:
    return [a for a in falso.ao_motor if a[0] == "run"]


def test_um_registro_aceito_pede_a_coleta_na_hora_sem_fila(cliente, falso, workspace):
    falso.por(NOVO, IDS[ANA], ["conta-1"])
    r = cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA)
    assert (r.status_code, r.json()["coleta"]) == (200, COLETA)
    assert falso.ao_motor == [["run", "--detach", "--if-busy", "refuse", "--", workspace.name, "coleta"]]


def test_com_o_workspace_ocupado_o_banco_fica_gravado_e_entra_na_proxima_coleta(cliente, falso, workspace):
    falso.por(NOVO, IDS[ANA], ["conta-1"])
    falso.ocupado = True
    r = cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA)
    assert (r.status_code, r.json()) == (200, {"numero": 1, "trocou": False, "coleta": "depois"})
    assert _guardados(workspace) == [(1, NOVO, IDS[ANA], itens.ATIVO)]
    assert len(_pedidos_de_rodada(falso)) == 1   # refused, and nothing queued after it


def test_um_registro_recusado_nao_pede_coleta(cliente, falso):
    falso.por(NOVO, IDS[BETO], ["conta-1"])        # another person's: 404
    falso.por(OUTRO, IDS[ANA], [])                 # no account yet: 425
    assert [cliente.post(BANCOS, json={"item_id": i}, auth=ANA).status_code for i in (NOVO, OUTRO)] == [404, 425]
    assert falso.ao_motor == []


def test_a_coleta_espera_o_item_terminar_de_carregar_no_pluggy(cliente, falso):
    falso.por(NOVO, IDS[ANA], ["conta-1"])
    falso.atualiza_em[NOVO] = 3   # the check of the registration and two of the wait see it still loading
    assert cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA).json()["coleta"] == COLETA
    assert falso.atualiza_em[NOVO] == 0
    assert len(_pedidos_de_rodada(falso)) == 1


def test_um_item_que_nao_termina_de_carregar_a_tempo_fica_para_a_proxima_coleta(cliente, falso, workspace, monkeypatch):
    monkeypatch.setattr(bancos, "_ESPERA_DO_ITEM", 0)
    falso.por(NOVO, IDS[ANA], ["conta-1"])
    falso.atualiza_em[NOVO] = 99
    r = cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA)
    assert (r.status_code, r.json()["coleta"]) == (200, "depois")
    assert (falso.ao_motor, _guardados(workspace)) == ([], [(1, NOVO, IDS[ANA], itens.ATIVO)])


def test_um_item_com_o_login_recusado_nao_pede_coleta(cliente, falso):
    falso.por(NOVO, IDS[ANA], ["conta-1"], status="LOGIN_ERROR")
    assert cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA).json()["coleta"] == "depois"
    assert falso.ao_motor == []


def test_a_coleta_de_um_banco_novo_conta_para_o_piso_da_tela_que_segue_a_rodada_dele(cliente, falso):
    falso.por(NOVO, IDS[ANA], ["conta-1"])
    cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA)
    r = cliente.post("/api/financas/coleta", json={"origem": "tela"}, auth=ANA)
    assert (r.json()["motivo"], r.json()["run_id"]) == ("recente", COLETA["run_id"])
    assert len(falso.ao_motor) == 1


def test_o_mesmo_item_entregue_de_novo_responde_a_rodada_do_seu_registro_e_nao_pede_outra(cliente, falso):
    falso.por(NOVO, IDS[ANA], ["conta-1"])
    respostas = [cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA).json()["coleta"] for _ in range(3)]
    assert respostas == [COLETA] * 3              # the phone hands the id twice; a reloaded page, once more
    assert len(falso.ao_motor) == 1               # one fetch, whatever state it is in by then


def test_o_item_entregue_de_novo_sem_rodada_lembrada_fica_para_a_proxima_coleta(cliente, falso):
    falso.por(NOVO, IDS[ANA], ["conta-1"])
    falso.ocupado = True
    cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA)
    falso.ocupado = False                         # free now, and still the repeat asks for nothing
    assert cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA).json()["coleta"] == "depois"
    assert len(falso.ao_motor) == 1


def test_a_espera_pelo_item_nao_segura_a_trava_do_aplicar(cliente, falso, monkeypatch):
    travada = []
    monkeypatch.setattr(bancos.time, "sleep", lambda _: travada.append(aplicar._TRAVA.locked()))
    falso.por(NOVO, IDS[ANA], ["conta-1"])
    falso.atualiza_em[NOVO] = 3
    assert cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA).json()["coleta"] == COLETA
    assert travada == [False, False]              # an Aplicar asked meanwhile is not held for those seconds


@pytest.mark.parametrize("falha", ["motor", "pluggy"])
def test_a_falha_do_motor_ou_do_pluggy_na_coleta_nao_desfaz_o_registro(cliente, falso, workspace, monkeypatch, falha):
    falso.por(NOVO, IDS[ANA], ["conta-1"])
    if falha == "motor":
        monkeypatch.setattr(aplicar, "_chamar", lambda *_: (2, {"error": "caminho-desta-máquina"}))
    else:
        falso.ao_pedir_contas = lambda: setattr(falso, "falha", ("GET", "/items/"))   # Pluggy breaks after the registration's checks
    r = cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA)
    assert (r.status_code, r.json()) == (200, {"numero": 1, "trocou": False, "coleta": "depois"})
    assert "caminho" not in r.text
    assert _guardados(workspace) == [(1, NOVO, IDS[ANA], itens.ATIVO)]


# --- the connections: listing, stopping, disconnecting (df-qrc49.7) --------------------------------

ATUALIZADO_EM, COLETADO_EM = datetime(2026, 6, 19, 5, tzinfo=UTC), datetime(2026, 6, 20, 9, tzinfo=UTC)
DO_DEMO = "item-show-0001"   # the item of the synthetic run: number 1 in its fetch, the one its accounts came with
PARADO = BANCOS + "/{}/parado"


@pytest.fixture
def beto_com_financas(banco):
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_modulos(conn, BETO, ["financas", "lista", "desejos"])


@pytest.fixture
def ana_admin(banco):
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_admin(conn, ANA, True)


def _coletado(workspace, *linhas: tuple) -> None:
    """dim_item as a fetch that saw these (item, status, stale) would publish it."""
    pl.DataFrame([(item, status, None if status == "UPDATING" else ATUALIZADO_EM, COLETADO_EM, stale) for item, status, stale in linhas], schema=PUBLICADAS["dim_item"], orient="row"
                 ).write_delta(str(pastas.estado(workspace) / "data" / "curated" / "dim_item"), mode="overwrite")


# The demo's checking account as a bank connected again brings it: a new id, the same number.
RECONECTADA = {"id": "conta-nova", "type": "BANK", "subtype": "CHECKING_ACCOUNT", "number": "00012345-2",
               "bankData": {"transferNumber": "001/1620/00012345-2"}}


@pytest.mark.parametrize("conta", [RECONECTADA, {**RECONECTADA, "number": None}], ids=["pelo-number", "pelo-transferNumber"])
def test_reconectar_um_banco_que_sumiu_do_pluggy_troca_o_antigo_pelo_novo(cliente, falso, workspace, conta):
    """df-26imq: the old item is 404 at Pluggy, so it lists no account: it is known by the ones it had published."""
    _ja_na_coleta(workspace, DO_DEMO, IDS[ANA])
    falso.por(NOVO, IDS[ANA], [conta])
    r = cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA)
    assert (r.status_code, r.json()["trocou"]) == (200, True), r.text
    assert _guardados(workspace) == [(1, DO_DEMO, IDS[ANA], itens.REMOVIDO), (2, NOVO, IDS[ANA], itens.ATIVO)]


@pytest.mark.parametrize(("dono", "vivo", "conta"), [
    (ANA, False, {**RECONECTADA, "number": "00099999-9"}),
    (ANA, False, {**RECONECTADA, "subtype": "SAVINGS_ACCOUNT"}),
    (ANA, False, {**RECONECTADA, "number": None, "bankData": None}),
    (ANA, False, {**RECONECTADA, "number": None, "bankData": "fora do formato", "subtype": 7}),
    (ANA, True, RECONECTADA),
    (BETO, False, RECONECTADA),
], ids=["outro-numero", "outro-tipo", "sem-numero", "fora-do-formato", "antigo-ainda-no-pluggy", "de-outra-pessoa"])
def test_so_troca_pelas_contas_publicadas_o_item_da_pessoa_que_sumiu(cliente, falso, workspace, beto_com_financas, dono, vivo, conta):  # noqa: PLR0913 -- fixtures and the three things that vary
    _ja_na_coleta(workspace, DO_DEMO, IDS[dono])
    if vivo:
        falso.por(DO_DEMO, IDS[dono], [])
    falso.por(NOVO, IDS[ANA], [conta])
    r = cliente.post(BANCOS, json={"item_id": NOVO}, auth=ANA)
    assert (r.status_code, r.json()["trocou"]) == (200, False), r.text
    assert [estado for *_, estado in _guardados(workspace)] == [itens.ATIVO, itens.ATIVO]
    assert falso.apagados == []


def _bancos(cliente, quem=ANA) -> dict:
    r = cliente.get(BANCOS, auth=quem)
    assert r.status_code == 200, r.text
    return r.json()


def test_a_lista_e_so_das_conexoes_da_pessoa_com_banco_contas_e_estado_e_sem_id_do_pluggy(cliente, workspace, beto_com_financas):
    _ja_na_coleta(workspace, DO_DEMO, IDS[ANA])
    _ja_na_coleta(workspace, NOVO, IDS[BETO])
    r = cliente.get(BANCOS, auth=ANA)
    (banco,) = r.json()["bancos"]
    assert (banco["numero"], banco["pessoa_id"], banco["estado"], banco["parado_aceito"]) == (1, IDS[ANA], "atualizado", False)
    assert banco["banco"]
    assert banco["atualizado_em"]
    assert [set(conta) for conta in banco["contas"]] == [{"account_uuid", "nome", "pessoa_id"}] * 2
    assert all(conta["pessoa_id"] for conta in banco["contas"])   # the owner each account has now, a mark included
    assert r.json()["atencao"] is False
    assert not [valor for valor in (DO_DEMO, NOVO, "pluggy") if valor in r.text.lower()]
    # Beto's was connected after the latest fetch: no fetch saw it, and it has no account yet.
    assert _bancos(cliente, BETO) == {"atencao": False, "bancos": [
        {"numero": 2, "pessoa_id": IDS[BETO], "banco": None, "estado": "esperando", "parado_aceito": False, "atualizado_em": None, "link": False, "contas": []}]}


def test_o_admin_ve_as_conexoes_de_todos_com_a_pessoa_de_cada_uma_e_a_atencao_e_so_das_dele(cliente, workspace, beto_com_financas, ana_admin):
    _ja_na_coleta(workspace, DO_DEMO, IDS[ANA])
    _ja_na_coleta(workspace, NOVO, IDS[BETO])
    _coletado(workspace, (1, "UPDATED", False), (2, "UPDATED", True))
    da_ana = _bancos(cliente)
    assert [(b["numero"], b["pessoa_id"], b["estado"]) for b in da_ana["bancos"]] == [(1, IDS[ANA], "atualizado"), (2, IDS[BETO], "sem_atualizar")]
    assert {datetime.fromisoformat(b["atualizado_em"]) for b in da_ana["bancos"]} == {ATUALIZADO_EM}   # never the fetch's instant
    assert da_ana["atencao"] is False
    assert _bancos(cliente, BETO)["atencao"] is True


def test_sem_atualizar_pede_atencao_e_marcar_como_parado_cala_e_desmarcar_reativa(cliente, workspace):
    _ja_na_coleta(workspace, DO_DEMO, IDS[ANA])
    _coletado(workspace, (1, "UPDATED", True))
    assert (_bancos(cliente)["bancos"][0]["estado"], _bancos(cliente)["atencao"]) == ("sem_atualizar", True)
    assert cliente.put(PARADO.format(1), json={"parado": True}, auth=ANA).status_code == 204
    agora = _bancos(cliente)
    assert (agora["bancos"][0]["estado"], agora["bancos"][0]["parado_aceito"], agora["atencao"]) == ("parado", True, False)
    assert _guardados(workspace) == [(1, DO_DEMO, IDS[ANA], itens.PARADO)]   # still in the fetch
    assert cliente.put(PARADO.format(1), json={"parado": False}, auth=ANA).status_code == 204
    assert (_bancos(cliente)["bancos"][0]["estado"], _bancos(cliente)["atencao"]) == ("sem_atualizar", True)


def test_uma_conexao_marcada_como_parada_que_voltou_a_atualizar_sai_como_atualizada(cliente, workspace):
    numero = _ja_na_coleta(workspace, DO_DEMO, IDS[ANA])
    _na_tabela(workspace, itens.marcar_parado, numero, True)
    _coletado(workspace, (1, "UPDATED", False))
    banco = _bancos(cliente)["bancos"][0]
    assert (banco["estado"], banco["parado_aceito"]) == ("atualizado", True)


@pytest.mark.parametrize("status", ["LOGIN_ERROR", "NOT_FOUND"])
def test_o_login_que_falhou_ou_o_item_que_sumiu_do_pluggy_pede_para_reconectar_mesmo_marcado_como_parado(cliente, workspace, status):
    numero = _ja_na_coleta(workspace, DO_DEMO, IDS[ANA])
    _na_tabela(workspace, itens.marcar_parado, numero, True)
    _coletado(workspace, (1, status, True))
    assert (_bancos(cliente)["bancos"][0]["estado"], _bancos(cliente)["atencao"]) == ("reconectar", True)


def test_num_lago_que_ainda_nao_publicou_os_itens_toda_conexao_espera_a_primeira_coleta(cliente, workspace):
    _ja_na_coleta(workspace, DO_DEMO, IDS[ANA])
    shutil.rmtree(pastas.estado(workspace) / "data" / "curated" / "dim_item")
    banco = _bancos(cliente)["bancos"][0]
    assert (banco["estado"], banco["atualizado_em"]) == ("esperando", None)
    assert banco["contas"]   # the accounts come from dim_account, which is there


def test_sem_o_banco_do_app_a_lista_vem_vazia_e_marcar_responde_503(cliente, workspace):
    banco_de_edicoes.caminho(workspace).unlink()
    assert _bancos(cliente) == {"bancos": [], "atencao": False}
    assert cliente.put(PARADO.format(1), json={"parado": True}, auth=ANA).status_code == 503
    assert not banco_de_edicoes.caminho(workspace).exists()


def test_desconectar_apaga_o_item_no_pluggy_e_ele_some_da_lista_e_da_coleta(cliente, falso, workspace):
    _ja_na_coleta(workspace, DO_DEMO, IDS[ANA])
    falso.por(DO_DEMO, IDS[ANA], ["conta-1"])
    assert cliente.delete(f"{BANCOS}/1", auth=ANA).status_code == 204
    assert falso.apagados == [DO_DEMO]
    assert _bancos(cliente)["bancos"] == []
    assert _guardados(workspace) == [(1, DO_DEMO, IDS[ANA], itens.REMOVIDO)]
    assert cliente.delete(f"{BANCOS}/1", auth=ANA).status_code == 404   # already out
    assert cliente.put(PARADO.format(1), json={"parado": True}, auth=ANA).status_code == 404


def test_desconectar_um_item_que_o_pluggy_ja_nao_tem_o_tira_da_coleta_do_mesmo_jeito(cliente, falso, workspace):
    _ja_na_coleta(workspace, DO_DEMO, IDS[ANA])
    assert cliente.delete(f"{BANCOS}/1", auth=ANA).status_code == 204
    assert _guardados(workspace) == [(1, DO_DEMO, IDS[ANA], itens.REMOVIDO)]


def test_se_o_pluggy_falha_ao_apagar_a_conexao_fica_como_estava_e_a_resposta_nao_leva_o_id(cliente, falso, workspace):
    _ja_na_coleta(workspace, DO_DEMO, IDS[ANA])
    falso.por(DO_DEMO, IDS[ANA], ["conta-1"])
    falso.falha = ("DELETE", "/items/")
    r = cliente.delete(f"{BANCOS}/1", auth=ANA)
    assert r.status_code == 502
    assert not [valor for valor in (DO_DEMO, "segredo-do-corpo") if valor in r.text]
    assert _guardados(workspace) == [(1, DO_DEMO, IDS[ANA], itens.ATIVO)]


def test_mexer_na_conexao_de_outra_pessoa_responde_404_sem_mudar_nada_nem_pedir_ao_pluggy(cliente, falso, workspace, beto_com_financas):
    _ja_na_coleta(workspace, DO_DEMO, IDS[ANA])
    falso.por(DO_DEMO, IDS[ANA], ["conta-1"])
    assert cliente.put(PARADO.format(1), json={"parado": True}, auth=BETO).status_code == 404
    assert cliente.delete(f"{BANCOS}/1", auth=BETO).status_code == 404
    assert cliente.delete(f"{BANCOS}/99", auth=BETO).status_code == 404   # the same answer as one nobody has
    assert _guardados(workspace) == [(1, DO_DEMO, IDS[ANA], itens.ATIVO)]
    assert falso.pedidos == []


def test_o_admin_ve_mas_nao_marca_nem_desconecta_a_conexao_de_outra_pessoa(cliente, falso, workspace, beto_com_financas, ana_admin):
    _ja_na_coleta(workspace, NOVO, IDS[BETO])
    falso.por(NOVO, IDS[BETO], ["conta-1"])
    assert cliente.put(PARADO.format(1), json={"parado": True}, auth=ANA).status_code == 404
    assert cliente.delete(f"{BANCOS}/1", auth=ANA).status_code == 404
    assert (falso.pedidos, _guardados(workspace)) == ([], [(1, NOVO, IDS[BETO], itens.ATIVO)])


def test_um_banco_recem_conectado_que_a_coleta_viu_ainda_sem_dado_espera_e_nao_pede_atencao(cliente, workspace):
    _ja_na_coleta(workspace, DO_DEMO, IDS[ANA])
    _coletado(workspace, (1, "UPDATING", True))   # no lastUpdatedAt yet: the pipeline's rule calls it stale
    agora = _bancos(cliente)
    assert (agora["bancos"][0]["estado"], agora["bancos"][0]["atualizado_em"], agora["atencao"]) == ("esperando", None, False)


def test_uma_conexao_desconectada_no_meio_do_pedido_responde_404_ao_marcar_e_204_ao_desconectar(cliente, falso, workspace, monkeypatch):
    _ja_na_coleta(workspace, DO_DEMO, IDS[ANA])

    def ja_saiu(*_):
        raise itens.Recusa("ausente", "esse banco não está conectado")
    monkeypatch.setattr(itens, "marcar_parado", ja_saiu)
    monkeypatch.setattr(itens, "remover", ja_saiu)
    assert cliente.put(PARADO.format(1), json={"parado": True}, auth=ANA).status_code == 404
    assert cliente.delete(f"{BANCOS}/1", auth=ANA).status_code == 204


@pytest.mark.parametrize("pedido", [
    ("GET", BANCOS, None), ("PUT", PARADO.format(1), {"parado": True}), ("DELETE", BANCOS + "/1", None),
    ("PUT", BANCOS + "/1/conexao", {"link": None}), ("GET", BANCOS + "/1/pluggy", None)])
def test_as_conexoes_sao_so_de_quem_tem_o_modulo_financas(cliente, falso, workspace, pedido):
    metodo, rota, corpo = pedido
    _ja_na_coleta(workspace, DO_DEMO, IDS[ANA])
    assert cliente.request(metodo, rota, json=corpo, auth=BETO, follow_redirects=False).status_code == 403
    assert (falso.pedidos, _guardados(workspace)) == ([], [(1, DO_DEMO, IDS[ANA], itens.ATIVO)])


# --- refreshing a connection by hand at Meu Pluggy (df-qrc49.13) --------------------------------

CONEXAO = "bbbbbbbb-0000-4000-8000-000000000001"   # an invented connection id
LINK = f"https://passport.pluggy.ai/connections/{CONEXAO}"
LIGAR, ABRIR = BANCOS + "/{}/conexao", BANCOS + "/{}/pluggy"


def _abrir(cliente, numero=1, quem=ANA):
    return cliente.get(ABRIR.format(numero), auth=quem, follow_redirects=False)


def _conexoes(workspace) -> list[str | None]:
    return [item.conexao for item in _na_tabela(workspace, itens.ler)]


def test_sem_link_o_atalho_leva_a_pagina_das_conexoes_do_meu_pluggy(cliente, workspace):
    _ja_na_coleta(workspace, DO_DEMO, IDS[ANA])
    assert _bancos(cliente)["bancos"][0]["link"] is False
    r = _abrir(cliente)
    assert (r.status_code, r.headers["location"]) == (303, "https://passport.pluggy.ai/")


@pytest.mark.parametrize("colado", [LINK, f"  {LINK}/  ", f"{LINK}?aba=1"])
def test_com_o_link_colado_o_atalho_leva_a_pagina_da_conexao_e_so_ele_leva_o_id(cliente, workspace, colado, caplog):
    _ja_na_coleta(workspace, DO_DEMO, IDS[ANA])
    with caplog.at_level("DEBUG"):
        r = cliente.put(LIGAR.format(1), json={"link": colado}, auth=ANA)
        lista = cliente.get(BANCOS, auth=ANA)
        aberto = _abrir(cliente)
    assert (r.status_code, r.text) == (204, "")
    assert lista.json()["bancos"][0]["link"] is True
    assert (aberto.status_code, aberto.headers["location"]) == (303, LINK)
    assert (aberto.headers["cache-control"], aberto.headers["referrer-policy"]) == ("no-store", "no-referrer")
    assert _conexoes(workspace) == [CONEXAO]
    assert CONEXAO not in lista.text + aberto.text + caplog.text


@pytest.mark.parametrize("vazio", [None, "", "   "])
def test_um_link_vazio_esquece_a_conexao(cliente, workspace, vazio):
    _ja_na_coleta(workspace, DO_DEMO, IDS[ANA])
    assert cliente.put(LIGAR.format(1), json={"link": LINK}, auth=ANA).status_code == 204
    assert cliente.put(LIGAR.format(1), json={"link": vazio}, auth=ANA).status_code == 204
    assert _conexoes(workspace) == [None]
    assert _abrir(cliente).headers["location"] == "https://passport.pluggy.ai/"


@pytest.mark.parametrize("link", [
    "https://exemplo.invalid/connections/" + CONEXAO, "http://passport.pluggy.ai/connections/" + CONEXAO,
    "https://passport.pluggy.ai.exemplo.invalid/connections/" + CONEXAO, "https://passport.pluggy.ai/connections/",
    "https://passport.pluggy.ai/connections/a/../b", "https://passport.pluggy.ai/outra/" + CONEXAO, CONEXAO,
    LINK + " https://exemplo.invalid", "x" * 301])
def test_um_link_que_nao_e_a_pagina_de_uma_conexao_do_meu_pluggy_e_recusado_sem_guardar(cliente, workspace, link):
    _ja_na_coleta(workspace, DO_DEMO, IDS[ANA])
    r = cliente.put(LIGAR.format(1), json={"link": link}, auth=ANA)
    assert r.status_code == 422
    assert CONEXAO not in r.text
    assert _conexoes(workspace) == [None]


@pytest.mark.parametrize("corpo", [{"link": f"{LINK}?{'a' * 300}"}, {"link": {"aqui": LINK}}, {"link": [LINK]}, {"outro": LINK}])
def test_o_corpo_fora_da_forma_nao_e_dito_de_volta(cliente, workspace, corpo):
    """FastAPI's own 422 repeats what was sent, and here that is the connection's id."""
    _ja_na_coleta(workspace, DO_DEMO, IDS[ANA])
    r = cliente.put(LIGAR.format(1), json=corpo, auth=ANA)
    assert (r.status_code, r.json()) == (422, {"detail": "link fora da forma esperada"})
    assert _conexoes(workspace) == [None]


def test_o_link_e_o_atalho_sao_so_de_quem_conectou_o_banco(cliente, workspace, beto_com_financas, ana_admin):
    _ja_na_coleta(workspace, NOVO, IDS[BETO])
    assert cliente.put(LIGAR.format(1), json={"link": LINK}, auth=ANA).status_code == 404   # the admin too
    assert _abrir(cliente, quem=ANA).status_code == 404
    assert _abrir(cliente, numero=99, quem=BETO).status_code == 404
    assert _conexoes(workspace) == [None]
    assert cliente.put(LIGAR.format(1), json={"link": LINK}, auth=BETO).status_code == 204
    assert _abrir(cliente, quem=BETO).headers["location"] == LINK


def test_um_banco_desconectado_nao_tem_link_nem_atalho(cliente, falso, workspace):
    _ja_na_coleta(workspace, DO_DEMO, IDS[ANA])
    falso.por(DO_DEMO, IDS[ANA], ["conta-1"])
    assert cliente.delete(f"{BANCOS}/1", auth=ANA).status_code == 204
    assert cliente.put(LIGAR.format(1), json={"link": LINK}, auth=ANA).status_code == 404
    assert _abrir(cliente).status_code == 404


def test_sem_o_banco_do_app_o_link_e_o_atalho_respondem_503(cliente, workspace):
    banco_de_edicoes.caminho(workspace).unlink()
    assert cliente.put(LIGAR.format(1), json={"link": LINK}, auth=ANA).status_code == 503
    assert _abrir(cliente).status_code == 503
