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

`conferir` also checks the line citations of every doc under docs/ and workspaces/GetFinance/docs/
(not docs/adr/, frozen, nor docs/INDEX.md, generated, nor the HISTORIA docs): each `path:N` and
`path:N-M`, and each bare `:N` or `:N-M`, which belongs to the last file cited before it in the same
doc (by a citation, or by a tracked file named alone in backticks; a name alone that could be
several files makes the next bare :N fail). It fails, naming the doc, its line and the citation,
when the path names no file, could be several files, a bare :N follows no file, the range is not
one (line 0, or N-M with M < N), or the line is past the file's end. Only the files git tracks
count (git ls-files under the repo root). A path resolves from the repo root, else from the nearest folder at or above a code: path of the doc (or the workspace root, in a
GetFinance doc), else by its end under a code: folder, else by its end anywhere in the repo.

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
nothing. It reads arquitetura/modelo.json: after
it changes a .c4, run `python3 scripts/arquitetura/modelo.py gerar`.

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
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path, PurePosixPath, PureWindowsPath

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # scripts/: arquitetura.modelo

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
_LINK = re.compile(rf"\s*link\s+\S+\s+'{TITULO}'\s*")
# The history docs: gitignored, only in the main checkout (indice_docs.py leaves them out of the INDEX too)
HISTORIA = ("docs/superpowers", "docs/phases", "docs/gsd-workflow.md", "docs/workbook-handoff.md")
SEM_CITACOES = ("docs/adr", "docs/INDEX.md")  # frozen and generated: their citations are not checked
GETFINANCE = "workspaces/GetFinance"
_ARQUIVO = r"(?:[\w.-]+/)*[\w.-]*\.[A-Za-z]\w*"  # a path that ends in a file extension, or a dotfile
_CITACAO = re.compile(  # in order: `file` named alone, file:N[-M], bare :N[-M]
    rf"`(?P<nome>{_ARQUIVO})`"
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


def _cobre(code: list[str], path: str) -> bool:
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
                 for eid in ids if cobrir for p in modelo.codigo(por_id[eid]) if not _cobre(code, p)]
    return problems


def _sob(path: str, prefixos: tuple[str, ...]) -> bool:
    return any(path == p or path.startswith(p + "/") for p in prefixos)


def _docs_com_citacoes(raiz: Path) -> list[str]:
    """docs/**/*.md and workspaces/GetFinance/docs/**/*.md, without the ADRs, the INDEX and the history."""
    found = [f.relative_to(raiz).as_posix() for base in ("docs", f"{GETFINANCE}/docs")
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
    for base in bases + ([GETFINANCE] if doc.startswith(GETFINANCE + "/") else []):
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
# names no one file, whether it was a path:N citation, whose own error was reported already).
_Ultimo = tuple[str, str | None, bool] | None


def _ler_citacao(match: re.Match, ultimo: _Ultimo, resolver) -> tuple[_Ultimo, str | tuple | None]:
    """The last file cited after `match`, and what to check: None, a problem, or (how to name the
    citation, its file, first line, last line). A file named alone counts when it is a file of the
    repo, and breaks the chain when it could be several; a name that is no file (`edicao.db`,
    `powershell.exe`) is not a citation and leaves the last file as it was."""
    texto = match[0]
    if match["nome"]:
        found = resolver(match["nome"])
        return ((match["nome"], found[0] if len(found) == 1 else None, False) if found else ultimo), None
    if match["arquivo"]:
        found = resolver(match["arquivo"])
        ultimo = (match["arquivo"], found[0] if len(found) == 1 else None, True)
        if len(found) != 1:
            return ultimo, (f"{texto} could be {', '.join(found)}: write more of its path" if found
                            else f"{texto} cites no file of the repo")
        return ultimo, (texto, found[0], int(match["de"]), int(match["ate"] or match["de"]))
    if ultimo is None:
        return ultimo, f"{texto} follows no cited file"
    nome, arquivo, citado = ultimo
    if arquivo is None:
        return ultimo, None if citado else f"{texto} follows `{nome}`, which names no one file of the repo"
    return ultimo, (f"{texto} (of {nome}, cited before it)", arquivo, int(match["sde"]), int(match["sate"] or match["sde"]))


def _faixa_errada(alvo: tuple[str, str, int, int], raiz: Path, linhas: dict[str, int]) -> str | None:
    """The problem of a citation (_ler_citacao's check) whose range is none or ends past its file."""
    quem, arquivo, de, ate = alvo
    if arquivo not in linhas:
        linhas[arquivo] = len((raiz / arquivo).read_text(encoding="utf-8", errors="replace").splitlines())
    if de < 1 or ate < de:
        return f"{quem} is not a line range"
    if ate > linhas[arquivo]:
        return f"{quem} is past the end of {arquivo} ({linhas[arquivo]} lines)"
    return None


def _citacoes_de(doc: str, raiz: Path, arquivos: set[str], linhas: dict[str, int]) -> list[str]:
    try:
        code = ler_front_matter(raiz / doc).get("code")
    except ValueError:
        code = None
    code = code if isinstance(code, list) else []
    problems, ultimo = [], None
    for number, line in enumerate((raiz / doc).read_text(encoding="utf-8").splitlines(), start=1):
        for match in _CITACAO.finditer(line):
            ultimo, alvo = _ler_citacao(match, ultimo, lambda p: _resolver(p, doc, code, arquivos))
            if isinstance(alvo, tuple):
                alvo = _faixa_errada(alvo, raiz, linhas)
            if alvo:
                problems.append(f"error: {doc}:{number}: {alvo}")
    return problems


def conferir_citacoes(raiz: Path = REPO) -> list[str]:
    """The line citations of the docs that point at no file or past its end, one `error:` line each."""
    citantes = _docs_com_citacoes(raiz)
    arquivos, linhas = _arquivos(raiz), {}
    if arquivos is None:
        return [f"error: git ls-files failed in {raiz}: the line citations of the docs need the files git tracks"] \
            if citantes else []
    return [p for doc in citantes for p in _citacoes_de(doc, raiz, arquivos, linhas)]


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
    return _ASPAS.sub("", line.split("//", 1)[0])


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
    code = [p for p in code if not any(c != p and _cobre([c], p) for c in code)]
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
    m = modelo.load()
    if acao == "esbocar":
        messages = esbocar(m)
        print("\n".join(messages) if messages else "every element links a doc that exists")
        if c4_mudou(messages):
            print("the .c4 changed: run python3 scripts/arquitetura/modelo.py gerar, then conferir")
        if messages:
            print("then rewrite the INDEX: python3 scripts/arquitetura/indice_docs.py gerar")
        return 0
    problems = conferir(m)
    if problems:
        print("\n".join(problems))
        return 1
    print(f"every element of {modelo.SAIDA.relative_to(REPO)} links a doc with front matter, "
          "and every line citation of the docs points into its file")
    return 0


if __name__ == "__main__":
    sys.exit(main())
