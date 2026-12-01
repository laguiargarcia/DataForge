---
topic: Documentation
read_when: When writing, naming, or maintaining files under docs/
last_synced_at: "2026-05-23T01:13:02Z"
related_issues: []
transversal: true
---

# Documentation

## Structure and the INDEX (df-8x0m.23.39.2)

All project docs live in `docs/`, except the repo's `README.md` and `SECURITY.md` and the docs next
to the code: a workspace's own docs (`workspaces/<ws>/docs/`; GetFinance: `architecture.md`,
`commands.md`) and its `README.md`, and the
READMEs of `arquitetura/` and `ninho/identidade/`. The INDEX does not route them; other docs link them
(the [pipeline box doc](caixas/casa.pipeline.md) links the workspace's). `docs/INDEX.md` is the routing manifest, and it is generated:
never edit it by hand. After adding, moving or changing the front matter of a doc, or changing a
box's `doc` link in `arquitetura/`, run

```bash
python3 scripts/arquitetura/indice_docs.py gerar      # rewrite docs/INDEX.md
python3 scripts/arquitetura/indice_docs.py conferir   # what CI job `arquitetura` runs
```

Every doc belongs to one part of the INDEX, or `conferir` fails naming it:

- **A box's doc**: some element of the C4 model links it (`link ../docs/<path>.md 'doc'`). The
  INDEX lists it under its system and container with its `read_when`, once for today's and the
  target's box of the same piece.

  A box may link more docs, for example a contract or a reference doc of that one box, each with
  the title `doc extra` (`link ../docs/<path>.md 'doc extra'`, after its `doc` link). The INDEX
  lists them in the box's table after its `doc`. The `doc` stays the box's doc: `esbocar` writes it,
  and its `code:` must cover the box's `codigo`; a `doc extra` must exist with a full front matter
  (its `code:` paths must exist, but need not cover the box). Link it from today's and the
  target's box alike when it is about both. Limit: the INDEX moves a box into the table of the
  first box of its system that shares its `doc`, never by its `doc extra`, so an extra doc linked
  by boxes under different containers is a row in each of their tables.
- **A transversal doc**: it covers no box (commands, the bead check, the quality gate,
  session coordination, conventions, this file...). Its front matter says `transversal: true`, and
  the INDEX lists its `topic` and `read_when`.
- **A frozen ADR** (`docs/adr/`): no front matter (no edits); its status and read when come from the
  `ADRS` table of `scripts/arquitetura/indice_docs.py`, and a new file there fails `conferir`.
- **History** (`docs/superpowers/`, `docs/phases/`, `docs/gsd-workflow.md`,
  `docs/workbook-handoff.md`): gitignored, main checkout only; a fixed note in the INDEX names them.

## Decisions

A decision is a bead of type `decision`, not a doc (Lucas, 2026-11-27; df-883u). The bead's
description says what was decided and why, with the options weighed; its notes record that Lucas
read and accepted it. Whatever the decision changes is written into the reference doc of that part
in the same change, so the doc says the rule and the bead says why. `docs/adr/` is frozen history:
no new ADRs, no edits.

## Front matter (df-8x0m.23.39.1)

Each element of the C4 model (`arquitetura/*.c4`) links one doc here, and that doc opens with a
front matter. `python3 scripts/arquitetura/docs.py conferir` (CI job `arquitetura`) fails when one
is missing or incomplete. It also fails on a file under `docs/caixas/` that no element links (by
`doc` or `doc extra`), and on an element with two `doc` links: remove a box's doc with the box
(`scripts/arquitetura/docs.py::conferir`). It checks the citations of code in the docs too
(below). The front matter:

```yaml
---
topic: Engine
read_when: When working on DAG execution, task running, or job orchestration
code:
  - dataforge/engine.py
  - dataforge/dag.py
status: pronto
---
```

- `topic` and `read_when`: what the doc is about and when to read it.
- `code`: the files and folders the doc covers, from the repository root. It has to cover the
  `metadata.codigo` of every element that links the doc (a folder covers what is under it); the
  doc may add paths, and each one must exist. The model is the single source: change `codigo` in
  the `.c4`, then here.
- `status`: `esboço` (a sketch) or `pronto` (a real doc). A box without a doc gets a sketch in
  `docs/caixas/` from `python3 scripts/arquitetura/docs.py esbocar`, built from the model alone
  (a box whose Hoje/Alvo twin already links a doc gets that same doc instead). A sketch carries
  `gerado: sha256-…`, the hash of its text without that line: while it matches, nobody edited the
  sketch, and `esbocar` rewrites it when anything it is built from changes (title, kind, description,
  technology or `codigo` of an element, or the set of ids sharing the sketch). Any
  hand edit breaks the hash, so `esbocar` never touches that file again; writing the real doc over
  it ends with `status: pronto` (and the `gerado` line can go).
- Other keys (`related_issues`, `last_synced_at`, `subsystem`, a sketch's `gerado`) may stay.

The block is a flat subset of YAML, read without a YAML library (the bead hook runs `python3 -S`):
only `key: value` lines (plain, `"double-quoted"`, `'single-quoted'` or `[a, b]`) and `key:`
followed by `- item` lines; nothing nested. Quote a value that holds `: ` or starts with a YAML
sign, so GitHub still renders it.

## What goes in a box doc (df-uo2l3)

A doc that repeats the code goes stale every time the code changes, and a fact written in two docs
ends up different in each. So a box doc holds what the code cannot say:

- why the box exists and why it is made this way (with the `decision` bead, when there is one);
- its contract: what it takes, what it gives, and to whom it talks;
- the traps: what has broken, what is easy to get wrong, with the bead;
- where to start reading: the few symbols that open the box, cited as below.

It leaves out what only repeats the code: the list of a module's functions, a step-by-step of what
a function does, default values, the columns of a table, the flags of a command (`--help` and
`docs/commands.md` have them).

One fact lives in one doc, the one of the box that owns it. Another doc that needs it links there
and does not say it again. Before writing a fact, search `docs/` for it; when two docs already hold
it, keep it in the owner and turn the other into a link.

## Citing code (df-chz0m, df-m6mm)

Cite code by symbol: `path::name`. It stays right when lines move above the name, so prefer it to
a line number. The name is what the file defines, by its kind:

- `.py`: a `def`, `class` or assignment of the module, also under a module-level `if`, `try`,
  `with`, `for`, `while` or `match`/`case`, and `Class.name` for a method or attribute of a class
  (`Class.Inner.method` nests). An assignment defines only the names it binds (`a`, `b` of
  `a, *b = ...`): `x.attr = ...` and `x[i] = ...` define neither `x` nor `i`. The target of a
  module-level `for` and the name after `with ... as` count too. Not read: an import,
  a local variable of a function, a method without its class, a name a `case` pattern captures
  and the `as` name of an `except`. A pytest node id
  (`path::test_name`) is this form.
- `.c4`: the id of an element (`casaHoje.dataforgeHoje.apiHoje`, nested under its parents and its
  `extend`) or its name alone (`apiHoje`), and an arrow as `source->target`, both ends as the
  `.c4` writes them, whatever its kind (`a -[leitura]-> b` is `a->b`). An arrow may also name
  its ends short, by the last names of their ids (`apiHoje->pastaHoje`, or
  `dataforgeHoje.apiHoje->pastaHoje`), when exactly one arrow of the file fits; when two fit,
  `conferir` fails naming them, and the citation needs more of the ids. Known limit: a second
  element defined on the line that opens another (`a = x { b = y`) is not read.
- `.yaml`, `.yml`: a key, alone or as its dotted path from the top (`retry.max_attempts`); the keys
  of a list's items hang on the list's key (`tasks.name`). Text of a `|` or `>` block is no key,
  and the keys of a flow mapping (`{a: 1}`) and unquoted keys with a space are not read.
- `.toml`: a table by its full path (`tool.pytest.ini_options`; the tables it sits in, like
  `tool.pytest`, count too, but not a part alone, like `pytest`), and a key alone or with its
  table (`project.dependencies`). The items of an array and the text of a multi-line string are no
  keys, and the keys of an inline table (`{ k = 1 }`) are not read.
- `.ts`, `.tsx`, `.js`, `.jsx`, `.mjs`, `.cjs`: a `function`, `class`, `const`, `let`, `var`,
  `interface`, `type` or `enum` at column 0, after an optional `export` or `export default`,
  `declare`, `abstract` and `async`, and the names of an `export { a, b as c }` list at column 0.
  An indented declaration (a local of a function body) is not read, nor the second name of
  `const a = 1, b = 2`, nor `Class.method`; `export default class extends X` names no class. Known
  limit: text at column 0 inside a block comment or a template string reads as a declaration.

Any other kind of file (`.md`, `.sh`, `.gitignore`) has no symbols: `path::name` on it fails, so
cite it by line or name the file alone. The path resolves as a line citation's does (below), and
the file becomes the last one cited for a bare `:N` or a bare `::` name. A name after a bare `::`
belongs to the last file cited before it in the same doc, by the same rule as a bare `:N` (below),
and fails when no file was cited before it: in `scripts/arquitetura/docs.py::conferir` and
`::main`, both names are of `docs.py`. The file has to be cited in the same paragraph (a blank
line or a heading ends it) or the same table cell, by a citation or by its name alone: else the
check fails, so the file is never far above and removing another paragraph cannot move a name to
a different file (df-uo2l3.8). A bare `:N` has no such limit.
`python3 scripts/arquitetura/docs.py conferir` fails, naming the doc, its line and the citation,
when the name is not defined in the file (or a `.py` file does not parse). It checks that the name
exists, not that it still does what the doc says.

A doc may also cite code by line, as `path:N` or `path:N-M` (a dotfile like `.gitignore:3` too; a
name without an extension, like `Makefile:4`, is not read as a citation). A bare `:N` or `:N-M`
belongs to the last file cited before it in the same doc: by a citation, or by a name alone in
backticks that is a file git tracks. A name alone that is no tracked file, like `edicao.db`, does
not count and leaves the last file as it was; a name alone that could be several files makes the
next bare `:N` fail, and so does one that is no tracked file but ends like a file whose symbols
are read (`.py`, `.c4`, `.yaml`...): a moved or misspelt file, whose `:N` would else be checked
against the file cited before it (df-n0leg).
`python3 scripts/arquitetura/docs.py conferir` checks them in every doc under `docs/` and
`workspaces/GetFinance/docs/` (not `docs/adr/`, the INDEX or the history), and fails, naming the
doc, its line and the citation, when the path names no tracked file or could be several, when a
bare `:N` follows no cited file, when the range is not one (line 0, or `N-M` with `M` below `N`),
or when the line is past the file's end. Only the files git tracks count (`git ls-files`), so an
ignored or untracked file on disk changes nothing. A short path resolves from the repo root, else
from the nearest folder at or above a `code:` path of the doc (the workspace root, in a GetFinance
doc), else by its end under a `code:` folder, else by its end anywhere; when two files fit, write
more of the path. The check cannot tell a line that moved but is still inside the file, which is
why a symbol is preferred: after changing code cited by line, read the citations again.

## Reviewing the docs (df-uo2l3)

Twenty-nine general reviews in a row (2026-11-30 and 12-01, PRs #320 to #355) each found something,
and several findings came from the fix of the round before. A wide re-read of prose that repeats
code has no end, so:

- **A PR reviews its own diff.** A change to a doc is reviewed like code, on what it changed, and
  each fact it adds or edits is checked against the code in that review.
- **The gate points at the sentences to read.** `gate.py check` prints `warning: <doc>:<line> cites
  <path>::<name>, which this branch changed` for each doc line that cites a symbol the branch
  changed and left as it was (`docs/quality-gate.md`, "Stale docs"): the author and the reviewer
  of the diff read those lines.
- **What a script can check, a script checks.** A kind of finding that shows up twice becomes a
  check in `docs.py conferir` or the quality gate, not a note for the next reviewer.
- **A general review happens only when Lucas asks for one**, with a named scope (which docs, which
  question). It is one round: its blocking findings are fixed and checked on the diff of that fix,
  and its minor findings become beads. No second general round is launched to confirm the first.
- **A doc sentence the code made false is counted** (df-ubr35, until 2026-12-15). The box docs
  still describe what the code does, and no check can tell whether such a sentence is still true.
  Whoever finds one, in the review of a diff, from the gate's doc-citation warning or by chance, fixes
  it and files a bead with the label `doc-velho` and the doc's name in the title. The count decides
  whether the "What it does" sections are cut down to contract, why and traps.

## How to Write Docs

- Lead with a `#` heading matching the filename topic
- Use tables for reference material, code blocks for commands/examples
- No invented content — only extract from working code or planning artifacts
- Keep each file focused on one topic; cross-reference with links to other docs/

## How to Update Docs

- When a decision is taken (a `decision` bead, above), write what it changes into the reference doc
  of that part, in the same change
- Update `docs/commands.md` when new CLI subcommands or API endpoints are added
- After migrating content from CLAUDE.md, verify the source was removed
- Regenerate `docs/INDEX.md` (above) in the same change

## What Stays in CLAUDE.md

Only what every session needs whatever the task; everything else lives here and is reached through
the INDEX. Today `CLAUDE.md` holds:
- the working-mode block published by claudemain (beads, git, clean workbench, exploring), which is
  never edited here (the `mudar-modo` skill);
- where to work (the clone, worktrees, prod on Windows) and the hard rules of GetFinance and ninho;
- where the docs live (`docs/INDEX.md`, decisions as beads, the history folders);
- the build, test and run commands in short, the conventions, the bead labels, git and CI/Sonar.
