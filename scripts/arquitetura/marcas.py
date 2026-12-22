"""Marks of the v2 target (df-8x0m.23.37): every element or relation of arquitetura/alvo.c4 that
differs from hoje.c4 carries one tag, #novo (does not exist yet), #muda (exists and will change) or
#sai (exists today and will go), and `metadata { bead 'df-...' }` with the open bead of that change
(one id or a list of them). When the bead closes, the mark goes, or moves to the bead that carries
the change on (a decision bead hands it to its implementation beads).

Two halves, because CI has no bd (beads are local):

- `marcas.py` (CI): fails when a marked item has no bead, a malformed id or two of the
  three tags, or when an item carries a bead and no mark. Also when a mark is on today's model:
  an element whose top-level id ends in `Hoje`, a relation with an end there, or a deployment
  instance of such an element (df-8x0m.23.46, df-8x0m.23.48; the export keeps no source file, so
  the suffix says the model: modelo.e_hoje), and when a top-level element ends in neither `Hoje`
  nor `Alvo`. Also, marked or not, a relation with one end under `...Hoje` and the other under
  `...Alvo`, and a deployment instance of a target element: the deployment is today's (df-q09j).
  Deployment nodes and deployment relations stay outside this rule: their ids are
  deployment ids, with no model suffix. And when an unmarked component arrow of the target (an
  end is a component) has no twin in today's model: the arrow between the today twins of its ends
  (last segment with Hoje for Alvo, or GEMEOS), with the same title and codigo (df-8x0m.23.47.20).
  And when a target component that is not #novo differs in codigo from its today twin (except the
  re-cuts of RECORTES), or, unmarked, in title, description or technology, or, #muda, has a
  description that is not today's followed by `Muda: ...`, and when a target component that is not
  #novo has no today twin (df-35s5, df-rnomq). And the other way round (df-rnomq): when an element
  or a relation of today has no twin in the target, marked or not; so whoever changes today's
  model fixes the target in the same commit. Containers, databases, people and systems, and the
  relations only between them, need the twin but keep their own words. Each message carries the
  text of today to paste.
- `marcas.py --bd` (local, with bd; the pre-commit hook runs it when arquitetura/ is committed):
  also fails when a marked bead is closed or does not exist, asking bd once for all of them
  (`bd list --id`). The close hook (scripts/beads/check.py) refuses `bd close` of a bead
  origin/main still marks, with `marked_beads`.

Both read arquitetura/modelo.json through modelo.load(); no argument names a path. Exit 0 when
clean, 1 with the problems on stdout, 2 when bd cannot be asked or an argument is unknown.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # scripts/: arquitetura.modelo

from arquitetura import modelo

TAGS = modelo.MARCAS
# Target ids (last segment) whose today twin is not the id with Hoje in place of Alvo (README,
# component rules): two component ids already taken by a target container or database, the route
# the re-cut makes a whole component of, and the target's containers and database that today has
# under another name.
GEMEOS = {"nucleoAlvo": "servidorHoje", "historicoRunsAlvo": "historicoHoje", "rotaTabelasAlvo": "apiHoje",
          "historicoAlvo": "dbDataforgeHoje", "bancoAppAlvo": "bancoNinhoHoje", "appCelularAlvo": "telasNinhoHoje",
          "servidorAlvo": "ninhoHoje"}
# The re-cut of the API (README, component rules): each target id, with the today component its moved
# files come from, which is its twin. Its codigo is only the moved files, each a part of that
# component's codigo (rotaTabelasAlvo: a part of apiHoje's). Every other twin keeps today's.
RECORTES = {"rotaTabelasAlvo": "apiHoje"}
KEY = "bead"
# Where the target draws an item (README, component rules); the export keeps no source file.
ARQUIVO_COMPONENTES, ARQUIVO_ALVO = "arquitetura/componentes-alvo.c4", "arquitetura/alvo.c4"
MUDA = re.compile(r"(?:\.? )?Muda: *\S")  # what follows today's description in a #muda component
BEAD_ID = re.compile(r"df-[a-z0-9]+(?:\.\d+)*")  # used with fullmatch: no trailing newline
BD_TIMEOUT = 20


class BdUnavailable(RuntimeError):
    """bd is not installed, failed or answered something that is not its JSON."""


def _items(model: dict) -> Iterator[tuple[str, dict]]:
    """Every item that may carry a mark, with its id: elements, relations ("<source> -> <target>:
    <title>"), and the deployment nodes, instances and relations."""
    deployment = model.get("deployment") or {}
    for group in (model.get("elements"), model.get("relations"), deployment.get("nodes"),
                  deployment.get("instances"), deployment.get("relations")):
        for item in group or ():
            yield str(item.get("id")), item


def _beads(item: dict) -> list | None:
    """The ids under metadata `bead` as written (a string becomes a list of one); None when absent."""
    value = (item.get("metadata") or {}).get(KEY)
    if value is None:
        return None
    return value if isinstance(value, list) else [value]


def _item_problems(label: str, item: dict) -> list[str]:
    tags = sorted(t for t in item.get("tags") or () if t in TAGS)
    beads = _beads(item)
    if len(tags) > 1:
        return [f"{label}: tem {' e '.join('#' + t for t in tags)}; fica com uma só de #novo, #muda, #sai"]
    if not tags:
        if beads is not None:
            return [f"{label}: metadata {KEY} sem marca; ponha #novo, #muda ou #sai, ou tire o {KEY}"]
        return []
    if not beads:
        return [f"{label}: #{tags[0]} sem metadata {{ {KEY} 'df-...' }} com o bead aberto da mudança"]
    bad = [b for b in beads if not (isinstance(b, str) and BEAD_ID.fullmatch(b))]
    if bad:
        return [f"{label}: id de bead malformado {', '.join(repr(b) for b in bad)} (esperado 'df-...')"]
    return []


def _today_problems(model: dict) -> list[str]:
    """Marks on today's model, and top-level elements that belong to neither model (df-8x0m.23.46).
    The export keeps no source file, so the model an item belongs to is its top-level id's suffix:
    an element's own id, a relation's ends, a deployment instance's element. Deployment nodes and
    relations have deployment ids, with no suffix, and stay outside (df-8x0m.23.48). A relation
    between the two models, and a deployment instance of a target element, fail marked or not
    (df-q09j): the deployment describes today."""
    deployment = model.get("deployment") or {}
    return (_top_problems(model) + _marked_today_problems(model, deployment)
            + _crossing_problems(model) + _target_instance_problems(deployment))


def _top_problems(model: dict) -> list[str]:
    """Top-level elements whose id ends in neither HOJE nor ALVO."""
    hoje, alvo = modelo.HOJE, modelo.ALVO
    tops = dict.fromkeys(modelo.sistema(e.get("id")) for e in model.get("elements") or ())
    return [f"elemento de topo {top!r}: o id termina em {hoje} (modelo de hoje: hoje.c4 e os arquivos que "
            f"estendem seus elementos) ou {alvo} (alvo.c4), para a conferência saber de qual modelo ele é"
            for top in tops if not top.endswith((hoje, alvo))]


def _marked_today_problems(model: dict, deployment: dict) -> list[str]:
    """Marked elements, relations and deployment instances with an end in today's model."""
    found = []
    for items, ends, instances in ((model.get("elements"), ("id",), False),
                                   (model.get("relations"), ("source", "target"), False),
                                   (deployment.get("instances"), ("element",), True)):
        for item in items or ():
            tags = [t for t in item.get("tags") or () if t in TAGS]
            if tags and any(modelo.e_hoje(item.get(end)) for end in ends):
                label = f"{item.get('id')} (instância de {item.get('element')})" if instances else item.get("id")
                found.append(f"{label}: #{tags[0]} no modelo de hoje; as marcas ficam só no alvo "
                             f"(ids sob um elemento de topo ...{modelo.ALVO})")
    return found


def _crossing_problems(model: dict) -> list[str]:
    """Relations with one end in today's model and the other in the target, marked or not."""
    return [f"{r.get('id')}: seta entre o modelo de hoje e o alvo; cada seta liga dois "
            f"elementos do mesmo modelo (df-q09j)"
            for r in model.get("relations") or ()
            if any(modelo.e_hoje(e) for e in (r.get("source"), r.get("target")))
            and any(modelo.sistema(e).endswith(modelo.ALVO) for e in (r.get("source"), r.get("target")))]


def _target_instance_problems(deployment: dict) -> list[str]:
    """Deployment instances of a target element, marked or not: the deployment is today's."""
    return [f"{i.get('id')} (instância de {i.get('element')}): a implantação é de hoje; "
            f"instancia só elementos sob um topo ...{modelo.HOJE} (df-q09j)"
            for i in deployment.get("instances") or () if modelo.sistema(i.get("element")).endswith(modelo.ALVO)]


def _c4(value) -> str:
    """A value as the .c4 writes it: a text in single quotes, a list of them in brackets."""
    if isinstance(value, list):
        return f"[{', '.join(_c4(v) for v in value)}]"
    return "'" + str(value).replace("'", "\\'") + "'"


def _c4_campo(item: dict, field: str) -> str:
    """The line of a field of `item` to paste in a .c4; a title has no name there."""
    value = modelo.codigo(item) if field == "codigo" else item.get(field)
    if not value:
        return f"sem {field}"
    return _c4(value) if field == "title" else f"{field} {_c4(value)}"


def _c4_corpo(item: dict) -> str:
    """The body of an element or relation of today, on one line, to paste in the target; "" when empty."""
    parts = [f"#{t}" for t in item.get("tags") or ()]
    parts += [f"link {k['url']}" + (f" {_c4(k['title'])}" if k.get("title") else "") for k in item.get("links") or ()]
    parts += [_c4_campo(item, f) for f in ("description", "technology") if item.get(f)]
    metadata = " ".join(f"{k} {_c4(v)}" for k, v in (item.get("metadata") or {}).items())
    parts += [f"metadata {{ {metadata} }}"] if metadata else []
    return f" {{ {' '.join(parts)} }}" if parts else ""


def _gemeo(id_: str, hoje: dict[str, str]) -> str | None:
    """The today element of a target element id: the today element whose last segment is the target's
    with HOJE in place of ALVO (or its GEMEOS entry). None when there is no single one."""
    leaf = id_.rsplit(".", 1)[-1]
    name = GEMEOS.get(leaf) or (leaf.removesuffix(modelo.ALVO) + modelo.HOJE if leaf.endswith(modelo.ALVO) else None)
    return hoje.get(name) if name else None


def _twin_index(model: dict) -> tuple[set, dict[str, str], dict[tuple, dict]]:
    """The component ids, today's elements by unique last segment, and today's arrows by (source,
    target, title)."""
    elements = model.get("elements") or ()
    componentes = {e.get("id") for e in elements if e.get("kind") == modelo.COMPONENTE}
    leaves: dict[str, list[str]] = {}
    for e in elements:
        if modelo.e_hoje(e.get("id")):
            leaves.setdefault(str(e.get("id")).rsplit(".", 1)[-1], []).append(e.get("id"))
    hoje = {leaf: ids[0] for leaf, ids in leaves.items() if len(ids) == 1}
    today = {(r.get("source"), r.get("target"), r.get("title") or ""): r for r in model.get("relations") or ()
             if modelo.e_hoje(r.get("source"))}
    return componentes, hoje, today


def _pares_alvo(model: dict, hoje: dict[str, str]) -> tuple[dict[str, list[dict]], dict[tuple, list[dict]]]:
    """The target's elements by the id of their today twin, and its arrows by the twins of their
    ends."""
    caixas: dict[str, list[dict]] = {}
    for e in model.get("elements") or ():
        twin = None if modelo.e_hoje(e.get("id")) else _gemeo(str(e.get("id")), hoje)
        if twin:
            caixas.setdefault(twin, []).append(e)
    setas: dict[tuple, list[dict]] = {}
    for r in model.get("relations") or ():
        if not modelo.e_hoje(r.get("source")):
            ends = (_gemeo(str(r.get("source")), hoje), _gemeo(str(r.get("target")), hoje))
            setas.setdefault(ends, []).append(r)
    return caixas, setas


def _setas_sem_titulo(today: dict[tuple, dict], setas: dict[tuple, list[dict]]) -> dict[tuple, list[dict]]:
    """Today's arrows, by their ends, whose title no target arrow between the twins has. A #novo one
    does not count: it says the arrow does not exist yet."""
    faltam: dict[tuple, list[dict]] = {}
    for (source, target, title), r in today.items():
        if not any((a.get("title") or "") == title and modelo.marca(a) != "novo" for a in setas.get((source, target), ())):
            faltam.setdefault((source, target), []).append(r)
    return faltam


def _id_alvo(id_: str, caixas: dict[str, list[dict]]) -> str:
    """The target id of a today element: its twin's (the re-cut only when there is no other), or the
    one its twin should have."""
    ids = sorted((e["id"] for e in caixas.get(id_, ())), key=lambda i: i.rsplit(".", 1)[-1] in RECORTES)
    if ids:
        return ids[0]
    pai, _, leaf = id_.rpartition(".")
    return (f"{_id_alvo(pai, caixas)}." if pai else "") + leaf.removesuffix(modelo.HOJE) + modelo.ALVO


def _caixa_sem_par(e: dict, caixas: dict[str, list[dict]]) -> list[str]:
    """What is wrong with the twin of one today element: it has none in the target, or, not being a
    component (_novo_problems says it of those), only a #novo one."""
    pares = caixas.get(e["id"], [])
    if not pares:
        pai, _, leaf = _id_alvo(e["id"], caixas).rpartition(".")
        onde = ARQUIVO_COMPONENTES if "." in pai else ARQUIVO_ALVO  # inside a container, or one itself
        return [f"{e['id']}: {e.get('kind')} de hoje sem par no alvo (o id com Alvo no lugar de Hoje, ou GEMEOS); "
                f"acrescente em {onde}, {f'dentro de {pai}' if pai else 'no topo'}, "
                f"com #sai e o bead se vai sumir: {leaf} = {e.get('kind')} {_c4(e.get('title'))}{_c4_corpo(e)}"]
    if e.get("kind") == modelo.COMPONENTE or any(modelo.marca(p) != "novo" for p in pares):
        return []
    return [f"{pares[0]['id']}: #novo com gêmeo no hoje {e['id']}; a caixa já existe, ponha #muda ou tire a marca "
            f"em {ARQUIVO_ALVO}"]


def _livres(ends: tuple, today: dict[tuple, dict], pares: list[dict], componente: bool) -> list[dict]:
    """The target arrows between the twins of `ends` with a title today does not have, that may be the
    twin of a today arrow of another title: a container arrow, a #muda one, or an unmarked component
    arrow, whose title _twin_problem refuses."""
    fora = ("novo", "sai") if componente else ("novo",)
    return [p for p in pares if (*ends, p.get("title") or "") not in today and modelo.marca(p) not in fora]


def _setas_sem_par(faltam: list[dict], livres: list[dict], componente: bool, caixas: dict[str, list[dict]]) -> list[str]:
    """Today's arrows of one pair of ends whose title the target does not have (`faltam`), when they
    are more than the target's arrows that may be their twins (`livres`)."""
    if len(faltam) <= len(livres):
        return []
    onde = ARQUIVO_COMPONENTES if componente else ARQUIVO_ALVO
    return [f"{r['id']}: seta de hoje sem par no alvo; acrescente em {onde}, com #sai e o bead se vai sumir, ou acerte "
            f"a que ficou com o título antigo: {_id_alvo(r['source'], caixas)} "
            f"-{'[' + r['kind'] + ']-' if r.get('kind') else ''}> {_id_alvo(r['target'], caixas)} "
            f"{_c4(r.get('title') or '')}{_c4_corpo(r)}" for r in faltam]


def _twin_problem(r: dict, hoje: dict[str, str], today: dict[tuple, dict], faltam: dict[tuple, list[dict]]) -> list[str]:
    """What is wrong with one unmarked target component arrow against today; `faltam` are today's
    arrows whose title the target does not have, by their ends."""
    source, target = r.get("source"), r.get("target")
    twin = (_gemeo(source, hoje), _gemeo(target, hoje), r.get("title") or "")
    sem = [end for end, t in zip((source, target), twin[:2], strict=True) if t is None]
    if sem:
        return [f"{r.get('id')}: seta sem marca e {', '.join(sem)} sem gêmeo único no hoje (o id com "
                f"Hoje no lugar de Alvo, ou GEMEOS); ponha a marca da mudança em {ARQUIVO_COMPONENTES}"]
    match = today.get(twin)
    if match is None:
        texto = " ou ".join(f"{_c4_campo(h, 'title')} com {_c4_campo(h, 'codigo')}" for h in faltam.get(twin[:2], ()))
        conserto = f"copie o título e o codigo da seta de hoje: {texto}" if texto else "tire a seta, que hoje não existe"
        return [f"{r.get('id')}: seta sem marca sem par no hoje ({twin[0]} -> {twin[1]} com o mesmo "
                f"título); em {ARQUIVO_COMPONENTES}, ponha a marca da mudança ou {conserto}"]
    if modelo.codigo(match) != modelo.codigo(r):
        return [f"{r.get('id')}: seta sem marca com codigo diferente do da seta de hoje {match.get('id')}; em "
                f"{ARQUIVO_COMPONENTES}, ponha a marca da mudança ou copie o codigo de hoje: {_c4_campo(match, 'codigo')}"]
    return []


def _element_twin_problem(e: dict, hoje_ids: dict[str, dict], hoje: dict[str, str]) -> list[str]:
    """What is wrong with one target component (README, component rules, df-35s5): one not #novo
    has a today twin; one with a twin and not #novo has its codigo, except a re-cut (RECORTES);
    unmarked, also its title, description and technology; #muda, a description that starts with its."""
    tags = [t for t in e.get("tags") or () if t in TAGS]
    twin = hoje_ids.get(_gemeo(e.get("id"), hoje) or "")
    if "novo" in tags:
        return _novo_problems(e, twin)
    if twin is None:
        marca = f"#{tags[0]}" if tags else "sem marca"  # #muda and #sai say it exists today too
        return [f"{e.get('id')}: componente {marca} sem gêmeo no hoje (o id com Hoje no lugar de Alvo, ou "
                "GEMEOS); ponha #novo"]
    found = []
    leaf = str(e.get("id")).rsplit(".", 1)[-1]
    if leaf in RECORTES:
        found = _recorte_problems(e, hoje_ids.get(hoje.get(RECORTES[leaf]) or ""))
    elif modelo.codigo(e) != modelo.codigo(twin):
        found.append(f"{e.get('id')}: componente com codigo diferente do gêmeo de hoje {twin.get('id')}; "
                     f"em {ARQUIVO_COMPONENTES}, copie o codigo de hoje (só o re-corte de RECORTES tem outro): "
                     f"{_c4_campo(twin, 'codigo')}")
    if "muda" in tags:
        found += _muda_problems(e, twin)
    return found if tags else found + _text_problems(e, twin)


def _novo_problems(e: dict, twin: dict | None) -> list[str]:
    """A #novo component does not exist yet: no codigo and no today twin (README, component rules)."""
    found = []
    if modelo.codigo(e):
        found.append(f"{e.get('id')}: componente #novo com codigo; o que ainda não existe não tem código, "
                     "tire o codigo")
    if twin is not None:
        found.append(f"{e.get('id')}: componente #novo com gêmeo no hoje {twin.get('id')}; ele já existe, "
                     "ponha #muda ou tire a marca")
    return found


def _sob(path: str, roots: list) -> bool:
    """`path` is one of `roots` or a file under one of them."""
    return any(path == r or path.startswith(f"{r}/") for r in roots)


def _recorte_problems(e: dict, origem: dict | None) -> list[str]:
    """A re-cut's codigo is only the moved files, each a part of the codigo of the component they
    leave, its twin (RECORTES)."""
    codigo, fonte = modelo.codigo(e), modelo.codigo(origem)
    if origem is not None and codigo and all(_sob(c, fonte) for c in codigo):
        return []
    de = (origem or {}).get("id", "?")
    return [f"{e.get('id')}: re-corte com codigo que não é os arquivos que saem de {de} (uma parte "
            f"do codigo dele); confira RECORTES"]


def _text_problems(e: dict, twin: dict) -> list[str]:
    """An unmarked target component has the title, description and technology of its today twin."""
    return [f"{e.get('id')}: componente sem marca com {name} diferente do gêmeo de hoje "
            f"{twin.get('id')}; em {ARQUIVO_COMPONENTES}, ponha a marca da mudança ou copie {the_name} de hoje: "
            f"{_c4_campo(twin, field)}"
            for field, name, the_name in (("title", "título", "o título"), ("description", "descrição", "a descrição"),
                                          ("technology", "tecnologia", "a tecnologia"))
            if e.get(field) != twin.get(field)]


def _muda_problems(e: dict, twin: dict) -> list[str]:
    """A #muda component's description is today's followed by `Muda: ...`, what is still to do."""
    de_hoje, texto = twin.get("description") or "", e.get("description") or ""
    if texto.startswith(de_hoje) and MUDA.match(texto[len(de_hoje):]):
        return []
    falta = texto.partition("Muda:")[2].strip() or "..."
    certa = f"{de_hoje.removesuffix('.')}. Muda: {falta}" if de_hoje else f"Muda: {falta}"
    return [f"{e.get('id')}: componente #muda com descrição que não é a do gêmeo de hoje {twin.get('id')} seguida de "
            f"'Muda: ...'; em {ARQUIVO_COMPONENTES}, copie a de hoje e deixe no Muda: só o que falta fazer: "
            f"description {_c4(certa)}"]


def _twin_problems(model: dict) -> list[str]:
    """Today and the target mirror each other (README, "Marcas do alvo"). From the target: a
    component and an unmarked component arrow (an end is a component) are today's as they are
    (df-8x0m.23.47.20, df-35s5). From today: every element and arrow has its twin in the target
    (df-rnomq). Container arrows stay out of the first: today keeps a container arrow only as the
    summary of several component arrows (README rule 5), the target keeps its own as the plan."""
    componentes, hoje, today = _twin_index(model)
    elements, relations = model.get("elements") or (), model.get("relations") or ()
    hoje_ids = {e.get("id"): e for e in elements if modelo.e_hoje(e.get("id"))}
    caixas, setas = _pares_alvo(model, hoje)
    faltam = _setas_sem_titulo(today, setas)
    found = [p for e in elements if e.get("kind") == modelo.COMPONENTE and not modelo.e_hoje(e.get("id"))
             for p in _element_twin_problem(e, hoje_ids, hoje)]
    found += [p for r in relations if not modelo.e_hoje(r.get("source")) and modelo.marca(r) is None
              and {r.get("source"), r.get("target")} & componentes for p in _twin_problem(r, hoje, today, faltam)]
    found += [p for e in hoje_ids.values() for p in _caixa_sem_par(e, caixas)]
    for ends, rs in faltam.items():
        if modelo.e_hoje(ends[1]):
            componente = bool(set(ends) & componentes)
            found += _setas_sem_par(rs, _livres(ends, today, setas.get(ends, []), componente), componente, caixas)
    return found


def problems(model: dict) -> list[str]:
    """What CI checks: each mark has exactly one tag and well-formed bead ids, only the target
    carries marks, and today and the target mirror each other."""
    return ([p for label, item in _items(model) for p in _item_problems(label, item)] + _today_problems(model)
            + _twin_problems(model))


def marked_beads(model: dict) -> dict[str, list[str]]:
    """Each well-formed bead id of a marked item, with the items it marks, in model order."""
    out: dict[str, list[str]] = {}
    for label, item in _items(model):
        if not any(t in TAGS for t in item.get("tags") or ()):
            continue
        for bead in _beads(item) or ():
            if isinstance(bead, str) and BEAD_ID.fullmatch(bead):
                out.setdefault(bead, []).append(label)
    return out


def bd_problems(model: dict, status: Callable[[str], str | None]) -> list[str]:
    """Marks whose bead is closed or unknown; `status` answers a bead's status, None if unknown."""
    found = []
    for bead, labels in marked_beads(model).items():
        state = status(bead)
        where = "; ".join(labels)
        if state is None:
            found.append(f"{bead} não existe no bd e marca {where}")
        elif state == "closed":
            found.append(f"{bead} está fechado e ainda marca {where}: tire a marca ou passe-a para o "
                         "bead que continua a mudança, e tire do 'Muda:' da descrição o que ficou pronto")
    return found


def bd_statuses(beads: list[str]) -> dict[str, str]:
    """{bead: status} from one `bd list --id` of all the beads; a bead bd does not know is left out."""
    if not beads:
        return {}
    cmd = ["bd", "list", "--json", "--readonly", "--all", "-n", "0", "--id", ",".join(beads)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=BD_TIMEOUT, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise BdUnavailable(str(exc)) from exc
    if r.returncode != 0:
        raise BdUnavailable(f"bd list saiu com {r.returncode}: {r.stderr.strip()[:200]}")
    try:
        data = json.loads(r.stdout)
    except ValueError as exc:
        raise BdUnavailable("bd list não devolveu JSON") from exc
    if not (isinstance(data, list) and all(isinstance(d, dict) for d in data)):
        raise BdUnavailable("bd list devolveu um JSON inesperado")
    return {d.get("id"): d.get("status") for d in data}


def main(argv: list[str]) -> int:
    unknown = [a for a in argv if a != "--bd"]
    if unknown:
        sys.stderr.write(f"marcas: argumento desconhecido {unknown[0]!r}; uso: marcas.py [--bd]\n")
        return 2
    use_bd = bool(argv)
    model = modelo.load()
    found = problems(model)
    if use_bd:
        try:
            found += bd_problems(model, bd_statuses(sorted(marked_beads(model))).get)
        except BdUnavailable as exc:
            _report(found)
            sys.stderr.write(f"marcas: não consegui perguntar ao bd ({exc})\n")
            return 2
    if _report(found):
        return 1
    sys.stdout.write("marcas: ok\n")
    return 0


def _report(found: list[str]) -> bool:
    if found:
        sys.stdout.write("Marcas do alvo (arquitetura/alvo.c4, df-8x0m.23.37):\n- " + "\n- ".join(found) + "\n")
    return bool(found)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
