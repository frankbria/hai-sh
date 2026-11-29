#!/usr/bin/env python3
"""Check (and for TestPyPI, set) the version that the Publish workflow builds.

hai-sh keeps its version in two places, which must agree:
  pyproject.toml   [project] version = "X"
  hai_sh/__init__.py   __version__ = "X"

Usage (run from the repository root, as .github/workflows/publish.yml does):

  python scripts/release_version.py --target testpypi --version 0.1.5rc1
      Writes 0.1.5rc1 into both files in this checkout only, so a test
      release never needs a version bump on main. The version must be valid
      PEP 440 and higher than the one in pyproject.toml.

  python scripts/release_version.py --target pypi [--version 0.1.5]
      Changes nothing. Checks that both files agree, that --version (if
      given) matches them, that it isn't a dev release, and that CHANGELOG.md
      has a "## vX" section for it. A real release starts with a version
      bump PR, never with this script.

Prints the version on success; exits 1 with a reason otherwise.
"""

import argparse
import re
import sys
from pathlib import Path

from packaging.version import InvalidVersion, Version

PYPROJECT_RE = re.compile(r'^version = "([^"\n]+)"$', re.MULTILINE)
INIT_RE = re.compile(r'^__version__ = "([^"\n]+)"$', re.MULTILINE)
# A Markdown code fence: three or more backticks or tildes (indented up to
# three spaces), closed by a line of at least as many of the same character,
# or running to the end of the file when left open (as CommonMark renders it).
FENCE_RE = re.compile(
    r"^ {0,3}(?P<fence>(?P<ch>[`~])(?P=ch){2,})[^\n]*\n.*?(?:^ {0,3}(?P=fence)(?P=ch)*[ \t]*$|\Z)",
    re.MULTILINE | re.DOTALL,
)
# An HTML comment, or one left open to the end of the file.
COMMENT_RE = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)
# An inline code span on one line: `x`, ``x``, and so on.
SPAN_RE = re.compile(r"(?P<tick>`+)(?!`)[^\n]*?(?<!`)(?P=tick)(?!`)")
# All in one pass, so whichever starts first wins, as when Markdown renders:
# backticks inside a comment open no fence, and <!-- inside a fence or a code
# span opens no comment.
HIDDEN_RE = re.compile(
    f"{SPAN_RE.pattern}|{COMMENT_RE.pattern}|{FENCE_RE.pattern}", re.MULTILINE | re.DOTALL
)


class ReleaseError(Exception):
    """The version can't be released as asked."""


def _single(pattern, text, where):
    found = pattern.findall(text)
    if len(found) != 1:
        raise ReleaseError(f"expected exactly one version line in {where}, found {len(found)}")
    return found[0]


def _parse(value, what):
    try:
        return Version(value)
    except InvalidVersion:
        raise ReleaseError(f"{what} {value!r} is not a valid PEP 440 version") from None


def _refuse_local(version):
    if version.local is not None:
        raise ReleaseError(f"{version} has a local part (+{version.local}), which PyPI and TestPyPI refuse")


def current_version(root):
    """The version both files agree on, or ReleaseError."""
    pyproject = _single(PYPROJECT_RE, (root / "pyproject.toml").read_text(), "pyproject.toml")
    init = _single(INIT_RE, (root / "hai_sh" / "__init__.py").read_text(), "hai_sh/__init__.py")
    if pyproject != init:
        raise ReleaseError(
            f"pyproject.toml says {pyproject} but hai_sh/__init__.py says {init}"
        )
    return pyproject


def set_version(root, new):
    """Write `new` into both files (this checkout only)."""
    for rel, pattern, line in (
        ("pyproject.toml", PYPROJECT_RE, 'version = "{}"'),
        ("hai_sh/__init__.py", INIT_RE, '__version__ = "{}"'),
    ):
        path = root / rel
        text = path.read_text()
        path.write_text(pattern.sub(line.format(new), text, count=1))


def prepare(root, target, requested):
    """Return the version to build for `target`, writing it for TestPyPI."""
    current = current_version(root)
    if target == "testpypi":
        if not requested:
            raise ReleaseError("a TestPyPI release needs --version, for example 0.1.5rc1")
        new = _parse(requested, "--version")
        _refuse_local(new)
        if new <= _parse(current, "pyproject.toml version"):
            raise ReleaseError(
                f"--version {new} must be higher than pyproject.toml's {current}"
            )
        set_version(root, str(new))
        if current_version(root) != str(new):
            raise ReleaseError("the version files didn't take the new version")
        return str(new)

    if target == "pypi":
        version = _parse(current, "pyproject.toml version")
        _refuse_local(version)
        if str(version) != current:
            raise ReleaseError(
                f"pyproject.toml's {current} isn't in normal form; write it as {version} "
                "so it matches the built file names"
            )
        if requested and _parse(requested, "--version") != version:
            raise ReleaseError(
                f"--version {requested} doesn't match pyproject.toml's {current}; "
                "bump the version in a PR first"
            )
        if version.is_devrelease:
            raise ReleaseError(f"{current} is a dev release, which doesn't go to PyPI")
        # Headings inside code fences or HTML comments don't render as sections.
        # Blank them out rather than delete them, so text around a hidden
        # part stays where it was ("<!-- x -->## v1" doesn't become a heading).
        changelog = HIDDEN_RE.sub(
            lambda m: re.sub(r"[^\n]", " ", m.group(0)), (root / "CHANGELOG.md").read_text()
        )
        if not re.search(rf"^## v{re.escape(current)}(?=[ \t]|$)", changelog, re.MULTILINE):
            raise ReleaseError(f'CHANGELOG.md has no "## v{current}" section')
        return current

    raise ReleaseError(f"unknown target {target!r}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--target", required=True, choices=["testpypi", "pypi"])
    parser.add_argument("--version", default="")
    parser.add_argument("--root", type=Path, default=Path("."))
    args = parser.parse_args(argv)
    try:
        print(prepare(args.root, args.target, args.version.strip()))
    except ReleaseError as e:
        print(f"release_version: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
