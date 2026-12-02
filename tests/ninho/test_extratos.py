"""The statement PDFs through the server (df-8x0m.23.19.8): the upload, its refusals, the list per
person, and the ``extrato`` job asked of the engine by its command line. Only a made-up minimal PDF."""
import os
import time
import uuid

import pytest

from ninho.financas import aplicar, extratos
from ninho.servidor import banco as banco_do_app
from ninho.servidor import pessoas
from tests.ninho.conftest import ANA, AUTH, BETO

ROTA = "/api/financas/extratos"
PDF_TIPO = {"Content-Type": "application/pdf"}


def _pdf(marca: str = "um") -> bytes:
    """A minimal made-up PDF: the header and the end marker are all the server checks."""
    return f"%PDF-1.4\n% extrato falso {marca}\n%%EOF\n".encode()


def _enviar(cliente, nome="extrato-2026-01.pdf", corpo=None, auth=AUTH, cabecalhos=PDF_TIPO):
    return cliente.post(ROTA, params={"nome": nome}, content=_pdf() if corpo is None else corpo,
                        headers=cabecalhos, auth=auth)


def _trocar_job(workspace, script="print('lido')\n") -> None:
    """Make the extrato job one task that runs `script`, so the test needs no statements."""
    (workspace / "scripts" / "t_extrato.py").write_text(script, encoding="utf-8")
    (workspace / "jobs" / "extrato" / "job.yaml").write_text(
        "name: extrato\ntasks:\n  - name: t\n    retry: {attempts: 1, delay_seconds: 0}\n    script: t_extrato.py\n",
        encoding="utf-8")


@pytest.fixture
def pasta(banco):
    return banco.parent / "extratos"


def test_envio_aceito_guarda_o_pdf_ao_lado_do_banco_e_pede_o_job_que_chega_a_sucesso(cliente, workspace, pasta):
    _trocar_job(workspace)
    r = _enviar(cliente)
    assert r.status_code == 201, r.text
    assert (pasta / "extrato-2026-01.pdf").read_bytes() == _pdf()
    assert [p.name for p in pasta.iterdir()] == ["extrato-2026-01.pdf"]   # no temporary is left
    assert r.json()["execucao"]["job"] == "extrato"
    assert r.json()["aviso"] is None
    fim = cliente.get(f"{ROTA}/{r.json()['execucao']['run_id']}", params={"esperar": 60}, auth=AUTH)
    assert (fim.status_code, fim.json()["state"]) == (200, "success")


def test_a_lista_traz_so_os_enviados_da_pessoa_logada(cliente, workspace, banco):
    _trocar_job(workspace)
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_modulos(conn, "beto", ["financas"])
    assert _enviar(cliente, "da-ana.pdf", _pdf("a")).status_code == 201
    assert _enviar(cliente, "do-beto.pdf", _pdf("b"), auth=BETO).status_code == 201
    da_ana = cliente.get(ROTA, auth=ANA).json()["arquivos"]
    do_beto = cliente.get(ROTA, auth=BETO).json()["arquivos"]
    assert [a["arquivo"] for a in da_ana] == ["da-ana.pdf"]
    assert [a["arquivo"] for a in do_beto] == ["do-beto.pdf"]
    assert da_ana[0]["tamanho"] == len(_pdf("a"))


def test_lista_vazia_sem_pasta_e_nao_cria_a_pasta(cliente, pasta):
    assert cliente.get(ROTA, auth=AUTH).json() == {"arquivos": []}
    assert not pasta.exists()


def test_sem_login_e_401(cliente):
    assert cliente.get(ROTA).status_code == 401
    assert cliente.post(ROTA, params={"nome": "a.pdf"}, content=_pdf(), headers=PDF_TIPO).status_code == 401
    assert cliente.post(f"{ROTA}/job").status_code == 401
    assert cliente.get(f"{ROTA}/{uuid.uuid4()}").status_code == 401


def test_quem_nao_tem_financas_e_403(cliente):
    assert _enviar(cliente, auth=BETO).status_code == 403
    assert cliente.get(ROTA, auth=BETO).status_code == 403


@pytest.mark.parametrize("nome", ["../fora.pdf", "a/b.pdf", "a\\b.pdf", "..pdf", "a..b.pdf", ".oculto.pdf", "sem-extensao",
                                  "texto.txt", "CON.pdf", " a.pdf", "a.pdf ", "x" * 200 + ".pdf", "", "/etc/passwd.pdf",
                                  "C:\\x.pdf", "a\x00.pdf"])
def test_nome_que_poderia_ser_caminho_e_recusado_e_nada_e_escrito(cliente, pasta, banco, nome):
    r = _enviar(cliente, nome)
    assert r.status_code == 422, r.text
    assert not pasta.exists()
    assert not (banco.parent.parent / "fora.pdf").exists()


def test_sem_o_nome_e_422(cliente):
    assert cliente.post(ROTA, content=_pdf(), headers=PDF_TIPO, auth=AUTH).status_code == 422


@pytest.mark.parametrize("cabecalhos", [{}, {"Content-Type": "text/plain"}, {"Content-Type": "multipart/form-data; boundary=x"}])
def test_tipo_que_nao_e_pdf_e_415(cliente, cabecalhos):
    assert _enviar(cliente, cabecalhos=cabecalhos).status_code == 415


@pytest.mark.parametrize("corpo", [b"", b"nao sou um pdf", b"%PDF-1.4\nsem fim", b"<html>%PDF-</html>\n%%EOF"])
def test_conteudo_que_nao_e_pdf_e_422_e_nao_deixa_nada(cliente, pasta, corpo):
    r = _enviar(cliente, corpo=corpo)
    assert r.status_code == 422, r.text
    assert list(pasta.iterdir()) == []   # the temporary is gone too


def test_corpo_acima_do_limite_e_413_pelo_tamanho_dito_sem_ler_o_corpo(cliente, pasta, monkeypatch):
    monkeypatch.setattr(extratos, "LIMITE", 100)
    r = _enviar(cliente, corpo=_pdf() + b"x" * 200)
    assert r.status_code == 413, r.text
    assert list(pasta.iterdir()) == []


def test_corpo_acima_do_limite_sem_tamanho_dito_e_413_ao_ler(cliente, pasta, monkeypatch):
    monkeypatch.setattr(extratos, "LIMITE", 100)

    def partes():
        for _ in range(10):
            yield b"%PDF-" + b"x" * 50

    r = cliente.post(ROTA, params={"nome": "a.pdf"}, content=partes(), headers=PDF_TIPO, auth=AUTH)   # chunked, no length
    assert r.status_code == 413, r.text
    assert list(pasta.iterdir()) == []


def test_mesmo_conteudo_com_outro_nome_e_409(cliente, workspace, pasta):
    _trocar_job(workspace)
    assert _enviar(cliente, "a.pdf").status_code == 201
    r = _enviar(cliente, "b.pdf")
    assert r.status_code == 409
    assert [p.name for p in pasta.iterdir()] == ["a.pdf"]


def test_mesmo_nome_com_outro_conteudo_e_409_e_nao_sobrescreve(cliente, workspace, pasta):
    _trocar_job(workspace)
    assert _enviar(cliente, "a.pdf", _pdf("1")).status_code == 201
    assert _enviar(cliente, "a.pdf", _pdf("2")).status_code == 409
    assert (pasta / "a.pdf").read_bytes() == _pdf("1")
    assert [p.name for p in pasta.iterdir()] == ["a.pdf"]


def test_o_temporario_de_um_envio_morto_e_apagado_no_envio_seguinte(cliente, workspace, pasta):
    _trocar_job(workspace)
    pasta.mkdir()
    velho, novo = pasta / ".subindo-velho.parcial", pasta / ".subindo-novo.parcial"
    velho.write_bytes(b"x")
    novo.write_bytes(b"x")
    antigo = time.time() - extratos.VIDA_PARCIAL - 60
    os.utime(velho, (antigo, antigo))
    assert _enviar(cliente).status_code == 201
    assert not velho.exists()
    assert novo.exists()


def test_o_pdf_so_aparece_inteiro(cliente, workspace, pasta, monkeypatch):
    """While the body streams, no *.pdf exists in the folder: the job never reads half a PDF."""
    _trocar_job(workspace)
    vistos = []

    def partes():
        yield b"%PDF-1.4\n"
        vistos.append(sorted(p.name for p in pasta.iterdir() if p.suffix == ".pdf"))
        yield b"%%EOF\n"

    r = cliente.post(ROTA, params={"nome": "a.pdf"}, content=partes(), headers=PDF_TIPO, auth=AUTH)
    assert r.status_code == 201, r.text
    assert vistos == [[]]


def test_sem_o_banco_o_envio_e_503(cliente, monkeypatch):
    monkeypatch.setattr(banco_do_app, "caminho", lambda: (_ for _ in ()).throw(banco_do_app.SemBanco("sem banco")))
    assert _enviar(cliente, auth=None).status_code in (401, 503)


def test_sem_o_motor_o_pdf_fica_e_a_resposta_e_502_dizendo_isso(cliente, pasta, tmp_path, monkeypatch):
    monkeypatch.setenv("NINHO_DATAFORGE", str(tmp_path / "nao-existe"))
    r = _enviar(cliente)
    assert r.status_code == 502
    assert "foi guardado como extrato-2026-01.pdf" in r.json()["detail"]
    assert str(tmp_path) not in r.text
    assert (pasta / "extrato-2026-01.pdf").is_file()


def test_com_outro_job_rodando_o_pdf_fica_e_a_resposta_diz_que_nao_pediu_o_job(cliente, workspace, pasta, monkeypatch):
    monkeypatch.setattr(aplicar, "_chamar", lambda *a, **k: (3, {"state": "refused", "held_by": {"job": "finance_daily"}}))
    r = _enviar(cliente)
    assert r.status_code == 201, r.text
    assert r.json()["execucao"] is None
    assert "finance_daily" in r.json()["aviso"]
    assert (pasta / "extrato-2026-01.pdf").is_file()
    assert cliente.post(f"{ROTA}/job", auth=AUTH).status_code == 409


def test_pedir_o_job_de_novo_devolve_a_execucao(cliente, workspace):
    _trocar_job(workspace)
    r = cliente.post(f"{ROTA}/job", auth=AUTH)
    assert r.status_code == 202, r.text
    assert r.json()["job"] == "extrato"
    fim = cliente.get(f"{ROTA}/{r.json()['run_id']}", params={"esperar": 60}, auth=AUTH)
    assert fim.json()["state"] == "success"


def test_andamento_de_id_desconhecido_e_404_e_o_que_nao_e_uuid_e_422(cliente):
    assert cliente.get(f"{ROTA}/{uuid.uuid4()}", auth=AUTH).status_code == 404
    assert cliente.get(f"{ROTA}/--help", auth=AUTH).status_code == 422
