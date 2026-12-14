"""Say when the automatic deploy is stuck, so the session that starts sees it (df-yxaly).

    python3 scripts/prod/deploy_status.py

The SessionStart hook runs it (.claude/settings.json); what it prints reaches the session as
context. It prints nothing while prod follows main, and one notice for the first of these, with
the bead that tracks it (df-686ra): one key per cause, a label aviso:deploy-<cause> on the bead,
and a new bead only when none of that label is open, so the sessions after it name the same id:

- the last deploy of the commit checked out FAILED (any exit but 0, 3, 5, 8; 9 is a failed screens build): it is not tried again;
- the Windows task \\dataforge\\deploy-retry, which tries a deploy again every 5 minutes, is disabled;
- prod has not followed main for two hours: $PROD_TMP/df-deploy.pending, which deploy.sh writes at
  the first deploy tried after the last one that went through and removes when one goes through,
  is that old. A deploy refused over and over (prod busy, a job row stuck), a check that keeps
  breaking, or a deploy that dies before its end on every run. A later merge does not restart it;
- the main checkout is behind origin/main for more than an hour, counted from the oldest commit
  it lacks. The pushes to main queue (df-n8ac.77): a merge may wait for the run before it and
  reach prod inside the run after, about a third of that hour. So no commit ahead has a green CI
  (main is red, its runs keep being cancelled or stay queued, or GitHub does not answer), or the
  merge fails (the checkout is off main or cannot fast-forward).

It reads only: ~/.config/dataforge/prod.env (DATAFORGE_PROD_CONFIG overrides), the two files of
scripts/prod/deploy.sh in $PROD_TMP, git's own refs (no fetch) and the state of that task (powershell.exe).
Without the config (a clone that is not the prod machine) it says nothing. It never fails a
session: any error or a git or powershell.exe call slower than five seconds ends it silently with
exit 0; a bd that fails or is slower than twenty seconds leaves the notice without its bead, saying
so. Standard library only: the hook runs it with `python3 -S`.

    python3 scripts/prod/deploy_status.py record <sha> <exit|running>

deploy.sh runs this at the start and at the end of each deploy (df-fghwr): with the same config, it reads
$PROD_TMP/df-deploy.pending and rewrites $PROD_HOME/deploy.json,
which the ninho admin panel reads (ninho/servidor/saude.py) to say when prod last deployed and to show a
deploy that failed or prod that has not followed main for LATE_SECONDS, the same two notices as above.
"""
import contextlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

TRIED_AGAIN = {"3": "refused, prod is busy", "5": "refused, a job runs or a closed window",
               "8": "update-prod -Check itself fails"}
LATE_SECONDS = 2 * 3600
BEHIND_SECONDS = 3600
TASK = ("\\dataforge\\", "deploy-retry")   # scripts/prod/register-deploy-tasks.ps1
HOW = ("docs/commands.md, 'The automatic deploy'; the last deploy's output: $PROD_TMP/df-deploy.log; "
       "run it now: scripts/prod/auto-deploy.sh in the main checkout")
BD_TIMEOUT = 20


class Notice(NamedTuple):
    """One notice: `key` names its cause (the bead's label is aviso:deploy-<key>), `text` says it."""
    key: str
    text: str


def _run(*command: str) -> subprocess.CompletedProcess:
    return subprocess.run(command, capture_output=True, text=True, check=False, timeout=5)


def _git(repo: Path, *args: str) -> str:
    done = _run("git", "-C", str(repo), *args)
    if done.returncode != 0:
        raise OSError(done.stderr)
    return done.stdout.strip()


def read_config(path: Path) -> dict[str, str]:
    """The NAME=value lines of prod.env (a shell file of plain assignments)."""
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        name, sep, value = line.strip().partition("=")
        if sep and not name.startswith("#"):
            values[name.removeprefix("export ").strip()] = value.strip().strip("'\"")
    return values


class Seen(NamedTuple):
    """What the script read. `state` is the text of df-deploy.state ("" when missing); `head` the
    main checkout's commit; `pending_since` the time in df-deploy.pending (None when the file is
    not there: the last deploy went through); `behind_time` when the oldest commit the checkout lacks was made
    (None when the checkout is level with it); `retry_off` True when the Windows task that
    tries again is disabled."""
    state: str
    head: str
    pending_since: int | None = None
    behind_time: int | None = None
    retry_off: bool = False


def notice(seen: Seen, now: int) -> Notice | None:
    """The one notice to show, or None."""
    head, pending_since, behind_time, retry_off = seen.head, seen.pending_since, seen.behind_time, seen.retry_off
    what, which, code = (seen.state.split() + ["", "", ""])[:3]
    if what == "finished" and which == head and code != "0" and code not in TRIED_AGAIN:
        return Notice(f"falhou-{code}", f"The automatic deploy of {head[:12]} FAILED (exit {code}) and is not tried "
                      f"again: prod is on the release before. Find the cause and merge a fix, or run "
                      f"scripts/prod/deploy.sh. {HOW}")
    if retry_off:
        return Notice("retry-desligado", f"The Windows task {''.join(TASK)} is disabled, so a refused deploy is not "
                      f"tried again and nothing deploys what the runner misses. If nobody turned it off on purpose: "
                      f"powershell.exe -Command \"Enable-ScheduledTask -TaskPath '{TASK[0]}' -TaskName '{TASK[1]}'\". "
                      f"{HOW}")
    if pending_since is not None and now - pending_since > LATE_SECONDS:
        tried = TRIED_AGAIN.get(code, f"exit {code}") if what == "finished" else "did not end, or runs now"
        why = f"the last try: {tried}"
        seen = f"{what} {which[:12]} {code}".strip() or "no state file"
        return Notice("prod-atrasada", f"Prod has not followed main for {(now - pending_since) // 3600} h "
                      f"(df-deploy.state: {seen}; {why}). {HOW}")
    if behind_time is not None and now - behind_time > BEHIND_SECONDS:
        return Notice("checkout-atras", f"The main checkout is behind origin/main for {(now - behind_time) // 60} "
                      f"min: no run of main's CI that holds its commits is green (red, cancelled or still queued: "
                      f"gh run list --branch main --event push --limit 8), or the merge of the automatic deploy "
                      f"fails (~/.cache/dataforge-auto-deploy.last says what the last run saw). {HOW}")
    return None


def bd(*args: str) -> str:
    return subprocess.run(["bd", *args], capture_output=True, text=True, check=True, timeout=BD_TIMEOUT).stdout


def bead_of(found: Notice, run=bd) -> str:
    """The words on the bead of a notice: the open one of its label, or a new one."""
    tag = f"aviso:deploy-{found.key}"
    beads = json.loads(run("list", "--all", "--label", tag, "--json", "--limit", "0", "--readonly") or "[]")
    live = [b["id"] for b in beads if b.get("status") != "closed"]
    if live:
        return f"Bead: {live[0]} (already open; work on it, do not open another)."
    new = run("create", "-t", "bug", "-p", "1", "--silent", "--title", f"Deploy automático travado: {found.key}",
              "--description", f"Aberto sozinho pelo SessionStart (scripts/prod/deploy_status.py, df-686ra): {found.text}",
              "-l", f"origem:defeito,vol:1,inc:2,c4:transversal,{tag}",
              "--acceptance", "A causa entendida e tratada, e a sessão seguinte começa sem este aviso").strip()
    return f"Bead: {new} (created now for this notice)."


def said(found: Notice, run=bd) -> str:
    """The line the session sees: the notice and its bead, or why it has none."""
    try:
        bead = bead_of(found, run)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as error:
        bead = f"No bead: bd failed ({type(error).__name__}); open one with label aviso:deploy-{found.key}."
    return f"Automatic deploy (scripts/prod/deploy_status.py): {found.text} {bead}"


def retry_is_off() -> bool:
    """True when Windows says the task is Disabled. No answer (no powershell.exe here, the task is
    not registered) is not a notice: nothing is known."""
    ask = f"(Get-ScheduledTask -TaskPath '{TASK[0]}' -TaskName '{TASK[1]}' -ErrorAction SilentlyContinue).State"
    return _run("powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ask).stdout.strip() == "Disabled"


def _instant(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="seconds")


def recorded(before: dict, sha: str, code: str, pending_since: int | None, now: int) -> dict:
    """deploy.json after a deploy of `sha` starts (`code` "running") or ends with `code`: the last
    deploy that went through, this try, the last FAILED one (an exit that is not tried again: the first
    notice above) and since when prod has not followed main. The success and the failure are kept until
    a deploy goes through: a later start, refusal or killed try clears neither."""
    tentativa = {"sha": sha, "codigo": None if code == "running" else int(code), "em": _instant(now)}
    sucesso, falha = before.get("sucesso"), before.get("falha")
    if code == "0":
        sucesso, falha = {"sha": sha, "em": tentativa["em"]}, None
    elif code not in ("running", *TRIED_AGAIN):
        falha = tentativa
    return {"sucesso": sucesso, "tentativa": tentativa, "falha": falha,
            "pendente_desde": None if pending_since is None else _instant(pending_since)}


def _config() -> Path:
    return Path(os.environ.get("DATAFORGE_PROD_CONFIG") or Path.home() / ".config/dataforge/prod.env")


def finance_data() -> str | None:
    """GETFINANCE_DATA on this machine: prod's finance data/, which the leak guard reads; None without
    prod.env or its PROD_HOME (a clone that is not the prod machine)."""
    config = _config()
    home = read_config(config).get("PROD_HOME") if config.is_file() else None
    return f"{home}/ninho-dados/financas/data" if home else None


def record(sha: str, code: str) -> None:
    config = read_config(_config())
    path, pending_file = Path(config["PROD_HOME"]) / "deploy.json", Path(config["PROD_TMP"]) / "df-deploy.pending"
    try:
        before = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        before = {}
    pending_since = int(pending_file.read_text(encoding="utf-8")) if pending_file.is_file() else None
    after = recorded(before if isinstance(before, dict) else {}, sha, code, pending_since, int(time.time()))
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(after) + "\n", encoding="utf-8")
    os.replace(temp, path)   # the server never reads half a file


def main() -> None:
    config = _config()
    if not config.is_file():
        return
    tmp = Path(read_config(config)["PROD_TMP"])
    here = Path(__file__).resolve().parent
    main_checkout = Path(_git(here, "rev-parse", "--path-format=absolute", "--git-common-dir")).parent
    head = _git(main_checkout, "rev-parse", "HEAD")
    ahead = _git(main_checkout, "log", "--reverse", "--format=%ct", "HEAD..origin/main").split()
    behind_time = int(ahead[0]) if ahead else None   # the oldest commit the checkout lacks
    state_file, pending_file = tmp / "df-deploy.state", tmp / "df-deploy.pending"
    state = state_file.read_text(encoding="utf-8") if state_file.is_file() else ""
    pending_since = int(pending_file.read_text(encoding="utf-8")) if pending_file.is_file() else None
    now = int(time.time())
    found = notice(Seen(state, head, None, None), now)   # a failed deploy is said without asking Windows
    if found is None:
        off = False
        with contextlib.suppress(Exception):   # no powershell.exe here, or it is slow: nothing is known
            off = retry_is_off()
        found = notice(Seen(state, head, pending_since, behind_time, off), now)
    if found is not None:
        print(said(found))


if __name__ == "__main__" and sys.argv[1:2] == ["record"]:
    record(sys.argv[2], sys.argv[3])
elif __name__ == "__main__":
    with contextlib.suppress(Exception):   # a SessionStart hook never fails the session
        main()
    sys.exit(0)
