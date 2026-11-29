"""
Context cache between hai runs.

Collecting git context takes a few git processes (~10 ms each on macOS), and
a user often asks several things in a row in the same directory. The cache
keeps such a result in ~/.hai/cache/ for a short time (context.cache_ttl_seconds,
default 30) and drops it as soon as its fingerprint changes: for git, the
modification times of HEAD, the index, the stash ref and the directory, so a
commit, a `git add`, a checkout, a stash, or a new or deleted file all count.

An edit to a file git already tracks changes none of those, so the dirty
state can be up to one TTL old; that's why the TTL is short.
"""

import hashlib
import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Optional

DEFAULT_CACHE_TTL_SECONDS = 30
DEFAULT_CACHE_MAX_ENTRIES = 50


def default_cache_dir() -> Path:
    return Path.home() / ".hai" / "cache"


def _mtime(path: Path) -> str:
    try:
        return str(path.stat().st_mtime_ns)
    except OSError:
        return "-"


def _git_dir(directory: Path) -> Optional[Path]:
    """The .git directory of the repository holding `directory`, if any."""
    current = directory.resolve()
    for _ in range(40):
        candidate = current / ".git"
        if candidate.is_dir():
            return candidate
        if candidate.is_file():
            # A worktree or submodule: ".git" names the real git directory
            try:
                text = candidate.read_text().strip()
            except OSError:
                return None
            if text.startswith("gitdir:"):
                return (current / text[len("gitdir:"):].strip()).resolve()
            return None
        if current.parent == current:
            return None
        current = current.parent
    return None


def git_fingerprint(directory: str) -> str:
    """
    A string that changes when the git state of `directory` may have:
    a commit, checkout or reset (HEAD and its branch ref), `git add` (index),
    a stash, or a file added or removed in the directory.
    """
    path = Path(directory)
    git_dir = _git_dir(path)
    if git_dir is None:
        return f"nogit:{_mtime(path)}"
    parts = [str(git_dir), _mtime(path), _mtime(git_dir / "HEAD"), _mtime(git_dir / "index")]
    try:
        head = (git_dir / "HEAD").read_text().strip()
    except OSError:
        head = ""
    if head.startswith("ref:"):
        parts.append(_mtime(git_dir / head[len("ref:"):].strip()))
    parts.append(_mtime(git_dir / "refs" / "stash"))
    return "|".join(parts)


class ContextCache:
    """
    A small on-disk cache: one JSON file per (source, key), written mode 600,
    at most `max_entries` files (the oldest go first).
    """

    def __init__(
        self,
        directory: Optional[Path] = None,
        ttl_seconds: float = DEFAULT_CACHE_TTL_SECONDS,
        max_entries: int = DEFAULT_CACHE_MAX_ENTRIES,
    ):
        self.directory = directory or default_cache_dir()
        self.ttl_seconds = ttl_seconds
        self.max_entries = max_entries

    def _path(self, source: str, key: str) -> Path:
        digest = hashlib.sha256(f"{source}\0{key}".encode()).hexdigest()[:32]
        return self.directory / f"ctx-{source}-{digest}.json"

    def get_or_compute(self, source: str, key: str, fingerprint: str, compute: Callable[[], Any]) -> Any:
        """
        The cached value for (source, key) if it's newer than the TTL and has
        the same fingerprint; otherwise compute(), stored for next time.
        The value must be JSON-serialisable.
        """
        if self.ttl_seconds <= 0:
            return compute()
        path = self._path(source, key)
        try:
            entry = json.loads(path.read_text())
            if (
                isinstance(entry, dict)
                and entry.get("fingerprint") == fingerprint
                and entry.get("key") == key
                and time.time() - float(entry.get("stored", 0)) <= self.ttl_seconds
            ):
                return entry["value"]
        except (OSError, ValueError, KeyError, TypeError):
            pass
        value = compute()
        self._store(path, {"key": key, "fingerprint": fingerprint, "stored": time.time(), "value": value})
        return value

    def _store(self, path: Path, entry: dict[str, Any]) -> None:
        try:
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.directory, prefix=".tmp-", suffix=".json")
            try:
                with os.fdopen(fd, "w") as f:
                    json.dump(entry, f)
                os.replace(tmp, path)
            except BaseException:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
        except (OSError, TypeError, ValueError):
            return
        self._prune()

    def _prune(self) -> None:
        try:
            entries = [p for p in self.directory.iterdir() if p.name.startswith("ctx-")]
        except OSError:
            return
        if len(entries) <= self.max_entries:
            return
        entries.sort(key=lambda p: _mtime(p))
        for path in entries[: len(entries) - self.max_entries]:
            try:
                path.unlink()
            except OSError:
                pass
