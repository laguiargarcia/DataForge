"""Asking for a run without waiting for it, and reading a run's state by id (df-8x0m.23.13.1).

What a product calls through the CLI (`dataforge run --detach`, `dataforge run-state`): the request
records the run and hands it to a detached process, so the run goes on when the caller exits; the
state lives in the run history (`job_runs`), so it survives a restart of whoever asked.
"""
import time
import uuid
from pathlib import Path

import yaml
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import instance
from .compat import data_dir, db_url, global_db_url, logs_dir, resolve_workspace, workspace_db
from .db import ExecucaoORM, JobRunORM, ScheduleORM, init_db, utcnow
from .engine import run_job
from .orphans import reconcile_or_log
from .run_states import REFUSED
from .runlock import WorkspaceBusy
from .liveness import current_owner_text
from .parser import load_job

DB_FILE = "dataforge.db"

# Exit codes of the commands a program calls. 1 stays "the job ran and failed" (`dataforge run`).
EXIT_INVALID_REQUEST = 2
EXIT_STILL_RUNNING = 4  # `run-state --wait --timeout`: the time ran out before the run ended
EXIT_BUSY = 3  # refused: the caller passed `--if-busy refuse` and another run holds the workspace (df-8x0m.23.56)

# `--if-busy` values: wait in the workspace queue (the default) or be refused at once.
IF_BUSY_WAIT = "wait"
IF_BUSY_REFUSE = "refuse"

# How long the request waits for the detached process to take the run over (a Windows interpreter
# can take seconds to start).
START_SECONDS = 60.0
_POLL_SECONDS = 0.05

# job_runs.reason while a requested run waits for another job of its workspace to end. Only on a
# `pending` row: it is cleared when the run starts.
WAITING = "waiting_for_workspace"
_REASON_CHARS = 500

# job_runs.status of a request refused because the workspace was busy; its reason is REFUSED_PREFIX
# + the holding run's id and job, so the answer can name the run to follow. The row is born and
# ended refused: it is never a started run.
REFUSED_PREFIX = "workspace_busy:"
_HOLDER_SECONDS = 5.0  # a run that just took the lock may not have marked itself running yet


class InvalidRequest(Exception):
    """The request names a workspace or a job that cannot run; nothing was recorded."""


def load_request(workspace: str, job: str):
    """(the workspace's folder, its job) for a run of `job`; InvalidRequest when either cannot run."""
    try:
        workspace_path = resolve_workspace(workspace)
        return workspace_path, load_job(workspace_path, job)
    except ValueError as exc:
        raise InvalidRequest(str(exc)) from exc
    except FileNotFoundError as exc:
        raise InvalidRequest(f"Job '{job}' not found in workspace '{workspace}'.") from exc
    except (ValidationError, yaml.YAMLError, TypeError) as exc:
        raise InvalidRequest(f"Job '{job}' of workspace '{workspace}' is not valid: {exc}") from exc


def _log_path() -> Path:
    return logs_dir() / "run-requests.log"


def request_run(
    workspace: str, job: str, dataforge_command: list[str], start_seconds: float | None = None,
    if_busy: str = IF_BUSY_WAIT,
) -> dict:
    """Record a run of `job`, start it in a detached process and answer its state.

    `dataforge_command` is the token list that starts this installation's CLI. Raises
    InvalidRequest, before recording anything, when the workspace or the job cannot be loaded.

    The row is born owned by this process, which stays until the detached one has taken it over:
    a sweep of orphaned runs (dataforge.orphans) in between sees a live owner. If the detached
    process never takes over, the run is ended as failed here, with the reason.

    With `if_busy=refuse` the detached process does not queue: when another run holds the workspace
    it ends the row as refused, and the answer (state `refused`, `held_by`) says which run does.
    """
    load_request(workspace, job)
    run_id = str(uuid.uuid4())
    mine = current_owner_text()
    with Session(init_db(global_db_url())) as session:
        session.add(JobRunORM(
            id=run_id, workspace=workspace, job=job, status="pending", started_at=utcnow(),
            owner_id="system", trigger="manual", owner_process=mine,
        ))
        session.commit()
    if if_busy != IF_BUSY_REFUSE:  # a request that may be refused stamps the schedule only when it starts
        stamp_schedule(workspace, job)
    instance.spawn_detached([*dataforge_command, "run-requested", workspace, job, run_id, "--if-busy", if_busy], _log_path())
    deadline = time.monotonic() + (START_SECONDS if start_seconds is None else start_seconds)
    while not _taken_over(run_id, mine, settled=if_busy == IF_BUSY_REFUSE):
        if time.monotonic() >= deadline:
            _never_started(run_id, mine)
            break
        time.sleep(_POLL_SECONDS)
    return run_state(run_id)


def stamp_schedule(workspace: str, job: str) -> None:
    """Note on the job's schedule that a run of it was asked for (`last_run_at`)."""
    with Session(init_db(global_db_url())) as session:
        schedule = session.get(ScheduleORM, f"{workspace}:{job}")
        if schedule:
            schedule.last_run_at = utcnow()
            session.commit()


def _taken_over(run_id: str, requester: str, settled: bool = False) -> bool:
    """The detached process owns the run. With `settled`, it has also decided: the run is no longer
    pending (it started, or it was refused), because a refusal is not a queue and has no waiting."""
    with Session(init_db(global_db_url())) as session:
        run = session.get(JobRunORM, run_id)
        if run is None:
            return True
        return run.owner_process != requester and not (settled and run.status == "pending")


def _never_started(run_id: str, requester: str) -> None:
    with Session(init_db(global_db_url())) as session:
        run = session.get(JobRunORM, run_id)
        if run and run.owner_process == requester and run.status == "pending":
            run.status, run.finished_at = "failed", utcnow()
            run.reason = f"The run process did not start (see {_log_path()})."
            session.commit()


def _take_over(run_id: str) -> bool:
    """Make this process the owner of a requested run; False when there is nothing left to run."""
    with Session(init_db(global_db_url())) as session:
        run = session.get(JobRunORM, run_id)
        if run is None or run.status != "pending":
            return False
        run.owner_process = current_owner_text()
        session.commit()
        return True


def _set_reason(run_id: str, reason: str | None) -> None:
    with Session(init_db(global_db_url())) as session:
        run = session.get(JobRunORM, run_id)
        if run:
            run.reason = reason
            session.commit()


def find_holder(workspace: str, own_run_id: str, seconds: float | None = None) -> tuple[str, str] | None:
    """(run id, job) of the newest live run holding the workspace, or None when none shows up in `seconds`."""
    deadline = time.monotonic() + (_HOLDER_SECONDS if seconds is None else seconds)
    reconcile_or_log(workspace)  # a row left by a dead process is not the holder
    while True:
        with Session(init_db(global_db_url())) as session:
            row = session.scalars(
                select(JobRunORM).where(
                    JobRunORM.workspace == workspace, JobRunORM.status == "running",
                    JobRunORM.finished_at.is_(None), JobRunORM.id != own_run_id,
                ).order_by(JobRunORM.started_at.desc())
            ).first()
            if row is not None:
                return row.id, row.job
        if time.monotonic() >= deadline:
            return None
        time.sleep(_POLL_SECONDS)


def record_refused(workspace: str, run_id: str) -> None:
    """End the run recorded for a request as refused, naming the run that holds the workspace."""
    holder = find_holder(workspace, run_id)
    reason = REFUSED_PREFIX + (f"{holder[0]}:{holder[1]}" if holder else "")
    with Session(init_db(global_db_url())) as session:
        run = session.get(JobRunORM, run_id)
        if run:
            run.status, run.finished_at, run.reason = REFUSED, utcnow(), reason
            session.commit()


def _started(workspace: str, job: str, run_id: str, if_busy: str) -> None:
    _set_reason(run_id, None)
    if if_busy == IF_BUSY_REFUSE:
        stamp_schedule(workspace, job)


def execute_requested(workspace: str, job: str, run_id: str, if_busy: str = IF_BUSY_WAIT) -> None:
    """Run what request_run recorded. Called in the detached process."""
    if not _take_over(run_id):
        return
    try:
        workspace_path, loaded = load_request(workspace, job)
        run_job(
            loaded, workspace_path, db_url(workspace_db(workspace_path)), run_id,
            on_running=lambda: _started(workspace, job, run_id, if_busy),
            on_wait=lambda: _set_reason(run_id, WAITING),
            wait=if_busy != IF_BUSY_REFUSE,
        )
    except WorkspaceBusy:
        record_refused(workspace, run_id)
    except Exception as exc:  # nobody watches this process: the history must say why it died
        with Session(init_db(global_db_url())) as session:
            run = session.get(JobRunORM, run_id)
            if run and run.finished_at is None:
                run.status, run.finished_at, run.reason = "failed", utcnow(), f"{type(exc).__name__}: {exc}"[:_REASON_CHARS]
                session.commit()
        raise


def _failure(workspace: str, run_id: str) -> tuple[str | None, str | None]:
    """The first failed task of the run and the end of what it printed."""
    try:
        ws_db = workspace_db(resolve_workspace(workspace))
    except ValueError:
        return None, None
    if not Path(ws_db).is_file():
        return None, None
    with Session(init_db(db_url(ws_db))) as session:
        row = session.scalars(
            select(ExecucaoORM).where(ExecucaoORM.run_id == run_id, ExecucaoORM.status == "failed")
            .order_by(ExecucaoORM.id)
        ).first()
        if row is None:
            return None, None
        return row.task, (row.output or "").strip()[-_REASON_CHARS:] or None


def run_state(run_id: str) -> dict | None:
    """The run's state as the fixed-field object a program reads; None for an unknown id.

    `state` is one of: pending (accepted, not started), waiting (in the workspace queue),
    running, success, failed, refused (workspace busy and the caller asked to be refused; the
    answer then also has `held_by`). A run whose process died is ended as failed, with the reason.
    """
    if not (data_dir() / DB_FILE).is_file():
        return None
    with Session(init_db(global_db_url())) as session:
        run = session.get(JobRunORM, run_id)
        if run is None:
            return None
        if run.finished_at is None:
            # A run whose process died says pending or running forever: end it before answering.
            reconcile_or_log(run.workspace)
            session.refresh(run)
        return _answer(run)


def _held_by(run: JobRunORM) -> dict | None:
    """The {"run_id", "job"} a refused run names as holding the workspace, or None when unknown."""
    holder_id, _, holder_job = (run.reason or "")[len(REFUSED_PREFIX):].partition(":")
    return {"run_id": holder_id, "job": holder_job} if holder_id else None


def _refused_reason(held_by: dict | None) -> str:
    if held_by is None:
        return "Workspace busy: another run holds it."
    return f"Workspace busy: run {held_by['run_id']} ({held_by['job']}) holds it."


def _reason(run: JobRunORM, held_by: dict | None) -> str | None:
    """What a person reads about the run: who holds the workspace for a refused one, nothing while
    it waits in the queue (the state already says so), else the reason recorded on the row."""
    if run.status == REFUSED:
        return _refused_reason(held_by)
    if run.reason == WAITING:
        return None
    return run.reason


def _answer(run: JobRunORM) -> dict:
    """The fixed-field object of one run row; a refused run's also has `held_by` (null when no live
    run is known to hold the workspace)."""
    refused = run.status == REFUSED
    held_by = _held_by(run) if refused else None
    failed_task, output = _failure(run.workspace, run.id) if run.status == "failed" else (None, None)
    reason = _reason(run, held_by)
    answer = {
        "run_id": run.id,
        "workspace": run.workspace,
        "job": run.job,
        "state": "waiting" if run.status == "pending" and run.reason == WAITING else run.status,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "failed_task": failed_task,
        "reason": reason or output,
    }
    if refused:
        answer["held_by"] = held_by
    return answer


def wait_for_end(run_id: str, timeout: float | None = None, poll_seconds: float = 0.5) -> dict | None:
    """run_state(), answered only when the run has ended, or when `timeout` seconds have passed
    (then the answer is the state in progress). One process follows the whole run, instead of one
    per question: starting the CLI costs about a second on Windows (df-8x0m.23.17)."""
    deadline = None if timeout is None else time.monotonic() + timeout
    while True:
        state = run_state(run_id)
        ended = state is None or state["finished_at"] is not None
        if ended or (deadline is not None and time.monotonic() >= deadline):
            return state
        time.sleep(poll_seconds)
