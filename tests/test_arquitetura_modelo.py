"""scripts/arquitetura/modelo.py: arquitetura/modelo.json, the small sorted JSON of the LikeC4 model
(df-8x0m.23.43). The raw dicts below have the shapes `likec4 export json --skip-layout` gives (at LIKEC4);
the CI job `arquitetura` runs the real export (`conferir`)."""

import copy
import json
import re
import sys
from pathlib import Path

import pytest

from dataforge import yamlio
from scripts.arquitetura import modelo

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _no_real_npx(tmp_path_factory, monkeypatch):
    """No test, and no mutant, finds a real npx or node: under WSL a which("NPX") found the Windows
    npx on /mnt/c and ran it (df-r3kf). A test that needs the fake npx sets PATH to its folder."""
    monkeypatch.setenv("PATH", str(tmp_path_factory.mktemp("empty-path")))


def _raw() -> dict:
    """An export of a model with one of each thing: metadata, links, tags, a relation kind, element,
    dynamic and deployment views, deployment nodes and instances."""
    return {
        "_stage": "computed", "projectId": "default", "project": {"id": "default", "title": "default"},
        "specification": {
            "tags": {"novo": {"color": "grass"}, "muda": {"color": "tomato"}},
            "elements": {"sistema": {"notation": "Sistema", "style": {}}, "pessoa": {"style": {}}},
            "relationships": {"leitura": {"line": "dotted"}},
            "deployments": {"maquina": {"style": {}}, "ambiente": {"style": {}}},
            "metadataKeys": ["bead"], "customColors": {},
        },
        "elements": {
            "s.s2": {"notation": "Sistema", "style": {}, "tags": ["muda"], "title": "Filho", "kind": "sistema", "id": "s.s2"},
            "p": {"metadata": {"doc": "docs/x.md"}, "style": {"shape": "person"},
                  "links": [{"url": "https://example.com/a", "title": "Doc A"},
                            {"url": "../docs/x.md", "relative": "file:///home/someone/docs/x.md"}],
                  "tags": ["novo", "muda"], "technology": "olhos", "description": {"txt": "desc"},
                  "title": "Pessoa", "kind": "pessoa", "id": "p"},
            "s": {"style": {}, "title": "Sistema", "kind": "sistema", "id": "s", "description": {"md": "**md**"}},
        },
        "relations": {
            "10wqd61": {"line": "dotted", "metadata": {"bead": "df-1"}, "description": {"txt": "seta"},
                        "technology": "HTTPS", "links": [{"url": "https://example.com/r"}], "tags": ["novo"],
                        "title": "lê", "source": {"model": "p"}, "target": {"model": "s"}, "kind": "leitura",
                        "id": "10wqd61"},
            "14yrxbb": {"source": {"model": "p"}, "target": {"model": "s.s2"}, "id": "14yrxbb", "title": "usa"},
            "1exzn7k": {"source": {"model": "p"}, "target": {"model": "s.s2"}, "id": "1exzn7k"},
        },
        "globals": {"predicates": {}, "dynamicPredicates": {}, "styles": {}},
        "views": {
            "index": {"_type": "element", "tags": ["novo"], "links": [{"url": "https://example.com/v"}],
                      "_stage": "computed", "sourcePath": "modelo.c4", "description": {"txt": "vista"},
                      "title": "Índice", "id": "index", "autoLayout": {"direction": "TB"}, "hash": "abc",
                      "nodes": [{"id": "p"}], "edges": [{"id": "e1", "source": "p", "target": "s", "label": "lê"}]},
            "fluxo": {"_type": "dynamic", "tags": None, "links": None, "description": None, "title": "Fluxo",
                      "id": "fluxo", "variant": "diagram", "flow": ["step-01", "step-02"], "nodes": [],
                      "edges": [{"id": "step-01", "source": "p", "target": "s", "label": "pede", "relations": ["10wqd61"]},
                                {"id": "step-02", "source": "s", "target": "p", "label": None}]},
            "dentro": {"_type": "element", "viewOf": "s", "title": "Sistema", "id": "dentro"},
            "impl": {"_type": "deployment", "title": "Implantação", "id": "impl", "nodes": [], "edges": []},
        },
        "deployments": {
            "elements": {
                "prod": {"style": {}, "kind": "ambiente", "tags": ["novo"], "title": "Prod", "id": "prod"},
                "prod.pc": {"style": {}, "kind": "maquina", "technology": "Windows",
                            "metadata": {"servidoPor": "prod"}, "title": "PC", "id": "prod.pc"},
                "prod.pc.inst": {"id": "prod.pc.inst", "element": "s.s2", "title": "Filho no PC", "style": {}},
                "prod.pc.s": {"id": "prod.pc.s", "element": "s", "style": {}},
            },
            "relations": {"2vs8yc": {"title": "copia", "source": {"deployment": "prod.pc.inst"},
                                     "target": {"deployment": "prod.pc"}, "id": "2vs8yc"}},
        },
        "imports": {}, "manualLayouts": {},
    }


def test_elements_keep_the_model_and_drop_the_drawing():
    elements = modelo.normalizar(_raw())["elements"]
    assert [e["id"] for e in elements] == ["p", "s", "s.s2"]
    assert elements[0] == {
        "id": "p", "kind": "pessoa", "title": "Pessoa", "description": "desc", "technology": "olhos",
        "tags": ["muda", "novo"], "metadata": {"doc": "docs/x.md"},
        "links": [{"url": "https://example.com/a", "title": "Doc A"}, {"url": "../docs/x.md", "title": None}],
    }
    assert elements[1]["description"] == "**md**"
    assert elements[2] == {"id": "s.s2", "kind": "sistema", "title": "Filho", "description": None,
                           "technology": None, "tags": ["muda"], "metadata": {}, "links": []}


def test_no_local_path_reaches_the_file():
    assert "/home/" not in modelo.texto(modelo.normalizar(_raw()))


def test_relations_get_an_id_from_their_content():
    relations = modelo.normalizar(_raw())["relations"]
    assert [r["id"] for r in relations] == ["p -> s.s2", "p -> s.s2: usa", "p -> s: lê"]
    assert relations[2] == {
        "id": "p -> s: lê", "source": "p", "target": "s", "title": "lê", "kind": "leitura",
        "description": "seta", "technology": "HTTPS", "tags": ["novo"], "metadata": {"bead": "df-1"},
        "links": [{"url": "https://example.com/r", "title": None}],
    }
    assert relations[0]["title"] == ""
    assert relations[1]["kind"] is None


def test_a_new_relation_renames_no_other():
    """LikeC4 renumbers the relations after one added earlier in the file; modelo.json does not."""
    before = modelo.normalizar(_raw())["relations"]
    raw = _raw()
    raw["relations"] = {"zz1": {"source": {"model": "s"}, "target": {"model": "p"}, "id": "zz1", "title": "volta"}} | {
        f"new{i}": r | {"id": f"new{i}"} for i, r in enumerate(raw["relations"].values())}
    after = modelo.normalizar(raw)["relations"]
    assert [r for r in after if r["id"] != "s -> p: volta"] == before


def test_views_keep_type_rules_and_dynamic_steps():
    views = {v["id"]: v for v in modelo.normalizar(_raw())["views"]}
    assert list(views) == ["dentro", "fluxo", "impl", "index"]
    assert views["index"] == {"id": "index", "type": "element", "title": "Índice", "description": "vista",
                              "tags": ["novo"], "links": [{"url": "https://example.com/v", "title": None}],
                              "viewOf": None, "steps": []}
    assert views["dentro"]["viewOf"] == "s"
    assert views["fluxo"]["steps"] == [{"source": "p", "target": "s", "title": "pede"},
                                       {"source": "s", "target": "p", "title": ""}]
    assert views["impl"]["type"] == "deployment"


def test_deployment_splits_nodes_and_instances():
    deployment = modelo.normalizar(_raw())["deployment"]
    assert [n["id"] for n in deployment["nodes"]] == ["prod", "prod.pc"]
    assert deployment["nodes"][1] == {"id": "prod.pc", "kind": "maquina", "title": "PC", "description": None,
                                      "technology": "Windows", "tags": [], "metadata": {"servidoPor": "prod"},
                                      "links": []}
    assert [(i["id"], i["element"], i["title"]) for i in deployment["instances"]] == [
        ("prod.pc.inst", "s.s2", "Filho no PC"), ("prod.pc.s", "s", "Sistema")]
    assert [r["id"] for r in deployment["relations"]] == ["prod.pc.inst -> prod.pc: copia"]


def test_specification_lists_the_names():
    assert modelo.normalizar(_raw())["specification"] == {
        "elements": ["pessoa", "sistema"], "tags": ["muda", "novo"],
        "relationships": ["leitura"], "deployments": ["ambiente", "maquina"]}


def test_every_record_has_every_key():
    m = modelo.normalizar({"elements": {"a": {"id": "a", "kind": "k"}}, "relations": {
        "r": {"id": "r", "source": {"model": "a"}, "target": {"model": "a"}}}, "views": {
        "v": {"_type": "element", "id": "v"}}})
    assert set(m) == {"likec4", "specification", "elements", "relations", "views", "deployment"}
    assert m["relations"][0]["id"] == "a -> a"
    assert m["relations"][0]["title"] == ""
    assert set(m["elements"][0]) == {"id", "kind", "title", "description", "technology", "tags", "metadata", "links"}
    assert m["deployment"] == {"nodes": [], "instances": [], "relations": []}


def test_an_empty_export_is_an_empty_model():
    assert modelo.normalizar({}) == {
        "likec4": modelo.LIKEC4,
        "specification": {"elements": [], "tags": [], "relationships": [], "deployments": []},
        "elements": [], "relations": [], "views": [],
        "deployment": {"nodes": [], "instances": [], "relations": []}}


def test_the_text_keeps_utf8_as_is():
    assert '"title": "Índice"' in modelo.texto(modelo.normalizar(_raw()))


def test_the_text_does_not_depend_on_the_export_order():
    raw = _raw()
    reordered = {k: dict(reversed(v.items())) if isinstance(v, dict) else v for k, v in reversed(raw.items())}
    reordered["deployments"] = {k: dict(reversed(v.items())) for k, v in raw["deployments"].items()}
    assert modelo.texto(modelo.normalizar(reordered)) == modelo.texto(modelo.normalizar(raw))


@pytest.mark.parametrize(("where", "value", "message"), [
    (("relations", "14yrxbb", "source"), {"model": "p", "element": "x"},
     "unknown LikeC4 relation end: {'model': 'p', 'element': 'x'}"),
    (("relations", "14yrxbb", "target"), "s", "unknown LikeC4 relation end: 's'"),
    (("elements", "p", "description"), {"txt": "a", "md": "b"}, "unknown LikeC4 text: {'txt': 'a', 'md': 'b'}"),
    (("views", "impl", "_type"), "sequence", "unknown LikeC4 view type: 'sequence'"),
])
def test_an_unknown_shape_fails_loudly(where, value, message):
    """A new LikeC4 shape stops gerar instead of writing a guess."""
    raw = _raw()
    target = raw
    for key in where[:-1]:
        target = target[key]
    target[where[-1]] = value
    with pytest.raises(ValueError) as refused:
        modelo.normalizar(raw)
    assert str(refused.value) == message


def test_gerar_writes_what_load_reads_and_conferir_sees_a_stale_file(tmp_path, monkeypatch, capsys):
    raw = _raw()

    def exportar(fonte):
        assert fonte == tmp_path
        return copy.deepcopy(raw)

    monkeypatch.setattr(modelo, "exportar", exportar)
    saida = tmp_path / "modelo.json"
    monkeypatch.setattr(modelo, "FONTE", tmp_path)
    monkeypatch.setattr(modelo, "SAIDA", saida)
    assert modelo.main(["gerar"]) == 0
    assert saida.read_text(encoding="utf-8") == modelo.texto(modelo.normalizar(raw))
    saida.unlink()
    modelo.gerar(tmp_path, saida)
    assert modelo.load(saida) == json.loads(modelo.texto(modelo.normalizar(raw)))
    assert modelo.conferir(tmp_path, saida) == []
    capsys.readouterr()
    assert modelo.main(["conferir"]) == 0
    assert capsys.readouterr().out == f"{saida} is the export of {tmp_path}, and every view edge reads at its word\n"
    raw["elements"]["s"]["title"] = "Sistema novo"
    problems = modelo.conferir(tmp_path, saida)
    assert problems[:3] == [f"{saida} is stale: run python3 scripts/arquitetura/modelo.py gerar and commit it",
                            f"--- {saida}", "+++ export of the .c4"]
    assert '-      "title": "Sistema"' in problems
    assert '+      "title": "Sistema novo"' in problems
    assert modelo.main(["conferir"]) == 1
    assert capsys.readouterr().out == "\n".join(problems) + "\n"
    saida.unlink()
    problems = modelo.conferir(tmp_path, saida)
    assert problems[1:4] == [f"--- {saida}", "+++ export of the .c4", f"@@ -0,0 +1,{len(problems) - 4} @@"]
    assert all(line.startswith("+") for line in problems[4:])
    assert modelo.main(["conferir"]) == 1


def test_the_committed_model_loads_by_default():
    m = modelo.load()
    assert m["likec4"] == modelo.LIKEC4
    assert {"elements", "relations", "views", "deployment", "specification"} <= set(m)
    ids = {e["id"] for e in m["elements"]}
    assert all(r["source"] in ids for r in m["relations"])
    assert all(r["target"] in ids for r in m["relations"])


def test_the_readme_the_ci_job_and_modelo_use_the_same_likec4():
    """ci.yml sets the version once, in the job's LIKEC4_VERSION; modelo.py pins it as a constant;
    every command of arquitetura/README.md runs it, and its validate takes the arguments the CI
    step runs. docs/commands.md only points to the README (df-8ppz)."""
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    job = yamlio.load(ci)["jobs"]["arquitetura"]
    assert job["env"]["LIKEC4_VERSION"] == modelo.LIKEC4
    assert ci.count(modelo.LIKEC4) == 1
    assert re.findall(r"likec4@\S*", ci, re.IGNORECASE) == ['likec4@$LIKEC4_VERSION"']
    (step,) = [s for s in job["steps"] if s.get("name") == "Validate the model"]
    (ci_args,) = re.findall(r'likec4@\$LIKEC4_VERSION"?\s+(.*?)\s+2>&1', step["run"])
    assert ci_args.split()[0] == "validate"
    text = (ROOT / "arquitetura" / "README.md").read_text(encoding="utf-8")
    pins = re.findall(r"likec4@\S*", text, re.IGNORECASE)
    assert pins
    assert set(pins) == {f"likec4@{modelo.LIKEC4}"}
    validates = re.findall(r"likec4(@\S+)?\s+(validate[^\n#]*)", text, re.IGNORECASE)
    assert validates
    for pin, args in validates:
        assert pin == f"@{modelo.LIKEC4}", (pin, args)
        assert args.split() == ci_args.split(), args


def test_two_arrows_with_the_same_title_stop_gerar():
    """Numbering repeats would let an id collide with a real title, and editing one arrow's tag
    could swap the numbers: the PR diff would report arrows that did not change."""
    raw = _raw()
    raw["relations"]["1exzn7k"]["title"] = "usa"
    raw["relations"]["copia"] = raw["relations"]["10wqd61"] | {"id": "copia"}
    with pytest.raises(ValueError, match=r"same source, target and title: p -> s\.s2: usa, p -> s: lê; give them"):
        modelo.normalizar(raw)


@pytest.mark.parametrize("acao", ["gerar", "conferir"])
def test_the_cli_shows_a_refused_model_as_a_message(tmp_path, monkeypatch, acao):
    raw = _raw()
    raw["relations"]["1exzn7k"]["title"] = "usa"
    monkeypatch.setattr(modelo, "exportar", lambda fonte: raw)
    saida = tmp_path / "modelo.json"
    monkeypatch.setattr(modelo, "SAIDA", saida)
    with pytest.raises(SystemExit, match="give them distinct titles") as stopped:
        modelo.main([acao])
    assert isinstance(stopped.value.code, str)
    assert not saida.exists()


FAKE_NPX = """#!/bin/sh
echo "$* NO_COLOR=$NO_COLOR" >> "$NPX_LOG"
if [ "$3" = validate ]; then echo "out: 1 warning"; echo "err: bad" >&2; exit "$NPX_VALIDATE_EXIT"; fi
echo '{"elements": {"a": {"id": "a", "kind": "k", "title": "Índice"}}}' > "$7"
"""


@pytest.mark.skipif(sys.platform == "win32", reason="the fake npx is a sh script")
@pytest.mark.parametrize(("validate_exit", "calls"), [(0, 2), (1, 1)])
def test_exportar_validates_before_it_exports(tmp_path, monkeypatch, validate_exit, calls):
    """The export of an invalid model exits 0 and leaves out what it could not read; a warning
    fails the validate (df-il2f)."""
    npx = tmp_path / "bin" / "npx"
    npx.parent.mkdir()
    npx.write_text(FAKE_NPX, encoding="utf-8")
    npx.chmod(0o755)
    log = tmp_path / "calls"
    monkeypatch.setenv("PATH", str(npx.parent))  # only the fake: a mutant must never find a real npx
    monkeypatch.setenv("NPX_LOG", str(log))
    monkeypatch.setenv("NPX_VALIDATE_EXIT", str(validate_exit))
    monkeypatch.delenv("NO_COLOR", raising=False)
    if validate_exit:
        with pytest.raises(SystemExit) as stopped:
            modelo.exportar(tmp_path)
        assert stopped.value.code == "likec4 validate failed (exit 1):\nout: 1 warning\nerr: bad\n"
    else:
        assert modelo.exportar(tmp_path) == {"elements": {"a": {"id": "a", "kind": "k", "title": "Índice"}}}
    pin = f"--yes likec4@{modelo.LIKEC4}"
    expected = [f"{pin} validate --max-warnings 0 {tmp_path} NO_COLOR=1",
                f"{pin} export json --skip-layout -o <saida> {tmp_path} NO_COLOR=1"][:calls]
    calls_made = log.read_text(encoding="utf-8").splitlines()
    assert [re.sub(r" -o \S+ ", " -o <saida> ", call) for call in calls_made] == expected


FAKE_BUILD = """#!/bin/sh
echo "$* NO_COLOR=$NO_COLOR" >> "$NPX_LOG"
if [ "$3" = validate ]; then exit "$NPX_VALIDATE_EXIT"; fi
/bin/mkdir -p "$6"; echo page > "$6/index.html"; echo page > "$6/404.html"
"""


@pytest.mark.skipif(sys.platform == "win32", reason="the fake npx is a sh script")
@pytest.mark.parametrize(("validate_exit", "old_build"), [(0, True), (0, False), (1, True)])
def test_html_validates_then_builds_one_page_into_a_clean_folder(tmp_path, monkeypatch, validate_exit,
                                                                 old_build):
    """The deploy copies arquitetura/dist/index.html to prod (df-oa3j): a page left by an older
    build must not survive, the deploy's fresh tree has no dist/ yet, and an invalid model builds
    nothing."""
    npx = tmp_path / "bin" / "npx"
    npx.parent.mkdir()
    npx.write_text(FAKE_BUILD, encoding="utf-8")
    npx.chmod(0o755)
    log = tmp_path / "calls"
    monkeypatch.setenv("PATH", str(npx.parent))  # only the fake: a mutant must never find a real npx
    monkeypatch.setenv("NPX_LOG", str(log))
    monkeypatch.setenv("NPX_VALIDATE_EXIT", str(validate_exit))
    fonte, saida = tmp_path / "c4", tmp_path / "c4" / "dist" / "index.html"
    fonte.mkdir()
    if old_build:
        saida.parent.mkdir()
        (saida.parent / "stale.html").write_text("old\n", encoding="utf-8")
    monkeypatch.setattr(modelo, "FONTE", fonte)
    monkeypatch.setattr(modelo, "HTML", saida)
    pin = f"--yes likec4@{modelo.LIKEC4}"
    validate = f"{pin} validate --max-warnings 0 {fonte} NO_COLOR=1"
    if validate_exit:
        with pytest.raises(SystemExit, match="likec4 validate failed"):
            modelo.main(["html"])
        assert log.read_text(encoding="utf-8").splitlines() == [validate]
        assert (saida.parent / "stale.html").exists()
        return
    assert modelo.main(["html"]) == 0
    assert log.read_text(encoding="utf-8").splitlines() == [
        validate, f"{pin} build --output-single-file -o {saida.parent} {fonte} NO_COLOR=1"]
    assert sorted(f.name for f in saida.parent.iterdir()) == ["404.html", "index.html"]
    assert saida.read_text(encoding="utf-8") == "page\n"


def test_html_writes_into_arquitetura_dist():
    assert modelo.HTML == modelo.FONTE / "dist" / "index.html"


def test_exportar_without_npx_says_how_to_get_it(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(SystemExit) as stopped:
        modelo.exportar(tmp_path)
    assert stopped.value.code == "npx not found: install Node (arquitetura/README.md)"


@pytest.mark.parametrize("argv", [["conferir", "--fonte", "x"], ["conferir", "--saida", "x"], ["exportar"]])
def test_the_cli_takes_no_path(argv, monkeypatch):
    """A path from the command line would reach the npx call and the file write (Sonar S8705,
    S8707): the CLI only reads arquitetura/ and writes arquitetura/modelo.json. Its only actions
    are gerar, conferir and html."""
    monkeypatch.setattr(modelo, "exportar", lambda fonte: pytest.fail("the CLI ran an export"))
    with pytest.raises(SystemExit) as stopped:
        modelo.main(argv)
    assert stopped.value.code == 2


def test_the_cli_help_is_the_first_line_of_the_docstring(capsys):
    with pytest.raises(SystemExit) as stopped:
        modelo.main(["--help"])
    assert stopped.value.code == 0
    words = " ".join(capsys.readouterr().out.split())  # argparse wraps the text at the terminal width
    assert " ".join(modelo.__doc__.splitlines()[0].split()) in words


@pytest.mark.parametrize(("id_", "top", "hoje"), [
    ("casaHoje", "casaHoje", True), ("casaHoje.servidor.banco", "casaHoje", True),
    ("casaHoje.appAlvo", "casaHoje", True), ("casaAlvo.velhoHoje", "casaAlvo", False),
    ("pluggyAlvo", "pluggyAlvo", False), ("casa", "casa", False), ("casaHojeX.a", "casaHojeX", False)])
def test_the_model_of_an_id_is_its_top_segments_suffix(id_, top, hoje):
    assert modelo.sistema(id_) == top
    assert modelo.e_hoje(id_) is hoje


def _vista(label, *relations, source="p", target="s", kind=None) -> dict:
    """_raw() whose element view `index` draws one edge `source -> target` over `relations`, each
    (id, source, target, title, kind); the export gives an edge the kind of one of its relations."""
    raw = _raw()
    for rid, src, tgt, title, rkind in relations:
        raw["relations"][rid] = {"id": rid, "source": {"model": src}, "target": {"model": tgt}, "title": title,
                                 "kind": rkind}
    raw["views"]["index"]["edges"] = [{"id": "e1", "source": source, "target": target, "label": label,
                                       "kind": kind, "relations": [r[0] for r in relations]}]
    return raw


ABRE = ("r1", "p", "s.s2", "abre", None)
LE = ("r2", "p", "s.s2", "lê", None)


def test_an_edge_drawn_as_dots_fails_conferir_with_its_view_and_pair(tmp_path, monkeypatch, capsys):
    """Rule 3 of arquitetura/README.md: '[...]' tells the reader nothing (df-8x0m.23.47.12)."""
    raw = _vista("[...]", ABRE, LE)
    monkeypatch.setattr(modelo, "exportar", lambda fonte: raw)
    saida = tmp_path / "modelo.json"
    saida.write_text(modelo.texto(modelo.normalizar(raw)), encoding="utf-8")
    monkeypatch.setattr(modelo, "SAIDA", saida)
    assert modelo.main(["conferir"]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "view index: p -> s is drawn as '[...]': give it one title in the view "
        "(include p -> s with { title '...' })"]


@pytest.mark.parametrize(("raw", "shown"), [
    (_vista("abre", ABRE, LE), "abre"),
    (_vista("abre", ABRE, ("r3", "p", "s", "", None)), "abre"),  # an untitled direct arrow gives no title
])
def test_an_edge_showing_one_of_several_joined_titles_is_ambiguous(raw, shown):
    """LikeC4 1.61.1 sometimes shows one joined title and hides the rest, with no '[...]'."""
    assert modelo.arestas_ambiguas(raw) == [
        f"view index: p -> s joins 2 relations and shows only {shown!r}: give it a title of its own in "
        "the view, none of the joined ones (include p -> s with { title '...' }), or draw an arrow "
        "straight between the two"]


@pytest.mark.parametrize("raw", [
    _vista("Título da vista", ABRE, LE),  # the view gives the title (`with { title }`)
    _vista("junta", ABRE, ("r3", "p", "s", "junta", None)),  # a direct arrow gives it
    _vista("abre", ABRE, ("r3", "p", "s.s3", "abre", None)),  # no direct arrow, one title for all
    _vista("abre", ABRE),
    _vista(None, ABRE, ("r3", "p", "s", "", None)),  # an untitled direct arrow, drawn untitled
])
def test_an_edge_that_reads_at_its_word_passes(raw):
    assert modelo.arestas_ambiguas(raw) == []


@pytest.mark.parametrize(("label", "kind", "drawn"), [
    ("lê", "leitura", "leitura"), ("Título da vista", "leitura", "leitura"), ("lê", None, "(none)")])
def test_an_edge_joining_kinds_is_ambiguous_even_with_a_title(label, kind, drawn):
    """A leitura joined with plain arrows comes out leitura, dotted; neither a direct arrow nor a
    view title changes the kind."""
    raw = _vista(label, ("r3", "p", "s", "lê", None), ("r4", "p", "s.s2", "copia", "leitura"), kind=kind)
    assert modelo.arestas_ambiguas(raw) == [
        f"view index: p -> s joins relations of kinds (none), leitura and is drawn as {drawn}: "
        "give the arrows behind it one kind, or exclude the odd one from the view "
        "(exclude <child> -> <target>)"]


def test_a_deployment_view_edge_reads_the_deployment_relations():
    raw = _raw()
    raw["views"]["impl"]["edges"] = [{"id": "d1", "source": "prod.pc.inst", "target": "prod.pc", "label": "[...]",
                                      "relations": ["2vs8yc"]}]
    assert modelo.arestas_ambiguas(raw) == [
        "view impl: prod.pc.inst -> prod.pc is drawn as '[...]': give it one title in the view "
        "(include prod.pc.inst -> prod.pc with { title '...' })"]


@pytest.mark.parametrize("raw", [{}, {"deployments": {}}])
def test_an_export_without_views_or_relations_has_no_edge_to_check(raw):
    assert modelo.arestas_ambiguas(raw) == []


def test_dynamic_steps_are_not_checked_and_an_unknown_relation_fails_loudly():
    raw = _raw()
    raw["views"]["fluxo"]["edges"][0]["label"] = "[...]"
    assert modelo.arestas_ambiguas(raw) == []
    raw["views"]["index"]["edges"][0]["relations"] = ["nenhuma"]
    with pytest.raises(ValueError, match="view index: edge e1 names an unknown relation 'nenhuma'"):
        modelo.arestas_ambiguas(raw)


def _colorida(color, *relations, source="p", target="s") -> dict:
    """_vista whose edge is drawn `color` over `relations`, each (id, source, target, title, tags); in
    _raw() #novo is grass and #muda tomato, and an unmarked relation is LikeC4's gray."""
    raw = _vista("Título da vista", *((rid, src, tgt, title, None) for rid, src, tgt, title, _ in relations),
                 source=source, target=target)
    for rid, *_, tags in relations:
        raw["relations"][rid]["tags"] = list(tags)
    raw["views"]["index"]["edges"][0]["color"] = color
    return raw


DIRETA = ("r3", "p", "s", "junta", ())
NOVA = ("r4", "p", "s.s2", "abre", ("novo",))
MUDA = ("r5", "p", "s.s3", "lê", ("muda",))


@pytest.mark.parametrize(("raw", "problem"), [
    (_colorida("grass", DIRETA, NOVA),
     "joins relations marked (no mark), #novo and is drawn grass, not gray, the colour of the arrow straight "
     "between the two: give it that colour after the tag rules (include p -> s with { color gray })"),
    (_colorida("tomato", NOVA, MUDA),
     "joins relations marked #novo, #muda and is drawn tomato, the colour the tag rules pick from one of them: "
     "give it the colour of the edge after the tag rules (include p -> s with { color ... }), or draw an "
     "arrow straight between the two"),
    (_colorida("gray", NOVA, MUDA, ("r6", "p", "s.s4", "sai", ("sai",))),  # #sai has no colour: gray
     "joins relations marked #novo, #muda, #sai and is drawn gray, the colour the tag rules pick from one of "
     "them: give it the colour of the edge after the tag rules (include p -> s with { color ... }), or draw "
     "an arrow straight between the two"),
])
def test_an_edge_joining_marks_with_a_colour_picked_by_the_tag_rules_is_ambiguous(raw, problem):
    """README, component rules (df-8x0m.23.47.17): the tag rules give a joined edge the colour of the
    last mark any of its relations has, which tells the reader the wrong change."""
    assert modelo.arestas_ambiguas(raw) == [f"view index: p -> s {problem}"]


@pytest.mark.parametrize("raw", [
    _colorida("gray", DIRETA, NOVA),  # the direct arrow's colour
    _colorida("grass", ("r3", "p", "s", "junta", ("novo",)), MUDA),
    _colorida("grass", NOVA, MUDA),  # no direct arrow: a colour the tag rules do not pick, given by the view
    _colorida("tomato", MUDA, ("r6", "p", "s.s4", "copia", ("muda",))),  # one mark: no rule
    _colorida("red", ("r3", "p", "s", "junta", ()), ("r6", "p", "s.s4", "copia", ())),
])
def test_an_edge_joining_marks_with_the_colour_of_its_level_passes(raw):
    assert modelo.arestas_ambiguas(raw) == []


def _conteineres(*relations, label="Título da vista", nodes=("p", "s")) -> dict:
    """_raw() with the view hoje-conteineres over `nodes` and one edge p -> s labelled `label`;
    `relations` are (id, source, target, title), in the model whether the view draws them or not."""
    raw = _raw()
    raw["relations"] = {rid: {"id": rid, "source": {"model": src}, "target": {"model": tgt}, "title": title}
                        for rid, src, tgt, title in relations}
    raw["views"]["hoje-conteineres"] = {"_type": "element", "id": "hoje-conteineres",
                                        "nodes": [{"id": n} for n in nodes],
                                        "edges": [{"id": "e", "source": "p", "target": "s", "label": label,
                                                   "relations": [r[0] for r in relations]}]}
    return raw


RESUMO = ("c", "p", "s", "resume")
UMA = ("a", "p.x", "s.y", "abre")
OUTRA = ("b", "p.x", "s.z", "lê")


@pytest.mark.parametrize(("raw", "problem"), [
    (_conteineres(RESUMO, UMA, label="resume"),
     "has a direct arrow over one component arrow ('abre'): remove the direct arrow, the view shows that "
     "one's title (README rule 5)"),
    (_conteineres(UMA, OUTRA, label="abre"),
     "joins 2 component arrows with no direct arrow: draw one in hoje.c4 whose title sums them up "
     "(README rule 5)"),
    (_conteineres(UMA, OUTRA, label="abre", nodes=("p", "s", "s.w")),  # s.w draws none of the two
     "joins 2 component arrows with no direct arrow: draw one in hoje.c4 whose title sums them up "
     "(README rule 5)"),
])
def test_rule_5_wants_a_direct_container_arrow_exactly_over_several(raw, problem):
    """README rule 5 (df-8x0m.23.47.21): the direct arrow is the summary of several; over one it is a
    second title that goes stale."""
    assert modelo.regra5(raw) == [f"view hoje-conteineres: p -> s {problem}"]


@pytest.mark.parametrize("raw", [
    _conteineres(RESUMO, UMA, OUTRA, label="resume"),
    _conteineres(UMA, label="abre"),
    _conteineres(RESUMO, label="resume"),  # a container with no components: its own arrow
    _conteineres(UMA, OUTRA),  # several with no direct arrow, titled by the view
    _conteineres(UMA, OUTRA, label="abre", nodes=("p", "s", "s.y")),  # s.y is its own node: one per pair
    _conteineres(RESUMO, UMA, nodes=("p",)),  # s is not a node of the view
    {},
])
def test_rule_5_passes_a_summary_over_several_and_none_over_one(raw):
    assert modelo.regra5(raw) == []


def test_rule_5_pairs_only_two_different_nodes_of_the_view():
    """df-gvt3: a relation with an end outside the view, or with both ends in one node, makes no pair
    beside the pair the view does draw."""
    raw = _conteineres(RESUMO, UMA, ("d", "p.x", "fora", "sai"), ("e", "p.x", "p.w", "chama"), label="resume")
    assert modelo.regra5(raw) == [
        "view hoje-conteineres: p -> s has a direct arrow over one component arrow ('abre'): remove the direct "
        "arrow, the view shows that one's title (README rule 5)"]


def test_conferir_reports_rule_5(tmp_path, monkeypatch, capsys):
    raw = _conteineres(RESUMO, UMA, label="resume")
    monkeypatch.setattr(modelo, "exportar", lambda fonte: raw)
    saida = tmp_path / "modelo.json"
    saida.write_text(modelo.texto(modelo.normalizar(raw)), encoding="utf-8")
    monkeypatch.setattr(modelo, "SAIDA", saida)
    assert modelo.main(["conferir"]) == 1
    assert "README rule 5" in capsys.readouterr().out


def test_an_edge_with_no_title_over_a_titled_relation_names_what_it_hides():
    """df-w7nk: with no label the edge shows the untitled relation and hides 'abre' (case 2 of rule 3)."""
    raw = _vista(None, ABRE, LE, ("r3", "p", "s.s3", "", None))
    assert modelo.arestas_ambiguas(raw) == [
        "view index: p -> s joins 3 relations and comes out with no title, hiding 'abre', 'lê': give it a "
        "title of its own in the view (include p -> s with { title '...' }), or draw an arrow straight "
        "between the two"]


@pytest.mark.parametrize(("end", "named"), [("p.x", "p"), ("s.y", "s")])
def test_rule_5_refuses_a_direct_arrow_alone_when_an_end_has_components(end, named):
    """A container with components does nothing itself: the arrow goes from or to its component."""
    raw = _conteineres(RESUMO, label="resume")
    raw["elements"][end] = {"id": end, "kind": "componente", "title": end}
    assert modelo.regra5(raw) == [
        f"view hoje-conteineres: p -> s has a direct arrow and no component arrow, though {named} has "
        "components: draw the arrow from or to the component that does it (README rule 5)"]


@pytest.mark.parametrize(("raw", "hidden"), [
    (_vista(None, ABRE, ("r3", "p", "s.s3", "", None)), "'abre'"),  # two titles, one of them none
    (_vista(None, ABRE, LE), "'abre', 'lê'"),
])
def test_an_untitled_edge_over_two_titles_names_them(raw, hidden):
    assert modelo.arestas_ambiguas(raw) == [
        f"view index: p -> s joins 2 relations and comes out with no title, hiding {hidden}: give it a title "
        "of its own in the view (include p -> s with { title '...' }), or draw an arrow straight between the two"]


def test_an_untitled_edge_over_one_title_passes():
    """LikeC4 shows the only title there is."""
    assert modelo.arestas_ambiguas(_vista(None, ABRE)) == []


def test_two_direct_arrows_of_different_marks_both_name_their_colour():
    raw = _colorida("red", ("r3", "p", "s", "junta", ("novo",)), ("r7", "p", "s", "outra", ("muda",)), NOVA)
    assert modelo.arestas_ambiguas(raw) == [
        "view index: p -> s joins relations marked #novo, #muda and is drawn red, not grass or tomato, the colour "
        "of the arrow straight between the two: give it that colour after the tag rules "
        "(include p -> s with { color grass })"]


def test_a_mark_with_no_colour_in_the_specification_is_gray():
    raw = _colorida("gray", NOVA, ("r6", "p", "s.s4", "sai", ("sai",)))
    raw["specification"]["tags"]["sai"] = {}
    assert len(modelo.arestas_ambiguas(raw)) == 1


def test_rule_5_names_an_untitled_component_arrow_and_reads_an_unlabelled_edge():
    assert modelo.regra5(_conteineres(RESUMO, ("a", "p.x", "s.y", ""), label="resume")) == [
        "view hoje-conteineres: p -> s has a direct arrow over one component arrow (''): remove the direct "
        "arrow, the view shows that one's title (README rule 5)"]
    assert modelo.regra5(_conteineres(("a", "p.x", "s.y", ""), OUTRA, label=None)) == [
        "view hoje-conteineres: p -> s joins 2 component arrows with no direct arrow: draw one in hoje.c4 "
        "whose title sums them up (README rule 5)"]


def test_rule_5_takes_the_deepest_node_of_each_end():
    raw = _conteineres(RESUMO, UMA, OUTRA, label="resume", nodes=("p", "s", "s.z"))
    raw["views"]["hoje-conteineres"]["edges"].append(
        {"id": "e2", "source": "p", "target": "s.z", "label": "lê", "relations": ["b"]})
    assert modelo.regra5(raw) == [
        "view hoje-conteineres: p -> s has a direct arrow over one component arrow ('abre'): remove the direct "
        "arrow, the view shows that one's title (README rule 5)"]


def test_the_readme_lists_every_step_of_the_ci_job_and_commands_md_only_points_to_it():
    """df-8ppz: one place lists the job's steps; docs/commands.md repeats none of them."""
    job = yamlio.load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))["jobs"]["arquitetura"]
    scripts = [re.search(r"scripts/arquitetura/\S+\.py( conferir)?", s["run"]) for s in job["steps"] if "run" in s]
    scripts = [m.group(0) for m in scripts if m]
    assert len(scripts) == 6
    readme = (ROOT / "arquitetura" / "README.md").read_text(encoding="utf-8")
    steps = readme.split("Rode os mesmos antes do PR", 1)[1].split("```", 2)[1]
    posicoes = [steps.find(s) for s in scripts]
    assert -1 not in posicoes, scripts
    assert posicoes == sorted(posicoes), scripts
    commands = (ROOT / "docs" / "commands.md").read_text(encoding="utf-8")
    section = commands.split("## Architecture drawings", 1)[1].split("\n## ", 1)[0]
    assert "arquitetura/README.md" in section
    assert "likec4@" not in section
    assert "scripts/arquitetura/" not in section
    assert "/tmp/" not in section


@pytest.mark.parametrize(("valor", "esperado"), [
    (None, []), (0, []), ({}, []), ("", []), (["", "x"], ["x"]), ("a.py", ["a.py"]), (["a.py", "b.py"], ["a.py", "b.py"])])
def test_codigo_is_a_list_without_empty_paths(valor, esperado):
    """df-kvtn: a "" path would prefix every file and own everything."""
    assert modelo.codigo({"metadata": {"codigo": valor}}) == esperado


@pytest.mark.parametrize(("valor", "esperado"), [(None, []), (0, []), ("", [""]), (["", "x"], ["", "x"])])
def test_codigo_keeps_empty_paths_when_asked(valor, esperado):
    """df-kw3t: rule 1 of componentes.py has to see an empty path to refuse it."""
    assert modelo.codigo({"metadata": {"codigo": valor}}, vazios=True) == esperado
