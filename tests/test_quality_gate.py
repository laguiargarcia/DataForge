"""Tests for scripts/quality/gate.py: the ratchet arithmetic, the project rules and update/check.

The tools themselves (ruff, vulture, import-linter, deptry) are replaced by fixed findings, so these tests
run without them and judge only the gate's own logic. One deptry test also runs the real tool where installed.
"""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

GATE = Path(__file__).resolve().parent.parent / "scripts" / "quality" / "gate.py"
_spec = importlib.util.spec_from_file_location("quality_gate", GATE)
gate = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = gate  # dataclasses look the module up while building Finding
_spec.loader.exec_module(gate)


def finding(file, code, line=1):
    return gate.Finding(file, code, line, "msg")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A fake repo: baselines under tmp_path, tools replaced by a settable list of findings."""
    monkeypatch.setattr(gate, "ROOT", tmp_path)
    monkeypatch.setattr(gate, "BASELINE", tmp_path / "baseline.json")
    monkeypatch.setattr(gate, "LOCAL_BASELINE", tmp_path / "baseline.local.json")
    monkeypatch.setattr(gate, "_check_tool_versions", lambda: None)
    state = {"findings": [], "public": ["pub.py", "other.py"], "private": ["workspaces/Priv/x.py"]}
    monkeypatch.setattr(gate, "public_files", lambda: state["public"])
    monkeypatch.setattr(gate, "private_files", lambda: state["private"])
    monkeypatch.setattr(gate, "collect_full", lambda public, private: state["findings"])
    monkeypatch.setattr(gate, "ruff", lambda files: [f for f in state["findings"] if f.file in files and f.code[0] != "v"])
    monkeypatch.setattr(gate, "project_rules", lambda files: [])
    return state


def write_baseline(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


# ---------------------------------------------------------------------------- arithmetic


def test_increases_reports_new_keys_and_higher_counts_only():
    old = {"a.py": {"F401": 2, "B904": 1}}
    new = {"a.py": {"F401": 3, "B904": 1}, "b.py": {"E9": 1}}
    assert gate.increases(old, new) == [("a.py", "F401", 2, 3), ("b.py", "E9", 0, 1)]


def test_decreases_reports_lower_and_vanished_counts():
    old = {"a.py": {"F401": 2}, "gone.py": {"B904": 1}}
    new = {"a.py": {"F401": 1}}
    assert gate.decreases(old, new) == [("a.py", "F401", 2, 1), ("gone.py", "B904", 1, 0)]


@pytest.mark.parametrize(
    ("message", "code"),
    [
        ("unused function 'f' (60% confidence)", "vulture:unused-function"),
        ("unused variable 'x' (100% confidence)", "vulture:unused-variable"),
        ("unreachable code after 'return' (100% confidence, 2 lines)", "vulture:unreachable-code"),
        ('invalid syntax at "# type: omit"', "vulture:parse-error"),
    ],
)
def test_vulture_codes(message, code):
    assert gate._vulture_code(message) == code


# ---------------------------------------------------------------------------- project rules


def rules_for(tmp_path, monkeypatch, rel, source):
    monkeypatch.setattr(gate, "ROOT", tmp_path)
    (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / rel).write_text(source, encoding="utf-8")
    return [(f.code, f.line) for f in gate.project_rules([rel])]


def test_suppression_needs_a_reason(tmp_path, monkeypatch):
    source = (
        "import os  # noqa: F401\n"
        "import sys  # noqa: F401 -- re-exported for callers\n"
        "x = 1  # type: ignore\n"
        "y = 2  # pragma: no cover -- unreachable on Linux\n"
        's = "# noqa: not a comment"\n'
    )
    assert rules_for(tmp_path, monkeypatch, "pkg/m.py", source) == [("DF001", 1), ("DF001", 3)]


def test_a_noqa_whose_reason_has_a_comma_is_a_finding(tmp_path, monkeypatch):
    """df-n8ac.71: SonarQube reads a comma after `noqa:` as one more code, reason or not (S7632)."""
    source = (
        "import os  # noqa: F401 -- kept, callers import it from here\n"
        "import sys  # noqa: F401, E402 -- two codes and a reason without a comma\n"
        "x = 1  # type: ignore[arg-type] -- a comma here, in a type ignore, is fine\n"
        "y = 2  # noqa: E501 -- ends here  # another comment, with a comma\n"
    )
    assert rules_for(tmp_path, monkeypatch, "pkg/m.py", source) == [("DF005", 1)]


def test_a_random_value_in_parametrize_is_a_finding(tmp_path, monkeypatch):
    """df-0ienu: a value that changes per process in parametrize changes the test ids, and xdist's workers
    collect different tests (PR #219)."""
    source = (
        "import datetime, random, time, uuid\n"
        "import pytest\n"
        "@pytest.mark.parametrize('v', [str(uuid.uuid4())])\n"
        "def a(v): ...\n"
        "@pytest.mark.parametrize('v', [pytest.param(random.randint(1, 9))], ids=[str(time.time())])\n"
        "def b(v): ...\n"
        "@pytest.mark.parametrize('v', [datetime.datetime.now().isoformat()])\n"
        "def c(v): ...\n"
        "@pytest.mark.parametrize('v', [datetime.time(10, 0), uuid.UUID(int=1)])\n"
        "def d(v): ...\n"
        "def e(): return uuid.uuid4()\n"
        "@pytest.mark.parametrize('v', [uuid.uuid4()])  # noqa: DF008 -- the id does not show the value\n"
        "def f(v): ...\n"
    )
    assert rules_for(tmp_path, monkeypatch, "tests/test_m.py", source) == [
        ("DF008", 3), ("DF008", 5), ("DF008", 5), ("DF008", 7)]


def test_sqlite_url_only_in_compat_and_tests(tmp_path, monkeypatch):
    source = 'a = "sqlite:///x.db"\nb = f"sqlite:///{a}"\n# sqlite:/// in a comment is fine\n'
    assert rules_for(tmp_path, monkeypatch, "pkg/m.py", source) == [("DF002", 1), ("DF002", 2)]
    assert rules_for(tmp_path, monkeypatch, "dataforge/compat.py", source) == []
    assert rules_for(tmp_path, monkeypatch, "tests/test_x.py", source) == []


def test_app_backend_reads_delta_only_through_the_pool(tmp_path, monkeypatch):
    """df-vpo3: in a workspace app's backend a direct Delta read is a finding (df-5lk8); a comment,
    a string, another name or a file outside backend/ is not."""
    source = (
        "import polars as pl\n"
        "from polars import scan_delta\n"
        "df = pl.read_delta('t')\n"
        "# pl.read_delta in a comment is fine\n"
        "s = 'read_delta'\n"
        "ok = delta_pool.read('t')\n"
        "x = read_delta_count\n"
    )
    backend = "workspaces/ws/apps/painel/backend/main.py"
    assert rules_for(tmp_path, monkeypatch, backend, source) == [("DF003", 2), ("DF003", 3)]
    assert rules_for(tmp_path, monkeypatch, "workspaces/ws/apps/painel/backend/sub/lib.py", source) == [
        ("DF003", 2), ("DF003", 3)]
    for elsewhere in ("workspaces/ws/scripts/curated.py", "workspaces/ws/apps/painel/front.py",
                      "workspaces/ws/apps/painel/backend.py", "tests/test_x.py"):
        assert rules_for(tmp_path, monkeypatch, elsewhere, source) == []


def test_df002_and_df003_take_no_suppression(tmp_path, monkeypatch):
    """Review of df-8x0m.23.45.3 (M7): only DF006 is suppressible; a noqa naming DF002 or DF003 leaves the finding."""
    source = (
        "a = 'sqlite:///x.db'  # noqa: DF002 -- a fake reason\n"
        "import polars as pl\n"
        "df = pl.read_delta('t')  # noqa: DF003 -- a fake reason\n"
        "b = 'sqlite:///y.db'  # noqa: DF006 -- a fake reason\n"
    )
    assert rules_for(tmp_path, monkeypatch, "workspaces/ws/apps/painel/backend/main.py", source) == [
        ("DF002", 1), ("DF003", 3), ("DF002", 4)]


REAL_ROOT = gate.ROOT
LEITURA = gate.LAKE_READ_HOME[0]


def _published(tmp_path, tables):
    lista = tmp_path / gate.PUBLISHED_LIST
    lista.parent.mkdir(parents=True, exist_ok=True)
    lista.write_text("PUBLICADAS = {" + "".join(f"{t!r}: {{}}, " for t in tables) + "}\n", encoding="utf-8")


def test_ninho_reads_only_published_tables_through_leitura(tmp_path, monkeypatch):
    """df-8x0m.23.45.3: in ninho/ the lake is read only inside leitura._ler, each call naming a constant of
    the module whose value is in PUBLICADAS, in data/curated; anything else is DF006."""
    _published(tmp_path, ["publicada", "outra"])
    source = (
        "import polars as pl\n"
        "PUB = 'publicada'\n"
        "PAR = ('outra', 'coluna')\n"
        "INTERNA = 'interna'\n"
        "def _ler(workspace, tabela, consulta, camada='curated'):\n"
        "    return pl.scan_delta(str(workspace / 'data' / camada / tabela))\n"
        "def ok(w):\n"
        "    return _ler(w, PUB, None), _ler(w, PAR[0], None), _ler(w, tabela=PUB, consulta=None, camada='curated')\n"
        "def fora_da_lista(w):\n"
        "    return _ler(w, INTERNA, None)\n"
        "def literal(w):\n"
        "    return _ler(w, 'publicada', None)\n"
        "def parametro(w, tabela):\n"
        "    return _ler(w, tabela, None)\n"
        "def outra_camada(w):\n"
        "    return _ler(w, PUB, None, camada='cleansed')\n"
        "def leitor_solto(w):\n"
        "    return pl.read_delta(str(w))\n"
        "apelido = _ler\n"
        "def com_razao(w):\n"
        "    return _ler(w, INTERNA, None)  # noqa: DF006 -- an internal table until a fake bead publishes it\n"
        "def sem_razao(w):\n"
        "    return _ler(w, INTERNA, None)  # noqa: DF006\n"
    )
    assert sorted(rules_for(tmp_path, monkeypatch, LEITURA, source)) == [
        ("DF001", 23), ("DF006", 10), ("DF006", 12), ("DF006", 14), ("DF006", 16), ("DF006", 18), ("DF006", 19)]
    # Elsewhere in ninho even _ler's own reader is a finding; outside ninho the rule does not look.
    assert ("DF006", 6) in rules_for(tmp_path, monkeypatch, "ninho/outro.py", source)
    assert rules_for(tmp_path, monkeypatch, "workspaces/ws/scripts/x.py", source) == [("DF001", 23)]
    # The finance workspace sits in ninho/ but is the pipeline, the lake's writer, not the house server.
    pipeline = f"{gate.finance_workspace.FOLDER}/scripts/x.py"
    assert rules_for(tmp_path, monkeypatch, pipeline, source) == [("DF001", 23)]


def test_a_name_imported_under_an_alias_counts_as_what_it_imported(tmp_path, monkeypatch):
    """Review of df-8x0m.23.45.3: an alias neither hides _ler nor a lake reader."""
    _published(tmp_path, ["publicada"])
    source = (
        "import polars as p\n"
        "from deltalake import DeltaTable as DT\n"
        "from ninho.financas.leitura import _ler as ler\n"
        "from polars import read_parquet as rp\n"
        "def f(w):\n"
        "    return ler(w, 'interna', None, 'cleansed')\n"
        "def g(path):\n"
        "    return rp(path), DT(path), p.read_parquet(path)\n"
        "apelido = ler\n"
    )
    found = sorted(rules_for(tmp_path, monkeypatch, "ninho/financas/rotas.py", source))
    assert found == [("DF006", 3), ("DF006", 6), ("DF006", 6), ("DF006", 8), ("DF006", 8), ("DF006", 8), ("DF006", 9)]


@pytest.mark.parametrize("importa", [
    "from .leitura import _ler",
    "from .leitura import _ler as ler",
    "from ninho.financas.leitura import contas, _ler",
])
def test_importing_ler_outside_leitura_is_a_finding(tmp_path, monkeypatch, importa):
    """Review of df-8x0m.23.45.3 (N2): a module that imports _ler could hand it on (`__all__`, a re-export) to one
    the gate does not tie to it; outside leitura.py the import itself is DF006."""
    _published(tmp_path, ["publicada"])
    source = f"{importa}\n__all__ = ['ler']\n"
    assert rules_for(tmp_path, monkeypatch, "ninho/financas/a.py", source) == [("DF006", 1)]
    assert rules_for(tmp_path, monkeypatch, "ninho/financas/b.py", "from . import leitura\n") == []


def test_a_name_bound_more_than_once_is_not_a_constant(tmp_path, monkeypatch):
    """Review of df-8x0m.23.45.3 (M1): a parameter, a local, a module rebinding or `+=` under the constant's name
    hides what _ler gets; such a name is no constant, so each of those calls is DF006."""
    _published(tmp_path, ["publicada"])
    for source, line in [
        ("PUB = 'publicada'\ndef f(w, PUB):\n    return _ler(w, PUB, None)\n", 3),
        ("PUB = 'publicada'\ndef f(w):\n    PUB = 'interna'\n    return _ler(w, PUB, None)\n", 4),
        ("PUB = 'publicada'\nif True:\n    PUB = 'interna'\ndef f(w):\n    return _ler(w, PUB, None)\n", 5),
        ("PUB = 'publicada'\nPUB += '_interna'\ndef f(w):\n    return _ler(w, PUB, None)\n", 4),
        ("PUB = 'publicada'\ndef f(w):\n    global PUB\n    PUB = 'interna'\n    return _ler(w, PUB, None)\n", 5),
        ("PUB = 'publicada'\ndef f(w):\n    return [_ler(w, PUB, None) for PUB in ('interna',)]\n", 3),
    ]:
        assert rules_for(tmp_path, monkeypatch, "ninho/m.py", source) == [("DF006", line)], source


def test_unpacked_arguments_to_ler_are_a_finding(tmp_path, monkeypatch):
    """Review of df-8x0m.23.45.3 (M2): `**{...}` or `*rest` would carry a layer (or a table) the gate cannot see."""
    _published(tmp_path, ["publicada"])
    source = (
        "PUB = 'publicada'\n"
        "def f(w, rest):\n"
        "    return _ler(w, PUB, None, **{'camada': 'raw'}), _ler(w, PUB, None, *rest)\n"
        "def ok(w):\n"
        "    return _ler(w, PUB, None)\n"
    )
    # One finding per unpacking, and `*rest` in the place of camada is a layer that is not curated too.
    assert rules_for(tmp_path, monkeypatch, "ninho/m.py", source) == [("DF006", 3)] * 3


def test_a_module_s_own_ler_is_not_the_lake_reader(tmp_path, monkeypatch):
    """Review of df-8x0m.23.45.3 (M4): a module of ninho other than leitura.py that defines its own _ler (reading
    JSON, say) calls that one; the rule leaves it alone, and a lake reader inside it is still a finding."""
    _published(tmp_path, ["publicada"])
    source = (
        "import json\n"
        "def _ler(caminho):\n"
        "    return json.loads(caminho.read_text())\n"
        "def f(caminho):\n"
        "    return _ler(caminho), list(map(_ler, [caminho]))\n"
    )
    assert rules_for(tmp_path, monkeypatch, "ninho/config.py", source) == []
    lendo = "import polars as pl\ndef _ler(caminho):\n    return pl.read_parquet(caminho)\n"
    assert rules_for(tmp_path, monkeypatch, "ninho/config.py", lendo) == [("DF006", 3)]


def test_an_unreadable_list_is_a_finding_no_noqa_silences(tmp_path, monkeypatch):
    """Review of df-8x0m.23.45.3 (N1): with the list broken, the finding that says so sits on line 0, where no
    noqa reaches; a noqa on the file's first call of _ler (the reviewer's case) leaves it standing."""
    _published(tmp_path, [])
    (tmp_path / gate.PUBLISHED_LIST).write_text("PUBLICADAS = {\n", encoding="utf-8")
    source = (
        "INTERNA = 'interna'\n"
        "PUB = 'publicada'\n"
        "def f(w):\n"
        "    return _ler(w, INTERNA, None)  # noqa: DF006 -- a fake reason\n"
        "def g(w):\n"
        "    return _ler(w, PUB, None)\n"
    )
    found = rules_for(tmp_path, monkeypatch, "ninho/financas/leitura.py", source)
    assert found == [("DF006", 0)]
    assert "line 4" in gate.project_rules(["ninho/financas/leitura.py"])[0].message


@pytest.mark.parametrize("lista", [
    None,
    "PUBLICADAS = {\n",
    "PUBLICADAS: dict\n",
    "OUTRA = {'publicada': {}}\n",
    "PUBLICADAS = dict(publicada={})\n",
    "A = {'outra': {}}\nPUBLICADAS = A | {'publicada': {}}\n",
    "A = {'outra': {}}\nPUBLICADAS = {**A, 'publicada': {}}\n",
    "NOME = 'publicada'\nPUBLICADAS = {NOME: {}}\n",
])
def test_a_published_list_that_cannot_be_read_is_one_finding_that_says_so(tmp_path, monkeypatch, lista):
    """Missing, not parsing, or not a dict literal with string keys: the rule fails closed with one finding per
    file that says the list cannot be read, never a partial list nor 'add it to PUBLICADAS' per table."""
    if lista is not None:
        (tmp_path / gate.PUBLISHED_LIST).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / gate.PUBLISHED_LIST).write_text(lista, encoding="utf-8")
    source = "PUB = 'publicada'\nOUTRA = 'outra'\ndef f(w):\n    return _ler(w, PUB, None), _ler(w, OUTRA, None)\n"
    monkeypatch.setattr(gate, "ROOT", tmp_path)
    (tmp_path / "ninho").mkdir(exist_ok=True)
    (tmp_path / "ninho" / "m.py").write_text(source, encoding="utf-8")
    found = gate.project_rules(["ninho/m.py"])
    assert [(f.code, f.line) for f in found] == [("DF006", 0)]
    assert "published list cannot be read" in found[0].message


def test_an_annotated_published_list_is_read(tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "ROOT", tmp_path)
    (tmp_path / gate.PUBLISHED_LIST).parent.mkdir(parents=True)
    (tmp_path / gate.PUBLISHED_LIST).write_text("PUBLICADAS: dict = {'publicada': {}, 'outra': {}}\n", encoding="utf-8")
    assert gate.published_tables() == {"publicada", "outra"}


def test_a_table_dropped_from_the_list_while_leitura_reads_it_fails(tmp_path, monkeypatch):
    """The real leitura.py against the real list passes; drop one table it reads from the list and DF006 names it."""
    real = sorted(gate.published_tables())
    leitura = (REAL_ROOT / LEITURA).read_text(encoding="utf-8")
    _published(tmp_path, real)
    assert rules_for(tmp_path, monkeypatch, LEITURA, leitura) == []
    _published(tmp_path, [t for t in real if t != "report_cartao"])
    found = [f for f in gate.project_rules([LEITURA]) if f.code == "DF006"]
    assert len(found) == 1
    assert "'report_cartao'" in found[0].message


def test_the_real_ninho_passes_df006():
    files = [p.relative_to(REAL_ROOT).as_posix() for p in (REAL_ROOT / "ninho").rglob("*.py")]
    assert [f for f in gate.project_rules(files) if f.code == "DF006"] == []


def test_ninho_reaches_its_code_as_a_package_never_through_sys_path_or_sys_modules(tmp_path, monkeypatch):
    """df-8x0m.23.14.5: in ninho/ any sys.path and any change of sys.modules is DF007; reading sys.modules is
    not, a change of a third-party module takes a noqa with a reason, and outside ninho/ the rule is silent."""
    source = (
        "import sys\n"
        "import sys as s\n"
        "from sys import path\n"
        "sys.path.insert(0, 'x')\n"
        "s.path.append('x')\n"
        "sys.path = ['x']\n"
        "sys.modules['ninho.m'] = object()\n"
        "del sys.modules['ninho.m']\n"
        "sys.modules.update({})\n"
        "monkeypatch.setitem(sys.modules, 'ninho.m', None)\n"
        "patch.dict(sys.modules, values={})\n"
        "dono = sys.modules['ninho.m']\n"
        "dono = sys.modules.get('ninho.m')\n"
        "monkeypatch.setitem(sys.modules, 'pypdf', None)  # noqa: DF007 -- a fake third-party library\n"
        "monkeypatch.setitem(sys.modules, 'pypdf', None)  # noqa: DF007\n"
    )
    found = rules_for(tmp_path, monkeypatch, "ninho/financas/pipeline/tests/test_m.py", source)
    assert sorted(found) == [("DF001", 15), *[("DF007", n) for n in (3, 4, 5, 6, 7, 8, 9, 10, 11)]]
    for elsewhere in ("dataforge/m.py", "scripts/m.py", "tests/test_m.py"):
        assert rules_for(tmp_path, monkeypatch, elsewhere, source) == [("DF001", 15)]


def test_the_real_ninho_passes_df007():
    files = [p.relative_to(REAL_ROOT).as_posix() for p in (REAL_ROOT / "ninho").rglob("*.py")]
    assert [f for f in gate.project_rules(files) if f.code == "DF007"] == []


def tree(tmp_path, monkeypatch, files: dict[str, str]) -> list[str]:
    """Write these files under a fake ROOT and return their paths, as the gate lists them."""
    monkeypatch.setattr(gate, "ROOT", tmp_path)
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    return sorted(r for r in files if r.endswith(".py"))


def test_df004_a_workspace_script_nobody_calls(tmp_path, monkeypatch):
    s = "workspaces/ws/scripts/"
    files = tree(tmp_path, monkeypatch, {
        "workspaces/ws/jobs/diario/job.yaml": "tasks:\n  - name: a\n    script: etapa/run.py\n"
                                              "  - name: b\n    script: 'etapa/outro.py'  # comentario\n",
        s + "etapa/run.py": "exec((base / 'functions' / 'functions.py').read_text())\nfrom lib import f\n",
        s + "etapa/outro.py": "print('roda: reprocess.py --entity all')\n",
        s + "lib.py": "def f(): ...\n",
        s + "functions/functions.py": "x = 1\n",
        s + "reprocess.py": "x = 1\n",
        s + "orfao.py": "import lib\n",                       # it calls others; nobody calls it
        s + "so_o_teste.py": "x = 1\n",
        s + "so_comentario.py": "x = 1\n",
        s + "manual.py": "# gate: manual-script -- rodado à mão para refazer o histórico\n",
        s + "manual_sem_motivo.py": "# gate: manual-script\n",
        "workspaces/ws/tests/test_x.py": "import so_o_teste\n",
        "workspaces/ws/apps/app/backend/main.py": "# so_comentario.py fica só num comentário\n",
        "workspaces/outro/scripts/lib.py": "x = 1\n",      # another workspace's lib.py is its own orphan
    })
    found = sorted(f.file.removeprefix(s) for f in gate.orphan_scripts(files) if f.code == "DF004")
    assert found == ["manual_sem_motivo.py", "orfao.py", "so_comentario.py", "so_o_teste.py",
                     "workspaces/outro/scripts/lib.py"]


FINANCE = gate.finance_workspace.FOLDER   # out of workspaces/: ninho/financas/pipeline


def test_df004_finds_the_finance_workspace_out_of_workspaces(tmp_path, monkeypatch):
    """df-8x0m.23.14.12: its scripts are alive by its own job.yaml or a caller in its folder; its tests call."""
    s = f"{FINANCE}/scripts/"
    files = tree(tmp_path, monkeypatch, {
        f"{FINANCE}/jobs/diario/job.yaml": "tasks:\n  - name: a\n    script: etapa/run.py\n",
        s + "etapa/run.py": "from lib import f\n",
        s + "lib.py": "def f(): ...\n",
        s + "so_o_teste.py": "x = 1\n",
        s + "orfao.py": "x = 1\n",
        f"{FINANCE}/tests/test_x.py": "import so_o_teste\n",
        "ninho/financas/outro/scripts/solto.py": "x = 1\n",    # beside the workspace: no workspace script
    })
    found = sorted(f.file.removeprefix(s) for f in gate.orphan_scripts(files) if f.code == "DF004")
    assert found == ["orfao.py", "so_o_teste.py"]


def test_df004_a_package_module_nothing_imports(tmp_path, monkeypatch):
    files = tree(tmp_path, monkeypatch, {
        "pyproject.toml": "[project.scripts]\ndataforge = 'dataforge.cli:app'\n",
        ".github/workflows/ci.yml": "run: python -m dataforge.ferramenta\n",
        "dataforge/__init__.py": "",
        "dataforge/__main__.py": "",
        "dataforge/cli.py": "from .api import rotas\nfrom dataforge.engine.run import go\nimport dataforge.db\n",
        "dataforge/api/__init__.py": "",
        "dataforge/api/rotas.py": "from ..compat import paths\nAPP = 'dataforge.api.servidor:app'\n",
        "dataforge/api/servidor.py": "",
        "dataforge/engine/__init__.py": "",
        "dataforge/engine/run.py": "",
        "dataforge/db.py": "",
        "dataforge/compat.py": "",
        "dataforge/ferramenta.py": "",
        "dataforge/so_teste.py": "",
        "dataforge/engine/orfao.py": "from dataforge.engine import run\n",
        "tests/test_x.py": "import dataforge.so_teste\n",
    })
    found = sorted(f.file for f in gate.orphan_modules(files + ["tests/test_x.py"]) if f.code == "DF004")
    assert found == ["dataforge/engine/orfao.py", "dataforge/so_teste.py"]


def test_the_real_repo_passes_df004():
    public, private = gate.public_files(), gate.private_files()
    assert any(f.startswith("dataforge/") for f in public)
    assert gate.orphan_modules(public) == []
    assert gate.orphan_scripts(public + private) == []


def test_a_file_that_does_not_tokenize_is_left_to_ruff(tmp_path, monkeypatch):
    """An unterminated string or bytes that are not UTF-8 stop tokenizing: no project finding
    for that file, and the files after it are still judged."""
    (tmp_path / "bad.py").write_bytes(b"x = 1  # noqa: F401\ns = '''never closed\n")
    (tmp_path / "latin.py").write_bytes(b"x = 'caf\xe9'  # noqa: F401\n")
    assert rules_for(tmp_path, monkeypatch, "ok.py", "y = 2  # noqa: E501\n") == [("DF001", 1)]
    found = gate.project_rules(["bad.py", "latin.py", "ok.py"])
    assert [(f.file, f.code) for f in found] == [("ok.py", "DF001")]


# ---------------------------------------------------------------------------- update


def test_update_lowers_fixed_counts_and_keeps_new_ones_out(repo):
    write_baseline(gate.BASELINE, {"pub.py": {"F401": 2, "B904": 1}})
    repo["findings"] = [finding("pub.py", "F401"), finding("pub.py", "C901"), finding("other.py", "E9")]
    assert gate.update(allow_increase=False) == 0
    assert gate.load(gate.BASELINE) == {"pub.py": {"F401": 1}}


def test_update_allow_increase_accepts_and_splits_private_paths(repo):
    repo["findings"] = [finding("pub.py", "F401"), finding("workspaces/Priv/x.py", "B904")]
    assert gate.update(allow_increase=True) == 0
    assert gate.load(gate.BASELINE) == {"pub.py": {"F401": 1}}
    assert gate.load(gate.LOCAL_BASELINE) == {"workspaces/Priv/x.py": {"B904": 1}}


def test_update_refuses_a_broken_import_contract(repo):
    repo["findings"] = [finding("pyproject.toml", "import-contract", 0)]
    assert gate.update(allow_increase=True) == 1
    assert not gate.BASELINE.exists()


# ---------------------------------------------------------------------------- check


def test_check_passes_at_the_baseline(repo):
    write_baseline(gate.BASELINE, {"pub.py": {"F401": 1}})
    repo["findings"] = [finding("pub.py", "F401")]
    assert gate.check([], None, full=False) == 0


def test_check_fails_on_a_new_finding(repo):
    write_baseline(gate.BASELINE, {"pub.py": {"F401": 1}})
    repo["findings"] = [finding("pub.py", "F401"), finding("pub.py", "F401", 9)]
    assert gate.check([], None, full=False) == 1


def test_check_lowers_the_baseline_by_itself(repo):
    write_baseline(gate.BASELINE, {"pub.py": {"F401": 2, "B904": 1}, "gone.py": {"E9": 1}})
    write_baseline(gate.LOCAL_BASELINE, {"workspaces/Priv/x.py": {"B904": 3}})
    repo["findings"] = [finding("pub.py", "F401"), finding("pub.py", "B904"), finding("workspaces/Priv/x.py", "B904")]
    assert gate.check([], None, full=False) == 0
    assert gate.load(gate.BASELINE) == {"pub.py": {"F401": 1, "B904": 1}}
    assert gate.load(gate.LOCAL_BASELINE) == {"workspaces/Priv/x.py": {"B904": 1}}


def test_lowering_never_raises_and_new_findings_still_fail(repo):
    write_baseline(gate.BASELINE, {"pub.py": {"F401": 2}})
    repo["findings"] = [finding("pub.py", "B904")]
    assert gate.check([], None, full=False) == 1
    assert gate.load(gate.BASELINE) == {}


def test_fast_check_lowers_only_its_own_files(repo):
    write_baseline(gate.BASELINE, {"pub.py": {"F401": 2, "vulture:unused-function": 1}, "other.py": {"F401": 5}})
    repo["findings"] = [finding("pub.py", "F401")]
    assert gate.check([str(gate.ROOT / "pub.py")], None, full=False) == 0
    assert gate.load(gate.BASELINE) == {
        "other.py": {"F401": 5}, "pub.py": {"F401": 1, "vulture:unused-function": 1}
    }


@pytest.mark.parametrize("code", sorted(gate.MID_EDIT_RULES))
def test_a_mid_edit_check_leaves_the_rules_of_an_unfinished_edit_to_the_stop(repo, monkeypatch, code):
    """df-voysr: neither a block nor a fall that lowers the baseline; the full check still counts them."""
    write_baseline(gate.BASELINE, {"pub.py": {code: 2}, "other.py": {code: 1}})
    monkeypatch.setenv(gate.MID_EDIT_ENV, "1")
    repo["findings"] = [finding("pub.py", code)] * 3
    pub = str(gate.ROOT / "pub.py")
    assert gate.check([pub], None, full=False) == 0
    repo["findings"] = []
    assert gate.check([pub], None, full=False) == 0
    assert gate.load(gate.BASELINE) == {"pub.py": {code: 2}, "other.py": {code: 1}}
    repo["findings"] = [finding("pub.py", code)] * 3
    assert gate.check([pub], None, full=True) == 1
    monkeypatch.delenv(gate.MID_EDIT_ENV)
    assert gate.check([pub], None, full=False) == 1


def test_a_mid_edit_check_still_fails_on_any_other_rule(repo, monkeypatch):
    monkeypatch.setenv(gate.MID_EDIT_ENV, "1")
    repo["findings"] = [finding("pub.py", "B904")]
    assert gate.check([str(gate.ROOT / "pub.py")], None, full=False) == 1


def test_full_check_of_files_ignores_other_files(repo):
    write_baseline(gate.BASELINE, {"pub.py": {"F401": 1}})
    repo["findings"] = [finding("pub.py", "F401"), finding("other.py", "B904")]
    assert gate.check([str(gate.ROOT / "pub.py")], None, full=True) == 0
    assert gate.check([str(gate.ROOT / "other.py")], None, full=True) == 1


def test_full_check_of_files_still_reports_a_broken_contract(repo):
    repo["findings"] = [finding("pyproject.toml", "import-contract", 0)]
    assert gate.check([str(gate.ROOT / "pub.py")], None, full=True) == 1


def test_fast_check_leaves_full_only_counts_alone(repo):
    write_baseline(gate.BASELINE, {"pub.py": {"F401": 1, "vulture:unused-function": 3}})
    repo["findings"] = [finding("pub.py", "F401")]
    assert gate.check([str(gate.ROOT / "pub.py")], None, full=False) == 0


def test_base_ref_fails_when_the_committed_baseline_rose(repo, monkeypatch):
    write_baseline(gate.BASELINE, {"pub.py": {"F401": 2}})
    repo["findings"] = [finding("pub.py", "F401"), finding("pub.py", "F401", 5)]
    monkeypatch.setattr(gate, "_git_show", lambda ref, rel: json.dumps({"pub.py": {"F401": 1}}))
    assert gate.check([], "origin/main", full=False) == 1
    monkeypatch.setattr(gate, "_git_show", lambda ref, rel: json.dumps({"pub.py": {"F401": 2}}))
    assert gate.check([], "origin/main", full=False) == 0


# ---------------------------------------------------------------- arguments never read as options


def test_ruff_and_vulture_get_the_files_after_double_dash(monkeypatch):
    """A file whose name starts with '-' (e.g. '--fix.py') must reach the tool as a path."""
    import subprocess
    calls = []
    monkeypatch.setattr(gate, "_run", lambda cmd: calls.append(cmd) or subprocess.CompletedProcess(cmd, 0, "[]", ""))
    files = ["--fix.py", "pub.py"]
    gate.ruff(files)
    gate.vulture(files)
    assert [cmd[cmd.index("--") + 1:] for cmd in calls] == [files, files]


def test_git_show_reads_a_ref_never_an_option(tmp_path, monkeypatch):
    """A ref like '--output=<file>' would make git show write that file."""
    import subprocess
    git = ["git", "-c", "user.email=t@t", "-c", "user.name=t"]
    subprocess.run([*git, "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "baseline.json").write_text("{}\n", encoding="utf-8")
    subprocess.run([*git, "add", "baseline.json"], cwd=tmp_path, check=True)
    subprocess.run([*git, "commit", "-qm", "init"], cwd=tmp_path, check=True)
    monkeypatch.setattr(gate, "ROOT", tmp_path)

    assert gate._git_show("HEAD", "baseline.json") == "{}\n"
    with pytest.raises(ValueError, match="not a git ref name"):
        gate._git_show(f"--output={tmp_path / 'leaked'}", "baseline.json")
    assert not [p for p in tmp_path.iterdir() if p.name.startswith("leaked")]


@pytest.mark.parametrize("ref", ["origin/main", "main", "v1.2", "feature/df-1.2_x"])
def test_base_ref_accepts_ref_names(ref):
    assert gate._ref_name(ref) == ref


@pytest.mark.parametrize("ref", ["--output=/tmp/x", "-p", "", "a b", "main;rm"])
def test_base_ref_rejects_what_is_not_a_ref_name(ref, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["gate.py", "check", f"--base-ref={ref}"])
    with pytest.raises(SystemExit) as exc:
        gate.main()
    assert exc.value.code == 2
    assert "not a git ref name" in capsys.readouterr().err


# ---------------------------------------------------------------- private files (df-grvi)


def _git_repo(path):
    import subprocess
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)
    return lambda *args: subprocess.run(["git", *args], cwd=path, check=True)


def _write(path, text="x = 1\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_private_files_lists_a_plain_ignored_workspace(tmp_path, monkeypatch):
    _git_repo(tmp_path)
    _write(tmp_path / ".gitignore", "workspaces/Priv/\n")
    _write(tmp_path / "workspaces" / "Priv" / "scripts" / "a.py")
    _write(tmp_path / "workspaces" / "Priv" / "notes.txt")
    monkeypatch.setattr(gate, "ROOT", tmp_path)

    assert gate.private_files() == ["workspaces/Priv/scripts/a.py"]


def test_private_files_looks_inside_a_workspace_that_is_its_own_repo(tmp_path, monkeypatch):
    """git lists a nested repository as one 'dir/' entry, so its files used to vanish from the gate."""
    _git_repo(tmp_path)
    _write(tmp_path / ".gitignore", "workspaces/Nested/\n")
    nested = tmp_path / "workspaces" / "Nested"
    git = _git_repo(nested)
    _write(nested / ".gitignore", "data/\n")
    _write(nested / "scripts" / "tracked.py")
    git("add", "scripts/tracked.py")
    _write(nested / "scripts" / "new.py")            # untracked, not ignored: work in progress
    _write(nested / "data" / "generated.py")         # ignored by the nested repo: not code to gate
    _write(nested / "scripts" / "__pycache__" / "c.py")
    monkeypatch.setattr(gate, "ROOT", tmp_path)

    assert gate.private_files() == ["workspaces/Nested/scripts/new.py", "workspaces/Nested/scripts/tracked.py"]


# ---------------------------------------------------------------------------- deptry


def _fake_deptry(monkeypatch, issues, returncode=1, product=()):
    """Replace the deptry runs: write `issues` (the root's run) or `product` (the run in ninho/) where
    --json-output points, return `returncode`."""
    import subprocess
    calls = []

    def run(cmd, cwd=None):
        calls.append((cmd, cwd))
        found = list(product) if cwd == gate.ROOT / "ninho" else issues
        Path(cmd[cmd.index("--json-output") + 1]).write_text(json.dumps(found), encoding="utf-8")
        return subprocess.CompletedProcess(cmd, returncode, "", "deptry broke")

    monkeypatch.setattr(gate, "_run", run)
    return calls


def test_deptry_issues_become_findings(monkeypatch):
    calls = _fake_deptry(monkeypatch, [
        {"error": {"code": "DEP001", "message": "'nope' imported but missing from the dependency definitions"},
         "module": "nope", "location": {"file": "scripts/x.py", "line": 3, "column": 8}},
        {"error": {"code": "DEP002", "message": "'unused' defined as a dependency but not used in the codebase"},
         "module": "unused", "location": {"file": "pyproject.toml", "line": None, "column": None}},
    ])
    found = gate.dependencies(["dataforge/a.py", "scripts/x.py"])
    assert [(f.file, f.code, f.line) for f in found] == [
        ("scripts/x.py", "deptry:DEP001", 3),
        ("pyproject.toml", "deptry:DEP002", 0),
    ]
    assert gate.count(found) == {"scripts/x.py": {"deptry:DEP001": 1}, "pyproject.toml": {"deptry:DEP002": 1}}
    cmd = calls[0][0]
    assert cmd[cmd.index("--known-first-party") + 1] == "x"


def test_deptry_runs_once_per_manifest_and_the_product_findings_carry_its_folder(monkeypatch):
    calls = _fake_deptry(monkeypatch, [], product=[
        {"error": {"code": "DEP001", "message": "'nope' imported but missing from the dependency definitions"},
         "module": "nope", "location": {"file": "servidor/app.py", "line": 7, "column": 1}},
        {"error": {"code": "DEP002", "message": "'unused' defined as a dependency but not used in the codebase"},
         "module": "unused", "location": {"file": "pyproject.toml", "line": None, "column": None}},
    ])
    found = gate.dependencies([])
    assert [cwd for _, cwd in calls] == [gate.ROOT, gate.ROOT / "ninho"]
    assert [(f.file, f.code, f.line) for f in found] == [
        ("ninho/servidor/app.py", "deptry:DEP001", 7),
        ("ninho/pyproject.toml", "deptry:DEP002", 0),
    ]


def test_deptry_clean_tree_gives_no_findings(monkeypatch):
    _fake_deptry(monkeypatch, [], returncode=0)
    assert gate.dependencies(["dataforge/a.py"]) == []


@pytest.mark.parametrize("returncode", [2, 101])
def test_deptry_crash_stops_the_gate(monkeypatch, returncode):
    _fake_deptry(monkeypatch, [], returncode=returncode)
    with pytest.raises(SystemExit, match="deptry failed"):
        gate.dependencies([])


def test_sibling_modules_are_script_stems_outside_the_package_and_tests():
    files = ["dataforge/engine.py", "tests/conftest.py", "scripts/testloop/common.py",
             "workspaces/S/scripts/report_lib/__init__.py", "setup.py"]
    assert gate._sibling_modules(files) == ["common", "report_lib", "setup"]


def test_a_new_dependency_finding_fails_the_full_check(repo):
    repo["findings"] = [finding("pyproject.toml", "deptry:DEP002", 0)]
    assert gate.check([], None, full=True) == 1


def test_fast_check_leaves_deptry_counts_alone(repo):
    write_baseline(gate.BASELINE, {"pub.py": {"deptry:DEP001": 1}})
    repo["findings"] = []
    assert gate.check([str(gate.ROOT / "pub.py")], None, full=False) == 0
    assert gate.load(gate.BASELINE) == {"pub.py": {"deptry:DEP001": 1}}


def test_tool_pins_are_the_exact_entries_of_the_quality_group(tmp_path):
    pyproject = tmp_path / "pyproject.toml"
    _write(pyproject, '[dependency-groups]\nquality = ["ruff==0.17.4", "vulture >= 2", " deptry == 0.25.1 "]\n'
                      'dev = ["pytest==9.2.0"]\n')
    assert gate.tool_pins(pyproject) == {"ruff": "0.17.4", "deptry": "0.25.1"}


def test_the_repo_pins_every_tool_the_gate_runs():
    assert set(gate.tool_pins(gate.PYPROJECT)) == {"ruff", "vulture", "import-linter", "deptry"}


def test_real_deptry_reports_an_undeclared_import_and_nothing_on_a_clean_tree(tmp_path, monkeypatch):
    """End to end with the pinned deptry (the `quality` group in pyproject.toml, in every `uv sync`
    venv); skipped only where deptry is missing, and the mocked ones above stand."""
    pytest.importorskip("deptry")
    _write(tmp_path / "pyproject.toml", '[project]\nname = "t"\nversion = "0"\ndependencies = []\n'
                                        '[tool.deptry]\nextend_exclude = ["ninho/"]\n')
    _write(tmp_path / "scripts" / "a.py", "import json\nimport b\n")   # stdlib and a sibling: fine
    _write(tmp_path / "scripts" / "b.py")
    _write(tmp_path / "ninho" / "pyproject.toml", '[project]\nname = "n"\nversion = "0"\ndependencies = []\n')
    _write(tmp_path / "ninho" / "servidor.py", "import json\n")
    monkeypatch.setattr(gate, "ROOT", tmp_path)
    clean = ["scripts/a.py", "scripts/b.py"]
    assert gate.dependencies(clean) == []

    _write(tmp_path / "scripts" / "c.py", "import undeclared_pkg_df\n")
    found = gate.dependencies([*clean, "scripts/c.py"])
    assert gate.count(found) == {"scripts/c.py": {"deptry:DEP001": 1}}

    _write(tmp_path / "ninho" / "servidor.py", "import json\nimport undeclared_pkg_df\n")
    found = gate.dependencies([*clean, "scripts/c.py"])
    assert gate.count(found)["ninho/servidor.py"] == {"deptry:DEP001": 1}


# ---------------------------------------------------------------- a private workspace's own tests (df-rt6w)


def test_vulture_findings_in_a_workspace_tests_dir_are_dropped_but_its_scripts_are_kept(monkeypatch):
    """A workspace's tests feed vulture as callers; their fixtures and mocks are not dead code."""
    seen = []
    def fake_vulture(files):
        seen.append(sorted(files))
        return [finding(f, "vulture:unused-function") for f in files]
    monkeypatch.setattr(gate, "vulture", fake_vulture)
    monkeypatch.setattr(gate, "ruff", lambda files: [])
    monkeypatch.setattr(gate, "project_rules", lambda files: [])
    monkeypatch.setattr(gate, "import_contracts", lambda: [])
    monkeypatch.setattr(gate, "dependencies", lambda files: [])
    monkeypatch.setattr(gate, "orphan_scripts", lambda files: [])
    monkeypatch.setattr(gate, "orphan_modules", lambda files: [])
    private = ["workspaces/Priv/scripts/a.py", "workspaces/Priv/tests/test_a.py", "workspaces/Priv/tools/t.py"]
    found = gate.collect_full([], private)
    assert sorted(f.file for f in found) == ["workspaces/Priv/scripts/a.py", "workspaces/Priv/tools/t.py"]
    assert ["workspaces/Priv/scripts/a.py", "workspaces/Priv/tests/test_a.py", "workspaces/Priv/tools/t.py"] in seen


def test_vulture_findings_in_a_published_workspace_tests_dir_are_dropped_too(monkeypatch):
    """A published workspace (GetFinance, df-bsb2.2.2): its tests are callers, as tests/ is."""
    monkeypatch.setattr(gate, "vulture", lambda files: [finding(f, "vulture:unused-variable") for f in files])
    monkeypatch.setattr(gate, "ruff", lambda files: [])
    monkeypatch.setattr(gate, "project_rules", lambda files: [])
    monkeypatch.setattr(gate, "import_contracts", lambda: [])
    monkeypatch.setattr(gate, "dependencies", lambda files: [])
    monkeypatch.setattr(gate, "orphan_scripts", lambda files: [])
    monkeypatch.setattr(gate, "orphan_modules", lambda files: [])
    public = ["dataforge/a.py", "tests/test_a.py", "workspaces/Pub/scripts/b.py", "workspaces/Pub/tests/data.py"]
    found = gate.collect_full(public, [])
    assert sorted(f.file for f in found) == ["dataforge/a.py", "workspaces/Pub/scripts/b.py"]


@pytest.mark.parametrize(("rel", "expected"), [("workspaces/Priv/tests/test_a.py", True),
                                               ("workspaces/Priv/tests/sub/x.py", True),
                                               ("workspaces/Priv/scripts/tests.py", False),
                                               ("workspaces/tests/x.py", False),
                                               ("tests/workspaces/x.py", False)])
def test_what_counts_as_a_workspace_test(rel, expected):
    assert gate._is_workspace_test(rel) is expected


@pytest.mark.parametrize(("rel", "expected"), [(f"{FINANCE}/tests/test_a.py", True),
                                               (f"{FINANCE}/scripts/tests.py", False),
                                               ("ninho/financas/tests/test_a.py", False),
                                               ("workspaces/Priv/tests/test_a.py", True)])
def test_the_finance_workspace_out_of_workspaces_has_workspace_tests(rel, expected):
    assert gate._is_workspace_test(rel) is expected


def test_vulture_sees_the_finance_workspace_as_one_workspace(monkeypatch):
    """Its private files are one group, apart from another workspace's; its tests' findings are dropped."""
    seen = []
    def fake_vulture(files):
        seen.append(sorted(files))
        return [finding(f, "vulture:unused-function") for f in files]
    for name in ("ruff", "project_rules", "dependencies", "orphan_scripts", "orphan_modules"):
        monkeypatch.setattr(gate, name, lambda files: [])
    monkeypatch.setattr(gate, "import_contracts", lambda: [])
    monkeypatch.setattr(gate, "vulture", fake_vulture)
    private = [f"{FINANCE}/scripts/a.py", f"{FINANCE}/tests/test_a.py", "workspaces/Priv/scripts/b.py"]
    found = gate.collect_full([], private)
    assert sorted(f.file for f in found) == [f"{FINANCE}/scripts/a.py", "workspaces/Priv/scripts/b.py"]
    assert seen == [[], [f"{FINANCE}/scripts/a.py", f"{FINANCE}/tests/test_a.py"], ["workspaces/Priv/scripts/b.py"]]


def test_the_root_manifest_leaves_ninho_to_its_own_deptry_run():
    """Each folder of gate.MANIFESTS but the root has its own deptry run: the root's must skip it."""
    import tomllib
    excluded = tomllib.loads(gate.PYPROJECT.read_text(encoding="utf-8"))["tool"]["deptry"]["extend_exclude"]
    assert [f + "/" for f in gate.MANIFESTS if f] == [e for e in excluded if e.rstrip("/") in gate.MANIFESTS]
