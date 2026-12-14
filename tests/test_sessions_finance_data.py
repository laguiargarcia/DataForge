"""scripts/sessions/lifecycle.py exports GETFINANCE_DATA, the leak guard's real data, to every Bash
command of the session, from prod.env (df-77r53)."""

import sys

import pytest

from tests.sessions_repo import make_repo
from tests.test_sessions_lifecycle import exported, start, start_event

BASH = pytest.mark.skipif(sys.platform == "win32", reason="sources the env file with bash, as Claude Code does")


@pytest.fixture
def repo(tmp_path):
    return make_repo(tmp_path)


@pytest.fixture
def config(monkeypatch, tmp_path):
    path = tmp_path / "prod.env"
    monkeypatch.setenv("DATAFORGE_PROD_CONFIG", str(path))
    return path


@BASH
def test_start_exports_the_leak_guards_data_from_prod_env(repo, tmp_path, config):
    config.write_text("export PROD_HOME='/mnt/c/a prod'\nPROD_TMP=/tmp/x\n", encoding="utf-8")
    _, env_file = start(repo, start_event(repo), tmp_path)
    assert exported(env_file)["GETFINANCE_DATA"] == "/mnt/c/a prod/ninho-dados/financas/data"


@BASH
def test_without_prod_env_nothing_is_exported_and_the_guard_refuses_as_before(repo, tmp_path, config):
    _, env_file = start(repo, start_event(repo), tmp_path)
    assert "GETFINANCE_DATA" not in exported(env_file)


def test_start_keeps_a_getfinance_data_the_session_already_has(repo, tmp_path, config):
    config.write_text("PROD_HOME=/mnt/c/prod\n", encoding="utf-8")
    _, env_file = start(repo, start_event(repo), tmp_path, env={"GETFINANCE_DATA": "/elsewhere"})
    assert "GETFINANCE_DATA" not in env_file.read_text(encoding="utf-8")
