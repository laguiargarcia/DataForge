"""The screen (df-8x0m.23.13.5): the server hands out the built page of ninho/telas and its files to
anyone, logged in or not: they hold no data and "Quem é você?" is part of them (df-szrn9).
Nothing outside the built folder is handed out, and the data stays behind the session."""
import logging

import pytest
from fastapi.testclient import TestClient

from ninho.servidor import app as servidor
from tests.ninho.conftest import AUTH, Cliente


@pytest.fixture
def telas(tmp_path, banco, monkeypatch):
    """The server with a small built screen of its own, and a file beside it that must stay out."""
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><p>tela</p>", encoding="utf-8")
    (dist / "assets" / "tela.js").write_text("console.log('tela')", encoding="utf-8")
    (dist / "sw.js").write_text("// service worker", encoding="utf-8")
    (dist / "calendario").mkdir()
    (dist / "calendario" / "index.html").write_text("<!doctype html><p>calendário</p>", encoding="utf-8")
    (dist / "calendario" / "app.webmanifest").write_text("{}", encoding="utf-8")
    for lado in ("64", "180"):
        (dist / f"icone-{lado}.png").write_bytes(b"\x89PNG icone " + lado.encode())
    (tmp_path / "segredo.txt").write_text("fora da tela", encoding="utf-8")
    monkeypatch.setattr(servidor, "TELAS", dist)
    return Cliente(servidor.app)


@pytest.mark.parametrize("caminho", ["/", "/index.html", "/assets/tela.js", "/icone-64.png", "/icone-180.png",
                                     "/calendario/", "/calendario/app.webmanifest"])
def test_a_tela_abre_sem_login(telas, caminho):
    """\"Quem é você?\" is in the page, and Safari asks for the home-screen icon without cookies
    (df-8x0m.23.29)."""
    assert telas.get(caminho).status_code == 200


def test_a_tela_abre_sem_o_banco_do_app(telas, monkeypatch):
    monkeypatch.delenv("NINHO_BANCO")
    assert telas.get("/").status_code == 200


def test_a_pagina_vem_na_raiz_sem_cache(telas):
    r = telas.get("/")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert "<p>tela</p>" in r.text
    assert r.headers["cache-control"] == "no-cache"   # a new build is seen at the next load


def test_o_service_worker_vem_da_raiz_sem_cache_e_os_outros_arquivos_nao(telas):
    """The service worker lists the files of the build (df-4x4ht.5): a cached one would hide a new version."""
    r = telas.get("/sw.js")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith(("text/javascript", "application/javascript"))
    assert r.headers["cache-control"] == "no-cache"
    assert "cache-control" not in telas.get("/assets/tela.js").headers


def test_a_pagina_do_calendario_vem_no_endereco_dela_sem_cache(telas):
    """The calendar is a second page of the same build, with a shell of its own (df-8j22x.17)."""
    r = telas.get("/calendario/")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert "<p>calendário</p>" in r.text
    assert r.headers["cache-control"] == "no-cache"


def test_o_calendario_sem_a_barra_do_fim_leva_ao_endereco_com_ela(telas):
    """The page asks for its icons beside itself: without the bar they would be the ninho's. The address answered
    has no host, so it holds behind the HTTPS of the private network."""
    r = telas.get("/calendario", follow_redirects=False)
    assert r.status_code == 307
    assert r.headers["location"] == "/calendario/"


def test_sem_a_pagina_do_calendario_no_build_o_endereco_e_404(telas):
    (servidor.TELAS / "calendario" / "index.html").unlink()
    assert telas.get("/calendario/").status_code == 404


def test_os_arquivos_da_tela_vem_com_o_tipo_certo(telas):
    assert "javascript" in telas.get("/assets/tela.js").headers["content-type"]
    assert telas.get("/icone-180.png").headers["content-type"] == "image/png"
    assert telas.get("/calendario/app.webmanifest").headers["content-type"] == "application/manifest+json"


@pytest.mark.parametrize("caminho", ["/assets/nao-existe.js", "/assets", "/assets/", "/calendario/nao-existe", "/%2E%2E/segredo.txt",
                                     "/assets/%2E%2E/%2E%2E/segredo.txt", "/api/financas/nao-existe",
                                     "/icone-..%2Fsegredo.txt.png", "/a%00b"])
@pytest.mark.parametrize("auth", [None, AUTH])
def test_fora_dos_arquivos_da_tela_e_404(telas, caminho, auth):
    r = telas.get(caminho, auth=auth)
    assert r.status_code == 404
    assert "fora da tela" not in r.text


@pytest.mark.parametrize("caminho", ["/docs", "/redoc", "/openapi.json"])
def test_o_mapa_das_rotas_nao_e_servido(telas, caminho):
    """FastAPI's own pages would list every route to anyone (df-d7s5)."""
    assert telas.get(caminho).status_code == 404


def test_os_dados_seguem_atras_da_sessao(telas):
    assert telas.get("/api/eu").status_code == 401
    assert telas.get("/api/financas/edicoes").status_code == 401


def test_as_rotas_seguem_respondendo_antes_da_tela(telas, monkeypatch, tmp_path):
    monkeypatch.setenv("NINHO_WORKSPACE", str(tmp_path / "nao-e-workspace"))
    assert telas.get("/api/financas/edicoes", auth=AUTH).status_code == 503


def test_o_log_de_acesso_nao_guarda_o_id_do_item_que_vem_no_endereco_da_volta_do_banco(telas, caplog):
    """On a phone the bank's login comes back as GET /?itemId=<id> (df-qrc49.10): the line is logged, the id is not."""
    item = "aaaaaaaa-0000-4000-8000-000000000001"   # invented
    acesso = logging.getLogger("uvicorn.access")
    with TestClient(servidor.app), caplog.at_level(logging.INFO, logger="uvicorn.access"):   # the start puts the filter
        for endereco in (f"/?itemId={item}", f"/?tela=financas&itemId={item}&x=1"):
            acesso.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:1", "GET", endereco, "1.1", 200)
    assert [r.getMessage() for r in caplog.records if r.name == "uvicorn.access"] == [
        '127.0.0.1:1 - "GET /?itemId=... HTTP/1.1" 200',
        '127.0.0.1:1 - "GET /?tela=financas&itemId=...&x=1 HTTP/1.1" 200',
    ]
