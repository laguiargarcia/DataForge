"""The task at the end of each job that writes a published table (df-8x0m.23.45.2): it fails naming
table and column when the lake differs from the declared schema (scripts/report/publicadas.py), and
the run ends `failed` with the failed run's notice written. How the task is wired in each job:
test_job_wiring.py."""
import json
import shutil
import sys

import polars as pl
import pytest
from sqlalchemy.orm import Session

from dataforge.db import JobRunORM
from dataforge.engine import run_job
from dataforge.models import Job, RetryConfig, Task
from tests import _delta_util

sys.path.insert(0, str(_delta_util.SCRIPTS / "report"))
from publicadas import PUBLICADAS

NO_RETRY = RetryConfig(attempts=1, delay_seconds=0)


def _lago_conforme(curated):
    for tabela, esquema in PUBLICADAS.items():
        pl.DataFrame(schema=esquema).write_delta(str(curated / tabela))


def _reescreve(curated, tabela, quadro):
    shutil.rmtree(curated / tabela)
    quadro.write_delta(str(curated / tabela))


@pytest.fixture
def lago(tmp_path):
    _lago_conforme(tmp_path / "curated")
    return tmp_path / "curated"


def _roda(tmp_path, *argv):
    ns = _delta_util.run_script("validation", "conferir_publicadas", ["--target", "curated", *argv], tmp_path)
    fim = ns.get("_system_exit")
    return 0 if fim is None else fim.code


def test_o_lago_como_declarado_passa(lago, tmp_path, capsys):
    assert _roda(tmp_path) == 0
    assert f"as {len(PUBLICADAS)} tabelas publicadas conferem" in capsys.readouterr().out


def test_uma_coluna_a_mais_falha_nomeando_tabela_e_coluna(lago, tmp_path, capsys):
    vazia = pl.DataFrame(schema=PUBLICADAS["report_cartao"])
    _reescreve(lago, "report_cartao", vazia.with_columns(pl.lit(None, dtype=pl.String).alias("coluna_nova")))
    assert _roda(tmp_path) == 1
    saida = capsys.readouterr().out
    assert "report_cartao.coluna_nova: no lago como String, fora da declaração" in saida
    assert "1 diferença(s)" in saida


def test_uma_coluna_a_menos_falha_nomeando_tabela_e_coluna(lago, tmp_path, capsys):
    _reescreve(lago, "dim_account", pl.DataFrame(schema=PUBLICADAS["dim_account"]).drop("pessoa"))
    assert _roda(tmp_path) == 1
    assert "dim_account.pessoa: declarada como String, falta no lago" in capsys.readouterr().out


def test_um_delta_log_vazio_falha_com_uma_linha_e_nomeia_as_outras_diferencas(lago, tmp_path, capsys):
    shutil.rmtree(lago / "edicao_aplicada")
    (lago / "edicao_aplicada" / "_delta_log").mkdir(parents=True)
    _reescreve(lago, "report_saude", pl.DataFrame(schema=PUBLICADAS["report_saude"]).drop("sobra"))
    assert _roda(tmp_path) == 1
    saida = capsys.readouterr().out
    assert "edicao_aplicada: a tabela publicada não se lê em" in saida
    assert "report_saude.sobra: declarada como Float64, falta no lago" in saida
    assert "Traceback" not in saida


# The job confers only what it rebuilds: a difference in a table another job writes is that job's.
def test_tabelas_limita_a_conferencia_as_que_o_job_escreve(lago, tmp_path, capsys):
    _reescreve(lago, "fact_transaction", pl.DataFrame(schema=PUBLICADAS["fact_transaction"]).drop("pessoa"))
    assert _roda(tmp_path, "--tabelas", "dim_account,report_saude") == 0
    assert "as 2 tabelas publicadas conferem" in capsys.readouterr().out
    assert _roda(tmp_path, "--tabelas", "dim_account,fact_transaction") == 1


# reclassificar does not confer fact_transaction: unreadable, it must not fail the apply (df-8x0m.23.45.5).
def test_uma_tabela_ilegivel_fora_de_tabelas_nao_derruba_a_conferencia(lago, tmp_path, capsys):
    shutil.rmtree(lago / "fact_transaction")
    (lago / "fact_transaction" / "_delta_log").mkdir(parents=True)
    assert _roda(tmp_path, "--tabelas", "dim_account,report_saude") == 0
    assert "fact_transaction" not in capsys.readouterr().out
    assert _roda(tmp_path) == 1
    assert "fact_transaction: a tabela publicada não se lê" in capsys.readouterr().out


def test_uma_tabela_fora_da_lista_em_tabelas_e_recusada(lago, tmp_path):
    # A misspelt name would otherwise confer nothing and pass.
    fim = _roda(tmp_path, "--tabelas", "dim_account,dim_acount")
    assert fim == "conferir_publicadas: fora da lista de publicadas: dim_acount"


# The whole path with the real engine and the real script: a job ending like finance_daily (the last
# writer, the check, the trip-wire and the failed run's notice) in a scratch workspace.
def _workspace(tmp_path):
    ws = tmp_path / "ws"
    for pasta in ("functions", "validation", "report"):
        (ws / "scripts" / pasta).mkdir(parents=True, exist_ok=True)
    (ws / "connections").mkdir()
    (ws / "connections" / "connections.yaml").write_bytes(
        b"connections:\n  curated:\n    type: delta_dir\n    path: data/curated/\n"
        b"  avisos:\n    type: jsonl_dir\n    path: data/avisos/\n")
    for script in ("functions/functions.py", "validation/conferir_publicadas.py", "validation/alert_failure.py",
                   "report/publicadas.py"):
        (ws / "scripts" / script).write_bytes((_delta_util.SCRIPTS / script).read_bytes())
    (ws / "scripts" / "escreve.py").write_bytes(b"")
    _lago_conforme(ws / "data" / "curated")
    return ws


def _roda_o_job(tmp_path, db_url, global_engine):
    ws = _workspace(tmp_path)
    vazia = pl.DataFrame(schema=PUBLICADAS["lancamentos_suspeitos"])
    _reescreve(ws / "data" / "curated", "lancamentos_suspeitos", vazia.drop("motivo"))
    job = Job(name="mini", retry=NO_RETRY, tasks=[
        Task(name="escreve", script="escreve.py", retry=NO_RETRY),
        Task(name="conferir_publicadas", script="validation/conferir_publicadas.py", params={"target": "curated"},
             depends_on=["escreve"], retry=NO_RETRY),
        Task(name="job_failed", type="error", retry=NO_RETRY,
             depends_on=[{"task": "conferir_publicadas", "when": ["failed", "skipped"]}]),
        Task(name="alert_failure", script="validation/alert_failure.py", retry=NO_RETRY,
             depends_on=[{"task": "job_failed", "when": ["failed", "skipped"]}])])
    with Session(global_engine) as s:
        s.add(JobRunORM(id="run-1", workspace="ws", job=job.name, status="pending"))
        s.commit()
    results = run_job(job, ws, db_url, "run-1")
    with Session(global_engine) as s:
        status = s.get(JobRunORM, "run-1").status
    return ws, status, results


def test_uma_coluna_a_menos_faz_a_rodada_sair_failed_com_o_aviso(tmp_path, db_url, global_engine):
    ws, status, results = _roda_o_job(tmp_path, db_url, global_engine)
    assert status == "failed"
    assert (results["conferir_publicadas"], results["job_failed"], results["alert_failure"]) == (1, 1, 0)
    (aviso,) = [json.loads(linha) for linha in
                (ws / "data" / "avisos" / "pendentes.jsonl").read_text(encoding="utf-8").splitlines()]
    assert (aviso["key"], aviso["tasks"]) == ("failed", "conferir_publicadas")
