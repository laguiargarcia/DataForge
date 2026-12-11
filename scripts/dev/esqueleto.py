"""Bring the ninho walking skeleton up with one command (df-8x0m.23.13.6): copy the GetFinance
workspace to a scratch home, run the synthetic job (finance_demo) there with DataForge, and serve the
ninho server (routes and screen) over that copy. Never the checkout's own workspace, never real data.
The app database (NINHO_BANCO: the people, the shopping list) is a file in the same folder,
<home>/ninho.db, and gets one person with every module and the admin mark (the control panel's
accounts, df-8x0m.23.6.8.9), whose name and password come from
NINHO_ESQUELETO_NOME and NINHO_ESQUELETO_SENHA: the login the server asks for. They are read only
here and taken out of the environment, so neither finance_demo nor the server sees them. Run again
on the same --home, the person gets that password, every module and the admin mark. Other people, each with one
module, are created when both their variables are set (_OUTRAS): NINHO_ESQUELETO_NOME_LISTA and
NINHO_ESQUELETO_SENHA_LISTA, the shopping list only (the screen's browser test uses it to see the bar
of someone without finances); NINHO_ESQUELETO_NOME_DESEJOS and NINHO_ESQUELETO_SENHA_DESEJOS, the
wishlist only (a second person who marks the surprise gift on the first one's wish);
NINHO_ESQUELETO_NOME_AGENDA and NINHO_ESQUELETO_SENHA_AGENDA, the agenda only (the screen's browser test
reads its events through a mocked route). NINHO_ESQUELETO_MODULOS (names split by commas) narrows the
first person's modules: the browser test of the bar of the admin leaves the agenda out, because six
items do not fit the bar of a small iPhone (df-8x0m.23.21.6).

finance_demo seeds the dictionary and gives the synthetic accounts to the placeholder owner
(config/edicao/donos.csv); once the people exist the skeleton hands both to the one person with the
finance module (the adoption the server would do on its first read) and runs the apply job, so the
published tables carry her and nothing shows pending (df-8x0m.23.6.8.14).

Used by hand, by the end-to-end test (tests/ninho/test_esqueleto.py) and by the screen's browser test
(ninho/telas/playwright.config.ts).

Usage: NINHO_ESQUELETO_NOME=<a name> NINHO_ESQUELETO_SENHA=<a password> python scripts/dev/esqueleto.py
       [--endereco 127.0.0.1] [--porta 8100] [--home <folder>]

Without --home the copy lives in a temporary folder, removed when the server stops (Ctrl+C, SIGTERM,
or Ctrl+Break on Windows). With --home it goes there and stays.
"""
import argparse
import os
import shutil
import signal
import subprocess
import sys
import tempfile
from contextlib import nullcontext
from pathlib import Path

import uvicorn

from ninho.financas import aplicar, edicoes
from ninho.servidor import banco, pessoas
from ninho.servidor.app import app

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # scripts/: finance_workspace

import finance_workspace

RAIZ = Path(__file__).resolve().parents[2]
WORKSPACE = RAIZ / finance_workspace.FOLDER
# Never reach a job the server starts: they point the pipeline at real data.
_FORA = ("GETFINANCE_DATA", "MERCHANT_NORM_CONFIG")
# The skeleton's other people: the suffix of their two variables and their one module.
_OUTRAS = (("_LISTA", ("lista",)), ("_DESEJOS", ("desejos",)), ("_AGENDA", ("agenda",)))


def _rodar(home: Path, job: str) -> None:
    """`dataforge run GetFinance <job>` with <home> as DATAFORGE_HOME; its output goes to stderr."""
    subprocess.run([sys.executable, "-m", "dataforge", "run", finance_workspace.NAME, job], cwd=home,
                   env={**os.environ, "DATAFORGE_HOME": str(home)}, stdout=sys.stderr, check=True)


def preparar(home: Path) -> Path:
    """The GetFinance workspace copied under <home>/workspaces, after finance_demo ran there."""
    copia = finance_workspace.in_home(home)
    shutil.copytree(WORKSPACE, copia,
                    ignore=shutil.ignore_patterns("data", "tests", ".pytest_cache", "__pycache__"))
    _rodar(home, "finance_demo")
    return copia


def entregar_o_demo(workspace: Path, arquivo: Path) -> None:
    """The demo's edits and accounts, seeded for the placeholder owner, become the one person with the
    finance module in the app database at <arquivo>, and the apply job stamps her on the published
    tables. The seed has version 0, so the adoption alone leaves her version equal to the applied one:
    nothing would show pending while the tables still said the placeholder."""
    with banco.aberto(arquivo) as conn:
        financistas = [p["id"] for p in pessoas.listar(conn) if "financas" in p["modulos"]]
    with edicoes.aberto(workspace, financistas):   # opening with the list is what adopts
        pass
    _rodar(workspace.parents[1], aplicar.JOB)


def criar_pessoa(arquivo: Path, nome: str, senha: str, modulos: tuple[str, ...] = pessoas.MODULOS, *,
                 admin: bool = False) -> None:
    """A person of the skeleton in the app database at <arquivo>, with <senha> and <modulos> (every
    module unless told), and the admin mark when <admin>."""
    with banco.aberto(arquivo) as conn:
        if pessoas.existe(conn, nome):
            pessoas.trocar_senha(conn, nome, senha)
            pessoas.definir_modulos(conn, nome, list(modulos))
        else:
            pessoas.criar(conn, nome, senha, list(modulos))
        pessoas.definir_admin(conn, nome, admin)


def _parar(*_) -> None:
    """Stop by unwinding, with exit code 0, so the temporary copy is removed: uvicorn re-raises the
    signal it caught after shutting down, and the default handlers would end the process on the spot
    (SIGTERM) or with a traceback (SIGINT)."""
    raise SystemExit(0)


def _logins(parser: argparse.ArgumentParser) -> tuple[tuple[str, str], tuple[str, ...], list[tuple[tuple[str, str], tuple[str, ...]]]]:
    """The first person's (name, password) and modules (every one unless NINHO_ESQUELETO_MODULOS says)
    and the other people's ((name, password), modules), read from the environment and taken out of it:
    neither finance_demo nor the server and the jobs it starts get them. Checked here, before the copy
    and finance_demo, which take a while."""
    login = os.environ.pop("NINHO_ESQUELETO_NOME", ""), os.environ.pop("NINHO_ESQUELETO_SENHA", "")
    pedidos = os.environ.pop("NINHO_ESQUELETO_MODULOS", "")
    modulos = tuple(pedidos.split(",")) if pedidos else pessoas.MODULOS
    lidas = [((os.environ.pop(f"NINHO_ESQUELETO_NOME{sufixo}", ""), os.environ.pop(f"NINHO_ESQUELETO_SENHA{sufixo}", "")),
              sufixo, modulos) for sufixo, modulos in _OUTRAS]
    if not all(login):
        parser.error("defina NINHO_ESQUELETO_NOME e NINHO_ESQUELETO_SENHA: o login que o servidor pede")
    for outra, sufixo, _ in lidas:
        if any(outra) and not all(outra):
            parser.error(f"NINHO_ESQUELETO_NOME{sufixo} e NINHO_ESQUELETO_SENHA{sufixo} vão juntas")
    outras = [(outra, modulos) for outra, _, modulos in lidas if all(outra)]
    try:
        for nome, senha in [login, *(outra for outra, _ in outras)]:
            pessoas.validar_nome(nome)
            pessoas.validar_senha(senha)
        pessoas.modulos_validos(list(modulos))
    except pessoas.Invalido as erro:
        parser.error(str(erro))
    return login, modulos, outras


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--endereco", default="127.0.0.1", help="address to listen on (default 127.0.0.1)")
    parser.add_argument("--porta", type=int, default=8100, help="port (default 8100)")
    parser.add_argument("--home", type=Path, help="folder for the copy (default: a temporary one, removed at the end)")
    args = parser.parse_args(argv)
    login, modulos, outras = _logins(parser)
    for nome in _FORA:
        os.environ.pop(nome, None)
    for nome in ("SIGINT", "SIGTERM", "SIGBREAK"):   # SIGBREAK: Ctrl+Break, Windows only
        if hasattr(signal, nome):
            signal.signal(getattr(signal, nome), _parar)
    if args.home:
        args.home.mkdir(parents=True, exist_ok=True)
    with nullcontext(args.home) if args.home else tempfile.TemporaryDirectory(prefix="ninho-esqueleto-", ignore_cleanup_errors=True) as home:
        workspace = preparar(Path(home))
        os.environ["NINHO_WORKSPACE"] = str(workspace)
        banco_do_app = Path(home) / "ninho.db"
        os.environ["NINHO_BANCO"] = str(banco_do_app)
        criar_pessoa(banco_do_app, *login, modulos=modulos, admin=True)
        for outra, modulos in outras:
            criar_pessoa(banco_do_app, *outra, modulos=modulos)
        entregar_o_demo(workspace, banco_do_app)
        uvicorn.run(app, host=args.endereco, port=args.porta)
    return 0


if __name__ == "__main__":
    sys.exit(main())
