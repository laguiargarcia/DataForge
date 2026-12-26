"""A module of ninho is named in five places that change together (docs/architecture-v2/server-modules.md,
df-ecs5f.2): ``pessoas.MODULOS`` (who may open it), the import-linter contract that keeps the modules
from importing one another, the ``MODULOS`` of the bottom bar in ``App.tsx``, its package under
``ninho/`` and its screen folder under ``ninho/telas/src/``. An entry of the bar may join several modules
(``de: [...]``, the Listas of Compras and Desejos): it counts as those. The calendar is out of the bar
(``FORA_DA_BARRA``). Each is read from its own file;
``pessoas.MODULOS`` is the source, and a module missing from any other place fails naming it."""
import re
import tomllib
from pathlib import Path

import pytest

from ninho.servidor import pessoas

RAIZ = Path(__file__).resolve().parents[2]
CONTRATO = "ninho modules do not import one another"
# Packages of ninho/ that are not a module: the server itself.
PACOTES_QUE_NAO_SAO_MODULO = {"servidor"}
# Screen folders that are not a module: the admin's control panel (soAdmin in App.tsx, no module to have),
# the local copy every screen shares (docs/caixas/casa.appCelular.copiaLocal.md) and what the screens' tests
# share, which no screen imports.
TELAS_QUE_NAO_SAO_MODULO = {"admin", "guarda", "test"}
# Modules the bottom bar does not have: the calendar's screens are an app of their own, at /calendario/
# (docs/architecture-v2/calendar.md, "The shell").
FORA_DA_BARRA = {"calendario"}
_LISTA_DO_APP = re.compile(r"const MODULOS: Modulo\[\] = \[(.*?)\n\]", re.DOTALL)
_ITEM = re.compile(r"\{\s*id:\s*'(\w+)'([^}]*)\}")
_DE = re.compile(r"de:\s*\[([^\]]*)\]")


def _no_contrato() -> set[str]:
    pyproject = tomllib.loads((RAIZ / "pyproject.toml").read_text(encoding="utf-8"))
    contrato = next(c for c in pyproject["tool"]["importlinter"]["contracts"] if c["name"] == CONTRATO)
    return {m.removeprefix("ninho.") for m in contrato["modules"]}


def _na_barra() -> set[str]:
    lista = _LISTA_DO_APP.search((RAIZ / "ninho/telas/src/App.tsx").read_text(encoding="utf-8"))
    assert lista, "ninho/telas/src/App.tsx: não achei 'const MODULOS: Modulo[] = [' (mudou de forma? ajuste este teste)"
    modulos = set()
    for id_, resto in _ITEM.findall(lista.group(1)):
        if "soAdmin" in resto:
            continue
        de = _DE.search(resto)
        modulos |= set(re.findall(r"'(\w+)'", de.group(1))) if de else {id_}
    return modulos


def _pacotes() -> set[str]:
    return {p.parent.name for p in (RAIZ / "ninho").glob("*/__init__.py")} - PACOTES_QUE_NAO_SAO_MODULO


def _telas() -> set[str]:
    return {p.name for p in (RAIZ / "ninho/telas/src").iterdir() if p.is_dir()} - TELAS_QUE_NAO_SAO_MODULO


BARRA = "MODULOS da barra em ninho/telas/src/App.tsx (fora os soAdmin)"
LUGARES = {
    f"o contrato '{CONTRATO}' do import-linter em pyproject.toml": _no_contrato,
    BARRA: _na_barra,
    "os pacotes de ninho/ (ninho/<módulo>/__init__.py)": _pacotes,
    "as pastas de tela em ninho/telas/src/": _telas,
}


@pytest.mark.parametrize("lugar", sorted(LUGARES))
def test_os_modulos_de_cada_lugar_sao_os_de_pessoas(lugar):
    achados, esperados = LUGARES[lugar](), set(pessoas.MODULOS) - (FORA_DA_BARRA if lugar == BARRA else set())
    assert achados == esperados, (f"{lugar}: falta {sorted(esperados - achados)}, sobra {sorted(achados - esperados)} "
                                  "contra pessoas.MODULOS (ninho/servidor/pessoas.py); um módulo entra nos cinco lugares")
