"""scripts/beads/prioridade.py: a blocker never sits below what waits for it, and the order of ready work."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

from hypothesis import given, strategies as st

from tests.sessions_repo import bd_init, bd_json, make_repo
from tests.test_beads_check import NEEDS_BD

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "beads" / "prioridade.py"
_spec = importlib.util.spec_from_file_location("bead_prioridade", SCRIPT)
prioridade = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(prioridade)


def bead(name, level, blocked_by=(), parent=None, created="2026-11-20", **fields):
    deps = [{"depends_on_id": b, "type": "blocks"} for b in blocked_by]
    deps += [{"depends_on_id": parent, "type": "parent-child"}] if parent else []
    return {"id": name, "priority": level, "dependencies": deps, "created_at": created, **fields}


NAMES = [f"df-{n}" for n in "abcdef"]


@st.composite
def graphs(draw):
    """Open beads with any priorities and any blocking edges, cycles included."""
    names = draw(st.lists(st.sampled_from(NAMES), min_size=1, unique=True))
    return [bead(n, draw(st.integers(0, 4)), draw(st.lists(st.sampled_from(NAMES), unique=True))) for n in names]


def waiting_chain(issues, name):
    """Every open bead that waits for `name`, directly or through a chain."""
    ids = {i["id"] for i in issues}
    found, grew = set(), True
    while grew:
        grew = False
        for i in issues:
            blockers = {d["depends_on_id"] for d in i["dependencies"]} & ids
            if i["id"] not in found and blockers & (found | {name}):
                found.add(i["id"])
                grew = True
    return found


@given(graphs())
def test_each_bead_ends_at_the_highest_priority_among_itself_and_what_waits_for_it(issues):
    start = {i["id"]: i["priority"] for i in issues}
    new = prioridade.inherited(issues)
    for name, level in start.items():
        assert new[name] == min([level, *(start[w] for w in waiting_chain(issues, name))])


@given(graphs())
def test_after_inheriting_nothing_is_left_to_raise(issues):
    new = prioridade.inherited(issues)
    assert prioridade.risen([{**i, "priority": new[i["id"]]} for i in issues]) == {}


@given(graphs())
def test_unblocks_counts_the_chain_of_waiting_beads_without_the_bead_itself(issues):
    counts = prioridade.unblocks(issues)
    for i in issues:
        assert counts[i["id"]] == len(waiting_chain(issues, i["id"]) - {i["id"]})


def test_a_p3_that_blocks_a_p1_through_a_chain_rises_to_p1():
    issues = [bead("df-a", 1, ["df-b"]), bead("df-b", 2, ["df-c"]), bead("df-c", 3), bead("df-d", 4)]
    assert prioridade.risen(issues) == {"df-b": (2, 1), "df-c": (3, 1)}


def test_a_closed_blocker_and_a_parent_do_not_pass_priority_on():
    issues = [bead("df-a", 0, ["df-closed"], parent="df-b"), bead("df-b", 3)]
    assert prioridade.risen(issues) == {}


def test_a_bead_without_priority_counts_as_bds_default():
    issues = [bead("df-a", 1, ["df-b"]), {"id": "df-b"}]
    assert prioridade.risen(issues) == {"df-b": (2, 1)}


def test_the_queue_goes_by_priority_then_unblocks_then_parent_order_then_age():
    parent = bead("df-p", 1, description="Ordem: df-p.2, df-p.1", notes="depois\n  Ordem: df-p.3 df-p.1\nfim")
    issues = [
        parent,
        bead("df-p.1", 2, parent="df-p", created="2026-11-03"),
        bead("df-p.2", 2, parent="df-p", created="2026-11-01"),  # the newer Ordem line does not name it
        bead("df-p.3", 2, parent="df-p", created="2026-11-09"),
        bead("df-old", 2, created="2026-10-01"),
        bead("df-key", 2, created="2026-11-30"),
        bead("df-w", 3, ["df-key"]),
        bead("df-top", 0, created="2026-12-01"),
    ]
    ready = [i for i in issues if i["id"] != "df-w"]
    assert [i["id"] for i in prioridade.queue(ready, issues)] == [
        "df-top", "df-p", "df-key", "df-p.3", "df-p.1", "df-old", "df-p.2"]


def event(command, tool="Bash"):
    return {"tool_name": tool, "tool_input": {"command": command}}


def test_the_hook_reads_bd_after_any_bd_command_that_is_not_a_plain_read(monkeypatch, tmp_path):
    asked = []
    monkeypatch.setattr(prioridade, "inherit", lambda cwd: asked.append(cwd) or [])
    quiet = ("ls", "bd show df-a", "bd list --status open", "git commit -m 'dep update'", "bd ready && pytest -q",
             "bd close df-a --reason 'update feito'", "cat abd update", "bd --help")
    for command in quiet:
        assert prioridade.hook(event(command), tmp_path) is None
    assert asked == []
    loud = ("bd dep add df-a df-b", "bd update df-a --priority 1", "bd create x -p 0", "bd dep df-a --blocks df-b",
            "bd priority df-a 1", "bd link df-a df-b", "bd undefer df-a", "bd batch", "bd import x.jsonl",
            "bd reopen df-a", "cd x && bd show df-a; bd q novo", "(bd new x)", "bd some-future-verb df-a")
    for command in loud:
        assert prioridade.hook(event(command), tmp_path) is None
    assert len(asked) == len(loud)
    assert prioridade.hook(event("bd dep add df-a df-b", tool="Read"), tmp_path) is None


def test_the_hook_tells_the_session_what_rose(monkeypatch, tmp_path):
    monkeypatch.setattr(prioridade, "inherit", lambda cwd: ["df-b: P3 -> P1"])
    out = prioridade.hook(event("bd dep add df-a df-b"), tmp_path)["hookSpecificOutput"]
    assert out["hookEventName"] == "PostToolUse"
    assert out["additionalContext"].endswith("Subiram:\n- df-b: P3 -> P1")


def test_inherit_reports_only_what_bd_accepted_and_none_without_bd(monkeypatch, tmp_path):
    issues = [bead("df-a", 1, ["df-b", "df-c"]), bead("df-b", 3), bead("df-c", 4)]
    monkeypatch.setattr(prioridade, "bd_read", lambda cwd, *args: issues)
    assert prioridade.inherit(tmp_path, write=lambda cwd, b, new: b == "df-c") == ["df-c: P4 -> P1"]
    monkeypatch.setattr(prioridade, "bd_read", lambda cwd, *args: None)
    assert prioridade.inherit(tmp_path) is None


@NEEDS_BD
def test_with_real_bd_the_hook_raises_the_p3_that_blocks_a_p1_and_conferir_then_passes(tmp_path):
    repo = make_repo(tmp_path)
    bd_init(repo)
    waiting = bd_json(repo, "create", "espera", "-p", "1")["id"]
    blocker = bd_json(repo, "create", "bloqueia", "-p", "3")["id"]
    bd_json(repo, "dep", "add", waiting, blocker)

    def run(*args, stdin=""):
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=repo, input=stdin, capture_output=True,
                              text=True, check=False)

    assert run("conferir").returncode == 1
    out = run("hook", stdin=json.dumps({**event(f"bd dep add {waiting} {blocker}"), "cwd": str(repo)}))
    assert f"{blocker}: P3 -> P1" in json.loads(out.stdout)["hookSpecificOutput"]["additionalContext"]
    assert bd_json(repo, "show", blocker)[0]["priority"] == 1
    assert run("conferir").stdout == "nada\n"
    assert run("proximo", "abc").returncode == 0
    assert run("proximo").stdout.startswith(f"{blocker}  P1  destrava 1  bloqueia")
