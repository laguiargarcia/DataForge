"""The admin panel's view of the last backup and the last deploy (df-fghwr): ``GET /api/admin/saude`` reads
the backup job's ``backup.json`` and the deploy's ``deploy.json`` (NINHO_DEPLOY), never writes them, and
hands out only their known fields."""
import json

import pytest

from ninho.financas import avisos
from ninho.servidor import pessoas
from ninho.servidor.banco import aberto
from tests.ninho.conftest import AUTH, BETO

ROTA = "/api/admin/saude"
SHA = "a" * 40
EM = "2026-12-06T13:00:04+00:00"
SUCESSO = {"ultimo_sucesso": {"em": EM, "bytes": 12_345}, "falha": None}
DEPLOY = {"sucesso": {"sha": SHA, "em": EM}, "tentativa": {"sha": SHA, "codigo": 6, "em": EM},
          "falha": {"sha": SHA, "codigo": 6, "em": EM}, "pendente_desde": EM}


@pytest.fixture
def admin(cliente, banco):
    with aberto(banco) as conn:
        pessoas.definir_admin(conn, "ana", True)
    return cliente


@pytest.fixture
def deploy_json(tmp_path, monkeypatch):
    arquivo = tmp_path / "deploy.json"
    monkeypatch.setenv("NINHO_DEPLOY", str(arquivo))
    return arquivo


def _backup(workspace, conteudo: str) -> None:
    arquivo = avisos.caminho(workspace, avisos.BACKUP)
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_text(conteudo, encoding="utf-8")


def test_the_backup_file_is_beside_the_notices_where_the_job_writes_it(workspace):
    assert avisos.caminho(workspace, avisos.BACKUP) == workspace / "data" / "avisos" / "backup.json"


def test_nothing_recorded_yet_is_null_not_an_error(admin, deploy_json, monkeypatch):
    r = admin.get(ROTA, auth=AUTH)
    assert (r.status_code, r.json()) == (200, {"backup": {"ultimo_sucesso": None, "falha": None}, "deploy": None})
    monkeypatch.delenv("NINHO_DEPLOY")
    assert admin.get(ROTA, auth=AUTH).json()["deploy"] is None


def test_the_route_hands_out_what_each_file_says(admin, workspace, deploy_json):
    _backup(workspace, json.dumps({**SUCESSO, "falha": {"em": EM}}))
    deploy_json.write_text(json.dumps(DEPLOY), encoding="utf-8")
    r = admin.get(ROTA, auth=AUTH)
    assert r.json() == {"backup": {**SUCESSO, "falha": {"em": EM}}, "deploy": DEPLOY}


# Only known fields leave, and a record of the wrong shape is no record.
@pytest.mark.parametrize("conteudo", ["{meio", "[1]", '{"ultimo_sucesso": {"em": "ontem"}}',
                                      '{"ultimo_sucesso": {"em": "2026-12-06T13:00:04"}}', '{"falha": "sim"}'])
def test_a_backup_file_that_is_not_a_record_reads_as_nothing(admin, workspace, conteudo):
    _backup(workspace, conteudo)
    assert admin.get(ROTA, auth=AUTH).json()["backup"] == {"ultimo_sucesso": None, "falha": None}


def test_a_field_that_is_not_known_never_leaves(admin, workspace, deploy_json):
    _backup(workspace, json.dumps({"ultimo_sucesso": {"em": EM, "bytes": True, "caminho": "C:/segredo"}}))
    deploy_json.write_text(json.dumps({**DEPLOY, "log": "C:/segredo",
                                       "tentativa": {"sha": "nao-e-sha", "codigo": 1, "em": EM}}), encoding="utf-8")
    r = admin.get(ROTA, auth=AUTH)
    assert "segredo" not in r.text
    assert r.json()["backup"]["ultimo_sucesso"] == {"em": EM, "bytes": None}
    assert r.json()["deploy"]["tentativa"] is None


def test_a_deploy_that_runs_now_has_no_exit_code(admin, deploy_json):
    deploy_json.write_text(json.dumps({**DEPLOY, "tentativa": {"sha": SHA, "codigo": None, "em": EM}}),
                           encoding="utf-8")
    assert admin.get(ROTA, auth=AUTH).json()["deploy"]["tentativa"] == {"sha": SHA, "codigo": None, "em": EM}


def test_only_the_admin_reads_it(cliente):
    assert cliente.get(ROTA).status_code == 401
    assert cliente.get(ROTA, auth=BETO).status_code == 403
    assert cliente.get(ROTA, auth=AUTH).status_code == 403   # ana has every module but not the admin mark
