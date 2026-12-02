"""Merge the test durations each CI shard stored into the one file the next run splits by (df-n8ac.13).

Each shard runs pytest-split with --store-durations --clean-durations, so its file holds exactly the
tests it ran; the shards' groups are disjoint, so the merge is the whole suite as it is today (a
deleted test drops out). The job `durations` (not a required check, df-n8ac.73) downloads the shards'
artifacts into durations/<artifact>/.test_durations, runs this once per system from the repository root
and caches .test_durations, which the next run's shards restore. Standard library only: it runs on the
runner's own Python, without uv.

    python3 scripts/ci_durations.py 'durations-linux-*'
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = "durations"
OUT = Path(".test_durations")


def merge(parts: list[dict[str, float]]) -> dict[str, float]:
    merged: dict[str, float] = {}
    for part in parts:
        merged.update(part)
    return dict(sorted(merged.items()))


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: ci_durations.py <artifact name glob, e.g. durations-linux-*>", file=sys.stderr)
        return 2
    shards = f"{ROOT}/{argv[0]}/.test_durations"
    files = sorted(Path().glob(shards))
    if not files:
        print(f"ci_durations: no {shards}; nothing to merge", file=sys.stderr)
        return 1
    merged = merge([json.loads(f.read_text(encoding="utf-8")) for f in files])
    OUT.write_text(json.dumps(merged, indent=1) + "\n", encoding="utf-8")
    print(f"ci_durations: {len(merged)} tests from {len(files)} shard file(s) -> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
