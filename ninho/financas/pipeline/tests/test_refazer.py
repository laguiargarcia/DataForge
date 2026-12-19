"""The apply's job (refazer, df-5exw.13): finance_daily without the fetches, which the Aplicar of the app and
the upload of a statement ask for (ninho/financas/aplicar.py, JOB).

What is pinned: refazer is finance_daily without fetch (Pluggy), fetch_extratos (the mailbox) and alert_failure
(the run notice and the age of the data are the daily's), every other task with the same script, params, retry
and edges, so the two never drift apart; it reads the daily's .env and has no schedule. And, in the three jobs,
no task reads the edits before dim_accounts, which records the version classify may call applied.
How it ends when a task fails: test_job_wiring.py.
"""
import re

import pytest

from dataforge.dag import topological_levels
from dataforge.parser import load_job
from tests import _delta_util

from ninho.financas import aplicar

WORKSPACE = _delta_util.ROOT
# The daily's tasks the apply does not run.
SO_NO_DIARIO = {"fetch", "fetch_extratos", "alert_failure"}


def _tasks(job_name):
    return {t.name: t for t in load_job(WORKSPACE, job_name).tasks}


def _comparable(task):
    d = task.model_dump(exclude={"depends_on"})
    d["depends_on"] = sorted((e.task, str(e.when)) for e in task.depends_on if e.task not in SO_NO_DIARIO)
    return d


def test_o_aplicar_e_o_envio_de_extrato_pedem_o_refazer():
    assert aplicar.JOB == "refazer"


def test_o_refazer_e_o_diario_sem_as_coletas():
    diario, refazer = _tasks("finance_daily"), _tasks("refazer")
    assert set(refazer) == set(diario) - SO_NO_DIARIO
    for name, task in refazer.items():
        mesma, esperada = _comparable(task), _comparable(diario[name])
        if name == "job_failed":   # the message names its job: the engine does not fill {job} in
            assert mesma["params"].pop("message").startswith("refazer:")
            esperada["params"].pop("message")
        assert mesma == esperada, name


def test_o_refazer_le_o_env_do_diario_e_nao_tem_agenda():
    diario, refazer = load_job(WORKSPACE, "finance_daily"), load_job(WORKSPACE, "refazer")
    assert (refazer.env_file, refazer.retry, refazer.schedule) == (diario.env_file, diario.retry, None)


def _le_as_edicoes(task):
    if not task.script:
        return False
    texto = (WORKSPACE / "scripts" / task.script).read_text(encoding="utf-8")
    return re.search(r'_connection_root\("banco_app"\)', texto) is not None


@pytest.mark.parametrize("job_name", ["finance_daily", "finance_demo", "refazer"])
def test_nenhuma_task_le_as_edicoes_antes_do_dim_accounts(job_name):
    """dim_accounts records each person's version of the edits (curated.edicao_lida) and classify calls applied
    no more than it: a reader on an earlier level could miss an edit that version covers."""
    tasks = [t for t in load_job(WORKSPACE, job_name).tasks if t.active]
    nivel = {t.name: i for i, level in enumerate(topological_levels(tasks)) for t in level}
    leitores = {t.name for t in tasks if _le_as_edicoes(t)} - {"seed_edicao"}   # the demo's seed writes them
    assert "dim_accounts" in leitores
    assert {n for n in leitores if nivel[n] < nivel["dim_accounts"]} == set()
    assert {n for n in leitores if nivel[n] == nivel["dim_accounts"]} == {"dim_accounts"}
