"""scripts/prod/deploy_status.py (df-yxaly): when a session is told that the automatic deploy is stuck."""
import os
import subprocess
import sys
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from scripts.prod import deploy_status as ds
from tests.sessions_repo import GIT_ENV, add_worktree, git, make_repo, write

SCRIPT = Path(ds.__file__)
HEAD = "a" * 40
OTHER = "b" * 40
NOW = 1_800_000_000
HOUR = 3600
OK = f"finished {HEAD} 0\n"


def _notice(state: str, *, pending: int | None = None, behind: int | None = None, timer_off: bool = False):
    """`pending` and `behind` are ages in seconds."""
    return ds.notice(ds.Seen(state, HEAD, None if pending is None else NOW - pending,
                             None if behind is None else NOW - behind, timer_off), NOW)


def test_prod_on_head_with_the_timer_on_says_nothing():
    assert _notice(OK) is None


@pytest.mark.parametrize("code", ["1", "4", "6", "7", "127", "143"])
def test_a_failed_deploy_is_said_at_once(code):
    text = _notice(f"finished {HEAD} {code}\n", pending=60)
    assert f"deploy of {HEAD[:12]} FAILED (exit {code}) and is not tried again" in text


def test_a_failure_of_another_commit_is_not_this_commits_failure():
    assert _notice(f"finished {OTHER} 6\n", pending=60) is None


@pytest.mark.parametrize(("state", "why"), [
    (f"finished {HEAD} 3\n", "the last try: refused, prod is busy"),
    (f"finished {HEAD} 5\n", "the last try: refused, a job runs or a closed window"),
    (f"finished {HEAD} 8\n", "the last try: update-prod -Check itself fails"),
    (f"running {HEAD} 2026-12-02T12:00:00-03:00\n", "the last try: did not end, or runs now"),
    (f"finished {OTHER} 6\n", "the last try: exit 6"),
])
def test_prod_that_does_not_follow_main_is_said_after_two_hours_of_tries(state, why):
    assert _notice(state, pending=2 * HOUR) is None
    text = _notice(state, pending=2 * HOUR + 1)
    assert "Prod has not followed main for 2 h" in text
    assert why in text


def test_without_the_pending_mark_a_state_of_another_commit_says_nothing():
    """The mark is the clock: a merge that the timer has not seen yet is not late."""
    assert _notice(f"finished {OTHER} 0\n") is None
    assert _notice("") is None


def test_a_timer_that_is_off_is_said_even_with_prod_on_head():
    text = _notice(OK, timer_off=True)
    assert "dataforge-auto-deploy.timer is not active" in text


def test_a_checkout_behind_origin_is_said_after_half_an_hour():
    assert _notice(OK, behind=3600) is None
    text = _notice(OK, behind=3600 + 60)
    assert "behind origin/main for 61 min" in text
    assert "the CI of main is not green" in text
    assert "or the merge of the automatic deploy fails" in text


def test_the_failure_comes_first_then_the_timer_then_the_delay_then_the_checkout():
    failed = f"finished {HEAD} 6\n"
    assert "FAILED" in _notice(failed, pending=9 * HOUR, behind=9 * HOUR, timer_off=True)
    assert "not active" in _notice(OK, pending=9 * HOUR, behind=9 * HOUR, timer_off=True)
    assert "has not followed" in _notice(f"finished {HEAD} 3\n", pending=9 * HOUR, behind=9 * HOUR)


@given(code=st.integers(0, 255), pending=st.none() | st.integers(0, 10 * HOUR),
       behind=st.none() | st.integers(0, 10 * HOUR), timer_off=st.booleans(),
       where=st.tuples(st.sampled_from(["finished", "running"]), st.sampled_from([HEAD, OTHER])))
def test_property_silence_means_nothing_is_wrong(code, pending, behind, timer_off, where):
    """Silent: no failure of HEAD, the timer on, tries younger than two hours, the checkout not long behind."""
    what, which = where
    if _notice(f"{what} {which} {code}\n", pending=pending, behind=behind, timer_off=timer_off) is None:
        assert not timer_off
        assert not (what == "finished" and which == HEAD and code not in (0, 3, 5, 8))
        assert pending is None or pending <= 2 * HOUR
        assert behind is None or behind <= 3600


def test_read_config_takes_plain_and_exported_and_quoted_assignments(tmp_path):
    config = tmp_path / "prod.env"
    config.write_text("# prod\nPROD_HOME=/mnt/c/x y\nexport PROD_TMP='/mnt/c/tmp'\n\nOTHER=\"q\"\n", encoding="utf-8")
    assert ds.read_config(config) == {"PROD_HOME": "/mnt/c/x y", "PROD_TMP": "/mnt/c/tmp", "OTHER": "q"}


_SYSTEMCTL = '#!/usr/bin/env bash\necho "$*" >> "$STUB_LOG"\necho "${STUB_TIMER-active}"\n'


@pytest.fixture
def checkout(tmp_path):
    """A main checkout holding the script, a prod config, a home of its own and a fake systemctl."""
    if sys.platform == "win32":
        pytest.skip("the hook runs in WSL")
    repo = make_repo(tmp_path)
    write(repo / "scripts" / "prod" / "deploy_status.py", SCRIPT.read_text(encoding="utf-8"))
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "release")
    git(repo, "push", "-q", "origin", "main")
    config = tmp_path / "prod.env"
    config.write_text(f"PROD_HOME={tmp_path / 'prod'}\nPROD_TMP={tmp_path / 'ctmp'}\n", encoding="utf-8")
    (tmp_path / "ctmp").mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "systemctl").write_text(_SYSTEMCTL, encoding="utf-8")
    (bin_dir / "systemctl").chmod(0o755)
    home = tmp_path / "home"
    home.mkdir()
    env = {**os.environ, "DATAFORGE_PROD_CONFIG": str(config), "HOME": str(home),
           "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "STUB_LOG": str(tmp_path / "systemctl.log")}

    def run(script_in: Path = repo, **more: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-S", str(script_in / "scripts" / "prod" / "deploy_status.py")],
                              cwd=tmp_path, capture_output=True, text=True, check=False, env={**env, **more})
    head = git(repo, "rev-parse", "HEAD").strip()
    return {"repo": repo, "tmp": tmp_path, "home": home, "run": run, "head": head,
            "state": tmp_path / "ctmp" / "df-deploy.state", "pending": tmp_path / "ctmp" / "df-deploy.pending"}


def _install_timer(checkout) -> None:
    units = checkout["home"] / ".config" / "systemd" / "user"
    units.mkdir(parents=True)
    (units / "dataforge-auto-deploy.timer").write_text("[Timer]\n", encoding="utf-8")


def test_the_hook_is_silent_while_prod_follows_main(checkout):
    checkout["state"].write_text(f"finished {checkout['head']} 0\n", encoding="utf-8")
    _install_timer(checkout)
    r = checkout["run"]()
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "")


def test_the_hook_prints_the_failure_of_the_commit_checked_out(checkout):
    checkout["state"].write_text(f"finished {checkout['head']} 6\n", encoding="utf-8")
    r = checkout["run"]()
    assert r.returncode == 0
    assert r.stdout.startswith("Automatic deploy (scripts/prod/deploy_status.py): ")
    assert f"deploy of {checkout['head'][:12]} FAILED (exit 6)" in r.stdout


def test_the_hook_reads_the_main_checkout_from_a_worktree(checkout):
    checkout["state"].write_text(f"finished {checkout['head']} 6\n", encoding="utf-8")
    worktree = add_worktree(checkout["repo"], "x")
    git(worktree, "commit", "-q", "--allow-empty", "-m", "the worktree's own commit")
    r = checkout["run"](script_in=worktree)
    assert f"deploy of {checkout['head'][:12]} FAILED (exit 6)" in r.stdout


def test_the_hook_reads_the_pending_mark(checkout):
    checkout["state"].write_text(f"finished {checkout['head']} 3\n", encoding="utf-8")
    checkout["pending"].write_text("1000\n", encoding="utf-8")
    assert "Prod has not followed main for" in checkout["run"]().stdout
    checkout["pending"].unlink()
    assert checkout["run"]().stdout == ""


def test_the_hook_says_a_timer_installed_and_not_active_and_asks_only_when_it_is_installed(checkout):
    checkout["state"].write_text(f"finished {checkout['head']} 0\n", encoding="utf-8")
    assert checkout["run"](STUB_TIMER="inactive").stdout == ""   # not installed: this machine has no timer
    assert not (checkout["tmp"] / "systemctl.log").exists()
    _install_timer(checkout)
    assert "is not active" in checkout["run"](STUB_TIMER="inactive").stdout
    assert (checkout["tmp"] / "systemctl.log").read_text(encoding="utf-8") == "--user is-active dataforge-auto-deploy.timer\n"
    assert checkout["run"](STUB_TIMER="").stdout == ""   # no user bus: systemctl says nothing, nothing is known
    assert checkout["run"](STUB_TIMER="active").stdout == ""


def test_the_hook_says_a_checkout_long_behind_origin_and_nothing_with_no_state_file(checkout):
    assert checkout["run"]().stdout == ""   # level with origin/main, no state file, no pending mark
    repo = checkout["repo"]
    write(repo / "novo.txt", "n\n")
    git(repo, "add", ".")
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "merged long ago"], check=True,
                   env={**os.environ, **GIT_ENV, "GIT_COMMITTER_DATE": "2026-01-01T12:00:00"})
    git(repo, "push", "-q", "origin", "main")
    git(repo, "reset", "-q", "--hard", checkout["head"])
    assert "behind origin/main for" in checkout["run"]().stdout


@pytest.mark.parametrize("config", ["missing.env", "broken.env"])
def test_the_hook_never_fails_a_session(checkout, config):
    (checkout["tmp"] / "broken.env").write_text("NOTHING=here\n", encoding="utf-8")
    r = checkout["run"](DATAFORGE_PROD_CONFIG=str(checkout["tmp"] / config))
    assert (r.returncode, r.stdout) == (0, "")
