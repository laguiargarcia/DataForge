"""How long CI takes: the last runs of the `ci` workflow, measured from GitHub (df-n8ac.59).

Run from the repository root, with the standard library only and `gh` logged in. It reads the last
RUNS runs and, of those that passed, the jobs of the newest JOBS, and prints:

- per event (pull_request, push): how many passed and the median, p90 and longest minutes from the
  run's creation to its end, queue included;
- pull request runs by how many other runs were in progress at some point of theirs (0, 1, 2, 3 or
  more): GitHub Free runs 20 jobs at a time, so runs that overlap wait for each other. A push to main
  that waits for the push before it (df-n8ac.77) takes no runner while it waits: one cancelled there
  never ran and is not counted, and one whose jobs were read counts from its first job on (the
  others, from their creation, which overcounts);
- how many pushes were cancelled, which since df-n8ac.77 is how many merges ran inside a later run;
- per event, the wait from the run's creation to its first job;
- per job (the numbered `mutation <n>` jobs as one), the median and longest seconds it ran;
- how many pull request runs were docs-only (the `tests-docs` job ran, df-n8ac.53) and how many
  pushes ran the reduced set of a tested tree (every Windows shard skipped, df-n8ac.65).

    python3 scripts/ci_times.py [--runs 300] [--jobs 40]
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import subprocess
import sys
from collections import defaultdict
from datetime import datetime

EVENTS = ("pull_request", "push")
RUN_FIELDS = "databaseId,event,conclusion,createdAt,updatedAt"
NUMBERED = re.compile(r"mutation \d+")
DOCS_JOB = "tests-docs"
WINDOWS_SHARD = "tests-windows-shard"
MOST_OVERLAPS = 3
P90 = 0.9


def when(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def seconds(start: str, end: str) -> float:
    return (when(end) - when(start)).total_seconds()


def spread(values: list[float]) -> tuple[float, float, float]:
    """Median, p90 (the value at nine tenths of the sorted list) and longest."""
    ordered = sorted(values)
    return statistics.median(ordered), ordered[min(len(ordered) - 1, int(len(ordered) * P90))], ordered[-1]


def passed(runs: list[dict], event: str) -> list[dict]:
    return [r for r in runs if r["event"] == event and r["conclusion"] == "success"]


def waited_only(run: dict) -> bool:
    """A push to main cancelled: it waited for the push before it and a newer push took its place."""
    return run["event"] == "push" and run["conclusion"] == "cancelled"


def began(run: dict, jobs: dict[int, list[dict]]) -> datetime:
    """When the run first took a runner: its first job's start when its jobs were read, else its creation."""
    starts = [when(j["startedAt"]) for j in jobs.get(run["databaseId"], []) if j.get("startedAt")]
    return min(starts) if starts else when(run["createdAt"])


def overlapping(run: dict, runs: list[dict], jobs: dict[int, list[dict]]) -> int:
    """How many other runs were on runners at some point of this one."""
    start, end = when(run["createdAt"]), when(run["updatedAt"])
    return sum(1 for other in runs if other is not run and not waited_only(other)
               and began(other, jobs) < end and when(other["updatedAt"]) > start)


def by_overlap(runs: list[dict], jobs: dict[int, list[dict]]) -> dict[int, list[float]]:
    """Minutes of each passed pull request run, grouped by its overlaps (MOST_OVERLAPS = that or more)."""
    groups: dict[int, list[float]] = defaultdict(list)
    for run in passed(runs, "pull_request"):
        groups[min(overlapping(run, runs, jobs), MOST_OVERLAPS)].append(seconds(run["createdAt"], run["updatedAt"]) / 60)
    return dict(sorted(groups.items()))


def ran(jobs: list[dict]) -> list[dict]:
    return [j for j in jobs if j.get("conclusion") == "success" and j.get("startedAt") and j.get("completedAt")]


def first_job_wait(run: dict, jobs: list[dict]) -> float | None:
    starts = [seconds(run["createdAt"], j["startedAt"]) for j in ran(jobs)]
    return min(starts) if starts else None


def job_seconds(jobs_of_runs: list[list[dict]]) -> dict[str, list[float]]:
    times: dict[str, list[float]] = defaultdict(list)
    for jobs in jobs_of_runs:
        for job in ran(jobs):
            name = "mutation" if NUMBERED.fullmatch(job["name"]) else job["name"]
            times[name].append(seconds(job["startedAt"], job["completedAt"]))
    return times


def docs_only(jobs: list[dict]) -> bool:
    return any(j["name"] == DOCS_JOB and j.get("conclusion") == "success" for j in jobs)


def tested_tree(jobs: list[dict]) -> bool:
    shards = [j for j in jobs if j["name"].startswith(WINDOWS_SHARD)]
    return bool(shards) and all(j.get("conclusion") == "skipped" for j in shards)


def report(runs: list[dict], jobs: dict[int, list[dict]]) -> list[str]:
    """The lines to print; `jobs` holds the jobs of the passed runs that were read, by run id."""
    lines = [f"{len(runs)} runs, {runs[-1]['createdAt']} to {runs[0]['createdAt']}"] if runs else ["no runs"]
    for event in EVENTS:
        minutes = [seconds(r["createdAt"], r["updatedAt"]) / 60 for r in passed(runs, event)]
        if minutes:
            median, p90, longest = spread(minutes)
            lines.append(f"{event}: {len(minutes)} passed, median {median:.1f} min, p90 {p90:.1f}, longest {longest:.1f}")
    for overlaps, minutes in by_overlap(runs, jobs).items():
        label = f"{overlaps}+" if overlaps == MOST_OVERLAPS else str(overlaps)
        lines.append(f"pull_request with {label} other runs at the same time: {len(minutes)}, median {statistics.median(minutes):.1f} min")
    read = [r for r in runs if r["databaseId"] in jobs]
    for event in EVENTS:
        waits = [w for r in read if r["event"] == event and (w := first_job_wait(r, jobs[r["databaseId"]])) is not None]
        if waits:
            median, p90, longest = spread(waits)
            lines.append(f"{event}: first job starts after median {median:.0f} s, p90 {p90:.0f}, longest {longest:.0f} ({len(waits)} runs)")
    times = job_seconds([jobs[r["databaseId"]] for r in read])
    for name, values in sorted(times.items(), key=lambda item: -statistics.median(item[1])):
        lines.append(f"  {name}: median {statistics.median(values):.0f} s, longest {max(values):.0f} ({len(values)})")
    prs = [r for r in read if r["event"] == "pull_request"]
    pushes = [r for r in read if r["event"] == "push"]
    lines.append(f"docs-only pull requests: {sum(docs_only(jobs[r['databaseId']]) for r in prs)} of {len(prs)} read")
    lines.append(f"pushes of a tested tree: {sum(tested_tree(jobs[r['databaseId']]) for r in pushes)} of {len(pushes)} read")
    every_push = [r for r in runs if r["event"] == "push"]
    lines.append(f"pushes cancelled while they waited: {sum(waited_only(r) for r in every_push)} of {len(every_push)}")
    return lines


def gh(*args: str) -> object:
    proc = subprocess.run(["gh", *args], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args)} failed: {proc.stderr.strip()}")
    return json.loads(proc.stdout)


def main(argv: list[str] | None = None, fetch=gh) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=300, help="how many of the last runs to read")
    parser.add_argument("--jobs", type=int, default=40, help="of the passed runs, how many get their jobs read")
    args = parser.parse_args(argv)
    try:
        runs = fetch("run", "list", "--workflow", "ci", "--limit", str(args.runs), "--json", RUN_FIELDS)
        newest = [r for r in runs if r["event"] in EVENTS and r["conclusion"] == "success"][:args.jobs]
        jobs = {r["databaseId"]: fetch("run", "view", str(r["databaseId"]), "--json", "jobs")["jobs"] for r in newest}
    except (RuntimeError, json.JSONDecodeError, KeyError, TypeError) as error:
        print(f"ci_times: {error}", file=sys.stderr)
        return 1
    print("\n".join(report(runs, jobs)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
