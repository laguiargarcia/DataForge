"""Where the finance workspace is (df-8x0m.23.14.2): the one place the repo's tools read it from, so
moving its folder changes FOLDER here and nothing in them.

FOLDER is its folder in a checkout, relative to the root (POSIX form, as git names paths), and STATE
its state folder there (its data/, .env, triggers and history). NAME is the
name the engine runs it by (`dataforge run GetFinance <job>`); it does not change with the folder: the
checkout's registry of workspaces (workspaces.yaml at the root, df-7cyk) maps NAME to FOLDER.
Every folder under workspaces/ is a workspace too: split(rel) says which workspace a path is in, and
folders(repo) lists them, for the rules that treat a workspace's files apart (the leak guard, the
quality gate, the test loop; df-8x0m.23.14.12).
in_home(home) is where a DATAFORGE_HOME without a registry of workspaces holds it, by that name:
prod's home, the folder the deploy mirrors it into, and the scratch homes of the tests and of
scripts/dev/esqueleto.py.

The files that cannot read this name the folder themselves: workspaces.yaml (the registry, FOLDER and STATE),
pyproject.toml (ruff), ninho/pyproject.toml (the wheel's exclude and deptry), .gitignore, .github/workflows/ci.yml,
sonar-project.properties, testloop.toml, a comment of .pre-commit-config.yaml, and the docs and
arquitetura/*.c4 that cite its files.

As a command it prints FOLDER, or with --in-home HOME the workspace's folder in that home, for
scripts/prod/deploy.sh:

    python3 scripts/finance_workspace.py
    python3 scripts/finance_workspace.py --in-home /path/to/home
"""
import argparse
from pathlib import Path

NAME = "GetFinance"
FOLDER = "ninho/financas/pipeline"
# Its state folder in a checkout (df-8x0m.23.14.13.6): where its data/, .env, triggers and history are,
# as workspaces.yaml registers it; prod's registry names the same one (df-8x0m.23.14.13.7).
STATE = "ninho-dados/financas"
WORKSPACES = "workspaces"


def split(rel: str) -> tuple[str, str] | None:
    """(the workspace folder, the path inside it) of `rel`, a POSIX path relative to the repo root:
    FOLDER, or workspaces/<ws> for any other workspace; None outside one, and for a folder itself.
    Case does not matter (on Windows, the prod disk, Data/ is data/): both come back as `rel` spells them."""
    if rel.lower().startswith(FOLDER.lower() + "/"):
        folder, inside = rel[:len(FOLDER)], rel[len(FOLDER) + 1:]
    else:
        top, _, rest = rel.partition("/")
        ws, _, inside = rest.partition("/")
        folder = f"{top}/{ws}" if top.lower() == WORKSPACES else ""
    return (folder, inside) if folder and inside else None


def folders(repo: Path) -> list[str]:
    """The workspace folders of the checkout at `repo`: each one under workspaces/, and FOLDER."""
    found = {p.relative_to(repo).as_posix() for p in (repo / WORKSPACES).glob("*/") if p.is_dir()}
    return sorted(found | ({FOLDER} if (repo / FOLDER).is_dir() else set()))


def in_home(home: Path) -> Path:
    """The finance workspace's folder in a DATAFORGE_HOME that has no registry of workspaces."""
    return home / "workspaces" / NAME


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Print where the finance workspace is.")
    parser.add_argument("--in-home", type=Path, metavar="HOME",
                        help="print its folder in this DATAFORGE_HOME instead of its folder in a checkout")
    args = parser.parse_args(argv)
    print(in_home(args.in_home) if args.in_home else FOLDER)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
