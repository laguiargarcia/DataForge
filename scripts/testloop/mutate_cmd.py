"""`mutate`: mutation testing of one module with mutmut, run on a throwaway copy.

This is the only file that knows the mutation tool. Everything the tool needs
(its config, its `mutants/` directory) lives in the temporary copy.

`--shard I/N` mutates only the I-th of N parts of the module (df-n8ac.32): its top-level functions
and methods, split by line count, so N CI jobs share a big target and `gate` sums them. With
`--costs FILE` (df-n8ac.39) the split weighs each function by the seconds its mutants took in the last
full run (scripts/testloop/costs.py builds the file from the results' `function_seconds`), and
affected.py packs the CI jobs from the same weights (`cost_weights`).

`--cache-dir DIR` (df-n8ac.38) keeps mutmut's verdicts between runs. A run tests again every mutant of
a function whose text changed, comments included (every one when the pytest arguments or the list of
test files change), and reuses the others' verdicts: a killed one always; a survived, timed-out or
no-tests one only while every test file of the target has the bytes it had when the cache was written
(df-n8ac.44), since a changed or added test may kill it. No verdict is reused when the [tool.mutmut]
config the run writes (process_isolation, timeout_multiplier, pytest arguments, test list) is not the
one the cache was written under (df-n8ac.48). A reused verdict stays through any other change
outside its function: a weakened test (for a killed one), the module's constants or imports, a function
it calls (in this module or another), a base class, the files in `copy`, conftest.py, `env` in
testloop.toml. The full run of main, which starts from no cache, audits those (df-n8ac.35).

mutmut's stats (which tests reach which function) are restored only while every function has the text
and every test file the bytes they had in the cache; otherwise mutmut collects them anew. From restored
stats it collects only for tests with a new name, so a new function would be linked to new tests alone
(df-2dlq), and an old test edited to reach another function would stay unlinked from it (df-g4qq). A
file in `copy` that starts calling the module is not seen: main's full run audits that too.
"""

import ast
import hashlib
import json
import os
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

from common import (
    Config, ToolError, costs_or_empty, mutation_score, pytest_args, resolve_tests, result_path, shard_count,
    source_sha, test_env, write_result,
)

TOOL = "mutmut"
DEFAULT_BUDGET_SECONDS = 900
# A run longer than this keeps the PR waiting: the target should be split into more shards.
SLOW_SECONDS = 240
WHOLE = (1, 1)

# mutmut 3's names (mutmut/utils/format_utils.py): a top-level function's mutants are
# <module>.x_<name>__mutmut_<n>, a method's <module>.xǁ<Class>ǁ<name>__mutmut_<n>.
CLASS_SEPARATOR = "ǁ"
MUTANT_INFIX = "__mutmut_"
# What `mutmut run <names>` says (an assert) when no mutant matches the names.
NOTHING_MATCHES = "Filtered for specific mutants, but nothing matches"
# A name no mutant has: `mutmut run PROBE` writes the mutants and merges the cached verdicts, then
# stops at NOTHING_MATCHES before testing any (df-n8ac.38).
PROBE = "testloop-cache-probe"

# What the cache keeps of mutmut's mutants/ (df-n8ac.38): its stats (which tests reach which
# function, their durations; restored only while no function or test file changed, df-2dlq) and a
# .meta per mutated file (each mutant's verdict, each function's hash). Both name files relative to the copy, so they move to a new copy. The mutant sources are left
# out: mutmut writes them anew, and one newer than its source would make mutmut skip the hash check.
MUTANTS = "mutants"
STATS_FILE = "mutmut-stats.json"
META_SUFFIX = ".meta"
# Beside them, the hash of each mutated function's text when its verdicts were found. mutmut keeps a
# verdict by mutant name while the function's AST hash holds, and that hash ignores comments: a
# `# pragma: no mutate` renumbers a function's mutants under the same hash, and a mutant would take
# the verdict of the one that had its number. Every mutant of a function whose text differs is tested
# again, named one by one (the .meta is never rewritten).
TEXTS_FILE = "testloop-function-text.json"
# And the hash of each test file of the target (the list mutmut runs): while none changed, a survived,
# timed-out or no-tests verdict of a function with the same text is reused too (df-n8ac.44).
TESTS_FILE = "testloop-test-files.json"
# And the [tool.mutmut] config the verdicts were found under (df-n8ac.48). mutmut keeps every verdict
# through a new process_isolation, and through a new timeout_multiplier all but the timeouts: a cache
# found under another config is not restored at all, so every mutant is tested again.
CONFIG_FILE = "testloop-tool-config.json"

# mutmut statuses we know how to classify.
KILLED, SURVIVED = "killed", "survived"
TIMEOUT = "timeout"
NO_TESTS = "no tests"
NOT_TESTED = (NO_TESTS, "not checked")
# The verdicts a test change can turn: reused only while the test files are the same.
TEST_BOUND = (SURVIVED, TIMEOUT, NO_TESTS)


class BudgetExceeded(Exception):
    pass


def state_files(mutants: Path) -> list[Path]:
    """The files of mutmut's state under `mutants`, relative to it."""
    if not mutants.is_dir():
        return []
    return sorted(
        p.relative_to(mutants) for p in mutants.rglob("*")
        if p.is_file() and (p.name == STATS_FILE or p.name.endswith(META_SUFFIX))
    )


def _copy_state(src: Path, dest: Path) -> int:
    files = state_files(src)
    for rel in files:
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / rel, dest / rel)
    return len(files)


class Cached(NamedTuple):
    """What a restored cache's verdicts were found on, for the module."""
    texts: dict[str, str]          # function key -> text hash ({} when not recorded)
    tests: dict[str, str] | None   # test file -> hash (None when not recorded)


def _recorded(mutants: Path, name: str, module: str):
    try:
        return json.loads((mutants / name).read_text(encoding="utf-8")).get(module)
    except FileNotFoundError:
        return None


def restore_cache(cache_dir: Path, copy: Path, module: str, tool_config: str,  # noqa: PLR0913 -- the cache's key and what the run has now
                  texts: dict[str, str] | None = None, tests: dict[str, str] | None = None) -> Cached | None:
    """Put the cached state into the copy's mutants/ and return the module's function texts and test
    files it was found on; None, with nothing restored, when the cache holds no state or its verdicts
    were found under another tool config (or none recorded). When `texts` (the module's function texts
    now) has a function the cache lacks or has with another text, or `tests` (the test files' hashes now)
    is not what the cache recorded, only the .meta files are restored, not the stats: mutmut would
    collect stats only for tests with a new name, so a new function, or one an edited old test now
    reaches, would miss tests that reach it and its mutants would survive (df-2dlq, df-g4qq)."""
    mutants = cache_dir / MUTANTS
    if _recorded(mutants, CONFIG_FILE, module) != tool_config or _copy_state(mutants, copy / MUTANTS) == 0:
        return None
    cached = Cached(_recorded(mutants, TEXTS_FILE, module) or {}, _recorded(mutants, TESTS_FILE, module))
    new_texts = texts is not None and any(cached.texts.get(function) != text for function, text in texts.items())
    if new_texts or (tests is not None and cached.tests != tests):
        (copy / MUTANTS / STATS_FILE).unlink(missing_ok=True)   # mutmut collects the stats anew
    return cached


def save_cache(copy: Path, cache_dir: Path, module: str, texts: dict[str, str], tests: dict[str, str],  # noqa: PLR0913 -- one argument per record the cache keeps
               tool_config: str) -> None:
    """Replace the cache with the copy's state, the module's function texts, its test files' hashes
    and the tool config: written beside it, then renamed into place, so a run cut short leaves the old cache whole."""
    current, new, old = (cache_dir / name for name in (MUTANTS, MUTANTS + ".new", MUTANTS + ".old"))
    for leftover in (new, old):
        shutil.rmtree(leftover, ignore_errors=True)
    new.mkdir(parents=True)
    _copy_state(copy / MUTANTS, new)
    for name, record in ((TEXTS_FILE, texts), (TESTS_FILE, tests), (CONFIG_FILE, tool_config)):
        (new / name).write_text(json.dumps({module: record}, indent=2, sort_keys=True), encoding="utf-8")
    if current.exists():
        current.rename(old)
    new.rename(current)
    shutil.rmtree(old, ignore_errors=True)


def _functions(source: str):
    """mutmut's key of each function it can mutate (top-level functions and the methods of
    top-level classes) with its node; a name defined twice comes twice."""
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)
    for node in ast.parse(source).body:
        if isinstance(node, functions):
            yield f"x_{node.name}", node
        elif isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, functions):
                    yield f"x{CLASS_SEPARATOR}{node.name}{CLASS_SEPARATOR}{item.name}", item


def function_weights(source: str) -> dict[str, int]:
    """Each function key, weighted by its number of lines."""
    weights: dict[str, int] = {}
    for key, node in _functions(source):
        weights[key] = weights.get(key, 0) + node.end_lineno - node.lineno + 1
    return weights


def cost_weights(source: str, measured: dict | None = None) -> dict[str, float]:
    """Each function key weighted by the seconds its mutants took (`measured`: the module's entry in
    the costs file, df-n8ac.39). A function the measure lacks (new since, or never run to the end)
    weighs its lines times the module's median seconds per line; a module with no measured second
    weighs lines alone, as without costs. The one weighing of mutate's split and affected's packing."""
    lines = function_weights(source)
    seconds = (measured or {}).get("functions", {})
    known = {key: seconds[key] for key in lines if key in seconds}
    if not any(known.values()):
        return dict(lines)
    rate = statistics.median(known[key] / lines[key] for key in known)
    return {key: known.get(key, lines[key] * rate) for key in lines}


def function_seconds(copy: Path, module: str, keys: set[str]) -> dict[str, float]:
    """The seconds mutmut spent on the mutants of each of `keys` (durations_by_key in the module's
    .meta, mutmut/mutation/data.py). A function without mutants took 0 s; one with a mutant left
    without a verdict (a partial run) has no measure; a verdict without a run (no tests) adds 0."""
    try:
        meta = json.loads((copy / MUTANTS / (module + META_SUFFIX)).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    durations = meta.get("durations_by_key", {})
    seconds = dict.fromkeys(keys, 0.0)
    unfinished = set()
    for mutant, exit_code in meta.get("exit_code_by_key", {}).items():
        function = function_of(mutant)
        if function not in seconds:
            continue
        if exit_code is None:
            unfinished.add(function)
        else:
            seconds[function] += durations.get(mutant, 0)
    return {key: round(value, 3) for key, value in sorted(seconds.items()) if key not in unfinished}


def function_texts(source: str) -> dict[str, str]:
    """Each function key with a hash of its lines, decorators and comments included."""
    lines = source.splitlines(keepends=True)
    texts: dict[str, str] = {}
    for key, node in _functions(source):
        start = min([node.lineno, *(d.lineno for d in node.decorator_list)])
        texts[key] = texts.get(key, "") + "".join(lines[start - 1:node.end_lineno])
    return {key: "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest() for key, text in texts.items()}


def test_hashes(repo: Path, tests: list[str]) -> dict[str, str]:
    """Each test file (repo-relative, as resolve_tests gives them) with the hash of its bytes."""
    return {test: source_sha(Path(repo) / test) for test in tests}


def reusable(status: str, *, same_text: bool, same_tests: bool) -> bool:
    """Whether a cached verdict stands: never for a function whose text changed; a killed one through
    a test change; a survived, timed-out or no-tests one only while the test files (test_files: the
    tests and their copied helpers) are the same."""
    return same_text and (status == KILLED or (same_tests and status in TEST_BOUND))


def partition(weights: dict[str, float], n: int) -> list[list[str]]:
    """Split the keys in n shards of near-equal weight: heaviest first (ties by name), each to
    the lightest shard so far (ties to the lowest index). Every key lands in exactly one shard."""
    shards: list[list[str]] = [[] for _ in range(n)]
    loads = [0.0] * n
    for key in sorted(weights, key=lambda k: (-weights[k], k)):
        lightest = min(range(n), key=lambda i: (loads[i], i))
        shards[lightest].append(key)
        loads[lightest] += weights[key]
    return [sorted(shard) for shard in shards]


def _mutant_module(module: str) -> str:
    """The dotted name mutmut puts before a key: a package's __init__ drops out."""
    return module.removesuffix(".py").replace("/", ".").removesuffix(".__init__")


def shard_globs(module: str, keys: list[str]) -> list[str]:
    """`mutmut run` filters: every mutant of these functions."""
    return [f"{_mutant_module(module)}.{key}{MUTANT_INFIX}*" for key in keys]


def function_of(mutant: str) -> str:
    """The function key a mutant belongs to: m.x_f__mutmut_3 -> x_f. The suffix is the last
    infix: a function named _mutmut_version has key x__mutmut_version."""
    return mutant.rpartition(MUTANT_INFIX)[0].rpartition(".")[2]


def slow_warning(module: str, elapsed: float) -> str | None:
    if elapsed <= SLOW_SECONDS:
        return None
    return (f"mutate took {elapsed:.0f}s, over {SLOW_SECONDS}s: raise `shards` for {module} in "
            f"testloop.toml so its CI jobs stay short")


def _shard_keys(config: Config, module: str, shard: tuple[int, int],
                costs: dict[str, dict] | None = None) -> set[str] | None:
    """The function keys of the shard, split by the measured `costs` when given (by lines without);
    None for the whole module, which is always allowed."""
    if shard == WHOLE:
        return None
    shards = shard_count(config, module)
    if shard[1] != shards:
        raise ToolError(f"{module} has shards = {shards} in testloop.toml; --shard {shard[0]}/{shard[1]} "
                        "would write a result its gate never reads")
    try:
        weights = cost_weights((config.repo / module).read_text(encoding="utf-8"), (costs or {}).get(module))
    except SyntaxError as exc:
        raise ToolError(f"{module} does not parse, so its functions cannot be split: {exc}") from exc
    return set(partition(weights, shard[1])[shard[0] - 1])


def _in_shard(results: dict[str, str], keys: set[str] | None) -> dict[str, str]:
    """The results of the shard's functions; mutmut lists every mutant, run or not."""
    if keys is None:
        return results
    return {k: v for k, v in results.items() if function_of(k) in keys}


def _tail(text: str, n: int = 1500) -> str:
    return text[-n:].strip()


def _tmp_root() -> str | None:
    """A temp dir outside the Windows mount (slow and flaky for process-heavy runs)."""
    return "/tmp" if tempfile.gettempdir().startswith("/mnt/") else None


def _python(config: Config) -> str:
    """Absolute interpreter path: the copy runs with a different working directory."""
    if os.sep in config.python and not os.path.isabs(config.python):
        return str(config.repo / config.python)
    return config.python


def _run(cmd: list[str], cwd: Path, env: dict, deadline: float) -> tuple[int, str]:
    """Run in its own process group; kill the whole group if the deadline passes."""
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as out:
        proc = subprocess.Popen(
            cmd, cwd=cwd, env=env, stdout=out, stderr=subprocess.STDOUT,
            text=True, start_new_session=True,
        )
        try:
            proc.wait(timeout=max(deadline - time.monotonic(), 0.001))
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
            raise BudgetExceeded() from None
        finally:
            # also reap stragglers left in the group by a normal exit
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        out.seek(0)
        return proc.returncode, out.read()


def _copy_paths(config: Config, module: str) -> set[str]:
    """The files a target's `copy` globs reach, relative to the repo (and to the copy)."""
    return {
        p.relative_to(config.repo).as_posix()
        for pattern in config.targets.get(module, {}).get("copy", [])
        for p in config.repo.glob(pattern) if p.is_file()
    }


def test_files(config: Config, module: str, tests: list[str]) -> list[str]:
    """What decides whether a cached survivor stands: the target's tests and the `copy` files under a
    test dir (a conftest, a helper module), which a test run also executes (df-n8ac.47)."""
    support = {rel for rel in _copy_paths(config, module) if Path(rel).parts[0] in MUTMUT_COPIES}
    return sorted({*tests, *support})


def _copy_files(config: Config, module: str, tests: list[str], dest: Path) -> None:
    rels = {module, *tests, *_copy_paths(config, module)}
    for rel in sorted(rels):
        src = config.repo / rel
        if "__pycache__" in src.parts or not src.is_file():
            continue
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest / rel)


def _source(module: str) -> str:
    parts = Path(module).parts
    return parts[0] if len(parts) > 1 else module


# The dirs among mutmut 3.8.1's also_copy defaults: it always copies them into mutants/.
MUTMUT_COPIES = ("tests", "test")


def _also_copy(config: Config, module: str) -> list[str]:
    """The top-level entries of the copy that hold a `copy` file mutmut would not bring to mutants/,
    where it runs the tests (df-hlks). Top-level because mutmut copies a listed file without making
    its parent dirs, and a dir with copytree; the copy holds only what _copy_files put there."""
    tops = {Path(rel).parts[0] for rel in _copy_paths(config, module)}
    return sorted(tops - {_source(module), *MUTMUT_COPIES})


def _write_tool_config(config: Config, module: str, tests: list[str], dest: Path) -> str:
    """Write mutmut's config into the copy and return its text."""
    source = _source(module)
    lines = [
        "[tool.mutmut]",
        f"source_paths = {json.dumps([source])}",
        f"only_mutate = {json.dumps([module])}",
        f"pytest_add_cli_args = {json.dumps(pytest_args(config, module))}",
        f"pytest_add_cli_args_test_selection = {json.dumps(tests)}",
    ]
    also_copy = _also_copy(config, module)
    if also_copy:   # none: the text, so the cache key, stays as before df-hlks
        lines.append(f"also_copy = {json.dumps(also_copy)}")
    # mutmut's default ("fork") runs the clean suite in its main process, then forks each mutant from
    # it: a thread pool a test started there (polars, in the leak guard's tests) is gone in the child,
    # which waits for it until the timeout (df-kmx0). A target whose tests do that sets
    # process_isolation = "forkserver" (the server only collects); the others keep "fork", whose
    # children inherit a warmed-up process and run 1.5-4x faster (df-3lgk).
    isolation = config.targets.get(module, {}).get("process_isolation")
    if isolation:
        lines.append(f"process_isolation = {json.dumps(isolation)}")
    # mutmut kills a mutant after (its tests' seconds + 1) x timeout_multiplier (15) of wall time. A
    # target whose mutants can hang (engine.py: run_id None deadlocks on the run lock, df-n8ac.42)
    # lowers the factor; a timeout never counts as killed or survived, so a slow kill loses nothing.
    multiplier = config.targets.get(module, {}).get("timeout_multiplier")
    if multiplier is not None:
        if isinstance(multiplier, bool) or not isinstance(multiplier, (int, float)) or multiplier <= 0:
            raise ToolError(f"{module}: timeout_multiplier in testloop.toml must be a number above 0, "
                            f"got {multiplier!r}")
        lines.append(f"timeout_multiplier = {float(multiplier)}")
    text = "\n".join(lines) + "\n"
    (dest / "pyproject.toml").write_text(text, encoding="utf-8")
    return text


def _parse_results(text: str) -> dict[str, str]:
    results = {}
    for line in text.splitlines():
        line = line.strip()
        if ": " in line and "__mutmut_" in line.split(": ", 1)[0]:
            key, status = line.split(": ", 1)
            results[key.strip()] = status.strip()
    return results


def _diff(python: str, copy: Path, env: dict, key: str, deadline: float) -> str:
    code, out = _run([python, "-m", "mutmut", "show", key], copy, env, deadline)
    if code != 0:
        raise ToolError(f"{TOOL} show {key} failed:\n{_tail(out)}")
    lines = out.splitlines()
    if lines and lines[0].startswith("# "):
        lines = lines[1:]
    return "\n".join(lines).strip()


def _collect(python: str, copy: Path, env: dict, deadline: float) -> dict[str, str]:
    code, out = _run([python, "-m", "mutmut", "results", "--all", "true"], copy, env, deadline)
    if code != 0:
        raise ToolError(f"{TOOL} results failed:\n{_tail(out)}")
    return _parse_results(out)


def _summarise(results: dict[str, str]) -> dict:
    killed = 0
    timeout, not_tested, survivors, unknown = [], [], [], {}
    for key, status in sorted(results.items()):
        if status == KILLED:
            killed += 1
        elif status == SURVIVED:
            survivors.append(key)
        elif status == TIMEOUT:
            timeout.append(key)
        elif status in NOT_TESTED:
            not_tested.append(key)
        else:
            unknown[key] = status  # never counted as killed
    return {
        "killed": killed, "survivors": survivors, "timeout": timeout,
        "not_tested": not_tested, "unknown": unknown,
    }


def _result(summary: dict, diffs: dict[str, str], total: int, complete: bool,
            elapsed: float, warnings: list[str], tests: list[str], version: str) -> dict:
    return {
        "cache": "none",
        "cached": 0,
        "cached_survivors": 0,
        "tests": tests,
        "tool": {"name": TOOL, "version": version},
        "complete": complete,
        "total": total,
        "killed": summary["killed"],
        "survived": [{"id": k, "diff": diffs.get(k, "")} for k in summary["survivors"]],
        "timeout": summary["timeout"],
        "not_tested": summary["not_tested"],
        "score": mutation_score(summary["killed"], len(summary["survivors"]), len(summary["not_tested"])),
        "elapsed_s": round(elapsed, 2),
        "warnings": warnings,
    }


def _mutmut_version() -> str:
    try:
        from importlib.metadata import version

        return version(TOOL)
    except Exception:
        return "unknown"


@dataclass
class _Mutation:
    """One mutate run: what to mutate, where the copy is, and which shard of the module."""
    config: Config
    module: str
    tests: list[str]
    python: str
    copy: Path
    env: dict
    started: float
    shard: tuple[int, int]
    keys: set[str] | None   # the shard's function keys; None = the whole module
    restored: bool = False  # the copy started from a cache's verdicts
    cached: int = 0         # mutants of the shard whose verdict came from the cache
    cached_survivors: int = 0   # those of them not killed (survived, timeout, no tests)
    texts: dict[str, str] = field(default_factory=dict)         # function_texts of the module now
    cached_texts: dict[str, str] = field(default_factory=dict)  # those the cached verdicts were found on
    same_tests: bool = False    # every file of test_files has the bytes it had when the cache was written

    def write(self, summary: dict, diffs: dict[str, str], total: int, complete: bool,
              warnings: list[str]) -> Path:
        elapsed = time.monotonic() - self.started
        if slow := slow_warning(self.module, elapsed):
            warnings.append(slow)
            print(f"testloop: {slow}", file=sys.stderr)
        data = _result(summary, diffs, total, complete, elapsed, warnings, self.tests, _mutmut_version())
        data["function_seconds"] = function_seconds(self.copy, self.module, self._functions())
        if self.restored:
            data.update(cache="restored", cached=self.cached, cached_survivors=self.cached_survivors)
        return write_result(self.config.repo, "mutate", self.module, data, shard=self.shard)

    def _functions(self) -> set[str]:
        """The function keys this run mutates: the shard's, or every one of the module."""
        if self.keys is not None:
            return self.keys
        try:
            return set(function_weights((self.config.repo / self.module).read_text(encoding="utf-8")))
        except SyntaxError:
            return set()


def main(config: Config, module: str, budget_seconds: float = DEFAULT_BUDGET_SECONDS,  # noqa: PLR0913 -- one keyword per CLI option (cli.py passes them by name)
         shard: tuple[int, int] | None = None, cache_dir: Path | None = None,
         costs: Path | None = None) -> tuple[Path, int]:
    if not (config.repo / module).is_file():
        raise ToolError(f"module not found: {module}")
    shard = shard or WHOLE
    tests = resolve_tests(config, module)
    started = time.monotonic()
    deadline = started + budget_seconds
    env = test_env(config, PYTHONDONTWRITEBYTECODE="1")
    env.pop("MUTANT_UNDER_TEST", None)

    measured = costs_or_empty(costs) if costs is not None else None
    keys = _shard_keys(config, module, shard, measured)   # before the copy: a refusal leaves no temp dir
    copy = Path(tempfile.mkdtemp(prefix="testloop-mutate-", dir=_tmp_root()))
    job = _Mutation(config, module, tests, _python(config), copy, env, started, shard, keys)
    try:
        _copy_files(config, module, tests, copy)
        tool_config = _write_tool_config(config, module, tests, copy)
        if cache_dir is not None:
            cache_dir = Path(cache_dir).resolve()
            job.texts = _module_texts(config, module)
            tests_now = test_hashes(config.repo, test_files(config, module, tests))
            cached = restore_cache(cache_dir, copy, module, tool_config, job.texts, tests_now)
            if cached is not None:
                job.restored, job.cached_texts, job.same_tests = True, cached.texts, cached.tests == tests_now
        try:
            out_path, code = _mutate(job, deadline)
        except BudgetExceeded:
            return _partial(job, budget_seconds)
        if cache_dir is not None and code == 0:   # only a complete run's verdicts go back
            save_cache(copy, cache_dir, module, job.texts, tests_now, tool_config)
        return out_path, code
    finally:
        shutil.rmtree(copy, ignore_errors=True)


def _module_texts(config: Config, module: str) -> dict[str, str]:
    try:
        return function_texts((config.repo / module).read_text(encoding="utf-8"))
    except SyntaxError as exc:
        raise ToolError(f"{module} does not parse, so its cached verdicts cannot be checked: {exc}") from exc


def _mutants(job: _Mutation, deadline: float) -> dict[str, str]:
    """Run mutmut on the whole module, or only on the mutants of the shard's functions, and
    return the status of each mutant it counts. A shard can have no function at all (more shards
    than functions) or only functions without mutants, which mutmut refuses to filter for: both
    are a complete result of 0 mutants."""
    python, copy, env, module = job.python, job.copy, job.env, job.module
    if job.keys is not None and not job.keys:
        return {}
    names = [] if job.keys is None else shard_globs(module, sorted(job.keys))
    out = ""   # mutmut's output; none when a restored cache leaves nothing to test
    if job.restored:
        names = _pending(job, deadline)
    if names or not job.restored:
        code, out = _run([python, "-m", "mutmut", "run", *names], copy, env, deadline)
        if code != 0 and not (names and NOTHING_MATCHES in out):
            raise ToolError(f"{TOOL} run exited {code}:\n{_tail(out)}")
    everything = _collect(python, copy, env, deadline)
    if job.keys is None:
        if not everything:
            raise ToolError(f"{TOOL} generated no mutants for {module}:\n{_tail(out)}")
        return everything
    known = function_weights((job.config.repo / module).read_text(encoding="utf-8"))
    strays = sorted(k for k in everything if function_of(k) not in known)
    if strays:
        raise ToolError(f"{TOOL} mutants outside every shard (the split misses their function): {strays[:5]}")
    return _in_shard(everything, job.keys)


def _pending(job: _Mutation, deadline: float) -> list[str]:
    """With a restored cache: write the mutants and let mutmut merge the cached verdicts (it drops
    those of functions whose hash changed, and all of them when the pytest arguments or the list of
    test files changed), then return the shard's mutants whose verdict is not `reusable`: every one of
    a function whose text is not the cached one, so no mutant keeps the verdict of another that had its
    number, and, when a test file changed, every one not killed, so a survivor a new test kills is
    reported killed. Named one by one, because `mutmut run` tests again every mutant a name or glob
    matches, verdict or not."""
    python, copy, env = job.python, job.copy, job.env
    code, out = _run([python, "-m", "mutmut", "run", PROBE], copy, env, deadline)
    if NOTHING_MATCHES not in out:
        raise ToolError(f"{TOOL} run {PROBE} (writing the mutants) exited {code}:\n{_tail(out)}")
    shard = _in_shard(_collect(python, copy, env, deadline), job.keys)

    def same_text(key: str) -> bool:
        function = function_of(key)
        return job.texts.get(function) is not None and job.cached_texts.get(function) == job.texts[function]

    reused = {k: status for k, status in shard.items()
              if reusable(status, same_text=same_text(k), same_tests=job.same_tests)}
    job.cached = len(reused)
    job.cached_survivors = sum(status != KILLED for status in reused.values())
    return sorted(k for k in shard if k not in reused)


def _mutate(job: _Mutation, deadline: float) -> tuple[Path, int]:
    python, copy, env, module = job.python, job.copy, job.env, job.module

    # 1. The code under test must be the copy, not an editable install of the repo.
    dotted = module.removesuffix(".py").replace("/", ".")
    probe = (
        "import importlib.util, sys; s = importlib.util.find_spec(sys.argv[1]); "
        "print(s.origin if s else '')"
    )
    code, out = _run([python, "-c", probe, dotted], copy, env, deadline)
    origin = out.strip().splitlines()[-1] if out.strip() else ""
    if code != 0 or not origin or Path(origin).resolve().parent != (copy / module).resolve().parent:
        raise ToolError(f"{dotted} would not be imported from the temporary copy (got {origin or out.strip()!r})")

    # 2. Baseline: the copy's tests must pass before anything is mutated.
    code, out = _run(
        [python, "-m", "pytest", *pytest_args(job.config, job.module), *job.tests],
        copy, env, deadline,
    )
    if code != 0:
        raise ToolError(f"baseline tests fail in the copy (pytest exit {code}); not mutating:\n{_tail(out)}")

    # 3. Mutate.
    results = _mutants(job, deadline)
    summary = _summarise(results)
    if summary["unknown"]:
        shown = ", ".join(f"{k} ({v})" for k, v in list(summary["unknown"].items())[:5])
        raise ToolError(f"unclassified {TOOL} statuses (not counted as killed): {shown}")

    diffs = {k: _diff(python, copy, env, k, deadline) for k in summary["survivors"]}
    warnings = []
    complete = not any(results[k] == "not checked" for k in results)
    if not complete:
        warnings.append("some mutants were never checked; result is partial")
    if results and summary["killed"] == 0:
        warnings.append("no mutant was killed: the suite may be genuinely weak, or the run is not measuring it")
    out_path = job.write(summary, diffs, len(results), complete, warnings)
    return out_path, (0 if complete else 2)


def _partial(job: _Mutation, budget_seconds: float) -> tuple[Path, int]:
    """Budget exhausted: the process group is already dead. Record what we have."""
    python, copy, env = job.python, job.copy, job.env
    warnings = [f"budget of {budget_seconds}s exhausted; result is partial"]
    results: dict[str, str] = {}
    try:
        results = _in_shard(_collect(python, copy, env, time.monotonic() + 30), job.keys)
    except (ToolError, BudgetExceeded):
        warnings.append("could not read partial results")
    summary = _summarise(results)
    # partial: every mutant without a final verdict is "not tested"; unknown never counts as killed
    summary["not_tested"] = sorted(set(summary["not_tested"]) | set(summary["unknown"]))
    for key, status in summary["unknown"].items():
        warnings.append(f"{key}: unclassified status {status!r}")
    diffs = {}
    for key in summary["survivors"]:
        try:
            diffs[key] = _diff(python, copy, env, key, time.monotonic() + 30)
        except (ToolError, BudgetExceeded):
            pass
    job.write(summary, diffs, len(results), False, warnings)
    print(f"testloop: mutate budget of {budget_seconds}s exhausted; partial result written (complete: false)",
          file=sys.stderr)
    # Returns (path, 2): the CLI prints the path and exits 2, and the partial result is
    # marked complete: false.
    return result_path(job.config.repo, "mutate", job.module, job.shard), 2
