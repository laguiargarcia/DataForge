"""Reading a Bash command line into simple commands, for the PreToolUse hooks that look at Bash
calls: the session guard (scripts/sessions/guard.py) and the bead check (scripts/beads/check.py).

Each hook runs as a loose script (`python3 -S <script>`) and puts this folder on sys.path to
import it. Standard library only.
"""

from __future__ import annotations

import re
import shlex

OPERATOR_CHARS = ";&|()<>\n"
ASSIGNMENT = re.compile(r"^[A-Za-z_]\w*=")
PREFIX_WORDS = frozenset({"env", "command", "exec", "nohup", "time", "nice", "sudo", "do", "then",
                          "else", "{", "!"})


REDIRECT = "\0redirect"  # a NUL never reaches a word of a real command line
# A here-document operator and its delimiter: `<<EOF`, `<<-EOF`, `<< 'EOF'`, `<<"EOF"`, `<<\EOF`.
HEREDOC = re.compile(r"<<(-?)[ \t]*(?:'([^'\n]*)'|\"([^\"\n]*)\"|\\?([^\s;&|()<>'\"]+))")


def _after_bodies(command: str, start: int, pending: list[tuple[bool, str]]) -> int | None:
    """Where the line goes on after the here-document bodies that start at `start`, one per pending
    (strip leading tabs, delimiter); None when a delimiter line never comes."""
    pos = start
    for strip_tabs, delimiter in pending:
        while True:
            if pos > len(command):
                return None
            end = command.find("\n", pos)
            end = len(command) if end < 0 else end
            line, pos = command[pos:end], end + 1
            if (line.lstrip("\t") if strip_tabs else line) == delimiter:
                break
    return min(pos, len(command))


def _heredoc_at(command: str, i: int) -> re.Match | None:
    """The here-document operator at `i` (not a here-string `<<<`), or None."""
    if not command.startswith("<<", i) or command.startswith("<<<", i) or (i and command[i - 1] == "<"):
        return None
    return HEREDOC.match(command, i)


def drop_heredocs(command: str) -> str:
    """The line without the bodies of its here-documents (`<<EOF` up to the line `EOF`; with `<<-`,
    that line may start with tabs): bash reads them as data, not as commands, and shlex would read
    them as shell, so an apostrophe in a body made the whole line unreadable (df-2c0aq). The `<<EOF`
    stays, read as a redirection. A `<<` inside quotes starts nothing, and a line whose delimiter
    line never comes is returned as it is."""
    out, pending, single, double, i = [], [], False, False, 0
    while i < len(command):
        c = command[i]
        if single:
            single = c != "'"
        elif c == "\\":
            out.append(command[i:i + 2])
            i += 2
            continue
        elif c in "'\"":
            single, double = (c == "'" and not double), (double != (c == '"'))
        elif not double and (m := _heredoc_at(command, i)):
            pending.append((m.group(1) == "-", next(g for g in m.groups()[1:] if g is not None)))
            out.append(m.group(0))
            i = m.end()
            continue
        elif c == "\n" and pending:
            after = _after_bodies(command, i + 1, pending)
            if after is None:
                return command
            out.append("\n")
            i, pending = after, []
            continue
        out.append(c)
        i += 1
    return "".join(out)


def drop_comments(command: str) -> str:
    """The line without its comments: a `#` outside quotes at the start of a word, up to the end of
    its line. An escaped character (`\\ `, `\\#`) belongs to the word, so `a\\ #b` is one word."""
    out, single, double, boundary, i = [], False, False, True, 0
    while i < len(command):
        c = command[i]
        if single:
            single = c != "'"
        elif c == "\\":
            out.append(command[i:i + 2])
            i += 2
            boundary = False
            continue
        elif c == "'" and not double:
            single = True
        elif c == '"':
            double = not double
        elif c == "#" and not double and boundary:
            end = command.find("\n", i)
            if end < 0:
                break
            i = end
            continue
        boundary = not single and not double and c in " \t" + OPERATOR_CHARS
        out.append(c)
        i += 1
    return "".join(out)


def _is_operator(tok: str) -> bool:
    return bool(tok) and set(tok) <= set(OPERATOR_CHARS)


def line_tokens(command: str, redirects: bool = False) -> list[str]:
    """The tokens of a shell line, words and operators, without its comments and without its
    redirections and their targets (`2>/dev/null`, `>| f`, `<> f`, `>&2`). Raises ValueError on a
    line shlex cannot read. split_commands reads its words from here, and the bead check counts the
    line on these tokens, so the two views of a line cannot disagree. Here-document bodies are data
    and are dropped first (drop_heredocs). With `redirects`, each
    redirection leaves a REDIRECT token where it was. A carriage return is part of a word, as in
    bash.

    Only a token made of operator characters is an operator: a quoted `"a -> b"` stays a word.
    shlex cannot tell a quoted argument made only of operators (`';'`) from the operator itself;
    such an argument splits the command, which only makes a hook look at more commands. As in bash,
    only a `#` that starts a word starts a comment: `a#b` and `$#` are words."""
    text = drop_comments(drop_heredocs(command).replace("\\\n", " "))
    lex = shlex.shlex(text, posix=True, punctuation_chars=OPERATOR_CHARS)
    lex.commenters = ""  # noqa: unused-attribute -- shlex reads it; comments are dropped above
    lex.whitespace = " \t"
    lex.whitespace_split = True
    out, skip = [], False
    for tok in lex:
        if skip:
            skip = False
        elif _is_operator(tok) and ("<" in tok or ">" in tok):
            if out and out[-1].isdigit():
                out.pop()  # the fd of `2>&1`, split off by shlex
            if redirects:
                out.append(REDIRECT)
            skip = True
        else:
            out.append(tok)
    return out


def split_commands(command: str) -> list[list[str]]:
    """Simple commands of a shell line, as word lists (line_tokens split at its operators and
    newlines). Raises ValueError on a line shlex cannot read."""
    out, cur = [], []
    for tok in line_tokens(command):
        if _is_operator(tok):
            out.append(cur)
            cur = []
        else:
            cur.append(tok)
    out.append(cur)
    return [c for c in out if c]


def strip_prefix(words: list[str]) -> list[str]:
    """Drop leading VAR=value assignments, wrappers like `env` (and its options) and shell keywords
    like `then`, so the first word left is the program."""
    i = 0
    while i < len(words) and (ASSIGNMENT.match(words[i]) or words[i] in PREFIX_WORDS
                              or (i and words[i - 1] == "env" and words[i].startswith("-"))):
        i += 1
    return words[i:]
