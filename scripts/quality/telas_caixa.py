"""Two source files of ninho/telas/src whose names differ only in case (df-9d1gl.3): `import './Saude'`
beside a `saude.ts` resolves to the wrong file on a disk that ignores case (Windows, macOS), and tsc
refuses the build there (df-n8ac.56.8). Two files clash when they sit in the same folder and their
names up to the first dot are equal ignoring case but not equal (Saude.tsx and saude.ts clash;
Saude.tsx and Saude.test.tsx do not). The house pattern avoids it: the component Xxx.tsx, its logic
xxxLogica.ts (df-fghwr).

The pre-commit hook passes the staged files of ninho/telas/src; they are checked together with the
versioned ones (`git ls-files`), since a new file can clash with one already there. Exits 1 and names
each clashing set; tests/test_ci_telas_build.py runs the same check on the checkout's files.
"""

import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path, PurePosixPath

SRC = "ninho/telas/src"
PADRAO = "o Windows não distingue: componente Xxx.tsx, lógica xxxLogica.ts (df-fghwr)"


def _stem(path: PurePosixPath) -> str:
    return path.name.split(".")[0]


def clashes(paths: Iterable[str | PurePosixPath]) -> list[str]:
    grupos: dict[tuple[PurePosixPath, str], set[PurePosixPath]] = {}
    for raw in paths:
        path = PurePosixPath(raw)
        grupos.setdefault((path.parent, _stem(path).lower()), set()).add(path)
    found = []
    for (folder, _), files in sorted(grupos.items()):
        if len({_stem(f) for f in files}) > 1:
            names = sorted(f.name for f in files)
            pair = ", ".join(names[:-1]) + " e " + names[-1]
            found.append(f"{folder}: {pair} só diferem na caixa ({PADRAO})")
    return found


def _versioned(root: Path) -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z", "--", SRC], cwd=root, capture_output=True, text=True, check=True)
    return [p for p in out.stdout.split("\0") if p]


def main(argv: list[str]) -> int:
    root = Path(__file__).resolve().parents[2]
    staged = [p for p in argv if PurePosixPath(p).is_relative_to(SRC)]
    found = clashes({*staged, *_versioned(root)})
    for line in found:
        print(line, file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
