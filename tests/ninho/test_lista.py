"""The shopping lists (df-8x0m.23.20.1, df-jck71.1): their routes under /api/lista, behind the login,
saving in the app database named by NINHO_BANCO. Items and people are invented."""
import contextlib
import itertools
import re
import sqlite3
import threading
from pathlib import Path
from unittest import mock

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ninho.lista import itens
from ninho.servidor import banco as banco_do_app
from ninho.servidor import campos
from ninho.servidor import pessoas
from tests.ninho.conftest import AUTH, BETO, Cliente

ROTAS = [("get", "/api/lista/itens", None), ("post", "/api/lista/itens", {"texto": "pão"}),
         ("patch", "/api/lista/itens/x", {"comprado": True}), ("delete", "/api/lista/itens/x", None),
         ("post", "/api/lista/limpar-comprados", None), ("post", "/api/lista/desfazer-limpeza", {"ids": []}),
         ("get", "/api/lista/historico", None), ("get", "/api/lista/carimbo", None), ("get", "/api/lista/listas", None),
         ("post", "/api/lista/listas", {"nome": "Farmácia", "icone": "💊", "cor": "#f2c6c2"}),
         ("patch", "/api/lista/listas/x", {"nome": "y"}), ("delete", "/api/lista/listas/x", None)]
HORA = "2026-01-01T00:00:00+00:00"


@pytest.fixture
def lista(banco):
    """The server on an app database of its own, with ana and beto in it."""
    return Cliente()


def _adicionar(lista, texto, auth=AUTH):
    r = lista.post("/api/lista/itens", json={"texto": texto}, auth=auth)
    assert r.status_code == 201, r.text
    return r.json()


def _textos(lista):
    return [(i["texto"], i["comprado"]) for i in lista.get("/api/lista/itens", auth=AUTH).json()["itens"]]


@pytest.mark.parametrize(("metodo", "caminho", "corpo"), ROTAS)
def test_toda_rota_pede_a_senha(lista, metodo, caminho, corpo):
    r = lista.request(metodo, caminho, json=corpo)
    assert r.status_code == 401
    assert "www-authenticate" not in r.headers   # nothing that makes a browser show its own box
    assert lista.request(metodo, caminho, json=corpo, auth=("ana", "outra")).status_code == 401


@pytest.mark.parametrize(("metodo", "caminho", "corpo"), ROTAS)
def test_sem_ninho_banco_a_lista_e_503(lista, monkeypatch, metodo, caminho, corpo):
    monkeypatch.delenv("NINHO_BANCO")
    assert lista.request(metodo, caminho, json=corpo, auth=AUTH).status_code == 503


def test_sem_a_pasta_do_banco_e_503_e_nada_e_criado(lista, monkeypatch, tmp_path):
    monkeypatch.setenv("NINHO_BANCO", str(tmp_path / "nao-existe" / "ninho.db"))
    assert lista.get("/api/lista/itens", auth=AUTH).status_code == 503
    assert not (tmp_path / "nao-existe").exists()


def test_lista_vazia(lista):
    r = lista.get("/api/lista/itens", auth=AUTH)
    assert r.status_code == 200
    assert r.json() == {"itens": []}


def test_adicionar_guarda_quem_adicionou_e_tira_os_espacos(lista):
    item = _adicionar(lista, "  leite  ")
    assert item["texto"] == "leite"
    assert item["comprado"] is False
    assert item["adicionado_por"] == "ana"
    assert item["comprado_em"] is None
    assert item["criado_em"].endswith("+00:00")
    assert len(item["id"]) == 32
    assert _adicionar(lista, "ovos", auth=BETO)["adicionado_por"] == "beto"


def test_adicionado_por_e_o_nome_guardado_nao_o_digitado(lista):
    """The name is matched without telling case apart; the item keeps the person's name as stored."""
    assert _adicionar(lista, "mel", auth=("  BETO ", BETO[1]))["adicionado_por"] == "beto"


@pytest.mark.parametrize("texto", ["", "   ", "x" * (itens.LIMITE + 1)])
def test_texto_vazio_ou_longo_e_422(lista, texto):
    assert lista.post("/api/lista/itens", json={"texto": texto}, auth=AUTH).status_code == 422
    assert _textos(lista) == []


def test_texto_no_limite_entra(lista):
    assert _adicionar(lista, "x" * itens.LIMITE)["texto"] == "x" * itens.LIMITE


def test_sem_texto_e_422(lista):
    assert lista.post("/api/lista/itens", json={}, auth=AUTH).status_code == 422


def test_a_ordem_poe_os_que_faltam_primeiro_mais_novos_em_cima(lista, monkeypatch):
    """Bought in the opposite order they were added, so an order by when they were added fails.
    The clock is a counter: on Windows two calls in a row can read the same time."""
    relogio = iter(f"2026-01-01T00:00:{s:02d}+00:00" for s in range(60))
    monkeypatch.setattr(itens, "_agora", lambda: next(relogio))
    pao, leite, _ovos = (_adicionar(lista, t) for t in ("pão", "leite", "ovos"))
    lista.patch(f"/api/lista/itens/{leite['id']}", json={"comprado": True}, auth=AUTH)
    lista.patch(f"/api/lista/itens/{pao['id']}", json={"comprado": True}, auth=AUTH)
    assert _textos(lista) == [("ovos", False), ("pão", True), ("leite", True)]


def test_marcar_e_desmarcar_comprado(lista):
    item = _adicionar(lista, "café")
    r = lista.patch(f"/api/lista/itens/{item['id']}", json={"comprado": True}, auth=AUTH)
    assert r.status_code == 200
    assert r.json()["comprado"] is True
    assert r.json()["comprado_em"] is not None
    r = lista.patch(f"/api/lista/itens/{item['id']}", json={"comprado": False}, auth=AUTH)
    assert r.json()["comprado"] is False
    assert r.json()["comprado_em"] is None
    assert {k: v for k, v in r.json().items() if k != "comprado_em"} == {
        k: v for k, v in item.items() if k != "comprado_em"}


def test_marcar_desconhecido_e_404(lista):
    assert lista.patch("/api/lista/itens/nao-existe", json={"comprado": True}, auth=AUTH).status_code == 404


def test_marcar_sem_comprado_e_422(lista):
    item = _adicionar(lista, "arroz")
    assert lista.patch(f"/api/lista/itens/{item['id']}", json={}, auth=AUTH).status_code == 422


def test_apagar_um_item(lista):
    item = _adicionar(lista, "feijão")
    _adicionar(lista, "sal")
    r = lista.delete(f"/api/lista/itens/{item['id']}", auth=AUTH)
    assert r.status_code == 204
    assert _textos(lista) == [("sal", False)]
    assert lista.delete(f"/api/lista/itens/{item['id']}", auth=AUTH).status_code == 404


def _comprar(lista, texto):
    item = _adicionar(lista, texto)
    assert lista.patch(f"/api/lista/itens/{item['id']}", json={"comprado": True}, auth=AUTH).status_code == 200
    return item


def _historico(lista):
    return [i["texto"] for i in lista.get("/api/lista/historico", auth=AUTH).json()["itens"]]


def test_limpar_comprados_leva_so_os_comprados_ao_historico(lista):
    comprados = {_comprar(lista, texto)["id"] for texto in ("maçã", "pera")}
    _adicionar(lista, "uva")
    r = lista.post("/api/lista/limpar-comprados", auth=AUTH)
    assert r.status_code == 200
    assert set(r.json()["limpos"]) == comprados
    assert _textos(lista) == [("uva", False)]
    assert _historico(lista) == ["pera", "maçã"]   # the last bought first
    assert lista.post("/api/lista/limpar-comprados", auth=AUTH).json() == {"limpos": []}


def test_desfazer_a_limpeza_devolve_os_comprados_a_lista(lista):
    item = _comprar(lista, "café")
    na_lista = _adicionar(lista, "açúcar")
    limpos = lista.post("/api/lista/limpar-comprados", auth=AUTH).json()["limpos"]
    r = lista.post("/api/lista/desfazer-limpeza", json={"ids": [*limpos, na_lista["id"], "nao-existe"]}, auth=AUTH)
    assert r.json() == {"devolvidos": 1}   # only what was in the history comes back
    assert _textos(lista) == [("açúcar", False), ("café", True)]
    assert lista.get("/api/lista/itens", auth=AUTH).json()["itens"][1]["comprado_em"] is not None
    assert _historico(lista) == []
    assert limpos == [item["id"]]


def _corredor(lista, item, categoria):
    return lista.patch(f"/api/lista/itens/{item['id']}", json={"categoria": categoria}, auth=AUTH)


def test_o_corredor_de_um_item_muda_e_sai(lista):
    item = _adicionar(lista, "alface")
    assert item["categoria"] is None
    r = _corredor(lista, item, "Hortifrúti")
    assert (r.status_code, r.json()["categoria"], r.json()["comprado"]) == (200, "Hortifrúti", False)
    r = lista.patch(f"/api/lista/itens/{item['id']}", json={"comprado": True, "categoria": None}, auth=AUTH)
    assert (r.json()["categoria"], r.json()["comprado"]) == (None, True)
    assert lista.get("/api/lista/itens", auth=AUTH).json()["itens"][0]["categoria"] is None


@pytest.mark.parametrize("corpo", [{"categoria": "Farmácia"}, {"categoria": 3}, {"comprado": True, "outro": 1},
                                   {"comprado": True, "categoria": "Farmácia"}])
def test_corredor_desconhecido_e_422_e_nada_muda(lista, corpo):
    item = _adicionar(lista, "alface")
    assert lista.patch(f"/api/lista/itens/{item['id']}", json=corpo, auth=AUTH).status_code == 422
    assert _textos(lista) == [("alface", False)]
    assert lista.get("/api/lista/itens", auth=AUTH).json()["itens"][0]["categoria"] is None


def test_o_item_de_novo_volta_no_corredor_que_tinha_na_lista(lista):
    _, diversos = _listas(lista)
    item = _comprar(lista, "Açúcar")
    _corredor(lista, item, "Mercearia")
    lista.post("/api/lista/limpar-comprados", auth=AUTH)
    assert _adicionar(lista, "acucar")["categoria"] == "Mercearia"   # from the history, without accents nor case
    outro = lista.post("/api/lista/itens", json={"texto": "açúcar", "lista_id": diversos["id"]}, auth=AUTH).json()
    assert outro["categoria"] is None   # another list has its own aisles
    assert _adicionar(lista, "sal")["categoria"] is None


def test_um_item_do_historico_nao_se_marca_nem_se_apaga(lista):
    """Another phone still shows the item the first one cleared: its tap is 404, the history stays."""
    item = _comprar(lista, "arroz")
    lista.post("/api/lista/limpar-comprados", auth=AUTH)
    assert lista.patch(f"/api/lista/itens/{item['id']}", json={"comprado": False}, auth=AUTH).status_code == 404
    assert _corredor(lista, item, "Mercearia").status_code == 404
    assert lista.delete(f"/api/lista/itens/{item['id']}", auth=AUTH).status_code == 404
    assert lista.get("/api/lista/historico", auth=AUTH).json()["itens"][0]["comprado_em"] is not None


@pytest.mark.parametrize("corpo", [{}, {"ids": "x"}, {"ids": [1]}, {"ids": [], "lista_id": "x"}])
def test_desfazer_sem_ids_e_422(lista, corpo):
    assert lista.post("/api/lista/desfazer-limpeza", json=corpo, auth=AUTH).status_code == 422


_COMPRAS = st.lists(st.tuples(st.sampled_from([0, 1]), st.sampled_from(["pão", "Pão", "pao", "leite", "ovo"]), st.booleans()),
                    max_size=12)


@given(_COMPRAS)
def test_o_historico_tem_cada_item_uma_vez_com_quantas_vezes_foi_comprado(compras):
    """Whatever is bought and cleared, each list's history has each item once (texts compared without
    accents nor case), with the spelling and time of its last purchase and how many times it was bought,
    the most recent first; what was not cleared is not in it."""
    relogio = (f"2026-01-01T00:{n:06d}" for n in itertools.count())   # each call one tick later
    with (contextlib.closing(sqlite3.connect(":memory:")) as conn,
          mock.patch.object(itens, "_agora", side_effect=relogio)):
        listas = [li["id"] for li in itens.listar_listas(conn)]
        pendentes: dict[str, list[tuple[str, str]]] = {lista_id: [] for lista_id in listas}
        esperado: dict[tuple[str, str], dict] = {}
        for qual, texto, limpar in compras:
            lista_id = listas[qual]
            item = itens.adicionar(conn, texto, "ana", lista_id)
            pendentes[lista_id].append((texto, itens.marcar(conn, item["id"], True)["comprado_em"]))
            if limpar:
                itens.limpar_comprados(conn, lista_id)
                for texto_limpo, quando in pendentes[lista_id]:
                    antes = esperado.get((lista_id, itens.chave(texto_limpo)), {"vezes": 0})
                    esperado[lista_id, itens.chave(texto_limpo)] = {
                        "lista_id": lista_id, "texto": texto_limpo, "comprado_em": quando, "vezes": antes["vezes"] + 1}
                pendentes[lista_id] = []
        assert itens.historico(conn) == sorted(esperado.values(), key=lambda i: i["comprado_em"], reverse=True)


@pytest.mark.parametrize(("um", "outro"), [("Açúcar", "acucar"), ("PÃO", "pão"), ("café", "cafe\u0301")])
def test_a_chave_iguala_acento_e_caixa(um, outro):
    assert itens.chave(um) == itens.chave(outro)
    assert itens.chave("pão") != itens.chave("pá")


def test_o_item_sobrevive_a_reabrir_o_banco(lista, banco):
    item = _adicionar(lista, "azeite", auth=BETO)
    conn = sqlite3.connect(banco)
    try:
        assert itens.listar(conn) == [item]
        nomes = {linha[0] for linha in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    finally:
        conn.close()
    assert nomes - {"pessoas", "sessoes"} == {"lista_itens", "lista_listas"}   # the module's tables carry its prefix; the others are the server's
    assert _textos(Cliente()) == [("azeite", False)]


@pytest.mark.parametrize("digitado", ["José", "Jose\u0301", " josé "])
def test_nome_com_acento_entra_e_fica_no_item(lista, banco, digitado):
    """The name as any keyboard types it (composed or not, any case) is the person's (df-8x0m.23.20.5)."""
    senha = "senha-falsa-do-jose"
    with banco_do_app.aberto(banco) as conn:
        pessoas.criar(conn, "José", senha, ["lista"])
    r = lista.post("/api/lista/itens", json={"texto": "pão"}, auth=(digitado, senha))
    assert r.status_code == 201, r.text
    assert r.json()["adicionado_por"] == "José"


@pytest.mark.parametrize("texto", ["pão\nleite", "pão\x00", "pão\tleite", "pão\u2028leite", "pão\x85leite"])
def test_item_com_caractere_de_controle_e_422(lista, texto):
    assert lista.post("/api/lista/itens", json={"texto": texto}, auth=AUTH).status_code == 422
    assert _textos(lista) == []


def test_emoji_com_juntador_fica(lista):
    familia = "\U0001F468\u200D\U0001F469\u200D\U0001F467"
    assert _adicionar(lista, f"presente {familia}")["texto"] == f"presente {familia}"


@pytest.mark.parametrize("qual", ["pasta", "nao_sqlite"])
def test_ninho_banco_inutil_e_503_em_toda_rota(lista, banco, tmp_path, monkeypatch, qual):
    """A folder or a file that is not SQLite: 503 on every route, the login's own included."""
    alvo = tmp_path / qual
    if qual == "pasta":
        alvo.mkdir()
    else:
        alvo.write_bytes(b"isto nao e um banco SQLite, so texto comprido o bastante" * 4)
    monkeypatch.setenv("NINHO_BANCO", str(alvo))
    for metodo, caminho, corpo in ROTAS:
        assert lista.request(metodo, caminho, json=corpo, auth=AUTH).status_code == 503
    assert lista.get("/api/eu", auth=AUTH).status_code == 503


# The lists (df-jck71.1): every item on one list; the first use makes Mercado and Diversos.

def _listas(lista):
    r = lista.get("/api/lista/listas", auth=AUTH)
    assert r.status_code == 200, r.text
    return r.json()["listas"]


def _criar_lista(lista, **campos):
    r = lista.post("/api/lista/listas", json={"nome": "Farmácia", "icone": "💊", "cor": "#f2c6c2"} | campos, auth=AUTH)
    assert r.status_code == 201, r.text
    return r.json()


def test_o_primeiro_uso_cria_mercado_e_diversos(lista):
    assert [(li["nome"], li["icone"], li["cor"], li["fixada"], li["arquivada"], li["ordem"]) for li in _listas(lista)] == [
        ("Mercado", "🛒", "#addcaa", False, False, 0), ("Diversos", "📦", "#99b2d9", False, False, 1)]


def test_sem_lista_id_o_item_vai_para_a_primeira_lista_aberta(lista):
    mercado, diversos = _listas(lista)
    assert _adicionar(lista, "pão")["lista_id"] == mercado["id"]
    lista.patch(f"/api/lista/listas/{mercado['id']}", json={"arquivada": True}, auth=AUTH)
    assert _adicionar(lista, "pilha")["lista_id"] == diversos["id"]
    lista.patch(f"/api/lista/listas/{diversos['id']}", json={"arquivada": True}, auth=AUTH)
    r = lista.post("/api/lista/itens", json={"texto": "sal"}, auth=AUTH)
    assert (r.status_code, r.json()["detail"]) == (422, "não há lista aberta para o item")


def test_com_lista_id_o_item_vai_para_ela_e_volta_com_ela(lista):
    _mercado, diversos = _listas(lista)
    r = lista.post("/api/lista/itens", json={"texto": "pilha", "lista_id": diversos["id"]}, auth=AUTH)
    assert r.status_code == 201
    assert r.json()["lista_id"] == diversos["id"]
    assert [i["lista_id"] for i in lista.get("/api/lista/itens", auth=AUTH).json()["itens"]] == [diversos["id"]]


def test_item_numa_lista_desconhecida_e_404_e_nada_entra(lista):
    r = lista.post("/api/lista/itens", json={"texto": "pão", "lista_id": "nao-existe"}, auth=AUTH)
    assert (r.status_code, r.json()["detail"]) == (404, "lista não encontrada")
    assert _textos(lista) == []


def test_limpar_comprados_de_uma_lista_so_limpa_ela(lista):
    mercado, diversos = _listas(lista)
    for texto, lista_id in (("leite", mercado["id"]), ("pilha", diversos["id"])):
        item = lista.post("/api/lista/itens", json={"texto": texto, "lista_id": lista_id}, auth=AUTH).json()
        lista.patch(f"/api/lista/itens/{item['id']}", json={"comprado": True}, auth=AUTH)
    r = lista.post("/api/lista/limpar-comprados", json={"lista_id": diversos["id"]}, auth=AUTH)
    assert len(r.json()["limpos"]) == 1
    assert _textos(lista) == [("leite", True)]
    r = lista.post("/api/lista/limpar-comprados", json={"lista_id": "nao-existe"}, auth=AUTH)
    assert (r.status_code, r.json()["detail"]) == (404, "lista não encontrada")
    assert _textos(lista) == [("leite", True)]


def test_criar_uma_lista_vai_para_o_fim(lista):
    nova = _criar_lista(lista, fixada=True)
    assert {k: v for k, v in nova.items() if k not in ("id", "criada_em")} == {
        "nome": "Farmácia", "icone": "💊", "cor": "#f2c6c2", "fixada": True, "arquivada": False, "ordem": 2}
    assert [li["nome"] for li in _listas(lista)] == ["Mercado", "Diversos", "Farmácia"]


@pytest.mark.parametrize("campos", [
    {"nome": ""}, {"nome": "  "}, {"nome": "x" * (itens.LIMITE_NOME + 1)}, {"nome": "a\nb"}, {"icone": ""},
    {"icone": "x" * (itens.LIMITE_ICONE + 1)}, {"cor": "azul"}, {"cor": "#fff"}, {"fixada": "sim"}, {"fixada": 1},
    {"ordem": 3}, {"dono": None}])
def test_lista_invalida_e_422_e_nada_entra(lista, campos):
    corpo = {"nome": "Farmácia", "icone": "💊", "cor": "#f2c6c2"} | campos
    assert lista.post("/api/lista/listas", json=corpo, auth=AUTH).status_code == 422
    assert len(_listas(lista)) == 2


@pytest.mark.parametrize("falta", ["nome", "icone", "cor"])
def test_lista_sem_nome_icone_ou_cor_e_422(lista, falta):
    corpo = {k: v for k, v in {"nome": "Farmácia", "icone": "💊", "cor": "#f2c6c2"}.items() if k != falta}
    assert lista.post("/api/lista/listas", json=corpo, auth=AUTH).status_code == 422


def test_editar_muda_so_o_que_veio(lista):
    mercado = _listas(lista)[0]
    r = lista.patch(f"/api/lista/listas/{mercado['id']}", json={"nome": " Feira ", "cor": "#BFE0E3"}, auth=AUTH)
    assert r.status_code == 200
    assert r.json() == mercado | {"nome": "Feira", "cor": "#bfe0e3"}
    r = lista.patch(f"/api/lista/listas/{mercado['id']}", json={"fixada": True, "arquivada": True, "ordem": -5}, auth=AUTH)
    assert r.json() == mercado | {"nome": "Feira", "cor": "#bfe0e3", "fixada": True, "arquivada": True, "ordem": -5}
    assert [li["nome"] for li in _listas(lista)] == ["Feira", "Diversos"]


@pytest.mark.parametrize("corpo", [{"nome": ""}, {"cor": "x"}, {"ordem": campos.LIMITE_ORDEM + 1}, {"ordem": True},
                                   {"arquivada": None}, {"tipo": "desejos"}])
def test_edicao_invalida_e_422_e_nada_muda(lista, corpo):
    mercado = _listas(lista)[0]
    assert lista.patch(f"/api/lista/listas/{mercado['id']}", json=corpo, auth=AUTH).status_code == 422
    assert _listas(lista)[0] == mercado


def test_so_a_lista_vazia_se_apaga(lista):
    mercado, diversos = _listas(lista)
    item = _adicionar(lista, "pão")
    lista.patch(f"/api/lista/itens/{item['id']}", json={"comprado": True}, auth=AUTH)
    r = lista.delete(f"/api/lista/listas/{mercado['id']}", auth=AUTH)
    assert (r.status_code, r.json()["detail"]) == (422, "a lista tem itens: só uma lista vazia se apaga")
    assert lista.delete(f"/api/lista/listas/{diversos['id']}", auth=AUTH).status_code == 204
    assert [li["id"] for li in _listas(lista)] == [mercado["id"]]
    # Only history left: the list is empty, and its history goes with it.
    lista.post("/api/lista/limpar-comprados", auth=AUTH)
    assert lista.delete(f"/api/lista/listas/{mercado['id']}", auth=AUTH).status_code == 204
    assert _historico(lista) == []


@pytest.mark.parametrize(("metodo", "corpo"), [("PATCH", {"nome": "x"}), ("DELETE", None)])
def test_lista_desconhecida_e_404(lista, metodo, corpo):
    r = lista.request(metodo, "/api/lista/listas/nao-existe", json=corpo, auth=AUTH)
    assert (r.status_code, r.json()["detail"]) == (404, "lista não encontrada")


def _banco_de_antes_das_listas(conn, linhas):
    conn.execute(itens._TABELA)
    with conn:
        conn.executemany("INSERT INTO lista_itens (id, texto, comprado, adicionado_por, criado_em, comprado_em) "
                         "VALUES (?, ?, ?, ?, ?, ?)", linhas)


def _itens_crus(conn):
    return conn.execute("SELECT * FROM lista_itens ORDER BY rowid").fetchall()


_LINHAS = st.lists(st.tuples(st.text(min_size=1, max_size=8), st.text(max_size=8), st.booleans(), st.text(max_size=5),
                             st.just(HORA), st.none() | st.just(HORA)),
                   max_size=6, unique_by=lambda linha: linha[0])


@given(_LINHAS)
def test_a_migracao_poe_todo_item_no_mercado_sem_perder_nem_mudar_nada(linhas):
    """Whatever the list held before the lists, every row stays as it was, now in Mercado and not in the history."""
    with contextlib.closing(sqlite3.connect(":memory:")) as conn:
        _banco_de_antes_das_listas(conn, [(i, t, int(c), q, h, e) for i, t, c, q, h, e in linhas])
        antes = _itens_crus(conn)
        listas = itens.listar_listas(conn)
        assert [li["nome"] for li in listas] == ["Mercado", "Diversos"]
        mercado = listas[0]
        assert _itens_crus(conn) == [(*linha, mercado["id"], None, None) for linha in antes]


def test_a_migracao_roda_uma_vez_so(banco):
    with banco_do_app.aberto(banco) as conn:
        _banco_de_antes_das_listas(conn, [("i1", "pão", 0, "ana", HORA, None)])
        itens.listar(conn)
        migrado = (_itens_crus(conn), itens.listar_listas(conn))
        assert [li["nome"] for li in migrado[1]] == ["Mercado", "Diversos"]
    with banco_do_app.aberto(banco) as conn:
        itens.listar(conn)
        assert migrado == (_itens_crus(conn), itens.listar_listas(conn))


def test_um_banco_com_listas_ganha_o_historico_uma_vez_sem_mudar_nada(banco):
    """The database of prod: lists and items already there, no history column yet."""
    with banco_do_app.aberto(banco) as conn:
        _banco_de_antes_das_listas(conn, [("i1", "pão", 0, "ana", HORA, None), ("i2", "sal", 1, "beto", HORA, HORA)])
        itens._migrar(conn)
        antes = _itens_crus(conn)
        assert len(antes[0]) == 7   # no limpo_em nor categoria yet
        assert [i["texto"] for i in itens.listar(conn)] == ["pão", "sal"]
        assert _itens_crus(conn) == [(*linha, None, None) for linha in antes]
    with banco_do_app.aberto(banco) as conn:
        assert [i["texto"] for i in itens.listar(conn)] == ["pão", "sal"]
        assert _itens_crus(conn) == [(*linha, None, None) for linha in antes]


def test_um_banco_com_historico_ganha_o_corredor_uma_vez_sem_mudar_nada(banco):
    """The database of prod after df-ah1t0: lists, history, no aisle column yet."""
    with banco_do_app.aberto(banco) as conn:
        _banco_de_antes_das_listas(conn, [("i1", "pão", 0, "ana", HORA, None), ("i2", "sal", 1, "beto", HORA, HORA)])
        itens._migrar(conn)
        conn.execute("ALTER TABLE lista_itens ADD COLUMN limpo_em TEXT")
        conn.execute("UPDATE lista_itens SET limpo_em = ? WHERE id = 'i2'", (HORA,))
        conn.commit()
        antes = _itens_crus(conn)
        assert len(antes[0]) == 8   # limpo_em, no categoria yet
        assert [(i["texto"], i["categoria"]) for i in itens.listar(conn)] == [("pão", None)]
        assert [c["texto"] for c in itens.historico(conn)] == ["sal"]
        assert _itens_crus(conn) == [(*linha, None) for linha in antes]


def _carimbo(lista):
    return lista.get("/api/lista/carimbo", auth=AUTH).json()["carimbo"]


def test_o_carimbo_muda_com_cada_mudanca_e_so_com_ela(lista):
    """Each change to a list or an item gives a stamp other than the one before, also those that leave
    no time behind (unmarking, an aisle, a list renamed); reading gives the same one. It is a digest of
    what is there: unmarking brings back the stamp from before the mark, and the screen has nothing new."""
    mercado, _ = _listas(lista)
    item, sal = _adicionar(lista, "pão"), _adicionar(lista, "sal")
    mudancas = [
        lambda: lista.patch(f"/api/lista/itens/{item['id']}", json={"comprado": True}, auth=AUTH),
        lambda: lista.patch(f"/api/lista/itens/{item['id']}", json={"comprado": False}, auth=AUTH),
        lambda: _corredor(lista, item, "Padaria"),
        lambda: lista.patch(f"/api/lista/listas/{mercado['id']}", json={"nome": "Feira"}, auth=AUTH),
        lambda: lista.post("/api/lista/itens", json={"texto": "café"}, auth=AUTH),
        lambda: lista.patch(f"/api/lista/itens/{item['id']}", json={"comprado": True}, auth=AUTH),
        lambda: lista.post("/api/lista/limpar-comprados", auth=AUTH),
        lambda: lista.delete(f"/api/lista/itens/{sal['id']}", auth=AUTH),
    ]
    vistos = [_carimbo(lista)]
    for mudar in mudancas:
        assert mudar().status_code < 300
        depois = _carimbo(lista)
        for rota in ("/api/lista/itens", "/api/lista/listas", "/api/lista/historico", "/api/lista/carimbo"):
            lista.get(rota, auth=AUTH)
        assert _carimbo(lista) == depois   # reading changes nothing
        vistos.append(depois)
    assert all(antes != depois for antes, depois in itertools.pairwise(vistos))
    assert vistos[2] == vistos[0]


def test_os_corredores_da_tela_sao_os_do_servidor():
    """The screen has its own copy (src/lista/api.ts::CORREDORES): an aisle only on one side would be
    accepted and shown as "Sem corredor"."""
    fonte = (Path(__file__).parents[2] / "ninho/telas/src/lista/api.ts").read_text(encoding="utf-8")
    bloco = re.search(r"export const CORREDORES[^=]*= \[(.*?)\]", fonte, re.DOTALL)
    assert bloco
    assert tuple(re.findall(r"'([^']+)'", bloco.group(1))) == itens.CORREDORES


@pytest.mark.parametrize("checagem", ["_com_listas", "_colunas_que_faltam"])
def test_duas_primeiras_vezes_ao_mesmo_tempo_migram_uma_vez(banco, monkeypatch, checagem):
    """Both connections find the database not migrated (to the lists; or, already with the lists, to
    the history) before either migrates: the check inside the write transaction lets the second one
    through without migrating again."""
    with banco_do_app.aberto(banco) as conn:
        _banco_de_antes_das_listas(conn, [("i1", "pão", 0, "ana", HORA, None)])
        if checagem == "_colunas_que_faltam":
            itens._migrar(conn)
    juntas = threading.Barrier(2, timeout=5)
    checar, primeira = getattr(itens, checagem), threading.local()

    def checar_depois_da_outra(conn):
        resposta = checar(conn)
        if not getattr(primeira, "passou", False):
            primeira.passou = True
            with contextlib.suppress(threading.BrokenBarrierError):
                juntas.wait()
        return resposta

    monkeypatch.setattr(itens, checagem, checar_depois_da_outra)
    erros: list[Exception] = []

    def primeiro_uso():
        with banco_do_app.aberto(banco) as conn:
            try:
                itens.listar(conn)
            except Exception as erro:   # noqa: BLE001 -- handed to the main thread
                erros.append(erro)

    usos = [threading.Thread(target=primeiro_uso) for _ in range(2)]
    for uso in usos:
        uso.start()
    for uso in usos:
        uso.join(timeout=30)
    assert erros == []
    with banco_do_app.aberto(banco) as conn:   # read apart from the rules, whose check is held above
        assert conn.execute("SELECT COUNT(*) FROM lista_listas").fetchone() == (2,)
        colunas = [coluna[1] for coluna in conn.execute("PRAGMA table_info(lista_itens)")]
        assert (colunas.count("limpo_em"), colunas.count("categoria")) == (1, 1)


def test_a_migracao_que_falha_no_meio_deixa_o_banco_como_estava(banco, monkeypatch):
    with banco_do_app.aberto(banco) as conn:
        _banco_de_antes_das_listas(conn, [("i1", "pão", 0, "ana", HORA, None)])
        antes = _itens_crus(conn)
        inserir, chamadas = itens._inserir_lista, itertools.count()

        def falha_na_segunda(*args):
            if next(chamadas) == 1:
                raise RuntimeError("queda no meio da migração")
            return inserir(*args)

        monkeypatch.setattr(itens, "_inserir_lista", falha_na_segunda)
        with pytest.raises(RuntimeError):
            itens.listar(conn)
        assert not itens._com_listas(conn)
        assert _itens_crus(conn) == antes


def test_apagar_a_lista_enquanto_um_item_entra_nela_nao_deixa_item_sem_lista(lista, banco, monkeypatch):
    """Adding checks the list and inserts in one write transaction: a delete that comes between the
    check and the insert waits for it, finds the item and is refused."""
    diversos = _listas(lista)[1]
    checou, apagou = threading.Event(), threading.Event()
    uma_lista, de_quem_adiciona = itens._uma_lista, threading.local()

    def uma_lista_e_espera(conn, id_):
        resposta = uma_lista(conn, id_)
        if getattr(de_quem_adiciona, "sim", False):
            checou.set()
            apagou.wait(timeout=1)   # without the transaction, the delete ends here, before the insert
        return resposta

    monkeypatch.setattr(itens, "_uma_lista", uma_lista_e_espera)

    def adicionar():
        de_quem_adiciona.sim = True
        with banco_do_app.aberto(banco) as conn:
            itens.adicionar(conn, "pilha", "ana", diversos["id"])

    def apagar():
        checou.wait(timeout=5)
        with banco_do_app.aberto(banco) as conn, contextlib.suppress(itens.Invalido):
            itens.apagar_lista(conn, diversos["id"])
        apagou.set()

    threads = [threading.Thread(target=adicionar), threading.Thread(target=apagar)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert {i["lista_id"] for i in lista.get("/api/lista/itens", auth=AUTH).json()["itens"]} <= {
        li["id"] for li in _listas(lista)}
    assert diversos["id"] in {li["id"] for li in _listas(lista)}
