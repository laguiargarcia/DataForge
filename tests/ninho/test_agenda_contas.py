"""The accounts and the calendars of the agenda (df-8x0m.23.21.3): the tables, the loopback of the
authorization and the command ``python -m ninho agenda``. Google is replaced by fakes; the people,
ids, secrets and tokens are invented."""
import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import pytest

from ninho import __main__ as comando
from ninho.agenda import contas, google
from ninho.servidor import banco, pessoas

SEGREDO, REFRESH, ACESSO, CODIGO = "segredo-falso-xyz", "refresh-falso-xyz", "acesso-falso-xyz", "codigo-falso-xyz"
CLIENTE = {"installed": {"client_id": "cliente-falso.apps.exemplo", "client_secret": SEGREDO}}
AGENDAS = [{"id": "agenda-da-ana@exemplo.invalid", "nome": "Ana", "papel": "owner"},
           {"id": "agenda-da-casa@exemplo.invalid", "nome": "Casa", "papel": "reader"}]


@pytest.fixture
def arquivo(tmp_path):
    return tmp_path / "ninho.db"


@pytest.fixture
def conn(arquivo):
    with banco.aberto(arquivo) as c:
        pessoas.criar(c, "ana", "senha-falsa-da-ana", [])
        pessoas.criar(c, "beto", "senha-falsa-do-beto", [])
        yield c


@pytest.fixture
def ana(conn):
    return pessoas.achar(conn, "ana")[0]["id"]


@pytest.fixture
def json_do_cliente(tmp_path):
    caminho = tmp_path / "cliente.json"
    caminho.write_text(json.dumps(CLIENTE), encoding="utf-8")
    return caminho


@pytest.fixture
def google_falso(monkeypatch):
    """Google answers with the invented values and records what it was asked."""
    chamadas = []

    def trocar(client_id, client_secret, codigo, redirect, cliente=None):
        chamadas.append(("trocar", client_id, client_secret, codigo, redirect))
        return REFRESH

    def acesso(client_id, client_secret, refresh_token, cliente=None):
        chamadas.append(("acesso", refresh_token))
        return ACESSO

    monkeypatch.setattr(google, "trocar_codigo", trocar)
    monkeypatch.setattr(google, "acesso", acesso)
    monkeypatch.setattr(google, "agendas", lambda token, cliente=None: AGENDAS if token == ACESSO else [])
    return chamadas


def _agenda(arquivo, *args):
    return comando.main(["agenda", *args, "--banco", str(arquivo)])


def _estado_do_link(saida):
    link = next(linha for linha in saida.splitlines() if linha.startswith("https://"))
    parametros = httpx.URL(link).params
    return parametros["state"], parametros["redirect_uri"]


def _voltar(*urls):
    """The browser coming back, from another thread because the command waits for it; several
    addresses are asked one after the other, each only once the one before was answered."""
    resposta = []
    thread = threading.Thread(target=lambda: resposta.extend(httpx.get(url, timeout=5) for url in urls))
    thread.start()
    return thread, resposta


# --- the tables -----------------------------------------------------------------------------

def test_guardar_conta_substitui_a_da_mesma_pessoa(conn, ana):
    contas.guardar_conta(conn, ana, "c1", "s1", "r1")
    contas.guardar_conta(conn, ana, "c2", "s2", "r2")
    assert contas.credenciais(conn, ana) == {"client_id": "c2", "client_secret": "s2", "refresh_token": "r2"}
    assert [c["pessoa"] for c in contas.contas(conn)] == [ana]


def test_contas_nao_traz_segredo_nem_token(conn, ana):
    contas.guardar_conta(conn, ana, "c1", SEGREDO, REFRESH)
    assert set(contas.contas(conn)[0]) == {"pessoa", "autorizado_em"}
    assert contas.credenciais(conn, "ninguem") is None


def test_marcar_fonte_exige_conta_e_marcar_de_novo_troca_o_dono(conn, ana):
    with pytest.raises(contas.ErroConta, match="ainda não autorizou"):
        contas.marcar_fonte(conn, "a1", ana, "Ana", ana)
    contas.guardar_conta(conn, ana, "c", "s", "r")
    contas.marcar_fonte(conn, "a1", ana, "Ana", ana)
    contas.marcar_fonte(conn, "a1", ana, "Ana", contas.CONJUNTO)
    assert contas.fontes(conn) == [{"id_agenda": "a1", "conta": ana, "nome": "Ana", "de_quem": "conjunto"}]


def test_desmarcar_fonte_tira_e_recusa_a_que_nao_estava(conn, ana):
    contas.guardar_conta(conn, ana, "c", "s", "r")
    contas.marcar_fonte(conn, "a1", ana, "Ana", ana)
    contas.desmarcar_fonte(conn, "a1")
    assert contas.fontes(conn) == []
    with pytest.raises(contas.ErroConta):
        contas.desmarcar_fonte(conn, "a1")


# --- the client file ------------------------------------------------------------------------

def test_ler_cliente_aceita_installed(json_do_cliente):
    assert contas.ler_cliente(json_do_cliente) == ("cliente-falso.apps.exemplo", SEGREDO)


@pytest.mark.parametrize("corpo", [json.dumps({"web": CLIENTE["installed"]}), "[]", "não é json",
                                   json.dumps({"installed": {"client_id": "x"}})])
def test_ler_cliente_recusa_outro_formato_sem_ecoar_o_conteudo(tmp_path, corpo):
    caminho = tmp_path / "c.json"
    caminho.write_text(corpo, encoding="utf-8")
    with pytest.raises(contas.ErroConta) as erro:
        contas.ler_cliente(caminho)
    assert SEGREDO not in str(erro.value)


def test_ler_cliente_arquivo_que_nao_existe(tmp_path):
    with pytest.raises(contas.ErroConta):
        contas.ler_cliente(tmp_path / "nao-existe.json")


# --- the loopback ---------------------------------------------------------------------------

def test_volta_certa_entrega_o_codigo_e_responde_em_texto():
    achado = []

    def ao_pronto(redirect):
        achado.append(_voltar(f"{redirect}?code={CODIGO}&state=estado-certo"))

    codigo, redirect = contas.esperar_volta(0, "estado-certo", ao_pronto)
    achado[0][0].join()
    resposta = achado[0][1][0]
    assert codigo == CODIGO
    assert redirect.startswith("http://127.0.0.1:")
    assert resposta.status_code == 200
    assert resposta.headers["content-type"].startswith("text/plain")
    assert "autorizada" in resposta.text


@pytest.mark.parametrize("consulta", ["code=" + CODIGO + "&state=outro", "code=" + CODIGO, "error=access_denied&state=estado-certo"])
def test_volta_sem_o_state_certo_ou_recusada_e_refusada(consulta):
    achado = []
    with pytest.raises(contas.ErroConta, match="link inteiro") as erro:
        contas.esperar_volta(0, "estado-certo", lambda redirect: achado.append(_voltar(f"{redirect}?{consulta}")))
    achado[0][0].join()
    assert achado[0][1][0].status_code == 400
    assert CODIGO not in str(erro.value)


def test_um_pedido_sem_nada_nao_conta_como_a_volta():
    achado = []

    def ao_pronto(redirect):
        achado.append(_voltar(f"{redirect}favicon.ico", f"{redirect}?code={CODIGO}&state=e"))

    assert contas.esperar_volta(0, "e", ao_pronto)[0] == CODIGO
    achado[0][0].join()
    assert [resposta.status_code for resposta in achado[0][1]] == [404, 200]


def test_sem_volta_a_espera_acaba():
    with pytest.raises(contas.ErroConta, match="não voltou a tempo"):
        contas.esperar_volta(0, "e", lambda redirect: None, espera=0.1)


def test_porta_ocupada_e_um_erro_claro():
    with HTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler) as ocupado, pytest.raises(contas.ErroConta, match="porta"):
        contas.esperar_volta(ocupado.server_address[1], "e", lambda redirect: None, espera=0.1)


@pytest.mark.parametrize("porta", [70000, -1])
def test_porta_fora_da_faixa_e_um_erro_claro(porta):
    with pytest.raises(contas.ErroConta, match="porta"):
        contas.esperar_volta(porta, "e", lambda redirect: None, espera=0.1)


def test_uma_ligacao_muda_nao_segura_a_espera(monkeypatch):
    monkeypatch.setattr(contas, "MUDA", 0.2)
    mudas = []

    def ao_pronto(redirect):
        mudas.append(socket.create_connection(("127.0.0.1", int(redirect.rsplit(":", 1)[1].strip("/")))))

    inicio = time.monotonic()
    with pytest.raises(contas.ErroConta, match="não voltou a tempo"):
        contas.esperar_volta(0, "e", ao_pronto, espera=0.1)
    mudas[0].close()
    assert time.monotonic() - inicio < contas.ESPERA / 10


# --- the command ----------------------------------------------------------------------------

def test_autorizar_guarda_a_conta_sem_imprimir_segredo_codigo_nem_token(  # noqa: PLR0913 -- one fixture per thing it checks
        arquivo, conn, ana, json_do_cliente, google_falso, monkeypatch, capsys):
    original = contas.esperar_volta

    def esperar(porta, estado, ao_pronto):
        """The real wait; once the link is printed, the browser comes back with the state in it."""
        def pronto(redirect):
            ao_pronto(redirect)
            impresso.append(capsys.readouterr().out)
            voltas.append(_voltar(f"{redirect}?code={CODIGO}&state={_estado_do_link(impresso[0])[0]}"))
        return original(porta, estado, pronto)

    impresso, voltas = [], []
    monkeypatch.setattr(contas, "esperar_volta", esperar)
    assert _agenda(arquivo, "autorizar", "ana", str(json_do_cliente)) == 0
    voltas[0][0].join()
    assert voltas[0][1][0].status_code == 200
    saida = capsys.readouterr()
    assert "autorizada" in saida.out
    for valor in (SEGREDO, CODIGO, REFRESH, ACESSO):
        assert valor not in impresso[0] + saida.out + saida.err
    assert contas.credenciais(conn, ana) == {"client_id": "cliente-falso.apps.exemplo", "client_secret": SEGREDO,
                                             "refresh_token": REFRESH}
    assert google_falso[0][:4] == ("trocar", "cliente-falso.apps.exemplo", SEGREDO, CODIGO)


def test_autorizar_com_a_volta_recusada_nao_guarda_nada(  # noqa: PLR0913 -- one fixture per thing it checks
        arquivo, conn, json_do_cliente, google_falso, monkeypatch, capsys):
    monkeypatch.setattr(contas, "esperar_volta",
                        lambda porta, estado, ao_pronto: (_ for _ in ()).throw(contas.ErroConta("link incompleto; nada mudou")))
    assert _agenda(arquivo, "autorizar", "ana", str(json_do_cliente)) == 1
    assert "erro: link incompleto" in capsys.readouterr().err
    assert contas.contas(conn) == []
    assert google_falso == []


def test_autorizar_com_cliente_web_e_pessoa_que_nao_existe(arquivo, conn, tmp_path, json_do_cliente, capsys):
    web = tmp_path / "web.json"
    web.write_text(json.dumps({"web": CLIENTE["installed"]}), encoding="utf-8")
    assert _agenda(arquivo, "autorizar", "ana", str(web)) == 1
    assert "installed" in capsys.readouterr().err
    assert _agenda(arquivo, "autorizar", "carla", str(json_do_cliente)) == 1
    assert "ninguém com o nome carla" in capsys.readouterr().err


def test_autorizar_mostra_o_erro_do_google_sem_gravar(arquivo, conn, json_do_cliente, monkeypatch, capsys):
    def trocar(*_, **__):
        raise google.ErroGoogle(400, "invalid_grant")

    monkeypatch.setattr(google, "trocar_codigo", trocar)
    monkeypatch.setattr(contas, "esperar_volta", lambda porta, estado, ao_pronto: (CODIGO, "http://127.0.0.1:1/"))
    assert _agenda(arquivo, "autorizar", "ana", str(json_do_cliente)) == 1
    assert "invalid_grant" in capsys.readouterr().err
    assert contas.contas(conn) == []


def test_agendas_marcar_desmarcar_e_contas(arquivo, conn, ana, google_falso, capsys):
    assert _agenda(arquivo, "agendas", "ana") == 1
    assert "ainda não autorizou" in capsys.readouterr().err
    contas.guardar_conta(conn, ana, "c", SEGREDO, REFRESH)
    assert _agenda(arquivo, "marcar", "ana", AGENDAS[0]["id"], "ana") == 0
    assert _agenda(arquivo, "marcar", "ana", AGENDAS[1]["id"], "Conjunto") == 0
    capsys.readouterr()
    assert _agenda(arquivo, "agendas", "ana") == 0
    linhas = capsys.readouterr().out.splitlines()
    assert linhas[0].endswith("owner\tentra, de ana")
    assert linhas[1].endswith("reader\tentra, de conjunto")
    assert [(f["nome"], f["de_quem"]) for f in contas.fontes(conn)] == [("Ana", ana), ("Casa", "conjunto")]
    assert _agenda(arquivo, "desmarcar", AGENDAS[0]["id"]) == 0
    assert _agenda(arquivo, "agendas", "ana") == 0
    assert "owner\tnão entra" in capsys.readouterr().out.splitlines()[-2]
    assert _agenda(arquivo, "contas") == 0
    saida = capsys.readouterr().out
    assert saida.startswith("ana\t20")
    assert SEGREDO not in saida
    assert REFRESH not in saida


@pytest.mark.usefixtures("google_falso")
def test_marcar_recusa_agenda_que_a_conta_nao_ve_e_pessoa_que_nao_existe(arquivo, conn, ana, capsys):
    contas.guardar_conta(conn, ana, "c", SEGREDO, REFRESH)
    assert _agenda(arquivo, "marcar", "ana", "outra@exemplo.invalid", "ana") == 1
    assert "não vê essa agenda" in capsys.readouterr().err
    assert _agenda(arquivo, "marcar", "ana", AGENDAS[0]["id"], "carla") == 1
    assert "ninguém com o nome carla" in capsys.readouterr().err
    assert _agenda(arquivo, "marcar", "beto", AGENDAS[0]["id"], "ana") == 1
    assert "ainda não autorizou" in capsys.readouterr().err
    assert contas.fontes(conn) == []


def test_desmarcar_e_contas_sem_nada(arquivo, conn, capsys):
    assert _agenda(arquivo, "desmarcar", "x") == 1
    assert "não estava marcada" in capsys.readouterr().err
    assert _agenda(arquivo, "contas") == 0
    assert capsys.readouterr().out == "nenhuma conta autorizada\n"
