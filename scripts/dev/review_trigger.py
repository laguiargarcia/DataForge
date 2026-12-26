"""Say whether the branch's diff against origin/main calls for a review by the `revisor` (df-1khys).

    review_trigger.py    prints the reason, or that the diff needs none

The rule, and who may leave a review out: CLAUDE.md, "Git and pull requests". pr_open.py prints the same line.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

LINES = 150  # changed lines of code, added and removed
NAMED = 3  # risk files the line names
NOT_CODE = re.compile(r"^(docs|arquitetura)/|\.md$|\.lock$|(^|/)package-lock\.json$"
                      r"|(^|/)(tests?|e2e|fixtures|__snapshots__)/|\.(test|spec)\.|(^|/)(test_|conftest\.py)")
# Prod's deploy, the CI, the leak guard, the working mode (the bead, session and quality hooks and the PR tools;
# df-tmdwn), the two databases, ninho's login, and any file named for a migration, a login, a sync or a backup.
# A new file of these areas with another name goes in this list.
RISK = re.compile(r"^scripts/prod/|^\.github/(workflows|actions)/|^dataforge/db\.py$|(^|/)banco\.py$"
                  r"|leakguard|^\.gitleaks\.toml$|^\.pre-commit-config\.yaml$"
                  r"|^scripts/(beads|sessions|quality|dev)/.*\.(py|sh)$"
                  r"|^ninho/servidor/(app|dependencias|pessoas|sessoes)\.py$"
                  r"|^ninho/telas/src/(Entrar|sessao|pedido)\.tsx?$"
                  r"|migra|auth|login|sinc|(?<!a)sync|backup")
SCHEMA = "(CREATE|ALTER|DROP) TABLE"  # a changed line with it makes its file one of risk, whatever its name


def reason(numstat: str, schema: str = "") -> str:
    """Why this `git diff --numstat` calls for a review; empty when it does not. `schema` is the
    `--name-only` of the files whose changed lines match SCHEMA."""
    changed = {}
    for line in numstat.splitlines():
        added, removed, path = line.split("\t", 2)
        if added != "-" and not NOT_CODE.search(path):  # "-" is a binary file
            changed[path] = int(added) + int(removed)
    total = sum(changed.values())
    risky = sorted(path for path in changed if RISK.search(path) or path in schema.splitlines())
    whys = [f"{total} lines of code changed ({LINES} or more)"] if total >= LINES else []
    if risky:
        whys.append(f"a risk area ({', '.join(risky[:NAMED])}{', ...' if len(risky) > NAMED else ''})")
    return " and ".join(whys)


def notice(top: Path) -> str:
    """The line for the session; empty when the diff calls for no review."""
    outs = []
    for form in (["--numstat"], ["--name-only", f"-G{SCHEMA}"]):
        done = subprocess.run(["git", "diff", *form, "--no-renames", "origin/main...HEAD"], capture_output=True,
                              check=False, encoding="utf-8", cwd=top, timeout=60)
        if done.returncode != 0:
            return f"review: could not read the diff against origin/main: {done.stderr.strip()}"
        outs.append(done.stdout)
    why = reason(*outs)
    return why and (f"review: {why}. Have the `revisor` review it before the merge, or write in the bead why not "
                    "(CLAUDE.md, \"Git and pull requests\").")


if __name__ == "__main__":
    print(notice(Path.cwd()) or "review: this diff does not call for one.")
    sys.exit(0)
