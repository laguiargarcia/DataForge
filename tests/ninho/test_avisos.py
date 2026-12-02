"""The pipeline's pending notices at the server (df-8x0m.23.68): the file the pipeline writes
(docs/caixas/casa.pipeline.validation.md, "The pending notices file"), read and never written."""
import json
from datetime import datetime
from pathlib import Path

import pytest

from ninho.financas import avisos
from tests.ninho.conftest import AUTH, BETO

ROTA = "/api/financas/avisos"
DADO = {"kind": "data", "key": "raw.x: regra falsa", "check": "raw.x", "rule": "regra falsa", "count": 3,
        "date": "2026-01-15"}
VALOR_FALSO = "1234.56"


def _gravar(workspace, *linhas: str) -> None:
    arquivo = avisos.caminho(workspace)
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_bytes("".join(linha + "\n" for linha in linhas).encode("utf-8"))


def test_the_file_is_the_one_the_pipeline_writes(workspace):
    assert avisos.caminho(workspace) == workspace / "data" / "avisos" / "pendentes.jsonl"


# The demo run has no suspicious finding: the pipeline left the file with nothing pending.
def test_after_a_good_run_there_is_no_notice(cliente, workspace):
    assert avisos.caminho(workspace).read_bytes() == b""
    r = cliente.get(ROTA, auth=AUTH)
    assert (r.status_code, r.json()["avisos"]) == (200, [])


def test_a_workspace_no_run_wrote_to_has_no_notice(cliente, workspace):
    avisos.caminho(workspace).unlink()
    assert cliente.get(ROTA, auth=AUTH).json()["avisos"] == []


def test_a_pending_notice_comes_with_its_check_count_and_date(cliente, workspace):
    falha = {"kind": "run", "key": "failed", "tasks": "fetch, transform", "date": "2026-01-16"}
    _gravar(workspace, json.dumps(DADO), json.dumps(falha))
    r = cliente.get(ROTA, auth=AUTH)
    assert (r.status_code, r.json()["avisos"]) == (200, [DADO, falha])


# Only the fields of a notice leave the server: whatever else a line carries stays in the file.
def test_a_field_that_is_not_of_a_notice_never_leaves(cliente, workspace):
    _gravar(workspace, json.dumps({**DADO, "keys": ["id-falso"], "amount": VALOR_FALSO, "count": 3}))
    r = cliente.get(ROTA, auth=AUTH)
    assert r.json()["avisos"] == [DADO]
    assert VALOR_FALSO not in r.text
    assert "id-falso" not in r.text


@pytest.mark.parametrize("linha", ["", '{"kind": "da', "[1]", '{"key": "sem kind"}', '{"kind": 1, "key": "k"}',
                                   "\x00\x00"])
def test_a_line_that_is_not_a_notice_is_left_out(cliente, workspace, linha):
    _gravar(workspace, linha, json.dumps(DADO))
    assert cliente.get(ROTA, auth=AUTH).json()["avisos"] == [DADO]


# A count that is not a whole number (a value of the data would be one) is not handed out.
@pytest.mark.parametrize("contagem", [VALOR_FALSO, 12.5, True, None])
def test_a_count_that_is_not_a_whole_number_is_left_out(cliente, workspace, contagem):
    _gravar(workspace, json.dumps({**DADO, "count": contagem}))
    (aviso,) = cliente.get(ROTA, auth=AUTH).json()["avisos"]
    assert "count" not in aviso


def test_the_server_never_writes_the_file(cliente, workspace):
    _gravar(workspace, json.dumps(DADO), "lixo")
    antes = avisos.caminho(workspace).read_bytes()
    cliente.get(ROTA, auth=AUTH)
    assert avisos.caminho(workspace).read_bytes() == antes


# --- the last good run (df-8x0m.23.69) ----------------------------------------------------------

def _gravar_boa(workspace, conteudo: bytes) -> None:
    avisos.caminho(workspace, avisos.ULTIMA_BOA).write_bytes(conteudo)


# The demo run ended well and recorded when: the route hands that instant out, with its time zone.
def test_the_route_returns_when_the_last_good_run_ended(cliente, workspace):
    gravado = json.loads(avisos.caminho(workspace, avisos.ULTIMA_BOA).read_text(encoding="utf-8"))["finished_at"]
    r = cliente.get(ROTA, auth=AUTH)
    assert r.json()["ultima_rodada_boa"] == gravado
    assert datetime.fromisoformat(gravado).utcoffset() is not None


def test_a_recorded_instant_comes_as_it_was_written(cliente, workspace):
    _gravar_boa(workspace, b'{"finished_at": "2026-01-15T09:03:11+00:00"}\n')
    assert cliente.get(ROTA, auth=AUTH).json()["ultima_rodada_boa"] == "2026-01-15T09:03:11+00:00"


def test_without_a_recorded_good_run_it_is_null(cliente, workspace):
    avisos.caminho(workspace, avisos.ULTIMA_BOA).unlink()
    r = cliente.get(ROTA, auth=AUTH)
    assert (r.status_code, r.json()["ultima_rodada_boa"]) == (200, None)


# What is not an instant with a time zone is not handed out: the screen would count days from it.
@pytest.mark.parametrize("conteudo", [b"", b"lixo", b"[1]", b"{}", b'{"finished_at": 5}', b'{"finished_at": "ontem"}',
                                      b'{"finished_at": "2026-01-15T09:03:11"}', b"\xff\xfe"])
def test_a_file_that_holds_no_instant_is_null(cliente, workspace, conteudo):
    _gravar_boa(workspace, conteudo)
    r = cliente.get(ROTA, auth=AUTH)
    assert (r.status_code, r.json()["ultima_rodada_boa"]) == (200, None)


# On Windows the read fails while the pipeline moves a new file onto this one: the notices still go out.
def test_a_good_run_file_that_cannot_be_read_now_is_null_and_the_notices_come(cliente, workspace, monkeypatch):
    _gravar(workspace, json.dumps(DADO))
    ler = Path.read_text

    def preso(self, *args, **kwargs):
        if self.name == avisos.ULTIMA_BOA:
            raise PermissionError(13, "em uso por outro processo")
        return ler(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", preso)
    r = cliente.get(ROTA, auth=AUTH)
    assert (r.status_code, r.json()) == (200, {"avisos": [DADO], "ultima_rodada_boa": None})


def test_without_a_session_it_is_401_and_without_the_module_403(cliente):
    assert cliente.get(ROTA).status_code == 401
    assert cliente.get(ROTA, auth=BETO).status_code == 403
