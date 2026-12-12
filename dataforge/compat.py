import logging
import os
import re
import sys
from pathlib import Path
from typing import Optional
import platformdirs
import yaml

from . import yamlio

# fullmatch, not ^...$: '$' also matches before a trailing newline, so 'Prod\n' passed (df-utq8).
_VALID_NAME = re.compile(r"[A-Za-z0-9_-]+")

logger = logging.getLogger(__name__)

# $DATAFORGE_HOME/workspaces.yaml: workspace name -> folder, for a workspace outside workspaces/ (df-7cyk).
REGISTRY_FILE = "workspaces.yaml"
# The file whose presence makes a folder a workspace.
WORKSPACE_FILE = "workspace.yaml"
# A workspace's own run history (its task rows), in its state folder (workspace_db).
WORKSPACE_DB_FILE = "dataforge.db"
# The variable a python task finds its workspace's state folder in (df-8x0m.23.14.13.3).
WORKSPACE_STATE_ENV = "DATAFORGE_WORKSPACE_STATE"

ALLOWED_HOSTS_ENV = "DATAFORGE_ALLOWED_HOSTS"
PORT_ENV = "DATAFORGE_PORT"
DEFAULT_API_PORT = 8000
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def valid_name(name: object) -> bool:
    """True for a workspace, job or trigger name made only of ASCII letters, digits, '-' and '_'.
    These names go into paths and into OS scheduler commands (PowerShell, bash, crontab, launchd),
    so nothing else is ever let through (df-utq8)."""
    return isinstance(name, str) and _VALID_NAME.fullmatch(name) is not None


def data_dir() -> Path:
    """
    Return the DataForge data directory, creating it on first call.

    Priority:
      1. $DATAFORGE_HOME env var (operator-set)
      2. platformdirs.user_data_dir("DataForge") — platform-appropriate location
         Linux:   ~/.local/share/DataForge
         Windows: C:\\Users\\<user>\\AppData\\Local\\DataForge

    Prints a one-time notice to stdout on first creation.
    """
    env = os.environ.get("DATAFORGE_HOME")
    if env:
        path = Path(env)
    else:
        path = Path(platformdirs.user_data_dir("DataForge", appauthor=False))
    created = not path.exists()
    path.mkdir(parents=True, exist_ok=True)
    if created:
        print(f"Created DataForge data directory: {path}")
    return path


def set_data_dir(path: str | Path) -> None:
    """Point DataForge at ``path`` ($DATAFORGE_HOME) for this process and its children."""
    os.environ["DATAFORGE_HOME"] = str(Path(path).expanduser().resolve())


def set_api_port(port: int) -> None:
    """Make ``port`` the API port ($DATAFORGE_PORT) for this process and its children."""
    os.environ[PORT_ENV] = str(port)


def locks_dir() -> Path:
    """Folder of the OS lock files (workspace run locks, server start), created on demand."""
    path = data_dir() / "locks"
    path.mkdir(parents=True, exist_ok=True)
    return path


def logs_dir() -> Path:
    """Folder of the logs of the detached DataForge processes (background, gui), created on demand."""
    path = data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def run_lock_path(workspace_dir: Path) -> Path:
    """Return the per-workspace run-lock file, creating its ``locks/`` directory.

    A registered workspace (see ``workspace_registry``) locks ``locks_dir()/<registered name>.lock``,
    wherever its folder is. Any other lock lives in the ``locks/`` folder of the home that holds
    the workspace (``<home>/workspaces/<ws>`` -> ``<home>/locks/<ws>.lock``), which is
    ``locks_dir()`` for every real workspace. Deriving it from the workspace path, not from
    $DATAFORGE_HOME, keeps a workspace outside the configured home (a test's tmp dir)
    from writing locks into that home.
    """
    folder = Path(workspace_dir).resolve()
    registered = _registered_name(folder)
    if registered is not None:
        return locks_dir() / f"{registered}.lock"
    locks = folder.parent.parent / "locks"
    locks.mkdir(parents=True, exist_ok=True)
    return locks / f"{folder.name}.lock"


def db_url(path: Path) -> str:
    """
    Return the SQLite URL of the file at *path*, on any platform and for any folder name.

    The path is resolved and written with forward slashes (SQLAlchemy requires them on Windows), and
    SQLAlchemy's own URL escapes it: a folder named 'a%20b', 'q?x=1' or 'a#b' stays part of the path
    instead of being decoded or read as a query string (df-ahua.23.4).
    """
    from sqlalchemy.engine import URL  # noqa: PLC0415 -- lazy: every command imports compat but few build a URL

    return URL.create("sqlite", database=path.resolve().as_posix()).render_as_string()


def resolve_db(db: Optional[str], workspace_path: Path) -> str:
    """
    Resolve a SQLite URL for a given optional db name and workspace path.

    Uses provided db URL if given, otherwise constructs a forward-slash
    SQLite URL from workspace_local_db(workspace_path), creating its folder.
    """
    if db:
        return db
    path = workspace_local_db(workspace_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return db_url(path)


def _registry_entries() -> dict[str, tuple[Path, Path]]:
    """
    Return the registered workspaces: name -> (absolute folder, absolute state folder), read from
    data_dir() / workspaces.yaml. An entry is either a folder (``Reports: ../projects/reports``) or a
    mapping ``{folder: <folder>, state: <folder>}``; without ``state`` the state folder is the folder.

    A relative folder is taken from the home; no file means no registered workspace. A file that
    is not such a mapping, an invalid name, an entry with another key, two names for one folder
    or one state folder, a name given twice, or a state folder that is another name's folder raise ValueError naming the file: every name lookup goes through here, so a
    broken registry is refused, never half read.
    """
    home = data_dir()
    path = home / REGISTRY_FILE
    if not path.is_file():
        return {}
    entries = _read_registry(path)
    if entries is None:
        return {}
    if not isinstance(entries, dict):
        raise ValueError(f"Workspace registry {path} must map each workspace name to a folder.")  # noqa: TRY004 -- resolve_workspace callers read ValueError as an invalid request (exit 2)
    registry: dict[str, tuple[Path, Path]] = {}
    for name, entry in entries.items():
        folders = _entry_folders(entry) if valid_name(name) else None
        if folders is None:
            raise ValueError(
                f"Workspace registry {path}: entry {name!r} must be a valid workspace name mapped to a folder "
                "or to {folder: <folder>, state: <folder>}."
            )
        folder, state = ((home / Path(f).expanduser()).resolve() for f in folders)   # an absolute folder ignores home
        registry[name] = (folder, state)
    for i, kind in enumerate(("folder", "state folder")):
        if len({folders[i] for folders in registry.values()}) < len(registry):
            raise ValueError(f"Workspace registry {path} gives one {kind} two names.")
    if any(state == other for name, (_, state) in registry.items()
           for other_name, (other, _) in registry.items() if other_name != name):
        # Another workspace's folder is code a deploy overwrites: never a state folder.
        raise ValueError(f"Workspace registry {path} gives a state folder that is another workspace's folder.")
    return registry


def _read_registry(path: Path) -> object:
    """The registry file's YAML, refused with a one-line reason when it does not parse or repeats a name."""
    text = path.read_text(encoding="utf-8")
    try:
        entries, repeated = yamlio.load(text), yamlio.duplicate_keys(text)
    except yaml.YAMLError as exc:
        raise ValueError(f"Workspace registry {path} is not valid YAML: {' '.join(str(exc).split())}") from exc
    if repeated:
        raise ValueError(f"Workspace registry {path} repeats the name {', '.join(map(repr, repeated))}.")
    return entries


def _entry_folders(entry: object) -> Optional[tuple[str, str]]:
    """The (folder, state folder) texts of one registry entry, or None when it is not a valid entry."""
    if isinstance(entry, dict):
        if not set(entry) <= {"folder", "state"}:
            return None
        folder, state = entry.get("folder"), entry.get("state", entry.get("folder"))
    else:
        folder = state = entry
    if not all(isinstance(f, str) and f.strip() for f in (folder, state)):
        return None
    return folder, state


def workspace_registry() -> dict[str, Path]:
    """Return the registered workspaces: name -> absolute folder (see ``_registry_entries``)."""
    return {name: folder for name, (folder, _) in _registry_entries().items()}


def workspace_state(workspace_dir: Path) -> Path:
    """
    The state folder of a workspace: where the files that are the workspace's own and no deploy
    writes live (its triggers, its run history, its env file and the relative paths of its
    connections). It is the ``state`` of the folder's registry entry, else the folder itself.

    The folder is compared as text made absolute and case-normalized (a relative path, ``..`` or
    the other case on Windows find the same entry), never resolved on disk: it may come from a name
    in a request (Sonar S6549). A link to a registered folder is not followed and is its own state
    folder; every caller gets the folder from ``resolve_workspace`` or ``list_workspaces``.
    """
    folder = Path(workspace_dir)
    key = _path_key(folder)
    return next((state for f, state in _registry_entries().values() if _path_key(f) == key), folder)


def _path_key(path: Path) -> str:
    """A path as text that compares equal for two spellings of one folder, without touching the disk."""
    return os.path.normcase(os.path.abspath(path))


def workspace_db(workspace_dir: Path) -> Path:
    """The workspace's run history (its task rows): ``dataforge.db`` in its state folder."""
    return workspace_state(workspace_dir) / WORKSPACE_DB_FILE


def workspace_local_db(workspace_dir: Path) -> Path:
    """The workspace's second run history, of ``jobs run`` and ``execucoes``: ``data/dataforge.db`` in its state folder."""
    return workspace_state(workspace_dir) / "data" / WORKSPACE_DB_FILE


def triggers_dir(workspace_dir: Path) -> Path:
    """The folder of the workspace's triggers (``<name>.yaml``): ``triggers/`` in its state folder."""
    return workspace_state(workspace_dir) / "triggers"


def _registered_name(folder: Path) -> Optional[str]:
    """The registered name of this resolved folder, or None when the registry does not list it."""
    return next((name for name, path in workspace_registry().items() if path == folder), None)


def workspace_name(workspace_dir: Path) -> str:
    """The name DataForge knows a workspace folder by: its registered name, else the folder's name."""
    return _registered_name(Path(workspace_dir).resolve()) or Path(workspace_dir).name


_warned_shadows: set[Path] = set()


def _registered_folder(base: Path, name: str, registered: Path, state: Path) -> Path:
    """The folder of a registered workspace, once its workspace.yaml and its state folder are there."""
    if not (registered / WORKSPACE_FILE).exists():
        raise ValueError(
            f"Workspace '{name}' is registered in {base / REGISTRY_FILE} at {registered}, "
            "which has no workspace.yaml."
        )
    if not state.is_dir():
        # Never created here: a mistyped state folder would start an empty history and lake.
        raise ValueError(
            f"Workspace '{name}' is registered in {base / REGISTRY_FILE} with the state folder {state}, "
            "which does not exist."
        )
    # The registry naming workspaces/<name> itself is no clash. Compared without touching the disk
    # on the requested name (Sonar S6549): only the home is resolved.
    default = base.resolve() / "workspaces" / name
    if registered != default and registered not in _warned_shadows and (default / WORKSPACE_FILE).exists():
        _warned_shadows.add(registered)   # once per process: the run stream resolves every second
        # Only the registry's folder goes to the log: the name comes from the request (Sonar S5145).
        logger.warning("registered workspace folder %s is used, not the one of the same name under workspaces/", registered)
    return registered


def resolve_workspace(name: Optional[str]) -> Path:
    """
    Resolve a workspace name to its filesystem path.

    Priority:
      1. If name is registered (workspace_registry): the registered folder, which must hold a
         workspace.yaml; it wins over data_dir() / workspaces / <name>, with a warning
      2. If name is given: data_dir() / workspaces / <name>
      3. If name is None: check CWD contains workspace.yaml (backward-compat)

    Raises:
        ValueError: if the name is invalid or not found, its registered folder has no
            workspace.yaml, its registered state folder does not exist, or name is None and CWD
            has no workspace.yaml
    """
    base = data_dir()
    if name is not None:
        if not valid_name(name):
            raise ValueError(
                f"Invalid workspace name '{name}': only alphanumerics, hyphens, and underscores are allowed."
            )
        path = base / "workspaces" / name
        entry = _registry_entries().get(name)
        if entry is not None:
            return _registered_folder(base, name, *entry)
        if not (path / WORKSPACE_FILE).exists():
            raise ValueError(f"Workspace '{name}' not found in {base / 'workspaces'}.")
        # Compared as text: the name comes from the request (Sonar S6549); only the home is resolved.
        key = _path_key(base.resolve() / "workspaces" / name)
        other = next((n for n, (f, _) in _registry_entries().items() if _path_key(f) == key), None)
        if other is not None:   # one folder, one name: the history must not hold it under two (df-16q4v)
            raise ValueError(f"Workspace '{name}' is registered as '{other}' in {base / REGISTRY_FILE}.")
        return path
    # CWD fallback — backward-compatible with existing behavior
    cwd = Path.cwd()
    if (cwd / WORKSPACE_FILE).exists():
        return cwd
    raise ValueError(
        "Não está em um workspace. Use --workspace <nome> ou entre no diretório do workspace."
    )


def list_workspaces() -> list[Path]:
    """
    Return every workspace directory, sorted by workspace name as text (code point order, so
    'B' before 'a' on every platform, unlike Path order on Windows): the registered ones
    (workspace_registry) and the folders under data_dir() / workspaces/ whose name and folder are not
    registered.

    A valid workspace directory contains a workspace.yaml file and has a name resolve_workspace
    accepts; a folder with any other name (df-ahua.23.6), or a registered folder with no
    workspace.yaml, is skipped with a warning.
    Returns an empty list when nothing is registered and the workspaces/ directory does not exist.
    """
    registry = _registry_entries()
    found: dict[str, Path] = {}
    for name, (folder, state) in registry.items():
        if not (folder / WORKSPACE_FILE).exists():
            logger.warning("workspace %s: registered folder %s has no workspace.yaml — skipped", name, folder)
        elif not state.is_dir():
            logger.warning("workspace %s: registered state folder %s does not exist — skipped", name, state)
        else:
            found[name] = folder
    registered = {folder for folder, _ in registry.values()}
    workspaces_dir = data_dir() / "workspaces"
    if workspaces_dir.is_dir():
        for d in (p.parent for p in workspaces_dir.glob(f"*/{WORKSPACE_FILE}")):
            if not valid_name(d.name):
                logger.warning("workspace %s: folder name must match [A-Za-z0-9_-]+ — skipped", d)
            elif d.name not in registry and d.resolve() not in registered:
                found[d.name] = d
    return [found[name] for name in sorted(found)]


def allowed_hosts() -> set[str] | None:
    """
    Return the host names the API answers to: loopback plus $DATAFORGE_ALLOWED_HOSTS
    (comma-separated). None means no Host check, when the variable contains `*`.
    """
    names = {n.strip().lower() for n in os.environ.get(ALLOWED_HOSTS_ENV, "").split(",")}
    names.discard("")
    if "*" in names:
        return None
    return _LOOPBACK_HOSTS | names


_MAX_PORT = 65535


def api_port() -> int:
    """Return the port of the local DataForge API: $DATAFORGE_PORT, else DEFAULT_API_PORT.
    Raises ValueError naming the variable when it is not a port number (df-yvgx)."""
    raw = os.environ.get(PORT_ENV)
    if raw is None:
        return DEFAULT_API_PORT
    text = raw.strip()
    # isascii: '²'.isdigit() is True, yet int('²') raises its own message (df-ahua.23.5).
    port = int(text) if text.isascii() and text.isdigit() else 0
    if not 1 <= port <= _MAX_PORT:
        raise ValueError(f"{PORT_ENV} must be a port number (1-{_MAX_PORT}), got {raw!r}")
    return port


GRACE_ENV = "DATAFORGE_GRACE_SECONDS"


def grace_seconds(default: float) -> float:
    """Seconds the server stays up with no window and no job: $DATAFORGE_GRACE_SECONDS, else ``default``."""
    try:
        value = float(os.environ.get(GRACE_ENV, default))
    except ValueError:
        return default
    return value if value >= 0 else default


def force_offscreen_without_display() -> None:
    """On Linux with no X11/Wayland display, make Qt run headless (QT_QPA_PLATFORM=offscreen)."""
    if sys.platform.startswith("linux") and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"


def global_db_url() -> str:
    """Return the SQLite URL for the global DataForge database."""
    return db_url(data_dir() / "dataforge.db")
