"""scripts/prod/deploy_status.py (df-yxaly): when a session is told that the automatic deploy is stuck."""
import json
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


def _found(state: str, *, pending: int | None = None, behind: int | None = None, retry_off: bool = False):
    """`pending` and `behind` are ages in seconds."""
    return ds.notice(ds.Seen(state, HEAD, None if pending is None else NOW - pending,
                             None if behind is None else NOW - behind, retry_off), NOW)


def _notice(state: str, **ages):
    found = _found(state, **ages)
    return None if found is None else found.text


def test_each_cause_has_its_own_key():
    """df-686ra: the key is the bead's label, so a later session finds the same bead."""
    assert _found(f"finished {HEAD} 6\n").key == "falhou-6"
    assert _found(OK, retry_off=True).key == "retry-desligado"
    assert _found(f"finished {HEAD} 3\n", pending=3 * HOUR).key == "prod-atrasada"
    assert _found(OK, behind=2 * HOUR).key == "checkout-atras"


class FakeBd:
    def __init__(self, beads=()):
        self.beads, self.calls = list(beads), []

    def __call__(self, *args):
        self.calls.append(args)
        return json.dumps(self.beads) if args[0] == "list" else "df-novo\n"


def test_a_notice_without_an_open_bead_creates_one_with_its_label():
    fake = FakeBd([{"id": "df-velho", "status": "closed"}])
    assert ds.bead_of(ds.Notice("falhou-6", "texto"), fake) == "Bead: df-novo (created now for this notice)."
    create = fake.calls[-1]
    assert create[:2] == ("create", "-t")
    assert "origem:defeito,vol:1,inc:2,c4:transversal,aviso:deploy-falhou-6" in create
    assert fake.calls[0][:4] == ("list", "--all", "--label", "aviso:deploy-falhou-6")


def test_the_line_says_the_notice_and_its_bead_or_why_it_has_none():
    found = ds.Notice("falhou-6", "texto")
    assert ds.said(found, FakeBd()) == ("Automatic deploy (scripts/prod/deploy_status.py): texto "
                                       "Bead: df-novo (created now for this notice).")

    def broken(*args):
        raise subprocess.CalledProcessError(1, ["bd", *args])
    assert ds.said(found, broken).endswith(
        "texto No bead: bd failed (CalledProcessError); open one with label aviso:deploy-falhou-6.")


def test_bd_runs_bd_with_a_timeout_and_fails_on_an_error(monkeypatch):
    seen = {}

    def run(command, **kw):
        seen.update(command=command, **kw)
        return subprocess.CompletedProcess(command, 0, "saida\n", "")
    monkeypatch.setattr(ds.subprocess, "run", run)
    assert ds.bd("list", "--json") == "saida\n"
    assert seen["command"] == ["bd", "list", "--json"]
    assert (seen["check"], seen["timeout"]) == (True, ds.BD_TIMEOUT)


@pytest.mark.parametrize(("code", "said"), [("6", "FAILED (exit 6)"), ("0", None)])
def test_main_prints_the_notice_with_its_bead_and_nothing_while_prod_follows_main(
        tmp_path, monkeypatch, capsys, code, said):
    config = tmp_path / "prod.env"
    config.write_text(f"PROD_HOME={tmp_path}\nPROD_TMP={tmp_path}\n", encoding="utf-8")
    (tmp_path / "df-deploy.state").write_text(f"finished {HEAD} {code}\n", encoding="utf-8")
    monkeypatch.setenv("DATAFORGE_PROD_CONFIG", str(config))
    monkeypatch.setattr(ds, "_git", lambda _repo, *args: (
        str(tmp_path / ".git") if "--git-common-dir" in args else HEAD if args[-1] == "HEAD" else ""))
    monkeypatch.setattr(ds, "retry_is_off", lambda: False)
    calls = []

    def run(command, **_kw):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "[]" if command[1] == "list" else "df-novo\n", "")
    monkeypatch.setattr(ds.subprocess, "run", run)
    ds.main()
    out = capsys.readouterr().out
    if said is None:
        assert (out, calls) == ("", [])
    else:
        assert said in out
        assert out.rstrip().endswith("Bead: df-novo (created now for this notice).")


def test_a_notice_with_an_open_bead_names_it_and_creates_nothing():
    fake = FakeBd([{"id": "df-velho", "status": "closed"}, {"id": "df-aberto", "status": "open"}])
    assert ds.bead_of(ds.Notice("falhou-6", "texto"), fake).startswith("Bead: df-aberto (already open")
    assert [c[0] for c in fake.calls] == ["list"]


def test_prod_on_head_with_the_retry_task_on_says_nothing():
    assert _notice(OK) is None


@pytest.mark.parametrize("code", ["1", "4", "6", "7", "9", "127", "143"])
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
    """The mark is the clock: a merge that no run has seen yet is not late."""
    assert _notice(f"finished {OTHER} 0\n") is None
    assert _notice("") is None


def test_a_retry_task_that_is_off_is_said_even_with_prod_on_head():
    text = _notice(OK, retry_off=True)
    assert "\\dataforge\\deploy-retry is disabled" in text


def test_a_checkout_behind_origin_is_said_after_an_hour():
    assert _notice(OK, behind=3600) is None
    text = _notice(OK, behind=3600 + 60)
    assert "behind origin/main for 61 min" in text
    assert "no run of main's CI that holds its commits is green (red, cancelled or still queued" in text
    assert "or the merge of the automatic deploy fails" in text


def test_the_failure_comes_first_then_the_retry_task_then_the_delay_then_the_checkout():
    failed = f"finished {HEAD} 6\n"
    assert "FAILED" in _notice(failed, pending=9 * HOUR, behind=9 * HOUR, retry_off=True)
    assert "is disabled" in _notice(OK, pending=9 * HOUR, behind=9 * HOUR, retry_off=True)
    assert "has not followed" in _notice(f"finished {HEAD} 3\n", pending=9 * HOUR, behind=9 * HOUR)


@given(code=st.integers(0, 255), pending=st.none() | st.integers(0, 10 * HOUR),
       behind=st.none() | st.integers(0, 10 * HOUR), retry_off=st.booleans(),
       where=st.tuples(st.sampled_from(["finished", "running"]), st.sampled_from([HEAD, OTHER])))
def test_property_silence_means_nothing_is_wrong(code, pending, behind, retry_off, where):
    """Silent: no failure of HEAD, the retry task on, tries younger than two hours, the checkout not long behind."""
    what, which = where
    if _notice(f"{what} {which} {code}\n", pending=pending, behind=behind, retry_off=retry_off) is None:
        assert not retry_off
        assert not (what == "finished" and which == HEAD and code not in (0, 3, 5, 8))
        assert pending is None or pending <= 2 * HOUR
        assert behind is None or behind <= 3600


def test_read_config_takes_plain_and_exported_and_quoted_assignments(tmp_path):
    config = tmp_path / "prod.env"
    config.write_text("# prod\nPROD_HOME=/mnt/c/x y\nexport PROD_TMP='/mnt/c/tmp'\n\nOTHER=\"q\"\n", encoding="utf-8")
    assert ds.read_config(config) == {"PROD_HOME": "/mnt/c/x y", "PROD_TMP": "/mnt/c/tmp", "OTHER": "q"}


_POWERSHELL = '#!/usr/bin/env bash\necho "$*" >> "$STUB_LOG"\necho "${STUB_TASK-Ready}"\r\n'
# The hook must never write to the real bd: a fake one logs its calls and answers list and create.
_BD = ('#!/usr/bin/env bash\necho "$*" >> "$STUB_BD_LOG"\n[ -n "$STUB_BD_FAIL" ] && exit 1\n'
       'case "$1" in list) echo "${STUB_BD_LIST-[]}";; create) echo df-novo;; esac\n')


@pytest.fixture
def checkout(tmp_path):
    """A main checkout holding the script, a prod config, a home of its own and a fake powershell.exe."""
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
    (bin_dir / "powershell.exe").write_text(_POWERSHELL, encoding="utf-8")
    (bin_dir / "powershell.exe").chmod(0o755)
    (bin_dir / "bd").write_text(_BD, encoding="utf-8")
    (bin_dir / "bd").chmod(0o755)
    home = tmp_path / "home"
    home.mkdir()
    env = {**os.environ, "DATAFORGE_PROD_CONFIG": str(config), "HOME": str(home),
           "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "STUB_LOG": str(tmp_path / "powershell.log"),
           "STUB_BD_LOG": str(tmp_path / "bd.log")}

    def run(script_in: Path = repo, **more: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-S", str(script_in / "scripts" / "prod" / "deploy_status.py")],
                              cwd=tmp_path, capture_output=True, text=True, check=False, env={**env, **more})
    head = git(repo, "rev-parse", "HEAD").strip()
    return {"repo": repo, "tmp": tmp_path, "home": home, "run": run, "head": head,
            "state": tmp_path / "ctmp" / "df-deploy.state", "pending": tmp_path / "ctmp" / "df-deploy.pending"}


def test_the_hook_is_silent_while_prod_follows_main(checkout):
    checkout["state"].write_text(f"finished {checkout['head']} 0\n", encoding="utf-8")
    r = checkout["run"]()
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "")


def test_the_hook_prints_the_failure_of_the_commit_checked_out(checkout):
    checkout["state"].write_text(f"finished {checkout['head']} 6\n", encoding="utf-8")
    r = checkout["run"]()
    assert r.returncode == 0
    assert r.stdout.startswith("Automatic deploy (scripts/prod/deploy_status.py): ")
    assert f"deploy of {checkout['head'][:12]} FAILED (exit 6)" in r.stdout
    assert r.stdout.rstrip().endswith("Bead: df-novo (created now for this notice).")


def test_the_hook_names_the_open_bead_and_says_when_bd_fails(checkout):
    checkout["state"].write_text(f"finished {checkout['head']} 6\n", encoding="utf-8")
    opened = json.dumps([{"id": "df-aberto", "status": "open"}])
    assert "Bead: df-aberto (already open" in checkout["run"](STUB_BD_LIST=opened).stdout
    assert "create" not in (checkout["tmp"] / "bd.log").read_text(encoding="utf-8")
    r = checkout["run"](STUB_BD_FAIL="1")
    assert r.returncode == 0
    assert "FAILED (exit 6)" in r.stdout
    assert "No bead: bd failed (CalledProcessError); open one with label aviso:deploy-falhou-6." in r.stdout


def test_the_hook_calls_no_bd_while_prod_follows_main(checkout):
    checkout["state"].write_text(f"finished {checkout['head']} 0\n", encoding="utf-8")
    checkout["run"]()
    assert not (checkout["tmp"] / "bd.log").exists()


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


def test_the_hook_says_a_retry_task_that_is_disabled_and_nothing_when_windows_does_not_answer(checkout):
    checkout["state"].write_text(f"finished {checkout['head']} 0\n", encoding="utf-8")
    text = checkout["run"](STUB_TASK="Disabled").stdout
    assert "The Windows task \\dataforge\\deploy-retry is disabled" in text
    assert "Enable-ScheduledTask -TaskPath '\\dataforge\\' -TaskName 'deploy-retry'" in text
    asked = (checkout["tmp"] / "powershell.log").read_text(encoding="utf-8")
    assert "Get-ScheduledTask -TaskPath '\\dataforge\\' -TaskName 'deploy-retry'" in asked
    for said in ("Ready", "Running", ""):   # "": not registered, or this machine has no such task
        assert checkout["run"](STUB_TASK=said).stdout == ""
    assert checkout["run"](PATH="/usr/bin:/bin").stdout == ""   # no powershell.exe at all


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


# deploy.json (df-fghwr), what the ninho admin panel reads.
def test_a_deploy_that_went_through_is_the_new_success_and_clears_the_failure_and_the_pending_time():
    antes = {"sucesso": {"sha": OTHER, "em": "x"}, "falha": {"sha": OTHER, "codigo": 6, "em": "x"}}
    saude = ds.recorded(antes, HEAD, "0", None, NOW)
    assert saude == {"sucesso": {"sha": HEAD, "em": "2027-01-15T08:00:00+00:00"},
                     "tentativa": {"sha": HEAD, "codigo": 0, "em": "2027-01-15T08:00:00+00:00"},
                     "falha": None, "pendente_desde": None}


@pytest.mark.parametrize("code", ["1", "6", "9"])
def test_an_exit_that_is_not_tried_again_is_the_new_failure_and_the_success_stays(code):
    antes = {"sucesso": {"sha": OTHER, "em": "x"}}
    saude = ds.recorded(antes, HEAD, code, NOW - HOUR, NOW)
    assert (saude["sucesso"], saude["falha"]) == (antes["sucesso"], saude["tentativa"])
    assert saude["falha"]["codigo"] == int(code)
    assert saude["pendente_desde"] == "2027-01-15T07:00:00+00:00"


# Only a deploy that goes through clears a failure: the next try starting, being refused or dying keeps it.
@pytest.mark.parametrize("code", ["running", "3", "5", "8"])
def test_a_later_try_that_does_not_go_through_keeps_the_failure(code):
    antes = {"sucesso": None, "falha": {"sha": OTHER, "codigo": 6, "em": "x"}}
    saude = ds.recorded(antes, HEAD, code, NOW - HOUR, NOW)
    assert saude["falha"] == antes["falha"]
    assert saude["tentativa"]["codigo"] == (None if code == "running" else int(code))


@pytest.mark.parametrize("antes", ["{meio", "[1]", None])
def test_record_rewrites_the_file_of_the_config_and_reads_a_broken_one_as_nothing(tmp_path, monkeypatch, antes):
    config = tmp_path / "prod.env"
    config.write_text(f"PROD_HOME={tmp_path / 'home'}\nPROD_TMP={tmp_path / 'tmp'}\n", encoding="utf-8")
    monkeypatch.setenv("DATAFORGE_PROD_CONFIG", str(config))
    for pasta in ("home", "tmp"):
        (tmp_path / pasta).mkdir()
    arquivo = tmp_path / "home" / "deploy.json"
    if antes is not None:
        arquivo.write_text(antes, encoding="utf-8")
    (tmp_path / "tmp" / "df-deploy.pending").write_text(f"{NOW}\n", encoding="utf-8")
    ds.record(HEAD, "1")
    saude = json.loads(arquivo.read_text(encoding="utf-8"))
    assert (saude["sucesso"], saude["falha"]["codigo"], saude["pendente_desde"]) == (None, 1, "2027-01-15T08:00:00+00:00")
    assert not (tmp_path / "home" / "deploy.json.tmp").exists()
