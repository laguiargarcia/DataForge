"""rede.py, the first task of finance_daily (df-7p0bm.2): it waits for the network, so any HTTP answer of the
Pluggy passes and only a failure to reach it fails the task (its long retry is in the job: test_job_wiring.py).
It sends no credential and writes nothing."""
import pytest
import requests

from tests import _fake_pluggy as fp


class Answer:
    def __init__(self, status_code):
        self.status_code = status_code


@pytest.fixture
def ws(tmp_path):
    ws = tmp_path / "ws"
    fp.make_workspace(ws)
    return ws


def run(ws, monkeypatch, answer):
    calls = []

    def get(url, **kwargs):
        calls.append((url, kwargs))
        if isinstance(answer, BaseException):
            raise answer
        return answer

    monkeypatch.setattr(requests, "get", get)
    try:
        fp.run_script(ws, "rede.py", [])
        code = 0
    except SystemExit as exc:
        code = exc.code
    return code, calls


@pytest.mark.parametrize("status", [200, 401, 404, 503])
def test_any_answer_of_the_pluggy_is_the_network_up(ws, monkeypatch, capsys, status):
    code, calls = run(ws, monkeypatch, Answer(status))
    assert code == 0
    assert f"HTTP {status}" in capsys.readouterr().out
    [(url, kwargs)] = calls
    assert url == "https://api.pluggy.ai/"
    assert set(kwargs) == {"timeout"}   # no header: no credential


@pytest.mark.parametrize("error", [requests.ConnectionError("getaddrinfo failed"), requests.Timeout("slow")])
def test_no_answer_fails_the_task_so_the_engine_tries_again(ws, monkeypatch, capsys, error):
    code, _ = run(ws, monkeypatch, error)
    assert code == 1
    assert "fora de alcance" in capsys.readouterr().out
