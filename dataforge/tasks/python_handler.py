import logging
import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy.orm import Session

from ..compat import WORKSPACE_STATE_ENV, workspace_state
from ..db import ExecucaoORM, init_db, utcnow
from ..models import Job, Task
from . import SKIP_EXIT_CODE, get_handler

# What the script is told about its run: the names of the run's tasks that failed before it started.
FAILED_TASKS_ENV = "DATAFORGE_FAILED_TASKS"
# The script prints in UTF-8 and the engine reads it so: in the locale's code page (cp1252 on Windows),
# a print of a character outside it, such as '→' or a bank's description, would kill the task.
OUTPUT_ENCODING = "utf-8"


def _load_env_file(path: Path) -> dict[str, str]:
    """The KEY=VALUE pairs of the job's env file; none when the file does not exist (a checkout or a demo
    without the secrets runs the job's tasks that need none, df-5exw.13)."""
    env = {}
    if not path.is_file():
        return env
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        env[key.strip()] = value.strip().strip('"').strip("'")
    return env


def _is_verdict(task: Task) -> bool:
    """True for a task whose type forces the run to fail (`error`): the run's verdict, not a cause.
    A type nobody registered is not one: saying so is not this handler's business."""
    try:
        return get_handler(task.type).forces_run_failure
    except KeyError:
        return False


def _failed_tasks(session: Session, job: Job, task: Task, run_id: str) -> str:
    """The job's other tasks whose last attempt in this run so far failed, comma-joined in the
    order they last ran. Left out: `task` itself (an earlier attempt of the
    script that asks is not news to it), a task that failed and then passed on a retry, and the
    verdict tasks. A `job` task writes no row of its own and a sub-job's rows carry its own name,
    so neither is seen from here."""
    left_out = {t.name for t in job.tasks if _is_verdict(t)} | {task.name}
    last: dict[str, str] = {}
    rows = session.query(ExecucaoORM.task, ExecucaoORM.status).filter(
        ExecucaoORM.job == job.name, ExecucaoORM.run_id == run_id).order_by(ExecucaoORM.id)
    for name, status in rows:
        last.pop(name, None)   # so the dict keeps the order of each task's last row
        last[name] = status
    return ",".join(name for name, status in last.items() if status == "failed" and name not in left_out)


def _status(returncode: int) -> str:
    """The row's status for the script's exit code: the skip code is a decision, not a failure."""
    if returncode == 0:
        return "success"
    return "skipped" if returncode == SKIP_EXIT_CODE else "failed"


class PythonHandler:
    type_name = "python"
    required_fields = ("script",)
    forces_run_failure = False

    def run(self, task: Task, job: Job, workspace_dir: Path, db_url: str, run_id: str) -> int:
        if not task.script:
            raise ValueError(f"Task '{task.name}' type=python requires 'script:'")

        db_engine = init_db(db_url)
        # task.script is RELATIVE TO scripts/ (bare, no 'scripts/' prefix); scripts/ is the
        # enforced root for all workspace scripts.
        script_path = workspace_dir / "scripts" / task.script

        with Session(db_engine) as session:
            failed_tasks = _failed_tasks(session, job, task, run_id)
            execucao = ExecucaoORM(
                job=job.name, task=task.name,
                status="running", inicio=utcnow(),
                run_id=run_id,
            )
            session.add(execucao)
            session.commit()
            execucao_id = execucao.id

        env = os.environ.copy()
        env_note = ""
        if job.env_file:
            env_path = workspace_state(workspace_dir) / job.env_file
            env.update(_load_env_file(env_path))
            if not env_path.is_file():
                env_note = f"dataforge: env_file {job.env_file} não existe em {env_path.parent}: nada carregado\n"
        env[FAILED_TASKS_ENV] = failed_tasks   # after the env file: the engine's word, not the workspace's
        env[WORKSPACE_STATE_ENV] = str(workspace_state(workspace_dir))   # so is where the workspace's own files live
        env["PYTHONIOENCODING"] = OUTPUT_ENCODING   # so is the encoding the engine reads the output in

        args = [sys.executable, str(script_path)]
        for k, v in task.params.items():
            args += [f"--{k}", str(v)]

        proc = subprocess.Popen(
            args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding=OUTPUT_ENCODING, errors="replace", env=env,
        )
        stdout_output, _ = proc.communicate()
        fim = utcnow()

        with Session(db_engine) as session:
            execucao = session.get(ExecucaoORM, execucao_id)
            if execucao is None:
                logging.getLogger(__name__).error(
                    "ExecucaoORM row %s not found during update", execucao_id
                )
                return proc.returncode
            execucao.status = _status(proc.returncode)
            execucao.fim = fim
            execucao.duracao_segundos = (fim - execucao.inicio).total_seconds()
            execucao.output = env_note + stdout_output
            session.commit()

        return proc.returncode
