"""The finance editing rules, loaded from the workspace's own scripts so there is one copy of them.

Provisional: the rules still live in ``<workspace>/scripts/report`` as flat modules that import each
other by bare name (``edicao`` imports ``classificacao``). They become an importable package of
ninho's finance module when the workspace moves into ``ninho/financas`` (df-8x0m.23.14); until then
this is the only place of ninho that knows where they are.
"""
import importlib
import sys
import threading
from pathlib import Path
from types import ModuleType

_carregados: dict[Path, ModuleType] = {}
_classificacoes: dict[Path, ModuleType] = {}
_conferencias: dict[Path, ModuleType] = {}
_extratos: dict[Path, ModuleType] = {}
_carregando = threading.Lock()   # the server answers on several threads; the load swaps sys.modules


def edicao(workspace: Path) -> ModuleType:
    """The workspace's ``edicao`` module (the edits tables, their validation and their version)."""
    pasta = (workspace / "scripts" / "report").resolve()
    with _carregando:
        if pasta not in _carregados:
            sys.path.insert(0, str(pasta))
            try:
                for nome in ("classificacao", "edicao"):
                    sys.modules.pop(nome, None)
                _carregados[pasta] = importlib.import_module("edicao")
                _classificacoes[pasta] = sys.modules["classificacao"]
            finally:
                sys.path.remove(str(pasta))
        return _carregados[pasta]


def classificacao(workspace: Path) -> ModuleType:
    """The workspace's ``classificacao`` module (the pure classification and the effect of a rule),
    the very one its ``edicao`` imported."""
    edicao(workspace)
    return _classificacoes[(workspace / "scripts" / "report").resolve()]


def conferencia(workspace: Path) -> ModuleType:
    """The workspace's ``conferencia_saldo`` module (the states of the balance check and how it reads an
    instant); it imports ``classificacao``, so it is loaded after ``edicao`` has put that one in place."""
    pasta = (workspace / "scripts" / "report").resolve()
    edicao(workspace)
    with _carregando:
        if pasta not in _conferencias:
            sys.path.insert(0, str(pasta))
            try:
                sys.modules.pop("conferencia_saldo", None)
                _conferencias[pasta] = importlib.import_module("conferencia_saldo")
            finally:
                sys.path.remove(str(pasta))
        return _conferencias[pasta]


def extrato(workspace: Path) -> ModuleType:
    """The workspace's ``extrato`` module, the very reader of the pipeline's ``extrato`` task (it imports
    only the standard library and polars, so it needs nothing loaded before it)."""
    pasta = (workspace / "scripts" / "report").resolve()
    with _carregando:
        if pasta not in _extratos:
            sys.path.insert(0, str(pasta))
            try:
                sys.modules.pop("extrato", None)
                _extratos[pasta] = importlib.import_module("extrato")
            finally:
                sys.path.remove(str(pasta))
        return _extratos[pasta]
