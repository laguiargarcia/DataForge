"""The Claude Code hook of the quality gate (scripts/quality/hook.sh).

The hook must hand each edited file to the gate of the checkout that holds it. The clone's gate
does not see files under .worktrees/, so sending a worktree file to it reports "ok" unchecked
(df-5wsy). The gate itself is replaced by a stub that records who ran and with which arguments.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / "scripts" / "quality" / "hook.sh"

pytestmark = pytest.mark.skipif(
    sys.platform == "win32" or not shutil.which("jq"), reason="the hook is a bash script that needs jq"
)

# Records "<checkout>|<arguments>" and fails, printing a finding, when an argument names a file called
# bad*.py; for a file
# called warn*.py it passes with a warning, printed between the lines a passing gate always prints.
STUB_GATE = """\
import os, sys
from pathlib import Path
with open(os.environ["GATE_LOG"], "a") as log:
    log.write(f"{Path(__file__).resolve().parents[2]}|{' '.join(sys.argv[1:])}\\n")
with open(os.environ["GATE_LOG"] + ".mid", "a") as log:
    log.write(os.environ.get("QUALITY_GATE_MID_EDIT", "0") + "\\n")
for a in sys.argv[1:]:
    if Path(a).name.startswith("warn"):
        print("docs: 0 of 3 in sketch (status esboço)")
        print(f"warning: docs/x.md:3 cites {Path(a).name}::f, which this branch changed: read the sentence")
        print("baseline lowered:")
        print("  a.py  E501: 2 -> 1")
        print("review: docs/y.md covers 1 changed file (a.py) and the branch left it as it was: does it still hold?")
        print("quality gate: ok (0 findings, none new; 1 doc citation to read, 0 updated, 1 doc to review)")
bad = [a for a in sys.argv[1:] if Path(a).name.startswith("bad")]
for a in bad:
    print(f"New findings: {Path(a).name} line 1: E999")
sys.exit(1 if bad else 0)
"""


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True, capture_output=True
    )


def _venv(checkout: Path) -> None:
    (checkout / ".venv" / "bin").mkdir(parents=True)
    (checkout / ".venv" / "bin" / "python").symlink_to(sys.executable)


@pytest.fixture
def clone(tmp_path):
    """A clone with a gate and a venv, and a worktree of it under .worktrees/wt with its own venv."""
    root = tmp_path / "clone"
    (root / "scripts" / "quality").mkdir(parents=True)
    (root / "scripts" / "quality" / "gate.py").write_text(STUB_GATE, encoding="utf-8")
    (root / ".gitignore").write_text(".worktrees/\n.venv/\n.claude/\n", encoding="utf-8")
    (root / ".claude").mkdir()
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "init")
    _git(root, "worktree", "add", "-q", ".worktrees/wt", "-b", "wt")
    _venv(root)
    _venv(root / ".worktrees" / "wt")
    return root


def _hook(clone: Path, verb: str, tmp_path: Path, **payload) -> tuple[int, list[str]]:
    log = tmp_path / "gate.log"
    log.unlink(missing_ok=True)
    env = {"PATH": "/usr/bin:/bin", "CLAUDE_PROJECT_DIR": str(clone), "GATE_LOG": str(log)}
    env["PATH"] = f"{Path(shutil.which('jq')).parent}:{Path(shutil.which('git')).parent}:{env['PATH']}"
    result = subprocess.run(
        ["bash", str(HOOK), verb], input=json.dumps({"session_id": "s1", **payload}), text=True, env=env, check=False
    )
    return result.returncode, log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def _edit(clone: Path, tmp_path: Path, file: Path) -> tuple[int, list[str]]:
    file.write_text("x = 1\n", encoding="utf-8")
    return _hook(clone, "post", tmp_path, tool_input={"file_path": str(file)})


def test_a_worktree_file_goes_to_the_gate_of_its_worktree(clone, tmp_path):
    worktree = clone / ".worktrees" / "wt"
    code, runs = _edit(clone, tmp_path, worktree / "mod.py")
    assert code == 0
    assert runs == [f"{worktree}|check {worktree / 'mod.py'}"]


def test_only_the_post_edit_stage_leaves_the_unfinished_edit_rules_out(clone, tmp_path):
    """df-voysr: `post` tells the gate the edit may be half done; `stop` judges every rule."""
    _edit(clone, tmp_path, clone / "mod.py")
    _hook(clone, "stop", tmp_path)
    assert (tmp_path / "gate.log.mid").read_text(encoding="utf-8").split() == ["1", "0"]


def test_a_clone_file_goes_to_the_gate_of_the_clone(clone, tmp_path):
    code, runs = _edit(clone, tmp_path, clone / "mod.py")
    assert code == 0
    assert runs == [f"{clone}|check {clone / 'mod.py'}"]


def test_a_finding_in_a_worktree_file_is_fed_back_on_stderr(clone, tmp_path):
    """Claude Code shows the session a hook's stderr on exit 2, not its stdout."""
    file = clone / ".worktrees" / "wt" / "bad.py"
    file.write_text("x = 1\n", encoding="utf-8")
    code, out, err = _call(clone, tmp_path, "post", tool_input={"file_path": str(file)})
    assert (code, out) == (2, "")
    assert "New findings: bad.py line 1: E999" in err
    code, out, err = _call(clone, tmp_path, "stop")
    assert (code, out) == (2, "")
    assert "New findings: bad.py line 1: E999" in err


def test_a_worktree_without_a_venv_uses_the_clone_venv_on_its_own_gate(clone, tmp_path):
    worktree = clone / ".worktrees" / "wt"
    shutil.rmtree(worktree / ".venv")
    _, runs = _edit(clone, tmp_path, worktree / "mod.py")
    assert runs == [f"{worktree}|check {worktree / 'mod.py'}"]


def test_a_file_outside_any_checkout_goes_to_the_clone(clone, tmp_path):
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    _, runs = _edit(clone, tmp_path, outside / "mod.py")
    assert runs == [f"{clone}|check {outside / 'mod.py'}"]


def test_a_file_that_is_not_python_runs_no_gate(clone, tmp_path):
    (clone / "notes.md").write_text("x\n", encoding="utf-8")
    code, runs = _hook(clone, "post", tmp_path, tool_input={"file_path": str(clone / "notes.md")})
    assert (code, runs) == (0, [])


def _call(clone: Path, tmp_path: Path, verb: str, **payload) -> tuple[int, str, str]:
    """Runs the hook with `verb` and the payload; its exit code, stdout and stderr."""
    env = {"CLAUDE_PROJECT_DIR": str(clone), "GATE_LOG": str(tmp_path / "gate.log"),
           "PATH": f"{Path(shutil.which('jq')).parent}:{Path(shutil.which('git')).parent}:/usr/bin:/bin"}
    r = subprocess.run(["bash", str(HOOK), verb], input=json.dumps({"session_id": "s1", **payload}),
                       text=True, env=env, check=False, capture_output=True)
    return r.returncode, r.stdout, r.stderr


def _post(clone: Path, tmp_path: Path, file: Path) -> tuple[int, str]:
    file.write_text("x = 1\n", encoding="utf-8")
    code, out, _ = _call(clone, tmp_path, "post", tool_input={"file_path": str(file)})
    return code, out


def _stop(clone: Path, tmp_path: Path, **payload) -> tuple[int, str]:
    code, _, err = _call(clone, tmp_path, "stop", **payload)
    return code, err


def test_a_warning_of_a_passing_gate_is_handed_back_as_context_once_a_turn(clone, tmp_path):
    """df-9d1gl.2: exit 0 shows the session nothing on stderr, so a passing gate's warning goes as context."""
    code, out = _post(clone, tmp_path, clone / "warn.py")
    assert code == 0
    context = json.loads(out)["hookSpecificOutput"]
    assert context["hookEventName"] == "PostToolUse"
    assert "warning: docs/x.md:3 cites warn.py::f" in context["additionalContext"]
    for noise in ("quality gate: ok", "in sketch", "review: ", "baseline lowered", "E501"):
        assert noise not in context["additionalContext"]
    assert _post(clone, tmp_path, clone / "warn.py") == (0, "")       # the same warning, not again
    assert _post(clone, tmp_path, clone / "plain.py") == (0, "")      # a gate that only passes says nothing
    _stop(clone, tmp_path)
    assert "warn.py::f" in json.loads(_post(clone, tmp_path, clone / "warn.py")[1])["hookSpecificOutput"][
        "additionalContext"]                                           # a new turn hands it back again


def test_the_hook_run_from_a_terminal_names_the_gate_command_instead_of_waiting(clone):
    """df-9d1gl.2: run by hand, the hook would wait forever for its JSON on stdin."""
    primary, secondary = os.openpty()
    try:
        r = subprocess.run(["bash", str(HOOK), "post"], stdin=secondary, capture_output=True, text=True,
                           env={"CLAUDE_PROJECT_DIR": str(clone), "PATH": "/usr/bin:/bin"}, timeout=1, check=False)
    finally:
        os.close(primary)
        os.close(secondary)
    assert r.returncode != 0
    assert "gate.py check" in r.stderr


def test_stop_runs_the_full_gate_once_per_checkout_with_its_own_files(clone, tmp_path):
    worktree = clone / ".worktrees" / "wt"
    for file in (clone / "a.py", worktree / "b.py", worktree / "c.py"):
        _edit(clone, tmp_path, file)
    code, runs = _hook(clone, "stop", tmp_path)
    assert code == 0
    assert sorted(runs) == sorted(
        [f"{clone}|check --full {clone / 'a.py'}", f"{worktree}|check --full {worktree / 'b.py'} {worktree / 'c.py'}"]
    )
    assert not (clone / ".claude" / ".quality-edited-s1").exists()


def test_stop_fails_when_any_checkout_fails_and_keeps_the_list_for_the_retry(clone, tmp_path):
    _edit(clone, tmp_path, clone / "a.py")
    _edit(clone, tmp_path, clone / ".worktrees" / "wt" / "bad.py")
    code, runs = _hook(clone, "stop", tmp_path)
    assert code == 2
    assert len(runs) == 2
    assert (clone / ".claude" / ".quality-edited-s1").exists()
    code, runs = _hook(clone, "stop", tmp_path, stop_hook_active=True)
    assert (code, runs) == (0, [])
    assert not (clone / ".claude" / ".quality-edited-s1").exists()


def test_stop_skips_files_that_no_longer_exist(clone, tmp_path):
    _edit(clone, tmp_path, clone / "a.py")
    (clone / "a.py").unlink()
    code, runs = _hook(clone, "stop", tmp_path)
    assert (code, runs) == (0, [])
    assert not (clone / ".claude" / ".quality-edited-s1").exists()


# Prints one warning per argument named cited*.py, like scripts/quality/docs_parados.py FILE... does.
STUB_CITATIONS = """\
import sys
from pathlib import Path
for a in sys.argv[1:]:
    if Path(a).name.startswith("cited"):
        print(f"warning: docs/x.md:3 cites {Path(a).name}::f, which this branch changed: read the sentence")
"""


def test_stop_hands_back_once_the_doc_lines_that_cite_what_the_session_changed(clone, tmp_path):
    """df-k0gc3: the gate passes, but a doc cites a symbol of an edited file; the session must see it."""
    (clone / "scripts" / "quality" / "docs_parados.py").write_text(STUB_CITATIONS, encoding="utf-8")
    _edit(clone, tmp_path, clone / "cited.py")
    _edit(clone, tmp_path, clone / "plain.py")
    code, err = _stop(clone, tmp_path)
    assert code == 2
    assert "warning: docs/x.md:3 cites cited.py::f" in err
    assert "plain.py::" not in err
    assert "doc-velho" in err
    assert _stop(clone, tmp_path, stop_hook_active=True) == (0, "")   # the next stop ends the turn
    assert not list((clone / ".claude").glob(".quality-edited-s1*"))


def test_stop_does_not_repeat_a_citation_an_edit_already_handed_back(clone, tmp_path):
    """df-9d1gl.10: post hands the passing gate's citation back as context; stop must not show it again."""
    stub = STUB_CITATIONS.replace('startswith("cited")', 'startswith(("cited", "warn"))')
    (clone / "scripts" / "quality" / "docs_parados.py").write_text(stub, encoding="utf-8")
    _post(clone, tmp_path, clone / "warn.py")                          # the gate warns: shown now
    code, err = _stop(clone, tmp_path)
    assert code == 0                                                   # exit 0: stderr reaches no one
    assert "doc-velho" not in err
    assert not list((clone / ".claude").glob(".quality-edited-s1*"))
    _post(clone, tmp_path, clone / "warn.py")
    _post(clone, tmp_path, clone / "cited.py")                         # the gate says nothing of it
    code, err = _stop(clone, tmp_path)
    assert code == 2
    handed = err.split("quality gate: ok")[-1]                         # after the gate's own output
    assert "cites cited.py::f" in handed
    assert "warn.py::" not in handed


def test_an_edit_made_after_the_citations_still_goes_through_the_full_gate(clone, tmp_path):
    """The stop after the citations is not a retry of a failure: it runs the gate again, and a
    finding in what was edited meanwhile is fed back once before the turn may end."""
    (clone / "scripts" / "quality" / "docs_parados.py").write_text(STUB_CITATIONS, encoding="utf-8")
    _edit(clone, tmp_path, clone / "cited.py")
    assert _stop(clone, tmp_path)[0] == 2                              # the citations
    _hook(clone, "post", tmp_path, tool_input={"file_path": str(clone / "bad.py")})
    (clone / "bad.py").write_text("x = 1\n", encoding="utf-8")
    code, err = _stop(clone, tmp_path, stop_hook_active=True)
    assert code == 2                                                   # the gate ran and failed
    assert "cites" not in err
    log = (tmp_path / "gate.log").read_text(encoding="utf-8")
    assert "--full" in log.splitlines()[-1]
    assert "bad.py" in log.splitlines()[-1]
    assert _stop(clone, tmp_path, stop_hook_active=True) == (0, "")   # one chance to fix, then the end
    assert not list((clone / ".claude").glob(".quality-edited-s1*"))


def test_stop_is_silent_when_no_doc_cites_what_the_session_changed(clone, tmp_path):
    (clone / "scripts" / "quality" / "docs_parados.py").write_text(STUB_CITATIONS, encoding="utf-8")
    _edit(clone, tmp_path, clone / "plain.py")
    assert _stop(clone, tmp_path) == (0, "")


def test_stop_reports_the_gate_failure_alone_when_the_gate_fails(clone, tmp_path):
    (clone / "scripts" / "quality" / "docs_parados.py").write_text(STUB_CITATIONS, encoding="utf-8")
    _edit(clone, tmp_path, clone / "bad.py")
    _edit(clone, tmp_path, clone / "cited.py")
    code, err = _stop(clone, tmp_path)
    assert code == 2
    assert "cites" not in err


def test_stop_asks_a_checkout_without_the_citation_check_for_nothing(clone, tmp_path):
    """A worktree made before the check existed has no docs_parados.py: the hook goes on as before."""
    _edit(clone, tmp_path, clone / "cited.py")
    assert _stop(clone, tmp_path) == (0, "")


# Prints one doc to review, naming the checkout it runs in, when called with --pr, like docs_parados.py --pr.
STUB_REVIEW = """\
import sys
from pathlib import Path
if sys.argv[1:] == ["--pr"]:
    print(f"review: docs/x.md covers 1 changed file ({Path(__file__).resolve().parents[2].name}/a.py)")
"""


def _pr(clone: Path, command: str, cwd: Path) -> tuple[int, str]:
    env = {"CLAUDE_PROJECT_DIR": str(clone), "HOME": str(clone.parent),
           "PATH": f"{Path(shutil.which('jq')).parent}:{Path(shutil.which('git')).parent}:/usr/bin:/bin"}
    payload = {"session_id": "s1", "cwd": str(cwd), "tool_input": {"command": command}}
    r = subprocess.run(["bash", str(HOOK), "pr"], input=json.dumps(payload), text=True, env=env, check=False,
                       capture_output=True)
    return r.returncode, r.stdout


def test_pr_hands_the_docs_to_review_after_gh_pr_create(clone):
    """df-quc8b: once the PR exists, the session gets the docs to judge and to answer for in the PR."""
    (clone / "scripts" / "quality" / "docs_parados.py").write_text(STUB_REVIEW, encoding="utf-8")
    code, out = _pr(clone, "gh pr create --title t --body b", clone)
    assert code == 0
    context = json.loads(out)["hookSpecificOutput"]
    assert context["hookEventName"] == "PostToolUse"
    assert "review: docs/x.md covers 1 changed file (clone/a.py)" in context["additionalContext"]
    assert "gh pr comment" in context["additionalContext"]


@pytest.mark.parametrize("command", ["python3 scripts/dev/pr_open.py --title t --body b",
                                     "git add . && FOO=x scripts/dev/pr_open.py --title t --body b",
                                     "uv run python3 -u scripts/dev/pr_open.py"])
def test_pr_hands_the_docs_to_review_after_pr_open(clone, command):
    """df-6wq4j: the house command that opens a PR counts as `gh pr create`."""
    (clone / "scripts" / "quality" / "docs_parados.py").write_text(STUB_REVIEW, encoding="utf-8")
    _, out = _pr(clone, command, clone)
    assert "review: docs/x.md" in json.loads(out)["hookSpecificOutput"]["additionalContext"]


def test_pr_asks_the_checkout_of_a_leading_cd(clone):
    wt = clone / ".worktrees" / "wt"
    (wt / "scripts" / "quality").mkdir(parents=True, exist_ok=True)
    (wt / "scripts" / "quality" / "docs_parados.py").write_text(STUB_REVIEW, encoding="utf-8")
    _, out = _pr(clone, "cd .worktrees/wt && FOO=x gh pr create --fill", clone)
    assert "(wt/a.py)" in json.loads(out)["hookSpecificOutput"]["additionalContext"]


def test_pr_drops_the_quotes_of_the_cd_and_falls_back_to_the_cwd(clone):
    wt = clone / ".worktrees" / "wt"
    (wt / "scripts" / "quality").mkdir(parents=True, exist_ok=True)
    (wt / "scripts" / "quality" / "docs_parados.py").write_text(STUB_REVIEW, encoding="utf-8")
    (clone / "scripts" / "quality" / "docs_parados.py").write_text(STUB_REVIEW, encoding="utf-8")
    _, out = _pr(clone, f'cd "{wt}" && gh pr create --fill', clone)
    assert "(wt/a.py)" in json.loads(out)["hookSpecificOutput"]["additionalContext"]
    _, out = _pr(clone, "cd $NOWHERE && gh pr create --fill", wt)
    assert "(wt/a.py)" in json.loads(out)["hookSpecificOutput"]["additionalContext"]


@pytest.mark.parametrize("command", ["gh pr view 3", "git push -u origin wt", "echo nogh pr create",
                                     'git commit -m "runs after gh pr create"',
                                     'gh pr comment 3 --body "then gh pr create"',
                                     'git commit -m "x then pr_open.py"', "scripts/dev/pr_open.py.bak --x", "cat scripts/dev/pr_open.py"])
def test_pr_is_silent_for_other_commands(clone, command):
    (clone / "scripts" / "quality" / "docs_parados.py").write_text(STUB_REVIEW, encoding="utf-8")
    assert _pr(clone, command, clone) == (0, "")


def test_pr_is_silent_in_a_checkout_without_the_check(clone):
    assert _pr(clone, "gh pr create --fill", clone) == (0, "")
