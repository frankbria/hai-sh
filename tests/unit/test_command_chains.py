"""
Tests for pipes and && in validate_command (#93).

Policy (Frank, 2026-11-29): `|` and `&&` are allowed when every command in
the chain passes the allow-list on its own. `||`, `;`, redirects and write
commands stay blocked.
"""

import pytest

from hai_sh.prompt import split_command_chain, validate_command


# --- newly allowed forms -----------------------------------------------------

ALLOWED = [
    "ls | grep x",
    "ps aux | grep python",
    "ps aux --sort=-%mem | head -n 6",
    "awk '{print $1}' access.log | sort -u | wc -l",
    "cat data.csv | tr '[:lower:]' '[:upper:]'",
    "git status && git log -1",
    "git status && git diff | head -20",
    "ls -la && pwd",
    # a quoted | is a regex, not a pipe
    "grep -E 'WARN|ERROR' app.log",
    'grep "a|b" notes.txt | wc -l',
    # a quoted & is just text
    'echo "fish & chips"',
    # a comment is not run, so operators in it don't split
    "echo hello # note | wc -c",
    "echo hello\t# note | wc -c",
    # awk/sed with an inline program
    "awk '{print $1}' data.txt",
    # data operands and inline programs after a pipe are fine
    "cat app.log | sed -n '1p' -",
    "cat app.log | awk '{print $1}' -",
    "cat f | awk -F, '{print $2}'",
    "cat f | awk -Ff '{print $2}'",
    "cat f | sed -e 's/a/b/' -e 's/c/d/'",
    "cat f | sed -n -E 's/x/y/p'",
]


@pytest.mark.unit
@pytest.mark.parametrize("command", ALLOWED)
def test_chain_allowed(command):
    ok, why = validate_command(command)
    assert ok, why
    assert why is None


# --- dangerous variants of the newly allowed forms ----------------------------

BLOCKED = [
    # a segment that fails the allow-list blocks the whole chain
    ("ls | xargs rm", "xargs"),
    ("ls | sh", "'sh'"),
    ("ls | bash", "'bash'"),
    ("git status && mkdir x", "mkdir"),
    ("mkdir x && ls", "mkdir"),
    ("git status && git checkout main", "checkout"),
    ("git status && git push origin main", "push"),
    ("ls && rm -rf build", "rm"),
    ("cat f | tee out.txt", "tee"),
    ("ls | python3 -c 'print(1)'", "-c"),
    # interpreters must not read a program from a pipe
    ("echo 'import os' | python3", "pipe"),
    ("printf 'x' | python", "pipe"),
    ("cat script.js | node", "pipe"),
    ("echo x | uv run python", "pipe"),
    ("echo x | poetry run python", "pipe"),
    ("echo x | pip install -r /dev/stdin", None),
    # still-blocked operators
    ("ls || rm -rf x", "OR"),
    ("ls ; mkdir x", "semicolon"),
    ("ls | grep x; mkdir y", "semicolon"),
    ("ls | grep x > out.txt", "redirection"),
    ("ls && echo x >> notes.txt", "redirection"),
    ("cat < f | wc -l", "redirection"),
    ("ls | grep $(whoami)", "substitution"),
    ("ls | grep `whoami`", "substitution"),
    # background operator and |& are chaining too
    ("ls & mkdir x", "background"),
    ("ls & ls", "background"),
    ("ls |& grep x", "|&"),
    # a newline runs a second command
    ("ls\nmkdir x", "newline"),
    ("ls | grep x\nmkdir y", "newline"),
    # malformed chains
    ("ls |", "empty"),
    ("| ls", "empty"),
    ("&& ls", "empty"),
    ("ls && ", "empty"),
    ("ls | | wc", "empty"),
    ("ls &&& ls", None),
    ("grep 'unterminated | ls", "quote"),
    # injection inside a later segment
    ("ls | grep x && bash -c 'id'", "bash"),
    ("ls && eval ls", "evaluation"),
    ("cat f | grep x /etc/hosts", "/etc/"),
    # ANSI-C / locale quoting has its own escape rules; reject it outright
    ("echo $'\\'' && touch proof # '", "$'"),
    ("echo $'a|b'", "$'"),
    ('echo $"x" | wc', "$\""),
    # awk/sed must not read their program from a pipe
    ("printf 'BEGIN{}' | awk -f -", "program"),
    ("printf 'BEGIN{}' | awk -f-", "program"),
    ("printf 'BEGIN{}' | awk --file=-", "program"),
    ("printf 'BEGIN{}' | awk --file -", "program"),
    ("printf 's/x/y/' | sed -f -", "program"),
    ("printf 'x' | sed --file=-", "program"),
    ("printf 'BEGIN{}' | awk -f '-'", "program"),
    ('printf \'BEGIN{}\' | awk -f "-"', "program"),
    ("printf 'BEGIN{}' | awk '--file=-'", "program"),
    ("printf 'x' | sed -f \\-", "program"),
    # a program file can't be checked, piped or not (#128)
    ("awk -f prog.awk data.txt", "file"),
    ("sed -f script.sed data.txt", "file"),
    # no program file at all after a pipe: it might be stdin at run time
    ("cat f | awk -f prog.awk", "program"),
    ("cat f | awk -vx=1 -f prog.awk", "program"),
    ("cat f | awk --fi=prog.awk", "program"),
    ("cat f | awk -E prog.awk", "program"),
    ("cat f | awk -i lib.awk '{print}'", "program"),
    ("cat f | sed -nf script.sed", "program"),
    ("cat f | sed --file script.sed", "program"),
    # a comment ends at a newline; what follows is a command
    ("echo ok # comment\ntouch proof && echo done", "newline"),
    # only space and tab end a word in Bash; \r before # is part of the word
    ("echo hello\r# note && touch proof", "touch"),
    ("echo hello\f# note && touch proof", "touch"),
    # ${...} can hide a # from the comment check; it is rejected outright
    ("echo ${unset:- #} && touch proof", "${"),
    ('echo "${HOME}" | wc', "${"),
]


@pytest.mark.unit
@pytest.mark.parametrize("command,reason", BLOCKED)
def test_chain_blocked(command, reason):
    ok, why = validate_command(command)
    assert not ok, f"{command!r} should be blocked"
    assert why
    if reason:
        assert reason.lower() in why.lower(), why


@pytest.mark.unit
def test_single_command_messages_unchanged():
    """Errors for single commands read as before."""
    assert validate_command("mkdir x")[1].startswith("Command 'mkdir' is not in the allow-list")
    assert "Git subcommand 'checkout'" in validate_command("git checkout main")[1]
    assert "redirection" in validate_command("echo hi > f")[1]


@pytest.mark.unit
def test_segment_error_names_the_segment():
    ok, why = validate_command("git status && mkdir x")
    assert not ok
    assert "mkdir x" in why


# --- split_command_chain ------------------------------------------------------


@pytest.mark.unit
def test_split_single():
    assert split_command_chain("ls -la") == [("ls -la", None)]


@pytest.mark.unit
def test_split_pipe_and_and():
    assert split_command_chain("ps aux | grep py && git status") == [
        ("ps aux", None),
        ("grep py", "|"),
        ("git status", "&&"),
    ]


@pytest.mark.unit
def test_split_ignores_quoted_operators():
    assert split_command_chain("grep -E 'a|b' f && echo \"x && y\"") == [
        ("grep -E 'a|b' f", None),
        ('echo "x && y"', "&&"),
    ]


@pytest.mark.unit
def test_split_backslash_escaped_pipe_is_text():
    assert split_command_chain(r"grep a\|b f") == [(r"grep a\|b f", None)]


@pytest.mark.unit
@pytest.mark.parametrize(
    "command", ["ls & ls", "ls |& wc", "ls\nls", "echo 'x", 'echo "x', "ls || ls", "ls |"]
)
def test_split_rejects(command):
    with pytest.raises(ValueError):
        split_command_chain(command)


@pytest.mark.unit
def test_split_stops_at_comment():
    assert split_command_chain("echo hello # note | wc -c") == [("echo hello", None)]
    assert split_command_chain("ls | wc -l # count | x") == [("ls", None), ("wc -l", "|")]


@pytest.mark.unit
def test_split_hash_inside_word_is_text():
    assert split_command_chain("echo a#b | wc") == [("echo a#b", None), ("wc", "|")]
    assert split_command_chain("echo '# x' | wc") == [("echo '# x'", None), ("wc", "|")]


@pytest.mark.unit
def test_split_empty_after_comment():
    with pytest.raises(ValueError):
        split_command_chain("ls | # wc")
