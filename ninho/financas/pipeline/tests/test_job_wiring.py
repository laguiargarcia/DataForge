"""How finance_daily and refazer end when a task fails or the data checks warn (ADR 0004,
df-ahua.3). The engine decides a run's status from its leaves and its error tasks only, so these
tests run the real job.yaml through the real engine with a fake task runner: each scenario states
which tasks fail, and the run status and the trip-wire task are checked.

The jobs are read from this checkout (_delta_util.ROOT).
"""
import json
import re
import shutil

import pytest
from sqlalchemy.orm import Session

from dataforge import engine
from dataforge.db import JobRunORM
from dataforge.engine import run_job, run_task_with_retry
from dataforge.dag import topological_levels
from dataforge.models import Job, RetryConfig, Task
from dataforge.tasks import SKIP_EXIT_CODE
from dataforge.parser import load_job, load_jobs
from tests import _delta_util
from tests.test_report_scripts import ENTRADAS

from ninho.financas.publicadas import PUBLICADAS

WORKSPACE = _delta_util.SCRIPTS.parent
NO_RETRY = RetryConfig(attempts=1, delay_seconds=0)


@pytest.fixture
def outcomes(monkeypatch):
    """Task name -> return code for the fake runner; unlisted tasks succeed. `error` tasks run for
    real, since their handler is what forces the run to fail."""
    codes: dict[str, int] = {}
    monkeypatch.setattr(engine, "run_task_with_retry",
                        lambda t, *a, **k: run_task_with_retry(t, *a, **k) if t.type == "error"
                        else codes.get(t.name, 0))
    return codes


def _run(job_name, tmp_path, db_url, global_engine):
    job = load_job(WORKSPACE, job_name)
    for t in job.tasks:
        t.retry = NO_RETRY
    with Session(global_engine) as s:
        s.add(JobRunORM(id="run-1", workspace="ws", job=job_name, status="pending"))
        s.commit()
    results = run_job(job, tmp_path, db_url, "run-1")
    with Session(global_engine) as s:
        return s.get(JobRunORM, "run-1").status, results


def test_finance_daily_clean_run_succeeds_and_the_trip_wire_stays_off(tmp_path, db_url,
                                                                       global_engine, outcomes):
    status, results = _run("finance_daily", tmp_path, db_url, global_engine)
    assert status == "success"
    assert results["data_warnings"] == 0
    assert results["job_failed"] == "skipped"


# The bug the trip-wire fixes: before it, a failed fetch (all else skipped) ended as success.
@pytest.mark.parametrize("failing", ["rede", "fetch", "transform", "curate", "fact_card_statement",
                                     "classify", "report", "conferencia_saldo", "lancamentos_suspeitos",
                                     "transform_extrato", "extrato", "veredito_suspeitos", "conferencia_fatura",
                                     "calendar", "conferir_publicadas"])
def test_finance_daily_fails_when_any_task_fails(tmp_path, db_url, global_engine, outcomes, failing):
    outcomes[failing] = 1
    status, results = _run("finance_daily", tmp_path, db_url, global_engine)
    assert status == "failed"
    assert results["job_failed"] == 1


# The coleta (df-7p0bm.2): novidade, then finance_daily as a sub-job. The sub-job loads its job.yaml from the
# workspace the run is given, so the jobs are copied there; job and error tasks run for real, the rest is faked.
@pytest.fixture
def coleta(tmp_path, db_url, global_engine, monkeypatch):
    shutil.copytree(WORKSPACE / "jobs", tmp_path / "jobs")
    monkeypatch.setattr(engine.time, "sleep", lambda _s: None)   # the sub-job keeps its job.yaml's retries
    codes: dict[str, int] = {}
    monkeypatch.setattr(engine, "run_task_with_retry",
                        lambda t, *a, **k: run_task_with_retry(t, *a, **k) if t.type in ("error", "job")
                        else codes.get(t.name, 0))

    def run(**outcome):
        codes.update(outcome)
        return _run("coleta", tmp_path, db_url, global_engine)
    return run


def test_coleta_with_nothing_new_succeeds_without_running_the_daily(coleta):
    status, results = coleta(novidade=SKIP_EXIT_CODE)
    assert (status, results) == ("success", {"novidade": "skipped", "diario": "skipped"})


def test_coleta_with_something_new_runs_the_whole_daily(coleta):
    assert coleta() == ("success", {"novidade": 0, "diario": 0})


@pytest.mark.parametrize("failing", ["novidade", "rede", "fetch", "report"])
def test_coleta_fails_when_novidade_or_a_task_of_the_daily_fails(coleta, failing):
    status, results = coleta(**{failing: 1})
    assert status == "failed"
    assert results["diario"] == ("skipped" if failing == "novidade" else 1)


# A failed balance check does not hide the other tasks' warnings: data_warnings still runs, and the
# trip-wire still fails the run (df-z4fh.1).
def test_finance_daily_warnings_run_when_the_balance_check_fails(tmp_path, db_url, global_engine, outcomes):
    outcomes["conferencia_saldo"] = 1
    status, results = _run("finance_daily", tmp_path, db_url, global_engine)
    assert status == "failed"
    assert results["lancamentos_suspeitos"] == "skipped"
    assert results["extrato"] == 0   # the statement does not depend on the balance check (df-z4fh.5)
    assert results["data_warnings"] == 0
    assert results["job_failed"] == 1


# Nor does a failure of the suspect marking (df-z4fh.2).
def test_finance_daily_warnings_run_when_the_suspect_marking_fails(tmp_path, db_url, global_engine, outcomes):
    outcomes["lancamentos_suspeitos"] = 1
    status, results = _run("finance_daily", tmp_path, db_url, global_engine)
    assert status == "failed"
    assert results["extrato"] == 0
    assert results["veredito_suspeitos"] == "skipped"   # its table would be yesterday's (df-z4fh.3)
    assert results["data_warnings"] == 0
    assert results["job_failed"] == 1


# Nor does a failure of the statement reading (df-5exw.8): the transactions and the statement of yesterday go
# on, and the run fails after the warnings ran.
@pytest.mark.parametrize("failing", ["transform_extrato", "extrato"])
def test_finance_daily_warnings_run_when_the_statement_reading_fails(tmp_path, db_url, global_engine, outcomes,
                                                                     failing):
    outcomes[failing] = 1
    status, results = _run("finance_daily", tmp_path, db_url, global_engine)
    assert status == "failed"
    assert results["transform"] == 0
    assert results["veredito_suspeitos"] == 0   # it reads the statement tables extrato left (df-z4fh.3)
    assert results["data_warnings"] == 0
    assert results["job_failed"] == 1


# Nor does a failure of the statement's verdict (df-z4fh.3).
def test_finance_daily_warnings_run_when_the_verdict_fails(tmp_path, db_url, global_engine, outcomes):
    outcomes["veredito_suspeitos"] = 1
    status, results = _run("finance_daily", tmp_path, db_url, global_engine)
    assert status == "failed"
    assert results["data_warnings"] == 0
    assert results["job_failed"] == 1


# Nor does a failure of the card check by each bill (df-acz4).
def test_finance_daily_warnings_run_when_the_card_check_fails(tmp_path, db_url, global_engine, outcomes):
    outcomes["conferencia_fatura"] = 1
    status, results = _run("finance_daily", tmp_path, db_url, global_engine)
    assert status == "failed"
    assert results["data_warnings"] == 0
    assert results["job_failed"] == 1


# The card check needs the statements: without fact_card_statement it is skipped, and the warnings still run
# (df-acz4).
def test_finance_daily_card_check_is_skipped_without_the_statements(tmp_path, db_url, global_engine, outcomes):
    outcomes["fact_card_statement"] = 1
    status, results = _run("finance_daily", tmp_path, db_url, global_engine)
    assert status == "failed"
    assert results["conferencia_fatura"] == "skipped"
    assert results["job_failed"] == 1


# transform_extrato reads the statements once: what still fails it fails the same way on a retry, which reads
# the same files (df-z4fh.5, df-5exw.8).
@pytest.mark.parametrize("job_name", ["finance_daily", "refazer"])
def test_transform_extrato_runs_once(monkeypatch, tmp_path, job_name):
    job = load_job(WORKSPACE, job_name)
    task = next(t for t in job.tasks if t.name == "transform_extrato")
    calls = []
    monkeypatch.setattr(engine, "run_task", lambda *a, **k: calls.append(a[0].name) or 1)
    assert run_task_with_retry(task, job, tmp_path, "sqlite://", "run-1") == 1
    assert calls == ["transform_extrato"]


# A suspicious finding fails data_warnings but not the run: the data was written, and
# alert_warnings, which runs with an edge accepting that failure, delivered the notice (df-hsey).
def test_finance_daily_warning_does_not_fail_the_run(tmp_path, db_url, global_engine, outcomes):
    outcomes["data_warnings"] = 1
    status, results = _run("finance_daily", tmp_path, db_url, global_engine)
    assert status == "success"
    assert results["alert_warnings"] == 0
    assert results["job_failed"] == "skipped"


# A notice that could not be written is not a delivered one: the run fails (df-hsey).
@pytest.mark.parametrize("warnings_rc", [0, 1])
def test_finance_daily_fails_when_the_notice_cannot_be_written(tmp_path, db_url, global_engine,
                                                               outcomes, warnings_rc):
    outcomes["data_warnings"] = warnings_rc
    outcomes["alert_warnings"] = 1
    status, _ = _run("finance_daily", tmp_path, db_url, global_engine)
    assert status == "failed"


# alert_warnings writes the same lines every time, so a write that failed is tried again: on
# Windows the move onto the file fails while a reader holds it open (df-hsey).
def test_alert_warnings_is_tried_again(monkeypatch, tmp_path):
    job = load_job(WORKSPACE, "finance_daily")
    task = next(t for t in job.tasks if t.name == "alert_warnings")
    calls, waits = [], []
    monkeypatch.setattr(engine, "run_task", lambda *a, **k: calls.append(a[0].name) or 1)
    monkeypatch.setattr(engine.time, "sleep", waits.append)
    assert run_task_with_retry(task, job, tmp_path, "sqlite://", "run-1") == 1
    assert calls == ["alert_warnings"] * 3
    assert waits == [10] * 2


# alert_failure, the file channel of the failed run (df-ahua.3.2), runs at the end of every run:
# after a data warning (the run is still `success`), after a failure (the run is still `failed`,
# by job_failed) and after a clean run, where it clears the notice.
def test_finance_daily_leaves_or_clears_the_run_notice_on_every_run(tmp_path, db_url, global_engine, outcomes):
    status, results = _run("finance_daily", tmp_path, db_url, global_engine)
    assert (status, results["alert_failure"]) == ("success", 0)


def test_finance_daily_a_warning_is_not_a_failed_run_for_the_run_notice(tmp_path, db_url, global_engine, outcomes):
    outcomes["data_warnings"] = 1
    status, results = _run("finance_daily", tmp_path, db_url, global_engine)
    assert status == "success"
    assert (results["alert_warnings"], results["job_failed"], results["alert_failure"]) == (0, "skipped", 0)


@pytest.mark.parametrize("failing", ["fetch", "transform", "conferencia_saldo", "lancamentos_suspeitos",
                                     "transform_extrato", "extrato", "veredito_suspeitos", "conferencia_fatura", "calendar", "conferir_publicadas"])
def test_finance_daily_failure_leaves_the_run_notice_and_still_fails(tmp_path, db_url, global_engine,
                                                                    outcomes, failing):
    outcomes[failing] = 1
    status, results = _run("finance_daily", tmp_path, db_url, global_engine)
    assert status == "failed"
    assert (results["job_failed"], results["alert_failure"]) == (1, 0)


# A run notice that could not be written fails a run that was going well.
def test_finance_daily_fails_when_the_run_notice_cannot_be_written(tmp_path, db_url, global_engine, outcomes):
    outcomes["alert_failure"] = 1
    status, _ = _run("finance_daily", tmp_path, db_url, global_engine)
    assert status == "failed"


# The two notice tasks write the same file and the engine runs a level at once: alert_failure
# comes a level after alert_warnings, in both jobs.
@pytest.mark.parametrize("job_name", ["finance_daily", "finance_demo"])
def test_the_two_notice_tasks_never_share_a_level(job_name):
    levels = topological_levels([t for t in load_job(WORKSPACE, job_name).tasks if t.active])
    nivel = {t.name: i for i, level in enumerate(levels) for t in level}
    assert nivel["alert_warnings"] < nivel["alert_failure"]
    assert nivel["job_failed"] < nivel["alert_failure"]


def test_alert_failure_is_tried_again(monkeypatch, tmp_path):
    job = load_job(WORKSPACE, "finance_daily")
    task = next(t for t in job.tasks if t.name == "alert_failure")
    calls, waits = [], []
    monkeypatch.setattr(engine, "run_task", lambda *a, **k: calls.append(a[0].name) or 1)
    monkeypatch.setattr(engine.time, "sleep", waits.append)
    assert run_task_with_retry(task, job, tmp_path, "sqlite://", "run-1") == 1
    assert calls == ["alert_failure"] * 3
    assert waits == [10] * 2


# The whole path with the real engine and the real script (df-ahua.3.2): a small job wired like
# finance_daily (a task, the trip-wire, alert_failure) in a scratch workspace. The engine tells the
# script which tasks failed, the script writes the notice, and the next good run clears it.
def _mini_workspace(tmp_path, rc):
    ws = tmp_path / "ws"
    for pasta in ("functions", "validation"):
        (ws / "scripts" / pasta).mkdir(parents=True, exist_ok=True)
    (ws / "connections").mkdir(exist_ok=True)
    (ws / "connections" / "connections.yaml").write_bytes(b"connections:\n  avisos:\n    type: jsonl_dir\n    path: data/avisos/\n")
    for script in ("functions/functions.py", "validation/alert_failure.py"):
        (ws / "scripts" / script).write_bytes((WORKSPACE / "scripts" / script).read_bytes())
    (ws / "scripts" / "passo.py").write_bytes(f"raise SystemExit({rc})\n".encode())
    job = Job(name="mini", retry=NO_RETRY, tasks=[
        Task(name="passo", script="passo.py", retry=NO_RETRY),
        Task(name="job_failed", type="error", depends_on=[{"task": "passo", "when": "failed"}], retry=NO_RETRY),
        Task(name="alert_failure", script="validation/alert_failure.py", retry=NO_RETRY,
             depends_on=[{"task": "job_failed", "when": ["failed", "skipped"]}])])
    return ws, job


def _run_mini(tmp_path, db_url, global_engine, run_id, rc):
    ws, job = _mini_workspace(tmp_path, rc)
    with Session(global_engine) as s:
        s.add(JobRunORM(id=run_id, workspace="ws", job=job.name, status="pending"))
        s.commit()
    run_job(job, ws, db_url, run_id)
    with Session(global_engine) as s:
        status = s.get(JobRunORM, run_id).status
    linhas = (ws / "data" / "avisos" / "pendentes.jsonl").read_text(encoding="utf-8").splitlines()
    return status, [json.loads(linha) for linha in linhas]


def test_a_failed_run_leaves_one_notice_and_the_next_good_run_clears_it(tmp_path, db_url, global_engine):
    status, avisos = _run_mini(tmp_path, db_url, global_engine, "run-falhou", rc=1)
    assert status == "failed"
    (aviso,) = avisos
    assert aviso == {"kind": "run", "key": "failed", "tasks": "passo", "date": aviso["date"]}
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", aviso["date"])

    boa = tmp_path / "ws" / "data" / "avisos" / "ultima_rodada_boa.json"
    assert not boa.exists()   # the failed run is not a good one (df-8x0m.23.69)

    status, avisos = _run_mini(tmp_path, db_url, global_engine, "run-boa", rc=0)
    assert (status, avisos) == ("success", [])
    assert set(json.loads(boa.read_text(encoding="utf-8"))) == {"finished_at"}


# data_warnings answers from the findings this run recorded: a retry repeats the same answer
# (df-ahua.3.4), so it runs once. The job-level retry does not reach tasks (DataForge df-a16k), so
# the task carries its own.
def test_data_warnings_runs_once(monkeypatch, tmp_path):
    job = load_job(WORKSPACE, "finance_daily")
    task = next(t for t in job.tasks if t.name == "data_warnings")
    calls = []
    monkeypatch.setattr(engine, "run_task", lambda *a, **k: calls.append(a[0].name) or 1)
    assert run_task_with_retry(task, job, tmp_path, "sqlite://", "run-1") == 1
    assert calls == ["data_warnings"]


# rede waits for the network: at the 06:00 trigger the machine may still be without DNS, and the engine
# default (3 attempts 30 s apart) is spent in about a minute (DataForge df-muzy). Its own retry waits up to
# 30 min; the job-level one does not reach it (DataForge df-a16k). fetch, after it, gives up in about a
# minute, so a coleta asked for from the screen does not hold the workspace for half an hour (df-7p0bm.2).
@pytest.mark.parametrize(("name", "attempts", "delay"), [("rede", 7, 300), ("fetch", 3, 30)])
def test_rede_waits_up_to_thirty_minutes_for_the_network_and_fetch_about_a_minute(monkeypatch, tmp_path,
                                                                                  name, attempts, delay):
    job = load_job(WORKSPACE, "finance_daily")
    task = next(t for t in job.tasks if t.name == name)
    calls, waits = [], []
    monkeypatch.setattr(engine, "run_task", lambda *a, **k: calls.append(a[0].name) or 1)
    monkeypatch.setattr(engine.time, "sleep", waits.append)
    assert run_task_with_retry(task, job, tmp_path, "sqlite://", "run-1") == 1
    assert calls == [name] * attempts
    assert waits == [delay] * (attempts - 1)


def test_no_task_sends_a_message_out_of_the_house():
    """The notices go to the file the finance screen shows (docs/architecture-v2/operations.md)."""
    for job_name in ("finance_daily", "finance_demo"):
        assert [t.name for t in load_job(WORKSPACE, job_name).tasks if t.type == "message"] == []


# The apply's job (df-5exw.13) is finance_daily without the fetches and the run notice: a task that fails
# still fails the run through job_failed, and a data warning, delivered by alert_warnings, does not.
@pytest.mark.parametrize("case", [(None, "success"), ("transform_accounts", "failed"), ("dim_accounts", "failed"),
                                  ("transform", "failed"), ("classify", "failed"), ("report", "failed"),
                                  ("transform_extrato", "failed"), ("extrato", "failed"),
                                  ("conferencia_saldo", "failed"), ("conferir_publicadas", "failed"),
                                  ("data_warnings", "success")])
def test_refazer_fails_when_a_task_fails(tmp_path, db_url, global_engine, outcomes, case):
    failing, expected = case
    if failing:
        outcomes[failing] = 1
    status, results = _run("refazer", tmp_path, db_url, global_engine)
    assert status == expected
    assert results["job_failed"] == ("skipped" if expected == "success" else 1)
    assert results["alert_warnings"] == (0 if results["data_warnings"] != "skipped" else "skipped")


def test_report_scripts_tests_seed_every_table_the_report_tasks_read():
    """test_report_scripts.py copies the real curated into a temp folder and only runs where that data
    exists, so CI never sees it break. A table the report tasks start reading has to be in its list
    (df-8rbr: dim_investment was not, and four tests failed only on the real data)."""
    scripts = [(WORKSPACE / "scripts" / "report" / f"{name}.py").read_text(encoding="utf-8")
               for name in ("classify", "report_curated")]
    read = {t for s in scripts for t in re.findall(r'read_delta_table\(args\.source, "(\w+)"\)', s)}
    written = {t for s in scripts for t in re.findall(r'write_delta_overwrite\(args\.target, "(\w+)"', s)}
    assert read - written == set(ENTRADAS)


def test_no_job_carries_a_schedule_because_the_triggers_run_them():
    """df-620e: prod's triggers (its own files, not in git) run the jobs. A `schedule:` here is a
    second task waiting for a `schedule-sync`: two fetches the same day."""
    jobs = load_jobs(WORKSPACE)
    assert jobs
    assert {j.name: j.schedule for j in jobs if j.schedule is not None} == {}


def _published_tables_written(script):
    """The published tables a task's script writes: each `write_delta_overwrite(args.target, "<table>"`, and
    the tables report_curated.py writes from its dict of outputs."""
    text = (WORKSPACE / "scripts" / script).read_text(encoding="utf-8")
    written = set(re.findall(r'write_delta_overwrite\(args\.target, "(\w+)"', text))
    written |= set(re.findall(r'^\s+"(\w+)": ', text, re.MULTILINE)) if script == "report/report_curated.py" else set()
    return written & set(PUBLICADAS)


def _upstream(name, tasks):
    seen, todo = set(), [name]
    while todo:
        for edge in tasks[todo.pop()].depends_on:
            if edge.task not in seen:
                seen.add(edge.task)
                todo.append(edge.task)
    return seen


@pytest.mark.parametrize("job", sorted(j.name for j in load_jobs(WORKSPACE)))
def test_each_job_that_writes_a_published_table_checks_exactly_those_after_the_last_writer(job):
    """df-8x0m.23.45.2: the check comes after every writer of a published table, and covers just the tables
    the job rebuilds, so a difference another job will fix never fails this one (extrato writes none)."""
    tasks = {t.name: t for t in load_job(WORKSPACE, job).tasks}
    writers = {n: _published_tables_written(t.script) for n, t in tasks.items() if t.script}
    written = set().union(*writers.values())
    if not written:
        assert "conferir_publicadas" not in tasks
        return
    check = tasks["conferir_publicadas"]
    checked = set(check.params.get("tabelas", ",".join(PUBLICADAS)).split(","))
    assert checked == written
    assert {n for n, w in writers.items() if w} <= _upstream("conferir_publicadas", tasks)
    # A file Windows holds locked for an instant must not fail an apply (df-8x0m.23.45.5).
    assert (check.retry.attempts, check.retry.delay_seconds) == (3, 10)


def test_the_published_table_writers_are_found():
    # the regexes above would otherwise find nothing and let every job pass
    assert _published_tables_written("report/report_curated.py") >= {"report_saude", "report_investimentos_holdings"}
    assert _published_tables_written("report/classify.py") == {"fact_transaction_classified", "edicao_aplicada"}


# The backup job (df-fghwr): a failed zip fails the run, and registrar runs at the end of every run.
@pytest.mark.parametrize("rc", [0, 1])
def test_backup_job_fails_only_when_the_zip_fails_and_always_records(tmp_path, db_url, global_engine, outcomes, rc):
    outcomes["backup"] = rc
    status, results = _run("backup", tmp_path, db_url, global_engine)
    assert status == ("failed" if rc else "success")
    assert results["registrar"] == 0


# The whole path with the real engine, the real job.yaml and the real registrar: the backup task's script
# is a stand-in that makes a zip of a given size or fails. A failure keeps the last success and is
# recorded until the next good run clears it.
def _run_backup(tmp_path, db_url, global_engine, run_id, tamanho):
    ws = tmp_path / "ws"
    (ws / "connections").mkdir(parents=True, exist_ok=True)
    (ws / "connections" / "connections.yaml").write_bytes(b"connections:\n  avisos:\n    type: jsonl_dir\n    path: data/avisos/\n")
    for script in ("functions/functions.py", "backup/registrar_backup.py"):
        (ws / "scripts" / script).parent.mkdir(parents=True, exist_ok=True)
        (ws / "scripts" / script).write_bytes((WORKSPACE / "scripts" / script).read_bytes())
    falso = ("import sys\nfrom pathlib import Path\n"
             f"tamanho = {tamanho}\n"
             "if tamanho is None:\n    raise SystemExit(1)\n"
             "destino = Path(__file__).parents[2] / sys.argv[sys.argv.index('--destino') + 1]\n"
             "destino.mkdir(exist_ok=True)\n"
             f"(destino / 'getfinance-2026-12-0{run_id[-1]}T130000-000000Z.zip').write_bytes(bytes(tamanho))\n")
    (ws / "scripts" / "backup" / "backup_dados.py").write_text(falso, encoding="utf-8")
    job = load_job(WORKSPACE, "backup")
    for t in job.tasks:
        t.retry = NO_RETRY
        if "destino" in t.params:
            t.params = {**t.params, "destino": "zips"}   # the real one is outside the workspace
    with Session(global_engine) as s:
        s.add(JobRunORM(id=run_id, workspace="ws", job="backup", status="pending"))
        s.commit()
    run_job(job, ws, db_url, run_id)
    with Session(global_engine) as s:
        status = s.get(JobRunORM, run_id).status
    return status, json.loads((ws / "data" / "avisos" / "backup.json").read_text(encoding="utf-8"))


def test_a_failed_backup_stays_recorded_until_the_next_good_one(tmp_path, db_url, global_engine):
    status, gravado = _run_backup(tmp_path, db_url, global_engine, "run-1", tamanho=10)
    assert status == "success"
    assert gravado["falha"] is None
    assert gravado["ultimo_sucesso"]["bytes"] == 10
    sucesso = gravado["ultimo_sucesso"]

    status, gravado = _run_backup(tmp_path, db_url, global_engine, "run-2", tamanho=None)
    assert status == "failed"
    assert gravado["ultimo_sucesso"] == sucesso
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00", gravado["falha"]["em"])

    status, gravado = _run_backup(tmp_path, db_url, global_engine, "run-3", tamanho=30)
    assert (status, gravado["falha"], gravado["ultimo_sucesso"]["bytes"]) == ("success", None, 30)
