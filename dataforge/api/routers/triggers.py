import logging
import subprocess

import croniter as croniter_module
from fastapi import APIRouter, HTTPException

from dataforge.models import TriggerModel
from dataforge.parser import delete_trigger, load_triggers, save_trigger
from dataforge.compat import resolve_workspace, triggers_dir, valid_name
from dataforge.scheduling import (
    _platform_check_cron,
    _platform_deregister_trigger,
    _platform_register_trigger,
)

logger = logging.getLogger(__name__)
router = APIRouter()



def _validate_trigger_name(name: str) -> None:
    """Raise HTTP 400 if name contains path separators or other unsafe characters (T-01.5-01)."""
    if not valid_name(name):   # fullmatch: 'daily\n' is refused too (df-utq8)
        raise HTTPException(
            status_code=400,
            detail=f"Invalid trigger name '{name}': only alphanumerics, hyphens, and underscores are allowed",
        )


def _validate_cron(cron: str) -> None:
    """Raise HTTP 400 unless *cron* is valid and this machine's OS scheduler can run it. Checked
    before anything is saved or deregistered, so a refused cron changes nothing (df-vo3x.3)."""
    if not croniter_module.croniter.is_valid(cron):
        raise HTTPException(status_code=400, detail=f"Invalid cron expression: '{cron}'")
    try:
        _platform_check_cron(cron)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"The OS scheduler on this machine cannot run cron '{cron}' (UTC): {exc}",
        ) from exc


# What a failing OS scheduler command raises: crontab or launchctl exiting non-zero, a missing
# binary or an unwritable plist (OSError), Task Scheduler's RuntimeError, a translator's ValueError.
_OS_SCHEDULER_ERRORS = (subprocess.CalledProcessError, OSError, RuntimeError, ValueError)


def _register_os_trigger(ws: str, trigger: TriggerModel) -> str | None:
    """Dispatch to platform-specific OS registration. Returns an optional warning.

    Callers save the trigger file first, and the file is the source of truth: when the OS
    scheduler command fails, the result is a warning that the task is missing, not an error that
    hides the saved trigger behind a 500 (df-vo3x.6)."""
    logger.info("_register_os_trigger: ws=%s trigger=%s", ws, trigger.name)
    try:
        return _platform_register_trigger(ws, trigger.name, trigger.cron)
    except _OS_SCHEDULER_ERRORS as exc:
        logger.warning("_register_os_trigger: the OS scheduler failed (%s)", type(exc).__name__)
        return (f"Trigger saved, but the OS scheduler did not register it: {exc}. It will not "
                "run on schedule until it is saved again.")


def _deregister_os_trigger(ws: str, trigger_name: str) -> None:
    """Dispatch to platform-specific OS deregistration. A failure is raised before the caller
    changes the trigger file, so a failed delete or update leaves both as they were."""
    logger.info("_deregister_os_trigger: ws=%s trigger=%s", ws, trigger_name)
    _platform_deregister_trigger(ws, trigger_name)


@router.get("/{ws}/triggers")
def list_triggers(ws: str):
    """Return all triggers for the workspace as a JSON list."""
    try:
        workspace_dir = resolve_workspace(ws)
    except ValueError:
        raise HTTPException(status_code=404, detail=f"Workspace '{ws}' not found")
    return [t.model_dump() for t in load_triggers(workspace_dir)]


@router.post("/{ws}/triggers", status_code=201)
def create_trigger(ws: str, trigger: TriggerModel):
    """Create a trigger YAML file on disk and register with OS scheduler."""
    _validate_trigger_name(trigger.name)
    _validate_cron(trigger.cron)
    try:
        workspace_dir = resolve_workspace(ws)
    except ValueError:
        raise HTTPException(status_code=404, detail=f"Workspace '{ws}' not found")
    save_trigger(workspace_dir, trigger)
    warning = _register_os_trigger(ws, trigger)
    result = trigger.model_dump()
    if warning:
        result["warnings"] = [warning]
    return result


@router.put("/{ws}/triggers/{name}")
def update_trigger(ws: str, name: str, trigger: TriggerModel):
    """Update an existing trigger: deregister old OS task, save new YAML, register new OS task."""
    _validate_trigger_name(name)
    _validate_trigger_name(trigger.name)
    _validate_cron(trigger.cron)
    try:
        workspace_dir = resolve_workspace(ws)
    except ValueError:
        raise HTTPException(status_code=404, detail=f"Workspace '{ws}' not found")
    if not (triggers_dir(workspace_dir) / f"{name}.yaml").exists():
        raise HTTPException(status_code=404, detail=f"Trigger '{name}' not found")
    _deregister_os_trigger(ws, name)
    save_trigger(workspace_dir, trigger)
    warning = _register_os_trigger(ws, trigger)
    result = trigger.model_dump()
    if warning:
        result["warnings"] = [warning]
    return result


@router.delete("/{ws}/triggers/{name}", status_code=204)
def remove_trigger(ws: str, name: str):
    """Delete a trigger YAML file and deregister from OS scheduler."""
    _validate_trigger_name(name)
    try:
        workspace_dir = resolve_workspace(ws)
    except ValueError:
        raise HTTPException(status_code=404, detail=f"Workspace '{ws}' not found")
    _deregister_os_trigger(ws, name)
    delete_trigger(workspace_dir, name)
