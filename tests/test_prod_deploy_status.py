"""scripts/prod/deploy_status.py (df-yxaly): when a session is told that the automatic deploy is stuck."""
import os
import subprocess
import sys
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from scripts.prod import deploy_status as ds
from tests.sessions_repo import git, make_repo, write

SCRIPT = Path(ds.__file__)
HEAD = "a" * 40
OTHER = "b" * 40
NOW = 1_800_000_000
HOUR = 3600


def _notice(state: str, *, age: int = 10 * 60, behind_age: int | None = None) -> str | None:
    behind = None if behind_age is None else NOW - behind_age
    return ds.notice(state, HEAD, NOW - age, behind, NOW)


@pytest.mark.parametrize("age", [0, 10 * 60, 30 * HOUR])
def test_prod_on_head_says_nothing_however_old_the_commit(age):
    assert _notice(f"finished {HEAD} 0\n", age=age) is None


@pytest.mark.parametrize("code", ["1", "4", "6", "7", "127", "143"])
def test_a_failed_deploy_is_said_at_once(code):
    text = _notice(f"finished {HEAD} {code}\n", age=60)
    assert f"deploy of {HEAD[:12]} FAILED (exit {code}) and is not tried again" in text


@pytest.mark.parametrize(("state", "why"), [
    (f"finished {HEAD} 3\n", "refused, prod is busy"),
    (f"finished {HEAD} 5\n", "refused, a job runs or a closed window"),
    (f"running {HEAD} 2026-12-02T12:00:00-03:00\n", "not finished"),
    (f"finished {OTHER} 0\n", "not finished"),
    ("", "no state file"),
])
def test_prod_off_head_is_said_only_after_two_hours(state, why):
    assert _notice(state, age=2 * HOUR) is None
    text = _notice(state, age=2 * HOUR + 1)
    assert f"Prod is not on {HEAD[:12]} 2 h after it reached main" in text
    assert why in text


def test_a_failure_of_another_commit_is_not_this_commits_failure():
    assert _notice(f"finished {OTHER} 6\n", age=60) is None


def test_a_checkout_behind_origin_is_said_after_half_an_hour():
    level = f"finished {HEAD} 0\n"
    assert _notice(level, behind_age=30 * 60) is None
    text = _notice(level, behind_age=30 * 60 + 60)
    assert "behind origin/main for 31 min" in text
    assert "dataforge-auto-deploy.timer is not pulling" in text


@given(code=st.integers(0, 255), age=st.integers(0, 10 * HOUR),
       behind=st.none() | st.integers(0, 10 * HOUR), on_head=st.booleans(), done=st.booleans())
def test_property_a_notice_exists_exactly_when_one_of_the_three_reasons_holds(code, age, behind, on_head, done):
    state = f"{'finished' if done else 'running'} {HEAD if on_head else OTHER} {code}\n"
    failed = done and on_head and code not in (0, 3, 5)
    timer_dead = behind is not None and behind > 30 * 60
    late = not (done and on_head and code == 0) and age > 2 * HOUR
    assert (_notice(state, age=age, behind_age=behind) is not None) == (failed or timer_dead or late)


def test_read_config_takes_plain_and_exported_and_quoted_assignments(tmp_path):
    config = tmp_path / "prod.env"
    config.write_text("# prod\nPROD_HOME=/mnt/c/x y\nexport PROD_TMP='/mnt/c/tmp'\n\nOTHER=\"q\"\n", encoding="utf-8")
    assert ds.read_config(config) == {"PROD_HOME": "/mnt/c/x y", "PROD_TMP": "/mnt/c/tmp", "OTHER": "q"}


@pytest.fixture
def checkout(tmp_path):
    """A main checkout holding the script, with a prod config; returns how to run it there."""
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

    def run(**env: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-S", str(repo / "scripts" / "prod" / "deploy_status.py")],
                              cwd=tmp_path, capture_output=True, text=True, check=False,
                              env={**os.environ, "DATAFORGE_PROD_CONFIG": str(config), **env})
    return {"repo": repo, "state": tmp_path / "ctmp" / "df-deploy.state", "run": run, "tmp": tmp_path}


def test_the_hook_prints_the_failure_of_the_commit_checked_out(checkout):
    head = git(checkout["repo"], "rev-parse", "HEAD").strip()
    checkout["state"].write_text(f"finished {head} 6\n", encoding="utf-8")
    r = checkout["run"]()
    assert r.returncode == 0
    assert r.stdout.startswith("Automatic deploy (scripts/prod/deploy_status.py): ")
    assert f"deploy of {head[:12]} FAILED (exit 6)" in r.stdout


def test_the_hook_is_silent_while_prod_follows_main(checkout):
    head = git(checkout["repo"], "rev-parse", "HEAD").strip()
    checkout["state"].write_text(f"finished {head} 0\n", encoding="utf-8")
    r = checkout["run"]()
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "")


@pytest.mark.parametrize("config", ["missing.env", "broken.env"])
def test_the_hook_never_fails_a_session(checkout, config):
    (checkout["tmp"] / "broken.env").write_text("NOTHING=here\n", encoding="utf-8")
    r = checkout["run"](DATAFORGE_PROD_CONFIG=str(checkout["tmp"] / config))
    assert (r.returncode, r.stdout) == (0, "")
