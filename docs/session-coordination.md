---
topic: Session coordination (several Claude Code sessions in one repo)
read_when: Starting work while other sessions run; asking "whose worktree is this?"; a "Session guard" warning; the session hooks or the session beads (type session) misbehave
related_issues: [df-0dql, df-2f3j, df-oahj, df-abrb]
transversal: true
---

# Session coordination

Several Claude Code sessions (today ~7, launched by hand; later by an orchestrating session) work
in this repo at once. They learn about each other from facts that already exist (git, bd, a small
registry of live processes), not from messages. Code: `scripts/sessions/` (tests:
`tests/test_sessions_guard.py`, `tests/test_sessions_lifecycle.py`). Status: **active** (df-0dql): the hooks
are wired in `.claude/settings.json` and `CLAUDE.md` ("Other sessions") tells every session.

## The pieces

| Piece | Where | What it does |
| --- | --- | --- |
| Registry | `<git common dir>/df-sessions/<session_id>.json` | One file per live session: Claude PID + start time, host, actor, session bead, transcript, the worktrees it works in. A cache for the hot path, not history. Dead sessions' files are dropped. |
| Guard | `guard.py`, PreToolUse | Warns (or blocks) when a session writes outside its own worktree(s). Below. |
| Lifecycle | `lifecycle.py`, SessionStart / SessionEnd / SubagentStart / SubagentStop / CwdChanged | Identity, session bead, reaper, short start context. |
| Board | `board.py` | Who works where, derived on demand. |

Unit of coordination: the **worktree** (`.worktrees/<issue>`). An orchestrator's subagents fire no
SessionStart, but each works in a worktree; their tool calls carry `agent_id`, so a subagent's claim
is kept apart from its siblings' while it runs (SubagentStart/SubagentStop mark it running/done).

## Board

```bash
python3 scripts/sessions/board.py                  # text, one block per worktree
python3 scripts/sessions/board.py --json           # same, as JSON
python3 scripts/sessions/board.py --owner PATH     # only: whose worktree holds PATH
#   --no-bd (skip issue + past owners; bd reads take ~6 s on /mnt/c), --no-pr (skip gh), --base REF
```

Per worktree: branch, files changed vs `origin/main` (committed, uncommitted), last commit, the
issue its name carries + that issue's status/assignee, open PR, and **owner**:
`live` (session actor, pid, session bead, messaging socket), else `past` (last session bead that
worked there, when and why it ended), else `unknown`. The main checkout is `shared`.
A worktree whose HEAD has **no common history with origin/main**, or carries `Merge pull request`
commits origin/main lacks, gets `WARNING ... do not push this branch as is` (a branch cut before a
history rewrite).

## Identity

SessionStart appends to `CLAUDE_ENV_FILE` (every later Bash command of the session sources it):
`BEADS_ACTOR=claude-<first 8 of session_id>`, `DF_SESSION_BEAD=<prefix>-sess-<8>`,
`DF_SESSION_ID`, `CLAUDE_SESSION_ID` (bd records it on close). So every `bd` write of the session is
attributed to it, `--claim` sets assignee = that actor, and the claim is the lock between sessions.
On the machine with `~/.config/dataforge/prod.env` it also appends `GETFINANCE_DATA`, the leak
guard's real data (df-77r53). A subagent's Bash sources the parent's file: the beads subagents created
carry the parent's actor as `created_by` (df-r9lus, df-2ultk, checked 2026-12-14).

## Session bead (index, written only by the hooks)

Type `session`, status `live` (custom, category wip: out of `bd ready`), id `<prefix>-sess-<8>`,
label `session`. Metadata at start: session_id, actor, host, pid, pid_start, cwd, started_at,
source, transcript_path, session_title (only when the session has a custom title),
messaging_socket (`$CLAUDE_CODE_MESSAGING_SOCKET`, the per-process socket cross-session messages use;
the token is never stored), worktrees. At the end: ended_at, end_reason (SessionEnd `reason`, or
`abandoned`), `end` = {worktrees: [{path, branch, commits since start, pr}], beads_created,
beads_closed (closed while assigned to the actor: bd keeps no "closed by"), claims_released}. No prose.
Work knowledge and handoffs go on the **issue** bead.

- Resume (same session_id) reopens the same bead. `/clear` or fork: new session_id, new bead.
- A fork (SessionStart `source: fork`, what moving a session to the background makes) finds the session
  whose transcript has a `continued-in` record naming it, takes the worktrees that one held or started in,
  and marks its entry `continued_in` (the fork's gets `continued_from`): the board and the guard no longer
  count the old process, which Claude Code may leave running (df-5ra8k). A turn after the record (the old
  session resumed) undoes it. Every start shows, once, the PR watcher's reports left in
  `df-sessions/pr-reports/` for its conversation; one left for 7 days is dropped.
- A session that waits for the merge of another session's PR runs, in the background,
  `python3 scripts/dev/pr_watch.py <n> --avisar` (`docs/testing.md`; df-wm2ys).
- SessionEnd releases the claims still held (back to `open`, unassigned, note in Portuguese), so the
  next session can `--claim` them.
- Reaper (each SessionStart, in the background, under a lock): a `live` session bead of this host
  whose Claude process is gone (PID + start time) is closed as `abandoned`, its claims released.
  Sessions of another host are never presumed dead.
- All bd calls run detached (bd writes cost 1-4 s on /mnt/c; SessionEnd hooks get 1.5 s). The hooks
  leave marker files in `df-sessions/starting/` and `ending/`; `lifecycle.py bg-start|bg-end` takes
  every pending marker (claimed by rename; one held by a dead job goes back to the queue), so a
  crashed job is redone by the next one. Nothing from the hook input reaches a command line.
  Errors land in `<git common dir>/df-sessions/hooks.log` (bd's own `auto-export: git add failed`
  warnings land there too; harmless, `.beads/` is gitignored).

Query the history: `bd list -t session --all`, `bd show <prefix>-sess-<8> --json`.

## Guard (PreToolUse on Edit|Write|MultiEdit|NotebookEdit|Bash|EnterWorktree)

Reports:
- Edit/Write of a main-checkout file git does not ignore (tracked, or new and unignored);
- Edit/Write in a worktree another live session (or a running sibling subagent) works in;
- Bash `git pull|checkout|switch|reset|merge|rebase|restore|clean|stash|commit|cherry-pick|revert|am`
  or pytest with its directory (hook `cwd`, `cd`, `git -C`) in the main checkout or in another live
  session's worktree; `git worktree remove|move` of such a worktree.

Refuses, in every mode but `off` (df-h5wja): a Bash `claude` that starts a session (no argument,
a flag first other than `--help`/`--version`, or a prompt with a space; a single word first is a
subcommand, such as `agents`, `logs <id>`, `stop <id>` or `mcp list`) with its directory (hook `cwd`, `cd`) inside a worktree. Measured in df-ej50u: such a
session loads none of the project's hooks, because `.claude/` lives only in the main checkout and
Claude Code does not look for project settings in the folders above (`CLAUDE.md` it does find). The
refusal says to start it from the main checkout (`cd ~/src/DataForge && claude --bg ...`) and, for
it to work in the parent's worktree, to say in the prompt that the worktree's owner asked. Known
limits: only `claude` as the program word (not behind `timeout`, `setsid`, `xargs` or `bash -c`,
nor in a quoted `"$(claude -p ...)"`); a one-word prompt passes; a heredoc line that starts with
`claude` is read as a command and refused (write that file with the Write tool); `DF_GUARD_ALLOW=1`
passes it like any finding.

Refuses, in the same modes (df-iow7x): the EnterWorktree tool, with any input
(`DF_GUARD_ALLOW=1` does not apply: it has no command line). It makes the worktree the
session's project folder, and from then on no project hook runs, for the reason above. Claude Code tells
a `claude --bg` session to call it before editing; measured on 2026-12-25 in a real one, with the call
refused: after `cd` into the worktree, Edit and Write there worked with no permission prompt, and the
bead check still refused a `bd create` without `c4:`.

Not reported (exceptions, and why):

| Exception | Why |
| --- | --- |
| Paths outside the repo: scratchpad, `/tmp`, `~/.claude` memory, other repos | not shared through this checkout |
| Gitignored files of the main checkout: the history of `docs/` (`superpowers/`, `phases/`...), `CLAUDE.md`, `.claude/`, `.beads/`, data... | private, live only in the main checkout; this is where they are edited |
| A separate git checkout nested in it | its own repo and rules |
| The git dir (`.git/...`) | git's own bookkeeping |
| `git fetch`, `git worktree add`, `git push`, reads (`status`, `log`, `diff`) | the documented way to start work; nothing moves |
| The session's own worktrees; a worktree no live session holds (taken on first write, or by `git worktree add`, or `cd` into it) | that is where work belongs |
| `git pull --ff-only` in the main checkout | the checkout follows origin/main; the post-merge hook deploys (`scripts/sessions/guard.py::Guard.follows_origin`; df-n8ac.15) |
| A command with `DF_GUARD_ALLOW=1` | the owner asked for it explicitly |

Modes (for the reports; the refusals above deny in both `warn` and `block`): `DF_GUARD_MODE=warn` (default: the call goes ahead; Claude gets the reason as
`additionalContext`, the user a `systemMessage`), `block` (deny), `off`. Set it in the shell before
`claude`, or under `env` in `.claude/settings.json`. Fails open: any error, timeout or odd input
allows silently (exit 0). Never calls bd; calls git once (`check-ignore`) only for a main-checkout path.

Mid-session worktree changes are recorded by the guard itself (first write, `git worktree add`) and
by CwdChanged (`cd` in the main conversation): both only write the registry file, and only when the
mapping changes. The guard is the reliable trigger (it sees every write, subagents included);
CwdChanged only adds presence before the first write.

Not covered: Bash commands that write files by redirection or `cp`/`sed -i` in the main checkout
(only the git/pytest list above is parsed).

## Cost (measured on /mnt/c, 2026-11-13)

| Hook | Cost |
| --- | --- |
| PreToolUse guard, no-op command | ~70 ms |
| PreToolUse guard, Bash in main checkout / Edit with `check-ignore` | ~100-125 ms |
| SessionStart, synchronous | ~0.3 s alone; plus ~0.75 s `git status` per other live worktree, in parallel; first run ever +1-6 s (bd prefix lookup, then cached) |
| SessionStart background (bead create + reap) | ~6 s, detached |
| SessionEnd, synchronous | ~0.1 s |
| SessionEnd background (record + close) | ~5 s, detached |

## Setup (done; to rebuild it)

- The bd database knows the session type and status:
  `bd config set types.custom session` and `bd config set status.custom "live:wip"` (if
  `types.custom` holds other types, keep them, comma-separated). Without them the hooks do no harm:
  creating a session bead fails and nothing is written.
- `.claude/settings.json` calls `scripts/sessions/hook.sh` with `start` (SessionStart), `end`
  (SessionEnd), `guard` (PreToolUse on `Edit|Write|MultiEdit|NotebookEdit|Bash|EnterWorktree`), `agent-start` and
  `agent-stop` (SubagentStart/Stop), `cwd` (CwdChanged).

Sessions must start in the main checkout: `.claude/` is gitignored, so a session started inside a
worktree loads no project hooks.

## Not verified

See the follow-up beads `discovered-from:df-0dql`: whether the hook process sees
`CLAUDE_CODE_MESSAGING_SOCKET` (the PID comes from `$CLAUDE_PID`, documented for hooks);
that the detached closer survives the terminal closing; whether child sessions
(`CLAUDE_CODE_CHILD_SESSION`) fire SessionStart.
