"""scripts/beads/avisos_financas.py: a pending notice of the finance job becomes one bead (df-mdug)."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from tests.sessions_repo import bd_init, bd_json, make_repo
from tests.test_beads_check import NEEDS_BD

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "beads" / "avisos_financas.py"
_spec = importlib.util.spec_from_file_location("avisos_financas", SCRIPT)
avisos = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(avisos)

DATA = {"kind": "data", "key": "cleansed.contas: saldo_negativo", "check": "cleansed.contas",
        "rule": "saldo_negativo", "count": 3, "date": "2026-12-10"}


@pytest.fixture
def prod(tmp_path, monkeypatch):
    """A prod home with the notices file and the config that names it; returns the file."""
    home = tmp_path / "prod"
    config = tmp_path / "prod.env"
    config.write_text(f"PROD_HOME={home}\nPROD_TMP={tmp_path}\n", encoding="utf-8")
    monkeypatch.setenv("DATAFORGE_PROD_CONFIG", str(config))
    path = home / avisos.NOTICES
    path.parent.mkdir(parents=True)
    return path


def write(path: Path, *notices: dict) -> None:
    path.write_text("".join(json.dumps(n) + "\n" for n in notices), encoding="utf-8")


@pytest.fixture
def repo(tmp_path):
    main = make_repo(tmp_path)
    bd_init(main)
    return main


def runner(repo: Path):
    def run(*args: str) -> str:
        return subprocess.run(["bd", *args], cwd=repo, capture_output=True, text=True, check=True).stdout
    return run


def beads(repo: Path) -> list[dict]:
    return [b for b in bd_json(repo, "list", "--all", "--limit", "0") if b["issue_type"] != "session"]


@NEEDS_BD
def test_a_new_notice_creates_one_bead_and_tells_the_session(prod, repo):
    write(prod, DATA)
    lines = avisos.main(runner(repo))
    [bead] = beads(repo)
    assert len(lines) == 1
    assert bead["id"] in lines[0]
    assert {"getfinance", "origem:descoberto", "vol:1", "inc:2", avisos.label(DATA["key"]),
            avisos.BOX["data"]} <= set(bead["labels"])
    assert bead["acceptance_criteria"]


@NEEDS_BD
def test_the_same_notice_again_notes_the_open_bead_once_per_date(prod, repo):
    write(prod, DATA)
    avisos.main(runner(repo))
    assert avisos.main(runner(repo)) == []
    write(prod, {**DATA, "date": "2099-01-01", "count": 5})
    assert len(avisos.main(runner(repo))) == 1
    assert avisos.main(runner(repo)) == []
    [bead] = beads(repo)
    [shown] = bd_json(repo, "show", bead["id"])
    assert shown["notes"].count(avisos.SEEN) == 1


@NEEDS_BD
def test_a_closed_bead_is_not_reopened_by_the_notice_it_handled(prod, repo):
    write(prod, DATA)
    avisos.main(runner(repo))
    [bead] = beads(repo)
    runner(repo)("close", bead["id"], "--reason", "tratado")
    assert avisos.main(runner(repo)) == []
    write(prod, {**DATA, "date": "2099-01-01"})
    assert len(avisos.main(runner(repo))) == 1
    assert len(beads(repo)) == 2


def test_no_file_no_config_or_an_empty_file_says_nothing(prod, tmp_path, monkeypatch):
    def fail(*_args):
        raise AssertionError("bd must not run")
    assert avisos.main(fail) == []
    write(prod)
    assert avisos.main(fail) == []
    prod.write_text("not json\n\n{\"cut\": \n", encoding="utf-8")
    assert avisos.main(fail) == []
    monkeypatch.setenv("DATAFORGE_PROD_CONFIG", str(tmp_path / "missing.env"))
    assert subprocess.run(["python3", "-S", str(SCRIPT)], capture_output=True, text=True, check=False).returncode == 0


def test_the_bead_carries_the_key_count_and_date_only():
    title, description = avisos.describe(DATA)
    for text in (title, description):
        assert DATA["key"] in text or DATA["rule"] in text
        assert DATA["date"] in text
    title, _ = avisos.describe({"kind": "run", "key": "failed", "tasks": "landing", "date": "2026-12-10"})
    assert "landing" in title


@NEEDS_BD
def test_a_failed_run_again_notes_its_failed_tasks(prod, repo):
    run_notice = {"kind": "run", "key": "failed", "tasks": "landing", "date": "2026-12-10"}
    write(prod, run_notice)
    avisos.main(runner(repo))
    write(prod, {**run_notice, "tasks": "report", "date": "2026-12-11"})
    avisos.main(runner(repo))
    [bead] = beads(repo)
    [shown] = bd_json(repo, "show", bead["id"])
    assert "tasks report" in shown["notes"]


def test_a_broken_check_tells_the_session_and_still_exits_0(prod, tmp_path):
    write(prod, DATA)
    env = {"PATH": str(tmp_path), "DATAFORGE_PROD_CONFIG": str(tmp_path / "prod.env")}
    done = subprocess.run([sys.executable, "-S", str(SCRIPT)], capture_output=True, text=True, env=env, check=False)
    assert done.returncode == 0
    answer = json.loads(done.stdout)["hookSpecificOutput"]
    assert answer["hookEventName"] == "SessionStart"
    assert "a conferência falhou" in answer["additionalContext"]
