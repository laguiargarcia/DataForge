---
topic: compat.py path and database URL discipline
read_when: Touching anything that constructs filesystem paths, reads DATAFORGE_HOME, or builds a SQLite/database URL
subsystem: compat
last_synced_at: "2026-05-23T01:13:02Z"
related_issues: [df-3ul, df-7cyk]
code:
  - dataforge/compat.py
  - dataforge/__init__.py
status: pronto
---

# compat.py

`dataforge/compat.py` is the single sanctioned interface for path and database URL construction in DataForge. All path and URL logic must route through this module.

## Path and database URL discipline

All path and database URL logic goes through `dataforge/compat.py`. No raw
`os.environ.get('DATAFORGE_HOME')` or inline `sqlite:///` f-strings elsewhere in the codebase.
Always use `from dataforge.compat import data_dir, db_url` for any path/URL construction.

`compat.py` exists to fix two concrete Windows bugs:

1. **SQLite URL backslash corruption** — `f"sqlite:///{Path(base).resolve()}/..."` produces
   backslash-separated paths on Windows that SQLAlchemy cannot parse. `db_url()` fixes this via
   `path.resolve().as_posix()`, producing forward slashes on all platforms.
2. **`DATAFORGE_HOME` defaulting to `"."` (CWD)** — unpredictable when launching from a GUI
   shortcut. `data_dir()` uses `platformdirs.user_data_dir("DataForge", appauthor=False)` as the
   default, giving a stable platform-appropriate directory.

Public API (the only sanctioned interface for path/URL work):

- `data_dir() -> Path` — returns `DATAFORGE_HOME` if set, else `platformdirs.user_data_dir("DataForge")`
  (`dataforge/compat.py::data_dir`: the folder per platform, created on first call)
- `db_url(path: Path) -> str` — returns `sqlite:///` URL with forward slashes (Windows-safe via `as_posix()`); always pass the full path including the filename (`db_url(data_dir() / "dataforge.db")`)
- `resolve_db(db, workspace_path) -> str` — returns `db` as it is if given (a SQLAlchemy URL such as `sqlite:////abs/path/dataforge.db`, never a bare path), else `db_url(workspace_local_db(workspace_path))`, creating its `data/` (`::resolve_db`; which commands write another store: [db.md](db.md), "Where the rows live")
- `resolve_workspace(name) -> Path` — a registered name (below) gives its registered folder, which
  must hold `workspace.yaml`; any other name gives `data_dir()/workspaces/<name>`. Refused with
  `ValueError` when the name is not valid, the folder has no `workspace.yaml` or is registered under
  another name (the CLI answers
  exit 2, an invalid request); no name gives the cwd when it holds `workspace.yaml`, else
  `ValueError` (`dataforge/compat.py::resolve_workspace`)
- `list_workspaces() -> list[Path]` — every workspace, sorted by name: the registered ones and the
  folders under `data_dir() / "workspaces/"` whose name and folder are not registered and that `resolve_workspace`
  accepts; a folder with any other name, or a registered folder with no `workspace.yaml`, is skipped
  with a warning. A workspace's name is `workspace_name(path)` (the registered name, else the folder's
  name), never `path.name`
- `workspace_registry() -> dict[str, Path]` / `workspace_name(path) -> str` — the registry below
  (`dataforge/compat.py::workspace_registry`, `::workspace_name`)
- `workspace_state(path) -> Path` — the workspace's state folder: the `state` of its registry entry,
  else the workspace folder itself (`::workspace_state`; below, "The state folder"). It takes the
  folder as text made absolute and case-normalized (`os.path.abspath` + `os.path.normcase`: a
  relative path, `..` or the other case on Windows find the same entry) and never resolves it on
  disk (the name may come from a request: Sonar S6549), so a link to a registered folder is not
  followed
- `workspace_db(path)` / `workspace_local_db(path)` / `triggers_dir(path)` — the workspace's run
  history (`dataforge.db`), the one of `jobs run` (`data/dataforge.db`) and its `triggers/`, all in
  its state folder (`::workspace_db`, `::workspace_local_db`, `::triggers_dir`). Never build
  `<ws> / "dataforge.db"` or `<ws> / "triggers"` inline.
- `locks_dir() -> Path` / `logs_dir() -> Path` — `data_dir()/locks` (run locks, `instance-start.lock`;
  `run_lock_path(workspace_dir)` is `locks_dir()/<registered name>.lock` for a registered workspace,
  else `<home of that workspace>/locks/<ws>.lock`, taken from the workspace's path, which is
  `locks_dir()/<ws>.lock` for every real workspace under the home: `::run_lock_path`) and
  `data_dir()/logs` (`background.log`, `gui.log`),
  both created on demand. Never build `data_dir() / "locks"` or `/ "logs"` inline.
- `global_db_url()` — the URL of `data_dir()/dataforge.db` (`::global_db_url`).
- `set_data_dir(path)` / `set_api_port(port)` — set `DATAFORGE_HOME` / `DATAFORGE_PORT` for this
  process and its children (`::set_data_dir`, `::set_api_port`).
- `api_port()`, `allowed_hosts()`, `grace_seconds(default)` — read `DATAFORGE_PORT`,
  `DATAFORGE_ALLOWED_HOSTS` and `DATAFORGE_GRACE_SECONDS` (`::api_port`, `::allowed_hosts`, `::grace_seconds`).
- `force_offscreen_without_display()` — headless Qt on Linux with no display (`::force_offscreen_without_display`).
- `valid_name(name)` — a workspace, job or trigger name of ASCII letters, digits, `-` and `_` only
  (`::valid_name`).

## Registering a workspace outside `workspaces/` (df-7cyk)

A workspace lives in `$DATAFORGE_HOME/workspaces/<name>` unless the registry names another folder
for it. The registry is the file `$DATAFORGE_HOME/workspaces.yaml`, a YAML mapping of workspace name
to folder; there is no command, registering is editing this file:

```yaml
Reports: ../projects/reports        # relative to $DATAFORGE_HOME
Lab: /srv/lab-workspace             # or absolute
Finance:                            # code and state in two folders (below)
  folder: workspaces/Finance
  state: data/finance
```

- No file (the usual case) means nothing is registered; every name is `workspaces/<name>`.
- This repository's checkout, the dev and CI home, has one: `workspaces.yaml` at its root registers
  `GetFinance` as `ninho/financas/pipeline` (df-8x0m.23.14.3). Prod has none (df-swrcc).
- The name follows `valid_name`; the folder must hold a `workspace.yaml` and a registered `state`
  folder must exist (no lookup creates it). A registered folder or state folder that is
  missing is an invalid request (`dataforge run` exits 2 and records no run); the workspace list
  skips it with a warning.
- A registered name wins over a folder `workspaces/<name>` of the same name, with a warning logged
  once per process: moving a workspace out and back is one line of this file.
- A folder under `workspaces/` registered under another name (`fin: workspaces/GetFinance`) has only
  that name: the list holds it once, as `fin`, and `resolve_workspace("GetFinance")` is refused, so the
  run history never holds one workspace under two names (df-16q4v).
- A file that is not such a mapping, an invalid name, a folder that is not text, an entry with a key
  other than `folder` and `state` (or a `state` without `folder`), or two names for one folder or one
  state folder, a name or an entry's key given twice (YAML would keep the last one silently), or a state folder that is another name's folder (code a deploy overwrites) make every lookup fail with a `ValueError` naming the file, in one line, never a half-read registry.
  While it is broken (df-ix0o7): `dataforge serve` and `schedule-sync` print that line and exit 1
  without starting; the API's workspace list answers 500 with it as `detail`; the orphan sweep logs it
  as an error, still fails the dead runs of `dataforge.db` and the dead task rows of the folders under
  `workspaces/` (each its own state folder, df-pn95o), and leaves those of the registered folders
  elsewhere until the file is fixed.
- An entry that names the folder `workspaces/<name>` itself warns nothing: it is how a workspace that
  stays where it is gets a state folder.
- Everything else keeps using the name: `run`, `scheduled-run`, the triggers' `workspace:`, the API
  and the run history. The run lock of a registered workspace is `locks/<name>.lock` in the home;
  its own `dataforge.db` (task rows) stays in its folder.

### The state folder (df-8x0m.23.14.13)

A workspace's folder holds its code (`workspace.yaml`, jobs, scripts, connections), which a deploy may
overwrite; its state folder holds what is its own and no deploy writes. The `{folder, state}` form of
an entry splits them; without `state` (the short form, or no entry) the state folder is the workspace
folder, so nothing changes. `workspace_state(path)` gives it. From the state folder the engine reads
and writes the triggers (`triggers_dir`), the workspace's run history (`workspace_db`; `resolve_db`'s
`data/` too) and the job's `env_file`, and a python task finds it in `DATAFORGE_WORKSPACE_STATE`
(`WORKSPACE_STATE_ENV`), so its scripts can resolve the relative paths of their connections against
it (df-8x0m.23.14.13.3). The code folder is only read: `workspace.yaml`, `jobs/`, `scripts/`,
`connections/`.

## The package's `__init__.py` (df-8x0m.23.18)

`import dataforge` loads nothing heavy: every command is a fresh process, and on Windows each
library loaded at start costs tenths of a second (`tests/test_cli_startup.py` checks it). Its one
import is a platform workaround: with PySide6 6.12 on Python 3.15, once Qt swaps in its own
`builtins.__import__`, a later `from concurrent.futures import ThreadPoolExecutor` binds the
stdlib's lazy proxy, and the jobs the API runs in the admin window or the background process fail
with `'lazy_import' object is not callable`. `dataforge/__init__.py` resolves the name before any
Qt import (`tests/test_gui_lazy_import.py`). Drop it when a PySide6 release fixes this.

## Component diagram

<!-- AUTO:mermaid -->
<!-- AUTO-END:mermaid -->

## Past learnings

<!-- LEARNINGS:AUTO -->
- 2026-05-19: All path/URL construction goes through `dataforge.compat`; `registry.py` was deleted and 8 callers migrated. <!-- obs:907 -->
- 2026-05-19: `compat.db_url()` uses `Path.resolve().as_posix()` so SQLite URLs are valid on Windows (backslash fix). <!-- obs:907 -->
- 2026-05-19: `data_dir()` TOCTOU race in directory creation fixed (WR-03); tests alias `db_url`→`make_db_url` to avoid fixture collision (CR-02). <!-- obs:904 -->
<!-- LEARNINGS:AUTO-END -->
