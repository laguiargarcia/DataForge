"""PreToolUse guard (df-2f3j): keep each session inside its own worktree.

Several Claude Code sessions share this repository. The guard looks at each Edit/Write and Bash
call and reports two kinds of trespass:

- a write to a file of the main checkout that git does not ignore (tracked, or new and not
  ignored), or to a file in a worktree that another live session works in;
- a Bash command that moves or changes a working tree (`git pull`, `checkout`, `switch`, `reset`,
  `merge`, `rebase`, `restore`, `clean`, `stash`, `commit`, `cherry-pick`, `revert`, `am`) or runs
  pytest, in the main checkout or in another live session's worktree; and `git worktree remove` of a
  worktree another live session works in.

Refused in any mode but `off` (df-h5wja): a `claude` that starts a session (`starts_session`: no
argument, a flag first other than help or version, or a prompt with a space; a single word first is
a subcommand) with its directory inside a worktree. That
session loads none of the project's hooks: `.claude/` lives only in the main checkout, and Claude
Code does not look for project settings in the folders above. Started from the main checkout, it
loads them and then works in the worktree like any session. Known limits: only `claude` as the
program word (after `cd`, `env`, `nohup` and the like): not behind `timeout`, `setsid`, `xargs` or
`bash -c`, nor inside a quoted `"$(claude -p ...)"`; a one-word prompt; a heredoc line that starts
with `claude` is read as a command (write such a file with the Write tool); and, like every
finding, `DF_GUARD_ALLOW=1` on the line passes it.

Refused in any mode but `off` too (df-iow7x): the EnterWorktree tool, which moves the session's project
folder to the worktree, so the project's hooks stop running from then on. `cd` into the worktree keeps
them. It has no command line, so `DF_GUARD_ALLOW=1` does not apply.

Not reported: `git pull --ff-only` in the main checkout, which keeps it equal to origin/main and
fires the post-merge hook that deploys to prod (df-n8ac.15); anything outside the repository (scratchpad, temp dirs, the memory directory, other
repos), gitignored files of the main checkout (CLAUDE.md, .claude/, .beads/, docs/superpowers/...), a separate
git checkout nested in it (a private workspace with its own rules), the repo's git dir, and the
session's own worktrees. A worktree nobody alive holds becomes the session's on first use, and so
does the path of a `git worktree add`.

DF_GUARD_MODE: `warn` (default) lets the call through and tells Claude why it looks wrong; `block`
denies it; `off` skips the guard. A command carrying `DF_GUARD_ALLOW=1` passes (the owner asked for
it). The guard fails open: any error, missing file or odd input means allow, silently. It never
calls bd, and calls git at most once (`check-ignore`, only for a path in the main checkout).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # scripts/: shellwords

import state
from shellwords import split_commands, strip_prefix

MODE_ENV = "DF_GUARD_MODE"
MODES = frozenset({"warn", "block", "off"})
ALLOW_RE = re.compile(r"(?:^|[\s;&|(])DF_GUARD_ALLOW=1(?:$|[\s;&|)])")
MUTATING_GIT = frozenset(
    {"pull", "checkout", "switch", "reset", "merge", "rebase", "restore", "clean", "stash", "commit",
     "cherry-pick", "revert", "am"}
)
FILE_TOOLS = frozenset({"Edit", "Write", "MultiEdit", "NotebookEdit"})
GIT_OPTS_WITH_VALUE = frozenset({"-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"})
WORKTREE_ADD_OPTS_WITH_VALUE = frozenset({"-b", "-B", "--reason", "--orphan"})
CHECK_IGNORE_TIMEOUT = 3
CLAUDE_INFO_FLAGS = frozenset({"-h", "--help", "-v", "--version"})  # print and exit (df-h5wja)


def git_check_ignore(main: Path, path: Path) -> bool | None:
    """True if git ignores `path` in the main checkout, False if not, None if git could not tell."""
    try:
        r = subprocess.run(["git", "-C", str(main), "check-ignore", "-q", "--", str(path)],
                           capture_output=True, timeout=CHECK_IGNORE_TIMEOUT, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return {0: True, 1: False}.get(r.returncode)


def is_pytest(words: list[str]) -> bool:
    base = os.path.basename(words[0])
    if base in {"pytest", "py.test"}:
        return True
    if base.startswith("python") and "-m" in words:
        i = words.index("-m")
        return i + 1 < len(words) and words[i + 1] == "pytest"
    return False


def parse_git(words: list[str], cwd: Path) -> tuple[Path, str, list[str]]:
    """(directory git acts on, subcommand, its arguments) of a `git ...` word list."""
    where, i = cwd, 1
    while i < len(words) and words[i].startswith("-"):
        opt = words[i]
        if opt == "-C" and i + 1 < len(words):
            where = resolve(words[i + 1], where)
            i += 2
        elif opt.startswith("--work-tree="):
            where = resolve(opt.split("=", 1)[1], where)
            i += 1
        else:
            i += 2 if opt in GIT_OPTS_WITH_VALUE else 1
    sub = words[i] if i < len(words) else ""
    return where, sub, words[i + 1 :]


def first_positional(args: list[str], with_value: frozenset[str]) -> str | None:
    i = 0
    while i < len(args):
        if args[i] == "--":
            return args[i + 1] if i + 1 < len(args) else None
        if args[i].startswith("-"):
            i += 2 if args[i] in with_value else 1
            continue
        return args[i]
    return None


def starts_session(args: list[str]) -> bool:
    """Whether `claude <args>` opens a session (df-h5wja): no argument, a flag first (`--bg`, `-p`,
    `-c`) other than help or version, or a prompt with a space. A single word first is taken for a
    subcommand (`agents`, `logs <id>`, `mcp list`), so the list does not have to follow the CLI's
    versions; a one-word prompt (`claude oi`) is the cost."""
    if not args:
        return True
    first = args[0]
    if first.startswith("-"):
        return first not in CLAUDE_INFO_FLAGS
    return any(c.isspace() for c in first)


def resolve(path: str, cwd: Path) -> Path:
    """Absolute, normalized and with symlinks resolved, as the worktree roots are."""
    p = Path(os.path.expanduser(path))
    return Path(os.path.normpath(p if p.is_absolute() else cwd / p)).resolve()


class Guard:
    """One hook call's view: the repository, the registry, and this session's entry."""

    def __init__(self, repo: state.Repo, event: dict,
                 is_ignored: Callable[[Path, Path], bool | None] = git_check_ignore):
        self.repo = repo
        self.session = str(event.get("session_id") or "")
        self.agent = event.get("agent_id") or None
        self.cwd = Path(event.get("cwd") or repo.main)
        self.is_ignored = is_ignored
        self.refusals: list[str] = []  # denied in any mode but off (df-h5wja, df-iow7x)
        self.entries = state.load_entries(repo)
        self.entry = self.entries.get(self.session)
        self.dirty = False

    def _mine(self) -> dict:
        if self.entry is None:  # a session that started before the hooks were on
            self.entry = state.new_entry(self.session, self.repo.bead_prefix(), state.find_claude_pid())
            self.entries[self.session] = self.entry
            self.dirty = True
        return self.entry

    def save(self) -> None:
        if self.dirty and self.session:
            state.write_json(state.entry_path(self.repo, self.session), self.entry)

    def _rel(self, path: Path) -> str:
        try:
            return path.relative_to(self.repo.main).as_posix()
        except ValueError:
            return path.as_posix()

    def worktree(self, wt: Path, what: str, *, claim: bool = True) -> str | None:
        """Foreign if another live session (or a running sibling subagent) holds it; else mine."""
        found = state.holders(wt, self.session, self.agent, self.entries)
        if found:
            h = found[0]
            who = f"subagent {h['agent']} of this session" if h["agent"] else f"live session {h['actor']}"
            bead = f" (session bead {h['bead']})" if h.get("bead") else ""
            return (f"{what} is in worktree {self._rel(wt)}, which {who}{bead} is working in. Leave it "
                    "to that session and coordinate through the issue bead.")
        if claim and state.claim_worktree(self._mine(), wt, self.agent):
            self.dirty = True
        return None

    def check_path(self, raw: str) -> str | None:
        path = resolve(raw, self.cwd)
        wt = self.repo.worktree_of(path)
        if wt is not None:
            return self.worktree(wt, self._rel(path))
        if not state.is_within(path, self.repo.main) or state.is_within(path, self.repo.common):
            return None
        if self.repo.nested_repo_of(path) is not None:
            return None
        if self.is_ignored(self.repo.main, path) is not False:
            return None
        return (f"{self._rel(path)} is a file of the main checkout, which every session shares (only "
                "gitignored files there are local). Make the change in your own worktree: "
                "git worktree add .worktrees/<issue> -b <branch> origin/main.")

    def check_dir(self, where: Path, action: str) -> str | None:
        wt = self.repo.worktree_of(where)
        if wt is not None:
            return self.worktree(wt, f"`{action}`")
        if not state.is_within(where, self.repo.main) or self.repo.nested_repo_of(where):
            return None
        return (f"`{action}` would run in the main checkout, which every session shares. Run it in "
                "your own worktree. If the owner asked for it here, prefix the command with "
                "DF_GUARD_ALLOW=1.")

    def check_git(self, words: list[str], cwd: Path) -> str | None:
        where, sub, args = parse_git(words, cwd)
        if sub == "worktree" and args:
            target = first_positional(args[1:], WORKTREE_ADD_OPTS_WITH_VALUE)
            if target is None:
                return None
            path = resolve(target, where)
            if args[0] == "add":
                if state.claim_worktree(self._mine(), path, self.agent):
                    self.dirty = True
                return None
            if args[0] in {"remove", "move"} and self.repo.worktree_of(path) == path:
                return self.worktree(path, f"`git worktree {args[0]}`", claim=False)
            return None
        if sub in MUTATING_GIT and not self.follows_origin(where, sub, args):
            return self.check_dir(where, f"git {sub}")
        return None

    def follows_origin(self, where: Path, sub: str, args: list[str]) -> bool:
        """`git pull --ff-only` outside any worktree: the main checkout catching up with origin/main,
        which fires the post-merge hook that deploys to prod (df-n8ac.15)."""
        return sub == "pull" and "--ff-only" in args and self.repo.worktree_of(where) is None

    def check_bash(self, command: str) -> list[str]:
        if ALLOW_RE.search(command):
            return []
        try:
            commands = split_commands(command)
        except ValueError:
            return []  # unbalanced quotes, a heredoc...: cannot tell, so allow
        cwd, found = self.cwd, []
        for raw in commands:
            words = strip_prefix(raw)
            try:
                cwd = self._one_command(words, cwd, found)
            except (ValueError, OSError):
                continue  # a path no filesystem can hold (NUL byte...): nothing to guard there
        return [f for f in found if f]

    def _one_command(self, words: list[str], cwd: Path, found: list) -> Path:
        """Check one simple command; returns the directory the next one runs in."""
        if not words:
            return cwd
        if words[0] in {"cd", "pushd"}:
            return resolve(words[1] if len(words) > 1 else "~", cwd)
        if os.path.basename(words[0]) == "git":
            found.append(self.check_git(words, cwd))
        elif is_pytest(words):
            found.append(self.check_dir(cwd, "pytest"))
        elif os.path.basename(words[0]) == "claude" and starts_session(words[1:]):
            self.check_session_start(cwd)
        return cwd

    def check_session_start(self, cwd: Path) -> None:
        """A session started in a worktree runs without the project's hooks (df-h5wja)."""
        wt = self.repo.worktree_of(cwd)
        if wt is None:
            return
        self.refusals.append(
            f"`claude` would start a session in worktree {self._rel(wt)}, and a session started in a "
            "worktree loads none of the project's hooks (.claude/ lives only in the main checkout; "
            f"df-h5wja). Start it from the main checkout: `cd {self.repo.main} && claude ...`. For it "
            f"to work in {self._rel(wt)}, say in the prompt that this worktree's owner asked for it.")

    def check_enter_worktree(self) -> None:
        """EnterWorktree makes the worktree the project folder and drops the project's hooks (df-iow7x)."""
        self.refusals.append(
            "EnterWorktree would leave this session with none of the project's hooks (.claude/ lives only "
            "in the main checkout; df-iow7x). Work in the worktree without it: `cd` into it with Bash and "
            "edit by its absolute paths; this works in a background session too. No worktree yet: "
            "`scripts/dev/new-worktree.sh <issue> <branch>` creates one.")

    def evaluate(self, event: dict) -> list[str]:
        tool = event.get("tool_name")
        args = event.get("tool_input") or {}
        if tool in FILE_TOOLS:
            raw = args.get("file_path") or args.get("notebook_path")
            found = [self.check_path(raw)] if raw else []
        elif tool == "Bash":
            found = self.check_bash(str(args.get("command") or ""))
        elif tool == "EnterWorktree":
            self.check_enter_worktree()
            found = []
        else:
            found = []
        return [f for f in found if f]


def render(findings: list[str], mode: str, refusals: list[str] | None = None) -> dict:
    text = "Session guard (df-2f3j): " + " ".join([*(refusals or []), *findings])
    if refusals:
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                       "permissionDecisionReason": text}}
    if mode == "block":
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                       "permissionDecisionReason": text + " Blocked: DF_GUARD_MODE=block."}}
    return {"systemMessage": text,
            "hookSpecificOutput": {"hookEventName": "PreToolUse",
                                   "additionalContext": text + " (Warn mode: the call went ahead.)"}}


def run(event: dict, project: Path, mode: str,
        is_ignored: Callable[[Path, Path], bool | None] = git_check_ignore) -> dict | None:
    """The hook's JSON answer for one event, or None to stay silent."""
    if mode == "off" or event.get("hook_event_name", "PreToolUse") != "PreToolUse":
        return None
    guard = Guard(state.Repo(project), event, is_ignored)
    findings = guard.evaluate(event)
    guard.save()
    return render(findings, mode, guard.refusals) if findings or guard.refusals else None


def main() -> None:
    """Never fails: on any error the hook prints nothing and exits 0, so the call goes ahead."""
    try:
        event = json.loads(sys.stdin.read() or "{}")
        mode = os.environ.get(MODE_ENV, "warn").strip().lower()
        project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or ".")
        out = run(event, project, mode if mode in MODES else "warn")
        if out:
            sys.stdout.write(json.dumps(out) + "\n")
    except Exception:  # noqa: BLE001 -- fail open: a guard bug must never stall a session
        return


if __name__ == "__main__":
    main()
