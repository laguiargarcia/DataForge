# tests/test_backup.py — scripts/backup/backup_dados.py (df-sgyf): zips what cannot be
# rebuilt (raw + edicao.db + the bank statement PDFs, df-z4fh.5 + cleansed.holding_identities,
# df-jppv.9) into a dated file outside the repo and keeps the newest N.
# Runs the real script in this process (so coverage counts it, df-qwta) against a throwaway workspace
# under tmp_path: _workspace_root is that workspace, so connections.yaml and --destino resolve there
# (a __file__ pointing there would do the same, but coverage then drops the script). Never touches
# real data.
import shutil
import sqlite3
import sys
import zipfile
from pathlib import Path, PurePosixPath

import yaml

from ninho.financas.regras import edicao
from tests import _delta_util
from tests._delta_util import SCRIPTS, compile_script, exec_functions
from tests.test_cleansed2curated_investments import (
    _seed_cleansed_investments,
    _seed_identities,
    _seed_institution_via_accounts,
)

_SCRIPT = SCRIPTS / "backup" / "backup_dados.py"
_CODE = compile_script(_SCRIPT)


def _workspace(tmp_path: Path, with_edicao: bool = True) -> Path:
    ws = tmp_path / "ws"
    (ws / "connections").mkdir(parents=True)
    (ws / "connections" / "connections.yaml").write_text(
        "connections:\n"
        "  raw: {type: parquet_dir, path: data/raw/}\n"
        "  cleansed: {type: delta_dir, path: data/cleansed/}\n"
        "  edicao: {type: sqlite_file, path: data/edicao.db}\n"
        "  banco_app: {type: sqlite_file, path: ../ninho-dados/ninho.db}\n"
        "  extratos: {type: pdf_dir, path: data/extratos/}\n",
        encoding="utf-8",
    )
    part = ws / "data" / "raw" / "transactions" / "ingestion_date=2026-11-01"
    part.mkdir(parents=True)
    (part / "data.parquet").write_bytes(b"raw-bytes")
    if with_edicao:
        conn = sqlite3.connect(ws / "data" / "edicao.db")
        conn.execute("CREATE TABLE categorias (subcategoria TEXT)")
        conn.execute("INSERT INTO categorias VALUES ('mercado')")
        conn.commit()
        conn.close()
    return ws


def _run(ws: Path, destino: str, manter: int, *mais: str) -> int:
    """The script's exit code: 0 when it ran to the end, 1 when it stopped with a SystemExit message."""
    ns = exec_functions({"__file__": str(_SCRIPT)})
    ns["_workspace_root"] = lambda: ws
    old_argv, sys.argv = sys.argv, ["backup_dados.py", "--destino", destino, "--manter", str(manter), *mais]
    try:
        exec(_CODE, ns)
    except SystemExit as fim:
        return fim.code if isinstance(fim.code, int) else 1
    finally:
        sys.argv = old_argv
    return 0


def test_zip_holds_raw_and_a_readable_copy_of_edicao(tmp_path):
    ws = _workspace(tmp_path)
    assert _run(ws, "../backups", 3) == 0
    zips = sorted((tmp_path / "backups").glob("getfinance-*.zip"))
    assert len(zips) == 1
    with zipfile.ZipFile(zips[0]) as z:
        assert z.read("raw/transactions/ingestion_date=2026-11-01/data.parquet") == b"raw-bytes"
        z.extract("edicao.db", tmp_path / "restored")
    conn = sqlite3.connect(tmp_path / "restored" / "edicao.db")
    assert conn.execute("SELECT subcategoria FROM categorias").fetchall() == [("mercado",)]
    conn.close()


def test_a_leftover_partition_temp_file_is_not_backed_up(tmp_path):
    """df-ahua.10.5: the temp file a partition write that died half way leaves is not data: skipped."""
    ws = _workspace(tmp_path)
    part = ws / "data" / "raw" / "transactions" / "ingestion_date=2026-11-01"
    (part / ".data.parquet.tmp").write_bytes(b"torn")
    assert _run(ws, "../backups", 3) == 0
    (zipped,) = sorted((tmp_path / "backups").glob("getfinance-*.zip"))
    with zipfile.ZipFile(zipped) as z:
        assert sorted(z.namelist()) == ["edicao.db", "raw/transactions/ingestion_date=2026-11-01/data.parquet"]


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
    relative to the workspace, like --ninho, and the zip keeps them under extratos/."""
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
    ws = _workspace(tmp_path)
    (tmp_path / "ninho-dados").mkdir()
    conn = sqlite3.connect(tmp_path / "ninho-dados" / "ninho.db")
    conn.execute("PRAGMA journal_mode=WAL")   # the last writes are in the -wal file, which a copy of the file alone would miss
    conn.execute("CREATE TABLE lista_itens (texto TEXT)")
    conn.execute("INSERT INTO lista_itens VALUES ('leite')")
    conn.commit()
    assert _run(ws, "../backups", 3) == 0   # with the writer still connected
    conn.close()
    assert "+ ninho.db, as edições em edicao.db," in capsys.readouterr().out
    (zipped,) = sorted((tmp_path / "backups").glob("getfinance-*.zip"))
    with zipfile.ZipFile(zipped) as z:
        assert "edicao.db" in z.namelist()
        z.extract("ninho.db", tmp_path / "restored")
    restored = sqlite3.connect(tmp_path / "restored" / "ninho.db")
    assert restored.execute("SELECT texto FROM lista_itens").fetchall() == [("leite",)]
    restored.close()


def test_without_the_house_app_database_the_zip_goes_without_it_and_says_so(tmp_path, capsys):
    ws = _workspace(tmp_path)
    assert _run(ws, "../backups", 3) == 0
    assert "+ sem ninho.db, as edições em edicao.db," in capsys.readouterr().out
    (zipped,) = sorted((tmp_path / "backups").glob("getfinance-*.zip"))
    with zipfile.ZipFile(zipped) as z:
        assert "ninho.db" not in z.namelist()
    assert not (tmp_path / "ninho-dados").exists()   # the backup only reads it


def test_the_house_app_database_of_prod_has_one_name_the_connection():
    """df-our8y: the job gives no second path to it, so the backup and the readers of the edits cannot
    drift apart."""
    job = yaml.safe_load((SCRIPTS.parent / "jobs" / "backup" / "job.yaml").read_text(encoding="utf-8"))
    assert set(job["tasks"][0]["params"]) == {"destino", "manter"}
    conexoes = yaml.safe_load((SCRIPTS.parent / "connections" / "connections.yaml").read_text(encoding="utf-8"))
    assert conexoes["connections"]["banco_app"]["path"] == "../../ninho-dados/ninho.db"


def _app_database_with_the_edits(tmp_path: Path) -> Path:
    """The app database after the edits moved into it (df-8x0m.23.14.10): it holds their tables."""
    (tmp_path / "ninho-dados").mkdir()
    do_app = tmp_path / "ninho-dados" / "ninho.db"
    edicao.abrir(do_app).close()
    return do_app


def test_with_the_edits_in_the_app_database_the_zip_holds_them_and_says_where_they_are(tmp_path, capsys):
    ws = _workspace(tmp_path)
    _app_database_with_the_edits(tmp_path)
    assert _run(ws, "../backups", 3) == 0
    assert "+ edicao.db + " in (saida := capsys.readouterr().out)
    assert "+ ninho.db, as edições em ninho.db," in saida
    (zipped,) = sorted((tmp_path / "backups").glob("getfinance-*.zip"))
    with zipfile.ZipFile(zipped) as z:
        z.extract("ninho.db", tmp_path / "restored")
    restored = sqlite3.connect(tmp_path / "restored" / "ninho.db")
    assert restored.execute("SELECT count(*) FROM versao").fetchone() == (0,)
    restored.close()


def test_with_the_edits_in_the_app_database_a_missing_edicao_is_no_error(tmp_path, capsys):
    """After data/edicao.db is gone (df-mqlg5) the backup still runs: what it needs is the file the
    edits are in."""
    ws = _workspace(tmp_path, with_edicao=False)
    _app_database_with_the_edits(tmp_path)
    assert _run(ws, "../backups", 3) == 0
    assert "+ sem edicao.db + " in capsys.readouterr().out
    (zipped,) = sorted((tmp_path / "backups").glob("getfinance-*.zip"))
    with zipfile.ZipFile(zipped) as z:
        assert "ninho.db" in z.namelist()
        assert "edicao.db" not in z.namelist()
    assert not (ws / "data" / "edicao.db").exists()


def test_an_app_database_without_the_edits_does_not_stand_in_for_a_missing_edicao(tmp_path):
    ws = _workspace(tmp_path, with_edicao=False)
    (tmp_path / "ninho-dados").mkdir()
    conn = sqlite3.connect(tmp_path / "ninho-dados" / "ninho.db")
    conn.execute("CREATE TABLE lista_itens (texto TEXT)")
    conn.commit()
    conn.close()
    assert _run(ws, "../backups", 3) != 0
    assert not list((tmp_path / "backups").glob("getfinance-*"))
    assert not (ws / "data" / "edicao.db").exists()


def test_destination_is_relative_to_the_workspace_not_the_cwd(tmp_path, monkeypatch):
    ws = _workspace(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    assert _run(ws, "../backups", 3) == 0
    assert len(list((tmp_path / "backups").glob("getfinance-*.zip"))) == 1


def test_keeps_only_the_newest_n(tmp_path):
    ws = _workspace(tmp_path)
    for _ in range(4):
        assert _run(ws, "../backups", 2) == 0
    zips = sorted((tmp_path / "backups").glob("getfinance-*.zip"))
    assert len(zips) == 2
    assert not list((tmp_path / "backups").glob("*.parcial"))


def test_missing_edicao_fails_and_creates_nothing(tmp_path):
    ws = _workspace(tmp_path, with_edicao=False)
    assert _run(ws, "../backups", 3) != 0
    assert not (ws / "data" / "edicao.db").exists()   # sqlite must not create an empty one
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


def test_a_zip_that_fails_its_check_is_removed_and_nothing_is_kept(tmp_path, monkeypatch):
    ws = _workspace(tmp_path)
    monkeypatch.setattr(zipfile.ZipFile, "testzip", lambda self: "edicao.db")
    assert _run(ws, "../backups", 3) != 0
    assert list((tmp_path / "backups").iterdir()) == []   # neither the final zip nor the .parcial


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
    assert "+ holding_identities +" in capsys.readouterr().out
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


def test_a_lake_without_the_holding_identities_is_backed_up_as_before(tmp_path, capsys):
    """A lake from before df-jppv.1 has no cleansed.holding_identities: the zip goes without it and says so."""
    ws = _workspace(tmp_path)
    assert _run(ws, "../backups", 3) == 0
    assert "+ sem holding_identities +" in capsys.readouterr().out
    (zipped,) = sorted((tmp_path / "backups").glob("getfinance-*.zip"))
    with zipfile.ZipFile(zipped) as z:
        assert sorted(z.namelist()) == ["edicao.db", "raw/transactions/ingestion_date=2026-11-01/data.parquet"]
