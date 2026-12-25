"""Quality gate: lint, dead-code, import-contract and dependency-drift findings must not grow.

Existing findings live in a baseline, counted per file and rule. `check` fails when a count rises
above the baseline. When a count falls, `check` lowers the baseline itself, so it only ever goes
down without anyone remembering to do it; a new file starts at zero. Raising it takes
`update --allow-increase`, and CI fails any raise against the base branch (`check --base-ref`).
A legitimate exception is a suppression comment with a reason, on the line itself:
`# noqa: PLC0415 -- lazy import keeps CLI startup fast`.

Usage:
  gate.py check                  full gate: ruff, vulture, import contracts, deptry, project rules
  gate.py check FILE...          fast gate for these files: ruff and project rules only
  gate.py check --full FILE...   full gate, judging only these files (others' work in progress is ignored)
  gate.py check --base-ref REF   also fail if the committed baseline rose against git REF
  gate.py check --stage          also `git add` the published baseline after lowering it (pre-commit)
  gate.py update                 lower the baseline where findings were fixed (check does it too)
  gate.py update --allow-increase   also accept new findings (on purpose only; CI flags it)

See docs/quality-gate.md.
"""

from __future__ import annotations

import argparse
import ast
import io
import json
import os
import re
import subprocess
import sys
import sysconfig
import tempfile
import tokenize
import tomllib
from collections import Counter, defaultdict
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # scripts/: finance_workspace

import finance_workspace

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
BASELINE = HERE / "baseline.json"
# Findings in gitignored (private) files: kept out of the published baseline so that their paths
# never leave this machine.
LOCAL_BASELINE = HERE / "baseline.local.json"
PYPROJECT_NAME = "pyproject.toml"
PYPROJECT = ROOT / PYPROJECT_NAME
# Gitignored folders that still hold code worth gating: private workspaces and their tests.
PRIVATE_ROOTS = (finance_workspace.WORKSPACES, finance_workspace.FOLDER, "tests")
SKIP_PARTS = {"node_modules", ".venv", "venv", "__pycache__"}
TESTS = "tests/"
# The folders with a manifest of their own: the engine's (the root) and the product's.
MANIFESTS = ("", "ninho")
# Only compat may spell a SQLite URL (docs/subsystems/compat.md); this file names it to find it.
SQLITE_URL_HOMES = {"dataforge/compat.py", Path(__file__).resolve().relative_to(ROOT).as_posix()}
# A workspace app's backend is a long-lived server: it reads Delta through dataforge.delta_pool, because
# on Windows a Delta read on a thread that then ends crashes the process (df-5lk8). Ruff's banned-api
# (TID251) covers the package; workspaces/** ignores TID251 (their scripts read os.environ), so DF003.
APP_BACKEND = re.compile(r"workspaces/[^/]+/apps/[^/]+/backend/.+\.py")
DIRECT_DELTA_READS = {"read_delta", "scan_delta"}
# The house server reads only the tables the pipeline publishes (docs/architecture-v2/published-tables.md).
# In ninho/ the lake is read only inside leitura._ler, and every call of _ler names its table by a constant of
# its module whose value is a key of PUBLICADAS, in the curated layer (DF006). The list is read from its
# file with ast: the gate imports no product code. The finance workspace's folder sits in ninho/
# but is the pipeline, the lake's writer, so the rule leaves it out.
NINHO = "ninho/"
LAKE_READ_HOME = ("ninho/financas/leitura.py", "_ler")
LAKE_READERS = {"read_delta", "scan_delta", "read_parquet", "scan_parquet", "DeltaTable"}
PUBLISHED_LIST = "ninho/financas/publicadas/__init__.py"
PUBLISHED_LAYER = "curated"
# ninho/ imports its own code as a package (docs/architecture-v2/edits.md, "Check"): a file there never names
# sys.path, and changes sys.modules only with a noqa that says why (DF007). Reading sys.modules is fine.
SYS_MODULES_WRITES = {"update", "setdefault", "pop", "popitem", "clear", "__setitem__", "__delitem__"}
# A value that changes per process inside pytest's parametrize changes the test ids, and the xdist workers
# then collect different tests (DF008, df-0ienu). Matched by the called name (`uuid.uuid4`, `datetime.now`).
RANDOM_CALLS = {"uuid1", "uuid4", "now", "utcnow", "today", "urandom", "time_ns", "monotonic", "perf_counter"}
RANDOM_MODULES = {"random", "secrets"}
# The project rules a line may suppress with `# noqa: <code> -- why` (the reason is DF001's to demand).
SUPPRESSIBLE = {"DF006", "DF007", "DF008"}
NOQA_CODES = re.compile(r"#\s*noqa:\s*(?P<codes>[A-Z]+\d+(?:\s*,\s*[A-Z]+\d+)*)")
# A workspace script (<workspace>/scripts/**, finance_workspace.split) is alive when a job.yaml runs it or
# another file of the workspace outside its tests names it: imports it, or spells "<name>.py" in a string (the
# exec(...) loader, a "run raw2cleansed.py" message). A script kept to be run by hand says so on a line of its own
# (df-aq85).
WORKSPACE_SCRIPT = re.compile(r"scripts/(?P<rel>.+\.py)")
JOB_SCRIPT = re.compile(r"^\s*script:\s*['\"]?(?P<rel>[^'\"\s#]+\.py)", re.MULTILINE)
# Splits a string into words that can be file names; a word ending in ".py" names that file.
NOT_A_NAME = re.compile(r"[^\w.-]+")
MANUAL_SCRIPT = "gate: manual-script --"
# A module of the package is alive when another module of it imports it or spells its dotted name
# ("dataforge.api.app:app"), or the packaging, CI or repo tooling names it (entry points, `-m`).
# Tests do not count: a module only tests reach is not part of the product.
PACKAGE_MODULE_NAME = re.compile(r"dataforge(?:\.\w+)+")
PACKAGE_CALLER_FILES = ("pyproject.toml", ".github/workflows/*.y*ml", "scripts/**/*.py", "scripts/**/*.sh",
                        "scripts/**/*.ps1")
# Findings that only the full gate produces; the fast gate leaves their counts alone.
FULL_ONLY_PREFIXES = ("vulture:", "import-contract", "deptry:", "DF004")
# Unused import, undefined name, unused variable: what the first of two edits leaves behind (`_deferred`).
MID_EDIT_RULES = frozenset({"F401", "F821", "F841"})
MID_EDIT_ENV = "QUALITY_GATE_MID_EDIT"  # set to 1 by the post-edit stage of hook.sh
# The installed package: its files import each other by package name, never as bare siblings.
PACKAGE = "dataforge/"

SUPPRESSION = re.compile(r"#\s*(?:noqa\b|ruff:\s*ignore\b|type:\s*ignore\b|pragma:\s*no\s*cover\b)(?P<rest>.*)", re.IGNORECASE)
REASON = re.compile(r"\s--\s*\S")
NOQA = re.compile(r"#\s*noqa\b", re.IGNORECASE)
VULTURE_LINE = re.compile(r"^(?P<file>.+?):(?P<line>\d+): (?P<msg>.+)$")
# A git ref name, never an option: a leading "-" would make git read it as a flag (as in affected.py).
REF = re.compile(r"[A-Za-z0-9_.][A-Za-z0-9_./-]*")
STRING_TOKENS = {tokenize.STRING} | {getattr(tokenize, n) for n in ("FSTRING_MIDDLE", "TSTRING_MIDDLE") if hasattr(tokenize, n)}


@dataclass(frozen=True)
class Finding:
    file: str
    code: str
    line: int
    message: str


Counts = dict[str, dict[str, int]]


# ---------------------------------------------------------------------------- files


def _git_paths(cwd: Path, *args: str) -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "-z", *args], cwd=cwd, capture_output=True, check=True, encoding="utf-8"
    ).stdout
    return [p for p in out.split("\0") if p]


def _python_files(paths: list[str]) -> list[str]:
    return [p for p in paths if p.endswith(".py") and not SKIP_PARTS & set(p.split("/")) and (ROOT / p).is_file()]


def _git_files(*args: str) -> list[str]:
    return _python_files(_git_paths(ROOT, *args))


def public_files() -> list[str]:
    return sorted(set(_git_files("--cached", "--others", "--exclude-standard")))


def private_files() -> list[str]:
    roots = [r for r in PRIVATE_ROOTS if (ROOT / r).is_dir()]
    if not roots:
        return []
    paths = _git_paths(ROOT, "--others", "--ignored", "--exclude-standard", "--", *roots)
    # git lists a workspace that is its own repository (e.g. a private workspace checkout) as one
    # "dir/" entry; take its files from that repository instead, minus what it ignores itself.
    for nested in [p for p in paths if p.endswith("/") and (ROOT / p / ".git").exists()]:
        inner = _git_paths(ROOT / nested, "--cached", "--others", "--exclude-standard")
        paths += [nested + p for p in inner]
    return sorted(set(_python_files(paths)))


def _relative(path: str) -> str | None:
    p = Path(path)
    p = (p if p.is_absolute() else Path.cwd() / p).resolve()
    try:
        return p.relative_to(ROOT).as_posix()
    except ValueError:
        return None


# ---------------------------------------------------------------------------- tools


def tool_pins(pyproject: Path) -> dict[str, str]:
    """The exact tool versions the baseline was made with: the `quality` dependency group of
    pyproject.toml, which uv.lock installs into every venv (``name==version`` entries only)."""
    group = tomllib.loads(pyproject.read_text(encoding="utf-8"))["dependency-groups"]["quality"]
    pins = (entry.partition("==") for entry in group)
    return {name.strip(): version.strip() for name, sep, version in pins if sep}


def _check_tool_versions() -> None:
    wrong = []
    for name, wanted in tool_pins(PYPROJECT).items():
        try:
            have = metadata.version(name)
        except metadata.PackageNotFoundError:
            have = "missing"
        if have != wanted:
            wrong.append(f"{name} {have} (wanted {wanted})")
    if wrong:
        sys.exit(
            "quality gate: tool versions differ from the `quality` group in pyproject.toml, so findings "
            f"would not match the baseline: {', '.join(wrong)}.\nInstall them: uv sync"
        )


def _run(cmd: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd or ROOT, capture_output=True, check=False, encoding="utf-8")


def ruff(files: list[str]) -> list[Finding]:
    if not files:
        return []
    r = _run([sys.executable, "-m", "ruff", "check", "--force-exclude", "--exit-zero", "--output-format", "json", "--", *files])
    if r.returncode != 0:
        sys.exit(f"quality gate: ruff failed\n{r.stderr}")
    found = []
    for d in json.loads(r.stdout or "[]"):
        rel = _relative(d["filename"]) or d["filename"]
        found.append(Finding(rel, d.get("code") or "syntax-error", (d.get("location") or {}).get("row") or 0, d["message"]))
    return found


def _vulture_code(message: str) -> str:
    kind = message.split(" '")[0]
    if kind.startswith("invalid syntax"):
        return "vulture:parse-error"
    if kind.startswith("unreachable code"):
        return "vulture:unreachable-code"
    return "vulture:" + kind.replace(" ", "-")


def vulture(files: list[str]) -> list[Finding]:
    """Whole-program dead code over one group of files that see each other's names."""
    if not files:
        return []
    r = _run([sys.executable, "-m", "vulture", "--", *files])
    if r.returncode not in (0, 3):  # 3: dead code found
        sys.exit(f"quality gate: vulture failed\n{r.stdout}{r.stderr}")
    found = []
    for line in (r.stdout + r.stderr).splitlines():
        m = VULTURE_LINE.match(line.strip())
        if m:
            rel = _relative(m["file"]) or m["file"]
            found.append(Finding(rel, _vulture_code(m["msg"]), int(m["line"]), m["msg"]))
    return found


def import_contracts() -> list[Finding]:
    lint_imports = Path(sysconfig.get_path("scripts")) / ("lint-imports.exe" if sys.platform == "win32" else "lint-imports")
    r = _run([str(lint_imports), "--no-cache"])
    if r.returncode == 0:
        return []
    report = (r.stdout + r.stderr).split("Broken contracts")[-1].strip()
    return [Finding(PYPROJECT_NAME, "import-contract", 0, "an import contract is broken:\n" + report)]


def _sibling_modules(files: list[str]) -> list[str]:
    """Names that scripts import from their own folder (scripts/testloop, a workspace's scripts/).

    They reach each other through sys.path, so deptry would call each one a missing dependency.
    """
    names = set()
    for rel in files:
        if not rel.startswith((PACKAGE, TESTS)):
            p = Path(rel)
            names.add(p.parent.name if p.stem == "__init__" else p.stem)
    return sorted(names - {""})


def dependencies(public: list[str]) -> list[Finding]:
    """Manifest drift (deptry): DEP001 imported but not declared, DEP002 declared but not imported,
    DEP003 imported but only a transitive dependency. Config and exceptions: [tool.deptry] of each
    manifest, the engine's at the root and the product's in ninho/ (df-8x0m.23.14.8), each run from
    its own folder; the root's excludes ninho/."""
    found = []
    for folder in MANIFESTS:
        with tempfile.TemporaryDirectory(prefix="quality-gate-") as tmp:
            out = Path(tmp) / "deptry.json"
            cmd = [sys.executable, "-m", "deptry", ".", "--no-ansi", "--json-output", str(out)]
            for name in _sibling_modules(public):
                cmd += ["--known-first-party", name]
            r = _run(cmd, ROOT / folder)
            if r.returncode not in (0, 1) or not out.is_file():  # 1: issues found
                sys.exit(f"quality gate: deptry failed in {folder or '.'}/\n{r.stdout}{r.stderr}")
            issues = json.loads(out.read_text(encoding="utf-8"))
        found += [
            Finding((Path(folder) / d["location"]["file"]).as_posix(), "deptry:" + d["error"]["code"],
                    d["location"].get("line") or 0, d["error"]["message"])
            for d in issues
        ]
    return found


def _tokens(rel: str) -> list[tokenize.TokenInfo]:
    try:
        return list(tokenize.generate_tokens(io.StringIO((ROOT / rel).read_text(encoding="utf-8")).readline))
    except (tokenize.TokenError, SyntaxError, UnicodeDecodeError):
        return []  # ruff reports the syntax error


def project_rules(files: list[str]) -> list[Finding]:
    """DF001 suppression without a reason; DF005 a noqa whose reason has a comma; DF002 SQLite URL spelled outside dataforge.compat;
    DF003 an app backend reading Delta without dataforge.delta_pool; DF006 ninho reading a lake table outside
    the published list; DF007 ninho reaching code through sys.path or sys.modules; DF008 a random value in
    pytest's parametrize. (DF004 needs the whole
    workspace: orphan_scripts, in the full gate.)"""
    found = []
    published = published_tables() if any(_house_server(rel) for rel in files) else set()
    for rel in files:
        tokens = _tokens(rel)
        sqlite_allowed = rel in SQLITE_URL_HOMES or rel.startswith(TESTS)
        backend = APP_BACKEND.fullmatch(rel) is not None
        here = [f for tok in tokens if (f := _token_rule(rel, tok, sqlite_allowed, backend)) is not None]
        if _house_server(rel):
            here += lake_reads(rel, published)
        if rel.startswith(NINHO):
            here += import_tricks(rel)
        here += random_params(rel)
        suppressed = _suppressed(tokens)
        found += [f for f in here if f.code not in suppressed.get(f.line, set())]
    return found


def _house_server(rel: str) -> bool:
    """A file of ninho/ outside the finance workspace's folder: where DF006 looks."""
    return rel.startswith(NINHO) and finance_workspace.split(rel) is None


def _suppressed(tokens: list[tokenize.TokenInfo]) -> dict[int, set[str]]:
    """The suppressible project rules each line names in a noqa comment."""
    lines = defaultdict(set)
    for tok in tokens:
        if tok.type == tokenize.COMMENT and (m := NOQA_CODES.search(tok.string)):
            lines[tok.start[0]] |= {c.strip() for c in m["codes"].split(",")} & SUPPRESSIBLE
    return lines


def published_tables() -> set[str] | str:
    """The keys of PUBLICADAS in its file, read with ast; or why the list cannot be read (the file
    missing or not parsing, PUBLICADAS missing, not a dict literal, or a key that is not a string literal)."""
    try:
        tree = ast.parse((ROOT / PUBLISHED_LIST).read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError) as error:
        return f"{PUBLISHED_LIST} cannot be read: {type(error).__name__}"
    lists = [n for n in tree.body if any(isinstance(t, ast.Name) and t.id == "PUBLICADAS" for t in _targets(n))]
    if not lists:
        return f"{PUBLISHED_LIST} has no PUBLICADAS at module level"
    keys = lists[0].value.keys if isinstance(lists[0].value, ast.Dict) else [None]
    if not all(isinstance(k, ast.Constant) and isinstance(k.value, str) for k in keys):
        return f"PUBLICADAS in {PUBLISHED_LIST} is not a dict literal whose keys are all string literals"
    return {k.value for k in keys}


def _targets(node: ast.stmt) -> list[ast.expr]:
    """What an assignment statement (`A = B = ...` or `A: T = ...`) binds; nothing for any other statement."""
    if isinstance(node, ast.Assign):
        return node.targets
    if isinstance(node, ast.AnnAssign):
        return [node.target]
    return []


def _bound_name(node: ast.AST) -> str | None:
    """The name a node binds: an assignment or deletion target, a parameter, a def or class, an import, an
    `except ... as` or a match capture."""
    match node:
        case ast.Name(ctx=ast.Store() | ast.Del()):
            return node.id
        case ast.arg():
            return node.arg
        case ast.FunctionDef() | ast.AsyncFunctionDef() | ast.ClassDef() | ast.ExceptHandler() | ast.MatchAs() | ast.MatchStar():
            return node.name
        case ast.alias():
            return (node.asname or node.name).partition(".")[0]
    return None


def _module_constants(tree: ast.Module) -> dict[str, object]:
    """The module-level names bound to a literal (a string, a tuple of them...) and nowhere else in the module:
    a parameter, a local, a rebinding or `+=` under the same name makes it no constant."""
    bindings = Counter(name for n in ast.walk(tree) if (name := _bound_name(n)))
    constants = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try:
                constants[node.targets[0].id] = ast.literal_eval(node.value)
            except ValueError:
                continue
    return {name: value for name, value in constants.items() if bindings[name] == 1}


def _constant_value(node: ast.expr | None, constants: dict[str, object]) -> object:
    """The value of NAME or NAME[<int>] when NAME is a module constant; None for anything else."""
    if isinstance(node, ast.Name):
        return constants.get(node.id)
    if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and isinstance(node.slice, ast.Constant)
            and isinstance(node.slice.value, int) and isinstance(seq := constants.get(node.value.id), tuple)
            and -len(seq) <= node.slice.value < len(seq)):
        return seq[node.slice.value]
    return None


def _argument(call: ast.Call, position: int, keyword: str) -> ast.expr | None:
    if len(call.args) > position:
        return call.args[position]
    return next((k.value for k in call.keywords if k.arg == keyword), None)


def _meanings(rel: str, tree: ast.Module) -> dict[str, str]:
    """What a local name stands for when it is not itself: each name an import binds under an alias (`from polars
    import read_parquet as rp`) stands for what it imported; outside leitura.py a module's own `def _ler` makes
    the bare name `_ler` that function, not the lake reader."""
    meanings = {a.asname: a.name.rpartition(".")[2] for n in ast.walk(tree) if isinstance(n, ast.Import | ast.ImportFrom)
                for a in n.names if a.asname}
    if rel != LAKE_READ_HOME[0] and any(isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef) and n.name == LAKE_READ_HOME[1]
                                        for n in ast.walk(tree)):
        meanings[LAKE_READ_HOME[1]] = "a function of this module"
    return meanings


def _ler_imports(rel: str, tree: ast.Module) -> list[Finding]:
    """`from ...leitura import _ler`: a module holding _ler could hand it on to one the gate does not tie to it."""
    return [Finding(rel, "DF006", n.lineno, "_ler imported outside leitura.py: call a function of leitura, which names "
                    "its table there") for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)
            and (n.module or "").rpartition(".")[2] == "leitura" and any(a.name == LAKE_READ_HOME[1] for a in n.names)]


def _name_of(node: ast.AST, meanings: dict[str, str]) -> str | None:
    if isinstance(node, ast.Name):
        return meanings.get(node.id, node.id)
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _home_nodes(rel: str, tree: ast.Module) -> set[int]:
    """The ids of the nodes inside leitura._ler, the one place of ninho that may name a lake reader."""
    if rel != LAKE_READ_HOME[0]:
        return set()
    return {id(n) for d in tree.body if isinstance(d, ast.FunctionDef) and d.name == LAKE_READ_HOME[1]
            for n in ast.walk(d)}


def _read_call(rel: str, call: ast.Call, constants: dict[str, object], published: set[str] | None) -> list[Finding]:
    """DF006 for one call of _ler: a table that is not a module constant naming a published table (not looked
    at when ``published`` is None: the list cannot be read), a layer other than curated, an unpacked argument."""
    found = []
    if any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
        found.append(Finding(rel, "DF006", call.lineno, "_ler gets an unpacked argument (*args or **kwargs): spell "
                             "the table and the layer, so the gate can check them"))
    tabela = _argument(call, 1, "tabela")
    value = _constant_value(tabela, constants)
    if not isinstance(value, str):
        found.append(Finding(rel, "DF006", call.lineno, "_ler gets its table from something other than a constant "
                             "of this module: name the table in a constant, so the gate can check it"))
    elif published is not None and value not in published:
        found.append(Finding(rel, "DF006", call.lineno, f"ninho reads '{value}', not a published table: add it to "
                             f"PUBLICADAS ({PUBLISHED_LIST}) or read a published one"))
    camada = _argument(call, 3, "camada")
    layer = camada.value if isinstance(camada, ast.Constant) else _constant_value(camada, constants)
    if camada is not None and layer != PUBLISHED_LAYER:
        found.append(Finding(rel, "DF006", call.lineno, f"ninho reads the layer {layer!r}: the published tables are "
                             f"in data/{PUBLISHED_LAYER}"))
    return found


def lake_reads(rel: str, published: set[str] | str) -> list[Finding]:
    """DF006 in a file of ninho/: a lake reader named outside leitura._ler, _ler used other than called, and each
    call of _ler that reads a table outside the published list or outside data/curated; _ler imported by name.
    A name imported under an alias counts as what it imported. When the list cannot be read (``published`` is the
    reason), a file that calls _ler gets one finding that says why, in place of one per table, on line 0: no
    noqa reaches it."""
    try:
        tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError):
        return []  # ruff reports the syntax error
    constants, home, meanings = _module_constants(tree), _home_nodes(rel, tree), _meanings(rel, tree)
    called = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    reads = sorted((n for n in ast.walk(tree) if isinstance(n, ast.Call) and _name_of(n.func, meanings) == LAKE_READ_HOME[1]),
                   key=lambda n: (n.lineno, n.col_offset))
    found = _ler_imports(rel, tree)
    if isinstance(published, str) and reads:
        found.append(Finding(rel, "DF006", 0, f"the published list cannot be read, so no table of ninho can be checked "
                             f"(first call of _ler on line {reads[0].lineno}): {published}"))
    for call in reads:
        found += _read_call(rel, call, constants, None if isinstance(published, str) else published)
    for node in ast.walk(tree):
        name = _name_of(node, meanings)
        if name in LAKE_READERS and id(node) not in home:
            found.append(Finding(rel, "DF006", node.lineno, f"{name} outside leitura._ler: ninho reads the lake "
                                 "only there, so the gate sees each table it reads"))
        elif name == LAKE_READ_HOME[1] and not isinstance(node, ast.Constant) and id(node) not in called:
            found.append(Finding(rel, "DF006", node.lineno, "_ler used other than called: call it with a table constant"))
    return found


def _changes_modules(up: ast.AST | None) -> bool:
    """`sys.modules`, whose parent node is ``up``, is a target (`sys.modules[k] = m`, `del sys.modules[k]`), has a method that changes it
    called on it, or is handed to a call that may change it (`monkeypatch.setitem(sys.modules, ...)`)."""
    return ((isinstance(up, ast.Subscript) and not isinstance(up.ctx, ast.Load))
            or (isinstance(up, ast.Attribute) and up.attr in SYS_MODULES_WRITES)
            or isinstance(up, ast.Call | ast.keyword))


def import_tricks(rel: str) -> list[Finding]:
    """DF007 in a file of ninho/: `sys.path` named at all, `sys.modules` changed, and `from sys import path` or
    `modules` (a bare name the rule would lose). `import sys as s` counts as sys. Not caught: `sys.modules` bound
    to another name and changed through it, `importlib` loading a file by its path."""
    try:
        tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError):
        return []  # ruff reports the syntax error
    meanings = _meanings(rel, tree)
    parent = {id(child): node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    found = [Finding(rel, "DF007", n.lineno, f"from sys import {a.name}: ninho imports its code as a package")
             for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module == "sys"
             for a in n.names if a.name in {"path", "modules"}]
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                and meanings.get(node.value.id, node.value.id) == "sys"):
            continue
        if node.attr == "path":
            found.append(Finding(rel, "DF007", node.lineno, "sys.path in ninho: import the code as a package "
                                 "(ninho.financas...), never by putting its folder on the path"))
        elif node.attr == "modules" and _changes_modules(parent.get(id(node))):
            found.append(Finding(rel, "DF007", node.lineno, "sys.modules changed in ninho: import the real module; "
                                 "a fake of a third-party library takes '# noqa: DF007 -- why'"))
    return found


def _dotted(node: ast.expr) -> list[str]:
    """The parts of a called name: `datetime.datetime.now` is ['datetime', 'datetime', 'now']."""
    if isinstance(node, ast.Attribute):
        return [*_dotted(node.value), node.attr]
    return [node.id] if isinstance(node, ast.Name) else []


def _is_random(call: ast.Call) -> bool:
    """A call whose value changes per process: uuid4, now, time.time, anything of random or secrets."""
    parts = _dotted(call.func)
    return bool(parts) and (parts[-1] in RANDOM_CALLS or parts[-2:] == ["time", "time"]
                            or (len(parts) > 1 and parts[-2] in RANDOM_MODULES))


def random_params(rel: str) -> list[Finding]:
    """DF008: a random value (uuid4, now, time.time, random.*) in the arguments of a `parametrize` call.
    Not caught: a module constant that holds one, or a helper function that makes one."""
    try:
        tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError):
        return []  # ruff reports the syntax error
    params = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and _dotted(n.func)[-1:] == ["parametrize"]]
    inner = sorted({id(c): c for p in params for c in ast.walk(p) if isinstance(c, ast.Call) and _is_random(c)}.values(),
                   key=lambda c: (c.lineno, c.col_offset))
    return [Finding(rel, "DF008", c.lineno, "random value in parametrize: the test id changes per process "
                    "and xdist workers collect different tests; use a fixed value") for c in inner]


def _noqa_reason_has_comma(comment: str) -> bool:
    """A noqa whose reason, the text after ' -- ' up to the next '#', has a comma: SonarQube reads
    the comma as a list of codes (S7632, df-n8ac.71)."""
    m = NOQA.search(comment)
    if not m:
        return False
    _, dashes, reason = comment[m.end():].split("#")[0].partition(" -- ")
    return bool(dashes) and "," in reason


def _token_rule(rel: str, tok: tokenize.TokenInfo, sqlite_allowed: bool, backend: bool) -> Finding | None:
    """The project-rule finding one token breaks, if any."""
    if tok.type == tokenize.COMMENT:
        m = SUPPRESSION.search(tok.string)
        if m and not REASON.search(m["rest"]):
            return Finding(rel, "DF001", tok.start[0], "suppression without a reason: end it with ' -- why'")
        if _noqa_reason_has_comma(tok.string):
            return Finding(rel, "DF005", tok.start[0], "comma in the reason of a noqa: SonarQube reads it as a list of codes (S7632); reword it")
    elif tok.type in STRING_TOKENS and not sqlite_allowed and "sqlite:///" in tok.string:
        return Finding(rel, "DF002", tok.start[0], "SQLite URL spelled inline: use dataforge.compat.db_url()")
    elif tok.type == tokenize.NAME and backend and tok.string in DIRECT_DELTA_READS:
        return Finding(rel, "DF003", tok.start[0], f"app backend calls {tok.string}: read Delta through dataforge.delta_pool.read (df-5lk8)")
    return None


def _named_files(tokens: list[tokenize.TokenInfo]) -> set[str]:
    """The "<name>.py" files these tokens import or spell in a string."""
    names, importing = set(), False
    for tok in tokens:
        if tok.type == tokenize.NAME and tok.string in ("import", "from"):
            importing = True
        elif tok.type == tokenize.NEWLINE:
            importing = False
        elif importing and tok.type == tokenize.NAME:
            names.add(tok.string + ".py")
        if tok.type in STRING_TOKENS:
            names.update(w for w in (w.strip(".") for w in NOT_A_NAME.split(tok.string)) if w.endswith(".py"))
    return names


def _is_manual_script(rel: str) -> bool:
    """A comment line '# gate: manual-script -- why', with a reason after the marker."""
    for tok in _tokens(rel):
        body = tok.string.lstrip("#").strip() if tok.type == tokenize.COMMENT else ""
        if body.startswith(MANUAL_SCRIPT) and body[len(MANUAL_SCRIPT):].strip():
            return True
    return False


def _workspace_orphans(folder: str, rels: list[str]) -> list[Finding]:
    jobs = {m["rel"] for job in (ROOT / folder / "jobs").rglob("*.yaml")
            for m in JOB_SCRIPT.finditer(job.read_text(encoding="utf-8"))}
    named = {r: _named_files(_tokens(r)) for r in rels if not _is_workspace_test(r)}
    found = []
    for rel in rels:
        m = WORKSPACE_SCRIPT.fullmatch(rel[len(folder) + 1:])
        if m is None or m["rel"] in jobs or _is_manual_script(rel):
            continue
        name = Path(rel).name
        if not any(name in names for other, names in named.items() if other != rel):
            found.append(Finding(rel, "DF004", 1, "no job runs this script and no other file of the workspace "
                                 "names it: remove it, or mark a hand-run tool '# gate: manual-script -- why'"))
    return found


def orphan_scripts(files: list[str]) -> list[Finding]:
    """DF004 a workspace script that no job runs and no other file of the workspace names (df-aq85)."""
    return [f for folder, rels in _by_workspace(files).items() for f in _workspace_orphans(folder, rels)]


def _by_workspace(files: list[str]) -> dict[str, list[str]]:
    """The files of each workspace (finance_workspace.split), by its folder; files outside one are left out."""
    groups = defaultdict(list)
    for rel in files:
        if found := finance_workspace.split(rel):
            groups[found[0]].append(rel)
    return groups


def _module_name(rel: str) -> str:
    parts = list(Path(rel).with_suffix("").parts)
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _imported_names(rel: str) -> set[str]:
    """Dotted names this package file imports (relative imports resolved) or spells in a string."""
    try:
        tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError):
        return set()  # ruff reports the syntax error
    here = _module_name(rel).split(".")
    package = here if rel.endswith("__init__.py") else here[:-1]
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                base = ".".join(package[: len(package) - node.level + 1] + ([node.module] if node.module else []))
            names.add(base)
            names.update(f"{base}.{a.name}" for a in node.names)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            names.update(PACKAGE_MODULE_NAME.findall(node.value))
    return names


def orphan_modules(files: list[str]) -> list[Finding]:
    """DF004 a module of the package that nothing outside the tests imports or names (df-aq85)."""
    modules = [r for r in files if r.startswith(PACKAGE) and Path(r).name not in ("__init__.py", "__main__.py")]
    if not modules:
        return []
    imported = {r: _imported_names(r) for r in files if r.startswith(PACKAGE)}
    outside = {m for pattern in PACKAGE_CALLER_FILES for f in ROOT.glob(pattern) if f.is_file()
               for m in PACKAGE_MODULE_NAME.findall(f.read_text(encoding="utf-8", errors="replace"))}
    return [Finding(rel, "DF004", 1, "no module of the package imports this one and nothing in pyproject, "
                    "CI or scripts/ names it: remove it (tests alone do not keep it alive)")
            for rel in modules if not _names_module(_callers_of(rel, imported) | outside, _module_name(rel))]


def _callers_of(rel: str, imported: dict[str, set[str]]) -> set[str]:
    """Every dotted name the package's other files import or spell."""
    return {n for other, names in imported.items() if other != rel for n in names}


def _names_module(names: set[str], module: str) -> bool:
    return any(n == module or n.startswith(module + ".") for n in names)


def collect_full(public: list[str], private: list[str]) -> list[Finding]:
    every = public + private
    found = (ruff(every) + project_rules(every) + import_contracts() + dependencies(public)
             + orphan_scripts(every) + orphan_modules(public))
    # Tests count as callers, but their own findings are fixtures and mocks, not dead code.
    # So are a published workspace's own tests (<workspace>/tests/), as for a private one below.
    found += [f for f in vulture(public) if not f.file.startswith(TESTS) and not _is_workspace_test(f.file)]
    for group in _by_workspace(private).values():  # each private workspace sees only its own functions.py
        # Its own tests (<workspace>/tests/) count as callers too, and are not dead code either.
        found += [f for f in vulture(group) if not _is_workspace_test(f.file)]
    return found


def _is_workspace_test(rel: str) -> bool:
    """<workspace>/tests/<...> (finance_workspace.split): a file inside a workspace's own tests/ directory."""
    found = finance_workspace.split(rel)
    return found is not None and found[1].startswith("tests/")


# ---------------------------------------------------------------------------- baseline


def count(findings: list[Finding]) -> Counts:
    out: Counts = defaultdict(lambda: defaultdict(int))
    for f in findings:
        out[f.file][f.code] += 1
    return {file: dict(codes) for file, codes in out.items()}


def load(path: Path) -> Counts:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def merged(*parts: Counts) -> Counts:
    out: Counts = {}
    for part in parts:
        for file, codes in part.items():
            out.setdefault(file, {}).update(codes)
    return out


def _pairs(counts: Counts) -> dict[tuple[str, str], int]:
    return {(file, code): n for file, codes in counts.items() for code, n in codes.items()}


def increases(old: Counts, new: Counts) -> list[tuple[str, str, int, int]]:
    before = _pairs(old)
    return sorted((f, c, before.get((f, c), 0), n) for (f, c), n in _pairs(new).items() if n > before.get((f, c), 0))


def decreases(old: Counts, new: Counts) -> list[tuple[str, str, int, int]]:
    after = _pairs(new)
    return sorted((f, c, n, after.get((f, c), 0)) for (f, c), n in _pairs(old).items() if after.get((f, c), 0) < n)


def write(path: Path, counts: Counts) -> None:
    data = {file: dict(sorted(codes.items())) for file, codes in sorted(counts.items()) if codes}
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _git_show(ref: str, rel: str) -> str | None:
    # Checked here as well as in argparse: check() can be called without main(), and the check
    # has to sit next to the git call for Sonar to see it (pythonsecurity:S8705, df-kza2).
    if not REF.fullmatch(ref):
        raise ValueError(f"not a git ref name: {ref!r}")
    r = _run(["git", "show", "--end-of-options", f"{ref}:{rel}"])
    return r.stdout if r.returncode == 0 else None


# ---------------------------------------------------------------------------- commands


def _report_rises(rises: list[tuple[str, str, int, int]], findings: list[Finding]) -> None:
    by_key = defaultdict(list)
    for f in findings:
        by_key[(f.file, f.code)].append(f)
    print("New findings (counted per file and rule; the lines below include the old ones):")
    for file, code, before, now in rises:
        print(f"\n  {file}  {code}: {before} -> {now}")
        for f in sorted(by_key[(file, code)], key=lambda f: f.line):
            print(f"    line {f.line}: {f.message}")
    print(
        "\nFix them. If one is a deliberate exception, suppress it on its line with a reason, e.g."
        "\n  # noqa: PLC0415 -- lazy import keeps CLI startup fast"
        "\nFor dead code that a framework calls, add the name to [tool.vulture] in pyproject.toml."
        "\nFor a dependency finding (deptry:DEP...), fix the dependencies in the manifest of its folder"
        "\n(pyproject.toml, or ninho/pyproject.toml for a file of ninho/), or declare the exception in its"
        "\n[tool.deptry] with a comment saying why."
    )


def _deferred() -> frozenset[str]:
    """The rules left to the end of the turn when the hook judges one edit (df-voysr): the first of two edits
    leaves an import unused or a name undefined until the second. The Stop hook, the commit and CI count them."""
    return MID_EDIT_RULES if os.environ.get(MID_EDIT_ENV) == "1" else frozenset()


def _only(counts: Counts, files: set[str], skip_full_only: bool = False) -> Counts:
    return {
        f: {c: n for c, n in counts.get(f, {}).items() if not (skip_full_only and c.startswith(FULL_ONLY_PREFIXES))}
        for f in files
    }


def _judge(paths: list[str], full: bool) -> tuple[list[Finding], Counts, list, list]:
    """Findings, their counts, and the counts that rose or fell against the baseline.

    No paths: the full gate over everything. Paths: only those files are judged; the fast gate
    runs ruff and project rules alone, `full` runs everything (dead code needs the whole program).
    """
    public, private = public_files(), private_files()
    baseline = merged(load(BASELINE), load(LOCAL_BASELINE))
    if not paths:
        findings = collect_full(public, private)
        current = count(findings)
        return findings, current, increases(baseline, current), decreases(baseline, current)
    scope = set(public) | set(private)
    files = {r for r in map(_relative, paths) if r in scope}
    if full:
        findings = collect_full(public, private)
        judged = files | {PYPROJECT_NAME}  # broken import contracts and unused dependencies are reported there
        old, now = _only(baseline, judged), _only(count(findings), judged)
        return findings, now, increases(old, now), decreases(old, now)
    findings = ruff(sorted(files)) + project_rules(sorted(files))
    old, now = _only(baseline, files, skip_full_only=True), _only(count(findings), files)
    for counts in (old, now):  # out of both sides: neither a rise nor a fall that lowers the baseline
        for codes in counts.values():
            for code in _deferred():
                codes.pop(code, None)
    return findings, now, increases(old, now), decreases(old, now)


def _lower(falls: list[tuple[str, str, int, int]], stage: bool) -> None:
    """Write the fallen counts into whichever baseline holds them; never raises a count."""
    for path in (BASELINE, LOCAL_BASELINE):
        data = load(path)
        hits = [(f, c, now) for f, c, _before, now in falls if c in data.get(f, {}) and now < data[f][c]]
        if not hits:
            continue
        for file, code, now in hits:
            if now:
                data[file][code] = now
            else:
                del data[file][code]
        write(path, data)
        if stage and path == BASELINE:
            _run(["git", "add", str(path)])
    print("baseline lowered:")
    for file, code, before, now in falls:
        print(f"  {file}  {code}: {before} -> {now}")


def _baseline_raised(base_ref: str) -> bool:
    old = _git_show(base_ref, BASELINE.relative_to(ROOT).as_posix())
    if old is None:
        print(f"\n(no baseline at {base_ref}; skipping the raise check)")
        return False
    raised = increases(json.loads(old), load(BASELINE))
    if raised:
        print(f"\nThe committed baseline was raised against {base_ref}. It only goes down:")
        for file, code, before, now in raised:
            print(f"  {file}  {code}: {before} -> {now}")
    return bool(raised)


def check(paths: list[str], base_ref: str | None, full: bool, stage: bool = False) -> int:
    _check_tool_versions()
    findings, current, rises, falls = _judge(paths, full)
    if falls:
        _lower(falls, stage)
    if rises:
        _report_rises(rises, findings)
    raised = bool(base_ref) and _baseline_raised(base_ref)
    parados = _stale_docs()
    if rises or raised:
        why = [f"{len(rises)} file/rule counts above the baseline"] * bool(rises) + ["baseline raised"] * raised
        print(f"\nquality gate: failed ({', '.join(why)})")
        return 1
    print(f"quality gate: ok ({sum(sum(c.values()) for c in current.values())} findings, none new{parados})")
    return 0


def _stale_docs() -> str:
    """Print the stale-doc report (warnings only); the suffix for the final line: the doc citations
    of a changed symbol to read, those whose doc line the branch updated, and the docs to review. Never raises."""
    try:
        if str(HERE) not in sys.path:
            sys.path.insert(0, str(HERE))
        import docs_parados  # noqa: PLC0415 -- inside the try so an error of the warning never breaks the gate

        r = docs_parados.relatorio(ROOT)
    except Exception as error:  # noqa: BLE001 -- the warning is advisory so any failure is printed and not raised
        print(f"docs: stale-doc check failed: {error}")
        return ""
    print("\n".join(r.linhas))
    return (f"; {r.a_ler} doc citation{'s' * (r.a_ler != 1)} to read, {r.mexidas} updated, "
            f"{r.a_rever} doc{'s' * (r.a_rever != 1)} to review")


def update(allow_increase: bool) -> int:
    _check_tool_versions()
    public, private = public_files(), private_files()
    findings = collect_full(public, private)
    broken = [f for f in findings if f.code == "import-contract"]
    if broken:
        print(broken[0].message)
        print("\nImport contracts cannot be baselined: fix the import, or add an ignore_imports entry with a reason.")
        return 1
    current = count(findings)
    baseline = merged(load(BASELINE), load(LOCAL_BASELINE))
    rises = increases(baseline, current)
    accepted: Counts = current
    if not allow_increase:
        # Lower what fell; a count above the baseline keeps its old value, so check still fails on it.
        old = _pairs(baseline)
        accepted = defaultdict(dict)
        for (file, code), n in _pairs(current).items():
            if min(n, old.get((file, code), 0)):
                accepted[file][code] = min(n, old[(file, code)])
    shared = set(public)
    write(BASELINE, {f: c for f, c in accepted.items() if f in shared})
    write(LOCAL_BASELINE, {f: c for f, c in accepted.items() if f not in shared})
    print(f"baseline updated: {sum(sum(c.values()) for c in accepted.values())} findings")
    if rises and not allow_increase:
        print(f"{len(rises)} file/rule counts are above the baseline and were not accepted; check reports them.")
    return 0


def _ref_name(value: str) -> str:
    if not REF.fullmatch(value):
        raise argparse.ArgumentTypeError(f"not a git ref name: {value!r}")
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p_check = sub.add_parser("check", help="fail on findings above the baseline")
    p_check.add_argument("files", nargs="*", help="limit to these files (fast: ruff and project rules)")
    p_check.add_argument("--full", action="store_true", help="with FILE...: run the full gate, judge only these files")
    p_check.add_argument("--base-ref", type=_ref_name, help="also fail if the committed baseline rose against this git ref")
    p_check.add_argument("--stage", action="store_true", help="git add the published baseline after lowering it")
    p_update = sub.add_parser("update", help="rewrite the baseline from the current findings")
    p_update.add_argument("--allow-increase", action="store_true", help="accept counts above the baseline")
    args = parser.parse_args()
    if args.command == "check":
        return check(args.files, args.base_ref, args.full, args.stage)
    return update(args.allow_increase)


if __name__ == "__main__":
    sys.exit(main())
