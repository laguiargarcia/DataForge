"""Where the finance workspace is (df-8x0m.23.14.2): the one place the repo's tools read it from, so
moving its folder changes FOLDER here and nothing in them.

FOLDER is its folder in a checkout, relative to the root (POSIX form, as git names paths). NAME is the
name the engine runs it by (`dataforge run GetFinance <job>`); it does not change with the folder.
in_home(home) is where a DATAFORGE_HOME without a registry of workspaces holds it, by that name:
prod's home, the folder the deploy mirrors it into, and the scratch homes of the tests and of
scripts/dev/esqueleto.py.

The files that cannot read this name the folder themselves: .github/workflows/ci.yml,
sonar-project.properties, testloop.toml and a comment of .pre-commit-config.yaml.

As a command it prints FOLDER, or with --in-home HOME the workspace's folder in that home, for
scripts/prod/deploy.sh:

    python3 scripts/finance_workspace.py
    python3 scripts/finance_workspace.py --in-home /path/to/home
"""
import argparse
from pathlib import Path

NAME = "GetFinance"
FOLDER = "workspaces/GetFinance"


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
