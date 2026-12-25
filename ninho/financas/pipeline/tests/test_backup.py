# tests/test_backup.py — scripts/backup/backup_dados.py (df-sgyf): zips what cannot be
# rebuilt (raw + the house app database, which holds the finance edits + the bank statement PDFs, df-z4fh.5 + cleansed.holding_identities,
# df-jppv.9 + curated.fact_investment_position, df-rd0i0) into a dated file outside the repo and keeps one per week.
# Runs the real script in this process (so coverage counts it, df-qwta) against a throwaway workspace
# under tmp_path: _workspace_root is that workspace, so connections.yaml and --destino resolve there
# (a __file__ pointing there would do the same, but coverage then drops the script). Never touches
# real data.
import filecmp
import shutil
import sqlite3
import sys
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath

import polars as pl
import pytest
import yaml

from tests import _delta_util
from tests._delta_util import SCRIPTS, compile_script, exec_functions
from tests.test_cleansed2curated_investments import (
    _seed_cleansed_investments,
    _seed_identities,
    _seed_institution_via_accounts,
)

_SCRIPT = SCRIPTS / "backup" / "backup_dados.py"
_CODE = compile_script(_SCRIPT)


def _workspace(tmp_path: Path, with_app_db: bool = True) -> Path:
    ws = tmp_path / "ws"
    (ws / "connections").mkdir(parents=True)
    (ws / "connections" / "connections.yaml").write_text(
        "connections:\n"
        "  raw: {type: parquet_dir, path: data/raw/}\n"
        "  cleansed: {type: delta_dir, path: data/cleansed/}\n"
        "  curated: {type: delta_dir, path: data/curated/}\n"
        "  banco_app: {type: sqlite_file, path: ../ninho-dados/ninho.db}\n"
        "  extratos: {type: pdf_dir, path: data/extratos/}\n",
        encoding="utf-8",
    )
    part = ws / "data" / "raw" / "transactions" / "ingestion_date=2026-11-01"
    part.mkdir(parents=True)
    (part / "data.parquet").write_bytes(b"raw-bytes")
    if with_app_db:
        (tmp_path / "ninho-dados").mkdir()
        conn = sqlite3.connect(tmp_path / "ninho-dados" / "ninho.db")
        conn.execute("CREATE TABLE financas_categorias (subcategoria TEXT)")
        conn.execute("INSERT INTO financas_categorias VALUES ('mercado')")
        conn.commit()
        conn.close()
    return ws


def _run(ws: Path, destino: str, manter: int, *mais: str, code: Path | None = None) -> int | str:
    """0 when the script ran to the end; when it stopped, its SystemExit code or message.
    `code` is the workspace folder with connections.yaml when it is not `ws` itself."""
    ns = exec_functions({"__file__": str(_SCRIPT)})
    ns["_workspace_root"] = lambda: code or ws
    old_argv, sys.argv = sys.argv, ["backup_dados.py", "--destino", destino, "--manter", str(manter), *mais]
    try:
        exec(_CODE, ns)
    except SystemExit as fim:
        return fim.code
    finally:
        sys.argv = old_argv
    return 0


def test_zip_holds_raw_and_a_readable_copy_of_the_app_database_with_the_edits(tmp_path):
    ws = _workspace(tmp_path)
    assert _run(ws, "../backups", 3) == 0
    zips = sorted((tmp_path / "backups").glob("getfinance-*.zip"))
    assert len(zips) == 1
    with zipfile.ZipFile(zips[0]) as z:
        assert z.read("raw/transactions/ingestion_date=2026-11-01/data.parquet") == b"raw-bytes"
        z.extract("ninho.db", tmp_path / "restored")
    conn = sqlite3.connect(tmp_path / "restored" / "ninho.db")
    assert conn.execute("SELECT subcategoria FROM financas_categorias").fetchall() == [("mercado",)]
    conn.close()


def test_a_leftover_partition_temp_file_is_not_backed_up(tmp_path):
    """df-ahua.10.5: the temp file a partition write that died half way leaves is not data: skipped."""
    ws = _workspace(tmp_path)
    part = ws / "data" / "raw" / "transactions" / "ingestion_date=2026-11-01"
    (part / ".data.parquet.tmp").write_bytes(b"torn")
    assert _run(ws, "../backups", 3) == 0
    (zipped,) = sorted((tmp_path / "backups").glob("getfinance-*.zip"))
    with zipfile.ZipFile(zipped) as z:
        assert sorted(z.namelist()) == ["ninho.db", "raw/transactions/ingestion_date=2026-11-01/data.parquet"]


def test_the_statement_pdfs_go_into_the_zip(tmp_path, capsys):
    """df-z4fh.5: a statement PDF has no rebuild either, so data/extratos/ is zipped under extratos/."""
    ws = _workspace(tmp_path)
    extratos = ws / "data" / "extratos"
    (extratos / "2025").mkdir(parents=True)
    (extratos / "extrato-2026.pdf").write_bytes(b"%PDF-fake-2026")
    (extratos / "2025" / "extrato-2025.pdf").write_bytes(b"%PDF-fake-2025")
    assert _run(ws, "../backups", 3) == 0
    assert "2 extrato(s)" in capsys.readouterr().out
    (zipped,) = sorted((tmp_path / "backups").glob("getfinance-*.zip"))
    with zipfile.ZipFile(zipped) as z:
        assert z.read("extratos/extrato-2026.pdf") == b"%PDF-fake-2026"
        assert z.read("extratos/2025/extrato-2025.pdf") == b"%PDF-fake-2025"


def test_the_statement_pdfs_beside_the_house_app_database_go_into_the_zip(tmp_path, capsys):
    """df-qut6.1: the statement folder is the house server's, outside the workspace; the connection path is
    relative to the workspace, like the app database's, and the zip keeps them under extratos/."""
    ws = _workspace(tmp_path)
    conexoes = ws / "connections" / "connections.yaml"
    conexoes.write_text(conexoes.read_text(encoding="utf-8").replace("path: data/extratos/", "path: ../ninho-dados/extratos/"),
                        encoding="utf-8")
    extratos = tmp_path / "ninho-dados" / "extratos"
    extratos.mkdir(parents=True)
    (extratos / "extrato-2026.pdf").write_bytes(b"%PDF-fake-2026")
    assert _run(ws, "../backups", 3) == 0
    assert "1 extrato(s)" in capsys.readouterr().out
    (zipped,) = sorted((tmp_path / "backups").glob("getfinance-*.zip"))
    with zipfile.ZipFile(zipped) as z:
        assert z.read("extratos/extrato-2026.pdf") == b"%PDF-fake-2026"


def test_the_statement_folder_of_prod_sits_beside_the_house_app_database():
    """df-qut6.1: the extratos and banco_app connections name the same folder of the house
    server (<prod>/ninho-dados), so the PDFs the server writes are the ones the pipeline reads and zips."""
    workspace = SCRIPTS.parent
    conexoes = yaml.safe_load((workspace / "connections" / "connections.yaml").read_text(encoding="utf-8"))
    extratos = PurePosixPath(conexoes["connections"]["extratos"]["path"])
    ninho = PurePosixPath(conexoes["connections"]["banco_app"]["path"])
    assert extratos == ninho.parent / "extratos"


def test_a_missing_statement_folder_is_no_error(tmp_path, capsys):
    ws = _workspace(tmp_path)
    assert _run(ws, "../backups", 3) == 0
    assert "0 extrato(s)" in capsys.readouterr().out
    assert not (ws / "data" / "extratos").exists()   # the backup only reads it


def test_the_house_app_database_goes_into_the_zip_as_a_readable_copy(tmp_path, capsys):
    """df-8x0m.23.20.11: ninho.db lives outside the workspace and has no rebuild; it is the file of the
    banco_app connection (df-our8y)."""
    ws = _workspace(tmp_path, with_app_db=False)
    (tmp_path / "ninho-dados").mkdir()
    conn = sqlite3.connect(tmp_path / "ninho-dados" / "ninho.db")
    conn.execute("PRAGMA journal_mode=WAL")   # the last writes are in the -wal file, which a copy of the file alone would miss
    conn.execute("CREATE TABLE lista_itens (texto TEXT)")
    conn.execute("INSERT INTO lista_itens VALUES ('leite')")
    conn.commit()
    assert _run(ws, "../backups", 3) == 0   # with the writer still connected
    conn.close()
    assert "+ ninho.db + " in capsys.readouterr().out
    (zipped,) = sorted((tmp_path / "backups").glob("getfinance-*.zip"))
    with zipfile.ZipFile(zipped) as z:
        z.extract("ninho.db", tmp_path / "restored")
    restored = sqlite3.connect(tmp_path / "restored" / "ninho.db")
    assert restored.execute("SELECT texto FROM lista_itens").fetchall() == [("leite",)]
    restored.close()


def test_the_house_app_database_of_prod_has_one_name_the_connection():
    """df-our8y: the job gives no second path to it, so the backup and the readers of the edits cannot
    drift apart."""
    job = yaml.safe_load((SCRIPTS.parent / "jobs" / "backup" / "job.yaml").read_text(encoding="utf-8"))
    assert set(job["tasks"][0]["params"]) == {"destino", "manter"}
    conexoes = yaml.safe_load((SCRIPTS.parent / "connections" / "connections.yaml").read_text(encoding="utf-8"))
    assert conexoes["connections"]["banco_app"]["path"] == "../../ninho-dados/ninho.db"


def test_destination_is_relative_to_the_workspace_not_the_cwd(tmp_path, monkeypatch):
    ws = _workspace(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    assert _run(ws, "../backups", 3) == 0
    assert len(list((tmp_path / "backups").glob("getfinance-*.zip"))) == 1


def test_with_a_state_folder_the_data_and_the_destination_are_found_there(tmp_path, monkeypatch):
    """df-8x0m.23.14.13.4: the engine passes the state folder; the code folder only gives connections.yaml
    and gets nothing written in it."""
    state = _workspace(tmp_path)
    code = tmp_path / "codigo"
    (code / "connections").mkdir(parents=True)
    shutil.copy(state / "connections" / "connections.yaml", code / "connections" / "connections.yaml")
    monkeypatch.setenv("DATAFORGE_WORKSPACE_STATE", str(state))
    assert _run(state, "../backups", 3, code=code) == 0
    (zipped,) = sorted((tmp_path / "backups").glob("getfinance-*.zip"))
    with zipfile.ZipFile(zipped) as z:
        assert "raw/transactions/ingestion_date=2026-11-01/data.parquet" in z.namelist()
    assert sorted(p.relative_to(code).as_posix() for p in code.rglob("*")) == [
        "connections", "connections/connections.yaml"]


def test_runs_by_hand_push_out_no_zip_of_another_week(tmp_path, capsys):
    """df-x6b87: of each closed week the last zip stays, for the newest `--manter` weeks that have one; the
    week of the run keeps all of its zips. A renamed copy is not touched."""
    backups = tmp_path / "backups"
    backups.mkdir()
    now = datetime.now(timezone.utc)

    def zipped(weeks_ago: int, hour: int) -> str:
        monday = now - timedelta(days=now.weekday(), weeks=weeks_ago)
        name = f"getfinance-{monday:%Y-%m-%d}T{hour:02}0000-000000Z.zip"
        (backups / name).write_bytes(b"zip")
        return name

    zipped(5, 9)                                          # older than the 3 newest weeks with a zip
    zipped(3, 8)                                          # not the last of its week
    kept = {zipped(3, 9), zipped(1, 9)}                   # a week without a zip in between takes no place
    copies = {"getfinance-antes-da-mudanca.zip", zipped(3, 7).replace("Z.zip", "Z - Copia.zip")}
    for copy in copies:
        (backups / copy).write_bytes(b"by hand")
    ws = _workspace(tmp_path)
    for _ in range(4):
        assert _run(ws, "../backups", 3) == 0
    assert "ficam 6 de até 3 semana(s)" in capsys.readouterr().out
    names = {p.name for p in backups.iterdir()}
    assert kept | copies < names
    assert len(names) == len(kept) + len(copies) + 4


def test_a_zip_dated_ahead_by_a_wrong_clock_does_not_close_the_week_of_the_run(tmp_path):
    ws = _workspace(tmp_path)
    (tmp_path / "backups").mkdir()
    (tmp_path / "backups" / "getfinance-9998-03-01T090000-000000Z.zip").write_bytes(b"zip")
    for _ in range(3):
        assert _run(ws, "../backups", 1) == 0
    assert len(list((tmp_path / "backups").iterdir())) == 4


def test_a_missing_app_database_fails_and_creates_nothing(tmp_path):
    ws = _workspace(tmp_path, with_app_db=False)
    assert _run(ws, "../backups", 3) != 0
    assert not (tmp_path / "ninho-dados").exists()   # sqlite must not create an empty one; the backup only reads
    assert not list((tmp_path / "backups").glob("getfinance-*"))


def test_keep_must_be_at_least_one(tmp_path):
    ws = _workspace(tmp_path)
    assert _run(ws, "../backups", 0) != 0
    assert not list((tmp_path / "backups").glob("getfinance-*"))


def test_missing_raw_fails_and_creates_nothing(tmp_path):
    ws = _workspace(tmp_path)
    shutil.rmtree(ws / "data" / "raw")
    assert _run(ws, "../backups", 3) != 0
    assert not (tmp_path / "backups").exists()


def test_a_run_ends_with_the_restore_check_of_the_copy(tmp_path, capsys):
    """df-x53m1: the zip is restored in a temp folder and compared with the origin; the output records it."""
    ws = _workspace(tmp_path)
    assert _run(ws, "../backups", 3) == 0
    assert ("conferência ok: restaurado numa pasta temporária, 2 arquivo(s) iguais à origem, "
            "integrity_check do ninho.db ok") in capsys.readouterr().out


def _corrupt_the_zip_after_writing(monkeypatch):
    """Flips one byte in the middle of the compressed ninho.db once the zip is written: what a bad disk does."""
    close = zipfile.ZipFile.close

    def close_and_corrupt(self):
        writing = self.mode == "w" and self.fp is not None
        close(self)
        if writing:
            with zipfile.ZipFile(self.filename) as z:
                info = z.getinfo("ninho.db")
            alvo = info.header_offset + 30 + len(info.filename) + len(info.extra) + info.compress_size // 2
            dados = bytearray(Path(self.filename).read_bytes())
            dados[alvo] ^= 0xFF
            Path(self.filename).write_bytes(dados)

    monkeypatch.setattr(zipfile.ZipFile, "close", close_and_corrupt)


def test_a_corrupted_zip_fails_its_check_and_nothing_is_kept(tmp_path, monkeypatch):
    ws = _workspace(tmp_path)
    _run(ws, "../backups", 3)
    (bom,) = sorted((tmp_path / "backups").glob("getfinance-*.zip"))
    _corrupt_the_zip_after_writing(monkeypatch)
    fim = _run(ws, "../backups", 1)
    assert "conferência da cópia falhou" in fim
    assert "o zip não se restaura" in fim
    assert list((tmp_path / "backups").iterdir()) == [bom]   # no new zip, no .parcial, and the good one is not rotated out


def test_a_file_that_comes_back_different_from_the_origin_fails_the_check(tmp_path, monkeypatch):
    ws = _workspace(tmp_path)
    write = zipfile.ZipFile.write

    def write_other_bytes(self, filename, arcname=None, *args, **kwargs):
        if arcname and arcname.startswith("raw/"):
            return self.writestr(arcname, b"other-bytes")
        return write(self, filename, arcname, *args, **kwargs)

    monkeypatch.setattr(zipfile.ZipFile, "write", write_other_bytes)
    fim = _run(ws, "../backups", 3)
    assert "raw/transactions/ingestion_date=2026-11-01/data.parquet não volta igual à origem" in fim
    assert list((tmp_path / "backups").iterdir()) == []


def test_an_unforeseen_error_during_the_check_leaves_no_partial_zip(tmp_path, monkeypatch):
    """A failure outside the listed problems (an origin file gone, a full disk) still fails the job, and the
    .parcial goes with it: the rotation only sees finished zips, so a leftover would stay forever."""
    ws = _workspace(tmp_path)

    def origin_gone(*_args, **_kwargs):
        raise FileNotFoundError("origem sumiu")

    monkeypatch.setattr(filecmp, "cmp", origin_gone)
    with pytest.raises(FileNotFoundError):
        _run(ws, "../backups", 3)
    assert list((tmp_path / "backups").iterdir()) == []


def test_an_app_database_that_fails_integrity_check_fails_the_backup(tmp_path):
    """The backup API copies pages as they are: a damaged index in ninho.db reaches the copy, and the
    integrity_check of the restored copy says so."""
    ws = _workspace(tmp_path, with_app_db=False)
    (tmp_path / "ninho-dados").mkdir()
    banco = tmp_path / "ninho-dados" / "ninho.db"
    conn = sqlite3.connect(banco)
    conn.execute("CREATE TABLE lista_itens (texto TEXT)")
    conn.execute("CREATE INDEX lista_texto ON lista_itens (texto)")
    conn.executemany("INSERT INTO lista_itens VALUES (?)", [(f"item-{i}",) for i in range(50)])
    conn.commit()
    (raiz_do_indice,) = conn.execute("SELECT rootpage FROM sqlite_master WHERE name = 'lista_texto'").fetchone()
    (pagina,) = conn.execute("PRAGMA page_size").fetchone()
    conn.close()
    dados = bytearray(banco.read_bytes())
    dados[(raiz_do_indice - 1) * pagina + 100:(raiz_do_indice - 1) * pagina + 200] = b"\xff" * 100
    banco.write_bytes(dados)
    fim = _run(ws, "../backups", 3)
    assert "ninho.db restaurado falha no integrity_check" in fim
    assert list((tmp_path / "backups").iterdir()) == []


def _dim_investments(ws: Path) -> dict:
    """Runs the task dim_investments on the throwaway workspace's lake: pluggy_holding_id -> holding_uuid."""
    lake = ws / "data"
    _delta_util.run_script("cleansed2curated", "cleansed2curated_investments",
                           ["--source", "cleansed", "--target", "curated"],
                           lake)
    dim = _delta_util.read(lake, "curated", "dim_investment")
    return dict(zip(dim["pluggy_holding_id"].to_list(), dim["holding_uuid"].to_list(), strict=True))


def test_the_holding_identities_go_into_the_zip_and_a_restore_keeps_every_holding_uuid(tmp_path, capsys):
    """df-jppv.9: cleansed.holding_identities has no rebuild (df-jppv.1). A lake restored from the zip gives
    every holding the holding_uuid it had; without the table an identity that is not the natural key
    (a twin's, or one kept across a reconnect) would change."""
    ws = _workspace(tmp_path)
    lake = ws / "data"
    cdb = {"itemId": "item-ficticio", "type": "FIXED_INCOME", "subtype": "CDB", "name": "CDB",
           "dueDate": "2031-07-22T03:00:00.000Z"}
    _seed_cleansed_investments(lake, [{**cdb, "id": "inv-a"}, {**cdb, "id": "inv-b", "dueDate": None, "name": "Fundo"}])
    _seed_institution_via_accounts(lake, institutions={"item-ficticio": "Banco Fictício"})
    _seed_identities(lake, {"inv-a": ("apelidado-a", "banco-ficticio-cdb-2031-07-22", "2026-01-01")})
    before = _dim_investments(ws)
    assert before["inv-a"] == "apelidado-a"

    assert _run(ws, "../backups", 3) == 0
    assert "+ holding_identities + " in capsys.readouterr().out
    shutil.rmtree(lake / "cleansed" / "holding_identities")
    shutil.rmtree(lake / "curated" / "dim_investment")
    assert _dim_investments(ws)["inv-a"] != "apelidado-a"   # what a lost table costs

    shutil.rmtree(lake / "cleansed" / "holding_identities")
    shutil.rmtree(lake / "curated" / "dim_investment")
    (zipped,) = sorted((tmp_path / "backups").glob("getfinance-*.zip"))
    with zipfile.ZipFile(zipped) as z:
        tabela = [n for n in z.namelist() if n.startswith("cleansed/")]
        assert any(n.startswith("cleansed/holding_identities/_delta_log/") for n in tabela)
        assert not [n for n in tabela if not n.startswith("cleansed/holding_identities/")]   # the rest of cleansed stays out
        z.extractall(lake, members=tabela)
    assert _dim_investments(ws) == before


def test_the_history_of_investment_positions_goes_into_the_zip_and_a_restore_brings_every_day_back(tmp_path, capsys):
    """df-rd0i0: curated.fact_investment_position accumulates one snapshot a day and no job rebuilds it; the
    rest of curated is rebuilt every run and stays out."""
    ws = _workspace(tmp_path)
    lake = ws / "data"
    for dia, valor in (("2026-01-01", 100.0), ("2026-01-02", 101.5)):   # two versions of the Delta table
        pl.DataFrame({"holding_uuid": ["cdb-ficticio"], "snapshot_date": [dia], "current_value": [valor]}).write_delta(
            lake / "curated" / "fact_investment_position", mode="append")
    pl.DataFrame({"holding_uuid": ["cdb-ficticio"]}).write_delta(lake / "curated" / "dim_investment")
    before = _delta_util.read(lake, "curated", "fact_investment_position").sort("snapshot_date")
    assert len(before) == 2

    assert _run(ws, "../backups", 3) == 0
    assert "+ fact_investment_position," in capsys.readouterr().out
    shutil.rmtree(lake / "curated")
    (zipped,) = sorted((tmp_path / "backups").glob("getfinance-*.zip"))
    with zipfile.ZipFile(zipped) as z:
        tabela = [n for n in z.namelist() if n.startswith("curated/")]
        z.extractall(lake, members=tabela)
    assert [p.name for p in (lake / "curated").iterdir()] == ["fact_investment_position"]
    assert _delta_util.read(lake, "curated", "fact_investment_position").sort("snapshot_date").equals(before)


def test_a_lake_without_the_accumulated_tables_is_backed_up_as_before(tmp_path, capsys):
    """A lake with neither cleansed.holding_identities nor curated.fact_investment_position: the zip goes
    without them and says so."""
    ws = _workspace(tmp_path)
    assert _run(ws, "../backups", 3) == 0
    assert "+ sem holding_identities + sem fact_investment_position," in capsys.readouterr().out
    (zipped,) = sorted((tmp_path / "backups").glob("getfinance-*.zip"))
    with zipfile.ZipFile(zipped) as z:
        assert sorted(z.namelist()) == ["ninho.db", "raw/transactions/ingestion_date=2026-11-01/data.parquet"]
