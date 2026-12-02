#!/usr/bin/env python3
"""Bead priority: a blocker never sits below the bead that waits for it, and one order for ready work (df-7zrsq).

  prioridade.py proximo [n]   the ready beads in the order to pick them (default 10)
  prioridade.py herdar        raise each blocker to the priority of what waits for it; prints what rose
  prioridade.py conferir      list the blockers below what waits for them; exit 1 when there is one
  prioridade.py hook          PostToolUse on Bash: herdar after any bd command that is not a plain read

What each level P0-P4 means and how the order is made: docs/bead-check.md, "Prioridade".
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

BD_TIMEOUT = 30
WRITE_TIMEOUT = 10  # per raised bead: a few of them still fit in the hook's 60 s
DEFAULT_PRIORITY = 2  # bd's own default for a bead created without -p
OPEN = "open,in_progress,blocked"
BD_VERB = re.compile(r"(?:^|[\s;&|(])bd\s+([a-z][a-z-]*)")
# The bd subcommands that cannot put a blocker below what waits for it. Any other one is followed by `herdar`:
# naming the harmless ones keeps a subcommand nobody thought of (priority, link, batch, import, undefer) covered.
HARMLESS = frozenset({"show", "list", "ready", "search", "memories", "remember", "lint", "blocked", "stats", "status",
                      "count", "info", "prime", "backup", "close", "label", "comments", "help", "version"})
ORDER_LINE = re.compile(r"^\s*Ordem:(.*)$", re.MULTILINE)
BEAD_ID = re.compile(r"\b[a-z]+-[a-z\d]+(?:\.\d+)*\b")


def priority(issue: dict) -> int:
    value = issue.get("priority")
    return value if isinstance(value, int) else DEFAULT_PRIORITY


def links(issues: list[dict], kind: str) -> list[tuple[str, str]]:
    """(bead, the open bead it depends on) for each dependency of one type between two open beads."""
    ids = {i["id"] for i in issues}
    return [(i["id"], d["depends_on_id"]) for i in issues for d in i.get("dependencies") or ()
            if d.get("type") == kind and d.get("depends_on_id") in ids]


def inherited(issues: list[dict]) -> dict[str, int]:
    """The priority each open bead must have so that no blocker sits below a bead that waits for it,
    directly or through a chain. A priority only rises (a smaller number), never falls."""
    new = {i["id"]: priority(i) for i in issues}
    blocks = links(issues, "blocks")
    moved = True
    while moved:
        moved = False
        for waiting, blocker in blocks:
            if new[blocker] > new[waiting]:
                new[blocker] = new[waiting]
                moved = True
    return new


def risen(issues: list[dict]) -> dict[str, tuple[int, int]]:
    """{blocker: (priority now, priority it must have)} for each bead `inherited` moves."""
    new = inherited(issues)
    return {i["id"]: (priority(i), new[i["id"]]) for i in issues if new[i["id"]] != priority(i)}


def unblocks(issues: list[dict]) -> dict[str, int]:
    """How many open beads wait for each bead, directly or through a chain."""
    waiting: dict[str, set[str]] = {}
    for bead, blocker in links(issues, "blocks"):
        waiting.setdefault(blocker, set()).add(bead)
    counts = {}
    for i in issues:
        seen: set[str] = set()
        todo = [i["id"]]
        while todo:
            for bead in waiting.get(todo.pop(), ()):
                if bead not in seen and bead != i["id"]:
                    seen.add(bead)
                    todo.append(bead)
        counts[i["id"]] = len(seen)
    return counts


def parent_order(issues: list[dict]) -> dict[str, int]:
    """The place of each bead in the last `Ordem:` line of its parent's description or notes."""
    by_id = {i["id"]: i for i in issues}
    places = {}
    for child, parent in links(issues, "parent-child"):
        text = f"{by_id[parent].get('description') or ''}\n{by_id[parent].get('notes') or ''}"
        lines = ORDER_LINE.findall(text)
        named = BEAD_ID.findall(lines[-1]) if lines else []
        if child in named:
            places[child] = named.index(child)
    return places


def queue(ready: list[dict], issues: list[dict]) -> list[dict]:
    """The ready beads in the order to pick them: priority, then the one more beads wait for, then the
    parent's `Ordem:` line (a bead it does not name comes after the named ones), then the oldest."""
    waits, places = unblocks(issues), parent_order(issues)
    return sorted(ready, key=lambda i: (priority(i), -waits.get(i["id"], 0), places.get(i["id"], len(issues)),
                                        str(i.get("created_at") or ""), i["id"]))


# --------------------------------------------------------------------------- bd


def bd_read(cwd: Path, *args: str) -> list[dict] | None:
    """A bd listing as JSON, or None when bd cannot answer."""
    try:
        r = subprocess.run(["bd", *args, "--json", "--limit", "0", "--readonly"], cwd=cwd, capture_output=True,
                           text=True, timeout=BD_TIMEOUT, check=False)
        data = json.loads(r.stdout) if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return data if isinstance(data, list) else None


def bd_raise(cwd: Path, bead: str, new: int) -> bool:
    try:
        r = subprocess.run(["bd", "update", bead, "--priority", str(new)], cwd=cwd, capture_output=True, text=True,
                           timeout=WRITE_TIMEOUT, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0


def describe(changes: dict[str, tuple[int, int]]) -> list[str]:
    return [f"{bead}: P{old} -> P{new}" for bead, (old, new) in sorted(changes.items())]


def inherit(cwd: Path, write=bd_raise) -> list[str] | None:
    """Raise every blocker that sits below what waits for it. The lines of what rose, or None without bd."""
    issues = bd_read(cwd, "list", "--status", OPEN)
    if issues is None:
        return None
    return describe({b: c for b, c in risen(issues).items() if write(cwd, b, c[1])})


def hook(event: dict, project: Path) -> dict | None:
    """The PostToolUse answer for one Bash call: what `inherit` raised after a bd command, or None."""
    command = str((event.get("tool_input") or {}).get("command") or "")
    if event.get("tool_name") != "Bash" or not set(BD_VERB.findall(command)) - HARMLESS:
        return None
    cwd = Path(event.get("cwd") or project)
    lines = inherit(cwd if cwd.is_dir() else project)
    if not lines:
        return None
    text = ("Prioridade herdada (docs/bead-check.md, \"Prioridade\"): um bloqueador nunca fica abaixo do bead "
            "que espera por ele. Subiram:\n- " + "\n- ".join(lines))
    return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text}}


def run_hook(cwd: Path) -> int:
    try:
        out = hook(json.loads(sys.stdin.read() or "{}"), cwd)
    except Exception:  # noqa: BLE001 -- fail open: a bug here must never stall a session
        return 0
    if out:
        sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
    return 0


def check_lines(cwd: Path) -> list[str] | None:
    issues = bd_read(cwd, "list", "--status", OPEN)
    return None if issues is None else describe(risen(issues))


def next_lines(cwd: Path, count: int) -> list[str] | None:
    issues, ready = bd_read(cwd, "list", "--status", OPEN), bd_read(cwd, "ready")
    if issues is None or ready is None:
        return None
    waits = unblocks(issues)
    return [f"{i['id']}  P{priority(i)}  destrava {waits.get(i['id'], 0)}  {i.get('title') or ''}"
            for i in queue(ready, issues)[:count]]


def main(argv: list[str]) -> int:
    cwd = Path.cwd()
    verb = argv[0] if argv else ""
    if verb == "hook":
        return run_hook(cwd)
    count = int(argv[1]) if len(argv) > 1 and argv[1].isdigit() else 10
    answers = {"herdar": lambda: inherit(cwd), "conferir": lambda: check_lines(cwd),
               "proximo": lambda: next_lines(cwd, count)}
    if verb not in answers:
        sys.stderr.write(__doc__ or "")
        return 2
    lines = answers[verb]()
    if lines is None:
        sys.stderr.write("bd não respondeu\n")
        return 2
    sys.stdout.write("\n".join(lines or ["nada"]) + "\n")
    return 1 if verb == "conferir" and lines else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
