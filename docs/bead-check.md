---
topic: Bead check (a create names its C4 box; a child is created without the parent's labels; claim needs an acceptance criterion; close needs the outcome labels and the note, no architecture mark left on the bead, and the prod check of a box prod serves)
read_when: "Closing a bead (scripts/beads/fechar.py, one command); a \"Conferência do bead\" refusal on bd create/new/q, bd update --claim or bd close; which c4: box a new bead gets; changing which labels a close needs; the cutoff date; the escape hatch; a close refused because arquitetura/ still marks the bead; a close refused for a missing `Servido pela prod:`; the docs a claim hands the session; a \"Subagente sem bead\" refusal (participants hook); what each priority P0-P4 means; which ready bead to pick next; a \"Prioridade herdada\" notice"
related_issues: [df-9s6fw, df-gz7ve, df-7zrsq, df-m60c, df-b89w, df-081f, df-ugnz, df-8x0m.23.37, df-8x0m.23.36, df-8x0m.23.42, df-8x0m.23.40]
transversal: true
---

# Bead check

`scripts/beads/check.py` (tests: `tests/test_beads_check.py`) checks bd's create, claim and close
before they run, from a PreToolUse hook on Bash. Every other command passes in ~30 ms, untouched.
Design: `~/claudemain/docs/superpowers/specs/2026-11-16-fechamento-do-bead-design.md`.

| Command | Needs | Applies to |
| --- | --- | --- |
| `bd create` (or `bd new`, `bd q`) | at least one `c4:<box>`, and every `c4:` a box of `arquitetura/modelo.json` on `origin/main` or `transversal`; one bead at a time (`--file`/`--graph` refused) | every create but of a session bead; nothing when `origin/main` has no readable model |
| `bd label add`/`remove`, `bd tag`, `bd update --add-label`/`--remove-label`/`--set-labels` (`bd set-state c4=` and `bd label propagate c4:` refused) | every `c4:` added a box of the model or `transversal`; the change keeps at least one `c4:` on the bead | every bead but a session bead; nothing when `origin/main` has no readable model |
| claim and close | every `c4:` the bead carries is still a box of the model (the refusal lists the valid ids and the `label add`/`label remove` that fix it) | every bead but session beads; not `descartado:`/`duplicado:`/waived closes; nothing without a model |
| `bd create --parent <id>` (or `bd new`) | `--no-inherit-labels` | every create with a parent |
| `bd update <id> --claim` | an acceptance criterion (the criteria `bd lint <id>` asks of the type; `--acceptance` in the same command counts) | beads created on or after the cutoff; not session beads |
| | the estimate: `vol:` and `inc:`, each 1 to 3 (`--add-label` in the same command counts) | beads created on or after the cutoff; not session beads or epics |
| `bd close <id> --reason "..."` | `vol-real:`/`inc-real:` (when it has `vol:`/`inc:`), `origem:` | every bead |
| | `camada:` (the check that should have caught it, from the base list) and `erro:` (the kind of error, free) | bugs |
| | `achado-por:`, `furo-de:` (bead id or `nenhum`) | bugs created on or after the cutoff |
| | `etapa:` | a bead whose `furo-de:` names a bead |
| | the note: `Conferi:`, `Não conferi:`, `Assumi:` in the reason, each with text | beads created on or after the cutoff |
| claim and close | at most one value of each of `vol:`, `inc:`, `origem:`, `vol-real:`, `inc-real:` | every bead; not session beads at claim |
| `bd close <id>` | no `#novo`/`#muda`/`#sai` mark of `arquitetura/modelo.json` on `origin/main` still names the bead | every bead, `descartado:`/`duplicado:` closes too |
| `bd close <id> --reason "..."` | `Servido pela prod:` with text in the reason (the command used and its status) | a bead whose `c4:` box is tagged `servidoPelaProd` on `origin/main`, sits under a tagged element, or (below the top level) holds one; beads created on or after the cutoff; not decisions, nor beads whose changes are all under `arquitetura/` |

**Close in one command (df-9s6fw):** `scripts/beads/fechar.py` takes every label of the close and
every part of the reason as a flag, checks them with this script's own rules before writing
anything, adds each new label in a bd call of its own and runs `bd close`:

```bash
python3 scripts/beads/fechar.py df-x --vol-real 1 --inc-real 2 --motivo "O que foi feito." \
    --conferi "..." --nao-conferi "..." --assumi "..." [--servido "ninho-com-login.sh /api/x 200"] \
    [--camada teste --erro dados --achado-por revisao --furo-de nenhum [--etapa revisao]]
```

A gap is listed as the flag that fills it, with the valid values (from `FECHAR_LABELS` here), and
the exit is 1 with nothing written; so is a flag still holding a `<...>` of the suggested line
below, and a label the bead already has with another value (remove it first). `--dry-run` only
checks. A label the bead already has with the same value is not added again, so a rerun with the
same values after a failure halfway is safe. The reason it writes is `--motivo`, then
`Conferi:`, `Não conferi:`, `Assumi:` and `Servido pela prod:` with their texts (`reason_text`; the
hook reads it back with `reason_parts`). Its `bd close` runs as a subprocess, which the PreToolUse
hook never sees: the check it would make is the one fechar.py already made. The text flags
(`--motivo`, `--conferi`...) are text to the hook, so a reason citing `bd close` passes.

Why: from 2026-12-11 to 12-14, 52 of 124 `bd close` were refused (37 of 39 sessions), and in 39 of
them `vol-real:`/`inc-real:` were written in the reason's text instead of as labels (df-gz7ve). So a
refused `bd close` now ends with the fechar.py line that closes it, with the values the reason
already wrote for a label of a closed list (`vol-real:2` in the text becomes `--vol-real 2`;
`erro: agora` stays prose), its parts carried over and a
`<...>` for each one still to fill; and a `vol-real:`/`inc-real:` gap whose text is in the reason
says that the text does not count.

**Every bead points at a C4 box (df-8x0m.23.36):** the architecture model (`arquitetura/*.c4`,
exported to `arquitetura/modelo.json`; `arquitetura/README.md`) is the map of the system, and each
bead says where on it the work lands, so the drawing can show the open beads and the bugs
(`camada:`, `erro:`) of each box. `bd create` without a `c4:` label, or with a `c4:` that is not an
element id, is refused with the valid ids, grouped by first segment
(`casaHoje.{ninhoHoje.{listaHoje}}`: each level is an id of its own, `casaHoje`,
`casaHoje.ninhoHoje`, `casaHoje.ninhoHoje.listaHoje`). Which box: work on what runs today (a fix, a
test, a refactor of existing code) points at a box of `hoje.c4` (ids ending in `Hoje`); work that
builds the target points at a box of `alvo.c4` (ids ending in `Alvo`). Take the smallest box that
holds the whole change; a bead that touches two boxes carries two `c4:` labels; how we work (hooks,
rules, docs of the process) and work spread over the whole system is `c4:transversal`. Labels go in
the create itself (`-l`, `--labels`, repeated or with commas, also glued as `-lc4:x`); a session
bead is free. A batch create (`--file`, `--graph`) is refused: its beads' labels are in a file the
hook does not read, so create them one at a time. `bd todo add` is refused too: it takes no
labels (df-8x0m.23.51).

The ids come from `origin/main:arquitetura/modelo.json` (`model_on_main`), not from the checkout:
the hook runs the main checkout's `check.py`, whose tree only moves when the automatic deploy pulls, while
`origin/main` moves with any `git fetch`. So a box created on your own branch only counts after it
merges: until then, use its parent box or `c4:transversal`. With no `modelo.json` on `origin/main`,
or one that is not a JSON object with element ids, the rule does not run (fail open). The main
checkout's `check.py` itself only gets this rule at the pull after the merge.

**The box stays valid after the create (df-xlv6):** the same check runs on every label change: `bd
label add`, `bd update --add-label` and `--set-labels` with a `c4:` that is not an element id are
refused, and so is a change that leaves the bead without any `c4:` (`bd label remove` of the last
one, `--remove-label`, `--set-labels` without a `c4:`). To move a bead to another box, add the new
one first, then remove the old. When an edit of `arquitetura/*.c4` renames or removes a box, the
beads still labelled with the old id are refused at claim and at close, with the valid ids, until
relabelled: otherwise the prod check (`served_hits`) would find no tagged box and pass silently.
`label` is a checked verb of the fail-closed rule, so a `bd label` hidden behind `xargs` or `sh -c`
is refused.

**The other label writers (df-5gto):** `bd tag <id> <label>` is bd's shorthand for `bd update <id>
--add-label <label>` and is checked the same way. `bd set-state <id> c4=<v>` and `bd label propagate
<parent> c4:<v>` change a `c4:` without the check, so they are refused with the advice to use `bd
label add`/`remove`; with any other dimension or label they pass. `tag` and `set-state` are checked
verbs, so behind a wrapper they are refused. Known limit: `bd mol pour <proto>` and `bd promote
<wisp>` create beads but take no label argument (pour copies the proto's labels, promote keeps the
wisp's), so the hook does not read them. The gap is closed at claim and close instead: a bad `c4:`
is refused there, and so is a bead created at or after 2026-11-28T10:49:16Z (`C4_CUTOFF`, the merge
time of the create rule, #270; older beads without one stay free, their backfill is df-ylfe) that
has no `c4:` at all; session beads and the types that skip the claim or close check stay free. bd
keeps the label of `bd tag` and `bd label add`/`remove` whole, with no comma split (df-q3hw), so the
hook reads it whole too: `c4:casaHoje,foo` is one label and not a box, refused; `vol:1,c4:foo` is
one label that is not a `c4:`, so it passes. Only `--add-label`, `--remove-label` and `--set-labels`
of `bd update` split on commas, and each part is checked. `--help`/`-h` only prints the help. The
`set-state` key matches in any case, with or without a `:` (`c4=`, `C4=`, `c4:=`).

**One value per label (df-b89w):** `bd create --parent` copies the parent's labels to the child, so
a child given its own estimate ends with two (`vol:1` and `vol:2`), and the claudemain measurement
drops a bead with two estimates. The refusal shows the `bd label remove` that fixes one (run it in a
command of its own, before the claim).

**A child carries only its own labels (df-081f):** a child created without labels of its own keeps
the parent's `vol:`/`inc:`/`origem:` and, by its labels, cannot be told from one that was estimated.
So `bd create --parent` without `--no-inherit-labels` is refused, whatever labels it passes.

**The claim asks for the estimate (df-ugnz):** a bead without `vol:`/`inc:` is not asked for
`vol-real:`/`inc-real:` at close and never reaches the claudemain 3x3 table, silently. The create is
not checked for it: the claim is the last moment before the work.

The allowed values live in the script (`ORIGENS`, `CAMADAS`, `ACHADO_POR`, `ETAPAS`) and are printed
in each refusal; `erro:` takes any value. Since df-ygqm `CAMADAS` is the claudemain base list
(`teste`, `propriedade`, `gui`, `estatica`, `tipos`, `mutacao`, `fim-a-fim`, `sonar`, `nenhuma`);
the old values `dados`, `crash`, `windows`, `instavel`, `dependencias` are kinds of error now, and
closed bugs were moved to `erro:` once (camada: became the check that should have caught them). Each
refusal also shows the `bd label add ...` that fixes it. When `furo-de:` is missing the refusal
lists candidates: the beads cited by the last commits on `origin/main` of the files the bug changed
(its commits, found by its id, plus its worktree's diff).

**Pass without checks:** epics and session beads at close; a reason starting with `descartado:` or
`duplicado:`; a bead labelled `fechamento:dispensado`, the escape hatch, used only when Lucas asks
(the claudemain measurement counts these). Only the escape hatch skips the mark check below.

**Architecture marks (df-8x0m.23.37):** every element or arrow of `arquitetura/alvo.c4` that differs
from today carries `#novo`, `#muda` or `#sai` and the open bead of that change
(`arquitetura/README.md`, "Marcas do alvo"). At `bd close` the hook reads
`origin/main:arquitetura/modelo.json` (`model_on_main`) and refuses the close while a mark still
names the bead, listing what it marks. Fix: in a PR, remove the mark from `alvo.c4` or
`componentes-alvo.c4`, or move it to the bead that carries the change on, take what is done out of the
description's `Muda:`, run `python3 scripts/arquitetura/modelo.py gerar`, merge, then
`git fetch` and close. A dropped bead (`descartado:`) is checked too: its mark would point at a
closed bead. With no `modelo.json` on `origin/main`, or one that is not a JSON object, nothing is
checked (fail open). CI has no bd, so this hook and the pre-commit hook `marcas-bd` (df-iy12:
`marcas.py --bd` on a commit that touches a `.c4` or `.json` file under `arquitetura/`, skipped
when bd is missing or fails) are the halves of the rule that know open from closed; the CI job
`arquitetura` checks the marks' format and that the target mirrors today
(`scripts/arquitetura/marcas.py`).

**Served by prod (df-8x0m.23.42):** what a screen or the API reads is done only after the prod
server on Windows served it (CLAUDE.md, df-p0pu): dev, CI and reviewers run on Linux, and prod's
Windows Python lacks things Linux has. The smallest elements that a screen or the API reads and that
run on Windows carry the tag `servidoPelaProd` in `arquitetura/*.c4` (`arquitetura/README.md`): the
components that serve or read (the DataForge API, the ninho routes),
the front components that call a server, and the data stores a screen shows. At `bd close` the hook
reads `origin/main:arquitetura/modelo.json` and asks for `Servido pela prod:` in the `--reason` when
a `c4:` label of the bead is covered: the box is tagged, sits under a tagged element
(`c4:casaHoje.ninhoHoje.listaHoje.x` under `listaHoje`), or holds one (`c4:casaHoje.ninhoHoje`, the
container of the tagged `listaHoje`). A top box (`c4:casaHoje`, `c4:casaAlvo`) does not reach down,
or every bead on the whole system would be asked.

What counts: any `Servido pela prod:` (any case, any spacing) followed by text, up to the next mark
of the note or of this rule. Write the command used and the status, e.g. `Servido pela prod:
ninho-com-login.sh /api/lista/itens 200`; the hook only sees that there is text, so the honesty of
the text is yours. A mark right after `não` (`Não servido pela prod: falta o deploy`) is not one.
The refusal gives how to check (df-8x0m.23.64):

- **A ninho route** (port 8100, behind the login): `scripts/prod/ninho-com-login.sh <route>...`,
  which asks each route with Lucas's session and prints `<route> <status>`, or the screen opened on
  the phone or the PC (`docs/commands.md`, "Prod is busy").
- **A route with no login** (the DataForge admin API, port 8000, with `dataforge serve` of
  `.venv-prod` up), from WSL: `scripts/prod/win.sh http <port> <route>`.
  It prints the status whatever it is.
- **A bead that deletes a served part** shows the opposite: after the deploy, the deleted route
  answers 404 on the prod server (the command with no login: a route that does not exist answers
  404 before any login is asked), and the screens that stay still answer 200. E.g. `Servido pela
  prod: win.sh http .../api/rota-apagada 404 depois do deploy; ninho-com-login.sh /api/eu 200`.

A bead that changed only docs on a covered box still writes the mark, saying why nothing was
served: `Servido pela prod: não se aplica, só docs` (Lucas, 2026-11-30; df-fdy5). The rule keeps no
exemption for it, so the hook stays as it is.

A mark in the reason, not a label, because it carries the proof. Passes: the exemptions above
(epics, sessions, `descartado:`/`duplicado:`, the escape hatch), decisions (they serve nothing),
beads created before the cutoff, beads with no covered box (`c4:transversal` included), and a bead
whose changed files (its commits, found by its id, plus its worktree's diff, as for `furo-de:`) are
all under `arquitetura/`: a change to the drawing only. No changed files found is not that: a bead
without commits of its own is still asked. With no readable model, or no element tagged, nothing is
checked (fail open). One `git show` per command line serves this check, the marks and `bd create`.

**Cutoff:** `CUTOFF` in the script, 2026-11-16. Older beads are held only to the rules that predate
it (real difficulty, origem, camada, erro), and their claims are not checked.

**Same line counts:** `bd label add <id> achado-por:teste && bd close <id> --reason "..."` passes;
so do `bd update --add-label/--set-labels/--acceptance` earlier in the line.

**Refused shortcuts:** `bd close` without an id (closes the last touched bead), `bd close
--claim-next`, `bd update --status closed`, `bd epic close-eligible` (close each epic with `bd
close`), `bd duplicates --auto-merge` (close each with `bd duplicate <id> --of <x>`), every `bd
batch` (its ops come from stdin or a file, and reading them from the line before it cannot be made
safe: `;`, `&&`, redirects, heredocs, `$VAR`, `$(...)` and printf escapes all hide a `close`; run
each op as its own bd command, which the hook checks), an id from a variable (`bd close "$ID"`), and
a close or claim the script cannot read (unbalanced quotes). `--dry-run`, `--help` and `-h` are read
by their value: `--dry-run=false` is no dry run, `--help=false` no help. bd called by path (`./bd`,
`~/.local/bin/bd`) gets the same checks.

**Wrappers fail closed (df-x7cm):** a line with the word bd (bare, quoted, escaped or by path, in
any position, inside a `sh -c "..."` string or an `echo` too) followed by a checked verb (`create`,
`new`, `q`, `update`, `close`, `done`, `todo`, `duplicate`, `duplicates`, `supersede`, `batch`,
`epic`, `label`, `tag`, `set-state`) that the parser does not read as a direct bd call is refused
with "rode o bd direto, sem wrapper": `timeout 30 bd close`, `nice -n 5 bd ...`, `sudo -u x bd ...`,
`time -p bd ...`, `xargs bd close`, `sh -c "bd close ..."`. A `bd close` cited inside the arguments
of a direct bd call (its reason) counts as read, and so does one in a text that never runs: the
message of `git commit -m` (`--message`, `-am`, `-qm`; git's `-C`/`-c` before the subcommand are
skipped), `git tag -m`, the `--title`/`--body`/`-t`/`-b` of `gh pr|issue create|edit|comment` and
`gh pr merge`, the `--grep` of `git log`, the pattern of `grep`, `rg` and `git grep`, and the text
flags of `scripts/beads/fechar.py` (`--motivo`, `--conferi`, `--nao-conferi`, `--assumi`, `--servido`). `echo`,
`printf`, `sh -c`, `xargs` and wrappers stay refused, and so does a verb cited in any other text
(the prompt of `claude --bg "..."`, a note): every rule that gave such a text credit had a way
around it (df-rdl75), so the refusal says how to pass it instead: write the text to a file and pass
it with `"$(cat arquivo)"`, one bd per call (`claude --bg "$(cat prompt.md)"`, `bd update <id>
--append-notes "$(cat nota.md)"`). No hit gets credit from the first `$(`,
backtick, process substitution (`<(`, `>(`) or here-string (`<<<`) outside single quotes to the end
of the line (it runs, even inside a commit message, and where it ends is not parsed): `$(bd create
...)` and everything after a substitution are refused, a single-quoted citation of one passes; a
grep or rg with `--pre` gets no pattern credit, and a flag's value (`-A 3`, `-g glob`) is not taken
for the pattern. Quotes and backslashes are dropped before counting, on the line and in the words
alike, so `b""d close` and `'b''d close'` count as `bd close`. `"bd" close` and `\bd close` are read
as direct calls and checked. The count is per simple command (df-g1ko): in each, the hits of its own
words joined must not pass its credit, and a direct call's credit never passes the hits of its own
text with quotes, backslashes and redirections (`2>/dev/null`, `2>&1`, `>x`, `<x`) dropped. So a
direct call the pattern misses (a global flag's value with a space, `bd --actor "a b" update ...`)
lends no credit to a wrapped `timeout 3 bd close ...` in the same line. The line is counted twice,
raw (the whole line, comments too) and on the lexer's tokens (redirections dropped), and both must
hold. A redirection between bd and its verb (`bd 2>/dev/null close`) is refused: put it after the
command. A line with `$'...'` (ANSI-C quotes) and a checked verb is refused, and so is a checked
verb in a comment (`bd show x # bd close`): a heredoc body can make a comment out of a line that
runs. Read-only verbs (`show`, `list`, `ready`, `search`, `memories`, `dep tree`) and a bd that is
only a path or a word in prose pass, wrapped or not.

**Heredoc bodies are data (df-c1y6):** the text between `<<EOF` (or `<<-EOF`, `<<'EOF'`) and its
closing line is what a program reads, not a command: a file written with `cat > f.md <<EOF` or a
script on `python3 - <<'EOF'` may cite `bd create` and pass, and a bd call after the heredoc is read
as a direct call. A body stays part of the line, and is checked as before, when it can run: its
delimiter is unquoted and it has `$(` or a backtick (bash expands them), or the rest of the line
names a program that runs text (`bash`, `sh` and the other shells, `eval`, `source`, `xargs`, `ssh`:
`bash <<EOF`, `cat <<EOF | sh`) or runs text itself (`$(`, a backtick, `<(`, `>(`, `<<<`).

**Known limits:** `bd sql` and `bd import` write to the database directly and are not read by the
hook, nor is bd called by a computed command (`$(which bd) close ...`, `$BD close ...`), a computed
verb (`bd $v df-x`), a command or verb built by brace, glob or `$IFS` expansion (`{bd,} close ...`,
`b? close ...`, `bd${IFS}close ...`), a shell function or alias that forwards to bd, or bd glued to
a short option (`env -S'bd close ...'`, `git grep -O'bd close'`), nor a script given on a heredoc to
a program that is not a shell (`python3 - <<'EOF'` calling bd through `subprocess`): it is read like
a script file, that is, not at all.

**Every verb that claims or closes (df-945n):** a claim is `bd update <id> --claim` or `bd update
<id> --status in_progress` (both get the claim checks and the claim context). A close is `bd close`,
`bd done` and `bd todo done <id>...` (each with its `--reason`), and `bd duplicate <id> --of <x>`
and `bd supersede <id> --with <x>`, read as a close with reason `duplicado: de <x>` and `descartado:
substituído por <x>` (only the hook's reading: bd stores its own reason text): no labels or note
asked, as for a dropped bead, but the architecture mark check still applies. `--help`/`-h` of any of
them passes, and so do `bd epic close-eligible --dry-run`, `bd duplicates --auto-merge --dry-run`,
`bd batch --dry-run` and `bd batch --help`/`-h`.

## By hand

```bash
python3 scripts/beads/check.py close df-x --reason "Conferi: ... Não conferi: ... Assumi: ..."
python3 scripts/beads/check.py update df-x --claim
python3 scripts/beads/check.py create "Título" -l vol:1,inc:1,c4:casaHoje.ninhoHoje
```

Same arguments as bd. Exit 1 lists the gaps, 0 prints `ok`. Read-only (`bd --readonly`).

## Hook

In `.claude/settings.json` (private), next to the session guard (both run on each Bash call; the
guard warns, this one denies):

```json
{"matcher": "Bash", "hooks": [{"type": "command", "timeout": 60,
  "command": "f=\"$CLAUDE_PROJECT_DIR/scripts/beads/check.py\"; [ -f \"$f\" ] && python3 -S \"$f\" hook; exit 0"}]}
```

The `[ -f ]` matters: python exits 2 on a missing file, and exit 2 from a PreToolUse hook blocks
the call, so a checkout without the script would refuse every Bash command.

It covers subagents too: their Bash calls go through the project's PreToolUse hooks (verified live
on 2026-11-16, df-v06a: a subagent's `bd close` of a bug without the labels was refused).

Fails open: an internal error, no bd, or an unknown bead lets the command through. Cost: ~30 ms
for a command without `bd`, ~1 s for a checked close (one `bd show`, one more per `furo-de:` id).

## Contexto no claim (df-8x0m.23.40)

`check.py contexto` is a PostToolUse hook on Bash, so it only sees a command that ran. After a `bd
update <id> --claim` it hands the session, as `additionalContext`, one line per box: for each `c4:`
box of the bead, the box itself, its parent and the far end of every relation whose source or target
is the box; for a container box also its children and the far ends of its descendants' relations,
each lifted to the outermost box outside the container that is not one of its ancestors (so a
component of `casaHoje.pipelineHoje` calling `casaHoje.backupHoje.x` lists `casaHoje.backupHoje`).
Without repeats, at most 16 lines plus `... e mais N`. The order is fixed: the bead's own boxes,
then their parents, then the far ends of their own relations, then the lifted far ends, then their
children. Within each group the boxes go per box, in the order of the bead's `c4:` labels (sorted
by id), and only each box's share is sorted by id, not the group as a whole (`p.b` with far ends
`m`, `z` and `q.a` with far end `a` give `m, z, a`), so the cut drops the inside of a container
first: its doc already covers it, the neighbours outside matter more. Each line: id,
title, the doc path (`docs_por_elemento` of `scripts/arquitetura/docs.py`) and the `topic` /
`read_when` of its front matter. The model and the doc text come from origin/main (`git show`),
like the create check. A `c4:transversal` bead, a bead without a `c4:` box, an
interrupted command, an unknown bead, a missing model or a missing `docs.py` give nothing. It never
blocks: any error exits 0 silently. A line whose claim failed but that still exits 0 (`bd update x
--claim; true`) gets the context too: the hook sees only the line's exit.

After the boxes come the bd memories of the bead's theme labels (df-wyt8s), so a session no longer
runs `bd memories getfinance` by hand: a theme label is one without `:` (`getfinance`, `ci`), and a
memory goes when one of the `-` words of its key is that label (`getfinance-saldo` for
`getfinance`; `decisao-getfinanceira` does not match). Each line is the key and the first 160
characters of the text; at most 40 lines plus `... e mais N`. A bead without a theme label skips the
`bd memories` call, and the memories come even when the model or `docs.py` is missing. Two bd calls
of up to 20 s each (`BD_TIMEOUT`) fit in the hook's 60 s; past it the hook gives nothing.

In `.claude/settings.json`, under `hooks.PostToolUse`:

```json
{"matcher": "Bash", "hooks": [{"type": "command", "timeout": 60, "command": "f=\"$CLAUDE_PROJECT_DIR/scripts/beads/check.py\"; [ -f \"$f\" ] && python3 -S \"$f\" contexto; exit 0"}]}
```

An older `check.py` without the mode reads `contexto` as a bd subcommand and prints `ok`: harmless.

## Prioridade (df-7zrsq)

The five levels of bd, with what each one means here (Lucas, 2026-12-01). No level has a size limit.

| Level | What goes in it |
|---|---|
| P0 | Lucas asked for it now; real data wrong or at risk in prod |
| P1 | What is being built now (today: every ninho module, the server's operation, removing the PC app) and a defect that makes a GetFinance number wrong |
| P2 | Planned work outside that; an engine or CI defect that hits every session |
| P3 | Worth doing, no date |
| P4 | A minor review finding, an idea, or a bead that probably lost its meaning |

The session that creates a bead picks its level itself, from this table, and never asks Lucas which
one it is (Lucas, 2026-12-01); the same when it sees an open bead at the wrong level: it moves it
and says why in the notes. Nothing is promoted when a level empties: the next level
is simply what comes first.

`scripts/beads/prioridade.py` (tests: `tests/test_beads_prioridade.py`) keeps two rules:

- **A blocker never sits below the bead that waits for it**, directly or through a chain of `blocks`
  dependencies. `herdar` raises each such blocker to the priority of what waits for it (a priority
  only rises); `conferir` lists them and exits 1. A PostToolUse hook on Bash runs `herdar` after any
  `bd` subcommand outside a short list of harmless ones (`show`, `list`, `ready`, `search`, `close`,
  `label`...: `HARMLESS` in the script), and tells the session what rose ("Prioridade herdada"). A
  parent does not pass its priority to its children. Only open, in-progress and blocked beads count:
  a deferred bead raises nothing until it comes back.
- **One order for ready work.** `proximo [n]` lists the beads of `bd ready` in the order to pick
  them; use it instead of plain `bd ready`. Inside a level: first the bead more open beads wait for
  (chains count), then the place in the parent's `Ordem:` line, then the oldest. To order the
  children of a bead, write one line `Ordem: df-x.2 df-x.1 ...` in its description or notes; the
  last such line wins, and a child it does not name comes after the named ones. A closed parent
  gives no order.

The hook, in `.claude/settings.json` (private), under PostToolUse:

```json
{"matcher": "Bash", "hooks": [{"type": "command", "timeout": 60,
  "command": "f=\"$CLAUDE_PROJECT_DIR/scripts/beads/prioridade.py\"; [ -f \"$f\" ] && python3 -S \"$f\" hook; exit 0"}]}
```

It fails open (no bd, an error: nothing happens) and costs one `bd list` of the open beads, ~3 s
with 300 of them, only after those commands.

## Participants hook (claudemain, df-9cq5)

Wired in the same `.claude/settings.json`, from claudemain's published copy of its hooks
(`~/claudemain/publicado/atual/catalogo/participar.py`, not this repo and not claudemain's working
tree, so a half-done edit there never reaches a live session; df-c1dt): it records who took part in
each bead in `~/claudemain/data/participantes.jsonl` (ids only) for the measurement.

- PostToolUse and PostToolUseFailure, matcher `Bash`: a `bd update <id> --claim` or `bd close <id>`
  that ran. PostToolUse only fires when the command exits 0; a claim inside a command that ends
  with an error reaches the hook through PostToolUseFailure. A claim or close this check refused
  never runs, so it is never recorded.
- PreToolUse, matcher `Agent|Task`, with `--exigir`: each subagent launch, filed under the bead
  cited in its description or prompt, else the one this conversation has claimed. A launch with
  neither is **refused**, except read-only types (Explore, Plan, claude-code-guide,
  statusline-setup). Cite the bead id in the description, or claim one first.

Same `[ -f ] ... ; exit 0` wrapper as above, so a machine without claudemain is not blocked.
Problems with the hook itself go to claudemain (a `cm-` bead in `~/claudemain`).

## Known limits

- A quoted argument made only of shell operators (`';'`) reads as an operator (shlex cannot tell);
  it only makes the check stricter.
- `cd` before `bd` is ignored: bd is asked from the hook's working directory.
- Not checked yet (spec's second version): running the acceptance command, proof of fix in CI,
  branch and commit citing the bead.
