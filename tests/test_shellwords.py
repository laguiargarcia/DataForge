"""scripts/shellwords.py: how the Bash hooks (session guard, bead check) read a command line into
simple commands (df-pabj)."""

import importlib.util
import shlex
from pathlib import Path

import pytest
from hypothesis import given, strategies as st

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "shellwords.py"
_spec = importlib.util.spec_from_file_location("shellwords", SCRIPT)
shellwords = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(shellwords)


@pytest.mark.parametrize(("command", "expected"), [
    ("a && b || c ; d | e & f", [["a"], ["b"], ["c"], ["d"], ["e"], ["f"]]),
    ("git log > out.txt 2>&1", [["git", "log"]]),
    ("git commit -m 'a -> b' && git pull", [["git", "commit", "-m", "a -> b"], ["git", "pull"]]),
    ("git commit -m 'x\ny' 2> e", [["git", "commit", "-m", "x\ny"]]),
    ("(cd x; git pull)", [["cd", "x"], ["git", "pull"]]),
    ("a \\\n b\nc", [["a", "b"], ["c"]]),
    ("echo a#b ; echo $# ; c", [["echo", "a#b"], ["echo", "$#"], ["c"]]),
    ("a # b ; c\nd", [["a"], ["d"]]),
    ("echo a\\ #b ; c", [["echo", "a #b"], ["c"]]),
    ("a >| f ; b <> g ; c 2>>'x y' d", [["a"], ["b"], ["c", "d"]]),
    ("echo '# x' \"#y\" \\#z", [["echo", "# x", "#y", "#z"]]),
    # Here-documents: the body is data (df-2c0aq), whatever quotes or operators it holds.
    ("python3 - <<'EOF'\nprint(\"it's\")\nEOF\ngit add -A && python3 scripts/dev/pr_open.py 2>&1 | tail -1",
     [["python3", "-"], ["git", "add", "-A"], ["python3", "scripts/dev/pr_open.py"], ["tail", "-1"]]),
    ("cat <<-X | grep a\n\tit's `x` && y\n\tX\necho done", [["cat"], ["grep", "a"], ["echo", "done"]]),
    ("cat <<A <<\"B\"\na'\nA\nb\"\nB\nnext", [["cat"], ["next"]]),
    ("cat <<\\E\n$(rm x) ; y\nE\nz", [["cat"], ["z"]]),
    ("echo '<<E'\nE\nx", [["echo", "<<E"], ["E"], ["x"]]),  # quoted: no here-document
    ("cat <<<'a b' ; c", [["cat"], ["c"]]),  # a here-string has no body
])
def test_split_commands(command, expected):
    assert shellwords.split_commands(command) == expected


@pytest.mark.parametrize("command", ["git commit -m 'unbalanced", "cat <<E\nnever closed '\n"])
def test_an_unreadable_line_raises_value_error(command):
    with pytest.raises(ValueError):
        shellwords.split_commands(command)


@given(st.lists(st.text(st.sampled_from("<>&|;()$`'\"#\\ \tab-") | st.characters(exclude_characters="\n"))
                .filter(lambda line: line.lstrip("\t") != "EOF"), max_size=4),
       st.sampled_from(["<<EOF", "<<'EOF'", '<< "EOF"', "<<-EOF", "<<\\EOF"]))
def test_a_here_document_body_never_reaches_the_hooks(body, operator):
    tabs = "\t" if operator == "<<-EOF" else ""
    command = "\n".join([f"python3 - {operator}", *body, f"{tabs}EOF", "git pull && make x"])
    assert shellwords.split_commands(command) == [["python3", "-"], ["git", "pull"], ["make", "x"]]


# Excluded: a backslash-newline (read as a line continuation) and an argument made only of operator
# characters (shlex reads it as the operator; split_commands says why that is on the safe side).
@given(st.text(st.sampled_from("<>&|;()-'\" \t\nab") | st.characters())
       .filter(lambda a: "\\\n" not in a and not (a and set(a) <= set(shellwords.OPERATOR_CHARS))))
def test_any_quoted_argument_reaches_the_hooks_unchanged(arg):
    assert shellwords.split_commands(f"git commit -m {shlex.quote(arg)} ; git pull") == [
        ["git", "commit", "-m", arg], ["git", "pull"]]


@pytest.mark.parametrize(("words", "expected"), [
    (["FOO=1", "BAR=2", "git", "pull"], ["git", "pull"]),
    (["env", "-i", "A=b", "nohup", "git", "pull"], ["git", "pull"]),
    (["then", "!", "bd", "close"], ["bd", "close"]),
    (["git", "-c", "x=y", "pull"], ["git", "-c", "x=y", "pull"]),
    ([], []),
])
def test_strip_prefix(words, expected):
    assert shellwords.strip_prefix(words) == expected
