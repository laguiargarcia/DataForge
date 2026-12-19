"""Task type registry. A built-in loads on its first lookup, so importing dataforge stays cheap."""
from __future__ import annotations
from pathlib import Path
from typing import Protocol, ClassVar


class Handler(Protocol):
    type_name: ClassVar[str]
    required_fields: ClassVar[tuple[str, ...]]
    forces_run_failure: ClassVar[bool]

    def run(self, task, job, workspace_dir: Path, db_url: str, run_id: str) -> int:
        ...


# The code a task returns to say it decided not to do its work this time (df-7p0bm.1): the engine records it
# `skipped`, not `failed`, never tries it again, and its dependents see a skipped parent, as when an edge
# condition skips a task. 77 is the "skip" of the automake test harness; no script used it before.
SKIP_EXIT_CODE = 77

_REGISTRY: dict[str, Handler] = {}

# The built-ins load on their first lookup: the message handler alone pulls in twilio and requests,
# and the error handler SQLAlchemy, which a `dataforge --help` must not pay for (df-8x0m.23.18).
_BUILTINS = ("python", "job", "error", "message")


def _load_builtin(type_name: str) -> type:
    # Static imports, not import_module, so the import checkers still see each edge.
    match type_name:
        case "python":
            from .python_handler import PythonHandler as handler  # noqa: PLC0415 -- lazy: fast import
        case "job":
            from .job_handler import JobHandler as handler  # noqa: PLC0415 -- lazy: fast import
        case "error":
            from .error_handler import ErrorHandler as handler  # noqa: PLC0415 -- lazy: fast import
        case _:
            from .message import MessageHandler as handler  # noqa: PLC0415 -- lazy: fast import
    return handler


def register(handler_cls: type) -> None:
    name = handler_cls.type_name
    if name in _REGISTRY or name in _BUILTINS:
        raise ValueError(f"task type '{name}' already registered")
    _REGISTRY[name] = handler_cls()


def get_handler(type_name: str) -> Handler:
    if type_name not in _REGISTRY and type_name in _BUILTINS:
        _REGISTRY[type_name] = _load_builtin(type_name)()
    try:
        return _REGISTRY[type_name]
    except KeyError:
        raise KeyError(f"unknown task type '{type_name}'; registered: {sorted({*_REGISTRY, *_BUILTINS})}")
