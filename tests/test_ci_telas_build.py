"""scripts/ci_telas_build.py: what the telas-ninho job checks on the build (df-n8ac.56.2)."""
import importlib.util
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "scripts" / "ci_telas_build.py"
spec = importlib.util.spec_from_file_location("ci_telas_build", SRC)
check = importlib.util.module_from_spec(spec)
sys.modules["ci_telas_build"] = check
spec.loader.exec_module(check)

PAGE = ('<link rel="icon" href="./icone-64.png"><link rel="apple-touch-icon" href="./icone-180.png">'
        '<script src="./assets/a.js"></script><link href="./assets/a.css">')


def _dist(tmp_path, page=PAGE, files=("assets/a.js", "assets/a.css", "icone-64.png", "icone-180.png")):
    (tmp_path / "index.html").write_text(page, encoding="utf-8")
    for name in files:
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_bytes(b"x")
    return tmp_path


def test_a_complete_build_has_no_problem(tmp_path):
    assert check.problems(_dist(tmp_path)) == []


def test_no_build_is_a_problem_not_a_pass(tmp_path):
    assert check.problems(tmp_path / "dist") != []


@pytest.mark.parametrize("missing", ["assets/a.js", "assets/a.css", "icone-64.png", "icone-180.png"])
def test_a_file_the_page_asks_for_must_exist(tmp_path, missing):
    files = {"assets/a.js", "assets/a.css", "icone-64.png", "icone-180.png"} - {missing}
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
    """`import './Avisos'` beside an `avisos.ts` resolves to the wrong file on a disk that ignores
    case (Windows, macOS), and tsc refuses the build there (df-n8ac.56.8)."""
    src = Path(__file__).resolve().parent.parent / "ninho" / "telas" / "src"
    clashes = []
    for folder in [src, *(p for p in src.rglob("*") if p.is_dir())]:
        stems: dict[str, set[str]] = {}
        for file in folder.iterdir():
            if file.is_file():
                stem = file.name.split(".")[0]
                stems.setdefault(stem.lower(), set()).add(stem)
        clashes += [f"{folder.relative_to(src)}: {sorted(names)}" for names in stems.values() if len(names) > 1]
    assert clashes == []
