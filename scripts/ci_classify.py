"""Whether a CI run is a pull request that touches only docs (df-n8ac.53).

Run by the `classify` job in .github/workflows/ci.yml, from the repository root, with the standard
library only (the runner's python3, no install). It prints `docs_only=true` or `docs_only=false`,
`testloop=true` or `testloop=false`, `getfinance=true` or `getfinance=false`, `gui=true` or
`gui=false`, `smoke=true` or `smoke=false`, `android=true` or `android=false` and `motor=true` or
`motor=false` for $GITHUB_OUTPUT; the
reasons go to stderr.

A run is docs-only when it is a pull_request into the repository's default branch (--base-branch is
--default-branch) and every path it changes, against the merge base with --base-ref, is a doc: under docs/ or arquitetura/, or a *.md file with no scripts/, tests/ or dataforge/ folder
in its path (those folders hold code and what tests read, so a doc there may be a test's input; dataforge/
is the package prod installs, so a file there ships). A symbolic link is never a doc, wherever it is
and whether the change adds, edits or removes it: under docs/ it can point at code (df-n8ac.69). A
*.md in ninho/ or workspaces/ outside those folders stays a doc: nothing reads one at run time. A rename counts
as the deletion of its old path and the addition of its new one, so moving code into docs/ is not
docs-only. A push, a manual run, a pull request that changes no file and a pull request into any
other branch are never docs-only: then every job runs. The base matters because the required checks
sit on the PR's head commit and changing a PR's base starts no new run: a docs-only PR stacked on a
feature branch, retargeted to main, would carry that branch's code in on checks that never ran it. On a docs-only run CI skips the jobs that only test code (docs/testing.md).

`testloop` (df-n8ac.52.1) is false only on a pull_request into the default branch whose changed paths
(read the same way) touch nothing the mutation tool or its environment is made of: TESTLOOP_PATHS.
Then the job testloop-tools is skipped. Anything else is true: a push, a manual run, a PR into
another branch, a PR that changes no file, and paths that cannot be read (then this script fails and
prints nothing, and the job's condition runs it too).

`getfinance` (df-n8ac.60.1) is read the same way: false only on a pull_request into the default branch
whose changed paths touch nothing the GetFinance suite depends on: GETFINANCE_PATHS (the workspace, the engine
its pipeline runs and its test plugin, the crash sweep helper tests/crash_sweep.py and tests/__init__.py, the __init__.py of each
package above the workspace's folder, the packages of rules its scripts import, the lock file, the Python version and the workflow). Then the jobs
tests-getfinance, tests-getfinance-windows and orders-getfinance are skipped. The push to main runs
tests-getfinance again, on Linux; it never runs orders-getfinance, and on a tested tree it skips
tests-getfinance-windows, so for GetFinance on Windows this list is the only protection
(docs/testing.md). Anything else is true, as for testloop.

`gui` (df-n8ac.60.2) is read the same way: false only on a pull_request into the default branch whose
changed paths touch nothing the GUI tests depend on: GUI_PATHS (the engine, which holds the GUI, the
API and the test plugin, the GUI tests and their helpers, the lock file, the Python version and the
workflow). Then the job tests-gui is skipped. The push to main always runs it, on Linux, which is the net
(docs/testing.md). Anything else is true, as for testloop.

`smoke` (df-n8ac.60.3) is read the same way: false only on a pull_request into the default branch whose
changed paths touch nothing the install-like-prod smoke is made of: SMOKE_PATHS (the engine and ninho/, which the
wheels pack, the screens' Node project in ninho/telas, the build check, scripts/prod/ whole, the lock file, the Python version and the workflow),
apart from SMOKE_LEFT_OUT (the finance workspace's folder and the Android shell in ninho/, which the ninho wheel leaves out). Then
both telas-ninho and windows-smoke are skipped, one output for the two because the smoke packs the
screens telas-ninho builds. On a push of a tested tree the smoke is skipped anyway, so for the smoke this
list is the only protection (docs/testing.md). Anything else is true, as for testloop.

`android` (df-8x0m.23.8.3) is read the same way: false only on a pull_request into the default branch
whose changed paths touch nothing the Android shell's APK is built from: ANDROID_PATHS. Then the job
apk-ninho is skipped. Anything else is true, as for testloop.

`motor` (df-8x0m.23.14.7) is false only on a pull_request into the default branch whose changed paths
(read the same way) are each under the product's folders (PRODUCT: ninho/, the finance pipeline included,
and tests/ninho/, ninho's tests, whose conftest reaches no other test) or a doc, none of them a symbolic link: the change touches nothing the engine's jobs test. Then CI skips
the engine's jobs and runs the product's tests on their own. The wall is one-way (decided in the notes of df-8x0m.23.14.7): the
product runs on the engine, so a change to dataforge/ still runs the product's jobs; that is the job of
the other outputs, which this one does not change. Anything else is true, as for testloop.

    python3 scripts/ci_classify.py --event pull_request --base-ref origin/main --base-branch main --default-branch main
    python3 scripts/ci_classify.py --event push
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))  # scripts/: finance_workspace

import finance_workspace

DOC_FOLDERS = ("docs", "arquitetura")
CODE_FOLDERS = ("scripts", "tests", "dataforge")
SYMLINK = "120000"   # git's file mode of a symbolic link
# The environment every job installs: the lock file, the project file and the Python version.
ENVIRONMENT = ("uv.lock", "pyproject.toml", ".python-version")
ENGINE = "dataforge/"
GITHUB = ".github/"
# What the mutation tool and its environment are made of: a path equal to one of these, or under
# one that ends in "/", or starting with one that ends in "*" (df-n8ac.52.1).
TESTLOOP_PATHS = ("scripts/testloop/", "testloop.toml", "tests/test_testloop*",
                  "tests/conftest.py", *ENVIRONMENT, ".github/workflows/ci.yml")
# What the GetFinance suite depends on (df-n8ac.60.1), matched like TESTLOOP_PATHS: the workspace
# (scripts, tests, jobs, config), the engine its pipeline runs (dataforge/, with the test plugin
# dataforge/testing.py), the crash sweep helper its test loads by path from the repo's own tests/
# and the package that helper's children start from (tests/crash_sweep.py, tests/__init__.py), the
# __init__.py of each package above the workspace's folder (the children import its scenarios by their
# dotted name, ninho.financas.pipeline.tests...: df-8x0m.23.14.3), the modules of
# ninho's finance module that the pipeline's scripts import (ninho.financas.regras, .conferencias,
# .relatorio and .publicadas: df-8x0m.23.14.4), the environment and the workflow with its actions.
FINANCE_RULES = ("ninho/financas/regras/", "ninho/financas/conferencias/", "ninho/financas/relatorio/",
                 "ninho/financas/publicadas/")
PACKAGES_ABOVE = tuple(f"{folder}/__init__.py" for folder in PurePosixPath(finance_workspace.FOLDER).parents
                       if folder != PurePosixPath("."))
GETFINANCE_PATHS = (f"{finance_workspace.FOLDER}/", *FINANCE_RULES, ENGINE, "tests/crash_sweep.py", "tests/__init__.py",
                    *PACKAGES_ABOVE, *ENVIRONMENT, GITHUB)
# What the GUI tests depend on (df-n8ac.60.2), matched like TESTLOOP_PATHS: the engine (dataforge/: the
# GUI, the API the live tests serve and the test plugin dataforge/testing.py), the twelve tests/test_gui_*
# files, the helpers they import (tests/gui_contract.py, tests/live_api.py), the child process one of them
# starts by path (tests/gc_guard_scenario.py), the conftest and package they run under (tests/conftest.py,
# tests/__init__.py), the environment and the workflow with its actions (the qt-libs one among them).
GUI_PATHS = (ENGINE, "tests/test_gui_*", "tests/gui_contract.py", "tests/live_api.py",
             "tests/gc_guard_scenario.py", "tests/conftest.py", "tests/__init__.py",
             *ENVIRONMENT, GITHUB)
# What the telas-ninho job and the install-like-prod smoke are made of (df-n8ac.60.3), matched like
# TESTLOOP_PATHS; one list for both, because the smoke packs the artifact telas-ninho builds and so runs
# only when it ran: the engine and ninho/ (the two wheels: pyproject.toml and ninho/pyproject.toml; ninho/telas
# is the Node project the job tests and builds, and reads ninho/identidade/ for the logo), the check of the
# build (scripts/ci_telas_build.py), scripts/prod/ whole (update-prod.ps1 and the two scripts it copies into
# the release; on a push of a tested tree this list is the smoke's only protection and the tie test cannot see
# a script update-prod.ps1 copies or reads through $PSScriptRoot, so the folder is held whole), the environment
# and the workflow. The smoke reads no workspace and no test. The root LICENSE is read by the
# wheel build (setuptools packs it into the metadata) and left out on purpose: its text cannot break the install.
SMOKE_PATHS = (ENGINE, "ninho/", "scripts/ci_telas_build.py", "scripts/prod/", *ENVIRONMENT, GITHUB)
# Inside ninho/ but not the smoke's: the finance workspace, which the ninho wheel leaves out
# ([tool.setuptools.packages.find] exclude of ninho/pyproject.toml) and the deploy mirrors on its own.
SMOKE_LEFT_OUT = (f"{finance_workspace.FOLDER}/", "ninho/celular/")
# What the apk-ninho job builds (df-8x0m.23.8.3), matched like TESTLOOP_PATHS: the Android shell's own
# Capacitor project, the logo it copies from ninho/identidade/, and the workflow. The ninho wheel leaves
# the shell out (ninho/pyproject.toml), so the smoke leaves it out too (SMOKE_LEFT_OUT).
ANDROID_PATHS = ("ninho/celular/", "ninho/identidade/", GITHUB)
# The product's folders: a PR that changes only paths under them (or docs) touches nothing the engine's
# jobs test (df-8x0m.23.14.7). tests/ninho/ holds ninho's own tests: its conftest reaches no other test.
PRODUCT = ("ninho/", "tests/ninho/")
# A git ref name, never an option: a leading "-" would make git read it as a flag.
REF = re.compile(r"[A-Za-z0-9_.][A-Za-z0-9_./-]*")


def is_doc(path: str) -> bool:
    parts = PurePosixPath(path).parts
    if len(parts) > 1 and parts[0] in DOC_FOLDERS:
        return True
    return path.endswith(".md") and not any(folder in CODE_FOLDERS for folder in parts[:-1])


def is_listed(path: str, listed: tuple[str, ...]) -> bool:
    return any(path.startswith(p.removesuffix("*")) if p.endswith(("/", "*")) else path == p for p in listed)


def touches(listed: tuple[str, ...], into: bool, paths: list[str], left_out: tuple[str, ...] = ()) -> bool:
    """False only for a PR into the default branch (`into`, into_default) that reads as a non-empty list of
    paths none of which is under `listed` and outside `left_out`: the jobs that test what `listed` names are
    skipped then."""
    if not (into and paths):
        return True
    return any(is_listed(p, listed) and not is_listed(p, left_out) for p in paths)


def into_default(event: str, base_branch: str, default_branch: str) -> bool:
    return event == "pull_request" and bool(base_branch) and base_branch == default_branch


def not_docs(paths: list[str], links: set[str]) -> list[str]:
    return [p for p in paths if p in links or not is_doc(p)]


def docs_only(event: str, paths: list[str], links: set[str], base_branch: str, default_branch: str) -> bool:
    return into_default(event, base_branch, default_branch) and bool(paths) and not not_docs(paths, links)


def touches_engine(into: bool, paths: list[str], links: set[str]) -> bool:
    """False only for a PR into the default branch (`into`) whose non-empty list of paths has each one under
    PRODUCT or a doc, none a symbolic link."""
    if not (into and paths):
        return True
    return any(p in links or not p.startswith(PRODUCT) for p in not_docs(paths, links))


def changed_paths(repo: Path, base_ref: str) -> tuple[list[str], set[str]]:
    """Every path changed since the merge base with `base_ref`, both sides of a rename, and those of
    them that are a symbolic link on either side of the change."""
    if not REF.fullmatch(base_ref):
        raise ValueError(f"not a git ref name: {base_ref!r}")
    proc = subprocess.run(
        ["git", "diff", "--raw", "--no-renames", "-z", "--end-of-options", f"{base_ref}...HEAD"],
        cwd=repo, capture_output=True, text=True, encoding="utf-8", check=False,
    )
    if proc.returncode != 0:
        raise ValueError(f"git diff against {base_ref} failed: {proc.stderr.strip()}")
    # --raw -z: ":<old mode> <new mode> <old id> <new id> <status>", NUL, the path, NUL.
    fields = [f for f in proc.stdout.split("\0") if f]
    entries = list(zip(fields[::2], fields[1::2], strict=True))
    return [path for _, path in entries], {path for meta, path in entries if SYMLINK in meta.lstrip(":").split()[:2]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--event", required=True, help="github.event_name")
    parser.add_argument("--base-ref", help="e.g. origin/main; required on a pull_request")
    parser.add_argument("--base-branch", default="", help="github.base_ref: the branch the PR merges into")
    parser.add_argument("--default-branch", default="", help="the repository's default branch")
    args = parser.parse_args(argv)
    paths: list[str] = []
    links: set[str] = set()
    if args.event == "pull_request" and not args.base_ref:
        parser.error("a pull_request needs --base-ref")
    if into_default(args.event, args.base_branch, args.default_branch):
        try:
            paths, links = changed_paths(Path.cwd(), args.base_ref)
        except ValueError as error:
            print(f"ci_classify: {error}", file=sys.stderr)
            return 1
    code = not_docs(paths, links)
    result = docs_only(args.event, paths, links, args.base_branch, args.default_branch)
    print(f"ci_classify: {args.event} into {args.base_branch or '-'} (default {args.default_branch or '-'}), "
          f"{len(paths)} changed path(s), {len(code)} not docs"
          + (f" (first: {code[0]})" if code else ""), file=sys.stderr)
    print(f"docs_only={'true' if result else 'false'}")
    into = into_default(args.event, args.base_branch, args.default_branch)
    for name, listed, left_out in (("testloop", TESTLOOP_PATHS, ()), ("getfinance", GETFINANCE_PATHS, ()),
                                   ("gui", GUI_PATHS, ()), ("smoke", SMOKE_PATHS, SMOKE_LEFT_OUT),
                                   ("android", ANDROID_PATHS, ())):
        answer = touches(listed, into, paths, left_out)
        print(f"{name}={'true' if answer else 'false'}")
    print(f"motor={'true' if touches_engine(into, paths, links) else 'false'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
