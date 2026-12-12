"""Task type registry. A built-in loads on its first lookup, so importing dataforge stays cheap."""
from __future__ import annotations
from importlib import import_module
from pathlib import Path
from typing import Protocol, ClassVar


class Handler(Protocol):
    type_name: ClassVar[str]
    required_fields: ClassVar[tuple[str, ...]]
    forces_run_failure: ClassVar[bool]

    def run(self, task, job, workspace_dir: Path, db_url: str, run_id: str | None) -> int:
        ...


_REGISTRY: dict[str, Handler] = {}

# type name -> (module, class): the message handler alone pulls in twilio and
# requests, and the error handler SQLAlchemy, which a `dataforge --help` must not pay for (df-8x0m.23.18).
_BUILTINS: dict[str, tuple[str, str]] = {
    "python": ("dataforge.tasks.python_handler", "PythonHandler"),
    "job": ("dataforge.tasks.job_handler", "JobHandler"),
    "error": ("dataforge.tasks.error_handler", "ErrorHandler"),
    "message": ("dataforge.tasks.message", "MessageHandler"),
}


def register(handler_cls: type) -> None:
    name = handler_cls.type_name
    if name in _REGISTRY or name in _BUILTINS:
        raise ValueError(f"task type '{name}' already registered")
    _REGISTRY[name] = handler_cls()


def get_handler(type_name: str) -> Handler:
    if type_name not in _REGISTRY and type_name in _BUILTINS:
        module, cls = _BUILTINS[type_name]
        _REGISTRY[type_name] = getattr(import_module(module), cls)()
    try:
        return _REGISTRY[type_name]
    except KeyError:
        raise KeyError(f"unknown task type '{type_name}'; registered: {sorted(_REGISTRY.keys() | _BUILTINS.keys())}")
