"""scripts/arquitetura/docs.py: every element of the C4 model links one doc under docs/ that exists
and has a front matter (topic, read_when, code, status), whose code: covers the element's codigo
(df-8x0m.23.39.1). `esbocar` links and sketches the elements without a doc."""

import copy
import shutil
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from scripts import finance_workspace
from scripts.arquitetura import docs, modelo

ROOT = Path(__file__).resolve().parents[1]
FRONT_KEYS = ("topic", "read_when", "code", "status")  # the keys every linked doc has
FM = "---\ntopic: Engine\nread_when: When working on it\ncode:\n  - pkg/engine.py\nstatus: pronto\n---\n\n# Engine\n"


def _element(id_, kind="componente", codigo=None, url=None, title="Caixa", **extra):
    links = [{"url": url, "title": "doc"}] if url else []
    metadata = {"codigo": codigo} if codigo is not None else {}
    return {"id": id_, "kind": kind, "title": title, "description": extra.get("description"),
            "technology": extra.get("technology"), "tags": [], "metadata": metadata, "links": links}


@pytest.fixture
def repo(tmp_path):
    """A fake repository: one code file and one doc with front matter."""
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "engine.py").write_text("", encoding="utf-8")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "engine.md").write_text(FM, encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)  # citations resolve to tracked files
    return tmp_path


def _model(*elements):
    return {"elements": list(elements)}


def _ok_model():
    return _model(_element("casaHoje.motorHoje", codigo=["pkg/engine.py"], url="../docs/engine.md"),
                  _element("casaAlvo.motorAlvo", codigo="pkg/engine.py", url="../docs/engine.md"))


def test_conferir_passes_on_the_committed_model():
    assert docs.conferir(modelo.load()) == []


def test_conferir_command_exits_0_on_the_committed_model():
    run = subprocess.run([sys.executable, "-S", str(ROOT / "scripts/arquitetura/docs.py"), "conferir"],
                         capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stdout + run.stderr


def test_conferir_command_exits_1_naming_the_element_on_a_failing_model(tmp_path):
    """The CLI on a copy of the scripts whose model has an element without a doc link."""
    shutil.copytree(ROOT / "scripts" / "arquitetura", tmp_path / "scripts" / "arquitetura",
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy2(ROOT / "scripts" / "finance_workspace.py", tmp_path / "scripts")
    (tmp_path / "arquitetura").mkdir()
    (tmp_path / "arquitetura" / "modelo.json").write_text(json.dumps(_model(_element("casaHoje.semDocHoje"))),
                                                          encoding="utf-8")
    run = subprocess.run([sys.executable, "-S", str(tmp_path / "scripts/arquitetura/docs.py"), "conferir"],
                         capture_output=True, text=True, check=False)
    assert run.returncode == 1, run.stdout + run.stderr
    assert "error: casaHoje.semDocHoje has no doc link" in run.stdout


def test_every_element_of_the_committed_model_has_a_doc():
    m = modelo.load()
    assert set(docs.docs_por_elemento(m)) == {e["id"] for e in m["elements"]}
    assert all(p.startswith("docs/") and (ROOT / p).is_file() for p in docs.docs_por_elemento(m).values())


def test_a_fake_model_that_is_fine_passes(repo):
    assert docs.conferir(_ok_model(), repo) == []


def test_an_element_without_its_link_fails_naming_it():
    m = copy.deepcopy(modelo.load())
    target = next(e for e in m["elements"] if e["id"] == "casaHoje.dataforgeHoje.motorHoje")
    target["links"] = []
    problems = docs.conferir(m)
    assert problems == ["error: casaHoje.dataforgeHoje.motorHoje has no doc link: add link "
                        "../docs/caixas/casa.dataforge.motor.md 'doc' to it "
                        "(python3 scripts/arquitetura/docs.py esbocar does it)"]


def test_a_link_with_another_title_is_not_the_doc(repo):
    m = _ok_model()
    m["elements"][0]["links"] = [{"url": "../docs/engine.md", "title": "e2e: x"}]
    assert [p for p in docs.conferir(m, repo) if "has no doc link" in p] == [
        "error: casaHoje.motorHoje has no doc link: add link ../docs/caixas/casa.motor.md 'doc' to it "
        "(python3 scripts/arquitetura/docs.py esbocar does it)"]


def test_a_link_to_a_missing_doc_fails_naming_the_element(repo):
    m = _ok_model()
    m["elements"][1]["links"][0]["url"] = "../docs/sumiu.md"
    assert docs.conferir(m, repo) == ["error: casaAlvo.motorAlvo: links docs/sumiu.md, which does not exist "
                                      "(python3 scripts/arquitetura/docs.py esbocar writes a sketch)"]


def test_a_link_to_a_doc_without_front_matter_fails_naming_the_element(repo):
    (repo / "docs" / "solto.md").write_text("# Solto\n\ntopic: not front matter\n", encoding="utf-8")
    m = _model(_element("casaHoje.soltoHoje", url="../docs/solto.md"))
    assert docs.conferir(m, repo) == ["error: casaHoje.soltoHoje: docs/solto.md has no front matter "
                                      "(--- on its first line; docs/documentation.md)"]


@pytest.mark.parametrize(("drop", "message"), [
    ("topic", "has no topic"),
    ("read_when", "has no read_when"),
    ("status", "has status (none), not one of esboço, pronto"),
])
def test_a_front_matter_without_a_key_fails(repo, drop, message):
    text = "".join(line + "\n" for line in FM.splitlines() if not line.startswith(f"{drop}:"))
    (repo / "docs" / "engine.md").write_text(text, encoding="utf-8")
    problems = docs.conferir(_ok_model(), repo)
    assert problems == [f"error: casaAlvo.motorAlvo, casaHoje.motorHoje: the front matter of docs/engine.md {message}"]


@pytest.mark.parametrize("bad", ["/etc/passwd", "../fora.py", "pkg/../../fora.py", "", "C:/fora.py", r"\\fora.py",
                                 r"pkg\\..\\fora.py"])
def test_a_code_path_outside_the_repo_or_empty_fails(repo, bad):
    (repo / "docs" / "engine.md").write_text(FM.replace("  - pkg/engine.py\n", f"  - pkg/engine.py\n  - {bad}\n"),
                                            encoding="utf-8")
    problems = docs.conferir(_ok_model(), repo)
    assert problems == [f"error: casaAlvo.motorAlvo, casaHoje.motorHoje: code: of docs/engine.md names {bad!r}, "
                        "not a path inside the repo"]


def test_a_front_matter_without_code_fails(repo):
    (repo / "docs" / "engine.md").write_text(FM.replace("code:\n  - pkg/engine.py\n", ""), encoding="utf-8")
    problems = docs.conferir(_model(_element("casaHoje.xHoje", url="../docs/engine.md")), repo)
    assert problems == ["error: casaHoje.xHoje: the front matter of docs/engine.md has no code: list"]


def test_an_unknown_status_fails(repo):
    (repo / "docs" / "engine.md").write_text(FM.replace("status: pronto", "status: rascunho"), encoding="utf-8")
    assert docs.conferir(_ok_model(), repo) == [
        "error: casaAlvo.motorAlvo, casaHoje.motorHoje: the front matter of docs/engine.md has status rascunho, "
        "not one of esboço, pronto"]


def test_code_that_lacks_a_codigo_path_fails_naming_element_and_path(repo):
    (repo / "pkg" / "dag.py").write_text("", encoding="utf-8")
    m = _ok_model()
    m["elements"][0]["metadata"]["codigo"] = ["pkg/engine.py", "pkg/dag.py"]
    assert docs.conferir(m, repo) == [
        "error: casaHoje.motorHoje: code: of docs/engine.md does not cover its codigo path pkg/dag.py"]


def test_a_folder_in_code_covers_the_files_under_it(repo):
    (repo / "docs" / "engine.md").write_text(FM.replace("  - pkg/engine.py", "  - pkg"), encoding="utf-8")
    assert docs.conferir(_ok_model(), repo) == []
    m = _ok_model()
    m["elements"][0]["metadata"]["codigo"] = ["pkgx/engine.py"]
    assert "does not cover its codigo path pkgx/engine.py" in docs.conferir(m, repo)[0]


def test_a_code_path_that_does_not_exist_fails(repo):
    (repo / "docs" / "engine.md").write_text(FM.replace("  - pkg/engine.py", "  - pkg/engine.py\n  - pkg/sumiu.py"),
                                             encoding="utf-8")
    assert docs.conferir(_ok_model(), repo) == [
        "error: casaAlvo.motorAlvo, casaHoje.motorHoje: code: of docs/engine.md names pkg/sumiu.py, which does not exist"]


@pytest.mark.parametrize("url", ["docs/engine.md", "../README.md", "../docs/engine.txt", "../docs/../x.md",
                                 "../docs/a//b.md", "../docs.md", "https://example.com/docs/x.md"])
def test_a_link_outside_docs_fails(repo, url):
    m = _model(_element("casaHoje.xHoje", url=url))
    assert docs.conferir(m, repo) == [f"error: casaHoje.xHoje: doc link {url!r} is not ../docs/<path>.md"]
    assert docs.docs_por_elemento(m) == {}


def test_two_doc_links_fail(repo):
    m = _ok_model()
    m["elements"][0]["links"].append({"url": "../docs/engine.md", "title": "doc"})
    assert docs.conferir(m, repo) == [
        "error: casaHoje.motorHoje has 2 doc links (../docs/engine.md, ../docs/engine.md): keep one"]


def test_a_sketch_no_element_links_fails(repo):
    (repo / "docs" / "caixas").mkdir()
    (repo / "docs" / "caixas" / "velha.md").write_text(FM, encoding="utf-8")
    assert docs.conferir(_ok_model(), repo) == [
        "error: docs/caixas/velha.md is linked by no element of the model: remove it"]


def test_a_broken_front_matter_fails_naming_the_element(repo):
    (repo / "docs" / "engine.md").write_text(FM.replace("status: pronto", "status:\n  nested: yes"), encoding="utf-8")
    problems = docs.conferir(_ok_model(), repo)
    assert len(problems) == 1
    assert problems[0].startswith("error: casaAlvo.motorAlvo, casaHoje.motorHoje: the front matter of docs/engine.md is broken")


def test_docs_por_elemento_maps_ids_to_repo_paths():
    assert docs.docs_por_elemento(_ok_model()) == {"casaHoje.motorHoje": "docs/engine.md",
                                                   "casaAlvo.motorAlvo": "docs/engine.md"}
    assert docs.docs_por_elemento()["casaHoje.dataforgeHoje.motorHoje"] == "docs/subsystems/engine.md"


def test_ler_front_matter_reads_the_flat_subset(tmp_path):
    doc = tmp_path / "x.md"
    doc.write_text(r"""---
topic: "Arquivos: o \"workspace\""
read_when: 'it''s here'
related_issues: [df-1, df-2]
quoted: ["a, b", 'c, d', e]
plain: valor # a comment
hash: a#b
empty: []
code:
- a/b.py
  - "c d"
status: esboço
# a comment

---
# Title
""", encoding="utf-8")
    assert docs.ler_front_matter(doc) == {"topic": 'Arquivos: o "workspace"', "read_when": "it's here",
                                          "related_issues": ["df-1", "df-2"], "empty": [],
                                          "quoted": ["a, b", "c, d", "e"], "plain": "valor", "hash": "a#b",
                                          "code": ["a/b.py", "c d"], "status": "esboço"}


@pytest.mark.parametrize("text", ["# Title\n", "", "\n---\ntopic: x\n---\n"])
def test_ler_front_matter_is_empty_without_one(tmp_path, text):
    doc = tmp_path / "x.md"
    doc.write_text(text, encoding="utf-8")
    assert docs.ler_front_matter(doc) == {}


@pytest.mark.parametrize("body", ["topic: x\n", "topic: x\nlist:\n  nested: y\n---\n",
                                  "l: [a\"b, c]\n---\n", "l: ['a, b]\n---\n", "l: [a,, b]\n---\n",
                                  "topic: a `type: b`\n---\n", "code:\n  - a: b\n---\n", "- item\n---\n",
                                  'topic: "open\n---\n', "topic: 'open\n---\n", "topic: '\n---\n"])
def test_ler_front_matter_refuses_what_is_not_the_subset(tmp_path, body):
    doc = tmp_path / "x.md"
    doc.write_text("---\n" + body, encoding="utf-8")
    with pytest.raises(ValueError, match=r"x\.md"):
        docs.ler_front_matter(doc)


def test_ler_front_matter_runs_under_python_s(tmp_path):
    """The bead hook (df-8x0m.23.40) runs python3 -S: no site-packages, so no yaml."""
    doc = tmp_path / "x.md"
    doc.write_text(FM.replace("Engine", "Motor de execução"), encoding="utf-8")
    script = tmp_path / "ler.py"
    script.write_text(f"import json, sys\nsys.path.insert(0, {str(ROOT / 'scripts')!r})\n"
                      "from arquitetura import docs\n"
                      "assert 'yaml' not in sys.modules\n"
                      f"print(json.dumps(docs.ler_front_matter({str(doc)!r}), ensure_ascii=False))\n"
                      "print(json.dumps(docs.docs_por_elemento()['casaHoje.dataforgeHoje.motorHoje']))\n",
                      encoding="utf-8")
    run = subprocess.run([sys.executable, "-S", str(script)], capture_output=True, text=True, encoding="utf-8",
                         check=True)
    fm, path = run.stdout.splitlines()
    assert json.loads(fm) == {"topic": "Motor de execução", "read_when": "When working on it",
                              "code": ["pkg/engine.py"], "status": "pronto"}
    assert json.loads(path) == "docs/subsystems/engine.md"


def test_every_linked_doc_renders_its_front_matter_as_yaml():
    """GitHub renders the front matter as YAML: each linked doc's block is valid YAML, and YAML reads
    the same values as the flat reader."""
    for path in sorted(set(docs.docs_por_elemento().values())):
        text = (ROOT / path).read_text(encoding="utf-8")
        assert text.startswith("---\n"), path
        block = text.split("\n---\n", 1)[0].removeprefix("---\n")
        as_yaml = yaml.safe_load(block)
        flat = docs.ler_front_matter(ROOT / path)
        assert {k: as_yaml[k] for k in FRONT_KEYS} == {k: flat[k] for k in FRONT_KEYS}, path


def test_every_doc_front_matter_reads_as_yaml_does():
    """Every docs/**/*.md that opens with ---, linked or not: the flat reader does not raise and reads
    the same keys and values as PyYAML."""
    for doc in sorted((ROOT / "docs").rglob("*.md")):
        text = doc.read_text(encoding="utf-8")
        if not text.startswith("---\n"):
            continue
        flat = docs.ler_front_matter(doc)
        as_yaml = yaml.safe_load(text.split("\n---\n", 1)[0].removeprefix("---\n"))
        plain = {k: str(v).lower() if isinstance(v, bool) else v for k, v in as_yaml.items()}  # `transversal: true`
        assert flat == {k: v if isinstance(v, (str, list)) else str(v) for k, v in plain.items()}, doc


C4 = """model {
  casaHoje = sistema 'Casa' {
    description 'A casa {com chaves}'
    motorHoje = componente 'Motor' {
      #muda
      description 'Roda'
      metadata {
        codigo ['pkg/engine.py']
      }
    }
  }
}
"""


def _esbocar_repo(repo):
    (repo / "arquitetura").mkdir()
    (repo / "arquitetura" / "x.c4").write_text(C4, encoding="utf-8")
    return _model(_element("casaHoje", kind="sistema", title="Casa", description="A casa"),
                  _element("casaHoje.motorHoje", codigo=["pkg/engine.py"], title="Motor", technology="Python",
                           description="Roda"),
                  _element("casaAlvo.motorAlvo", codigo=["pkg/engine.py"], title="Motor novo"),
                  _element("casaHoje.ligadoHoje", url="../docs/caixas/ligado.md", title="Ligado"))


def test_esbocar_links_and_sketches_and_is_idempotent(repo):
    m = _esbocar_repo(repo)
    messages = docs.esbocar(m, repo, repo / "arquitetura")
    assert messages == [
        "casaAlvo.motorAlvo: add `link ../docs/caixas/casa.motor.md 'doc'` to its body in arquitetura/ "
        "(its definition was found 0 times)",
        "casaHoje: linked docs/caixas/casa.md in x.c4",
        "casaHoje.motorHoje: linked docs/caixas/casa.motor.md in x.c4",
        "docs/caixas/casa.md: sketch written for casaHoje",
        "docs/caixas/casa.motor.md: sketch written for casaAlvo.motorAlvo, casaHoje.motorHoje",
        "docs/caixas/ligado.md: sketch written for casaHoje.ligadoHoje",
    ]
    c4 = (repo / "arquitetura" / "x.c4").read_text(encoding="utf-8")
    assert "  casaHoje = sistema 'Casa' {\n    link ../docs/caixas/casa.md 'doc'\n    description" in c4
    assert "      #muda\n      link ../docs/caixas/casa.motor.md 'doc'\n      description 'Roda'" in c4
    sketch = repo / "docs" / "caixas" / "casa.motor.md"
    fm = docs.ler_front_matter(sketch)
    assert fm.pop("gerado").startswith("sha256-")
    assert fm == {"topic": "Motor / Motor novo",
                  "read_when": "Working on the C4 box casaHoje.motorHoje, casaAlvo.motorAlvo or the code it covers",
                  "code": ["pkg/engine.py"], "status": "esboço"}
    assert "`casaHoje.motorHoje`: Roda" in sketch.read_text(encoding="utf-8")
    assert docs.ler_front_matter(repo / "docs" / "caixas" / "casa.md")["code"] == []
    snapshot = {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()}
    again = docs.esbocar(m, repo, repo / "arquitetura")  # the model is stale: the links are only in the .c4
    assert again[1:] == ["casaHoje: already linked in x.c4; run python3 scripts/arquitetura/modelo.py gerar",
                         "casaHoje.motorHoje: already linked in x.c4; run python3 scripts/arquitetura/modelo.py gerar"]
    assert {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()} == snapshot


@pytest.mark.parametrize(("messages", "steps"), [
    (["casaHoje.xHoje: linked to docs/caixas/casa.x.md in x.c4"], ["gerar", "esbocar", "gerar"]),
    (["docs/caixas/x.md: sketch written for x"], ["gerar", "esbocar"]),
    ([], ["gerar", "esbocar"]),
])
def test_esbocar_command_regenerates_the_model_before_and_after_a_new_link(messages, steps, monkeypatch):
    """df-gq2e5.4: esbocar reads modelo.json, and the link it writes must reach it, in one command."""
    done = []
    monkeypatch.setattr(docs.modelo, "main", lambda argv: done.append(argv[0]))
    monkeypatch.setattr(docs.modelo, "load", _model)
    monkeypatch.setattr(docs, "esbocar", lambda _m: done.append("esbocar") or messages)
    assert docs.main(["esbocar"]) == 0
    assert done == steps


def test_c4_mudou_only_for_a_new_link_or_a_hand_edit(repo):
    m = _esbocar_repo(repo)
    assert docs.c4_mudou(docs.esbocar(m, repo, repo / "arquitetura"))
    second = docs.esbocar(m, repo, repo / "arquitetura")
    assert not docs.c4_mudou([msg for msg in second if "add `link" not in msg])
    assert docs.c4_mudou(second)  # the element whose definition is not found still needs a hand edit
    assert not docs.c4_mudou(["docs/caixas/x.md: sketch written for x"])


def test_esbocar_sketches_pass_conferir(repo):
    m = _esbocar_repo(repo)
    docs.esbocar(m, repo, repo / "arquitetura")
    for element in m["elements"]:
        if not element["links"]:
            element["links"] = [{"url": "../" + docs._padrao(element["id"]), "title": "doc"}]
    assert docs.conferir(m, repo) == []


def test_esbocar_links_the_doc_of_the_twin(repo):
    (repo / "arquitetura").mkdir()
    (repo / "arquitetura" / "x.c4").write_text(C4, encoding="utf-8")
    m = _model(_element("casaHoje.motorHoje", codigo=["pkg/engine.py"], url="../docs/engine.md"),
               _element("casaHoje", kind="sistema", title="Casa"))
    m["elements"][0]["id"] = "casaAlvo.motorAlvo"  # the target's box links the doc; today's has none
    m["elements"].append(_element("casaHoje.motorHoje", codigo=["pkg/engine.py"]))
    messages = docs.esbocar(m, repo, repo / "arquitetura")
    assert "casaHoje.motorHoje: linked docs/engine.md in x.c4" in messages
    assert not (repo / "docs" / "caixas" / "casa.motor.md").exists()
    assert "link ../docs/engine.md 'doc'" in (repo / "arquitetura" / "x.c4").read_text(encoding="utf-8")


def test_esbocar_rewrites_the_twins_sketch_with_both_ids(repo):
    (repo / "arquitetura").mkdir()
    (repo / "arquitetura" / "x.c4").write_text(C4, encoding="utf-8")
    hoje = _element("casaHoje.motorHoje", codigo=["pkg/engine.py"], url="../docs/caixas/casa.motor.md", title="Motor")
    m = _model(hoje)
    docs.esbocar(m, repo, repo / "arquitetura")
    m["elements"].append(_element("casaAlvo.motorAlvo", codigo=["pkg/engine.py"], title="Motor novo"))
    messages = docs.esbocar(m, repo, repo / "arquitetura")
    assert messages[-1] == ("docs/caixas/casa.motor.md: sketch rewritten from the model for "
                            "casaAlvo.motorAlvo, casaHoje.motorHoje")
    assert docs.ler_front_matter(repo / "docs" / "caixas" / "casa.motor.md")["topic"] == "Motor / Motor novo"


def test_twins_with_different_docs_fall_back_to_the_sketch_path(repo):
    (repo / "arquitetura").mkdir()
    (repo / "arquitetura" / "x.c4").write_text(C4, encoding="utf-8")
    m = _model(_element("casaHoje.motorHoje", codigo=["pkg/engine.py"], url="../docs/engine.md"),
               _element("casaAlvo.motorAlvo", codigo=["pkg/engine.py"], url="../docs/caixas/outro.md"),
               _element("casaHoje", kind="sistema", title="Casa"))
    m["elements"][1]["id"] = "casaAlvo.motor"  # same piece (casa.motor), a third box without a doc below
    m["elements"].append(_element("casa.motorHoje", codigo=["pkg/engine.py"]))
    messages = docs.esbocar(m, repo, repo / "arquitetura")
    assert "casa.motorHoje: linked docs/caixas/casa.motor.md in x.c4" in messages
    assert (repo / "docs" / "caixas" / "casa.motor.md").exists()


def _sketched(repo):
    m = _model(_element("casaHoje.motorHoje", codigo=["pkg/engine.py"], url="../docs/caixas/casa.motor.md",
                        title="Motor", description="Roda"))
    docs.esbocar(m, repo, repo)
    return m, repo / "docs" / "caixas" / "casa.motor.md"


def test_esbocar_rewrites_an_untouched_sketch_when_the_model_changes(repo):
    m, sketch = _sketched(repo)
    m["elements"][0]["description"] = "Roda os jobs"
    assert docs.esbocar(m, repo, repo) == [
        "docs/caixas/casa.motor.md: sketch rewritten from the model for casaHoje.motorHoje"]
    text = sketch.read_text(encoding="utf-8")
    assert "`casaHoje.motorHoje`: Roda os jobs" in text
    assert docs._intocado(text)
    assert docs.esbocar(m, repo, repo) == []


@pytest.mark.parametrize("edit", [lambda t: t.replace("Roda", "Roda à mão"),
                                  lambda t: t + "\nNota escrita à mão.\n",
                                  lambda t: t.replace("status: esboço", "status: pronto")])
def test_esbocar_never_rewrites_a_sketch_edited_by_hand(repo, edit):
    m, sketch = _sketched(repo)
    sketch.write_text(edit(sketch.read_text(encoding="utf-8")), encoding="utf-8")
    edited = sketch.read_bytes()
    m["elements"][0]["description"] = "Roda os jobs"
    assert docs.esbocar(m, repo, repo) == []
    assert sketch.read_bytes() == edited


def test_esbocar_keeps_an_existing_doc(repo):
    m = _model(_element("casaHoje.motorHoje", codigo=["pkg/engine.py"], url="../docs/engine.md"))
    assert docs.esbocar(m, repo, repo) == []
    assert (repo / "docs" / "engine.md").read_text(encoding="utf-8") == FM


def _com_extra(m, url="../docs/contrato.md"):
    m["elements"][0]["links"].append({"url": url, "title": docs.EXTRA})
    return m


def test_a_box_with_a_doc_extra_passes_and_keeps_its_doc(repo):
    # a doc extra need not cover the box's codigo: its `doc` does (df-q9r8)
    (repo / "docs" / "contrato.md").write_text(FM.replace("pkg/engine.py", "pkg"), encoding="utf-8")
    m = _com_extra(_com_extra(_ok_model()), "../docs/engine.md")
    assert docs.conferir(m, repo) == []
    assert docs.docs_por_elemento(m)["casaHoje.motorHoje"] == "docs/engine.md"
    assert docs.extras_por_elemento(m) == {"casaHoje.motorHoje": ["docs/contrato.md", "docs/engine.md"]}


def test_a_doc_extra_is_checked_like_a_doc(repo):
    m = _com_extra(_ok_model())
    assert docs.conferir(m, repo) == [
        "error: casaHoje.motorHoje: links docs/contrato.md, which does not exist "
        "(python3 scripts/arquitetura/docs.py esbocar writes a sketch)"]
    (repo / "docs" / "contrato.md").write_text("---\ntopic: C\nread_when: r\ncode: []\n---\n", encoding="utf-8")
    assert docs.conferir(m, repo) == [
        "error: casaHoje.motorHoje: the front matter of docs/contrato.md has status (none), not one of esboço, pronto"]


def test_a_doc_extra_outside_docs_fails(repo):
    m = _com_extra(_ok_model(), "https://example.com/x.md")
    assert docs.conferir(m, repo) == [
        "error: casaHoje.motorHoje: doc extra link 'https://example.com/x.md' is not ../docs/<path>.md"]
    assert docs.extras_por_elemento(m) == {}


def test_a_sketch_linked_only_as_doc_extra_is_linked(repo):
    (repo / "docs" / "caixas").mkdir()
    (repo / "docs" / "caixas" / "outra.md").write_text(FM, encoding="utf-8")
    assert docs.conferir(_com_extra(_ok_model(), "../docs/caixas/outra.md"), repo) == []


def test_esbocar_does_not_count_a_doc_extra_as_the_doc(repo):
    m = _model(_element("casaHoje.xHoje"))
    m["elements"][0]["links"].append({"url": "../docs/engine.md", "title": docs.EXTRA})
    fonte = repo / "arquitetura"
    fonte.mkdir()
    (fonte / "m.c4").write_text("    xHoje = componente 'X' {\n    }\n", encoding="utf-8")
    assert docs.esbocar(m, repo, fonte)[0] == "casaHoje.xHoje: linked docs/caixas/casa.x.md in m.c4"


# Line citations (df-chz0m): every `path:N`, `path:N-M` and bare `:N` of the docs points into a file.

def _citing(repo, body, doc="docs/engine.md"):
    """The repo fixture with `body` appended to `doc` and pkg/engine.py made 5 lines long."""
    (repo / "pkg" / "engine.py").write_text("a\nb\nc\nd\ne\n", encoding="utf-8")
    (repo / "pkg" / "dag.py").write_text("a\nb\nc\nd\ne\nf\ng\nh\ni\nj\n", encoding="utf-8")
    file = repo / doc
    file.parent.mkdir(parents=True, exist_ok=True)
    old = file.read_text(encoding="utf-8") if file.exists() else ""
    file.write_text(old + body, encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    return docs.conferir(_ok_model(), repo)


def test_citations_inside_their_files_pass(repo):
    assert _citing(repo, "Runs (`pkg/engine.py:2-5`, `:1`); the DAG (`pkg/dag.py:10`, `:7-8`).\n") == []


def test_a_citation_past_the_end_of_its_file_fails_naming_doc_line_and_citation(repo):
    problems = _citing(repo, "\nRuns (`pkg/engine.py:6`).\n")
    assert problems == ["error: docs/engine.md:11: pkg/engine.py:6 is past the end of pkg/engine.py (5 lines)"]


def test_a_range_ending_past_the_end_fails(repo):
    assert _citing(repo, "`pkg/engine.py:4-9`\n") == [
        "error: docs/engine.md:10: pkg/engine.py:4-9 is past the end of pkg/engine.py (5 lines)"]


def test_a_bare_line_belongs_to_the_last_file_cited_before_it(repo):
    """`:8` is inside pkg/dag.py but past the end of pkg/engine.py, the file cited last."""
    problems = _citing(repo, "The DAG (`pkg/dag.py:2`), the run (`pkg/engine.py:1`, `:8`).\n")
    assert problems == ["error: docs/engine.md:10: :8 (of pkg/engine.py, cited before it) "
                        "is past the end of pkg/engine.py (5 lines)"]


def test_a_file_named_in_backticks_without_a_line_is_the_last_file_cited(repo):
    assert _citing(repo, "`pkg/dag.py:2`; then `pkg/engine.py`, `:4`.\n") == []
    assert _citing(repo, "`pkg/dag.py:2`; then `pkg/engine.py`, `:9`.\n") == [
        "error: docs/engine.md:11: :9 (of pkg/engine.py, cited before it) is past the end of pkg/engine.py (5 lines)"]


def test_a_citation_of_a_missing_file_fails(repo):
    assert _citing(repo, "`pkg/gone.py:3`\n") == ["error: docs/engine.md:10: pkg/gone.py:3 cites no file of the repo"]


def test_a_bare_line_with_no_file_before_it_fails(repo):
    assert _citing(repo, "See `:3`.\n") == ["error: docs/engine.md:10: :3 follows no cited file"]


def test_a_line_zero_or_a_backward_range_fails(repo):
    assert _citing(repo, "`pkg/engine.py:0`, `pkg/engine.py:4-2`\n") == [
        "error: docs/engine.md:10: pkg/engine.py:0 is not a line range",
        "error: docs/engine.md:10: pkg/engine.py:4-2 is not a line range"]


def test_a_short_path_resolves_near_the_doc_code(repo):
    """engine.py is pkg/engine.py: the folder of a code: path of the doc holds it."""
    assert _citing(repo, "`engine.py:5`\n") == []
    assert _citing(repo, "`engine.py:6`\n") == [
        "error: docs/engine.md:11: engine.py:6 is past the end of pkg/engine.py (5 lines)"]


def test_a_short_path_two_files_could_be_fails(repo):
    """Neither is near the doc's code: (pkg/), so the path names no one file."""
    for folder in ("other", "more"):
        (repo / folder).mkdir()
        (repo / folder / "x.py").write_text("x\n", encoding="utf-8")
    assert _citing(repo, "`x.py:1`\n") == [
        "error: docs/engine.md:10: x.py:1 could be more/x.py, other/x.py: write more of its path"]


def test_citations_are_checked_in_every_doc_but_the_adrs_index_and_history(repo):
    body = "`pkg/engine.py:99`\n"
    for doc in ("docs/adr/0001-x.md", "docs/INDEX.md", "docs/phases/p.md", "docs/superpowers/plans/x.md"):
        assert _citing(repo, body, doc) == [], doc
    assert _citing(repo, body, "docs/sub/notes.md") == [
        "error: docs/sub/notes.md:1: pkg/engine.py:99 is past the end of pkg/engine.py (5 lines)"]


def test_getfinance_docs_resolve_from_the_workspace(repo):
    folder = finance_workspace.FOLDER
    ws = repo / folder
    (ws / "jobs").mkdir(parents=True)
    (ws / "jobs" / "job.yaml").write_text("a\nb\n", encoding="utf-8")
    assert _citing(repo, "`jobs/job.yaml:2`\n", f"{folder}/docs/a.md") == []
    assert _citing(repo, "`jobs/job.yaml:3`\n", f"{folder}/docs/a.md") == [
        f"error: {folder}/docs/a.md:2: jobs/job.yaml:3 is past the end of "
        f"{folder}/jobs/job.yaml (2 lines)"]


def test_a_url_port_or_a_time_is_no_citation(repo):
    assert _citing(repo, "Open http://127.0.0.1:8000/x at 05:30 (`vol:2`, `a:b`).\n") == []


def test_a_name_that_is_no_file_leaves_the_last_file_cited(repo):
    """`edicao.db` and `os.replace` name no file of the repo: `:9` still belongs to pkg/dag.py."""
    assert _citing(repo, "`pkg/dag.py:2` writes `edicao.db` with `os.replace` (`:9`).\n") == []


def test_a_bare_line_after_a_code_file_name_that_is_no_file_fails(repo):
    """`pkg/gone.py` ends like code and is no file: `:2` must not be checked against pkg/dag.py (df-n0leg)."""
    assert _citing(repo, "`pkg/dag.py:2`, then `pkg/gone.py` (`:2`) and `gone.yaml` (::chave).\n") == [
        "error: docs/engine.md:10: :2 follows `pkg/gone.py`, which names no one file of the repo",
        "error: docs/engine.md:10: ::chave follows `gone.yaml`, which names no one file of the repo"]


def test_a_code_file_name_that_is_no_file_fails_nothing_alone(repo):
    assert _citing(repo, "`pkg/dag.py:2` came from `pkg/gone.py`.\n\nThen `pkg/engine.py` (`:4`).\n") == []


def test_a_bare_line_after_a_name_two_files_could_be_fails(repo):
    for folder in ("other", "more"):
        (repo / folder).mkdir()
        (repo / folder / "x.py").write_text("x\n", encoding="utf-8")
    assert _citing(repo, "`pkg/dag.py:2`, then `x.py` (`:1`).\n") == [
        "error: docs/engine.md:10: :1 follows `x.py`, which names no one file of the repo"]


def test_a_tracked_file_in_a_hidden_folder_resolves(repo):
    (repo / ".github").mkdir()
    (repo / ".github" / "ci.yml").write_text("a\n", encoding="utf-8")
    assert _citing(repo, "`.github/ci.yml:1`\n") == []


def test_a_file_git_does_not_track_changes_nothing(repo):
    """An ignored copy and an untracked one of a cited name: dag.py still resolves to pkg/dag.py alone,
    and a citation of only an untracked file still cites no file."""
    body = "`pkg/engine.py:1`, `dag.py:10`, `loose.py:1`, `pkg/dag.py:2` names `copy.db` (`:4`)\n"
    before = _citing(repo, body)
    assert before == ["error: docs/engine.md:10: loose.py:1 cites no file of the repo"]
    (repo / ".gitignore").write_text("data/\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", ".gitignore"], check=True)
    for folder in ("data", "other"):
        (repo / folder).mkdir()
        (repo / folder / "dag.py").write_text("x\n", encoding="utf-8")
        (repo / folder / "copy.db").write_bytes(b"\0")
    (repo / "loose.py").write_text("x\n", encoding="utf-8")
    assert docs.conferir(_ok_model(), repo) == before


def test_a_dotfile_citation_is_checked(repo):
    (repo / ".gitignore").write_text("a\nb\n", encoding="utf-8")
    assert _citing(repo, "`.gitignore:2`, `.gitignore:3`\n") == [
        "error: docs/engine.md:10: .gitignore:3 is past the end of .gitignore (2 lines)"]


def test_a_short_path_resolves_by_its_end_under_a_code_folder(repo):
    """code: names the folder lib/; lib/deep/x.py ends in x.py, and a copy outside lib/ does not count."""
    (repo / "lib" / "deep").mkdir(parents=True)
    (repo / "lib" / "deep" / "x.py").write_text("a\nb\n", encoding="utf-8")
    (repo / "elsewhere").mkdir()
    (repo / "elsewhere" / "x.py").write_text("a\n", encoding="utf-8")
    doc = "---\ntopic: T\nread_when: R\ncode:\n  - lib\nstatus: pronto\n---\n"
    assert _citing(repo, doc + "`x.py:2`\n", "docs/sub/lib.md") == []
    assert _citing(repo, "`x.py:3`\n", "docs/sub/lib.md") == [
        "error: docs/sub/lib.md:9: x.py:3 is past the end of lib/deep/x.py (2 lines)"]


def test_a_short_path_takes_the_nearest_folder_above_the_code(repo):
    """code: pkg/sub/mod.py; pkg/sub/x.py is nearer than pkg/x.py, which is nearer than the end match."""
    (repo / "pkg" / "sub").mkdir()
    (repo / "pkg" / "sub" / "mod.py").write_text("", encoding="utf-8")
    (repo / "pkg" / "sub" / "x.py").write_text("a\n", encoding="utf-8")
    (repo / "pkg" / "x.py").write_text("a\nb\nc\n", encoding="utf-8")
    doc = "---\ntopic: T\nread_when: R\ncode:\n  - pkg/sub/mod.py\nstatus: pronto\n---\n"
    assert _citing(repo, doc + "`x.py:3`\n", "docs/sub/near.md") == [
        "error: docs/sub/near.md:8: x.py:3 is past the end of pkg/sub/x.py (1 lines)"]


# Symbol citations (df-m6mm): `path::name` points at a name the file defines, so it survives a move.

PY = ("import os\n\nLIMITE: int = 3\nA, B = 1, 2\n\n\ndef rodar():\n    interno = 1\n\n\n"
      "class Motor:\n    VEZES = 2\n\n    def passo(self):\n        pass\n\n    class Fila:\n"
      "        async def tirar(self):\n            pass\n\n\nif os.name == 'nt':\n    def so_windows():\n        pass\n")


def _symbols(repo, files, body):
    for path, text in files.items():
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text(text, encoding="utf-8")
    return _citing(repo, body)


def test_a_python_symbol_the_file_defines_passes(repo):
    body = ("`pkg/run.py::rodar`, `pkg/run.py::Motor`, `pkg/run.py::Motor.passo`, `pkg/run.py::Motor.VEZES`, "
            "`pkg/run.py::Motor.Fila.tirar`, `pkg/run.py::LIMITE`, `pkg/run.py::B`, `pkg/run.py::so_windows`.\n")
    assert _symbols(repo, {"pkg/run.py": PY}, body) == []


def test_a_python_symbol_the_file_does_not_define_fails(repo):
    """`interno` is local to rodar, `os` is imported, `passo` alone is a method, not a module name."""
    body = "`pkg/run.py::sumiu`, `pkg/run.py::interno`, `pkg/run.py::os`, `pkg/run.py::passo`\n"
    assert _symbols(repo, {"pkg/run.py": PY}, body) == [
        f"error: docs/engine.md:10: pkg/run.py::{name}: pkg/run.py defines no {name}"
        for name in ("sumiu", "interno", "os", "passo")]


def test_a_class_method_must_be_defined_in_that_class(repo):
    assert _symbols(repo, {"pkg/run.py": PY}, "`pkg/run.py::Motor.parar`, `pkg/run.py::Motor.tirar`\n") == [
        "error: docs/engine.md:10: pkg/run.py::Motor.parar: pkg/run.py defines no Motor.parar",
        "error: docs/engine.md:10: pkg/run.py::Motor.tirar: pkg/run.py defines no Motor.tirar"]


def test_a_symbol_citation_resolves_its_path_like_a_line_citation(repo):
    """run.py is pkg/run.py (near the doc's code:); a missing file fails as a line citation does."""
    assert _symbols(repo, {"pkg/run.py": PY}, "`run.py::rodar`\n") == []
    assert _symbols(repo, {}, "`pkg/gone.py::rodar`\n") == [
        "error: docs/engine.md:11: pkg/gone.py::rodar cites no file of the repo"]


def test_a_bare_line_after_a_symbol_citation_belongs_to_its_file(repo):
    assert _symbols(repo, {"pkg/run.py": PY}, "`pkg/dag.py:2`, `pkg/run.py::rodar` (`:99`)\n") == [
        "error: docs/engine.md:10: :99 (of pkg/run.py, cited before it) is past the end of pkg/run.py (24 lines)"]


def test_a_python_file_that_does_not_parse_fails(repo):
    assert _symbols(repo, {"pkg/bad.py": "def (:\n"}, "`pkg/bad.py::x`\n")[0].startswith(
        "error: docs/engine.md:10: pkg/bad.py::x: pkg/bad.py does not parse as Python")


def test_a_symbol_ends_before_trailing_punctuation(repo):
    assert _symbols(repo, {"pkg/run.py": PY}, "See pkg/run.py::rodar. And `pkg/run.py::rodar()`.\n") == []


C4_CITADO = """model {
  extend casaHoje.dataforgeHoje {
    // a comment with = and { braces
    apiHoje = componente 'API { HTTP }' {
      link ../docs/x.md 'doc'
      metadata { codigo ['a.py'] }
    }
  }
  casaHoje.dataforgeHoje.apiHoje -[leitura]-> casaHoje.pastaHoje 'Lê' {
    metadata {
      codigo ['b.py']
    }
  }
  casaHoje.cliHoje -> casaHoje.dataforgeHoje.apiHoje
}
"""


def test_a_c4_element_or_arrow_the_file_defines_passes(repo):
    body = ("`arquitetura/m.c4::casaHoje.dataforgeHoje.apiHoje`, `arquitetura/m.c4::apiHoje`, "
            "`arquitetura/m.c4::casaHoje.dataforgeHoje.apiHoje->casaHoje.pastaHoje`, "
            "`arquitetura/m.c4::casaHoje.cliHoje->casaHoje.dataforgeHoje.apiHoje`\n")
    assert _symbols(repo, {"arquitetura/m.c4": C4_CITADO}, body) == []


def test_a_c4_element_or_arrow_the_file_does_not_define_fails(repo):
    """dataforgeHoje is only extended here; the arrow runs the other way; metadata is no element."""
    body = ("`arquitetura/m.c4::casaHoje.dataforgeHoje`, `arquitetura/m.c4::casaHoje.pastaHoje->casaHoje.cliHoje`, "
            "`arquitetura/m.c4::metadata`\n")
    assert _symbols(repo, {"arquitetura/m.c4": C4_CITADO}, body) == [
        "error: docs/engine.md:10: arquitetura/m.c4::casaHoje.dataforgeHoje: arquitetura/m.c4 defines no "
        "casaHoje.dataforgeHoje",
        "error: docs/engine.md:10: arquitetura/m.c4::casaHoje.pastaHoje->casaHoje.cliHoje: arquitetura/m.c4 "
        "defines no casaHoje.pastaHoje->casaHoje.cliHoje",
        "error: docs/engine.md:10: arquitetura/m.c4::metadata: arquitetura/m.c4 defines no metadata"]


# Short forms (df-uo2l3.7): a bare `::name` of the last file cited, and an arrow by the short names of its ends.

def test_a_bare_symbol_belongs_to_the_last_file_cited_before_it(repo):
    """`Motor` is in pkg/run.py; `rodar` is not in pkg/plano.py, the file cited last on the second line."""
    files = {"pkg/run.py": PY, "pkg/plano.py": "def montar():\n    pass\n"}
    body = "`pkg/run.py::rodar`, `::Motor.passo` and `::LIMITE`; then `pkg/plano.py`, `::montar`, `::rodar`.\n"
    assert _symbols(repo, files, body) == [
        "error: docs/engine.md:10: ::rodar (of pkg/plano.py, cited before it): pkg/plano.py defines no rodar"]


def test_a_bare_symbol_after_a_line_citation_belongs_to_its_file(repo):
    assert _symbols(repo, {"pkg/run.py": PY}, "`pkg/run.py:3`, `::rodar`, `::sumiu`\n") == [
        "error: docs/engine.md:10: ::sumiu (of pkg/run.py, cited before it): pkg/run.py defines no sumiu"]


LONGE = "has no file cited before it in its paragraph or table cell: write the path here"


@pytest.mark.parametrize(("body", "errors"), [
    ("`pkg/run.py::rodar`\nand `::Motor`, same paragraph.\n", []),
    ("`pkg/run.py::rodar`\n\n`::Motor` in the next paragraph.\n", [f"error: docs/engine.md:12: ::Motor {LONGE}"]),
    ("`pkg/run.py::rodar`\n## Heading\n`::Motor`\n", [f"error: docs/engine.md:12: ::Motor {LONGE}"]),
    ("| `pkg/run.py::rodar`, `::Motor` | x |\n", []),
    ("| `pkg/run.py::rodar` | `::Motor` |\n", [f"error: docs/engine.md:10: ::Motor {LONGE}"]),
    ("| `pkg/run.py::rodar` | x |\n| `::Motor` | x |\n", [f"error: docs/engine.md:11: ::Motor {LONGE}"]),
    ("`pkg/run.py::rodar`\n\n`pkg/run.py`, `::Motor`: a name alone cites the file too.\n", []),
    ("`pkg/run.py:3`\n\nA bare line may cross a paragraph: `:4`.\n", []),
])
def test_a_bare_symbol_needs_its_file_cited_in_the_same_paragraph_or_cell(repo, body, errors):
    """df-uo2l3.8: else deleting the citation that opens a paragraph would hang its bare names on the
    file of the paragraph before, in silence when that file defines the same name."""
    assert _symbols(repo, {"pkg/run.py": PY}, body) == errors


def test_a_bare_symbol_with_no_file_before_it_fails(repo):
    assert _symbols(repo, {"pkg/run.py": PY}, "See `::rodar`.\n") == [
        "error: docs/engine.md:10: ::rodar follows no cited file"]


def test_a_bare_symbol_after_a_name_two_files_could_be_fails(repo):
    files = {"pkg/a/run.py": PY, "pkg/b/run.py": PY}
    problems = _symbols(repo, files, "`run.py`, `::rodar`\n")
    assert problems == ["error: docs/engine.md:10: ::rodar follows `run.py`, which names no one file of the repo"]


def test_a_double_colon_inside_a_word_is_no_bare_symbol(repo):
    assert _symbols(repo, {}, "C++ `std::vector` and `Makefile::x`.\n") == []


C4_DUAS = C4_CITADO.replace("  casaHoje.cliHoje ->", "  casaHoje.outraHoje.apiHoje -> casaHoje.pastaHoje\n"
                            "  casaHoje.cliHoje ->")


def test_a_short_arrow_that_fits_one_arrow_of_the_c4_passes(repo):
    body = ("`arquitetura/m.c4::apiHoje->pastaHoje`, `::cliHoje->apiHoje`, `::cliHoje->dataforgeHoje.apiHoje`, "
            "`::casaHoje.cliHoje->apiHoje`\n")
    assert _symbols(repo, {"arquitetura/m.c4": C4_CITADO}, body) == []


def test_a_short_arrow_ends_on_whole_names(repo):
    """`Hoje` is the end of `apiHoje` but no name of it; the arrow runs from apiHoje, not to it."""
    body = "`arquitetura/m.c4::Hoje->pastaHoje`, `::pastaHoje->apiHoje`\n"
    assert _symbols(repo, {"arquitetura/m.c4": C4_CITADO}, body) == [
        "error: docs/engine.md:10: arquitetura/m.c4::Hoje->pastaHoje: arquitetura/m.c4 defines no Hoje->pastaHoje",
        "error: docs/engine.md:10: ::pastaHoje->apiHoje (of arquitetura/m.c4, cited before it): arquitetura/m.c4 "
        "defines no pastaHoje->apiHoje"]


def test_a_short_arrow_that_fits_two_arrows_fails_naming_them(repo):
    body = "`arquitetura/m.c4::apiHoje->pastaHoje`, `::dataforgeHoje.apiHoje->pastaHoje`\n"
    assert _symbols(repo, {"arquitetura/m.c4": C4_DUAS}, body) == [
        "error: docs/engine.md:10: arquitetura/m.c4::apiHoje->pastaHoje could be the arrow "
        "casaHoje.dataforgeHoje.apiHoje->casaHoje.pastaHoje or casaHoje.outraHoje.apiHoje->casaHoje.pastaHoje "
        "of arquitetura/m.c4: write more of the ids of its ends"]


YAML = """# a job
name: finance
tasks:
  - name: fetch
    depends-on: []
    script: |
      not_a_key: 1
  - name: report
retry:
  max_attempts: 2
"""

TOML = """[project]
name = "x"
dependencies = [
  "polars",
]
description = \"\"\"
fake_key = 1
\"\"\"

[tool.pytest.ini_options]
"testpaths" = ["tests"]
"""


def test_a_yaml_or_toml_key_the_file_defines_passes(repo):
    body = ("`jobs/j.yaml::retry.max_attempts`, `jobs/j.yaml::max_attempts`, `jobs/j.yaml::tasks.depends-on`, "
            "`pyproject.toml::project.dependencies`, `pyproject.toml::tool.pytest.ini_options.testpaths`, "
            "`pyproject.toml::tool.pytest`\n")
    assert _symbols(repo, {"jobs/j.yaml": YAML, "pyproject.toml": TOML}, body) == []


def test_a_yaml_or_toml_key_the_file_does_not_define_fails(repo):
    """A key inside a block or multi-line string is text; a dotted path must start at the top."""
    body = "`jobs/j.yaml::not_a_key`, `jobs/j.yaml::tasks.max_attempts`, `pyproject.toml::fake_key`\n"
    assert _symbols(repo, {"jobs/j.yaml": YAML, "pyproject.toml": TOML}, body) == [
        "error: docs/engine.md:10: jobs/j.yaml::not_a_key: jobs/j.yaml defines no not_a_key",
        "error: docs/engine.md:10: jobs/j.yaml::tasks.max_attempts: jobs/j.yaml defines no tasks.max_attempts",
        "error: docs/engine.md:10: pyproject.toml::fake_key: pyproject.toml defines no fake_key"]


TS = """import { x } from './x';

export default function Tela() {}
export async function carregar() {}
const LIMITE = 3;
export class Painel {}
export interface Props {}
export type Linha = { a: number };
function interno() { const local = 1; }
export { LIMITE as TETO, interno };
"""


def test_a_script_symbol_the_file_defines_passes(repo):
    names = ("Tela", "carregar", "LIMITE", "Painel", "Props", "Linha", "interno", "TETO")
    body = ", ".join(f"`telas/a.tsx::{name}`" for name in names) + ".\n"
    assert _symbols(repo, {"telas/a.tsx": TS}, body) == []
    assert _citing(repo, "`telas/a.tsx::x`, `telas/a.tsx::sumiu`\n") == [
        "error: docs/engine.md:11: telas/a.tsx::x: telas/a.tsx defines no x",
        "error: docs/engine.md:11: telas/a.tsx::sumiu: telas/a.tsx defines no sumiu"]


def test_a_symbol_of_a_file_kind_with_no_symbols_fails(repo):
    assert _symbols(repo, {"docs/notes.txt": "x\n"}, "`docs/notes.txt::x`\n") == [
        "error: docs/engine.md:10: docs/notes.txt::x: the symbols of a .txt file are not read "
        "(cite a .py, .c4, .yaml, .yml, .toml, .ts, .tsx, .js, .jsx, .mjs or .cjs file by symbol, or this one by line)"]


def test_an_attribute_or_item_assignment_defines_no_name(repo):
    """Only the names an assignment binds count: not the base of `x.attr =` or `x[i] =`, nor the index."""
    py = "import os\nos.environ['X'] = '1'\nCFG = {}\nCFG[key] = 2\nobj.attr = 3\n[a, *b], c = [1, 2], 3\n"
    body = "".join(f"`pkg/cfg.py::{name}` " for name in ("CFG", "a", "b", "c", "os", "key", "obj")) + "\n"
    assert _symbols(repo, {"pkg/cfg.py": py}, body) == [
        f"error: docs/engine.md:10: pkg/cfg.py::{name}: pkg/cfg.py defines no {name}" for name in ("os", "key", "obj")]


def test_the_names_a_module_level_block_binds_are_read(repo):
    """The target of a for, the `as` of a with and what a case body defines (df-g11kw); not a capture
    of a case pattern nor the `as` of an except."""
    py = ("import os\nfor i, (j, *k) in []:\n    DENTRO = 1\nwith open('x') as f, open('y') as (g, h):\n    pass\n"
          "match os.name:\n    case 'nt':\n        def so_windows():\n            pass\n"
          "    case outro:\n        PADRAO = 2\ntry:\n    pass\nexcept OSError as erro:\n    pass\n")
    lidos = ("i", "j", "k", "DENTRO", "f", "g", "h", "so_windows", "PADRAO")
    body = "".join(f"`pkg/blk.py::{name}` " for name in (*lidos, "outro", "erro")) + "\n"
    assert _symbols(repo, {"pkg/blk.py": py}, body) == [
        f"error: docs/engine.md:10: pkg/blk.py::{name}: pkg/blk.py defines no {name}" for name in ("outro", "erro")]
    assert docs.SIMBOLOS[".py"](py)["i"] == [(2, 3)]
    assert docs.SIMBOLOS[".py"](py)["g"] == [(4, 5)]


def test_a_comment_mark_inside_a_c4_title_opens_no_comment(repo):
    """The `{` after a quoted title holding // still opens the body, so `dentro` nests under `a` (df-g11kw)."""
    c4 = "model {\n  a = caixa 'ver http://x' {\n    dentro = caixa \"y // z\" // um { solto\n  }\n  b = caixa\n}\n"
    body = "`arquitetura/n.c4::a.dentro`, `arquitetura/n.c4::b`, `arquitetura/n.c4::a.b`\n"
    assert _symbols(repo, {"arquitetura/n.c4": c4}, body) == [
        "error: docs/engine.md:10: arquitetura/n.c4::a.b: arquitetura/n.c4 defines no a.b"]


def test_the_items_of_a_toml_array_are_no_keys(repo):
    toml = '[groups]\nruff = [\n  "ruff==0.1",\n  "x = y",\n]\n'
    body = "`pyproject.toml::groups.ruff`, `pyproject.toml::ruff`, `pyproject.toml::x`\n"
    assert _symbols(repo, {"pyproject.toml": toml}, body) == [
        "error: docs/engine.md:10: pyproject.toml::x: pyproject.toml defines no x"]


def test_a_script_symbol_must_open_a_line_at_column_zero(repo):
    """A local of a function body is no symbol of the file, and `class extends X` names no class."""
    ts = "export function tela() {\n  const local = 1;\n  function ajuda() {}\n}\nexport default class extends Base {}\n"
    body = "`telas/b.ts::tela`, `telas/b.ts::local`, `telas/b.ts::ajuda`, `telas/b.ts::extends`\n"
    assert _symbols(repo, {"telas/b.ts": ts}, body) == [
        f"error: docs/engine.md:10: telas/b.ts::{name}: telas/b.ts defines no {name}"
        for name in ("local", "ajuda", "extends")]


@pytest.mark.parametrize(("line", "key"), [
    ('name = "x"', "name"),
    ('"dataforge/compat.py" = ["E402"]', "dataforge/compat.py"),
    ('"os.environ".msg = "use compat"', "os.environ.msg"),
    ("a . b= 1", "a.b"),
    ('  "polars==1.0",', None),
    ('  "polars>=1.0",', None),
    ("= 1", None),
    ("a b = 1", None),
])
def test_the_key_a_toml_line_assigns(line, key):
    assert docs._chave_toml(line) == key


@pytest.mark.parametrize(("line", "key"), [
    ("retry:", (0, "retry", "")),
    ("  - name: a  ", (4, "name", "a")),
    ("- - 'k' : |", (4, "k", "|")),
    ("url:http", None),
    ("# note: text", None),
    ("- item", None),
])
def test_the_key_a_yaml_line_opens(line, key):
    assert docs._chave_yaml(line) == key
