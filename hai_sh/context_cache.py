"""
Context cache between hai runs.

Collecting git context takes a few git processes (~10 ms each on macOS), and
a user often asks several things in a row in the same directory. The cache
keeps such a result in ~/.hai/cache/ for a short time (context.cache_ttl_seconds,
default 30) and drops it as soon as its fingerprint changes: for git, the
modification times of HEAD and its branch ref, the index, the stash ref,
packed-refs, FETCH_HEAD and the directory, so a commit, a `git add`, a
checkout, a stash, a fetch, or a file added or removed in the directory all
count. Git environment overrides (GIT_DIR, GIT_WORK_TREE, ...) are part of
the key.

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


def _read_small(path: Path) -> Optional[str]:
    """A small git file's text, or None: only a regular file is read (a FIFO
    would block), and bytes that aren't UTF-8 are kept as escapes."""
    try:
        if not path.is_file():
            return None
        with open(path, "rb") as f:
            return f.read(4096).decode("utf-8", "surrogateescape").strip()
    except OSError:
        return None


def _git_dir(directory: Path) -> Optional[Path]:
    """The .git directory of the repository holding `directory`, if any."""
    current = directory.resolve()
    for _ in range(40):
        candidate = current / ".git"
        if candidate.is_dir():
            return candidate
        if candidate.is_file():
            # A worktree or submodule: ".git" names the real git directory
            text = _read_small(candidate)
            if text is None:
                return None
            if text.startswith("gitdir:"):
                return (current / text[len("gitdir:"):].strip()).resolve()
            return None
        if current.parent == current:
            return None
        current = current.parent
    return None


# Environment variables that change which repository or index git reads
_GIT_ENV = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR")


def cache_key(directory: str) -> str:
    """The cache key for a directory's git context: the directory plus any
    git environment overrides, which point git elsewhere."""
    overrides = [f"{name}={os.environ[name]}" for name in _GIT_ENV if name in os.environ]
    return "\0".join([directory, *overrides])


def _common_dir(git_dir: Path) -> Path:
    """Where a linked worktree keeps shared refs (branches, stash)."""
    common = _read_small(git_dir / "commondir")
    if common is None:
        return git_dir
    return (git_dir / common).resolve()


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
    common = _common_dir(git_dir)
    parts = [str(git_dir), _mtime(path), _mtime(git_dir / "HEAD"), _mtime(git_dir / "index")]
    head = _read_small(git_dir / "HEAD") or ""
    if head.startswith("ref:"):
        parts.append(_mtime(common / head[len("ref:"):].strip()))
    parts.append(_mtime(common / "refs" / "stash"))
    parts.append(_mtime(common / "packed-refs"))
    # Every fetch writes FETCH_HEAD: upstream (ahead/behind) may have moved
    parts.append(_mtime(common / "FETCH_HEAD"))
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
        # surrogateescape: a path with bytes that aren't UTF-8 still has a key
        digest = hashlib.sha256(f"{source}\0{key}".encode("utf-8", "surrogateescape")).hexdigest()[:32]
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
                with os.fdopen(fd, "w", encoding="utf-8", errors="surrogateescape") as f:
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
