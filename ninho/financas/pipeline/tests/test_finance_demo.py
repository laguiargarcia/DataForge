"""The demo job (finance_demo, DataForge df-bsb2.2.1): the finance_daily pipeline on synthetic data,
with no .env and no Pluggy call, so a fresh public clone runs it end to end.

What is pinned: the demo is finance_daily with only the fetch swapped (so the two never drift
apart); the demo and the real data never mix: the synthetic fetch refuses (exit 1) a raw layer it did
not write, no demo task runs before that fetch passed, and the real landing refuses a raw layer the
demo wrote (the prod checkout holds real raw data that cannot be rebuilt); the synthetic holdings
map is found from any working directory; and the whole demo job runs to the end on a fresh copy, so a
new task that cannot read the synthetic data fails here (df-bsb2.2.9: the balance check needed the
accounts' updatedAt, which the generator did not write), with the published tables as declared:
its task conferir_publicadas fails the run otherwise (df-8x0m.23.45.2).
"""
import os
import shutil
import subprocess
import sys
from unittest.mock import patch

import polars as pl
import pytest

from dataforge.parser import load_job
from tests import _delta_util

WORKSPACE = _delta_util.ROOT
SYNTHETIC_FETCH = "synthetic/generate_synthetic_data.py"
# The demo's own tasks: the one-time seed of the editable tables, which prod already has filled.
DEMO_ONLY = {"seed_edicao"}
# The demo's own edges: calendar waits for the synthetic fetch, so a refused fetch writes nothing.
DEMO_EDGES = {"calendar": {"fetch"}}
# The daily's own tasks: rede waits for the network the synthetic fetch does not need (df-7p0bm.2).
DAILY_ONLY = {"rede"}


def _tasks(job_name):
    return {t.name: t for t in load_job(WORKSPACE, job_name).tasks}


def _comparable(task, drop_edges=()):
    """The task as finance_daily and finance_demo must share it."""
    d = task.model_dump(exclude={"depends_on"})
    d["depends_on"] = sorted((e.task, str(e.when)) for e in task.depends_on if e.task not in drop_edges)
    return d


def test_demo_needs_no_credentials():
    job = load_job(WORKSPACE, "finance_demo")
    assert job.env_file is None
    tasks = {t.name: t for t in job.tasks}
    assert tasks["fetch"].script == SYNTHETIC_FETCH
    assert all(t.script != "landing/landing2raw.py" for t in job.tasks)


def test_demo_runs_the_same_pipeline_as_finance_daily():
    daily, demo = _tasks("finance_daily"), _tasks("finance_demo")
    assert set(demo) == (set(daily) - DAILY_ONLY) | DEMO_ONLY
    for name, task in daily.items():
        if name == "fetch" or name in DAILY_ONLY:
            continue
        shared = _comparable(demo[name], drop_edges=DEMO_ONLY | DEMO_EDGES.get(name, set()))
        expected = _comparable(task)
        if name == "job_failed":   # the message names its job: the engine does not fill {job} in
            assert shared["params"].pop("message").startswith("finance_demo:")
            expected["params"].pop("message")
        assert shared == expected, name


def test_demo_seeds_the_editable_tables_after_fetch_and_before_classify():
    demo = _tasks("finance_demo")
    seed = demo["seed_edicao"]
    assert [e.task for e in seed.depends_on] == ["fetch"]
    for param in ("dicionario", "mapeamento", "donos"):
        assert (WORKSPACE / seed.params[param]).is_file()
    assert "seed_edicao" in {e.task for e in demo["classify"].depends_on}
    # the owners it marks are the ones dim_account stamps (df-8x0m.23.6.8.4)
    assert "seed_edicao" in {e.task for e in demo["dim_accounts"].depends_on}


def _runs_only_after_fetch_succeeded(name, tasks):
    """True when `name` cannot start unless fetch succeeded: every way in goes through an edge that
    needs its task to have run (`succeeded`, `failed` or `completed`, never `skipped`) and that task
    itself waits for fetch. A task that ran at all, ran after fetch passed."""
    if name == "fetch":
        return True
    task = tasks[name]
    gated = ["skipped" not in e.when and _runs_only_after_fetch_succeeded(e.task, tasks)
             for e in task.depends_on]
    return bool(gated) and (all(gated) if task.match == "any" else any(gated))


# The one script that runs after a refused fetch: it says the run failed, in the notices file, and
# touches neither the lake nor the edits (df-ahua.3.2).
RUNS_ON_A_FAILED_RUN = {"alert_failure"}


def test_no_demo_script_runs_before_the_synthetic_fetch_passes():
    tasks = _tasks("finance_demo")
    scripts = [name for name, t in tasks.items() if t.script and name != "fetch"]
    assert scripts
    assert {n for n in scripts if not _runs_only_after_fetch_succeeded(n, tasks)} == RUNS_ON_A_FAILED_RUN


def test_the_synthetic_fetch_is_not_retried():
    # Its refusal is deterministic: a retry only repeats it, 30 s later.
    assert _tasks("finance_demo")["fetch"].retry.attempts == 1


def _raw_files(raw):
    return sorted(p.relative_to(raw) for p in raw.rglob("*") if p.is_file())


def _raw_contents(raw):
    return {p.relative_to(raw): p.read_bytes() for p in raw.rglob("*") if p.is_file()}


def _generate(tmp_path):
    _delta_util.run_script("synthetic", "generate_synthetic_data", ["--target", "raw"], tmp_path)


@pytest.fixture
def exit_codes(monkeypatch):
    """The codes the script under test passed to sys.exit (run_script swallows the SystemExit)."""
    codes = []

    def _exit(code=0):
        codes.append(code)
        raise SystemExit(code)

    monkeypatch.setattr(sys, "exit", _exit)
    return codes


def test_synthetic_fetch_writes_every_entity_on_an_empty_raw(tmp_path):
    _generate(tmp_path)
    raw = tmp_path / "raw"
    for entity, fetches in (("accounts", 1), ("transactions", 3), ("bills", 1), ("investments", 1)):
        parts = list((raw / entity).glob("ingestion_date=*/data.parquet"))
        assert len(parts) == fetches, entity   # two earlier fetches carry the histories of df-5exw
        assert all(pl.read_parquet(p).height > 0 for p in parts), entity


def test_synthetic_fetch_runs_again_over_its_own_data(tmp_path):
    _generate(tmp_path)
    before = _raw_files(tmp_path / "raw")
    _generate(tmp_path)
    assert _raw_files(tmp_path / "raw") == before


def test_synthetic_fetch_refuses_a_raw_layer_it_did_not_write(tmp_path, capsys, exit_codes):
    real = tmp_path / "raw" / "accounts" / "ingestion_date=2026-01-02" / "data.parquet"
    real.parent.mkdir(parents=True)
    real.write_bytes(b"not synthetic")
    _generate(tmp_path)
    assert exit_codes == [1]
    assert _raw_files(tmp_path / "raw") == [real.relative_to(tmp_path / "raw")]
    assert real.read_bytes() == b"not synthetic"
    assert "refusing" in capsys.readouterr().out


def test_real_landing_refuses_a_raw_layer_the_demo_wrote(tmp_path, capsys, exit_codes):
    _generate(tmp_path)
    before = _raw_contents(tmp_path / "raw")
    with patch("requests.post") as post, patch("requests.get") as get:
        _delta_util.run_script("landing", "landing2raw", ["--target", "raw"], tmp_path,
                               overrides={"ITEMS_ID": ["item-fake-0001"]})
    assert exit_codes == [1]
    assert not post.called
    assert not get.called
    assert _raw_contents(tmp_path / "raw") == before
    assert "refusing" in capsys.readouterr().out


# Without digits the account_uuid ends in '-', a suspicious finding that fails the demo run's
# data_warnings (functions.py, "account_uuid has no account digits").
def test_every_synthetic_account_has_account_digits(tmp_path):
    _generate(tmp_path)
    accounts = pl.read_parquet(next((tmp_path / "raw" / "accounts").glob("*/data.parquet")))
    assert accounts.height == 2
    assert all(n and any(c.isdigit() for c in n) for n in accounts["number"].to_list())


# No alias is seeded: dim_investment shows each synthetic holding under its own name, so the names
# must tell them apart on the screen.
def test_every_synthetic_holding_has_a_name_of_its_own(tmp_path):
    _generate(tmp_path)
    inv = pl.read_parquet(next((tmp_path / "raw" / "investments").glob("*/data.parquet")))
    names = inv["name"].to_list()
    assert len(names) == 3
    assert all(n and n.strip() for n in names)
    assert len(set(names)) == len(names)


def _copy_of_the_workspace(tmp_path):
    """A copy of the workspace under a scratch DATAFORGE_HOME, so nothing is written into this checkout."""
    home = tmp_path / "home"
    shutil.copytree(WORKSPACE, home / "workspaces" / "GetFinance",
                    ignore=shutil.ignore_patterns("data", "tests", "apps", ".pytest_cache", "__pycache__"))
    return home


def _run_the_demo(tmp_path, home):
    env = {k: v for k, v in os.environ.items() if k not in ("GETFINANCE_DATA", "MERCHANT_NORM_CONFIG")}
    env["DATAFORGE_HOME"] = str(home)
    result = subprocess.run([sys.executable, "-m", "dataforge", "run", "GetFinance", "finance_demo"],
                            cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8",
                            timeout=600, check=False)
    assert result.returncode == 0, result.stdout[-4000:] + result.stderr[-2000:]


# Every published table per transaction or per account carries the owner of its account (df-8x0m.23.6.8.4).
TABLES_WITH_AN_OWNER = ("dim_account", "fact_transaction", "fact_transaction_classified", "conferencia_saldo",
                        "lancamentos_suspeitos", "extrato", "extrato_saldos", "extrato_arquivos")


def _owners_by_table(workspace):
    """table -> the (account_uuid, pessoa) of each of its rows."""
    curated = workspace / "data" / "curated"
    return {t: pl.read_delta(str(curated / t)).select("account_uuid", "pessoa").rows() for t in TABLES_WITH_AN_OWNER}


def test_the_demo_job_runs_to_the_end_on_a_fresh_copy(tmp_path):
    # The public face of the workspace: `dataforge run GetFinance finance_demo` on a fresh clone.
    home = _copy_of_the_workspace(tmp_path)
    _run_the_demo(tmp_path, home)
    # The file channel ran for real (df-hsey): the synthetic data has no suspicious finding, so the
    # notices file is there with no data notice pending.
    pending = home / "workspaces" / "GetFinance" / "data" / "avisos" / "pendentes.jsonl"
    assert pending.read_text(encoding="utf-8") == ""
    # and the run, which ended well, recorded when (df-8x0m.23.69)
    assert "finished_at" in (pending.parent / "ultima_rodada_boa.json").read_text(encoding="utf-8")
    # every synthetic account is the placeholder owner's, as the seeded dictionary (config/edicao/donos.csv),
    # so is every row
    owners = _owners_by_table(home / "workspaces" / "GetFinance")
    assert all(pessoa == "provisorio" for rows in owners.values() for _, pessoa in rows)
    # the synthetic data has rows only in these (one balance snapshot: no interval to check, no PDF)
    assert all(owners[t] for t in ("dim_account", "fact_transaction", "fact_transaction_classified"))


def test_an_account_nobody_owns_keeps_every_row_with_no_owner(tmp_path):
    """The demo with the card left unmarked: its rows come out with pessoa null, the checking account's
    with its owner, and no table loses a row of the card (df-8x0m.23.6.8.4)."""
    home = _copy_of_the_workspace(tmp_path)
    workspace = home / "workspaces" / "GetFinance"
    (workspace / "config" / "edicao" / "donos.csv").write_text(
        "account_uuid,pessoa\nbanco-do-brasil-checking-3452,pessoa-ana\n", encoding="utf-8")
    _run_the_demo(tmp_path, home)

    owners = _owners_by_table(workspace)
    for table, rows in owners.items():
        assert all(pessoa == ("pessoa-ana" if conta == "banco-do-brasil-checking-3452" else None)
                   for conta, pessoa in rows), table
    curated = workspace / "data" / "curated"
    card = pl.col("account_uuid") == "banco-do-brasil-credit-0000"
    assert dict(owners["dim_account"]) == {"banco-do-brasil-checking-3452": "pessoa-ana",
                                           "banco-do-brasil-credit-0000": None}
    # every cleansed transaction of the card is in the fact, and every live one in the classified list
    cleansed = pl.read_delta(str(workspace / "data" / "cleansed" / "transactions"))
    fact = pl.read_delta(str(curated / "fact_transaction"))
    assert fact.filter(card).height == cleansed.filter(pl.col("account_type") == "CREDIT").height > 0
    classified = pl.read_delta(str(curated / "fact_transaction_classified"))
    assert classified.filter(card).height == fact.filter(card & ~pl.col("netting_applied")).height > 0
