"""Tests for the gate's marks warning (df-iy12): marcas.py --bd runs, as a warning, only when the
branch's arquitetura/modelo.json differs from the base."""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

GATE = Path(__file__).resolve().parent.parent / "scripts" / "quality" / "gate.py"
FAKE_MARCAS = (
    "import sys\n"
    "assert sys.argv[1:] == ['--bd']\n"
    "print('Marcas do alvo (arquitetura/alvo.c4, df-8x0m.23.37):')\n"
    "print('- df-zzzz9 não existe no bd e marca motorAlvo')\n"
    "sys.exit(int(open('rc').read()))\n"
)


def git(root, *args):
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    """A repo whose `main` stands in for origin/main; marcas.py is a fake that exits with ./rc."""
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.email", "t@example.com")
    git(tmp_path, "config", "user.name", "t")
    (tmp_path / "arquitetura").mkdir()
    (tmp_path / "arquitetura" / "modelo.json").write_text("{}\n", encoding="utf-8")
    (tmp_path / "scripts" / "arquitetura").mkdir(parents=True)
    (tmp_path / "scripts" / "arquitetura" / "marcas.py").write_text(FAKE_MARCAS, encoding="utf-8")
    (tmp_path / "rc").write_text("1", encoding="utf-8")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    git(tmp_path, "checkout", "-qb", "feat")
    return tmp_path


@pytest.fixture
def gate(repo, monkeypatch):
    spec = importlib.util.spec_from_file_location("quality_gate_marcas", GATE)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "ROOT", repo)
    monkeypatch.setattr(mod, "MARKS_BASE", "main")
    monkeypatch.setattr(mod, "_check_tool_versions", lambda: None)
    monkeypatch.setattr(mod, "_judge", lambda paths, full: ([], {}, [], []))
    monkeypatch.setattr(mod, "_stale_docs", lambda: "")
    monkeypatch.setattr(mod.shutil, "which", lambda name: "/fake/bd" if name == "bd" else None)
    return mod


def change_model(repo):
    (repo / "arquitetura" / "modelo.json").write_text('{"x": 1}\n', encoding="utf-8")


def test_unchanged_model_does_not_run(gate, capsys):
    assert gate.check([], None, full=False) == 0
    out = capsys.readouterr().out
    assert "marcas" not in out
    assert "none new)" in out


def test_changed_model_warns_and_exits_zero(gate, repo, capsys):
    change_model(repo)
    assert gate.check([], None, full=False) == 0
    out = capsys.readouterr().out
    assert "warning: marcas.py --bd found problems" in out
    assert "df-zzzz9" in out
    assert "none new; 1 mark problem)" in out


def test_committed_change_also_runs(gate, repo, capsys):
    change_model(repo)
    git(repo, "commit", "-qam", "model")
    assert gate.check([], None, full=False) == 0
    assert "1 mark problem)" in capsys.readouterr().out


def test_clean_marks_say_nothing(gate, repo, capsys):
    change_model(repo)
    (repo / "rc").write_text("0", encoding="utf-8")
    assert gate.check([], None, full=False) == 0
    assert "marcas" not in capsys.readouterr().out


def test_bd_unreachable_skips(gate, repo, capsys):
    change_model(repo)
    (repo / "rc").write_text("2", encoding="utf-8")
    assert gate.check([], None, full=False) == 0
    out = capsys.readouterr().out
    assert "marcas: --bd check skipped" in out
    assert "none new)" in out


def test_no_bd_skips(gate, repo, monkeypatch, capsys):
    change_model(repo)
    monkeypatch.setattr(gate.shutil, "which", lambda name: None)
    assert gate.check([], None, full=False) == 0
    assert "marcas: --bd check skipped (bd not found)" in capsys.readouterr().out


def test_no_base_skips(gate, repo, monkeypatch, capsys):
    change_model(repo)
    monkeypatch.setattr(gate, "MARKS_BASE", "origin/nope")
    assert gate.check([], None, full=False) == 0
    assert "marcas: --bd check skipped (no origin/nope" in capsys.readouterr().out
