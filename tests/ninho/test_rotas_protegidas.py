"""Every /api route of the server answers by the contract (docs/architecture-v2/server-modules.md,
people-and-visibility.md), read from the routes the app registers, not from a list per module
(df-ecs5f.1): a module's route answers 401 without a session and 403 to a person who has every
module but that one; an /api/admin/ route, 401 and 403 to a person without the admin mark; a route
outside both is in ``FORA_DOS_MODULOS``, and a new one that is in neither fails here until it is
placed. The answer comes from the router's dependency, before the route reads its body or
parameters, so no route needs a workspace or a valid body for it. People are invented.

The routes come from the app's OpenAPI schema: FastAPI keeps an included router's routes out of
``app.routes``. A route left out of the schema would escape the walk, so the only one allowed is the
screen's catch-all (``FORA_DO_ESQUEMA``), and a new one fails ``test_nenhuma_rota_nova_fica_fora_do_esquema``."""
import re
from pathlib import Path

import pytest

from ninho.servidor import banco as banco_do_app
from ninho.servidor import pessoas
from ninho.servidor.app import app
from tests.ninho.conftest import Cliente

ADMIN = "/api/admin"
# The /api routes outside every module and outside /api/admin, with what each asks for.
FORA_DOS_MODULOS = {
    "/api/entrar": "ninguém",   # where a person says who they are
    "/api/sair": "ninguém",     # ends the session of the request, if there is one
    "/api/eu": "sessão",
    "/api/eu/nome": "sessão",   # the person of the session changes their own name
    "/api/pessoas": "ninguém",  # the screen's "who are you?" reads it before there is a session
}
_PARAMETRO = re.compile(r"\{[^}]+\}")
NINHO = Path(__file__).resolve().parents[2] / "ninho"
# Ways to register a route the schema does not show, and the one place each is allowed.
_FORA_DO_ESQUEMA = re.compile(r"include_in_schema\s*=\s*False|\.add_route\(|\.add_api_route\(|\.mount\(|\.add_websocket_route\(")
FORA_DO_ESQUEMA = {("ninho/servidor/app.py", '@app.get("/{caminho:path}", include_in_schema=False)')}   # the built screen, no data
_COMO_PROTEGER = {"modulo": "Depends(exigir('{m}')) no include_router do módulo em ninho/servidor/app.py",
                  "admin": "Depends(exigir_admin) no include_router em ninho/servidor/app.py"}


def _rotas() -> list[tuple[str, str]]:
    """(method, path) of every /api route the app registers, path parameters filled with any value:
    the refusal comes before the route reads them."""
    caminhos = app.openapi()["paths"]
    return sorted((metodo, _PARAMETRO.sub("x", caminho)) for caminho, operacoes in caminhos.items()
                  for metodo in operacoes if caminho.startswith("/api"))


def _modulo(caminho: str) -> str | None:
    return next((m for m in pessoas.MODULOS if caminho == f"/api/{m}" or caminho.startswith(f"/api/{m}/")), None)


ROTAS = _rotas()
DE_MODULO = [(metodo, caminho, _modulo(caminho)) for metodo, caminho in ROTAS if _modulo(caminho)]
DE_ADMIN = [(metodo, caminho) for metodo, caminho in ROTAS if caminho.startswith(f"{ADMIN}/")]
SO_COM_SESSAO = [(metodo, caminho) for metodo, caminho in ROTAS if FORA_DOS_MODULOS.get(caminho) == "sessão"]


def _sem(modulo: str) -> str:
    return f"sem-{modulo}"


@pytest.fixture
def servidor(banco):
    """The server on an app database with, for each module, a person who has every other one, and
    one with every module and no admin mark."""
    with banco_do_app.aberto(banco) as conn:
        for modulo in pessoas.MODULOS:
            pessoas.criar(conn, _sem(modulo), [m for m in pessoas.MODULOS if m != modulo])
        pessoas.criar(conn, "sem-admin", list(pessoas.MODULOS))
    return Cliente()


def test_cada_modulo_e_o_admin_tem_rotas():
    """A walk that found nothing would pass every test below: each module and the admin is seen."""
    assert {m for _, _, m in DE_MODULO} == set(pessoas.MODULOS)
    assert DE_ADMIN


def test_nenhuma_rota_nova_fica_fora_do_esquema():
    achadas = {(arquivo.relative_to(NINHO.parent).as_posix(), linha.strip())
               for arquivo in NINHO.rglob("*.py") if "node_modules" not in arquivo.parts
               for linha in arquivo.read_text(encoding="utf-8").splitlines() if _FORA_DO_ESQUEMA.search(linha)}
    assert achadas == FORA_DO_ESQUEMA, (f"rota fora do esquema OpenAPI, que este teste não vê: {sorted(achadas - FORA_DO_ESQUEMA)}; "
                                        "registre-a num router com o esquema, ou acrescente-a a FORA_DO_ESQUEMA com o motivo")


def test_toda_rota_da_api_e_de_um_modulo_do_admin_ou_esta_listada():
    sem_dono = sorted({caminho for _, caminho in ROTAS if not _modulo(caminho)
                       and not caminho.startswith(f"{ADMIN}/") and caminho not in FORA_DOS_MODULOS})
    assert not sem_dono, (f"rota da API fora de /api/<módulo>/ e de {ADMIN}/: {sem_dono}; ponha-a sob um módulo, "
                          "ou em FORA_DOS_MODULOS deste teste dizendo o que ela pede")


@pytest.mark.parametrize(("metodo", "caminho", "modulo"), DE_MODULO)
def test_rota_de_modulo_recusa_sem_sessao_e_sem_o_modulo(servidor, metodo, caminho, modulo):
    sem_sessao = servidor.request(metodo, caminho)
    assert sem_sessao.status_code == 401, f"{metodo.upper()} {caminho} sem sessão: {sem_sessao.status_code}"
    assert "www-authenticate" not in sem_sessao.headers   # nothing that makes a browser show its own box
    sem_modulo = servidor.request(metodo, caminho, auth=_sem(modulo))
    assert sem_modulo.status_code == 403, (f"{metodo.upper()} {caminho} a quem não tem {modulo}: {sem_modulo.status_code}; "
                                           f"falta {_COMO_PROTEGER['modulo'].format(m=modulo)}?")


@pytest.mark.parametrize(("metodo", "caminho"), DE_ADMIN)
def test_rota_de_admin_recusa_sem_sessao_e_sem_a_marca(servidor, metodo, caminho):
    assert servidor.request(metodo, caminho).status_code == 401, f"{metodo.upper()} {caminho} sem sessão"
    sem_marca = servidor.request(metodo, caminho, auth="sem-admin")
    assert sem_marca.status_code == 403, (f"{metodo.upper()} {caminho} a quem não é admin: {sem_marca.status_code}; "
                                          f"falta {_COMO_PROTEGER['admin']}?")


@pytest.mark.parametrize(("metodo", "caminho"), SO_COM_SESSAO)
def test_rota_fora_dos_modulos_que_pede_sessao_recusa_sem_ela(servidor, metodo, caminho):
    assert servidor.request(metodo, caminho).status_code == 401, f"{metodo.upper()} {caminho} sem sessão"
