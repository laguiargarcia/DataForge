"""scripts/ci_telas_build.py: what the telas-ninho job checks on the build (df-n8ac.56.2); and
scripts/quality/telas_caixa.py, the pre-commit that refuses two files of its src differing only in case."""
import importlib.util
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "scripts" / "ci_telas_build.py"
spec = importlib.util.spec_from_file_location("ci_telas_build", SRC)
check = importlib.util.module_from_spec(spec)
sys.modules["ci_telas_build"] = check
spec.loader.exec_module(check)
CAIXA = Path(__file__).resolve().parent.parent / "scripts" / "quality" / "telas_caixa.py"
caixa_spec = importlib.util.spec_from_file_location("telas_caixa", CAIXA)
caixa = importlib.util.module_from_spec(caixa_spec)
sys.modules["telas_caixa"] = caixa
caixa_spec.loader.exec_module(caixa)

PAGE = ('<link rel="icon" href="./icone-64.png"><link rel="apple-touch-icon" href="./icone-180.png">'
        '<script src="./assets/a.js"></script><link href="./assets/a.css">')
FILES = ("assets/a.js", "assets/a.css", "icone-64.png", "icone-180.png")
CALENDAR = {"calendario/index.html": PAGE.replace("./assets/a.", "../assets/c."), "assets/c.js": "x", "assets/c.css": "x",
            "calendario/icone-64.png": "x", "calendario/icone-180.png": "x"}


def _dist(tmp_path, page=PAGE, files=FILES):
    """A build whose calendar page is whole; page and files are the ninho's."""
    for name, text in {"index.html": page, **CALENDAR}.items():
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    for name in files:
        (tmp_path / name).write_bytes(b"x")
    return tmp_path


def test_a_complete_build_has_no_problem(tmp_path):
    assert check.problems(_dist(tmp_path)) == []


def test_no_build_is_a_problem_not_a_pass(tmp_path):
    assert check.problems(tmp_path / "dist") != []


@pytest.mark.parametrize("missing", ["index.html", *CALENDAR])
def test_each_missing_page_or_file_of_the_calendar_is_the_one_named(tmp_path, missing):
    (_dist(tmp_path) / missing).unlink()
    [problem] = check.problems(tmp_path)
    page = "index.html" if missing == "index.html" else "calendario/index.html"
    assert str(tmp_path / page) in problem
    assert Path(missing).name in problem


@pytest.mark.parametrize("missing", FILES)
def test_a_file_the_page_asks_for_must_exist(tmp_path, missing):
    files = set(FILES) - {missing}
    assert check.problems(_dist(tmp_path, files=files)) != []


def test_a_page_asking_for_no_asset_is_a_problem(tmp_path):
    page = '<link rel="icon" href="./icone-64.png"><link rel="apple-touch-icon" href="./icone-180.png">'
    assert check.problems(_dist(tmp_path, page=page)) != []


def test_the_icons_must_be_the_two_expected(tmp_path):
    page = PAGE.replace("icone-64", "outro")
    assert check.problems(_dist(tmp_path, page=page, files=("assets/a.js", "assets/a.css", "outro.png", "icone-180.png", "icone-64.png"))) != []


def test_without_an_argument_it_checks_the_checkouts_dist(tmp_path, monkeypatch, capsys):
    root = tmp_path / "checkout"
    (root / "scripts").mkdir(parents=True)
    monkeypatch.setattr(check, "__file__", str(root / "scripts" / "ci_telas_build.py"))
    assert check.main([]) == 1   # no build yet
    dist = root / "ninho" / "telas" / "dist"
    dist.mkdir(parents=True)
    _dist(dist)
    assert check.main([]) == 0


@pytest.mark.parametrize("argv", [["dist"], ["--installed", "x"], ["--other"], ["/etc"]])
def test_any_other_argument_is_a_usage_error(argv, capsys):
    assert check.main(argv) == 2
    assert "usage" in capsys.readouterr().err


def test_installed_checks_the_telas_folder_of_the_imported_ninho(tmp_path, monkeypatch, capsys):
    from ninho.servidor import app
    monkeypatch.setattr(app, "TELAS", _dist(tmp_path))
    assert check.main(["--installed"]) == 0
    monkeypatch.setattr(app, "TELAS", tmp_path / "none")
    assert check.main(["--installed"]) == 1


def test_no_two_source_files_of_the_screens_differ_only_in_case():
    """The pre-commit's check (scripts/quality/telas_caixa.py), run on the checkout's files."""
    root = Path(__file__).resolve().parent.parent
    files = [p.relative_to(root).as_posix() for p in (root / caixa.SRC).rglob("*") if p.is_file()]
    assert caixa.clashes(files) == []


def test_the_message_names_the_pair_and_the_house_pattern():
    [msg] = caixa.clashes([f"{caixa.SRC}/Saude.tsx", f"{caixa.SRC}/saude.ts"])
    assert msg.startswith(f"{caixa.SRC}: Saude.tsx e saude.ts só diferem na caixa")
    assert "componente Xxx.tsx, lógica xxxLogica.ts" in msg


def test_the_house_pattern_and_same_case_siblings_do_not_clash():
    files = [f"{caixa.SRC}/Saude.tsx", f"{caixa.SRC}/Saude.test.tsx", f"{caixa.SRC}/saudeLogica.ts", f"{caixa.SRC}/saudeLogica.test.ts"]
    assert caixa.clashes(files) == []


def test_files_in_different_folders_do_not_clash():
    assert caixa.clashes([f"{caixa.SRC}/a/Saude.tsx", f"{caixa.SRC}/b/saude.ts"]) == []


def test_three_names_are_one_message_naming_all():
    [msg] = caixa.clashes([f"{caixa.SRC}/x/Avisos.tsx", f"{caixa.SRC}/x/avisos.ts", f"{caixa.SRC}/x/AVISOS.css"])
    assert msg.startswith(f"{caixa.SRC}/x: AVISOS.css, Avisos.tsx e avisos.ts só diferem")


def test_main_checks_a_staged_file_against_the_versioned_ones(monkeypatch, capsys):
    monkeypatch.setattr(caixa, "_versioned", lambda root: [f"{caixa.SRC}/Saude.tsx"])
    assert caixa.main([f"{caixa.SRC}/saude.ts"]) == 1
    assert "Saude.tsx e saude.ts" in capsys.readouterr().err
    assert caixa.main([f"{caixa.SRC}/saudeLogica.ts"]) == 0


def test_main_ignores_files_outside_the_screens(monkeypatch):
    monkeypatch.setattr(caixa, "_versioned", lambda root: [])
    assert caixa.main(["ninho/Saude.py", "ninho/saude.py"]) == 0


def test_the_checkouts_versioned_files_have_no_clash():
    assert caixa.main([]) == 0
