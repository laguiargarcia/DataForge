"""scripts/arquitetura/marcas.py: every element or relation of the target that differs from today
carries one of the tags novo, muda, sai and the id of an open bead (df-8x0m.23.37). The format and
presence are checked from the model alone (CI); whether the bead is open needs bd (--bd, local)."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest
from hypothesis import given, strategies as st

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "arquitetura" / "marcas.py"
_spec = importlib.util.spec_from_file_location("arquitetura_marcas", SCRIPT)
marcas = importlib.util.module_from_spec(_spec)
sys.modules["arquitetura_marcas"] = marcas
_spec.loader.exec_module(marcas)


def element(fqn, tags=(), metadata=None):
    return {"id": fqn, "kind": "conteiner", "title": fqn, "tags": list(tags), "metadata": metadata or {}}


def relation(source, target, tags=(), metadata=None, title="usa"):
    return {"id": f"{source} -> {target}: {title}", "source": source, "target": target, "title": title,
            "tags": list(tags), "metadata": metadata or {}}


def model(elements=(), relations=()):
    return {"elements": list(elements), "relations": list(relations)}


GOOD = model(
    [element("casaAlvo.app", ["muda"], {"bead": "df-a.1"}),
     element("fonteAlvo", ["novo"], {"bead": ["df-a.2", "df-b"]}),
     element("casaAlvo.velho", ["sai"], {"bead": "df-a.3"}),
     element("casaAlvo.igual"),
     element("casaAlvo.outro", ["emProd"])],
    [relation("casaAlvo.app", "casaAlvo.igual", ["muda"], {"bead": "df-a.1"}),
     relation("casaAlvo.igual", "fonteAlvo")],
)


def test_a_fully_marked_model_passes():
    assert marcas.problems(GOOD) == []


def test_a_marked_element_without_a_bead_fails():
    found = marcas.problems(model([element("casaAlvo.app", ["novo"])]))
    assert len(found) == 1
    assert "casaAlvo.app" in found[0]
    assert "sem metadata" in found[0]


def test_a_marked_relation_without_a_bead_fails_and_is_named_by_its_ends():
    found = marcas.problems(model(relations=[relation("casa.a", "casa.b", ["sai"], title="grava")]))
    assert len(found) == 1
    assert "casa.a -> casa.b: grava" in found[0]


def test_two_of_the_three_tags_fail():
    found = marcas.problems(model([element("xAlvo", ["novo", "muda"], {"bead": "df-a"})]))
    assert len(found) == 1
    assert "#muda" in found[0]
    assert "#novo" in found[0]


@pytest.mark.parametrize("bead", ["", "df-", "DF-1", "df-1 ", "df-1\n", "gf-1", "df-a..1", "df-a.x", "#df-a"])
def test_a_malformed_bead_id_fails(bead):
    found = marcas.problems(model([element("xAlvo", ["muda"], {"bead": bead})]))
    assert len(found) == 1
    assert "malformado" in found[0]


@pytest.mark.parametrize("value", [[], ["df-a", 3], {"id": "df-a"}, 7])
def test_a_bead_value_that_is_not_ids_fails(value):
    assert len(marcas.problems(model([element("xAlvo", ["muda"], {"bead": value})]))) == 1


def test_a_bead_without_a_tag_fails():
    found = marcas.problems(model([element("xAlvo", [], {"bead": "df-a"})]))
    assert len(found) == 1
    assert "sem marca" in found[0]


def test_a_missing_section_counts_as_empty():
    assert marcas.problems({}) == []


@pytest.mark.parametrize("tag", marcas.TAGS)
@pytest.mark.parametrize("fqn", ["casaHoje", "casaHoje.servidorHoje", "casaHoje.servidor.banco"])
def test_a_marked_element_of_today_fails(tag, fqn):
    found = marcas.problems(model([element("casaHoje"), element(fqn, [tag], {"bead": "df-a"})]))
    assert len(found) == 1
    assert found[0].startswith(f"{fqn}: #{tag} no modelo de hoje")


@pytest.mark.parametrize("tag", marcas.TAGS)
@pytest.mark.parametrize(("source", "target", "count"), [  # count 2: the arrow also crosses models
    ("casaHoje.app", "casaHoje.servidor", 1), ("donoHoje", "casaAlvo.app", 2), ("casaAlvo.app", "pluggyHoje", 2)])
def test_a_marked_relation_with_an_end_in_today_fails(tag, source, target, count):
    found = marcas.problems(model(relations=[relation(source, target, [tag], {"bead": "df-a"})]))
    assert len(found) == count
    assert found[0].startswith(f"{source} -> {target}: usa: #{tag} no modelo de hoje")


def test_a_marked_item_of_today_without_a_bead_names_both_problems():
    found = marcas.problems(model([element("donoHoje", ["novo"])]))
    assert len(found) == 2


def test_unmarked_items_of_today_pass():
    today = model([element("casaHoje"), element("casaHoje.app", ["leitura"])],
                  [relation("donoHoje", "casaHoje.app")])
    assert marcas.problems(today) == []


@pytest.mark.parametrize("top", ["casa", "fonteNova", "casaHojeX", "alvo", "hoje", "casa_Alvo2"])
def test_a_top_level_element_named_neither_today_nor_target_fails(top):
    found = marcas.problems(model([element(top), element(f"{top}.filho")]))
    assert len(found) == 1
    assert repr(top) in found[0]
    assert "Hoje" in found[0]
    assert "Alvo" in found[0]
    assert "(hoje.c4)" not in found[0]  # the files that extend casaHoje are today's model too


def test_the_suffix_counts_only_on_the_top_level_segment():
    """A child named ...Hoje under a target system is the target's; a child ...Alvo under today is today's."""
    assert marcas.problems(model([element("casaAlvo"), element("casaAlvo.velhoHoje", ["sai"], {"bead": "df-a"})])) == []
    found = marcas.problems(model([element("casaHoje"), element("casaHoje.appAlvo", ["muda"], {"bead": "df-a"})]))
    assert len(found) == 1
    assert "casaHoje.appAlvo" in found[0]


def instance(element_, tags=(), metadata=None, id_="prod.servidor"):
    return {"id": id_, "element": element_, "title": id_, "tags": list(tags), "metadata": metadata or {}}


@pytest.mark.parametrize("tag", marcas.TAGS)
@pytest.mark.parametrize("element_", ["casaHoje", "casaHoje.servidorHoje", "pluggyHoje.api"])
def test_a_marked_deployment_instance_of_a_today_element_fails(tag, element_):
    found = marcas.problems({"deployment": {"instances": [instance(element_, [tag], {"bead": "df-a"})]}})
    assert len(found) == 1
    assert found[0].startswith(f"prod.servidor (instância de {element_}): #{tag} no modelo de hoje")


@pytest.mark.parametrize("tags", [(), ("novo",)])
def test_a_deployment_instance_of_a_target_element_fails_marked_or_not(tags):
    deployed = {"instances": [instance("casaAlvo.servidorAlvo", tags, {"bead": "df-a"} if tags else None)]}
    found = marcas.problems({"deployment": deployed})
    assert len(found) == 1
    assert found[0].startswith("prod.servidor (instância de casaAlvo.servidorAlvo): a implantação é de hoje")


@pytest.mark.parametrize("tags", [(), ("novo",)])
@pytest.mark.parametrize(("source", "target"), [("casaAlvo.servidorAlvo", "casaHoje.lagoHoje"),
                                                ("casaHoje.lagoHoje", "casaAlvo.servidorAlvo")])
def test_a_relation_between_today_and_target_fails_marked_or_not(source, target, tags):
    arrow = relation(source, target, tags, {"bead": "df-a"} if tags else None, title="leitura")
    found = [p for p in marcas.problems(model(relations=[arrow])) if "seta entre o modelo de hoje e o alvo" in p]
    assert found == [f"{source} -> {target}: leitura: seta entre o modelo de hoje e o alvo; "
                     "cada seta liga dois elementos do mesmo modelo (df-q09j)"]


def test_deployment_nodes_and_relations_stay_outside_the_today_rule():
    """Their ids are deployment ids, not model ids: no suffix tells the model."""
    node = {"id": "pcHoje", "kind": "maquina", "tags": ["novo"], "metadata": {"bead": "df-a"}}
    arrow = relation("pcHoje.a", "pcHoje.b", ["muda"], {"bead": "df-a"})
    assert marcas.problems({"deployment": {"nodes": [node], "relations": [arrow]}}) == []


TOPS = st.from_regex(r"[a-z][a-zA-Z]{0,8}(Hoje|Alvo)?", fullmatch=True)


@given(top=TOPS, child=st.booleans(), tag=st.sampled_from(marcas.TAGS))
def test_a_well_formed_mark_passes_exactly_on_a_target_element(top, child, tag):
    mark = ([tag], {"bead": "df-a"})
    elements = [element(top), element(f"{top}.filho", *mark)] if child else [element(top, *mark)]
    assert (marcas.problems(model(elements)) == []) == top.endswith("Alvo")


@given(source=TOPS, target=TOPS, tag=st.sampled_from(marcas.TAGS))
def test_a_well_formed_marked_relation_passes_exactly_when_no_end_is_today(source, target, tag):
    found = marcas.problems(model(relations=[relation(f"{source}.a", f"{target}.b", [tag], {"bead": "df-a"})]))
    assert (found == []) == (not source.endswith("Hoje") and not target.endswith("Hoje"))


IDS = st.from_regex(r"df-[a-z0-9]{1,6}(\.[0-9]{1,3}){0,3}", fullmatch=True)


@given(tags=st.lists(st.sampled_from(marcas.TAGS), unique=True), beads=st.lists(IDS, max_size=3))
def test_an_item_passes_exactly_when_it_has_one_tag_and_some_well_formed_bead(tags, beads):
    metadata = {"bead": beads} if beads else {}
    found = marcas.problems(model([element("xAlvo", tags, metadata)]))
    assert (found == []) == ((len(tags) == 1 and bool(beads)) or (not tags and not beads))


def test_marked_beads_maps_each_bead_to_what_it_marks():
    assert marcas.marked_beads(GOOD) == {
        "df-a.1": ["casaAlvo.app", "casaAlvo.app -> casaAlvo.igual: usa"],
        "df-a.2": ["fonteAlvo"], "df-b": ["fonteAlvo"], "df-a.3": ["casaAlvo.velho"]}


def test_bd_problems_name_closed_and_unknown_beads():
    status = {"df-a.1": "open", "df-a.2": "in_progress", "df-b": "closed", "df-a.3": None}.get
    found = marcas.bd_problems(GOOD, status)
    assert len(found) == 2
    assert "df-b" in found[0]
    assert "fechado" in found[0]
    assert "fonteAlvo" in found[0]
    assert "df-a.3" in found[1]
    assert "não existe" in found[1]


def test_main_reads_the_model_file_and_exits_1_with_the_problems(tmp_path, monkeypatch, capsys):
    path = tmp_path / "modelo.json"
    monkeypatch.setattr(marcas.modelo, "SAIDA", path)
    path.write_text(json.dumps(model([element("xAlvo", ["novo"])])), encoding="utf-8")
    assert marcas.main([]) == 1
    assert "xAlvo" in capsys.readouterr().out
    path.write_text(json.dumps(GOOD), encoding="utf-8")
    assert marcas.main([]) == 0


@pytest.mark.parametrize("argv", [["arquitetura/modelo.json"], ["--bd", "x.json"], ["--json"]])
def test_main_refuses_any_argument_but_bd(argv, monkeypatch, capsys):
    monkeypatch.setattr(marcas.modelo, "load", lambda *_a: pytest.fail("read the model"))
    assert marcas.main(argv) == 2
    assert "argumento desconhecido" in capsys.readouterr().err


def test_main_with_bd_asks_bd_once_for_all_beads(tmp_path, monkeypatch, capsys):
    path = tmp_path / "modelo.json"
    monkeypatch.setattr(marcas.modelo, "SAIDA", path)
    path.write_text(json.dumps(GOOD), encoding="utf-8")
    calls = []

    def statuses(beads):
        calls.append(beads)
        return {b: "closed" if b == "df-b" else "open" for b in beads}

    monkeypatch.setattr(marcas, "bd_statuses", statuses)
    assert marcas.main(["--bd"]) == 1
    assert "df-b" in capsys.readouterr().out
    assert len(calls) == 1


def fake_run(returncode=0, stdout="", stderr="", error=None):
    def run(*_args, **_kwargs):
        if error:
            raise error
        return subprocess.CompletedProcess([], returncode, stdout, stderr)
    return run


def test_bd_statuses_is_one_call_with_every_id(monkeypatch):
    seen = []

    def run(cmd, **_kwargs):
        seen.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, '[{"id": "df-a", "status": "closed"}]', "")

    monkeypatch.setattr(marcas.subprocess, "run", run)
    assert marcas.bd_statuses(["df-a", "df-x"]) == {"df-a": "closed"}
    assert len(seen) == 1
    assert seen[0][-2:] == ["--id", "df-a,df-x"]


def test_bd_statuses_of_no_bead_does_not_call_bd(monkeypatch):
    monkeypatch.setattr(marcas.subprocess, "run", lambda *_a, **_k: pytest.fail("called bd"))
    assert marcas.bd_statuses([]) == {}


def test_bd_statuses_when_none_exists_is_empty(monkeypatch):
    monkeypatch.setattr(marcas.subprocess, "run", fake_run(0, "[]"))
    assert marcas.bd_statuses(["df-x"]) == {}


@pytest.mark.parametrize("run", [
    fake_run(1, "", "database is locked"),
    fake_run(0, "not json"),
    fake_run(0, '{"a": 1}'),
    fake_run(error=FileNotFoundError("bd")),
    fake_run(error=subprocess.TimeoutExpired("bd", 20)),
])
def test_bd_statuses_raises_when_bd_fails_instead_of_calling_the_bead_missing(monkeypatch, run):
    monkeypatch.setattr(marcas.subprocess, "run", run)
    with pytest.raises(marcas.BdUnavailable):
        marcas.bd_statuses(["df-a"])


HOOK = Path(__file__).resolve().parent.parent / "scripts" / "arquitetura" / "marcas-bd.sh"
FAKE_BD = """#!{python}
import json, sys
ids = sys.argv[sys.argv.index("--id") + 1].split(",")
open("{log}", "a").write(" ".join(ids) + "\\n")
known = {{"df-a": "open", "df-c": "closed"}}
if "df-fail" in ids:
    sys.exit("database is locked")
print(json.dumps([{{"id": i, "status": known[i]}} for i in ids if i in known]))
"""


posix_only = pytest.mark.skipif(
    sys.platform == "win32",
    reason="the hook is a bash script run by pre-commit on Linux",
)


def run_hook(tmp_path, beads, with_bd=True):
    """The pre-commit hook on a model marked with `beads`, PATH replaced by a dir with a fake bd."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "bd.log"
    if with_bd:
        bd = bindir / "bd"
        bd.write_text(FAKE_BD.format(python=sys.executable, log=log), encoding="utf-8")
        bd.chmod(0o755)
    repo = tmp_path / "repo"  # the hook and marcas.py copied, so they read this repo's model
    (repo / "scripts" / "arquitetura").mkdir(parents=True)
    for f in ("marcas-bd.sh", "marcas.py", "modelo.py", "__init__.py"):
        src = HOOK.parent / f
        if src.exists():
            (repo / "scripts" / "arquitetura" / f).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    (repo / "arquitetura").mkdir()
    (repo / "arquitetura" / "modelo.json").write_text(
        json.dumps(model([element("xAlvo", ["muda"], {"bead": beads})])), encoding="utf-8")
    env = {"PATH": str(bindir), "PYTHON": sys.executable}
    r = subprocess.run(["/bin/bash", str(repo / "scripts" / "arquitetura" / "marcas-bd.sh")], env=env,
                       capture_output=True, text=True, check=False)
    return r, (log.read_text(encoding="utf-8").splitlines() if log.exists() else [])


@posix_only
def test_hook_fails_on_a_missing_and_a_closed_bead_with_one_bd_call(tmp_path):
    r, calls = run_hook(tmp_path, ["df-a", "df-c", "df-zzzz9"])
    assert r.returncode == 1
    assert "df-zzzz9 não existe no bd" in r.stdout
    assert "df-c está fechado" in r.stdout
    assert calls == ["df-a df-c df-zzzz9"]


@posix_only
def test_hook_passes_on_open_beads(tmp_path):
    r, _ = run_hook(tmp_path, ["df-a"])
    assert r.returncode == 0, r.stdout + r.stderr


@posix_only
def test_hook_fails_open_without_bd(tmp_path):
    r, _ = run_hook(tmp_path, ["df-zzzz9"], with_bd=False)
    assert r.returncode == 0
    assert "marcas: --bd check skipped (bd not on PATH)" in r.stdout


@posix_only
def test_hook_fails_open_when_bd_fails(tmp_path):
    r, _ = run_hook(tmp_path, ["df-zzzz9", "df-fail"])
    assert r.returncode == 0
    assert "marcas: --bd check skipped (bd failed or timed out)" in r.stdout


def test_main_exits_2_when_bd_fails_and_still_prints_the_format_problems(tmp_path, monkeypatch, capsys):
    path = tmp_path / "modelo.json"
    monkeypatch.setattr(marcas.modelo, "SAIDA", path)
    path.write_text(json.dumps(model([element("xAlvo", ["novo"]), element("yAlvo", ["muda"], {"bead": "df-a"})])),
                    encoding="utf-8")
    monkeypatch.setattr(marcas.subprocess, "run", fake_run(1, "", "database is locked"))
    assert marcas.main(["--bd"]) == 2
    out, err = capsys.readouterr()
    assert "xAlvo: #novo sem metadata" in out
    assert "database is locked" in err


def test_the_versioned_model_is_fully_marked():
    """The real model: every mark of arquitetura/ carries a well-formed bead (CI's half)."""
    assert marcas.problems(marcas.modelo.load()) == []


def componente(fqn, codigo=None, leaf=None):
    """A component titled by its leaf without the model suffix (or `leaf`, for a GEMEOS twin), so the
    Hoje and Alvo twins match."""
    leaf = leaf or fqn.rsplit(".", 1)[-1].removesuffix("Hoje").removesuffix("Alvo")
    return {**element(fqn, metadata={"codigo": codigo} if codigo else None), "kind": "componente",
            "title": leaf, "description": f"o {leaf}"}


ESPELHO = model(
    [componente("casaHoje.dfHoje.apiHoje", "dataforge/api"), componente("casaHoje.dfHoje.motorHoje", ["m.py"]),
     componente("casaHoje.ninhoHoje.servidorHoje"), element("casaHoje.dbDataforgeHoje"),
     componente("casaAlvo.dfAlvo.apiAlvo", "dataforge/api"), componente("casaAlvo.dfAlvo.motorAlvo", ["m.py"]),
     componente("casaAlvo.dfAlvo.rotaTabelasAlvo", ["dataforge/api/routers/tables.py"], leaf="api"),
     componente("casaHoje.dfHoje.appsHoje", ["dataforge/apps.py"]),
     componente("casaAlvo.dfAlvo.appsAlvo", ["dataforge/apps.py", "dataforge/api/routers/apps.py"]),
     componente("casaAlvo.servidorAlvo.nucleoAlvo", leaf="servidor"),
     componente("casaHoje.dfHoje.historicoHoje", ["h.py"]),
     componente("casaAlvo.dfAlvo.historicoRunsAlvo", ["h.py"], leaf="historico"),
     element("casaAlvo.historicoAlvo")],
    [relation("casaHoje.dfHoje.apiHoje", "casaHoje.dfHoje.motorHoje", metadata={"codigo": ["a.py"]}),
     relation("casaHoje.ninhoHoje.servidorHoje", "casaHoje.dbDataforgeHoje", metadata={"codigo": ["n.py"]},
              title="grava"),
     relation("casaAlvo.dfAlvo.apiAlvo", "casaAlvo.dfAlvo.motorAlvo", metadata={"codigo": ["a.py"]}),
     relation("casaAlvo.dfAlvo.rotaTabelasAlvo", "casaAlvo.dfAlvo.motorAlvo", metadata={"codigo": ["a.py"]}),
     relation("casaAlvo.servidorAlvo.nucleoAlvo", "casaAlvo.historicoAlvo", metadata={"codigo": ["n.py"]},
              title="grava"),
     relation("casaAlvo.dfAlvo.apiAlvo", "casaAlvo.historicoAlvo", ["novo"], {"bead": "df-a.1"}),
     relation("casaAlvo.dfAlvo", "casaAlvo.historicoAlvo", title="resumo do alvo")],
)


def test_every_unmarked_target_component_arrow_mirrors_one_of_today():
    """df-8x0m.23.47.20: the Hoje twin of each end (README exceptions too), same title and codigo;
    marked arrows and container arrows stay out."""
    assert marcas.problems(ESPELHO) == []


@pytest.mark.parametrize(("change", "problem"), [
    ({"title": "outro"}, "seta sem marca sem par no hoje (casaHoje.dfHoje.apiHoje -> casaHoje.dfHoje.motorHoje "
                         "com o mesmo título); ponha a marca da mudança ou copie o título e o codigo da seta de hoje"),
    ({"metadata": {"codigo": ["b.py"]}},
     "seta sem marca com codigo diferente do da seta de hoje casaHoje.dfHoje.apiHoje -> casaHoje.dfHoje.motorHoje: "
     "usa; ponha a marca da mudança ou copie o codigo de hoje"),
    ({"target": "casaAlvo.novoAlvo"}, "seta sem marca e casaAlvo.novoAlvo sem gêmeo único no hoje (o id com "
                                      "Hoje no lugar de Alvo, ou GEMEOS); ponha a marca da mudança"),
])
def test_an_unmarked_target_component_arrow_out_of_step_with_today_fails(change, problem):
    broken = json.loads(json.dumps(ESPELHO))
    arrow = broken["relations"][2]
    arrow.update(change)
    assert marcas.problems(broken) == [f"{arrow['id']}: {problem}"]


def test_an_unmarked_arrow_codigo_as_a_string_equals_the_same_list_of_one():
    """The export writes a list of one as a string: 'a.py' and ['a.py'] are the same codigo."""
    same = json.loads(json.dumps(ESPELHO))
    same["relations"][2]["metadata"]["codigo"] = "a.py"
    assert marcas.problems(same) == []


def test_a_today_leaf_name_used_twice_has_no_twin():
    broken = json.loads(json.dumps(ESPELHO))
    broken["elements"].append(componente("casaHoje.outroHoje.motorHoje"))
    assert [p.split(": ", 1)[0] for p in marcas.problems(broken)] == [
        "casaAlvo.dfAlvo.motorAlvo", "casaAlvo.dfAlvo.apiAlvo -> casaAlvo.dfAlvo.motorAlvo", "casaAlvo.dfAlvo.rotaTabelasAlvo -> casaAlvo.dfAlvo.motorAlvo"]


def _componente_alvo(broken, fqn):
    return next(e for e in broken["elements"] if e["id"] == fqn)


@pytest.mark.parametrize(("change", "problem"), [
    ({"metadata": {"codigo": ["dataforge/models.py"]}},
     "componente com codigo diferente do gêmeo de hoje casaHoje.dfHoje.motorHoje; copie o codigo de hoje "
     "(só o re-corte de RECORTES tem outro)"),
    ({"description": "outra"}, "componente sem marca com descrição diferente do gêmeo de hoje "
                               "casaHoje.dfHoje.motorHoje; ponha a marca da mudança ou copie a descrição de hoje"),
    ({"title": "outro"}, "componente sem marca com título diferente do gêmeo de hoje "
                         "casaHoje.dfHoje.motorHoje; ponha a marca da mudança ou copie o título de hoje"),
])
def test_a_target_component_out_of_step_with_its_today_twin_fails(change, problem):
    """df-35s5: a component that exists keeps today's codigo; unmarked, also its title and description."""
    broken = json.loads(json.dumps(ESPELHO))
    _componente_alvo(broken, "casaAlvo.dfAlvo.motorAlvo").update(change)
    assert marcas.problems(broken) == [f"casaAlvo.dfAlvo.motorAlvo: {problem}"]


def test_a_marked_target_component_may_change_its_text_but_not_its_codigo():
    broken = json.loads(json.dumps(ESPELHO))
    motor = _componente_alvo(broken, "casaAlvo.dfAlvo.motorAlvo")
    motor.update({"tags": ["muda"], "metadata": {"bead": "df-a.1", "codigo": ["outro.py"]}, "description": "nova"})
    assert [p.split(": ", 1)[1].split(";")[0] for p in marcas.problems(broken)] == [
        "componente com codigo diferente do gêmeo de hoje casaHoje.dfHoje.motorHoje"]
    motor["metadata"]["codigo"] = ["m.py"]
    assert marcas.problems(broken) == []


def test_a_marked_recut_keeps_its_own_codigo():
    broken = json.loads(json.dumps(ESPELHO))
    _componente_alvo(broken, "casaAlvo.dfAlvo.rotaTabelasAlvo").update(
        {"tags": ["muda"], "metadata": {"bead": "df-a.1", "codigo": ["dataforge/api/routers/tables.py"]}})
    assert marcas.problems(broken) == []


APPS = ("casaAlvo.dfAlvo.appsAlvo: re-corte com codigo que não é o codigo do gêmeo de hoje casaHoje.dfHoje.appsHoje "
        "mais os arquivos que saem de casaHoje.dfHoje.apiHoje (uma parte do codigo dele); confira RECORTES")
TABELAS = ("casaAlvo.dfAlvo.rotaTabelasAlvo: re-corte com codigo que não é os arquivos que saem de "
           "casaHoje.dfHoje.apiHoje (uma parte do codigo dele); confira RECORTES")


@pytest.mark.parametrize(("fqn", "codigo", "problem"), [
    ("casaAlvo.dfAlvo.appsAlvo", ["nao/existe.py"], APPS),
    ("casaAlvo.dfAlvo.appsAlvo", ["dataforge/apps.py"], APPS),
    ("casaAlvo.dfAlvo.appsAlvo", ["dataforge/api/routers/apps.py"], APPS),
    ("casaAlvo.dfAlvo.appsAlvo", ["dataforge/apps.py", "dataforge/apis.py"], APPS),
    ("casaAlvo.dfAlvo.rotaTabelasAlvo", ["dataforge/tables.py"], TABELAS),
    ("casaAlvo.dfAlvo.rotaTabelasAlvo", None, TABELAS),
])
def test_a_recut_with_a_wrong_codigo_fails(fqn, codigo, problem):
    """df-kvtn: a re-cut is its twin's codigo plus the moved files, each a part of the codigo they leave."""
    broken = json.loads(json.dumps(ESPELHO))
    _componente_alvo(broken, fqn)["metadata"] = {"codigo": codigo} if codigo else None
    assert marcas.problems(broken) == [problem]


def test_a_new_component_without_codigo_or_today_twin_passes():
    broken = json.loads(json.dumps(ESPELHO))
    broken["elements"].append({**componente("casaAlvo.dfAlvo.agendaAlvo"), "tags": ["novo"],
                               "metadata": {"bead": "df-a.1"}})
    assert marcas.problems(broken) == []


def test_a_new_component_with_codigo_fails():
    broken = json.loads(json.dumps(ESPELHO))
    broken["elements"].append({**componente("casaAlvo.dfAlvo.agendaAlvo"), "tags": ["novo"],
                               "metadata": {"bead": "df-a.1", "codigo": ["a.py"]}})
    assert marcas.problems(broken) == [
        "casaAlvo.dfAlvo.agendaAlvo: componente #novo com codigo; o que ainda não existe não tem código, "
        "tire o codigo"]


def test_a_new_component_with_a_today_twin_fails():
    broken = json.loads(json.dumps(ESPELHO))
    _componente_alvo(broken, "casaAlvo.dfAlvo.motorAlvo").update(
        {"tags": ["novo"], "metadata": {"bead": "df-a.1"}, "title": "x", "description": "y"})
    assert [p for p in marcas.problems(broken) if p.startswith("casaAlvo.dfAlvo.motorAlvo:")] == [
        "casaAlvo.dfAlvo.motorAlvo: componente #novo com gêmeo no hoje casaHoje.dfHoje.motorHoje; ele já existe, "
        "ponha #muda ou tire a marca"]


@pytest.mark.parametrize(("fqn", "twin"), [("casaAlvo.servidorAlvo.nucleoAlvo", "casaHoje.ninhoHoje.servidorHoje"),
                                           ("casaAlvo.dfAlvo.historicoRunsAlvo", "casaHoje.dfHoje.historicoHoje")])
def test_a_renamed_gemeo_keeps_todays_codigo(fqn, twin):
    """Only the re-cuts (RECORTES) have their own codigo; a renamed GEMEOS twin keeps today's."""
    broken = json.loads(json.dumps(ESPELHO))
    _componente_alvo(broken, fqn)["metadata"] = {"codigo": ["cortado.py"]}
    assert [p.split(";")[0] for p in marcas.problems(broken)] == [
        f"{fqn}: componente com codigo diferente do gêmeo de hoje {twin}"]


def test_an_unmarked_target_component_without_a_today_twin_fails():
    broken = json.loads(json.dumps(ESPELHO))
    broken["elements"].append(componente("casaAlvo.dfAlvo.fantasmaAlvo"))
    assert marcas.problems(broken) == [
        "casaAlvo.dfAlvo.fantasmaAlvo: componente sem marca sem gêmeo no hoje (o id com Hoje no lugar de Alvo, "
        "ou GEMEOS); ponha #novo"]
    broken["elements"][-1].update({"tags": ["novo"], "metadata": {"bead": "df-a.1"}})
    assert marcas.problems(broken) == []


@pytest.mark.parametrize("tag", ["muda", "sai"])
def test_a_changed_or_leaving_target_component_without_a_today_twin_fails(tag):
    """#muda and #sai say the component exists today, so it has a twin there."""
    broken = json.loads(json.dumps(ESPELHO))
    broken["elements"].append({**componente("casaAlvo.dfAlvo.fantasmaAlvo"), "tags": [tag],
                               "metadata": {"bead": "df-a.1"}})
    assert marcas.problems(broken) == [
        f"casaAlvo.dfAlvo.fantasmaAlvo: componente #{tag} sem gêmeo no hoje (o id com Hoje no lugar de Alvo, "
        "ou GEMEOS); ponha #novo"]
