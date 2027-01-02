"""
Argument rules for allow-listed tools that can run commands or write files
through their own arguments (#128), or set up commands that run later (#137).

``validate_command`` checks the first word of each command against the
allow-list. awk, sed, find, sort and uniq pass it, but each has forms that
run other programs or write files: awk's ``system()``, sed's ``e`` and ``w``,
``find -delete``, ``sort -o``, ``uniq in out``. ``git config`` can name a
program that a later git call runs. ``check_tool_arguments`` rejects those forms, so such a command shows a reason and asks first
(#134). The rules lean strict: a harmless script they can't read costs one
prompt, never a block.
"""

import re
from typing import Callable, Optional

# Characters that Bash expands outside quotes. For these tools an expansion
# could turn into an option (a file named "-delete", {-o,out}) or an extra
# file operand (uniq *.txt), so it must be quoted.
_EXPANSION_CHARS = "*?[{$"


def unquoted_expansion(segment: str) -> Optional[str]:
    """Return the first character Bash would expand in ``segment``, if any.

    ``$`` counts inside double quotes too ("$X" can still start with ``-``),
    and so does a backslash-newline outside single quotes: Bash removes it
    (``"-de\\<newline>lete"`` is ``-delete``) where shlex keeps it.
    """
    quote = None
    i, n = 0, len(segment)
    while i < n:
        ch = segment[i]
        if quote == "'":
            if ch == "'":
                quote = None
        elif quote == '"':
            if ch == "\\":
                if segment[i + 1:i + 2] == "\n":
                    return "\\\n"  # Bash drops it, shlex keeps it
                i += 2
                continue
            if ch == '"':
                quote = None
            elif ch == "$":
                return ch
        else:
            if ch == "\\":
                if segment[i + 1:i + 2] == "\n":
                    return "\\\n"
                i += 2
                continue
            if ch in ("'", '"'):
                quote = ch
            elif ch in _EXPANSION_CHARS:
                return ch
        i += 1
    return None


def _long(word: str) -> tuple[str, Optional[str]]:
    """Split ``--name=value`` into (name, value); value is None without '='."""
    name, eq, value = word[2:].partition("=")
    return name, (value if eq else None)


def _resolve(name: str, options) -> Optional[str]:
    """The long option ``name`` stands for (getopt accepts unique prefixes)."""
    if name in options:
        return name
    matches = [opt for opt in options if name and opt.startswith(name)]
    return matches[0] if len(matches) == 1 else None


def _take_value(args: list[str], i: int, attached: str) -> tuple[Optional[str], int]:
    """An option's value: the rest of its word, or else the next word."""
    if attached:
        return attached, i
    if i + 1 < len(args):
        return args[i + 1], i + 1
    return None, i


# ---------------------------------------------------------------- awk

_AWK_LONG = (
    "field-separator", "assign", "source", "file",
    "traditional", "posix", "re-interval", "sandbox", "characters-as-bytes",
)
_AWK_LONG_VALUE = ("field-separator", "assign", "source")
_AWK_SHORT_FLAGS = "bcPrS"
_AWK_FILE_MSG = "awk may not load its program from a file (-f): hai can't check what it does"

# These run on the raw program text. Telling strings from regex literals
# and division needs awk's full lexer (a '"' inside /.../ isn't a string),
# so nothing is blanked out first: a keyword inside a string or regex also
# asks, but nothing can hide from the check.
_AWK_RULES = (
    (re.compile(r"\bsystem\b"), "awk's system() runs a shell command"),
    (re.compile(r"\bgetline\b"), "awk's getline can run a command or read other files"),
    (re.compile(r"@"), "awk's @ (indirect calls, @load, @include) can run other code"),
)
_AWK_PRINT = re.compile(r"\bprintf?\b")


def _awk_program_problem(program: str) -> Optional[str]:
    code = program.replace("\\\n", "")  # awk line continuations
    for pattern, why in _AWK_RULES:
        if pattern.search(code):
            return why
    # A statement can run on past a newline (after ',', '&&', ...), and ';'
    # or '}' may sit in a string, so any '>' or '|' after a print counts.
    first_print = _AWK_PRINT.search(code)
    if first_print and re.search(r"[|>]", code[first_print.end():]):
        return "awk's print or printf followed by > or | may write a file or run a command"
    return None


def _check_awk(args: list[str]) -> Optional[str]:
    programs: list[str] = []
    from_option = False
    i = 0
    while i < len(args):
        word = args[i]
        if word == "--":
            i += 1
            break
        if not word.startswith("-") or word == "-":
            break
        if word.startswith("--"):
            name, value = _long(word)
            opt = _resolve(name, _AWK_LONG)
            if opt == "file":
                return _AWK_FILE_MSG
            if opt is None:
                return f"awk option '{word}' isn't allowed: it may load or write files"
            if opt in _AWK_LONG_VALUE:
                if value is None:
                    value, i = _take_value(args, i, "")
                if value is None:
                    return f"awk option '{word}' needs a value"
                if opt == "source":
                    programs.append(value)
                    from_option = True
            i += 1
            continue
        for j, letter in enumerate(word[1:], 1):
            if letter == "f":
                return _AWK_FILE_MSG
            if letter in "Fve":
                value, i = _take_value(args, i, word[j + 1:])
                if value is None:
                    return f"awk option '-{letter}' needs a value"
                if letter == "e":
                    programs.append(value)
                    from_option = True
                break
            if letter not in _AWK_SHORT_FLAGS:
                return f"awk option '-{letter}' isn't allowed: it may load or write files"
        i += 1
    if not from_option and i < len(args):
        programs.append(args[i])
    for program in programs:
        why = _awk_program_problem(program)
        if why:
            return why
    return None


# ---------------------------------------------------------------- sed

_SED_LONG = (
    "expression", "file", "in-place", "line-length", "null-data",
    "zero-terminated", "quiet", "silent", "regexp-extended", "separate",
    "sandbox", "unbuffered", "posix", "debug", "follow-symlinks", "binary",
)
_SED_SHORT_FLAGS = "nErsuzb"
_SED_IN_PLACE = "sed -i edits files in place"
_SED_FILE = "sed may not load its script from a file (-f): hai can't check what it does"


def _check_sed(args: list[str]) -> Optional[str]:
    # GNU sed takes options anywhere before "--" -- unless POSIXLY_CORRECT
    # is set, when they stop at the first operand. So when an operand comes
    # before any -e, it may be the script and is checked as one too.
    scripts: list[str] = []
    operands: list[str] = []
    expression_first = False
    i = 0
    while i < len(args):
        word = args[i]
        if word == "--":
            operands.extend(args[i + 1:])
            break
        if word.startswith("--"):
            name, value = _long(word)
            opt = _resolve(name, _SED_LONG)
            if opt is None:
                return f"sed option '{word}' isn't recognised"
            if opt == "in-place":
                return _SED_IN_PLACE
            if opt == "file":
                return _SED_FILE
            if opt in ("expression", "line-length"):
                if value is None:
                    value, i = _take_value(args, i, "")
                if value is None:
                    return f"sed option '{word}' needs a value"
                if opt == "expression":
                    scripts.append(value)
                    expression_first = expression_first or not operands
        elif word.startswith("-") and word != "-":
            for j, letter in enumerate(word[1:], 1):
                if letter == "i":
                    return _SED_IN_PLACE
                if letter == "f":
                    return _SED_FILE
                if letter == "l":
                    # GNU sed's -l takes the rest of the word or the next word
                    # whatever it is; BSD sed's -l takes none ("-li" is -l -i
                    # there). Only a number reads the same way in both.
                    attached = word[j + 1:]
                    if attached.isdigit():
                        break
                    if not attached and i + 1 < len(args) and args[i + 1].isdigit():
                        i += 1
                        break
                    return "sed -l without a number reads differently in GNU and BSD sed"
                if letter == "e":
                    value, i = _take_value(args, i, word[j + 1:])
                    if value is None:
                        return "sed option '-e' needs a value"
                    scripts.append(value)
                    expression_first = expression_first or not operands
                    break
                if letter not in _SED_SHORT_FLAGS:
                    return f"sed option '-{letter}' isn't recognised"
        else:
            operands.append(word)
        i += 1
    if operands and not expression_first:
        scripts.append(operands[0])
    for script in scripts:
        why = _sed_script_problem(script)
        if why:
            return why
    return None


class _SedParseError(Exception):
    pass


_SED_E = "sed's 'e' command or s///e flag runs a shell command"
_SED_W = "sed's 'w' command or s///w flag writes a file"
_SED_NO_ARGS = set("=dDgGhHnNpPxzF{}")


def _sed_script_problem(script: str) -> Optional[str]:
    """Walk a sed script command by command; reject e, w and anything unclear."""
    try:
        return _SedScript(script).problem()
    except _SedParseError as e:
        return f"sed script could not be parsed ({e}), so hai can't check it"


class _SedScript:
    """A small reader for GNU sed scripts, enough to find e and w."""

    def __init__(self, text: str):
        self.s = text
        self.i = 0

    def peek(self) -> str:
        return self.s[self.i] if self.i < len(self.s) else ""

    def skip(self, chars: str) -> None:
        while self.i < len(self.s) and self.s[self.i] in chars:
            self.i += 1

    def to_end_of_line(self, escapes: bool = False) -> None:
        while self.i < len(self.s):
            ch = self.s[self.i]
            if escapes and ch == "\\":
                self.i += 2
                continue
            if ch == "\n":
                return
            self.i += 1

    def label(self) -> None:
        """A label (``:a``, ``b a``) ends at whitespace or ``;`` in GNU sed."""
        self.skip(" \t")
        while self.i < len(self.s) and self.s[self.i] not in " \t\n;":
            self.i += 1

    def digits(self) -> bool:
        start = self.i
        self.skip("0123456789")
        return self.i > start

    def delimited(self, delim: str, brackets: bool) -> None:
        """Move past text ending at an unescaped ``delim``.

        GNU sed doesn't end a regex at a delimiter inside [...], so neither
        does this; a backslash inside brackets is rejected, not modelled.
        """
        s = self.s
        while self.i < len(s):
            ch = s[self.i]
            if ch == "\\":
                self.i += 2
                continue
            if ch == "\n" and brackets:
                raise _SedParseError("newline in a regex")
            if ch == delim:
                self.i += 1
                return
            if ch == "[" and brackets:
                self.bracket()
                continue
            self.i += 1
        raise _SedParseError(f"unterminated '{delim}'")

    def bracket(self) -> None:
        s = self.s
        self.i += 1
        if self.peek() == "^":
            self.i += 1
        if self.peek() == "]":
            self.i += 1
        while self.i < len(s):
            ch = s[self.i]
            if ch == "\\" or ch == "\n":
                raise _SedParseError("backslash or newline inside [...]")
            if ch == "[" and s[self.i + 1:self.i + 2] in (":", ".", "="):
                end = s.find(s[self.i + 1] + "]", self.i + 2)
                if end < 0:
                    raise _SedParseError("unterminated [: class")
                self.i = end + 2
                continue
            if ch == "]":
                self.i += 1
                return
            self.i += 1
        raise _SedParseError("unterminated [")

    def one_address(self) -> bool:
        ch = self.peek()
        if ch.isdigit():
            self.digits()
            if self.peek() == "~":
                self.i += 1
                self.digits()
            return True
        if ch == "$":
            self.i += 1
            return True
        if ch == "/" or ch == "\\":
            if ch == "\\":
                self.i += 1
                delim = self.peek()
                if not delim or delim in "\n\\":
                    raise _SedParseError("bad address delimiter")
            else:
                delim = "/"
            self.i += 1
            self.delimited(delim, brackets=True)
            self.skip("IM")
            return True
        return False

    def address(self) -> None:
        if not self.one_address():
            return
        self.skip(" \t")
        if self.peek() == ",":
            self.i += 1
            self.skip(" \t")
            if self.peek() in ("+", "~") and self.peek():
                self.i += 1
                if not self.digits():
                    raise _SedParseError("bad address step")
            elif not self.one_address():
                raise _SedParseError("missing second address")

    def substitute(self) -> Optional[str]:
        delim = self.peek()
        if not delim or delim in "\n\\":
            raise _SedParseError("bad s delimiter")
        self.i += 1
        self.delimited(delim, brackets=True)
        self.delimited(delim, brackets=False)
        while True:
            self.skip(" \t")
            ch = self.peek()
            if ch == "e":
                return _SED_E
            if ch in ("w", "W"):
                return _SED_W
            if ch and (ch in "gpiImM" or ch.isdigit()):
                self.i += 1
                continue
            return None

    def problem(self) -> Optional[str]:
        while True:
            self.skip(" \t\n;")
            if self.i >= len(self.s):
                return None
            if self.peek() == "#":
                self.to_end_of_line()
                continue
            self.address()
            self.skip(" \t")
            while self.peek() == "!":
                self.i += 1
                self.skip(" \t")
            cmd = self.peek()
            if not cmd:
                raise _SedParseError("address without a command")
            self.i += 1
            if cmd == "e":
                return _SED_E
            if cmd in ("w", "W"):
                return _SED_W
            if cmd in _SED_NO_ARGS:
                continue
            if cmd in "qQlL":
                self.skip(" \t")
                self.digits()
            elif cmd in "aic":
                self.to_end_of_line(escapes=True)
            elif cmd in "rR":
                self.to_end_of_line()
            elif cmd in "btT:v":
                self.label()
            elif cmd == "s":
                why = self.substitute()
                if why:
                    return why
            elif cmd == "y":
                delim = self.peek()
                if not delim or delim in "\n\\":
                    raise _SedParseError("bad y delimiter")
                self.i += 1
                self.delimited(delim, brackets=False)
                self.delimited(delim, brackets=False)
            else:
                return f"sed command '{cmd}' isn't recognised, so hai can't check it"


# ---------------------------------------------------------------- find

_FIND_FORBIDDEN = frozenset({
    "-exec", "-execdir", "-ok", "-okdir", "-delete",
    "-fprint", "-fprint0", "-fprintf", "-fls",
})


def _check_find(args: list[str]) -> Optional[str]:
    for word in args:
        if word in _FIND_FORBIDDEN:
            return f"find {word} runs a command, deletes or writes files"
    return None


# ---------------------------------------------------------------- sort

# GNU sort's long options; those in _SORT_LONG_VALUE take the next word as
# their value when written without '='.
_SORT_LONG = (
    "ignore-leading-blanks", "dictionary-order", "ignore-case",
    "general-numeric-sort", "ignore-nonprinting", "month-sort",
    "human-numeric-sort", "numeric-sort", "random-sort", "random-source",
    "reverse", "sort", "version-sort", "batch-size", "check",
    "compress-program", "debug", "files0-from", "key", "merge", "output",
    "stable", "buffer-size", "field-separator", "temporary-directory",
    "unique", "zero-terminated", "parallel",
)
_SORT_LONG_VALUE = (
    "random-source", "sort", "batch-size", "compress-program", "files0-from",
    "key", "output", "buffer-size", "field-separator", "temporary-directory",
    "parallel",
)


def _check_sort(args: list[str]) -> Optional[str]:
    i = 0
    while i < len(args):
        word = args[i]
        if word == "--":
            break
        if word.startswith("--"):
            name, value = _long(word)
            opt = _resolve(name, _SORT_LONG)
            if opt is None:
                return f"sort option '{word}' isn't recognised"
            if opt == "output":
                return "sort --output writes a file"
            if opt == "compress-program":
                return "sort --compress-program runs a program"
            if opt in _SORT_LONG_VALUE and value is None:
                i += 1  # the value is the next word, even "--"
        elif word.startswith("-") and word != "-":
            for j, letter in enumerate(word[1:], 1):
                if letter == "o":
                    return "sort -o writes a file"
                if letter in "ktST":
                    if not word[j + 1:]:
                        i += 1  # the value is the next word
                    break
        i += 1
    return None


# ---------------------------------------------------------------- uniq

_UNIQ_LONG = (
    "count", "repeated", "all-repeated", "skip-fields", "group",
    "ignore-case", "skip-chars", "unique", "zero-terminated", "check-chars",
)
_UNIQ_LONG_VALUE = ("skip-fields", "skip-chars", "check-chars")


def _check_uniq(args: list[str]) -> Optional[str]:
    operands: list[str] = []
    i = 0
    while i < len(args):
        word = args[i]
        if word == "--":
            operands.extend(args[i + 1:])
            break
        if word.startswith("--"):
            name, value = _long(word)
            matches = [o for o in _UNIQ_LONG if name and o.startswith(name)]
            if value is None and matches and all(o in _UNIQ_LONG_VALUE for o in matches):
                i += 1  # the value is the next word
        elif word.startswith("-") and word != "-":
            for j, letter in enumerate(word[1:], 1):
                if letter in "fsw":
                    if not word[j + 1:]:
                        i += 1
                    break
        else:
            # With POSIXLY_CORRECT, uniq stops reading options at the first
            # file name ("uniq in -c" writes a file named -c), so everything
            # after it counts.
            operands.extend(args[i:])
            break
        i += 1
    if len(operands) >= 2:
        return "uniq with a second file name writes its output to that file"
    return None


# --------------------------------------------------------- git config

# A setting can name a program that a later git call runs (core.fsmonitor,
# core.pager, alias.*), so only the forms that read the config pass (#137).
_GIT_CONFIG_READ_ACTIONS = frozenset({
    "--get", "--get-all", "--get-regexp", "--get-urlmatch",
    "--get-color", "--get-colorbool", "--list", "-l",
})
_GIT_CONFIG_FLAGS = frozenset({
    "--global", "--system", "--local", "--worktree",
    "--null", "--name-only", "--show-origin", "--show-scope",
    "--includes", "--no-includes", "--fixed-value",
    "--bool", "--int", "--bool-or-int", "--bool-or-str", "--path", "--expiry-date",
})
_GIT_CONFIG_VALUE = frozenset({"--file", "--blob", "--type", "--default"})
# git 2.46 added subcommands. These two read; the others (set, unset, edit,
# rename-section, remove-section) don't. Older gits take the word as a key and
# fail, because a key needs a dot.
_GIT_CONFIG_READ_SUBCOMMANDS = frozenset({"list", "get"})
_GIT_CONFIG_GET_FLAGS = frozenset({"--all", "--regexp", "--show-names"})
_GIT_CONFIG_GET_VALUE = frozenset({"--value", "--url"})


def _check_git_config(args: list[str]) -> Optional[str]:
    # git only reads a subcommand from the first word.
    subcommand = args[0] if args and args[0] in _GIT_CONFIG_READ_SUBCOMMANDS else None
    reads = subcommand is not None
    flags, value_options = _GIT_CONFIG_FLAGS, _GIT_CONFIG_VALUE
    if subcommand == "get":
        flags, value_options = flags | _GIT_CONFIG_GET_FLAGS, value_options | _GIT_CONFIG_GET_VALUE

    i = 1 if subcommand else 0
    while i < len(args):
        word = args[i]
        if word == "--":
            i += 1
            break
        if not word.startswith("-") or word == "-":
            break  # git reads no options after the first name
        if word.startswith("--"):
            name, eq, _ = word.partition("=")
            if name in value_options:
                # The value is the next word whatever it is, even "--get".
                i += 0 if eq else 1
            elif word in _GIT_CONFIG_READ_ACTIONS:
                reads = True
            elif word not in flags:
                return f"git config {name} isn't one of the options that only read the config"
        else:
            for j, letter in enumerate(word[1:], 1):
                if letter in "ft":  # --file, --type
                    i += 0 if word[j + 1:] else 1
                    break
                if letter == "l":
                    reads = True
                elif letter != "z":
                    return f"git config -{letter} isn't one of the options that only read the config"
        i += 1

    operands = args[i:]
    if reads:
        return None
    if not operands:
        return "git config needs a name, --get or --list to read a setting"
    if "." not in operands[0]:
        return f"git config {operands[0]} can change the config; only reading it is allowed"
    if len(operands) > 1:
        return (
            f"git config with a name and a value sets {operands[0]}, and git can run "
            f"programs named in its config"
        )
    return None


_CHECKERS: dict[str, Callable[[list[str]], Optional[str]]] = {
    "awk": _check_awk,
    "sed": _check_sed,
    "find": _check_find,
    "sort": _check_sort,
    "uniq": _check_uniq,
    "git config": _check_git_config,
}

CHECKED_TOOLS = frozenset(_CHECKERS)


def check_tool_arguments(base_cmd: str, words: list[str]) -> Optional[str]:
    """Why ``words`` (a parsed command, tool name first) may run or write, or None.

    For ``git config``, ``base_cmd`` is ``"git config"`` and ``words`` starts
    at ``config``.

    Example:
        >>> check_tool_arguments("sort", ["sort", "-o", "out", "in"])
        'sort -o writes a file'
        >>> check_tool_arguments("sort", ["sort", "-n", "in"]) is None
        True
    """
    checker = _CHECKERS.get(base_cmd)
    if checker is None:
        return None
    return checker(words[1:])
