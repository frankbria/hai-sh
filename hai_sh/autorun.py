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

# Per command: short options that take a value (as the rest of the word or
# the next word), split into values that are files (checked like operands)
# and other values (skipped).
_VALUE_LETTERS = {
    "head": "nc",
    "tail": "ncs",
    "grep": "emABCdD",
    "ls": "IwT",
    "du": "dBt",
    "df": "Bt",
    "stat": "c",
    "file": "FPe",
    "date": "dI",
}
_FILE_LETTERS = {
    "grep": "f",
    "du": "X",
    "file": "fm",
    "date": "fr",
}
# Long options whose value is a file (--opt=FILE or --opt FILE), and long
# options that take another value as the next word.
_FILE_LONG = {
    "grep": ("--file",),
    "wc": ("--files0-from",),
    "du": ("--files0-from", "--exclude-from"),
    "file": ("--files-from", "--magic-file"),
    "date": ("--file", "--reference"),
}
_VALUE_LONG = {
    "head": ("--lines", "--bytes"),
    "tail": ("--lines", "--bytes", "--sleep-interval", "--pid", "--max-unchanged-stats"),
    "grep": ("--regexp", "--max-count", "--after-context", "--before-context", "--context"),
}

# grep options that supply the pattern, so the first operand is a file.
_GREP_PATTERN_LETTERS = "ef"
_GREP_PATTERN_LONG = ("--regexp", "--file")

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
        return _check_git(args, cwd, _unquoted_words(segment))

    if base in _WRITING_OPTIONS:
        for a in args:
            if "$" in a or "`" in a:
                # It could expand to one of the writing options below.
                return False, f"'{a}' depends on a variable, so hai can't check what '{base}' will do"
    for option in _WRITING_OPTIONS.get(base, ()):
        if any(_names_option(a, option) for a in args):
            return False, f"'{base} {option}' changes something, so hai asks first"
        if not option.startswith("--") and _in_short_cluster(base, args, option[1]):
            return False, f"'{base} {option}' changes something, so hai asks first"

    operands, option_files, pattern_given = _parse_args(base, args)
    if base in NO_FILE_OPERANDS:
        operands = []
    elif base == "grep" and not pattern_given:
        operands = operands[1:]  # the first operand is the pattern
    return _check_exist(option_files + operands, cwd, _unquoted_words(segment))


def _names_option(arg: str, option: str) -> bool:
    """True if ``arg`` is ``option``, or for a long option any abbreviation
    of it GNU getopt accepts (``--se=x`` for ``--set``)."""
    name = arg.partition("=")[0] if arg.startswith("--") else arg
    if not option.startswith("--"):
        return name == option
    return len(name) > 2 and option.startswith(name)


def _check_git(args: list[str], cwd: str, unquoted: set[str]) -> tuple[bool, Optional[str]]:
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
        return _check_exist(rest[rest.index("--") + 1:], cwd, unquoted)
    return True, None


def _in_short_cluster(base: str, args: list[str], letter: str) -> bool:
    """True if ``-letter`` appears in a short-option cluster like ``-us``."""
    values = _VALUE_LETTERS.get(base, "") + _FILE_LETTERS.get(base, "")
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


def _parse_args(base: str, args: list[str]) -> tuple[list[str], list[str], bool]:
    """
    Split ``args`` into operands and files named through options.

    Returns:
        (operands, files given as option values, whether grep's pattern was
        given through an option)
    """
    values = _VALUE_LETTERS.get(base, "")
    file_letters = _FILE_LETTERS.get(base, "")
    file_long = _FILE_LONG.get(base, ())
    value_long = _VALUE_LONG.get(base, ())
    operands: list[str] = []
    option_files: list[str] = []
    pattern_given = False
    pending: Optional[str] = None  # "file" or "value": what the next word is
    only_operands = False

    for a in args:
        if pending:
            if pending == "file":
                option_files.append(a)
            pending = None
            continue
        if only_operands or a == "-" or not a.startswith("-"):
            operands.append(a)
            continue
        if a == "--":
            only_operands = True
            continue
        if a.startswith("--"):
            name, eq, value = a.partition("=")
            if base == "grep" and name in _GREP_PATTERN_LONG:
                pattern_given = True
            if name in file_long:
                if eq:
                    option_files.append(value)
                else:
                    pending = "file"
            elif name in value_long and not eq:
                pending = "value"
            continue
        for i, ch in enumerate(a[1:], start=1):
            if base == "grep" and ch in _GREP_PATTERN_LETTERS:
                pattern_given = True
            if ch in file_letters or ch in values:
                rest = a[i + 1:]
                kind = "file" if ch in file_letters else "value"
                if rest:
                    if kind == "file":
                        option_files.append(rest)
                else:
                    pending = kind
                break
    return operands, option_files, pattern_given


def _unquoted_words(segment: str) -> set[str]:
    """Words of ``segment`` written with no quotes or backslashes."""
    return {w for w in segment.split() if not any(c in w for c in "'\"\\")}


def _check_exist(
    paths: list[str], cwd: str, unquoted: set[str]
) -> tuple[bool, Optional[str]]:
    """Every path must exist (following symlinks); unquoted globs must match."""
    for p in paths:
        if p == "-":
            continue  # stdin
        if "$" in p or "`" in p:
            return False, f"'{p}' depends on a variable, so hai can't check it exists"
        # Bash expands ~ only when it isn't quoted.
        path = os.path.expanduser(p) if p in unquoted else p
        full = os.path.join(cwd, path)
        if _GLOB_CHARS & set(path) and p in unquoted:
            if not glob.glob(full):
                return False, f"nothing matches '{p}'"
        elif not os.path.exists(full):
            return False, f"'{p}' doesn't exist"
    return True, None
