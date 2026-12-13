"""Tests for scripts/quality/docs_parados.py: the gate warns, never fails, on a doc line citing a changed symbol."""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "scripts" / "quality" / "docs_parados.py"
_spec = importlib.util.spec_from_file_location("docs_parados", SRC)
dp = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = dp
_spec.loader.exec_module(dp)


def git(root, *args):
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def doc(root, name, code, status="pronto", body=""):
    f = root / "docs" / name
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f"---\ntopic: T\nread_when: W\ncode: [{', '.join(code)}]\nstatus: {status}\n---\n\n# T\n{body}",
                 encoding="utf-8")


RUN = """def rodar():
    return 1


def parar():
    return 0


class Motor:
    def ligar(self):
        return 1

    def desligar(self):
        return 0
"""

# docs/x.md: line 10 cites rodar, 12 parar, 14 the class, 16 a bare ::rodar after its file.
X = """
`pkg/run.py::rodar` starts it.

`pkg/run.py::parar` stops it.

`pkg/run.py::Motor` runs it.

In `pkg/run.py`, the job goes through ::rodar.
"""


@pytest.fixture
def repo(tmp_path):
    """A repo whose main has docs and code; HEAD is a branch, `main` stands in for origin/main."""
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.email", "t@example.com")
    git(tmp_path, "config", "user.name", "t")
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "run.py").write_text(RUN, encoding="utf-8")
    doc(tmp_path, "x.md", ["pkg"], body=X)
    doc(tmp_path, "caixas/motor.md", ["pkg"], status="esboço")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    git(tmp_path, "checkout", "-qb", "feat")
    return tmp_path


def edit(repo, old, new, path="pkg/run.py"):
    f = repo / path
    f.write_text(f.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")


def warnings(repo):
    return [line for line in dp.relatorio(repo, "main").linhas if line.startswith("warning:")]


def warned(repo):
    return [line.split()[1] for line in warnings(repo)]


def test_changed_body_warns_doc_line_and_symbol(repo):
    edit(repo, "return 1\n\n\ndef parar", "return 2\n\n\ndef parar")
    assert "warning: docs/x.md:10 cites pkg/run.py::rodar, which this branch changed: read the sentence" \
        in warnings(repo)


def test_untouched_symbol_of_the_same_file_does_not_warn(repo):
    edit(repo, "return 1\n\n\ndef parar", "return 2\n\n\ndef parar")
    assert "docs/x.md:12" not in warned(repo)
    assert "docs/x.md:14" not in warned(repo)


def test_bare_symbol_citation_warns(repo):
    edit(repo, "return 1\n\n\ndef parar", "return 2\n\n\ndef parar")
    assert warned(repo) == ["docs/x.md:10", "docs/x.md:16"]


def test_class_warns_when_one_of_its_methods_changed(repo):
    edit(repo, "desligar(self):\n        return 0", "desligar(self):\n        return -1")
    assert warned(repo) == ["docs/x.md:14"]


def test_symbol_that_only_moved_down_does_not_warn(repo):
    edit(repo, "def rodar", "X = 1\n\n\ndef rodar")
    assert warnings(repo) == []


def test_removed_symbol_warns(repo):
    edit(repo, "def parar():\n    return 0\n", "")
    assert warned(repo) == ["docs/x.md:12"]


def test_no_warning_when_the_citing_doc_line_changed_too(repo):
    edit(repo, "return 1\n\n\ndef parar", "return 2\n\n\ndef parar")
    edit(repo, "starts it.", "starts it, now with 2.", path="docs/x.md")
    git(repo, "commit", "-qam", "both")
    assert warned(repo) == ["docs/x.md:16"]


def test_other_lines_of_a_changed_doc_still_warn(repo):
    edit(repo, "return 1\n\n\ndef parar", "return 2\n\n\ndef parar")
    edit(repo, "stops it.", "stops it for good.", path="docs/x.md")
    assert warned(repo) == ["docs/x.md:10", "docs/x.md:16"]


def test_untracked_doc_does_not_warn(repo):
    doc(repo, "novo.md", ["pkg"], body="\n`pkg/run.py::rodar` again.\n")
    edit(repo, "return 1\n\n\ndef parar", "return 2\n\n\ndef parar")
    assert "docs/novo.md:10" not in warned(repo)
    assert "docs/x.md:10" in warned(repo)


def test_new_file_and_unreadable_kinds_do_not_warn(repo):
    (repo / "pkg" / "novo.py").write_text("def f():\n    pass\n", encoding="utf-8")
    (repo / "pkg" / "notas.txt").write_text("x\n", encoding="utf-8")
    assert warnings(repo) == []


def test_file_that_does_not_parse_is_left_out(repo):
    edit(repo, "def rodar():", "def rodar(:")
    assert warnings(repo) == []


def test_yaml_parent_key_warns_when_a_child_changed(repo):
    (repo / "pkg" / "job.yaml").write_text("retry:\n  max: 3\nname: j\n", encoding="utf-8")
    doc(repo, "job.md", ["pkg"], body="\n`pkg/job.yaml::retry` and `pkg/job.yaml::name`.\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "yaml")
    git(repo, "checkout", "-q", "-B", "main")
    git(repo, "checkout", "-qb", "feat2")
    edit(repo, "max: 3", "max: 4", path="pkg/job.yaml")
    assert warnings(repo) == ["warning: docs/job.md:10 cites pkg/job.yaml::retry, which this branch changed: "
                              "read the sentence"]


@pytest.mark.parametrize(("arquivo", "texto", "esperado"), [
    ("a.c4", "model {\n  s = sistema 'S' {\n    c = componente 'C' {\n    }\n  }\n  s -> c\n}\n",
     {"s": "  s = sistema 'S' {\n    c = componente 'C' {\n    }\n  }", "s.c": "    c = componente 'C' {\n    }",
      "c": "    c = componente 'C' {\n    }", "s->c": "  s -> c"}),
    ("a.toml", "x = 1\n[t.a]\nk = 2\n\n[t.b]\nj = 3\n",
     {"x": "x = 1", "t": "[t.a]\nk = 2\n[t.b]\nj = 3", "t.a": "[t.a]\nk = 2", "k": "k = 2", "t.a.k": "k = 2",
      "t.b": "[t.b]\nj = 3", "j": "j = 3", "t.b.j": "j = 3"}),
    ("a.ts", "export function f() {\n  return 1\n}\nconst x = 1\nexport { x as y }\n",
     {"f": "export function f() {\n  return 1\n}", "x": "const x = 1\nexport { x as y }", "y": "export { x as y }"}),
    ("a.txt", "x = 1\n", {}),
])
def test_what_each_kind_of_file_spans(arquivo, texto, esperado):
    assert dp.docs.textos_simbolos(arquivo, texto) == esperado


def commit_main(repo, files):
    """Add `files` ({path: text}) to main and start a new branch from it."""
    for path, text in files.items():
        f = repo / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "more")
    git(repo, "checkout", "-q", "-B", "main")
    git(repo, "checkout", "-qb", "feat2")


def test_short_c4_arrow_warns_through_its_full_ends(repo):
    commit_main(repo, {"pkg/m.c4": "model {\n  s = sistema 'S' {\n    a = componente 'A'\n    b = componente 'B'\n  }\n"
                                   "  s.a -> s.b\n}\n",
                       "docs/m.md": "---\ncode: [pkg]\nstatus: pronto\n---\n`pkg/m.c4::a->b` reads.\n"})
    edit(repo, "s.a -> s.b", "s.a -[leitura]-> s.b", path="pkg/m.c4")
    assert warned(repo) == ["docs/m.md:5"]


def test_changed_decorator_warns(repo):
    commit_main(repo, {"pkg/d.py": "@um\ndef f():\n    pass\n",
                       "docs/d.md": "---\ncode: [pkg]\nstatus: pronto\n---\n`pkg/d.py::f` runs.\n"})
    edit(repo, "@um", "@dois", path="pkg/d.py")
    assert warned(repo) == ["docs/d.md:5"]


def test_later_line_of_a_multiline_assignment_warns(repo):
    commit_main(repo, {"pkg/a.py": "X = [\n    1,\n    2,\n]\n",
                       "docs/a.md": "---\ncode: [pkg]\nstatus: pronto\n---\n`pkg/a.py::X` lists.\n"})
    edit(repo, "2,", "3,", path="pkg/a.py")
    assert warned(repo) == ["docs/a.md:5"]


def test_line_separator_above_the_symbol_keeps_its_span(repo):
    commit_main(repo, {"pkg/s.py": 'S = "a\u2028b"\n\n\ndef f():\n    return 1\n',
                       "docs/s.md": "---\ncode: [pkg]\nstatus: pronto\n---\n`pkg/s.py::f` returns.\n"})
    edit(repo, "return 1", "return 2", path="pkg/s.py")
    assert warned(repo) == ["docs/s.md:5"]


def test_same_citation_twice_on_a_line_warns_once(repo):
    commit_main(repo, {"docs/t.md": "---\ncode: [pkg]\nstatus: pronto\n---\n`pkg/run.py::parar`, again `pkg/run.py::parar`.\n"})
    edit(repo, "def parar():\n    return 0", "def parar():\n    return 9")
    assert warned(repo) == ["docs/t.md:5", "docs/x.md:12"]


def test_cited_file_deleted_in_the_branch_warns_its_citations(repo):
    (repo / "pkg" / "run.py").unlink()
    assert warned(repo) == ["docs/x.md:10", "docs/x.md:12", "docs/x.md:14", "docs/x.md:16"]


def test_moved_doc_still_warns_and_counts_nothing_as_updated(repo):
    """A doc moved with git mv, its text as it was, is no new doc (df-3lkhv)."""
    git(repo, "mv", "docs/x.md", "docs/y.md")
    edit(repo, "return 1\n\n\ndef parar", "return 2\n\n\ndef parar")
    assert warned(repo) == ["docs/y.md:10", "docs/y.md:16"]
    assert dp.relatorio(repo, "main").mexidas == 0
    git(repo, "commit", "-qam", "moved")
    assert warned(repo) == ["docs/y.md:10", "docs/y.md:16"]


def test_moved_doc_counts_only_the_lines_it_changed(repo):
    git(repo, "mv", "docs/x.md", "docs/y.md")
    edit(repo, "return 1\n\n\ndef parar", "return 2\n\n\ndef parar")
    edit(repo, "starts it.", "starts it, now with 2.", path="docs/y.md")
    r = dp.relatorio(repo, "main")
    assert warned(repo) == ["docs/y.md:16"]
    assert (r.a_ler, r.mexidas) == (1, 1)


def test_doc_whose_mode_only_changed_still_warns(repo):
    (repo / "docs" / "x.md").chmod(0o755)
    edit(repo, "return 1\n\n\ndef parar", "return 2\n\n\ndef parar")
    assert warned(repo) == ["docs/x.md:10", "docs/x.md:16"]


def test_counts_citations_to_read_and_updated(repo):
    edit(repo, "return 1\n\n\ndef parar", "return 2\n\n\ndef parar")
    edit(repo, "starts it.", "starts it, now with 2.", path="docs/x.md")
    r = dp.relatorio(repo, "main")
    assert (r.a_ler, r.mexidas) == (1, 1)


def test_sketch_count_shown(repo):
    assert dp.relatorio(repo, "main").linhas[0] == "docs: 1 of 2 in sketch (status esboço)"


def test_no_merge_base_skips(repo):
    assert "stale-doc check skipped" in dp.relatorio(repo, "nope").linhas[-1]


def load_gate(repo, monkeypatch):
    gate_spec = importlib.util.spec_from_file_location("quality_gate_dp", SRC.parent / "gate.py")
    gate = importlib.util.module_from_spec(gate_spec)
    sys.modules[gate_spec.name] = gate
    gate_spec.loader.exec_module(gate)
    monkeypatch.setattr(gate, "ROOT", repo)
    monkeypatch.setattr(gate, "_check_tool_versions", lambda: None)
    monkeypatch.setattr(gate, "_judge", lambda paths, full: ([], {}, [], []))
    monkeypatch.setattr(dp, "BASE", "main")
    monkeypatch.setitem(sys.modules, "docs_parados", dp)
    return gate


def test_gate_check_exits_zero_with_warning(repo, monkeypatch, capsys):
    gate = load_gate(repo, monkeypatch)
    edit(repo, "return 1\n\n\ndef parar", "return 2\n\n\ndef parar")
    assert gate.check([], None, full=False) == 0
    out = capsys.readouterr().out
    assert "warning: docs/x.md:10 cites pkg/run.py::rodar, which this branch changed" in out
    assert "none new; 2 doc citations to read, 0 updated, 2 docs to review)" in out


def test_gate_final_line_says_one_citation(repo, monkeypatch, capsys):
    gate = load_gate(repo, monkeypatch)
    edit(repo, "desligar(self):\n        return 0", "desligar(self):\n        return -1")
    assert gate.check([], None, full=False) == 0
    assert "none new; 1 doc citation to read, 0 updated, 2 docs to review)" in capsys.readouterr().out


def test_gate_check_survives_a_failing_report(repo, monkeypatch, capsys):
    gate = load_gate(repo, monkeypatch)

    def boom(root, base=None):
        raise RuntimeError("kaput")

    monkeypatch.setattr(dp, "relatorio", boom)
    assert gate.check([], None, full=False) == 0
    out = capsys.readouterr().out
    assert "docs: stale-doc check failed: kaput" in out
    assert "quality gate: ok" in out


def test_the_citations_of_some_files_only(repo):
    """What the hook hands a session (df-k0gc3): the warnings about the files it edited, no others."""
    (repo / "pkg" / "outro.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    edit(repo, "return 1\n\n\ndef parar", "return 2\n\n\ndef parar")
    de_run = dp.citacoes_dos_arquivos(repo, ["pkg/run.py"], "main")
    assert [a.split()[1] for a in de_run] == ["docs/x.md:10", "docs/x.md:16"]
    assert dp.citacoes_dos_arquivos(repo, ["pkg/outro.py"], "main") == []
    assert dp.citacoes_dos_arquivos(repo, [], "main") == []
    assert dp.citacoes_dos_arquivos(repo, ["pkg/run.py"], "no-such-ref") == []


def reviews(repo):
    return [line for line in dp.relatorio(repo, "main").linhas if line.startswith("review:")]


def test_doc_covering_a_changed_file_is_named_for_review(repo):
    """df-quc8b: a doc that cites no symbol still describes the code its code: covers."""
    (repo / "pkg" / "novo.py").write_text("x = 1\n", encoding="utf-8")
    doc(repo, "outro.md", ["lib"])
    assert reviews(repo) == [
        "review: docs/caixas/motor.md covers 1 changed file (pkg/novo.py) and the branch left it as it was: "
        "does it still hold?",
        "review: docs/x.md covers 1 changed file (pkg/novo.py) and the branch left it as it was: does it still hold?",
    ]
    assert dp.relatorio(repo, "main").a_rever == 2


def test_doc_the_branch_changed_is_not_named(repo):
    edit(repo, "return 1\n\n\ndef parar", "return 2\n\n\ndef parar")
    edit(repo, "starts it.", "starts the job.", path="docs/x.md")
    assert [r.split()[1] for r in reviews(repo)] == ["docs/caixas/motor.md"]


def test_no_review_when_no_changed_file_is_covered(repo):
    (repo / "fora.py").write_text("x = 1\n", encoding="utf-8")
    assert reviews(repo) == []


def test_most_specific_first_and_the_rest_counted():
    fms = {"docs/largo.md": {"code": ["pkg"]}, "docs/fundo.md": {"code": ["pkg/a/b.py"]},
           "docs/meio.md": {"code": ["pkg/a", "lib"]}, "docs/so.md": {"code": "pkg/a/b.py"},
           "docs/sem.md": {"topic": "T"}}
    changed = {"pkg/a/b.py", "pkg/a/c.py", "pkg/d.py", "pkg/e.py"}
    linhas, n = dp.docs_a_rever(fms, changed, set(), limite=3)
    assert n == 4
    assert [line.split()[1] for line in linhas[:3]] == ["docs/fundo.md", "docs/so.md", "docs/largo.md"]
    assert linhas[3] == "review: and 1 less specific doc whose code: covers a changed file"
    largo = dp.docs_a_rever(fms, changed, set())[0][2]
    assert largo.startswith("review: docs/largo.md covers 4 changed files (pkg/a/b.py, pkg/a/c.py, pkg/d.py, +1)")
    assert [line.split()[1] for line in dp.docs_a_rever(fms, changed, {"docs/fundo.md", "docs/so.md"})[0]] == \
        ["docs/largo.md", "docs/meio.md"]


def test_a_doc_naming_the_file_outranks_a_deep_folder():
    """Specificity is measured against the changed file, not by how deep the code: path is."""
    fms = {"docs/pasta.md": {"code": ["w/x/y/z"]}, "docs/compat.md": {"code": ["c.py"]}}
    linhas, _ = dp.docs_a_rever(fms, {"w/x/y/z/s.py", "c.py"}, set(), limite=1)
    assert linhas[0].split()[1] == "docs/compat.md"


def test_doc_only_moved_is_still_named(repo):
    git(repo, "mv", "docs/x.md", "docs/y.md")
    edit(repo, "return 1\n\n\ndef parar", "return 2\n\n\ndef parar")
    assert [r.split()[1] for r in reviews(repo)] == ["docs/caixas/motor.md", "docs/y.md"]


def test_gate_check_names_the_docs_to_review_and_exits_zero(repo, monkeypatch, capsys):
    gate = load_gate(repo, monkeypatch)
    (repo / "pkg" / "novo.py").write_text("x = 1\n", encoding="utf-8")
    assert gate.check([], None, full=False) == 0
    out = capsys.readouterr().out
    assert "review: docs/x.md covers 1 changed file (pkg/novo.py)" in out
    assert "none new; 0 doc citations to read, 0 updated, 2 docs to review)" in out


def test_pr_mode_prints_the_docs_to_review(repo, monkeypatch, capsys):
    """`docs_parados.py --pr`: what the hook hands a session that has just opened its PR."""
    (repo / "pkg" / "novo.py").write_text("x = 1\n", encoding="utf-8")
    assert [r.split()[1] for r in dp.docs_do_pr(repo, "main")] == ["docs/caixas/motor.md", "docs/x.md"]
    assert dp.docs_do_pr(repo, "no-such-ref") == []
    monkeypatch.setattr(dp, "docs_do_pr", lambda root: ["review: docs/x.md covers 1 changed file"])
    dp.main(["--pr"])
    assert capsys.readouterr().out == "review: docs/x.md covers 1 changed file\n"
