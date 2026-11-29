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
  re-cuts of RECORTES), or, unmarked, in title or description, and when a target component
  that is not #novo has no today twin (df-35s5).
- `marcas.py --bd` (local, with bd; the pre-commit hook runs it when arquitetura/ is committed):
  also fails when a marked bead is closed or does not exist, asking bd once for all of them. The close hook (scripts/beads/check.py) refuses `bd close` of a bead origin/main still
  marks, with `marked_beads`.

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
          "historicoAlvo": "dbDataforgeHoje", "bancoAppAlvo": "bancoNinhoHoje", "appCelularAlvo": "telasNinhoHoje"}
# The re-cut of the API (README, component rules): each target id, with the today component its moved
# files come from. Its codigo is its twin's plus the moved files, each a part of that component's
# codigo (appsAlvo: appsHoje's plus dataforge/api/routers/apps.py); when the twin is that component
# itself, only the moved files (rotaTabelasAlvo: a part of apiHoje's). Every other twin keeps today's.
RECORTES = {"appsAlvo": "apiHoje", "rotaTabelasAlvo": "apiHoje"}
KEY = "bead"
BEAD_ID = re.compile(r"df-[a-z0-9]+(?:\.\d+)*")  # used with fullmatch: no trailing newline
BD_TIMEOUT = 20


NOT_FOUND = "no issue"  # what bd says, on stderr and in the JSON error, for an unknown id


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


def _twin_problem(r: dict, hoje: dict[str, str], today: dict[tuple, dict]) -> list[str]:
    """What is wrong with one unmarked target component arrow against today."""
    source, target = r.get("source"), r.get("target")
    twin = (_gemeo(source, hoje), _gemeo(target, hoje), r.get("title") or "")
    sem = [end for end, t in zip((source, target), twin[:2], strict=True) if t is None]
    if sem:
        return [f"{r.get('id')}: seta sem marca e {', '.join(sem)} sem gêmeo único no hoje (o id com "
                "Hoje no lugar de Alvo, ou GEMEOS); ponha a marca da mudança"]
    match = today.get(twin)
    if match is None:
        return [f"{r.get('id')}: seta sem marca sem par no hoje ({twin[0]} -> {twin[1]} com o mesmo "
                "título); ponha a marca da mudança ou copie o título e o codigo da seta de hoje"]
    if modelo.codigo(match) != modelo.codigo(r):
        return [f"{r.get('id')}: seta sem marca com codigo diferente do da seta de hoje {match.get('id')}; "
                "ponha a marca da mudança ou copie o codigo de hoje"]
    return []


def _element_twin_problem(e: dict, hoje_ids: dict[str, dict], hoje: dict[str, str]) -> list[str]:
    """What is wrong with one target component (README, component rules, df-35s5): one not #novo
    has a today twin; one with a twin and not #novo has its codigo, except a re-cut (RECORTES);
    unmarked, also its title and description."""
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
        found = _recorte_problems(e, twin, hoje_ids.get(hoje.get(RECORTES[leaf]) or ""))
    elif modelo.codigo(e) != modelo.codigo(twin):
        found.append(f"{e.get('id')}: componente com codigo diferente do gêmeo de hoje {twin.get('id')}; "
                     "copie o codigo de hoje (só o re-corte de RECORTES tem outro)")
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


def _recorte_problems(e: dict, twin: dict, origem: dict | None) -> list[str]:
    """A re-cut's codigo is its twin's (unless the twin is the component the files leave) plus the
    moved files, each a part of the codigo of the component they leave (RECORTES)."""
    codigo, fonte = modelo.codigo(e), modelo.codigo(origem)
    kept = [] if origem is twin else modelo.codigo(twin)
    moved = [c for c in codigo if c not in kept]
    if origem is not None and all(k in codigo for k in kept) and moved and all(_sob(m, fonte) for m in moved):
        return []
    de = (origem or {}).get("id", "?")
    base = "" if origem is twin else f"o codigo do gêmeo de hoje {twin.get('id')} mais "
    return [f"{e.get('id')}: re-corte com codigo que não é {base}os arquivos que saem de {de} (uma parte "
            f"do codigo dele); confira RECORTES"]


def _text_problems(e: dict, twin: dict) -> list[str]:
    """An unmarked target component has the title and description of its today twin."""
    return [f"{e.get('id')}: componente sem marca com {name} diferente do gêmeo de hoje "
            f"{twin.get('id')}; ponha a marca da mudança ou copie {the_name} de hoje"
            for field, name, the_name in (("title", "título", "o título"), ("description", "descrição", "a descrição"))
            if e.get(field) != twin.get(field)]


def _twin_problems(model: dict) -> list[str]:
    """An unmarked component arrow of the target (an end is a component) is today's arrow as it is
    (README, "Marcas do alvo"): today has the arrow between the twins of its ends, with the same title
    and codigo (df-8x0m.23.47.20). Container arrows stay out: today keeps a container arrow only as
    the summary of several component arrows (README rule 5), the target keeps its own as the plan."""
    componentes, hoje, today = _twin_index(model)
    elements = model.get("elements") or ()
    hoje_ids = {e.get("id"): e for e in elements if modelo.e_hoje(e.get("id"))}
    return [p for e in elements if e.get("kind") == modelo.COMPONENTE and not modelo.e_hoje(e.get("id"))
            for p in _element_twin_problem(e, hoje_ids, hoje)] + [p for r in model.get("relations") or ()
            if not modelo.e_hoje(r.get("source")) and not any(t in TAGS for t in r.get("tags") or ())
            and {r.get("source"), r.get("target")} & componentes
            for p in _twin_problem(r, hoje, today)]


def problems(model: dict) -> list[str]:
    """What CI checks: each mark has exactly one tag and well-formed bead ids, only the target
    carries marks, and every unmarked component arrow of the target mirrors one of today."""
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
                         "bead que continua a mudança")
    return found


def bd_statuses(beads: list[str]) -> dict[str, str]:
    """{bead: status} from one `bd show` of all the beads; a bead bd does not know is left out."""
    if not beads:
        return {}
    try:
        r = subprocess.run(["bd", "show", "--json", "--readonly", "--", *beads], capture_output=True,
                           text=True, timeout=BD_TIMEOUT, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise BdUnavailable(str(exc)) from exc
    if r.returncode != 0:
        if NOT_FOUND in r.stderr or NOT_FOUND in r.stdout:
            return {}  # none of them exists
        raise BdUnavailable(f"bd show saiu com {r.returncode}: {r.stderr.strip()[:200]}")
    try:
        data = json.loads(r.stdout)
    except ValueError as exc:
        raise BdUnavailable("bd show não devolveu JSON") from exc
    if not (isinstance(data, list) and data and all(isinstance(d, dict) for d in data)):
        raise BdUnavailable("bd show devolveu um JSON inesperado")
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
