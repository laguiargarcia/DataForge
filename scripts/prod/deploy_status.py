"""Say when the automatic deploy is stuck, so the session that starts sees it (df-yxaly).

    python3 scripts/prod/deploy_status.py

The SessionStart hook runs it (.claude/settings.json); what it prints reaches the session as
context. It prints nothing while prod follows main, and one notice when:

- the last deploy of the commit checked out FAILED (any exit but 0, 3, 5): it is not tried again;
- prod is not on the main checkout's commit two hours after that commit was made: a deploy refused
  over and over (prod busy, a job row stuck), or one that dies before its end on every run;
- the main checkout is behind origin/main by a commit older than half an hour: the timer
  dataforge-auto-deploy.timer is not pulling.

It reads only: ~/.config/dataforge/prod.env (DATAFORGE_PROD_CONFIG overrides), the state file
scripts/prod/deploy.sh writes ($PROD_TMP/df-deploy.state) and git's own refs (no fetch). Without the
config (a clone that is not the prod machine) it says nothing. It never fails a session: any error
ends it silently with exit 0. Standard library only: the hook runs it with `python3 -S`.
"""
import os
import subprocess
import sys
import time
from pathlib import Path

REFUSED = ("3", "5")
LATE_SECONDS = 2 * 3600
BEHIND_SECONDS = 30 * 60
HOW = ("docs/commands.md, 'The automatic deploy'; the last deploy's output: $PROD_TMP/df-deploy.log; "
       "run it now: systemctl --user start dataforge-auto-deploy.service")


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def read_config(path: Path) -> dict[str, str]:
    """The NAME=value lines of prod.env (a shell file of plain assignments)."""
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        name, sep, value = line.strip().partition("=")
        if sep and not name.startswith("#"):
            values[name.removeprefix("export ").strip()] = value.strip().strip("'\"")
    return values


def notice(state: str, head: str, head_time: int, behind_time: int | None, now: int) -> str | None:
    """The one line to show, or None. `state` is the text of df-deploy.state ("" when missing),
    `head_time` when the checked-out commit was made, `behind_time` when origin/main's was (None
    when the checkout is level with it)."""
    what, which, code = (state.split() + ["", "", ""])[:3]
    short = head[:12]
    on_head = which == head
    if what == "finished" and on_head and code not in ("0", *REFUSED):
        return (f"The automatic deploy of {short} FAILED (exit {code}) and is not tried again: prod is on the "
                f"release before. Find the cause and merge a fix, or run scripts/prod/deploy.sh. {HOW}")
    if behind_time is not None and now - behind_time > BEHIND_SECONDS:
        return (f"The main checkout is behind origin/main for {(now - behind_time) // 60} min: the timer "
                f"dataforge-auto-deploy.timer is not pulling (systemctl --user list-timers). {HOW}")
    if not (what == "finished" and on_head and code == "0") and now - head_time > LATE_SECONDS:
        why = {"3": "refused, prod is busy", "5": "refused, a job runs or a closed window"}.get(code, "not finished")
        seen = f"{what} {which[:12]} {code}".strip() or "no state file"
        return (f"Prod is not on {short} {(now - head_time) // 3600} h after it reached main "
                f"(df-deploy.state: {seen}; {why}). {HOW}")
    return None


def main() -> int:
    config = Path(os.environ.get("DATAFORGE_PROD_CONFIG") or Path.home() / ".config/dataforge/prod.env")
    if not config.is_file():
        return 0
    state_file = Path(read_config(config)["PROD_TMP"]) / "df-deploy.state"
    here = Path(__file__).resolve().parent
    main_checkout = Path(_git(here, "rev-parse", "--path-format=absolute", "--git-common-dir")).parent
    head = _git(main_checkout, "rev-parse", "HEAD")
    head_time = int(_git(main_checkout, "log", "-1", "--format=%ct", "HEAD"))
    behind = int(_git(main_checkout, "rev-list", "--count", "HEAD..origin/main"))
    behind_time = int(_git(main_checkout, "log", "-1", "--format=%ct", "origin/main")) if behind else None
    state = state_file.read_text(encoding="utf-8") if state_file.is_file() else ""
    text = notice(state, head, head_time, behind_time, int(time.time()))
    if text:
        print(f"Automatic deploy (scripts/prod/deploy_status.py): {text}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001 -- a SessionStart hook never fails the session
        sys.exit(0)
