"""Doc citations to read (df-knuto): a warning, never a failure, for each doc line that cites a symbol
(`path::name` or a bare `::name`) whose definition this branch changed, unless the branch changed that
doc line too. Also counts the sketch docs (`status: esboço`). See docs/quality-gate.md, "Stale docs".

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

Only the changed files of those kinds are read, and the docs only when one of their symbols changed,
so the check stays cheap on the hook that runs at each edit.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # scripts/: arquitetura.docs

from arquitetura import docs

BASE = "origin/main"
DOCS = "docs"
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


def linhas_mudadas(root: Path, mb: str, doc: str) -> set[int] | None:
    """The lines of `doc` the branch added or changed; None for all of them (a doc git does not diff:
    untracked)."""
    diff = _run(root, "diff", "-U0", "--no-renames", mb, "--", doc) or ""
    hunks = list(_HUNK.finditer(diff))
    if not hunks:
        return None
    return {n for h in hunks for n in range(int(h["de"]), int(h["de"]) + int(h["n"] or 1))}


def a_ler(root: Path, mb: str, changed: set[str]) -> list[str]:
    """One warning per doc line that cites a changed symbol, when the branch left that line as it was."""
    mudou = simbolos_mudados(root, mb, changed)
    if not any(nomes for _, nomes in mudou.values()):
        return []
    linhas: dict[str, set[int] | None] = {}
    avisos = []
    for c in docs.citacoes_de_simbolo(root):
        if c.arquivo not in mudou or docs.simbolo_de(c.nome, mudou[c.arquivo][0]) not in mudou[c.arquivo][1]:
            continue
        if c.doc in changed:
            if c.doc not in linhas:
                linhas[c.doc] = linhas_mudadas(root, mb, c.doc)
            if linhas[c.doc] is None or c.linha in linhas[c.doc]:
                continue
        avisos.append(f"warning: {c.doc}:{c.linha} cites {c.arquivo}::{c.nome}, which this branch changed: "
                      "read the sentence")
    return list(dict.fromkeys(avisos))


def relatorio(root: Path, base: str | None = None) -> list[str]:
    """The lines the gate prints: the sketch count and one warning per doc citation to read."""
    base = base or BASE
    fms = ler_docs(root)
    lines = [f"docs: {sum(fm.get('status') == 'esboço' for fm in fms.values())} of {len(fms)} in sketch (status esboço)"]
    mb = merge_base(root, base)
    if mb is None:
        return [*lines, f"docs: no merge-base with {base}; stale-doc check skipped"]
    return lines + a_ler(root, mb, mudados(root, mb))
