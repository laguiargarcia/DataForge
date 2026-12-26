# tests/test_registrar_backup.py — scripts/backup/registrar_backup.py (df-fghwr): records how a backup run
# ended in backup.json under the avisos connection. Runs the real script in this process (so coverage counts
# it and the functions.py helpers) over a throwaway state folder; the run with the real engine is in
# test_job_wiring.py::test_a_failed_backup_stays_recorded_until_the_next_good_one.
import json

import pytest

from tests._delta_util import run_script


@pytest.fixture
def registrar(tmp_path, monkeypatch):
    def rodar(falhou=""):
        monkeypatch.setenv("DATAFORGE_FAILED_TASKS", falhou)
        ns = run_script("backup", "registrar_backup", ["--destino", "zips"], tmp_path,
                        overrides={"_state_root": lambda: tmp_path})
        gravado = tmp_path / "avisos" / "backup.json"
        return ns.get("_system_exit"), json.loads(gravado.read_text(encoding="utf-8")) if gravado.exists() else None
    return rodar


def _zip(tmp_path, nome, tamanho):
    (tmp_path / "zips").mkdir(exist_ok=True)
    (tmp_path / "zips" / nome).write_bytes(bytes(tamanho))


def test_a_good_run_records_the_newest_zip_and_a_failure_keeps_it(tmp_path, registrar):
    _zip(tmp_path, "getfinance-2026-12-06T130000-000000Z.zip", 5)
    _zip(tmp_path, "getfinance-2026-12-13T130000-000000Z.zip", 9)
    _zip(tmp_path, "getfinance-antes-da-mudanca.zip", 7)   # a renamed copy is not the run's zip (df-x6b87)
    fim, gravado = registrar()
    assert fim is None
    assert (gravado["ultimo_sucesso"]["bytes"], gravado["falha"]) == (9, None)

    fim, depois = registrar(falhou="backup")
    assert fim is None
    assert depois["ultimo_sucesso"] == gravado["ultimo_sucesso"]
    assert set(depois["falha"]) == {"em"}

    _, limpo = registrar()
    assert limpo["falha"] is None


def test_a_good_run_without_a_zip_fails_and_records_nothing(tmp_path, registrar):
    fim, gravado = registrar()
    assert "nenhum zip" in str(fim.code)
    assert gravado is None


@pytest.mark.parametrize("antes", ["{meio", "[1]"])
def test_a_file_that_is_not_a_record_reads_as_no_success(tmp_path, registrar, antes):
    (tmp_path / "avisos").mkdir()
    (tmp_path / "avisos" / "backup.json").write_text(antes, encoding="utf-8")
    _, gravado = registrar(falhou="backup")
    assert gravado["ultimo_sucesso"] is None
    assert gravado["falha"] is not None
