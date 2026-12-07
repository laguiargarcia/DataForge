"""The wishlist (df-8x0m.23.22.1): its routes under /api/desejos, behind the login, saving the wishes
and their notes in the app database named by NINHO_BANCO; and GET /api/pessoas, the people of the
house a wish can be of. Wishes and people are invented; the addresses are of the reserved .invalid
domain."""
import contextlib
import itertools
import sqlite3
import threading
import uuid

import pytest

from ninho.desejos import desejos
from ninho.desejos.rotas import rotas as rotas_dos_desejos
from ninho.servidor import banco as banco_do_app
from ninho.servidor import pessoas
from tests.ninho.conftest import ANA, BETO, MODULOS, Cliente

LINK = "https://exemplo.invalid/bicicleta"
# Every route, as (method, path, body, the route's own success code); {desejo} and {anotacao} are
# filled with a wish and a note that exist.
ROTAS = [("GET", "/api/desejos", None, 200),
         ("POST", "/api/desejos", {"titulo": "bicicleta", "de_quem": None}, 201),
         ("PATCH", "/api/desejos/{desejo}", {"titulo": "bicicleta nova"}, 200),
         ("DELETE", "/api/desejos/{desejo}", None, 204),
         ("POST", "/api/desejos/{desejo}/anotacoes", {"texto": LINK}, 201),
         ("DELETE", "/api/desejos/{desejo}/anotacoes/{anotacao}", None, 204),
         ("PUT", "/api/desejos/{desejo}/presente", None, 200),
         ("DELETE", "/api/desejos/{desejo}/presente", None, 204)]
IDS = [f"{metodo} {caminho}" for metodo, caminho, *_ in ROTAS]
CASA = desejos.Casa({"a": "ana", "b": "beto", "c": "caio"}, {"a", "b", "c"})   # for the rules called without the routes: ids are fixed


@pytest.fixture
def servidor(banco):
    """The server on an app database of its own, with ana and beto both on the wishlist."""
    return Cliente()


@pytest.fixture
def ids(banco):
    """The id of each person, by name."""
    with banco_do_app.aberto(banco) as conn:
        return {pessoa["nome"]: pessoa["id"] for pessoa in pessoas.listar(conn)}


def _criar(servidor, titulo="bicicleta", de_quem=None, anotacoes=None, auth=ANA):
    corpo = {"titulo": titulo, "de_quem": de_quem} | ({"anotacoes": anotacoes} if anotacoes is not None else {})
    r = servidor.post("/api/desejos", json=corpo, auth=auth)
    assert r.status_code == 201, r.text
    return r.json()


def _todos(servidor):
    r = servidor.get("/api/desejos", auth=ANA)
    assert r.status_code == 200, r.text
    return r.json()["desejos"]


def _pedir(servidor, banco, rota, auth):
    """<rota> asked by <auth>, on a wish of the other person (so the gift routes answer their success)."""
    metodo, caminho, corpo, _ = rota
    if "{" in caminho:
        with banco_do_app.aberto(banco) as conn:
            casa = {pessoa["id"]: pessoa["nome"] for pessoa in pessoas.listar(conn)}
            dono = next(id_ for id_, nome in casa.items() if nome == ("ana" if auth == BETO else "beto"))
            desejo = desejos.adicionar(conn, {"titulo": "livro", "de_quem": dono, "anotacoes": ["capa dura"]},
                                       dono, desejos.Casa(casa, set(casa)))
        caminho = caminho.format(desejo=desejo["id"], anotacao=desejo["anotacoes"][0]["id"])
    return servidor.request(metodo, caminho, json=corpo, auth=auth)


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
@pytest.mark.parametrize("auth", [None, ("ana", "senha-errada")])
def test_cada_rota_da_401_sem_login(servidor, banco, rota, auth):
    r = _pedir(servidor, banco, rota, auth)
    assert r.status_code == 401
    assert "www-authenticate" not in r.headers   # nothing that makes a browser show its own box


@pytest.mark.parametrize("rota", ROTAS, ids=IDS)
def test_sem_ninho_banco_e_503(servidor, monkeypatch, rota):
    metodo, caminho, corpo, _ = rota
    monkeypatch.delenv("NINHO_BANCO")
    assert servidor.request(metodo, caminho.format(desejo="x", anotacao="y"), json=corpo, auth=ANA).status_code == 503


def test_lista_vazia(servidor):
    assert _todos(servidor) == []


def test_criar_de_cada_pessoa_e_dos_dois(servidor, ids):
    da_ana = _criar(servidor, "tênis", ids["ana"])
    do_beto = _criar(servidor, "violão", ids["beto"], auth=BETO)
    dos_dois = _criar(servidor, "viagem", None)
    assert (da_ana["de_quem"], do_beto["de_quem"], dos_dois["de_quem"]) == (ids["ana"], ids["beto"], None)
    assert (da_ana["adicionado_por"], do_beto["adicionado_por"]) == ("ana", "beto")
    assert dos_dois == {"id": dos_dois["id"], "titulo": "viagem", "de_quem": None, "adicionado_por": "ana",
                        "realizado": False, "realizado_em": None, "criado_em": dos_dois["criado_em"], "anotacoes": [],
                        "presente": None}
    assert dos_dois["criado_em"].endswith("+00:00")
    assert len(dos_dois["id"]) == 32


def test_de_quem_texto_vazio_e_dos_dois(servidor):
    assert _criar(servidor, de_quem="  ")["de_quem"] is None


@pytest.mark.parametrize("de_quem", ["ninguem", "ana", 7])
def test_de_quem_desconhecido_e_422(servidor, de_quem):
    """The name is not the id; an id of nobody of the house is refused, and nothing is saved."""
    r = servidor.post("/api/desejos", json={"titulo": "bicicleta", "de_quem": de_quem}, auth=ANA)
    assert r.status_code == 422
    assert _todos(servidor) == []


def test_de_quem_e_obrigatorio(servidor):
    assert servidor.post("/api/desejos", json={"titulo": "bicicleta"}, auth=ANA).status_code == 422


@pytest.mark.parametrize("titulo", ["", "   ", "x" * (desejos.LIMITE_TITULO + 1), "linha\nquebrada", "com\ttab"])
def test_titulo_vazio_longo_ou_com_controle_e_422(servidor, titulo):
    r = servidor.post("/api/desejos", json={"titulo": titulo, "de_quem": None}, auth=ANA)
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
    assert servidor.post("/api/desejos", json={"titulo": "t", "de_quem": None, "anotacoes": [texto]},
                         auth=ANA).status_code == 422
    assert [d["id"] for d in _todos(servidor)] == [desejo["id"]]
    assert _todos(servidor)[0]["anotacoes"] == []


def test_anotacao_no_limite_entra(servidor):
    assert _criar(servidor, anotacoes=["x" * desejos.LIMITE_ANOTACAO])["anotacoes"][0]["texto"] == "x" * desejos.LIMITE_ANOTACAO


def test_no_maximo_cinquenta_anotacoes(servidor):
    cheio = [f"nota {i}" for i in range(desejos.LIMITE_ANOTACOES)]
    assert servidor.post("/api/desejos", json={"titulo": "t", "de_quem": None, "anotacoes": [*cheio, "uma a mais"]},
                         auth=ANA).status_code == 422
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


def test_mover_de_parte_e_renomear(servidor, ids):
    desejo = _criar(servidor, "tênis", ids["ana"], anotacoes=[LINK])
    r = servidor.patch(f"/api/desejos/{desejo['id']}", json={"de_quem": ids["beto"]}, auth=ANA)
    assert r.json() == desejo | {"de_quem": ids["beto"]}
    r = servidor.patch(f"/api/desejos/{desejo['id']}", json={"de_quem": None, "titulo": " tênis de corrida "}, auth=ANA)
    assert r.json() == desejo | {"de_quem": None, "titulo": "tênis de corrida"}
    assert servidor.patch(f"/api/desejos/{desejo['id']}", json={}, auth=ANA).json() == r.json()


@pytest.mark.parametrize("corpo", [{"de_quem": "ninguem"}, {"titulo": ""}, {"titulo": None}, {"realizado": None},
                                   {"titulo": "x" * (desejos.LIMITE_TITULO + 1)}, {"realizado": "talvez"}])
def test_edicao_invalida_e_422_e_nao_muda_nada(servidor, ids, corpo):
    desejo = _criar(servidor, "tênis", ids["ana"])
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
        "desejos_desejos", "desejos_anotacoes", "desejos_presentes"}
    assert _todos(Cliente()) == [desejo]


def test_pessoas_diz_id_e_nome_e_nunca_o_hash(servidor, banco, ids):
    for auth in (ANA, BETO):
        r = servidor.get("/api/pessoas", auth=auth)
        assert r.status_code == 200
        assert r.json() == {"pessoas": [{"id": ids["ana"], "nome": "ana"}, {"id": ids["beto"], "nome": "beto"}]}
    with banco_do_app.aberto(banco) as conn:
        hashes = [pessoas.achar(conn, nome)[1] for nome in ("ana", "beto")]
    assert all(h not in r.text for h in hashes)
    assert "scrypt" not in r.text


def test_pessoas_responde_a_quem_nao_tem_modulo_nenhum(servidor, banco):
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_modulos(conn, "beto", [])
    assert servidor.get("/api/pessoas", auth=BETO).status_code == 200


@pytest.mark.parametrize("auth", [None, ("ana", "senha-errada"), ("ninguem", ANA[1])])
def test_pessoas_sem_login_e_401(servidor, auth):
    r = servidor.get("/api/pessoas", auth=auth)
    assert r.status_code == 401
    assert "www-authenticate" not in r.headers   # nothing that makes a browser show its own box


def test_eu_diz_o_id(servidor, ids):
    assert servidor.get("/api/eu", auth=BETO).json() == {"id": ids["beto"], "nome": "beto", "modulos": ["lista", "desejos"], "admin": False}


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
    assert servidor.post("/api/desejos", json={"titulo": f"a{controle}b", "de_quem": None}, auth=ANA).status_code == 422
    desejo = _criar(servidor)
    assert servidor.post(f"/api/desejos/{desejo['id']}/anotacoes", json={"texto": f"a{controle}b"},
                         auth=ANA).status_code == 422


@pytest.mark.parametrize(("metodo", "caminho", "corpo"), [
    ("PATCH", "/api/desejos/{desejo}", {"realizdo": True}),
    ("POST", "/api/desejos", {"titulo": "t", "de_quem": None, "anotacao": ["x"]}),
    ("POST", "/api/desejos/{desejo}/anotacoes", {"texto": "x", "link": True})])
def test_campo_desconhecido_no_corpo_e_422(servidor, metodo, caminho, corpo):
    desejo = _criar(servidor)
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
        with pytest.raises(desejos.Invalido, match="anotacoes"):
            desejos.adicionar(conn, {"titulo": "t", "de_quem": None, "anotacoes": "um texto só"}, "a", CASA)
        desejo = desejos.adicionar(conn, {"titulo": "t", "de_quem": None}, "a", CASA)
        with pytest.raises(desejos.Invalido, match="campo desconhecido: realizdo"):
            desejos.editar(conn, desejo["id"], {"realizdo": True}, "a", CASA)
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
    assert r.json() == desejo | {"presente": {"de": "beto", "meu": True}}
    assert _presente(servidor, desejo["id"], BETO) == {"de": "beto", "meu": True}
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


@pytest.mark.parametrize("metodo", ["PUT", "DELETE"])
def test_o_dono_nao_marca_nem_desmarca_e_a_marca_fica(servidor, banco, ids, metodo):
    desejo = _criar(servidor, "tênis", ids["ana"])
    servidor.put(f"/api/desejos/{desejo['id']}/presente", auth=BETO)
    r = servidor.request(metodo, f"/api/desejos/{desejo['id']}/presente", auth=ANA)
    assert r.status_code == 422
    assert r.json() == {"detail": "o desejo é seu: o presente-surpresa é de quem vai dar"}
    assert _presente(servidor, desejo["id"], BETO) == {"de": "beto", "meu": True}


@pytest.mark.parametrize("auth", [ANA, BETO], ids=["ana", "beto"])
@pytest.mark.parametrize("metodo", ["PUT", "DELETE"])
def test_desejo_dos_dois_nao_tem_presente(servidor, banco, auth, metodo):
    desejo = _criar(servidor, "viagem", None)
    r = servidor.request(metodo, f"/api/desejos/{desejo['id']}/presente", auth=auth)
    assert r.status_code == 422
    assert r.json() == {"detail": "um desejo dos dois não tem presente-surpresa"}
    assert _marcas(banco) == []


@pytest.mark.parametrize("para", [None, "beto"], ids=["dos dois", "do beto"])
def test_mover_de_parte_apaga_a_marca(servidor, banco, ids, para):
    """The one who would give it may become the owner: the secret does not cross the move."""
    desejo = _criar(servidor, "tênis", ids["ana"])
    servidor.put(f"/api/desejos/{desejo['id']}/presente", auth=BETO)
    r = servidor.patch(f"/api/desejos/{desejo['id']}", json={"de_quem": para and ids[para]}, auth=ANA)
    assert r.status_code == 200
    assert _marcas(banco) == []
    servidor.patch(f"/api/desejos/{desejo['id']}", json={"de_quem": ids["ana"]}, auth=ANA)
    assert _presente(servidor, desejo["id"], BETO) is None


def test_editar_sem_mudar_de_dono_nem_realizar_mexe_na_marca(servidor, banco, ids):
    desejo = _criar(servidor, "tênis", ids["ana"])
    servidor.put(f"/api/desejos/{desejo['id']}/presente", auth=BETO)
    for corpo in ({"de_quem": ids["ana"]}, {"titulo": "tênis novo"}, {"realizado": True}, {"realizado": False}):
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
        desejo = desejos.adicionar(conn, {"titulo": "tênis", "de_quem": "a"}, "a", CASA)
        assert desejos.marcar(conn, desejo["id"], "b", CASA)["presente"] == {"de": "beto", "meu": True}
        assert desejos.listar(conn, "c", CASA)[0]["presente"] == {"de": "beto", "meu": False}
        with pytest.raises(desejos.DeOutraPessoa, match="outra pessoa já vai dar"):
            desejos.marcar(conn, desejo["id"], "c", CASA)
        with pytest.raises(desejos.DeOutraPessoa, match="só quem marcou desmarca"):
            desejos.desmarcar(conn, desejo["id"], "c", CASA)
        assert desejos.listar(conn, "b", CASA)[0]["presente"] == {"de": "beto", "meu": True}
        assert desejos.listar(conn, "a", CASA)[0]["presente"] is None
        desejos.desmarcar(conn, desejo["id"], "b", CASA)
        assert desejos.marcar(conn, desejo["id"], "c", CASA)["presente"] == {"de": "caio", "meu": True}


HORA = "2026-01-02T03:04:05+00:00"
# What ana, the owner, can ask about her own wish: (method, path, body). {desejo}, {anotacao}, {ana}
# and {beto} are filled in.
DO_DONO = [("GET", "/api/desejos", None),
           ("POST", "/api/desejos", {"titulo": "violão", "de_quem": "{ana}"}),
           ("PATCH", "/api/desejos/{desejo}", {"titulo": "tênis novo"}),
           ("PATCH", "/api/desejos/{desejo}", {"realizado": True}),
           ("PATCH", "/api/desejos/{desejo}", {"de_quem": "{ana}"}),
           ("PATCH", "/api/desejos/{desejo}", {"de_quem": "{beto}"}),
           ("PATCH", "/api/desejos/{desejo}", {"de_quem": None}),
           ("PATCH", "/api/desejos/{desejo}", {"titulo": ""}),
           ("DELETE", "/api/desejos/{desejo}", None),
           ("POST", "/api/desejos/{desejo}/anotacoes", {"texto": LINK}),
           ("DELETE", "/api/desejos/{desejo}/anotacoes/{anotacao}", None),
           ("PUT", "/api/desejos/{desejo}/presente", None),
           ("DELETE", "/api/desejos/{desejo}/presente", None),
           ("PATCH", "/api/desejos/{desejo}", {"realizado": False}),
           ("PATCH", "/api/desejos/{desejo}", {"de_quem": "{beto}", "titulo": "tênis novo"}),
           ("PATCH", "/api/desejos/{desejo}", {"de_quem": "ninguém"}),
           ("POST", "/api/desejos/{desejo}/anotacoes", {"texto": ""}),
           ("DELETE", "/api/desejos/{desejo}/anotacoes/nenhuma", None)]
IDS_DO_DONO = [f"{metodo} {caminho} {corpo}" for metodo, caminho, corpo in DO_DONO]


def _o_que_a_ana_recebe(tmp_path, monkeypatch, pedido, marcado):
    """ana's answer to <pedido> about her wish, and then her list, on a house of its own built the
    same way every time (fixed ids and times), with beto's "vou dar" on that wish or without it."""
    contador = itertools.count(1)
    monkeypatch.setattr(uuid, "uuid4", lambda: uuid.UUID(int=next(contador)))
    monkeypatch.setattr(desejos, "_agora", lambda: HORA)
    arquivo = tmp_path / ("marcado" if marcado else "sem-marca") / "ninho.db"
    arquivo.parent.mkdir()
    with banco_do_app.aberto(arquivo) as conn:
        for nome, senha in (ANA, BETO):
            pessoas.criar(conn, nome, senha, MODULOS[nome])
        ids = {pessoa["nome"]: pessoa["id"] for pessoa in pessoas.listar(conn)}
    monkeypatch.setenv("NINHO_BANCO", str(arquivo))
    servidor = Cliente()
    desejo = _criar(servidor, "tênis", ids["ana"], anotacoes=["capa dura"])
    _criar(servidor, "livro", ids["ana"])   # an unmarked wish beside it, so the order is compared too
    if marcado:
        assert servidor.put(f"/api/desejos/{desejo['id']}/presente", auth=BETO).status_code == 200
        assert _presente(servidor, desejo["id"], BETO) == {"de": "beto", "meu": True}   # the mark is there
    metodo, caminho, corpo = pedido
    if corpo is not None:
        corpo = {k: v.format(**ids) if isinstance(v, str) else v for k, v in corpo.items()}
    r = servidor.request(metodo, caminho.format(desejo=desejo["id"], anotacao=desejo["anotacoes"][0]["id"]),
                         json=corpo, auth=ANA)
    lista = servidor.get("/api/desejos", auth=ANA)
    return (r.status_code, r.headers.get("content-type"), r.content), (lista.status_code, lista.content)


@pytest.mark.parametrize("pedido", DO_DONO, ids=IDS_DO_DONO)
def test_o_dono_recebe_o_mesmo_com_a_marca_e_sem_ela(tmp_path, monkeypatch, pedido):
    """The secret, as a comparison: every answer ana gets about her own wish, status and bytes, and
    her list after it, are the same whether beto marked it or not."""
    sem = _o_que_a_ana_recebe(tmp_path, monkeypatch, pedido, marcado=False)
    com = _o_que_a_ana_recebe(tmp_path, monkeypatch, pedido, marcado=True)
    assert com == sem


def test_a_comparacao_do_dono_cobre_todas_as_rotas_dos_desejos():
    """A new route of the wishlist has to enter DO_DONO: the comparison is only as wide as the list."""
    do_router = {(metodo, rota.path.replace("{id_}", "{desejo}").replace("{anotacao_id}", "{anotacao}"))
                 for rota in rotas_dos_desejos.routes for metodo in rota.methods}
    assert do_router <= {(metodo, caminho) for metodo, caminho, _ in DO_DONO}


def test_a_marca_de_outra_pessoa_e_409_pelas_rotas(servidor, banco, ids):
    """Three people on the wishlist: caio cannot take over beto's mark nor undo it, and still sees it."""
    caio = ("caio", "senha-falsa-do-caio")
    with banco_do_app.aberto(banco) as conn:
        pessoas.criar(conn, *caio, ("desejos",))
    desejo = _criar(servidor, "tênis", ids["ana"])
    assert servidor.put(f"/api/desejos/{desejo['id']}/presente", auth=BETO).status_code == 200
    for metodo, mensagem in (("PUT", "outra pessoa já vai dar este desejo"), ("DELETE", "só quem marcou desmarca")):
        r = servidor.request(metodo, f"/api/desejos/{desejo['id']}/presente", auth=caio)
        assert (r.status_code, r.json()["detail"]) == (409, mensagem)
    assert _presente(servidor, desejo["id"], caio) == {"de": "beto", "meu": False}
    assert _marcas(banco) == [(desejo["id"], ids["beto"])]


def test_a_marca_de_quem_perdeu_o_modulo_deixa_de_valer(servidor, banco, ids):
    """Beto marks and then loses the module (df-8x0m.23.23.6): caio no longer sees the mark, undoing
    it is no change, and caio marks over it."""
    caio = ("caio", "senha-falsa-do-caio")
    with banco_do_app.aberto(banco) as conn:
        pessoas.criar(conn, *caio, ("desejos",))
    desejo = _criar(servidor, "tênis", ids["ana"])
    assert servidor.put(f"/api/desejos/{desejo['id']}/presente", auth=BETO).status_code == 200
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_modulos(conn, "beto", ["lista"])
        ids["caio"] = pessoas.listar(conn)[-1]["id"]
    assert _presente(servidor, desejo["id"], caio) is None
    assert servidor.delete(f"/api/desejos/{desejo['id']}/presente", auth=caio).status_code == 204
    assert _marcas(banco) == [(desejo["id"], ids["beto"])]
    r = servidor.put(f"/api/desejos/{desejo['id']}/presente", auth=caio)
    assert (r.status_code, r.json()["presente"]) == (200, {"de": "caio", "meu": True})
    assert _marcas(banco) == [(desejo["id"], ids["caio"])]


def test_a_marca_volta_a_valer_com_o_modulo_de_volta(servidor, banco, ids):
    """Nobody marked over it while beto was out: with the module back, the mark is his again."""
    desejo = _criar(servidor, "tênis", ids["ana"])
    assert servidor.put(f"/api/desejos/{desejo['id']}/presente", auth=BETO).status_code == 200
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_modulos(conn, "beto", ["lista"])
        pessoas.definir_modulos(conn, "beto", ["lista", "desejos"])
    assert _presente(servidor, desejo["id"], BETO) == {"de": "beto", "meu": True}


def test_o_desejo_e_a_marca_saem_numa_leitura_so(banco):
    """No statement reads the marks apart from the wishes: between two reads the wish could change
    owner and be marked, and the new owner would see the mark (df-8x0m.23.23.3)."""
    with banco_do_app.aberto(banco) as conn:
        desejo = desejos.adicionar(conn, {"titulo": "tênis", "de_quem": "a"}, "a", CASA)
        desejos.marcar(conn, desejo["id"], "b", CASA)
        comandos: list[str] = []
        conn.set_trace_callback(comandos.append)
        assert desejos.listar(conn, "b", CASA)[0]["presente"] == {"de": "beto", "meu": True}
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
        desejo = desejos.adicionar(conn, {"titulo": "t", "de_quem": None, "anotacoes": quase}, "a", CASA)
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
