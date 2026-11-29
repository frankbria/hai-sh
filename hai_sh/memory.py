"""
Memory system for hai-sh.

This module provides a three-tier memory system for maintaining context:
- SessionMemory: The current terminal session's recent interactions, kept in
  ~/.hai/sessions/ between hai runs and dropped when the terminal changes
- DirectoryMemory: Project-specific context stored in .hai/context.json
- PersistentPreferences: User-wide patterns stored in ~/.hai/preferences.json
"""

import hashlib
import hmac
import contextlib
import fcntl
import fnmatch
import json
import os
import subprocess
import re
import tempfile
import time
from pathlib import Path
from typing import Any, Optional

from hai_sh.redaction import redact_sensitive_output

# Stored text per interaction is capped, so a session file stays small
# (10 interactions: a few KB; the 100 allowed: well under 1 MB).
MAX_STORED_QUERY_CHARS = 1000
MAX_STORED_COMMAND_CHARS = 1000
MAX_STORED_RESULT_CHARS = 500

DEFAULT_SESSION_INTERACTIONS = 10
DEFAULT_SESSION_TIMEOUT_MINUTES = 60
DEFAULT_SESSION_RETENTION_HOURS = 24
DEFAULT_LEARNING_RATE = 0.1
DEFAULT_MAX_TOTAL_SIZE_MB = 10
DEFAULT_CLEANUP_INTERVAL_HOURS = 24


# Output longer than this isn't kept at all: redacting it costs time, and
# only its first MAX_STORED_RESULT_CHARS would be kept anyway.
MAX_REDACTED_RESULT_CHARS = 64 * 1024


def _stored_text(text: Optional[str], limit: int) -> str:
    """Redacted and capped text; '' if it still holds private key material."""
    redacted = redact_sensitive_output(text or "")
    if "PRIVATE KEY-----" in redacted.replace("***SSH_PRIVATE_KEY_REDACTED***", ""):
        return ""
    return redacted[:limit]


def _stored_command(command: Optional[str]) -> str:
    """A command as session memory keeps it: redacted, and not at all if the
    shell-history filter would reject it (-u user:pass, mysql -p..., --password,
    keywords), since session memory reaches every prompt."""
    from hai_sh.context import _is_sensitive_command

    text = command[:MAX_REDACTED_RESULT_CHARS] if command else ""
    if text and (_is_sensitive_command(text) or _SECRET_ASSIGNMENT.search(text)):
        return "(command with credentials not stored)"
    return _stored_text(command[:MAX_REDACTED_RESULT_CHARS] if command else "", MAX_STORED_COMMAND_CHARS)


# NAME=value where the name says it's a secret. Name parts are bounded so a
# long word without '=' isn't rescanned from every position.
_SECRET_ASSIGNMENT = re.compile(
    r"\b\w{0,40}?(?:PWD|PASS|PASSWORD|TOKEN|SECRET|KEY|AUTH|CRED)\w{0,40}=\S", re.IGNORECASE
)


def _request_holds_password(query: str) -> bool:
    """A request quoting a command with a password option. Unlike commands,
    keywords alone don't count: "how do I change my password" is fine."""
    from hai_sh.context import _has_inline_basic_auth, _has_password_option

    # A command quoted inside the request is one shell word; check it with the
    # quotes removed too
    for text in (query, re.sub(r"""['"`]""", " ", query)):
        if _has_inline_basic_auth(text) or _has_password_option(text):
            return True
    # NAME=value where the name says it's a secret (MYSQL_PWD=, API_TOKEN=)
    if _SECRET_ASSIGNMENT.search(query):
        return True
    return bool(re.search(r"-p\S+", query) and "mysql" in query.lower())


def _stored_query(query: Optional[str]) -> str:
    """A request as session memory keeps it; not at all if it holds a password."""
    if query and _request_holds_password(query[:MAX_REDACTED_RESULT_CHARS]):
        return "(request with credentials not stored)"
    return _stored_text(query[:MAX_REDACTED_RESULT_CHARS] if query else "", MAX_STORED_QUERY_CHARS)


def _stored_result(result: Optional[str]) -> str:
    """
    The part of a command's output session memory keeps: redacted as a
    whole first (a cut would hide the end marker of a private key from the
    redactor), then capped; output holding key material isn't kept.
    """
    if not result or len(result) > MAX_REDACTED_RESULT_CHARS:
        return ""
    return _stored_text(result, MAX_STORED_RESULT_CHARS)


def _process_start_time(pid: int) -> Optional[str]:
    """
    When a process started, from /proc (Linux); None where that's unavailable.

    Together with the session ID it names one terminal session, so a later
    terminal that gets the same ID never sees an earlier one's history.
    """
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return None
    # Fields after the command name (which may hold spaces) in parentheses;
    # starttime is field 22, so index 19 after the ")".
    fields = stat.rsplit(")", 1)[-1].split()
    return fields[19] if len(fields) > 19 else None


def terminal_session_id() -> str:
    """
    An ID for the terminal session hai runs in.

    The POSIX session ID is the PID of the session leader: the shell a
    terminal tab, window or tmux pane started. Every hai run from that shell
    shares it, including the shell bindings' command substitutions, and a new
    terminal gets a new one.
    """
    sid = os.getsid(0)
    start = _process_start_time(sid)
    return f"{sid}-{start}" if start else str(sid)


DEFAULT_DIRECTORY_MAX_SIZE_KB = 100
DIRECTORY_MAX_SIZE_KB_LIMIT = 10240  # the schema's maximum


def _git_glob(pattern: str) -> str:
    """A .gitignore pattern as an fnmatch pattern: git's `\\x` escape is `[x]`."""
    return re.sub(r"\\(.)", lambda m: "[" + m.group(1) + "]" if m.group(1) not in "]^!" else "\\" + m.group(1), pattern)


def _read_key(path: Path) -> Optional[bytes]:
    try:
        if not path.is_file():  # a FIFO would block
            return None
        key = bytes.fromhex(path.read_text().strip())
    except (OSError, ValueError):
        return None
    return key if len(key) == 32 else None


# hai's private files in ~/.hai, for a dotfiles repository rooted at home
_HAI_DIR_PRIVATE = (
    "memory.key", ".tmp-key-*", "sessions/", ".sessions.lock", "preferences.json", ".last_cleanup", "cache/",
)


def _ignore_private_files(hai_dir: Path) -> bool:
    """Create ~/.hai/.gitignore for hai's private files, unless there is one:
    with home in a dotfiles repository, `git add -A` mustn't pick up the key
    or the command history (config.yaml stays trackable)."""
    gitignore = hai_dir / ".gitignore"
    try:
        fd = os.open(gitignore, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o644)
    except FileExistsError:
        # The user's own: add whichever of hai's rules it lacks. Git ignores
        # a symlinked .gitignore, so then the key can't be protected.
        if gitignore.is_symlink() or not gitignore.is_file():
            return False
        try:
            content = gitignore.read_text(encoding="utf-8", errors="replace")
            # Last rule wins, as in git: "memory.key" then "!memory.key" means
            # it isn't ignored, so it's added again after the negation
            ignored: dict[str, bool] = {}
            for line in content.splitlines():
                rule = line.rstrip("\r").rstrip(" ")  # git trims trailing spaces only, not tabs
                if not rule or rule.startswith("#"):
                    continue
                pattern = rule.lstrip("!").lstrip("/")
                if pattern.startswith("**/"):
                    pattern = pattern[3:]
                for private in _HAI_DIR_PRIVATE:
                    # "name/" matches only a directory, never a file
                    if pattern.endswith("/") and not private.endswith("/"):
                        continue
                    if fnmatch.fnmatchcase(private.rstrip("/"), _git_glob(pattern.rstrip("/"))):
                        ignored[private] = not rule.startswith("!")
            missing = [rule for rule in _HAI_DIR_PRIVATE if not ignored.get(rule)]
            if missing:
                with open(gitignore, "a") as f:
                    f.write(("\n" if content and not content.endswith("\n") else "") + "\n".join(missing) + "\n")
        except OSError:
            return False
        return True
    except OSError:
        return False
    with os.fdopen(fd, "w") as f:
        f.write("# hai's private files\n" + "\n".join(_HAI_DIR_PRIVATE) + "\n")
    return True


def _memory_key() -> Optional[bytes]:
    """
    This user's key for signing project memory files (~/.hai/memory.key,
    mode 600), created on first use; None if it can't be read or made.
    """
    path = Path.home() / ".hai" / "memory.key"
    key = _read_key(path)
    if key is not None or path.exists():
        return key  # an empty or damaged key file isn't used
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not _ignore_private_files(path.parent):
            return None  # no key it can't keep out of a dotfiles repository
        # Write the key in full under a temporary name, then link it into
        # place: another hai never sees a partly written key.
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-key-")
        try:
            with os.fdopen(fd, "w") as f:
                f.write(os.urandom(32).hex())
            try:
                os.link(tmp, path)
            except FileExistsError:  # another hai made one meanwhile
                pass
        finally:
            os.unlink(tmp)
    except OSError:
        return None
    return _read_key(path)


def _signature(key: bytes, data: dict[str, Any], root: Optional[Path] = None) -> str:
    """HMAC of the data and the project root it belongs to, so a signed file
    copied or linked into another project doesn't validate there."""
    signed = {"data": data, "root": str(root.resolve()) if root else None}
    payload = json.dumps(signed, sort_keys=True, separators=(",", ":")).encode()
    return hmac.new(key, payload, hashlib.sha256).hexdigest()


@contextlib.contextmanager
def _sessions_lock(sessions: Path):
    """Exclusive lock for changing session files (~/.hai/.sessions.lock)."""
    sessions.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(sessions, 0o700)
    fd = os.open(sessions.parent / ".sessions.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)  # closing releases the lock


def _file_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _write_private_json(path: Path, data: dict[str, Any]) -> None:
    """Write JSON readable only by the user, replacing the file atomically."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            # UTF-8, not \u escapes: an emoji stays 4 bytes instead of 12.
            # A lone surrogate (from a file an older hai wrote) can't be
            # UTF-8, so then fall back to escapes.
            try:
                text = json.dumps(data, ensure_ascii=False)
                text.encode("utf-8")
            except UnicodeEncodeError:
                text = json.dumps(data)
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class SessionMemory:
    """
    In-memory session storage for tracking conversation within a terminal session.

    Stores recent interactions (query, command, result) to provide context
    about what the user has been doing in the current session.

    Attributes:
        interactions: List of interaction dictionaries
        max_interactions: Maximum number of interactions to store
    """

    def __init__(
        self,
        max_interactions: int = DEFAULT_SESSION_INTERACTIONS,
        timeout_minutes: int = DEFAULT_SESSION_TIMEOUT_MINUTES,
        retention_hours: int = DEFAULT_SESSION_RETENTION_HOURS,
    ):
        """
        Initialize session memory.

        Args:
            max_interactions: Maximum interactions to store (default: 10)
            timeout_minutes: A session idle this long is forgotten (default:
                60; never more than the retention)
            retention_hours: Any terminal's session file older than this is
                removed (default: 24)
        """
        self.interactions: list[dict[str, Any]] = []
        self.max_interactions = max_interactions
        self.retention_hours = retention_hours
        self.timeout_minutes = min(timeout_minutes, retention_hours * 60)

    @staticmethod
    def sessions_dir() -> Path:
        """Directory holding one file per terminal session."""
        return Path.home() / ".hai" / "sessions"

    def _session_file(self) -> Path:
        return self.sessions_dir() / f"{terminal_session_id()}.json"

    def load(self) -> None:
        """
        Load this terminal session's interactions, if it has any that are
        newer than the timeout.
        """
        self.interactions = self._read_interactions(self._session_file())[-self.max_interactions:]

    def save(self) -> None:
        """
        Save this terminal session's interactions (mode 600), and remove
        other terminals' session files that are past the timeout.
        """
        sessions = self.sessions_dir()
        path = self._session_file()
        try:
            # One save at a time, so two hai runs in this terminal can't each
            # merge and then overwrite the other's interaction.
            with _sessions_lock(sessions):
                self._save_locked(sessions, path)
        except OSError:
            return

    def _save_locked(self, sessions: Path, path: Path) -> None:
        merged = {self._key(i): i for i in self._read_interactions(path)}
        merged.update({self._key(i): i for i in self.interactions if self._valid(i)})
        self.interactions = self._since_last_idle_gap(list(merged.values()))[
            -self.max_interactions:
        ]
        _write_private_json(path, {"last_used": time.time(), "interactions": self.interactions})
        # Under the lock too, so it can't remove a file another save
        # has just written.
        self._remove_expired(sessions)

    @staticmethod
    def _key(interaction: dict[str, Any]) -> tuple:
        return (interaction.get("timestamp"), interaction.get("query"), interaction.get("command"))

    def _read_interactions(self, path: Path) -> list[dict[str, Any]]:
        """Unexpired interactions saved in a session file; [] if none or unreadable."""
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if not isinstance(data, dict):
            return []
        last_used = data.get("last_used")
        if not isinstance(last_used, (int, float)) or time.time() - last_used > self.timeout_minutes * 60:
            return []
        interactions = data.get("interactions")
        if not isinstance(interactions, list):
            return []
        return [i for i in interactions if self._valid(i)]

    def _since_last_idle_gap(self, interactions: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """
        The interactions after the last idle gap longer than the timeout
        (none, if the newest is that old): an active session keeps its
        older requests, and one that went idle doesn't come back.
        """
        timeout = self.timeout_minutes * 60
        ordered = sorted(interactions, key=lambda i: i["timestamp"])
        later = time.time()
        for index in range(len(ordered) - 1, -1, -1):
            if later - ordered[index]["timestamp"] > timeout:
                return ordered[index + 1:]
            later = ordered[index]["timestamp"]
        return ordered

    @staticmethod
    def _valid(interaction: Any) -> bool:
        return (
            isinstance(interaction, dict)
            and isinstance(interaction.get("query"), str)
            and isinstance(interaction.get("command"), str)
            and isinstance(interaction.get("timestamp"), (int, float))
        )

    def _remove_expired(self, sessions: Path) -> None:
        # No terminal's timeout outlives the retention, so a file older than
        # that is of no use to anyone.
        cutoff = time.time() - self.retention_hours * 3600
        try:
            entries = list(os.scandir(sessions))
        except OSError:
            return
        for entry in entries:
            try:
                if entry.name.endswith(".json") and entry.stat().st_mtime < cutoff:
                    os.unlink(entry.path)
            except OSError:
                continue

    def add_interaction(
        self,
        query: str,
        command: str,
        result: str,
        success: bool = True,
    ) -> None:
        """
        Add an interaction to session history.

        Args:
            query: User's natural language query
            command: Generated bash command
            result: Command execution result
            success: Whether the command succeeded
        """
        # Session memory is written to disk: redact secrets and cap sizes.
        interaction = {
            "query": _stored_query(query),
            "command": _stored_command(command),
            "result": _stored_result(result),
            "success": success,
            "timestamp": time.time(),
        }

        self.interactions.append(interaction)

        # Enforce size limit
        if len(self.interactions) > self.max_interactions:
            self.interactions = self.interactions[-self.max_interactions:]

    def get_recent_interactions(self, count: int = 5) -> list[dict[str, Any]]:
        """
        Retrieve recent interactions.

        Args:
            count: Number of recent interactions to retrieve

        Returns:
            list: List of recent interaction dictionaries
        """
        if count <= 0:
            return []
        return self.interactions[-count:]

    def clear(self) -> None:
        """Clear all session memory."""
        self.interactions = []

    def to_dict(self) -> dict[str, Any]:
        """
        Serialize session memory to dictionary.

        Returns:
            dict: Serialized session data
        """
        return {
            "interactions": self.interactions,
            "max_interactions": self.max_interactions,
        }

    @classmethod
    def from_dict(
        cls, data: dict[str, Any], max_interactions: int = DEFAULT_SESSION_INTERACTIONS
    ) -> "SessionMemory":
        """
        Deserialize session memory from dictionary.

        Args:
            data: Dictionary containing session data
            max_interactions: Maximum interactions to store (default: 10)

        Returns:
            SessionMemory: New instance with loaded data
        """
        stored_max = data.get("max_interactions", max_interactions)
        memory = cls(max_interactions=stored_max)
        interactions = data.get("interactions", [])
        # Cap loaded history to the limit
        if len(interactions) > memory.max_interactions:
            interactions = interactions[-memory.max_interactions:]
        memory.interactions = interactions
        return memory

    def format_for_context(self) -> str:
        """
        Format session memory for LLM context injection.

        Returns:
            str: Human-readable session context
        """
        if not self.interactions:
            return ""

        lines = ["Recent session activity:"]

        # Show last few interactions
        for interaction in self.interactions[-5:]:
            # Checked again here: entries saved before a filter existed, or by
            # an older hai, mustn't reach the prompt either
            query = _stored_query(interaction.get("query", ""))
            command = _stored_command(interaction.get("command", ""))
            if len(query) > 80:
                query = query[:77] + "..."
            # Truncate long commands
            if len(command) > 50:
                command = command[:47] + "..."
            lines.append(f"  - \"{query}\" → {command or '(answered)'}")

        return "\n".join(lines)


class DirectoryMemory:
    """
    Project-specific memory stored in .hai/context.json.

    Stores patterns and preferences specific to a project directory,
    allowing hai to learn project-specific workflows.

    Attributes:
        project_name: Name of the project
        patterns: List of common command patterns for this project
        preferences: Project-specific settings
    """

    def __init__(
        self,
        max_patterns: int = 100,
        max_size_kb: int = DEFAULT_DIRECTORY_MAX_SIZE_KB,
    ):
        """
        Initialize directory memory.

        Args:
            max_patterns: Maximum command patterns to store
            max_size_kb: Largest context.json to write (default: 100 KB);
                the oldest patterns go first
        """
        self.project_name: Optional[str] = None
        self.patterns: list[str] = []
        self.preferences: dict[str, Any] = {}
        self.last_updated: Optional[float] = None
        self.max_patterns = max_patterns
        self.max_size_bytes = max_size_kb * 1024

    def load(self, directory: Path) -> None:
        """
        Load directory memory from .hai/context.json.

        Only a file this user's hai wrote is used: it carries an HMAC made
        with ~/.hai/memory.key. A context.json that came with a cloned
        repository (or was edited) is ignored, so a repository can't put
        "common commands" into hai's prompt.

        Args:
            directory: Directory to load from
        """
        if self.project_name is None:
            self.project_name = directory.name or None
        data = self._read_signed(directory)
        if data is None:
            return

        if isinstance(data.get("project_name"), str):
            self.project_name = data["project_name"]
        patterns = data.get("patterns", [])
        self.patterns = [p for p in patterns if isinstance(p, str)] if isinstance(patterns, list) else []
        prefs = data.get("preferences", {})
        self.preferences = prefs if isinstance(prefs, dict) else {}
        self.last_updated = data.get("last_updated")

    def _read_signed(self, directory: Path) -> Optional[dict[str, Any]]:
        """The data of .hai/context.json if this user's hai wrote it for this
        project (valid signature), else None."""
        context_file = directory / ".hai" / "context.json"
        try:
            # A link could point at another project's file; a FIFO would hang
            if context_file.is_symlink() or not context_file.is_file():
                return None
            # A file bigger than hai would ever write isn't hai's; don't parse
            # it (the largest allowed cap, so lowering the cap keeps history)
            if context_file.stat().st_size > DIRECTORY_MAX_SIZE_KB_LIMIT * 1024 + 1024:
                return None
            data = json.loads(context_file.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            return None
        if not isinstance(data, dict):
            return None
        key = _memory_key()
        signature = data.pop("signature", None)
        if (
            key is None
            or not isinstance(signature, str)
            or not signature.isascii()
            or not hmac.compare_digest(signature, _signature(key, data, directory))
        ):
            return None
        return data

    @staticmethod
    def _tracked_by_git(directory: Path, relative: str) -> bool:
        """True if git tracks the path (in the index, even if deleted)."""
        try:
            # The project's own repository and normal index, whatever the
            # GIT_DIR / GIT_WORK_TREE / GIT_INDEX_FILE overrides say
            env = {k: v for k, v in os.environ.items()
                   if k not in ("GIT_INDEX_FILE", "GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR")}
            result = subprocess.run(
                ["git", "ls-files", "--error-unmatch", "--", relative],
                cwd=directory, capture_output=True, timeout=5, env=env,
            )
        except FileNotFoundError:
            # No git to ask: outside a repository nothing tracks it; inside
            # one, don't risk overwriting a file that may be tracked
            return any((p / ".git").exists() for p in [directory, *directory.resolve().parents])
        except (OSError, subprocess.TimeoutExpired):
            return True  # can't tell: don't risk overwriting the project's file
        if result.returncode == 0:
            return True
        # 1: not tracked. Otherwise git failed; only "not a repository"
        # means nothing tracks it, anything else means it can't tell.
        if result.returncode == 1:
            return False
        return b"not a git repository" not in result.stderr

    def save(self, directory: Path) -> None:
        """
        Save directory memory to .hai/context.json, signed, at most
        max_size_bytes, with a .hai/.gitignore so git leaves it alone.
        A context.json hai didn't write that git tracks (the project's own)
        is left alone, and nothing is saved.

        Args:
            directory: Project root to save to
        """
        key = _memory_key()
        if key is None:
            return
        try:
            self._save_signed(directory, key)
        except (OSError, ValueError):
            # e.g. a directory name that isn't valid UTF-8 can't be signed
            return

    def _save_signed(self, directory: Path, key: bytes) -> None:
        hai_dir = directory / ".hai"
        try:
            # A checkout can't point hai's writes elsewhere with a symlink
            if hai_dir.is_symlink():
                return
            hai_dir.mkdir(exist_ok=True)
            context_file = hai_dir / "context.json"
            if context_file.is_symlink():
                return
            # Git mustn't track it: an ignore rule doesn't apply to a tracked
            # file, so it could be the project's own, or hai's own that was
            # force-added (then every save would be ready to commit). This
            # also covers a file deleted locally but still in the index, and
            # a repository rooted above this project.
            if self._tracked_by_git(directory, ".hai/context.json"):
                return
            if not self._ensure_gitignored(hai_dir / ".gitignore"):
                return
        except OSError:
            # Can't create directory (permissions or .hai is a file), skip saving
            return

        if self.project_name is None:
            self.project_name = directory.name or None
        self.last_updated = time.time()

        while True:
            data = {
                "project_name": self.project_name,
                "patterns": self.patterns,
                "preferences": self.preferences,
                "last_updated": self.last_updated,
            }
            data["signature"] = _signature(key, dict(data), directory)
            size = len(json.dumps(data, ensure_ascii=False).encode("utf-8"))
            if size <= self.max_size_bytes or not self.patterns:
                break
            if len(self.patterns) > 1 and self._too_big_alone(self.patterns[-1], key, directory):
                self.patterns = self.patterns[:-1]  # the newest can't fit anyway
            else:
                self.patterns = self.patterns[1:]  # oldest first

        try:
            _write_private_json(hai_dir / "context.json", data)
        except (OSError, ValueError):
            # Can't write (or a name that isn't valid text): ignore
            pass

    def _too_big_alone(self, pattern: str, key: bytes, directory: Path) -> bool:
        """Whether a file holding only this one pattern would exceed the cap."""
        data = {"project_name": self.project_name, "patterns": [pattern],
                "preferences": self.preferences, "last_updated": self.last_updated}
        data["signature"] = _signature(key, dict(data), directory)
        return len(json.dumps(data, ensure_ascii=False).encode("utf-8")) > self.max_size_bytes

    @staticmethod
    def _ensure_gitignored(gitignore: Path) -> bool:
        """
        Make .hai/.gitignore keep context.json out of git: create it with "*",
        or add "context.json" to one the project already has. False if that
        can't be done safely (a symlink, say), and then nothing is saved.
        """
        if gitignore.is_symlink() or (gitignore.exists() and not gitignore.is_file()):
            return False  # a link, a FIFO (opening it would hang), a directory
        try:
            fd = os.open(gitignore, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o644)
        except FileExistsError:
            try:
                content = gitignore.read_text(encoding="utf-8", errors="replace")
            except OSError:
                return False
            # Git uses the last rule that matches, so a later "!context.json"
            # undoes an earlier "*".
            ignored = False
            for line in content.splitlines():
                # Git ignores trailing spaces, not leading ones
                rule = line.rstrip("\r").rstrip(" ")  # git trims trailing spaces only, not tabs
                if not rule or rule.startswith("#"):
                    continue
                negated = rule.startswith("!")
                pattern = rule.lstrip("!").lstrip("/")
                if pattern.startswith("**/"):
                    pattern = pattern[3:]
                if "/" in pattern.rstrip("/"):
                    # A rule with a path: hai doesn't evaluate it. A negation
                    # may un-ignore the file, so assume it does; a positive
                    # rule isn't relied on.
                    if negated and fnmatch.fnmatchcase("context.json", _git_glob(pattern.rsplit("/", 1)[-1])):
                        ignored = False
                    continue
                if fnmatch.fnmatchcase("context.json", _git_glob(pattern)):
                    ignored = not negated
            if not ignored:
                with open(gitignore, "a") as f:
                    f.write(("\n" if content and not content.endswith("\n") else "") + "context.json\n")
            return True
        with os.fdopen(fd, "w") as f:
            f.write("*\n")  # keeps hai's files out of `git status` and commits
        return True

    def add_pattern(self, command: str) -> None:
        """
        Add a command pattern to the project memory.

        Args:
            command: Command pattern to add
        """
        # The file sits in the project and reaches the prompt: nothing the
        # shell-history filter would reject (mysql -p..., -u user:pass, ...)
        from hai_sh.context import _is_sensitive_command

        text = command[:MAX_REDACTED_RESULT_CHARS] if command else ""
        if not text or _is_sensitive_command(text) or _SECRET_ASSIGNMENT.search(text):
            return
        command = _stored_text(command[:MAX_REDACTED_RESULT_CHARS], MAX_STORED_COMMAND_CHARS)
        if not command:
            return
        # Avoid duplicates
        if command not in self.patterns:
            self.patterns.append(command)

        # Enforce size limit (remove oldest)
        # Handle max_patterns=0 edge case: -0 slice returns full list
        if len(self.patterns) > self.max_patterns:
            self.patterns = self.patterns[-self.max_patterns:] if self.max_patterns > 0 else []

    def get_patterns(self) -> list[str]:
        """
        Get all stored command patterns.

        Returns:
            list: List of command patterns
        """
        return list(self.patterns)

    def update_preferences(self, key: str, value: Any) -> None:
        """
        Update a project preference.

        Args:
            key: Preference key
            value: Preference value
        """
        self.preferences[key] = value

    def find_project_root(self, start_dir: Path) -> Optional[Path]:
        """
        Find the project root by looking for .git or .hai directory.

        Args:
            start_dir: Directory to start searching from

        Returns:
            Path: Project root directory, or None if not found
        """
        current = start_dir.resolve()
        try:
            home = Path.home().resolve()
        except (OSError, RuntimeError):
            home = None

        # Limit search depth
        for _ in range(20):
            # Home isn't a project (not even with a dotfiles .git): its .hai
            # is hai's own config directory
            if current != home and ((current / ".git").exists() or (current / ".hai").is_dir()):
                return current

            parent = current.parent
            if parent == current:
                # Reached filesystem root
                break
            current = parent

        return None

    def to_dict(self) -> dict[str, Any]:
        """
        Serialize directory memory to dictionary.

        Returns:
            dict: Serialized directory data
        """
        return {
            "project_name": self.project_name,
            "patterns": self.patterns,
            "preferences": self.preferences,
            "last_updated": self.last_updated,
        }

    def format_for_context(self) -> str:
        """
        Format directory memory for LLM context injection.

        Returns:
            str: Human-readable directory context
        """
        if not self.project_name and not self.patterns:
            return ""

        lines = []

        if self.project_name:
            lines.append(f"Project: {self.project_name}")

        if self.patterns:
            lines.append("Common commands:")
            for pattern in self.patterns[-5:]:  # Show last 5
                if len(pattern) > 50:
                    pattern = pattern[:47] + "..."
                lines.append(f"  - {pattern}")

        return "\n".join(lines)


class PersistentPreferences:
    """
    User-wide persistent preferences stored in ~/.hai/preferences.json.

    Tracks command usage patterns and user preferences across all projects.

    Attributes:
        command_patterns: Dictionary of commands to usage counts
        style_preferences: User style settings
        frequent_operations: List of most frequent operations
    """

    def __init__(self, max_patterns: int = 500, learning_rate: float = DEFAULT_LEARNING_RATE):
        """
        Initialize persistent preferences.

        Args:
            max_patterns: Maximum unique commands to track
            learning_rate: How fast new habits replace old ones (0-1]. Each
                recorded command fades every score by this share before adding
                1 to its own, so with 0.1 a command used ten times ago counts
                about a third as much as one used now; near 0 it's plain counts.
        """
        self.learning_rate = learning_rate
        self.command_patterns: dict[str, float] = {}
        self.style_preferences: dict[str, Any] = {}
        self.frequent_operations: list[str] = []
        self.max_patterns = max_patterns

    def _get_preferences_path(self) -> Path:
        """Get path to preferences file."""
        return Path.home() / ".hai" / "preferences.json"

    def load(self) -> None:
        """Load preferences from ~/.hai/preferences.json."""
        prefs_file = self._get_preferences_path()

        if not prefs_file.exists():
            return

        try:
            with open(prefs_file, "r") as f:
                data = json.load(f)

            patterns = data.get("command_patterns", {})
            self.command_patterns = {
                cmd: count for cmd, count in patterns.items()
                if isinstance(cmd, str) and isinstance(count, (int, float)) and not isinstance(count, bool)
            } if isinstance(patterns, dict) else {}
            styles = data.get("style_preferences", {})
            self.style_preferences = styles if isinstance(styles, dict) else {}
            frequent = data.get("frequent_operations", [])
            self.frequent_operations = [f for f in frequent if isinstance(f, str)] if isinstance(frequent, list) else []

        except (json.JSONDecodeError, OSError):
            # Invalid or unreadable, use defaults
            pass

    def save(self) -> None:
        """Save preferences to ~/.hai/preferences.json."""
        prefs_file = self._get_preferences_path()
        try:
            _write_private_json(prefs_file, self.to_dict())
        except OSError:
            # Can't write, ignore
            pass

    def record_command(self, command: str, success: bool = True) -> None:
        """
        Record a command execution.

        Args:
            command: Command that was executed
            success: Whether the command succeeded
        """
        if not success or not command:
            # Optionally track failed commands differently
            return

        # The file is written to disk and shown to the model: no secrets,
        # nothing too long to be a habit.
        from hai_sh.context import _is_sensitive_command

        if (
            len(command) > MAX_STORED_COMMAND_CHARS
            or _is_sensitive_command(command)
            or _SECRET_ASSIGNMENT.search(command)
        ):
            return
        command = redact_sensitive_output(command)

        # Fade every score, then count this use: recent habits win
        keep = 1.0 - self.learning_rate
        # A score faded below 0.0001 is a habit that's gone
        faded = {cmd: round(score * keep, 6) for cmd, score in self.command_patterns.items()}
        self.command_patterns = {cmd: score for cmd, score in faded.items() if score >= 0.0001}
        self.command_patterns[command] = self.command_patterns.get(command, 0) + 1

        # Enforce size limit (remove least used)
        if len(self.command_patterns) > self.max_patterns:
            # Sort by count and keep top max_patterns
            sorted_patterns = sorted(
                self.command_patterns.items(),
                key=lambda x: x[1],
                reverse=True,
            )
            self.command_patterns = dict(sorted_patterns[:self.max_patterns])

        # Update frequent operations list
        self._update_frequent_operations()

    def _update_frequent_operations(self) -> None:
        """Update the frequent operations list."""
        sorted_patterns = sorted(
            self.command_patterns.items(),
            key=lambda x: x[1],
            reverse=True,
        )
        self.frequent_operations = [cmd for cmd, _ in sorted_patterns[:10]]

    def get_frequent_patterns(self, limit: int = 5) -> list[str]:
        """
        Get the most frequently used command patterns.

        Args:
            limit: Maximum patterns to return

        Returns:
            list: Most frequent commands
        """
        from hai_sh.context import _is_sensitive_command

        # Entries an older hai saved haven't been through today's filter;
        # a faded-out (zero) score isn't a habit
        usable = [
            (cmd, score) for cmd, score in self.command_patterns.items()
            if score > 0 and not _is_sensitive_command(cmd) and not _SECRET_ASSIGNMENT.search(cmd)
        ]
        usable.sort(key=lambda x: x[1], reverse=True)
        return [cmd for cmd, _ in usable[:limit]]

    def learn_style(self, key: str, value: Any) -> None:
        """
        Learn a user style preference.

        Args:
            key: Style preference key
            value: Style preference value
        """
        self.style_preferences[key] = value

    def to_dict(self) -> dict[str, Any]:
        """
        Serialize preferences to dictionary.

        Returns:
            dict: Serialized preferences data
        """
        return {
            "command_patterns": self.command_patterns,
            "style_preferences": self.style_preferences,
            "frequent_operations": self.frequent_operations,
        }

    def format_for_context(self) -> str:
        """
        Format preferences for LLM context injection.

        Returns:
            str: Human-readable preferences context
        """
        if not self.command_patterns and not self.style_preferences:
            return ""

        lines = []

        if self.command_patterns:
            frequent = self.get_frequent_patterns(limit=3)
            if frequent:
                lines.append("Frequently used commands:")
                for cmd in frequent:
                    if len(cmd) > 50:
                        cmd = cmd[:47] + "..."
                    lines.append(f"  - {cmd}")

        return "\n".join(lines)


class MemoryManager:
    """
    Coordinates all memory tiers (session, directory, persistent).

    Provides a unified interface for collecting context, updating memory,
    and managing memory lifecycle.

    Attributes:
        session: SessionMemory instance
        directory: DirectoryMemory instance
        preferences: PersistentPreferences instance
        enabled: Whether memory system is enabled
    """

    def __init__(self, config: Optional[dict[str, Any]] = None):
        """
        Initialize memory manager.

        Args:
            config: Optional configuration dictionary
        """
        config = config or {}
        memory_config = config.get("memory", {})

        self.enabled = memory_config.get("enabled", True)
        self.session_enabled = memory_config.get("session_enabled", True)
        self.directory_enabled = memory_config.get("directory_enabled", True)

        def setting(name: str, old_name: Optional[str], default: int, low: int, high: int) -> int:
            # A name this class used to read can only come from the user's
            # file (the defaults merged into the config use the schema's
            # names), so it wins. Values are kept in the schema's range:
            # the CLI loads the config without validating it.
            value = memory_config.get(old_name) if old_name else None
            if value is None:
                value = memory_config.get(name, default)
            if not isinstance(value, int) or isinstance(value, bool):
                return default
            return min(max(value, low), high)

        # Initialize memory tiers
        self.session = SessionMemory(
            max_interactions=setting(
                "session_max_interactions", "session_size", DEFAULT_SESSION_INTERACTIONS, 1, 100
            ),
            timeout_minutes=setting(
                "session_timeout_minutes", None, DEFAULT_SESSION_TIMEOUT_MINUTES, 1, 10080
            ),
            retention_hours=setting(
                "session_retention_hours", None, DEFAULT_SESSION_RETENTION_HOURS, 1, 720
            ),
        )
        self.max_total_bytes = setting(
            "max_total_size_mb", None, DEFAULT_MAX_TOTAL_SIZE_MB, 1, 100
        ) * 1024 * 1024
        self.cleanup_interval_hours = setting(
            "cleanup_interval_hours", None, DEFAULT_CLEANUP_INTERVAL_HOURS, 1, 168
        )
        self.directory = DirectoryMemory(
            max_patterns=setting("directory_max_patterns", "directory_pattern_limit", 100, 10, 500),
            max_size_kb=setting(
                "directory_max_size_kb", None, DEFAULT_DIRECTORY_MAX_SIZE_KB, 1, 10240
            ),
        )
        self.preferences_enabled = memory_config.get("persistent_enabled", True)
        rate = memory_config.get("preferences_learning_rate", DEFAULT_LEARNING_RATE)
        if not isinstance(rate, (int, float)) or isinstance(rate, bool) or rate <= 0:
            rate = DEFAULT_LEARNING_RATE
        self.preferences = PersistentPreferences(
            max_patterns=setting("persistent_max_patterns", "preferences_pattern_limit", 500, 50, 2000),
            learning_rate=min(float(rate), 1.0),
        )

        # Working directory for directory memory
        self._working_dir: Optional[Path] = None

    def load_all(self) -> None:
        """Load all memory tiers from disk."""
        if not self.enabled:
            return

        # Load preferences
        if self.preferences_enabled:
            self.preferences.load()

        # This terminal's session so far
        if self.session_enabled:
            self.session.load()

        # Load directory memory from current directory
        try:
            cwd = Path.cwd()
            project_root = self.directory.find_project_root(cwd)
            if project_root and self.directory_enabled:
                self._working_dir = project_root
                self.directory.load(project_root)
            else:
                # Not in a project: no directory memory, and no .hai/ left
                # behind in whatever directory hai ran in
                self._working_dir = None
        except OSError:
            pass

    def save_all(self) -> None:
        """Save all memory tiers to disk."""
        if not self.enabled:
            return

        # Save preferences
        if self.preferences_enabled:
            self.preferences.save()

        if self.session_enabled:
            self.session.save()

        if self._cleanup_due():
            self.cleanup_old_memory()

        # Save directory memory
        if self._working_dir:
            self.directory.save(self._working_dir)

    def collect_memory_context(self) -> dict[str, Any]:
        """
        Collect relevant memory context.

        Returns:
            dict: Memory context from all tiers
        """
        if not self.enabled:
            return {}

        context = {}

        # Session context
        if self.session.interactions:
            context["session"] = self.session.to_dict()

        # Directory context
        if self.directory.patterns or self.directory.preferences:
            context["directory"] = self.directory.to_dict()

        # Preferences context
        if self.preferences.command_patterns:
            context["preferences"] = self.preferences.to_dict()

        return context

    def update_memory(
        self,
        query: str,
        command: str,
        result: str,
        success: bool = True,
    ) -> None:
        """
        Update all memory tiers after command execution.

        Args:
            query: User's natural language query
            command: Generated command
            result: Command execution result
            success: Whether command succeeded
        """
        if not self.enabled:
            return

        # Update session
        if self.session_enabled:
            self.session.add_interaction(query, command, result, success)

        # Update directory patterns (only successful commands)
        if success and self.directory_enabled:
            self.directory.add_pattern(command)

        # Update preferences
        if self.preferences_enabled:
            self.preferences.record_command(command, success)

    def record_session_only(self, query: str, command: str = "") -> None:
        """
        Remember a request that wasn't run: a suggestion handed to the shell
        binding, or a question hai answered. Only the session learns from it;
        directory and preference patterns count commands that ran.
        """
        if self.enabled and self.session_enabled:
            self.session.add_interaction(query, command, "", True)

    def _cleanup_marker(self) -> Path:
        return Path.home() / ".hai" / ".last_cleanup"

    def _cleanup_due(self) -> bool:
        """True at most once per cleanup_interval_hours (marked by a file's mtime)."""
        marker = self._cleanup_marker()
        try:
            if time.time() - marker.stat().st_mtime < self.cleanup_interval_hours * 3600:
                return False
        except OSError:
            pass
        try:
            marker.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            marker.touch()
        except OSError:
            return False
        return True

    def cleanup_old_memory(self) -> None:
        """
        Keep hai's memory files in ~/.hai under memory.max_total_size_mb.

        Session files past the retention go first (as on every save), then
        other terminals' session files, oldest first; if the preferences file
        alone is still too big, its least-used commands are dropped.
        """
        if not self.enabled:
            return
        sessions = SessionMemory.sessions_dir()
        current = self.session._session_file()
        total = self._disk_bytes()["total"]
        try:
            with _sessions_lock(sessions) if sessions.is_dir() else contextlib.nullcontext():
                self.session._remove_expired(sessions)
                files = sorted(
                    (p for p in sessions.glob("*.json") if p != current),
                    key=lambda p: p.stat().st_mtime,
                ) if sessions.is_dir() else []
                total = self._disk_bytes()["total"]
                for path in files:
                    if total <= self.max_total_bytes:
                        break
                    size = _file_size(path)
                    path.unlink()
                    total -= size
        except OSError:
            return

        prefs_path = self.preferences._get_preferences_path()
        while total > self.max_total_bytes and len(self.preferences.command_patterns) > 1:
            before = _file_size(prefs_path)
            keep = len(self.preferences.command_patterns) // 2
            ranked = sorted(self.preferences.command_patterns.items(), key=lambda x: x[1], reverse=True)
            self.preferences.command_patterns = dict(ranked[:keep])
            self.preferences._update_frequent_operations()
            self.preferences.save()
            total -= before - _file_size(prefs_path)

    def _disk_bytes(self) -> dict[str, int]:
        sessions = SessionMemory.sessions_dir()
        try:
            session_bytes = sum(_file_size(p) for p in sessions.glob("*.json"))
        except OSError:
            session_bytes = 0
        sizes = {
            "sessions": session_bytes,
            "preferences": _file_size(self.preferences._get_preferences_path()),
            "project": _file_size(self._working_dir / ".hai" / "context.json") if self._working_dir else 0,
        }
        # The project file lives in the project and has its own cap
        # (directory_max_size_kb); the total is what ~/.hai holds.
        sizes["total"] = sizes["sessions"] + sizes["preferences"]
        return sizes

    def get_memory_stats(self) -> dict[str, Any]:
        """
        Get memory usage statistics.

        Returns:
            dict: Counts per tier, disk_bytes (sessions, preferences, project,
                and total for ~/.hai), session_files, limit_bytes and enabled
        """
        sessions = SessionMemory.sessions_dir()
        try:
            session_files = len(list(sessions.glob("*.json")))
        except OSError:
            session_files = 0
        return {
            "session_count": len(self.session.interactions),
            "directory_patterns": len(self.directory.patterns),
            "preference_patterns": len(self.preferences.command_patterns),
            "session_files": session_files,
            "disk_bytes": self._disk_bytes(),
            "limit_bytes": self.max_total_bytes,
            "enabled": self.enabled,
        }

    def format_memory_context(self) -> str:
        """
        Format all memory context for LLM injection.

        Returns:
            str: Combined formatted memory context
        """
        if not self.enabled:
            return ""

        parts = []

        # Session context
        session_ctx = self.session.format_for_context()
        if session_ctx:
            parts.append(session_ctx)

        # Directory context
        dir_ctx = self.directory.format_for_context()
        if dir_ctx:
            parts.append(dir_ctx)

        # Preferences context
        pref_ctx = self.preferences.format_for_context()
        if pref_ctx:
            parts.append(pref_ctx)

        return "\n\n".join(parts)
