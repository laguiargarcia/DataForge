"""Rules of dataforge/tasks/python_handler.py, the `python` task: it runs scripts/<task.script> with
the interpreter running DataForge, each param as '--<name> <value>', and the process environment plus
the job's env file (whose variables win); its row reads `running` while the script runs and then
`success`, `skipped` (the reserved skip code) or `failed` by the exit code, with the script's stdout and stderr as its output, which the
script prints and the engine reads in UTF-8; the handler returns the script's exit code.

Five tests start a short Python child each; the scripts only touch the test's tmp_path."""
import json
import logging
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from dataforge.compat import db_url as make_db_url
from dataforge.db import ExecucaoORM, init_db, utcnow
from dataforge.models import Job, RetryConfig, Task
from dataforge.tasks import SKIP_EXIT_CODE
from dataforge.tasks.python_handler import PythonHandler

_NO_RETRY = RetryConfig(attempts=1, delay_seconds=0)
# Prints what the script was given and what its own task row holds while it runs.
_REPORT = """\
import json, os, sqlite3, sys
db = sys.argv[sys.argv.index("--db") + 1]
con = sqlite3.connect(db)
rows = con.execute("select status, fim, run_id from execucoes").fetchall()
con.close()
print(json.dumps({"argv": sys.argv[1:], "rows": rows, "shared": os.environ.get("SHARED"),
                  "only_os": os.environ.get("ONLY_OS"), "only_file": os.environ.get("ONLY_FILE"),
                  "state": os.environ.get("DATAFORGE_WORKSPACE_STATE")}))
"""


def _plant_script(ws: Path, rel: str, code: str) -> None:
    path = ws / "scripts" / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(code.encode("utf-8"))


def _rows(url: str) -> list[ExecucaoORM]:
    engine = init_db(url)
    with Session(engine, expire_on_commit=False) as s:
        rows = s.query(ExecucaoORM).all()
        s.expunge_all()
    engine.dispose()
    return rows


def _run(ws: Path, script: str, params: dict, env_file=None, run_id="r1"):
    url = make_db_url(ws / "dataforge.db")
    task = Task(name="step", type="python", script=script, params=params, retry=_NO_RETRY)
    job = Job(name="nightly", tasks=[task], env_file=env_file, retry=_NO_RETRY)
    rc = PythonHandler().run(task, job, ws, url, run_id=run_id)
    return rc, url


def test_a_script_gets_its_params_and_environment_and_its_row_succeeds(tmp_path, monkeypatch):
    """A script under scripts/ gets '--<param> <str(value)>' in order and the process environment
    overlaid with the env file; meanwhile its row reads `running` for its run, with no end. When it
    exits 0 the handler returns 0 and the row is `success`, ended, its duration the time between
    start and end, and its output exactly what the script printed."""
    monkeypatch.setenv("SHARED", "from the os")
    monkeypatch.setenv("ONLY_OS", "os")
    (tmp_path / "secrets.env").write_bytes(b"SHARED=from the file\nONLY_FILE='file'\n")
    _plant_script(tmp_path, "etl/report.py", _REPORT)
    db = str(tmp_path / "dataforge.db")
    before = utcnow()

    rc, url = _run(tmp_path, "etl/report.py", {"db": db, "date": "2026-01-01", "n": 3, "flag": True},
                   env_file="secrets.env")

    assert rc == 0
    [row] = _rows(url)
    seen = json.loads(row.output)
    assert row.output == json.dumps(seen) + "\n"
    assert seen["argv"] == ["--db", db, "--date", "2026-01-01", "--n", "3", "--flag", "True"]
    assert seen["rows"] == [["running", None, "r1"]]
    assert (seen["shared"], seen["only_os"], seen["only_file"]) == ("from the file", "os", "file")
    assert seen["state"] == str(tmp_path)   # no registry: the state folder is the workspace's
    assert (row.job, row.task, row.status, row.run_id) == ("nightly", "step", "success", "r1")
    assert before <= row.inicio <= row.fim
    assert row.duracao_segundos == (row.fim - row.inicio).total_seconds()


def test_a_missing_env_file_loads_nothing_and_the_output_says_so(tmp_path):
    """The job names an env file the state folder does not have (a checkout or the demo, without the
    secrets; df-5exw.13): the script still runs, and its output starts with one line saying so."""
    _plant_script(tmp_path, "ok.py", "print('ran')\n")

    rc, url = _run(tmp_path, "ok.py", {}, env_file=".env")

    assert rc == 0
    [row] = _rows(url)
    assert row.output.splitlines() == [f"dataforge: env_file .env não existe em {tmp_path}: nada carregado", "ran"]


def test_a_failing_script_returns_its_code_and_its_row_keeps_stdout_and_stderr(tmp_path):
    """A script that exits non-zero makes the handler return that code and its row `failed`, ended,
    with what it wrote to stdout and to stderr in the output."""
    _plant_script(tmp_path, "boom.py",
                  "import sys\nprint('to stdout', flush=True)\nprint('to stderr', file=sys.stderr)\n"
                  "sys.exit(3)\n")

    rc, url = _run(tmp_path, "boom.py", {})

    assert rc == 3
    [row] = _rows(url)
    assert (row.status, row.run_id) == ("failed", "r1")
    assert "to stdout" in row.output
    assert "to stderr" in row.output
    assert row.duracao_segundos == (row.fim - row.inicio).total_seconds()


def test_a_script_that_exits_with_the_skip_code_leaves_a_skipped_row_with_its_output(tmp_path):
    """The skip code (df-7p0bm.1) is the script deciding there is nothing to do: its row is `skipped`,
    not `failed`, keeps what it printed, and the handler returns the code for the engine."""
    _plant_script(tmp_path, "decide.py", f"import sys\nprint('nothing new')\nsys.exit({SKIP_EXIT_CODE})\n")

    rc, url = _run(tmp_path, "decide.py", {})

    assert rc == SKIP_EXIT_CODE
    [row] = _rows(url)
    assert (row.status, row.output.strip()) == ("skipped", "nothing new")
    assert row.fim is not None


def test_a_row_gone_while_the_script_ran_is_logged_and_the_code_returned(tmp_path, caplog):
    """If the task's row disappears while its script runs, the handler logs an error naming the row
    and still returns the script's exit code, writing no row back."""
    _plant_script(tmp_path, "vanish.py",
                  "import sqlite3, sys\ncon = sqlite3.connect(sys.argv[2])\n"
                  "con.execute('delete from execucoes')\ncon.commit()\ncon.close()\nsys.exit(4)\n")

    with caplog.at_level(logging.ERROR, logger="dataforge.tasks.python_handler"):
        rc, url = _run(tmp_path, "vanish.py", {"db": str(tmp_path / "dataforge.db")})

    assert rc == 4
    assert _rows(url) == []
    [record] = [r for r in caplog.records if r.name == "dataforge.tasks.python_handler"]
    assert record.levelno == logging.ERROR
    assert "row 1 not found" in record.getMessage()   # the first row of a fresh store has id 1


def test_a_script_prints_any_character_whatever_the_code_page_of_the_machine(tmp_path, monkeypatch):
    """The script prints in UTF-8 and its row keeps the text as printed, also where the environment
    says cp1252 (Windows's locale, where a '→' would kill the task) and where the env file says
    otherwise: the encoding is the engine's word. Bytes that are not UTF-8 never fail the run."""
    monkeypatch.setenv("PYTHONIOENCODING", "cp1252")
    _plant_script(tmp_path, "p.py", "import sys\nprint('→ ação 🙂', flush=True)\nsys.stdout.buffer.write(b'fim \\xff')\n")
    (tmp_path / "job.env").write_text("PYTHONIOENCODING=ascii\n", encoding="utf-8")
    rc, url = _run(tmp_path, "p.py", {}, env_file="job.env")
    (row,) = _rows(url)
    assert (rc, row.status) == (0, "success"), row.output
    assert row.output.splitlines() == ["→ ação 🙂", "fim \ufffd"]


def test_a_python_task_without_a_script_is_refused_before_anything_runs(tmp_path):
    """A python task with no script raises ValueError naming the task, and creates no task store."""
    task = Task(name="orphan", type="python", retry=_NO_RETRY)
    job = Job(name="nightly", tasks=[task], retry=_NO_RETRY)
    with pytest.raises(ValueError, match="'orphan'"):
        PythonHandler().run(task, job, tmp_path, make_db_url(tmp_path / "dataforge.db"), run_id="r1")
    assert not (tmp_path / "dataforge.db").exists()


def test_the_script_runs_with_the_interpreter_running_dataforge(tmp_path, monkeypatch):
    """The script is started as [sys.executable, <workspace>/scripts/<script>, params...], without a
    shell, capturing stdout and stderr together as text."""
    calls = []

    class _Done:
        returncode = 0

        def __init__(self, args, **kwargs):
            calls.append((args, kwargs))

        def communicate(self):
            return "done\n", None

    monkeypatch.setattr("dataforge.tasks.python_handler.subprocess.Popen", _Done)
    rc, url = _run(tmp_path, "a/b.py", {"x": 1})
    assert rc == 0
    [(args, kwargs)] = calls
    assert args == [sys.executable, str(tmp_path / "scripts" / "a" / "b.py"), "--x", "1"]
    assert kwargs["stdout"] == subprocess.PIPE
    assert kwargs["stderr"] == subprocess.STDOUT
    assert kwargs["text"] is True
    assert kwargs.get("shell", False) is False
    assert _rows(url)[0].output == "done\n"


# --- DATAFORGE_FAILED_TASKS: what a script is told about its run (df-ahua.3.2) ------------------

_SAY_FAILED = "import os\nprint(repr(os.environ.get('DATAFORGE_FAILED_TASKS')))\n"


def _told(tmp_path, earlier, tasks=(), run_id="r1", env_file=None):
    """What the script reads in DATAFORGE_FAILED_TASKS after the `earlier` rows (task, status, run)."""
    url = make_db_url(tmp_path / "dataforge.db")
    engine = init_db(url)
    with Session(engine) as s:
        s.add_all(ExecucaoORM(job=job, task=name, status=status, run_id=run)
                  for job, name, status, run in earlier)
        s.commit()
    engine.dispose()
    _plant_script(tmp_path, "say.py", _SAY_FAILED)
    task = Task(name="step", type="python", script="say.py", retry=_NO_RETRY)
    job = Job(name="nightly", tasks=[*tasks, task], env_file=env_file, retry=_NO_RETRY)
    assert PythonHandler().run(task, job, tmp_path, url, run_id=run_id) == 0
    return _rows(url)[-1].output.strip()


def test_a_script_is_told_the_tasks_of_its_run_that_failed(tmp_path):
    """The names come in the order the tasks last ran; a task that passed, a task of another run or
    of another job, and the script's own running row are not among them."""
    earlier = [("nightly", "b", "failed", "r1"), ("nightly", "ok", "success", "r1"),
               ("nightly", "a", "failed", "r1"), ("nightly", "skip", "skipped", "r1"),
               ("nightly", "other_run", "failed", "r0"), ("weekly", "other_job", "failed", "r1")]
    assert _told(tmp_path, earlier) == repr("b,a")


def test_a_task_that_passed_on_a_retry_is_not_a_failed_one(tmp_path):
    """Each attempt leaves a row: the last one says how the task ended."""
    earlier = [("nightly", "flaky", "failed", "r1"), ("nightly", "dead", "failed", "r1"),
               ("nightly", "flaky", "success", "r1"), ("nightly", "dead", "failed", "r1")]
    assert _told(tmp_path, earlier) == repr("dead")


def test_the_order_is_the_one_of_each_task_last_attempt(tmp_path):
    """A task tried again after another one failed comes after it."""
    earlier = [("nightly", "a", "failed", "r1"), ("nightly", "b", "failed", "r1"),
               ("nightly", "a", "failed", "r1")]
    assert _told(tmp_path, earlier) == repr("b,a")


def test_an_error_task_is_the_verdict_and_not_a_failed_task(tmp_path):
    verdict = Task(name="job_failed", type="error", retry=_NO_RETRY)
    earlier = [("nightly", "a", "failed", "r1"), ("nightly", "job_failed", "failed", "r1")]
    assert _told(tmp_path, earlier, tasks=[verdict]) == repr("a")


def test_an_earlier_attempt_of_the_script_itself_is_not_a_failed_task(tmp_path):
    """A script tried again is not told that it failed: at the end of a good run it would otherwise
    report its own first attempt (df-ahua.3.2)."""
    earlier = [("nightly", "a", "failed", "r1"), ("nightly", "step", "failed", "r1")]
    assert _told(tmp_path, earlier) == repr("a")
    assert _told(tmp_path, [("nightly", "step", "failed", "r2")], run_id="r2") == repr("")


def test_a_task_of_a_type_nobody_registered_does_not_stop_the_script(tmp_path):
    """An inactive leftover of an unknown type, which the engine prunes, must not break the others."""
    leftover = Task(name="old", type="nao_registrado", active=False, retry=_NO_RETRY)
    assert _told(tmp_path, [("nightly", "a", "failed", "r1")], tasks=[leftover]) == repr("a")
    # and it is not taken for a verdict task: a failed row of it is told like any other
    assert _told(tmp_path, [("nightly", "old", "failed", "r1")], tasks=[leftover]) == repr("a,old")


def test_with_nothing_failed_the_variable_is_empty(tmp_path, monkeypatch):
    """Set and empty, never inherited: a value in the caller's environment or in the env file does
    not reach the script."""
    monkeypatch.setenv("DATAFORGE_FAILED_TASKS", "from_the_caller")
    (tmp_path / "secrets.env").write_bytes(b"DATAFORGE_FAILED_TASKS=from_the_file\n")
    earlier = [("nightly", "ok", "success", "r1"), ("nightly", "loose", "failed", None)]
    assert _told(tmp_path, earlier, env_file="secrets.env") == repr("")


def test_the_state_folder_variable_is_the_engines_word_over_the_caller_and_the_env_file(tmp_path, monkeypatch):
    """DATAFORGE_WORKSPACE_STATE (df-8x0m.23.14.13.3) is set after the env file, like
    DATAFORGE_FAILED_TASKS: a value of the caller or of the env file never reaches the script."""
    monkeypatch.setenv("DATAFORGE_WORKSPACE_STATE", "from_the_caller")
    (tmp_path / "secrets.env").write_bytes(b"DATAFORGE_WORKSPACE_STATE=from_the_file\n")
    _plant_script(tmp_path, "s.py", "import os\nprint(os.environ['DATAFORGE_WORKSPACE_STATE'])\n")
    rc, url = _run(tmp_path, "s.py", {}, env_file="secrets.env")
    assert rc == 0
    [row] = _rows(url)
    assert row.output == f"{tmp_path}\n"
