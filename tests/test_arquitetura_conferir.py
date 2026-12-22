"""scripts/arquitetura/conferir.py: the one list of the C4 checks that the CI job `arquitetura` and
the pre-commit hook `arquitetura` run (df-ktv7a)."""

import importlib.util
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "arquitetura" / "conferir.py"
_spec = importlib.util.spec_from_file_location("arquitetura_conferir", SCRIPT)
conferir = importlib.util.module_from_spec(_spec)
sys.modules["arquitetura_conferir"] = conferir
_spec.loader.exec_module(conferir)

FALHA = ["-c", "raise SystemExit(1)"]
OK = ["-c", "pass"]


def test_every_step_names_a_script_of_the_repo():
    scripts = [next(a for a in argv if a.endswith(".py")) for _, argv, _ in conferir.PASSOS]
    assert [s for s in scripts if not (ROOT / s).is_file()] == []
    assert conferir.NPX.issubset(nome for nome, _, _ in conferir.PASSOS)


def test_docs_and_indice_run_without_site_packages():
    """-S: docs.py and indice_docs.py stay standard library only, as the CI steps that ran them asked."""
    assert {nome for nome, argv, _ in conferir.PASSOS if argv[0] == "-S"} == {"docs", "indice"}


def test_the_readme_lists_every_step_in_order_and_commands_md_only_points_to_it():
    """df-8ppz: one place lists the steps; docs/commands.md repeats none of them."""
    readme = (ROOT / "arquitetura" / "README.md").read_text(encoding="utf-8")
    bloco = readme.split("## Comandos", 1)[1].split("conferir.py [--gerar]", 1)[1].split("```", 1)[0]
    linhas = [re.match(r"#\s+(\S+)\s+(\S+)", linha) for linha in bloco.strip().splitlines()]
    passos = [(nome, Path(next(a for a in argv if a.endswith(".py"))).name) for nome, argv, _ in conferir.PASSOS]
    assert [(m[1], m[2].rstrip(":")) for m in linhas] == passos
    commands = (ROOT / "docs" / "commands.md").read_text(encoding="utf-8")
    section = commands.split("## Architecture drawings", 1)[1].split("\n## ", 1)[0]
    assert "arquitetura/README.md" in section
    assert "likec4@" not in section
    assert "scripts/arquitetura/" not in section
    assert "/tmp/" not in section


def test_every_step_runs_after_a_failure_and_each_failure_says_its_fix(capsys):
    passos = (("um", FALHA, "conserte um"), ("dois", OK, "-"), ("tres", FALHA, "conserte tres"))
    assert conferir.conferir([], passos) == 1
    out = capsys.readouterr().out
    assert [line for line in out.splitlines() if line.startswith("== ")] == ["== um", "== dois", "== tres"]
    assert "arquitetura: um falhou. Conserta: conserte um" in out
    assert "arquitetura: tres falhou. Conserta: conserte tres" in out
    assert out.splitlines()[-1] == "arquitetura: falhou em um, tres"   # the line the CI report shows


def test_all_steps_passing_exits_0(capsys):
    assert conferir.conferir([], (("um", OK, "-"),)) == 0
    assert capsys.readouterr().out.endswith("arquitetura: ok\n")


@pytest.mark.parametrize(("arquivos", "esperado"), [
    ([], 1),                                   # no files (CI, by hand): every step
    (["arquitetura/hoje.c4"], 1),
    (["ninho/coisa.py", "docs/x.md"], 0),      # nothing under arquitetura/: no npx export
])
def test_the_npx_step_runs_only_when_arquitetura_changed(arquivos, esperado, capsys):
    assert conferir.conferir(arquivos, (("modelo", FALHA, "-"),)) == esperado


@pytest.mark.parametrize(("arquivos", "modelo_gerar"), [
    ([], True),
    (["arquitetura/hoje.c4", "ninho/coisa.py"], True),
    (["arquitetura/modelo.json", "docs/x.md"], False),
])
def test_gerar_rewrites_the_model_only_for_a_c4_then_the_index_and_stages_both(monkeypatch, arquivos, modelo_gerar):
    chamadas = []
    monkeypatch.setattr(conferir.subprocess, "run",
                        lambda cmd, **_: chamadas.append(cmd) or subprocess.CompletedProcess(cmd, 0))
    assert conferir.gerar(arquivos) == 0
    nomes = [" ".join(c[1:]) for c in chamadas]
    assert nomes == ["scripts/arquitetura/modelo.py gerar"] * modelo_gerar + [
        "-S scripts/arquitetura/indice_docs.py gerar", "add arquitetura/modelo.json docs/INDEX.md"]


def test_gerar_stops_at_a_model_it_cannot_export(monkeypatch):
    chamadas = []
    monkeypatch.setattr(conferir.subprocess, "run",
                        lambda cmd, **_: chamadas.append(cmd) or subprocess.CompletedProcess(cmd, 1))
    assert conferir.main(["--gerar"]) == 1
    assert len(chamadas) == 1


@pytest.mark.parametrize("atrasado", [False, True])
def test_the_marcas_step_fails_when_only_today_changed(tmp_path, monkeypatch, capfd, atrasado):
    """df-rnomq: the versioned model passes; with a box more in today's model alone, the command fails
    and names it."""
    shutil.copytree(ROOT / "scripts" / "arquitetura", tmp_path / "scripts" / "arquitetura",
                    ignore=shutil.ignore_patterns("__pycache__"))
    modelo = json.loads((ROOT / "arquitetura" / "modelo.json").read_text(encoding="utf-8"))
    if atrasado:
        modelo["elements"].append({"id": "caixaHoje", "kind": "sistemaExterno", "title": "Caixa"})
    (tmp_path / "arquitetura").mkdir()
    (tmp_path / "arquitetura" / "modelo.json").write_text(json.dumps(modelo), encoding="utf-8")
    monkeypatch.setattr(conferir, "REPO", tmp_path)
    assert conferir.conferir([], [p for p in conferir.PASSOS if p[0] == "marcas"]) == atrasado
    assert ("caixaHoje: sistemaExterno de hoje sem par no alvo" in capfd.readouterr().out) == atrasado
