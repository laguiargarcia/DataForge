"""The walking skeleton end to end (df-8x0m.23.13.6): the one command that brings it up
(scripts/dev/esqueleto.py) runs finance_demo on a scratch copy and serves ninho as a process of its
own, with a person it creates in its app database from NINHO_ESQUELETO_NOME; the test talks to it
only over HTTP, in a session of that person: it reads the month, corrects a
category (app database), applies (the engine, by its command line), follows the run and reads the
corrected category back; and it adds a shopping-list item, marks it bought and reads it back
(NINHO_BANCO, a file in the skeleton's own folder). No TestClient and no DataForge server: the four
pieces talk for real."""
import importlib.util
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import polars as pl
import pytest

from ninho import banco as banco_de_edicoes
from ninho.financas.publicadas import PUBLICADAS
from ninho.financas.regras import edicao
from ninho.servidor import app as servidor
from ninho.servidor import banco as banco_do_app
from ninho.servidor import pessoas, sessoes
from scripts import finance_workspace
from tests.ninho.conftest import ANA, BETO

ESQUELETO = Path(__file__).resolve().parents[2] / "scripts" / "dev" / "esqueleto.py"
_SUBIDA = 600       # seconds for the copy, finance_demo and the server to come up (Windows is slower)
_PARADA = 30        # seconds for a graceful stop before the process is killed


def _porta_livre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _parar(processo: subprocess.Popen) -> int:
    """Stop the skeleton the way a person does (Ctrl+C / Ctrl+Break), killing it only if it hangs."""
    if processo.poll() is None:
        processo.send_signal(signal.CTRL_BREAK_EVENT if sys.platform == "win32" else signal.SIGINT)
        try:
            processo.wait(_PARADA)
        except subprocess.TimeoutExpired:
            processo.kill()
            processo.wait(_PARADA)
    return processo.returncode


def _o_lago_e_todo_dela(http: httpx.Client, home: Path, pessoa: str) -> None:
    """The apply the skeleton ran after giving her the demo rebuilt every table: each published one with a
    person column has only her, the investment position too, so the summary of the last month has her
    investido (df-5exw.13, was df-8x0m.23.6.8.30)."""
    curated = finance_workspace.in_home(home) / "data" / "curated"
    for tabela, esquema in PUBLICADAS.items():
        if "pessoa" in esquema:
            assert pl.read_delta(str(curated / tabela))["pessoa"].unique().to_list() in ([], [pessoa]), tabela
    ultimo = pl.read_delta(str(curated / "report_investimentos"))["anomes_key"].max()
    resumo = http.get("/api/financas/resumo", params={"mes": f"{ultimo // 100}-{ultimo % 100:02d}"})
    assert resumo.status_code == 200, resumo.text
    assert resumo.json()["investido"] is not None


@pytest.fixture
def esqueleto(tmp_path):
    """The skeleton up on a free port, over a copy under tmp_path; (its base URL, its home, the process, its log)."""
    home, log = tmp_path / "home", tmp_path / "esqueleto.log"
    porta = _porta_livre()
    ambiente = {k: v for k, v in os.environ.items() if k not in ("GETFINANCE_DATA", "MERCHANT_NORM_CONFIG")}
    with log.open("w", encoding="utf-8") as saida:
        processo = subprocess.Popen(
            [sys.executable, str(ESQUELETO), "--porta", str(porta), "--home", str(home)],
            env={**ambiente, "NINHO_ESQUELETO_NOME": ANA, "PYTHONIOENCODING": "utf-8"}, stdout=saida, stderr=saida,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0)
    base = f"http://127.0.0.1:{porta}"
    try:
        prazo = time.monotonic() + _SUBIDA
        while True:
            assert processo.poll() is None, log.read_text(encoding="utf-8")[-4000:]
            try:
                httpx.get(f"{base}/", timeout=2)
                break
            except httpx.TransportError:
                assert time.monotonic() < prazo, log.read_text(encoding="utf-8")[-4000:]
                time.sleep(0.5)
        yield base, home, processo, log
    finally:
        _parar(processo)


def test_o_nome_do_esqueleto_nao_chega_ao_finance_demo_nem_ao_servidor(tmp_path, monkeypatch):
    """Its person's name is read once and taken out of the environment (finance_demo, the server
    and the jobs it starts inherit it)."""
    especificacao = importlib.util.spec_from_file_location("esqueleto_do_teste", ESQUELETO)
    modulo = importlib.util.module_from_spec(especificacao)
    especificacao.loader.exec_module(modulo)
    vistos, criada = [], []

    def preparar(home):
        vistos.append(dict(os.environ))
        return home

    monkeypatch.setattr(modulo, "preparar", preparar)
    monkeypatch.setattr(modulo, "criar_pessoa", lambda _arquivo, nome, **_: criada.append(nome))
    monkeypatch.setattr(modulo, "entregar_o_demo", lambda *_: vistos.append(dict(os.environ)))
    monkeypatch.setattr(modulo.uvicorn, "run", lambda *_, **__: vistos.append(dict(os.environ)))
    monkeypatch.setattr(signal, "signal", lambda *_: None)
    monkeypatch.setenv("NINHO_ESQUELETO_NOME", ANA)
    for nome in ("NINHO_WORKSPACE", "NINHO_BANCO"):
        monkeypatch.setenv(nome, "")   # main sets them; monkeypatch puts them back afterwards
    assert modulo.main(["--home", str(tmp_path)]) == 0
    assert criada == [ANA]
    assert len(vistos) == 3
    assert not any(variavel.startswith("NINHO_ESQUELETO_") for ambiente in vistos for variavel in ambiente)


def test_o_esqueleto_le_corrige_aplica_e_mostra_o_resultado(esqueleto):
    base, home, processo, log = esqueleto
    with httpx.Client(base_url=base, timeout=120) as http:
        assert http.get("/api/financas/edicoes").status_code == 401   # nobody in without a session
        assert http.post("/api/entrar", json={"nome": "ninguem"}).status_code == 401
        entrada = http.post("/api/entrar", json={"nome": ANA})
        assert entrada.status_code == 204, entrada.text
        # The cookie is Secure and this server is plain HTTP on the loopback (in prod HTTPS ends at
        # Tailscale), so the client would keep it to itself: it goes by hand.
        http.headers["Cookie"] = f"{sessoes.COOKIE}={entrada.cookies[sessoes.COOKIE]}"
        http.cookies.clear()
        eu = http.get("/api/eu").json()
        assert (eu["nome"], eu["modulos"]) == (ANA, ["financas", "lista", "desejos", "agenda"])
        # The demo's accounts are hers, someone the house knows (df-8x0m.23.6.8.14).
        assert eu["id"] in {p["id"] for p in http.get("/api/pessoas").json()["pessoas"]}
        assert {c["pessoa_id"] for c in http.get("/api/admin/contas").json()["contas"]} == {eu["id"]}
        _o_lago_e_todo_dela(http, home, eu["id"])
        pagina = http.get("/")
        # dist/ is not versioned (df-n8ac.56.2): a worktree that built the screens gets the page, one
        # that did not (the CI shards) gets the server's 404. The page itself is checked by
        # tests/ninho/test_telas.py on a fake build and by the telas-ninho job on the real one.
        if (servidor.TELAS / "index.html").is_file():
            assert pagina.status_code == 200
            assert "<html" in pagina.text.lower()
        else:
            assert pagina.status_code == 404

        # Read: the transactions of the synthetic run, through the domain route.
        linhas = http.get("/api/financas/transacoes").json()["transacoes"]
        assert linhas, "nenhuma transação publicada"
        alvo = linhas[0]

        # Correct: one category, saved in the app database; the published table waits for "apply".
        edicoes = http.get("/api/financas/edicoes").json()
        assert edicoes["pendente"] is False   # the skeleton applied after giving her the demo
        nova = sorted(c["subcategoria"] for c in edicoes["categorias"] if c["subcategoria"] != alvo["subcategoria"])[0]
        assert http.put("/api/financas/correcoes", json={"transacao_id": alvo["id"], "subcategoria": nova}).status_code == 200
        assert http.get("/api/financas/edicoes").json()["pendente"] is True
        antes = next(linha for linha in http.get("/api/financas/transacoes").json()["transacoes"]
                     if linha["id"] == alvo["id"])
        assert antes["subcategoria"] == alvo["subcategoria"]

        # Apply: the server asks the engine for the job and follows the run until it ends.
        pedido = http.post("/api/financas/aplicar")
        assert pedido.status_code == 202, pedido.text
        fim = http.get(f"/api/financas/aplicar/{pedido.json()['run_id']}", params={"esperar": 60})
        for _ in range(9):   # up to 10 minutes on a slow runner
            if fim.json()["finished_at"] is not None:
                break
            fim = http.get(f"/api/financas/aplicar/{pedido.json()['run_id']}", params={"esperar": 60})
        assert (fim.json()["state"], fim.json()["failed_task"]) == ("success", None), fim.text

        # The result: the published table has the corrected category and nothing is pending.
        depois = next(linha for linha in http.get("/api/financas/transacoes").json()["transacoes"]
                      if linha["id"] == alvo["id"])
        assert (depois["subcategoria"], depois["corrigida"]) == (nova, True)
        assert http.get("/api/financas/edicoes").json()["pendente"] is False

        # The list: an item there and back, in the app database the skeleton keeps in its own folder.
        criado = http.post("/api/lista/itens", json={"texto": "biscoito"})
        assert criado.status_code == 201, criado.text
        marcado = http.patch(f"/api/lista/itens/{criado.json()['id']}", json={"comprado": True})
        assert marcado.status_code == 200, marcado.text
        assert [(i["texto"], i["comprado"], i["adicionado_por"]) for i in http.get("/api/lista/itens").json()["itens"]] == [
            ("biscoito", True, ANA)]
        assert (home / "ninho.db").is_file()

    assert _parar(processo) == 0, log.read_text(encoding="utf-8")[-4000:]   # stops cleanly, nothing left up


def test_a_segunda_pessoa_do_esqueleto_so_tem_a_lista(tmp_path):
    """The screen's browser test enters as someone without finances (df-8x0m.23.6.3), and as the admin
    who opens the control panel (df-8x0m.23.6.8.9)."""
    especificacao = importlib.util.spec_from_file_location("esqueleto_da_segunda_pessoa", ESQUELETO)
    modulo = importlib.util.module_from_spec(especificacao)
    especificacao.loader.exec_module(modulo)
    arquivo = tmp_path / "ninho.db"
    modulo.criar_pessoa(arquivo, "ana", admin=True)
    modulo.criar_pessoa(arquivo, "beto", modulos=("lista",))
    with modulo.banco.aberto(arquivo) as conn:
        assert {p["nome"]: (p["modulos"], p["admin"]) for p in modulo.pessoas.listar(conn)} == {
            "ana": (list(modulo.pessoas.MODULOS), True), "beto": (["lista"], False)}
    modulo.criar_pessoa(arquivo, "ana")   # run again without the mark: it goes
    with modulo.banco.aberto(arquivo) as conn:
        assert [p["admin"] for p in modulo.pessoas.listar(conn) if p["nome"] == "ana"] == [False]



def _main_sem_subir(tmp_path, monkeypatch, nome: str):
    """esqueleto.main with the copy, the server and the signals stubbed out; (the module, the people it created)."""
    especificacao = importlib.util.spec_from_file_location(nome, ESQUELETO)
    modulo = importlib.util.module_from_spec(especificacao)
    especificacao.loader.exec_module(modulo)
    criadas = []
    monkeypatch.setattr(modulo, "preparar", lambda home: home)
    monkeypatch.setattr(modulo, "criar_pessoa",
                        lambda _arquivo, nome, modulos=modulo.pessoas.MODULOS, *, admin=False:
                        criadas.append((nome, modulos, admin)))
    monkeypatch.setattr(modulo, "entregar_o_demo", lambda workspace, arquivo: criadas.append(("entregue", workspace, arquivo)))
    monkeypatch.setattr(modulo.uvicorn, "run", lambda *_, **__: None)
    monkeypatch.setattr(signal, "signal", lambda *_: None)
    monkeypatch.setenv("NINHO_ESQUELETO_NOME", ANA)
    for variavel in ("NINHO_WORKSPACE", "NINHO_BANCO"):
        monkeypatch.setenv(variavel, "")   # main sets them; monkeypatch puts them back afterwards
    return modulo, criadas


def test_as_outras_pessoas_do_esqueleto_tem_um_modulo_cada(tmp_path, monkeypatch):
    """beto only has the list and caio only the wishlist: the browser test's surprise gift needs a
    second person with ``desejos`` (df-8x0m.23.23.2)."""
    modulo, criadas = _main_sem_subir(tmp_path, monkeypatch, "esqueleto_das_outras_pessoas")
    monkeypatch.setenv("NINHO_ESQUELETO_NOME_LISTA", BETO)
    monkeypatch.setenv("NINHO_ESQUELETO_NOME_DESEJOS", "caio")
    assert modulo.main(["--home", str(tmp_path)]) == 0
    assert criadas == [(ANA, modulo.pessoas.MODULOS, True), (BETO, ("lista",), False), ("caio", ("desejos",), False),
                       ("entregue", tmp_path, tmp_path / "ninho.db")]   # the demo, once every person exists
    assert not any(v.startswith("NINHO_ESQUELETO_") for v in os.environ)


def test_a_pessoa_da_agenda_tem_so_a_agenda(tmp_path, monkeypatch):
    """The agenda screen's browser test uses a person who has only that module (df-8x0m.23.21.6)."""
    modulo, criadas = _main_sem_subir(tmp_path, monkeypatch, "esqueleto_com_agenda")
    monkeypatch.setenv("NINHO_ESQUELETO_NOME_AGENDA", "dani")
    assert modulo.main(["--home", str(tmp_path)]) == 0
    assert criadas == [(ANA, modulo.pessoas.MODULOS, True), ("dani", ("agenda",), False),
                       ("entregue", tmp_path, tmp_path / "ninho.db")]


@pytest.mark.parametrize("caso", [
    ("NINHO_ESQUELETO_NOME", "", "defina NINHO_ESQUELETO_NOME"), ("NINHO_ESQUELETO_NOME_LISTA", "a\tb", "o nome não pode ter tab")])
def test_um_nome_que_falta_ou_nao_vale_para_antes_da_copia(tmp_path, monkeypatch, capsys, caso):
    variavel, valor, erro = caso
    modulo, criadas = _main_sem_subir(tmp_path, monkeypatch, "esqueleto_com_nome_ruim")
    monkeypatch.setenv(variavel, valor)
    with pytest.raises(SystemExit):
        modulo.main(["--home", str(tmp_path)])
    assert erro in capsys.readouterr().err
    assert criadas == []


def test_o_esqueleto_da_o_demo_a_quem_tem_financas_e_aplica(cliente, workspace, banco):
    """df-8x0m.23.6.8.14: after the skeleton, the demo's accounts and dictionary are one person's, a
    person the house lists, and the published tables carry her with nothing pending."""
    especificacao = importlib.util.spec_from_file_location("esqueleto_que_entrega", ESQUELETO)
    modulo = importlib.util.module_from_spec(especificacao)
    especificacao.loader.exec_module(modulo)
    with banco_do_app.aberto(banco) as conn:
        pessoas.definir_admin(conn, "ana", True)
        ana = next(p["id"] for p in pessoas.listar(conn) if p["nome"] == "ana")

    modulo.entregar_o_demo(workspace, banco)

    conn = edicao.abrir_leitura(banco_de_edicoes.caminho(workspace))
    try:
        assert (edicao.dono_unico(conn), set(edicao.ler_donos(conn).values())) == (ana, {ana})
        assert edicao.ler_dicionario(conn, ana).height > 0
    finally:
        conn.close()
    classificadas = pl.read_delta(str(workspace / "data" / "curated" / "fact_transaction_classified"))
    assert classificadas.height > 0
    assert classificadas["pessoa"].unique().to_list() == [ana]

    assert ana in {p["id"] for p in cliente.get("/api/pessoas", auth=ANA).json()["pessoas"]}
    contas = cliente.get("/api/admin/contas", auth=ANA).json()["contas"]
    assert contas
    assert {c["pessoa_id"] for c in contas} == {ana}
    assert cliente.get("/api/financas/edicoes", auth=ANA).json()["pendente"] is False
