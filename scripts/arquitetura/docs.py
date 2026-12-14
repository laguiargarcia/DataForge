"""The doc of every element of the C4 model (df-8x0m.23.39.1): each element of arquitetura/*.c4,
at every level (people, systems, external systems, containers, databases and components, of today
and of the target), links exactly one doc under docs/, and that doc has a front matter.

    python3 scripts/arquitetura/docs.py conferir   # exit 1 with one `error:` line per problem
    python3 scripts/arquitetura/docs.py esbocar    # link and sketch every element without a doc

The link, in the element's body (after its tags), with the title `doc`; the address is relative to
arquitetura/, where every .c4 lives:

    motorHoje = componente 'Motor de execução' {
      link ../docs/subsystems/engine.md 'doc'
      ...

An element may also link more docs with the title `doc extra` (a contract or a reference doc of
that one box), in any number: `doc` stays the box's doc, the one `esbocar` writes and whose code:
must cover the box; a `doc extra` must only be well formed and exist with a front matter.

    cliAlvo = componente 'CLI (interface pública)' {
      link ../docs/caixas/casa.dataforge.cli.md 'doc'
      link ../docs/architecture-v2/engine-interface.md 'doc extra'

Several elements may share a doc: today's and the target's box of the same piece, or a reference
doc that covers more than one box. `conferir` fails, naming the element, when an element has no
`doc` link or more than one, when the address is not `../docs/<path>.md`, when the doc does not
exist, has no front matter or a front matter without topic, read_when, code or status (`esboço` or
`pronto`), when its code: does not cover every metadata.codigo path of the elements that link it
(a path is covered by itself or by a folder above it; the doc may add paths, and each code: path
must exist), and when a file under docs/caixas/ is linked by no `doc` or `doc extra`. A `doc extra`
fails the same way when its address is not ../docs/<path>.md or its doc is missing or has an
incomplete front matter, but its code: need not cover the box.

`conferir` also checks the line citations of every doc under docs/ and the finance workspace's docs/
(not docs/adr/, frozen, nor docs/INDEX.md, generated, nor the HISTORIA docs): each `path:N` and
`path:N-M`, and each bare `:N` or `:N-M`, which belongs to the last file cited before it in the same
doc (by a citation, or by a tracked file named alone in backticks; a name alone that could be
several files makes the next bare :N fail). A bare `::name` belongs to that last file too, and
fails unless the file was cited in the same paragraph or table cell (df-uo2l3.8). It fails, naming the doc, its line and the citation,
when the path names no file, could be several files, a bare :N follows no file, the range is not
one (line 0, or N-M with M < N), or the line is past the file's end. Only the files git tracks
count (git ls-files under the repo root). A path resolves from the repo root, else from the nearest
folder at or above a code: path of the doc (or the workspace root, in a GetFinance doc), else by its
end under a code: folder, else by its end anywhere in the repo.

It checks the symbol citations too, the preferred form (df-m6mm): `path::name`, whose path resolves
the same way and becomes the last file cited, failing when the file does not define the name. A name
is what the file's kind defines (SIMBOLOS): in a .py, a def, class or name an assignment binds, of
the module (also under a module-level if/try/with/for/while) and Class.name inside a class, nested
(Class.Inner.method);
in a .c4, an element's id (nested under its parents and `extend`) or its name alone, and an arrow
`source->target` as written or by the short names of its ends when exactly one arrow fits (the
form as written wins, so two arrows that differ only in how much of the ids they write are told
apart by writing the longer one in full); in a .yaml/.yml, a key alone or as its dotted path from the top; in a
.toml, a table by its full path (and those above it) and a key alone or with its table, never an
array item; in a .ts/.tsx/.js/.jsx/.mjs/.cjs, a function, class, const, let, var, interface, type
or enum at column 0, and the names of an `export { a, b as c }`. A symbol of any other kind of file fails, as does a .py that does not
parse.

`esbocar` gives every element without a `doc` link the doc of its Hoje/Alvo twin, when the twin
links one (the same piece: same id without the Hoje/Alvo suffix of each segment), or else the
sketch docs/caixas/<id>.md, where <id> is that id without suffixes (casaHoje.dataforgeHoje.motorHoje
-> casa.dataforge.motor, so today's and the target's box of the same piece share it), and writes the
link line into the element's definition in arquitetura/*.c4 (or prints it, when the definition is
not found exactly once). Then it writes every linked doc that does not exist yet as a sketch, from
the model only (titles, kind, descriptions, technology, codigo): status esboço, with the key
`gerado: <sha256 of the sketch without that line>`. A doc whose `gerado` still matches its text was
not edited by hand, so it is rewritten from the model when the model changed; any other existing doc
(edited, `status: pronto`, no `gerado`) and every link are never rewritten, so a second run changes
nothing. It reads arquitetura/modelo.json, so the command regenerates it from the .c4 before, and
again after when it wrote a link (df-gq2e5.4).

Front matter: the first line of the file is `---`, and the block ends at the next `---`. It is a
flat subset of YAML that this module reads by hand, so it runs under `python3 -S` (the bead hook):
only `key: value` lines (a plain value, a "double-quoted" JSON string, a 'single-quoted' string or
an inline list `[a, b]`) and `key:` followed by `- item` lines (a list); nothing nested.

    ---
    topic: Engine
    read_when: When working on DAG execution, task running, or job orchestration
    code:
      - dataforge/engine.py
      - dataforge/dag.py
    status: pronto
    ---

API, for the other scripts (put scripts/ on sys.path, as scripts/beads/check.py does). Only the
standard library:

    from arquitetura import docs
    docs.docs_por_elemento()      # {element id: doc path relative to the repo ("docs/x.md")}, from
                                  # modelo.load(); or docs_por_elemento(m) for a model dict. Only
                                  # the elements with a `doc` link of the form ../docs/<path>.md
    docs.extras_por_elemento()    # {element id: [doc path]} of the `doc extra` links of that form
    docs.peca(element_id)         # the id without Hoje/Alvo: the piece today's and the target's box share
    docs.ler_front_matter(path)   # {key: value} of a doc's front matter: topic, read_when (str),
                                  # code (list of str), status ('esboço' | 'pronto'), plus any other
                                  # key as written. {} when the file has no front matter;
                                  # ValueError on a line outside the subset above
    docs.citacoes_de_simbolo(raiz) # [Citacao(doc, linha, arquivo, nome)]: each path::name or bare
                                  # ::name of the docs conferir reads, whose path resolves to one file
    docs.textos_simbolos(arquivo, texto)  # {name: the text of the lines that define it}, for the
                                  # kinds of SIMBOLOS (module docstring of docs_parados.py says
                                  # what each kind spans); {} for another kind; SyntaxError for a
                                  # .py that does not parse
    docs.simbolo_de(nome, nomes)  # the name of `nomes` a citation means (an arrow by its short ends), or None
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # scripts/: arquitetura.modelo, finance_workspace

import finance_workspace
from arquitetura import modelo

REPO = modelo.REPO
FONTE = modelo.FONTE
TITULO = "doc"
EXTRA = "doc extra"
PREFIXO = "../"  # a link's address is relative to arquitetura/
CAIXAS = "docs/caixas"
STATUS = ("esboço", "pronto")
_CHAVE = re.compile(r"[A-Za-z_][\w-]*")
_PLANO = re.compile(r"[\w./-]+")
_ASPAS = re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"")
_ASPAS_OU_COMENTARIO = re.compile(_ASPAS.pattern + r"|//.*")
_LINK = re.compile(rf"\s*link\s+\S+\s+'{TITULO}'\s*")
# The history docs: gitignored, only in the main checkout (indice_docs.py leaves them out of the INDEX too)
HISTORIA = ("docs/superpowers", "docs/phases", "docs/gsd-workflow.md", "docs/workbook-handoff.md")
SEM_CITACOES = ("docs/adr", "docs/INDEX.md")  # frozen and generated: their citations are not checked
_ARQUIVO = r"(?:[\w.-]+/)*[\w.-]*\.[A-Za-z]\w*"  # a path that ends in a file extension, or a dotfile
_PARTE = r"[A-Za-z_](?:\w|-(?=\w))*"  # a name: a dash inside it, never a trailing one nor the one of ->
_SIMBOLO = rf"{_PARTE}(?:\.{_PARTE})*(?:->{_PARTE}(?:\.{_PARTE})*)?"  # name, a.b.c, or an arrow a.b->c.d
_CITACAO = re.compile(  # in order: `file` named alone, file::symbol, bare ::symbol, file:N[-M], bare :N[-M]
    rf"`(?P<nome>{_ARQUIVO})`"
    rf"|(?<![\w./:-])(?P<sarquivo>{_ARQUIVO})::(?P<simbolo>{_SIMBOLO})"
    rf"|(?<![\w./:-])::(?P<ssimbolo>{_SIMBOLO})"
    rf"|(?<![\w./:-])(?P<arquivo>{_ARQUIVO}):(?P<de>\d+)(?:-(?P<ate>\d+))?(?![\w:])"
    r"|(?<![\w./:-]):(?P<sde>\d+)(?:-(?P<sate>\d+))?(?![\w:.])")


def _links_doc(element: dict, titulo: str = TITULO) -> list[str]:
    return [link["url"] for link in element.get("links") or [] if link.get("title") == titulo]


def _caminho(url: str) -> str | None:
    """docs/<path>.md of a `doc` link address, or None when it has another form."""
    if not url.startswith(PREFIXO):
        return None
    path = url[len(PREFIXO):]
    parts = path.split("/")
    if parts[0] != "docs" or len(parts) == 1 or not path.endswith(".md") or any(p in ("", ".", "..") for p in parts):
        return None
    return path


def docs_por_elemento(m: dict | None = None) -> dict[str, str]:
    """{element id: doc path relative to the repo} for each element with one well-formed `doc` link."""
    m = modelo.load() if m is None else m
    out = {}
    for element in m["elements"]:
        urls = _links_doc(element)
        if len(urls) == 1 and (path := _caminho(urls[0])):
            out[element["id"]] = path
    return out


def extras_por_elemento(m: dict | None = None) -> dict[str, list[str]]:
    """{element id: [doc path relative to the repo]} of the well-formed `doc extra` links."""
    m = modelo.load() if m is None else m
    out = {}
    for element in m["elements"]:
        if paths := [p for url in _links_doc(element, EXTRA) if (p := _caminho(url))]:
            out[element["id"]] = paths
    return out


def _valor(text: str, where: str):
    text = text.strip()
    if text.startswith('"'):
        try:
            value = json.loads(text)
        except json.JSONDecodeError:
            raise ValueError(f"{where}: bad double-quoted string {text!r}") from None
        if not isinstance(value, str):
            raise ValueError(f"{where}: bad double-quoted string {text!r}")
        return value
    if text.startswith("'"):
        if text == "'" or not text.endswith("'"):
            raise ValueError(f"{where}: bad single-quoted string {text!r}")
        return text[1:-1].replace("''", "'")
    text = _sem_comentario(text)
    if ": " in text or text.endswith(":"):
        raise ValueError(f"{where}: a plain value with ': ' is not valid YAML, quote it: {text!r}")
    return text


def _sem_comentario(text: str) -> str:
    """`text` without a trailing ` # comment`, as YAML drops it from a plain value."""
    for i in range(1, len(text)):
        if text[i] == "#" and text[i - 1].isspace():
            return text[:i].rstrip()
    return text


def _partes(inner: str) -> list[str] | None:
    """`inner` split on the commas outside quotes; None when a quote is left open."""
    parts, start, quote, i = [], 0, None, 0
    while i < len(inner):
        ch = inner[i]
        if quote == '"' and ch == "\\":
            i += 1
        elif quote and ch == quote:
            quote = None
        elif not quote and ch in "\"'":
            quote = ch
        elif not quote and ch == ",":
            parts.append(inner[start:i])
            start = i + 1
        i += 1
    return None if quote else [*parts, inner[start:]]


def _lista(text: str, where: str) -> list[str]:
    inner = text.strip()[1:-1].strip()
    if not inner:
        return []
    items = _partes(inner)
    if items is None or not all(item.strip() for item in items):  # an unpaired quote or an empty item
        raise ValueError(f"{where}: bad inline list {text.strip()!r}")
    return [_valor(item, where) for item in items]


def _item(line: str) -> str | None:
    """The value of a `- item` line, or None when the line is not one."""
    rest = line.lstrip()
    return rest[1:].strip() if rest.startswith("-") and rest[1:2].isspace() else None


def _chave_valor(line: str, where: str) -> tuple[str, str]:
    key, colon, value = line.partition(":")
    if not colon or not _CHAVE.fullmatch(key) or (value and not value[0].isspace()):
        raise ValueError(f"{where}: not a flat `key: value` or `- item` line: {line!r}")
    return key, value.strip()


def _ler_valor(value: str, where: str):
    if value.startswith("[") and value.endswith("]"):
        return _lista(value, where)
    return _valor(value, where)


def ler_front_matter(path: Path | str) -> dict:
    """The front matter of the doc at `path` (see the module docstring)."""
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    out: dict = {}
    lista: list | None = None
    for number, line in enumerate(lines[1:], start=2):
        where = f"{path}:{number}"
        if line.strip() == "---":
            return out
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        item = _item(line)
        if item is not None and lista is not None:
            lista.append(_valor(item, where))
            continue
        key, value = _chave_valor(line, where)
        lista = None
        if value:
            out[key] = _ler_valor(value, where)
        else:
            out[key] = lista = []
    raise ValueError(f"{path}: the front matter opened on line 1 never closes with ---")


def _dentro_do_repo(code: str) -> bool:
    """A code: path is repo-relative POSIX: not empty, not absolute on POSIX or Windows, no `..`."""
    windows = PureWindowsPath(code)
    return bool(code.strip()) and not (code[:1] in "/\\" or windows.drive or windows.is_absolute()) \
        and ".." not in PurePosixPath(code).parts and ".." not in windows.parts


def cobre(code: list[str], path: str) -> bool:
    """Whether a code: list covers `path`: one of its paths is `path` or a folder above it."""
    return any(path == c or path.startswith(c.rstrip("/") + "/") for c in code)


def _problemas_doc(path: str, ids: list[str], por_id: dict, raiz: Path, cobrir: bool = True) -> list[str]:
    quem = ", ".join(ids)
    file = raiz / path
    if not file.is_file():
        return [f"error: {quem}: links {path}, which does not exist "
                "(python3 scripts/arquitetura/docs.py esbocar writes a sketch)"]
    try:
        fm = ler_front_matter(file)
    except ValueError as error:
        return [f"error: {quem}: the front matter of {path} is broken: {error}"]
    if not fm:
        return [f"error: {quem}: {path} has no front matter (--- on its first line; docs/documentation.md)"]
    problems = []
    for key in ("topic", "read_when"):
        if not isinstance(fm.get(key), str) or not fm[key].strip():
            problems.append(f"error: {quem}: the front matter of {path} has no {key}")
    code = fm.get("code")
    if not isinstance(code, list):
        problems.append(f"error: {quem}: the front matter of {path} has no code: list")
        code = []
    if fm.get("status") not in STATUS:
        problems.append(f"error: {quem}: the front matter of {path} has status {fm.get('status', '(none)')}, "
                        f"not one of {', '.join(STATUS)}")
    ruins = [c for c in code if not _dentro_do_repo(c)]
    problems += [f"error: {quem}: code: of {path} names {c!r}, not a path inside the repo" for c in ruins]
    problems += [f"error: {quem}: code: of {path} names {c}, which does not exist"
                 for c in code if c not in ruins and not (raiz / c).exists()]
    problems += [f"error: {eid}: code: of {path} does not cover its codigo path {p}"
                 for eid in ids if cobrir for p in modelo.codigo(por_id[eid]) if not cobre(code, p)]
    return problems


def _sob(path: str, prefixos: tuple[str, ...]) -> bool:
    return any(path == p or path.startswith(p + "/") for p in prefixos)


def _docs_com_citacoes(raiz: Path) -> list[str]:
    """docs/**/*.md and the finance workspace's docs/**/*.md (scripts/finance_workspace.py), without the
    ADRs, the INDEX and the history."""
    found = [f.relative_to(raiz).as_posix() for base in ("docs", f"{finance_workspace.FOLDER}/docs")
             if (raiz / base).is_dir() for f in (raiz / base).rglob("*.md")]
    return sorted(p for p in found if not _sob(p, HISTORIA + SEM_CITACOES))


def _arquivos(raiz: Path) -> set[str] | None:
    """The files git tracks under `raiz`, as repo-relative POSIX paths, so an ignored or untracked file
    on disk (a database under data/, a build) never resolves a citation; None when git cannot list them."""
    try:
        run = subprocess.run(["git", "-C", str(raiz), "ls-files", "-z"], capture_output=True, check=False)
    except OSError:
        return None
    if run.returncode != 0:
        return None
    return {p for p in run.stdout.decode("utf-8").split("\0") if p}


def _resolver(path: str, doc: str, code: list[str], arquivos: set[str]) -> list[str]:
    """The files `path`, as a doc cites it, may be: one when it resolves, none or several otherwise.
    In order: from the repo root; from the nearest folder at or above a code: path of the doc (and,
    in a GetFinance doc, from the workspace root); under a code: folder, by its end; anywhere in the
    repo, by its end. The first step that finds any file decides."""
    if path in arquivos:
        return [path]
    bases = [c.strip("/") for c in code if _dentro_do_repo(c)]
    perto: dict[int, set[str]] = defaultdict(set)
    ws = finance_workspace.FOLDER
    for base in bases + ([ws] if doc.startswith(ws + "/") else []):
        parts = PurePosixPath(base).parts
        for n in range(len(parts), 0, -1):
            if (candidate := "/".join(parts[:n]) + "/" + path) in arquivos:
                perto[n].add(candidate)
                break
    if perto:
        return sorted(perto[max(perto)])
    fim = "/" + path
    if bases and (found := sorted(f for f in arquivos if f.endswith(fim) and _sob(f, tuple(bases)))):
        return found
    return sorted(f for f in arquivos if f.endswith(fim))


# The last file cited, as _ler_citacao carries it: (as the doc writes it, its path or None when it
# names no one file, whether it was a path:N or path::name citation, whose own error was reported already).
_Ultimo = tuple[str, str | None, bool] | None


class _Linhas(NamedTuple):
    """A line citation to check: how to name it, its file, first line, last line."""
    quem: str
    arquivo: str
    de: int
    ate: int


class _Simbolo(NamedTuple):
    """A symbol citation to check: how to name it, its file, the name it says the file defines."""
    quem: str
    arquivo: str
    nome: str


def _um(found: list[str]) -> str | None:
    return found[0] if len(found) == 1 else None


def _ler_citado(texto: str, caminho: str, resolver, alvo) -> tuple[_Ultimo, str | tuple]:
    """A path:N or path::name citation: its file becomes the last one cited; `alvo(file)` is the check."""
    found = resolver(caminho)
    ultimo = (caminho, _um(found), True)
    if not found:
        return ultimo, f"{texto} cites no file of the repo"
    if len(found) > 1:
        return ultimo, f"{texto} could be {', '.join(found)}: write more of its path"
    return ultimo, alvo(found[0])


def _ler_solta(match: re.Match, ultimo: _Ultimo) -> tuple[_Ultimo, str | tuple | None]:
    """A bare :N[-M] or ::name, of the last file cited; it leaves that file the last one."""
    texto = match[0]
    if ultimo is None:
        return ultimo, f"{texto} follows no cited file"
    nome, arquivo, citado = ultimo
    if arquivo is not None:
        quem = f"{texto} (of {nome}, cited before it)"
        if match["ssimbolo"]:
            return ultimo, _Simbolo(quem, arquivo, match["ssimbolo"])
        de = int(match["sde"])
        return ultimo, _Linhas(quem, arquivo, de, int(match["sate"] or de))
    if citado:
        return ultimo, None
    return ultimo, f"{texto} follows `{nome}`, which names no one file of the repo"


def _ler_citacao(match: re.Match, ultimo: _Ultimo, resolver) -> tuple[_Ultimo, str | tuple | None]:
    """The last file cited after `match`, and what to check: None, a problem, a _Linhas or a _Simbolo.
    A file named alone counts when it is a file of the repo, and breaks the chain when it could be
    several, or when it is none and ends like a file whose symbols are read (`gone.py`): a bare `:N`
    after it would else fall on the file cited before (df-n0leg). Any other name that is no file
    (`edicao.db`, `powershell.exe`) is not a citation and leaves the last file as it was."""
    texto = match[0]
    if match["nome"]:
        found = resolver(match["nome"])
        if found or PurePosixPath(match["nome"]).suffix in SIMBOLOS:
            return (match["nome"], _um(found), False), None
        return ultimo, None
    if match["sarquivo"]:
        return _ler_citado(texto, match["sarquivo"], resolver, lambda f: _Simbolo(texto, f, match["simbolo"]))
    if match["arquivo"]:
        de = int(match["de"])
        return _ler_citado(texto, match["arquivo"], resolver,
                           lambda f: _Linhas(texto, f, de, int(match["ate"] or de)))
    return _ler_solta(match, ultimo)


def _texto(raiz: Path, arquivo: str) -> str:
    return (raiz / arquivo).read_text(encoding="utf-8", errors="replace")


def _faixa_errada(alvo: _Linhas, raiz: Path, cache: dict) -> str | None:
    """The problem of a line citation whose range is none or ends past its file."""
    chave = ("linhas", alvo.arquivo)
    if chave not in cache:
        cache[chave] = len(_texto(raiz, alvo.arquivo).splitlines())
    if alvo.de < 1 or alvo.ate < alvo.de:
        return f"{alvo.quem} is not a line range"
    if alvo.ate > cache[chave]:
        return f"{alvo.quem} is past the end of {alvo.arquivo} ({cache[chave]} lines)"
    return None


# Symbols: what each kind of file defines, as the names a path::name citation may give.

def _ligados(alvo: ast.expr) -> list[str]:
    """The names one assignment target binds: a name, or the names inside a tuple, list or *rest;
    `x.attr` and `x[i]` bind none (neither x nor i)."""
    if isinstance(alvo, ast.Name):
        return [alvo.id]
    if isinstance(alvo, ast.Starred):
        return _ligados(alvo.value)
    if isinstance(alvo, (ast.Tuple, ast.List)):
        return [nome for elt in alvo.elts for nome in _ligados(elt)]
    return []


def _nomes_alvo(node: ast.Assign | ast.AnnAssign | ast.AugAssign) -> list[str]:
    """The names an assignment binds (a, a, b of `a, b = ...`); not attributes nor subscripts."""
    alvos = node.targets if isinstance(node, ast.Assign) else [node.target]
    return [nome for alvo in alvos for nome in _ligados(alvo)]


def _blocos(node: ast.stmt) -> list[ast.stmt]:
    """The statements of a compound statement's bodies (if, try, with, for, while, the cases of a match)."""
    corpos = [getattr(node, campo, []) for campo in ("body", "orelse", "finalbody")]
    corpos += [parte.body for campo in ("handlers", "cases") for parte in getattr(node, campo, [])]
    return [stmt for corpo in corpos for stmt in corpo]


def _nomes_do_bloco(node: ast.stmt) -> list[str]:
    """The names a compound statement itself binds: the target of a for, the `as` of a with."""
    alvos = [node.target] if isinstance(node, (ast.For, ast.AsyncFor)) else []
    alvos += [item.optional_vars for item in getattr(node, "items", []) if item.optional_vars]
    return [nome for alvo in alvos for nome in _ligados(alvo)]


# A file's symbols: {name: [(first line, last line)]}, 1-based, one pair per place that defines it.
Trechos = dict[str, list[tuple[int, int]]]


def _guardar(trechos: dict, nome: str, trecho) -> None:
    trechos.setdefault(nome, []).append(trecho)


def _trechos_py_em(corpo: list[ast.stmt], prefixo: str, trechos: Trechos) -> None:
    for node in corpo:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            de = min([node.lineno, *(d.lineno for d in node.decorator_list)])
            _guardar(trechos, prefixo + node.name, (de, node.end_lineno))
            if isinstance(node, ast.ClassDef):
                _trechos_py_em(node.body, f"{prefixo}{node.name}.", trechos)
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            for nome in _nomes_alvo(node):
                _guardar(trechos, prefixo + nome, (node.lineno, node.end_lineno))
        elif isinstance(node, ast.TypeAlias):
            _guardar(trechos, prefixo + node.name.id, (node.lineno, node.end_lineno))
        else:  # if / try / with / for / while / match at this level still define names of it; a def's body does not
            for nome in _nomes_do_bloco(node):
                _guardar(trechos, prefixo + nome, (node.lineno, node.end_lineno))
            _trechos_py_em(_blocos(node), prefixo, trechos)


def _trechos_py(text: str) -> Trechos:
    """def, class and assignment of the module (also under if/try/with/for/while/match), and Class.name
    of their bodies: each from its first decorator, or its first line, to its last line. The target of
    a for and the `as` of a with, that whole statement."""
    trechos: Trechos = {}
    _trechos_py_em(ast.parse(text).body, "", trechos)
    return trechos


def _fixos(trechos: dict[str, list[list[int]]]) -> Trechos:
    return {nome: [(de, ate) for de, ate in pares] for nome, pares in trechos.items()}


_C4_DEF = re.compile(r"\s*(?:(?P<nome>[A-Za-z_]\w*)\s*=\s*[A-Za-z_]\w*|extend\s+(?P<extend>[\w.]+))(?![\w.])")
_C4_SETA = re.compile(r"\s*(?P<de>[\w.]+)\s+(?:-\[[\w-]*\])?->\s*(?P<para>[\w.]+)")


# Per open brace: the id its body nests under (or None), and the stretch its `}` closes (or None).
_Chave = tuple[str | None, list[int] | None]


def _abrir_fechar(limpa: str, aberta: _Chave, numero: int, pilha: list[_Chave]) -> None:
    """Push one entry per `{` of the line (the first one is `aberta`), pop one per `}`, ending the
    stretch of the element it closes at line `numero`."""
    for char in limpa:
        if char == "{":
            pilha.append(aberta)
            aberta = (None, None)
        elif char == "}" and pilha and (trecho := pilha.pop()[1]) is not None:
            trecho[1] = numero


def _definicao_c4(definicao: re.Match, pilha: list[_Chave], numero: int, trechos: dict) -> _Chave:
    """Keep the stretch of the element a line defines, under its id and its name alone; the entry its
    first `{` opens (an `extend` nests its body but names no element)."""
    pai = next((p + "." for p, _ in reversed(pilha) if p), "")
    rotulo = definicao["extend"] or pai + definicao["nome"]
    if not definicao["nome"]:
        return rotulo, None
    trecho = [numero, numero]
    for nome in dict.fromkeys((rotulo, definicao["nome"])):
        _guardar(trechos, nome, trecho)
    return rotulo, trecho


def _trechos_c4(text: str) -> Trechos:
    """The id of each element (nested under its parents and `extend`) and its name alone, from its
    line to the `}` that closes its body; each arrow `source->target` as written, its line."""
    trechos: dict[str, list[list[int]]] = {}
    pilha: list[_Chave] = []
    for numero, line in enumerate(text.splitlines(), start=1):
        limpa = _sem_aspas(line)
        aberta: _Chave = (None, None)
        if definicao := _C4_DEF.match(limpa):
            aberta = _definicao_c4(definicao, pilha, numero, trechos)
        elif seta := _C4_SETA.match(limpa):
            _guardar(trechos, f"{seta['de']}->{seta['para']}", [numero, numero])
        _abrir_fechar(limpa, aberta, numero, pilha)
    return _fixos(trechos)


_YAML_CHAVE = re.compile(r"(?P<chave>[\w.-]+|\"[^\"]*\"|'[^']*')[ \t]*:(?P<valor>.*)")
_YAML_BLOCO = re.compile(r"[|>][-+\d]*\s*(?:#.*)?")


def _chave_yaml(line: str) -> tuple[int, str, str] | None:
    """The column, the name and the value of the key a line opens, after any `- ` of a list item."""
    resto = line.lstrip()
    while resto.startswith("-") and resto[1:2].isspace():
        resto = resto[1:].lstrip()
    chave = _YAML_CHAVE.fullmatch(resto)
    if not chave or (chave["valor"] and not chave["valor"][0].isspace()):
        return None
    return len(line) - len(resto), chave["chave"].strip("'\""), chave["valor"].strip()


def _empilhar(coluna: int, pilha: list[tuple[int, list[int]]], ultima: int) -> None:
    """Close the stretches of the keys at `coluna` or deeper, at line `ultima`: a new key ends them."""
    while pilha and pilha[-1][0] >= coluna:
        pilha.pop()[1][1] = ultima


class _LeitorYaml:
    """The state of _trechos_yaml as it reads a file line by line."""

    def __init__(self) -> None:
        self.trechos: dict[str, list[list[int]]] = {}
        self.pilha: list[tuple[int, list[int]]] = []  # the open keys above this line: column, stretch
        self.caminho: list[tuple[int, str]] = []  # the keys above this line: column, name
        self.bloco: int | None = None  # the indentation a block scalar's text runs deeper than
        self.ultima = 0  # the last non-blank line

    def _no_bloco(self, line: str) -> bool:
        return self.bloco is not None and (not line.strip() or len(line) - len(line.lstrip()) > self.bloco)

    def _chave(self, chave: tuple[int, str, str], numero: int) -> None:
        coluna, nome, valor = chave
        _empilhar(coluna, self.pilha, self.ultima)
        self.caminho = [*(c for c in self.caminho if c[0] < coluna), (coluna, nome)]
        trecho = [numero, numero]
        self.pilha.append((coluna, trecho))
        for chamado in dict.fromkeys((nome, ".".join(k for _, k in self.caminho))):
            _guardar(self.trechos, chamado, trecho)
        self.bloco = coluna if _YAML_BLOCO.fullmatch(valor) else None

    def linha(self, numero: int, line: str) -> None:
        if not self._no_bloco(line):
            chave = _chave_yaml(line)
            if chave:
                self._chave(chave, numero)
            else:
                self.bloco = None
        if line.strip():
            self.ultima = numero

    def fim(self) -> Trechos:
        _empilhar(0, self.pilha, self.ultima)
        return _fixos(self.trechos)


def _trechos_yaml(text: str) -> Trechos:
    """Each key, alone and as its dotted path from the top (a list item's keys hang on the list's
    key), from its line to the last non-blank line before the next key at its column or left of it;
    the lines of a | or > block are text. A key of a flow mapping ({a: 1}) or an unquoted key with a
    space is not read."""
    leitor = _LeitorYaml()
    for numero, line in enumerate(text.splitlines(), start=1):
        leitor.linha(numero, line)
    return leitor.fim()


_TOML_TABELA = re.compile(r"\s*\[\[?\s*(?P<nome>[^\]]+?)\s*\]\]?\s*(?:#.*)?")
_TOML_PARTE = re.compile(r"[\w-]+|\"[^\"]*\"|'[^']*'")


def _sem_aspas_toml(chave: str) -> str:
    return ".".join(parte.strip().strip("'\"") for parte in chave.split("."))


def _chave_toml(line: str) -> str | None:
    """The key a line assigns: what stands before its first `=`, when that is a dotted key and no
    `==` (an array item like "pkg==1" is no key). A quoted key holding `=` is not read."""
    antes, igual, depois = line.partition("=")
    if not igual or depois.startswith("="):
        return None
    partes = _TOML_PARTE.findall(antes)
    if partes and "".join(_TOML_PARTE.sub("", antes).split()) == "." * (len(partes) - 1):
        return ".".join(parte.strip("'\"") for parte in partes)
    return None


def _fora_de_strings_toml(text: str):
    """Each line with its number and whether it starts outside a multi-line string."""
    dentro = False
    for numero, line in enumerate(text.splitlines(), start=1):
        yield numero, line, not dentro
        dentro ^= (line.count('"""') + line.count("'''")) % 2 == 1


def _tabela_toml(nome: str, numero: int, trechos: dict) -> tuple[str, list[int]]:
    """The table a header opens and its stretch, kept under its path and the tables above it."""
    tabela, aberta = _sem_aspas_toml(nome), [numero, numero]
    partes = tabela.split(".")
    for n in range(1, len(partes) + 1):  # [a.b] defines a too
        _guardar(trechos, ".".join(partes[:n]), aberta)
    return tabela, aberta


def _chave_toml_em(nome: str, tabela: str, numero: int, trechos: dict) -> None:
    for chamado in dict.fromkeys((nome, f"{tabela}.{nome}" if tabela else nome)):
        _guardar(trechos, chamado, [numero, numero])


def _trechos_toml(text: str) -> Trechos:
    """Each table (and the tables above it), from its header to the last non-blank line before the
    next header; each key alone and with its table, its line. The text of a multi-line string is not
    read."""
    trechos: dict[str, list[list[int]]] = {}
    tabela, aberta, ultima = "", [0, 0], 0
    for numero, line, fora in _fora_de_strings_toml(text):
        if fora and (cabeca := _TOML_TABELA.fullmatch(line)):
            aberta[1] = ultima
            tabela, aberta = _tabela_toml(cabeca["nome"], numero, trechos)
        elif fora and (nome := _chave_toml(line)):
            _chave_toml_em(nome, tabela, numero, trechos)
        if line.strip():
            ultima = numero
    aberta[1] = ultima
    return _fixos(trechos)


_JS_DEF = re.compile(r"^(?:export\s+(?:default\s+)?)?(?:declare\s+)?(?:abstract\s+)?(?:async\s+)?"
                     r"(?:function\s*\*?|class|const\s+enum|const|let|var|interface|type|enum)\s+"
                     r"(?!(?:extends|implements)\b)(?P<nome>[A-Za-z_$][\w$]*)", re.MULTILINE)
_JS_EXPORTA = re.compile(r"^export\s+(?:type\s+)?\{(?P<nomes>[^}]*)\}", re.MULTILINE)


def _fim_js(lines: list[str], linha: int) -> int:
    """The last line of the declaration at `linha` (1-based): the indented or blank lines after it,
    up to a `}`, `)` or `]` at column 0 that closes it, without the blank ones at its end."""
    fim = linha
    for numero, line in enumerate(lines[linha:], start=linha + 1):
        if line[:1].isspace() or not line:
            fim = numero if line.strip() else fim
            continue
        return numero if line[0] in "})]" else fim
    return fim


def _linha_js(text: str, inicio: int) -> int:
    return len(text[:inicio].splitlines()) + 1


def _trechos_js(text: str) -> Trechos:
    """function, class, const/let/var, interface, type and enum at column 0 (after export, export
    default, declare, abstract, async), from their line to the end _fim_js finds, and the names of an
    `export { a, b as c }` list (a, b and c) there, the lines of the list; text of a block comment or
    template string at column 0 is read too."""
    lines, trechos = text.splitlines(), {}
    for m in _JS_DEF.finditer(text):
        linha = _linha_js(text, m.start())
        _guardar(trechos, m["nome"], (linha, _fim_js(lines, linha)))
    for lista in _JS_EXPORTA.finditer(text):
        linha = _linha_js(text, lista.start())
        for item in lista["nomes"].split(","):
            for nome in item.replace(" as ", " ").split():
                _guardar(trechos, nome, (linha, linha + lista[0].count("\n")))
    return trechos


SIMBOLOS = {".py": _trechos_py, ".c4": _trechos_c4, ".yaml": _trechos_yaml, ".yml": _trechos_yaml,
            ".toml": _trechos_toml, **dict.fromkeys((".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"), _trechos_js)}


def _simbolos(arquivo: str, raiz: Path) -> set[str] | str:
    """The names `arquivo` defines, or the problem of reading them."""
    ler = SIMBOLOS.get(PurePosixPath(arquivo).suffix)
    if ler is None:
        *tipos, ultimo = SIMBOLOS
        tipo = PurePosixPath(arquivo).suffix or PurePosixPath(arquivo).name
        return (f"the symbols of a {tipo} file are not read "
                f"(cite a {', '.join(tipos)} or {ultimo} file by symbol, or this one by line)")
    try:
        return set(ler(_texto(raiz, arquivo)))
    except SyntaxError as error:
        return f"{arquivo} does not parse as Python ({error.msg}, line {error.lineno})"


def _ponta(curta: str, ponta: str) -> bool:
    """Whether `curta` names the arrow end `ponta`: the same id, or its last whole names."""
    return ponta == curta or ponta.endswith("." + curta)


def _setas(curta: str, nomes: set[str]) -> list[str]:
    """The arrows of `nomes` (`source->target`) whose two ends the arrow `curta` names by their ends."""
    de, _, para = curta.partition("->")
    return sorted(n for n in nomes if "->" in n
                  and _ponta(de, n.partition("->")[0]) and _ponta(para, n.partition("->")[2]))


_LINHA_AST = re.compile(r"\r\n|\r|\n")


def textos_simbolos(arquivo: str, texto: str) -> dict[str, str]:
    """{name: the text of the lines that define it} of a file of a kind SIMBOLOS reads ({} of any other
    kind); a SyntaxError for a .py that does not parse."""
    ler = SIMBOLOS.get(PurePosixPath(arquivo).suffix)
    if ler is None:
        return {}
    # the line numbers of each reader: ast counts only \n, \r\n and \r; the others count as splitlines does
    lines = _LINHA_AST.split(texto) if ler is _trechos_py else texto.splitlines()
    return {nome: "\n".join(line for de, ate in pares for line in lines[de - 1:ate])
            for nome, pares in ler(texto).items()}


def simbolo_de(nome: str, nomes: set[str] | dict) -> str | None:
    """The name of `nomes` a citation of `nome` means: itself, or the one arrow its short ends fit."""
    if nome in nomes:
        return nome
    setas = _setas(nome, set(nomes)) if "->" in nome else []
    return setas[0] if len(setas) == 1 else None


def _simbolo_errado(alvo: _Simbolo, raiz: Path, cache: dict) -> str | None:
    """The problem of a symbol citation whose file defines no such name; an arrow passes by the short
    names of its ends when exactly one arrow of the file fits them."""
    chave = ("simbolos", alvo.arquivo)
    if chave not in cache:
        cache[chave] = _simbolos(alvo.arquivo, raiz)
    nomes = cache[chave]
    if isinstance(nomes, str):
        return f"{alvo.quem}: {nomes}"
    if alvo.nome in nomes:
        return None
    setas = _setas(alvo.nome, nomes) if "->" in alvo.nome else []
    if len(setas) > 1:
        return (f"{alvo.quem} could be the arrow {' or '.join(setas)} of {alvo.arquivo}: "
                "write more of the ids of its ends")
    return None if setas else f"{alvo.quem}: {alvo.arquivo} defines no {alvo.nome}"


def _problema(alvo: str | tuple | None, raiz: Path, cache: dict) -> str | None:
    if isinstance(alvo, _Linhas):
        return _faixa_errada(alvo, raiz, cache)
    if isinstance(alvo, _Simbolo):
        return _simbolo_errado(alvo, raiz, cache)
    return alvo


def _trechos(lines: list[str]):
    """Each line with its number and the stretch it is in: a paragraph (a blank line or a heading
    ends it) or one row of a table."""
    trecho = 0
    for number, line in enumerate(lines, start=1):
        if not line.strip() or line.startswith(("#", "|")):
            trecho += 1
        yield number, trecho, line


def _longe_do_arquivo(match: re.Match, aqui: tuple, citado_em: tuple | None) -> str | None:
    """The problem of a bare ::name whose file was cited in another paragraph or table cell: deleting
    or moving that other text would hang the name on a different file without a sound."""
    if match["ssimbolo"] and citado_em is not None and aqui != citado_em:
        return f"{match[0]} has no file cited before it in its paragraph or table cell: write the path here"
    return None


def _lidas(doc: str, raiz: Path, arquivos: set[str]):
    """Each citation of `doc`, in order: its line number, the match, the problem of a bare ::name far
    from its file (or None), and what to check (None, a problem, a _Linhas or a _Simbolo)."""
    try:
        code = ler_front_matter(raiz / doc).get("code")
    except ValueError:
        code = None
    code = code if isinstance(code, list) else []
    ultimo, citado_em = None, None
    for number, trecho, line in _trechos((raiz / doc).read_text(encoding="utf-8").splitlines()):
        for match in _CITACAO.finditer(line):
            aqui = (trecho, line.count("|", 0, match.start()) if line.startswith("|") else 0)
            antes = ultimo
            ultimo, alvo = _ler_citacao(match, ultimo, lambda p: _resolver(p, doc, code, arquivos))
            if ultimo is not antes:
                citado_em = aqui
            yield number, _longe_do_arquivo(match, aqui, citado_em), alvo


def _citacoes_de(doc: str, raiz: Path, arquivos: set[str], cache: dict) -> list[str]:
    return [f"error: {doc}:{number}: {problema}" for number, longe, alvo in _lidas(doc, raiz, arquivos)
            if (problema := longe or _problema(alvo, raiz, cache))]


class Citacao(NamedTuple):
    """A symbol citation of a doc: the doc, its line, the file the path resolved to, the name."""
    doc: str
    linha: int
    arquivo: str
    nome: str


def citacoes_de_simbolo(raiz: Path = REPO) -> list[Citacao]:
    """Each path::name and bare ::name of the docs conferir reads whose path resolves to one tracked
    file, whether or not that file defines the name; [] when git cannot list the files."""
    arquivos = _arquivos(raiz)
    if arquivos is None:
        return []
    return [Citacao(doc, number, alvo.arquivo, alvo.nome) for doc in _docs_com_citacoes(raiz)
            for number, _, alvo in _lidas(doc, raiz, arquivos) if isinstance(alvo, _Simbolo)]


def conferir_citacoes(raiz: Path = REPO) -> list[str]:
    """The citations of the docs that point at no file, past its end or at a name it does not define,
    one `error:` line each."""
    citantes = _docs_com_citacoes(raiz)
    arquivos, cache = _arquivos(raiz), {}
    if arquivos is None:
        return [f"error: git ls-files failed in {raiz}: the citations of the docs need the files git tracks"] \
            if citantes else []
    return [p for doc in citantes for p in _citacoes_de(doc, raiz, arquivos, cache)]


def conferir(m: dict, raiz: Path = REPO) -> list[str]:
    """The problems of the docs of `m` (module docstring), one `error:` line each; empty when fine."""
    por_id = {e["id"]: e for e in m["elements"]}
    problems = []
    for eid, element in sorted(por_id.items()):
        urls = _links_doc(element)
        if not urls:
            problems.append(f"error: {eid} has no doc link: add link ../{_padrao(eid)} '{TITULO}' to it "
                            "(python3 scripts/arquitetura/docs.py esbocar does it)")
        elif len(urls) > 1:
            problems.append(f"error: {eid} has {len(urls)} doc links ({', '.join(urls)}): keep one")
        elif _caminho(urls[0]) is None:
            problems.append(f"error: {eid}: doc link {urls[0]!r} is not ../docs/<path>.md")
        problems += [f"error: {eid}: {EXTRA} link {url!r} is not ../docs/<path>.md"
                     for url in _links_doc(element, EXTRA) if _caminho(url) is None]
    linked = docs_por_elemento(m)
    for path, ids in sorted(_agrupar(linked).items()):
        problems += _problemas_doc(path, ids, por_id, raiz)
    extras = _agrupar_extras(m)
    for path, ids in sorted(extras.items()):  # a doc that is also some box's `doc` was checked above
        if path not in linked.values():
            problems += _problemas_doc(path, ids, por_id, raiz, cobrir=False)
    caixas = raiz / CAIXAS
    if caixas.is_dir():
        problems += [f"error: {f.relative_to(raiz).as_posix()} is linked by no element of the model: remove it"
                     for f in sorted(caixas.rglob("*.md")) if f.relative_to(raiz).as_posix() not in {*linked.values(), *extras}]
    return problems + conferir_citacoes(raiz)


def _agrupar_extras(m: dict) -> dict[str, list[str]]:
    """{doc path: [element id]} of the `doc extra` links."""
    grupos = defaultdict(list)
    for eid, paths in sorted(extras_por_elemento(m).items()):
        for path in paths:
            grupos[path].append(eid)
    return grupos


def _agrupar(linked: dict[str, str]) -> dict[str, list[str]]:
    grupos = defaultdict(list)
    for eid, path in sorted(linked.items()):
        grupos[path].append(eid)
    return grupos


def _sem_sufixo(segment: str) -> str:
    for suffix in (modelo.HOJE, modelo.ALVO):
        if segment.endswith(suffix) and len(segment) > len(suffix):
            return segment[: -len(suffix)]
    return segment


def peca(eid: str) -> str:
    """The element id without the Hoje/Alvo suffix of each segment: the piece today's and the
    target's box share (casaHoje.dataforgeHoje.motorHoje -> casa.dataforge.motor)."""
    return ".".join(_sem_sufixo(s) for s in eid.split("."))


def _padrao(eid: str) -> str:
    """docs/caixas/<id without Hoje/Alvo>.md, the sketch of an element without a doc link."""
    return f"{CAIXAS}/{peca(eid)}.md"


def _sem_aspas(line: str) -> str:
    """The line without its quoted strings and its // comment: a // inside quotes starts no comment."""
    return _ASPAS_OU_COMENTARIO.sub("", line)


def _definicoes(name: str, kind: str, fonte: Path) -> list[tuple[Path, int]]:
    pattern = re.compile(rf"\s*{re.escape(name)}\s*=\s*{re.escape(kind)}\b.*\{{\s*")
    return [(f, i) for f in sorted(fonte.glob("*.c4"))
            for i, line in enumerate(f.read_text(encoding="utf-8").splitlines()) if pattern.fullmatch(line)]


def _ligar(element: dict, path: str, fonte: Path) -> str:
    """Write `link ../<path> 'doc'` into the element's definition; the message saying what was done."""
    eid = element["id"]
    line_link = f"link {PREFIXO}{path} '{TITULO}'"
    found = _definicoes(eid.rsplit(".", 1)[-1], element["kind"], fonte)
    if len(found) != 1:
        return f"{eid}: add `{line_link}` to its body in arquitetura/ (its definition was found {len(found)} times)"
    file, index = found[0]
    lines = file.read_text(encoding="utf-8").splitlines(keepends=True)
    depth, end = 0, len(lines)
    for i in range(index, len(lines)):
        if i > index and depth == 1 and _LINK.fullmatch(lines[i].rstrip("\n")):
            return f"{eid}: already linked in {file.name}; run python3 scripts/arquitetura/modelo.py gerar"
        clean = _sem_aspas(lines[i])
        depth += clean.count("{") - clean.count("}")
        if depth == 0:
            end = i
            break
    at = index + 1
    while at < end and lines[at].lstrip().startswith("#"):
        at += 1
    indent = re.match(r"\s*", lines[index]).group(0) + "  "
    lines.insert(at, f"{indent}{line_link}\n")
    file.write_text("".join(lines), encoding="utf-8")
    return f"{eid}: linked {path} in {file.name}"


def _escalar(text: str) -> str:
    return text if _PLANO.fullmatch(text) else json.dumps(text, ensure_ascii=False)


def _esboco(elements: list[dict]) -> str:
    titles = list(dict.fromkeys(e["title"] or e["id"] for e in elements))
    code = sorted({p for e in elements for p in modelo.codigo(e)})
    code = [p for p in code if not any(c != p and cobre([c], p) for c in code)]
    ids = ", ".join(e["id"] for e in elements)
    lines = ["---", f"topic: {json.dumps(' / '.join(titles), ensure_ascii=False)}",
             f"read_when: {json.dumps(f'Working on the C4 box {ids} or the code it covers', ensure_ascii=False)}"]
    lines += ["code:", *[f"  - {_escalar(p)}" for p in code]] if code else ["code: []"]
    lines += ["status: esboço", "---", "", f"# {' / '.join(titles)}", "",
              "Sketch (`status: esboço`), written by `python3 scripts/arquitetura/docs.py esbocar` from the C4 "
              "model (`arquitetura/`). Write the real doc over it and set `status: pronto`.", "",
              "| Element | Kind | Technology |", "| --- | --- | --- |"]
    lines += [f"| `{e['id']}` | {e['kind']} | {e.get('technology') or ''} |" for e in elements]
    for e in elements:
        if e.get("description"):
            lines += ["", f"`{e['id']}`: {e['description']}"]
    if code:
        lines += ["", "Code: " + ", ".join(f"`{p}`" for p in code) + "."]
    body = "\n".join(lines) + "\n"
    lines.insert(lines.index("status: esboço") + 1, f"gerado: {_assinatura(body)}")
    return "\n".join(lines) + "\n"


def _assinatura(text: str) -> str:
    return "sha256-" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _intocado(text: str) -> bool:
    """Whether `text` is a sketch exactly as `_esboco` wrote it: its `gerado:` line is the hash of the
    rest. A hash beats comparing against `_esboco` of the current model, which no longer knows the
    text the sketch was written from. It fails safe (the file is left alone) when any
    byte changed, a CRLF or added \\r included (the hash no longer matches), and when a line of a
    description also starts with `gerado: ` (more than one such line)."""
    lines = text.splitlines(keepends=True)
    assinadas = [i for i, line in enumerate(lines) if line.startswith("gerado: ")]
    if len(assinadas) != 1 or not text.startswith("---\n"):
        return False
    stored = lines[assinadas[0]].removeprefix("gerado: ").strip()
    return stored == _assinatura("".join(lines[: assinadas[0]] + lines[assinadas[0] + 1:]))


def esbocar(m: dict, raiz: Path = REPO, fonte: Path = FONTE) -> list[str]:
    """Link every element without a `doc` link to its twin's doc or its sketch path, then write every
    linked doc that does not exist as a sketch and rewrite every untouched sketch (`_intocado`) the
    model changed. The messages, one line per thing done."""
    por_id = {e["id"]: e for e in m["elements"]}
    messages = []
    linked = docs_por_elemento(m)
    gemeos = defaultdict(set)
    for eid, path in linked.items():
        gemeos[peca(eid)].add(path)
    for eid, element in sorted(por_id.items()):
        if not _links_doc(element):
            twin = gemeos[peca(eid)]
            linked[eid] = next(iter(twin)) if len(twin) == 1 else _padrao(eid)
            messages.append(_ligar(element, linked[eid], fonte))
    for path, ids in sorted(_agrupar(linked).items()):
        file = raiz / path
        # today's box first: the sketch describes what exists, then what the target changes
        elements = sorted((por_id[i] for i in ids), key=lambda e: (not modelo.e_hoje(e["id"]), e["id"]))
        if not file.exists():
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(_esboco(elements), encoding="utf-8")
            messages.append(f"{path}: sketch written for {', '.join(ids)}")
        elif _intocado(old := file.read_text(encoding="utf-8")) and old != (new := _esboco(elements)):
            file.write_text(new, encoding="utf-8")
            messages.append(f"{path}: sketch rewritten from the model for {', '.join(ids)}")
    return messages


def c4_mudou(messages: list[str]) -> bool:
    """Whether the `esbocar` messages say a .c4 changed or needs a hand edit."""
    return any(": linked " in msg or ": add `link" in msg for msg in messages)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("acao", choices=("conferir", "esbocar"))
    acao = parser.parse_args(argv).acao
    if acao == "esbocar":
        modelo.main(["gerar"])
        messages = esbocar(modelo.load())
        print("\n".join(messages) if messages else "every element links a doc that exists")
        if c4_mudou(messages):
            modelo.main(["gerar"])
            print("the .c4 changed: arquitetura/modelo.json regenerated from it")
        if messages:
            print("then rewrite the INDEX: python3 scripts/arquitetura/indice_docs.py gerar")
        return 0
    problems = conferir(modelo.load())
    if problems:
        print("\n".join(problems))
        return 1
    print(f"every element of {modelo.SAIDA.relative_to(REPO)} links a doc with front matter, "
          "and every citation of the docs points into its file")
    return 0


if __name__ == "__main__":
    sys.exit(main())
