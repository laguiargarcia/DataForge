"""Conferência do bead (df-m60c): a bead starts with an acceptance criterion and closes with the
labels and the note the measurement needs.

The verbs that create, claim or close are checked, nothing else: `bd create` (`new`, `q`), a
claim (`bd update --claim` or `--status in_progress`), a close (`bd close`, `done`, `todo done`,
`duplicate`, `supersede`), and the verbs that close many at once, refused: `bd update --status
closed`, `bd epic close-eligible` and `bd duplicates --auto-merge` (both pass with `--dry-run`, read
by its value: `--dry-run=false` is no dry run), and every `bd batch` (its ops come from stdin or a
file, which cannot be read safely before the command runs; `--dry-run`, `--help`, `-h` pass).
Unread lines (df-x7cm, df-reweb): a line with the word bd (bare, quoted, escaped, by path, anywhere,
even inside a `sh -c "..."` string or an `echo`) followed by a checked verb (create, new, q, update,
close, done, todo, duplicate, duplicates, supersede, batch, epic, label, tag, set-state) that the
parser does not read as a direct bd call runs with a warning, never a refusal: `timeout`, `xargs`,
`sh -c` and the like hide the call. The direct calls of the same line are still checked, and a gap
of theirs refuses it. A line whose quotes do not pair is not read at all, and runs with the warning
too. A hit inside the arguments of a direct bd call (a reason that cites `bd close`) counts as read.
Read-only verbs and a bd that is only a path or a word in prose pass. Known limits: `bd sql` and `bd
import` write to the database directly and are not read, nor is bd called by a computed command
(`$(which bd) close ...`, `$BD close ...`), a computed verb (`bd $v df-x`), a shell function or
alias that forwards to bd, or bd glued to a short option (`env -S'bd close ...'`, `git grep -O'bd
close'`), nor a script given on a heredoc to a program that is not a shell (`python3 - <<'EOF'`
calling bd through subprocess), read like a script file: the heredoc's body is data unless it can
run (df-c1y6, `heredoc_data`). No hit from the first `$(`, backtick, `<(`, `>(` or `<<<` outside
single quotes to the end of the line gets credit: bash runs it. The count is per simple command
(df-g1ko): in each, its own hits (its text with quotes, backslashes and redirections dropped) must
not pass its credit, and a direct call's credit never passes the hits of that same text; the line's
hits, raw (the whole line) and on the lexer's tokens, must not pass the line's credit. A redirection
before the verb of a direct call, and `$'...'` quotes next to a checked verb, are unread too.
The rules:

- `bd create` (`bd new`, `bd q`): needs a `c4:` label, and each `c4:<v>` it carries names an element
  of the architecture model on origin/main (`arquitetura/modelo.json`, its fqn) or `transversal`; the
  refusal lists the valid ids. Session beads are free; a batch (`--file`, `--graph`) is refused. A box
  made on a branch counts only after its merge; no model on origin/main, no check (df-8x0m.23.36).
- `bd label add|remove`, `bd update --add-label|--remove-label|--set-labels`: every `c4:` added
  names a box of the model or `transversal`, and the change may not take the bead's last `c4:` off;
  at claim and close every `c4:` the bead carries must still be a box of the model (a box renamed or
  removed on origin/main). Session beads are free; no model, no check (df-xlv6). `bd tag <id> <label>`
  is read as `bd update <id> --add-label`; `bd set-state <id> c4=<v>` and `bd label propagate <id>
  c4:<v>` are refused (use `bd label add|remove`). Known limit: `bd mol pour` and `bd promote` take no
  label argument (they copy the proto's or the wisp's labels), so they are not read; at the next claim
  or close a bad `c4:` is refused, and so is a bead created from C4_CUTOFF on with no `c4:` (df-5gto).
- `bd create --parent <id>`: needs `--no-inherit-labels`, so the child carries only the labels its
  creator typed and a missing estimate shows as missing instead of as the parent's (df-081f).
- `bd update <id> --claim`: the bead needs an acceptance criterion (what `bd lint` asks of its type)
  and an estimate, `vol:` and `inc:` (df-ugnz): without one it never reaches the measurement.
- Both: at most one value of each of `vol:`, `inc:`, `origem:`, `vol-real:` and `inc-real:` (a child
  made with `bd create --parent` inherits the parent's labels; df-b89w).
- `bd close <id> --reason "..."`: real difficulty (`vol-real:`, `inc-real:`), `origem:`; for bugs
  `camada:`, `erro:`, `achado-por:` and `furo-de:` (a bead id or `nenhum`), and `etapa:` whenever `furo-de:`
  names a bead; and a reason carrying the three marks `Conferi:`, `Não conferi:` and `Assumi:`.
  When `furo-de:` is missing, the message suggests the beads cited by the recent commits of the
  files the bug changed. And, for any bead, no mark of the architecture target on origin/main
  (`arquitetura/modelo.json`) may still name it: the mark goes, or moves to the bead that carries
  the change on, in a PR merged before the close (df-8x0m.23.37; no modelo.json, no check).
  A bead whose `c4:` box, an ancestor of it or (below the top level) a descendant of it is tagged
  `servidoPelaProd` in that model (a screen or the API reads it and it runs on Windows) needs
  `Servido pela prod:` with text in the reason: the command used and its status (CLAUDE.md,
  df-p0pu; df-8x0m.23.42). Decisions and beads whose changes are all under arquitetura/ pass.

Passes untouched: session beads and epics at close, a reason starting with `descartado:` or
`duplicado:`, a bead labelled `fechamento:dispensado` (the escape hatch, counted by the
measurement). The architecture mark check is the exception: it still covers sessions, epics and
`descartado:`/`duplicado:` closes (a dropped bead must not stay as a mark); only the label skips it.
A bead created before CUTOFF is held only to the older rules (real difficulty, origem, camada and
erro) and its claim is not checked. Labels and the acceptance criterion given earlier in
the same command line (`bd label add ... && bd close ...`) count as present.

Usage:
    check.py hook                               PreToolUse hook: the event on stdin, a deny on stdout
    check.py contexto                           PostToolUse hook: after a claim, the docs of the bead's
                                                c4: boxes and their neighbours, and the memories of
                                                its theme labels, as additionalContext
    check.py close <id> --reason "..."          by hand, with bd's own arguments; exit 1 lists gaps
    check.py update <id> --claim
    check.py create "Título" -l c4:<caixa>,...

Fails open: an internal error, a missing bd or an unknown bead lets the command through (bd itself
complains about the last), and a line this script cannot read goes with a warning (df-reweb).
"""

from __future__ import annotations

import functools
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # scripts/: shellwords

from arquitetura.marcas import marked_beads
from shellwords import OPERATOR_CHARS, REDIRECT, line_tokens, split_commands, strip_prefix

try:  # the main checkout may lack it until the next pull: no doc context, nothing else changes
    from arquitetura import docs as arq_docs
except Exception:  # noqa: BLE001 -- fail open: the claim context is optional
    arq_docs = None

CUTOFF = "2026-11-16"  # ISO date: beads created from this day on get every check
WAIVER = "fechamento:dispensado"
NO_WORK_PREFIXES = ("descartado:", "duplicado:")
CLOSE_SKIPPED_TYPES = frozenset({"session", "epic"})
CLAIM_SKIPPED_TYPES = frozenset({"session"})
LEVELS = ("1", "2", "3")
ORIGENS = ("planejado", "descoberto", "defeito")
SINGLE_VALUED = ("vol", "inc", "origem", "vol-real", "inc-real")  # two values: the measurement drops the bead
# The check that should have caught a bug: the claudemain base list (DataForge adds none). The kind
# of error (dados, crash, windows...) goes in the free `erro:` label.
CAMADAS = ("teste", "propriedade", "gui", "estatica", "tipos", "mutacao", "fim-a-fim", "sonar", "nenhuma")
ACHADO_POR = ("teste", "portao", "ci", "sonar", "revisao", "leitura", "lucas", "uso")
ETAPAS = ("investigacao", "plano", "implementacao", "revisao", "teste")
NO_FURO = "nenhum"
MAX_CANDIDATES = 5
COMMITS_PER_FILE = 3
MAX_FILES = 40
BD_TIMEOUT = 20
BD_NOT_FOUND = "no issue found"  # in bd's stderr for an id it does not know
GIT_TIMEOUT = 10
MODEL_ON_MAIN = "origin/main:arquitetura/modelo.json"

BD_WORD = re.compile(r"""(?:^|[\s;&|(`])(?:[^\s;&|(`]*/)?bd(?:$|[\s"')])""")  # also by path: ./bd, ~/.local/bin/bd
# The word bd (bare, quoted, escaped, by path, anywhere: inside `sh -c "..."` too), global flags,
# then a verb this script checks. Each hit must be a bd call the parser read (df-x7cm).
CHECKED_VERBS = frozenset({"create", "new", "q", "update", "close", "done", "todo", "duplicate", "duplicates",
                           "supersede", "batch", "epic", "label", "tag", "set-state"})
CHECKED_MENTION = re.compile(r"""(?<![\w.-])[\\"']*(?:[^\s;&|(`"'\\]*/)?bd[\\"']*\s+(?:-\S+\s+(?:[^\s-]\S*\s+)?)*?"""
                             r"(?:" + "|".join(sorted(CHECKED_VERBS)) + r")(?![\w-])")
QUOTES = re.compile(r"[\"'\\]")
BEAD_ID = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)+(?:\.\d+)*$")
NOTE_MARK = re.compile(r"\b(n[ãa]o\s+conferi|conferi|assumi)\s*:", re.IGNORECASE)
NOTE_NAMES = {"conferi": "Conferi:", "nao conferi": "Não conferi:", "assumi": "Assumi:"}
GLOBAL_BOOL_FLAGS = frozenset({"--global", "--json", "--profile", "-q", "--quiet", "--readonly",
                               "--sandbox", "-v", "--verbose", "-h", "--help"})
SUBCOMMAND_BOOL_FLAGS = {
    "create": frozenset({"--dry-run", "--ephemeral", "--force", "--no-history", "--no-inherit-labels",
                         "--silent", "--stdin", "--validate"}),
    "close": frozenset({"--claim-next", "--continue", "-f", "--force", "--no-auto", "--suggest-next"}),
    "done": frozenset({"--claim-next", "--continue", "-f", "--force", "--no-auto", "--suggest-next"}),
    "update": frozenset({"--claim", "--allow-empty-description", "--ephemeral", "--history",
                         "--no-history", "--persistent", "--stdin"}),
    "batch": frozenset({"--dry-run"}),
    "duplicates": frozenset({"--auto-merge", "--dry-run"}),
    "epic": frozenset({"--dry-run"}),
}
SHORT_FLAGS = {"-r": "--reason", "-s": "--status", "-f": "--force"}
SHORT_FLAG_LEN = 2  # `-l`: a longer single-dash word is short flags run together (`-lc4:x`, `-qv`)
CREATE_SUBCOMMANDS = frozenset({"create", "new", "q"})
CREATE_SHORT_FLAGS = {"-f": "--file", "-l": "--labels", "-t": "--type"}  # `-f` is `--force` everywhere else
BATCH_FLAGS = ("--file", "--graph")  # beads come from a file: their labels cannot be read here
C4 = "c4"
C4_ANYWHERE = "transversal"  # the box of work that is not in one part: how we work, several parts
SERVED_TAG = "servidoPelaProd"  # arquitetura/spec.c4: a screen or the API reads it, and it runs on Windows
SERVED_MARK = re.compile(r"\bservido\s+pela\s+prod\s*:", re.IGNORECASE)
NEGATED = re.compile(r"\bn[ãa]o\s*$", re.IGNORECASE)  # "Não servido pela prod:" is not the mark
NO_PROD_TYPES = frozenset({"decision"})  # a decision serves nothing
DESIGN_ONLY = "arquitetura/"  # a bead that changed only the drawing serves nothing either
PROD_CHECK = "scripts/prod/ninho-com-login.sh <rota>..."  # a ninho data route, with Lucas's session
PROD_STATUS = "scripts/prod/win.sh http <porta> <rota>"  # no login, any status
SAME_LINE_STEPS = ("[bd update ", "[bd close ")  # gaps that labels set earlier in the line can fill
# closes whose reason bd writes itself: the flag naming the other bead, and the reason read here, a
# no-work prefix as in `bd close --reason "duplicado: ..."` (the mark check still applies)
IMPLIED_REASONS = {"duplicate": ("--of", "duplicado: de"), "supersede": ("--with", "descartado: substituído por")}
LABEL_ADD_WORDS = 3  # `label add <id> <label>`: add, at least one id, the label
TAG_WORDS = 2  # `tag <id> <label>`
# Beads created from this day on must carry a `c4:` (the create rule, PR #270, df-8x0m.23.36): at claim
# and close one without any is refused, which also covers beads bd makes without a label argument
# (`bd mol pour`, `bd promote`; df-5gto).
C4_CUTOFF = "2026-11-28T10:49:16Z"  # the merge time of #270; earlier beads' backfill is df-ylfe
FALSE_WORDS = frozenset({"false", "0", "f", "no"})
# Closing in one command (df-9s6fw): fechar.py sets each of these labels from a flag of the same name
# (values: None is free text) and writes the reason from `--motivo` and one flag per part, in order.
FECHAR = "python3 scripts/beads/fechar.py"
FECHAR_LABELS = {"vol-real": LEVELS, "inc-real": LEVELS, "origem": ORIGENS, "camada": CAMADAS, "erro": None,
                 "achado-por": ACHADO_POR, "furo-de": None, "etapa": ETAPAS}
REASON_PARTS = {"conferi": "Conferi:", "nao-conferi": "Não conferi:", "assumi": "Assumi:",
                "servido": "Servido pela prod:"}
FECHAR_TEXT_FLAGS = ("--motivo", *(f"--{k}" for k in REASON_PARTS))


def state_key_is_box(arg: str) -> bool:
    """Whether a `bd set-state` argument sets the box: its key, in any case and with or without a
    trailing `:`, is `c4` (`c4=`, `C4=`, `c4:=`)."""
    key, eq, _ = arg.partition("=")
    return bool(eq) and key.strip().lower().removesuffix(":").strip() == C4


def created_since(issue: dict, cutoff: str) -> bool:
    """Whether the bead's created_at is at or after the cutoff, both read as UTC timestamps; a
    missing or unreadable created_at is not."""
    try:
        created = datetime.fromisoformat(str(issue.get("created_at") or "").replace("Z", "+00:00"))
    except ValueError:
        return False
    if created.tzinfo is None:
        created = created.replace(tzinfo=UTC)
    return created >= datetime.fromisoformat(cutoff.replace("Z", "+00:00"))


# --------------------------------------------------------------------------- reading the command


@dataclass
class BdCall:
    sub: str
    positionals: list[str] = field(default_factory=list)
    options: dict[str, list[str]] = field(default_factory=dict)

    def values(self, flag: str) -> list[str]:
        return self.options.get(flag, [])

    def has(self, flag: str) -> bool:
        return flag in self.options

    def on(self, flag: str) -> bool:
        """The flag given and, read by its value (`--dry-run=false` is off), on."""
        values = self.values(flag)
        return bool(values) and values[-1].strip().lower() not in FALSE_WORDS

    def dry_run(self) -> bool:
        return self.on("--dry-run")

    def help(self) -> bool:
        """bd only prints the help: `--help` or `-h`, read by value (`--help=false` is no help)."""
        return self.on("--help") or self.on("-h")


def _read_shorthand(call: BdCall, word: str, short_flags: dict[str, str], bool_flags: frozenset[str],
                    words: Iterator[str]) -> None:
    """Short flags run together, as bd's flag parser reads them (df-8x0m.23.51): each letter a bool
    flag is on, and the first one that takes a value takes the rest of the word (`-lc4:x`, and
    `-ql=c4:x` without its `=`), or the next word when nothing is left (`-ql vol:1`)."""
    for i, letter in enumerate(word[1:], start=1):
        flag = short_flags.get(f"-{letter}", f"-{letter}")
        if flag in bool_flags:
            call.options.setdefault(flag, []).append("")
            continue
        rest = word[i + 1 :]
        value = rest.removeprefix("=") if rest.startswith("=") and rest != "=" else (rest or next(words, ""))
        call.options.setdefault(flag, []).append(value)
        return


def _read_args(call: BdCall, rest: list[str]) -> None:
    """Fill the call's positionals and options from the words after its subcommand."""
    create = call.sub in CREATE_SUBCOMMANDS
    bool_flags = SUBCOMMAND_BOOL_FLAGS.get("create" if create else call.sub, frozenset()) | GLOBAL_BOOL_FLAGS
    short_flags = SHORT_FLAGS | CREATE_SHORT_FLAGS if create else SHORT_FLAGS
    words = iter(rest)
    for word in words:
        if word == "--":
            call.positionals += list(words)
        elif not word.startswith("-") or word == "-":
            call.positionals.append(word)
        elif word[1] != "-" and len(word) > SHORT_FLAG_LEN and word[SHORT_FLAG_LEN] != "=":
            _read_shorthand(call, word, short_flags, bool_flags, words)
        else:
            flag, eq, value = word.partition("=")
            flag = short_flags.get(flag, flag)
            if not eq and flag not in bool_flags:
                value = next(words, "")
            call.options.setdefault(flag, []).append(value)


def parse_bd(words: list[str]) -> BdCall | None:
    """The subcommand, positionals and options of a `bd ...` word list; None if it is not bd."""
    if not words or os.path.basename(words[0]) != "bd":
        return None
    i = 1
    while i < len(words) and words[i].startswith("-"):  # global flags before the subcommand
        i += 1 if words[i] in GLOBAL_BOOL_FLAGS or "=" in words[i] else 2
    if i >= len(words):
        return None
    call = BdCall(words[i])
    _read_args(call, words[i + 1 :])
    return call


@dataclass
class Step:
    """One thing the line does that this script checks, in order."""

    kind: str  # "claim", "close", "create", "labels", "refuse" or "unread" (a warning, never a refusal)
    bead: str = ""
    reason: str = ""
    message: str = ""
    # claim and close: the labels the line added to this bead before the step; create: the labels the
    # create itself passes (-l, --labels); labels: the labels the change adds; refuse and unread: none
    labels: frozenset[str] = frozenset()
    acceptance: bool = False  # an acceptance criterion given earlier in the line, or in the claim
    title: str = ""  # a create's title
    issue_type: str = ""  # a create's --type, empty for bd's default
    batch: bool = False  # a create from a file (--file, --graph)
    removed: frozenset[str] = frozenset()  # labels: the labels the change takes off
    replace: bool = False  # labels: `--set-labels`, the labels given are all the bead keeps
    prior: frozenset[str] = frozenset()  # labels: what the line already gave the bead
    # every step on a bead: what earlier steps of the line took off it, and whether one replaced them all
    prior_removed: frozenset[str] = frozenset()
    prior_replaced: bool = False


class LineState:
    """What the line has already set before each step: labels and acceptance criteria per bead."""

    def __init__(self) -> None:
        self.labels: dict[str, set[str]] = {}
        self.acceptance: set[str] = set()
        self.steps: list[Step] = []
        self.removed: dict[str, set[str]] = {}
        self.replaced: set[str] = set()

    def step(self, kind: str, bead: str, **kw) -> None:
        self.steps.append(Step(kind, bead, labels=frozenset(self.labels.get(bead, ())),
                               acceptance=bead in self.acceptance, prior_removed=frozenset(self.removed.get(bead, ())),
                               prior_replaced=bead in self.replaced, **kw))

    def refuse(self, message: str) -> None:
        self.steps.append(Step("refuse", message=message))

    def unread(self, message: str) -> None:
        """What the parser could not read: the line runs, and the session is told (df-reweb)."""
        self.steps.append(Step("unread", message=message))

    def unresolved(self, beads: list[str], what: str) -> bool:
        bad = [b for b in beads if "$" in b or "`" in b]
        if bad:
            self.refuse(f"`{what} {' '.join(bad)}`: o id vem de uma variável, que não dá para conferir "
                        "antes de rodar. Escreva o id literal.")
        return bool(bad)

    def label_change(self, beads: list[str], added: list[str], removed: list[str], replace: bool) -> None:
        """A change of labels: its `c4:` values are checked against the model, and the change may not
        leave the bead without a `c4:` (df-xlv6). Steps come before the line state takes the change in."""
        added_set = frozenset(lab.strip() for lab in added if lab.strip())
        removed_set = frozenset(lab.strip() for lab in removed if lab.strip())
        if not (added_set or removed_set or replace):
            return
        for bead in beads:
            prior = frozenset(self.labels.get(bead, ()))
            self.steps.append(Step("labels", bead, labels=added_set, removed=removed_set, replace=replace,
                                   prior=prior, prior_removed=frozenset(self.removed.get(bead, ())),
                                   prior_replaced=bead in self.replaced))
            if replace:
                self.labels[bead] = set(added_set)
                self.removed[bead] = set()
                self.replaced.add(bead)
            else:
                self.labels[bead] = (set(prior) | added_set) - removed_set
                self.removed[bead] = (self.removed.get(bead, set()) | removed_set) - added_set

    def update(self, call: BdCall) -> None:
        beads = call.positionals
        def split(flag: str) -> list[str]:
            return [lab for v in call.values(flag) for lab in v.split(",")]
        self.label_change(beads, split("--add-label") + split("--set-labels"), split("--remove-label"),
                          call.has("--set-labels"))
        if any(v.strip() for v in call.values("--acceptance")):
            self.acceptance.update(beads)
        if any(v.strip().lower() == "closed" for v in call.values("--status")):
            self.refuse("`bd update --status closed` fecha sem conferência. Feche com "
                        "`bd close <id> --reason \"...\"`.")
        claims = call.has("--claim") or any(v.strip().lower() == "in_progress" for v in call.values("--status"))
        if claims and not self.unresolved(beads, "bd update --claim"):
            for bead in beads:
                self.step("claim", bead)

    def create(self, call: BdCall) -> None:
        parents = [v for v in call.values("--parent") if v.strip()]
        if parents and not call.has("--no-inherit-labels"):
            self.refuse(f"`bd create --parent {parents[0]}` sem `--no-inherit-labels`: a filha copia as "
                        "etiquetas da mãe e a estimativa dela (`vol:`, `inc:`, `origem:`) passa por "
                        "estimativa da filha. Acrescente `--no-inherit-labels` e dê à filha as "
                        "etiquetas dela em `-l`.")
        if call.help():
            return  # bd only prints the help
        labels = frozenset(lab.strip() for v in call.values("--labels") for lab in v.split(",") if lab.strip())
        types = call.values("--type")
        title = (call.positionals or call.values("--title") or [""])[0]
        self.steps.append(Step("create", labels=labels, title=title, issue_type=types[-1].strip() if types else "",
                               batch=any(call.has(f) for f in BATCH_FLAGS)))

    def close(self, call: BdCall, implied: str = "") -> None:
        if call.help():
            return  # bd only prints the help
        if not call.positionals:
            self.refuse("`bd close` sem id fecha o último bead tocado. Diga qual: `bd close <id> ...`.")
            return
        if call.has("--claim-next"):
            self.refuse("`bd close --claim-next` reivindica outro bead sem conferir o critério de "
                        "aceite. Feche e depois reivindique com `bd update <id> --claim`.")
            return
        if self.unresolved(call.positionals, "bd close"):
            return
        reason = implied or "\n".join(call.values("--reason"))
        for bead in call.positionals:
            self.step("close", bead, reason=reason)

    def label_writer(self, call: BdCall) -> bool:
        """The verbs that write labels outside `bd update`: `label add|remove`, `tag`, `set-state` and
        `label propagate`. True when the call was one of them and is taken care of."""
        return self._label_add_remove(call) or self._tag(call) or self._set_state(call) or self._propagate(call)

    def _label_add_remove(self, call: BdCall) -> bool:
        pos = call.positionals
        if call.sub != "label" or pos[:1] not in (["add"], ["remove"]) or len(pos) < LABEL_ADD_WORDS:
            return False
        if not call.help():
            beads, label = pos[1:-1], [pos[-1]]
            adding = pos[0] == "add"
            self.label_change(beads, label if adding else [], [] if adding else label, replace=False)
        return True

    def _tag(self, call: BdCall) -> bool:
        """bd's shorthand of update --add-label, but bd keeps its label whole (no comma split, like
        `label add`), so the hook reads it whole: a `c4:` label must be a box as a whole."""
        if call.sub != "tag" or len(call.positionals) != TAG_WORDS:
            return False
        if not call.help():
            self.label_change(call.positionals[:1], [call.positionals[1]], [], replace=False)
        return True

    def _set_state(self, call: BdCall) -> bool:
        if call.sub != "set-state" or not any(state_key_is_box(a) for a in call.positionals[1:]):
            return False
        self.refuse_box_writer("bd set-state", call)
        return True

    def _propagate(self, call: BdCall) -> bool:
        pos = call.positionals
        if call.sub != "label" or pos[:1] != ["propagate"] or not any(a.strip().startswith("c4:") for a in pos[2:]):
            return False
        self.refuse_box_writer("bd label propagate", call)
        return True

    def feed(self, call: BdCall) -> None:
        if self.label_writer(call):
            return
        if call.sub == "update":
            self.update(call)
        elif call.sub in CREATE_SUBCOMMANDS:
            self.create(call)
        elif call.sub in {"close", "done"}:
            self.close(call)
        elif call.sub == "todo" and self._todo_add(call):
            if not call.help():
                self.refuse("`bd todo add` cria uma task sem etiquetas (não aceita `-l`), e todo bead precisa "
                            "de `c4:`, `vol:`, `inc:`, `origem:` e critério de aceite. Use `bd create \"Título\" "
                            "-t task -l c4:<caixa>,vol:<n>,inc:<n>,origem:<o> --acceptance \"...\"`.")
        elif call.sub == "todo" and call.positionals[:1] == ["done"]:
            call.positionals = call.positionals[1:]
            self.close(call)
        elif call.sub in IMPLIED_REASONS:
            flag, prefix = IMPLIED_REASONS[call.sub]
            other = (call.values(flag) or [""])[-1]
            call.positionals = call.positionals[:1]  # bd takes one id; the reason is bd's own
            self.close(call, implied=f"{prefix} {other}")
        else:
            self.bulk(call)

    @staticmethod
    def _todo_add(call: BdCall) -> bool:
        """`bd todo ... add ...`, read fail-closed: bd's parser finds the subcommand by skipping flags
        its own way (`bd todo -qd add T` runs add with -d T), so the word `add` anywhere in the call,
        as a positional or a flag's value, counts as add (df-8x0m.23.51)."""
        if call.positionals[:1] == ["done"]:
            return False
        return "add" in call.positionals or any(v == "add" for vs in call.options.values() for v in vs)

    def refuse_box_writer(self, verb: str, call: BdCall) -> None:
        """set-state and propagate change a `c4:` without the model check (df-5gto)."""
        if call.help():
            return
        self.refuse(f"`{verb}` troca o `c4:` sem conferir a caixa no modelo. Use "
                    "`bd label add <id> c4:<caixa>` e `bd label remove <id> c4:<velha>`, que o hook confere.")

    def bulk(self, call: BdCall) -> None:
        """The verbs that close or claim many beads at once: refused unless a dry run (or the help)."""
        if call.sub == "epic" and call.positionals[:1] == ["close-eligible"] and not call.dry_run():
            self.refuse("`bd epic close-eligible` fecha vários épicos sem conferência. Feche cada um com "
                        "`bd close <id> --reason \"...\"`.")
        elif call.sub == "duplicates" and call.has("--auto-merge") and not call.dry_run():
            self.refuse("`bd duplicates --auto-merge` fecha as duplicatas sem conferência. Feche cada uma "
                        "com `bd duplicate <id> --of <outro>`.")
        elif call.sub == "batch" and not (call.dry_run() or call.help()):
            self.refuse("`bd batch` lê as operações da entrada padrão ou de um arquivo, que não dá para "
                        "conferir antes de rodar. Rode cada operação com o comando dela, que o hook "
                        "confere: `bd close <id> --reason \"...\"`, `bd update <id> --claim`, "
                        "`bd create \"Título\" -l c4:<caixa>,...`, `bd dep add ...`.")


def _plain(text: str) -> str:
    """The text without quotes and backslashes: `b""d close` and `'b''d' close` read as `bd close`,
    on the raw line and in the words alike, so both sides count the same hits."""
    return QUOTES.sub("", text)


def mentions(text: str) -> int:
    return len(CHECKED_MENTION.findall(_plain(text)))


def mentions_bd(command: str) -> bool:
    return bool(BD_WORD.search(command) or mentions(command))


HEREDOC_WORD_END = " \t\n;&|()<>"
# Programs that run the text they are given (on stdin or as an argument): a heredoc on a line that
# names one may be run, so its body stays checked.
SHELL_PROGRAMS = frozenset({"bash", "sh", "zsh", "dash", "ksh", "mksh", "fish", "csh", "tcsh", "busybox",
                            "eval", "source", ".", "xargs", "parallel", "ssh", "script"})


def _heredoc_word(command: str, i: int) -> tuple[str, bool, int]:
    """(the delimiter, whether it was quoted, where the word ends) of the heredoc word at `i`."""
    j, single, double = i, False, False
    while j < len(command) and (single or double or command[j] not in HEREDOC_WORD_END):
        c = command[j]
        if single:
            single = c != "'"
        elif c == "\\":
            j += 1
        elif c == "'" and not double:
            single = True
        elif c == '"':
            double = not double
        j += 1
    word = command[i:j]
    return re.sub(r"[\"'\\]", "", word), any(ch in word for ch in "\"'\\"), j


def _heredoc_operator(command: str, i: int) -> tuple[tuple[str, bool, bool] | None, int]:
    """(delimiter, `<<-`, quoted) of the heredoc operator at `i` (None without a word), and where it ends."""
    j = i + 2
    dash = command.startswith("-", j)
    j += dash
    while j < len(command) and command[j] in " \t":
        j += 1
    delimiter, quoted, end = _heredoc_word(command, j)
    return ((delimiter, dash, quoted) if delimiter else None), end


def _read_bodies(command: str, i: int, pending: list[tuple[str, bool, bool]]) -> tuple[list[tuple[int, int, bool]], int]:
    """The bodies of the `pending` heredocs, one after another from `i`, and where the last one ends."""
    spans = []
    for delimiter, dash, quoted in pending:
        start = i
        while i < len(command):
            stop = command.find("\n", i)
            stop = len(command) if stop < 0 else stop
            text = command[i:stop]
            i = stop + 1
            if (text.lstrip("\t") if dash else text) == delimiter:
                break
        spans.append((start, min(i, len(command)), quoted))
    return spans, i


def _heredoc_bodies(command: str) -> list[tuple[int, int, bool]]:
    """(start, end, quoted delimiter) of each heredoc body of the line, its closing line included. A
    body starts after the newline of the line that opened it, as in bash; one with no closing line
    runs to the end."""
    spans, pending, single, double, i = [], [], False, False, 0
    while i < len(command):
        c = command[i]
        if single:
            single = c != "'"
        elif c == "\\":
            i += 1
        elif c == "'" and not double:
            single = True
        elif c == '"':
            double = not double
        elif not double and command.startswith("<<", i) and not command.startswith("<<<", i):
            opened, i = _heredoc_operator(command, i)
            pending += [opened] if opened else []
            continue
        elif c == "\n" and not double and pending:
            read, i = _read_bodies(command, i + 1, pending)
            spans += read
            pending = []
            continue
        i += 1
    return spans


def heredoc_data(command: str) -> str:
    """The line without the heredoc bodies that are data (df-c1y6): a file written by `cat > f <<EOF`
    or a Python script on `python3 - <<'EOF'` may cite `bd create` without running it. A body stays
    when it can run: its delimiter is unquoted and it has `$(` or a backtick (bash expands them), or
    the rest of the line names a program that runs text (SHELL_PROGRAMS: `bash <<EOF`, `cat <<EOF |
    sh`) or runs text itself (`$(`, a backtick, `<(`, `>(`, `<<<`). Known limit: a script run this way
    (Python calling bd) is read like a script file, that is, not at all."""
    spans = [(a, b) for a, b, quoted in _heredoc_bodies(command)
             if quoted or not ("$(" in command[a:b] or "`" in command[a:b])]
    if not spans:
        return command
    rest, at = [], 0
    for start, end in spans:
        rest.append(command[at:start])
        at = end
    rest.append(command[at:])
    stripped = "".join(rest)
    try:
        words = line_tokens(stripped)
    except ValueError:
        return command
    if first_outside_single(stripped, RUNS_TEXT) >= 0 or any(w.rsplit("/", 1)[-1] in SHELL_PROGRAMS for w in words):
        return command
    return stripped


def read_line(command: str) -> list[Step]:
    """The claims and closes a shell line will run, each with what the line set before it."""
    if not mentions_bd(command):
        return []
    command = heredoc_data(command)
    line = LineState()
    try:
        commands = split_commands(command)
    except ValueError:
        if mentions(command):
            line.unread("aspas sem par? Passe o motivo entre aspas simples ou duplas, sem heredoc: "
                        "`bd close <id> --reason \"...\"`.")
        return line.steps
    if ansi_c_quoted(command) and mentions(command):
        line.unread("a linha tem `$'...'` (aspas ANSI-C) e um `bd <verbo>` conferido: o hook não lê "
                    "essas aspas. Rode o bd num comando só dele, com aspas simples ou duplas.")
    if redirected_bd(command):
        line.unread("uma chamada bd tem um redirecionamento antes do verbo. Ponha o redirecionamento "
                    "depois do comando bd: `bd close <id> --reason \"...\" 2>/dev/null`.")
    spare = read_mentions(commands) - mentions(substituted(command))
    raw = mentions(command)  # the whole line: a heredoc body can fool drop_comments
    if hidden_mentions(commands) or max(raw, mentions(" ".join(line_tokens(command)))) > spare:
        line.unread("a linha tem um `bd <verbo>` conferido que o hook não lê como chamada direta "
                    "(wrapper como timeout, xargs, sh -c, ou o bd citado num texto). Rode o bd direto, "
                    "sem wrapper, num comando só dele: `bd close <id> --reason \"...\"`. Se o verbo "
                    "está só num texto (prompt, nota, descrição), escreva o texto num arquivo e passe-o "
                    "com `\"$(cat arquivo)\"`, um bd por chamada: `claude --bg \"$(cat prompt.md)\"`, "
                    "`bd update <id> --append-notes \"$(cat nota.md)\"` (df-rdl75).")
    return read_commands(commands, line)


RUNS_TEXT = ("$(", "<(", ">(", "<<<")


def redirected_bd(command: str) -> bool:
    """A direct bd call with a redirection between bd and its verb (`bd 2>/dev/null close`): the
    pattern does not see that call on the raw line, so its credit would be spare (df-g1ko)."""
    return any(_redirect_before_verb(words) for words in _marked_commands(command))


def _marked_commands(command: str) -> list[list[str]]:
    """The simple commands of the line with a REDIRECT mark where each redirection was."""
    out, cur = [], []
    for tok in line_tokens(command, redirects=True):
        if tok and set(tok) <= set(OPERATOR_CHARS):
            out.append(cur)
            cur = []
        else:
            cur.append(tok)
    out.append(cur)
    return out


def _redirect_before_verb(cur: list[str]) -> bool:
    call = parse_bd(strip_prefix([w for w in cur if w != REDIRECT]))
    if call is None or call.sub not in CHECKED_VERBS:
        return False
    rest = cur[len(cur) - len(strip_prefix(cur)):]
    head = rest[:rest.index(call.sub)] if call.sub in rest else cur
    return REDIRECT in head


def ansi_c_quoted(command: str) -> bool:
    """`$'...'` outside single quotes: bash reads backslash escapes there that shlex does not."""
    return first_outside_single(command, ("$'",)) >= 0


def first_outside_single(command: str, marks: tuple[str, ...]) -> int:
    """Where the first of `marks` (or a backtick, for substitutions) starts outside single quotes,
    or -1."""
    single, double, i = False, False, 0
    while i < len(command):
        c = command[i]
        if single:
            single = c != "'"
        elif command.startswith(marks, i) or (marks is RUNS_TEXT and c == "`"):
            return i
        elif c == "\\":
            i += 1
        elif c == "'" and not double:
            single = True
        elif c == '"':
            double = not double
        i += 1
    return -1


def substituted(command: str) -> str:
    """The line from the first place bash runs text (`$(`, a backtick, a process substitution `<(` or
    `>(`, or a here-string `<<<`, outside single quotes) to the end: it runs, the splitter drops or
    misreads it, and where it ends cannot be told safely, so no hit there gets credit (df-g1ko)."""
    i = first_outside_single(command, RUNS_TEXT)
    return command[i:] if i >= 0 else ""


def credit(words: list[str]) -> int:
    """The `bd <verb>` hits the parser accounts for in one simple command: a checked bd call it reads
    and each hit inside its arguments (a reason that cites `bd close`), or each hit in a text that
    never runs. A direct call gets no more than the hits of its own text with quotes, backslashes and
    redirections dropped (its words joined): a call the regex misses (a global flag's value with a
    space, `--actor "a b"`) lends nothing to another command (df-g1ko)."""
    bare = strip_prefix(words)
    call = parse_bd(bare)
    if call is None:
        return sum(mentions(w) for w in message_args(bare))
    own = (call.sub in CHECKED_VERBS) + sum(mentions(w) for w in bare[1:])
    return min(own, mentions(" ".join(words)))


def hidden_mentions(commands: list[list[str]]) -> bool:
    """A simple command whose own hits (its words joined) pass its credit."""
    return any(mentions(" ".join(words)) > credit(words) for words in commands)


def read_mentions(commands: list[list[str]]) -> int:
    """The credit of the whole line, against the hits of the raw line."""
    return sum(credit(words) for words in commands)


# Text arguments that never run: a commit message, a PR body, a search pattern. A `bd close` cited
# there is read. gh takes `pr`/`issue` and one of the verbs below.
GIT_TEXT_FLAGS = {"commit": ("-m", "--message"), "tag": ("-m", "--message"), "log": ("--grep",),
                  "grep": ("-e", "--regexp")}
GH_TEXT_FLAGS = ("-t", "--title", "-b", "--body")
GH_TEXT_VERBS = frozenset({"create", "edit", "comment", "merge"})
GREP_PROGRAMS = frozenset({"grep", "egrep", "fgrep", "rg"})
GREP_FLAGS = ("-e", "--regexp")
GIT_GLOBAL_WITH_VALUE = frozenset({"-C", "-c", "--git-dir", "--work-tree", "--namespace"})
SHORT_M = re.compile(r"^-[a-zA-Z]*m$")  # git commit -am, -qm: the message follows


def _flag_values(words: list[str], flags: tuple[str, ...], short_m: bool = False) -> list[str]:
    out = []
    for i, word in enumerate(words):
        flag, eq, value = word.partition("=")
        if eq and flag in flags:
            out.append(value)
        elif (word in flags or (short_m and SHORT_M.match(word))) and i + 1 < len(words):
            out.append(words[i + 1])
    return out


GREP_VALUE_FLAGS = frozenset({"-A", "-B", "-C", "-m", "-f", "-d", "-D", "--include", "--exclude",
                              "--exclude-dir", "--label", "--max-depth", "--max-count", "--file"})
RG_VALUE_FLAGS = GREP_VALUE_FLAGS | {"-g", "--glob", "-t", "--type", "-T", "--type-not", "-M", "-j", "-r",
                                     "--replace", "-E", "--encoding", "--max-columns", "--threads",
                                     "--iglob", "--type-add", "--ignore-file", "--sort", "--sortr"}


def _pattern(words: list[str], value_flags: frozenset[str] = GREP_VALUE_FLAGS) -> list[str]:
    """A grep's pattern: its -e values, or else its first operand (a flag's value is skipped). None
    with `--pre`, which runs a command on each file."""
    if any(w == "--pre" or w.startswith("--pre=") for w in words):
        return []
    given = _flag_values(words, GREP_FLAGS)
    if given:
        return given
    words_ = iter(words)
    for word in words_:
        if word == "--":
            return list(words_)[:1]
        if not word.startswith("-"):
            return [word]
        if word in value_flags:
            next(words_, None)
    return []


def message_args(words: list[str]) -> list[str]:
    """The text arguments of a git commit/tag/log/grep, gh pr|issue create|edit|comment|merge, a
    grep/rg or scripts/beads/fechar.py: a message, a title, a body, a pattern or a reason's text."""
    if not words:
        return []
    if os.path.basename(words[0]).startswith("python") and words[1:2] and words[1].endswith("beads/fechar.py"):
        return _flag_values(words[2:], FECHAR_TEXT_FLAGS)  # the reason's text, which bd never runs
    if words[0] in GREP_PROGRAMS:
        return _pattern(words[1:], RG_VALUE_FLAGS if words[0] == "rg" else GREP_VALUE_FLAGS)
    if words[0] == "gh":
        if words[1:2] in (["pr"], ["issue"]) and words[2:3] and words[2] in GH_TEXT_VERBS:
            return _flag_values(words[3:], GH_TEXT_FLAGS)
        return []
    return _git_text(words) if words[0] == "git" else []


def _git_text(words: list[str]) -> list[str]:
    i = 1
    while i < len(words) and words[i].startswith("-"):  # git's global options before the subcommand
        i += 2 if words[i] in GIT_GLOBAL_WITH_VALUE else 1
    sub, rest = (words[i], words[i + 1:]) if i < len(words) else ("", [])
    if sub == "grep":
        return _pattern(rest)
    flags = GIT_TEXT_FLAGS.get(sub)
    return _flag_values(rest, flags, short_m=sub in {"commit", "tag"}) if flags else []


def read_commands(commands: list[list[str]], line: LineState | None = None) -> list[Step]:
    """The claims and closes of already split simple commands (word lists), in order."""
    line = line or LineState()
    for words in commands:
        call = parse_bd(strip_prefix(words))
        if call is not None:
            line.feed(call)
    return line.steps


# --------------------------------------------------------------------------- the rules


def label_values(labels: set[str] | frozenset[str], key: str) -> list[str]:
    prefix = key + ":"
    return [lab[len(prefix):] for lab in labels if lab.startswith(prefix)]


def need(labels, key: str, allowed: tuple[str, ...], bead: str, what: str) -> str | None:
    """A gap if the bead has no `key:<v>` with v in `allowed`; the message lists the values."""
    found = label_values(labels, key)
    if any(v in allowed for v in found):
        return None
    wrong = f" (`{key}:{found[0]}` não vale)" if found else ""
    return (f"`{key}:` — {what}{wrong}. Valores: {', '.join(allowed)}. "
            f"`bd label add {bead} {key}:<valor>`")


def need_free(labels, key: str, bead: str, what: str) -> str | None:
    """A gap if the bead has no `key:<v>` with a non-empty v (any value goes)."""
    if any(v.strip() for v in label_values(labels, key)):
        return None
    return f"`{key}:` — {what}. Valor livre. `bd label add {bead} {key}:<valor>`"


def duplicate_problems(labels, bead: str) -> list[str]:
    """A gap for each single-valued label the bead carries with two different values (df-b89w)."""
    out = []
    for key in SINGLE_VALUED:
        values = sorted(set(label_values(labels, key)))
        if len(values) > 1:
            both = ", ".join(f"`{key}:{v}`" for v in values)
            out.append(f"`{key}:` em dobro ({both}) — fique só com o valor deste bead (uma filha herda as "
                       f"etiquetas da mãe; crie com `--no-inherit-labels`). Antes, em outro comando: "
                       f"`bd label remove {bead} {key}:<o que sobra>`")
    return out


def note_problem(reason: str) -> str | None:
    """A gap unless the reason carries Conferi:, Não conferi: and Assumi:, each followed by text."""
    marks = list(NOTE_MARK.finditer(reason))
    filled = set()
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(reason)
        if re.search(r"\w", reason[m.end():end]):
            key = re.sub(r"\s+", " ", m.group(1).lower()).replace("ã", "a")
            filled.add(key)
    missing = [name for key, name in NOTE_NAMES.items() if key not in filled]
    if not missing:
        return None
    return ("nota de fechamento — o `--reason` traz `Conferi:`, `Não conferi:` e `Assumi:`, cada um "
            f"com texto (pode ser \"nada\"). Falta: {', '.join(missing)}. Reescreva o `--reason`.")


def difficulty_problems(labels, bead: str, reason: str = "") -> list[str | None]:
    """`vol-real:`/`inc-real:` for each axis the bead was estimated on. Written in the reason's text
    instead of as a label, the refusal says so: it was the cause of most refused closes (df-gz7ve)."""
    out = []
    for axis, what in (("vol", "quanto trabalho deu de fato"), ("inc", "quanto precisou investigar de fato")):
        gap = need(labels, f"{axis}-real", LEVELS, bead, what) if label_values(labels, axis) else None
        if gap and re.search(rf"\b{axis}-real\s*:", reason):
            gap += " (escrito no texto do `--reason` não conta: é etiqueta)"
        out.append(gap)
    return out


def reason_parts(reason: str) -> dict[str, str]:
    """The reason split as fechar.py writes it: `motivo`, the free text before the first mark, then
    the text after each mark of REASON_PARTS (`Não servido pela prod:` is text, not a mark)."""
    marks = [(m.start(), m.end(), re.sub(r"\s+", "-", m.group(1).lower()).replace("ã", "a"))
             for m in NOTE_MARK.finditer(reason)]
    marks += [(m.start(), m.end(), "servido") for m in SERVED_MARK.finditer(reason)
              if not NEGATED.search(reason[:m.start()])]
    marks.sort()
    parts = {"motivo": reason[:marks[0][0]].strip() if marks else reason.strip()}
    for i, (_, end, key) in enumerate(marks):
        text = reason[end:marks[i + 1][0] if i + 1 < len(marks) else len(reason)].strip()
        parts[key] = f"{parts[key]} {text}".strip() if key in parts else text
    return parts


def reason_text(motivo: str, parts: dict[str, str]) -> str:
    """The reason fechar.py writes: the free text, then each part of REASON_PARTS that has text."""
    pieces = [motivo.strip(), *(f"{mark} {parts[k].strip()}" for k, mark in REASON_PARTS.items()
                                if (parts.get(k) or "").strip())]
    return " ".join(p for p in pieces if p)


NEED_GAP = re.compile(r"^`([a-z-]+):` — ")  # what `need` and `need_free` write: a label that is missing


def fechar_line(bead: str, reason: str, gaps: list[str]) -> str | None:
    """The fechar.py command that closes this bead with what the gaps ask (df-9s6fw), or None when no
    gap is a label it sets, the note or the prod check. A label's value comes from the reason's text
    when written there (`vol-real:1`), else a placeholder; the reason's parts are carried over."""
    keys = {m.group(1) for g in gaps if (m := NEED_GAP.match(g))} & set(FECHAR_LABELS)
    note = any(g.startswith("nota de fechamento") for g in gaps)
    served = any("`Servido pela prod:`" in g[:40] for g in gaps)
    if not (keys or note or served):
        return None
    parts = reason_parts(reason)
    words = [bead]
    for key in (k for k in FECHAR_LABELS if k in keys):
        value, parts["motivo"] = _label_from_text(key, parts["motivo"])
        words += [f"--{key}", value]
    motivo = " ".join(parts["motivo"].split())
    words += ["--motivo", motivo] if motivo else []
    for key in REASON_PARTS:
        if parts.get(key) or key != "servido" or served:
            words += [f"--{key}", parts.get(key) or _PLACEHOLDERS.get(key, "<texto>")]
    return f"{FECHAR} {shlex.join(words)}"


_PLACEHOLDERS = {"servido": "<comando e status>"}


def _label_from_text(key: str, text: str) -> tuple[str, str]:
    """(the value for `--key`, the text without it). Only a value of a closed list is taken from the
    text: `erro: agora` is prose, `vol-real:2` is not. Else a placeholder, and the text stays."""
    values = FECHAR_LABELS[key]
    if not values:
        return "<valor>", text
    written = re.search(rf"(?<![\w-]){key}\s*:\s*({'|'.join(values)})(?![\w-])", text)
    if not written:
        return f"<{'|'.join(values)}>", text
    return written.group(1), text.replace(written.group(0), "", 1)


def estimate_problems(labels, bead: str) -> list[str | None]:
    """A gap for each axis of the estimate (`vol:`, `inc:`) the bead does not have (df-ugnz)."""
    return [need(labels, axis, LEVELS, bead, what)
            for axis, what in (("vol", "quanto trabalho deve dar"), ("inc", "quanto deve precisar investigar"))]


def furo_problems(labels, bead: str, exists, candidates) -> list[str]:
    """`furo-de:` (a bead id or `nenhum`) on every bug, and `etapa:` when it names a bead."""
    furos = label_values(labels, "furo-de")
    if not furos:
        found = candidates(bead)
        hint = (f" Candidatos (commits recentes dos arquivos alterados): {', '.join(found)}."
                if found else " Nenhum candidato nos commits dos arquivos alterados.")
        return [f"`furo-de:` — de qual bead este bug escapou, ou `nenhum` se não dá para apontar "
                f"(código anterior aos beads, causa externa).{hint} `bd label add {bead} furo-de:<id>` "
                f"ou `bd label add {bead} furo-de:{NO_FURO}`"]
    target = furos[0]
    if target == NO_FURO:
        return []
    if target == bead or not BEAD_ID.match(target) or not exists(target):
        return [f"`furo-de:{target}` não é um bead existente (nem `{NO_FURO}`). "
                f"`bd label remove {bead} furo-de:{target}` e ponha o certo."]
    return [need(labels, "etapa", ETAPAS, bead, f"a etapa de {target} que deveria ter pego o problema")]


def close_exempt(issue: dict, labels, reason: str) -> bool:
    """A close that passes untouched: a session or epic, the waiver, or a close without work."""
    return (issue.get("issue_type") in CLOSE_SKIPPED_TYPES or WAIVER in labels
            or reason.strip().lower().startswith(NO_WORK_PREFIXES))


def close_problems(issue: dict, reason: str, extra_labels, exists, candidates) -> list[str]:
    """Gaps that keep `bd close` of this bead from going ahead (empty: it may close)."""
    labels = set(issue.get("labels") or ()) | set(extra_labels)
    if close_exempt(issue, labels, reason):
        return []
    bead = issue["id"]
    bug = issue.get("issue_type") == "bug"
    found = duplicate_problems(labels, bead) + difficulty_problems(labels, bead, reason)
    found.append(need(labels, "origem", ORIGENS, bead, "de onde veio o bead"))
    if bug:
        found.append(need(labels, "camada", CAMADAS, bead,
                          "a verificação que deveria ter pego o bug (o tipo do erro vai em `erro:`)"))
        found.append(need_free(labels, "erro", bead, "o tipo do erro (ex.: dados, crash, windows, instavel)"))
    if str(issue.get("created_at") or "")[:10] >= CUTOFF:
        if bug:
            found.append(need(labels, "achado-por", ACHADO_POR, bead, "quem pegou o problema de fato"))
            found += furo_problems(labels, bead, exists, candidates)
        elif label_values(labels, "furo-de"):
            found += furo_problems(labels, bead, exists, candidates)
        found.append(note_problem(reason))
    return [f for f in found if f]


def claim_problems(issue: dict, lint_missing: list[str] | None, acceptance: bool,
                   extra_labels=()) -> list[str]:
    """Gaps that keep `bd update --claim` of this bead from going ahead."""
    if issue.get("issue_type") in CLAIM_SKIPPED_TYPES:
        return []
    bead = issue["id"]
    labels = set(issue.get("labels") or ()) | set(extra_labels)
    found = duplicate_problems(labels, bead)
    if str(issue.get("created_at") or "")[:10] < CUTOFF:
        return found
    if issue.get("issue_type") not in CLOSE_SKIPPED_TYPES:  # an epic is not measured: no real difficulty at close
        found += [f for f in estimate_problems(labels, bead) if f]
    if acceptance or lint_missing is None:
        return found
    missing = [m.lstrip("# ").strip() for m in lint_missing if "Criteria" in m]
    if not missing:
        return found
    return [*found, f"critério de aceite — como saber que ficou pronto ({', '.join(missing)}). "
            f"`bd update {bead} --acceptance \"...\"` e depois reivindique."]


def box_ids(model: dict | None) -> set[str] | None:
    """The element ids (fqns) of the architecture model; None when it has none to offer."""
    elements = (model or {}).get("elements")
    ids = {e["id"] for e in elements if isinstance(e, dict) and isinstance(e.get("id"), str) and e["id"]} \
        if isinstance(elements, list) else set()
    return ids or None


def _tree(ids) -> str:
    """The ids as one line, children in braces after their parent: {a, a.b, a.b.c, d} is `a.{b.{c}}, d`."""
    children: dict[str, list[str]] = {}
    for i in sorted(ids):
        head, _, rest = i.partition(".")
        children.setdefault(head, [])
        if rest:
            children[head].append(rest)
    return ", ".join(head + (f".{{{_tree(rest)}}}" if rest else "") for head, rest in children.items())


def box_listing(ids: set[str]) -> list[str]:
    """The valid ids grouped by first segment: the loose boxes on one line, then each top box with
    everything below it (`casaHoje.{ninhoHoje.{listaHoje}}`: each level is an id of its own)."""
    tops = sorted({i.split(".", 1)[0] for i in ids})
    nested = [t for t in tops if any(i.startswith(t + ".") for i in ids)]
    loose = [t for t in tops if t not in nested]
    out = [f"soltos: {', '.join(loose)}"] if loose else []
    return out + [_tree(i for i in ids if i.split(".", 1)[0] == t) for t in nested]


def c4_problems(step: Step, ids: set[str]) -> list[str]:
    """A create needs at least one `c4:<box>` and every `c4:` it carries names a box of the model
    or `transversal`; a session bead is free (df-8x0m.23.36)."""
    if step.issue_type.lower() == "session":
        return []
    if step.batch:
        return [f"`bd create --file`/`--graph` cria em lote e o lote não dá para conferir (cada bead precisa "
                f"de `{C4}:<caixa>`). Crie um por vez: `bd create \"Título\" -l {C4}:<caixa>,...`."]
    values = sorted(set(label_values(step.labels, C4)))
    wrong = wrong_boxes(step.labels, ids)
    if values and not wrong:
        return []
    what = (f"{', '.join(f'`{C4}:{v}`' for v in wrong)} não é caixa do modelo" if wrong
            else f"falta `{C4}:` com a caixa do modelo C4 que o bead toca")
    return [what + box_help(ids)]


def wrong_boxes(labels, ids: set[str]) -> list[str]:
    """The `c4:` values among `labels` that are neither a box of the model nor `transversal`."""
    return sorted(v for v in set(label_values(labels, C4)) if v not in ids and v != C4_ANYWHERE)


def box_help(ids: set[str]) -> str:
    """The valid `c4:` values, to follow a refusal."""
    return (f". Valores: `{C4}:{C4_ANYWHERE}` (modo de trabalho, várias partes) ou o id completo de uma "
            f"caixa de arquitetura/modelo.json do origin/main, de qualquer nível (`a.{{b.{{c}}}}` dá `{C4}:a`, "
            f"`{C4}:a.b` e `{C4}:a.b.c`); o trabalho sobre o que roda hoje aponta uma caixa ...Hoje, o que "
            f"constrói o alvo uma ...Alvo (docs/bead-check.md):\n  "
            + "\n  ".join(box_listing(ids))
            + "\n  Uma caixa criada no seu branch só vale depois do merge: até lá use a mãe dela ou "
            f"`{C4}:{C4_ANYWHERE}`.")


def line_view(issue: dict, step: Step, added) -> set[str]:
    """The bead's labels as the line leaves them before `step`: bd's labels less what earlier steps
    took off (none left after a `--set-labels`), plus what they added."""
    base = set() if step.prior_replaced else set(issue.get("labels") or ()) - step.prior_removed
    return base | set(added)


def label_problems(step: Step, issue: dict | None, ids: set[str]) -> list[str]:
    """A label change may add only `c4:` boxes of the model and may not leave the bead without a `c4:`
    (df-xlv6). `issue` is the bead as bd has it (None: unknown, the removal is not checked)."""
    if issue is not None and str(issue.get("issue_type") or "").lower() == "session":
        return []
    wrong = wrong_boxes(step.labels, ids)
    if wrong:
        return [f"{', '.join(f'`{C4}:{v}`' for v in wrong)} não é caixa do modelo" + box_help(ids)]
    removes_c4 = step.replace or bool(label_values(step.removed, C4))
    if issue is None or not removes_c4:
        return []
    before = line_view(issue, step, step.prior)
    after = set(step.labels) if step.replace else (before | set(step.labels)) - set(step.removed)
    if label_values(after, C4):
        return []
    return [f"a mudança tira o último `{C4}:` do bead. Ponha a caixa nova antes de tirar a velha "
            f"(`bd label add {step.bead} {C4}:<caixa>`) ou, em `--set-labels`, inclua um `{C4}:`" + box_help(ids)]


def box_gaps(issue: dict, step: Step, ids: set[str] | None) -> list[str]:
    """At claim and close, every `c4:` of the bead names a box of the model (a box renamed or removed
    on origin/main is caught here, df-xlv6), and a bead created from C4_CUTOFF on has one (df-5gto);
    nothing without a model or for a session bead."""
    if ids is None or str(issue.get("issue_type") or "").lower() == "session":
        return []
    labels = line_view(issue, step, step.labels)
    if not label_values(labels, C4) and created_since(issue, C4_CUTOFF):
        return [f"o bead não tem `{C4}:` (criado por `bd mol pour`, `bd promote` ou sem a regra?). "
                f"Ponha a caixa: `bd label add {issue['id']} {C4}:<caixa>`" + box_help(ids)]
    wrong = wrong_boxes(labels, ids)
    if not wrong:
        return []
    olds = " ".join(f"{C4}:{v}" for v in wrong)
    return [f"{', '.join(f'`{C4}:{v}`' for v in wrong)} não é caixa do modelo (a caixa mudou de nome ou "
            f"saiu do origin/main?). Troque: `bd label add {issue['id']} {C4}:<caixa>` e "
            f"`bd label remove {issue['id']} {olds}`" + box_help(ids)]


def served_boxes(model: dict | None) -> set[str]:
    """The element ids of the architecture model tagged `servidoPelaProd`."""
    elements = (model or {}).get("elements")
    return {e["id"] for e in elements if isinstance(e, dict) and isinstance(e.get("id"), str)
            and isinstance(e.get("tags"), list) and SERVED_TAG in e["tags"]} if isinstance(elements, list) else set()


def served_hits(labels, served: set[str]) -> list[str]:
    """The `c4:` values a tagged element covers: the box itself, an ancestor of it, or, below the top
    level, a descendant of it (a container label covers its tagged components; a top box such as
    `casaHoje` does not, or every bead on the whole system would be asked)."""
    def covered(v: str) -> bool:
        return any(v == t or v.startswith(t + ".") or ("." in v and t.startswith(v + ".")) for t in served)
    return sorted(v for v in set(label_values(labels, C4)) if covered(v))


def served_proof(reason: str) -> bool | None:
    """None without a `Servido pela prod:` mark in the reason; else whether any mark is followed by
    text, up to the next mark (this one or one of the closing note) or the end. A mark right after
    `não` is not one."""
    marks = [m for m in SERVED_MARK.finditer(reason) if not NEGATED.search(reason[:m.start()])]
    if not marks:
        return None
    for mark in marks:
        after = reason[mark.end():]
        stops = [m.start() for m in (NOTE_MARK.search(after), SERVED_MARK.search(after)) if m]
        if re.search(r"\w", after[:min(stops)] if stops else after):
            return True
    return False


def prod_problems(model: dict | None, issue: dict, reason: str, extra_labels, changed) -> list[str]:
    """A close of a bead whose `c4:` box is covered by an element tagged `servidoPelaProd`
    (`served_hits`) needs `Servido pela prod:` with text in the reason: what a screen or the API
    reads is done only after the prod server on Windows served it (CLAUDE.md, df-p0pu;
    df-8x0m.23.42). A decision passes, and so does a bead whose changed files (`changed(bead)`) are
    all under arquitetura/: none means no evidence, not a drawing-only bead. No model, no check."""
    labels = set(issue.get("labels") or ()) | set(extra_labels)
    if (close_exempt(issue, labels, reason) or issue.get("issue_type") in NO_PROD_TYPES
            or str(issue.get("created_at") or "")[:10] < CUTOFF):
        return []
    hits = served_hits(labels, served_boxes(model))
    proof = served_proof(reason)
    if not hits or proof:
        return []
    files = changed(issue["id"])
    if files and all(f.startswith(DESIGN_ONLY) for f in files):
        return []
    boxes = ", ".join(f"`{C4}:{v}`" for v in hits)
    what = ("`Servido pela prod:` sem texto no `--reason`" if proof is False
            else "falta `Servido pela prod:` no `--reason`")
    return [f"{what}. {boxes} {'tocam' if len(hits) > 1 else 'toca'} o que uma tela ou a API leem e roda na prod do Windows (a caixa, uma "
            f"mãe ou uma filha dela tem a tag `{SERVED_TAG}` no arquitetura/modelo.json do origin/main): só "
            "está pronto depois que o servidor da prod serviu (CLAUDE.md, df-p0pu). Depois do run na prod, "
            "peça ao servidor da prod cada rota que a tela lê e espere 200. ninho (porta 8100, atrás do "
            f"login): `{PROD_CHECK}` com o login de Lucas (docs/commands.md), ou abra a tela no celular "
            f"ou no navegador do PC. Rota sem login (a API de admin do DataForge, porta 8000, com "
            f"`dataforge serve` do `.venv-prod` de pé): `{PROD_STATUS}`. Um bead que apaga o que era "
            "servido confere o contrário: depois do deploy, a rota apagada responde 404 no servidor da "
            "prod (o mesmo comando sem login) e as telas que ficam seguem em 200. Escreva no `--reason` "
            "`Servido pela prod:` com o que rodou e o status (ex.: `Servido pela prod: ninho-com-login.sh "
            "/api/lista/itens 200`, ou `Servido pela prod: win.sh http .../api/rota-apagada 404 depois do "
            "deploy`)."]


# --------------------------------------------------------------------------- bd and git


class Bd:
    """The few bd reads the checks need. Each returns None when bd cannot answer, and `error` says why."""

    def __init__(self, cwd: Path):
        self.cwd = cwd
        self.error = ""

    def _json(self, sub: str, bead: str):
        self.error = ""
        if not BEAD_ID.match(bead):
            self.error = f'{BD_NOT_FOUND} matching "{bead}"'  # never passed on, so it cannot read as a flag
            return None
        try:
            r = subprocess.run(["bd", sub, "--json", "--readonly", "--", bead], cwd=self.cwd, capture_output=True,
                               text=True, timeout=BD_TIMEOUT, check=False)
        except subprocess.TimeoutExpired:
            self.error = f"o bd demorou mais de {BD_TIMEOUT} s"
            return None
        except (OSError, subprocess.SubprocessError) as e:
            self.error = str(e)
            return None
        if r.returncode != 0:
            self.error = r.stderr.strip() or f"o bd saiu com {r.returncode}"
            return None
        try:
            return json.loads(r.stdout)
        except ValueError:
            self.error = f"o bd devolveu JSON ilegível: {r.stdout[:200]!r}"
            return None

    def missing(self) -> bool:
        """The last read had no answer because the bead does not exist, not because bd failed."""
        return BD_NOT_FOUND in self.error

    def show(self, bead: str) -> dict | None:
        data = self._json("show", bead)
        return data[0] if isinstance(data, list) and data else None

    def memories(self) -> dict[str, str]:
        """Every memory of bd, key to text; {} when bd cannot answer."""
        try:
            r = subprocess.run(["bd", "memories", "--json", "--readonly"], cwd=self.cwd, capture_output=True,
                               text=True, timeout=BD_TIMEOUT, check=False)
            data = json.loads(r.stdout) if r.returncode == 0 else {}
        except (OSError, subprocess.SubprocessError, ValueError):
            return {}
        return {k: v for k, v in data.items() if isinstance(v, str)} if isinstance(data, dict) else {}

    def exists(self, bead: str) -> bool:
        return self.show(bead) is not None

    def lint_missing(self, bead: str) -> list[str] | None:
        data = self._json("lint", bead)
        if not isinstance(data, dict):
            return None
        return [m for r in data.get("results") or () for m in r.get("missing") or ()]


def _git(cwd: Path, *args: str) -> str:
    try:
        r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True,
                           timeout=GIT_TIMEOUT, check=False)
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout if r.returncode == 0 else ""


def cites(bead: str) -> re.Pattern[str]:
    """Bead ids with the prefix of `bead`, matched whole (df-886.1 is not df-886.14)."""
    prefix = re.escape(bead.split("-", 1)[0])
    return re.compile(rf"(?<![\w.-]){prefix}-[a-z0-9]+(?:\.\d+)*(?![\w-]|\.\d)")


def _bead_worktrees(repo: Path, bead: str) -> list[Path]:
    """Worktrees named after the bead or on a branch that carries its id."""
    out, path = [], None
    for line in _git(repo, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            path = Path(line[len("worktree "):])
        elif path is not None and (path.name == bead or (line.startswith("branch ")
                                                          and bead in cites(bead).findall(line))):
            out.append(path)
            path = None
    return out


def changed_files(repo: Path, bead: str) -> set[str]:
    """Files the bug's work touched: commits citing its id, plus its worktree's diff."""
    files = set()
    log = _git(repo, "log", "--all", "-F", f"--grep={bead}", "--format=%x1e%s%n%b%x1f", "--name-only")
    for record in log.split("\x1e"):
        message, _, names = record.partition("\x1f")
        if bead in cites(bead).findall(message):
            files.update(f for f in names.splitlines() if f)
    for wt in _bead_worktrees(repo, bead):
        base = _git(wt, "merge-base", "origin/main", "HEAD").strip()
        if base:
            files.update(f for f in _git(wt, "diff", "--name-only", base).splitlines() if f)
    return files


def furo_candidates(repo: Path, bead: str) -> list[str]:
    """Beads cited by the last commits on origin/main of each file the bug changed, most cited
    first. The bug's own commits are left out."""
    cite = cites(bead)
    counts: Counter[str] = Counter()
    for path in sorted(changed_files(repo, bead))[:MAX_FILES]:
        log = _git(repo, "log", "origin/main", f"-n{COMMITS_PER_FILE}", "--format=%s%n%b%x1e", "--", path)
        for message in log.split("\x1e"):
            cited = set(cite.findall(message))
            if bead not in cited:
                counts.update(sorted(cited))
    return [b for b, _ in counts.most_common(MAX_CANDIDATES)]


def model_on_main(repo: Path) -> dict | None:
    """arquitetura/modelo.json as origin/main has it; None when missing, empty, not JSON or not a dict."""
    text = _git(repo, "show", MODEL_ON_MAIN)
    try:
        model = json.loads(text) if text else None
    except ValueError:
        return None
    return model if isinstance(model, dict) else None


def mark_problems(model: dict | None, bead: str) -> list[str]:
    """The marks of the architecture target in `model` (origin/main's, `model_on_main`) that still
    name this bead."""
    where = marked_beads(model).get(bead) if model is not None else None
    if not where:
        return []
    return [f"o alvo da arquitetura no origin/main ainda marca este bead em {'; '.join(where)}. Num PR, "
            "tire a marca de arquitetura/alvo.c4 ou componentes-alvo.c4 (ou passe-a para o bead que continua a "
            "mudança), reveja a descrição (o que ficou pronto sai do 'Muda:' e entra no texto, igual ao de hoje) e rode "
            "`python3 scripts/arquitetura/modelo.py gerar`; depois do merge, `git fetch` e feche "
            "(df-8x0m.23.37)."]


# --------------------------------------------------------------------------- running


def check_line(command: str, bd: Bd, repo: Path) -> list[str]:
    """Every gap in the line, each prefixed with the command and bead it belongs to."""
    return check_steps(read_line(command), bd, repo)


def create_problems(step: Step, boxes: Callable[[], set[str] | None]) -> list[str]:
    """The C4 gaps of one create, prefixed with it; `boxes` gives the model's ids, None without a
    model on origin/main, and then the rule does not run."""
    ids = boxes()
    if ids is None:
        return []
    what = f"bd create {step.title}".rstrip()
    return [f"[{what}] {f}" for f in c4_problems(step, ids)]


def close_gaps(issue: dict, step: Step, bd: Bd, repo: Path, model: dict | None) -> list[str]:
    """The gaps of one close: labels and note, marks of the target still on the bead, the prod check."""
    found = close_problems(issue, step.reason, step.labels, bd.exists, lambda b: furo_candidates(repo, b))
    if WAIVER not in {*(issue.get("labels") or ()), *step.labels}:
        found += mark_problems(model, step.bead)
    return found + prod_problems(model, issue, step.reason, step.labels, lambda b: changed_files(repo, b))


def labels_step_gaps(step: Step, bd: Bd, model: dict | None) -> list[str]:
    """The C4 gaps of one label change; nothing without a model on origin/main."""
    ids = box_ids(model)
    if ids is None:
        return []
    needs_issue = step.replace or bool(label_values(step.removed | step.labels, C4))
    found = label_problems(step, bd.show(step.bead) if needs_issue else None, ids)
    return [f"[bd label {step.bead}] {f}" for f in found]


def claim_step_gaps(issue: dict, step: Step, bd: Bd, model: dict | None) -> list[str]:
    found = claim_problems(issue, bd.lint_missing(step.bead), step.acceptance, step.labels)
    if issue.get("issue_type") not in CLAIM_SKIPPED_TYPES:
        found += box_gaps(issue, step, box_ids(model))
    return [f"[bd update {step.bead} --claim] {f}" for f in found]


def close_step_problems(issue: dict, step: Step, bd: Bd, repo: Path, model: dict | None) -> list[str]:
    """Every gap of one close, unprefixed: what fechar.py asks before it writes anything."""
    found = close_gaps(issue, step, bd, repo, model)
    if not close_exempt(issue, {*(issue.get("labels") or ()), *step.labels}, step.reason):
        found += box_gaps(issue, step, box_ids(model))
    return found


def close_step_gaps(issue: dict, step: Step, bd: Bd, repo: Path, model: dict | None) -> list[str]:
    """The gaps of one close and, when fechar.py can fill them, the command that does it."""
    found = close_step_problems(issue, step, bd, repo, model)
    line = fechar_line(step.bead, step.reason, found) if found else None
    tail = [f"num comando só, que põe as etiquetas e escreve o `--reason` (troque cada <...>): `{line}`"] if line else []
    return [f"[bd close {step.bead}] {f}" for f in found + tail]


def step_gaps(step: Step, bd: Bd, repo: Path, model: Callable[[], dict | None]) -> list[str]:
    """The gaps of one step, prefixed with the command and bead it belongs to."""
    if step.kind in ("refuse", "unread"):
        return [step.message] if step.kind == "refuse" else []  # unread: a warning (`unread_notes`), not a gap
    if step.kind == "create":
        return create_problems(step, lambda: box_ids(model()))
    if step.kind == "labels":
        return labels_step_gaps(step, bd, model())
    issue = bd.show(step.bead)
    if issue is None:
        return []  # unknown bead or bd unavailable: bd answers that itself
    if step.kind == "claim":
        return claim_step_gaps(issue, step, bd, model())
    return close_step_gaps(issue, step, bd, repo, model())


def check_steps(steps: list[Step], bd: Bd, repo: Path) -> list[str]:
    """Every gap of these steps, each prefixed with the command and bead it belongs to."""
    model = functools.cache(lambda: model_on_main(repo))  # read at the first create or close, once
    return [gap for step in steps for gap in step_gaps(step, bd, repo, model)]


def render(problems: list[str]) -> str:
    """The refusal. The same-line hint only when a claim or close has gaps: labels set earlier in the
    line count for those, not for a create (its labels go in the create itself)."""
    same_line = any(p.startswith(SAME_LINE_STEPS) for p in problems)
    hint = " (etiquetas na mesma linha, antes do comando, também valem)" if same_line else ""
    return (f"Conferência do bead (docs/bead-check.md) barrou o comando. Conserte e rode de novo{hint}:\n- "
            + "\n- ".join(problems))


def unread_notes(steps: list[Step]) -> str:
    """The warning for a line that goes unchecked, in whole or in part; empty when all of it was read."""
    notes = [s.message for s in steps if s.kind == "unread"]
    if not notes:
        return ""
    return ("Conferência do bead (docs/bead-check.md): não li todo este comando, e ele seguiu sem a conferência "
            "dessa parte. Se o `bd` está só num texto, ignore. Se a linha cria, reivindica ou fecha um bead, "
            "confira as etiquetas e o motivo dele agora:\n- " + "\n- ".join(notes))


def hook(event: dict, project: Path) -> dict | None:
    """The PreToolUse answer for one event: a deny with the gaps, a warning for what could not be
    read (the command runs), or None."""
    if event.get("tool_name") != "Bash":
        return None
    command = str((event.get("tool_input") or {}).get("command") or "")
    if not mentions_bd(command):
        return None
    cwd = Path(event.get("cwd") or project)
    steps = read_line(command)
    problems = check_steps(steps, Bd(cwd if cwd.is_dir() else project), project)
    if not problems:
        note = unread_notes(steps)
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": note}} if note else None
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": render(problems)}}


# --------------------------------------------------------------------------- context at claim (df-8x0m.23.40)

MAX_CONTEXT = 16  # lines of boxes per claim: a container's outside neighbours fit (df-675g)
MAX_MEMORIES = 40  # lines of memories per claim: all of getfinance's fit (df-wyt8s)
MEMORY_CHARS = 160  # the start of each memory, like `bd memories <word>` prints it


def relation_pairs(model: dict) -> list[tuple]:
    """(source, target) of every relation of the model."""
    return [(r.get("source"), r.get("target")) for r in model.get("relations") or () if isinstance(r, dict)]


def lift(end: str, ids: set[str], ancestors: set[str]) -> str | None:
    """The shortest prefix of `end` that is a box and not one of `ancestors`."""
    parts = end.split(".")
    heads = (".".join(parts[:i]) for i in range(1, len(parts) + 1))
    return next((h for h in heads if h in ids and h not in ancestors), None)


def own_ends(pairs: list[tuple], box: str, ids: set[str]) -> set[str]:
    """Both ends of every relation of `box` itself that are boxes."""
    return {e for pair in pairs if box in pair for e in pair if e in ids}


def lifted_ends(pairs: list[tuple], box: str, ids: set[str]) -> set[str]:
    """The far ends outside `box` of its descendants' relations, each lifted out of it."""
    inside = box + "."
    ancestors = {box[:i] for i in range(len(box)) if box[i] == "."}
    far = {b for pair in pairs for a, b in (pair, pair[::-1])
           if isinstance(a, str) and a.startswith(inside) and b in ids and b != box and not b.startswith(inside)}
    return {up for b in far if (up := lift(b, ids, ancestors))}


def neighbour_tiers(model: dict, box: str) -> tuple[list[str], list[str], list[str], list[str]]:
    """The neighbours of `box` in four tiers: its parent, the far ends of its own relations, the far
    ends of its descendants' relations lifted to the outermost box that is outside `box` and not one
    of its ancestors, and its children last (its doc covers its inside). A component box has no
    last two."""
    ids = box_ids(model) or set()
    pairs = relation_pairs(model)
    parent = box.rpartition(".")[0]
    parents = [parent] if parent in ids else []
    ends = sorted(own_ends(pairs, box, ids) - {box, *parents})
    lifted = sorted(lifted_ends(pairs, box, ids) - {box, *parents, *ends})
    children = sorted(i for i in ids if i.rpartition(".")[0] == box)
    return parents, ends, lifted, children


def front_on_main(repo: Path, path: str) -> dict:
    """The front matter of `path` as origin/main has it; {} when it cannot be read."""
    text = _git(repo, "show", f"origin/main:{path}")
    if not text or arq_docs is None:
        return {}
    with tempfile.TemporaryDirectory() as tmp:  # ler_front_matter reads a path, not a text
        file = Path(tmp) / "doc.md"
        file.write_text(text, encoding="utf-8")
        try:
            return arq_docs.ler_front_matter(file)
        except ValueError:
            return {}


def box_line(model: dict, box: str, docs: dict[str, str], front: Callable[[str], dict]) -> str:
    title = next((e.get("title") for e in model["elements"] if isinstance(e, dict) and e.get("id") == box), "")
    path = docs.get(box)
    if not path:
        return f"- {box} ({title}): sem doc"
    fm = front(path)
    parts = [f"- {box} ({title}): {path}"]
    parts += [f"{k}: {fm[k]}" for k in ("topic", "read_when") if fm.get(k)]
    return " · ".join(parts)


def ordered_boxes(model: dict, values: list[str]) -> list[str]:
    """The neighbours of every box in `values`, in a fixed order: the boxes themselves, their
    parents, the far ends of their own relations, then the lifted far ends, then their children; so
    the cut at MAX_CONTEXT drops the inside of a container first."""
    tiers: list[list[str]] = [[], [], [], [], []]
    for value in values:
        if value not in (box_ids(model) or set()):
            continue
        tiers[0].append(value)
        for i, found in enumerate(neighbour_tiers(model, value), 1):
            tiers[i] += found
    return list(dict.fromkeys(b for tier in tiers for b in tier))


def context_for(issue: dict, model: dict, docs: dict[str, str], front: Callable[[str], dict]) -> str:
    """The context for one claimed bead; empty for a transversal bead or one without a c4: box."""
    boxes = ordered_boxes(model, sorted(label_values(set(issue.get("labels") or ()), "c4")))
    if not boxes:
        return ""
    lines = [box_line(model, b, docs, front) for b in boxes[:MAX_CONTEXT]]
    if len(boxes) > MAX_CONTEXT:
        lines.append(f"- ... e mais {len(boxes) - MAX_CONTEXT}")
    return (f"{issue.get('id')}: a caixa do bead e as vizinhas (arquitetura/modelo.json no origin/main); "
            "leia o doc das que o trabalho toca:\n" + "\n".join(lines))


def memories_for(issue: dict, memories: dict[str, str]) -> str:
    """The memories whose key has, as one of its `-` words, a plain label of the bead (`getfinance`,
    `ci`: no `key:value`); empty when none matches."""
    themes = sorted(lab for lab in issue.get("labels") or () if ":" not in lab)
    keys = sorted(k for k in memories if set(k.split("-")) & set(themes))
    if not keys:
        return ""
    lines = []
    for key in keys[:MAX_MEMORIES]:
        text = " ".join(memories[key].split())
        cut = text if len(text) <= MEMORY_CHARS else text[:MEMORY_CHARS - 3] + "..."
        lines.append(f"- {key}: {cut}")
    if len(keys) > MAX_MEMORIES:
        lines.append(f"- ... e mais {len(keys) - MAX_MEMORIES} (bd memories <rótulo>)")
    return (f"{issue.get('id')}: memórias do bd dos rótulos {', '.join(themes)} "
            "(`bd memories <chave>` lê uma inteira):\n" + "\n".join(lines))


def claimed(event: dict) -> list[str]:
    """The beads a Bash command that ran to the end claimed, in order, without repeats."""
    response = event.get("tool_response")
    if event.get("tool_name") != "Bash" or (
            isinstance(response, dict) and (response.get("interrupted") or response.get("error"))):
        return []
    command = str((event.get("tool_input") or {}).get("command") or "")
    if not mentions_bd(command):
        return []
    return list(dict.fromkeys(s.bead for s in read_line(command) if s.kind == "claim"))


def contexto(event: dict, project: Path) -> dict | None:
    """The PostToolUse answer for one event: the docs of the claimed beads' boxes and the memories of
    their labels, or None."""
    claims = claimed(event)
    if not claims:
        return None
    model = model_on_main(project) if arq_docs is not None else None
    docs = arq_docs.docs_por_elemento(model) if model is not None else {}
    front = functools.cache(lambda path: front_on_main(project, path))
    cwd = Path(event.get("cwd") or project)
    bd = Bd(cwd if cwd.is_dir() else project)
    issues = [i for b in claims if (i := bd.show(b))]
    memories = bd.memories() if any(":" not in lab for i in issues for lab in i.get("labels") or ()) else {}
    texts = [t for i in issues
             for t in (context_for(i, model, docs, front) if model is not None else "", memories_for(i, memories))]
    text = "\n\n".join(t for t in texts if t)
    if not text:
        return None
    return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text}}


def main(argv: list[str]) -> int:
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or ".")
    if argv[:1] in (["hook"], ["contexto"]):
        answer = hook if argv[0] == "hook" else contexto
        try:
            out = answer(json.loads(sys.stdin.read() or "{}"), project)
        except Exception:  # noqa: BLE001 -- fail open: a bug here must never stall a session
            return 0
        if out:
            sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
        return 0
    if not argv:
        sys.stderr.write(__doc__ or "")
        return 2
    problems = check_steps(read_commands([["bd", *argv]]), Bd(Path.cwd()), project)
    if problems:
        sys.stdout.write(render(problems) + "\n")
        return 1
    sys.stdout.write("ok\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
