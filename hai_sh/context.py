"""
Context collection for hai-sh.

This module handles collecting contextual information about the current
environment to provide to the LLM, including:
- Current working directory
- Git repository state
- Environment variables
- Shell history
"""

import fnmatch
import os
import re
import shlex
import subprocess
from pathlib import Path
from typing import Any, Optional

from hai_sh.redaction import redact_sensitive_output

# Cache for git availability check (avoids repeated subprocess calls)
_git_available: Optional[bool] = None


def _reset_git_cache() -> None:
    """Reset the git availability cache (for testing)."""
    global _git_available
    _git_available = None


def get_cwd_context() -> dict[str, Any]:
    """
    Collect context information about the current working directory.

    Returns:
        dict: Dictionary containing CWD information with keys:
            - cwd: Absolute path to current working directory
            - exists: Whether the directory exists
            - readable: Whether the directory is readable
            - writable: Whether the directory is writable
            - size: Number of items in directory (if accessible)
            - error: Error message if collection failed

    Example:
        >>> context = get_cwd_context()
        >>> print(context['cwd'])
        '/home/user/project'
        >>> print(context['readable'])
        True
    """
    context = {
        "cwd": None,
        "exists": False,
        "readable": False,
        "writable": False,
        "size": 0,
        "error": None,
    }

    try:
        # Get current working directory
        cwd = os.getcwd()
        context["cwd"] = cwd

        # Check if directory exists (should always be True for cwd)
        cwd_path = Path(cwd)
        context["exists"] = cwd_path.exists()

        if not context["exists"]:
            context["error"] = "Current directory does not exist"
            return context

        # Check readability
        try:
            # Try to list directory contents
            _ = os.listdir(cwd)
            context["readable"] = True

            # Count items in directory
            context["size"] = len(list(cwd_path.iterdir()))

        except PermissionError:
            context["readable"] = False
            context["error"] = "Permission denied reading directory"
        except OSError as e:
            context["readable"] = False
            context["error"] = f"Error reading directory: {e}"

        # Check writability
        try:
            # Check if we can write to the directory
            if os.access(cwd, os.W_OK):
                context["writable"] = True
            else:
                context["writable"] = False
        except OSError:
            context["writable"] = False

    except OSError as e:
        context["error"] = f"Error getting current directory: {e}"
    except Exception as e:
        context["error"] = f"Unexpected error: {e}"

    return context


def get_directory_info(path: str) -> dict[str, Any]:
    """
    Get detailed information about a specific directory.

    Args:
        path: Path to directory to inspect

    Returns:
        dict: Dictionary containing directory information with keys:
            - path: Absolute path to directory
            - exists: Whether the directory exists
            - is_dir: Whether the path is a directory
            - readable: Whether the directory is readable
            - writable: Whether the directory is writable
            - executable: Whether the directory is executable
            - size: Number of items in directory (if accessible)
            - permissions: Octal permissions string (e.g., '755')
            - error: Error message if collection failed

    Example:
        >>> info = get_directory_info('/tmp')
        >>> print(info['exists'])
        True
        >>> print(info['writable'])
        True
    """
    dir_path = Path(path).resolve()

    info = {
        "path": str(dir_path),
        "exists": False,
        "is_dir": False,
        "readable": False,
        "writable": False,
        "executable": False,
        "size": 0,
        "permissions": None,
        "error": None,
    }

    try:
        # Check if path exists
        info["exists"] = dir_path.exists()

        if not info["exists"]:
            info["error"] = "Directory does not exist"
            return info

        # Check if it's a directory
        info["is_dir"] = dir_path.is_dir()

        if not info["is_dir"]:
            info["error"] = "Path is not a directory"
            return info

        # Get permissions
        try:
            st = dir_path.stat()
            # Convert to octal string (e.g., '755')
            info["permissions"] = oct(st.st_mode)[-3:]
        except OSError as e:
            info["error"] = f"Error getting permissions: {e}"

        # Check readability
        try:
            _ = os.listdir(str(dir_path))
            info["readable"] = True
            info["size"] = len(list(dir_path.iterdir()))
        except PermissionError:
            info["readable"] = False
            if not info["error"]:
                info["error"] = "Permission denied reading directory"
        except OSError as e:
            info["readable"] = False
            if not info["error"]:
                info["error"] = f"Error reading directory: {e}"

        # Check writability
        try:
            info["writable"] = os.access(str(dir_path), os.W_OK)
        except OSError:
            info["writable"] = False

        # Check executability (for directories, this means ability to cd into it)
        try:
            info["executable"] = os.access(str(dir_path), os.X_OK)
        except OSError:
            info["executable"] = False

    except Exception as e:
        info["error"] = f"Unexpected error: {e}"

    return info


def format_cwd_context(context: dict[str, Any]) -> str:
    """
    Format CWD context as human-readable string.

    Args:
        context: Context dictionary from get_cwd_context()

    Returns:
        str: Formatted context string

    Example:
        >>> context = get_cwd_context()
        >>> print(format_cwd_context(context))
        Current Directory: /home/user/project
        Status: readable, writable
        Items: 15
    """
    lines = []

    if context.get("error"):
        lines.append(f"Error: {context['error']}")
        if context.get("cwd"):
            lines.append(f"Directory: {context['cwd']}")
        return "\n".join(lines)

    lines.append(f"Current Directory: {context.get('cwd', 'unknown')}")

    # Build status line
    status_parts = []
    if context.get("readable"):
        status_parts.append("readable")
    else:
        status_parts.append("not readable")

    if context.get("writable"):
        status_parts.append("writable")
    else:
        status_parts.append("read-only")

    lines.append(f"Status: {', '.join(status_parts)}")

    if context.get("readable") and context.get("size") is not None:
        lines.append(f"Items: {context['size']}")

    return "\n".join(lines)


def _is_git_available() -> tuple[bool, Optional[str]]:
    """
    Check if git is available (cached for definitive results only).

    Returns:
        tuple: (is_available, error_message)
            - is_available: True if git is installed and accessible
            - error_message: None if available, error description otherwise
    """
    global _git_available

    # Use cached result if available (only caches definitive answers)
    if _git_available is not None:
        if _git_available:
            return True, None
        else:
            return False, "Git is not installed or not in PATH"

    try:
        result = subprocess.run(
            ["git", "--version"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        _git_available = result.returncode == 0
        if _git_available:
            return True, None
        else:
            return False, "Git is not installed or not in PATH"
    except FileNotFoundError:
        # Permanent error - cache it
        _git_available = False
        return False, "Git is not installed"
    except subprocess.TimeoutExpired:
        # Transient error - don't cache
        return False, "Git command timed out"


def get_git_context(directory: Optional[str] = None) -> dict[str, Any]:
    """
    Collect git repository information for a directory.

    Args:
        directory: Directory to check (default: current working directory)

    Returns:
        dict: Dictionary containing git information with keys:
            - is_git_repo: Whether directory is in a git repository
            - branch: Current branch name (if in git repo)
            - is_clean: Whether working directory is clean
            - has_staged: Whether there are staged changes
            - has_unstaged: Whether there are unstaged changes
            - has_untracked: Whether there are untracked files
            - commit_hash: Short commit hash (if available)
            - error: Error message if collection failed

    Example:
        >>> context = get_git_context()
        >>> if context['is_git_repo']:
        ...     print(f"Branch: {context['branch']}")
        ...     print(f"Clean: {context['is_clean']}")
    """
    context = {
        "is_git_repo": False,
        "branch": None,
        "is_clean": True,
        "has_staged": False,
        "has_unstaged": False,
        "has_untracked": False,
        "commit_hash": None,
        "error": None,
    }

    try:
        # Determine directory to check
        if directory is None:
            directory = os.getcwd()

        # Check if git is installed (cached check)
        is_available, error_msg = _is_git_available()
        if not is_available:
            context["error"] = error_msg
            return context

        # Check if directory is in a git repository
        result = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            cwd=directory,
            capture_output=True,
            text=True,
            timeout=5,
        )

        if result.returncode != 0:
            # Not a git repository
            return context

        context["is_git_repo"] = True

        # Get current branch name
        result = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=directory,
            capture_output=True,
            text=True,
            timeout=5,
        )

        if result.returncode == 0:
            context["branch"] = result.stdout.strip()

        # Get commit hash
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=directory,
            capture_output=True,
            text=True,
            timeout=5,
        )

        if result.returncode == 0:
            context["commit_hash"] = result.stdout.strip()

        # Check git status to determine if clean
        result = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=directory,
            capture_output=True,
            text=True,
            timeout=5,
        )

        if result.returncode == 0:
            status_lines = result.stdout.strip().split("\n")
            if status_lines == [""]:
                # Empty output means clean
                context["is_clean"] = True
            else:
                context["is_clean"] = False

                # Parse status to detect staged/unstaged/untracked
                for line in status_lines:
                    if not line:
                        continue

                    # First character is staged status, second is unstaged
                    staged = line[0]
                    unstaged = line[1] if len(line) > 1 else " "

                    if staged != " " and staged != "?":
                        context["has_staged"] = True
                    if unstaged != " ":
                        context["has_unstaged"] = True
                    if staged == "?" and unstaged == "?":
                        context["has_untracked"] = True

    except subprocess.TimeoutExpired:
        context["error"] = "Git command timed out"
    except OSError as e:
        context["error"] = f"Error running git command: {e}"
    except Exception as e:
        context["error"] = f"Unexpected error: {e}"

    return context


def format_git_context(context: dict[str, Any]) -> str:
    """
    Format git context as human-readable string.

    Args:
        context: Context dictionary from get_git_context()

    Returns:
        str: Formatted git context string

    Example:
        >>> context = get_git_context()
        >>> print(format_git_context(context))
        Git Repository: Yes
        Branch: main
        Status: clean
    """
    lines = []

    if context.get("error"):
        lines.append(f"Git Error: {context['error']}")
        return "\n".join(lines)

    if not context.get("is_git_repo"):
        lines.append("Git Repository: No")
        return "\n".join(lines)

    lines.append("Git Repository: Yes")

    if context.get("branch"):
        branch = context["branch"]
        if context.get("commit_hash"):
            branch = f"{branch} ({context['commit_hash']})"
        lines.append(f"Branch: {branch}")

    # Build status line
    if context.get("is_clean"):
        lines.append("Status: clean")
    else:
        status_parts = []
        if context.get("has_staged"):
            status_parts.append("staged changes")
        if context.get("has_unstaged"):
            status_parts.append("unstaged changes")
        if context.get("has_untracked"):
            status_parts.append("untracked files")

        if status_parts:
            lines.append(f"Status: {', '.join(status_parts)}")
        else:
            lines.append("Status: dirty")

    return "\n".join(lines)


def get_env_context(include_path: bool = True, max_path_length: int = 500) -> dict[str, Any]:
    """
    Collect relevant environment variables for LLM context.

    Collects USER, HOME, SHELL, and optionally PATH environment variables.
    Sanitizes PATH to prevent exposing too much information and handles
    missing variables gracefully.

    Args:
        include_path: Whether to include PATH variable (default: True)
        max_path_length: Maximum length for PATH string (default: 500)

    Returns:
        dict: Dictionary containing environment variables with keys:
            - user: Username from USER or LOGNAME env var
            - home: Home directory from HOME env var
            - shell: Shell from SHELL env var
            - path: PATH variable (if include_path=True, truncated if needed)
            - path_truncated: Whether PATH was truncated
            - missing: List of missing environment variables

    Example:
        >>> context = get_env_context()
        >>> print(context['user'])
        'frankbria'
        >>> print(context['shell'])
        '/bin/bash'
    """
    context = {
        "user": None,
        "home": None,
        "shell": None,
        "path": None,
        "path_truncated": False,
        "missing": [],
    }

    # Get USER (try USER first, then LOGNAME as fallback)
    context["user"] = os.environ.get("USER") or os.environ.get("LOGNAME")
    if not context["user"]:
        context["missing"].append("USER")

    # Get HOME
    context["home"] = os.environ.get("HOME")
    if not context["home"]:
        context["missing"].append("HOME")

    # Get SHELL
    context["shell"] = os.environ.get("SHELL")
    if not context["shell"]:
        context["missing"].append("SHELL")

    # Get PATH if requested
    if include_path:
        path = os.environ.get("PATH")
        if path:
            # Truncate PATH if too long
            if len(path) > max_path_length:
                context["path"] = path[:max_path_length] + "..."
                context["path_truncated"] = True
            else:
                context["path"] = path
                context["path_truncated"] = False
        else:
            context["missing"].append("PATH")

    return context


def is_sensitive_env_var(var_name: str) -> bool:
    """
    Check if an environment variable name looks sensitive (enhanced security).

    Identifies common patterns for sensitive variables like API keys,
    passwords, tokens, secrets, etc. Uses comprehensive pattern matching
    to catch edge cases and provider-specific naming conventions.

    Args:
        var_name: Environment variable name to check

    Returns:
        bool: True if variable appears to contain sensitive data

    Example:
        >>> is_sensitive_env_var("API_KEY")
        True
        >>> is_sensitive_env_var("OPENAI_SK")
        True
        >>> is_sensitive_env_var("HOME")
        False
    """
    var_name_upper = var_name.upper()

    # Exact matches (highly sensitive standalone names)
    exact_sensitive = {
        "PASSWORD", "SECRET", "TOKEN", "KEY",
        "PASSWD", "PWD", "API", "SK",
    }
    if var_name_upper in exact_sensitive:
        return True

    # Comprehensive patterns for sensitive variables
    sensitive_patterns = [
        # Generic credentials
        "KEY", "SECRET", "PASSWORD", "PASSWD", "PWD",
        "TOKEN", "AUTH", "CREDENTIAL", "PRIVATE",

        # API-specific
        "API_KEY", "APIKEY", "API_SECRET", "ACCESS_KEY",
        "SECRET_KEY", "CLIENT_SECRET", "CLIENT_ID",

        # OAuth/Session
        "SESSION", "COOKIE", "CSRF", "JWT",
        "BEARER", "ACCESS_TOKEN", "REFRESH_TOKEN",

        # Database
        "DB_PASSWORD", "DATABASE_URL", "CONNECTION_STRING",
        "MONGODB_URI", "POSTGRES_PASSWORD", "MYSQL_PASSWORD",
        "DB_PASS", "DATABASE_PASSWORD",

        # Cloud Providers
        "AWS_SECRET", "AWS_ACCESS_KEY_ID", "AWS_SESSION_TOKEN",
        "AZURE_", "GCP_", "GOOGLE_APPLICATION_CREDENTIALS",
        "DIGITALOCEAN_", "HEROKU_API_KEY",

        # Service-specific (common third-party services)
        "OPENAI", "ANTHROPIC", "SLACK_", "GITHUB_TOKEN",
        "STRIPE_", "TWILIO_", "SENDGRID_",
        "FIREBASE_", "SUPABASE_", "VERCEL_",

        # SSH and encryption
        "SSH_", "GPG_", "PGP_", "ENCRYPTION_",
        "PRIVATE_KEY", "PASSPHRASE",

        # Generic security markers
        "CREDENTIALS", "SECURE_", "_SK", "_SECRET",
    ]

    # Check if any sensitive pattern is in the variable name
    for pattern in sensitive_patterns:
        if pattern in var_name_upper:
            return True

    return False


def get_safe_env_vars(exclude_patterns: Optional[list[str]] = None) -> dict[str, str]:
    """
    Get non-sensitive environment variables safe to share with LLM.

    Filters out variables that appear to contain sensitive information
    like API keys, passwords, tokens, etc.

    Args:
        exclude_patterns: Additional patterns to exclude (case-insensitive)

    Returns:
        dict: Dictionary of safe environment variables

    Example:
        >>> env = get_safe_env_vars()
        >>> 'HOME' in env
        True
        >>> 'API_KEY' in env  # Would be filtered out
        False
    """
    safe_vars = {}
    exclude_patterns = exclude_patterns or []

    for var_name, var_value in os.environ.items():
        # Skip if sensitive
        if is_sensitive_env_var(var_name):
            continue

        # Skip if matches exclude patterns
        skip = False
        for pattern in exclude_patterns:
            if pattern.upper() in var_name.upper():
                skip = True
                break

        if skip:
            continue

        safe_vars[var_name] = var_value

    return safe_vars


def format_env_context(context: dict[str, Any]) -> str:
    """
    Format environment context as human-readable string.

    Args:
        context: Context dictionary from get_env_context()

    Returns:
        str: Formatted environment context string

    Example:
        >>> context = get_env_context()
        >>> print(format_env_context(context))
        User: frankbria
        Home: /home/frankbria
        Shell: /bin/bash
        PATH: /usr/local/bin:/usr/bin:... (truncated)
    """
    lines = []

    if context.get("user"):
        lines.append(f"User: {context['user']}")

    if context.get("home"):
        lines.append(f"Home: {context['home']}")

    if context.get("shell"):
        lines.append(f"Shell: {context['shell']}")

    if context.get("path"):
        path_line = f"PATH: {context['path']}"
        if context.get("path_truncated"):
            path_line += " (truncated)"
        lines.append(path_line)

    if context.get("missing"):
        lines.append(f"Missing: {', '.join(context['missing'])}")

    return "\n".join(lines)


# ============================================================================
# Shell Session Context (aliases, session variables)
# ============================================================================

# Variables that say something about the session and are safe to show.
DEFAULT_SESSION_ENV_INCLUDE = [
    "VIRTUAL_ENV", "CONDA_DEFAULT_ENV", "PYENV_VERSION", "NODE_ENV", "NVM_BIN",
    "GOPATH", "JAVA_HOME", "EDITOR", "VISUAL", "PAGER", "LANG", "TERM",
    "TMUX", "KUBECONFIG", "DOCKER_HOST",
]
SESSION_VALUE_MAX_CHARS = 100
ALIASES_MAX_INPUT_CHARS = 16 * 1024

_ALIAS_LINE = re.compile(r"^(?:alias\s+)?([^=\s]+)=(.*)$", re.DOTALL)


def get_shell_aliases(raw: Optional[str] = None) -> dict[str, str]:
    """
    The user's shell aliases, from the output of `alias`.

    hai runs as its own process and can't see the shell's aliases, so the
    bash and zsh integrations pass that output in HAI_SHELL_ALIASES. Both
    formats are read: bash's `alias ll='ls -l'` and zsh's `ll='ls -l'`.
    Aliases whose value looks like it holds a secret are left out.

    Args:
        raw: Output of `alias` (default: $HAI_SHELL_ALIASES)

    Returns:
        dict: Alias name -> value
    """
    if raw is None:
        raw = os.environ.get("HAI_SHELL_ALIASES", "")
    aliases: dict[str, str] = {}
    pending = ""
    for line in raw[:ALIASES_MAX_INPUT_CHARS].splitlines():
        # A quoted value may span lines; join until the quotes balance
        entry = f"{pending}\n{line}" if pending else line.strip()
        match = _ALIAS_LINE.match(entry)
        if not match:
            pending = ""
            continue
        name, value = match.groups()
        try:
            words = shlex.split(value)
        except ValueError:
            pending = entry
            continue
        pending = ""
        value = words[0] if len(words) == 1 else value
        if value and not _is_sensitive_command(value):
            aliases[name] = value
    return aliases


def get_session_env_vars(
    include: Optional[list[str]] = None,
    exclude: Optional[list[str]] = None,
) -> dict[str, str]:
    """
    Exported variables that describe this shell session (virtualenv, editor,
    language, ...): names matching an `include` glob and no `exclude` glob,
    never a sensitive one (is_sensitive_env_var). Values are cut to 100
    characters and redacted.

    Args:
        include: Glob patterns of names to show (default:
            DEFAULT_SESSION_ENV_INCLUDE)
        exclude: Glob patterns of names never to show

    Returns:
        dict: Name -> value
    """
    include = DEFAULT_SESSION_ENV_INCLUDE if include is None else include
    exclude = exclude or []
    found = {}
    for name, value in sorted(os.environ.items()):
        if not any(fnmatch.fnmatchcase(name, pattern) for pattern in include):
            continue
        if any(fnmatch.fnmatchcase(name, pattern) for pattern in exclude):
            continue
        # The raw alias list is passed through its own filter, never as a variable
        if name == "HAI_SHELL_ALIASES" or is_sensitive_env_var(name) or not value:
            continue
        value = redact_sensitive_output(value)
        if len(value) > SESSION_VALUE_MAX_CHARS:
            value = value[:SESSION_VALUE_MAX_CHARS] + "..."
        found[name] = value
    return found


def format_shell_session(
    session_vars: dict[str, str],
    aliases: dict[str, str],
    query: str = "",
    max_aliases: int = 10,
) -> str:
    """
    Session variables and a few aliases for the prompt. Aliases the request
    mentions come first; the list is capped to keep the prompt small.
    """
    lines = []
    if session_vars:
        lines.append("Session: " + ", ".join(f"{k}={v}" for k, v in session_vars.items()))
    if aliases:
        words = set(re.findall(r"[\w.-]+", query.lower()))
        ranked = sorted(aliases, key=lambda n: (n.lower() not in words, n))
        shown = ranked[:max_aliases]
        items = ", ".join(f"{n}='{aliases[n]}'" for n in shown)
        more = f" (+{len(aliases) - len(shown)} more)" if len(aliases) > len(shown) else ""
        lines.append(f"Aliases (only in your shell, not in commands hai runs): {items}{more}")
    return "\n".join(lines)


def _format_file_size(size_bytes: int) -> str:
    """
    Convert bytes to human-readable format (B, KB, MB, GB).

    Args:
        size_bytes: File size in bytes

    Returns:
        str: Human-readable file size

    Example:
        >>> _format_file_size(1024)
        '1.0 KB'
        >>> _format_file_size(1536)
        '1.5 KB'
        >>> _format_file_size(1048576)
        '1.0 MB'
    """
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    elif size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    else:
        return f"{size_bytes / (1024 * 1024 * 1024):.1f} GB"


# Words too common in requests to say anything about which file is meant.
_QUERY_STOPWORDS = frozenset("""
    the and for all any are can file files folder folders directory directories
    dir dirs list show find what which where who how why with from into this
    that these those here there have has had was were will would should could
    please want need get give tell make let use using about its them then than
    some every everything something anything
""".split())

# Language words a request may use for a file type ("the python files").
_QUERY_EXTENSIONS = {
    "python": (".py",), "javascript": (".js", ".mjs", ".cjs"),
    "typescript": (".ts", ".tsx"), "markdown": (".md",), "yaml": (".yaml", ".yml"),
    "json": (".json",), "shell": (".sh", ".bash", ".zsh"), "bash": (".sh", ".bash"),
    "rust": (".rs",), "golang": (".go",), "java": (".java",), "html": (".html", ".htm"),
    "css": (".css",), "csv": (".csv",), "toml": (".toml",), "log": (".log",),
    "logs": (".log",), "image": (".png", ".jpg", ".jpeg", ".gif", ".svg"),
    "images": (".png", ".jpg", ".jpeg", ".gif", ".svg"),
}


def _filter_files_by_relevance(
    files: list[dict[str, Any]],
    query: str,
    max_files: int
) -> list[dict[str, Any]]:
    """
    Keep the files a query is about, best match first.

    A whole-query match on the name scores highest (exact, then prefix, then
    substring). Otherwise each query word of 3+ letters that isn't a stopword
    scores when it appears in the name, and language words ("python") score
    for their extensions. If no file matches, the plain listing is returned,
    so a request like "list everything" still gets files.

    Args:
        files: List of file dictionaries
        query: User query for relevance scoring
        max_files: Maximum number of files to return

    Returns:
        list: Filtered and sorted list of files by relevance

    Example:
        >>> files = [{'name': 'test.py', 'type': 'file'}, {'name': 'data.txt', 'type': 'file'}]
        >>> _filter_files_by_relevance(files, 'test', 10)
        [{'name': 'test.py', 'type': 'file'}]
    """
    return _rank_files_by_relevance(files, query)[:max_files]


FILE_QUERY_MAX_CHARS = 1000


def _rank_files_by_relevance(files: list[dict[str, Any]], query: str) -> list[dict[str, Any]]:
    """All matching files, best first; all files unchanged if none match."""
    # A request is a sentence; a huge paste would only slow the matching.
    query_lower = query.lower().strip()[:FILE_QUERY_MAX_CHARS] if query else ""
    if not query_lower:
        return list(files)

    words = [
        w for w in re.findall(r"\w+", query_lower)
        if len(w) >= 3 and w not in _QUERY_STOPWORDS
    ]
    # Words that look like file names ("logs.txt", "src/app.py") match whole.
    # Split on spaces rather than with one regex, which backtracks on a long
    # word without a dot.
    dotted = [
        w.strip(".,;:!?\"'()[]{}<>")
        for w in query_lower.split()
        if re.search(r"\w[./]\w", w)
    ]
    scored_files = []

    for file_info in files:
        name_lower = file_info['name'].lower()
        score = 0

        if name_lower == query_lower:
            score = 1000
        elif name_lower.startswith(query_lower):
            score = 500
        elif query_lower in name_lower:
            score = 100
        else:
            is_file = file_info.get('type') != 'dir'
            for name_word in dotted:
                if name_lower == name_word or name_lower.endswith("/" + name_word):
                    score += 80  # the very file the request names
                elif name_word in name_lower:
                    score += 50
            for word in words:
                extensions = _QUERY_EXTENSIONS.get(word)
                if extensions:
                    # A language word means a file type: "python" is .py,
                    # not a python/ directory or what's in it.
                    if is_file and name_lower.endswith(extensions):
                        score += 10
                elif word in name_lower:
                    score += 10
                elif is_file and name_lower.endswith("." + word):
                    score += 10

        if score > 0:
            scored_files.append((score, file_info))

    if not scored_files:
        return list(files)

    # When the whole query is a file name that matches, files sharing just
    # one word with it (secrets.json for "config.json") aren't what was asked
    # for. A plain word ("python") may also mean a type, so all matches stay.
    if re.search(r"[./]", query_lower) and any(score >= 100 for score, _ in scored_files):
        scored_files = [(score, f) for score, f in scored_files if score >= 100]

    # Sort by score descending; Python's sort is stable, so ties keep the
    # listing order (top level first, directories first, then by name).
    scored_files.sort(key=lambda x: -x[0])
    return [file_info for _, file_info in scored_files]


# A directory scan stops after this many entries: enough to describe any
# directory to the model, and a few ms even when a subdirectory is huge.
FILE_LISTING_SCAN_LIMIT = 1000


def get_file_listing_context(
    directory: Optional[str] = None,
    max_files: int = 20,
    max_depth: int = 1,
    show_hidden: bool = False,
    query: Optional[str] = None,
    summary_top: int = 4,
) -> dict[str, Any]:
    """
    Collect file listing with efficient directory traversal.

    Args:
        directory: Absolute path to directory (default: current working directory)
        max_files: Maximum files to include in listing
        max_depth: Directory depth to scan (0=current only, 1=one level deep)
        show_hidden: Include hidden files (starting with '.')
        query: Optional query for relevance filtering

    Returns:
        dict: Dictionary containing file listing with keys:
            - directory: Absolute path to directory
            - files: List of file dicts with keys: name, type (file/dir), size, modified
            - total_count: Number of entries scanned (at most
              FILE_LISTING_SCAN_LIMIT)
            - truncated: Boolean indicating if list was truncated
            - scan_limited: True if the scan stopped after reading
              FILE_LISTING_SCAN_LIMIT entries (hidden ones included)
            - matched_count: Entries matching the query, when it narrowed
              the listing; None otherwise
            - depth: Depth level scanned
            - error: Error message if collection failed

    Example:
        >>> context = get_file_listing_context()
        >>> print(context['directory'])
        '/home/user/project'
        >>> print(context['files'][0])
        {'name': 'README.md', 'type': 'file', 'size': 1024, 'modified': 1234567890}
    """
    context = {
        "directory": None,
        "files": [],
        "total_count": 0,
        "truncated": False,
        "scan_limited": False,
        "matched_count": None,
        "depth": max_depth,
        "error": None,
    }

    try:
        # Determine directory to scan
        if directory is None:
            directory = os.getcwd()

        directory = os.path.abspath(directory)
        context["directory"] = directory

        # Check if directory exists
        dir_path = Path(directory)
        if not dir_path.exists():
            context["error"] = "Directory does not exist"
            return context

        if not dir_path.is_dir():
            context["error"] = "Path is not a directory"
            return context

        # Breadth-first, so every top-level entry is seen before anything
        # nested, and stop after FILE_LISTING_SCAN_LIMIT entries so a huge
        # subdirectory (node_modules, a photo dump) can't stall every query.
        # DirEntry.is_dir() needs no stat call; only listed files are stat'ed.
        all_files: list[dict[str, Any]] = []
        queue: list[tuple[str, int]] = [(directory, 0)]
        scan_limited = False
        scanned = 0  # every entry read, hidden ones too

        while queue and not scan_limited:
            path, current_depth = queue.pop(0)
            try:
                with os.scandir(path) as entries:
                    for entry in entries:
                        if scanned >= FILE_LISTING_SCAN_LIMIT:
                            # One entry past the limit: the directory has more.
                            scan_limited = True
                            break
                        scanned += 1
                        if not show_hidden and entry.name.startswith('.'):
                            continue
                        try:
                            is_dir = entry.is_dir(follow_symlinks=False)
                        except OSError:
                            continue
                        name = entry.name if current_depth == 0 else os.path.relpath(entry.path, directory)
                        all_files.append({
                            "name": name,
                            "type": "dir" if is_dir else "file",
                            "depth": current_depth,
                            "_entry": entry,
                        })
                        if is_dir and current_depth < max_depth:
                            queue.append((entry.path, current_depth + 1))
            except PermissionError:
                if current_depth == 0:
                    context["error"] = "Permission denied reading directory"
            except OSError as e:
                if current_depth == 0:
                    context["error"] = f"Error reading directory: {e}"

        # Top level first, then directories first, then by name (case-insensitive)
        all_files.sort(key=lambda x: (x["depth"], x['type'] != 'dir', x['name'].lower()))

        context["total_count"] = len(all_files)
        context["scan_limited"] = scan_limited

        ranked = _rank_files_by_relevance(all_files, query) if query else all_files
        selected = ranked[:max_files]
        context["truncated"] = scan_limited or len(ranked) > max_files
        # How many entries the query matched, when it narrowed the listing
        context["matched_count"] = len(ranked) if len(ranked) < len(all_files) else None

        # What the listing leaves out, by kind, so the model knows it's there
        rest = ranked[max_files:]
        kinds: dict[str, int] = {}
        for entry in rest:
            if entry["type"] == "dir":
                kind = "directories"
            else:
                kind = os.path.splitext(entry["name"])[1].lower() or "no extension"
            kinds[kind] = kinds.get(kind, 0) + 1
        context["not_shown"] = {
            "count": len(rest),
            "kinds": sorted(kinds.items(), key=lambda x: (-x[1], x[0]))[:summary_top],
        }

        files = []
        for file_info in selected:
            entry = file_info.pop("_entry")
            file_info.pop("depth")
            try:
                stat_info = entry.stat(follow_symlinks=False)
                file_info["size"] = stat_info.st_size
                file_info["modified"] = stat_info.st_mtime
            except OSError:
                file_info["size"] = None
                file_info["modified"] = None
            files.append(file_info)
        context["files"] = files

    except OSError as e:
        context["error"] = f"Error accessing directory: {e}"
    except Exception as e:
        context["error"] = f"Unexpected error: {e}"

    return context


def format_file_listing_context(context: dict[str, Any]) -> str:
    """
    Format file listing as human-readable output.

    Args:
        context: Context dictionary from get_file_listing_context()

    Returns:
        str: Formatted file listing string

    Example:
        >>> context = get_file_listing_context()
        >>> print(format_file_listing_context(context))
        Files in /home/user/project (showing 20 of 150):
          dir1/
          dir2/
          file1.txt (1.2 KB)
          file2.py (3.4 KB)
        (truncated, showing 20 of 150 files)
    """
    lines = []

    if context.get("error"):
        lines.append(f"Error listing files: {context['error']}")
        if context.get("directory"):
            lines.append(f"Directory: {context['directory']}")
        return "\n".join(lines)

    directory = context.get("directory", "unknown")
    files = context.get("files", [])
    total_count = context.get("total_count", 0)
    truncated = context.get("truncated", False)

    total_shown = f"{total_count}+" if context.get("scan_limited") else str(total_count)

    matched = context.get("matched_count")

    # Header
    if matched is not None:
        matched_shown = f"{matched}+" if context.get("scan_limited") else str(matched)
        header = f"Files in {directory} ({matched_shown} of {total_shown} items match the request"
        if len(files) < matched:
            header += f", showing {len(files)}"
        lines.append(header + "):")
    elif truncated:
        lines.append(f"Files in {directory} (showing {len(files)} of {total_shown}):")
    else:
        lines.append(f"Files in {directory} ({total_count} items):")

    # List files
    if not files and context.get("scan_limited"):
        lines.append("  (no visible entries among the first scanned; there are more)")
    elif not files:
        lines.append("  (empty)")
    else:
        for file_info in files:
            name = file_info['name']
            file_type = file_info['type']

            if file_type == 'dir':
                # Add trailing slash for directories
                lines.append(f"  {name}/")
            else:
                size = file_info.get('size')
                if isinstance(size, int):
                    size_str = _format_file_size(size)
                    lines.append(f"  {name} ({size_str})")
                else:
                    lines.append(f"  {name}")

    not_shown = context.get("not_shown") or {}
    if not_shown.get("count"):
        kinds = ", ".join(f"{n} {kind}" for kind, n in not_shown.get("kinds", []))
        more = "+" if context.get("scan_limited") else ""
        lines.append(f"  … not shown: {not_shown['count']}{more} entries" + (f" ({kinds})" if kinds else ""))

    # Footer if truncated
    if truncated and matched is None:
        lines.append(f"(truncated, showing {len(files)} of {total_shown} files)")

    return "\n".join(lines)


# ============================================================================
# Shell History Collection
# ============================================================================


def _detect_shell_type() -> str:
    """
    Detect the current shell type from SHELL environment variable.

    Returns:
        str: Shell type ('bash', 'zsh', 'fish', or 'unknown')

    Example:
        >>> os.environ['SHELL'] = '/bin/bash'
        >>> _detect_shell_type()
        'bash'
    """
    shell_path = os.environ.get("SHELL", "")
    shell_name = Path(shell_path).name.lower() if shell_path else ""

    if "bash" in shell_name:
        return "bash"
    elif "zsh" in shell_name:
        return "zsh"
    elif "fish" in shell_name:
        return "fish"
    else:
        return "unknown"


def _get_history_file_path(shell_type: str) -> Optional[Path]:
    """
    Get the history file path for the given shell type.

    Args:
        shell_type: The shell type ('bash', 'zsh', 'fish', or 'unknown')

    Returns:
        Path: Path to history file if it exists, None otherwise

    Example:
        >>> _get_history_file_path('bash')
        PosixPath('/home/user/.bash_history')
    """
    # A shell that exports HISTFILE keeps its history there. Most shells don't
    # export it, so fall back to the default location when it's unset or gone.
    histfile = os.environ.get("HISTFILE", "")
    if histfile and shell_type in ("bash", "zsh"):
        histfile_path = Path(histfile).expanduser()
        if histfile_path.is_file():
            return histfile_path

    home = os.environ.get("HOME", "")
    if not home:
        return None

    home_path = Path(home)

    history_paths = {
        "bash": home_path / ".bash_history",
        "zsh": home_path / ".zsh_history",
        "fish": home_path / ".local" / "share" / "fish" / "fish_history",
    }

    history_file = history_paths.get(shell_type)

    if history_file and history_file.exists():
        return history_file

    return None


def _shell_words(command: str) -> list[str]:
    """The command split as the shell would (quotes removed, continuations
    joined, ; & | as separators even without spaces around them)."""
    command = command.replace("\\\n", "")
    command = re.sub(r"[;&|]+", " ; ", command)
    try:
        return shlex.split(command)
    except ValueError:  # unbalanced quotes
        return [w.strip("'\"") for w in command.split()]


def _has_password_option(command: str) -> bool:
    """
    A password passed as an option: --password x / --password=x anywhere,
    -p x for a login command (docker/podman/helm login), -a/--pass x for
    redis-cli. Checked on shell words, so quoting the flag doesn't hide it.
    """
    lowered = command.lower()
    if "pass" not in lowered and "-p" not in lowered and "-a" not in lowered:
        return False
    words = _shell_words(command)
    login = "login" in words
    redis = any(Path(w).name == "redis-cli" for w in words)
    for i, word in enumerate(words):
        has_next = i + 1 < len(words)
        if word.startswith("--password=") or (word == "--password" and has_next):
            return True
        if login and (word == "-p" and has_next or (word.startswith("-p") and len(word) > 2)):
            return True
        if redis and (word in ("-a", "--pass") and has_next or word.startswith("--pass=")):
            return True
    return False


_MAYBE_USER_FLAG = re.compile(r"-[A-Za-z]*[uU]|--proxy-user")

# curl's short flags that take a value; one ends a flag cluster.
_VALUE_FLAGS = frozenset("ACDEHKPQTXYbcdemortwxyz")


def _has_inline_basic_auth(command: str) -> bool:
    """
    True if the command passes user:password to -u/--user (curl, wget).

    The command is split into words the way the shell would, so any quoting
    works: -u 'Alice Smith':pw, "--user=alice:pw", '-ualice:pw'. A short-flag
    cluster ending in u (-su) takes the next word, as curl does.
    """
    # The shell drops a backslash-newline (line continuation) before parsing.
    command = command.replace("\\\n", "")
    # Splitting is slow (pure Python); most commands can't hold the flag.
    if not _MAYBE_USER_FLAG.search(re.sub(r"""['"\\]""", "", command)):
        return False
    try:
        words = shlex.split(command)
    except ValueError:  # unbalanced quotes
        words = [w.strip("'\"") for w in command.split()]
    # curl and wget take user:password; for others (docker, podman, sudo)
    # a numeric -u 1000:1000 is a uid:gid.
    http_client = bool(re.search(r"(?<![\w-])(?:curl|wget)(?![\w-])", command))
    for i, word in enumerate(words):
        value = ""
        if word in ("--user", "--proxy-user"):
            value = words[i + 1] if i + 1 < len(words) else ""
        elif word.startswith(("--user=", "--proxy-user=")):
            value = word.split("=", 1)[1]
        elif re.fullmatch(r"-[A-Za-z].*", word, re.DOTALL):
            # A short-flag cluster, read like curl does: flags without a
            # value (-s, -v, -k) may come first; a flag that takes a value
            # (-o out, -H hdr) takes the rest of the word.
            for j, flag in enumerate(word[1:], 1):
                if flag in ("u", "U"):  # -U is curl's --proxy-user
                    rest = word[j + 1:]
                    value = rest or (words[i + 1] if i + 1 < len(words) else "")
                    break
                if flag in _VALUE_FLAGS or not flag.isalpha():
                    break
        # A numeric uid:gid (docker run -u 1000:1000) isn't a password.
        if ":" in value and (http_client or not re.fullmatch(r"\d+:\d+", value)):
            return True
    return False


# Longer history entries are left out of the prompt: the formatter would cut
# them to 80 characters anyway, and checking them for secrets costs time.
HISTORY_MAX_COMMAND_LENGTH = 1000


def _is_sensitive_command(command: str) -> bool:
    """
    Check if a command appears to contain sensitive information.

    Filters out commands that contain passwords, API keys, tokens, etc.

    Args:
        command: Shell command to check

    Returns:
        bool: True if command contains sensitive information

    Example:
        >>> _is_sensitive_command('export API_KEY=secret')
        True
        >>> _is_sensitive_command('ls -la')
        False
    """
    command_upper = command.upper()

    # Patterns indicating sensitive data (case-insensitive check via command_upper)
    sensitive_patterns = [
        # Credentials
        "PASSWORD", "PASSWD", "PWD=",
        "SECRET", "TOKEN", "CREDENTIAL",
        # API keys
        "API_KEY", "APIKEY", "API_SECRET",
        "ACCESS_KEY", "SECRET_KEY",
        # Auth headers
        "AUTHORIZATION:", "BEARER ",
        # Database
        "MYSQL_PWD",
        # SSH
        "SSH-ADD", "SSH -I",
        # Cloud
        "AWS_SECRET", "OPENAI_API", "ANTHROPIC_API",
        # Env exports of sensitive vars
        "PRIVATE_KEY",
    ]

    for pattern in sensitive_patterns:
        if pattern in command_upper:
            return True

    # Check for MySQL password flag: -p<password> (case-sensitive, lowercase -p)
    # MySQL uses -p for password (e.g., mysql -u root -pMyPassword)
    # Note: -P is for port number, not password
    if re.search(r'-p\S+', command) and "mysql" in command.lower():
        return True

    # curl/wget style basic auth with the password inline: -u user:pass
    if _has_inline_basic_auth(command):
        return True

    if _has_password_option(command):
        return True

    # Anything the output redactor would hide (API keys, GitHub tokens,
    # user:pass@ URLs, JWTs, ...) must not reach the LLM through history either.
    from hai_sh.redaction import redact_sensitive_output

    return redact_sensitive_output(command) != command


_BASH_TIMESTAMP = re.compile(r"#\d+$")

# Only this much of the end of a history file is read. The newest commands are
# at the end, and 64 KiB holds over a thousand typical ones, far more than the
# 100 that history_length allows, so any history is collected in a few ms.
HISTORY_TAIL_BYTES = 64 * 1024


def _read_history_tail(
    path: Path,
    max_bytes: Optional[int] = None,
    continuation: Optional[bytes] = None,
) -> str:
    """The text of _read_history_window()."""
    return _read_history_window(path, max_bytes, continuation)[0]


def _read_history_window(
    path: Path,
    max_bytes: Optional[int] = None,
    continuation: Optional[bytes] = None,
) -> tuple[str, bool]:
    """
    Read the last max_bytes of a history file, starting at a whole entry.

    A line cut by the window is dropped. If `continuation` is given (zsh ends
    every line but the last of a multi-line entry with a backslash), the rest
    of an entry that began before the window is dropped too, so a fragment
    such as the value of a multi-line PASSWORD= never looks like a command.

    Returns:
        tuple: (text, cut), where cut is True if the file was larger than
            the window when it was read
    """
    if max_bytes is None:
        max_bytes = HISTORY_TAIL_BYTES
    with open(path, "rb") as f:
        f.seek(0, os.SEEK_END)
        size = f.tell()
        start = max(0, size - max_bytes)
        # Also read the two bytes before the window, to tell whether it starts
        # a line and whether the line before it continues into it.
        lead = min(2, start)
        f.seek(start - lead)
        # Read just the window: a history file growing meanwhile adds nothing.
        data = f.read(lead + (size - start))
    before, data = data[:lead], data[lead:]

    if start > 0:
        if before.endswith(b"\n"):
            in_entry = continuation is not None and before.endswith(continuation + b"\n")
        else:
            newline = data.find(b"\n")
            if newline == -1:
                return "", True
            # The cut line's end may sit just before the window (when the
            # window starts on its newline), so look at both parts together.
            cut_line = before + data[:newline]
            in_entry = continuation is not None and cut_line.endswith(continuation)
            data = data[newline + 1:]
        if in_entry:
            lines = data.split(b"\n")
            i = 0
            while i < len(lines) and lines[i].endswith(continuation):
                i += 1
            data = b"\n".join(lines[i + 1:])
    return data.decode("utf-8", errors="replace"), start > 0


def _starts_with_bash_timestamp(path: Path) -> bool:
    """True if the history file's first line is a bash '#<epoch>' marker."""
    try:
        with open(path, "rb") as f:
            first = f.readline(32).decode("ascii", errors="replace").rstrip("\r\n")
    except OSError:
        return False
    return bool(_BASH_TIMESTAMP.match(first))


def _parse_bash_history(lines: list[str], window_cut: bool = False) -> list[str]:
    """
    Parse bash history.

    Without timestamps, each line is a command. With HISTTIMEFORMAT set, bash
    writes "#<epoch>" before each entry, and an entry runs until the next
    marker: with lithist, a multi-line command keeps its newlines, so its
    lines belong together.

    Args:
        lines: Lines from .bash_history file
        window_cut: True if only the end of the file was read; lines before
            the first timestamp are then the rest of a cut entry and dropped

    Returns:
        list: Parsed commands
    """
    # bash writes the marker at the start of its own line; an indented "#123"
    # is part of a command (say, a heredoc), not a marker.
    if not any(_BASH_TIMESTAMP.match(line.rstrip("\r")) for line in lines):
        return [line.strip() for line in lines if line.strip()]

    commands: list[str] = []
    entry: Optional[list[str]] = None

    def flush() -> None:
        if entry is not None:
            text = "\n".join(entry).strip()
            if text:
                commands.append(text)

    for line in lines:
        stripped = line.strip()
        if _BASH_TIMESTAMP.match(line.rstrip("\r")):
            flush()
            entry = []
        elif entry is None:
            # Before the first timestamp: older, untimed commands, unless the
            # window cut into an entry.
            if stripped and not window_cut:
                commands.append(stripped)
        else:
            entry.append(line.rstrip("\r"))
    flush()
    return commands


def _parse_zsh_history(lines: list[str]) -> list[str]:
    """
    Parse zsh extended history format.

    Zsh format: `: timestamp:duration;command`

    Args:
        lines: Lines from .zsh_history file

    Returns:
        list: Parsed commands
    """
    # zsh writes each line but the last of a multi-line command with a
    # trailing backslash; join those back into one entry first.
    joined: list[str] = []
    pending: Optional[str] = None
    for raw in lines:
        raw = raw.rstrip("\r")
        if pending is not None:
            raw = pending + "\n" + raw
            pending = None
        if raw.endswith("\\"):
            pending = raw[:-1]
            continue
        joined.append(raw)
    if pending is not None:
        joined.append(pending)

    commands = []
    for line in joined:
        line = line.strip()
        if not line:
            continue

        # Check for extended history format
        if line.startswith(": ") and ";" in line:
            # Extract command after the semicolon
            semicolon_idx = line.find(";")
            if semicolon_idx != -1:
                command = line[semicolon_idx + 1:].strip()
                if command:
                    commands.append(command)
        else:
            # Simple format, just add the line
            commands.append(line)

    return commands


def _parse_fish_history(content: str) -> list[str]:
    """
    Parse fish shell history format (YAML-like).

    Fish format:
        - cmd: command here
          when: timestamp

    Args:
        content: Content of fish_history file

    Returns:
        list: Parsed commands
    """
    commands = []
    lines = content.split("\n")

    for line in lines:
        line = line.strip()
        if line.startswith("- cmd:"):
            # Extract command after "- cmd:"
            command = line[6:].strip()
            if command:
                commands.append(command)

    return commands


_WRAPPERS = frozenset(("sudo", "doas", "env", "time", "nohup", "exec", "command", "builtin", "nice"))
# sudo/env options that take a value (sudo -u root, env -u NAME)
_WRAPPER_OPTIONS_WITH_VALUE = frozenset(("-u", "-g", "-C", "-D", "-h", "-p", "-r", "-t", "-U", "-n", "-S"))


def _program_name(command: str) -> str:
    """The program a command runs: skips VAR=value and wrappers (sudo, env,
    time, ...) with their options."""
    words = command.split()
    i = 0
    after_wrapper = False
    while i < len(words):
        word = words[i]
        if "=" in word.split("/")[0] and not word.startswith("-"):
            i += 1  # FOO=1 make
            continue
        if word in _WRAPPERS:
            after_wrapper = True
            i += 1
            continue
        if after_wrapper and word.startswith("-"):
            i += 2 if word in _WRAPPER_OPTIONS_WITH_VALUE else 1
            continue
        return os.path.basename(word)
    return ""


def get_shell_history(
    length: int = 10,
    summary_window: int = 100,
    summary_top: int = 5,
) -> dict[str, Any]:
    """
    Collect shell history from the current shell's history file.

    Detects the shell type, reads the appropriate history file,
    and filters out sensitive commands.

    Args:
        length: Maximum number of recent commands to include (default: 10)

    Returns:
        dict: Dictionary containing shell history with keys:
            - commands: List of recent commands (filtered for sensitive data)
            - shell_type: Type of shell ('bash', 'zsh', 'fish', 'unknown')
            - total_count: Number of commands read from the end of the history
              file (only its last HISTORY_TAIL_BYTES are read)
            - filtered_count: Number of the newest commands left out as
              sensitive or longer than HISTORY_MAX_COMMAND_LENGTH
            - error: Error message if collection failed

    Example:
        >>> context = get_shell_history(length=5)
        >>> print(context['shell_type'])
        'bash'
        >>> print(context['commands'])
        ['ls -la', 'git status', 'cd projects']
    """
    context = {
        "commands": [],
        "shell_type": "unknown",
        "total_count": 0,
        "filtered_count": 0,
        "repeats": [],
        "earlier": [],
        "earlier_total": 0,
        "error": None,
    }

    try:
        # Detect shell type
        shell_type = _detect_shell_type()
        context["shell_type"] = shell_type

        # Get history file path
        history_path = _get_history_file_path(shell_type)

        if history_path is None:
            context["error"] = f"History file not found for {shell_type} shell"
            return context

        # Read history file
        try:
            content, window_cut = _read_history_window(
                history_path, continuation=b"\\" if shell_type == "zsh" else None
            )
        except PermissionError:
            context["error"] = "Permission denied reading history file"
            return context
        except OSError as e:
            context["error"] = f"Error reading history file: {e}"
            return context

        # Parse based on shell type
        if shell_type == "fish":
            all_commands = _parse_fish_history(content)
        elif shell_type == "zsh":
            lines = content.split("\n")
            all_commands = _parse_zsh_history(lines)
        else:
            # Default to bash parsing
            lines = content.split("\n")
            if (
                window_cut
                and not any(_BASH_TIMESTAMP.match(line.rstrip("\r")) for line in lines)
                and _starts_with_bash_timestamp(history_path)
            ):
                # A timestamped history whose window holds no marker is inside
                # one entry longer than the window: nothing usable in it.
                all_commands = []
            else:
                all_commands = _parse_bash_history(lines, window_cut=window_cut)

        context["total_count"] = len(all_commands)

        # Walk back from the newest command until `length` are kept, folding
        # a run of the same command into one entry with its count. The next
        # `summary_window` commands are only counted by program, for the
        # "Earlier" line; anything older isn't checked at all.
        kept: list[str] = []
        repeats: list[int] = []
        earlier: dict[str, int] = {}
        earlier_total = 0
        filtered_count = 0
        in_earlier = False  # past the kept commands, counting for "Earlier"
        for command in reversed(all_commands):
            if in_earlier and earlier_total >= summary_window:
                break
            if len(command) > HISTORY_MAX_COMMAND_LENGTH or _is_sensitive_command(command):
                if not in_earlier:
                    filtered_count += 1
                continue
            if not in_earlier and kept and kept[-1] == command:
                repeats[-1] += 1  # the run goes on
            elif len(kept) < length:
                kept.append(command)
                repeats.append(1)
            else:
                in_earlier = True
                if earlier_total >= summary_window:
                    break
                program = _program_name(command)
                if program:
                    earlier[program] = earlier.get(program, 0) + 1
                earlier_total += 1

        context["filtered_count"] = filtered_count
        context["commands"] = kept[::-1]
        context["repeats"] = repeats[::-1]
        context["earlier"] = sorted(earlier.items(), key=lambda x: (-x[1], x[0]))[:summary_top]
        context["earlier_total"] = earlier_total

    except Exception as e:
        context["error"] = f"Unexpected error: {e}"

    return context


def format_shell_history(context: dict[str, Any]) -> str:
    """
    Format shell history context as human-readable string.

    Args:
        context: Context dictionary from get_shell_history()

    Returns:
        str: Formatted shell history string

    Example:
        >>> context = get_shell_history()
        >>> print(format_shell_history(context))
        Recent Commands (bash):
          1. ls -la
          2. git status
          3. cd projects
    """
    lines = []

    if context.get("error"):
        lines.append(f"Shell History Error: {context['error']}")
        return "\n".join(lines)

    commands = context.get("commands", [])
    shell_type = context.get("shell_type", "unknown")
    filtered_count = context.get("filtered_count", 0)

    if not commands:
        return ""  # Empty history, don't add noise

    # Header
    lines.append(f"Recent Commands ({shell_type}):")

    # Limit display to reasonable number
    display_commands = commands[-10:]  # Show at most 10

    repeats = context.get("repeats") or [1] * len(commands)
    display_repeats = repeats[-len(display_commands):]
    for i, (cmd, times) in enumerate(zip(display_commands, display_repeats), 1):
        # A multi-line command stays on its numbered line
        cmd = cmd.replace("\r", "").replace("\n", "\\n")
        # Truncate very long commands
        if len(cmd) > 80:
            cmd = cmd[:77] + "..."
        suffix = f" (×{times})" if times > 1 else ""
        lines.append(f"  {i}. {cmd}{suffix}")

    # Older commands, summarised by program
    earlier = context.get("earlier") or []
    if earlier:
        counts = ", ".join(f"{program} {count}" for program, count in earlier)
        lines.append(f"  Earlier ({context.get('earlier_total', 0)} commands): {counts}")

    # Footer with filtering info if applicable
    if filtered_count > 0:
        lines.append(f"  ({filtered_count} sensitive command(s) filtered)")

    return "\n".join(lines)


# ============================================================================
# Enhanced Git Context Collection
# ============================================================================


def _run_git_bytes(directory: str, *args: str) -> Optional[str]:
    """
    Run a git command and return its output decoded, or None if it failed.

    Output is read as bytes and decoded with backslash escapes, so a filename
    that isn't valid UTF-8 can't raise, and no newline translation alters paths.
    """
    try:
        # --no-optional-locks: status mustn't rewrite the index (it would
        # change the user's repository, and the context cache's fingerprint)
        result = subprocess.run(
            ["git", "--no-optional-locks", *args], cwd=directory, capture_output=True, timeout=5
        )
    except (subprocess.TimeoutExpired, OSError):
        return None
    if result.returncode != 0:
        return None
    # backslashreplace keeps a non-UTF-8 byte as \xff, the form bash's
    # $'...' quoting understands, instead of a lossy U+FFFD.
    return result.stdout.decode("utf-8", errors="backslashreplace")


def _parse_status_v2(output: str) -> dict[str, Any]:
    """
    Parse ``git status --porcelain=v2 --branch -z`` output.

    Returns:
        dict: 'branch', 'oid' (None before the first commit), 'remote_branch',
            'ahead', 'behind' and 'dirty_files' ('staged', 'unstaged',
            'untracked' path lists)
    """
    info: dict[str, Any] = {
        "branch": None,
        "oid": None,
        "remote_branch": None,
        "ahead": 0,
        "behind": 0,
        "dirty_files": {"staged": [], "unstaged": [], "untracked": []},
    }
    dirty_files = info["dirty_files"]

    records = iter(output.split("\0"))
    for record in records:
        if record.startswith("# branch.oid "):
            oid = record[len("# branch.oid "):]
            info["oid"] = None if oid == "(initial)" else oid
        elif record.startswith("# branch.head "):
            head = record[len("# branch.head "):]
            # Same name `git rev-parse --abbrev-ref HEAD` gives when detached.
            info["branch"] = "HEAD" if head == "(detached)" else head
        elif record.startswith("# branch.upstream "):
            info["remote_branch"] = record[len("# branch.upstream "):]
        elif record.startswith("# branch.ab "):
            # "# branch.ab +<ahead> -<behind>"
            try:
                a, b = record[len("# branch.ab "):].split()
                info["ahead"], info["behind"] = int(a.lstrip("+")), int(b.lstrip("-"))
            except ValueError:
                pass
        elif record.startswith("? "):
            dirty_files["untracked"].append(record[2:])
        elif record[:2] in ("1 ", "2 ", "u "):
            # Fields before the path: 8 for changed, 9 for renamed/copied
            # (followed by the original path as its own record), 10 for unmerged.
            kind = record[0]
            fields = record.split(" ", {"1": 8, "2": 9, "u": 10}[kind])
            if len(fields) < 2:
                continue
            xy, path = fields[1], fields[-1]
            if kind == "2":
                next(records, None)  # skip the original path
            if kind == "u":
                # A conflict is both staged and unstaged, as `git status` shows it.
                dirty_files["staged"].append(path)
                dirty_files["unstaged"].append(path)
                continue
            if xy[0] != ".":
                dirty_files["staged"].append(path)
            if len(xy) > 1 and xy[1] != ".":
                dirty_files["unstaged"].append(path)

    return info


def _get_upstream_counts(directory: str) -> tuple[int, int, Optional[str]]:
    """
    Ahead/behind counts against the upstream, for when `git status` can't
    run (a bare repository has no work tree but may still track a branch).

    Returns:
        tuple: (ahead_count, behind_count, remote_branch or None)
    """
    remote = _run_git_bytes(
        directory, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}"
    )
    if not remote or not remote.strip():
        return 0, 0, None
    remote_branch = remote.strip()
    counts = _run_git_bytes(directory, "rev-list", "--left-right", "--count", "HEAD...@{upstream}")
    try:
        ahead, behind = (int(n) for n in (counts or "").split())
    except ValueError:
        return 0, 0, remote_branch
    return ahead, behind, remote_branch


def _get_stashes(directory: str) -> list[dict[str, str]]:
    """
    Get every stash with its description, newest first.

    Args:
        directory: Git repository directory

    Returns:
        list: Dicts with 'ref' (e.g. 'stash@{0}') and 'message'
            (e.g. 'On main: wip login form')
    """
    output = _run_git_bytes(
        directory, "stash", "list", "--no-show-signature", "--format=%gd%x00%gs"
    )
    stashes = []
    # Split on "\n" only: a message may hold other line separators (U+2028).
    for line in (output or "").split("\n"):
        ref, sep, message = line.partition("\0")
        # Lines without the separator aren't stash records (signature output)
        if sep and ref:
            stashes.append({"ref": ref, "message": message})
    return stashes


def _get_recent_commits(
    directory: str, max_commits: int = 5, revision: str = "HEAD"
) -> list[dict[str, str]]:
    """
    Get recent commit history.

    Args:
        directory: Git repository directory
        max_commits: Maximum number of commits to return
        revision: Commit to start from (the one `git status` reported, so the
            log matches it even if HEAD moves in between)

    Returns:
        list: List of dicts with 'hash' (abbreviated) and 'message' keys
    """
    if max_commits <= 0:
        return []
    output = _run_git_bytes(
        directory, "log", f"-{max_commits}", "--no-decorate", "--no-show-signature",
        "--format=%h%x00%s", revision, "--",
    )
    commits = []
    for line in (output or "").split("\n"):
        hash_val, sep, message = line.partition("\0")
        # Lines without the separator aren't commit records (e.g. signature
        # output when log.showSignature is set).
        if sep and hash_val:
            commits.append({"hash": hash_val, "message": message})
    return commits


def get_git_context_enhanced(
    directory: Optional[str] = None,
    max_commits: int = 5
) -> dict[str, Any]:
    """
    Collect enhanced git repository information.

    Collects the same fields as get_git_context() plus:
    - List of dirty files by status (staged, unstaged, untracked)
    - Ahead/behind counts relative to remote
    - Stashes with their descriptions
    - Recent commit history
    - Remote tracking branch info

    Args:
        directory: Directory to check (default: current working directory)
        max_commits: Maximum number of recent commits to include

    Returns:
        dict: Enhanced git context with keys:
            - is_git_repo: Whether directory is in a git repository
            - branch: Current branch name
            - commit_hash: Short commit hash
            - is_clean: Whether working directory is clean
            - has_staged: Whether there are staged changes
            - has_unstaged: Whether there are unstaged changes
            - has_untracked: Whether there are untracked files
            - dirty_files: Dict with 'staged', 'unstaged', 'untracked' file lists
            - ahead_count: Commits ahead of remote
            - behind_count: Commits behind remote
            - stash_count: Number of stashes
            - stashes: List of stashes (ref, message), newest first
            - recent_commits: List of recent commits (hash, message)
            - remote_branch: Remote tracking branch name
            - error: Error message if collection failed

    Example:
        >>> context = get_git_context_enhanced()
        >>> print(context['dirty_files'])
        {'staged': ['file.py'], 'unstaged': [], 'untracked': ['new.txt']}
    """
    context: dict[str, Any] = {
        "is_git_repo": False,
        "branch": None,
        "is_clean": True,
        "has_staged": False,
        "has_unstaged": False,
        "has_untracked": False,
        "commit_hash": None,
        "error": None,
        "dirty_files": {"staged": [], "unstaged": [], "untracked": []},
        "ahead_count": 0,
        "behind_count": 0,
        "stash_count": 0,
        "stashes": [],
        "recent_commits": [],
        "remote_branch": None,
    }

    try:
        if directory is None:
            directory = os.getcwd()

        is_available, error_msg = _is_git_available()
        if not is_available:
            context["error"] = error_msg
            return context

        # One status call gives branch, commit, dirty files and ahead/behind,
        # so the whole context takes three git processes (each ~10 ms on macOS).
        status = _run_git_bytes(directory, "status", "--porcelain=v2", "--branch", "-z")
        if status is None:
            # Not a repository, or one without a work tree (a bare repository),
            # where status fails but branch and commit still exist.
            basic = get_git_context(directory)
            context.update(basic)
            if basic.get("is_git_repo"):
                # Status can also fail by timing out in a huge repository;
                # stashes are still worth showing.
                context["stashes"] = _get_stashes(directory)
                context["stash_count"] = len(context["stashes"])
            if basic.get("is_git_repo") and basic.get("commit_hash"):
                context["recent_commits"] = _get_recent_commits(directory, max_commits)
                ahead, behind, remote = _get_upstream_counts(directory)
                context.update(ahead_count=ahead, behind_count=behind, remote_branch=remote)
            return context

        info = _parse_status_v2(status)
        dirty = info["dirty_files"]
        context.update({
            "is_git_repo": True,
            "branch": info["branch"],
            "dirty_files": dirty,
            "is_clean": not (dirty["staged"] or dirty["unstaged"] or dirty["untracked"]),
            "has_staged": bool(dirty["staged"]),
            "has_unstaged": bool(dirty["unstaged"]),
            "has_untracked": bool(dirty["untracked"]),
            "ahead_count": info["ahead"],
            "behind_count": info["behind"],
            "remote_branch": info["remote_branch"],
        })

        context["stashes"] = _get_stashes(directory)
        context["stash_count"] = len(context["stashes"])

        if info["oid"]:
            context["recent_commits"] = _get_recent_commits(directory, max_commits, info["oid"])
            # The newest commit's abbreviation is HEAD's, as `rev-parse --short`
            # would give; without commits in the list, fall back to 7 characters.
            if context["recent_commits"]:
                context["commit_hash"] = context["recent_commits"][0]["hash"]
            else:
                short = _run_git_bytes(directory, "rev-parse", "--short", info["oid"])
                context["commit_hash"] = short.strip() if short else info["oid"][:7]
    except OSError as e:
        context["error"] = f"Error running git command: {e}"

    return context


# The prompt goes to a small local model, so dirty paths and stashes are capped.
GIT_MAX_PATHS_SHOWN = 5
GIT_MAX_STASHES_SHOWN = 3
GIT_MAX_STASH_MESSAGE_CHARS = 80


def _one_line(text: str) -> str:
    """Escape control characters, so a file name or message can't start a new prompt line."""
    return "".join(
        c if c.isprintable() or c == " " else c.encode("unicode_escape").decode("ascii")
        for c in text
    )


def _format_path_list(paths: list[str], limit: int = GIT_MAX_PATHS_SHOWN) -> str:
    """Join paths with commas, showing at most `limit` and a '(+N more)' count."""
    shown = ", ".join(_one_line(redact_sensitive_output(p)) for p in paths[:limit])
    if len(paths) > limit:
        shown += f" (+{len(paths) - limit} more)"
    return shown


def format_git_context_enhanced(context: dict[str, Any]) -> str:
    """
    Format enhanced git context as human-readable string.

    Args:
        context: Context dictionary from get_git_context_enhanced()

    Returns:
        str: Formatted enhanced git context string

    Example:
        >>> context = get_git_context_enhanced()
        >>> print(format_git_context_enhanced(context))
        Git Repository: Yes
        Branch: main (abc1234)
        Status: clean
        Recent Commits:
          - abc1234: Add feature X
    """
    lines = []

    if context.get("error"):
        lines.append(f"Git Error: {context['error']}")
        return "\n".join(lines)

    if not context.get("is_git_repo"):
        lines.append("Git Repository: No")
        return "\n".join(lines)

    lines.append("Git Repository: Yes")

    # Branch and commit
    branch = _one_line(context.get("branch") or "unknown")
    if context.get("commit_hash"):
        branch = f"{branch} ({context['commit_hash']})"
    lines.append(f"Branch: {branch}")

    # Remote tracking
    if context.get("remote_branch"):
        ahead = context.get("ahead_count", 0)
        behind = context.get("behind_count", 0)
        if ahead or behind:
            tracking_info = f"↑{ahead} ↓{behind}"
            lines.append(f"Tracking: {context['remote_branch']} [{tracking_info}]")

    # Status
    if context.get("is_clean"):
        lines.append("Status: clean")
    else:
        status_parts = []
        dirty_files = context.get("dirty_files", {})

        staged = dirty_files.get("staged", [])
        if staged:
            status_parts.append(f"{len(staged)} staged")

        unstaged = dirty_files.get("unstaged", [])
        if unstaged:
            status_parts.append(f"{len(unstaged)} unstaged")

        untracked = dirty_files.get("untracked", [])
        if untracked:
            status_parts.append(f"{len(untracked)} untracked")

        if status_parts:
            lines.append(f"Status: {', '.join(status_parts)}")
            for label, paths in (("Staged", staged), ("Unstaged", unstaged), ("Untracked", untracked)):
                if paths:
                    lines.append(f"  {label}: {_format_path_list(paths)}")
        else:
            lines.append("Status: dirty")

    # Stashes, with the newest few described
    stash_count = context.get("stash_count", 0)
    if stash_count > 0:
        lines.append(f"Stashes: {stash_count}")
        for stash in context.get("stashes", [])[:GIT_MAX_STASHES_SHOWN]:
            message = redact_sensitive_output(stash.get("message", ""))
            if len(message) > GIT_MAX_STASH_MESSAGE_CHARS:
                message = message[:GIT_MAX_STASH_MESSAGE_CHARS - 3] + "..."
            lines.append(f"  - {_one_line(stash.get('ref', '?'))}: {_one_line(message)}")

    # Recent commits (show up to 3)
    recent_commits = context.get("recent_commits", [])
    if recent_commits:
        lines.append("Recent Commits:")
        for commit in recent_commits[:3]:
            hash_val = _one_line(commit.get("hash", "?"))
            # Messages go to the model (maybe a hosted one): hide secrets
            msg = _one_line(redact_sensitive_output(commit.get("message", "")))
            # Truncate long messages
            if len(msg) > 50:
                msg = msg[:47] + "..."
            lines.append(f"  - {hash_val}: {msg}")

    return "\n".join(lines)
