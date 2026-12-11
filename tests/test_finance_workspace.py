"""scripts/finance_workspace.py (df-8x0m.23.14.2): the one place the repo's tools read the finance
workspace's folder from."""
import subprocess
import sys
from pathlib import Path, PurePosixPath

import pytest
import yaml

from scripts import finance_workspace, leakguard_values

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "finance_workspace.py"


def test_the_folder_is_the_workspace_the_engine_runs_by_its_name():
    declared = (ROOT / finance_workspace.FOLDER / "workspace.yaml").read_text(encoding="utf-8")
    assert f"name: {finance_workspace.NAME}\n" in declared


def test_in_a_home_it_is_under_workspaces_by_its_name(tmp_path):
    assert finance_workspace.in_home(tmp_path) == tmp_path / "workspaces" / finance_workspace.NAME


def test_the_checkout_registers_the_folder_and_the_state_folder_by_that_name():
    """workspaces.yaml at the root (df-7cyk) is how the engine finds it in a checkout: dev and CI; its
    state folder exists in every clone (its .gitkeep), since the engine refuses a missing one."""
    registry = yaml.safe_load((ROOT / "workspaces.yaml").read_text(encoding="utf-8"))
    assert registry == {finance_workspace.NAME: {"folder": finance_workspace.FOLDER, "state": finance_workspace.STATE}}
    assert (ROOT / finance_workspace.STATE / ".gitkeep").is_file()


def test_the_state_folder_sits_at_the_depth_of_prods_workspace_folder():
    """connections.yaml (../../ninho-dados) and the backup's destino (../../../_backups) are written from
    prod's workspaces/GetFinance; a state folder at another depth would put the app database elsewhere."""
    assert len(PurePosixPath(finance_workspace.STATE).parts) == len(finance_workspace.in_home(PurePosixPath()).parts)


FOLDER = finance_workspace.FOLDER


@pytest.mark.parametrize(("rel", "expected"), [
    (f"{FOLDER}/data/x.csv", (FOLDER, "data/x.csv")),
    (f"{FOLDER.upper()}/scripts/a.py", (FOLDER.upper(), "scripts/a.py")),   # case is kept, and does not matter
    (FOLDER, None), (f"{FOLDER}/", None),                                   # the folder, no path inside
    (f"{FOLDER}-old/data/x.csv", None), ("ninho/financas/data/x.csv", None),
    ("workspaces/W/data/x.csv", ("workspaces/W", "data/x.csv")),          # every folder under workspaces/ is one too
    ("Workspaces/W/Data/x", ("Workspaces/W", "Data/x")),
    ("workspaces/W/x", ("workspaces/W", "x")),
    ("workspaces/W", None), ("workspaces/W/", None), ("workspaces", None),
    ("tests/workspaces/W/x", None), ("data/x.csv", None), ("", None),
])
def test_split_names_the_workspace_a_path_is_in(rel, expected):
    assert finance_workspace.split(rel) == expected


def test_folders_lists_every_workspace_and_the_finance_one(tmp_path):
    for folder in ("workspaces/B", "workspaces/A"):
        (tmp_path / folder).mkdir(parents=True)
    (tmp_path / "workspaces/notes.md").write_text("", encoding="utf-8")
    assert finance_workspace.folders(tmp_path) == ["workspaces/A", "workspaces/B"]
    (tmp_path / FOLDER).mkdir(parents=True)
    assert finance_workspace.folders(tmp_path) == sorted([FOLDER, "workspaces/A", "workspaces/B"])
    assert finance_workspace.folders(tmp_path / "workspaces") == []


def _command(*args: str) -> str:
    run = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, check=True)
    return run.stdout


def test_the_command_prints_the_folder_in_a_checkout():
    assert _command() == f"{finance_workspace.FOLDER}\n"


def test_the_command_prints_the_folder_in_a_home(tmp_path):
    assert _command("--in-home", str(tmp_path)) == f"{tmp_path / 'workspaces' / finance_workspace.NAME}\n"


def test_the_leak_guard_looks_for_the_app_database_where_the_banco_app_connection_names_it():
    """df-e56rc: the guard reads the rule patterns from the file the pipeline finds the edits in."""
    conexoes = yaml.safe_load((ROOT / finance_workspace.FOLDER / "connections" / "connections.yaml").read_text(encoding="utf-8"))
    assert Path(conexoes["connections"]["banco_app"]["path"]) == leakguard_values.APP_DB
