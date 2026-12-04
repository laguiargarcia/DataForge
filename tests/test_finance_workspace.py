"""scripts/finance_workspace.py (df-8x0m.23.14.2): the one place the repo's tools read the finance
workspace's folder from."""
import subprocess
import sys
from pathlib import Path

from scripts import finance_workspace

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "finance_workspace.py"


def test_the_folder_is_the_workspace_the_engine_runs_by_its_name():
    yaml = (ROOT / finance_workspace.FOLDER / "workspace.yaml").read_text(encoding="utf-8")
    assert f"name: {finance_workspace.NAME}\n" in yaml


def test_in_a_home_it_is_under_workspaces_by_its_name(tmp_path):
    assert finance_workspace.in_home(tmp_path) == tmp_path / "workspaces" / finance_workspace.NAME


def _command(*args: str) -> str:
    run = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, check=True)
    return run.stdout


def test_the_command_prints_the_folder_in_a_checkout():
    assert _command() == f"{finance_workspace.FOLDER}\n"


def test_the_command_prints_the_folder_in_a_home(tmp_path):
    assert _command("--in-home", str(tmp_path)) == f"{tmp_path / 'workspaces' / finance_workspace.NAME}\n"
