import logging
from pathlib import Path
from unittest.mock import MagicMock, patch

from sqlalchemy.orm import Session

from dataforge.compat import db_url as make_db_url, resolve_workspace, workspace_state
from dataforge.db import ExecucaoORM, init_db
from dataforge.models import Job, RetryConfig, Task
from dataforge.tasks.message.handler import MessageHandler


def _write_env(ws: Path) -> str:
    (ws / ".env").write_text(
        "SMTP_HOST=smtp.example.com\nSMTP_PORT=465\n"
        "SMTP_USER=u\nSMTP_PASS=p\nSMTP_FROM=u@example.com\n"
    )
    return ".env"


@patch("dataforge.tasks.message.channels.email.smtplib.SMTP_SSL")
def test_message_handler_sends_and_writes_success_row(smtp_cls, tmp_path, dataforge_home):
    smtp_cls.return_value.__enter__.return_value = MagicMock()
    env_file = _write_env(tmp_path)

    url = make_db_url(tmp_path / "dataforge.db")
    init_db(url)
    init_db(make_db_url(dataforge_home / "dataforge.db"))

    task = Task(
        name="notify", type="message",
        params={
            "channels": ["email"],
            "recipients": {"email": "ops@example.com"},
            "subject": "Run {run_id}",
            "body": "Status: {status}",
        },
        retry=RetryConfig(attempts=1, delay_seconds=0),
    )
    job = Job(name="j", tasks=[task], env_file=env_file,
              retry=RetryConfig(attempts=1, delay_seconds=0))

    rc = MessageHandler().run(task, job, tmp_path, url, run_id="r1")
    assert rc == 0

    eng = init_db(url)
    with Session(eng) as s:
        row = s.query(ExecucaoORM).filter_by(task="notify").one()
        assert row.status == "success"


@patch("dataforge.tasks.message.channels.email.smtplib.SMTP_SSL")
def test_message_handler_strict_all_fails_on_channel_error(smtp_cls, tmp_path, dataforge_home):
    smtp_cls.side_effect = RuntimeError("SMTP refused")
    env_file = _write_env(tmp_path)

    url = make_db_url(tmp_path / "dataforge.db")
    init_db(url)
    init_db(make_db_url(dataforge_home / "dataforge.db"))

    task = Task(
        name="notify", type="message",
        params={
            "channels": ["email"],
            "recipients": {"email": "ops@example.com"},
            "subject": "x", "body": "y",
        },
        retry=RetryConfig(attempts=1, delay_seconds=0),
    )
    job = Job(name="j", tasks=[task], env_file=env_file,
              retry=RetryConfig(attempts=1, delay_seconds=0))
    rc = MessageHandler().run(task, job, tmp_path, url, run_id="r1")
    assert rc == 1

    eng = init_db(url)
    with Session(eng) as s:
        row = s.query(ExecucaoORM).filter_by(task="notify").one()
        assert row.status == "failed"
        assert "SMTP refused" in (row.output or "")


def test_message_handler_missing_recipient_raises_clear_error(tmp_path, dataforge_home):
    env_file = _write_env(tmp_path)
    url = make_db_url(tmp_path / "dataforge.db")
    init_db(url)
    init_db(make_db_url(dataforge_home / "dataforge.db"))
    task = Task(
        name="notify", type="message",
        params={"channels": ["email"], "recipients": {}, "subject": "x", "body": "y"},
        retry=RetryConfig(attempts=1, delay_seconds=0),
    )
    job = Job(name="j", tasks=[task], env_file=env_file,
              retry=RetryConfig(attempts=1, delay_seconds=0))
    rc = MessageHandler().run(task, job, tmp_path, url, run_id="r1")
    assert rc == 1
    eng = init_db(url)
    with Session(eng) as s:
        row = s.query(ExecucaoORM).filter_by(task="notify").one()
        assert "recipient" in (row.output or "").lower()


def test_a_missing_env_file_sends_with_no_credentials_and_the_output_says_so(tmp_path, dataforge_home):
    """df-5exw.13: a missing env_file loads nothing, as in python_handler, and the output starts with the line
    that says so, so a channel failing for want of a variable shows why."""
    url = make_db_url(tmp_path / "dataforge.db")
    init_db(url)
    init_db(make_db_url(dataforge_home / "dataforge.db"))
    task, job = _notify_job(".env")
    with patch("dataforge.tasks.message.handler.deliver_all", side_effect=RuntimeError("SMTP_HOST missing")) as deliver:
        rc = MessageHandler().run(task, job, tmp_path, url, run_id="r1")
    assert rc == 1
    assert deliver.call_args.kwargs["env"] == {}
    with Session(init_db(url)) as s:
        row = s.query(ExecucaoORM).filter_by(task="notify").one()
        assert row.output.splitlines() == [
            f"dataforge: env_file .env não existe em {workspace_state(tmp_path)}: nada carregado",
            "RuntimeError: SMTP_HOST missing"]


def _delete_execucao_rows(url: str) -> list[int]:
    with Session(init_db(url)) as s:
        ids = [r.id for r in s.query(ExecucaoORM)]
        s.query(ExecucaoORM).delete()
        s.commit()
    return ids


def _notify_job(env_file: str) -> tuple[Task, Job]:
    task = Task(
        name="notify", type="message",
        params={
            "channels": ["email"],
            "recipients": {"email": "ops@example.com"},
            "subject": "x", "body": "y",
        },
        retry=RetryConfig(attempts=1, delay_seconds=0),
    )
    job = Job(name="j", tasks=[task], env_file=env_file,
              retry=RetryConfig(attempts=1, delay_seconds=0))
    return task, job


def test_message_handler_returns_success_when_its_row_is_gone(
        tmp_path, dataforge_home, caplog):
    """df-ahua.9.4: the row deleted during a delivery that worked -> rc 0, logged."""
    env_file = _write_env(tmp_path)
    url = make_db_url(tmp_path / "dataforge.db")
    init_db(url)
    init_db(make_db_url(dataforge_home / "dataforge.db"))
    task, job = _notify_job(env_file)

    deleted: list[int] = []

    def deliver(*args, **kwargs):
        deleted.extend(_delete_execucao_rows(url))

    with patch("dataforge.tasks.message.handler.deliver_all", side_effect=deliver), \
            caplog.at_level(logging.ERROR, logger="dataforge.tasks.message.handler"):
        rc = MessageHandler().run(task, job, tmp_path, url, run_id="r1")

    assert rc == 0
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert errors[0].name == "dataforge.tasks.message.handler"
    assert errors[0].getMessage() == f"ExecucaoORM row {deleted[0]} not found during update"


def test_message_handler_returns_failure_when_its_row_is_gone(
        tmp_path, dataforge_home, caplog):
    """df-ahua.9.4: the row deleted during a delivery that raised -> rc 1, logged."""
    env_file = _write_env(tmp_path)
    url = make_db_url(tmp_path / "dataforge.db")
    init_db(url)
    init_db(make_db_url(dataforge_home / "dataforge.db"))
    task, job = _notify_job(env_file)

    deleted: list[int] = []

    def deliver(*args, **kwargs):
        deleted.extend(_delete_execucao_rows(url))
        raise RuntimeError("SMTP refused")

    with patch("dataforge.tasks.message.handler.deliver_all", side_effect=deliver), \
            caplog.at_level(logging.ERROR, logger="dataforge.tasks.message.handler"):
        rc = MessageHandler().run(task, job, tmp_path, url, run_id="r1")

    assert rc == 1
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert errors[0].name == "dataforge.tasks.message.handler"
    assert errors[0].getMessage() == f"ExecucaoORM row {deleted[0]} not found during update"


@patch("dataforge.tasks.message.channels.email.smtplib.SMTP_SSL")
def test_message_handler_reads_the_env_file_of_the_state_folder(smtp_cls, tmp_path, dataforge_home):
    """df-8x0m.23.14.13.3: with a {folder, state} entry the SMTP settings come from <state>/.env."""
    smtp_cls.return_value.__enter__.return_value = MagicMock()
    code, state = dataforge_home / "codigo", dataforge_home / "estado"
    code.mkdir()
    state.mkdir()
    (code / "workspace.yaml").write_text("name: fin\n")
    (dataforge_home / "workspaces.yaml").write_text("fin: {folder: codigo, state: estado}\n")
    env_file = _write_env(state)
    url = make_db_url(state / "dataforge.db")
    init_db(url)
    init_db(make_db_url(dataforge_home / "dataforge.db"))
    task, job = _notify_job(env_file)

    assert MessageHandler().run(task, job, resolve_workspace("fin"), url, run_id="r1") == 0
    smtp_cls.assert_called_once()
