"""scripts/quality/telas_caixa.py: the pre-commit refuses two files of ninho/telas/src that differ only in case."""

import importlib.util
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "scripts" / "quality" / "telas_caixa.py"
_spec = importlib.util.spec_from_file_location("telas_caixa", SRC)
tc = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = tc
_spec.loader.exec_module(tc)

TELAS = "ninho/telas/src"


def test_the_message_names_the_pair_and_the_house_pattern():
    [msg] = tc.clashes([f"{TELAS}/Saude.tsx", f"{TELAS}/saude.ts"])
    assert msg.startswith(f"{TELAS}: Saude.tsx e saude.ts só diferem na caixa")
    assert "componente Xxx.tsx, lógica xxxLogica.ts" in msg


def test_the_house_pattern_and_same_case_siblings_do_not_clash():
    files = [f"{TELAS}/Saude.tsx", f"{TELAS}/Saude.test.tsx", f"{TELAS}/saudeLogica.ts", f"{TELAS}/saudeLogica.test.ts"]
    assert tc.clashes(files) == []


def test_files_in_different_folders_do_not_clash():
    assert tc.clashes([f"{TELAS}/a/Saude.tsx", f"{TELAS}/b/saude.ts"]) == []


def test_three_names_are_one_message_naming_all():
    [msg] = tc.clashes([f"{TELAS}/x/Avisos.tsx", f"{TELAS}/x/avisos.ts", f"{TELAS}/x/AVISOS.css"])
    assert msg.startswith(f"{TELAS}/x: AVISOS.css, Avisos.tsx e avisos.ts só diferem")


def test_main_checks_a_staged_file_against_the_versioned_ones(monkeypatch, capsys):
    monkeypatch.setattr(tc, "_versioned", lambda root: [f"{TELAS}/Saude.tsx"])
    assert tc.main([f"{TELAS}/saude.ts"]) == 1
    assert "Saude.tsx e saude.ts" in capsys.readouterr().err
    assert tc.main([f"{TELAS}/saudeLogica.ts"]) == 0


def test_main_ignores_files_outside_the_screens(monkeypatch):
    monkeypatch.setattr(tc, "_versioned", lambda root: [])
    assert tc.main(["ninho/Saude.py", "ninho/saude.py"]) == 0


def test_the_checkout_versioned_files_have_no_clash():
    assert tc.main([]) == 0
