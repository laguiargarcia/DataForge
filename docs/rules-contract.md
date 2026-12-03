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

**After any edit to `.claude/regras.json` or `.claude/experimento.json`, run `regras.py conferir
dataforge`** (below). Nothing else checks a hand edit, and a contract with a problem makes
`entregar` deliver no rule at all, to every session, without a word (it only logs the error).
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
contract for about half of the sessions (arm B); arm A gets the contract as it is. Running now:
`roteiro-v1` (df-q9xl; `roteiro-v0` was stopped on 2026-11-17, before it had data). Arm B adds: a
`vol:2` bead is implemented by a subagent and a `vol:3` bead is split; subagents are launched by
role (`busca`, `implementador`, `revisor`, in `.claude/agents/`) following the `orquestrar` skill,
each on the model the `modelo_do_subagente` rule names for its role;
review follows the `revisar` skill; a test that keeps failing follows the `depurar` skill. The
skills and roles are installed for every session, but only a session whose rules block names them
uses them. Creating, changing or removing the experiment file is a `modo` bead, tied to a note in
claudemain's `pesquisa/experimentos/`.
