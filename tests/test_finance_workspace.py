"""scripts/finance_workspace.py (df-8x0m.23.14.2): the one place the repo's tools read the finance
workspace's folder from."""
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import finance_workspace

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "finance_workspace.py"


def test_the_folder_is_the_workspace_the_engine_runs_by_its_name():
    yaml = (ROOT / finance_workspace.FOLDER / "workspace.yaml").read_text(encoding="utf-8")
    assert f"name: {finance_workspace.NAME}\n" in yaml


def test_in_a_home_it_is_under_workspaces_by_its_name(tmp_path):
    assert finance_workspace.in_home(tmp_path) == tmp_path / "workspaces" / finance_workspace.NAME


MOVED = "ninho/financas/pipeline"


@pytest.mark.parametrize(("rel", "expected"), [
    ("workspaces/W/data/x.csv", ("workspaces/W", "data/x.csv")),
    ("Workspaces/W/Data/x", ("Workspaces/W", "Data/x")),         # case is kept, and does not matter
    ("workspaces/W/x", ("workspaces/W", "x")),
    ("workspaces/W", None), ("workspaces/W/", None), ("workspaces", None),   # a folder, no path inside
    ("tests/workspaces/W/x", None), ("data/x.csv", None), ("", None),
    (f"{MOVED}/data/x.csv", None),                                 # not the finance workspace's folder today
])
def test_split_names_the_workspace_a_path_is_in(rel, expected):
    assert finance_workspace.split(rel) == expected


@pytest.mark.parametrize(("rel", "expected"), [
    (f"{MOVED}/data/x.csv", (MOVED, "data/x.csv")),
    (f"{MOVED.upper()}/scripts/a.py", (MOVED.upper(), "scripts/a.py")),
    (MOVED, None), (f"{MOVED}/", None),
    (f"{MOVED}-old/data/x.csv", None), ("ninho/financas/data/x.csv", None),
    ("workspaces/W/data/x.csv", ("workspaces/W", "data/x.csv")),   # every folder under workspaces/ still is one
])
def test_split_finds_the_finance_workspace_out_of_workspaces(monkeypatch, rel, expected):
    monkeypatch.setattr(finance_workspace, "FOLDER", MOVED)
    assert finance_workspace.split(rel) == expected


def test_folders_lists_every_workspace_and_the_finance_one(tmp_path, monkeypatch):
    for folder in ("workspaces/B", "workspaces/A", MOVED):
        (tmp_path / folder).mkdir(parents=True)
    (tmp_path / "workspaces/notes.md").write_text("", encoding="utf-8")
    assert finance_workspace.folders(tmp_path) == ["workspaces/A", "workspaces/B"]
    monkeypatch.setattr(finance_workspace, "FOLDER", MOVED)
    assert finance_workspace.folders(tmp_path) == ["ninho/financas/pipeline", "workspaces/A", "workspaces/B"]
    assert finance_workspace.folders(tmp_path / "workspaces") == []


def _command(*args: str) -> str:
    run = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, check=True)
    return run.stdout


def test_the_command_prints_the_folder_in_a_checkout():
    assert _command() == f"{finance_workspace.FOLDER}\n"


def test_the_command_prints_the_folder_in_a_home(tmp_path):
    assert _command("--in-home", str(tmp_path)) == f"{tmp_path / 'workspaces' / finance_workspace.NAME}\n"
