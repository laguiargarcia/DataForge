"""Shared by the ninho tests: the GetFinance workspace after the synthetic run, delivered to ana, and an
app database with two invented people: ana, with every module, and beto, with the list and the wishlist."""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ninho import banco as banco_de_edicoes
from ninho.financas import edicoes
from ninho.servidor import banco as banco_do_app
from ninho.servidor import pessoas, sessoes
from ninho.servidor.app import app
from scripts import finance_workspace

WORKSPACE = Path(__file__).resolve().parents[2] / finance_workspace.FOLDER
ANA = ("ana", "senha-falsa-da-ana")
BETO = ("beto", "senha-falsa-do-beto")
AUTH = ANA
MODULOS = {"ana": ["financas", "lista", "desejos"], "beto": ["lista", "desejos"]}
# Fixed ids, so the synthetic run built once for the whole test run carries ana as the owner of its rows.
IDS = {"ana": "p-ana-falsa", "beto": "p-beto-falso"}
ESPERA_DO_DEMO = 900   # seconds a worker waits for the one that runs finance_demo: more than rodar_job's own 600, so a job that times out is what the waiters report


class Cliente(TestClient):
    """The server as a browser sees it, over HTTPS (the session cookie is ``Secure``). ``auth=(name,
    password)`` on a request means "asked by this person": the client logs in at ``/api/entrar`` the
    first time it sees the pair and sends that session's cookie; a pair the server refuses leaves the
    request without a session, like anyone who never logged in. Its own cookie jar is never used, so
    a request without ``auth`` carries no session."""

    def __init__(self, servidor=app):
        super().__init__(servidor, base_url="https://testserver")
        self.sessoes: dict[tuple[str, str], str | None] = {}

    def entrar(self, nome: str, senha: str) -> str | None:
        """The token of a new session of the person, or None when the server refuses the login."""
        r = super().request("POST", "/api/entrar", json={"nome": nome, "senha": senha})
        self.cookies.clear()
        return r.cookies.get(sessoes.COOKIE)

    def request(self, method, url, *, auth=None, headers=None, **kwargs):
        cabecalhos = dict(headers or {})
        if isinstance(auth, tuple):   # httpx hands its own marker when the call gives none
            if auth not in self.sessoes:
                self.sessoes[auth] = self.entrar(*auth)
            if self.sessoes[auth]:
                cabecalhos["Cookie"] = f"{sessoes.COOKIE}={self.sessoes[auth]}"
        resposta = super().request(method, url, headers=cabecalhos, **kwargs)
        self.cookies.clear()
        return resposta


def rodar_job(home: Path, job: str) -> None:
    """`dataforge run GetFinance <job>` with <home> as DATAFORGE_HOME, as a process of its own."""
    env = {k: v for k, v in os.environ.items() if k not in ("GETFINANCE_DATA", "MERCHANT_NORM_CONFIG")}
    env["DATAFORGE_HOME"] = str(home)
    result = subprocess.run([sys.executable, "-m", "dataforge", "run", finance_workspace.NAME, job],
                            cwd=home, env=env, capture_output=True, text=True, encoding="utf-8",
                            timeout=600, check=False)
    assert result.returncode == 0, result.stdout[-4000:] + result.stderr[-2000:]


def rodar_demo_uma_vez(pasta: Path) -> Path:
    """The scratch DATAFORGE_HOME with the GetFinance workspace after the synthetic run, built once
    under <pasta> however many processes ask for it (df-n8ac.75).

    Under pytest-xdist every worker has a session of its own, and each one ran ``finance_demo``: on
    the Windows runner that was 16 to 26 s per worker, all at the same time. The first process to
    make the lock folder builds; the others wait for the marker file it writes at the end, and fail
    with it when its run fails.
    """
    home, trava = pasta / "demo-home", pasta / "demo-home.trava"
    pronto, falhou = pasta / "demo-home.pronto", pasta / "demo-home.falhou"
    try:
        trava.mkdir(parents=True)
    except FileExistsError:
        limite = time.monotonic() + ESPERA_DO_DEMO
        while not pronto.exists():
            assert not falhou.exists(), f"o finance_demo falhou no processo que o rodou: {falhou.read_text(encoding='utf-8')}"
            assert time.monotonic() < limite, f"{trava}: quem roda o finance_demo não terminou em {ESPERA_DO_DEMO} s"
            time.sleep(0.2)
        return home
    try:
        shutil.copytree(WORKSPACE, finance_workspace.in_home(home),
                        ignore=shutil.ignore_patterns("data", "tests", "apps", ".pytest_cache", "__pycache__"))
        montar_demo(home)
    except BaseException as erro:
        rascunho = pasta / "demo-home.falhou.tmp"
        rascunho.write_text(repr(erro)[:2000], encoding="utf-8")
        rascunho.replace(falhou)   # whole or absent: a waiter never reads an empty reason
        raise
    pronto.touch()
    return home


def montar_demo(home: Path) -> None:
    """``finance_demo`` under <home>, run again once the demo is ana's, so her id is on every row of the
    lake (the routes answer each person her own rows, df-8x0m.23.6.8.8). The second run, not the apply
    the skeleton uses (``scripts/dev/esqueleto.py::entregar_o_demo``), only for ``report_investimentos``:
    the apply does not run ``fact_investment_position``, so the position, and the summary's ``investido``,
    keep the old owner (df-8x0m.23.6.8.22); the seed it runs again changes nothing in a database that has rows. The edits database is then put back
    as the first seed left it, with the placeholder owner, so the tests of the adoption still find it;
    ana's first request adopts it again, the same edits the lake was classified with."""
    rodar_job(home, "finance_demo")
    workspace = finance_workspace.in_home(home)
    arquivo = banco_de_edicoes.caminho(workspace)
    semente = arquivo.read_bytes()
    with edicoes.aberto(workspace, [IDS["ana"]]):   # opening with the list is what adopts
        pass
    rodar_job(home, "finance_demo")
    arquivo.write_bytes(semente)


def pasta_da_execucao(base: Path) -> Path:
    """The folder every process of one test run shares, given this process's base temp folder:
    pytest-xdist gives each worker a folder of its own inside the controller's."""
    return base.parent if os.environ.get("PYTEST_XDIST_WORKER") else base


@pytest.fixture(scope="session")
def workspace_demo(tmp_path_factory):
    """A copy of the GetFinance workspace after the synthetic run, under a scratch DATAFORGE_HOME.
    Shared by the whole session: a test that writes takes its own copy of it. Each xdist worker has
    its own copy of the one run of the test run (the workers' temp folders share a parent)."""
    feito = rodar_demo_uma_vez(pasta_da_execucao(tmp_path_factory.getbasetemp()))
    home = tmp_path_factory.mktemp("home")
    shutil.copytree(feito, home, dirs_exist_ok=True)
    return finance_workspace.in_home(home)


@pytest.fixture
def workspace(workspace_demo, tmp_path):
    """A test's own copy of the synthetic run, for tests that write edits or run a job."""
    home = tmp_path / "home"
    shutil.copytree(workspace_demo.parents[1], home, dirs_exist_ok=True)
    return finance_workspace.in_home(home)


@pytest.fixture(autouse=True)
def custo_baixo(monkeypatch):
    """A cheap scrypt, so a login costs nothing; test_pessoas puts the real one back where it needs it."""
    monkeypatch.setattr(pessoas, "_N", 2**4)
    monkeypatch.setattr(pessoas, "_P", 1)


def com_ana_e_beto(arquivo: Path) -> Path:
    """<arquivo> as the app database (created when missing), with ana and beto able to log in."""
    with banco_do_app.aberto(arquivo) as conn:
        for nome, senha in (ANA, BETO):
            criada = pessoas.criar(conn, nome, senha, MODULOS[nome])
            with conn:
                conn.execute("UPDATE pessoas SET id = ? WHERE id = ?", (IDS[nome], criada["id"]))
    return arquivo


@pytest.fixture
def banco(tmp_path, monkeypatch):
    """The app database of the test (NINHO_BANCO), with ana and beto in it."""
    arquivo = com_ana_e_beto(tmp_path / "ninho.db")
    monkeypatch.setenv("NINHO_BANCO", str(arquivo))
    return arquivo


@pytest.fixture
def cliente(workspace, banco, monkeypatch):
    """The server on the test's own workspace copy, with ana and beto able to log in."""
    monkeypatch.setenv("NINHO_WORKSPACE", str(workspace))
    for nome in ("GETFINANCE_DATA", "MERCHANT_NORM_CONFIG"):   # never reach a job the server starts
        monkeypatch.delenv(nome, raising=False)
    return Cliente()
