"""The wishlist (df-8x0m.23.22.1): its routes under /api/desejos, behind the login, saving the wishes
and their notes in the app database named by NINHO_BANCO; and GET /api/pessoas, the people of the
house a wish can be of. Wishes and people are invented; the addresses are of the reserved .invalid
domain."""
import contextlib
import itertools
import sqlite3
import threading
import typing
import uuid

import pytest
from hypothesis import given, settings, strategies as st

from ninho.desejos import desejos
from ninho.desejos.rotas import rotas as rotas_dos_desejos
from ninho.servidor import banco as banco_do_app
from ninho.servidor import campos
from ninho.servidor import pessoas
from tests.ninho.conftest import ANA, BETO, MODULOS, Cliente

LINK = "https://exemplo.invalid/bicicleta"
# Every route, as (method, path, body, the route's own success code); {desejo}, {anotacao} and
# {lista}, in the path and the body, are filled with a wish, a note and an empty list that exist.
ROTAS = [("GET", "/api/desejos", None, 200),
         ("POST", "/api/desejos", {"titulo": "bicicleta", "lista_id": "{lista}"}, 201),
         ("PATCH", "/api/desejos/{desejo}", {"titulo": "bicicleta nova"}, 200),
         ("DELETE", "/api/desejos/{desejo}", None, 204),
         ("POST", "/api/desejos/{desejo}/anotacoes", {"texto": LINK}, 201),
         ("DELETE", "/api/desejos/{desejo}/anotacoes/{anotacao}", None, 204),
         ("PUT", "/api/desejos/{desejo}/presente", None, 200),
         ("DELETE", "/api/desejos/{desejo}/presente", None, 204),
         ("PUT", "/api/desejos/{desejo}/presente/dado", None, 200),
         ("DELETE", "/api/desejos/{desejo}/presente/dado", None, 200),
         ("GET", "/api/desejos/listas", None, 200),
         ("POST", "/api/desejos/listas", {"nome": "livros", "icone": "📚", "cor": "#addcaa", "dono": None},
          201),
         ("PATCH", "/api/desejos/listas/{lista}", {"nome": "filmes"}, 200),
         ("DELETE", "/api/desejos/listas/{lista}", None, 204)]
IDS = [f"{metodo} {caminho}" for metodo, caminho, *_ in ROTAS]
CASA = desejos.Casa({"a": "ana", "b": "beto", "c": "caio"}, {"a", "b", "c"})   # for the rules called without the routes: ids are fixed
LIVROS = {"nome": "livros", "icone": "📚", "cor": "#addcaa", "dono": None}
ID, OP, OUTRO_OP = "1" * 32, "2" * 32, "3" * 32   # as the phone makes them


@pytest.fixture
def servidor(banco):
    """The server on an app database of its own, with ana and beto both on the wishlist."""
    return Cliente()


@pytest.fixture
def ids(banco):
    """The id of each person, by name."""
    with banco_do_app.aberto(banco) as conn:
        return {pessoa["nome"]: pessoa["id"] for pessoa in pessoas.listar(conn)}


def _desejos_de(servidor, dono):
    """The id of the 'Desejos' list of <dono> (an id, or None for both) made by the migration."""
    return next(lista["id"] for lista in _listas(servidor) if lista["dono"] == dono and lista["nome"] == "Desejos")


def _criar(servidor, titulo="bicicleta", dono=None, anotacoes=None, auth=ANA):
    """A wish on the 'Desejos' list of <dono>."""
    corpo = {"titulo": titulo, "lista_id": _desejos_de(servidor, dono)} | (
        {"anotacoes": anotacoes} if anotacoes is not None else {})
    r = servidor.post("/api/desejos", json=corpo, auth=auth)
    assert r.status_code == 201, r.text
    return r.json()


def _novo(servidor, **campos):
    """The body of a new wish on the 'Desejos' list of both, with <campos> over it."""
    return {"titulo": "t", "lista_id": _desejos_de(servidor, None)} | campos


def _desejos_nas_regras(conn, dono, eu="a", casa=CASA):
    """The id of the 'Desejos' list of <dono> made by the migration, as <eu> gets it from the rules."""
    return next(lista["id"] for lista in desejos.listar_listas(conn, eu, casa)
                if lista["dono"] == dono and lista["nome"] == "Desejos")


def _todos(servidor):
    r = servidor.get("/api/desejos", auth=ANA)
    assert r.status_code == 200, r.text
    return r.json()["desejos"]


def _pedir(servidor, banco, rota, auth):
    """<rota> asked by <auth>, on a wish of the other person (so the gift routes answer their success)."""
    metodo, caminho, corpo, _ = rota
    with banco_do_app.aberto(banco) as conn:
        casa = {pessoa["id"]: pessoa["nome"] for pessoa in pessoas.listar(conn)}
        dono = next(id_ for id_, nome in casa.items() if nome == ("ana" if auth == BETO else "beto"))
        da_casa = desejos.Casa(casa, set(casa))
        desejo = desejos.adicionar(conn, {"titulo": "livro", "lista_id": _desejos_nas_regras(conn, dono, dono, da_casa),
                                          "anotacoes": ["capa dura"]}, dono, da_casa)
        lista = desejos.criar_lista(conn, LIVROS, dono, da_casa)
    valores = {"desejo": desejo["id"], "anotacao": desejo["anotacoes"][0]["id"], "lista": lista["id"]}
    corpo = corpo and {k: v.format(**valores) if isinstance(v, str) else v for k, v in corpo.items()}
    return servidor.request(metodo, caminho.format(**valores), json=corpo, auth=auth)


@pytest.mark.parametrize("rota", ROTAS, ids=IDS)
@pytest.mark.parametrize("auth", [ANA, BETO])
def test_cada_rota_responde_a_quem_tem_o_modulo(servidor, banco, rota, auth):
    r = _pedir(servidor, banco, rota, auth)
    assert r.status_code == rota[-1], r.text


@pytest.mark.parametrize("rota", ROTAS, ids=IDS)
def test_cada_rota_da_403_a_quem_nao_tem_o_modulo(servidor, banco, rota):
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_modulos(conn, "beto", ["lista"])
    r = _pedir(servidor, banco, rota, BETO)
    assert r.status_code == 403, r.text
    assert "desejos" in r.json()["detail"]


@pytest.mark.parametrize("rota", ROTAS, ids=IDS)
@pytest.mark.parametrize("auth", [None, "ninguem"])
def test_cada_rota_da_401_sem_sessao(servidor, banco, rota, auth):
    r = _pedir(servidor, banco, rota, auth)
    assert r.status_code == 401
    assert "www-authenticate" not in r.headers   # nothing that makes a browser show its own box


@pytest.mark.parametrize("rota", ROTAS, ids=IDS)
def test_sem_ninho_banco_e_503(servidor, monkeypatch, rota):
    metodo, caminho, corpo, _ = rota
    monkeypatch.delenv("NINHO_BANCO")
    assert servidor.request(metodo, caminho.format(desejo="x", anotacao="y", lista="z"), json=corpo, auth=ANA).status_code == 503


def test_lista_vazia(servidor):
    assert _todos(servidor) == []


def test_criar_de_cada_pessoa_e_dos_dois(servidor, ids):
    da_ana = _criar(servidor, "tênis", ids["ana"])
    do_beto = _criar(servidor, "violão", ids["beto"], auth=BETO)
    dos_dois = _criar(servidor, "viagem", None)
    assert (da_ana["de_quem"], do_beto["de_quem"], dos_dois["de_quem"]) == (ids["ana"], ids["beto"], None)
    assert (da_ana["adicionado_por"], do_beto["adicionado_por"]) == ("ana", "beto")
    assert dos_dois == {"id": dos_dois["id"], "titulo": "viagem", "lista_id": _desejos_de(servidor, None),
                        "de_quem": None, "adicionado_por": "ana",
                        "realizado": False, "realizado_em": None, "criado_em": dos_dois["criado_em"], "anotacoes": [],
                        "presente": None, "prioridade": None}
    assert dos_dois["criado_em"].endswith("+00:00")
    assert len(dos_dois["id"]) == 32


@pytest.mark.parametrize("de_quem", [None, "  ", "{ana}", "{beto}", "ninguem"])
def test_o_caminho_antigo_por_de_quem_e_422(servidor, ids, de_quem):
    """A wish is added and moved by lista_id only (df-q0f5n.6): de_quem, the way of the screen from
    before the lists, is refused whatever its value, and nothing changes."""
    de_quem = de_quem and de_quem.format(**ids)
    desejo = _criar(servidor, "tênis", ids["ana"])
    assert servidor.post("/api/desejos", json={"titulo": "violão", "de_quem": de_quem}, auth=ANA).status_code == 422
    assert servidor.patch(f"/api/desejos/{desejo['id']}", json={"de_quem": de_quem}, auth=ANA).status_code == 422
    assert _todos(servidor) == [desejo]


@pytest.mark.parametrize("corpo", [{}, {"lista_id": "nao-existe"}, {"lista_id": None}, {"lista_id": 7},
                                   {"lista_id": "{lista}", "de_quem": None}])
def test_adicionar_exige_uma_lista_que_existe(servidor, corpo):
    corpo = {k: v.format(lista=_desejos_de(servidor, None)) if isinstance(v, str) else v for k, v in corpo.items()}
    r = servidor.post("/api/desejos", json={"titulo": "bicicleta"} | corpo, auth=ANA)
    assert r.status_code == 422, r.text
    assert _todos(servidor) == []


@pytest.mark.parametrize("titulo", ["", "   ", "x" * (desejos.LIMITE_TITULO + 1), "linha\nquebrada", "com\ttab"])
def test_titulo_vazio_longo_ou_com_controle_e_422(servidor, titulo):
    r = servidor.post("/api/desejos", json=_novo(servidor, titulo=titulo), auth=ANA)
    assert r.status_code == 422
    assert _todos(servidor) == []


def test_titulo_no_limite_entra_e_perde_os_espacos(servidor):
    assert _criar(servidor, "x" * desejos.LIMITE_TITULO)["titulo"] == "x" * desejos.LIMITE_TITULO
    assert _criar(servidor, "  livro  ")["titulo"] == "livro"


@pytest.mark.parametrize(("texto", "link"), [
    (LINK, True), ("http://exemplo.invalid", True), ("HTTPS://exemplo.invalid/a?b=c#d", True),
    (f"  {LINK}  ", True),
    ("javascript:alert(1)", False), ("ftp://exemplo.invalid/arquivo", False), ("a cor azul", False),
    (f"veja {LINK}", False), ("https://", False), ("https:///sem-host", False), ("exemplo.invalid", False),
    ("https://[::1", False)])
def test_anotacao_e_link_so_quando_e_um_endereco_http_ou_https(servidor, texto, link):
    desejo = _criar(servidor, anotacoes=[texto])
    assert desejo["anotacoes"][0]["link"] is link
    assert desejo["anotacoes"][0]["texto"] == texto.strip()


def test_anotacoes_na_ordem_em_que_foram_escritas(servidor):
    desejo = _criar(servidor, anotacoes=["primeira", LINK])
    r = servidor.post(f"/api/desejos/{desejo['id']}/anotacoes", json={"texto": "terceira"}, auth=BETO)
    assert r.status_code == 201
    assert [a["texto"] for a in r.json()["anotacoes"]] == ["primeira", LINK, "terceira"]
    assert [a["texto"] for a in _todos(servidor)[0]["anotacoes"]] == ["primeira", LINK, "terceira"]
    assert len({a["id"] for a in r.json()["anotacoes"]}) == 3


@pytest.mark.parametrize("texto", ["", "  ", "x" * (desejos.LIMITE_ANOTACAO + 1), "a\u0000b", "a\nb"])
def test_anotacao_vazia_longa_ou_com_controle_e_422(servidor, texto):
    desejo = _criar(servidor)
    assert servidor.post(f"/api/desejos/{desejo['id']}/anotacoes", json={"texto": texto}, auth=ANA).status_code == 422
    assert servidor.post("/api/desejos", json=_novo(servidor, anotacoes=[texto]), auth=ANA).status_code == 422
    assert [d["id"] for d in _todos(servidor)] == [desejo["id"]]
    assert _todos(servidor)[0]["anotacoes"] == []


def test_anotacao_no_limite_entra(servidor):
    assert _criar(servidor, anotacoes=["x" * desejos.LIMITE_ANOTACAO])["anotacoes"][0]["texto"] == "x" * desejos.LIMITE_ANOTACAO


def test_no_maximo_cinquenta_anotacoes(servidor):
    cheio = [f"nota {i}" for i in range(desejos.LIMITE_ANOTACOES)]
    assert servidor.post("/api/desejos", json=_novo(servidor, anotacoes=[*cheio, "uma a mais"]), auth=ANA).status_code == 422
    desejo = _criar(servidor, anotacoes=cheio)
    r = servidor.post(f"/api/desejos/{desejo['id']}/anotacoes", json={"texto": "uma a mais"}, auth=ANA)
    assert r.status_code == 422
    assert len(_todos(servidor)[0]["anotacoes"]) == desejos.LIMITE_ANOTACOES


def test_marcar_realizado_guarda_a_hora_e_desmarcar_limpa(servidor):
    desejo = _criar(servidor)
    r = servidor.patch(f"/api/desejos/{desejo['id']}", json={"realizado": True}, auth=ANA)
    assert r.status_code == 200
    assert r.json()["realizado"] is True
    hora = r.json()["realizado_em"]
    assert hora.endswith("+00:00")
    assert servidor.patch(f"/api/desejos/{desejo['id']}", json={"realizado": True}, auth=ANA).json()["realizado_em"] == hora
    r = servidor.patch(f"/api/desejos/{desejo['id']}", json={"realizado": False}, auth=ANA)
    assert (r.json()["realizado"], r.json()["realizado_em"]) == (False, None)
    assert r.json() == desejo


def test_mover_para_a_lista_de_outro_dono_e_renomear(servidor, ids):
    desejo = _criar(servidor, "tênis", ids["ana"], anotacoes=[LINK])
    r = servidor.patch(f"/api/desejos/{desejo['id']}", json={"lista_id": _desejos_de(servidor, ids["beto"])}, auth=ANA)
    assert r.json() == desejo | {"de_quem": ids["beto"], "lista_id": _desejos_de(servidor, ids["beto"])}
    r = servidor.patch(f"/api/desejos/{desejo['id']}", json={"lista_id": _desejos_de(servidor, None),
                                                            "titulo": " tênis de corrida "}, auth=ANA)
    assert r.json() == desejo | {"de_quem": None, "lista_id": _desejos_de(servidor, None), "titulo": "tênis de corrida"}
    assert servidor.patch(f"/api/desejos/{desejo['id']}", json={}, auth=ANA).json() == r.json()


@pytest.mark.parametrize("corpo", [{"de_quem": None}, {"titulo": ""}, {"titulo": None}, {"realizado": None},
                                   {"titulo": "x" * (desejos.LIMITE_TITULO + 1)}, {"realizado": "talvez"},
                                   {"lista_id": "nao-existe"}, {"lista_id": None}, {"lista_id": 7},
                                   {"lista_id": "{lista}", "de_quem": None}, {"lista_id": "{lista}", "titulo": ""}])
def test_edicao_invalida_e_422_e_nao_muda_nada(servidor, ids, corpo):
    desejo = _criar(servidor, "tênis", ids["ana"])
    corpo = {k: v.format(lista=_desejos_de(servidor, None)) if isinstance(v, str) else v for k, v in corpo.items()}
    assert servidor.patch(f"/api/desejos/{desejo['id']}", json=corpo, auth=ANA).status_code == 422
    assert _todos(servidor) == [desejo]


def test_ordem_poe_os_nao_realizados_primeiro_mais_novos_em_cima(servidor):
    livro, bici, _viagem = (_criar(servidor, t) for t in ("livro", "bicicleta", "viagem"))
    for desejo in (livro, bici):
        servidor.patch(f"/api/desejos/{desejo['id']}", json={"realizado": True}, auth=ANA)
    assert [(d["titulo"], d["realizado"]) for d in _todos(servidor)] == [
        ("viagem", False), ("bicicleta", True), ("livro", True)]


def test_apagar_o_desejo_apaga_as_anotacoes(servidor, banco):
    desejo = _criar(servidor, anotacoes=["uma", LINK])
    outro = _criar(servidor, "livro", anotacoes=["fica"])
    assert servidor.delete(f"/api/desejos/{desejo['id']}", auth=ANA).status_code == 204
    assert [d["id"] for d in _todos(servidor)] == [outro["id"]]
    with banco_do_app.aberto(banco) as conn:
        assert conn.execute("SELECT texto FROM desejos_anotacoes").fetchall() == [("fica",)]
    assert servidor.delete(f"/api/desejos/{desejo['id']}", auth=ANA).status_code == 404


def test_apagar_uma_anotacao(servidor):
    desejo = _criar(servidor, anotacoes=["uma", "outra"])
    outro = _criar(servidor, "livro", anotacoes=["do livro"])
    uma = desejo["anotacoes"][0]["id"]
    assert servidor.delete(f"/api/desejos/{desejo['id']}/anotacoes/{uma}", auth=BETO).status_code == 204
    assert [a["texto"] for a in _todos(servidor)[1]["anotacoes"]] == ["outra"]
    assert servidor.delete(f"/api/desejos/{desejo['id']}/anotacoes/{uma}", auth=ANA).status_code == 404
    # a note is deleted only through its own wish
    alheia = outro["anotacoes"][0]["id"]
    assert servidor.delete(f"/api/desejos/{desejo['id']}/anotacoes/{alheia}", auth=ANA).status_code == 404
    assert _todos(servidor)[0]["anotacoes"] == outro["anotacoes"]


@pytest.mark.parametrize(("metodo", "caminho", "corpo"), [
    ("PATCH", "/api/desejos/nao-existe", {"realizado": True}), ("DELETE", "/api/desejos/nao-existe", None),
    ("POST", "/api/desejos/nao-existe/anotacoes", {"texto": "x"}),
    ("DELETE", "/api/desejos/nao-existe/anotacoes/nem-esta", None),
    ("PUT", "/api/desejos/nao-existe/presente", None), ("DELETE", "/api/desejos/nao-existe/presente", None)])
def test_desejo_desconhecido_e_404(servidor, metodo, caminho, corpo):
    assert servidor.request(metodo, caminho, json=corpo, auth=ANA).status_code == 404


def test_o_desejo_sobrevive_a_reabrir_o_banco(servidor, banco, ids):
    desejo = _criar(servidor, "violão", ids["beto"], anotacoes=[LINK, "cordas de nylon"], auth=BETO)
    conn = sqlite3.connect(banco)
    try:
        assert desejos.listar(conn, ids["beto"], desejos.Casa({ids["beto"]: "beto"}, {ids["beto"]})) == [desejo]
        nomes = {linha[0] for linha in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    finally:
        conn.close()
    assert {nome for nome in nomes if nome not in ("pessoas", "sessoes", "lista_itens")} == {
        "desejos_desejos", "desejos_anotacoes", "desejos_presentes", "desejos_listas"}
    assert _todos(Cliente()) == [desejo]


def test_pessoas_diz_id_e_nome_a_qualquer_um(servidor, ids):
    for auth in (ANA, BETO, None):   # None: the screen's "who are you?", before there is a session
        r = servidor.get("/api/pessoas", auth=auth)
        assert r.status_code == 200
        assert r.json() == {"pessoas": [{"id": ids["ana"], "nome": "ana"}, {"id": ids["beto"], "nome": "beto"}]}


def test_pessoas_responde_a_quem_nao_tem_modulo_nenhum(servidor, banco):
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_modulos(conn, "beto", [])
    assert servidor.get("/api/pessoas", auth=BETO).status_code == 200


def test_eu_diz_o_id(servidor, ids):
    assert servidor.get("/api/eu", auth=BETO).json() == {"id": ids["beto"], "nome": "beto", "modulos": MODULOS["beto"], "admin": False}


FAMILIA = "família \U0001F468‍\U0001F469‍\U0001F467 e hífen­mole"   # ZWJ emoji and a soft hyphen


def test_emoji_com_zwj_e_hifen_mole_entram_e_voltam_iguais(servidor):
    desejo = _criar(servidor, FAMILIA, anotacoes=[FAMILIA])
    assert desejo["titulo"] == FAMILIA
    r = servidor.post(f"/api/desejos/{desejo['id']}/anotacoes", json={"texto": FAMILIA}, auth=ANA)
    assert r.status_code == 201
    assert [a["texto"] for a in r.json()["anotacoes"]] == [FAMILIA, FAMILIA]
    assert _todos(servidor)[0]["titulo"] == FAMILIA


@pytest.mark.parametrize("controle", ["\n", "\t", "\u0000", " "])
def test_controle_e_separador_de_linha_seguem_recusados(servidor, controle):
    assert servidor.post("/api/desejos", json=_novo(servidor, titulo=f"a{controle}b"), auth=ANA).status_code == 422
    desejo = _criar(servidor)
    assert servidor.post(f"/api/desejos/{desejo['id']}/anotacoes", json={"texto": f"a{controle}b"},
                         auth=ANA).status_code == 422


@pytest.mark.parametrize(("metodo", "caminho", "corpo"), [
    ("PATCH", "/api/desejos/{desejo}", {"realizdo": True}),
    ("POST", "/api/desejos", {"titulo": "t", "lista_id": "{lista}", "anotacao": ["x"]}),
    ("POST", "/api/desejos/{desejo}/anotacoes", {"texto": "x", "link": True})])
def test_campo_desconhecido_no_corpo_e_422(servidor, metodo, caminho, corpo):
    desejo = _criar(servidor)
    corpo = {k: v.format(lista=desejo["lista_id"]) if isinstance(v, str) else v for k, v in corpo.items()}
    r = servidor.request(metodo, caminho.format(desejo=desejo["id"]), json=corpo, auth=ANA)
    assert r.status_code == 422
    assert _todos(servidor) == [desejo]


@pytest.mark.parametrize("valor", ["true", "yes", 1, 0])
def test_realizado_so_aceita_true_ou_false(servidor, valor):
    desejo = _criar(servidor)
    assert servidor.patch(f"/api/desejos/{desejo['id']}", json={"realizado": valor}, auth=ANA).status_code == 422
    assert _todos(servidor) == [desejo]


def test_as_regras_recusam_campo_desconhecido_e_anotacoes_que_nao_sao_lista(banco):
    """The rules are called without the routes too (by the tests, a future command): they check on their own."""
    with banco_do_app.aberto(banco) as conn:
        novo = {"titulo": "t", "lista_id": _desejos_nas_regras(conn, None)}
        with pytest.raises(desejos.Invalido, match="anotacoes"):
            desejos.adicionar(conn, novo | {"anotacoes": "um texto só"}, "a", CASA)
        with pytest.raises(desejos.Invalido, match="falta lista_id"):
            desejos.adicionar(conn, {"titulo": "t"}, "a", CASA)
        with pytest.raises(desejos.Invalido, match="campo desconhecido: de_quem"):
            desejos.adicionar(conn, novo | {"de_quem": "a"}, "a", CASA)
        desejo = desejos.adicionar(conn, novo, "a", CASA)
        for campo in ("realizdo", "de_quem"):
            with pytest.raises(desejos.Invalido, match=f"campo desconhecido: {campo}"):
                desejos.editar(conn, desejo["id"], {campo: True}, "a", CASA)
        assert desejos.listar(conn, "a", CASA) == [desejo]


# The surprise gift (df-8x0m.23.23.1): beto marks "vou dar" on a wish of ana, and ana never finds out.

def _presente(servidor, desejo_id, auth):
    """The ``presente`` of a wish in the list, as <auth> sees it."""
    r = servidor.get("/api/desejos", auth=auth)
    assert r.status_code == 200, r.text
    return next(d for d in r.json()["desejos"] if d["id"] == desejo_id)["presente"]


def _marcas(banco):
    with banco_do_app.aberto(banco) as conn:
        return conn.execute("SELECT desejo_id, quem FROM desejos_presentes").fetchall()


def test_beto_marca_vou_dar_num_desejo_da_ana_e_ve_a_marca(servidor, banco, ids):
    desejo = _criar(servidor, "tênis", ids["ana"])
    r = servidor.put(f"/api/desejos/{desejo['id']}/presente", auth=BETO)
    assert r.status_code == 200, r.text
    assert r.json() == desejo | {"presente": {"de": "beto", "meu": True, "dado": False}}
    assert _presente(servidor, desejo["id"], BETO) == {"de": "beto", "meu": True, "dado": False}
    assert _presente(servidor, desejo["id"], ANA) is None
    assert _marcas(banco) == [(desejo["id"], ids["beto"])]
    # marking again changes nothing
    assert servidor.put(f"/api/desejos/{desejo['id']}/presente", auth=BETO).json() == r.json()
    assert len(_marcas(banco)) == 1


def test_beto_desmarca_a_propria_marca(servidor, banco, ids):
    desejo = _criar(servidor, "tênis", ids["ana"])
    servidor.put(f"/api/desejos/{desejo['id']}/presente", auth=BETO)
    for _ in range(2):   # unmarking a wish with no mark is no change
        assert servidor.delete(f"/api/desejos/{desejo['id']}/presente", auth=BETO).status_code == 204
        assert _presente(servidor, desejo["id"], BETO) is None
    assert _marcas(banco) == []


@pytest.mark.parametrize("caminho", ["presente", "presente/dado"])
@pytest.mark.parametrize("metodo", ["PUT", "DELETE"])
def test_o_dono_nao_marca_nem_desmarca_e_a_marca_fica(servidor, banco, ids, metodo, caminho):
    desejo = _criar(servidor, "tênis", ids["ana"])
    servidor.put(f"/api/desejos/{desejo['id']}/presente", auth=BETO)
    r = servidor.request(metodo, f"/api/desejos/{desejo['id']}/{caminho}", auth=ANA)
    assert r.status_code == 422
    assert r.json() == {"detail": "o item é seu: o presente-surpresa é de quem vai dar"}
    assert _presente(servidor, desejo["id"], BETO) == {"de": "beto", "meu": True, "dado": False}


@pytest.mark.parametrize("auth", [ANA, BETO], ids=["ana", "beto"])
@pytest.mark.parametrize("metodo", ["PUT", "DELETE"])
@pytest.mark.parametrize("caminho", ["presente", "presente/dado"])
def test_desejo_dos_dois_nao_tem_presente(servidor, banco, auth, metodo, caminho):
    desejo = _criar(servidor, "viagem", None)
    r = servidor.request(metodo, f"/api/desejos/{desejo['id']}/{caminho}", auth=auth)
    assert r.status_code == 422
    assert r.json() == {"detail": "um item dos dois não tem presente-surpresa"}
    assert _marcas(banco) == []


def test_editar_sem_mudar_de_dono_nem_realizar_mexe_na_marca(servidor, banco, ids):
    desejo = _criar(servidor, "tênis", ids["ana"])
    servidor.put(f"/api/desejos/{desejo['id']}/presente", auth=BETO)
    for corpo in ({"lista_id": desejo["lista_id"]}, {"titulo": "tênis novo"}, {"realizado": True}, {"realizado": False}):
        assert servidor.patch(f"/api/desejos/{desejo['id']}", json=corpo, auth=ANA).status_code == 200
        assert _marcas(banco) == [(desejo["id"], ids["beto"])]


def test_apagar_o_desejo_apaga_a_marca(servidor, banco, ids):
    desejo = _criar(servidor, "tênis", ids["ana"])
    outro = _criar(servidor, "livro", ids["ana"])
    for d in (desejo, outro):
        servidor.put(f"/api/desejos/{d['id']}/presente", auth=BETO)
    assert servidor.delete(f"/api/desejos/{desejo['id']}", auth=ANA).status_code == 204
    assert _marcas(banco) == [(outro["id"], ids["beto"])]


def test_so_quem_marcou_desmarca_e_um_presente_por_desejo(banco):
    """With a third person of the house (only in the rules: the routes have two): caio sees beto's
    mark as not his, cannot take it over and cannot undo it."""
    with banco_do_app.aberto(banco) as conn:
        desejo = desejos.adicionar(conn, {"titulo": "tênis", "lista_id": _desejos_nas_regras(conn, "a")}, "a", CASA)
        assert desejos.marcar(conn, desejo["id"], "b", CASA)["presente"] == {"de": "beto", "meu": True, "dado": False}
        assert desejos.listar(conn, "c", CASA)[0]["presente"] == {"de": "beto", "meu": False, "dado": False}
        with pytest.raises(desejos.DeOutraPessoa, match="outra pessoa já vai dar"):
            desejos.marcar(conn, desejo["id"], "c", CASA)
        with pytest.raises(desejos.DeOutraPessoa, match="só quem marcou desmarca"):
            desejos.desmarcar(conn, desejo["id"], "c", CASA)
        assert desejos.listar(conn, "b", CASA)[0]["presente"] == {"de": "beto", "meu": True, "dado": False}
        assert desejos.listar(conn, "a", CASA)[0]["presente"] is None
        desejos.desmarcar(conn, desejo["id"], "b", CASA)
        assert desejos.marcar(conn, desejo["id"], "c", CASA)["presente"] == {"de": "caio", "meu": True, "dado": False}


# The second step (df-yataq): "vou dar" and then "dei"; the owner's own "recebi" stays ``realizado``.

def _dado_em(banco):
    with banco_do_app.aberto(banco) as conn:
        return conn.execute("SELECT dado_em FROM desejos_presentes").fetchall()


def test_beto_passa_de_vou_dar_a_dei_e_ve_dei_e_a_ana_nada(servidor, banco, ids):
    desejo = _criar(servidor, "tênis", ids["ana"])
    servidor.put(f"/api/desejos/{desejo['id']}/presente", auth=BETO)
    r = servidor.put(f"/api/desejos/{desejo['id']}/presente/dado", auth=BETO)
    assert r.status_code == 200, r.text
    assert r.json() == desejo | {"presente": {"de": "beto", "meu": True, "dado": True}}
    assert _presente(servidor, desejo["id"], BETO) == {"de": "beto", "meu": True, "dado": True}
    assert _presente(servidor, desejo["id"], ANA) is None
    primeira = _dado_em(banco)
    assert servidor.put(f"/api/desejos/{desejo['id']}/presente/dado", auth=BETO).json() == r.json()   # "dei" again
    assert _dado_em(banco) == primeira   # keeps the first time
    r = servidor.delete(f"/api/desejos/{desejo['id']}/presente/dado", auth=BETO)
    assert (r.status_code, r.json()["presente"]) == (200, {"de": "beto", "meu": True, "dado": False})
    assert _marcas(banco) == [(desejo["id"], ids["beto"])]   # back to "vou dar", the mark stays


def test_dei_sem_vou_dar_marca_ja_dado_e_voltar_sem_marca_nao_muda_nada(servidor, banco, ids):
    desejo = _criar(servidor, "tênis", ids["ana"])
    r = servidor.delete(f"/api/desejos/{desejo['id']}/presente/dado", auth=BETO)
    assert (r.status_code, r.json()["presente"]) == (200, None)
    assert _marcas(banco) == []
    r = servidor.put(f"/api/desejos/{desejo['id']}/presente/dado", auth=BETO)
    assert (r.status_code, r.json()["presente"]) == (200, {"de": "beto", "meu": True, "dado": True})
    assert servidor.delete(f"/api/desejos/{desejo['id']}/presente", auth=BETO).status_code == 204   # unmarking takes both steps
    assert _marcas(banco) == []


def test_o_dei_de_outra_pessoa_e_dela_e_quem_perdeu_o_modulo_perde_a_marca(banco):
    """caio sees beto's "dei", cannot move it either way; with beto out of the module, caio's "dei"
    replaces the mark."""
    with banco_do_app.aberto(banco) as conn:
        desejo = desejos.adicionar(conn, {"titulo": "tênis", "lista_id": _desejos_nas_regras(conn, "a")}, "a", CASA)["id"]
        desejos.dar(conn, desejo, True, "b", CASA)
        assert desejos.listar(conn, "c", CASA)[0]["presente"] == {"de": "beto", "meu": False, "dado": True}
        for dado in (True, False):
            with pytest.raises(desejos.DeOutraPessoa, match="só quem vai dar marca que deu"):
                desejos.dar(conn, desejo, dado, "c", CASA)
        assert desejos.listar(conn, "b", CASA)[0]["presente"] == {"de": "beto", "meu": True, "dado": True}
        sem_beto = desejos.Casa(CASA.nomes, {"a", "c"})
        assert desejos.dar(conn, desejo, False, "c", sem_beto)["presente"] is None   # beto's mark counts as none
        assert desejos.dar(conn, desejo, True, "c", sem_beto)["presente"] == {"de": "caio", "meu": True, "dado": True}


def test_as_marcas_de_antes_dos_passos_ficam_vou_dar(banco):
    """A database from before the steps: its marks gain ``dado_em`` empty, so each is "vou dar"."""
    with banco_do_app.aberto(banco) as conn:
        desejo = desejos.adicionar(conn, {"titulo": "tênis", "lista_id": _desejos_nas_regras(conn, "a")}, "a", CASA)["id"]
        conn.execute("DROP TABLE desejos_presentes")
        conn.execute("CREATE TABLE desejos_presentes (desejo_id TEXT PRIMARY KEY, quem TEXT NOT NULL, marcado_em TEXT NOT NULL)")
        conn.execute("INSERT INTO desejos_presentes VALUES (?, 'b', ?)", (desejo, "2026-01-02T03:04:05+00:00"))
        conn.commit()
        assert desejos.listar(conn, "b", CASA)[0]["presente"] == {"de": "beto", "meu": True, "dado": False}
        assert desejos.dar(conn, desejo, True, "b", CASA)["presente"]["dado"] is True


# The priority (df-j8t5v): every list shows it and orders by it.

def _prioridades(servidor, lista_id, auth=ANA):
    """(title, priority) of the open wishes of <lista_id>, in the server's order."""
    r = servidor.get(f"/api/desejos?lista={lista_id}", auth=auth)
    assert r.status_code == 200, r.text
    return [(d["titulo"], d["prioridade"]) for d in r.json()["desejos"] if not d["realizado"]]


def test_alta_sobe_e_baixa_desce_sem_prioridade_conta_como_media(servidor, ids):
    lista = _desejos_de(servidor, ids["ana"])
    for titulo in ("tênis", "livro", "violão", "bola"):   # the newest is on top while all are equal
        _criar(servidor, titulo, ids["ana"])
    assert [t for t, _ in _prioridades(servidor, lista)] == ["bola", "violão", "livro", "tênis"]
    por_titulo = {d["titulo"]: d["id"] for d in _todos(servidor)}
    for titulo, prioridade in (("tênis", 3), ("bola", 1), ("livro", 2)):
        r = servidor.patch(f"/api/desejos/{por_titulo[titulo]}", json={"prioridade": prioridade}, auth=ANA)
        assert (r.status_code, r.json()["prioridade"]) == (200, prioridade)
    assert _prioridades(servidor, lista) == [("tênis", 3), ("violão", None), ("livro", 2), ("bola", 1)]
    assert _prioridades(servidor, lista, BETO) == _prioridades(servidor, lista)   # the other person sees the same
    r = servidor.patch(f"/api/desejos/{por_titulo['tênis']}", json={"prioridade": None}, auth=ANA)
    assert (r.status_code, r.json()["prioridade"]) == (200, None)


def test_os_realizados_nao_se_ordenam_pela_prioridade(servidor, ids):
    lista = _desejos_de(servidor, ids["ana"])
    primeiro, segundo = (_criar(servidor, titulo, ids["ana"]) for titulo in ("tênis", "livro"))
    servidor.patch(f"/api/desejos/{segundo['id']}", json={"prioridade": 3}, auth=ANA)
    for desejo in (segundo, primeiro):   # tênis fulfilled last
        servidor.patch(f"/api/desejos/{desejo['id']}", json={"realizado": True}, auth=ANA)
    r = servidor.get(f"/api/desejos?lista={lista}", auth=ANA)
    assert [d["titulo"] for d in r.json()["desejos"]] == ["tênis", "livro"]


@pytest.mark.parametrize("valor", [0, 4, -1, True, "3", 2.0])
def test_prioridade_fora_dos_tres_niveis_e_422(servidor, ids, valor):
    desejo = _criar(servidor, "tênis", ids["ana"])
    r = servidor.patch(f"/api/desejos/{desejo['id']}", json={"prioridade": valor}, auth=ANA)
    assert r.status_code == 422
    assert _todos(servidor)[0]["prioridade"] is None


def test_a_prioridade_vai_junto_ao_mover_para_outra_lista(servidor, ids):
    desejo = _criar(servidor, "tênis", ids["ana"])
    outra = _criar_lista(servidor, dono=ids["ana"])["id"]
    r = servidor.patch(f"/api/desejos/{desejo['id']}", json={"lista_id": outra, "prioridade": 3}, auth=ANA)
    assert (r.status_code, r.json()["lista_id"], r.json()["prioridade"]) == (200, outra, 3)
    r = servidor.patch(f"/api/desejos/{desejo['id']}", json={"lista_id": _desejos_de(servidor, None)}, auth=ANA)
    assert (r.status_code, r.json()["prioridade"]) == (200, 3)


def test_um_banco_com_o_tipo_da_lista_o_perde_e_a_simples_mostra_a_prioridade_guardada(banco):
    """df-rlba6: every list is of one kind; a 'simples' list's wish shows the priority it kept and
    takes the gift of another person, and the column goes once."""
    with banco_do_app.aberto(banco) as conn:
        lista = _desejos_nas_regras(conn, "a")
        desejo = desejos.adicionar(conn, {"titulo": "tênis", "lista_id": lista}, "a", CASA)["id"]
        desejos.editar(conn, desejo, {"prioridade": 3}, "a", CASA)
        conn.execute("ALTER TABLE desejos_listas ADD COLUMN tipo TEXT NOT NULL DEFAULT 'desejos'")
        conn.execute("UPDATE desejos_listas SET tipo = 'simples' WHERE id = ?", (lista,))
        conn.commit()
        assert desejos.listar(conn, "a", CASA)[0]["prioridade"] == 3
        assert "tipo" not in desejos.listar_listas(conn, "a", CASA)[0]
        assert not desejos._com_tipo(conn)
        assert desejos.marcar(conn, desejo, "b", CASA)["presente"] == {"de": "beto", "meu": True, "dado": False}
        assert desejos.listar(conn, "a", CASA)[0]["presente"] is None   # the owner still never sees it


def test_um_banco_de_antes_da_prioridade_ganha_a_coluna_vazia(banco):
    with banco_do_app.aberto(banco) as conn:
        desejo = desejos.adicionar(conn, {"titulo": "tênis", "lista_id": _desejos_nas_regras(conn, "a")}, "a", CASA)["id"]
        conn.execute("ALTER TABLE desejos_desejos DROP COLUMN prioridade")
        conn.commit()
        assert desejos.listar(conn, "a", CASA)[0]["prioridade"] is None
        assert desejos.editar(conn, desejo, {"prioridade": 2}, "a", CASA)["prioridade"] == 2


HORA = "2026-01-02T03:04:05+00:00"
# What ana, the owner, can ask about her own wish: (method, path, body). {desejo}, {anotacao}, {ana}
# and {beto} are filled in.
DO_DONO = [("GET", "/api/desejos", None),
           ("PATCH", "/api/desejos/{desejo}", {"titulo": "tênis novo"}),
           ("PATCH", "/api/desejos/{desejo}", {"realizado": True}),
           ("PATCH", "/api/desejos/{desejo}", {"lista_id": "{dos_dois}"}),
           ("PATCH", "/api/desejos/{desejo}", {"titulo": ""}),
           ("DELETE", "/api/desejos/{desejo}", None),
           ("POST", "/api/desejos/{desejo}/anotacoes", {"texto": LINK}),
           ("DELETE", "/api/desejos/{desejo}/anotacoes/{anotacao}", None),
           ("PUT", "/api/desejos/{desejo}/presente", None),
           ("DELETE", "/api/desejos/{desejo}/presente", None),
           ("PUT", "/api/desejos/{desejo}/presente/dado", None),
           ("DELETE", "/api/desejos/{desejo}/presente/dado", None),
           ("PATCH", "/api/desejos/{desejo}", {"realizado": False}),
           ("PATCH", "/api/desejos/{desejo}", {"prioridade": 3}),
           ("PATCH", "/api/desejos/{desejo}", {"lista_id": "{da_beto}", "titulo": "tênis novo"}),
           ("PATCH", "/api/desejos/{desejo}", {"de_quem": "{beto}"}),
           ("POST", "/api/desejos/{desejo}/anotacoes", {"texto": ""}),
           ("DELETE", "/api/desejos/{desejo}/anotacoes/nenhuma", None),
           ("GET", "/api/desejos/listas", None),
           ("POST", "/api/desejos/listas", LIVROS),
           ("PATCH", "/api/desejos/listas/{lista}", {"nome": "Meus desejos", "fixada": True}),
           ("DELETE", "/api/desejos/listas/{lista}", None),
           ("GET", "/api/desejos?lista={lista}", None),
           ("POST", "/api/desejos", {"titulo": "violão", "lista_id": "{lista}"}),
           ("PATCH", "/api/desejos/{desejo}", {"lista_id": "{lista}"}),
           ("PATCH", "/api/desejos/{desejo}", {"lista_id": "{outra}"}),
           ("PATCH", "/api/desejos/{desejo}", {"lista_id": "{da_beto}"}),
           ("PATCH", "/api/desejos/{desejo}", {"lista_id": "{escondida}"}),
           ("PATCH", "/api/desejos/{desejo}", {"lista_id": "nenhuma"}),
           ("PATCH", "/api/desejos/listas/{lista}", {"escondida_de": "{beto}"}),
           # What her phone sends later (df-4x4ht.10), each asked twice: the answer and the one to the same change again.
           ("PATCH", "/api/desejos/{desejo}", {"titulo": "tênis novo", "op_id": OP}),
           ("PATCH", "/api/desejos/{desejo}", {"lista_id": "{da_beto}", "op_id": OP}),
           ("DELETE", f"/api/desejos/{{desejo}}?op_id={OP}", None),
           ("POST", "/api/desejos/{desejo}/anotacoes", {"texto": LINK, "id": OP, "op_id": OP}),
           ("DELETE", f"/api/desejos/{{desejo}}/anotacoes/{{anotacao}}?op_id={OP}", None),
           ("PUT", "/api/desejos/{desejo}/presente", {"op_id": OP}),
           ("DELETE", f"/api/desejos/{{desejo}}/presente?op_id={OP}", None),
           ("PUT", "/api/desejos/{desejo}/presente/dado", {"op_id": OP}),
           ("DELETE", f"/api/desejos/{{desejo}}/presente/dado?op_id={OP}", None)]
IDS_DO_DONO = [f"{metodo} {caminho} {corpo}" for metodo, caminho, corpo in DO_DONO]


def _o_que_a_ana_recebe(tmp_path, monkeypatch, pedido, passo):
    """ana's answer to <pedido> about her wish, and then her list, on a house of its own built the
    same way every time (fixed ids and times), with beto's mark on that wish at <passo> ("vou dar" or
    "dei") or without it (None). ana
    has another list and one hidden from beto to move it to. A <pedido> with an op_id is asked twice, as the
    phone does when the answer was lost, and both answers come back."""
    contador = itertools.count(1)
    monkeypatch.setattr(uuid, "uuid4", lambda: uuid.UUID(int=next(contador)))
    monkeypatch.setattr(desejos, "_agora", lambda: HORA)
    arquivo = tmp_path / (passo or "sem-marca") / "ninho.db"
    arquivo.parent.mkdir()
    with banco_do_app.aberto(arquivo) as conn:
        for nome in (ANA, BETO):
            pessoas.criar(conn, nome, MODULOS[nome])
        ids = {pessoa["nome"]: pessoa["id"] for pessoa in pessoas.listar(conn)}
    monkeypatch.setenv("NINHO_BANCO", str(arquivo))
    servidor = Cliente()
    desejo = _criar(servidor, "tênis", ids["ana"], anotacoes=["capa dura"])
    _criar(servidor, "livro", ids["ana"])   # an unmarked wish beside it, so the order is compared too
    listas = {"lista": _desejos_de(servidor, ids["ana"]), "da_beto": _desejos_de(servidor, ids["beto"]),
              "dos_dois": _desejos_de(servidor, None),
              "outra": _criar_lista(servidor, dono=ids["ana"])["id"],
              "escondida": _criar_lista(servidor, dono=ids["ana"], escondida_de=ids["beto"])["id"]}
    if passo is not None:
        caminho = {"vou dar": "presente", "dei": "presente/dado"}[passo]
        assert servidor.put(f"/api/desejos/{desejo['id']}/{caminho}", auth=BETO).status_code == 200
        assert _presente(servidor, desejo["id"], BETO) == {"de": "beto", "meu": True, "dado": passo == "dei"}   # the mark is there
    metodo, caminho, corpo = pedido
    if corpo is not None:
        corpo = {k: v.format(**ids, **listas) if isinstance(v, str) else v for k, v in corpo.items()}
    endereco = caminho.format(desejo=desejo["id"], anotacao=desejo["anotacoes"][0]["id"], **listas)
    respostas = [servidor.request(metodo, endereco, json=corpo, auth=ANA) for _ in range(2 if OP in str(pedido) else 1)]
    lista = servidor.get("/api/desejos", auth=ANA)
    return [(r.status_code, r.headers.get("content-type"), r.content) for r in respostas], (lista.status_code, lista.content)


@pytest.mark.parametrize("pedido", DO_DONO, ids=IDS_DO_DONO)
def test_o_dono_recebe_o_mesmo_com_a_marca_e_sem_ela(tmp_path, monkeypatch, pedido):
    """The secret, as a comparison: every answer ana gets about her own wish, status and bytes, and
    her list after it, are the same whether beto marked it or not, and at either step."""
    sem = _o_que_a_ana_recebe(tmp_path, monkeypatch, pedido, None)
    assert _o_que_a_ana_recebe(tmp_path, monkeypatch, pedido, "vou dar") == sem
    assert _o_que_a_ana_recebe(tmp_path, monkeypatch, pedido, "dei") == sem


def test_a_comparacao_do_dono_cobre_todas_as_rotas_dos_desejos():
    """A new route of the wishlist has to enter DO_DONO: the comparison is only as wide as the list."""
    do_router = {(metodo, rota.path.replace("{id_}", "{desejo}").replace("{anotacao_id}", "{anotacao}")
                  .replace("{lista_id}", "{lista}"))
                 for rota in rotas_dos_desejos.routes for metodo in rota.methods}
    assert do_router <= {(metodo, caminho) for metodo, caminho, _ in DO_DONO}


def test_a_marca_de_outra_pessoa_e_409_pelas_rotas(servidor, banco, ids):
    """Three people on the wishlist: caio cannot take over beto's mark nor undo it, and still sees it."""
    caio = "caio"
    with banco_do_app.aberto(banco) as conn:
        pessoas.criar(conn, caio, ["desejos"])
    desejo = _criar(servidor, "tênis", ids["ana"])
    assert servidor.put(f"/api/desejos/{desejo['id']}/presente", auth=BETO).status_code == 200
    for metodo, mensagem in (("PUT", "outra pessoa já vai dar este item"), ("DELETE", "só quem marcou desmarca")):
        r = servidor.request(metodo, f"/api/desejos/{desejo['id']}/presente", auth=caio)
        assert (r.status_code, r.json()["detail"]) == (409, mensagem)
    assert _presente(servidor, desejo["id"], caio) == {"de": "beto", "meu": False, "dado": False}
    assert _marcas(banco) == [(desejo["id"], ids["beto"])]


def test_a_marca_de_quem_perdeu_o_modulo_deixa_de_valer(servidor, banco, ids):
    """Beto marks and then loses the module (df-8x0m.23.23.6): caio no longer sees the mark, undoing
    it is no change, and caio marks over it."""
    caio = "caio"
    with banco_do_app.aberto(banco) as conn:
        pessoas.criar(conn, caio, ["desejos"])
    desejo = _criar(servidor, "tênis", ids["ana"])
    assert servidor.put(f"/api/desejos/{desejo['id']}/presente", auth=BETO).status_code == 200
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_modulos(conn, "beto", ["lista"])
        ids["caio"] = pessoas.listar(conn)[-1]["id"]
    assert _presente(servidor, desejo["id"], caio) is None
    assert servidor.delete(f"/api/desejos/{desejo['id']}/presente", auth=caio).status_code == 204
    assert _marcas(banco) == [(desejo["id"], ids["beto"])]
    r = servidor.put(f"/api/desejos/{desejo['id']}/presente", auth=caio)
    assert (r.status_code, r.json()["presente"]) == (200, {"de": "caio", "meu": True, "dado": False})
    assert _marcas(banco) == [(desejo["id"], ids["caio"])]


def test_a_marca_volta_a_valer_com_o_modulo_de_volta(servidor, banco, ids):
    """Nobody marked over it while beto was out: with the module back, the mark is his again."""
    desejo = _criar(servidor, "tênis", ids["ana"])
    assert servidor.put(f"/api/desejos/{desejo['id']}/presente", auth=BETO).status_code == 200
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_modulos(conn, "beto", ["lista"])
        pessoas.definir_modulos(conn, "beto", ["lista", "desejos"])
    assert _presente(servidor, desejo["id"], BETO) == {"de": "beto", "meu": True, "dado": False}


def test_o_desejo_e_a_marca_saem_numa_leitura_so(banco):
    """No statement reads the marks apart from the wishes: between two reads the wish could change
    owner and be marked, and the new owner would see the mark (df-8x0m.23.23.3)."""
    with banco_do_app.aberto(banco) as conn:
        desejo = desejos.adicionar(conn, {"titulo": "tênis", "lista_id": _desejos_nas_regras(conn, "a")}, "a", CASA)
        desejos.marcar(conn, desejo["id"], "b", CASA)
        comandos: list[str] = []
        conn.set_trace_callback(comandos.append)
        assert desejos.listar(conn, "b", CASA)[0]["presente"] == {"de": "beto", "meu": True, "dado": False}
        assert desejos.editar(conn, desejo["id"], {"titulo": "tênis novo"}, "c", CASA)["presente"]["meu"] is False
        conn.set_trace_callback(None)
    leituras = [c for c in comandos if c.lstrip().upper().startswith("SELECT") and "desejos_presentes" in c]
    assert leituras
    assert all("desejos_desejos" in c for c in leituras)


def test_duas_anotacoes_ao_mesmo_tempo_nao_passam_do_limite(banco, monkeypatch):
    """Two people note the same wish, one note below the limit, each on its own connection, and both
    are held just before the insert until the other gets there too (or a moment passes). The write
    transaction of ``anotar`` lets only one count at a time, so one gets in and the other is refused;
    counted outside it, both would count 49 and both would get in (df-8x0m.23.22.5)."""
    with banco_do_app.aberto(banco) as conn:
        quase = [f"nota {i}" for i in range(desejos.LIMITE_ANOTACOES - 1)]
        desejo = desejos.adicionar(conn, {"titulo": "t", "lista_id": _desejos_nas_regras(conn, None), "anotacoes": quase},
                                   "a", CASA)
    juntas = threading.Barrier(2, timeout=1)
    inserir = desejos._inserir_anotacoes

    def inserir_depois_da_outra(*args):
        with contextlib.suppress(threading.BrokenBarrierError):
            juntas.wait()
        inserir(*args)

    monkeypatch.setattr(desejos, "_inserir_anotacoes", inserir_depois_da_outra)
    resultados: list[str] = []

    def anotar(texto):
        with banco_do_app.aberto(banco) as conn:
            try:
                desejos.anotar(conn, desejo["id"], texto, "a", CASA)
                resultados.append("entrou")
            except desejos.Invalido:
                resultados.append("recusada")

    pessoas_anotando = [threading.Thread(target=anotar, args=(texto,)) for texto in ("uma", "outra")]
    for pessoa in pessoas_anotando:
        pessoa.start()
    for pessoa in pessoas_anotando:
        pessoa.join(timeout=30)
    assert sorted(resultados) == ["entrou", "recusada"]
    with banco_do_app.aberto(banco) as conn:
        assert len(desejos.listar(conn, "a", CASA)[0]["anotacoes"]) == desejos.LIMITE_ANOTACOES


# The lists (df-q0f5n.1): a table of lists with its CRUD, and the three parts migrated to three lists.

def _listas(servidor, auth=ANA):
    r = servidor.get("/api/desejos/listas", auth=auth)
    assert r.status_code == 200, r.text
    return r.json()["listas"]


def _criar_lista(servidor, auth=ANA, **campos):
    r = servidor.post("/api/desejos/listas", json=LIVROS | campos, auth=auth)
    assert r.status_code == 201, r.text
    return r.json()


def test_as_tres_partes_viram_tres_listas_no_primeiro_uso(servidor, ids):
    listas = _listas(servidor)
    assert [(lista["nome"], lista["dono"], lista["ordem"]) for lista in listas] == [
        ("Desejos", ids["ana"], 0), ("Desejos", ids["beto"], 1), ("Desejos", None, 2)]
    assert all(lista["escondida_de"] is None and not lista["fixada"] and not lista["arquivada"] for lista in listas)
    assert _listas(servidor, BETO) == listas


def test_criar_lista_de_cada_dono(servidor, ids):
    filmes = _criar_lista(servidor, nome="  filmes  ", icone="🎬", cor="#ADDCAA")
    assert filmes == {"id": filmes["id"], "nome": "filmes", "icone": "🎬", "cor": "#addcaa",
                      "dono": None, "escondida_de": None, "fixada": False, "arquivada": False, "ordem": 3,
                      "criada_em": filmes["criada_em"]}
    ideias = _criar_lista(servidor, auth=BETO, nome="ideias para a ana", dono=ids["beto"],
                          escondida_de=ids["ana"], fixada=True, arquivada=True, icone=FAMILIA[-8:])
    assert (ideias["dono"], ideias["escondida_de"], ideias["fixada"], ideias["arquivada"], ideias["ordem"]) == (
        ids["beto"], ids["ana"], True, True, 4)
    assert _listas(servidor, BETO)[3:] == [filmes, ideias]


@pytest.mark.parametrize("campos", [
    {"nome": ""}, {"nome": "x" * (desejos.LIMITE_NOME + 1)}, {"nome": "a\nb"}, {"icone": ""},
    {"icone": "x" * (desejos.LIMITE_ICONE + 1)}, {"cor": "azul"}, {"cor": "#99b2d"}, {"tipo": "desejos"},
    {"dono": "ninguem"}, {"escondida_de": "ninguem"}, {"fixada": "sim"}, {"arquivada": 1}, {"ordem": 2}])
def test_lista_invalida_e_422_e_nao_cria_nada(servidor, campos):
    antes = _listas(servidor)
    assert servidor.post("/api/desejos/listas", json=LIVROS | campos, auth=ANA).status_code == 422
    assert _listas(servidor) == antes


def test_uma_lista_nao_se_esconde_do_dono(servidor, ids):
    r = servidor.post("/api/desejos/listas", json=LIVROS | {"dono": ids["ana"], "escondida_de": ids["ana"]}, auth=ANA)
    assert (r.status_code, r.json()["detail"]) == (422, "uma lista não se esconde do próprio dono")
    lista = _criar_lista(servidor, dono=ids["ana"])
    assert servidor.patch(f"/api/desejos/listas/{lista['id']}", json={"escondida_de": ids["ana"]}, auth=ANA).status_code == 422


def test_ninguem_esconde_uma_lista_de_si_mesmo(servidor, ids):
    """Hiding a list from oneself would lose it on the spot: refused, on creating and on editing."""
    r = servidor.post("/api/desejos/listas", json=LIVROS | {"dono": ids["beto"], "escondida_de": ids["ana"]}, auth=ANA)
    assert (r.status_code, r.json()["detail"]) == (422, "uma lista não se esconde de quem a esconde")
    lista = _criar_lista(servidor, dono=ids["beto"])
    r = servidor.patch(f"/api/desejos/listas/{lista['id']}", json={"escondida_de": ids["ana"]}, auth=ANA)
    assert (r.status_code, r.json()["detail"]) == (422, "uma lista não se esconde de quem a esconde")
    assert _listas(servidor)[-1] == lista


def test_uma_lista_dos_dois_nao_se_esconde_de_ninguem(servidor, ids):
    """Both own it: hiding it from one of them is refused, on creating and on editing."""
    r = servidor.post("/api/desejos/listas", json=LIVROS | {"escondida_de": ids["beto"]}, auth=ANA)
    assert (r.status_code, r.json()["detail"]) == (422, "uma lista dos dois não se esconde de ninguém")
    dos_dois = _desejos_de(servidor, None)
    r = servidor.patch(f"/api/desejos/listas/{dos_dois}", json={"escondida_de": ids["beto"]}, auth=ANA)
    assert (r.status_code, r.json()["detail"]) == (422, "uma lista dos dois não se esconde de ninguém")
    assert servidor.patch(f"/api/desejos/listas/{dos_dois}", json={"escondida_de": None}, auth=ANA).status_code == 200


def test_editar_lista(servidor, ids):
    lista = _criar_lista(servidor, dono=ids["ana"])
    mudancas = {"nome": "livros lidos", "icone": "📖", "cor": "#3d5a8f", "escondida_de": ids["beto"],
                "fixada": True, "arquivada": True, "ordem": -1}
    r = servidor.patch(f"/api/desejos/listas/{lista['id']}", json=mudancas, auth=ANA)
    assert r.status_code == 200, r.text
    assert r.json() == lista | mudancas
    assert _listas(servidor)[0] == r.json()   # ordem -1 puts it first
    r = servidor.patch(f"/api/desejos/listas/{lista['id']}", json={"escondida_de": None, "arquivada": False}, auth=ANA)
    assert r.json() == lista | mudancas | {"escondida_de": None, "arquivada": False}
    assert servidor.patch(f"/api/desejos/listas/{lista['id']}", json={}, auth=ANA).json() == r.json()


@pytest.mark.parametrize("corpo", [{"tipo": "desejos"}, {"dono": None}, {"nome": None}, {"nome": ""}, {"cor": "#fff"},
                                   {"fixada": None}, {"arquivada": "true"}, {"ordem": 1.5}, {"ordem": True},
                                   {"ordem": campos.LIMITE_ORDEM + 1}, {"ordem": -campos.LIMITE_ORDEM - 1},
                                   {"ordem": 10**24},
                                   {"escondida_de": "ninguem"}, {"nomee": "x"}])
def test_edicao_de_lista_invalida_e_422_e_nao_muda_nada(servidor, corpo):
    lista = _criar_lista(servidor)
    assert servidor.patch(f"/api/desejos/listas/{lista['id']}", json=corpo, auth=ANA).status_code == 422
    assert _listas(servidor)[-1] == lista


def test_as_regras_recusam_mudar_o_dono_da_lista(banco):
    with banco_do_app.aberto(banco) as conn:
        lista = desejos.criar_lista(conn, LIVROS, "a", CASA)
        with pytest.raises(desejos.Invalido, match="campo desconhecido ou que não muda: dono"):
            desejos.editar_lista(conn, lista["id"], {"dono": "a"}, "a", CASA)
        with pytest.raises(desejos.Invalido, match="campo desconhecido: cores"):
            desejos.criar_lista(conn, LIVROS | {"cores": "#ffffff"}, "a", CASA)
        assert desejos.listar_listas(conn, "a", CASA)[-1] == lista


def test_apagar_so_lista_vazia(servidor, banco, ids):
    vazia = _criar_lista(servidor)
    assert servidor.delete(f"/api/desejos/listas/{vazia['id']}", auth=ANA).status_code == 204
    assert vazia["id"] not in {lista["id"] for lista in _listas(servidor)}
    assert servidor.delete(f"/api/desejos/listas/{vazia['id']}", auth=ANA).status_code == 404
    desejo = _criar(servidor, "tênis", ids["ana"])
    servidor.patch(f"/api/desejos/{desejo['id']}", json={"realizado": True}, auth=ANA)   # fulfilled still counts
    da_ana = _listas(servidor)[0]
    r = servidor.delete(f"/api/desejos/listas/{da_ana['id']}", auth=ANA)
    assert (r.status_code, r.json()["detail"]) == (422, "a lista tem itens: só uma lista vazia se apaga")
    assert _listas(servidor)[0] == da_ana


@pytest.mark.parametrize(("metodo", "corpo"), [("PATCH", {"nome": "x"}), ("DELETE", None)])
def test_lista_desconhecida_e_404(servidor, metodo, corpo):
    r = servidor.request(metodo, "/api/desejos/listas/nao-existe", json=corpo, auth=ANA)
    assert (r.status_code, r.json()["detail"]) == (404, "lista não encontrada")


def _banco_de_antes_das_listas(conn):
    """The tables as they were before the lists, with wishes of a, b, both and of someone who left
    the house (z), notes and a mark of b on a wish of a."""
    for comando in desejos._TABELAS:
        conn.execute(comando)
    desejos_de_antes = [("d1", "tênis", "a"), ("d2", "violão", "b"), ("d3", "viagem", None), ("d4", "livro", "a"),
                        ("d5", "relógio", "z")]
    with conn:
        conn.executemany("INSERT INTO desejos_desejos (id, titulo, de_quem, adicionado_por, criado_em) "
                         "VALUES (?, ?, ?, 'ana', ?)", [(*linha, HORA) for linha in desejos_de_antes])
        conn.executemany("INSERT INTO desejos_anotacoes (id, desejo_id, texto, criada_em) VALUES (?, ?, ?, ?)",
                         [("n1", "d1", LINK, HORA), ("n2", "d3", "em julho", HORA)])
        conn.execute("INSERT INTO desejos_presentes (desejo_id, quem, marcado_em) VALUES ('d1', 'b', ?)", (HORA,))


def _tudo(conn):
    return {tabela: conn.execute(f"SELECT * FROM {tabela} ORDER BY rowid").fetchall()  # noqa: S608 -- fixed names
            for tabela in ("desejos_desejos", "desejos_anotacoes", "desejos_presentes", "desejos_listas")}


def test_a_migracao_poe_cada_desejo_na_lista_do_seu_dono_e_nao_perde_nada(banco):
    with banco_do_app.aberto(banco) as conn:
        _banco_de_antes_das_listas(conn)
        antes = {tabela: conn.execute(f"SELECT * FROM {tabela} ORDER BY rowid").fetchall()  # noqa: S608 -- fixed names
                 for tabela in ("desejos_desejos", "desejos_anotacoes", "desejos_presentes")}
        vistos_pelo_c = desejos.listar(conn, "c", CASA)
        listas = desejos.listar_listas(conn, "c", CASA)
        assert [(lista["nome"], lista["dono"]) for lista in listas] == [
            ("Desejos", "a"), ("Desejos", "b"), ("Desejos", "c"), ("Desejos", None), ("Desejos", "z")]
        da_lista = {lista["dono"]: lista["id"] for lista in listas}
        depois = _tudo(conn)
        assert not desejos._de_antes(conn)
        assert [linha[:-1] for linha in depois["desejos_desejos"]] == [(*linha[:2], *linha[3:]) for linha in antes["desejos_desejos"]]
        assert {linha[0]: linha[-1] for linha in depois["desejos_desejos"]} == {
            "d1": da_lista["a"], "d2": da_lista["b"], "d3": da_lista[None], "d4": da_lista["a"], "d5": da_lista["z"]}
        assert (depois["desejos_anotacoes"], depois["desejos_presentes"]) == (
            antes["desejos_anotacoes"], antes["desejos_presentes"])
        assert {d["id"]: d["presente"] for d in vistos_pelo_c}["d1"] == {"de": "beto", "meu": False, "dado": False}
        assert {d["id"]: d["presente"] for d in desejos.listar(conn, "a", CASA)}["d1"] is None


def test_a_migracao_roda_uma_vez_so(banco):
    with banco_do_app.aberto(banco) as conn:
        _banco_de_antes_das_listas(conn)
        desejos.listar(conn, "a", CASA)
        migrado = _tudo(conn)
    with banco_do_app.aberto(banco) as conn:
        assert desejos.listar_listas(conn, "c", CASA) == desejos.listar_listas(conn, "c", desejos.Casa({"x": "xavier"}, {"x"}))
        desejos.listar(conn, "a", CASA)
        assert _tudo(conn) == migrado


def test_duas_primeiras_vezes_ao_mesmo_tempo_migram_uma_vez(banco, monkeypatch):
    """Both connections find the wishes from before the lists before either migrates: the check inside
    the write transaction lets the second one through without migrating again."""
    with banco_do_app.aberto(banco) as conn:
        _banco_de_antes_das_listas(conn)
    juntas = threading.Barrier(2, timeout=5)
    de_antes, primeira = desejos._de_antes, threading.local()

    def de_antes_depois_da_outra(conn):
        resposta = de_antes(conn)
        if not getattr(primeira, "passou", False):
            primeira.passou = True
            with contextlib.suppress(threading.BrokenBarrierError):
                juntas.wait()
        return resposta

    monkeypatch.setattr(desejos, "_de_antes", de_antes_depois_da_outra)
    erros: list[Exception] = []

    def primeiro_uso():
        with banco_do_app.aberto(banco) as conn:
            try:
                desejos.listar_listas(conn, "c", CASA)
            except Exception as erro:   # noqa: BLE001 -- handed to the main thread
                erros.append(erro)

    usos = [threading.Thread(target=primeiro_uso) for _ in range(2)]
    for uso in usos:
        uso.start()
    for uso in usos:
        uso.join(timeout=30)
    assert erros == []
    with banco_do_app.aberto(banco) as conn:   # read apart from the rules, whose check is held above
        assert conn.execute("SELECT COUNT(*) FROM desejos_listas").fetchone() == (5,)


def test_a_migracao_que_falha_no_meio_deixa_o_banco_como_estava(banco, monkeypatch):
    with banco_do_app.aberto(banco) as conn:
        _banco_de_antes_das_listas(conn)
        antes = {tabela: conn.execute(f"SELECT * FROM {tabela} ORDER BY rowid").fetchall()  # noqa: S608 -- fixed names
                 for tabela in ("desejos_desejos", "desejos_anotacoes", "desejos_presentes")}
        lista_de, chamadas = desejos._lista_de, itertools.count()

        def falha_na_segunda(*args):
            if next(chamadas) == 1:
                raise RuntimeError("queda no meio da migração")
            return lista_de(*args)

        monkeypatch.setattr(desejos, "_lista_de", falha_na_segunda)
        with pytest.raises(RuntimeError):
            desejos.listar(conn, "a", CASA)
        assert not desejos._com_listas(conn)
        assert desejos._de_antes(conn)
        assert "lista_id" not in {coluna[1] for coluna in conn.execute("PRAGMA table_info(desejos_desejos)")}
        assert {tabela: conn.execute(f"SELECT * FROM {tabela} ORDER BY rowid").fetchall()  # noqa: S608 -- fixed names
                for tabela in antes} == antes
        monkeypatch.undo()
        assert len(desejos.listar(conn, "a", CASA)) == 5
        assert not desejos._de_antes(conn)


def test_um_banco_com_listas_e_de_quem_perde_a_coluna_e_nada_mais(banco):
    """The database of prod after df-q0f5n.1: the lists made, the wishes on them, the column de_quem
    still there, and what the code from before the lists, back for a while (a deploy undone), may have
    left: a wish with no list (d4), one moved to another owner by de_quem only (d2, then marked by its
    old owner) and one on a list that is gone (d5)."""
    with banco_do_app.aberto(banco) as conn:
        _banco_de_antes_das_listas(conn)
        with conn:   # the lists as df-q0f5n.1 made them, with their type (df-rlba6); z has none yet
            conn.execute(desejos._TABELA_LISTAS.replace("    cor TEXT NOT NULL,\n", "    cor TEXT NOT NULL,\n    tipo TEXT NOT NULL,\n"))
            conn.execute("ALTER TABLE desejos_desejos ADD COLUMN lista_id TEXT")
            da_lista = {dono: f"l{ordem}" for ordem, dono in enumerate(("a", "b", None))}
            conn.executemany("INSERT INTO desejos_listas (id, nome, icone, cor, tipo, dono, ordem, criada_em) "
                             "VALUES (?, 'Desejos', 'G', '#99b2d9', 'desejos', ?, ?, ?)",
                             [(id_, dono, ordem, HORA) for ordem, (dono, id_) in enumerate(da_lista.items())])
            conn.executemany("UPDATE desejos_desejos SET lista_id = ? WHERE id = ?",
                             [(da_lista["a"], "d1"), (da_lista["a"], "d2"), (da_lista[None], "d3"), ("sumiu", "d5")])
            conn.execute("INSERT INTO desejos_presentes (desejo_id, quem, marcado_em) VALUES ('d2', 'a', ?)", (HORA,))
        antes = _tudo(conn)
        listas = desejos.listar_listas(conn, "c", CASA)
        da_lista["z"] = next(lista["id"] for lista in listas if lista["dono"] == "z")   # made for d5
        assert len(listas) == len(da_lista)
        assert not desejos._de_antes(conn)
        assert not desejos._com_tipo(conn)
        depois = _tudo(conn)
        assert [linha[:-1] for linha in depois["desejos_desejos"]] == [(*linha[:2], *linha[3:-1]) for linha in antes["desejos_desejos"]]
        assert (depois["desejos_anotacoes"], depois["desejos_presentes"]) == (
            antes["desejos_anotacoes"], antes["desejos_presentes"])
        assert {d["id"]: (d["lista_id"], d["de_quem"]) for d in desejos.listar(conn, "c", CASA)} == {
            "d1": (da_lista["a"], "a"), "d2": (da_lista["b"], "b"), "d3": (da_lista[None], None),
            "d4": (da_lista["a"], "a"), "d5": (da_lista["z"], "z")}
        assert {d["id"]: d["presente"] for d in desejos.listar(conn, "b", CASA)}["d2"] is None   # b's again


# The wishes on the lists (df-q0f5n.2): a wish lives on one list, and its owner is the list's.

def test_o_desejo_mora_numa_lista_e_e_do_dono_dela(servidor, ids):
    livros = _criar_lista(servidor, dono=ids["beto"])
    r = servidor.post("/api/desejos", json={"titulo": "duna", "lista_id": livros["id"]}, auth=ANA)
    assert r.status_code == 201, r.text
    assert (r.json()["lista_id"], r.json()["de_quem"]) == (livros["id"], ids["beto"])
    outro = _criar(servidor, "tênis", ids["ana"])
    assert [d["id"] for d in _todos(servidor)] == [outro["id"], r.json()["id"]]
    assert servidor.get(f"/api/desejos?lista={livros['id']}", auth=BETO).json()["desejos"] == [r.json()]
    nenhuma = servidor.get("/api/desejos?lista=nao-existe", auth=ANA)
    assert (nenhuma.status_code, nenhuma.json()["detail"]) == (404, "lista não encontrada")


def test_mover_e_trocar_de_lista_e_o_dono_e_o_da_nova(servidor, ids):
    desejo = _criar(servidor, "tênis", ids["ana"], anotacoes=[LINK])
    filmes = _criar_lista(servidor, nome="filmes")
    r = servidor.patch(f"/api/desejos/{desejo['id']}", json={"lista_id": filmes["id"], "titulo": "tênis novo"}, auth=BETO)
    assert r.status_code == 200, r.text
    assert r.json() == desejo | {"lista_id": filmes["id"], "de_quem": None, "titulo": "tênis novo"}
    assert servidor.get(f"/api/desejos?lista={_desejos_de(servidor, ids['ana'])}", auth=ANA).json()["desejos"] == []


def test_a_coluna_de_quem_sai_do_banco(servidor, banco):
    _todos(servidor)
    with banco_do_app.aberto(banco) as conn:
        colunas = {coluna[1] for coluna in conn.execute("PRAGMA table_info(desejos_desejos)")}
    assert "lista_id" in colunas
    assert "de_quem" not in colunas


@pytest.mark.parametrize("metodo", ["PUT", "DELETE"])
def test_presente_so_em_lista_de_uma_pessoa(servidor, banco, metodo):
    lista = _criar_lista(servidor)
    desejo = servidor.post("/api/desejos", json={"titulo": "duna", "lista_id": lista["id"]}, auth=BETO).json()
    r = servidor.request(metodo, f"/api/desejos/{desejo['id']}/presente", auth=ANA)
    assert (r.status_code, r.json()["detail"]) == (422, "um item dos dois não tem presente-surpresa")
    assert _marcas(banco) == []


def test_a_marca_fica_ao_mover_entre_listas_do_dono_e_ele_segue_sem_ve_la(servidor, banco, ids):
    desejo = _criar(servidor, "tênis", ids["ana"])
    outra = _criar_lista(servidor, dono=ids["ana"])
    servidor.put(f"/api/desejos/{desejo['id']}/presente", auth=BETO)
    r = servidor.patch(f"/api/desejos/{desejo['id']}", json={"lista_id": outra["id"]}, auth=ANA)
    assert (r.status_code, r.json()["presente"]) == (200, None)
    assert _presente(servidor, desejo["id"], ANA) is None
    assert _presente(servidor, desejo["id"], BETO) == {"de": "beto", "meu": True, "dado": False}
    assert _marcas(banco) == [(desejo["id"], ids["beto"])]


@pytest.mark.parametrize("dono", ["beto", None])
def test_mover_para_lista_de_outro_dono_apaga_a_marca(servidor, banco, ids, dono):
    desejo = _criar(servidor, "tênis", ids["ana"])
    servidor.put(f"/api/desejos/{desejo['id']}/presente", auth=BETO)
    lista = _criar_lista(servidor, dono=dono and ids[dono])
    assert servidor.patch(f"/api/desejos/{desejo['id']}", json={"lista_id": lista["id"]}, auth=ANA).status_code == 200
    assert _marcas(banco) == []
    servidor.patch(f"/api/desejos/{desejo['id']}", json={"lista_id": _desejos_de(servidor, ids["ana"])}, auth=ANA)
    assert _presente(servidor, desejo["id"], BETO) is None


_PASSOS = st.lists(st.one_of(
    st.tuples(st.just("mover"), st.integers(0, 4)),
    st.tuples(st.just("esconder"), st.integers(0, 4), st.sampled_from(["b", "c", None])),
    st.tuples(st.just("marcar"), st.sampled_from("abc")),
    st.tuples(st.just("dar"), st.sampled_from("abc"), st.booleans())), max_size=12)


@settings(max_examples=60, deadline=None)
@given(passos=_PASSOS)
def test_a_marca_so_fica_em_lista_de_outra_pessoa_e_o_dono_nunca_a_ve(passos):
    """Whatever the moves, hidings and marks, in any order: a mark is only ever on a wish of a list of
    a person other than who marked it and not hidden from them, and the owner gets ``presente: None``."""
    with contextlib.closing(sqlite3.connect(":memory:")) as conn:
        listas = [lista["id"] for lista in desejos.listar_listas(conn, "c", CASA)]   # a, b, c and both
        listas.append(desejos.criar_lista(conn, LIVROS | {"dono": "a"}, "a", CASA)["id"])
        desejo = desejos.adicionar(conn, {"titulo": "tênis", "lista_id": listas[0]}, "a", CASA)["id"]
        for passo in passos:
            with contextlib.suppress(desejos.Invalido, desejos.DeOutraPessoa, desejos.Ausente):   # Ausente: marking a wish hidden from who marks
                if passo[0] == "mover":
                    desejos.editar(conn, desejo, {"lista_id": listas[passo[1]]}, "a", CASA)
                elif passo[0] == "esconder":
                    desejos.editar_lista(conn, listas[passo[1]], {"escondida_de": passo[2]}, "a", CASA)
                elif passo[0] == "dar":
                    desejos.dar(conn, desejo, passo[2], passo[1], CASA)
                else:
                    desejos.marcar(conn, desejo, passo[1], CASA)
            marcas = conn.execute("SELECT l.dono, l.escondida_de, p.quem FROM desejos_presentes p JOIN desejos_desejos d "
                                  "ON d.id = p.desejo_id JOIN desejos_listas l ON l.id = d.lista_id").fetchall()
            assert all(dono not in (None, quem) and escondida != quem for dono, escondida, quem in marcas)
            dono = desejos.listar(conn, "a", CASA)[0]["de_quem"]
            assert dono is None or desejos.listar(conn, dono, CASA)[0]["presente"] is None


# A list hidden from a person (df-q0f5n.3): to that person, it and its wishes do not exist.

_DOS_OUTROS = st.lists(st.one_of(
    st.tuples(st.just("criar"), st.sampled_from("bc"), st.sampled_from(["a", "b", "c", None]),
              st.sampled_from(["a", "b", "c", None])),
    st.tuples(st.just("esconder"), st.sampled_from("bc"), st.integers(0, 9), st.sampled_from(["a", "b", "c", None])),
    st.tuples(st.just("adicionar"), st.sampled_from("bc"), st.integers(0, 9)),
    st.tuples(st.just("mover"), st.sampled_from("bc"), st.integers(0, 9), st.integers(0, 9)),
    st.tuples(st.just("marcar"), st.sampled_from("abc"), st.integers(0, 9))), max_size=12)


def _o_que_da(chamada, id_):
    """The error <chamada> gives, with <id_> written as '?' (Ausente carries the id), or None."""
    try:
        chamada()
    except (desejos.Ausente, desejos.Invalido, desejos.DeOutraPessoa) as erro:
        return type(erro), str(erro).replace(id_, "?")
    return None


def _pedidos_de_a(conn, alvo, meu, op=None):
    """Every call of the rules by id that a can make, on <alvo>: a list, a wish and a note of that wish; <meu> is
    a wish a sees, for moving to the list. With <op>, as a's phone sends them."""
    lista, desejo, anotacao = alvo
    return [lambda: desejos.listar(conn, "a", CASA, lista),
            lambda: desejos.editar_lista(conn, lista, {"nome": "x"}, "a", CASA, op),
            lambda: desejos.editar_lista(conn, lista, {"escondida_de": None}, "a", CASA, op),
            lambda: desejos.apagar_lista(conn, lista, "a", CASA, op),
            lambda: desejos.adicionar(conn, {"titulo": "x", "lista_id": lista}, "a", CASA, op),
            lambda: desejos.editar(conn, meu, {"lista_id": lista}, "a", CASA, op),
            lambda: desejos.editar(conn, desejo, {"titulo": "x"}, "a", CASA, op),
            lambda: desejos.editar(conn, desejo, {"realizado": True}, "a", CASA, op),
            lambda: desejos.apagar(conn, desejo, "a", CASA, op),
            lambda: desejos.anotar(conn, desejo, "x", "a", CASA, op),
            lambda: desejos.desanotar(conn, desejo, anotacao, "a", CASA, op),
            lambda: desejos.marcar(conn, desejo, "a", CASA, op),
            lambda: desejos.desmarcar(conn, desejo, "a", CASA, op),
            lambda: desejos.dar(conn, desejo, True, "a", CASA, op),
            lambda: desejos.dar(conn, desejo, False, "a", CASA, op)]


def _passo_dos_outros(conn, passo, listas, itens):
    """One step of b or c (or a marking): create a list, hide it from someone or no one, add a wish to
    a list, move or mark one."""
    quem = passo[1]
    if passo[0] == "criar":
        lista = desejos.criar_lista(conn, LIVROS | {"dono": passo[2], "escondida_de": passo[3]}, quem, CASA)
        listas.append(lista["id"])
    elif passo[0] == "esconder":
        desejos.editar_lista(conn, listas[passo[2] % len(listas)], {"escondida_de": passo[3]}, quem, CASA)
    elif passo[0] == "adicionar":
        desejo = desejos.adicionar(conn, {"titulo": "duna", "lista_id": listas[passo[2] % len(listas)],
                                          "anotacoes": ["capa dura"]}, quem, CASA)
        itens.append((desejo["id"], desejo["anotacoes"][0]["id"]))
    elif itens and passo[0] == "mover":
        desejos.editar(conn, itens[passo[2] % len(itens)][0], {"lista_id": listas[passo[3] % len(listas)]}, quem, CASA)
    elif itens:
        desejos.marcar(conn, itens[passo[2] % len(itens)][0], quem, CASA)


@settings(max_examples=60, deadline=None)
@given(passos=_DOS_OUTROS)
def test_a_lista_escondida_de_a_nunca_chega_a_a(passos):
    """Whatever b and c do, in any order, from a list of b hidden from a with a wish on it: a never
    gets a list hidden from a nor a wish of one, every call by id on such a list or wish, as a screen with
    a network makes it and as a phone sends it later (with an op_id), gives a the error of an id that does not
    exist and changes nothing, and no wish keeps a mark of someone its list is hidden from (df-q0f5n.8)."""
    with contextlib.closing(sqlite3.connect(":memory:")) as conn:
        listas = [lista["id"] for lista in desejos.listar_listas(conn, "a", CASA)]
        meu = desejos.adicionar(conn, {"titulo": "tênis", "lista_id": listas[0]}, "a", CASA)["id"]   # on a's own list
        itens: list[tuple[str, str]] = []
        for passo in [("criar", "b", "b", "a", "desejos"), ("adicionar", "b", len(listas)), *passos]:
            with contextlib.suppress(desejos.Invalido, desejos.DeOutraPessoa, desejos.Ausente):
                _passo_dos_outros(conn, passo, listas, itens)
            escondidas = {id_ for (id_,) in conn.execute("SELECT id FROM desejos_listas WHERE escondida_de = 'a'")}
            assert all(lista["escondida_de"] != "a" for lista in desejos.listar_listas(conn, "a", CASA))
            assert {lista["id"] for lista in desejos.listar_listas(conn, "a", CASA)} == set(listas) - escondidas
            assert all(desejo["lista_id"] not in escondidas for desejo in desejos.listar(conn, "a", CASA))
            assert not conn.execute("SELECT 1 FROM desejos_presentes p JOIN desejos_desejos d ON d.id = p.desejo_id "
                                    "JOIN desejos_listas l ON l.id = d.lista_id WHERE l.escondida_de = p.quem").fetchall()
            for desejo, anotacao in itens:
                lista = conn.execute("SELECT lista_id FROM desejos_desejos WHERE id = ?", (desejo,)).fetchone()[0]
                for op in (None, OP) if lista in escondidas else ():
                    antes = _tudo(conn)
                    nenhum = _pedidos_de_a(conn, ("nao-existe", "nao-existe", "nao-existe"), meu, op)
                    pedidos = _pedidos_de_a(conn, (lista, desejo, anotacao), meu, op)
                    assert [_o_que_da(p, lista) for p in pedidos[:6]] == [_o_que_da(p, "nao-existe") for p in nenhum[:6]]
                    assert [_o_que_da(p, desejo) for p in pedidos[6:]] == [_o_que_da(p, "nao-existe") for p in nenhum[6:]]
                    assert _tudo(conn) == antes


def test_esconder_a_lista_apaga_a_marca_de_quem_fica_escondido_e_so_a_dele(banco):
    """b would lose the wish and could not undo the mark, while c kept seeing it (df-q0f5n.8): hiding
    the list from b deletes b's mark, c's stays, and b's does not come back with the list."""
    with banco_do_app.aberto(banco) as conn:
        da_a = _desejos_nas_regras(conn, "a")
        de_b, de_c = (desejos.adicionar(conn, {"titulo": titulo, "lista_id": da_a}, "a", CASA)["id"] for titulo in ("tênis", "livro"))
        desejos.marcar(conn, de_b, "b", CASA)
        desejos.marcar(conn, de_c, "c", CASA)
        desejos.editar_lista(conn, da_a, {"escondida_de": "b"}, "a", CASA)
        assert conn.execute("SELECT desejo_id, quem FROM desejos_presentes").fetchall() == [(de_c, "c")]
        desejos.editar_lista(conn, da_a, {"escondida_de": None}, "a", CASA)
        assert {d["id"]: d["presente"] for d in desejos.listar(conn, "c", CASA)} == {
            de_b: None, de_c: {"de": "caio", "meu": True, "dado": False}}


def test_mover_para_lista_escondida_de_quem_marcou_apaga_a_marca(servidor, banco, ids):
    """A move between lists of the owner keeps the mark, but not onto one hidden from who marked."""
    desejo = _criar(servidor, "tênis", ids["ana"])
    escondida = _criar_lista(servidor, dono=ids["ana"], escondida_de=ids["beto"])
    servidor.put(f"/api/desejos/{desejo['id']}/presente", auth=BETO)
    assert servidor.patch(f"/api/desejos/{desejo['id']}", json={"lista_id": escondida["id"]}, auth=ANA).status_code == 200
    assert _marcas(banco) == []
    servidor.patch(f"/api/desejos/listas/{escondida['id']}", json={"escondida_de": None}, auth=ANA)
    assert _presente(servidor, desejo["id"], BETO) is None


# Every route that takes an id, as (method, path, body): {lista}, {desejo} and {anotacao} are filled
# with a list hidden from ana, a wish on it and its note, or with ids that do not exist.
POR_ID = [("GET", "/api/desejos?lista={lista}", None),
          ("POST", "/api/desejos", {"titulo": "violão", "lista_id": "{lista}"}),
          ("PATCH", "/api/desejos/{meu}", {"lista_id": "{lista}"}),
          ("PATCH", "/api/desejos/listas/{lista}", {"nome": "filmes"}),
          ("PATCH", "/api/desejos/listas/{lista}", {"escondida_de": None}),
          ("DELETE", "/api/desejos/listas/{lista}", None),
          ("PATCH", "/api/desejos/{desejo}", {"titulo": "bicicleta nova"}),
          ("DELETE", "/api/desejos/{desejo}", None),
          ("POST", "/api/desejos/{desejo}/anotacoes", {"texto": LINK}),
          ("DELETE", "/api/desejos/{desejo}/anotacoes/{anotacao}", None),
          ("PUT", "/api/desejos/{desejo}/presente", None),
          ("DELETE", "/api/desejos/{desejo}/presente", None),
          ("PUT", "/api/desejos/{desejo}/presente/dado", None),
          ("DELETE", "/api/desejos/{desejo}/presente/dado", None)]


@pytest.mark.parametrize("pedido", POR_ID, ids=[f"{m} {c} {b}" for m, c, b in POR_ID])
def test_a_lista_escondida_e_o_mesmo_404_de_um_id_que_nao_existe_pelas_rotas(servidor, ids, pedido):
    """ana gets, status and bytes, what she gets for an id that does not exist, and nothing changes."""
    escondida = _criar_lista(servidor, auth=BETO, dono=ids["beto"], escondida_de=ids["ana"])
    desejo = servidor.post("/api/desejos", json={"titulo": "duna", "lista_id": escondida["id"], "anotacoes": [LINK]},
                           auth=BETO).json()
    meu = _criar(servidor, "tênis", ids["ana"])
    antes = (_listas(servidor, BETO), servidor.get("/api/desejos", auth=BETO).json())
    metodo, caminho, corpo = pedido

    def pedir(lista, desejo_id, anotacao):
        valores = {"lista": lista, "desejo": desejo_id, "anotacao": anotacao, "meu": meu["id"]}
        com_ids = corpo and {k: v.format(**valores) if isinstance(v, str) else v for k, v in corpo.items()}
        r = servidor.request(metodo, caminho.format(**valores), json=com_ids, auth=ANA)
        return r.status_code, r.content

    nenhum = pedir("nao-existe", "nao-existe", "nao-existe")
    assert nenhum[0] in (404, 422)
    assert pedir(escondida["id"], desejo["id"], desejo["anotacoes"][0]["id"]) == nenhum
    assert (_listas(servidor, BETO), servidor.get("/api/desejos", auth=BETO).json()) == antes


def _ids_que_a_rota_recebe(rota):
    """The names of what <rota> takes, in its path, its query and its body."""
    campos = [*rota.dependant.path_params, *rota.dependant.query_params]
    corpo = [modelo for param in rota.dependant.body_params   # a body that may not come is the model or None
             for modelo in typing.get_args(param.field_info.annotation) or [param.field_info.annotation]]
    return {campo.name for campo in campos} | {nome for modelo in corpo for nome in getattr(modelo, "model_fields", ())}


def test_a_comparacao_da_lista_escondida_cobre_todas_as_rotas_com_id():
    """A new route of the wishlist that takes the id of a list, a wish or a note, in its path, its
    query or its body, has to enter POR_ID."""
    com_id = {(metodo, rota.path.replace("{id_}", "{desejo}").replace("{anotacao_id}", "{anotacao}")
               .replace("{lista_id}", "{lista}"))
              for rota in rotas_dos_desejos.routes for metodo in rota.methods
              if _ids_que_a_rota_recebe(rota) & {"id_", "lista_id", "anotacao_id", "lista"}}
    assert com_id <= {(metodo, caminho.split("?")[0]) for metodo, caminho, _ in POR_ID}


# What a phone without a network sends later (df-4x4ht.10, docs/architecture-v2/mobile-client.md, "The queue"):
# a creation with the id the phone made, every other write with an op_id, each applied once; and what it sends
# again never tells a person what they do not see.

# Every write as ana's phone sends it, as (name, method, path, body): {op} is its op_id (of a creation, the id),
# {da_lista} a list of beto with the wish {desejo} and its note {anotacao} on it, {lista} an empty list of his.
ENVIOS = [("criar", "POST", "/api/desejos", {"titulo": "violão", "lista_id": "{da_lista}", "id": "{op}", "op_id": "{op}"}),
          ("editar", "PATCH", "/api/desejos/{desejo}", {"titulo": "bicicleta nova", "op_id": "{op}"}),
          ("apagar", "DELETE", "/api/desejos/{desejo}?op_id={op}", None),
          ("anotar", "POST", "/api/desejos/{desejo}/anotacoes", {"texto": LINK, "id": "{op}"}),
          ("desanotar", "DELETE", "/api/desejos/{desejo}/anotacoes/{anotacao}?op_id={op}", None),
          ("vou dar", "PUT", "/api/desejos/{desejo}/presente", {"op_id": "{op}"}),
          ("não vou dar", "DELETE", "/api/desejos/{desejo}/presente?op_id={op}", None),
          ("dei", "PUT", "/api/desejos/{desejo}/presente/dado", {"op_id": "{op}"}),
          ("não dei", "DELETE", "/api/desejos/{desejo}/presente/dado?op_id={op}", None),
          ("criar lista", "POST", "/api/desejos/listas", LIVROS | {"dono": "{beto}", "id": "{op}"}),
          ("editar lista", "PATCH", "/api/desejos/listas/{lista}", {"nome": "filmes", "op_id": "{op}"}),
          ("apagar lista", "DELETE", "/api/desejos/listas/{lista}?op_id={op}", None)]
NOMES_DOS_ENVIOS = [nome for nome, *_ in ENVIOS]
ENVIOS_POR_ID = [envio for envio in ENVIOS if envio[0] != "criar lista"]   # a new list names nothing that exists


def _de_beto(servidor, ids):
    """What ana changes from her phone without owning it: a list of beto with a wish and its note, and an
    empty list of his; by the names of ENVIOS."""
    lista = _criar_lista(servidor, auth=BETO, dono=ids["beto"])
    vazia = _criar_lista(servidor, auth=BETO, dono=ids["beto"], nome="séries")
    desejo = servidor.post("/api/desejos", json={"titulo": "duna", "lista_id": lista["id"], "anotacoes": ["capa dura"]},
                           auth=BETO).json()
    return {"da_lista": lista["id"], "lista": vazia["id"], "desejo": desejo["id"],
            "anotacao": desejo["anotacoes"][0]["id"], "beto": ids["beto"]}


def _enviar(servidor, envio, valores, op=OP, auth=ANA):
    """<envio> as the phone of <auth> sends it, with <op> as its op_id."""
    _, metodo, caminho, corpo = envio
    valores = valores | {"op": op}
    corpo = corpo and {k: v.format(**valores) if isinstance(v, str) else v for k, v in corpo.items()}
    return servidor.request(metodo, caminho.format(**valores), json=corpo, auth=auth)


def _salvo(banco):
    with banco_do_app.aberto(banco) as conn:
        return _tudo(conn)


def _operacoes(banco):
    """The changes kept as applied: who sent each and its op_id."""
    with banco_do_app.aberto(banco) as conn:
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'desejos_operacoes'").fetchone() is None:
            return []
        return conn.execute("SELECT pessoa, op_id FROM desejos_operacoes ORDER BY pessoa, op_id").fetchall()


def test_os_envios_cobrem_todas_as_escritas_dos_desejos():
    """A new write of the wishlist has to enter ENVIOS: the checks of what the phone sends are only as wide as it."""
    do_router = {(metodo, rota.path.replace("{id_}", "{desejo}").replace("{anotacao_id}", "{anotacao}")
                  .replace("{lista_id}", "{lista}"))
                 for rota in rotas_dos_desejos.routes for metodo in rota.methods if metodo != "GET"}
    assert do_router == {(metodo, caminho.split("?")[0]) for _, metodo, caminho, _ in ENVIOS}


def test_o_desejo_a_anotacao_e_a_lista_criados_com_o_id_do_celular_ficam_com_ele(servidor, ids):
    lista = servidor.post("/api/desejos/listas", json=LIVROS | {"id": ID}, auth=ANA)
    assert (lista.status_code, lista.json()["id"]) == (201, ID)
    desejo = servidor.post("/api/desejos", json={"titulo": "duna", "lista_id": ID, "id": OP}, auth=ANA)
    assert (desejo.status_code, desejo.json()["id"], desejo.json()["lista_id"]) == (201, OP, ID)
    anotado = servidor.post(f"/api/desejos/{OP}/anotacoes", json={"texto": "capa dura", "id": OUTRO_OP}, auth=ANA)
    assert (anotado.status_code, anotado.json()["anotacoes"]) == (201, [{"id": OUTRO_OP, "texto": "capa dura", "link": False}])
    assert servidor.delete(f"/api/desejos/{OP}/anotacoes/{OUTRO_OP}", auth=BETO).status_code == 204   # the id is the one everyone uses


def test_a_criacao_mandada_de_novo_responde_o_que_ja_existe_como_esta_agora(servidor, ids):
    lista = servidor.post("/api/desejos/listas", json=LIVROS | {"id": ID}, auth=ANA).json()
    servidor.patch(f"/api/desejos/listas/{ID}", json={"fixada": True}, auth=BETO)
    de_novo = servidor.post("/api/desejos/listas", json=LIVROS | {"id": ID}, auth=ANA)   # the answer was lost
    assert (de_novo.status_code, de_novo.json()) == (201, lista | {"fixada": True})
    assert [li["id"] for li in _listas(servidor)].count(ID) == 1
    desejo = {"titulo": "duna", "lista_id": ID, "anotacoes": ["capa dura"], "id": OP}
    assert servidor.post("/api/desejos", json=desejo, auth=ANA).status_code == 201
    servidor.patch(f"/api/desejos/{OP}", json={"prioridade": 3}, auth=BETO)
    de_novo = servidor.post("/api/desejos", json=desejo, auth=ANA)
    assert (de_novo.status_code, de_novo.json()["prioridade"], len(de_novo.json()["anotacoes"])) == (201, 3, 1)
    assert [d["id"] for d in _todos(servidor)] == [OP]


@pytest.mark.parametrize("criacao", [
    ("/api/desejos", {"titulo": "duna"}, {"titulo": "duna", "anotacoes": ["capa dura"]}, "já há outro item com esse id"),
    ("/api/desejos/{desejo}/anotacoes", {"texto": "capa dura"}, {"texto": "de bolso"}, "já há outra anotação com esse id"),
    ("/api/desejos/listas", LIVROS, LIVROS | {"nome": "filmes"}, "já há outra lista com esse id")],
    ids=["desejo", "anotação", "lista"])
def test_um_id_que_ja_tem_dono_e_409_e_nada_entra(servidor, banco, ids, criacao):
    caminho, primeiro, outro, aviso = criacao
    caminho = caminho.format(desejo=_criar(servidor)["id"])
    doutro = {"lista_id": _desejos_de(servidor, None)} if caminho == "/api/desejos" else {}
    assert servidor.post(caminho, json=primeiro | doutro | {"id": ID}, auth=ANA).status_code == 201
    antes = _salvo(banco)
    de_beto = servidor.post(caminho, json=outro | doutro | {"id": ID}, auth=BETO)   # another phone made the same id
    assert (de_beto.status_code, de_beto.json()["detail"]) == (409, aviso)
    de_ana = servidor.post(caminho, json=outro | doutro | {"id": ID}, auth=ANA)     # the same phone, with something else
    assert (de_ana.status_code, de_ana.json()["detail"]) == (409, "esse op_id já é de outra mudança")
    assert _salvo(banco) == antes


@pytest.mark.parametrize("ruim", ["x", "1" * 31, "A" * 32, "1" * 33, ""])
@pytest.mark.parametrize("envio", ENVIOS, ids=NOMES_DOS_ENVIOS)
def test_um_id_ou_op_id_fora_da_forma_e_422_e_nada_muda(servidor, banco, ids, envio, ruim):
    valores = _de_beto(servidor, ids)
    antes = _salvo(banco)
    r = _enviar(servidor, envio, valores, op=ruim)
    assert r.status_code == 422, r.text
    assert (_salvo(banco), _operacoes(banco)) == (antes, [])


@pytest.mark.parametrize(("caminho", "corpo"), [("/api/desejos", {"titulo": "duna", "lista_id": "{lista}"}),
                                                ("/api/desejos/{desejo}/anotacoes", {"texto": "capa dura"}),
                                                ("/api/desejos/listas", LIVROS)], ids=["desejo", "anotação", "lista"])
def test_a_criacao_que_a_fila_do_celular_manda_traz_o_id_tambem_como_op_id(servidor, banco, ids, caminho, corpo):
    """The queue sends the op_id with every change (ninho/telas/src/guarda/fila.ts): in a creation it is the id."""
    valores = _de_beto(servidor, ids)
    corpo = {k: v.format(**valores) if isinstance(v, str) else v for k, v in corpo.items()}
    antes = _salvo(banco)
    # An op_id that is not the id, or comes without one, would be saved under an id the phone does not know.
    for fora in ({"id": OP, "op_id": OUTRO_OP}, {"op_id": OP}):
        recusa = servidor.post(caminho.format(**valores), json=corpo | fora, auth=ANA)
        assert (recusa.status_code, recusa.json()["detail"]) == (422, "numa criação o op_id é o id")
    assert _salvo(banco) == antes
    assert servidor.post(caminho.format(**valores), json=corpo | {"id": ID, "op_id": ID}, auth=ANA).status_code == 201
    assert servidor.post(caminho.format(**valores), json=corpo | {"id": ID, "op_id": ID}, auth=ANA).status_code == 201
    assert _operacoes(banco) == [(ids["ana"], ID)]


@pytest.mark.parametrize("envio", ENVIOS, ids=NOMES_DOS_ENVIOS)
def test_a_mesma_mudanca_mandada_duas_vezes_e_aplicada_uma(servidor, banco, ids, envio):
    """The answer was lost and the phone sends the change again: the same answer, and nothing more is done."""
    valores = _de_beto(servidor, ids)
    primeira = _enviar(servidor, envio, valores)
    assert primeira.status_code in (200, 201, 204), primeira.text
    antes = _salvo(banco)
    de_novo = _enviar(servidor, envio, valores)
    assert (de_novo.status_code, de_novo.content) == (primeira.status_code, primeira.content)
    assert (_salvo(banco), _operacoes(banco)) == (antes, [(ids["ana"], OP)])


def test_a_mudanca_mandada_de_novo_nao_desfaz_o_que_veio_depois_dela(servidor, ids):
    """Applied again, each of these would undo what another change did since: the wish as it is now comes back."""
    valores = _de_beto(servidor, ids)
    desejo = f"/api/desejos/{valores['desejo']}"
    titulo, realizado, dei = ({"titulo": "duna, capa dura", "op_id": OP}, {"realizado": True, "op_id": OUTRO_OP}, {"op_id": ID})
    assert servidor.patch(desejo, json=titulo, auth=ANA).json()["titulo"] == "duna, capa dura"
    assert servidor.patch(desejo, json=realizado, auth=ANA).json()["realizado"] is True
    assert servidor.put(f"{desejo}/presente/dado", json=dei, auth=ANA).json()["presente"]["dado"] is True
    servidor.patch(desejo, json={"titulo": "duna, de bolso", "realizado": False}, auth=BETO)
    servidor.delete(f"{desejo}/presente", auth=ANA)
    agora = {"titulo": "duna, de bolso", "realizado": False, "presente": None}
    for de_novo in (servidor.patch(desejo, json=titulo, auth=ANA), servidor.patch(desejo, json=realizado, auth=ANA),
                    servidor.put(f"{desejo}/presente/dado", json=dei, auth=ANA)):
        assert (de_novo.status_code, {campo: de_novo.json()[campo] for campo in agora}) == (200, agora)


@pytest.mark.parametrize("como", ["apagado", "escondido"])
@pytest.mark.parametrize("envio", ENVIOS, ids=NOMES_DOS_ENVIOS)
def test_a_mudanca_mandada_de_novo_sobre_o_que_a_pessoa_nao_ve_mais_responde_204_e_nada(servidor, banco, ids, envio, como):
    """ana's phone sends a change again after beto deleted what it changed, or hid its list from her: 2xx with
    nothing, and the same answer (status and bytes) either way, so it never tells her which of the two happened."""
    valores = _de_beto(servidor, ids)
    assert _enviar(servidor, envio, valores).status_code in (200, 201, 204)
    if como == "apagado":
        for caminho in (f"/api/desejos/{valores['desejo']}", f"/api/desejos/{OP}",
                        f"/api/desejos/listas/{valores['lista']}", f"/api/desejos/listas/{OP}"):
            servidor.delete(caminho, auth=BETO)
    else:
        for lista in (valores["da_lista"], valores["lista"], OP):
            servidor.patch(f"/api/desejos/listas/{lista}", json={"escondida_de": ids["ana"]}, auth=BETO)
    antes = _salvo(banco)
    de_novo = _enviar(servidor, envio, valores)
    assert (de_novo.status_code, de_novo.content) == (204, b"")
    assert _salvo(banco) == antes


@pytest.mark.parametrize("envio", ENVIOS_POR_ID, ids=[nome for nome, *_ in ENVIOS_POR_ID])
def test_a_mudanca_do_celular_sobre_o_que_esta_escondido_e_a_de_um_id_que_nao_existe(servidor, banco, ids, envio):
    """A change the phone sends for the first time on a list hidden from ana, or a wish or a note of one: status
    and bytes, what she gets for ids that do not exist; nothing changes and nothing is kept as applied."""
    valores = _de_beto(servidor, ids)
    for lista in (valores["da_lista"], valores["lista"]):
        assert servidor.patch(f"/api/desejos/listas/{lista}", json={"escondida_de": ids["ana"]}, auth=BETO).status_code == 200
    antes = _salvo(banco)
    nenhum = _enviar(servidor, envio, valores | dict.fromkeys(("da_lista", "lista", "desejo", "anotacao"), "nao-existe"))
    escondido = _enviar(servidor, envio, valores)
    assert nenhum.status_code in (404, 422)
    assert (escondido.status_code, escondido.content) == (nenhum.status_code, nenhum.content)
    assert (_salvo(banco), _operacoes(banco)) == (antes, [])


def test_criar_numa_lista_escondida_com_um_id_que_ja_existe_e_o_422_da_lista_que_nao_existe(servidor, banco, ids):
    """The list is looked at before the id: a creation the phone sends again after the 30 days, on a list hidden
    since, does not say that the wish is still there."""
    valores = _de_beto(servidor, ids)
    servidor.patch(f"/api/desejos/listas/{valores['da_lista']}", json={"escondida_de": ids["ana"]}, auth=BETO)
    antes = _salvo(banco)
    criar = {"titulo": "duna", "id": valores["desejo"].rjust(32, "0")}
    assert criar["id"] == valores["desejo"]   # an id as the phone makes them
    nenhuma = servidor.post("/api/desejos", json=criar | {"lista_id": "nao-existe"}, auth=ANA)
    escondida = servidor.post("/api/desejos", json=criar | {"lista_id": valores["da_lista"]}, auth=ANA)
    assert (escondida.status_code, escondida.content) == (nenhuma.status_code, nenhuma.content) == (422, nenhuma.content)
    assert (_salvo(banco), _operacoes(banco)) == (antes, [])


def test_sem_op_id_a_mudanca_cujo_desejo_some_antes_da_resposta_segue_ausente(banco, monkeypatch):
    """Between the change and the read of its answer another person deletes the wish: the screen with a network
    gets the 404 it always got; the phone, whose change is in, gets nothing to show."""
    with banco_do_app.aberto(banco) as conn:
        desejo = desejos.adicionar(conn, {"titulo": "tênis", "lista_id": _desejos_nas_regras(conn, "a")}, "a", CASA)["id"]

        def sumiu(*_):
            raise desejos.Ausente(desejo)

        monkeypatch.setattr(desejos, "_um", sumiu)
        with pytest.raises(desejos.Ausente):
            desejos.editar(conn, desejo, {"titulo": "tênis novo"}, "a", CASA)
        assert desejos.editar(conn, desejo, {"titulo": "tênis azul"}, "a", CASA, OP) is None


def test_mudar_pelo_celular_um_desejo_apagado_e_404(servidor, banco, ids):
    """Deleted on the server stays deleted: the later change is refused and the person sees it; the deletion of
    what is gone is 404 too, which the phone counts as done."""
    valores = _de_beto(servidor, ids)
    assert servidor.delete(f"/api/desejos/{valores['desejo']}", auth=BETO).status_code == 204
    antes = _salvo(banco)
    for envio in ENVIOS[1:9]:   # every change of the wish
        assert _enviar(servidor, envio, valores).status_code == 404, envio[0]
    assert (_salvo(banco), _operacoes(banco)) == (antes, [])


def test_duas_pessoas_mudando_campos_diferentes_ficam_as_duas_e_no_mesmo_campo_vale_a_ultima(servidor, ids):
    desejo = f"/api/desejos/{_criar(servidor, 'duna')['id']}"
    servidor.patch(desejo, json={"titulo": "duna, capa dura", "op_id": OP}, auth=ANA)
    servidor.patch(desejo, json={"prioridade": 3, "op_id": OP}, auth=BETO)   # the op_id is of each person
    assert [(d["titulo"], d["prioridade"]) for d in _todos(servidor)] == [("duna, capa dura", 3)]
    servidor.patch(desejo, json={"titulo": "duna, de bolso", "op_id": OUTRO_OP}, auth=BETO)
    servidor.patch(desejo, json={"titulo": "duna, ilustrado", "op_id": OUTRO_OP}, auth=ANA)
    assert [(d["titulo"], d["prioridade"]) for d in _todos(servidor)] == [("duna, ilustrado", 3)]


def test_o_op_id_de_tirar_uma_anotacao_nao_tira_outra_do_mesmo_desejo(servidor):
    desejo = _criar(servidor, anotacoes=["capa dura", "de bolso"])
    primeira, segunda = (f"/api/desejos/{desejo['id']}/anotacoes/{anotacao['id']}" for anotacao in desejo["anotacoes"])
    assert servidor.delete(primeira, params={"op_id": OP}, auth=ANA).status_code == 204
    assert servidor.delete(segunda, params={"op_id": OP}, auth=ANA).status_code == 409
    assert [anotacao["texto"] for anotacao in _todos(servidor)[0]["anotacoes"]] == ["de bolso"]


@pytest.mark.parametrize("envio", ENVIOS, ids=NOMES_DOS_ENVIOS)
def test_o_mesmo_op_id_noutra_mudanca_ou_noutro_alvo_e_409_e_nada_muda(servidor, banco, ids, envio):
    """What a change asks and what it changes are part of it: its op_id does not pass for any other change, nor
    for the same change to another wish, note or list."""
    valores, outros = _de_beto(servidor, ids), _de_beto(servidor, ids)
    assert _enviar(servidor, envio, valores).status_code in (200, 201, 204)
    antes = _salvo(banco)
    noutro_alvo = [(envio, outros)] if envio in ENVIOS_POR_ID else []
    for outra, alvo in [*[(e, valores) for e in ENVIOS if e != envio], *noutro_alvo]:
        r = _enviar(servidor, outra, alvo)
        assert (r.status_code, r.json()["detail"], outra[0]) == (409, "esse op_id já é de outra mudança", outra[0])
    assert (_salvo(banco), _operacoes(banco)) == (antes, [(ids["ana"], OP)])
