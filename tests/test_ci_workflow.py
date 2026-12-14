"""Every CI job blocks the merge (df-n8ac.29).

The repo ruleset requires a few fixed check names; any other job only blocks a merge through one of
them. A job outside that reach goes red while auto-merge carries the PR in anyway, which is how
orders and windows-smoke failed unnoticed. A required job that runs `if: always()` passes even when
a job it needs failed, unless its steps read that need's result.
"""
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from dataforge import yamlio


CI = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "ci.yml"

# The ruleset "Main: checks do CI obrigatórios" on GitHub; keep the two in step.
REQUIRED = {"leak-scan", "quality", "tests", "tests-windows", "testloop-tools", "sonar", "mutation-ok"}
# The jobs no required check reaches, and why that is right. Neither may be needed by any job: a job
# that needs one is skipped with it.
NOT_GATING = {
    "report": "comments on the PR; it reports the other jobs and gates nothing",
    "durations": "merges the shards' durations into the caches the next run splits by (df-n8ac.73); a slow "
                 "download once held the last required check, so none waits for it",
    "tested-head-tree": "the PR run's word that it tested its head's tree, read only by a later push to "
                        "main (scripts/ci_tested_tree.py, df-n8ac.65): skipped is its answer, not a failure",
}
# The measured mutation costs (scripts/testloop/costs.py, df-n8ac.39).
COSTS = ".mutation_costs.json"
# The costs a full run split its shards by, saved inside its mutmut cache (df-n8ac.39).
SPLIT = "split-costs.json"


def _jobs() -> dict:
    return _with_workflow_defaults(yamlio.load(CI.read_text(encoding="utf-8")))


def _with_workflow_defaults(workflow: dict) -> dict:
    """The workflow's jobs, each with the workflow's defaults.run.shell where it sets none of its own:
    the checks read a job alone."""
    shell = workflow.get("defaults", {}).get("run", {}).get("shell")
    jobs = workflow["jobs"]
    for job in jobs.values() if shell else ():
        job.setdefault("defaults", {}).setdefault("run", {}).setdefault("shell", shell)
    return jobs


def _needs(job: dict) -> list[str]:
    needs = job.get("needs", [])
    return [needs] if isinstance(needs, str) else needs


def _gating_jobs(jobs: dict) -> set[str]:
    """The jobs reached from the required ones through `needs`."""
    reached, todo = set(), list(REQUIRED)
    while todo:
        name = todo.pop()
        if name not in reached:
            reached.add(name)
            todo.extend(_needs(jobs[name]))
    return reached


def test_the_required_checks_are_jobs():
    assert set(_jobs()) >= REQUIRED


def test_every_job_is_required_or_needed_by_a_required_job():
    jobs = _jobs()
    assert set(jobs) - _gating_jobs(jobs) - set(NOT_GATING) == set()
    assert _needing_not_gating(jobs) == []


def _needing_not_gating(jobs: dict) -> list[str]:
    return [f"{name} needs {need}" for name, job in jobs.items() for need in _needs(job) if need in NOT_GATING]


def _uses(steps: list[dict], action: str) -> list[dict]:
    return [s for s in steps if str(s.get("uses", "")).startswith(action)]


def test_a_pr_or_push_mutates_from_the_full_runs_cache_and_only_a_manual_run_saves_it():
    """df-n8ac.38, df-n8ac.64: a PR or a push restores the full run's verdicts and never saves its
    own; the full run, started by hand, starts empty (its audit of what the others reused) and saves
    under the key they restore from. df-n8ac.39: a
    job's items change from run to run, so the cache is one for every item: each PR job restores it
    whole, and mutation-ok saves what the full run's jobs uploaded, merged into the same directory."""
    jobs = _jobs()
    mutation, ok = jobs["mutation"]["steps"], jobs["mutation-ok"]["steps"]
    restore, = _uses(mutation, "actions/cache/restore")
    assert _uses(mutation, "actions/cache/save") == []
    mutate = next(s for s in mutation if s.get("name") == "Mutate")
    upload = next(s for s in _uses(mutation, "actions/upload-artifact") if "mutmut-cache" in s["with"]["name"])
    download = next(s for s in _uses(ok, "actions/download-artifact") if "mutmut-cache" in s["with"]["pattern"])
    save = next(s for s in _uses(ok, "actions/cache/save") if s["with"]["path"] != COSTS)
    cache = "${{ runner.temp }}/mutmut-cache"
    assert restore["if"] == "github.event_name != 'workflow_dispatch'"
    for step in (upload, download, save):
        assert "needs.mutation-targets.outputs.full == 'true'" in step["if"]
    assert restore["with"]["key"] == save["with"]["key"]
    assert restore["with"]["key"].startswith(restore["with"]["restore-keys"])
    assert restore["with"]["path"] == mutate["env"]["CACHE"] == upload["with"]["path"] == cache
    assert download["with"]["path"] == save["with"]["path"] == cache
    assert download["with"]["merge-multiple"] is True
    assert upload["with"]["name"].startswith(download["with"]["pattern"].removesuffix("*"))
    assert '--cache-dir "$CACHE/$slug"' in mutate["run"]
    assert mutation.index(restore) < mutation.index(mutate) < mutation.index(upload)
    assert ok.index(download) < ok.index(save)


def test_the_matrix_and_mutate_read_the_same_costs_that_only_a_full_run_saves():
    """df-n8ac.39: mutation-targets restores the last full run's costs, packs the jobs from them and
    hands the same file to the mutation jobs, whose shards split by it; mutation-ok saves new ones."""
    jobs = _jobs()
    targets, mutation, ok = (jobs[name]["steps"] for name in ("mutation-targets", "mutation", "mutation-ok"))
    restore = next(s for s in _uses(targets, "actions/cache/restore") if s["with"]["path"] == COSTS)
    save = next(s for s in _uses(ok, "actions/cache/save") if s["with"]["path"] == COSTS)
    assert save["with"]["key"].startswith(restore["with"]["restore-keys"])
    assert restore["with"]["path"] == save["with"]["path"] == COSTS
    assert "needs.mutation-targets.outputs.full == 'true'" in save["if"]
    pick = next(s for s in targets if s.get("id") == "pick")
    assert f"--matrix --costs {COSTS}" in pick["run"]
    upload, = (s for s in targets if str(s.get("uses", "")).startswith("actions/upload-artifact"))
    download, = (s for s in mutation if str(s.get("uses", "")).startswith("actions/download-artifact"))
    assert upload["with"]["name"] == download["with"]["name"]
    assert upload["with"]["path"] == COSTS
    assert f"--costs {COSTS}" in next(s for s in mutation if s.get("name") == "Mutate")["run"]
    build = next(s for s in ok if "costs.py" in str(s.get("run", "")))
    assert f"costs.py > {COSTS}" in build["run"]
    assert ok.index(build) < ok.index(save)


def test_a_pr_and_a_push_pick_against_a_base_and_a_full_run_picks_every_target():
    """df-n8ac.64: affected.py with a base ref picks what changed, without one every target. A PR
    gives its base branch, a push the commit main was at before it. df-n8ac.66: a full run gives
    none: a manual run, and a push that found no verdicts for this environment (the cache key
    changes with uv.lock and .python-version). The job says which it is (`full`), and only a full
    run saves the verdicts and the costs. A PR without a cache stays a PR: its cache would not reach
    the others."""
    targets = _jobs()["mutation-targets"]
    steps = targets["steps"]
    pick = next(s for s in steps if s.get("id") == "pick")
    verdicts = next(s for s in steps if s.get("id") == "verdicts")
    assert verdicts["with"]["path"] == "${{ runner.temp }}/mutmut-cache"
    assert steps.index(verdicts) < steps.index(pick)
    assert targets["outputs"]["full"] == "${{ steps.pick.outputs.full }}"
    assert pick["run"].startswith('echo "full=$FULL" >> "$GITHUB_OUTPUT"\n')
    base_expression, = EXPRESSION.findall(pick["env"]["BASE_REF"])
    full_expression, = EXPRESSION.findall(pick["env"]["FULL"])
    assert "format('origin/{0}', github.base_ref)" in base_expression

    def answers(event, matched):
        names = {"github.event.before": "0123abc", "github.event_name": event,
                 "steps.verdicts.outputs.cache-matched-key": matched}
        base = _Expression(base_expression.replace("format('origin/{0}', github.base_ref)", "'origin/main'"), names, RUNNING)
        return base.value(), _text(_Expression(full_expression, names, RUNNING).value())

    assert answers("pull_request", "mutmut-all-abc-1") == ("origin/main", "false")
    assert answers("pull_request", "") == ("origin/main", "false")
    assert answers("push", "mutmut-all-abc-1") == ("0123abc", "false")
    assert answers("push", "") == ("", "true")
    assert answers("workflow_dispatch", "") == ("", "true")
    assert pick["run"].count('${BASE_REF:+--base-ref "$BASE_REF"}') == 2


def test_runs_of_main_queue_one_running_and_one_pending_and_their_sonar_scans_queue_too():
    """df-n8ac.77: a PR's runs share a group, where a new push cancels the one in progress; the pushes
    to main share the group `ci-main` and never cancel (one runs, one waits, a newer push replaces the
    one that waits); a manual run has a group of its own (df-n8ac.55). The sonar job queues on main
    (df-huj7: SonarCloud refuses an older commit after a newer one), never cancels a scan in
    progress, and skips the scan of a commit that is no longer main's tip."""
    workflow = yamlio.load(CI.read_text(encoding="utf-8"))
    names = {"github.workflow": "ci", "github.ref": "refs/pull/1/merge", "github.run_id": "77"}

    def filled(text, event):
        return EXPRESSION.sub(lambda m: _text(_Expression(m[1], names | {"github.event_name": event}, RUNNING).value()), str(text))

    group, cancel = workflow["concurrency"]["group"], workflow["concurrency"]["cancel-in-progress"]
    assert [filled(group, e) for e in ("pull_request", "push", "workflow_dispatch")] == ["ci-refs/pull/1/merge", "ci-main", "ci-77"]
    assert [filled(cancel, e) for e in ("pull_request", "push", "workflow_dispatch")] == ["true", "false", "false"]
    sonar = workflow["jobs"]["sonar"]
    assert [filled(sonar["concurrency"]["group"], e) for e in ("pull_request", "push")] == ["sonar-refs/pull/1/merge", "sonar-main"]
    assert sonar["concurrency"]["cancel-in-progress"] is False
    assert [name for name, job in workflow["jobs"].items() if "concurrency" in job] == ["sonar"]
    tip = next(s for s in sonar["steps"] if s.get("id") == "tip")
    scan = next(s for s in sonar["steps"] if s.get("name") == "SonarQube Cloud scan")
    assert tip["if"] == "github.event_name == 'push'"
    assert 'git ls-remote origin "$GITHUB_REF"' in tip["run"]
    assert 'if [ "$tip" != "$GITHUB_SHA" ]; then echo "stale=true" >> "$GITHUB_OUTPUT"; fi' in tip["run"]
    assert sonar["steps"].index(tip) < sonar["steps"].index(scan)
    context = {"github.event_name": "push", "env.SONAR_TOKEN": "set"}
    assert _why_skipped(scan["if"], context | {"steps.tip.outputs.stale": ""}, RUNNING) is None
    assert _why_skipped(scan["if"], context | {"steps.tip.outputs.stale": "true"}, RUNNING) == "is skipped"


def test_sonar_merges_the_coverage_itself_and_runs_after_the_test_jobs_whatever_they_did():
    """df-n8ac.52.4: no job `coverage`; sonar needs every job that uploads a coverage part (df-0gtj.2:
    a new one cannot be left out of the merge) and classify, and runs after them failed or not (their failure fails `tests`). The combine step has no
    `if:`: it fails the required sonar even when the scan is skipped (no token, stale tip), so a broken
    merge never reads as green. With no part at all it only says so, and the scan goes on."""
    jobs = _jobs()
    sonar = jobs["sonar"]
    assert "coverage" not in jobs
    writers = {name for name, job in jobs.items() for step in _uses(job.get("steps", []), "actions/upload-artifact")
               if str(step["with"]["name"]).startswith("coverage-part-")}
    assert {"tests-shard", "testloop-tools"} <= writers
    assert sorted(_needs(sonar)) == sorted(writers | {"classify"})
    for failed in (None, *_needs(sonar)):
        names, status = _scenario(jobs, sonar, failed, "pull_request")
        assert _why_skipped(sonar["if"], names, status) is None, failed
    docs_names, docs_status = _scenario(jobs, sonar, None, "pull_request")
    docs_names["needs.classify.outputs.docs_only"] = "true"
    assert _why_skipped(sonar["if"], docs_names, docs_status) == "is skipped"
    steps = sonar["steps"]
    download = next(s for s in _uses(steps, "actions/download-artifact"))
    combine = next(s for s in steps if s.get("name") == "Coverage report (every part merged)")
    scan = next(s for s in steps if s.get("name") == "SonarQube Cloud scan")
    assert download["with"] == {"pattern": "coverage-part-*", "path": "coverage-parts", "merge-multiple": True}
    assert "if" not in combine
    assert "continue-on-error" not in combine
    assert steps.index(download) < steps.index(combine) < steps.index(scan)
    assert "coverage combine coverage-parts" in combine["run"]
    assert "coverage xml -o coverage.xml" in combine["run"]
    assert 'else\n  echo "no coverage data"' in combine["run"]


def test_the_durations_are_merged_and_saved_by_a_job_no_required_check_waits_for():
    """df-n8ac.73: the download of the shards' durations once took 181 s inside `tests-windows` and held
    the last required check. The job `durations` does it, in no job's needs; the gates are their gate
    step alone, and the caches are saved under the prefixes the shards restore."""
    jobs = _jobs()
    for gate in GATES:
        assert [s.get("name") for s in jobs[gate]["steps"]] == [GATE_STEP], gate
    job = jobs["durations"]
    assert "durations" not in {n for j in jobs.values() for n in _needs(j)}
    assert "durations" not in _gating_jobs(jobs)
    assert sorted(_needs(job)) == ["classify", "tests-shard", "tests-windows-shard"]
    assert isinstance(job["timeout-minutes"], int)
    assert job["if"] == "!cancelled() && needs.classify.outputs.docs_only != 'true' && (needs.classify.result != 'success' || needs.classify.outputs.motor != 'false')"
    steps = job["steps"]
    assert not _uses(steps, "astral-sh/setup-uv")
    checkout, = _uses(steps, "actions/checkout")
    assert checkout["with"]["sparse-checkout"] == "scripts/ci_durations.py"
    downloads = _uses(steps, "actions/download-artifact")
    assert [d["with"] for d in downloads] == [{"pattern": "durations-linux-*", "path": "durations"},
                                              {"pattern": "durations-windows-*", "path": "durations"}]
    assert all(d["continue-on-error"] is True for d in downloads)
    saves = _uses(steps, "actions/cache/save")
    assert [s["with"] for s in saves] == [
        {"path": ".test_durations", "key": "test-durations-linux-${{ github.run_id }}"},
        {"path": ".test_durations", "key": "test-durations-windows-${{ github.run_id }}", "enableCrossOsArchive": True}]
    for system, shards, save in (("linux", "tests-shard", saves[0]), ("windows", "tests-windows-shard", saves[1])):
        merge = next(s for s in steps if s.get("id") == system)
        assert merge["run"].strip() == (f"if python3 scripts/ci_durations.py 'durations-{system}-*'; "
                                        'then echo "merged=true" >> "$GITHUB_OUTPUT"; fi')
        assert save["if"] == f"steps.{system}.outputs.merged == 'true'"
        assert steps.index(merge) < steps.index(save)
        restore, = _uses(jobs[shards]["steps"], "actions/cache/restore")
        assert restore["with"]["path"] == save["with"]["path"]
        assert restore["with"]["key"] == save["with"]["key"]
        assert restore["with"]["restore-keys"] == save["with"]["key"].removesuffix("${{ github.run_id }}")


def test_a_pr_splits_by_the_costs_that_built_the_cache_it_reuses():
    """df-n8ac.39: a push saves, inside the mutmut cache, the costs file it split the shards by; a PR
    restores that cache in mutation-targets and packs, splits and hands the jobs that same file. Split by
    newer costs, a function would change shard and lose its cached verdicts (df-n8ac.38)."""
    jobs = _jobs()
    targets, mutation, ok = (jobs[name]["steps"] for name in ("mutation-targets", "mutation", "mutation-ok"))
    cache = "${{ runner.temp }}/mutmut-cache"
    verdicts = next(s for s in _uses(targets, "actions/cache/restore") if s["with"]["path"] == cache)
    job_restore, = _uses(mutation, "actions/cache/restore")
    save = next(s for s in _uses(ok, "actions/cache/save") if s["with"]["path"] == cache)
    assert verdicts["if"] == "github.event_name != 'workflow_dispatch'"
    assert verdicts["with"] == job_restore["with"]
    assert verdicts["with"]["key"] == save["with"]["key"]
    pick = next(s for s in targets if s.get("id") == "pick")
    assert targets.index(verdicts) < targets.index(pick)
    assert f'split="$RUNNER_TEMP/mutmut-cache/{SPLIT}"' in pick["run"]
    assert f'cp -f "$split" {COSTS}' in pick["run"]
    assert pick["run"].index("cp -f") < pick["run"].index("--matrix")
    split = next(s for s in _uses(ok, "actions/download-artifact") if s["with"].get("name") == "mutation-costs")
    keep = next(s for s in ok if f"$RUNNER_TEMP/mutmut-cache/{SPLIT}" in str(s.get("run", "")))
    assert f'"$RUNNER_TEMP/split/{COSTS}"' in keep["run"]
    assert split["with"]["path"] == "${{ runner.temp }}/split"
    assert ok.index(split) < ok.index(keep) < ok.index(save)
    assert keep["if"] == split["if"] == save["if"]


# --- The steps that gate are run, not read (df-g2ot.1, df-qn1u) ------------------------------------
# A text search finds a line that was deleted, not a `|| exit 1` turned into `|| echo`, or a pipe to
# tee that no longer fails because the shell lost pipefail. So each gating step's script runs here, in
# bash, the way GitHub runs it, and must exit non-zero when what it gates failed. A step also stops
# gating when it is skipped (its `if:` or its job's) or allowed to fail (continue-on-error): GitHub
# counts both as passed, so the `if:`s are evaluated and continue-on-error is refused.

needs_bash = pytest.mark.skipif(
    sys.platform == "win32" or shutil.which("bash") is None, reason="runs the steps' scripts with bash"
)
EXPRESSION = re.compile(r"\$\{\{(.*?)\}\}")
NEED_RESULT = re.compile(r"needs\.([\w-]+)\.result")
EXIT = re.compile(r"\bexit\b")
# The tools a gating step runs; each is replaced by a stub. jq lists a target. Any other counts its
# calls in $STUB_CALLS, and the call number $STUB_FAIL fails alone (df-qn1u.1; failing them all, an
# earlier command stopped the script under -e before the pipe that had lost pipefail): it exits 1,
# except git, which reports a changed file (dist differs).
STUBBED = ("uv", "npm", "npx", "pytest", "python", "python3", "jq", "git")
STUB = """#!/bin/bash
tool="${0##*/}"
if [ "$tool" = jq ]; then echo target; exit 0; fi
echo "$tool" >> "$STUB_CALLS"
[ "$(wc -l < "$STUB_CALLS")" -eq "$STUB_FAIL" ] || exit 0
if [ "$tool" = git ]; then echo " M dist/index.html"; else exit 1; fi
"""
# The actions that are a gate themselves: the step fails the job when the scan finds something.
GATING_ACTIONS = ("gitleaks/gitleaks-action", "SonarSource/sonarqube-scan-action")
# The secrets a gating step's `if:` may read, taken as set, and why a run without them may skip it.
SECRETS_SET = {
    "SONAR_TOKEN": "a fork's PR gets no secrets, so the scan cannot run there; a PR of this repo has it",
}
# The step outputs a gating step's `if:` may read, taken as unset, and why a run that sets them may skip it.
OUTPUTS_UNSET = {
    "steps.tip.outputs.stale": "main moved on while this run tested: the newer commit's scan holds its changes (df-n8ac.55)",
}
# defaults.run.shell of the GitHub Actions docs, with the script path in place of {0}.
SHELLS = {
    "default": ["bash", "-e"],
    "bash": ["bash", "--noprofile", "--norc", "-eo", "pipefail"],
}
# The needs whose result may be `skipped`, per job; anywhere else skipped means nothing ran.
# mutation-ok's mutation is skipped when no target was picked. PICK gates a failed pick; a mutation
# job skipped while targets were picked is held only by the gate, which refuses a target with no mutate
# result (scripts/testloop/gate_cmd.py, _load). tests-docs runs only on a docs-only PR, where the two
# gates that need it require it themselves (_docs_checks).
SKIPPED_OK = {"mutation-ok": {"mutation"}, "tests": {"tests-docs", "tests-ninho"}, "tests-windows": {"tests-docs", "tests-ninho"}}
# The only continue-on-error a gating job may have, (job, artifact downloaded): why it is safe.
CONTINUE_OK = {
    ("sonar", "coverage-part-*"): "a part that died early leaves none; its own job fails tests",
    ("mutation-ok", "testloop-results-*"): "the gate exits 2 on a missing shard",
    ("mutation-ok", "mutmut-cache-*"): "only the cache for the next PRs",
}
# The `if:` a step reading needs.X.result may have: it must run whatever those needs did.
NEEDS_STEP_IFS = (None, "always()")
# The status functions of an `if:`: a step whose earlier steps passed, and a job whose need failed.
RUNNING = {"always": True, "cancelled": False, "success": True, "failure": False}
# A step after a failed one, and any step of a cancelled run.
STEP_FAILED = {"always": True, "cancelled": False, "success": False, "failure": True}
CANCELLED = {"always": True, "cancelled": True, "success": False, "failure": False}
NEED_FAILED = {"always": True, "cancelled": False, "success": False, "failure": True}
EVENTS = ("pull_request", "push")
TOKEN = re.compile(r"\s*(?:'((?:[^']|'')*)'|(&&|\|\||==|!=|!|\(|\))|([A-Za-z_][\w.-]*))")
STATUS = re.compile(r"\b(?:always|cancelled|success|failure)\(\)")


def _tokens(expr: str) -> list[tuple[str, str]]:
    tokens, at, expr = [], 0, expr.strip()
    while at < len(expr):
        match = TOKEN.match(expr, at)
        if not match:
            raise ValueError(f"cannot read {expr!r} at {at}")
        string, op, name = match.groups()
        tokens.append(("str", string.replace("''", "'")) if string is not None else ("op", op) if op else ("name", name))
        at = match.end()
    return tokens


class _Expression:
    """A GitHub Actions expression, in the subset ci.yml uses: strings, names looked up in `names`
    (a name it does not hold is a ValueError: the test would only guess its value), ==, != (of two
    values of one type: GitHub coerces mixed ones to numbers), !, &&, || (which return an operand, as
    GitHub's do), parentheses and the status functions in `status`."""

    def __init__(self, expr: str, names: dict, status: dict):
        self.expr, self.tokens, self.names, self.status = expr, _tokens(expr), names, status

    def value(self):
        value = self.either()
        if self.tokens:
            raise ValueError(f"{self.expr!r}: left {self.tokens}")
        return value

    def peek(self):
        return self.tokens[0] if self.tokens else None

    def either(self):
        value = self.both()
        while self.peek() == ("op", "||"):
            self.tokens.pop(0)
            right = self.both()
            value = value or right
        return value

    def both(self):
        value = self.compare()
        while self.peek() == ("op", "&&"):
            self.tokens.pop(0)
            right = self.compare()
            value = value and right
        return value

    def compare(self):
        left = self.unary()
        if self.peek() not in (("op", "=="), ("op", "!=")):
            return left
        negate = self.tokens.pop(0)[1] == "!="
        right = self.unary()
        if type(left) is not type(right):
            raise ValueError(f"{self.expr!r} compares {left!r} with {right!r}, which GitHub coerces to numbers")
        if isinstance(left, str):
            left, right = left.lower(), right.lower()
        return (left == right) != negate

    def unary(self):
        if self.peek() == ("op", "!"):
            self.tokens.pop(0)
            return not self.unary()
        return self.atom()

    def atom(self):
        if not self.tokens:
            raise ValueError(f"{self.expr!r} ends early")
        kind, value = self.tokens.pop(0)
        if kind == "str":
            return value
        if value == "(":
            inner = self.either()
            self.expect(")")
            return inner
        if self.peek() == ("op", "("):
            self.expect("(")
            self.expect(")")
            return self.status[value]
        if kind != "name":
            raise ValueError(f"{self.expr!r}: unexpected {value!r}")
        literals = {"true": True, "false": False, "null": None}
        if value not in literals and value not in self.names:
            raise ValueError(f"{self.expr!r}: the test gives no value for {value}")
        return literals[value] if value in literals else self.names[value]

    def expect(self, op: str):
        if (self.tokens or [None])[0] != ("op", op):
            raise ValueError(f"{self.expr!r}: expected {op!r}")
        self.tokens.pop(0)


def _condition(expr, names: dict, status: dict) -> bool:
    """Whether an `if:` runs: absent is success(), and one without a status function is ANDed with it."""
    if isinstance(expr, bool):
        return status["success"] and expr
    expr = "success()" if expr is None else str(expr).strip()
    if expr.startswith("${{") and expr.endswith("}}"):
        expr = expr[3:-2]
    if not STATUS.search(expr):
        expr = f"success() && ({expr})"
    return bool(_Expression(expr, names, status).value())


def _why_skipped(expr, names: dict, status: dict) -> str | None:
    """None when the `if:` runs; else why: it is skipped, or the test cannot evaluate it."""
    try:
        return None if _condition(expr, names, status) else "is skipped"
    except ValueError as error:
        return f"has an if: the test cannot evaluate ({error})"


def _text(value) -> str:
    """An expression's value as GitHub writes it into an env variable."""
    if isinstance(value, bool):
        return "true" if value else "false"
    return "" if value is None else str(value)


def _shell(job: dict, step: dict) -> list[str] | None:
    """How the step's script runs, None when not in bash. With no shell set, the runner decides: a
    runs-on written as an expression is any of its matrix's values, or unknown without one."""
    shell = step.get("shell") or job.get("defaults", {}).get("run", {}).get("shell")
    if shell is not None:
        return SHELLS.get(shell)
    runner = str(job.get("runs-on"))
    if EXPRESSION.search(runner):
        runner = str(job.get("strategy", {}).get("matrix") or "windows")
    return None if "windows" in runner.lower() else SHELLS["default"]


def _blocking_steps(jobs: dict):
    """(job name, job, step, kind) of each step of a gating job that fails the job when what it gates
    failed: "needs" reads a need's result; "command" pipes a command into tee or exits on its own;
    "action" uses an action that is the gate (GATING_ACTIONS)."""
    for name in sorted(_gating_jobs(jobs)):
        job = jobs[name]
        for step in job.get("steps", []):
            run = str(step.get("run", ""))
            if NEED_RESULT.search(str(step.get("env", "")) + run):
                yield name, job, step, "needs"
            elif "| tee" in run or EXIT.search(run):
                yield name, job, step, "command"
            elif str(step.get("uses", "")).startswith(GATING_ACTIONS):
                yield name, job, step, "action"


def _label(name: str, step: dict) -> str:
    return f"{name} / {step.get('name') or step.get('uses')}"


def _run_step(job: dict, step: dict, needs: dict[str, str], fail_call: int = 0,
              values: dict[str, str] | None = None) -> tuple[int, int]:
    """Run the step's script with each ${{ needs.X.result }} replaced from `needs`, any other
    expression from `values` and else by "x"; the commands it runs are the stubs, and the one called
    `fail_call`-th fails (0: none). Returns the exit code and how many stub calls were made."""
    def result(match):
        expr = match[1].strip()
        if NEED_RESULT.fullmatch(expr):
            return needs.get(expr.removeprefix("needs.").removesuffix(".result"), "x")
        return (values or {}).get(expr, "x")

    def fill(text):
        return EXPRESSION.sub(result, text)

    with tempfile.TemporaryDirectory() as tmp:
        workdir = Path(tmp)
        stubs, venv = workdir / "stubs", workdir / ".venv" / "bin"
        for path in [stubs / tool for tool in STUBBED] + [venv / "python"]:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(STUB, encoding="utf-8")
            path.chmod(stat.S_IRWXU)
        script = workdir / "step.sh"
        script.write_text(fill(step["run"]), encoding="utf-8")
        env = {k: fill(str(v)) for k, v in step.get("env", {}).items()}
        calls = workdir / "stub-calls"
        calls.touch()
        env |= {"PATH": f"{stubs}:/usr/bin:/bin", "HOME": tmp, "STUB_CALLS": str(calls), "STUB_FAIL": str(fail_call),
                "GITHUB_STEP_SUMMARY": str(workdir / "summary"), "RUNNER_TEMP": tmp, "GITHUB_WORKSPACE": tmp}
        shell = _shell(job, step)
        assert shell is not None, f"{step.get('name')}: no bash shell"
        code = subprocess.run([*shell, str(script)], cwd=workdir, env=env, capture_output=True, check=False).returncode
        return code, len(calls.read_text(encoding="utf-8").splitlines())


def _needs_checks(jobs: dict) -> list[str]:
    """Problems of the steps reading `needs.<n>.result`: all success must pass; each need failed,
    cancelled or skipped, one at a time, must fail, except skipped where SKIPPED_OK accepts it."""
    problems = []
    for name, job, step, kind in _blocking_steps(jobs):
        if kind != "needs":
            continue
        used = sorted(set(NEED_RESULT.findall(str(step.get("env", "")) + str(step.get("run", "")))))
        ok = dict.fromkeys(used, "success")
        if _run_step(job, step, ok)[0] != 0:
            problems.append(f"{_label(name, step)} fails when every need succeeded")
        for need in used:
            for result in ("failure", "cancelled", "skipped"):
                passes = _run_step(job, step, ok | {need: result})[0] == 0
                if passes != (result == "skipped" and need in SKIPPED_OK.get(name, set())):
                    problems.append(f"{_label(name, step)} {'passes' if passes else 'fails'} when {need} is {result}")
    return problems


def _command_checks(jobs: dict) -> list[str]:
    """Problems of the steps that pipe a command into tee or exit on their own: they pass when their
    commands succeed and fail when any one of them fails alone."""
    problems = []
    for name, job, step, kind in _blocking_steps(jobs):
        if kind != "command":
            continue
        if _shell(job, step) is None:
            problems.append(f"{_label(name, step)} runs without bash")
            continue
        code, calls = _run_step(job, step, {})
        if code != 0:
            problems.append(f"{_label(name, step)} fails when its commands succeed")
        elif calls == 0:
            problems.append(f"{_label(name, step)} runs no command the test can fail")
        problems += [f"{_label(name, step)} passes when its command {call} of {calls} fails"
                     for call in range(1, calls + 1) if code == 0 and _run_step(job, step, {}, call)[0] == 0]
    return problems


def _continue_checks(jobs: dict) -> list[str]:
    """A gating job, or a step of one, that continues on error passes when it failed."""
    problems = []
    for name in sorted(_gating_jobs(jobs)):
        if jobs[name].get("continue-on-error", False) is not False:
            problems.append(f"{name} continues on error")
        for step in jobs[name].get("steps", []):
            downloaded = step.get("with", {}).get("pattern") or step.get("with", {}).get("name")
            allowed = str(step.get("uses", "")).startswith("actions/download-artifact") and (name, downloaded) in CONTINUE_OK
            if step.get("continue-on-error", False) is not False and not allowed:
                problems.append(f"{_label(name, step)} continues on error")
    return problems


def _needs_if_checks(jobs: dict) -> list[str]:
    """A step reading needs.X.result that a condition can skip lets those needs fail unread."""
    return [f"{_label(name, step)} runs only if {step['if']!r}" for name, _, step, kind in _blocking_steps(jobs)
            if kind == "needs" and step.get("if") not in NEEDS_STEP_IFS]


def _job_env(job: dict, names: dict) -> dict[str, str]:
    """The job's env as its steps' `if:` reads it (env.X), each expression evaluated from `names`; a
    value the test cannot evaluate is left out, so an `if:` reading it cannot be evaluated either."""
    def fill(match):
        return _text(_Expression(match[1], names, RUNNING).value())

    env = {}
    for key, value in job.get("env", {}).items():
        try:
            env[f"env.{key}"] = EXPRESSION.sub(fill, str(value))
        except ValueError:
            continue
    return env


def _work_checks(jobs: dict) -> list[str]:
    """Each gating step runs when its needs succeeded with something to do (each output a target), on
    a PR and on a push: its `if:` evaluated with its job's env (mutation-ok's GATE) and the secrets of
    SECRETS_SET."""
    problems = []
    for name, job, step, _ in _blocking_steps(jobs):
        names = {f"needs.{n}.result": "success" for n in _needs(job)}
        names |= {f"needs.{n}.outputs.{o}": '["target"]' for n in _needs(job) for o in jobs[n].get("outputs", {})}
        for event in EVENTS:
            context = names | {"github.event_name": event} | {f"secrets.{secret}": "set" for secret in SECRETS_SET}
            context |= dict.fromkeys(OUTPUTS_UNSET, "")
            context |= _job_env(job, context)
            if why := _why_skipped(step.get("if"), context, RUNNING):
                problems.append(f"{_label(name, step)} {why} on a {event} with work to gate")
    return problems


def _job_if_checks(jobs: dict) -> list[str]:
    """A required job runs when everything passed and when any one need failed: GitHub counts a
    skipped required job as a success (so one with needs keeps always() or !cancelled()), except the
    one that no push runs."""
    problems = []
    for name in sorted(REQUIRED):
        job = jobs[name]
        for failed in [None, *_needs(job)]:
            for event in EVENTS:
                if event == "push" and name in TESTED_REQUIRED_SKIPPED:
                    continue  # skipped on every push by design (df-n8ac.77), see _tested_checks
                if why := _why_skipped(job.get("if"), *_scenario(jobs, job, failed, event)):
                    problems.append(f"{name} {why} on a {event} when {failed or 'nothing'} failed")
    return problems


def _scenario(jobs: dict, job: dict, failed: str | None, event: str) -> tuple[dict, dict]:
    """The names and status functions of a job's `if:` on `event` when its need `failed` failed (None:
    every need succeeded), on a run that is not docs-only. A failed job's outputs are empty."""
    names = {f"needs.{n}.result": "failure" if n == failed else "success" for n in _needs(job)}
    names |= {f"needs.{n}.outputs.{o}": "" if n == failed else NOT_DOCS_OUTPUTS.get(o, '["target"]')
              for n in _needs(job) for o in jobs[n].get("outputs", {})}
    return names | {"github.event_name": event}, RUNNING if failed is None else NEED_FAILED


def _unread_needs_checks(jobs: dict) -> list[str]:
    """A required job that runs when a need failed passes unless it reads that need's result. A need
    may go unread only when its failure still blocks the merge: it is required itself, or another
    required job reads its result (sonar needs tests-shard, which tests gates)."""
    gated = {n for r in REQUIRED for n in _needs(jobs[r]) if f"needs.{n}.result" in str(jobs[r].get("steps", []))}
    problems = []
    for name in sorted(REQUIRED):
        job = jobs[name]
        for need in _needs(job):
            if need in REQUIRED | gated or f"needs.{need}.result" in str(job.get("steps", [])):
                continue
            if any(_why_skipped(job.get("if"), *_scenario(jobs, job, need, event)) is None for event in EVENTS):
                problems.append(f"{name} passes even when {need} failed")
    return problems


# --- A pull request that touches only docs (df-n8ac.53) ---------------------------------------------
# classify says whether it is one; then the jobs that only test code are skipped and tests-docs runs
# instead. A skipped job counts as green for a required check, also when it is skipped because a need
# failed, so the whole run is simulated: each job's `if:` evaluated from its needs' results and
# outputs, every job that runs passing, and the two gates' steps run on the results.
CLASSIFY = "classify"
DOCS_TESTS = "tests-docs"
GATES = ("tests", "tests-windows")
GATE_STEP = "Every part passed"
# The outputs of a run that is not docs-only, and of a docs-only PR (affected.py picks no mutation
# target there); any other output is a target.
NOT_DOCS_OUTPUTS = {"docs_only": "false", "head_tree": "false", "tested_tree": "false", "testloop": "true", "getfinance": "true", "gui": "true", "smoke": "true", "android": "true", "motor": "true"}
DOCS_OUTPUTS = {"docs_only": "true", "head_tree": "false", "tested_tree": "false", "testloop": "true", "getfinance": "false", "gui": "false", "smoke": "false", "android": "false", "motor": "false", "targets": "[]", "matrix": "[]"}
# The job that runs the product's tests alone, only on a PR whose classify passed and said motor=false
# (df-8x0m.23.14.7): every other run skips it, as it skips tests-docs.
PRODUCT_TESTS = "tests-ninho"
# The jobs a docs-only PR skips; it runs every other one.
DOCS_SKIPPED = {"tests-shard", "tests-gui", "tests-getfinance", "telas-ninho", "e2e-telas", "apk-ninho", "sonar", "orders", "orders-getfinance",
                "tests-windows-shard", "tests-getfinance-windows", "windows-smoke", "testloop-tools", "mutation", "durations",
                PRODUCT_TESTS}
# classify's whole commands: the event's values come in through env: only, each quoted.
CLASSIFY_RUN = ('python3 scripts/ci_classify.py --event "$EVENT" ${BASE_REF:+--base-ref "$BASE_REF"}'
                ' --base-branch "$BASE_BRANCH" --default-branch "$DEFAULT_BRANCH" >> "$GITHUB_OUTPUT"')
TREE_RUN = 'python3 scripts/ci_tested_tree.py --event "$EVENT" --repo "$REPO" >> "$GITHUB_OUTPUT"'
TREE_ENV = {"EVENT": "${{ github.event_name }}", "REPO": "${{ github.repository }}", "GH_TOKEN": "${{ github.token }}"}
# The tests tests-docs runs: those that read the repo's own docs, model and ci.yml.
DOCS_TEST_FILES = ("tests/test_arquitetura_*.py", "tests/test_beads_check.py", "tests/test_ci_workflow.py",
                   "tests/test_ci_classify.py")


def _simulate(jobs: dict, event: str, classify: str, outputs: dict[str, str], stale: bool = False) -> dict[str, str]:
    """Each job's result on `event` when classify ends `classify` and the jobs that pass give
    `outputs`: "skipped" when its `if:` is false, else "success" (classify's own result as given)."""
    results: dict[str, str] = {}
    while len(results) < len(jobs):
        for name, job in jobs.items():
            needs = _needs(job)
            if name in results or any(n not in results for n in needs):
                continue
            if name == CLASSIFY:
                results[name] = classify
                continue
            got = [results[n] for n in needs]
            status = {"always": True, "cancelled": False, "success": all(r == "success" for r in got),
                      "failure": "failure" in got}
            names = {f"needs.{n}.result": results[n] for n in needs} | {"github.event_name": event}
            names |= _outputs(jobs, needs, results, outputs, stale)
            results[name] = "success" if _condition(job.get("if"), names, status) else "skipped"
    return results


def _outputs(jobs: dict, needs: list[str], results: dict[str, str], outputs: dict[str, str],
             stale: bool = False) -> dict[str, str]:
    """needs.<n>.outputs.<o> of each need: empty when it did not pass, as GitHub gives it, unless
    `stale`: then they are kept, as when a job fails after its steps wrote them."""
    return {f"needs.{n}.outputs.{o}": outputs.get(o, '["target"]') if stale or results[n] == "success" else ""
            for n in needs for o in jobs[n].get("outputs", {})}


def _gate_passes(jobs: dict, gate: str, results: dict[str, str], outputs: dict[str, str], event: str) -> bool:
    job = jobs[gate]
    values = _outputs(jobs, _needs(job), results, outputs) | {"github.event_name": event}
    return _run_step(job, _step(jobs, gate, GATE_STEP), {n: results[n] for n in _needs(job)}, values=values)[0] == 0


def _docs_checks(jobs: dict) -> list[str]:
    """A docs-only PR skips exactly DOCS_SKIPPED and its required checks end green or skipped; a code
    PR and a manual run skip only tests-docs (and report off a PR), as before df-n8ac.53, and a push also
    skips PUSH_SKIPPED (df-n8ac.77); a
    PR whose classify failed runs every job too, and leaves no required check skipped. Each gate passes
    a docs-only PR only while classify passed and said so, and every part it does not skip passed."""
    problems = []
    runs = [
        ("a docs-only PR", "pull_request", "success", DOCS_OUTPUTS, DOCS_SKIPPED | {MARKER}, True),
        ("a code PR", "pull_request", "success", NOT_DOCS_OUTPUTS, {DOCS_TESTS, MARKER, PRODUCT_TESTS}, True),
        ("a push", "push", "success", NOT_DOCS_OUTPUTS, PUSH_SKIPPED | {DOCS_TESTS, "report", MARKER, PRODUCT_TESTS}, True),
        ("a manual run", "workflow_dispatch", "success", NOT_DOCS_OUTPUTS, {DOCS_TESTS, "report", MARKER, PRODUCT_TESTS}, True),
        ("a PR whose classify failed", "pull_request", "failure", NOT_DOCS_OUTPUTS, {DOCS_TESTS, MARKER, PRODUCT_TESTS}, False),
    ]
    for label, event, classify, outputs, expected, gates_pass in runs:
        results = _simulate(jobs, event, classify, outputs)
        skipped = {name for name, result in results.items() if result == "skipped"}
        if skipped != expected:
            problems.append(f"{label} skips {sorted(skipped - expected)} and runs {sorted(expected - skipped)}")
        allowed = TESTED_REQUIRED_SKIPPED if event == "push" else set()
        if outputs is not DOCS_OUTPUTS and REQUIRED & skipped - allowed:
            problems.append(f"{label} leaves required checks skipped: {sorted(REQUIRED & skipped - allowed)}")
        problems += [f"{gate} {'fails' if gates_pass else 'passes'} on {label}" for gate in GATES
                     if _gate_passes(jobs, gate, results, outputs, event) != gates_pass]
    docs = _simulate(jobs, "pull_request", "success", DOCS_OUTPUTS)
    for gate in GATES:
        for docs_only in ("false", ""):
            if _gate_passes(jobs, gate, docs, DOCS_OUTPUTS | {"docs_only": docs_only}, "pull_request"):
                problems.append(f"{gate} accepts skipped parts when classify said {docs_only!r}")
        for need in (n for n in _needs(jobs[gate]) if docs[n] == "success"):
            for result in ("failure", "cancelled", "skipped"):
                if _gate_passes(jobs, gate, docs | {need: result}, DOCS_OUTPUTS, "pull_request"):
                    problems.append(f"{gate} passes a docs-only PR when {need} is {result}")
    return problems


# --- A push to main of a tree a green PR run already tested (df-n8ac.65) ----------------------------
# classify says whether it is one; then the jobs that only repeat that run are skipped, and the Linux
# chain, sonar and the affected mutation run again. Simulated like a docs-only PR.
TESTED_OUTPUTS = {"docs_only": "false", "head_tree": "false", "tested_tree": "true", "testloop": "true", "getfinance": "true", "gui": "true", "smoke": "true", "android": "true", "motor": "true"}
# A PR run whose tested merge has its head's tree.
HEAD_TREE_OUTPUTS = NOT_DOCS_OUTPUTS | {"head_tree": "true"}
MARKER = "tested-head-tree"
# The jobs a push of a tested tree skips besides those every push skips.
TESTED_SKIPPED = {"tests-windows-shard", "tests-getfinance-windows", "windows-smoke", "telas-ninho", "e2e-telas", "apk-ninho"}
# The jobs every push skips, tested tree or not (df-n8ac.77): the PR run before the merge did them.
PUSH_SKIPPED = {"orders", "orders-getfinance", "testloop-tools"}
# Of those, the required checks: skipped counts as green, and the PR run they repeat passed them.
TESTED_REQUIRED_SKIPPED = {"testloop-tools"}
# The same push, of a tree no PR run tested: only the jobs of PUSH_SKIPPED are skipped.
UNTESTED_PUSH_OUTPUTS = NOT_DOCS_OUTPUTS


def _tested_checks(jobs: dict) -> list[str]:
    """A push of a tested tree skips exactly TESTED_SKIPPED (and what every push skips) and both gates
    pass; a push of an untested tree skips exactly PUSH_SKIPPED (and what every push skips) and both
    gates pass, but refuse a skipped part the tested tree may skip (df-n8ac.77); a push whose classify failed runs every job and fails them. A PR run of its head's tree runs
    every job and tested-head-tree too, which a failed classify skips. Each gate passes a tested tree
    only while classify passed and said so, and every part it does not skip passed."""
    problems = []
    every_push = {DOCS_TESTS, "report", MARKER, PRODUCT_TESTS} | PUSH_SKIPPED
    runs = [
        ("a push of a tested tree", "push", "success", TESTED_OUTPUTS, TESTED_SKIPPED | every_push, True),
        ("a push of an untested tree", "push", "success", UNTESTED_PUSH_OUTPUTS, every_push, True),
        ("a push whose classify failed", "push", "failure", TESTED_OUTPUTS, every_push, False),
        ("a push whose classify was cancelled", "push", "cancelled", TESTED_OUTPUTS, every_push, False),
        ("a PR run of its head's tree", "pull_request", "success", HEAD_TREE_OUTPUTS, {DOCS_TESTS, PRODUCT_TESTS}, True),
        ("a manual run", "workflow_dispatch", "success", NOT_DOCS_OUTPUTS, {DOCS_TESTS, "report", MARKER, PRODUCT_TESTS}, True),
        ("a PR run of its head's tree whose classify failed", "pull_request", "failure", HEAD_TREE_OUTPUTS,
         {DOCS_TESTS, MARKER, PRODUCT_TESTS}, False),
    ]
    for label, event, classify, outputs, expected, gates_pass in runs:
        results = _simulate(jobs, event, classify, outputs)
        skipped = {name for name, result in results.items() if result == "skipped"}
        if skipped != expected:
            problems.append(f"{label} skips {sorted(skipped - expected)} and runs {sorted(expected - skipped)}")
        allowed = TESTED_REQUIRED_SKIPPED if gates_pass or event == "push" else set()
        if REQUIRED & skipped - allowed:
            problems.append(f"{label} leaves required checks skipped: {sorted(REQUIRED & skipped - allowed)}")
        problems += [f"{gate} {'fails' if gates_pass else 'passes'} on {label}" for gate in GATES
                     if _gate_passes(jobs, gate, results, outputs, event) != gates_pass]
    for label, event, outputs in [("a PR run", "pull_request", HEAD_TREE_OUTPUTS),
                                  ("a push of an untested tree", "push", UNTESTED_PUSH_OUTPUTS),
                                  ("a tested tree", "push", TESTED_OUTPUTS),
                                  ("a manual run", "workflow_dispatch", NOT_DOCS_OUTPUTS)]:
        problems += _gates_refuse_a_changed_part(jobs, label, event, outputs)
    tested = _simulate(jobs, "push", "success", TESTED_OUTPUTS)
    for gate in GATES:
        for value in ("false", "", "True", '["target"]'):
            if _gate_passes(jobs, gate, tested, TESTED_OUTPUTS | {"tested_tree": value}, "push"):
                problems.append(f"{gate} accepts skipped parts when classify said tested_tree {value!r}")
    return problems


def _gates_refuse_a_changed_part(jobs: dict, label: str, event: str, outputs: dict[str, str]) -> list[str]:
    """Each gate fails when one of the parts that passed on `label` instead failed, was cancelled or was skipped."""
    results = _simulate(jobs, event, "success", outputs)
    return [f"{gate} passes {label} when {need} is {result}"
            for gate in GATES for need in _needs(jobs[gate]) if results[need] == "success"
            for result in ("failure", "cancelled", "skipped") if _gate_passes(jobs, gate, results | {need: result}, outputs, event)]


def _testloop_checks(jobs: dict) -> list[str]:
    """df-n8ac.52.1: testloop-tools is skipped only when classify passed and said testloop=false, on
    any event: a PR that touches nothing of the mutation tool skips it and every other job runs; an
    empty, 'true' or any other value, a failed or cancelled classify, runs it. A skipped required
    check counts as green, so that is the one skip it may have. A failed or cancelled classify runs it
    also when its outputs are still set, since GitHub may keep those of steps that ended before the failure.
    df-n8ac.77: on a push it is always skipped, whatever classify did, as orders and orders-getfinance."""
    problems = []
    for event in ("pull_request", "push", "workflow_dispatch"):
        for classify, value, skips in [
            ("success", "false", True), ("success", "true", False), ("success", "", False),
            ("success", '["target"]', False),
            ("failure", "false", False), ("cancelled", "false", False), ("skipped", "false", False),
        ]:
            for stale in (False, True):
                results = _simulate(jobs, event, classify, NOT_DOCS_OUTPUTS | {"testloop": value}, stale)
                if (results["testloop-tools"] == "skipped") != (skips or event == "push"):
                    problems.append(f"testloop-tools on {event} with classify {classify} and testloop {value!r} "
                                    f"(outputs kept: {stale}) is {results['testloop-tools']}")
            results = _simulate(jobs, event, classify, NOT_DOCS_OUTPUTS | {"testloop": value})
            others = {n for n, r in results.items() if r == "skipped"} - {"testloop-tools"}
            plain = _simulate(jobs, event, classify, NOT_DOCS_OUTPUTS)
            if others != {n for n, r in plain.items() if r == "skipped"} - {"testloop-tools"}:
                problems.append(f"testloop={value!r} changes what else runs on {event}")
            gates = [g for g in GATES if _gate_passes(jobs, g, results, NOT_DOCS_OUTPUTS | {"testloop": value}, event)]
            if classify == "success" and set(gates) != set(GATES):
                problems.append(f"{sorted(set(GATES) - set(gates))} fail when testloop-tools is {results['testloop-tools']}")
    return problems


# The three GetFinance jobs, skipped together when classify says getfinance=false (df-n8ac.60.1).
GETFINANCE_JOBS = {"tests-getfinance", "tests-getfinance-windows", "orders-getfinance"}


def _getfinance_skips(jobs: dict) -> list[str]:
    """The jobs _getfinance_checks says are skipped, per event, classify result and value of the output."""
    problems = []
    for event in ("pull_request", "push", "workflow_dispatch"):
        plain = {n for n, r in _simulate(jobs, event, "success", NOT_DOCS_OUTPUTS).items() if r == "skipped"}
        for classify, value, skips in [
            ("success", "false", True), ("success", "true", False), ("success", "", False),
            ("success", '["target"]', False),
            ("failure", "false", False), ("cancelled", "false", False), ("skipped", "false", False),
        ]:
            for stale in (False, True):
                results = _simulate(jobs, event, classify, NOT_DOCS_OUTPUTS | {"getfinance": value}, stale)
                got = {n for n in GETFINANCE_JOBS if results[n] == "skipped"}
                # A push skips orders-getfinance whatever classify says (df-n8ac.77).
                expected = GETFINANCE_JOBS if skips else ({"orders-getfinance"} if event == "push" else set())
                if got != expected:
                    problems.append(f"{sorted(got)} skipped on {event} with classify {classify} and getfinance {value!r} "
                                    f"(outputs kept: {stale}), not {sorted(expected)}")
            results = _simulate(jobs, event, classify, NOT_DOCS_OUTPUTS | {"getfinance": value})
            if classify == "success" and {n for n, r in results.items() if r == "skipped"} - GETFINANCE_JOBS != plain - GETFINANCE_JOBS:
                problems.append(f"getfinance={value!r} changes what else runs on {event}")
            if classify == "success" and skips:
                problems += [f"{gate} fails on {event} when getfinance is false" for gate in GATES
                             if not _gate_passes(jobs, gate, results, NOT_DOCS_OUTPUTS | {"getfinance": value}, event)]
    return problems


def _getfinance_checks(jobs: dict) -> list[str]:
    """df-n8ac.60.1: the three GetFinance jobs are skipped only when classify passed and said
    getfinance=false, on a PR (a push and a manual run say true, and every job that runs on them runs
    as before); then nothing else is skipped and both gates pass. An empty, 'true' or any other value,
    a failed, cancelled or skipped classify runs them, also with its outputs kept. A gate refuses a
    skipped GetFinance part unless classify passed and said false, and any other part skipped, failed or
    cancelled still fails it."""
    problems = _getfinance_skips(jobs)
    problems += _gates_refuse_a_changed_part(jobs, "a PR that touches the GetFinance suite's inputs", "pull_request", NOT_DOCS_OUTPUTS)
    skipped = _simulate(jobs, "pull_request", "success", NOT_DOCS_OUTPUTS | {"getfinance": "false"})
    false = NOT_DOCS_OUTPUTS | {"getfinance": "false"}
    for gate in GATES:
        for value in ("true", "", "False", '["target"]'):
            if _gate_passes(jobs, gate, skipped, NOT_DOCS_OUTPUTS | {"getfinance": value}, "pull_request"):
                problems.append(f"{gate} accepts skipped GetFinance parts when classify said getfinance {value!r}")
        for need in _needs(jobs[gate]):
            results = ("failure", "cancelled") if need in GETFINANCE_JOBS else ("failure", "cancelled", "skipped")
            if skipped[need] == "success" or need in GETFINANCE_JOBS:
                problems += [f"{gate} passes a getfinance=false PR when {need} is {result}" for result in results
                             if _gate_passes(jobs, gate, skipped | {need: result}, false, "pull_request")]
    return problems


def _gui_checks(jobs: dict) -> list[str]:
    """df-n8ac.60.2: tests-gui is skipped only when classify passed and said gui=false, on any event
    (a PR that touches nothing the GUI tests depend on; a push and a manual run say true, and every
    job that runs on them runs as before); then nothing else is skipped and both gates pass. An empty,
    'true' or any other value, a failed, cancelled or skipped classify runs it, also with its outputs
    kept. The gate `tests` refuses a skipped GUI part unless classify passed and said false, and any
    other part skipped, failed or cancelled, or tests-gui failed or cancelled, still fails it."""
    problems = []
    for event in ("pull_request", "push", "workflow_dispatch"):
        plain = {n for n, r in _simulate(jobs, event, "success", NOT_DOCS_OUTPUTS).items() if r == "skipped"}
        for classify, value, skips in [
            ("success", "false", True), ("success", "true", False), ("success", "", False),
            ("success", '["target"]', False),
            ("failure", "false", False), ("cancelled", "false", False), ("skipped", "false", False),
        ]:
            for stale in (False, True):
                results = _simulate(jobs, event, classify, NOT_DOCS_OUTPUTS | {"gui": value}, stale)
                if (results["tests-gui"] == "skipped") != skips:
                    problems.append(f"tests-gui on {event} with classify {classify} and gui {value!r} "
                                    f"(outputs kept: {stale}) is {results['tests-gui']}")
            results = _simulate(jobs, event, classify, NOT_DOCS_OUTPUTS | {"gui": value})
            if classify == "success" and {n for n, r in results.items() if r == "skipped"} - {"tests-gui"} != plain:
                problems.append(f"gui={value!r} changes what else runs on {event}")
            if classify == "success" and skips:
                problems += [f"{gate} fails on {event} when gui is false" for gate in GATES
                             if not _gate_passes(jobs, gate, results, NOT_DOCS_OUTPUTS | {"gui": value}, event)]
    return problems + _gui_with_getfinance(jobs) + _gui_gate_refusals(jobs)


def _gui_with_getfinance(jobs: dict) -> list[str]:
    """A PR that touches only ninho/ or scripts/ says gui=false and getfinance=false: exactly tests-gui
    and the three GetFinance jobs are skipped and both gates pass. With gui=false and getfinance=true,
    exactly tests-gui is skipped."""
    problems = []
    for getfinance, expected in (("false", {"tests-gui"} | GETFINANCE_JOBS), ("true", {"tests-gui"})):
        outputs = NOT_DOCS_OUTPUTS | {"gui": "false", "getfinance": getfinance}
        results = _simulate(jobs, "pull_request", "success", outputs)
        got = {n for n, r in results.items() if r == "skipped"} - {DOCS_TESTS, MARKER, PRODUCT_TESTS}
        if got != expected:
            problems.append(f"a PR with gui false and getfinance {getfinance} skips {sorted(got)}, not {sorted(expected)}")
        problems += [f"{gate} fails on a PR with gui false and getfinance {getfinance}" for gate in GATES
                     if not _gate_passes(jobs, gate, results, outputs, "pull_request")]
    return problems


def _gui_gate_refusals(jobs: dict) -> list[str]:
    """The gate `tests` on a gui=false PR: it refuses the skipped GUI part under any other value of
    the output, and any part failed, cancelled or (but the GUI part) skipped."""
    problems = []
    false = NOT_DOCS_OUTPUTS | {"gui": "false"}
    skipped = _simulate(jobs, "pull_request", "success", false)
    for value in ("true", "", "False", '["target"]'):
        if _gate_passes(jobs, "tests", skipped, NOT_DOCS_OUTPUTS | {"gui": value}, "pull_request"):
            problems.append(f"tests accepts a skipped GUI part when classify said gui {value!r}")
    for need in _needs(jobs["tests"]):
        results = ("failure", "cancelled") if need == "tests-gui" else ("failure", "cancelled", "skipped")
        if skipped[need] == "success" or need == "tests-gui":
            problems += [f"tests passes a gui=false PR when {need} is {result}" for result in results
                         if _gate_passes(jobs, "tests", skipped | {need: result}, false, "pull_request")]
    return problems


def _android_checks(jobs: dict) -> list[str]:
    """df-8x0m.23.8.3: apk-ninho is skipped only when classify passed and said android=false, on any
    event (a PR that touches nothing the APK is built from); then nothing else is skipped and both gates
    pass. An empty, 'true' or any other value, a failed, cancelled or skipped classify runs it, also with
    its outputs kept. The gate `tests` refuses a skipped APK part unless classify passed and said false,
    and any other part skipped, failed or cancelled, or apk-ninho failed or cancelled, still fails it
    (_android_gate_refusals)."""
    problems = []
    for event in ("pull_request", "push", "workflow_dispatch"):
        plain = {n for n, r in _simulate(jobs, event, "success", NOT_DOCS_OUTPUTS).items() if r == "skipped"}
        for classify, value, skips in [
            ("success", "false", True), ("success", "true", False), ("success", "", False),
            ("failure", "false", False), ("cancelled", "false", False), ("skipped", "false", False),
        ]:
            for stale in (False, True):
                results = _simulate(jobs, event, classify, NOT_DOCS_OUTPUTS | {"android": value}, stale)
                if (results["apk-ninho"] == "skipped") != skips:
                    problems.append(f"apk-ninho on {event} with classify {classify} and android {value!r} "
                                    f"(outputs kept: {stale}) is {results['apk-ninho']}")
            results = _simulate(jobs, event, classify, NOT_DOCS_OUTPUTS | {"android": value})
            if classify == "success" and {n for n, r in results.items() if r == "skipped"} - {"apk-ninho"} != plain:
                problems.append(f"android={value!r} changes what else runs on {event}")
            if classify == "success" and skips:
                problems += [f"{gate} fails on {event} when android is false" for gate in GATES
                             if not _gate_passes(jobs, gate, results, NOT_DOCS_OUTPUTS | {"android": value}, event)]
    return problems + _android_gate_refusals(jobs)


def _android_gate_refusals(jobs: dict) -> list[str]:
    """The gate `tests` on an android=false PR: it refuses the skipped APK part under any other value of
    the output, and any part failed, cancelled or (but the APK part) skipped."""
    problems = []
    false = NOT_DOCS_OUTPUTS | {"android": "false"}
    skipped = _simulate(jobs, "pull_request", "success", false)
    for value in ("true", "", "False"):
        if _gate_passes(jobs, "tests", skipped, NOT_DOCS_OUTPUTS | {"android": value}, "pull_request"):
            problems.append(f"tests accepts a skipped apk-ninho when classify said android {value!r}")
    for need in _needs(jobs["tests"]):
        results = ("failure", "cancelled") if need == "apk-ninho" else ("failure", "cancelled", "skipped")
        if skipped[need] == "success" or need == "apk-ninho":
            problems += [f"tests passes an android=false PR when {need} is {result}" for result in results
                         if _gate_passes(jobs, "tests", skipped | {need: result}, false, "pull_request")]
    return problems


# The two jobs skipped together when classify says smoke=false (df-n8ac.60.3), and how each one's `if:` starts.
SMOKE_JOBS = {"telas-ninho", "windows-smoke"}
SMOKE_START = {"telas-ninho": "!cancelled() &&", "windows-smoke": "!cancelled() && needs.telas-ninho.result == 'success' &&"}
SMOKE_CLAUSE = "(needs.classify.result != 'success' || needs.classify.outputs.smoke != 'false')"


def _smoke_checks(jobs: dict) -> list[str]:
    """df-n8ac.60.3: telas-ninho and windows-smoke are skipped together, only when classify passed and
    said smoke=false, on any event (a PR that touches nothing the smoke installs; a push and a manual run
    say true, and every job that runs on them runs as before); then nothing else is skipped and both
    gates pass. An empty, 'true' or any other value, a failed, cancelled or skipped classify runs both,
    also with its outputs kept, and the smoke never runs with telas-ninho skipped. Both jobs carry the
    same clause. Each gate refuses its skipped part unless classify passed and said false, and a part
    skipped for a failure, any other part skipped, failed or cancelled still fails it."""
    problems = [f"{name} does not carry the smoke clause" for name in sorted(SMOKE_JOBS) if SMOKE_CLAUSE not in jobs[name]["if"]]
    for event in ("pull_request", "push", "workflow_dispatch"):
        plain = {n for n, r in _simulate(jobs, event, "success", NOT_DOCS_OUTPUTS).items() if r == "skipped"}
        for classify, value, skips in [
            ("success", "false", True), ("success", "true", False), ("success", "", False),
            ("success", '["target"]', False),
            ("failure", "false", False), ("cancelled", "false", False), ("skipped", "false", False),
        ]:
            for stale in (False, True):
                results = _simulate(jobs, event, classify, NOT_DOCS_OUTPUTS | {"smoke": value}, stale)
                got = {n for n in SMOKE_JOBS if results[n] == "skipped"}
                # A push skips the two only on a tested tree, which NOT_DOCS_OUTPUTS is not.
                if got != (SMOKE_JOBS if skips else set()):
                    problems.append(f"{sorted(got)} skipped on {event} with classify {classify} and smoke {value!r} (outputs kept: {stale})")
                if results["windows-smoke"] == "success" and results["telas-ninho"] != "success":
                    problems.append(f"the smoke runs with telas-ninho {results['telas-ninho']} on {event} with classify {classify} and smoke {value!r}")
            results = _simulate(jobs, event, classify, NOT_DOCS_OUTPUTS | {"smoke": value})
            if classify == "success" and {n for n, r in results.items() if r == "skipped"} - SMOKE_JOBS != plain - SMOKE_JOBS:
                problems.append(f"smoke={value!r} changes what else runs on {event}")
            if classify == "success" and skips:
                problems += [f"{gate} fails on {event} when smoke is false" for gate in GATES
                             if not _gate_passes(jobs, gate, results, NOT_DOCS_OUTPUTS | {"smoke": value}, event)]
    return problems + _smoke_with_the_others(jobs) + _smoke_gate_refusals(jobs)


def _smoke_with_the_others(jobs: dict) -> list[str]:
    """A PR that changes only workspaces/ files other than GetFinance's (or only tests/ files outside the
    lists) says smoke=false, gui=false and getfinance=false: exactly tests-gui, the three GetFinance jobs
    and the two smoke jobs are skipped and both gates pass. With only smoke=false, exactly those two."""
    problems = []
    for others, expected in (("false", {"tests-gui"} | GETFINANCE_JOBS | SMOKE_JOBS), ("true", SMOKE_JOBS)):
        outputs = NOT_DOCS_OUTPUTS | {"smoke": "false", "gui": others, "getfinance": others}
        results = _simulate(jobs, "pull_request", "success", outputs)
        got = {n for n, r in results.items() if r == "skipped"} - {DOCS_TESTS, MARKER, PRODUCT_TESTS}
        if got != expected:
            problems.append(f"a PR with smoke false and the others {others} skips {sorted(got)}, not {sorted(expected)}")
        problems += [f"{gate} fails on a PR with smoke false and the others {others}" for gate in GATES
                     if not _gate_passes(jobs, gate, results, outputs, "pull_request")]
    return problems


def _smoke_gate_refusals(jobs: dict) -> list[str]:
    """Each gate on a smoke=false PR refuses its skipped part under any other value of the output, and
    any part failed, cancelled or (but the smoke jobs) skipped; and on a smoke=true PR whose telas-ninho
    failed, the skipped smoke does not pass."""
    problems = []
    false = NOT_DOCS_OUTPUTS | {"smoke": "false"}
    skipped = _simulate(jobs, "pull_request", "success", false)
    for gate, part in (("tests", "telas-ninho"), ("tests-windows", "windows-smoke")):
        for value in ("true", "", "False", '["target"]'):
            if _gate_passes(jobs, gate, skipped, NOT_DOCS_OUTPUTS | {"smoke": value}, "pull_request"):
                problems.append(f"{gate} accepts a skipped {part} when classify said smoke {value!r}")
        for need in _needs(jobs[gate]):
            results = ("failure", "cancelled") if need == part else ("failure", "cancelled", "skipped")
            if skipped[need] == "success" or need == part:
                problems += [f"{gate} passes a smoke=false PR when {need} is {result}" for result in results
                             if _gate_passes(jobs, gate, skipped | {need: result}, false, "pull_request")]
        broken = _simulate(jobs, "pull_request", "success", NOT_DOCS_OUTPUTS) | {"telas-ninho": "failure", "windows-smoke": "skipped"}
        if _gate_passes(jobs, gate, broken, NOT_DOCS_OUTPUTS, "pull_request"):
            problems.append(f"{gate} passes when telas-ninho failed and the smoke was skipped for it")
    return problems


# The engine's jobs, skipped together when classify says motor=false (df-8x0m.23.14.7); tests-ninho runs then.
ENGINE_JOBS = {"tests-shard", "tests-windows-shard", "tests-gui", "orders", "durations"}


def _motor_checks(jobs: dict) -> list[str]:
    """df-8x0m.23.14.7: the engine's jobs are skipped, and tests-ninho runs, only when classify passed and
    said motor=false (a PR that touches only ninho/, tests/ninho/ and docs; a push and a manual run say
    true, and every job that runs on them runs as before); then nothing else changes and both gates pass.
    An empty, 'true' or any other value, a failed, cancelled or skipped classify runs the engine's jobs
    and skips tests-ninho, also with its outputs kept."""
    problems = []
    for event in ("pull_request", "push", "workflow_dispatch"):
        plain = {n for n, r in _simulate(jobs, event, "success", NOT_DOCS_OUTPUTS).items() if r == "skipped"}
        for classify, value, skips in [
            ("success", "false", True), ("success", "true", False), ("success", "", False),
            ("success", '["target"]', False),
            ("failure", "false", False), ("cancelled", "false", False), ("skipped", "false", False),
        ]:
            for stale in (False, True):
                results = _simulate(jobs, event, classify, NOT_DOCS_OUTPUTS | {"motor": value}, stale)
                got = {n for n in ENGINE_JOBS | {PRODUCT_TESTS} if results[n] == "skipped"}
                # A push skips orders whatever classify says (df-n8ac.77).
                expected = ENGINE_JOBS if skips else {PRODUCT_TESTS} | ({"orders"} if event == "push" else set())
                if got != expected:
                    problems.append(f"{sorted(got)} skipped on {event} with classify {classify} and motor {value!r} "
                                    f"(outputs kept: {stale}), not {sorted(expected)}")
            results = _simulate(jobs, event, classify, NOT_DOCS_OUTPUTS | {"motor": value})
            others = ENGINE_JOBS | {PRODUCT_TESTS}
            if classify == "success" and {n for n, r in results.items() if r == "skipped"} - others != plain - others:
                problems.append(f"motor={value!r} changes what else runs on {event}")
            if classify == "success" and skips:
                problems += [f"{gate} fails on {event} when motor is false" for gate in GATES
                             if not _gate_passes(jobs, gate, results, NOT_DOCS_OUTPUTS | {"motor": value}, event)]
    return problems + _motor_gate_refusals(jobs)


def _motor_gate_refusals(jobs: dict) -> list[str]:
    """Each gate on a motor=false PR refuses the skipped engine parts under any other value of the output,
    and any part failed, cancelled or (but the engine's) skipped: tests-ninho skipped among them."""
    problems = []
    false = NOT_DOCS_OUTPUTS | {"motor": "false"}
    skipped = _simulate(jobs, "pull_request", "success", false)
    for gate in GATES:
        for value in ("true", "", "False", '["target"]'):
            if _gate_passes(jobs, gate, skipped, NOT_DOCS_OUTPUTS | {"motor": value}, "pull_request"):
                problems.append(f"{gate} accepts skipped engine parts when classify said motor {value!r}")
        for need in _needs(jobs[gate]):
            results = ("failure", "cancelled") if need in ENGINE_JOBS else ("failure", "cancelled", "skipped")
            if skipped[need] == "success" or need in ENGINE_JOBS:
                problems += [f"{gate} passes a motor=false PR when {need} is {result}" for result in results
                             if _gate_passes(jobs, gate, skipped | {need: result}, false, "pull_request")]
    return problems


def _classify_checks(jobs: dict) -> list[str]:
    """df-n8ac.53: classify's docs_only is what scripts/ci_classify.py prints for the event, against
    the PR's base branch, told the base and the default branch (only a PR into the default branch
    may be docs-only). df-n8ac.65: its tested_tree is what scripts/ci_tested_tree.py prints, told the
    event and the repository, with a read-only token that may read check runs, and so is its
    head_tree, which alone runs tested-head-tree: a job of one step, with no token, that nothing
    needs. Both whole commands and their env are pinned: the event's values reach them only through
    env:, quoted, and nothing else can write an output. classify has a timeout: a hung gh call
    would hold every job that needs it."""
    classify, marker = jobs[CLASSIFY], jobs.get(MARKER, {})
    checkout, paths, tree = (classify["steps"] + [{}, {}, {}])[:3]
    expected = {
        "steps": (len(classify["steps"]), 3),
        "fetch-depth": (checkout.get("with", {}).get("fetch-depth"), 0),
        "outputs": (classify.get("outputs"), {"docs_only": "${{ steps.paths.outputs.docs_only }}",
                                              "testloop": "${{ steps.paths.outputs.testloop }}",
                                              "getfinance": "${{ steps.paths.outputs.getfinance }}",
                                              "gui": "${{ steps.paths.outputs.gui }}",
                                              "smoke": "${{ steps.paths.outputs.smoke }}",
                                              "android": "${{ steps.paths.outputs.android }}",
                                              "motor": "${{ steps.paths.outputs.motor }}",
                                              "head_tree": "${{ steps.tree.outputs.head_tree }}",
                                              "tested_tree": "${{ steps.tree.outputs.tested_tree }}"}),
        "permissions": (classify.get("permissions"), {"contents": "read", "checks": "read"}),
        "timeout": (type(classify.get("timeout-minutes")) is int and 0 < classify["timeout-minutes"] <= 10, True),
        "marker needs": (marker.get("needs"), [CLASSIFY]),
        "marker if": (marker.get("if"), "needs.classify.outputs.head_tree == 'true'"),
        "marker permissions": (marker.get("permissions"), {}),
        "marker steps": (len(marker.get("steps", [])), 1),
        "marker step": (sorted((marker.get("steps") or [{}])[0]), ["name", "run"]),
        "needs of the marker": (_needing_not_gating(jobs), []),
        "paths id": (paths.get("id"), "paths"),
        "paths run": (str(paths.get("run")).strip(), CLASSIFY_RUN),
        "paths env": (paths.get("env"), {
            "EVENT": "${{ github.event_name }}",
            "BASE_REF": _step(jobs, "quality", "Quality gate")["env"]["BASE_REF"],
            "BASE_BRANCH": "${{ github.base_ref }}",
            "DEFAULT_BRANCH": "${{ github.event.repository.default_branch }}",
        }),
        "tree id": (tree.get("id"), "tree"),
        "tree run": (str(tree.get("run")).strip(), TREE_RUN),
        "tree env": (tree.get("env"), TREE_ENV),
        "paths if": (paths.get("if"), None),
        "tree if": (tree.get("if"), None),
    }
    return [f"classify's {what} is {got!r}, not {want!r}" for what, (got, want) in expected.items() if got != want]


DRAWING_STEP = "Diff the drawing against the base"
COMMENT_STEP = "Comment the CI report on the PR"
# What the drawing step runs, copied into a throwaway repo: diff.py imports modelo from scripts/.
DRAWING_SCRIPTS = ("__init__.py", "modelo.py", "diff.py")
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="builds a throwaway git repo")


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "init.defaultBranch=main",
                    *args], cwd=repo, check=True, capture_output=True)


def _drawing_run(job: dict, step: dict, base: str | None, pr: str, parent: bool = True) -> tuple[int, str | None]:
    """Run the drawing step in a throwaway repo checked out as the report job's is: HEAD the merge of
    a PR whose arquitetura/modelo.json is `pr` into a base whose is `base` (None: no file), or, without
    `parent`, one commit alone. The exit code and report/desenho.md (None when not written)."""
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        scripts = repo / "scripts" / "arquitetura"
        scripts.mkdir(parents=True)
        for name in DRAWING_SCRIPTS:
            shutil.copy(CI.parents[2] / "scripts" / "arquitetura" / name, scripts / name)
        (repo / "arquitetura").mkdir()
        model = repo / "arquitetura" / "modelo.json"
        _git(repo, "init", "-q")
        if parent:
            if base is not None:
                model.write_text(base, encoding="utf-8")
            _git(repo, "add", "-A")
            _git(repo, "commit", "-qm", "base")
            _git(repo, "checkout", "-qb", "pr")
        model.write_text(pr, encoding="utf-8")
        (repo / "pr.txt").write_text("pr", encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-qm", "pr")
        if parent:
            _git(repo, "checkout", "-q", "main")
            _git(repo, "merge", "-q", "--no-ff", "-m", "merge", "pr")
        script = repo.parent / f"{repo.name}-step.sh"
        script.write_text(step["run"], encoding="utf-8")
        try:
            code = subprocess.run([*_shell(job, step), str(script)], cwd=repo, capture_output=True, check=False).returncode
        finally:
            script.unlink()
        out = repo / "report" / "desenho.md"
        return code, out.read_text(encoding="utf-8") if out.exists() else None


def _drawing_checks(jobs: dict) -> list[str]:
    """The report job's drawing diff (df-8x0m.23.38): run on a merge whose base lacks one arrow of the
    real model, on an unchanged one, on a base without the model, on a checkout without the first
    parent and on a PR model that is not JSON; the comment step runs after it whatever it did, with
    its outcome; and no other job holds a write token."""
    job = jobs["report"]
    step = _step(jobs, "report", DRAWING_STEP)
    if _shell(job, step) != SHELLS["bash"]:
        return [f"{_label('report', step)} runs without pipefail"]
    real = json.loads((CI.parents[2] / "arquitetura" / "modelo.json").read_text(encoding="utf-8"))
    pr = json.dumps(real)
    fewer = json.loads(pr)
    arrow = fewer["relations"].pop()
    problems = []
    code, out = _drawing_run(job, step, json.dumps(fewer), pr)
    if code != 0 or out is None or f"**Arrows**: 1 new\n- ➕ `{arrow['id']}`" not in out:
        problems.append(f"an added arrow: exit {code}, {out!r}")
    if _drawing_run(job, step, pr, pr) != (0, ""):
        problems.append("an unchanged drawing writes a comment or fails")
    code, out = _drawing_run(job, step, None, pr)
    if code != 0 or "everything is new" not in (out or ""):
        problems.append(f"a base without the model: exit {code}, {out!r}")
    if _drawing_run(job, step, None, pr, parent=False)[0] == 0:
        problems.append("a checkout without the base commit passes as a drawing all new")
    if _drawing_run(job, step, pr, "{not json")[0] == 0:
        problems.append("a failed diff passes")
    depth = next(s for s in job["steps"] if str(s.get("uses", "")).startswith("actions/checkout")).get("with", {}).get("fetch-depth")
    if not isinstance(depth, int) or depth < 2:
        problems.append(f"report checks out at depth {depth!r}: no base commit")
    comment = _step(jobs, "report", COMMENT_STEP)
    if _why_skipped(comment.get("if"), {}, STEP_FAILED) or not _why_skipped(comment.get("if"), {}, CANCELLED):
        problems.append(f"the comment step's if: {comment.get('if')!r} skips it after a failed diff or runs it on a cancelled run")
    if comment.get("env", {}).get("DESENHO") != f"${{{{ steps.{step.get('id')}.outcome }}}}":
        problems.append("the comment step does not get the drawing step's outcome")
    return problems


def _write_tokens(workflow: dict) -> list[str]:
    """Where the workflow grants a write token: "workflow" for its top-level permissions, else the jobs.
    A job without permissions gets the top level's, or the repo's default (read-only, set on GitHub)."""
    tops = ["workflow"] if "write" in str(workflow.get("permissions", "")) else []
    return tops + sorted(name for name, job in workflow["jobs"].items() if "write" in str(job.get("permissions", "")))


@pytest.mark.parametrize(("inject", "expected"), [
    (lambda w: None, ["report"]),
    (lambda w: w.update(permissions={"pull-requests": "write"}), ["workflow", "report"]),
    (lambda w: w.update(permissions="write-all"), ["workflow", "report"]),
    (lambda w: w["jobs"]["arquitetura"].update(permissions={"pull-requests": "write"}), ["arquitetura", "report"]),
], ids=["as-is", "top-level", "top-level-write-all", "another-job"])
def test_only_the_report_job_holds_a_write_token(inject, expected):
    """It posts the CI report and the drawing diff (df-8x0m.23.38): a second job with a write token is more surface."""
    workflow = yamlio.load(CI.read_text(encoding="utf-8"))
    inject(workflow)
    assert _write_tokens(workflow) == expected


CHECKS = [
    pytest.param(_needs_checks, marks=needs_bash, id="needs"),
    pytest.param(_command_checks, marks=needs_bash, id="commands"),
    pytest.param(_continue_checks, id="continue-on-error"),
    pytest.param(_needs_if_checks, id="needs-step-if"),
    pytest.param(_work_checks, id="step-if"),
    pytest.param(_job_if_checks, id="job-if"),
    pytest.param(_unread_needs_checks, id="unread-needs"),
    pytest.param(_docs_checks, marks=needs_bash, id="docs-only"),
    pytest.param(_tested_checks, marks=needs_bash, id="tested-tree"),
    pytest.param(_testloop_checks, marks=needs_bash, id="testloop"),
    pytest.param(_getfinance_checks, marks=needs_bash, id="getfinance"),
    pytest.param(_gui_checks, marks=needs_bash, id="gui"),
    pytest.param(_smoke_checks, marks=needs_bash, id="smoke"),
    pytest.param(_android_checks, marks=needs_bash, id="android"),
    pytest.param(_motor_checks, marks=needs_bash, id="motor"),
    pytest.param(_classify_checks, id="classify"),
    pytest.param(_drawing_checks, marks=[needs_bash, needs_git], id="drawing"),
]


@pytest.mark.parametrize("check", CHECKS)
def test_every_gating_step_and_job_blocks_when_what_it_gates_failed(check):
    assert check(_jobs()) == []


def test_the_checks_cover_the_steps_that_matter():
    jobs = _jobs()
    steps = {kind: {_label(n, s) for n, _, s, k in _blocking_steps(jobs) if k == kind} for kind in ("needs", "command", "action")}
    assert {"tests / Every part passed", "tests-windows / Every part passed", "mutation-ok / Check the mutation jobs"} <= steps["needs"]
    assert {"mutation-ok / Gate each target on its shards", "mutation / Mutate",
            "telas-ninho / The build holds the page and the files it asks for", "tests-shard / Engine tests",
            "e2e-telas / Browser tests", "e2e-telas / No test failed, was skipped or ran none",
            "arquitetura / Validate the model", "arquitetura / modelo.json is the export of the .c4, and every view edge reads at its word",
            "arquitetura / Every mark of the target carries a bead, and every unmarked component arrow mirrors today",
            "arquitetura / The component model matches the code",
            "arquitetura / Every flow names its end-to-end test",
            "tests-docs / Tests that read the docs and the model"} <= steps["command"]
    assert steps["action"] == {"leak-scan / gitleaks", "sonar / SonarQube Cloud scan"}
    assert all(f"secrets.{secret}" in CI.read_text(encoding="utf-8") for secret in SECRETS_SET)
    downloads = {(n, s.get("with", {}).get("pattern") or s.get("with", {}).get("name"))
                 for n in _gating_jobs(jobs) for s in jobs[n].get("steps", []) if "continue-on-error" in s}
    assert downloads == set(CONTINUE_OK)
    assert all(set(needs) <= set(_needs(jobs[name])) for name, needs in SKIPPED_OK.items())


def test_tests_docs_runs_the_tests_that_read_the_repo():
    """tests-docs runs the tests that read the real docs, model and ci.yml (df-n8ac.53)."""
    jobs = _jobs()
    run = _step(jobs, DOCS_TESTS, "Tests that read the docs and the model")["run"]
    assert all(f" {path}" in run for path in DOCS_TEST_FILES)
    assert sorted(CI.parents[2].glob("tests/test_arquitetura_*.py"))


def test_tests_ninho_loads_the_plugin_that_puts_the_mark_it_selects():
    """df-8x0m.23.14.7: without -p tests.marca_produto no test carries `ninho` (the conftest does not load
    it, df-8x0m.23.14.7.1), -m collects nothing and the job fails with pytest's exit 5."""
    run = _step(_jobs(), PRODUCT_TESTS, "Tests that read the product")["run"]
    assert "pytest tests -p tests.marca_produto -m 'ninho and not integration'" in run


# A line of a test that reaches a real doc: a path built from the repo root (one of these names) that
# names docs/, arquitetura/ (the model's folder, not scripts/arquitetura) or a .md file. A path under
# tmp_path is a fake, and a line that names a .py file reaches code (scripts/arquitetura/modelo.py
# through a `scripts` folder name). It cannot see a doc read through a script the test runs.
REPO_ROOT_NAME = re.compile(r"\b(?:ROOT|REPO_ROOT|parents\[\d\]|parent\.parent)")
PYTHON_FILE = re.compile(r"""\.py["']""")
REAL_DOC = re.compile(r"""(?<!"scripts" / )(?<!scripts/)["'](?:docs|arquitetura)(?:/[^"']*)?["']|\.md["']""")


def _reads_a_real_doc(line: str) -> bool:
    return bool(REPO_ROOT_NAME.search(line) and REAL_DOC.search(line)) and "tmp_path" not in line and not PYTHON_FILE.search(line)


@pytest.mark.parametrize(("line", "reads"), [
    ('text = (ROOT / "arquitetura" / "README.md").read_text(encoding="utf-8")', True),
    ('model = json.loads((SCRIPT.parents[2] / "arquitetura" / "modelo.json").read_text())', True),
    ('for doc in sorted((ROOT / "docs").rglob("*.md")):', True),
    ('commands = (Path(__file__).resolve().parent.parent / "docs/commands.md").read_text()', True),
    ('SCRIPT = ROOT / "scripts" / "arquitetura" / "fluxos.py"', False),
    ('run([sys.executable, str(ROOT / "scripts/arquitetura/docs.py"), "conferir"])', False),
    ('env = {"SUMMARY": str(tmp_path / "summary.md"), "ROOT": str(ROOT)}', False),
    ('_write(repo, {"docs/a.md": "b"})', False),
    ('MODELO = SCRIPT.parents[1] / "arquitetura" / "modelo.py"', False),
])
def test_a_line_reads_a_real_doc_when_it_reaches_docs_from_the_repo_root(line, reads):
    assert _reads_a_real_doc(line) is reads


def test_every_test_that_reads_the_repos_own_docs_runs_in_tests_docs():
    """df-n8ac.67: on a docs-only PR only DOCS_TEST_FILES run before the merge, so a test that reads a
    real doc and is not listed would first fail on main. Add it to the tests-docs step and to
    DOCS_TEST_FILES."""
    root = CI.parents[2]
    listed = {path for pattern in DOCS_TEST_FILES for path in root.glob(pattern)}
    reading = {path for path in root.glob("tests/*.py")
               if any(_reads_a_real_doc(line) for line in path.read_text(encoding="utf-8").splitlines())}
    assert sorted(p.name for p in reading - listed) == []
    assert reading   # the rule still finds the tests it is about


def test_the_arquitetura_job_validates_the_c4_folder_and_fails_on_a_warning():
    """`likec4 validate` of a folder with no .c4, or none at all, exits 0 with 'Valid (0 files)'
    (df-il2f); the folder is checked here, since a check in the step would also run on the stubs."""
    run = _step(_jobs(), "arquitetura", "Validate the model")["run"]
    folder = re.search(r" validate --max-warnings 0 (\S+) 2>&1", run)
    assert folder, run
    assert sorted((CI.parents[2] / folder[1]).glob("*.c4"))


def test_the_component_checker_runs_on_the_repos_python():
    """componentes.py parses every tracked .py with ast: the runner's python3 is older than
    .python-version and would refuse its newer syntax (df-8x0m.23.47.2)."""
    steps = _jobs()["arquitetura"]["steps"]
    index = next(i for i, s in enumerate(steps) if s.get("name") == "The component model matches the code")
    assert re.search(r"(?m)^uv run --no-project python scripts/arquitetura/componentes\.py ", steps[index]["run"])
    assert any(str(s.get("uses", "")).startswith("astral-sh/setup-uv@") for s in steps[:index])


def _step(jobs: dict, job: str, name: str) -> dict:
    return next(s for s in jobs[job]["steps"] if s.get("name") == name)


def _set(job: str, step: str | None, fields: dict):
    """A loophole: set `fields` on the job, or on its step named `step`; a None value drops the field."""
    def inject(jobs):
        target = jobs[job] if step is None else _step(jobs, job, step)
        for key, value in fields.items():
            if value is None:
                del target[key]
            else:
                target[key] = value
    return inject


def _replace(job: str, step: str, old: str, new: str):
    """A loophole: replace `old` by `new` in the run script of the job's step named `step`."""
    def inject(jobs):
        target = _step(jobs, job, step)
        assert old in target["run"], old
        target["run"] = target["run"].replace(old, new)
    return inject


def _not_cancelled_without_orders(jobs: dict):
    """A loophole: tests runs on !cancelled() and its "Every part passed" no longer reads orders."""
    jobs["tests"]["if"] = "!cancelled()"
    step = _step(jobs, "tests", "Every part passed")
    del step["env"]["ORDERS"]
    step["run"] = step["run"].replace(' && part "$ORDERS"', "")


def _not_cancelled_without_orders_getfinance(jobs: dict):
    """A loophole: tests runs on !cancelled() and its "Every part passed" no longer reads orders-getfinance."""
    jobs["tests"]["if"] = "!cancelled()"
    step = _step(jobs, "tests", "Every part passed")
    del step["env"]["ORDERS_GETFINANCE"]
    step["run"] = step["run"].replace(' && again "$ORDERS_GETFINANCE"', "")


def _tee_after_a_command(jobs: dict):
    """A loophole: a step that runs a command, then pipes another into tee, in a shell without pipefail."""
    jobs["quality"]["steps"].append({"name": "Seeded", "run": "seed=$(python seed.py)\npytest -p \"$seed\" 2>&1 | tee out.txt\n"})


GATE = "Gate each target on its shards"
TREE_STEP = "Does this run test its head's tree, or push a tree a PR run passed"
CHECK_MUTATION = "Check the mutation jobs"
LOOPHOLES = [
    # (1) continue-on-error on a step that gates, or on a gating job.
    ("coe-check-mutation-jobs", _continue_checks, _set("mutation-ok", CHECK_MUTATION, {"continue-on-error": True})),
    ("coe-gate", _continue_checks, _set("mutation-ok", GATE, {"continue-on-error": True})),
    ("coe-engine-tests", _continue_checks, _set("tests-shard", "Engine tests", {"continue-on-error": True})),
    ("coe-mutate", _continue_checks, _set("mutation", "Mutate", {"continue-on-error": True})),
    ("coe-job-mutation-ok", _continue_checks, _set("mutation-ok", None, {"continue-on-error": True})),
    ("coe-job-mutation", _continue_checks, _set("mutation", None, {"continue-on-error": True})),
    ("coe-job-tests", _continue_checks, _set("tests", None, {"continue-on-error": True})),
    # (2) a condition on a step that reads needs.X.result.
    ("if-false-check-mutation-jobs", _needs_if_checks, _set("mutation-ok", CHECK_MUTATION, {"if": False})),
    ("if-every-part-passed", _needs_if_checks,
     _set("tests", "Every part passed", {"if": "needs.tests-shard.result == 'success'"})),
    # (3) mutation-ok's GATE inverted, or its gate step's if swapped; any gating step skipped.
    ("gate-env-inverted", _work_checks, _set("mutation-ok", None, {"env": {
        "GATE": "${{ needs.mutation-targets.result == 'success' && needs.mutation-targets.outputs.targets == '[]' }}"}})),
    ("gate-if-swapped", _work_checks, _set("mutation-ok", GATE, {"if": "env.GATE == 'false'"})),
    ("engine-tests-if-false", _work_checks, _set("tests-shard", "Engine tests", {"if": False})),
    ("check-mutation-if-false", _work_checks, _set("mutation-ok", CHECK_MUTATION, {"if": False})),
    # (4) a required job with needs that loses always().
    ("tests-without-always", _job_if_checks, _set("tests", None, {"if": None})),
    ("mutation-ok-on-success", _job_if_checks, _set("mutation-ok", None, {"if": "success()"})),
    ("sonar-only-after-the-shards-passed", _job_if_checks,
     _set("sonar", None, {"if": "!cancelled() && needs.tests-shard.result == 'success'"})),
    ("tests-on-not-cancelled-orders-unread", _unread_needs_checks, _not_cancelled_without_orders),
    ("tests-on-not-cancelled-orders-getfinance-unread", _unread_needs_checks, _not_cancelled_without_orders_getfinance),
    # A name the test gives no value for: the step or job may be skipped on the PRs it names.
    ("gate-not-for-a-bot", _work_checks, _set("mutation-ok", GATE, {"if": "env.GATE == 'true' && github.actor != 'renovate[bot]'"})),
    ("gate-not-for-a-branch", _work_checks, _set("mutation-ok", GATE, {"if": "env.GATE == 'true' && github.head_ref != 'renovate/lock'"})),
    ("gate-not-on-a-draft", _work_checks, _set("mutation-ok", GATE, {"if": "env.GATE == 'true' && !github.event.pull_request.draft"})),
    ("tests-not-for-a-bot", _job_if_checks, _set("tests", None, {"if": "always() && github.actor != 'renovate[bot]'"})),
    ("quality-not-for-a-bot", _job_if_checks, _set("quality", None, {"if": "github.actor != 'renovate[bot]'"})),
    # (5) a non-required job's step that gates by a plain exit.
    ("mutate-swallows-a-failure", _command_checks, _replace("mutation", "Mutate", "|| failed=1", "|| true")),
    ("telas-build-check-swallows-a-failure", _command_checks, _replace("telas-ninho", "The build holds the page and the files it asks for", 'build.py" 2>&1', 'build.py" || true; true 2>&1')),
    ("stale-model-passes", _command_checks, _set("arquitetura", "modelo.json is the export of the .c4, and every view edge reads at its word", {"shell": None})),
    ("unmarked-change-passes", _command_checks, _set("arquitetura", "Every mark of the target carries a bead, and every unmarked component arrow mirrors today", {"shell": None})),
    ("components-pass-without-pipefail", _command_checks, _set("arquitetura", "The component model matches the code", {"shell": None})),
    ("flows-pass-without-pipefail", _command_checks, _set("arquitetura", "Every flow names its end-to-end test", {"shell": None})),
    ("validate-swallows-a-failure", _command_checks, _replace("arquitetura", "Validate the model", "arquitetura 2>&1", "arquitetura || true; true 2>&1")),
    ("tests-ignores-arquitetura", _needs_checks, _replace("tests", "Every part passed", ' && [ "$ARQUITETURA" = "success" ]', "")),
    # skipped, accepted only where SKIPPED_OK says.
    ("tests-accepts-skipped-shards", _needs_checks, _replace("tests", "Every part passed", 'part "$SHARDS"',
                                                              '{ part "$SHARDS" || [ "$SHARDS" = "skipped" ]; }')),
    ("mutation-ok-refuses-skipped", _needs_checks, _replace("mutation-ok", CHECK_MUTATION, ' || [ "$MUTATION" = "skipped" ]', "")),
    # df-n8ac.53: a job a docs-only PR skips loses its condition, or skips when classify failed.
    *[(f"{job}-without-the-docs-condition", _docs_checks, _set(job, None, {"if": None}))
      for job in sorted(DOCS_SKIPPED - {"mutation"})],
    ("tests-shard-only-not-cancelled", _docs_checks, _set("tests-shard", None, {"if": "!cancelled()"})),
    ("tests-shard-only-when-classify-said-false", _docs_checks,
     _set("tests-shard", None, {"if": "!cancelled() && needs.classify.outputs.docs_only == 'false'"})),
    ("testloop-tools-skipped-when-classify-failed", _docs_checks,
     _set("testloop-tools", None, {"if": "needs.classify.result == 'success' && github.event_name != 'push' && needs.classify.outputs.docs_only != 'true'"})),
    ("tests-docs-on-every-run", _docs_checks, _set(DOCS_TESTS, None, {"if": None})),
    # A gate that accepts a skipped part without classify saying docs, or with classify failed, or
    # without tests-docs.
    *[(f"{gate}-{name}", _docs_checks, _replace(gate, GATE_STEP, old, new)) for gate in GATES for name, old, new in [
        ("docs-without-classify-saying-so", 'if [ "$DOCS_ONLY" = "true" ]; then docs=true; fi', "docs=true"),
        ("ignores-a-failed-classify", '[ "$CLASSIFY" = "success" ] || exit 1\n', ""),
        ("docs-without-tests-docs", '[ "$DOCS_TESTS" = "success" ] || { [ "$docs" = false ] && [ "$DOCS_TESTS" = "skipped" ]; }', "true"),
    ]],
    ("tests-accepts-skipped-arquitetura-on-docs", _docs_checks,
     _replace("tests", GATE_STEP, '[ "$ARQUITETURA" = "success" ]', 'part "$ARQUITETURA"')),
    # df-n8ac.65: a job a tested tree skips loses that condition, a job of the Linux chain gains it,
    # or a job skips when classify failed.
    *[(f"{job}-without-the-tested-tree-condition", _tested_checks,
       _set(job, None, {"if": "!cancelled() && needs.classify.outputs.docs_only != 'true'"}))
      for job in sorted(TESTED_SKIPPED)],
    *[(f"{job}-skipped-on-a-tested-tree", _tested_checks, _set(job, None, {
        "if": "!cancelled() && needs.classify.outputs.docs_only != 'true' && needs.classify.outputs.tested_tree != 'true'"}))
      for job in ("tests-shard", "tests-gui", "tests-getfinance")],
    ("sonar-skipped-on-a-tested-tree", _tested_checks, _set("sonar", None, {
        "if": "always() && !cancelled() && needs.classify.outputs.docs_only != 'true' && needs.classify.outputs.tested_tree != 'true'"})),
    ("testloop-tools-skipped-when-tested-tree-is-not-false", _tested_checks, _set("testloop-tools", None, {
        "if": "!cancelled() && github.event_name != 'push' && needs.classify.outputs.docs_only != 'true' && needs.classify.outputs.tested_tree != 'false'"})),
    # df-n8ac.52.1: testloop-tools skips when classify did not say testloop=false, never runs on a
    # testloop=false PR, or loses another condition.
    ("testloop-tools-skipped-when-classify-failed-testloop", _testloop_checks, _set("testloop-tools", None, {
        "if": "needs.classify.outputs.testloop == 'true' && !cancelled() && github.event_name != 'push' && needs.classify.outputs.docs_only != 'true'"})),
    ("testloop-tools-without-the-testloop-condition", _testloop_checks, _set("testloop-tools", None, {
        "if": "!cancelled() && github.event_name != 'push' && needs.classify.outputs.docs_only != 'true'"})),
    ("testloop-tools-skipped-by-stale-outputs-of-a-failed-classify", _testloop_checks, _set("testloop-tools", None, {
        "if": "!cancelled() && github.event_name != 'push' && needs.classify.outputs.docs_only != 'true' && needs.classify.outputs.testloop != 'false'"})),
    ("testloop-tools-skipped-when-classify-did-not-succeed", _testloop_checks, _set("testloop-tools", None, {
        "if": "needs.classify.result == 'success' && github.event_name != 'push' && needs.classify.outputs.docs_only != 'true' && needs.classify.outputs.testloop != 'false'"})),
    # df-n8ac.60.1: each GetFinance job skips when classify did not say getfinance=false, never skips on a
    # getfinance=false PR, or loses another condition; a gate accepts a skipped part it should not.
    *[(f"{job}-skipped-when-classify-did-not-succeed-getfinance", _getfinance_checks, _set(job, None, {"if": cond}))
      for job, cond in [
          ("tests-getfinance", "needs.classify.result == 'success' && needs.classify.outputs.docs_only != 'true' && needs.classify.outputs.getfinance != 'false'"),
          ("tests-getfinance-windows", "needs.classify.result == 'success' && needs.classify.outputs.docs_only != 'true' && needs.classify.outputs.tested_tree != 'true' && needs.classify.outputs.getfinance != 'false'"),
          ("orders-getfinance", "needs.classify.result == 'success' && github.event_name != 'push' && needs.classify.outputs.docs_only != 'true' && needs.classify.outputs.getfinance != 'false'"),
      ]],
    *[(f"{job}-without-the-getfinance-condition", _getfinance_checks, _set(job, None, {"if": cond}))
      for job, cond in [
          ("tests-getfinance", "!cancelled() && needs.classify.outputs.docs_only != 'true'"),
          ("tests-getfinance-windows", "!cancelled() && needs.classify.outputs.docs_only != 'true' && needs.classify.outputs.tested_tree != 'true'"),
          ("orders-getfinance", "!cancelled() && github.event_name != 'push' && needs.classify.outputs.docs_only != 'true'"),
      ]],
    *[(f"{job}-getfinance-written-as-equals-true", _getfinance_checks, _set(job, None, {"if": cond}))
      for job, cond in [
          ("tests-getfinance", "!cancelled() && needs.classify.outputs.docs_only != 'true' && (needs.classify.result != 'success' || needs.classify.outputs.getfinance == 'true')"),
          ("tests-getfinance-windows", "!cancelled() && needs.classify.outputs.docs_only != 'true' && needs.classify.outputs.tested_tree != 'true' && (needs.classify.result != 'success' || needs.classify.outputs.getfinance == 'true')"),
          ("orders-getfinance", "!cancelled() && github.event_name != 'push' && needs.classify.outputs.docs_only != 'true' && (needs.classify.result != 'success' || needs.classify.outputs.getfinance == 'true')"),
      ]],
    *[(f"{job}-getfinance-skipped-by-stale-outputs-of-a-failed-classify", _getfinance_checks, _set(job, None, {"if": cond}))
      for job, cond in [
          ("tests-getfinance", "!cancelled() && needs.classify.outputs.docs_only != 'true' && needs.classify.outputs.getfinance != 'false'"),
          ("tests-getfinance-windows", "!cancelled() && needs.classify.outputs.docs_only != 'true' && needs.classify.outputs.tested_tree != 'true' && needs.classify.outputs.getfinance != 'false'"),
          ("orders-getfinance", "!cancelled() && github.event_name != 'push' && needs.classify.outputs.docs_only != 'true' && needs.classify.outputs.getfinance != 'false'"),
      ]],
    *[(f"{gate}-accepts-skipped-getfinance-without-classify-saying-false", _getfinance_checks,
       _replace(gate, GATE_STEP, '[ "$GETFINANCE_PATHS" = "false" ] && [ "$1" = "skipped" ]', '[ "$1" = "skipped" ]'))
      for gate in GATES],
    *[(f"{gate}-accepts-skipped-getfinance-when-not-true", _getfinance_checks,
       _replace(gate, GATE_STEP, '[ "$GETFINANCE_PATHS" = "false" ]', '[ "$GETFINANCE_PATHS" != "true" ]'))
      for gate in GATES],
    ("tests-accepts-skipped-orders-getfinance-without-classify-saying-false", _getfinance_checks,
     _replace("tests", GATE_STEP, 'untouched "$ORDERS_GETFINANCE"', '[ "$ORDERS_GETFINANCE" = "skipped" ]')),
    # df-n8ac.60.2: tests-gui skips when classify did not say gui=false, never skips on a gui=false PR, or
    # loses another condition; the gate accepts a skipped GUI part it should not.
    *[(f"tests-gui-{name}", _gui_checks, _set("tests-gui", None, {"if": cond})) for name, cond in [
        ("skipped-when-classify-did-not-succeed",
         "needs.classify.result == 'success' && needs.classify.outputs.docs_only != 'true' && needs.classify.outputs.gui != 'false'"),
        ("without-the-gui-condition", "!cancelled() && needs.classify.outputs.docs_only != 'true'"),
        ("gui-written-as-equals-true",
         "!cancelled() && needs.classify.outputs.docs_only != 'true' && (needs.classify.result != 'success' || needs.classify.outputs.gui == 'true')"),
        ("skipped-by-stale-outputs-of-a-failed-classify",
         "!cancelled() && needs.classify.outputs.docs_only != 'true' && needs.classify.outputs.gui != 'false'"),
    ]],
    ("tests-accepts-skipped-gui-without-classify-saying-false", _gui_checks,
     _replace("tests", GATE_STEP, '[ "$GUI_PATHS" = "false" ] && [ "$1" = "skipped" ]', '[ "$1" = "skipped" ]')),
    ("tests-accepts-skipped-gui-when-not-true", _gui_checks,
     _replace("tests", GATE_STEP, '[ "$GUI_PATHS" = "false" ]', '[ "$GUI_PATHS" != "true" ]')),
    # df-8x0m.23.8.3: apk-ninho skips when classify did not say android=false, never skips on an android=false
    # PR, or loses another condition; the gate accepts a skipped APK part it should not.
    *[(f"apk-ninho-{name}", _android_checks, _set("apk-ninho", None, {"if": cond})) for name, cond in [
        ("skipped-when-classify-did-not-succeed",
         "needs.classify.result == 'success' && needs.classify.outputs.docs_only != 'true' && needs.classify.outputs.tested_tree != 'true' && needs.classify.outputs.android != 'false'"),
        ("without-the-android-condition",
         "!cancelled() && needs.classify.outputs.docs_only != 'true' && needs.classify.outputs.tested_tree != 'true'"),
        ("android-written-as-equals-true",
         "!cancelled() && needs.classify.outputs.docs_only != 'true' && needs.classify.outputs.tested_tree != 'true' && (needs.classify.result != 'success' || needs.classify.outputs.android == 'true')"),
        ("skipped-by-stale-outputs-of-a-failed-classify",
         "!cancelled() && needs.classify.outputs.docs_only != 'true' && needs.classify.outputs.tested_tree != 'true' && needs.classify.outputs.android != 'false'"),
    ]],
    ("tests-accepts-skipped-apk-without-classify-saying-false", _android_checks,
     _replace("tests", GATE_STEP, '[ "$ANDROID_PATHS" = "false" ] && [ "$1" = "skipped" ]', '[ "$1" = "skipped" ]')),
    ("tests-accepts-skipped-apk-when-not-true", _android_checks,
     _replace("tests", GATE_STEP, '[ "$ANDROID_PATHS" = "false" ]', '[ "$ANDROID_PATHS" != "true" ]')),
    # df-n8ac.60.3: each of the two jobs skips when classify did not say smoke=false, never skips on a
    # smoke=false PR, or loses another condition; they take different rules; a gate accepts a skip it should not.
    *[(f"{job}-{name}", _smoke_checks, _set(job, None, {"if": cond.replace("!cancelled() &&", SMOKE_START[job])})) for job in sorted(SMOKE_JOBS) for name, cond in [
        ("skipped-when-classify-did-not-succeed",
         "!cancelled() && needs.classify.outputs.docs_only != 'true' && needs.classify.outputs.tested_tree != 'true' && needs.classify.result == 'success' && needs.classify.outputs.smoke != 'false'"),
        ("without-the-smoke-condition", "!cancelled() && needs.classify.outputs.docs_only != 'true' && needs.classify.outputs.tested_tree != 'true'"),
        ("smoke-written-as-equals-true",
         "!cancelled() && needs.classify.outputs.docs_only != 'true' && needs.classify.outputs.tested_tree != 'true' && (needs.classify.result != 'success' || needs.classify.outputs.smoke == 'true')"),
        ("skipped-by-stale-outputs-of-a-failed-classify",
         "!cancelled() && needs.classify.outputs.docs_only != 'true' && needs.classify.outputs.tested_tree != 'true' && needs.classify.outputs.smoke != 'false'"),
    ]],
    # The smoke without the need of telas-ninho's success and without the smoke clause: it runs where telas-ninho was skipped.
    ("windows-smoke-runs-where-telas-ninho-is-skipped", _smoke_checks, _set("windows-smoke", None, {
        "if": "!cancelled() && needs.classify.outputs.docs_only != 'true' && needs.classify.outputs.tested_tree != 'true'"})),
    *[(f"{gate}-accepts-skipped-smoke-part-without-classify-saying-false", _smoke_checks,
       _replace(gate, GATE_STEP, '[ "$SMOKE_PATHS" = "false" ] && [ "$1" = "skipped" ]', '[ "$1" = "skipped" ]'))
      for gate in GATES],
    *[(f"{gate}-accepts-skipped-smoke-part-when-not-true", _smoke_checks,
       _replace(gate, GATE_STEP, '[ "$SMOKE_PATHS" = "false" ]', '[ "$SMOKE_PATHS" != "true" ]'))
      for gate in GATES],
    ("windows-smoke-skipped-when-classify-failed", _tested_checks, _set("windows-smoke", None, {
        "if": "needs.classify.result == 'success' && needs.classify.outputs.tested_tree != 'true'"})),
    # A gate that accepts a skipped part without classify saying tested tree, or a part of the Linux chain skipped.
    # df-n8ac.77: a job every push skips loses its push condition; a gate accepts a skipped part
    # of a push that only a tested tree may skip.
    *[(f"{job}-without-the-push-condition", _tested_checks,
       _set(job, None, {"if": "!cancelled() && needs.classify.outputs.docs_only != 'true'" + (
           " && (needs.classify.result != 'success' || needs.classify.outputs.testloop != 'false')" if job == "testloop-tools" else "")}))
      for job in sorted(PUSH_SKIPPED)],
    ("tests-accepts-skipped-telas-ninho-on-an-untested-push", _tested_checks,
     _replace("tests", GATE_STEP, 'again "$TELAS"', 'pushed "$TELAS"')),
    ("tests-accepts-skipped-orders-on-a-pull-request", _tested_checks,
     _replace("tests", GATE_STEP, 'pushed "$ORDERS"', 'part "$ORDERS" || [ "$ORDERS" = "skipped" ]')),
    ("tests-tested-without-classify-saying-so", _tested_checks,
     _replace("tests", GATE_STEP, 'if [ "$TESTED_TREE" = "true" ]; then tested=true; fi', "tested=true")),
    ("tests-windows-tested-without-classify-saying-so", _tested_checks,
     _replace("tests-windows", GATE_STEP, 'if [ "$TESTED_TREE" = "true" ]; then tested=true; fi', "tested=true")),
    ("tests-tested-when-not-false", _tested_checks,
     _replace("tests", GATE_STEP, 'if [ "$TESTED_TREE" = "true" ]', 'if [ "$TESTED_TREE" != "false" ]')),
    *[(f"tests-accepts-skipped-{part}-on-a-tested-tree", _tested_checks,
       _replace("tests", GATE_STEP, f'part "${part}"', f'again "${part}"'))
      for part in ("SHARDS", "GUI", "GETFINANCE")],
    ("tests-windows-ignores-a-failed-classify-on-a-tested-tree", _tested_checks,
     _replace("tests-windows", GATE_STEP, '[ "$CLASSIFY" = "success" ] || exit 1\n', "")),
    # classify's commands and env, pinned.
    ("tree-run-defaults-to-tested", _classify_checks,
     _replace(CLASSIFY, TREE_STEP, '>> "$GITHUB_OUTPUT"',
              '|| echo tested_tree=true >> "$GITHUB_OUTPUT"')),
    ("tree-run-reads-the-event-inline", _classify_checks,
     _replace(CLASSIFY, TREE_STEP, '"$EVENT"', '"${{ github.event_name }}"')),
    ("tree-env-another-repo", _classify_checks, lambda jobs: _step(jobs, CLASSIFY, TREE_STEP)["env"].update(REPO="${{ github.event.pull_request.head.repo.full_name }}")),
    ("tree-step-skipped-on-a-pr", _classify_checks,
     _set(CLASSIFY, TREE_STEP, {"if": "github.event_name == 'push'"})),
    ("tested-tree-output-from-elsewhere", _classify_checks,
     lambda jobs: jobs[CLASSIFY]["outputs"].update(tested_tree="${{ github.event_name == 'push' }}")),
    ("classify-reading-actions-not-checks", _classify_checks,
     _set(CLASSIFY, None, {"permissions": {"contents": "read", "actions": "read"}})),
    ("classify-without-a-timeout", _classify_checks, _set(CLASSIFY, None, {"timeout-minutes": None})),
    ("head-tree-output-from-elsewhere", _classify_checks,
     lambda jobs: jobs[CLASSIFY]["outputs"].update(head_tree="${{ github.event_name == 'pull_request' }}")),
    ("marker-on-every-run", _tested_checks, _set(MARKER, None, {"if": "always()"})),
    ("marker-when-head-tree-is-not-false", _tested_checks,
     _set(MARKER, None, {"if": "!cancelled() && needs.classify.outputs.head_tree != 'false'"})),
    ("marker-on-the-tested-tree", _tested_checks,
     _set(MARKER, None, {"if": "needs.classify.outputs.tested_tree == 'true'"})),
    ("marker-pinned-if", _classify_checks, _set(MARKER, None, {"if": "needs.classify.outputs.head_tree != 'false'"})),
    ("marker-with-a-token", _classify_checks, _set(MARKER, None, {"permissions": {"checks": "write"}})),
    ("a-job-needs-the-marker", _classify_checks, lambda jobs: jobs["testloop-tools"].update(needs=["classify", MARKER])),
    ("classify-with-a-write-token", _classify_checks,
     _set(CLASSIFY, None, {"permissions": {"contents": "read", "actions": "write"}})),
    ("paths-run-defaults-to-docs", _classify_checks,
     _replace(CLASSIFY, "Classify the changed paths", '>> "$GITHUB_OUTPUT"', '|| echo docs_only=true >> "$GITHUB_OUTPUT"')),
    # The bugs df-g2ot injected.
    ("pick-not-gated", _needs_checks,
     _replace("mutation-ok", CHECK_MUTATION, '[ "$PICK" = "success" ] || exit 1', '[ "$PICK" = "success" ] || echo')),
    ("mutation-not-gated", _needs_checks,
     _replace("mutation-ok", CHECK_MUTATION, '[ "$MUTATION" = "skipped" ] || exit 1', '[ "$MUTATION" = "skipped" ] || echo')),
    ("tee-without-pipefail", _command_checks, _set("mutation-ok", GATE, {"shell": None})),
    # df-qn1u.1: a command that fails under -e before the pipe no longer hides the lost pipefail.
    ("tee-without-pipefail-after-a-command", _command_checks, _tee_after_a_command),
    # df-5tn0: a `uses:` step that is the gate, skipped.
    ("gitleaks-if-false", _work_checks, _set("leak-scan", "gitleaks", {"if": False})),
    ("sonar-scan-if-false", _work_checks, _set("sonar", "SonarQube Cloud scan", {"if": False})),
    ("sonar-scan-without-a-token", _work_checks, _set("sonar", "SonarQube Cloud scan", {"if": "env.SONAR_TOKEN == ''"})),
    ("sonar-scan-not-on-a-pr", _work_checks, _set("sonar", "SonarQube Cloud scan", {"if": "github.event_name != 'pull_request'"})),
    # df-8x0m.23.38: the drawing diff of the report job.
    ("drawing-without-the-parent-check", _drawing_checks, _replace("report", DRAWING_STEP, "git rev-parse --verify --quiet 'HEAD^1' > /dev/null\n", "")),
    ("drawing-swallows-a-failure", _drawing_checks, _replace("report", DRAWING_STEP, "> report/desenho.md", "> report/desenho.md || true")),
    ("drawing-without-pipefail", _drawing_checks, _set("report", DRAWING_STEP, {"shell": None})),
    ("drawing-at-depth-1", _drawing_checks, lambda jobs: jobs["report"]["steps"][0].pop("with")),
    ("drawing-comment-skipped-after-a-failed-diff", _drawing_checks, _set("report", COMMENT_STEP, {"if": None})),
    ("drawing-outcome-not-passed", _drawing_checks, lambda jobs: _step(jobs, "report", COMMENT_STEP)["env"].pop("DESENHO")),
    ("drawing-comment-on-a-cancelled-run", _drawing_checks, _set("report", COMMENT_STEP, {"if": "always()"})),
]


@pytest.mark.parametrize(
    ("check", "inject"),
    [pytest.param(check, inject, id=name, marks=[needs_bash, needs_git] if check in (_needs_checks, _command_checks, _drawing_checks, _docs_checks, _testloop_checks, _getfinance_checks, _gui_checks, _smoke_checks, _android_checks) else [])
     for name, check, inject in LOOPHOLES],
)
def test_the_checks_catch_each_loophole(check, inject):
    jobs = _jobs()
    inject(jobs)
    assert check(jobs) != []


@pytest.mark.parametrize(
    ("expr", "expected"),
    [
        ("success() || failure()", True),
        ("failure() || success()", True),
        ("github.event_name == 'pull_request' || github.event_name == 'push'", True),
        ("success() && (github.event_name == 'push' || github.event_name == 'pull_request')", True),
        ("github.event_name != 'pull_request' && always()", False),
        ("!(env.GATE == 'TRUE') || cancelled()", False),
        ("env.GATE && 'x'", "x"),
        ("'' || env.GATE", "true"),
        ("'it''s' == 'it''s'", True),
    ],
)
def test_an_expression_evaluates_as_github_does(expr, expected):
    names = {"github.event_name": "pull_request", "env.GATE": "true"}
    assert _Expression(expr, names, RUNNING).value() == expected


@pytest.mark.parametrize(
    "expr",
    ["github.actor != 'renovate[bot]'", "!github.event.pull_request.draft", "null == ''", "env.GATE == true",
     "always(", "success() success()", "env.GATE == 'true' &&", "hashFiles('x')"],
)
def test_an_expression_the_test_cannot_evaluate_fails_loudly(expr):
    names = {"github.event_name": "pull_request", "env.GATE": "true"}
    with pytest.raises(ValueError):
        _condition(expr, names, RUNNING)


@needs_bash
@pytest.mark.parametrize("event", ["push", "pull_request"])
def test_main_leaves_the_testloop_out_of_coverage_and_the_pr_judges_it(event, tmp_path):
    """df-7gfec: testloop-tools runs on a PR only, so on a push the scan adds scripts/testloop/** to the
    file's coverage exclusions (main must not fail what the PR passed); a PR scans with the file's list."""
    sonar = _jobs()["sonar"]
    step = next(s for s in sonar["steps"] if s.get("id") == "excl")
    scan = next(s for s in sonar["steps"] if s.get("name") == "SonarQube Cloud scan")
    assert sonar["steps"].index(step) < sonar["steps"].index(scan)
    assert "${{ steps.excl.outputs.arg }}" in scan["with"]["args"]
    shutil.copy(CI.parents[2] / "sonar-project.properties", tmp_path)
    out = tmp_path / "output"
    r = subprocess.run(["bash", "-e", "-c", step["run"]], cwd=tmp_path,
                       env={**os.environ, "GITHUB_OUTPUT": str(out), "GITHUB_EVENT_NAME": event},
                       capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stderr
    if event == "pull_request":
        assert not out.exists()
        return
    excluded = out.read_text(encoding="utf-8").strip().removeprefix("arg=-Dsonar.coverage.exclusions=").split(",")
    in_file = next(line.split("=", 1)[1] for line in (tmp_path / "sonar-project.properties").read_text(encoding="utf-8").splitlines()
                   if line.startswith("sonar.coverage.exclusions=")).split(",")
    assert excluded == [*in_file, "scripts/testloop/**"]


@needs_bash
@pytest.mark.parametrize("system", ["linux", "windows"])
def test_a_merge_that_finds_no_durations_does_not_fail_the_job(system, tmp_path):
    """A docs-only run, a push of a tested tree (no Windows shard) and a run whose shards wrote nothing
    leave no artifact: the script exits 1 and the step must still pass, with no `merged` output. A plain
    `run:` of the script would fail the job."""
    step = next(s for s in _jobs()["durations"]["steps"] if s.get("id") == system)
    (tmp_path / "scripts").mkdir()
    shutil.copy(CI.parents[2] / "scripts" / "ci_durations.py", tmp_path / "scripts")
    out = tmp_path / "output"
    r = subprocess.run(["bash", "-e", "-c", step["run"]], cwd=tmp_path, env={**os.environ, "GITHUB_OUTPUT": str(out)},
                       capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stderr
    assert not out.exists() or "merged" not in out.read_text(encoding="utf-8")
    shard = tmp_path / "durations" / f"durations-{system}-1"
    shard.mkdir(parents=True)
    (shard / ".test_durations").write_text('{"tests/t.py::a": 1.0}', encoding="utf-8")
    r = subprocess.run(["bash", "-e", "-c", step["run"]], cwd=tmp_path, env={**os.environ, "GITHUB_OUTPUT": str(out)},
                       capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stderr
    assert out.read_text(encoding="utf-8").strip() == "merged=true"


@pytest.mark.parametrize(
    ("workflow_shell", "job", "step", "expected"),
    [
        (None, {"runs-on": "ubuntu-latest"}, {}, SHELLS["default"]),
        ("bash", {"runs-on": "ubuntu-latest"}, {}, SHELLS["bash"]),
        ("bash", {"runs-on": "windows-latest"}, {}, SHELLS["bash"]),
        ("bash", {"runs-on": "ubuntu-latest", "defaults": {"run": {"shell": "pwsh"}}}, {}, None),
        ("pwsh", {"runs-on": "ubuntu-latest"}, {"shell": "bash"}, SHELLS["bash"]),
        ("pwsh", {"runs-on": "ubuntu-latest"}, {}, None),
        (None, {"runs-on": "windows-latest"}, {}, None),
        (None, {"runs-on": "Windows-2025"}, {}, None),
        (None, {"runs-on": "${{ matrix.os }}", "strategy": {"matrix": {"os": ["ubuntu-latest", "windows-latest"]}}}, {}, None),
        (None, {"runs-on": "${{ matrix.os }}", "strategy": {"matrix": {"os": ["ubuntu-latest", "ubuntu-24.04"]}}}, {}, SHELLS["default"]),
        (None, {"runs-on": "${{ inputs.runner }}"}, {}, None),
    ],
)
def test_a_step_runs_in_the_shell_its_step_job_workflow_or_runner_gives(workflow_shell, job, step, expected):
    workflow = {"jobs": {"job": job}} | ({"defaults": {"run": {"shell": workflow_shell}}} if workflow_shell else {})
    assert _shell(_with_workflow_defaults(workflow)["job"], step) == expected


@pytest.mark.parametrize(("name", "shards"), [("tests-shard", 2), ("tests-windows-shard", 4)])
def test_a_sharded_job_names_lists_and_splits_by_the_same_number_of_shards(name, shards):
    """df-n8ac.52.2: the job's name, its matrix and pytest-split's --splits say one count; a matrix
    shorter than --splits would leave a group of tests that no job runs."""
    job = _jobs()[name]
    runs = " ".join(step.get("run", "") for step in job["steps"])
    assert job["name"] == f"{name} (${{{{ matrix.shard }}}}/{shards})"
    assert job["strategy"]["matrix"]["shard"] == list(range(1, shards + 1))
    assert re.findall(r"--splits (\d+)", runs) == [str(shards)]


def test_windows_smoke_packs_the_build_of_telas_ninho_and_never_runs_without_it():
    """Prod's screens are built on Linux (deploy.sh, in WSL), so the smoke downloads the artifact
    telas-ninho uploads, and runs only when telas-ninho succeeded (else tests-windows reads it as red)."""
    jobs = _jobs()
    smoke, telas = jobs["windows-smoke"], jobs["telas-ninho"]
    assert "telas-ninho" in smoke["needs"]
    assert "needs.telas-ninho.result == 'success'" in smoke["if"]
    upload = [s["with"] for s in telas["steps"] if s.get("with", {}).get("name") == "telas-dist"]
    assert upload
    assert (upload[0]["if-no-files-found"], upload[0]["path"]) == ("error", "ninho/telas/dist")
    download = [s["with"] for s in smoke["steps"] if str(s.get("uses", "")).startswith("actions/download-artifact")]
    assert [(d["name"], d["path"]) for d in download] == [("telas-dist", "ninho/telas/dist")]
    assert not any("npm" in str(s.get("run", "")) or "setup-node" in str(s.get("uses", "")) for s in smoke["steps"])


def test_no_job_runs_apt_get_and_the_qt_jobs_take_the_libraries_from_the_cache():
    """df-n8ac.58: `apt-get update` took from 6 s to over 4 minutes per job. The Qt libraries come from
    the composite action, which keeps their .deb files in a cache keyed by the runner image."""
    jobs = _jobs()
    assert [name for name, job in jobs.items() for step in job["steps"] if "apt-get" in step.get("run", "")] == []
    uses = {name for name, job in jobs.items() for step in job["steps"] if step.get("uses") == "./.github/actions/qt-libs"}
    assert uses == {"tests-shard", "tests-gui", "orders", "tests-ninho"}
    action = yamlio.load((CI.parent.parent / "actions" / "qt-libs" / "action.yml").read_text(encoding="utf-8"))
    cache, install = action["runs"]["steps"][1], action["runs"]["steps"][2]
    assert cache["uses"].startswith("actions/cache@")
    assert "ImageVersion" in action["runs"]["steps"][0]["run"]
    assert "dpkg -i" in install["run"]
    assert 'if [ "$HIT" != "true" ]' in install["run"]

