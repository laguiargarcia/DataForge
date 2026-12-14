"""scripts/beads/fechar.py (df-9s6fw): closing a bead in one command. It checks with check.py's own
rules before writing anything, adds each label in a call of its own, and closes. bd is faked, except
in the end-to-end tests at the bottom (skipped where bd is not installed, as in CI)."""

import importlib.util
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest
from hypothesis import given, strategies as st

from tests.sessions_repo import HAS_BD, bd_init, bd_json, make_repo

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts" / "beads"
SCRIPT = SCRIPTS / "fechar.py"
_spec = importlib.util.spec_from_file_location("bead_fechar", SCRIPT)
fechar = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fechar)
check = fechar.check

NEW = "2026-11-20T10:00:00Z"
NOTE = ["--conferi", "os testes", "--nao-conferi", "nada", "--assumi", "bd 1.0.3"]


def issue(bead="df-t", kind="task", labels=("vol:1", "inc:2", "origem:descoberto", "c4:transversal")):
    return {"id": bead, "issue_type": kind, "labels": list(labels), "created_at": NEW}


class FakeBd:
    error = 'no issue found matching "df-nope"'

    def __init__(self, *issues):
        self.issues = {i["id"]: i for i in issues}

    def show(self, bead):
        return self.issues.get(bead)

    def missing(self):
        return True

    def exists(self, bead):
        return bead in self.issues


@pytest.fixture
def run(monkeypatch, tmp_path, capsys):
    """fechar.main over a faked bd: returns (exit, stdout, the bd calls that write)."""
    writes = []

    def fake_run(argv, **_kw):
        writes.append(argv[1:])
        return subprocess.CompletedProcess(argv, 0, "✓ Closed\n", "")

    def go(issue_, *argv):
        monkeypatch.setattr(check, "Bd", lambda _cwd: FakeBd(issue_, issue("df-src")))
        monkeypatch.setattr(check, "model_on_main", lambda _repo: None)
        monkeypatch.setattr(check, "changed_files", lambda _repo, _bead: set())
        monkeypatch.setattr(fechar.subprocess, "run", fake_run)
        monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
        code = fechar.main([issue_["id"], *argv])
        return code, capsys.readouterr().out, writes

    return go


def test_missing_flags_are_listed_with_their_values_and_nothing_is_written(run):
    code, out, writes = run(issue())
    assert code == 1
    assert writes == []
    assert "--vol-real: `vol-real:` — quanto trabalho deu de fato. Valores: 1, 2, 3." in out
    assert "--inc-real:" in out
    assert "--conferi, --nao-conferi, --assumi:" in out
    assert "bd label add" not in out  # the flag is the fix, not bd


def test_a_bug_is_asked_for_every_bug_label(run):
    code, out, writes = run(issue("df-b", "bug"), "--vol-real", "1", "--inc-real", "1", *NOTE)
    assert code == 1
    assert writes == []
    for flag in ("--camada", "--erro", "--achado-por", "--furo-de"):
        assert f"- {flag}: " in out


def test_a_furo_de_that_is_no_bead_is_refused_as_a_flag(run):
    bug = ["--camada", "teste", "--erro", "dados", "--achado-por", "revisao"]
    code, out, _ = run(issue("df-b", "bug"), "--vol-real", "1", "--inc-real", "1", *bug, "--furo-de", "df-nope", *NOTE)
    assert code == 1
    assert "- --furo-de: `furo-de:df-nope` não é um bead existente" in out


def test_a_complete_close_adds_each_new_label_alone_then_closes(run):
    task = issue(labels=("vol:1", "inc:2", "origem:descoberto", "c4:transversal", "inc-real:2"))
    code, _, writes = run(task, "--vol-real", "1", "--inc-real", "2", "--motivo", "Feito.", *NOTE)
    assert code == 0
    reason = "Feito. Conferi: os testes Não conferi: nada Assumi: bd 1.0.3"
    assert writes == [["label", "add", "--", "df-t", "vol-real:1"], ["close", f"--reason={reason}", "--", "df-t"]]


def test_a_bug_closed_by_it_passes_the_check(run):
    bug = ["--camada", "teste", "--erro", "dados", "--achado-por", "revisao", "--furo-de", "df-src",
           "--etapa", "revisao"]
    code, _, writes = run(issue("df-b", "bug"), "--vol-real", "1", "--inc-real", "1", *bug, *NOTE)
    assert code == 0
    added = {w[-1] for w in writes if w[:2] == ["label", "add"]}
    reason = writes[-1][1].removeprefix("--reason=")
    assert check.close_problems(issue("df-b", "bug"), reason, added, lambda b: b == "df-src", lambda _b: []) == []


def test_dry_run_writes_nothing(run):
    code, out, writes = run(issue(), "--vol-real", "1", "--inc-real", "2", *NOTE, "--dry-run")
    assert code == 0
    assert writes == []
    assert "vol-real:1" in out


def test_an_epic_closes_with_just_a_motivo_but_never_without_one(run):
    assert run(issue("df-e", "epic"), "--motivo", "Filhos fechados.")[0] == 0
    code, out, _ = run(issue("df-e", "epic"))
    assert code == 1
    assert "--motivo" in out


def test_an_unknown_bead_writes_nothing(run, capsys):
    _, _, writes = run(issue(), "--vol-real", "1")
    assert fechar.main(["df-nope", *NOTE]) == 2
    assert writes == []
    assert "df-nope não existe" in capsys.readouterr().err


class SlowBd(FakeBd):
    """A bd that times out the first `fails` reads (df-qze4k)."""

    error = "o bd demorou mais de 20 s"

    def __init__(self, fails, *issues):
        super().__init__(*issues)
        self.fails = fails
        self.reads = 0

    def show(self, bead):
        self.reads += 1
        return None if self.reads <= self.fails else super().show(bead)

    def missing(self):
        return False


def test_a_bd_that_times_out_once_is_asked_again(monkeypatch):
    monkeypatch.setattr(check, "Bd", lambda _cwd: SlowBd(1, issue()))
    monkeypatch.setattr(check, "model_on_main", lambda _repo: None)
    monkeypatch.setattr(check, "changed_files", lambda _repo, _bead: set())
    assert fechar.main(["df-t", "--vol-real", "1", "--inc-real", "2", "--dry-run", *NOTE]) == 0


def test_a_bd_that_keeps_timing_out_is_named_not_called_a_missing_bead(monkeypatch, capsys):
    bd = SlowBd(2, issue())
    monkeypatch.setattr(check, "Bd", lambda _cwd: bd)
    assert fechar.main(["df-t", *NOTE]) == 2
    err = capsys.readouterr().err
    assert "df-t não foi lido: o bd demorou mais de 20 s" in err
    assert "não existe" not in err
    assert bd.reads == 2


def test_a_bad_value_is_refused_by_the_parser():
    with pytest.raises(SystemExit):
        fechar.parse(["df-t", "--vol-real", "4"])


def test_a_placeholder_left_from_the_suggested_line_is_refused(run):
    code, out, writes = run(issue(), "--vol-real", "1", "--inc-real", "2", "--conferi", "<texto>",
                            "--nao-conferi", "nada", "--assumi", "x", "--erro", "<valor>")
    assert code == 1
    assert writes == []
    assert "--conferi: troque o `<...>`" in out
    assert "--erro: troque o `<...>`" in out


def test_a_label_the_bead_has_with_another_value_is_refused(run):
    bug = issue("df-b", "bug", ("vol:1", "inc:1", "origem:defeito", "c4:transversal", "camada:gui"))
    flags = ["--camada", "teste", "--erro", "dados", "--achado-por", "revisao", "--furo-de", "nenhum"]
    code, out, writes = run(bug, "--vol-real", "1", "--inc-real", "1", *flags, *NOTE)
    assert code == 1
    assert writes == []
    assert "`bd label remove df-b camada:gui`" in out


def test_a_failed_label_add_stops_before_the_close(run, monkeypatch):
    def failing(argv, **_kw):
        return subprocess.CompletedProcess(argv, 1, "", "erro do bd")

    code, _, _ = run(issue(), "--vol-real", "1", "--inc-real", "2", *NOTE)
    assert code == 0  # the fixture's bd works; now one that fails
    calls = []
    monkeypatch.setattr(fechar.subprocess, "run", lambda argv, **kw: calls.append(argv[1:]) or failing(argv))
    assert fechar.main(["df-t", "--vol-real", "1", "--inc-real", "2", *NOTE]) == 1
    assert calls == [["label", "add", "--", "df-t", "vol-real:1"]]


def test_a_failed_close_returns_its_exit(run, monkeypatch):
    run(issue(labels=("vol:1", "inc:2", "origem:descoberto", "c4:transversal", "vol-real:1", "inc-real:2")))
    monkeypatch.setattr(fechar.subprocess, "run", lambda argv, **_kw: subprocess.CompletedProcess(argv, 3, "", "pinned"))
    assert fechar.main(["df-t", "--vol-real", "1", "--inc-real", "2", *NOTE]) == 3


# --------------------------------------------------------------------------- check.py's side


TEXT = st.text(st.characters(whitelist_categories=("L", "N", "Zs"), blacklist_characters="ãÃ"), max_size=30)


@given(TEXT, st.fixed_dictionaries({k: TEXT for k in check.REASON_PARTS}))
def test_reason_parts_reads_back_what_reason_text_writes(motivo, parts):
    words = " ".join([motivo, *parts.values()]).lower()
    if any(w in words for w in ("conferi", "assumi", "servido")):
        return  # a mark inside a part's text is a mark, by design
    read = check.reason_parts(check.reason_text(motivo, parts))
    assert read.get("motivo", "") == motivo.strip()
    assert {k: read.get(k, "") for k in parts} == {k: v.strip() for k, v in parts.items()}


def test_the_refusal_of_a_close_hands_the_fechar_line_with_the_values_written_in_the_reason():
    gaps = check.close_problems(issue(), "Feito. vol-real:2 inc-real:1 Conferi: x Não conferi: y", (),
                                lambda _b: False, lambda _b: [])
    assert "escrito no texto do `--reason` não conta: é etiqueta" in gaps[0]
    line = check.fechar_line("df-t", "Feito. vol-real:2 inc-real:1 Conferi: x Não conferi: y", gaps)
    assert line == ("python3 scripts/beads/fechar.py df-t --vol-real 2 --inc-real 1 --motivo Feito. "
                    "--conferi x --nao-conferi y --assumi '<texto>'")
    assert fechar.parse(shlex.split(line)[2:]).vol_real == "2"


@pytest.mark.parametrize(("reason", "motivo"), [
    ("Corrige a mensagem de erro: agora diz o bead. vol-real:2", "Corrige a mensagem de erro: agora diz o bead."),
    ("Ajusta a camada: teste nova. vol-real:2", "Ajusta a camada: teste nova."),
    ("Feito (vol-real: 2, inc-real:3).", "Feito (, inc-real:3)."),
])
def test_the_fechar_line_keeps_the_prose_and_takes_only_the_values_of_its_gaps(reason, motivo):
    line = check.fechar_line("df-t", reason, ["`vol-real:` — quanto trabalho deu de fato."])
    args = fechar.parse(shlex.split(line)[2:])
    assert args.motivo == motivo
    assert args.vol_real == "2"
    assert args.camada is None


def test_a_free_label_is_never_read_from_the_prose():
    line = check.fechar_line("df-b", "erro: dados ruins no parser", ["`erro:` — o tipo do erro. Valor livre."])
    args = fechar.parse(shlex.split(line)[2:])
    assert args.erro == "<valor>"
    assert args.motivo == "erro: dados ruins no parser"


def test_no_fechar_line_when_no_gap_is_its_to_fill():
    assert check.fechar_line("df-t", "x", ["o alvo da arquitetura no origin/main ainda marca este bead"]) is None


def test_the_hook_reads_fechar_text_flags_as_text():
    """A reason that cites `bd close` in a flag of fechar.py is text, not a hidden bd call."""
    for python in ("python3", ".venv/bin/python3"):
        line = f"{python} scripts/beads/fechar.py df-t --conferi 'rodei bd close no repo de teste' --vol-real 1"
        assert [s for s in check.read_line(line) if s.kind == "refuse"] == []


# --------------------------------------------------------------------------- end to end, with bd


@pytest.fixture
def bdrepo(tmp_path):
    if not HAS_BD:
        pytest.skip("needs the bd CLI (not installed in CI)")
    repo = make_repo(tmp_path)
    bd_init(repo)
    return repo


def test_end_to_end_a_bug_is_labelled_and_closed(bdrepo):
    bead = bd_json(bdrepo, "create", "Um bug", "-t", "bug", "-l", "vol:1,inc:1,origem:defeito,c4:transversal")["id"]
    argv = [sys.executable, str(SCRIPT), bead, "--vol-real", "1", "--inc-real", "2", "--camada", "teste",
            "--erro", "dados", "--achado-por", "revisao", "--furo-de", "nenhum", "--motivo", "Corrigido.", *NOTE]
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(bdrepo)}
    r = subprocess.run(argv, cwd=bdrepo, capture_output=True, text=True, env=env, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    shown = bd_json(bdrepo, "show", bead)[0]
    assert shown["status"] == "closed"
    assert {"vol-real:1", "inc-real:2", "camada:teste", "erro:dados", "furo-de:nenhum"} <= set(shown["labels"])
    hook = subprocess.run([sys.executable, str(SCRIPTS / "check.py"), "close", bead, "--reason", shown["close_reason"]],
                          cwd=bdrepo, capture_output=True, text=True, env=env, check=False)
    assert hook.stdout.strip() == "ok", hook.stdout
