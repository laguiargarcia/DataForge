"""The shopping lists (df-8x0m.23.20.1, df-jck71.1): their routes under /api/lista, behind the login,
saving in the app database named by NINHO_BANCO. Items and people are invented."""
import contextlib
import itertools
import sqlite3
import threading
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
def test_toda_rota_pede_sessao(lista, metodo, caminho, corpo):
    r = lista.request(metodo, caminho, json=corpo)
    assert r.status_code == 401
    assert "www-authenticate" not in r.headers   # nothing that makes a browser show its own box
    assert lista.request(metodo, caminho, json=corpo, auth="ninguem").status_code == 401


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
    assert _adicionar(lista, "mel", auth="  BETO ")["adicionado_por"] == "beto"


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


@pytest.mark.parametrize("corpo", [{}, {"comprado": True, "categoria": "Hortifrúti"}])
def test_marcar_sem_comprado_ou_com_outro_campo_e_422_e_nada_muda(lista, corpo):
    item = _adicionar(lista, "arroz")
    assert lista.patch(f"/api/lista/itens/{item['id']}", json=corpo, auth=AUTH).status_code == 422
    assert _textos(lista) == [("arroz", False)]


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


def test_um_item_do_historico_nao_se_marca_nem_se_apaga(lista):
    """Another phone still shows the item the first one cleared: its tap is 404, the history stays."""
    item = _comprar(lista, "arroz")
    lista.post("/api/lista/limpar-comprados", auth=AUTH)
    assert lista.patch(f"/api/lista/itens/{item['id']}", json={"comprado": False}, auth=AUTH).status_code == 404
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
    with banco_do_app.aberto(banco) as conn:
        pessoas.criar(conn, "José", ["lista"])
    r = lista.post("/api/lista/itens", json={"texto": "pão"}, auth=digitado)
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
        assert _itens_crus(conn) == [(*linha, mercado["id"], None) for linha in antes]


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
        assert len(antes[0]) == 7   # no limpo_em yet
        assert [i["texto"] for i in itens.listar(conn)] == ["pão", "sal"]
        assert _itens_crus(conn) == [(*linha, None) for linha in antes]
    with banco_do_app.aberto(banco) as conn:
        assert [i["texto"] for i in itens.listar(conn)] == ["pão", "sal"]
        assert _itens_crus(conn) == [(*linha, None) for linha in antes]


def test_um_banco_com_corredor_o_perde_uma_vez_sem_mudar_mais_nada(banco):
    """The database of prod after df-mjn1g: lists, history and the aisle column, taken out by df-chygb."""
    with banco_do_app.aberto(banco) as conn:
        _banco_de_antes_das_listas(conn, [("i1", "pão", 0, "ana", HORA, None), ("i2", "sal", 1, "beto", HORA, HORA)])
        itens._migrar(conn)
        conn.execute("ALTER TABLE lista_itens ADD COLUMN limpo_em TEXT")
        conn.execute("ALTER TABLE lista_itens ADD COLUMN categoria TEXT")
        conn.execute("UPDATE lista_itens SET limpo_em = ?, categoria = 'Mercearia' WHERE id = 'i2'", (HORA,))
        conn.commit()
        antes = _itens_crus(conn)
        assert [i["texto"] for i in itens.listar(conn)] == ["pão"]
        assert [c["texto"] for c in itens.historico(conn)] == ["sal"]
        assert _itens_crus(conn) == [linha[:-1] for linha in antes]
    with banco_do_app.aberto(banco) as conn:
        assert _itens_crus(conn) == [linha[:-1] for linha in antes]


def _carimbo(lista):
    return lista.get("/api/lista/carimbo", auth=AUTH).json()["carimbo"]


def test_o_carimbo_muda_com_cada_mudanca_e_so_com_ela(lista):
    """Each change to a list or an item gives a stamp other than the one before, also those that leave
    no time behind (unmarking, a list renamed); reading gives the same one. It is a digest of
    what is there: unmarking brings back the stamp from before the mark, and the screen has nothing new."""
    mercado, _ = _listas(lista)
    item, sal = _adicionar(lista, "pão"), _adicionar(lista, "sal")
    mudancas = [
        lambda: lista.patch(f"/api/lista/itens/{item['id']}", json={"comprado": True}, auth=AUTH),
        lambda: lista.patch(f"/api/lista/itens/{item['id']}", json={"comprado": False}, auth=AUTH),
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


@pytest.mark.parametrize("checagem", ["_com_listas", "_alteracoes"])
def test_duas_primeiras_vezes_ao_mesmo_tempo_migram_uma_vez(banco, monkeypatch, checagem):
    """Both connections find the database not migrated (to the lists; or, already with the lists, to
    the history) before either migrates: the check inside the write transaction lets the second one
    through without migrating again."""
    with banco_do_app.aberto(banco) as conn:
        _banco_de_antes_das_listas(conn, [("i1", "pão", 0, "ana", HORA, None)])
        if checagem == "_alteracoes":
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
        assert (colunas.count("limpo_em"), colunas.count("categoria")) == (1, 0)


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


# What a phone without a network sends later (df-4x4ht.9, docs/architecture-v2/mobile-client.md, "The queue"):
# a creation with the id the phone made, every other write with an op_id, each applied once.

ID, OP, OUTRO_OP = "1" * 32, "2" * 32, "3" * 32   # as the phone makes them
FARMACIA = {"nome": "Farmácia", "icone": "💊", "cor": "#f2c6c2"}


def _tudo(conn):
    """Every row of every table of the module, by table."""
    tabelas = [nome for (nome,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'lista_%' ORDER BY name")]
    return {tabela: conn.execute(f"SELECT * FROM {tabela} ORDER BY 1").fetchall() for tabela in tabelas}  # noqa: S608 -- the names come from sqlite_master


def _salvo(banco):
    with contextlib.closing(sqlite3.connect(banco)) as conn:
        return _tudo(conn)


def _marcar(lista, id_, comprado=True, auth=AUTH, op_id=None):
    return lista.patch(f"/api/lista/itens/{id_}", json={"comprado": comprado} | ({"op_id": op_id} if op_id else {}), auth=auth)


def test_o_item_criado_com_o_id_do_celular_fica_com_ele_e_mandado_de_novo_e_o_mesmo_item(lista):
    r = lista.post("/api/lista/itens", json={"texto": "pão", "id": ID}, auth=AUTH)
    assert (r.status_code, r.json()["id"]) == (201, ID)
    _marcar(lista, ID, auth=BETO)
    de_novo = lista.post("/api/lista/itens", json={"texto": "pão", "id": ID}, auth=AUTH)   # the answer was lost
    assert (de_novo.status_code, de_novo.json()["comprado"]) == (201, True)   # the item as it is now
    assert _textos(lista) == [("pão", True)]


def test_a_lista_criada_com_o_id_do_celular_fica_com_ele_e_mandada_de_novo_e_a_mesma_lista(lista):
    r = lista.post("/api/lista/listas", json=FARMACIA | {"id": ID}, auth=AUTH)
    assert (r.status_code, r.json()["id"]) == (201, ID)
    lista.patch(f"/api/lista/listas/{ID}", json={"fixada": True}, auth=BETO)
    de_novo = lista.post("/api/lista/listas", json=FARMACIA | {"id": ID}, auth=AUTH)
    assert (de_novo.status_code, de_novo.json()) == (201, r.json() | {"fixada": True})
    assert [li["nome"] for li in _listas(lista)] == ["Mercado", "Diversos", "Farmácia"]
    assert lista.post("/api/lista/itens", json={"texto": "gaze", "lista_id": ID}, auth=AUTH).status_code == 201


@pytest.mark.parametrize("criacao", [
    ("/api/lista/itens", {"texto": "pão"}, {"texto": "leite"}, "já há outro item com esse id"),
    ("/api/lista/listas", FARMACIA, FARMACIA | {"nome": "Feira"}, "já há outra lista com esse id")], ids=["item", "lista"])
def test_um_id_que_ja_tem_dono_e_409_e_nada_entra(lista, banco, criacao):
    caminho, primeiro, outro, aviso = criacao
    assert lista.post(caminho, json=primeiro | {"id": ID}, auth=AUTH).status_code == 201
    antes = _salvo(banco)
    de_beto = lista.post(caminho, json=outro | {"id": ID}, auth=BETO)   # another phone made the same id
    assert (de_beto.status_code, de_beto.json()["detail"]) == (409, aviso)
    de_ana = lista.post(caminho, json=outro | {"id": ID}, auth=AUTH)    # the same phone, with something else
    assert (de_ana.status_code, de_ana.json()["detail"]) == (409, "esse op_id já é de outra mudança")
    assert _salvo(banco) == antes


@pytest.mark.parametrize("ruim", ["x", "1" * 31, "A" * 32, ""])
def test_um_id_ou_op_id_fora_da_forma_e_422_e_nada_muda(lista, banco, ruim):
    item = _adicionar(lista, "pão")
    mercado = _listas(lista)[0]
    antes = _salvo(banco)
    pedidos = [("post", "/api/lista/itens", {"json": {"texto": "sal", "id": ruim}}),
               ("post", "/api/lista/listas", {"json": FARMACIA | {"id": ruim}}),
               ("patch", f"/api/lista/itens/{item['id']}", {"json": {"comprado": True, "op_id": ruim}}),
               ("delete", f"/api/lista/itens/{item['id']}", {"params": {"op_id": ruim}}),
               ("post", "/api/lista/limpar-comprados", {"json": {"op_id": ruim}}),
               ("post", "/api/lista/desfazer-limpeza", {"json": {"ids": [item["id"]], "op_id": ruim}}),
               ("patch", f"/api/lista/listas/{mercado['id']}", {"json": {"nome": "Feira", "op_id": ruim}}),
               ("delete", f"/api/lista/listas/{mercado['id']}", {"params": {"op_id": ruim}})]
    for metodo, caminho, resto in pedidos:
        r = lista.request(metodo, caminho, auth=AUTH, **resto)
        assert (r.status_code, caminho) == (422, caminho), r.text
    assert _salvo(banco) == antes


@pytest.mark.parametrize(("caminho", "corpo"), [("/api/lista/itens", {"texto": "pão"}), ("/api/lista/listas", FARMACIA)],
                         ids=["item", "lista"])
def test_a_criacao_que_a_fila_do_celular_manda_traz_o_id_tambem_como_op_id(lista, banco, caminho, corpo):
    """The queue sends the op_id with every change (ninho/telas/src/guarda/fila.ts): in a creation it is the id."""
    r = lista.post(caminho, json=corpo | {"id": ID, "op_id": ID}, auth=AUTH)
    assert (r.status_code, r.json()["id"]) == (201, ID)
    de_novo = lista.post(caminho, json=corpo | {"id": ID, "op_id": ID}, auth=AUTH)
    assert (de_novo.status_code, de_novo.json()) == (201, r.json())
    antes = _salvo(banco)
    # An op_id that is not the id, or comes without one, would be saved under an id the phone does not know.
    for fora in ({"id": OP, "op_id": OUTRO_OP}, {"op_id": OP}):
        recusa = lista.post(caminho, json=corpo | fora, auth=AUTH)
        assert (recusa.status_code, recusa.json()["detail"]) == (422, "numa criação o op_id é o id")
    assert _salvo(banco) == antes


def test_o_item_nao_aceita_campo_que_nao_conhece(lista):
    assert lista.post("/api/lista/itens", json={"texto": "pão", "categoria": "Padaria"}, auth=AUTH).status_code == 422
    assert _textos(lista) == []


def test_a_marca_mandada_de_novo_nao_passa_por_cima_da_que_veio_depois(lista):
    item = _adicionar(lista, "café")
    assert _marcar(lista, item["id"], op_id=OP).json()["comprado"] is True
    _marcar(lista, item["id"], comprado=False, auth=BETO)
    de_novo = _marcar(lista, item["id"], op_id=OP)
    assert (de_novo.status_code, de_novo.json()["comprado"]) == (200, False)   # the item as it is now
    assert _textos(lista) == [("café", False)]


def test_apagar_de_novo_com_o_mesmo_op_id_e_204(lista):
    item = _adicionar(lista, "feijão")
    for _vez in range(2):
        assert lista.delete(f"/api/lista/itens/{item['id']}", params={"op_id": OP}, auth=AUTH).status_code == 204
    assert _textos(lista) == []
    assert lista.delete(f"/api/lista/itens/{item['id']}", params={"op_id": OUTRO_OP}, auth=AUTH).status_code == 404


def test_a_mudanca_mandada_de_novo_depois_de_o_item_sumir_e_204_sem_nada(lista):
    assert lista.post("/api/lista/itens", json={"texto": "pão", "id": ID}, auth=AUTH).status_code == 201
    assert _marcar(lista, ID, op_id=OP).status_code == 200
    assert lista.delete(f"/api/lista/itens/{ID}", auth=BETO).status_code == 204
    for de_novo in (_marcar(lista, ID, op_id=OP), lista.post("/api/lista/itens", json={"texto": "pão", "id": ID}, auth=AUTH)):
        assert (de_novo.status_code, de_novo.content) == (204, b"")
    assert _textos(lista) == []


def test_a_edicao_e_o_apagar_de_uma_lista_mandados_de_novo_valem_uma_vez(lista):
    assert lista.post("/api/lista/listas", json=FARMACIA | {"id": ID}, auth=AUTH).status_code == 201
    assert lista.patch(f"/api/lista/listas/{ID}", json={"nome": "Remédios", "op_id": OP}, auth=AUTH).json()["nome"] == "Remédios"
    lista.patch(f"/api/lista/listas/{ID}", json={"nome": "Drogaria"}, auth=BETO)
    de_novo = lista.patch(f"/api/lista/listas/{ID}", json={"nome": "Remédios", "op_id": OP}, auth=AUTH)
    assert (de_novo.status_code, de_novo.json()["nome"]) == (200, "Drogaria")
    for _vez in range(2):
        assert lista.delete(f"/api/lista/listas/{ID}", params={"op_id": OUTRO_OP}, auth=AUTH).status_code == 204
    for sumiu in (lista.patch(f"/api/lista/listas/{ID}", json={"nome": "Remédios", "op_id": OP}, auth=AUTH),
                  lista.post("/api/lista/listas", json=FARMACIA | {"id": ID}, auth=AUTH)):
        assert (sumiu.status_code, sumiu.content) == (204, b"")
    assert [li["nome"] for li in _listas(lista)] == ["Mercado", "Diversos"]


def test_duas_pessoas_mudam_campos_diferentes_da_lista_e_os_dois_ficam(lista):
    mercado = _listas(lista)[0]
    lista.patch(f"/api/lista/listas/{mercado['id']}", json={"nome": "Feira", "op_id": OP}, auth=AUTH)
    lista.patch(f"/api/lista/listas/{mercado['id']}", json={"cor": "#bfe0e3", "op_id": OP}, auth=BETO)   # the op_id is of each person
    assert _listas(lista)[0] == mercado | {"nome": "Feira", "cor": "#bfe0e3"}


def test_no_mesmo_campo_vale_a_ultima_mudanca_a_chegar(lista):
    mercado = _listas(lista)[0]
    lista.patch(f"/api/lista/listas/{mercado['id']}", json={"nome": "Feira", "op_id": OP}, auth=AUTH)
    lista.patch(f"/api/lista/listas/{mercado['id']}", json={"nome": "Sacolão", "op_id": OUTRO_OP}, auth=BETO)
    assert _listas(lista)[0]["nome"] == "Sacolão"
    item = _adicionar(lista, "café")
    _marcar(lista, item["id"], op_id=ID)
    _marcar(lista, item["id"], comprado=False, auth=BETO, op_id=ID)
    assert _textos(lista) == [("café", False)]


def test_a_mudanca_num_item_apagado_e_404_e_nao_fica_guardada(lista, banco):
    item = _adicionar(lista, "sal")
    lista.delete(f"/api/lista/itens/{item['id']}", auth=BETO)
    antes = _salvo(banco)
    for _vez in range(2):   # refused, it was never applied: sent again it is refused again
        assert _marcar(lista, item["id"], op_id=OP).status_code == 404
        assert lista.delete(f"/api/lista/itens/{item['id']}", params={"op_id": OUTRO_OP}, auth=AUTH).status_code == 404
    assert _salvo(banco) == antes


def test_o_mesmo_op_id_com_outro_pedido_e_409_e_nada_muda(lista, banco):
    item = _adicionar(lista, "café")
    assert _marcar(lista, item["id"], op_id=OP).status_code == 200
    antes = _salvo(banco)
    outros = [_marcar(lista, item["id"], comprado=False, op_id=OP),
              lista.delete(f"/api/lista/itens/{item['id']}", params={"op_id": OP}, auth=AUTH),
              lista.post("/api/lista/limpar-comprados", json={"op_id": OP}, auth=AUTH),
              lista.post("/api/lista/itens", json={"texto": "café", "id": OP}, auth=AUTH)]
    for r in outros:
        assert (r.status_code, r.json()["detail"]) == (409, "esse op_id já é de outra mudança")
    assert _salvo(banco) == antes


@pytest.mark.parametrize("qual", ["apagar", "limpar", "devolver", "editar_lista", "apagar_lista"])
def test_o_mesmo_op_id_noutro_alvo_e_409_e_nada_muda(lista, banco, qual):
    """What a change changes is part of it: the op_id of one does not pass for the same change to another."""
    comprados = [_comprar(lista, texto)["id"] for texto in ("café", "chá")]
    novas = [_criar_lista(lista, nome=nome)["id"] for nome in ("Farmácia", "Feira")]
    if qual == "devolver":
        lista.post("/api/lista/limpar-comprados", auth=AUTH)
    mandar = {
        "apagar": lambda n: lista.delete(f"/api/lista/itens/{comprados[n]}", params={"op_id": OP}, auth=AUTH),
        "limpar": lambda n: lista.post("/api/lista/limpar-comprados", json={"ids": [comprados[n]], "op_id": OP}, auth=AUTH),
        "devolver": lambda n: lista.post("/api/lista/desfazer-limpeza", json={"ids": [comprados[n]], "op_id": OP}, auth=AUTH),
        "editar_lista": lambda n: lista.patch(f"/api/lista/listas/{novas[n]}", json={"nome": "Outra", "op_id": OP}, auth=AUTH),
        "apagar_lista": lambda n: lista.delete(f"/api/lista/listas/{novas[n]}", params={"op_id": OP}, auth=AUTH)}[qual]
    assert mandar(0).status_code in {200, 204}
    antes = _salvo(banco)
    noutro = mandar(1)
    assert (noutro.status_code, noutro.json()["detail"]) == (409, "esse op_id já é de outra mudança")
    assert _salvo(banco) == antes


def test_limpar_com_ids_leva_so_os_comprados_entre_eles(lista):
    """The phone sends what the person saw bought: what was bought since, on another phone, stays on the list."""
    visto = _comprar(lista, "maçã")
    _comprar(lista, "pera")
    falta = _adicionar(lista, "uva")
    r = lista.post("/api/lista/limpar-comprados", json={"ids": [visto["id"], falta["id"], "nao-existe", visto["id"]]}, auth=AUTH)
    assert (r.status_code, r.json()) == (200, {"limpos": [visto["id"]]})
    assert _textos(lista) == [("uva", False), ("pera", True)]
    assert _historico(lista) == ["maçã"]
    assert lista.post("/api/lista/limpar-comprados", json={"ids": []}, auth=AUTH).json() == {"limpos": []}
    assert _textos(lista) == [("uva", False), ("pera", True)]


def test_limpar_com_ids_e_lista_so_leva_os_que_sao_dela(lista):
    _mercado, diversos = _listas(lista)
    do_mercado = _comprar(lista, "leite")
    pilha = lista.post("/api/lista/itens", json={"texto": "pilha", "lista_id": diversos["id"]}, auth=AUTH).json()
    _marcar(lista, pilha["id"])
    r = lista.post("/api/lista/limpar-comprados", json={"lista_id": diversos["id"], "ids": [do_mercado["id"], pilha["id"]]}, auth=AUTH)
    assert r.json() == {"limpos": [pilha["id"]]}
    assert _textos(lista) == [("leite", True)]


@pytest.mark.parametrize("ids", ["x", [1], {"a": 1}])
def test_limpar_com_ids_fora_da_forma_e_422(lista, ids):
    _comprar(lista, "maçã")
    assert lista.post("/api/lista/limpar-comprados", json={"ids": ids}, auth=AUTH).status_code == 422
    assert _textos(lista) == [("maçã", True)]


def test_limpar_e_desfazer_mandados_de_novo_valem_uma_vez(lista):
    item = _comprar(lista, "café")
    limpeza = {"ids": [item["id"]], "op_id": OP}
    assert lista.post("/api/lista/limpar-comprados", json=limpeza, auth=AUTH).json() == {"limpos": [item["id"]]}
    devolucao = {"ids": [item["id"]], "op_id": OUTRO_OP}
    assert lista.post("/api/lista/desfazer-limpeza", json=devolucao, auth=AUTH).json() == {"devolvidos": 1}
    # The clearing sent again does not take back what was put back since.
    assert lista.post("/api/lista/limpar-comprados", json=limpeza, auth=AUTH).json() == {"limpos": []}
    assert _textos(lista) == [("café", True)]
    assert lista.post("/api/lista/limpar-comprados", auth=AUTH).json() == {"limpos": [item["id"]]}
    # Nor does the putting back bring again what was cleared since.
    assert lista.post("/api/lista/desfazer-limpeza", json=devolucao, auth=AUTH).json() == {"devolvidos": 0}
    assert (_textos(lista), _historico(lista)) == ([], ["café"])


def test_cada_modulo_guarda_as_suas_mudancas_aplicadas_com_quem_as_mandou(lista, banco):
    item = _adicionar(lista, "café")
    _marcar(lista, item["id"], op_id=OP)
    _marcar(lista, item["id"], op_id=OP, auth=BETO)
    with contextlib.closing(sqlite3.connect(banco)) as conn:
        assert conn.execute("SELECT pessoa, op_id FROM lista_operacoes ORDER BY pessoa").fetchall() == sorted(
            (pessoa["id"], OP) for pessoa in pessoas.listar(conn))


_QUAIS = ["adicionar", "marcar", "desmarcar", "apagar", "limpar", "devolver", "criar_lista", "editar_lista", "apagar_lista"]


def _mudanca(conn, qual, n, envio):
    """One change by its name, on the <n>th item or list the phone made; a creation has the id as its op_id."""
    item, lista_id = f"{n:032x}", f"{n + 16:032x}"
    return {"adicionar": lambda: itens.adicionar(conn, f"item {n}", "ana", None, envio._replace(op_id=item)),
            "marcar": lambda: itens.marcar(conn, item, True, envio),
            "desmarcar": lambda: itens.marcar(conn, item, False, envio),
            "apagar": lambda: itens.apagar(conn, item, envio),
            "limpar": lambda: itens.limpar_comprados(conn, None, [item], envio),
            "devolver": lambda: itens.desfazer_limpeza(conn, [item], envio),
            "criar_lista": lambda: itens.criar_lista(conn, FARMACIA | {"nome": f"lista {n}"}, envio._replace(op_id=lista_id)),
            "editar_lista": lambda: itens.editar_lista(conn, lista_id, {"nome": f"outra {n}"}, envio),
            "apagar_lista": lambda: itens.apagar_lista(conn, lista_id, envio)}[qual]


@given(st.lists(st.tuples(st.sampled_from(_QUAIS), st.integers(0, 2)), max_size=12), st.data())
def test_mandar_de_novo_o_que_ja_foi_aplicado_nao_muda_nada(mudancas, dados):
    """Whatever the phone sent, and whichever of it the phone sends again, in any order (the answers were lost):
    nothing saved changes. What was refused is not sent again: the phone takes it out of its queue."""
    with contextlib.closing(sqlite3.connect(":memory:")) as conn:
        aplicadas = []
        for k, (qual, n) in enumerate(mudancas):
            mandar = _mudanca(conn, qual, n, itens.Envio("ana", f"{k + 256:032x}"))
            with contextlib.suppress(itens.Ausente, itens.Invalido, itens.Conflito):
                mandar()
                aplicadas.append(mandar)
        antes = _tudo(conn)
        de_novo = dados.draw(st.lists(st.sampled_from(aplicadas), max_size=6)) if aplicadas else []
        for mandar in de_novo:
            mandar()
        assert _tudo(conn) == antes
