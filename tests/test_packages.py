"""The engine and the product are two wheels (df-8x0m.23.14.8): what each one carries and requires.

The build runs on a copy of the sources, because setuptools leaves build/ and *.egg-info folders
beside them.
"""

import re
import shutil
import subprocess
import zipfile
from dataclasses import dataclass
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PRODUCT_ONLY = {"polars", "deltalake", "pypdf", "requests", "python-dotenv"}
# Folders of ninho/ that are not Python: the screen's Node project (its build, telas/dist, is), the
# visual identity and the finance workspace, which the deploy mirrors on its own.
NOT_SHIPPED = ("ninho/telas/", "ninho/identidade/", "ninho/financas/pipeline/")


def _flags(caller: str, command: str) -> list[str]:
    """The flags of `uv <command>` in a caller (deploy.sh, ci.yml), without its paths."""
    text = (REPO / caller).read_text(encoding="utf-8").replace("\\\n", " ")
    flags = re.search(rf"{command} (--quiet .*?)(?: --out-dir| --output-file)", text).group(1).split()
    return [f for f in flags if not f.startswith(('"$work', "--project"))]


@dataclass(frozen=True)
class Wheel:
    names: frozenset[str]
    metadata: tuple[str, ...]


@pytest.fixture(scope="module")
def wheels(tmp_path_factory) -> dict[str, Wheel]:
    """The wheels of deploy.sh's own build command (without --wheel uv goes through an sdist, which
    cannot hold the ninho package: its project is its own folder)."""
    src = tmp_path_factory.mktemp("src")
    for name in ("pyproject.toml", "uv.lock"):
        shutil.copy2(REPO / name, src / name)
    skip = shutil.ignore_patterns("__pycache__", "node_modules", "dist", "build", "*.egg-info")
    for folder in ("dataforge", "ninho"):
        shutil.copytree(REPO / folder, src / folder, ignore=skip)
    (src / "ninho/telas/dist/assets").mkdir(parents=True)
    (src / "ninho/telas/dist/index.html").write_text("<!doctype html>", encoding="utf-8")
    (src / "ninho/telas/dist/assets/tela.js").write_text("", encoding="utf-8")
    out = tmp_path_factory.mktemp("wheels")
    uv = shutil.which("uv")
    assert uv, "uv is not on PATH"
    r = subprocess.run([uv, "build", *_flags("scripts/prod/deploy.sh", "build"), "--out-dir", str(out), str(src)],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    found = {}
    for path in out.glob("*.whl"):
        with zipfile.ZipFile(path) as wheel:
            names = wheel.namelist()
            meta = next(n for n in names if n.endswith(".dist-info/METADATA"))
            found[path.name.split("-")[0]] = Wheel(frozenset(names), tuple(wheel.read(meta).decode().splitlines()))
    return found


def test_the_smoke_builds_with_the_flags_of_the_deploy():
    assert _flags(".github/workflows/ci.yml", "build") == _flags("scripts/prod/deploy.sh", "build")


def _requires(wheel: Wheel) -> set[str]:
    reqs = (line.removeprefix("Requires-Dist: ") for line in wheel.metadata if line.startswith("Requires-Dist: "))
    return {re.match(r"[A-Za-z0-9._-]+", r).group().lower() for r in reqs}


def _version(wheel: Wheel) -> str:
    return next(line.removeprefix("Version: ") for line in wheel.metadata if line.startswith("Version: "))


def test_the_build_gives_one_wheel_for_the_engine_and_one_for_the_product(wheels):
    assert sorted(wheels) == ["dataforge", "ninho"]
    assert _version(wheels["dataforge"]) == "0.2.0"
    assert _version(wheels["ninho"]) == "0.1.0"


def test_the_engine_wheel_has_no_product_file_and_no_product_only_dependency(wheels):
    names = wheels["dataforge"].names
    assert "dataforge/cli.py" in names
    assert not [n for n in names if n.startswith("ninho/")]
    assert not _requires(wheels["dataforge"]) & PRODUCT_ONLY
    assert "ninho" not in _requires(wheels["dataforge"])


def test_the_product_wheel_has_its_python_and_the_built_screen_and_nothing_else_of_ninho(wheels):
    names = wheels["ninho"].names
    shipped = {p.relative_to(REPO).as_posix() for p in (REPO / "ninho").rglob("*.py")
               if not p.relative_to(REPO).as_posix().startswith(NOT_SHIPPED) and not {"__pycache__", "build"} & set(p.parts)}
    assert shipped
    assert shipped <= names
    assert {"ninho/telas/dist/index.html", "ninho/telas/dist/assets/tela.js"} <= names
    others = [n for n in names if n.startswith(NOT_SHIPPED) and not n.startswith("ninho/telas/dist/")]
    assert not others
    assert not [n for n in names if n.startswith("dataforge/")]
    assert _requires(wheels["ninho"]) >= PRODUCT_ONLY
    assert "dataforge" not in _requires(wheels["ninho"])


@pytest.mark.parametrize("caller", ["scripts/prod/deploy.sh", ".github/workflows/ci.yml"])
def test_the_constraints_the_deploy_and_the_smoke_export_pin_both_packages_dependencies_and_no_member(caller):
    """pip reads constraints.txt with -c: it refuses an editable line ("-e ./ninho"), and a dependency
    of the product left out of it would install unpinned."""
    uv = shutil.which("uv")
    assert uv, "uv is not on PATH"
    r = subprocess.run([uv, "export", *_flags(caller, "export")], cwd=REPO, capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stderr
    lines = [line for line in r.stdout.splitlines() if line and not line.startswith(("#", " "))]
    assert not [line for line in lines if line.startswith("-") or "file:" in line]
    pinned = {line.split("==")[0].lower() for line in lines}
    assert PRODUCT_ONLY | {"sqlalchemy", "typer"} <= pinned
    assert not pinned & {"dataforge", "ninho"}
