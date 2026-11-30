"""
Decide whether a suggested command may run without asking (#126).

The model's confidence alone isn't enough: a small model can drop the quotes
around "my notes.txt", score itself 95% and run ``wc -l my notes.txt``. So a
command runs without asking only when, on top of the confidence threshold
(``should_auto_execute``), every command in it:

1. passes ``validate_command`` (the allow-list),
2. is a pure reader: a short list of commands that can't write files or run
   other programs, and read-only git subcommands, and
3. names only files that exist.

Anything else falls back to the normal confirmation prompt.
"""

import glob
import os
import shlex
from typing import Optional

from hai_sh.prompt import split_command_chain, validate_command

# Commands that only read. Allow-listed tools that can write or run code
# (sed -i, awk system(), find -delete, sort -o, pip, python, ...) are left
# out: they still run, but only after the user says yes.
PURE_READERS = frozenset({
    "ls", "cat", "head", "tail", "wc", "grep", "stat", "file",
    "pwd", "whoami", "date", "df", "du", "ps", "echo", "printf", "git",
})

# Commands whose operands are not files.
NO_FILE_OPERANDS = frozenset({"pwd", "whoami", "date", "ps", "echo", "printf"})

# Short options that take a value (as the rest of the word or the next word),
# so the value isn't mistaken for a file name.
_VALUE_LETTERS = {
    "head": "nc",
    "tail": "ncs",
    "grep": "efmABCdD",
    "ls": "IwT",
    "du": "dBt",
    "df": "Bt",
    "stat": "c",
    "file": "mFPe",
    "date": "dfrI",
}

# grep options that supply the pattern, so the first operand is a file.
_GREP_PATTERN_OPTIONS = ("-e", "-f", "--regexp", "--file")

# Options that make a reader write or change something.
_WRITING_OPTIONS = {
    "date": ("-s", "--set"),  # sets the clock
    "file": ("-C", "--compile"),  # writes a .mgc file
}

# git subcommands that only read. fetch (writes refs) and config (can write
# config) are allow-listed but always ask.
READ_ONLY_GIT = frozenset({"status", "diff", "log", "show", "rev-parse", "branch", "remote"})
_GIT_BRANCH_LISTING = frozenset({
    "-a", "-r", "-v", "-vv", "-l", "--all", "--remotes", "--list",
    "--verbose", "--show-current", "--no-color", "--color",
})
_GIT_REMOTE_LISTING = frozenset({"-v", "--verbose"})
# diff/log/show options that write a file or run a configured program.
_GIT_WRITING_OPTIONS = ("--output", "--ext-diff")

_GLOB_CHARS = frozenset("*?[")


def auto_run_check(command: str, cwd: Optional[str] = None) -> tuple[bool, Optional[str]]:
    """
    Check whether ``command`` may run without asking.

    Confidence isn't checked here; see ``should_auto_execute``.

    Args:
        command: The suggested command
        cwd: Directory the command will run in (default: the current one)

    Returns:
        tuple: (may_run, reason). reason says why hai asks first, or is None.

    Example:
        >>> auto_run_check("wc -l my notes.txt")  # neither file exists
        (False, "'my' doesn't exist")
    """
    if not command or not command.strip():
        return False, "the command is empty"

    ok, why = validate_command(command)
    if not ok:
        return False, why

    try:
        chain = split_command_chain(command)
    except ValueError as e:  # validate_command already checked; belt and braces
        return False, str(e)

    cwd = cwd or os.getcwd()
    for segment, _op in chain:
        ok, why = _check_segment(segment, cwd)
        if not ok:
            return False, why
    return True, None


def _check_segment(segment: str, cwd: str) -> tuple[bool, Optional[str]]:
    try:
        words = shlex.split(segment)
    except ValueError:
        return False, f"'{segment}' could not be parsed"
    if not words:
        return False, "the command is empty"

    base, args = words[0], words[1:]
    if base not in PURE_READERS:
        return False, f"'{base}' can change files or run programs, so hai asks first"

    if base == "git":
        return _check_git(args, cwd)

    for option in _WRITING_OPTIONS.get(base, ()):
        if any(a == option or a.startswith(option + "=") for a in args):
            return False, f"'{base} {option}' changes something, so hai asks first"
        if not option.startswith("--") and _in_short_cluster(base, args, option[1]):
            return False, f"'{base} {option}' changes something, so hai asks first"

    if base in NO_FILE_OPERANDS:
        return True, None

    operands = _operands(base, args)
    if base == "grep" and not any(
        a.startswith(_GREP_PATTERN_OPTIONS) for a in args
    ):
        operands = operands[1:]  # the first operand is the pattern
    return _check_exist(operands, cwd)


def _check_git(args: list[str], cwd: str) -> tuple[bool, Optional[str]]:
    if not args or args[0] not in READ_ONLY_GIT:
        sub = args[0] if args else ""
        return False, f"'git {sub}' can change the repository, so hai asks first"
    sub, rest = args[0], args[1:]

    if sub == "branch" and not set(rest) <= _GIT_BRANCH_LISTING:
        return False, "'git branch' with arguments can create or delete branches, so hai asks first"
    if sub == "remote" and not set(rest) <= _GIT_REMOTE_LISTING:
        return False, "'git remote' with arguments can change remotes, so hai asks first"
    for a in rest:
        if a.startswith(_GIT_WRITING_OPTIONS):
            return False, f"'git {sub} {a.split('=')[0]}' writes a file or runs a program, so hai asks first"

    # Only paths after -- are known to be files (others may be refs).
    if "--" in rest:
        return _check_exist(rest[rest.index("--") + 1:], cwd)
    return True, None


def _in_short_cluster(base: str, args: list[str], letter: str) -> bool:
    """True if ``-letter`` appears in a short-option cluster like ``-us``."""
    values = _VALUE_LETTERS.get(base, "")
    for a in args:
        if a == "--":
            break
        if not a.startswith("-") or a.startswith("--") or a == "-":
            continue
        for ch in a[1:]:
            if ch == letter:
                return True
            if ch in values:
                break
    return False


def _operands(base: str, args: list[str]) -> list[str]:
    """The non-option words, skipping the values of options that take one."""
    values = _VALUE_LETTERS.get(base, "")
    operands = []
    skip_next = False
    only_operands = False
    for a in args:
        if skip_next:
            skip_next = False
            continue
        if only_operands or a == "-" or not a.startswith("-"):
            operands.append(a)
            continue
        if a == "--":
            only_operands = True
            continue
        if a.startswith("--"):
            continue  # --opt or --opt=value
        for i, ch in enumerate(a[1:], start=1):
            if ch in values:
                skip_next = i == len(a) - 1  # value is the next word
                break
    return operands


def _check_exist(paths: list[str], cwd: str) -> tuple[bool, Optional[str]]:
    for p in paths:
        if p == "-":
            continue  # stdin
        if "$" in p or "`" in p:
            return False, f"'{p}' depends on a variable, so hai can't check it exists"
        path = os.path.expanduser(p)
        full = os.path.join(cwd, path)
        if _GLOB_CHARS & set(path):
            if not glob.glob(full):
                return False, f"nothing matches '{p}'"
        elif not os.path.lexists(full):
            return False, f"'{p}' doesn't exist"
    return True, None
