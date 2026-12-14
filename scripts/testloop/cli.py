"""Test loop CLI. Usage: cli.py <command> <module> [options], or cli.py diff-cover [--compare-branch REF] [--changed]

mutate takes --shard I/N to mutate one of N parts of the module; gate sums the target's `shards`.
mutate --cache-dir DIR keeps mutmut's verdicts in DIR between runs: the next run tests again the mutants
of functions that changed and, when a test file of the target changed, the survived, timed-out and
no-tests ones too (df-n8ac.38, df-n8ac.44; mutate_cmd.py says the rest). mutate --shard I/N --costs FILE splits the module by the
seconds each function took in the last full run (scripts/testloop/costs.py writes FILE; df-n8ac.39).

Run from the repo root. Exit codes: 0 measured (and, for check and gate, passed);
1 check: tests failed, gate: score below min_score, diff-cover: changed lines not covered;
2 usage or tool error. The module commands print the result JSON path.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import ToolError, clear_result, load_config
import check_cmd
import diffcover_cmd
import gate_cmd
import map_cmd
import mutate_cmd


def shard(text: str) -> tuple[int, int]:
    """`I/N` with 1 <= I <= N: the I-th of N parts of the module (df-n8ac.32)."""
    i, sep, n = text.partition("/")
    if not (sep and i.isdigit() and n.isdigit() and 1 <= int(i) <= int(n)):
        raise argparse.ArgumentTypeError(f"expected I/N with 1 <= I <= N, got {text!r}")
    return int(i), int(n)


def _mutate_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--budget-seconds", type=float, default=mutate_cmd.DEFAULT_BUDGET_SECONDS,
        help="wall-clock budget for the whole run; exceeded = partial result, exit 2")
    parser.add_argument(
        "--shard", type=shard, default=None, metavar="I/N",
        help="mutate only the I-th of N parts of the module's functions (CI splits a big target)")
    parser.add_argument(
        "--cache-dir", type=Path, default=None, metavar="DIR",
        help="reuse the verdicts a previous run left in DIR; a complete run writes them back")
    parser.add_argument(
        "--costs", type=Path, default=None, metavar="FILE",
        help="split the shards by the measured seconds in FILE (scripts/testloop/costs.py) instead of lines")


# command name -> (module with main(config, module, **options) -> Path | (Path, exit_code), option adder)
COMMANDS = {
    "map": (map_cmd, lambda parser: None),
    "check": (check_cmd, lambda parser: None),
    "mutate": (mutate_cmd, _mutate_options),
    "gate": (gate_cmd, lambda parser: None),
}
# command name -> (module with main(config, **options) -> exit code, option adder); no module, no result file
REPO_COMMANDS = {
    "diff-cover": (diffcover_cmd, lambda parser: (
        parser.add_argument("--compare-branch", default="origin/main", help="git ref the change is measured against"),
        parser.add_argument("--changed", action="store_true",
                            help="run only the test files that name a changed Python file (quicker, may list more)"))),
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="testloop")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, (_, add_options) in COMMANDS.items():
        p = sub.add_parser(name)
        p.add_argument("module", help="repo-relative path, e.g. dataforge/cron.py")
        add_options(p)
    for name, (_, add_options) in REPO_COMMANDS.items():
        add_options(sub.add_parser(name))
    return parser


def _repo_command(args: argparse.Namespace) -> int:
    options = {k: v for k, v in vars(args).items() if k != "command"}
    return REPO_COMMANDS[args.command][0].main(load_config(Path.cwd()), **options)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command in REPO_COMMANDS:
            return _repo_command(args)
        handler = COMMANDS[args.command][0]
        clear_result(Path.cwd(), args.command, args.module, getattr(args, "shard", None))
        config = load_config(Path.cwd())
        options = {k: v for k, v in vars(args).items() if k not in ("command", "module")}
        result = handler.main(config, args.module, **options)
    except ToolError as exc:
        print(f"testloop: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # any tool breakage is exit 2; exit 1 is reserved for check, gate and diff-cover failures
        print(f"testloop: unexpected {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    out, code = result if isinstance(result, tuple) else (result, 0)
    print(out)
    return code


if __name__ == "__main__":
    sys.exit(main())
