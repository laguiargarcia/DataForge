"""Doc citations to read (df-knuto): a warning, never a failure, for each doc line that cites a symbol
(`path::name` or a bare `::name`) whose definition this branch changed, unless the branch changed that
doc line too. Also names the docs to review (df-quc8b): those whose front matter code: covers a
changed file while the branch left their text as it was. And counts the sketch docs (`status:
esboço`). See docs/quality-gate.md, "Stale docs".

Changed files = the files that differ from the merge-base with origin/main, committed or not, plus the
untracked ones. A changed symbol = a name the file defined at the merge-base whose text differs in
the working tree: its body changed, or it was removed or renamed. A name that only moved (the same
text on other lines) did not change. What the text of a name is, per kind of file (the readers of
scripts/arquitetura/docs.py, which also reads the citations):

- .py: a def or class from its first decorator to its last line, so a class changes when one of its
  methods does; an assignment, its lines.
- .c4: an element from its line to the `}` that closes its body; an arrow, its line.
- .yaml/.yml: a key from its line to the next key at its column or left of it (a parent key holds
  its children).
- .toml: a table from its header to the next header (a table holds the tables under it); a key, its line.
- .ts/.tsx/.js/.jsx/.mjs/.cjs: a declaration from its line through the indented lines after it and
  the `}`, `)` or `]` at column 0 that closes it; an `export { ... }` name, the lines of that list.

A changed doc line = a line a hunk of the doc's diff touches (a mode change alone touches none); every
line of an untracked doc counts as changed, so it never warns. A doc moved with `git mv` is compared
with the file it was at the merge-base (git's rename detection), so moving it changes no line. The
gate's final line counts the warnings, the citations of a changed symbol on changed doc lines and the
docs to review (Relatorio).

Only the changed files of those kinds are read, and the docs only when one of their symbols changed,
so the check stays cheap on the hook that runs at each edit.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path, PurePosixPath
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # scripts/: arquitetura.docs

from arquitetura import docs

BASE = "origin/main"
DOCS = "docs"
LIMITE = 10  # docs to review named per run; the broader rest is counted (df-quc8b)
NOMEADOS = 3  # changed files named per doc to review
_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(?P<de>\d+)(?:,(?P<n>\d+))? @@", re.MULTILINE)


def _run(root: Path, *args: str) -> str | None:
    r = subprocess.run(["git", *args], cwd=root, capture_output=True, encoding="utf-8", errors="replace", check=False)
    return r.stdout if r.returncode == 0 else None


def _git(root: Path, *args: str) -> list[str] | None:
    out = _run(root, *args)
    return None if out is None else [p for p in out.split("\0") if p]


def merge_base(root: Path, base: str = BASE) -> str | None:
    mb = _git(root, "merge-base", base, "HEAD")
    return mb[0].strip() if mb else None


def mudados(root: Path, mb: str) -> set[str]:
    """The changed files of the branch (module docstring)."""
    diff = _git(root, "diff", "-z", "--no-renames", "--name-only", mb) or []
    novos = _git(root, "ls-files", "-z", "--others", "--exclude-standard") or []
    return set(diff) | set(novos)


def ler_docs(root: Path) -> dict[str, dict]:
    """{doc path: front matter} of every docs/**/*.md with a front matter that reads."""
    out = {}
    for f in sorted((root / DOCS).rglob("*.md")):
        try:
            fm = docs.ler_front_matter(f)
        except (ValueError, OSError):
            continue  # a broken front matter is docs.py conferir's to report
        if fm:
            out[f.relative_to(root).as_posix()] = fm
    return out


def _agora(root: Path, path: str) -> str:
    f = root / path
    return f.read_text(encoding="utf-8", errors="replace") if f.is_file() else ""


def simbolos_mudados(root: Path, mb: str, changed: set[str]) -> dict[str, tuple[set[str], set[str]]]:
    """{file: (the names it defined at the merge-base, those that changed)} of the changed files whose
    symbols docs.py reads. A file new in the branch has no name a doc could cite before; a file that
    does not parse now is left out until it does."""
    out = {}
    for path in sorted(changed):
        if PurePosixPath(path).suffix not in docs.SIMBOLOS:
            continue
        antes = _run(root, "show", f"{mb}:{path}")
        if antes is None:
            continue
        try:
            velho, novo = docs.textos_simbolos(path, antes), docs.textos_simbolos(path, _agora(root, path))
        except SyntaxError:
            continue
        out[path] = (set(velho), {nome for nome, texto in velho.items() if novo.get(nome) != texto})
    return out


def _veio_de(root: Path, mb: str, doc: str) -> str | None:
    """The path `doc` had at the merge-base, when the branch moved it there (git's rename detection)."""
    campos = _git(root, "diff", "-z", "-M", "--diff-filter=R", "--name-status", mb) or []
    return next((de for de, para in zip(campos[1::3], campos[2::3], strict=False) if para == doc), None)


def linhas_mudadas(root: Path, mb: str, doc: str) -> set[int] | None:
    """The lines of `doc` the branch added or changed: the ones a hunk of its diff touches (none when
    only its mode changed); None for all of them when git does not track the doc (untracked). A doc
    the branch moved is compared with the file it was at the merge-base, so moving it changes no line."""
    de = None if _run(root, "cat-file", "-e", f"{mb}:{doc}") is not None else _veio_de(root, mb, doc)
    if de:
        diff = _run(root, "diff", "-U0", "-M", mb, "--", de, doc) or ""
    else:
        diff = _run(root, "diff", "-U0", "--no-renames", mb, "--", doc) or ""
    hunks = list(_HUNK.finditer(diff))
    if not hunks and _run(root, "ls-files", "--error-unmatch", "--", doc) is None:
        return None
    return {n for h in hunks for n in range(int(h["de"]), int(h["de"]) + int(h["n"] or 1))}


def _distancia(code: list[str], path: str) -> int:
    """How far the closest code: path covering `path` sits above it, in path parts: 0 when the doc
    names the file itself, 1 for its folder, and so on. The closer, the more specific the doc."""
    partes = len(PurePosixPath(path).parts)
    return min(partes - len(PurePosixPath(c).parts) for c in code if docs.cobre([c], path))


def docs_a_rever(fms: dict[str, dict], changed: set[str], tocados: set[str],
                 limite: int = LIMITE) -> tuple[list[str], int]:
    """One line per doc whose code: covers a file the branch changed while the branch left the doc's text
    as it was (not in `tocados`; df-quc8b): the most specific first (the closest code: path above one of
    those files, then the most files covered, then the name), at most `limite`, then one line counting
    the rest; and how many docs."""
    achados = []
    for doc, fm in fms.items():
        code = fm.get("code") or []
        code = [code] if isinstance(code, str) else [c for c in code if isinstance(c, str) and c]
        cobertos = sorted(f for f in changed if docs.cobre(code, f)) if doc not in tocados else []
        if cobertos:
            achados.append((min(_distancia(code, f) for f in cobertos), -len(cobertos), doc, cobertos))
    linhas = []
    for _, _, doc, cobertos in sorted(achados)[:limite]:
        resto = len(cobertos) - NOMEADOS
        nomes = ", ".join(cobertos[:NOMEADOS]) + (f", +{resto}" if resto > 0 else "")
        linhas.append(f"review: {doc} covers {len(cobertos)} changed file{'s' * (len(cobertos) != 1)} "
                      f"({nomes}) and the branch left it as it was: does it still hold?")
    if len(achados) > limite:
        resto = len(achados) - limite
        linhas.append(f"review: and {resto} less specific doc{'s' * (resto != 1)} whose code: covers a changed file")
    return linhas, len(achados)


class Relatorio(NamedTuple):
    """What the gate prints, and the counts of its final line: the citations of a changed symbol on doc
    lines the branch left as they were (to read) and on lines it changed too (updated), and the docs
    whose code: covers a changed file the branch left as they were (to review)."""
    linhas: list[str]
    a_ler: int = 0
    mexidas: int = 0
    a_rever: int = 0


def _mexida(c: docs.Citacao, mudou: dict, linhas_de) -> bool | None:
    """None when the citation's symbol did not change; else whether the branch changed its doc line too."""
    velho, alterados = mudou.get(c.arquivo, (set(), set()))
    if docs.simbolo_de(c.nome, velho) not in alterados:
        return None
    linhas = linhas_de(c.doc)
    return linhas is None or c.linha in linhas


def a_ler(root: Path, mb: str, changed: set[str]) -> tuple[list[str], int]:
    """One warning per doc line that cites a changed symbol, when the branch left that line as it was;
    and how many such citations sit on doc lines the branch changed too."""
    mudou = simbolos_mudados(root, mb, changed)
    if not any(nomes for _, nomes in mudou.values()):
        return [], 0
    cache: dict[str, set[int] | None] = {}

    def linhas_de(doc: str) -> set[int] | None:
        if doc not in changed:
            return set()
        if doc not in cache:
            cache[doc] = linhas_mudadas(root, mb, doc)
        return cache[doc]

    avisos, mexidas = [], 0
    for c in dict.fromkeys(docs.citacoes_de_simbolo(root)):
        mexida = _mexida(c, mudou, linhas_de)
        if mexida:
            mexidas += 1
        elif mexida is not None:
            avisos.append(f"warning: {c.doc}:{c.linha} cites {c.arquivo}::{c.nome}, which this branch changed: "
                          "read the sentence")
    return avisos, mexidas


def tocados(root: Path, mb: str, changed: set[str], fms: dict[str, dict]) -> set[str]:
    """The docs whose text the branch changed: a doc only moved with `git mv`, or whose mode alone
    changed, keeps its text and is not one."""
    return {d for d in changed & fms.keys() if linhas_mudadas(root, mb, d) != set()}


def relatorio(root: Path, base: str | None = None) -> Relatorio:
    """The lines the gate prints (the sketch count, one warning per doc citation to read and one line
    per doc to review) and the counts."""
    base = base or BASE
    fms = ler_docs(root)
    lines = [f"docs: {sum(fm.get('status') == 'esboço' for fm in fms.values())} of {len(fms)} in sketch (status esboço)"]
    mb = merge_base(root, base)
    if mb is None:
        return Relatorio([*lines, f"docs: no merge-base with {base}; stale-doc check skipped"])
    changed = mudados(root, mb)
    avisos, mexidas = a_ler(root, mb, changed)
    rever, n_rever = docs_a_rever(fms, changed, tocados(root, mb, changed, fms))
    return Relatorio(lines + avisos + rever, len(avisos), mexidas, n_rever)


def docs_do_pr(root: Path, base: str | None = None) -> list[str]:
    """The docs to review of the whole branch (`docs_a_rever`): what the hook hands a session that has
    just opened its PR, to judge each one and say in the PR what it decided (df-quc8b)."""
    mb = merge_base(root, base or BASE)
    if mb is None:
        return []
    fms, changed = ler_docs(root), mudados(root, mb)
    return docs_a_rever(fms, changed, tocados(root, mb, changed, fms))[0]


def citacoes_dos_arquivos(root: Path, arquivos: list[str], base: str | None = None) -> list[str]:
    """The warnings of `a_ler` whose changed symbol is in one of `arquivos` (paths from the root): what
    the hook hands a session about the files it edited (df-k0gc3)."""
    mb = merge_base(root, base or BASE)
    if mb is None:
        return []
    avisos, _ = a_ler(root, mb, mudados(root, mb))
    return [a for a in avisos if any(f" cites {arquivo}::" in a for arquivo in arquivos)]


def main(argv: list[str]) -> None:
    """`docs_parados.py FILE...`: print the doc citations to read for these files; `docs_parados.py --pr`:
    print the docs to review of the branch. Never fails."""
    root = Path(__file__).resolve().parents[2]
    arquivos = [Path(a).resolve().relative_to(root).as_posix() for a in argv if Path(a).resolve().is_relative_to(root)]
    try:
        avisos = docs_do_pr(root) if argv == ["--pr"] else citacoes_dos_arquivos(root, arquivos)
    except Exception as erro:  # noqa: BLE001 -- a warning must never break the hook that calls it
        print(f"docs: stale-doc check failed: {erro}", file=sys.stderr)
        return
    if avisos:
        print("\n".join(avisos))


if __name__ == "__main__":
    main(sys.argv[1:])
