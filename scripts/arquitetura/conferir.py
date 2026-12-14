"""Every check of the C4 model in one command, the list the CI job `arquitetura` and the pre-commit
hook `arquitetura` both run (df-ktv7a).

    uv run --no-project python scripts/arquitetura/conferir.py [--gerar] [ARQUIVO ...]

Runs each step of PASSOS, even after one failed, and exits 1 when any failed, saying under the
failure what fixes it. With ARQUIVOs (the pre-commit passes the staged ones), the step that exports
the model through npx (~5 s) runs only when one of them is under arquitetura/. --gerar first
rewrites arquitetura/modelo.json (when a .c4 is among the ARQUIVOs, or there are none) and
docs/INDEX.md from what is on disk, and stages both, as the quality gate's --stage does.
`likec4 validate` stays a step of its own in CI. The repo's Python runs every step:
componentes.py parses the tracked .py with ast.
"""

import argparse
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
README = "arquitetura/README.md"
# (nome, the arguments after the Python, what fixes a failure). -S: standard library only.
PASSOS = (
    ("modelo", ["scripts/arquitetura/modelo.py", "conferir"],
     f"python3 scripts/arquitetura/modelo.py gerar e versione o modelo.json; aresta ambígua ou regra 5: {README}, 'Regras do desenho'"),
    ("marcas", ["scripts/arquitetura/marcas.py"], f"{README}, 'Marcas do alvo'"),
    ("docs", ["-S", "scripts/arquitetura/docs.py", "conferir"],
     f"elemento novo: python3 scripts/arquitetura/docs.py esbocar e depois modelo.py gerar; {README}, 'Doc de cada elemento'"),
    ("indice", ["-S", "scripts/arquitetura/indice_docs.py", "conferir"],
     "python3 scripts/arquitetura/indice_docs.py gerar; um doc fora do INDEX precisa de um elemento que o ligue ou de 'transversal: true' no front matter"),
    ("componentes", ["scripts/arquitetura/componentes.py"],
     f"dê dono ao arquivo no 'codigo' de um componente em arquitetura/*.c4 e rode modelo.py gerar; {README}, 'Regras do nível de componentes'"),
    ("fluxos", ["scripts/arquitetura/fluxos.py"], f"{README}, 'Fluxos'"),
)
NPX = {"modelo"}


def gerar(arquivos: list[str]) -> int:
    c4 = not arquivos or any(a.startswith("arquitetura/") and a.endswith(".c4") for a in arquivos)
    if c4 and subprocess.run([sys.executable, "scripts/arquitetura/modelo.py", "gerar"], cwd=REPO, check=False).returncode:
        return 1
    if subprocess.run([sys.executable, "-S", "scripts/arquitetura/indice_docs.py", "gerar"], cwd=REPO, check=False).returncode:
        return 1
    return subprocess.run(["git", "add", "arquitetura/modelo.json", "docs/INDEX.md"], cwd=REPO, check=False).returncode


def conferir(arquivos: list[str], passos=PASSOS) -> int:
    exportar = not arquivos or any(a.startswith("arquitetura/") for a in arquivos)
    falhas = {}
    for nome, argv, conserto in passos:
        if nome in NPX and not exportar:
            continue
        print(f"== {nome}", flush=True)
        if subprocess.run([sys.executable, *argv], cwd=REPO, check=False).returncode:
            falhas[nome] = conserto
    for nome, conserto in falhas.items():
        print(f"arquitetura: {nome} falhou. Conserta: {conserto}")
    # The last line is the one the CI report shows (scripts/ci_report.py): it names every failed step.
    print(f"arquitetura: falhou em {', '.join(falhas)}" if falhas else "arquitetura: ok")
    return 1 if falhas else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--gerar", action="store_true", help="rewrite modelo.json and docs/INDEX.md first, and stage them")
    parser.add_argument("arquivos", nargs="*")
    args = parser.parse_args(argv)
    if args.gerar and gerar(args.arquivos):
        return 1
    return conferir(args.arquivos)


if __name__ == "__main__":
    sys.exit(main())
