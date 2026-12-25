---
topic: Quality gate (lint, dead code, import contracts, dependency drift against a baseline)
read_when: A commit, CI run or Claude Code hook fails with "quality gate"; adding or tuning a lint rule; suppressing a finding; changing scripts/quality/
related_issues: [df-q6oj]
transversal: true
---

# Quality gate

`scripts/quality/gate.py` keeps code quality from getting worse without first fixing every old
finding. It runs five checkers, counts what they find per file and rule, and compares the counts
with a committed baseline. **A count above the baseline fails. The baseline only goes down, and
lowers itself:** when a count falls, `check` writes the lower number (pre-commit stages it into the
same commit). Nobody maintains it by hand; a new file starts at zero, so anything in it is new.

| Checker | What it catches | Config |
| --- | --- | --- |
| ruff | bugs (including a function that returns a value on some paths and falls off the end on others, RET503), swallowed errors, complexity, magic values, inline imports, `os.environ` in the package, requests without timeout, unsafe YAML/SQL/shell | `[tool.ruff]` in `pyproject.toml` |
| vulture | dead code: unused functions, methods, attributes, variables | `[tool.vulture]` |
| import-linter | six contracts: ninho and dataforge do not import each other, and ninho's modules do not import one another (the ADR 0006 wall); core does not import CLI/API/GUI; the API does not import the CLI; the GUI talks HTTP, not core; only the GUI imports Qt. Known exception, with a comment: `gui.panels.scheduler -> db` (a UTC clock) | `[tool.importlinter]` |
| deptry | dependency drift in published code outside `tests/`, once per manifest from its own folder (the root's, which skips `ninho/`, and `ninho/pyproject.toml`'s; `MANIFESTS` in `gate.py`, df-8x0m.23.14.8): an import nothing declares (DEP001), a declared dependency nothing imports (DEP002, reported on the manifest), a transitive dependency imported directly (DEP003). Full gate only. Script modules that import each other as siblings (`scripts/testloop/common`...) are passed as first-party by the gate | `[tool.deptry]` of each manifest; each exception has a comment saying why |
| project rules (in `gate.py`) | **DF001** a suppression comment with no reason; **DF005** a `noqa` whose reason has a comma, which SonarQube reads as a list of codes (S7632; df-n8ac.71); **DF002** a `sqlite:///` URL spelled outside `dataforge/compat.py`; **DF003** `read_delta`/`scan_delta` named in a workspace app's backend (`workspaces/<ws>/apps/<app>/backend/`): it reads Delta through `dataforge.delta_pool` (df-5lk8, df-vpo3; the package itself is covered by ruff TID251); **DF004** (full gate only) a file nothing calls, which vulture cannot see because a whole file has no unused name: a workspace script (`<workspace>/scripts/**`, where a workspace is each folder under `workspaces/` and the finance workspace's folder, `FOLDER` of `scripts/finance_workspace.py`, wherever it is; df-8x0m.23.14.12) that no `job.yaml` of that workspace runs and no other file of the workspace outside `tests/` imports or names as `"<name>.py"` in a string, and a module of `dataforge/` that no other module imports or spells as `dataforge.x.y` and that `pyproject.toml`, `.github/workflows/` and `scripts/` do not name; tests never keep a file alive. A script run by hand on purpose says so on a line of its own: `# gate: manual-script -- why` (df-aq85); **DF006** the house server reading a lake table outside the published list (`docs/architecture-v2/published-tables.md`; df-8x0m.23.45.3): in `ninho/**.py`, outside the finance workspace's folder (the pipeline, the lake's writer: `ninho/financas/pipeline`, df-8x0m.23.14.3), a lake reader (`read_delta`, `scan_delta`, `read_parquet`, `scan_parquet`, `DeltaTable`, as a name, an attribute, a string or a name imported under an alias) appears only inside `ninho/financas/leitura.py::_ler`; `_ler` is only ever called, never passed around; each call names its table by a constant of its own module (`NAME` or `NAME[i]` of a module-level literal, and a name bound nowhere else in the module: a parameter, a local, a rebinding or `+=` under the same name makes it no constant) whose value is a key of `PUBLICADAS` in `ninho/financas/publicadas/__init__.py`, which the gate reads with `ast` (it imports no product code; a list it cannot read, missing, not parsing or not a dict literal with string keys, is one finding per file that calls `_ler`, saying why, on line 0, where no `noqa` reaches); a `camada` other than `curated` and an unpacked argument (`*args`, `**kwargs`) are findings; and outside `leitura.py` importing `_ler` by name (`from .leitura import _ler`) is a finding, so no module hands it on. A table spelled inline or passed as a parameter is a finding too. Another module's own `def _ler` is not the reader, and the rule leaves its bare calls alone. What the rule does not catch: `getattr` (`getattr(leitura, '_ler')`), a reader outside its set (`read_ipc`, `scan_ndjson`, `read_csv`, `scan_pyarrow_dataset`, `pyarrow.parquet.read_table`, a DuckDB query). What it flags that may be innocent: a string that is exactly a reader's name (`'DeltaTable'`: the string is what catches `getattr(pl, 'scan_delta')`), an attribute `.read_parquet` or `.scan_delta` of any object, and a method `obj._ler(...)` of another class (the gate cannot tell the object's type). Fast and full gate. A known exception is `# noqa: DF006 -- why` on the line of the call (DF006, DF007 and DF008 are the only project rules a `noqa` suppresses, so DF002 and DF003 take none; DF001 still demands the reason). Dropping a table from `PUBLICADAS` shows in the full gate over every file (pre-commit and CI), which judges `leitura.py` again; the end-of-turn hook judges only the files the session edited, so an edit of `ninho/financas/publicadas/__init__.py` alone passes there; **DF007** ninho reaching code through the import machinery (`docs/architecture-v2/edits.md`, "Check"; df-8x0m.23.14.5): in `ninho/**.py`, tests and the pipeline included, `sys.path` named at all, `sys.modules` changed (a target of `=` or `del`, a method that changes it, or handed to a call such as `monkeypatch.setitem` or `patch.dict`), and `from sys import path` or `modules`; `import sys as s` counts as `sys`, and reading `sys.modules` is fine. A fake of a third-party library takes `# noqa: DF007 -- why` on its line. Not caught: `sys.modules` bound to another name and changed through it, `importlib` loading a file by its path. Fast and full gate; **DF008** a value that changes per process (`uuid4`, `now`, `today`, `time.time`, anything of `random` or `secrets`) inside the arguments of a `parametrize` call: the test id changes from one process to another and the xdist workers of the `orders` job collect different tests (PR #219; df-0ienu). Not caught: a module constant or a helper that makes the value. An intended one takes `# noqa: DF008 -- why`. Fast and full gate | `gate.py` |

## Commands

```bash
python scripts/quality/gate.py check                 # full gate (about 2.5 s on ext4, 7 s on /mnt/c)
python scripts/quality/gate.py check FILE...         # fast: ruff + project rules on these files
python scripts/quality/gate.py check --full FILE...  # full gate, judging only these files
python scripts/quality/gate.py update --allow-increase  # accept new findings, on purpose only
uv sync                                              # the pinned tools (`quality` group); the gate refuses other versions
```

`ruff check` alone shows every finding, old ones included. The gate shows only what is new.

## Where it runs

| When | What | Notes |
| --- | --- | --- |
| Claude Code, after each Edit/Write of a `.py` | fast gate on that file, without F401, F821 and F841 | those three are what the first of two edits leaves behind (an import not used yet), so they wait for the end of the turn, the commit and CI (`MID_EDIT_RULES` in `gate.py`; df-voysr); exit 2 feeds findings back to Claude; a gate that passes with a warning hands it back as context, once a turn; `scripts/quality/hook.sh` (see "The Claude Code hook" below) |
| Claude Code, end of each turn | full gate on the files this session edited, once per checkout | another session's work in progress never blocks it; one retry, then the turn ends. When the gate passes, the hook hands back once the doc lines that cite code those files changed and that no edit of the turn handed back already ("Stale docs" below; df-k0gc3, df-9d1gl.10) |
| Claude Code, after a Bash call that ran `gh pr create` or `scripts/dev/pr_open.py` | the docs to review of the branch | context for Claude, never a block: judge each doc and say in the PR what was decided ("Stale docs" below; df-quc8b) |
| `pre-commit` | full gate | isolated env with the same pins; runs when a `.py` file or `pyproject.toml` is staged |
| `pre-commit` hook `arquitetura` | the C4 checks of the CI job `arquitetura` (`scripts/arquitetura/conferir.py --gerar`, df-ktv7a) | not the gate: rewrites and stages `arquitetura/modelo.json` and `docs/INDEX.md`, then fails a commit with a code file that has no owner in the model or a doc out of the INDEX, naming the fix (`arquitetura/README.md`, "Comandos") |
| CI job `quality` | full gate, plus `--base-ref origin/<base>` on PRs | fails if the PR raised the committed baseline; the `report` job comments every job's result on the PR (`scripts/ci_report.py`) |
| CI job `sonar` | SonarQube Cloud (`sonar-project.properties`), with the `coverage.xml` it merges itself from the coverage parts of the test jobs (a merge error fails this job, scan or no scan) | a complement, not a replacement: coverage of new code, cognitive complexity, duplication, history. Its gate ("Sonar way") fails a PR with less than 80% coverage on new code (outside `scripts/**` and `ninho/telas/**`, which `sonar-project.properties` leaves out of coverage), or a new issue rated above A, more than 3% duplicated new lines or a hotspot not reviewed. Required on main (repo ruleset, df-ahua.1.6): a failed gate blocks the merge. Without `SONAR_TOKEN` (fork PRs) only the scan step is skipped (`.github/workflows/ci.yml`, job `sonar`). Runs of main do not wait for each other; only this job queues there (its own `concurrency` group), so Sonar gets the analyses in order, since it refuses an older commit's analysis after a newer one (df-huj7). A run whose commit is no longer main's tip when it gets here skips the scan: the newer commit's analysis holds its changes (df-n8ac.55) |

## Stale docs (a warning, never a failure)

Every `check` also prints, from `scripts/quality/docs_parados.py` (df-8x0m.23.39.3, df-knuto):

- `docs: N of M in sketch (status esboço)`: the docs under `docs/` with a front matter, and how
  many are still sketches.
- `warning: <doc>:<line> cites <path>::<name>, which this branch changed: read the sentence`, for
  each doc line that cites a symbol (`path::name`, or a bare `::<name>` of the file cited before it;
  "Citing code" in `docs/documentation.md`) whose definition the branch changed, when the branch did
  not change that doc line too (a line a hunk of the doc's diff touches; a change of the doc's mode
  alone changes no line). The path is the file the citation resolves to. Changed files = the
  diff against the merge-base with `origin/main`, committed or not, plus untracked files. A symbol
  changed when the text of its definition at the merge-base differs from the working tree's: its
  body changed, or it was removed or renamed (a removed or renamed name also fails `docs.py
  conferir`). A name that only moved to other lines, with the same text, does not warn; a file new
  in the branch, a file of another kind and a `.py` that does not parse yet warn nothing. Without a
  merge-base the check says it was skipped.
- `review: <doc> covers N changed files (<file>, ..., +K) and the branch left it as it was: does it
  still hold?`, for each doc whose front matter `code:` covers a changed file (a `code:` path covers
  itself and everything under it, `scripts/arquitetura/docs.py::cobre`) when the branch did not
  change the doc's text (df-quc8b; a doc only moved with `git mv`, or whose mode alone changed, is
  still named). It catches what the citation warning cannot: a doc that cites no symbol and went
  stale anyway (the old `docs/architecture.md`, df-m9ce). The most specific docs come first: by how
  close the closest covering `code:` path sits above a changed file (0 parts when the doc names the
  file itself, 1 for its folder, and so on), then by how many changed files the doc covers, then by
  name. At most 10 are named (`scripts/quality/docs_parados.py::LIMITE`); one last line counts the
  less specific rest, so a doc with a wide `code:` (`dataforge`) does not bury the ones that name the
  changed file itself. A doc without `code:` (`transversal: true`) never shows here.

Limits, as the check is today:

- A doc git does not track yet never warns: all its lines count as changed by the branch. A doc
  moved with `git mv` keeps its warnings: it is compared with the file it was at the merge-base.
  When git does not see the move (the text changed too much, or the new path is not added yet),
  it is a new doc and never warns.
- A file moved or renamed with `git mv` gives no warning for its symbols: its new path has no
  version at the merge-base. When the doc cites it by a short path that still resolves, `conferir`
  passes too, so nothing points at the sentence.
- A line added just before a yaml key (a comment, or any other line that is no key) falls in the
  stretch of the key above it, so that key's citations warn.

What the definition of a name spans, per kind of file:

| Kind | A name's definition |
|---|---|
| `.py` | a `def` or `class` from its first decorator to its last line, so a class citation warns when one of its methods changed; an assignment, its lines; the target of a `for` or the name after `with ... as`, that whole statement |
| `.c4` | an element from its line to the `}` that closes its body (a parent holds its children); an arrow, its line |
| `.yaml`, `.yml` | a key from its line to the next key at its column or left of it (a parent key holds its children) |
| `.toml` | a table from its header to the next header (`tool` holds every `[tool.*]`); a key, its line only (not the rest of a multi-line value) |
| `.ts`, `.tsx`, `.js`, `.jsx`, `.mjs`, `.cjs` | a declaration from its line through the indented lines after it and the `}`, `)` or `]` at column 0 that closes it; a name of `export { ... }`, the lines of that list |

Each run asks git for the merge-base, the diff and the untracked files and reads the front matter
of every doc; then it reads only the changed files of those kinds (one `git show` each for their
merge-base version), and the citations of the docs only when one of their symbols changed. Measured
on this repo: 0.01 s on a clean branch, about 2 s with 440 changed files. The citations come from the
same reader as `docs.py conferir` (`scripts/arquitetura/docs.py::citacoes_de_simbolo`) and the
spans from its symbol readers (`scripts/arquitetura/docs.py::textos_simbolos`).

The final gate line carries three counts: `quality gate: ok (N findings, none new; K doc citations to
read, M updated, D docs to review)` (`1 doc citation to read`, `1 doc to review` when there is one). K
is the warnings above; M is the citations of a changed symbol on doc lines the branch changed too
(the citations of an untracked doc count here); D is every doc to review, the ones past the limit too. So the CI report and the PR comment (`scripts/ci_report.py`, which picks the line
by its `quality gate:` prefix) keep, per PR, how many doc sentences cite code the PR changed, and
how many of them the PR touched. If the check itself errors, the gate prints `docs: stale-doc
check failed: <error>`, drops the suffix and goes on: it does not fail the gate.

Neither the warnings nor the docs to review change the exit code or the baseline: read each sentence
or doc they name, and fix it when the change made it false. Tests: `tests/test_docs_parados.py`.

Who sees it: the CI report, whoever runs `gate.py check`, and the session that made the change: after
each edit, as context of the passing gate ("The Claude Code hook" below), and at the end of a turn whose
gate passed, when the hook asks `python scripts/quality/docs_parados.py FILE...` (the files the session edited,
`scripts/quality/docs_parados.py::citacoes_dos_arquivos`) and, when a doc cites a symbol those files
changed, hands those lines back once (exit 2), but for the ones an edit of the same turn already handed back as context (df-9d1gl.10); the next stop runs the full gate again, so an edit made after reading them is still judged, and ends the turn when it passes (df-k0gc3). A worktree
made before this check has an older `docs_parados.py`, which prints nothing: it gets the warning
after it takes `origin/main` in.

The docs to review reach the session when it opens its PR, not at each turn (a covered file changes
in most turns of a branch): after a Bash call that ran `gh pr create` or `scripts/dev/pr_open.py` (at the start of the command or after `;`, `&&`, `|`, with
or without `VAR=value` before it, so the words inside a commit message do not count), the hook (`hook.sh pr`, a
PostToolUse hook on Bash) asks `python scripts/quality/docs_parados.py --pr`
(`scripts/quality/docs_parados.py::docs_do_pr`) in the checkout of that call (the folder of a leading
`cd DIR &&`, quotes dropped; else, or when that folder is no checkout, the call's cwd) and hands its lines to Claude as context. Claude judges each doc:
it fixes in the PR the ones the change made false and says in the PR (`gh pr comment`) what it
decided for each. It never blocks the call: the PR already exists. A `gh pr create` that names its
branch from another folder (`--head`) gets the list of that folder's branch.

## The Claude Code hook

`scripts/quality/hook.sh` hands each edited file to the gate **of the checkout that holds it**: a
file under `.worktrees/<issue>/` is judged by that worktree's `gate.py`, rules and baseline, with
that worktree's venv (the clone's venv when the worktree has none). A gate only sees the files of
its own checkout, so before df-5wsy the clone's gate answered `ok` for every worktree file without
looking at it. A file outside git, or inside a private workspace that is its own repository, goes
to the clone's gate.

- The hooks are wired in the clone's `.claude/settings.json`, so they fire in sessions **started in
  the clone** (`~/src/DataForge`), wherever the edited file is. A session started inside a worktree
  loads no project hooks (a worktree has no `.claude/`): there, `pre-commit` and CI are the gate.
- **A passing gate's warning reaches the session as context** (df-9d1gl.2). Claude Code shows the
  session a hook's stderr only on exit 2, so after an edit whose gate passes, the hook hands back as
  `additionalContext` every line of the gate's output but the blank ones, the final `quality gate: ok`,
  the `docs: N of M in sketch` count, the `review:` lines (those reach the session when it opens
  its PR) and a `baseline lowered:` block (nothing to fix). A line already handed back this turn is not repeated; the turn's end forgets them.
- **Run by hand, the hook refuses at once:** it reads its JSON on stdin, so from a terminal it would
  wait forever; it names the command to use instead, `.venv/bin/python scripts/quality/gate.py check
  [--full] <files>`.
- Tests: `tests/test_quality_gate_hook.py`.

## When it fails

1. **Fix the finding.** That is the default.
2. **A deliberate exception:** suppress it on its line, with a reason after ` -- `:
   `from dataforge.gui import run_app  # noqa: PLC0415 -- lazy: keeps CLI startup fast`.
   A suppression without a reason is itself a finding (DF001).
3. **Dead code a framework calls** (a decorator, a Qt override, an attribute a library reads): add
   the decorator or name to `[tool.vulture]`.
4. **An import a contract forbids:** fix the import, or add an `ignore_imports` entry with a
   comment saying why. Contracts are never baselined.
5. **A dependency finding (`deptry:DEP...`):** declare what the code imports, drop what nothing
   imports, or import from the package you declare (e.g. `fastapi.datastructures`, not `starlette`).
   A real exception (a package loaded at run time by name, like `deltalake` through polars) goes in
   `[tool.deptry] per_rule_ignores` with a comment. deptry is at zero findings; keep it there.

`update --allow-increase` accepts new findings. Use it only on purpose (for example after adding a
rule): CI flags the raise against the base branch.

## Baselines

- `scripts/quality/baseline.json` — published files. Committed.
- `scripts/quality/baseline.local.json` — gitignored files (private workspaces, private tests).
  Gitignored, so their paths never leave the machine. CI never sees them.
- A private workspace that is its own git checkout (until df-bsb2.2.7, the main clone's
  `workspaces/GetFinance`, the dev clone of the private `GetFinance-Workspace` repo; the published
  workspace of the same name is tracked by this repo and read like any other file, its `tests/` as
  tests) is read through that repository's own `git ls-files`: its tracked and
  untracked files, minus what its own `.gitignore` excludes (`data/`, `.venv/`...). Before df-grvi
  such a workspace was invisible to the gate, which reported `ok (0 findings)` without checking it.

Lowering is automatic and never raises a count: a file with new findings keeps its old count, so
`check` still reports it, and someone else's work in progress is never blessed. A commit made
without the hook can carry a baseline that is higher than needed; the next `check` lowers it.

## Adding a rule

1. Add the code to `select` in `[tool.ruff.lint]` (preview-only rules need the exact code).
2. Run `ruff check --statistics` to see the count, and sample a few to judge the signal.
3. Mandated patterns go in `per-file-ignores` with a comment (e.g. `F821` under `workspaces/**`, for
   the names the `exec(...)` loader of `functions.py` brings in).
4. `python scripts/quality/gate.py update --allow-increase`, then commit the baseline with the rule.

## Gotchas

- vulture reads a comment starting with `# type:` as a type comment and, if it is not valid
  Python, skips the **whole file** (reported as `vulture:parse-error`), which hides its usages and
  creates false positives elsewhere. Reword such comments.
- Workspace scripts get names from `exec((... / "functions.py").read_text(...))`, invisible to pyflakes,
  so `F821` is off under `workspaces/**`; an undefined name there shows up when the pipeline runs.
- deptry decides by what is installed: where the runtime packages are not (CI's `quality` job, the
  pre-commit env), a transitive import reads as DEP001 instead of DEP003, and a distribution's import
  name falls back to its own name. That is why `[tool.deptry.package_module_name_map]` spells out
  `pyyaml`→`yaml` and the like. Check a deptry change in both kinds of env. After this landed, a
  local gate needs the `quality` group installed (`uv sync` does it; the gate refuses to run without deptry).
- Tool versions are pinned in the `quality` dependency group of `pyproject.toml` and in `.pre-commit-config.yaml`;
  a different ruff version finds different things, so the gate checks the versions first.
