---
topic: Rules contract, the A/B experiment and what claudemain does here
read_when: "Changing how sessions work (CLAUDE.md, .claude/, hooks, the gate's rules); the 'Project rules in force' block of a session; turning a rule on or off; the A/B experiment; a subagent launch refused for lack of a model"
related_issues: [df-vubb, df-q9xl, df-mhdj, df-e7plm, df-6vzg]
transversal: true
---

# Rules contract and the A/B experiment

## Who owns what (df-e7plm; Lucas, 2026-12-02)

claudemain observes DataForge (the stamp on each session, the mirror of these files, the
measurement) and no longer publishes the working-mode text. So:

| Thing | Where it changes |
|---|---|
| `CLAUDE.md`, all of it | here, with a `modo` bead |
| `.claude/regras.json`, `.claude/experimento.json` | here, with a `modo` bead |
| `.claude/skills/*`, `.claude/agents/*.md` | here, with a `modo` bead |
| `scripts/beads/check.py`, the quality gate's rules, DataForge's own hooks | here, with a `modo` bead |
| claudemain's hooks (`~/claudemain/publicado/atual/catalogo/*.py`, called from `.claude/settings.json`) | in `~/claudemain`: they run from its published copy |

The `modo` label is what claudemain uses to date each change in the measurement, so the bead's
description says why. Trap: in claudemain, `regras.py definir` and `publicar.py dataforge` still
copy over a skill or agent edited here (a bead is open there); do not run them until it closes.

**An Edit or Write of `.claude/regras.json` or `.claude/experimento.json` runs `regras.py conferir
dataforge` by itself** (a PostToolUse hook in `.claude/settings.json`, df-15qrh, with the published
copy, `~/claudemain/publicado/atual/catalogo/regras.py`). A good edit says nothing; one with a problem
hands the session the `conferir` output at once (exit 2), to fix it then: a contract with a problem
makes `entregar` deliver no rule at all, to every session, without a word (it only logs the error).
A change made another way (a shell command) is not checked: run `conferir` (below) after it.
`conferir` also reports a skill or agent edited here as different from claudemain's copy ("a cópia
do projeto é diferente da do modo"): that report is expected.

## The contract

`.claude/regras.json` holds the categories (`vol:` is size, `inc:` is uncertainty) and the rules
turned on, each defined in claudemain's catalog. A SessionStart hook calls `regras.py entregar` from
the published copy (df-c1dt), which hands the session the text of the rules in force as a "Project
rules in force" block; a session follows it like any project rule. See and check it:

```bash
python3 ~/claudemain/catalogo/regras.py ver dataforge
python3 ~/claudemain/catalogo/regras.py conferir dataforge
```

Rules on today: `dividir_em_beads` (splitting a bead or a plan follows the `dividir-em-beads`
skill), `modelo_explicito` (a hook, `lancar.py`, refuses a subagent or a `claude --bg` / `claude -p`
session launched without a model) and `revisao_por_subagente` (one review subagent on the final diff
of a medium or large bead of partial uncertainty or more). The file is the truth; this list is not.

## The experiment (A/B)

`.claude/experimento.json` (`{"nome": "...", "b": {"regras": {...}}}`) puts its values over the
contract for about half of the sessions (arm B); arm A gets the contract as it is. Without the
file every session gets the contract as it is.

**No experiment running.** `enxuto` (df-aopj1, since 2026-12-03: arm B got the rule `enxuto`, which
points to `.claude/skills/enxuto`, Ponytail's prompt adapted to DataForge; df-modzl) was stopped on
2026-12-25 (df-iu2hw), past its agreed stop. No session gets the rule now; the skill stays installed
until Lucas reads the result (claudemain's `pesquisa/experimentos/2026-12-03-enxuto.md`).
`roteiro-v0` was stopped on 2026-11-17, before it had data. `roteiro-v1`
(df-q9xl) was stopped on 2026-12-03 without adopting its route (df-ulau3): its arm B had a `vol:2`
bead implemented by a subagent and a `vol:3` bead split, and cost more tokens, left more defects
after closing and did not cut Lucas's messages per hour (note in claudemain's
`pesquisa/experimentos/2026-11-17-roteiro-v1.md`). The `revisar` skill and
the `busca`, `implementador` and `revisor` roles (`.claude/agents/`) stay installed for any session
that launches a subagent by choice; the `orquestrar` and `depurar` skills were removed on 2026-12-22
(df-xf7be), and what was worth keeping of them is in `CLAUDE.md`. The superpowers plugin stays off:
plans and tasks live in bd. Creating, changing or removing the experiment file is
a `modo` bead, tied to a note in claudemain's `pesquisa/experimentos/`.
