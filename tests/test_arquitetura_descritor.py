"""docs/architecture.md lists every module and package of dataforge/, and only those (df-m9ce)."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINE = re.compile(r"^- `([\w.]+/?)`:", re.MULTILINE)


def _modules() -> set[str]:
    pkg = ROOT / "dataforge"
    files = {p.name for p in pkg.glob("*.py")}
    dirs = {f"{p.name}/" for p in pkg.iterdir() if (p / "__init__.py").is_file()}
    return files | dirs


def _listed() -> set[str]:
    text = (ROOT / "docs" / "architecture.md").read_text(encoding="utf-8")
    section = text.split("## Modules", 1)[1].split("\n## ", 1)[0]
    return set(LINE.findall(section))


def test_every_module_has_a_line() -> None:
    assert _modules() - _listed() == set()


def test_every_line_names_a_module() -> None:
    assert _listed() - _modules() == set()
