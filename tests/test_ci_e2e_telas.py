"""scripts/ci_e2e_telas.py: what the e2e-telas job refuses in Playwright's report (df-t9lt)."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "scripts" / "ci_e2e_telas.py"
spec = importlib.util.spec_from_file_location("ci_e2e_telas", SRC)
check = importlib.util.module_from_spec(spec)
sys.modules["ci_e2e_telas"] = check
spec.loader.exec_module(check)

GREEN = {"expected": 74, "skipped": 0, "unexpected": 0, "flaky": 0}


def _report(monkeypatch, tmp_path, **stats):
    monkeypatch.chdir(tmp_path)
    check.REPORT.parent.mkdir()
    check.REPORT.write_text(json.dumps({"stats": GREEN | stats, "suites": []}), encoding="utf-8")


def test_every_test_passing_passes(monkeypatch, tmp_path, capsys):
    _report(monkeypatch, tmp_path)
    assert check.main([]) == 0
    assert capsys.readouterr().out == "e2e: 74 passed, none failed or skipped\n"


@pytest.mark.parametrize(("stats", "says"), [
    ({"unexpected": 2}, "2 unexpected"),
    ({"skipped": 1}, "1 skipped"),   # Playwright exits 0 on a skipped test
    ({"flaky": 1}, "1 flaky"),
    ({"expected": 0}, "nothing ran"),
])
def test_a_failed_skipped_or_retried_test_or_none_at_all_fails(monkeypatch, tmp_path, capsys, stats, says):
    _report(monkeypatch, tmp_path, **stats)
    assert check.main([]) == 1
    assert says in capsys.readouterr().out


def test_a_wrong_call_is_a_usage_error(capsys):
    assert check.main(["report.json"]) == 2
    assert "usage" in capsys.readouterr().err
