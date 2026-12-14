"""Fechar um bead num comando só (df-9s6fw): as etiquetas do fechamento e a nota vêm por flags, o
script confere tudo com as regras do check.py (as mesmas do hook) antes de gravar qualquer coisa,
põe cada etiqueta numa chamada própria do bd e fecha.

    python3 scripts/beads/fechar.py df-x --vol-real 1 --inc-real 2 \\
        --motivo "O que foi feito." --conferi "..." --nao-conferi "..." --assumi "..." \\
        [--servido "ninho-com-login.sh /api/x 200"] [--origem descoberto] \\
        [--camada teste --erro dados --achado-por revisao --furo-de nenhum [--etapa revisao]]

Falta alguma coisa, sobrou um `<...>` da linha que a recusa do hook sugere, ou o bead já tem a
etiqueta com outro valor: lista o que corrigir e sai 1 sem gravar nada. Etiqueta que o bead já tem
com o mesmo valor não é posta de novo, então rodar outra vez com os mesmos valores depois de uma
falha no meio é seguro.
`--dry-run` só confere e mostra o que faria. O `bd close` roda por dentro, fora do hook do Bash: a
conferência que o hook faria é esta mesma. A medição do claudemain lê esta linha como fechamento
(df-9s6fw.1).
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # scripts/beads/: check

import check

NOTE_KEYS = ("conferi", "nao-conferi", "assumi")
FREE_HELP = {"erro": "o tipo do erro, livre (ex.: dados, crash, windows, instavel)",
             "furo-de": "o bead de que o bug escapou, ou nenhum"}
LABEL_HINT = " `bd label add "  # where check.need's advice starts: the flag replaces it
WRONG_FURO = re.compile(r"^(`furo-de:[^`]*` não é um bead existente \(nem `nenhum`\)\.)")
PLACEHOLDER = re.compile(r"<[^<>]*>")  # what check.fechar_line leaves for the session to fill


def parse(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="fechar.py", description="Fecha um bead num comando só (docs/bead-check.md).")
    p.add_argument("bead")
    p.add_argument("--motivo", default="", help="o texto livre que abre o --reason: o que foi feito")
    for key, values in check.FECHAR_LABELS.items():
        p.add_argument(f"--{key}", choices=values, help=FREE_HELP.get(key))
    for key, mark in check.REASON_PARTS.items():
        p.add_argument(f"--{key}", default="", help=f"o texto depois de `{mark}` no --reason")
    p.add_argument("--dry-run", action="store_true", help="só confere e mostra o que faria")
    return p.parse_args(argv)


def as_flag(gap: str, parts: dict[str, str]) -> str:
    """A gap of the check, said as the flag of this script that fills it."""
    need = check.NEED_GAP.match(gap)
    if need and need.group(1) in check.FECHAR_LABELS:
        return f"--{need.group(1)}: {gap.split(LABEL_HINT, 1)[0]}"
    wrong = WRONG_FURO.match(gap)
    if wrong:
        return f"--furo-de: {wrong.group(1)}"
    if gap.startswith("nota de fechamento"):
        empty = [f"--{k}" for k in NOTE_KEYS if not parts.get(k, "").strip()]
        return f"{', '.join(empty)}: a nota de fechamento, cada parte com texto (pode ser \"nada\")."
    if "`Servido pela prod:`" in gap[:40]:
        return f"--servido: {gap}"
    return gap


def unfilled(args: argparse.Namespace) -> list[str]:
    """A flag still holding a `<...>` of the suggested line: it would go into bd as written."""
    keys = ["motivo", *check.FECHAR_LABELS, *check.REASON_PARTS]
    return [f"--{k}: troque o `<...>` pelo valor de fato." for k in keys
            if PLACEHOLDER.search(getattr(args, k.replace("-", "_")) or "")]


def conflicts(issue: dict, labels: list[str]) -> list[str]:
    """A label the bead already has with another value: adding would leave two. The check refuses
    doubles of SINGLE_VALUED only; this covers the rest (`camada:`, `erro:`...)."""
    have = issue.get("labels") or ()
    out = []
    for label in labels:
        key = label.split(":", 1)[0]
        other = [] if key in check.SINGLE_VALUED else [h for h in have if h.startswith(key + ":") and h != label]
        if other:
            out.append(f"--{key}: o bead já tem `{other[0]}`. Tire antes, num comando só dele: "
                       f"`bd label remove {issue['id']} {other[0]}`")
    return out


def bd(verb: list[str], positionals: list[str], *options: str) -> subprocess.CompletedProcess:
    """One bd call. The id and labels go after `--`, so none of them can be read as a flag, and every
    option is glued to its value (`--reason=...`)."""
    return subprocess.run(["bd", *verb, *options, "--", *positionals], capture_output=True, text=True, check=False)


def read(reader: check.Bd, bead: str) -> dict | None:
    """The bead, asking bd twice unless it says the id does not exist (a busy bd often answers the
    second time, df-qze4k); None after saying why on stderr."""
    issue = reader.show(bead)
    if issue is None and not reader.missing():
        issue = reader.show(bead)
    if issue is None:
        why = "não existe" if reader.missing() else f"não foi lido: {reader.error}"
        print(f"fechar.py: {bead} {why}. Nada foi gravado.", file=sys.stderr)
    return issue


def main(argv: list[str] | None = None) -> int:
    args = parse(sys.argv[1:] if argv is None else argv)
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or ".")
    reader = check.Bd(Path.cwd())
    issue = read(reader, args.bead)
    if issue is None:
        return 2
    bead = issue["id"]  # bd's own answer: an id, never a flag
    labels = [f"{k}:{v}" for k in check.FECHAR_LABELS if (v := getattr(args, k.replace("-", "_")))]
    parts = {k: getattr(args, k.replace("-", "_")) for k in check.REASON_PARTS}
    reason = check.reason_text(args.motivo, parts)
    step = check.Step("close", bead, reason=reason, labels=frozenset(labels))
    gaps = [as_flag(g, parts) for g in check.close_step_problems(issue, step, reader, project,
                                                                  check.model_on_main(project))]
    gaps += unfilled(args) + conflicts(issue, labels)
    if not (reason or gaps):
        gaps.append("--motivo: o fechamento leva um motivo (ou a nota: --conferi, --nao-conferi, --assumi).")
    if gaps:
        print("fechar.py: nada foi gravado. Falta:\n- " + "\n- ".join(gaps))
        return 1
    new = [lab for lab in labels if lab not in (issue.get("labels") or ())]
    if args.dry_run:
        print(f"ok. Poria {', '.join(new) or 'nenhuma etiqueta'} e fecharia com --reason {reason!r}")
        return 0
    for label in new:
        r = bd(["label", "add"], [bead, label])
        if r.returncode:
            print(f"fechar.py: `bd label add {bead} {label}` falhou; rode de novo depois de "
                  f"resolver:\n{r.stderr or r.stdout}", file=sys.stderr)
            return 1
    r = bd(["close"], [bead], f"--reason={reason}")
    sys.stdout.write(r.stdout)
    sys.stderr.write(r.stderr)
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
