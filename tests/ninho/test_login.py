"""Who gets in where (df-8x0m.23.6.2; docs/architecture-v2/people-and-visibility.md): each module
answers only to a person who has it (403 otherwise), 401 without a live session, and GET /api/eu says
whose the session is. How a session opens, lives and ends is in test_sessao.py.
Two invented people: here ana has finances only and beto the list and the wishlist. The finance calls are
stubbed: what is under test is who gets in, not what the route does."""
import re
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute

from ninho.calendario import etiquetas
from ninho.calendario import itens as calendario
from ninho.calendario.rotas import rotas as rotas_calendario
from ninho.desejos import desejos
from ninho.desejos.rotas import rotas as rotas_desejos
from ninho.financas import aplicar, avisos, bancos, divisoes, edicoes, extratos, investimentos, leitura, pluggy, revisoes
from ninho.financas.rotas import rotas as rotas_financas
from ninho.lista import itens
from ninho.lista.rotas import rotas as rotas_lista
from ninho.servidor import banco as banco_do_app
from ninho.servidor import dependencias, pessoas
from ninho.servidor.app import app
from tests.ninho.conftest import ANA, BETO, Cliente

RUN = "00000000-0000-4000-8000-000000000000"   # fixed: a random one would give each pytest-xdist worker other test ids
# Every route of each module, as (method, path, body, the route's own success code).
FINANCAS = [("GET", "/api/financas/transacoes", None, 200),
            ("GET", "/api/financas/meses", None, 200),
            ("GET", "/api/financas/resumo?mes=2026-01", None, 200),
            ("GET", "/api/financas/edicoes", None, 200),
            ("GET", "/api/financas/historico", None, 200),
            ("PUT", "/api/financas/correcoes", {"transacao_id": "t1", "subcategoria": "Mercado"}, 200),
            ("DELETE", "/api/financas/correcoes", {"transacao_id": "t1"}, 204),
            ("POST", "/api/financas/categorias", {"subcategoria": "Pets", "categoria": "Casa", "tipo": "Essencial"}, 201),
            ("PUT", "/api/financas/categorias/Pets", {"subcategoria": "Pets", "categoria": "Casa", "tipo": "Essencial"}, 200),
            ("DELETE", "/api/financas/categorias/Pets", None, 204),
            ("POST", "/api/financas/regras", {"padrao": "LOJA", "subcategoria": "Pets"}, 201),
            ("PUT", "/api/financas/regras/LOJA", {"padrao": "LOJA", "subcategoria": "Pets"}, 200),
            ("DELETE", "/api/financas/regras/LOJA", None, 204),
            ("GET", "/api/financas/investimentos", None, 200),
            ("PUT", "/api/financas/investimentos/apelido", {"holding_uuid": "h1", "apelido": "Reserva"}, 200),
            ("DELETE", "/api/financas/investimentos/apelido", {"holding_uuid": "h1"}, 204),
            ("GET", "/api/financas/conferencia", None, 200),
            ("GET", "/api/financas/avisos", None, 200),
            ("PUT", "/api/financas/explicacoes", {"conta": "conta-1", "ate": "2026-01-01T00:00:00Z", "motivo": "tarifa"}, 200),
            ("DELETE", "/api/financas/explicacoes", {"conta": "conta-1", "ate": "2026-01-01T00:00:00Z"}, 204),
            ("GET", "/api/financas/decisoes", None, 200),
            ("PUT", "/api/financas/decisoes", {"transacao_id": "t1", "decisao": "e_real", "motivo": "uma_coleta_so"}, 200),
            ("DELETE", "/api/financas/decisoes", {"transacao_id": "t1", "motivo": "uma_coleta_so"}, 204),
            ("GET", "/api/financas/divisoes", None, 200),
            ("PUT", "/api/financas/divisoes", {"transacao_id": "t1", "modo": "metade", "outra_pessoa": "p2"}, 200),
            ("DELETE", "/api/financas/divisoes", {"transacao_id": "t1"}, 204),
            ("PUT", "/api/financas/revisoes", {"transacao_ids": ["t1"]}, 204),
            ("DELETE", "/api/financas/revisoes", {"transacao_ids": ["t1"]}, 204),
            ("POST", "/api/financas/aplicar", None, 202),
            ("GET", f"/api/financas/aplicar/{RUN}", None, 200),
            ("POST", "/api/financas/coleta", {"origem": "banco"}, 202),
            ("GET", "/api/financas/extratos", None, 200),
            ("POST", "/api/financas/extratos?nome=a.pdf", None, 201),
            ("POST", "/api/financas/extratos/job", None, 202),
            ("GET", f"/api/financas/extratos/{RUN}", None, 200),
            ("POST", "/api/financas/bancos/token", {}, 200),
            ("POST", "/api/financas/bancos", {"item_id": RUN}, 200),
            ("GET", "/api/financas/bancos", None, 200),
            ("PUT", "/api/financas/bancos/1/parado", {"parado": True}, 204),
            ("PUT", "/api/financas/bancos/1/conexao", {"link": None}, 204),
            ("GET", "/api/financas/bancos/1/pluggy", None, 303),
            ("DELETE", "/api/financas/bancos/1", None, 204)]
LISTA = [("GET", "/api/lista/itens", None, 200),
         ("POST", "/api/lista/itens", {"texto": "pão"}, 201),
         ("PATCH", "/api/lista/itens/{id}", {"comprado": True}, 200),
         ("DELETE", "/api/lista/itens/{id}", None, 204),
         ("POST", "/api/lista/limpar-comprados", None, 200),
         ("POST", "/api/lista/desfazer-limpeza", {"ids": []}, 200),
         ("GET", "/api/lista/historico", None, 200),
         ("GET", "/api/lista/carimbo", None, 200),
         ("GET", "/api/lista/listas", None, 200),
         ("POST", "/api/lista/listas", {"nome": "Farmácia", "icone": "F", "cor": "#f2c6c2"}, 201),
         ("PATCH", "/api/lista/listas/{compras}", {"fixada": True}, 200),
         ("DELETE", "/api/lista/listas/{compras}", None, 204)]
DESEJOS = [("GET", "/api/desejos", None, 200),
           ("POST", "/api/desejos", {"titulo": "bicicleta", "lista_id": "{lista}"}, 201),
           ("PATCH", "/api/desejos/{desejo}", {"realizado": True}, 200),
           ("DELETE", "/api/desejos/{desejo}", None, 204),
           ("POST", "/api/desejos/{desejo}/anotacoes", {"texto": "https://exemplo.invalid/bici"}, 201),
           ("DELETE", "/api/desejos/{desejo}/anotacoes/{anotacao}", None, 204),
           ("PUT", "/api/desejos/{desejo}/presente", None, 200),
           ("DELETE", "/api/desejos/{desejo}/presente", None, 204),
           ("PUT", "/api/desejos/{desejo}/presente/dado", None, 200),
           ("DELETE", "/api/desejos/{desejo}/presente/dado", None, 200),
           ("GET", "/api/desejos/listas", None, 200),
           ("POST", "/api/desejos/listas", {"nome": "livros", "icone": "L", "cor": "#addcaa", "dono": None}, 201),
           ("PATCH", "/api/desejos/listas/{lista}", {"fixada": True}, 200),
           ("DELETE", "/api/desejos/listas/{lista}", None, 204)]
CALENDARIO = [("GET", "/api/calendario/dias?de=2026-01-01&ate=2026-01-02", None, 200),
              ("GET", "/api/calendario/carimbo", None, 200),
              ("GET", "/api/calendario/sem-data", None, 200),
              ("POST", "/api/calendario/itens", {"tipo": "afazer", "titulo": "regar as plantas"}, 201),
              ("PATCH", "/api/calendario/itens/{afazer}", {"de": "2026-01-02"}, 200),
              ("DELETE", "/api/calendario/itens/{afazer}", None, 200),
              ("PUT", "/api/calendario/itens/{afazer}/feito", {"ocorrencia": "2026-01-01"}, 200),
              ("DELETE", "/api/calendario/itens/{afazer}/feito?ocorrencia=2026-01-01", None, 200),
              ("POST", "/api/calendario/desfazer", {"op_id": "{afazer}"}, 200),
              ("GET", "/api/calendario/etiquetas", None, 200),
              ("POST", "/api/calendario/etiquetas", {"nome": "casa", "cor": etiquetas.CORES[0]}, 201),
              ("PATCH", "/api/calendario/etiquetas/{etiqueta}", {"nome": "lar"}, 200),
              ("DELETE", "/api/calendario/etiquetas/{etiqueta}", None, 200)]
ROTAS = ([("financas", *r) for r in FINANCAS] + [("lista", *r) for r in LISTA]
         + [("desejos", *r) for r in DESEJOS] + [("calendario", *r) for r in CALENDARIO])
IDS = [f"{metodo} {caminho}" for _, metodo, caminho, *_ in ROTAS]
PESSOAS = {"ana": ANA, "beto": BETO}


@pytest.fixture
def servidor(banco, tmp_path, monkeypatch):
    """The server with ana on finances only and beto on the list, the wishlist and the calendar, and the
    finance calls stubbed."""
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_modulos(conn, "ana", ["financas"])
        pessoas.definir_modulos(conn, "beto", ["lista", "desejos", "calendario"])
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "workspace.yaml").write_text("name: GetFinance\n", encoding="utf-8")
    monkeypatch.setenv("NINHO_WORKSPACE", str(workspace))
    monkeypatch.setattr(leitura, "transacoes", lambda *_: [])
    monkeypatch.setattr(leitura, "meses", lambda *_: [])
    monkeypatch.setattr(leitura, "resumo", lambda *_: {})
    monkeypatch.setattr(edicoes, "ler", lambda *_: {"correcoes": []})
    monkeypatch.setattr(edicoes, "historico", lambda *_: [])
    monkeypatch.setattr(edicoes, "corrigir", lambda *_: None)
    monkeypatch.setattr(edicoes, "desfazer", lambda *_: None)
    for escrita in ("salvar_categoria", "excluir_categoria", "salvar_regra", "excluir_regra", "efeito_da_regra"):
        monkeypatch.setattr(edicoes, escrita, lambda *_: None)
    monkeypatch.setattr(investimentos, "listar", lambda *_: {"holdings": [], "investido": 0.0})
    monkeypatch.setattr(investimentos, "apelidar", lambda *_: None)
    monkeypatch.setattr(investimentos, "tirar_apelido", lambda *_: None)
    monkeypatch.setattr(leitura, "conferencia_saldo", lambda *_: [])
    monkeypatch.setattr(leitura, "lancamentos_suspeitos", lambda *_: [])
    monkeypatch.setattr(edicoes, "explicacoes", lambda *_: [])
    monkeypatch.setattr(edicoes, "explicar", lambda *_: {})
    monkeypatch.setattr(edicoes, "desfazer_explicacao", lambda *_: None)
    monkeypatch.setattr(edicoes, "decisoes", lambda *_: [])
    monkeypatch.setattr(edicoes, "decidir", lambda *_: {})
    monkeypatch.setattr(edicoes, "desfazer_decisao", lambda *_: None)
    monkeypatch.setattr(revisoes, "lidos", lambda *_: set())
    monkeypatch.setattr("ninho.financas.rotas._revisar", lambda *_: None)
    monkeypatch.setattr(divisoes, "ver", lambda *_: {"saldos": [], "transacoes": []})
    monkeypatch.setattr(divisoes, "dividir", lambda *_: {})
    monkeypatch.setattr(divisoes, "desfazer", lambda *_: None)
    monkeypatch.setattr(avisos, "pendentes", lambda *_: [])
    monkeypatch.setattr(avisos, "ultima_rodada_boa", lambda *_: None)
    monkeypatch.setattr(aplicar, "pedir", lambda *_: {"run_id": RUN})
    monkeypatch.setattr(aplicar, "coletar_pela_tela", lambda *_, **__: {"run_id": RUN, "motivo": None})
    monkeypatch.setattr(edicoes, "editado_em", lambda *_: None)
    monkeypatch.setattr(extratos, "guardar", lambda *_: {"arquivo": "a.pdf"})
    monkeypatch.setattr(aplicar, "andamento", lambda *_: {"run_id": RUN, "finished_at": None})
    monkeypatch.setattr(pluggy, "aberto", contextmanager(lambda *_: (yield SimpleNamespace(connect_token=lambda *_: "token"))))
    monkeypatch.setattr(bancos, "aberto", contextmanager(lambda *_: (yield None)))
    monkeypatch.setattr(bancos, "registrar", lambda *_: {"numero": 1, "trocou": False, "novo": False})   # not new: no fetch asked
    monkeypatch.setattr(bancos, "listar", lambda *_: {"bancos": [], "atencao": False})
    monkeypatch.setattr(bancos, "parar", lambda *_: None)
    monkeypatch.setattr(bancos, "da_pessoa", lambda *_: None)   # the item, which the stubbed desconectar ignores
    monkeypatch.setattr(bancos, "desconectar", lambda *_: None)
    monkeypatch.setattr(bancos, "ligar", lambda *_: None)
    monkeypatch.setattr(bancos, "pagina", lambda *_: "https://exemplo.invalid/")
    return Cliente()


def _pedir(servidor, banco, rota, auth):
    _, metodo, caminho, corpo, _ = rota
    if "{" in caminho or "{" in str(corpo):   # an item, a wish of ana, a note, empty lists and an afazer that exist, so the route answers its own success
        with banco_do_app.aberto(banco) as conn:
            ana, beto = (pessoas.achar(conn, nome)["id"] for nome in ("ana", "beto"))
            casa = desejos.Casa({ana: "ana"}, {ana})
            da_ana = next(lista["id"] for lista in desejos.listar_listas(conn, ana, casa) if lista["dono"] == ana)
            desejo = desejos.adicionar(conn, {"titulo": "livro", "lista_id": da_ana, "anotacoes": ["capa dura"]}, ana, casa)
            lista = desejos.criar_lista(conn, {"nome": "livros", "icone": "L", "cor": "#addcaa", "dono": None},
                                               ana, casa)
            valores = {"id": itens.adicionar(conn, "leite", "ana")["id"], "desejo": desejo["id"],
                       "anotacao": desejo["anotacoes"][0]["id"], "lista": lista["id"],
                       "compras": itens.criar_lista(conn, {"nome": "Farmácia", "icone": "F", "cor": "#f2c6c2"})["id"],
                       "afazer": calendario.criar(conn, {"tipo": "afazer", "titulo": "pintar", "de": "2026-01-01", "dono": None},
                                                  beto, {beto})["id"],
                       "etiqueta": etiquetas.criar(conn, {"nome": "jardim", "cor": etiquetas.CORES[0]}, beto)["id"]}
            caminho = caminho.format(**valores)
            corpo = corpo and {k: v.format(**valores) if isinstance(v, str) else v for k, v in corpo.items()}
    if caminho.startswith("/api/financas/extratos?"):   # the upload: the raw PDF, not JSON
        return servidor.request(metodo, caminho, content=b"%PDF-1.4\n%%EOF\n", headers={"Content-Type": "application/pdf"},
                                auth=auth)
    return servidor.request(metodo, caminho, json=corpo, auth=auth, follow_redirects=False)   # the shortcut to Meu Pluggy answers a redirect


def test_a_lista_de_rotas_do_teste_e_a_do_servidor():
    """A new route of a module must join ROTAS, or it would escape the checks below."""
    modulos = [rota for rota in [*rotas_financas.routes, *rotas_lista.routes, *rotas_desejos.routes, *rotas_calendario.routes] if isinstance(rota, APIRoute)
               and rota.path.startswith(("/api/financas/", "/api/lista/", "/api/desejos", "/api/calendario/"))]
    do_servidor = sorted((rota.path, metodo) for rota in modulos for metodo in rota.methods)
    cobertas = sorted({(rota.path, metodo) for rota in modulos for _, metodo, caminho, *_ in ROTAS if metodo in rota.methods
                       and rota.path_regex.match(re.sub(r"\{\w+\}", "x", caminho.split("?")[0]))})
    assert cobertas == do_servidor
    assert len(ROTAS) == len(do_servidor)


# What a route may carry in its path: the access log keeps every path (scripts/prod/start-ninho.ps1), so an
# account's or a transaction's id goes in the body (df-zso0z, df-nn6rz).
PARAMETROS_DE_CAMINHO = {"subcategoria", "padrao", "run_id", "caminho", "id_", "anotacao_id", "lista_id"}


def test_nenhuma_rota_leva_no_caminho_um_parametro_fora_da_lista():
    """A new path parameter is a decision about the log: it joins PARAMETROS_DE_CAMINHO or goes in the body."""
    caminhos = [rota.path for rota in app.routes if hasattr(rota, "path")]
    assert {p for caminho in caminhos for p in re.findall(r"\{(\w+)", caminho)} <= PARAMETROS_DE_CAMINHO


@pytest.mark.parametrize("rota", ROTAS, ids=IDS)
@pytest.mark.parametrize("quem", ["ana", "beto"])
def test_cada_rota_responde_so_a_quem_tem_o_modulo(servidor, banco, quem, rota):
    modulo, *_, sucesso = rota
    eu = servidor.get("/api/eu", auth=PESSOAS[quem]).json()
    r = _pedir(servidor, banco, rota, PESSOAS[quem])
    if modulo in eu["modulos"]:
        assert r.status_code == sucesso, r.text
    else:
        assert r.status_code == 403, r.text
        assert modulo in r.json()["detail"]


@pytest.mark.parametrize("rota", ROTAS, ids=IDS)
@pytest.mark.parametrize("auth", [None, "ninguem", ""])
def test_cada_rota_da_401_sem_sessao(servidor, banco, auth, rota):
    r = _pedir(servidor, banco, rota, auth)
    assert r.status_code == 401
    assert "www-authenticate" not in r.headers   # nothing that makes a browser show its own box


@pytest.mark.parametrize(("quem", "modulos"), [("ana", ["financas"]), ("beto", ["lista", "desejos", "calendario"])])
def test_eu_diz_o_id_o_nome_e_os_modulos(servidor, banco, quem, modulos):
    r = servidor.get("/api/eu", auth=PESSOAS[quem])
    assert r.status_code == 200
    with banco_do_app.aberto(banco) as conn:
        pessoa = pessoas.achar(conn, quem)
    assert r.json() == {"id": pessoa["id"], "nome": quem, "modulos": modulos, "admin": False}


def test_eu_diz_quem_e_admin_e_a_rota_so_de_admin_recusa_os_demais(servidor, banco):
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_admin(conn, "ana", True)
    assert servidor.get("/api/eu", auth=ANA).json()["admin"] is True
    assert servidor.get("/api/eu", auth=BETO).json()["admin"] is False

    with banco_do_app.aberto(banco) as conn:
        ana, beto = (pessoas.achar(conn, nome) for nome in ("ana", "beto"))
    assert dependencias.exigir_admin(ana) == ana
    with pytest.raises(HTTPException) as recusa:
        dependencias.exigir_admin(beto)
    assert recusa.value.status_code == 403


def test_eu_sem_ninho_banco_e_503(servidor, monkeypatch):
    monkeypatch.delenv("NINHO_BANCO")
    assert servidor.get("/api/eu", auth=ANA).status_code == 503


def test_modulos_trocados_valem_no_pedido_seguinte(servidor, banco):
    assert servidor.get("/api/lista/itens", auth=BETO).status_code == 200
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_modulos(conn, "beto", [])
    assert servidor.get("/api/lista/itens", auth=BETO).status_code == 403
    assert servidor.get("/api/eu", auth=BETO).json()["modulos"] == []


def test_exigir_um_modulo_desconhecido_e_erro():
    with pytest.raises(ValueError, match="desconhecido"):
        dependencias.exigir("inexistente")
