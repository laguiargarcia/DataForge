"""scripts/sessions/lifecycle.py and board.py: session identity, the session bead, the reaper and the
derived board (df-oahj, df-abrb). Temp git repos; the bd tests use a throwaway `bd init` database
in tmp_path and skip where bd is not installed (CI)."""

import json
import os
import shlex
import subprocess
import sys
import threading

import pytest

from tests.sessions_repo import (
    HAS_BD, ME, OTHER_SESSION, add_worktree, bd_init, bd_json, bd_run, dead_pid, git, make_repo,
    register, write,
)

import board  # on sys.path through tests.sessions_repo
import lifecycle
import state

NO_PROC = pytest.mark.skipif(sys.platform == "win32",
                             reason="liveness reads /proc; on Windows no session is ever presumed dead")
NEEDS_BD = pytest.mark.skipif(not HAS_BD, reason="needs the bd CLI (not installed in CI)")


@pytest.fixture(autouse=True)
def no_prod(monkeypatch, tmp_path):
    """No prod.env from the machine running the tests: what start exports from it is tested apart."""
    monkeypatch.setenv("DATAFORGE_PROD_CONFIG", str(tmp_path / "prod.env"))


@pytest.fixture(autouse=True)
def claude_config(monkeypatch, tmp_path):
    """Claude Code's config dir: transcripts are read only under its projects/."""
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    return tmp_path / "projects" / "-repo"


@pytest.fixture(autouse=True)
def no_fork_wait(monkeypatch):
    """A fork whose old session is not found gives up at once (the real hook waits for its record)."""
    monkeypatch.setattr(lifecycle, "FORK_WAIT", 0)


@pytest.fixture
def repo(tmp_path):
    return make_repo(tmp_path)


def start_event(cwd, session=ME, source="startup"):
    return {"hook_event_name": "SessionStart", "session_id": session, "cwd": str(cwd), "source": source,
            "transcript_path": f"/transcripts/{session}.jsonl"}


def start(repo, event, tmp_path, env=None):
    env_file = tmp_path / "claude-env.sh"
    full = {"CLAUDE_ENV_FILE": str(env_file), **(env or {})}
    text = lifecycle.on_start(state.Repo(repo), event, full, background=False, bd_exe=None)
    return text, env_file


def continued(folder, old, new):
    """The transcript of session `old` after Claude Code moved it to the background as `new`."""
    path = folder / f"{old}.jsonl"
    records = [{"type": "user", "sessionId": old, "timestamp": "2026-01-01T10:00:00.000Z"},
               {"type": "continued-in", "sessionId": old, "continuedInSessionId": new, "timestamp": "2026-01-01T10:05:00.000Z"},
               {"type": "user", "sessionId": old, "timestamp": "2026-01-01T10:04:59.000Z"},  # interrupted by the move
               {"type": "queue-operation", "operation": "enqueue", "sessionId": old}]
    write(path, "".join(json.dumps(r) + "\n" for r in records))
    return path


def exported(env_file):
    """What the env file gives a Bash command. The shell starts with PATH and HOME only: the test's own
    environment (a Claude Code session exports GETFINANCE_DATA, BEADS_ACTOR...) must not answer for the
    file (df-7eb7h)."""
    bare = {key: os.environ[key] for key in ("PATH", "HOME") if key in os.environ}
    out = subprocess.run(["bash", "-c", f"source {shlex.quote(str(env_file))}; env"],
                         capture_output=True, text=True, check=True, env=bare).stdout
    return dict(line.split("=", 1) for line in out.splitlines() if "=" in line)


# --------------------------------------------------------------------------- SessionStart


@pytest.mark.skipif(sys.platform == "win32", reason="sources the env file with bash, as Claude Code does")
def test_start_registers_the_session_and_exports_its_identity(repo, tmp_path):
    (state.Repo(repo).registry).mkdir(parents=True)
    (state.Repo(repo).registry / state.PREFIX_CACHE).write_text("df\n", encoding="utf-8")
    text, env_file = start(repo, start_event(repo), tmp_path,
                           env={"CLAUDE_CODE_MESSAGING_SOCKET": "/run/x/123.sock"})
    assert text == ""  # nobody else is live: no context
    entry = state.load_entries(state.Repo(repo))[ME]
    assert entry["actor"] == "claude-aaaaaaaa"
    assert entry["bead"] == "df-sess-aaaaaaaa"
    assert entry["transcript_path"] == f"/transcripts/{ME}.jsonl"
    assert entry["messaging_socket"] == "/run/x/123.sock"
    assert entry["host"] == state.host_key()
    env = exported(env_file)
    assert env["BEADS_ACTOR"] == "claude-aaaaaaaa"
    assert env["DF_SESSION_BEAD"] == "df-sess-aaaaaaaa"
    assert env["CLAUDE_SESSION_ID"] == ME
    assert all(line.startswith("export ") for line in env_file.read_text(encoding="utf-8").splitlines())


def test_start_inside_a_worktree_claims_it_and_resume_keeps_the_start_time(repo, tmp_path):
    wt = add_worktree(repo, "df-abc1")
    start(repo, start_event(wt), tmp_path)
    first = state.load_entries(state.Repo(repo))[ME]
    assert str(wt) in first["worktrees"]
    start(repo, start_event(wt, source="resume"), tmp_path)
    again = state.load_entries(state.Repo(repo))[ME]
    assert again["started_at"] == first["started_at"]
    assert again["source"] == "resume"


def test_start_tells_about_other_live_sessions_in_a_few_lines(repo, tmp_path):
    wt = add_worktree(repo, "df-abc1")
    write(wt / "dataforge" / "engine.py", "changed\n")
    register(repo, OTHER_SESSION, worktrees=[wt])
    text, _ = start(repo, start_event(repo), tmp_path)
    lines = text.splitlines()
    assert len(lines) == 3
    assert ".worktrees/df-abc1: df-abc1, branch feat/df-abc1, session claude-bbbbbbbb" in lines[1]
    assert "dataforge/" in lines[1]
    assert "--owner" in lines[2]


@NO_PROC
def test_start_says_nothing_about_dead_sessions(repo, tmp_path):
    wt = add_worktree(repo, "df-abc1")
    register(repo, OTHER_SESSION, worktrees=[wt], pid=dead_pid())
    assert start(repo, start_event(repo), tmp_path)[0] == ""


def test_a_fork_takes_over_the_worktrees_of_the_session_it_continues(repo, tmp_path, claude_config):
    held, started_in = add_worktree(repo, "df-abc1"), add_worktree(repo, "df-abc2")
    old = continued(claude_config, OTHER_SESSION, ME)
    register(repo, OTHER_SESSION, worktrees=[held], cwd=started_in, transcript_path=old)  # its process lives on
    text, _ = start(repo, start_event(started_in, source="fork"), tmp_path)
    entries = state.load_entries(state.Repo(repo))
    assert set(entries[ME]["worktrees"]) == {str(held), str(started_in)}
    assert entries[ME]["continued_from"] == OTHER_SESSION
    assert entries[OTHER_SESSION]["continued_in"] == ME
    for wt in (held, started_in):
        assert state.holders(wt, ME, None, entries) == []  # the guard lets the fork work there
        assert [s["session_id"] for s in board.live_sessions(wt, entries)] == [ME]
    assert text == ""  # the old process is not another live session


def test_a_fork_that_starts_before_the_old_session_wrote_its_record_waits_for_it(repo, tmp_path, claude_config, monkeypatch):
    wt = add_worktree(repo, "df-abc1")
    old = claude_config / f"{OTHER_SESSION}.jsonl"
    write(old, json.dumps({"type": "user", "sessionId": OTHER_SESSION}) + "\n")
    register(repo, OTHER_SESSION, worktrees=[wt], transcript_path=old)
    monkeypatch.setattr(lifecycle, "FORK_WAIT", 10)
    late = threading.Timer(0.5, lambda: continued(claude_config, OTHER_SESSION, ME))
    late.start()
    start(repo, start_event(repo, source="fork"), tmp_path)
    late.join()
    assert str(wt) in state.load_entries(state.Repo(repo))[ME]["worktrees"]


def test_a_session_resumed_after_it_moved_holds_its_worktrees_again(repo, tmp_path, claude_config):
    wt = add_worktree(repo, "df-abc1")
    old = continued(claude_config, OTHER_SESSION, ME)
    register(repo, OTHER_SESSION, worktrees=[wt], transcript_path=old, continued_in=ME)
    with open(old, "a", encoding="utf-8") as f:  # the user resumed it: a new turn in the same transcript
        f.write(json.dumps({"type": "user", "sessionId": OTHER_SESSION, "timestamp": "2026-01-01T11:00:00.000Z"}) + "\n")
    assert state.continued_in(str(old)) is None
    outside = tmp_path / "elsewhere" / f"{OTHER_SESSION}.jsonl"
    write(outside, old.read_text(encoding="utf-8").splitlines()[1] + "\n")
    assert state.continued_in(str(outside)) is None  # only Claude Code's own transcripts are read
    start(repo, start_event(repo, session=OTHER_SESSION, source="resume") | {"transcript_path": str(old)}, tmp_path)
    entries = state.load_entries(state.Repo(repo))
    assert "continued_in" not in entries[OTHER_SESSION]
    assert [s["session_id"] for s in board.live_sessions(wt, entries)] == [OTHER_SESSION]


def test_a_report_nobody_took_for_a_week_is_dropped(repo, tmp_path):
    r = state.Repo(repo)
    state.leave_report(r, "https://github.com/o/r/pull/7", ME, None, "old news")
    path = r.registry / state.REPORTS_DIR / "https___github.com_o_r_pull_7.json"
    state.write_json(path, {**state.read_json(path), "at": "2026-01-01T00:00:00+00:00"})
    assert start(repo, start_event(repo, source="resume"), tmp_path)[0] == ""
    assert not path.exists()


def test_a_fork_of_a_session_nobody_registered_takes_nothing(repo, tmp_path, claude_config):
    wt = add_worktree(repo, "df-abc1")
    register(repo, OTHER_SESSION, worktrees=[wt], transcript_path=continued(claude_config, OTHER_SESSION, "someone-else"))
    start(repo, start_event(repo, source="fork"), tmp_path)
    entries = state.load_entries(state.Repo(repo))
    assert "continued_from" not in entries[ME]
    assert "continued_in" not in entries[OTHER_SESSION]
    assert [s["session_id"] for s in board.live_sessions(wt, entries)] == [OTHER_SESSION]


def test_a_report_left_for_a_conversation_shows_once_where_the_conversation_is(repo, tmp_path, claude_config):
    r = state.Repo(repo)
    state.leave_report(r, "https://github.com/o/r/pull/7", OTHER_SESSION, str(continued(claude_config, OTHER_SESSION, ME)),
                       "PR #7 merged and on prod")
    state.leave_report(r, "https://github.com/o/r/pull/8", "cccccccc-3333-4000-8000-000000000003", None, "not yours")
    text, _ = start(repo, start_event(repo, source="fork"), tmp_path)
    assert "pr_watch.py that ended while this conversation could not be woken" in text
    assert "PR #7 merged and on prod" in text
    assert "not yours" not in text
    assert start(repo, start_event(repo, source="resume"), tmp_path)[0] == ""  # taken once
    assert [p.name for p in (r.registry / state.REPORTS_DIR).iterdir()] == ["https___github.com_o_r_pull_8.json"]


def test_start_queues_the_bead_work_as_a_marker_except_after_compaction(repo, tmp_path):
    starting = state.Repo(repo).registry / state.STARTING_DIR
    start(repo, start_event(repo, source="compact"), tmp_path)
    assert not starting.exists()
    start(repo, start_event(repo), tmp_path)
    assert [m.name for m in starting.glob("*.json")] == [f"{ME}.json"]


def test_a_marker_is_taken_once_and_one_held_by_a_dead_job_is_taken_again(repo):
    r = state.Repo(repo)
    folder = r.registry / state.ENDING_DIR
    state.write_json(folder / f"{ME}.json", {"session_id": ME})
    first = lifecycle.take_markers(r, state.ENDING_DIR)
    assert [d["session_id"] for _m, d in first] == [ME]
    assert lifecycle.take_markers(r, state.ENDING_DIR) == []  # held by this (live) process
    if sys.platform != "win32":  # liveness of the holder reads /proc
        first[0][0].rename(folder / f"{ME}.{dead_pid()}.work")
        assert [d["session_id"] for _m, d in lifecycle.take_markers(r, state.ENDING_DIR)] == [ME]


# --------------------------------------------------------------------------- other hooks


def test_end_hands_the_entry_to_the_closer_and_unregisters(repo, tmp_path):
    start(repo, start_event(repo), tmp_path)
    r = state.Repo(repo)
    lifecycle.on_end(r, {"session_id": ME, "reason": "prompt_input_exit"}, background=False)
    assert ME not in state.load_entries(r)
    ending = state.read_json(r.registry / state.ENDING_DIR / f"{ME}.json")
    assert ending["end_reason"] == "prompt_input_exit"
    assert ending["ended_at"]


def test_subagent_start_and_stop_mark_it_running_and_done(repo):
    register(repo, ME)
    r = state.Repo(repo)
    lifecycle.on_agent(r, {"session_id": ME, "agent_id": "a1", "agent_type": "Explore"}, live=True)
    assert state.agent_live(state.load_entries(r)[ME], "a1")
    lifecycle.on_agent(r, {"session_id": ME, "agent_id": "a1"}, live=False)
    assert not state.agent_live(state.load_entries(r)[ME], "a1")


def test_moving_into_a_free_worktree_claims_it_but_not_a_held_one(repo):
    free, held = add_worktree(repo, "df-abc1"), add_worktree(repo, "df-abc2")
    register(repo, ME)
    register(repo, OTHER_SESSION, worktrees=[held])
    r = state.Repo(repo)
    for wt in (free, held):
        lifecycle.on_cwd(r, {"session_id": ME, "old_cwd": str(repo), "new_cwd": str(wt)})
    mine = state.load_entries(r)[ME]["worktrees"]
    assert str(free) in mine
    assert str(held) not in mine


@pytest.mark.parametrize("cmd", ["start", "end", "cwd", "agent-start"])
def test_hooks_fail_open_on_odd_input(tmp_path, cmd):
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(tmp_path)}
    r = subprocess.run([sys.executable, "-S", lifecycle.__file__, cmd], input="not json",
                       capture_output=True, text=True, env=env, check=False)
    assert (r.returncode, r.stdout) == (0, "")


# --------------------------------------------------------------------------- board


def test_the_board_works_with_no_session_registered(repo):
    wt = add_worktree(repo, "df-abc1")
    write(wt / "new.py", "x\n")
    git(wt, "add", "new.py")
    git(wt, "commit", "-q", "-m", "work")
    write(wt / "wip.py", "y\n")
    b = board.build(repo, use_bd=False, use_pr=False)
    main_row, row = b["worktrees"]
    assert main_row["is_main"]
    assert main_row["owner"]["state"] == "shared"
    assert row["bead"] == "df-abc1"
    assert row["branch"] == "feat/df-abc1"
    assert row["committed"] == ["new.py"]
    assert row["uncommitted"] == ["wip.py"]
    assert row["history"] == {"ok": True, "ahead": 1}
    assert row["owner"]["state"] == "unknown"
    assert "df-abc1" in board.text(b)


def test_the_board_names_the_live_owner_with_its_pid(repo):
    wt = add_worktree(repo, "df-abc1")
    register(repo, OTHER_SESSION, worktrees=[wt], bead="df-sess-bbbbbbbb")
    row = board.build(repo, use_bd=False, use_pr=False)["worktrees"][1]
    owner = row["owner"]
    assert owner["state"] == "live"
    assert owner["sessions"][0]["pid"] == os.getpid()
    assert owner["sessions"][0]["actor"] == "claude-bbbbbbbb"
    assert "pid" in board.owner_line(owner)


def test_a_branch_from_rewritten_history_is_flagged(repo, tmp_path):
    # Unrelated history: what a worktree cut before a history rewrite looks like afterwards.
    wt = add_worktree(repo, "df-old1")
    git(wt, "checkout", "-q", "--orphan", "feat/old")
    git(wt, "commit", "-q", "-m", "old root", "--allow-empty")
    assert board.history_check(wt, "origin/main")["ok"] is False
    # Old PR merges the base does not carry.
    wt2 = add_worktree(repo, "df-old2")
    git(wt2, "checkout", "-q", "-b", "side")
    git(wt2, "commit", "-q", "--allow-empty", "-m", "side")
    git(wt2, "checkout", "-q", "feat/df-old2")
    git(wt2, "merge", "-q", "--no-ff", "side", "-m", "Merge pull request #1 from x/side")
    check = board.history_check(wt2, "origin/main")
    assert check["ok"] is False
    assert "1 PR merge" in check["why"]


def test_owner_lookup_answers_for_one_path_only(repo, capsys):
    wt = add_worktree(repo, "df-abc1")
    add_worktree(repo, "df-abc2")
    register(repo, OTHER_SESSION, worktrees=[wt])
    assert board.main(["--project", str(repo), "--owner", str(wt / "some" / "file.py"), "--no-bd", "--no-pr"]) == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert len(out) == 1
    assert "live session claude-bbbbbbbb" in out[0]


def test_the_json_form_carries_the_same_owner(repo, capsys):
    add_worktree(repo, "df-abc1")
    board.main(["--project", str(repo), "--json", "--no-bd", "--no-pr"])
    data = json.loads(capsys.readouterr().out)
    assert [w["owner"]["state"] for w in data["worktrees"]] == ["shared", "unknown"]


# --------------------------------------------------------------------------- with a throwaway bd


@pytest.fixture
def bdrepo(repo, monkeypatch):
    # Nothing may point bd at the real database, or attribute writes to a real session.
    for var in ("BEADS_DIR", "BEADS_DB", "BEADS_ACTOR", "CLAUDE_SESSION_ID", "DF_SESSION_BEAD"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("CLAUDE_PID", str(os.getpid()))  # the "Claude process" is this test, alive
    bd_init(repo)
    return repo


@NEEDS_BD
def test_the_session_bead_is_created_live_out_of_ready_and_reopened_on_resume(bdrepo, tmp_path):
    lifecycle.on_start(state.Repo(bdrepo), start_event(bdrepo), {"CLAUDE_ENV_FILE": str(tmp_path / "e")},
                       background=False)
    lifecycle.bg_start(state.Repo(bdrepo))
    bead = bd_json(bdrepo, "show", "df-sess-aaaaaaaa")[0]
    assert (bead["issue_type"], bead["status"], bead["created_by"]) == ("session", "live", "claude-aaaaaaaa")
    assert bead["metadata"]["transcript_path"] == f"/transcripts/{ME}.jsonl"
    assert bead["metadata"]["pid"] is not None
    assert "df-sess-aaaaaaaa" not in [i["id"] for i in bd_json(bdrepo, "ready")]
    bd_run(bdrepo, "close", "df-sess-aaaaaaaa", "-r", "ended: other")
    lifecycle.on_start(state.Repo(bdrepo), start_event(bdrepo, source="resume"),
                       {"CLAUDE_ENV_FILE": str(tmp_path / "e")}, background=False)
    lifecycle.bg_start(state.Repo(bdrepo))
    again = bd_json(bdrepo, "show", "df-sess-aaaaaaaa")[0]
    assert again["status"] == "live"
    assert again["title"] == bead["title"]
    assert again["metadata"]["source"] == "resume"


@NEEDS_BD
def test_end_writes_a_structured_record_releases_claims_and_closes(bdrepo, tmp_path):
    wt = add_worktree(bdrepo, "df-abc1")
    r = state.Repo(bdrepo)
    lifecycle.on_start(r, start_event(wt), {"CLAUDE_ENV_FILE": str(tmp_path / "e")}, background=False)
    lifecycle.bg_start(r)
    actor = "claude-aaaaaaaa"
    made = bd_run(bdrepo, "create", "found while working", "--silent", actor=actor)
    held = bd_run(bdrepo, "create", "still working", "--silent")
    bd_run(bdrepo, "update", held, "--claim", actor=actor)
    write(wt / "x.py", "x\n")
    git(wt, "add", "x.py")
    git(wt, "commit", "-q", "-m", "work")
    lifecycle.on_end(r, {"session_id": ME, "reason": "prompt_input_exit"}, background=False)
    lifecycle.bg_end(r)
    bead = bd_json(bdrepo, "show", "df-sess-aaaaaaaa")[0]
    assert bead["status"] == "closed"
    end = bead["metadata"]["end"]
    assert bead["metadata"]["end_reason"] == "prompt_input_exit"
    assert end["beads_created"] == [made]
    assert end["claims_released"] == [held]
    assert end["worktrees"][0]["branch"] == "feat/df-abc1"
    assert len(end["worktrees"][0]["commits"]) == 1
    issue = bd_json(bdrepo, "show", held)[0]
    assert (issue["status"], issue.get("assignee")) == ("open", None)
    assert actor in issue["notes"]
    assert list((r.registry / state.ENDING_DIR).iterdir()) == []
    owner = board.build(bdrepo, use_pr=False)["worktrees"][1]["owner"]
    assert owner["state"] == "past"
    assert owner["last"]["actor"] == actor


@NEEDS_BD
@NO_PROC
def test_a_session_whose_process_died_is_reaped_and_its_claims_released(bdrepo, tmp_path):
    r = state.Repo(bdrepo)
    lifecycle.on_start(r, start_event(bdrepo, session=OTHER_SESSION), {"CLAUDE_ENV_FILE": str(tmp_path / "e")},
                       background=False)
    entry = state.load_entries(r)[OTHER_SESSION]
    entry.update({"pid": dead_pid(), "pid_start": None})
    state.write_json(state.entry_path(r, OTHER_SESSION), entry)
    lifecycle.bg_start(r)  # creates its bead with the dead PID
    claimed = bd_run(bdrepo, "create", "abandoned work", "--silent")
    bd_run(bdrepo, "update", claimed, "--claim", actor="claude-bbbbbbbb")
    lifecycle.on_start(r, start_event(bdrepo), {"CLAUDE_ENV_FILE": str(tmp_path / "e2")}, background=False)
    lifecycle.bg_start(r)  # I start: the reaper runs
    dead = bd_json(bdrepo, "show", "df-sess-bbbbbbbb")[0]
    assert dead["status"] == "closed"
    assert dead["metadata"]["end_reason"] == "abandoned"
    assert dead["metadata"]["reaped_by"] == "claude-aaaaaaaa"
    issue = bd_json(bdrepo, "show", claimed)[0]
    assert (issue["status"], issue.get("assignee")) == ("open", None)
    assert OTHER_SESSION not in state.load_entries(r)
    assert bd_json(bdrepo, "show", "df-sess-aaaaaaaa")[0]["status"] == "live"
