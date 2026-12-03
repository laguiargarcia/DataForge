"""scripts/ci_times.py: the CI times report, from fake `gh` answers (df-n8ac.59)."""
import importlib.util
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "scripts" / "ci_times.py"
spec = importlib.util.spec_from_file_location("ci_times", SRC)
ci_times = importlib.util.module_from_spec(spec)
sys.modules["ci_times"] = ci_times
spec.loader.exec_module(ci_times)


def run(run_id, event, start, end, conclusion="success"):
    return {"databaseId": run_id, "event": event, "conclusion": conclusion,
            "createdAt": f"2026-01-01T10:{start:02d}:00Z", "updatedAt": f"2026-01-01T10:{end:02d}:00Z"}


def job(name, start, end, conclusion="success", minute=0):
    stamps = {} if conclusion == "skipped" else {"startedAt": f"2026-01-01T10:{minute:02d}:{start:02d}Z",
                                                 "completedAt": f"2026-01-01T10:{minute:02d}:{end:02d}Z"}
    return {"name": name, "conclusion": conclusion, **stamps}


def test_spread_is_the_median_the_value_at_nine_tenths_and_the_longest():
    assert ci_times.spread([float(n) for n in range(1, 11)]) == (5.5, 10.0, 10.0)
    assert ci_times.spread([3.0]) == (3.0, 3.0, 3.0)
    assert ci_times.spread([4.0, 2.0]) == (3.0, 4.0, 4.0)


def test_a_run_overlaps_the_runs_in_progress_at_some_point_of_it_and_not_the_ones_that_touch_its_ends():
    alone, first, second, after = run(1, "push", 0, 5), run(2, "pull_request", 10, 20), run(3, "push", 15, 25), run(4, "push", 20, 30)
    runs = [alone, first, second, after]
    assert [ci_times.overlapping(r, runs, {}) for r in runs] == [0, 1, 2, 1]


def test_a_push_that_only_waited_takes_no_runner_and_one_whose_jobs_were_read_counts_from_its_first_job():
    """df-n8ac.77: pushes to main wait for the push before them, and a newer push cancels the waiting one."""
    pr, cancelled, waited = run(1, "pull_request", 10, 20), run(2, "push", 12, 14, "cancelled"), run(3, "push", 12, 40)
    runs = [pr, cancelled, waited, run(4, "pull_request", 13, 15, "cancelled")]
    assert ci_times.overlapping(pr, runs, {}) == 2   # the waiting push from its creation, and the cancelled PR run
    assert ci_times.overlapping(pr, runs, {3: [job("classify", 0, 9, minute=25)]}) == 1   # its first job began after the PR ended
    assert ci_times.overlapping(pr, runs, {3: [job("classify", 0, 9, minute=19)]}) == 2
    assert ci_times.overlapping(pr, runs, {3: [job("sonar", 0, 0, "skipped")]}) == 2   # no job with a start: its creation


def test_pull_requests_are_grouped_by_their_overlaps_and_three_or_more_is_one_group():
    runs = [run(1, "pull_request", 0, 4), run(2, "pull_request", 10, 16)]
    runs += [run(n, "push", 11, 12) for n in (3, 4, 5, 6)]
    runs += [run(7, "pull_request", 40, 50, "failure")]
    assert ci_times.by_overlap(runs, {}) == {0: [4.0], 3: [6.0]}


def test_the_first_job_wait_counts_only_jobs_that_ran_and_passed():
    jobs = [job("classify", 20, 30), job("quality", 5, 9, "failure"), job("sonar", 0, 0, "skipped")]
    assert ci_times.first_job_wait(run(1, "push", 0, 5), jobs) == 20.0
    assert ci_times.first_job_wait(run(1, "push", 0, 5), [job("sonar", 0, 0, "skipped")]) is None


def test_job_times_join_the_numbered_mutation_jobs_and_leave_the_other_names_alone():
    times = ci_times.job_seconds([[job("mutation 1", 0, 10), job("mutation 12", 0, 30), job("mutation-ok", 0, 2)],
                                  [job("tests-shard (1/2)", 0, 40), job("mutation 1", 0, 5, "failure")]])
    assert times == {"mutation": [10.0, 30.0], "mutation-ok": [2.0], "tests-shard (1/2)": [40.0]}


@pytest.mark.parametrize(("jobs", "docs", "tested"), [
    ([job("tests-docs", 0, 9), job("tests-windows-shard (1/3)", 0, 0, "skipped")], True, True),
    ([job("tests-docs", 0, 0, "skipped"), job("tests-windows-shard (1/3)", 0, 9)], False, False),
    ([job("tests-windows-shard (1/3)", 0, 0, "skipped"), job("tests-windows-shard (2/3)", 0, 9)], False, False),
    ([job("quality", 0, 9)], False, False),
])
def test_a_run_is_docs_only_when_tests_docs_ran_and_a_tested_tree_when_every_windows_shard_was_skipped(jobs, docs, tested):
    assert ci_times.docs_only(jobs) is docs
    assert ci_times.tested_tree(jobs) is tested


def test_the_report_says_each_measure_and_reads_only_the_runs_whose_jobs_it_got():
    runs = [run(3, "push", 20, 26), run(2, "pull_request", 10, 14), run(1, "pull_request", 0, 8, "failure")]
    jobs = {3: [job("classify", 10, 20, minute=20), job("tests-windows-shard (1/3)", 0, 0, "skipped")],
            2: [job("classify", 5, 12, minute=10), job("tests-docs", 12, 40, minute=10)]}
    assert ci_times.report(runs, jobs) == [
        "3 runs, 2026-01-01T10:00:00Z to 2026-01-01T10:20:00Z",
        "pull_request: 1 passed, median 4.0 min, p90 4.0, longest 4.0",
        "push: 1 passed, median 6.0 min, p90 6.0, longest 6.0",
        "pull_request with 0 other runs at the same time: 1, median 4.0 min",
        "pull_request: first job starts after median 5 s, p90 5, longest 5 (1 runs)",
        "push: first job starts after median 10 s, p90 10, longest 10 (1 runs)",
        "  tests-docs: median 28 s, longest 28 (1)",
        "  classify: median 8 s, longest 10 (2)",
        "docs-only pull requests: 1 of 1 read",
        "pushes of a tested tree: 1 of 1 read",
        "pushes cancelled while they waited: 0 of 1",
    ]
    assert ci_times.report(runs + [run(4, "push", 21, 22, "cancelled")], jobs)[-1] == "pushes cancelled while they waited: 1 of 2"
    assert ci_times.report([], {}) == ["no runs", "docs-only pull requests: 0 of 0 read", "pushes of a tested tree: 0 of 0 read",
                                       "pushes cancelled while they waited: 0 of 0"]


def test_main_reads_the_last_runs_and_the_jobs_of_the_newest_passed_ones(capsys):
    runs = [run(4, "push", 30, 36), run(3, "workflow_dispatch", 25, 29), run(2, "pull_request", 10, 14), run(1, "push", 0, 5)]
    calls = []

    def fetch(*args):
        calls.append(args)
        return runs if args[:2] == ("run", "list") else {"jobs": [job("classify", 1, 3)]}

    assert ci_times.main(["--runs", "9", "--jobs", "2"], fetch) == 0
    assert calls == [("run", "list", "--workflow", "ci", "--limit", "9", "--json", ci_times.RUN_FIELDS),
                     ("run", "view", "4", "--json", "jobs"), ("run", "view", "2", "--json", "jobs")]
    out = capsys.readouterr().out
    assert out.startswith("4 runs, ")
    assert "  classify: median 2 s, longest 2 (2)" in out


def test_main_fails_with_the_reason_when_gh_fails(capsys):
    def fetch(*args):
        raise RuntimeError("gh run list failed: no network")

    assert ci_times.main([], fetch) == 1
    assert capsys.readouterr().err == "ci_times: gh run list failed: no network\n"
