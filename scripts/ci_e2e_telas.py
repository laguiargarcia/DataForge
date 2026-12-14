"""The result of ninho/telas' browser tests (df-t9lt): reads the JSON report Playwright wrote (the path is
the one argument) and exits 1 and says why when a test failed, was skipped, passed only on a retry, or
no test ran. Playwright itself exits 0 on a skipped test (test.skip, test.fixme), so a test switched off
would pass the CI unseen. Prints one line with the counts. Standard library only."""
import json
import sys
from pathlib import Path


def problems(stats: dict) -> list[str]:
    found = [f"{stats.get(kind, 0)} {kind}" for kind in ("unexpected", "skipped", "flaky") if stats.get(kind, 0)]
    if not stats.get("expected", 0):
        found.append("no test passed: nothing ran")
    return found


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: ci_e2e_telas.py <playwright report.json>", file=sys.stderr)
        return 2
    stats = json.loads(Path(argv[0]).read_text(encoding="utf-8"))["stats"]
    found = problems(stats)
    print(f"e2e: {stats.get('expected', 0)} passed, " + (", ".join(found) if found else "none failed or skipped"))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
