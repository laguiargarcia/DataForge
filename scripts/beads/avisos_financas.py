"""Turn each pending notice of the finance job into a bead, when a session starts (df-mdug).

    python3 scripts/beads/avisos_financas.py

The SessionStart hook runs it (.claude/settings.json); what it prints reaches the session as context.
The finance job (alert_warnings, df-hsey) keeps its pending notices in
<prod>/ninho-dados/financas/data/avisos/pendentes.jsonl, one JSON line per notice with a stable `key`
(`<check>: <rule>` for a data notice, `failed` for a failed run) and its run `date`.

For each notice: with no bead of its key still open, it creates one (labels getfinance,
origem:descoberto, vol:1, inc:2, aviso:<hash of the key>, its c4 box, and an acceptance) and prints
one line. With one open, it appends `visto de novo em <date>` (with the count, or the failed tasks
of a run) to its notes once per date: a date already in its title, description or notes is not noted
again. A notice whose date is not after the close day of the last closed bead of its key is the one
that bead already handled, so it creates nothing; the day is the finest the notice carries, so a
relapse on the day of the close shows at the next day's run. Two sessions starting at the same
instant may both create the bead of a new key (list, then create).

It only reads the file: the job rewrites it and the ninho finance screen shows it, so the notice
stays there until the job clears it. The bead carries the key, the count and the date, never a value
of the data (the job writes none). Without ~/.config/dataforge/prod.env (DATAFORGE_PROD_CONFIG
overrides) or the file (prod not mounted), it says nothing. It never fails a session: any other error
prints one line saying the check failed and exits 0. Standard library only: the hook runs it with `python3 -S`.
"""
import hashlib
import json
import os
import subprocess
from collections.abc import Callable
from pathlib import Path

NOTICES = Path("ninho-dados/financas/data/avisos/pendentes.jsonl")
BOX = {"data": "c4:casaHoje.pipelineHoje.validationHoje", "run": "c4:casaHoje.pipelineHoje"}
SEEN = "visto de novo em "

Bd = Callable[..., str]


def bd(*args: str) -> str:
    done = subprocess.run(["bd", *args], capture_output=True, text=True, check=True, timeout=20)
    return done.stdout


def read_notices(path: Path) -> list[dict]:
    """The notices of the file; a line that is not one (blank, cut, edited by hand) is dropped."""
    notices = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            notice = json.loads(line)
        except ValueError:
            continue
        if isinstance(notice, dict) and isinstance(notice.get("key"), str) and isinstance(notice.get("date"), str):
            notices.append(notice)
    return notices


def label(key: str) -> str:
    return "aviso:" + hashlib.sha256(key.encode()).hexdigest()[:10]


def describe(notice: dict) -> tuple[str, str]:
    """The title and description of the bead of a notice."""
    if notice.get("kind") == "run":
        return (f"Rodada do finance_daily falhou em {notice['date']} (tasks: {notice.get('tasks', '?')})",
                "Aviso do job (alert_warnings, df-hsey): a rodada falhou. Ver o log da rodada na prod "
                "(docs/commands.md, 'Running a prod job by hand').")
    return (f"Aviso de dado das finanças: {notice['key']} ({notice.get('count', '?')} em {notice['date']})",
            f"Aviso do job (alert_warnings, df-hsey): a conferência {notice.get('check', '?')} achou "
            f"{notice.get('count', '?')} casos da regra {notice.get('rule', '?')} na rodada de {notice['date']}. "
            "Investigar com o dado na prod; nenhum valor real neste bead.")


def handle(notice: dict, run: Bd) -> str | None:
    """Create or note the bead of one notice; the line for the session, or None."""
    tag = label(notice["key"])
    beads = json.loads(run("list", "--all", "--label", tag, "--json", "--limit", "0", "--readonly") or "[]")
    live = [b for b in beads if b["status"] != "closed"]
    if live:
        bead = live[0]["id"]
        shown = json.loads(run("show", bead, "--json", "--readonly"))
        shown = shown[0] if isinstance(shown, list) else shown
        written = " ".join(str(shown.get(field) or "") for field in ("title", "description", "notes"))
        if notice["date"] in written:
            return None
        what = f"tasks {notice.get('tasks', '?')}" if notice.get("kind") == "run" else f"contagem {notice.get('count', '?')}"
        run("update", bead, "--append-notes", f"{SEEN}{notice['date']} ({what})")
        return f"{bead}: o aviso '{notice['key']}' apareceu de novo em {notice['date']} (nota anexada)"
    closed = [b["closed_at"][:10] for b in beads if b.get("closed_at")]
    if closed and notice["date"] <= max(closed):
        return None
    title, description = describe(notice)
    box = BOX.get(notice.get("kind"), BOX["run"])
    bead = run("create", "-t", "bug" if notice.get("kind") == "run" else "task", "-p", "1", "--silent",
               "--title", title, "--description", description,
               "-l", f"getfinance,origem:descoberto,vol:1,inc:2,{box},{tag}",
               "--acceptance", "A causa do aviso entendida e tratada (correção ou regra ajustada) e a "
               "rodada seguinte sem este aviso").strip()
    return f"{bead}: bead criado para o aviso '{notice['key']}' de {notice['date']}"


def prod_home() -> Path | None:
    config = Path(os.environ.get("DATAFORGE_PROD_CONFIG") or Path.home() / ".config/dataforge/prod.env")
    if not config.is_file():
        return None
    for line in config.read_text(encoding="utf-8").splitlines():
        name, sep, value = line.strip().partition("=")
        if sep and name.removeprefix("export ").strip() == "PROD_HOME":
            return Path(value.strip().strip("'\""))
    return None


def main(run: Bd = bd) -> list[str]:
    home = prod_home()
    path = home / NOTICES if home else None
    if path is None or not path.is_file():
        return []
    return [line for notice in read_notices(path) if (line := handle(notice, run))]


if __name__ == "__main__":
    try:
        lines = main()
    except Exception as error:  # noqa: BLE001 -- a session must start even when this check breaks
        lines = [f"a conferência falhou ({type(error).__name__}: {error}); "
                 "rode python3 scripts/beads/avisos_financas.py para ver"]
    if lines:  # as JSON: the hook runs in the background, where only this form reaches the session (df-tvipw)
        text = "\n- ".join(["Avisos do job de finanças (scripts/beads/avisos_financas.py):", *lines])
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}))
