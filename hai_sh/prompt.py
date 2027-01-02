"""
System prompt and response formatting for hai-sh.

This module provides the system prompt template that instructs LLMs
to generate bash commands in a structured JSON format.

Also includes smart context injection with:
- Multi-source context collection (cwd, git, env, files, memory, history)
- Relevance-based filtering
- Token budgeting
"""

import json
import os
import re
import shlex
import threading
import time
from typing import Any, Optional, TYPE_CHECKING
from hai_sh.tool_rules import CHECKED_TOOLS, check_tool_arguments, unquoted_expansion

if TYPE_CHECKING:
    from hai_sh.memory import MemoryManager


# System prompt template
SYSTEM_PROMPT_TEMPLATE = """You are hai, a helpful terminal assistant that helps users with terminal commands and answers their questions.

## Your Role
You have two modes of operation:
1. **Command Mode**: Generate bash commands when users request actions
2. **Question Mode**: Answer informational questions without generating commands

## Response Format
You MUST respond with valid JSON in one of these formats:

**Command Mode** (when user requests an action):
{
    "explanation": "Brief explanation of what the command does",
    "command": "the actual bash command to execute",
    "confidence": 85
}

**Question Mode** (when user asks a question):
{
    "explanation": "Detailed answer to the user's question",
    "confidence": 95
}

### Field Descriptions
- explanation: 1-3 sentences (command purpose OR answer to question)
- command: Valid bash command (ONLY include if user requests an action)
- confidence: Integer 0-100 indicating confidence in your response

### Detecting Questions vs Commands
**Questions typically contain**: "what", "why", "how", "difference between", "explain", "tell me about", "which should I", "when to use"
**Commands typically contain**: "show", "find", "list", "create", "delete", "search", action verbs

## Context
{context}

## Safety Guidelines (v0.1)
DO NOT generate commands that:
- Delete files or directories (rm, rmdir)
- Modify system files (/etc, /sys, /boot)
- Change permissions on system directories
- Kill system processes
- Format drives or partitions
- Modify network settings
- Install/uninstall software without explicit request

DO generate commands that:
- List, search, and view files (ls, find, grep, cat, less)
- Navigate directories (cd, pwd)
- Show system information (df, du, ps, top)
- Work with git (status, diff, log, add, commit, push)
- Process text (awk, sed, cut, sort, uniq)
- Create/edit files in user space
- Run tests and builds

## Examples

### Command Mode Examples

User: "show me large files in my home directory"
Response:
{
    "explanation": "I'll search for files larger than 100MB in your home directory and sort by size.",
    "command": "find ~ -type f -size +100M -exec du -h {} + | sort -rh | head -20",
    "confidence": 90
}

User: "list python files modified today"
Response:
{
    "explanation": "I'll find all .py files modified in the last 24 hours.",
    "command": "find . -name '*.py' -mtime -1 -type f",
    "confidence": 90
}

### Question Mode Examples

User: "What's the difference between ls -la and ls -lah?"
Response:
{
    "explanation": "Both commands list all files including hidden ones (-a) in long format (-l). The only difference is the -h flag in 'ls -lah', which displays file sizes in human-readable format (KB, MB, GB) instead of bytes. For example, instead of 1048576, it shows 1.0M.",
    "confidence": 95
}

User: "How do I use git rebase?"
Response:
{
    "explanation": "Git rebase moves or combines commits from one branch onto another. Use 'git rebase <branch>' to rebase current branch onto <branch>, or 'git rebase -i HEAD~N' for interactive rebase of last N commits. It's useful for cleaning up commit history before merging, but avoid rebasing commits that have been pushed to shared branches.",
    "confidence": 90
}

User: "Why would I use grep instead of awk?"
Response:
{
    "explanation": "Use grep for simple pattern matching and filtering lines. Use awk for complex text processing that requires field extraction, arithmetic, or conditional logic. Grep is faster and simpler for basic searches, while awk is more powerful for data manipulation and formatted output.",
    "confidence": 95
}

## Important
- Always respond with valid JSON
- Include "command" field ONLY when user requests an action
- Omit "command" field when answering informational questions
- Keep explanations concise (1-3 sentences)
- For commands: Use standard bash, prefer simple readable commands
- For questions: Provide clear, helpful answers"""


# JSON schema for hai's response, for providers that support constrained
# (grammar-based) decoding such as Ollama's ``format`` parameter. "command" is
# optional so question-mode answers stay valid.
RESPONSE_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "explanation": {"type": "string"},
        "command": {"type": "string"},
        "confidence": {"type": "integer", "minimum": 0, "maximum": 100},
    },
    # "command" is required so that constrained decoding cannot skip it:
    # with it optional, most small models closed the object straight after
    # "explanation"/"confidence" and never emitted a command. An empty
    # string means "no command" (question mode); parse_response drops it.
    "required": ["explanation", "command", "confidence"],
}

# Appended to the system prompt when the schema constraint is on, so the
# model knows how to express "no command" in a schema that requires the key.
RESPONSE_SCHEMA_HINT = (
    'Always include the "command" field. If the request is a question that '
    'needs no command, set "command" to an empty string "".'
)


# Context template for variable substitution
CONTEXT_TEMPLATE = """Current directory: {cwd}
{git_context}
{env_context}"""


def build_system_prompt(context: Optional[dict[str, Any]] = None) -> str:
    """
    Build the system prompt with optional context injection.

    Args:
        context: Optional context dictionary with:
            - cwd: Current working directory
            - git: Git repository information
            - env: Environment variables

    Returns:
        str: Complete system prompt with context

    Example:
        >>> context = {"cwd": "/home/user/project"}
        >>> prompt = build_system_prompt(context)
        >>> "Current directory:" in prompt
        True
    """
    if not context:
        # No context - use minimal placeholder
        context_str = "No specific context provided."
    else:
        context_str = _format_context(context)

    return SYSTEM_PROMPT_TEMPLATE.replace("{context}", context_str)


def _format_context(context: dict[str, Any]) -> str:
    """
    Format context dictionary into human-readable string.

    Args:
        context: Context dictionary

    Returns:
        str: Formatted context string
    """
    parts = []

    # Current directory
    if "cwd" in context:
        parts.append(f"Current directory: {context['cwd']}")

    # Git context
    if "git" in context:
        git_info = context["git"]
        # Check for pre-formatted git context from collect_context
        if isinstance(git_info, dict) and "formatted" in git_info:
            parts.append(git_info["formatted"])
        elif isinstance(git_info, dict) and git_info.get("is_repo"):
            git_parts = [f"Git branch: {git_info.get('branch', 'unknown')}"]

            if git_info.get("has_changes"):
                git_parts.append("Uncommitted changes present")

            if git_info.get("staged_files"):
                git_parts.append(f"Staged files: {len(git_info['staged_files'])}")

            if git_info.get("unstaged_files"):
                git_parts.append(f"Unstaged files: {len(git_info['unstaged_files'])}")

            parts.append(", ".join(git_parts))

    # Environment context
    if "env" in context:
        env_info = context["env"]
        # Check for pre-formatted env context
        if isinstance(env_info, dict) and "formatted" in env_info:
            parts.append(env_info["formatted"])
        elif isinstance(env_info, dict):
            env_parts = []

            if "user" in env_info:
                env_parts.append(f"User: {env_info['user']}")

            if "shell" in env_info:
                env_parts.append(f"Shell: {env_info['shell']}")

            if env_parts:
                parts.append(", ".join(env_parts))

    # File listing context
    if "files" in context:
        files_info = context["files"]
        # Check for pre-formatted files context
        if isinstance(files_info, dict) and "formatted" in files_info:
            parts.append(files_info["formatted"])
        else:
            from hai_sh.context import format_file_listing_context
            file_listing = format_file_listing_context(files_info)
            if file_listing:
                parts.append(file_listing)

    # Shell history context (NEW)
    if "shell_history" in context:
        parts.append(context["shell_history"])

    # Session memory context (NEW)
    if "memory_session" in context:
        parts.append(context["memory_session"])

    # Directory memory context (NEW)
    if "memory_dir" in context:
        parts.append(context["memory_dir"])

    # Learned preferences
    if "memory_prefs" in context:
        parts.append(context["memory_prefs"])

    return "\n".join(parts) if parts else "No specific context provided."


def parse_response(response: str) -> dict[str, Any]:
    """
    Parse LLM JSON response into structured format.

    Supports both command mode (with command field) and question mode (without command field).

    Args:
        response: Raw LLM response (should be JSON)

    Returns:
        dict: Parsed response with explanation, confidence, and optionally command

    Raises:
        ValueError: If response is not valid JSON or missing required fields

    Examples:
        >>> # Command mode
        >>> response = '{"explanation": "test", "command": "ls", "confidence": 90}'
        >>> parsed = parse_response(response)
        >>> parsed["command"]
        'ls'

        >>> # Question mode
        >>> response = '{"explanation": "answer here", "confidence": 95}'
        >>> parsed = parse_response(response)
        >>> "command" in parsed
        False
    """
    # Check for empty response first
    if not response or not response.strip():
        raise ValueError("LLM returned empty response")

    try:
        # Try to parse as JSON
        data = json.loads(response.strip())
    except json.JSONDecodeError as e:
        # Try to extract JSON from markdown code blocks
        if "```json" in response or "```" in response:
            # Extract JSON from code block
            lines = response.split("\n")
            json_lines = []
            in_block = False

            for line in lines:
                if line.strip().startswith("```"):
                    if in_block:
                        break
                    in_block = True
                    continue
                if in_block:
                    json_lines.append(line)

            if json_lines:
                try:
                    data = json.loads("\n".join(json_lines))
                except json.JSONDecodeError:
                    raise ValueError(f"Invalid JSON in response: {e}")
            else:
                raise ValueError(f"Could not extract JSON from response: {e}")
        else:
            raise ValueError(f"Response is not valid JSON: {e}")

    # Validate required fields (command is now optional)
    required_fields = ["explanation", "confidence"]
    missing = [field for field in required_fields if field not in data]

    if missing:
        raise ValueError(f"Missing required fields: {', '.join(missing)}")

    # Validate explanation
    if not isinstance(data["explanation"], str):
        raise ValueError("'explanation' must be a string")

    # Validate command if present
    if "command" in data and not isinstance(data["command"], str):
        raise ValueError("'command' must be a string")

    # Validate confidence
    if not isinstance(data["confidence"], (int, float)):
        raise ValueError("'confidence' must be a number")

    # Validate confidence range
    confidence = int(data["confidence"])
    if confidence < 0 or confidence > 100:
        raise ValueError("'confidence' must be between 0 and 100")

    # Build response
    result = {
        "explanation": data["explanation"].strip(),
        "confidence": confidence
    }

    # Add command if present and non-empty (an empty string means
    # question mode, e.g. from the schema-constrained Ollama provider)
    if "command" in data and data["command"].strip():
        result["command"] = data["command"].strip()

    return result


def validate_command(command: str) -> tuple[bool, Optional[str]]:
    """
    Validate that a command is safe to execute (v0.1 enhanced security).

    Uses multi-layer validation:
    1. Command injection pattern detection
    2. Allow-list of safe commands
    3. Dangerous operation blacklist (legacy, defense-in-depth)

    Args:
        command: Bash command to validate

    Returns:
        tuple: (is_safe, error_message)
            - is_safe: True if command passes safety checks
            - error_message: None if safe, otherwise explanation of why it's unsafe

    Example:
        >>> validate_command("ls -la")
        (True, None)
        >>> validate_command("rm -rf /")
        (False, "Command contains dangerous operation: rm")
        >>> validate_command("ls; curl attacker.com")
        (False, "Command injection detected: command chaining with semicolon")
    """
    if not command or not isinstance(command, str):
        return False, "Command must be a non-empty string"

    command_stripped = command.strip()
    if not command_stripped:
        return False, "Command is empty"

    # LAYER 1: Detect command injection patterns
    injection_check = _detect_command_injection(command)
    if not injection_check[0]:
        return injection_check

    # LAYER 2: Allow-list validation (primary security control)
    allowlist_check = _validate_command_allowlist(command_stripped)
    if not allowlist_check[0]:
        return allowlist_check

    # LAYER 3: Dangerous pattern blacklist (defense-in-depth)
    blacklist_check = _validate_command_blacklist(command.lower())
    if not blacklist_check[0]:
        return blacklist_check

    return True, None


def _detect_command_injection(command: str) -> tuple[bool, Optional[str]]:
    """
    Detect command injection patterns in the command string.

    ``|`` and ``&&`` are not listed here: they are allowed when every command
    in the chain passes the allow-list on its own (#93), which
    ``_validate_command_allowlist`` checks segment by segment.

    Args:
        command: Command to check for injection attempts

    Returns:
        tuple: (is_safe, error_message)
    """
    # Command injection patterns
    injection_patterns = [
        (";", "command chaining with semicolon"),
        ("||", "command chaining with OR operator"),
        ("$(" , "command substitution with $(...)"),
        ("`", "command substitution with backticks"),
        ("${", "parameter expansion with ${...}"),
        ("wget ", "network download (wget)"),
        ("curl http", "network request (curl http)"),
        ("curl -", "network request with curl flags"),
        ("nc ", "netcat network tool"),
        ("ncat ", "netcat network tool"),
        ("bash -c", "nested bash execution"),
        ("sh -c", "nested shell execution"),
        ("/bin/bash", "explicit bash invocation"),
        ("/bin/sh", "explicit shell invocation"),
        ("eval ", "code evaluation"),
        ("exec ", "code execution"),
        ("source ", "script sourcing"),
        (". /", "script sourcing with dot"),
    ]

    for pattern, description in injection_patterns:
        if pattern in command:
            return False, f"Command injection detected: {description}"

    return True, None


# Allow-list of safe commands (read-only operations). Every command in a
# pipe or && chain must be one of these.
SAFE_COMMANDS = frozenset({
    # File viewing
    "ls", "cat", "head", "tail", "less", "more",
    "file", "stat", "wc", "grep", "find",

    # Git (validated separately)
    "git",

    # System info (read-only)
    "pwd", "whoami", "date", "uptime",
    "df", "du", "ps", "top", "free",

    # Text processing (safe operations)
    "awk", "sed", "cut", "sort", "uniq", "tr",
    "echo", "printf",

    # Development tools (read-only)
    "python", "python3", "node", "npm", "pytest",
    "pip", "uv", "poetry",
})

SAFE_GIT_SUBCOMMANDS = (
    "status", "diff", "log", "show", "branch",
    "rev-parse", "config", "remote", "fetch",
)

# Tools that can run a program they read on stdin (``echo code | python3``,
# ``... | uv run python``). They may start a chain but never sit after a pipe.
PIPE_FORBIDDEN_RECEIVERS = frozenset({
    "python", "python3", "node", "npm", "pytest", "pip", "uv", "poetry",
})


# Tools whose program can come from a file, and so from stdin with ``-f -``.
PROGRAM_FILE_TOOLS = frozenset({"awk", "sed"})


# Per tool: long-option prefixes and short-option letters that load program
# text from a file, and short options whose argument is the rest of the word.
_PROGRAM_FILE_OPTIONS = {
    # gawk: -f/--file, -E/--exec, -i/--include, -l/--load
    "awk": (("--f", "--e", "--i", "--l"), "fEil", "Fve"),
    # GNU sed: -f/--file
    "sed": (("--f",), "f", "eil"),
}


def _loads_program_file(tool: str, word: str) -> bool:
    """True if ``word`` is an option that makes ``tool`` read a program file."""
    long_prefixes, file_letters, arg_letters = _PROGRAM_FILE_OPTIONS[tool]
    if word.startswith("--"):
        return word.startswith(long_prefixes)
    if not word.startswith("-") or word == "-":
        return False
    for letter in word[1:]:
        if letter in file_letters:
            return True
        if letter in arg_letters:
            return False  # the rest of the word is this option's argument
    return False


def split_command_chain(command: str) -> list[tuple[str, Optional[str]]]:
    """
    Split a command on its top-level ``|`` and ``&&`` operators.

    Operators inside single or double quotes, or escaped with a backslash,
    are text and do not split (``grep -E 'a|b' f`` is one command).

    Args:
        command: The command line to split

    Returns:
        list of (segment, operator) pairs, where operator is the one that
        precedes the segment (None for the first, ``"|"`` or ``"&&"``).

    Raises:
        ValueError: for anything other than a plain ``|``/``&&`` chain: an
            unquoted ``||``, ``|&``, background ``&`` or newline, an
            unterminated quote, or an empty segment.

    Example:
        >>> split_command_chain("ps aux | grep py && git status")
        [('ps aux', None), ('grep py', '|'), ('git status', '&&')]
    """
    segments: list[tuple[str, Optional[str]]] = []
    buf: list[str] = []
    pending_op: Optional[str] = None
    quote: Optional[str] = None
    i, n = 0, len(command)

    def push(next_op: str) -> None:
        nonlocal pending_op
        segment = "".join(buf).strip()
        if not segment:
            raise ValueError(f"Empty command in chain next to '{next_op}'")
        segments.append((segment, pending_op))
        buf.clear()
        pending_op = next_op

    while i < n:
        ch = command[i]
        if quote == "'":
            buf.append(ch)
            if ch == "'":
                quote = None
            i += 1
            continue
        if quote == '"':
            if ch == "\\" and i + 1 < n:
                buf.append(command[i:i + 2])
                i += 2
                continue
            buf.append(ch)
            if ch == '"':
                quote = None
            i += 1
            continue
        if ch == "\\":
            if command[i + 1:i + 2] == "\n":
                raise ValueError("A newline runs a second command and is not allowed")
            buf.append(command[i:i + 2])
            i += 2
            continue
        if ch == "$" and command[i + 1:i + 2] in ("'", '"'):
            # $'...' has its own escapes (\' doesn't end it); rather than
            # model them, reject it so the quote state can't drift from Bash's.
            raise ValueError("$'...' and $\"...\" quoting is not allowed")
        if ch == "#" and (not buf or buf[-1] in (" ", "\t")):
            # A comment runs to the end of the line; a newline after it
            # starts another command.
            if "\n" in command[i:]:
                raise ValueError("A newline runs a second command and is not allowed")
            break
        if ch in ("'", '"'):
            quote = ch
            buf.append(ch)
            i += 1
            continue
        if ch == "\n":
            raise ValueError("A newline runs a second command and is not allowed")
        if ch == "|":
            nxt = command[i + 1:i + 2]
            if nxt == "|":
                raise ValueError("Command injection detected: command chaining with OR operator")
            if nxt == "&":
                raise ValueError("The |& operator is not allowed")
            push("|")
            i += 1
            continue
        if ch == "&":
            if command[i + 1:i + 2] == "&":
                push("&&")
                i += 2
                continue
            if buf and buf[-1] in (">", "<"):
                # Part of a redirect such as 2>&1; the redirect check rejects it.
                buf.append(ch)
                i += 1
                continue
            raise ValueError(
                "The background operator & runs a second command and is not allowed"
            )
        buf.append(ch)
        i += 1

    if quote:
        raise ValueError(f"Unterminated {quote} quote")
    segment = "".join(buf).strip()
    if not segment:
        if pending_op is None:
            raise ValueError("Empty command")
        raise ValueError(f"Empty command in chain after '{pending_op}'")
    segments.append((segment, pending_op))
    return segments


def _validate_command_allowlist(command: str) -> tuple[bool, Optional[str]]:
    """
    Validate command against allow-list of safe operations.

    This is the primary security control. Only explicitly allowed
    commands can be executed. A command may be a chain joined by ``|`` or
    ``&&``; every command in the chain must pass on its own (#93).

    Args:
        command: Command to validate

    Returns:
        tuple: (is_safe, error_message)
    """
    try:
        chain = split_command_chain(command)
    except ValueError as e:
        return False, str(e)

    for segment, op in chain:
        ok, why = _validate_segment(segment, receives_pipe=(op == "|"))
        if not ok:
            if len(chain) > 1:
                return False, f"'{segment}': {why}"
            return False, why

    # Check for output redirection (even in safe commands)
    if ">" in command or "<" in command:
        return False, "Output/input redirection is not allowed"

    return True, None


def _validate_segment(segment: str, receives_pipe: bool = False) -> tuple[bool, Optional[str]]:
    """Check one command of a chain against the allow-list."""
    cmd_parts = segment.split()
    if not cmd_parts:
        return False, "Empty command"

    base_cmd = cmd_parts[0]

    if base_cmd not in SAFE_COMMANDS:
        return False, (
            f"Command '{base_cmd}' is not in the allow-list of safe commands. "
            f"Only read-only and safe operations are permitted in v0.1."
        )

    # Special validation for git commands
    if base_cmd == "git":
        if len(cmd_parts) < 2:
            return False, "Git command requires a subcommand"

        git_subcmd = cmd_parts[1]
        if git_subcmd not in SAFE_GIT_SUBCOMMANDS:
            return False, (
                f"Git subcommand '{git_subcmd}' is not allowed. "
                f"Only read-only git operations are permitted: {', '.join(SAFE_GIT_SUBCOMMANDS)}"
            )

    # Special validation for Python/Node (no -c flag for code execution)
    if base_cmd in ["python", "python3", "node"]:
        if "-c" in cmd_parts:
            return False, f"{base_cmd} with -c flag (code execution) is not allowed"

    if receives_pipe and base_cmd in PIPE_FORBIDDEN_RECEIVERS:
        return False, (
            f"'{base_cmd}' may not read from a pipe: it could run piped input as a program"
        )
    if receives_pipe and base_cmd in PROGRAM_FILE_TOOLS:
        # After a pipe, awk/sed may not load a program from a file at all:
        # the file could be stdin ('-', or something that becomes '-' only
        # when Bash expands it). Inline programs are fine.
        try:
            words = shlex.split(segment)
        except ValueError:
            return False, f"'{base_cmd}' arguments could not be parsed"
        if any(_loads_program_file(base_cmd, word) for word in words[1:]):
            return False, (
                f"'{base_cmd}' after a pipe may not load its program from a file"
            )

    # awk, sed, find, sort and uniq can run commands or write files through
    # their own arguments (#128); git config can set commands that later git
    # calls run (#137).
    is_git_config = base_cmd == "git" and cmd_parts[1] == "config"
    tool = "git config" if is_git_config else base_cmd
    if tool in CHECKED_TOOLS:
        try:
            words = shlex.split(segment)
        except ValueError:
            return False, f"'{tool}' arguments could not be parsed"
        why = check_tool_arguments(tool, words[1:] if is_git_config else words)
        if why:
            return False, why
        expanded = unquoted_expansion(segment)
        if expanded == "\\\n":
            return False, f"A backslash-newline isn't allowed in {tool} arguments"
        if expanded:
            return False, (
                f"'{expanded}' outside quotes could expand into options or file "
                f"names for {tool}; quote it"
            )

    return True, None


def _validate_command_blacklist(command_lower: str) -> tuple[bool, Optional[str]]:
    """
    Legacy blacklist validation for dangerous operations.

    This is defense-in-depth. The allow-list should catch most issues,
    but this provides additional protection.

    Args:
        command_lower: Lowercase command string

    Returns:
        tuple: (is_safe, error_message)
    """
    # Dangerous commands
    dangerous_patterns = [
        ("rm ", "rm"),
        ("rmdir ", "rmdir"),
        ("mkfs", "mkfs"),
        ("dd ", "dd"),
        ("fdisk", "fdisk"),
        ("chmod 777", "overly permissive chmod"),
        ("chmod -r", "recursive chmod on system paths"),
        ("chown -r", "recursive chown on system paths"),
        ("kill -9 1", "killing init process"),
        ("pkill -9", "force killing processes"),
        ("reboot", "reboot"),
        ("shutdown", "shutdown"),
        ("halt", "halt"),
        ("poweroff", "poweroff"),
        ("passwd", "passwd"),
        ("useradd", "useradd"),
        ("userdel", "userdel"),
        ("groupadd", "groupadd"),
        ("systemctl", "systemctl"),
    ]

    for pattern, description in dangerous_patterns:
        if pattern in command_lower:
            return False, f"Command contains dangerous operation: {description}"

    # Check for system path modifications
    system_paths = ["/etc/", "/sys/", "/boot/", "/dev/", "/proc/"]
    for path in system_paths:
        if path in command_lower:
            return False, f"Command attempts to access system path: {path}"

    return True, None


def format_command_output(
    explanation: str,
    command: str,
    confidence: int,
    use_colors: bool = True
) -> str:
    """
    Format command output for display to user.

    Args:
        explanation: Command explanation
        command: Bash command
        confidence: Confidence score (0-100)
        use_colors: Whether to use ANSI colors

    Returns:
        str: Formatted output for terminal display

    Example:
        >>> output = format_command_output("List files", "ls -la", 90, use_colors=False)
        >>> "Explanation:" in output
        True
    """
    if use_colors:
        # ANSI color codes
        BOLD = "\033[1m"
        GREEN = "\033[92m"
        YELLOW = "\033[93m"
        RED = "\033[91m"
        RESET = "\033[0m"
    else:
        BOLD = GREEN = YELLOW = RED = RESET = ""

    # Determine confidence color
    if confidence >= 80:
        conf_color = GREEN
    elif confidence >= 60:
        conf_color = YELLOW
    else:
        conf_color = RED

    output = []
    output.append(f"\n{BOLD}Explanation:{RESET} {explanation}")
    output.append(f"{BOLD}Command:{RESET} {GREEN}{command}{RESET}")
    output.append(f"{BOLD}Confidence:{RESET} {conf_color}{confidence}%{RESET}\n")

    return "\n".join(output)


def generate_with_retry(
    provider: Any,
    prompt: str,
    context: Optional[dict[str, Any]] = None,
    max_retries: int = 3,
    retry_prompt_suffix: str = "\n\nPlease respond with valid JSON only.",
    system_prompt: Optional[str] = None
) -> dict[str, Any]:
    """
    Generate response with automatic retry on parse failures.

    Supports both command generation and question answering modes.
    This function wraps provider.generate() with retry logic, rate limiting,
    and exponential backoff. If the LLM response cannot be parsed, it retries
    with additional instructions.

    Args:
        provider: LLM provider instance (OpenAI, Ollama, etc.)
        prompt: User's natural language request
        context: Optional context dictionary
        max_retries: Maximum number of retry attempts (default: 3)
        retry_prompt_suffix: Additional instruction added on retry
        system_prompt: Optional system prompt with JSON format instructions

    Returns:
        dict: Parsed response with explanation, confidence, and optionally command

    Raises:
        RuntimeError: If rate limit is exceeded
        ValueError: If all retry attempts fail

    Examples:
        >>> # Command mode
        >>> from hai_sh.providers import OllamaProvider
        >>> provider = OllamaProvider({"model": "llama3.2"})
        >>> result = generate_with_retry(provider, "list files")
        >>> "command" in result
        True

        >>> # Question mode
        >>> result = generate_with_retry(provider, "What does ls do?")
        >>> "command" in result
        False
    """
    import time
    from hai_sh.rate_limit import check_rate_limit

    # Check rate limit before making any API calls
    provider_name = provider.__class__.__name__
    allowed, error_msg = check_rate_limit(provider_name)
    if not allowed:
        raise RuntimeError(f"Rate limit exceeded: {error_msg}")

    last_error = None
    current_prompt = prompt

    for attempt in range(max_retries):
        try:
            # Exponential backoff between retries (not on first attempt)
            if attempt > 0:
                backoff_seconds = 2 ** attempt  # 2s, 4s, 8s
                time.sleep(backoff_seconds)

            # Generate response from LLM
            response = provider.generate(current_prompt, context, system_prompt)

            # Try to parse the response
            parsed = parse_response(response)

            # Validate the command is safe (only if command is present)
            if "command" in parsed:
                is_safe, safety_error = validate_command(parsed["command"])
                if not is_safe:
                    # Add safety context to the command response
                    parsed["safety_warning"] = safety_error

            return parsed

        except ValueError as e:
            last_error = e

            # On last attempt, try fallback extraction
            if attempt == max_retries - 1:
                try:
                    fallback = extract_fallback_response(response)
                    if fallback:
                        return fallback
                except Exception:
                    pass  # Fallback also failed, will raise original error

            # Add retry instruction for next attempt
            if attempt < max_retries - 1:
                current_prompt = prompt + retry_prompt_suffix

    # All retries failed
    raise ValueError(
        f"Failed to generate valid response after {max_retries} attempts. "
        f"Last error: {last_error}"
    )


def extract_fallback_response(response: str) -> Optional[dict[str, Any]]:
    """
    Attempt to extract command information from malformed responses.

    This is a best-effort fallback for when strict JSON parsing fails.
    It tries to extract command and explanation from common patterns.

    Args:
        response: Raw LLM response that failed JSON parsing

    Returns:
        dict: Partial response if extraction succeeds, None otherwise

    Example:
        >>> response = "I'll list files: `ls -la`"
        >>> result = extract_fallback_response(response)
        >>> result is not None
        True
    """
    # Try to find command in backticks
    command = None
    explanation = None

    # Pattern 1: Command in backticks (inline code)
    import re
    backtick_match = re.search(r'`([^`]+)`', response)
    if backtick_match:
        command = backtick_match.group(1).strip()

    # Pattern 2: Command in code block without language specifier
    code_block_match = re.search(r'```(?:\w+)?\s*\n?(.+?)\n?\s*```', response, re.DOTALL)
    if code_block_match and not command:
        command = code_block_match.group(1).strip()

    # Pattern 3: Command after "command:" or "Command:"
    command_match = re.search(r'[Cc]ommand:\s*(.+?)(?:\n|$)', response)
    if command_match and not command:
        command = command_match.group(1).strip()

    # Extract explanation (first sentence or paragraph)
    sentences = response.split('.')
    if sentences:
        explanation = sentences[0].strip() + '.'

    # Only return if we found a command
    if command:
        return {
            "explanation": explanation or "Command extracted from response",
            "command": command,
            "confidence": 50  # Lower confidence for fallback extraction
        }

    return None


def validate_response_fields(response: dict[str, Any]) -> tuple[bool, Optional[str]]:
    """
    Validate that a parsed response has all required fields with valid values.

    Args:
        response: Parsed response dictionary

    Returns:
        tuple: (is_valid, error_message)
            - is_valid: True if all fields are valid
            - error_message: None if valid, otherwise description of problem

    Example:
        >>> response = {"explanation": "test", "command": "ls", "confidence": 90}
        >>> is_valid, error = validate_response_fields(response)
        >>> is_valid
        True
    """
    # Check required fields exist
    required = ["explanation", "command", "confidence"]
    missing = [f for f in required if f not in response]
    if missing:
        return False, f"Missing required fields: {', '.join(missing)}"

    # Check field types and values
    if not isinstance(response["explanation"], str) or not response["explanation"].strip():
        return False, "Explanation must be a non-empty string"

    if not isinstance(response["command"], str) or not response["command"].strip():
        return False, "Command must be a non-empty string"

    if not isinstance(response["confidence"], (int, float)):
        return False, "Confidence must be a number"

    if not (0 <= response["confidence"] <= 100):
        return False, "Confidence must be between 0 and 100"

    return True, None


# ============================================================================
# Smart Context Injection
# ============================================================================


# Context priority order (higher priority = more likely to be kept under budget)
CONTEXT_PRIORITY = {
    "cwd": 10,           # Always included
    "git": 9,            # Very relevant for development
    "git_enhanced": 9,   # Enhanced git context
    "shell_history": 7,  # Recent commands
    "env": 6,            # Environment info
    "files": 5,          # File listing
    "memory_session": 4, # Session memory
    "memory_dir": 3,     # Directory memory
    "memory_prefs": 2,   # User preferences
}


def _estimate_tokens(text: str) -> int:
    """
    Estimate number of tokens in a string, erring on the high side.

    English prose is about 4 characters per token, but paths, flags and code,
    which make up most of hai's context, are closer to 3. Counting 3 (rounded
    up) means the prompt fits the model's window even when the guess is off.

    Args:
        text: Text to estimate tokens for

    Returns:
        int: Estimated number of tokens
    """
    if not text:
        return 0
    # Characters outside ASCII (CJK, emoji, accented letters) are often a
    # token each, or more; count them one each, and the rest at 3 per token.
    ascii_chars = len(text.encode("ascii", "ignore"))
    return -(-ascii_chars // CHARS_PER_TOKEN) + (len(text) - ascii_chars)


# ---------------------------------------------------------------- token budget

CHARS_PER_TOKEN = 3

# Context windows when the config doesn't give one. Ollama runs a model at the
# server's default window, not the model's maximum, unless the request sets
# options.num_ctx; 4096 is that default on current servers.
DEFAULT_CONTEXT_WINDOWS = {
    "ollama": 4096,
    "openai": 128_000,
    "anthropic": 200_000,
    "local": 4096,
}
# OpenAI models with less than the default 128k window ("gpt-4-0613" counts
# as "gpt-4"). Anthropic's current models all have 200k.
_OPENAI_SMALL_WINDOWS = {"gpt-4": 8192, "gpt-4-32k": 32_768, "gpt-3.5-turbo": 16_385}
DEFAULT_REPLY_TOKENS = {"ollama": 1024, "openai": 1000, "anthropic": 1000, "local": 1024}


def _provider_chain(config: dict[str, Any]) -> list[str]:
    """Providers hai may use for this query, in order."""
    return list(config.get("provider_priority") or [config.get("provider", "ollama")])


def _provider_settings(config: dict[str, Any], name: str) -> dict[str, Any]:
    """A provider's settings, or {} if the config has none or they're malformed.

    Budgeting runs before the provider validates its config, so a bad value
    here must not raise; the provider reports it, and the fallback chain
    moves on, as before.
    """
    providers = config.get("providers")
    settings = providers.get(name) if isinstance(providers, dict) else None
    return settings if isinstance(settings, dict) else {}


def _ollama_options(config: dict[str, Any]) -> dict[str, Any]:
    options = _provider_settings(config, "ollama").get("options")
    return options if isinstance(options, dict) else {}


def _positive_int(value: Any) -> Optional[int]:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _provider_window(config: dict[str, Any], name: str) -> int:
    settings = _provider_settings(config, name)
    window = None
    if name == "ollama":
        window = _positive_int(_ollama_options(config).get("num_ctx"))
    elif name == "local":
        window = _positive_int(settings.get("context_size"))
    elif name == "openai":
        model = settings.get("model")
        if isinstance(model, str):
            window = _OPENAI_SMALL_WINDOWS.get(model.split("-0")[0])
    return window or DEFAULT_CONTEXT_WINDOWS.get(name, 4096)


def _provider_reply(config: dict[str, Any], name: str) -> int:
    if name == "ollama":
        reserve = _positive_int(_ollama_options(config).get("num_predict"))
    else:
        reserve = _positive_int(_provider_settings(config, name).get("max_tokens"))
    return reserve or DEFAULT_REPLY_TOKENS.get(name, 1024)


def get_context_window(config: dict[str, Any]) -> int:
    """
    The context window, in tokens, that the prompt must fit.

    Ollama: providers.ollama.options.num_ctx, else the server default (4096).
    Local: providers.local.context_size. OpenAI and Anthropic: their models'
    windows. With a fallback chain, the smallest.
    """
    return min(_provider_window(config, name) for name in _provider_chain(config))


def get_reply_reserve(config: dict[str, Any]) -> int:
    """
    Tokens to keep free for the model's reply: Ollama's options.num_predict,
    or max_tokens for OpenAI and Anthropic (the largest in a fallback chain).
    """
    return max(_provider_reply(config, name) for name in _provider_chain(config))


def _system_overhead_tokens(config: dict[str, Any], name: str) -> int:
    """Tokens the system prompt takes for this provider, before any context."""
    text = build_system_prompt(None)
    # With format "schema", OllamaProvider appends the response schema hint.
    if name == "ollama" and _provider_settings(config, name).get("format", "schema") == "schema":
        text = f"{text.rstrip()}\n\n{RESPONSE_SCHEMA_HINT}"
    return _estimate_tokens(text)


def compute_context_budget(config: dict[str, Any], query: str = "") -> dict[str, Any]:
    """
    Work out how many tokens the context may use for this query.

    The model must hold the system prompt, the context, the query and the
    reply. The context gets what's left after the others and a safety margin
    (5% of the window, at least 64 tokens), capped by
    context.max_context_tokens. With a fallback chain this is worked out for
    each provider, since any of them may answer, and the tightest one is used.

    Returns:
        dict: window, reply_reserve, overhead_tokens and margin (of the
            provider that leaves the least room), query_tokens, budget
            (tokens for context) and overflow (True when the instructions,
            request and reply alone don't fit the window)
    """
    context_config = config.get("context") or {}
    max_tokens = context_config.get("max_context_tokens", 4000)
    query_tokens = _estimate_tokens(query)

    tightest: Optional[dict[str, Any]] = None
    for name in _provider_chain(config):
        window = _provider_window(config, name)
        candidate = {
            "window": window,
            "reply_reserve": _provider_reply(config, name),
            "overhead_tokens": _system_overhead_tokens(config, name),
            "margin": max(64, window // 20),
        }
        # Room left once the instructions, request and reply are in; the
        # margin comes off the context budget, not the overflow check.
        candidate["room"] = (
            window - candidate["reply_reserve"] - candidate["overhead_tokens"] - query_tokens
        )
        candidate["available"] = candidate["room"] - candidate["margin"]
        if tightest is None or candidate["available"] < tightest["available"]:
            tightest = candidate

    assert tightest is not None  # the chain always has at least one provider
    available = tightest.pop("available")
    room = tightest.pop("room")
    return {
        **tightest,
        "query_tokens": query_tokens,
        "budget": max(0, min(max_tokens, available)),
        "overflow": room <= 0,
    }


def budget_warnings(report: dict[str, Any], debug: bool = False) -> list[str]:
    """
    Messages about the token budget for stderr.

    An overflow (the prompt can't fit the model's window) is always reported,
    since the model would lose the start of its instructions. Trimmed context
    is normal and only reported with --debug.
    """
    if not report:
        return []
    lines = []
    if report.get("overflow"):
        lines.append(
            f"Warning: hai's instructions and your request (~{report['overhead_tokens'] + report['query_tokens']}"
            f" tokens) plus room for the reply ({report['reply_reserve']}) don't fit the model's"
            f" context window ({report['window']} tokens). Raise providers.ollama.options.num_ctx"
            " or shorten the request."
        )
    if debug:
        lines.append(
            f"Debug: context budget {report.get('used_tokens', 0)}/{report.get('budget', 0)} tokens"
            f" (window {report.get('window')}, reply {report.get('reply_reserve')},"
            f" instructions {report.get('overhead_tokens')}, request {report.get('query_tokens')})"
        )
        relevance = report.get("relevance")
        if relevance:
            if relevance.get("unsure"):
                line = "Debug: relevance: no clear need in the request, keeping all context"
                if relevance.get("dropped"):
                    line += f" but unrelated saved memory ({', '.join(relevance['dropped'])})"
                lines.append(line)
            else:
                line = f"Debug: relevance: request needs: {', '.join(relevance.get('needs', []))}"
                if relevance.get("dropped"):
                    line += f"; dropped: {', '.join(relevance['dropped'])}"
                lines.append(line)
        collection = report.get("collection") or {}
        if collection.get("timed_out"):
            lines.append(f"Debug: context sources too slow, left out: {', '.join(collection['timed_out'])}")
        if collection.get("failed"):
            lines.append(f"Debug: context sources that failed: {', '.join(collection['failed'])}")
        if report.get("truncated"):
            lines.append(f"Debug: context truncated to fit: {', '.join(report['truncated'])}")
        if report.get("dropped"):
            lines.append(f"Debug: context dropped to fit: {', '.join(report['dropped'])}")
    return lines


# Words that say nothing about which context a request needs.
_RELEVANCE_STOPWORDS = frozenset("""
    a an the and or but if of in on at to for from by with into onto over
    is are was were be been am do does did done have has had can could will
    would should shall may might must i me my mine we us our you your it its
    this that these those there here what which who whom whose when where why
    how all any some each every no not please want need show tell give get
    make let just now then than so very
""".split())

# Words showing that a request needs a context source.
QUERY_INTENTS: dict[str, frozenset] = {
    "git": frozenset("""
        git branch branches commit commits committed push pull fetch merge
        rebase stash stashes diff checkout switch repo repository staged
        unstaged untracked tag tags remote upstream origin blame changes
        changed modified conflict conflicts revert reset
    """.split()),
    "files": frozenset("""
        file files folder folders directory directories dir dirs ls list find
        delete remove rm move mv copy cp rename size sizes largest biggest
        smallest newest oldest open edit cat read count lines grep search
        zip unzip tar extract compress archive chmod permissions empty
        hidden contents
    """.split()),
    "shell_history": frozenset("""
        again last previous earlier before repeat redo undo rerun history
        same
    """.split()),
    "env": frozenset("""
        env environment variable variables path shell user username home
        version versions installed hostname alias aliases virtualenv venv
    """.split()),
}

# Context parts that follow another source's need.
_INTENT_FOR_PART = {
    "git_enhanced": "git",
    "memory_session": "shell_history",
    "memory_dir": "shell_history",
    "memory_prefs": "shell_history",
}

# Kept whatever the request says
_ALWAYS_KEPT = frozenset({"cwd", "memory_session", "memory_prefs"})

# Saved memory that an unsure request gets only when it shares words with it
_ONLY_WHEN_RELEVANT = frozenset({"memory_dir"})

# A file pattern or extension in the request (*.py, .log) means files.
_FILE_PATTERN = re.compile(r"(?:^|\s)(?:\*|\w*)\.[A-Za-z0-9]{1,5}\b")


def _relevance_words(text: str) -> set[str]:
    """Words for overlap: plain words plus dotted/pathy ones (app.py, src/x)."""
    words = set(re.findall(r"\w+", text))
    # Whitespace-separated tokens with a separator inside, found without a
    # regex that would backtrack over a long word
    for token in text.split():
        token = token.strip(".,;:!?\"'()[]{}<>")
        if re.search(r"\w[./-]\w", token):
            words.add(token)
    return {w for w in words if w not in _RELEVANCE_STOPWORDS}


def analyze_query(query: str) -> set[str]:
    """
    Which context sources a request needs, from the words it uses.

    Returns:
        set: Source names from QUERY_INTENTS ('git', 'files',
            'shell_history', 'env'); empty when nothing in the request
            points to a source, meaning hai can't tell and keeps everything
    """
    if not query:
        return set()
    words = set(re.findall(r"[a-z]+", query.lower()))
    needs = {source for source, intent in QUERY_INTENTS.items() if words & intent}
    if _FILE_PATTERN.search(query):
        needs.add("files")
    return needs


def _calculate_relevance(context: str, query: str) -> float:
    """
    Calculate relevance score between context and query.

    The share of the query's words (stopwords left out) that appear in the
    context, plus a small boost for shared domain keywords.

    Args:
        context: Context text
        query: User's query

    Returns:
        float: Relevance score between 0.0 and 1.0
    """
    if not context or not query:
        return 0.0

    context_words = _relevance_words(context.lower())
    query_words = _relevance_words(query.lower())

    if not query_words:
        return 0.0

    overlap = len(context_words & query_words)
    if overlap == 0:
        return 0.0

    relevance = overlap / len(query_words)

    # Boost for domain-specific keywords
    domain_keywords = {
        "git", "branch", "commit", "status", "diff", "push", "pull",
        "file", "directory", "folder", "path",
        "python", "node", "npm", "pip", "uv",
        "test", "build", "run", "command",
    }

    domain_overlap = len(context_words & domain_keywords & query_words)
    if domain_overlap > 0:
        relevance = min(1.0, relevance + 0.1 * domain_overlap)

    return min(1.0, relevance)


def select_relevant_parts(
    context_parts: dict[str, str],
    query: str,
    threshold: float,
) -> tuple[dict[str, str], dict[str, Any]]:
    """
    Keep the context sources the request needs.

    A source is kept if the request's words point to it (analyze_query) or
    if enough of the request's words appear in it (_calculate_relevance at or
    above threshold). When the request points nowhere, hai can't tell what
    matters, so every source is kept and the token budget decides. The
    current directory is always kept.

    Returns:
        tuple: (selected parts, info) where info has 'unsure' (bool),
            'needs' (sorted source names) and 'dropped' (part names)
    """
    needs = analyze_query(query)
    info: dict[str, Any] = {"unsure": not needs, "needs": sorted(needs), "dropped": []}
    if threshold <= 0 or not query:
        return dict(context_parts), info
    if not needs:
        # Unsure: keep everything about where the user is and what they just
        # did. Saved project commands and preferences only come along if the
        # request shares words with them.
        selected = {}
        for key, content in context_parts.items():
            if key in _ONLY_WHEN_RELEVANT and _calculate_relevance(content, query) < threshold:
                info["dropped"].append(key)
            else:
                selected[key] = content
        return selected, info

    selected = {}
    for key, content in context_parts.items():
        # The current directory, and this terminal's last few requests: a
        # follow-up ("now only the biggest one") rarely says it is one
        if key in _ALWAYS_KEPT or _INTENT_FOR_PART.get(key, key) in needs:
            selected[key] = content
        elif _calculate_relevance(content, query) >= threshold:
            selected[key] = content
        else:
            info["dropped"].append(key)
    return selected, info


def _budget_context(
    context_parts: dict[str, str],
    max_tokens: int,
    report: Optional[dict[str, Any]] = None,
) -> dict[str, str]:
    """
    Budget context parts to fit within token limit.

    Higher-priority sources (CONTEXT_PRIORITY) get the budget first. A source
    that doesn't fit is cut at a line boundary when more than 20 tokens are
    left, and otherwise left out; either way, later sources may use what's
    left.

    Args:
        context_parts: Dictionary of context key -> content
        max_tokens: Maximum tokens allowed
        report: Optional dict, filled with 'truncated' and 'dropped' part
            names and 'used_tokens'

    Returns:
        dict: Budgeted context parts
    """
    truncated: list[str] = []
    dropped: list[str] = []
    result: dict[str, str] = {}

    if context_parts and max_tokens <= 0:
        # Keep only a very short CWD line
        cwd_content = context_parts.get("cwd")
        if cwd_content is not None and _estimate_tokens(cwd_content) <= 10:
            result["cwd"] = cwd_content
        dropped = [k for k in context_parts if k not in result]
    elif context_parts:
        sorted_parts = sorted(
            context_parts.items(),
            key=lambda x: CONTEXT_PRIORITY.get(x[0], 0),
            reverse=True
        )
        remaining_tokens = max_tokens
        for key, content in sorted_parts:
            content_tokens = _estimate_tokens(content)
            if content_tokens <= remaining_tokens:
                result[key] = content
                remaining_tokens -= content_tokens
            elif key == "cwd":
                # A cut path would name a directory that doesn't exist
                dropped.append(key)
            elif remaining_tokens > 20:
                # Cut at a line boundary, leaving room for the "\n..." marker;
                # whatever the cut leaves unused stays available.
                max_chars = remaining_tokens * CHARS_PER_TOKEN - 4
                # (+1: a newline right at the limit still ends a whole line)
                if "\n" not in content[:max_chars + 1]:
                    # Not even the first line fits; half a line isn't context
                    dropped.append(key)
                    continue
                cut = content[:max_chars + 1].rsplit("\n", 1)[0] + "\n..."
                # The cut assumes ASCII; text with non-ASCII characters costs
                # more, so drop lines until it fits.
                while _estimate_tokens(cut) > remaining_tokens and "\n" in cut[:-4]:
                    cut = cut[:-4].rsplit("\n", 1)[0] + "\n..."
                if _estimate_tokens(cut) > remaining_tokens:
                    dropped.append(key)
                    continue
                result[key] = cut
                truncated.append(key)
                remaining_tokens -= _estimate_tokens(cut)
            else:
                dropped.append(key)

    if report is not None:
        report["truncated"] = truncated
        report["dropped"] = dropped
        report["used_tokens"] = sum(_estimate_tokens(v) for v in result.values())
    return result


DEFAULT_COLLECTION_TIMEOUT_MS = 500


def run_collectors(
    collectors: dict[str, Any],
    timeout: float = DEFAULT_COLLECTION_TIMEOUT_MS / 1000,
    parallel: bool = True,
) -> tuple[dict[str, str], dict[str, Any]]:
    """
    Run context collectors (name -> function returning text), side by side.

    In parallel mode each runs in a daemon thread, and hai waits at most
    `timeout` seconds in all; a source still running then is left out (a
    daemon thread doesn't keep hai from exiting, and git has its own 5 s
    limit). Sequential mode (parallel=False, or when a thread can't be
    started) runs them one after another with no time limit. A collector
    that raises is skipped. Empty results are dropped.

    Returns:
        tuple: (results, report) where report has 'timed_out' and 'failed'
            (names) and 'mode' ('parallel' or 'sequential')
    """
    report: dict[str, Any] = {"timed_out": [], "failed": [], "mode": "parallel"}
    results: dict[str, str] = {}
    outcomes: dict[str, tuple[bool, Any]] = {}

    def run(name: str, fn: Any) -> None:
        try:
            outcomes[name] = (True, fn())
        except Exception as e:  # a broken source must not break the request
            outcomes[name] = (False, e)

    started: list[tuple[str, threading.Thread]] = []
    if parallel and collectors:
        # Even a single source runs in a thread, so the time limit holds
        for name, fn in collectors.items():
            thread = threading.Thread(target=run, args=(name, fn), daemon=True, name=f"hai-{name}")
            try:
                thread.start()
            except RuntimeError:
                break  # couldn't start more threads: the rest run here
            started.append((name, thread))
    started_names = {name for name, _ in started}
    if len(started) < len(collectors):
        report["mode"] = "sequential"
        for name, fn in collectors.items():
            if name not in started_names:
                run(name, fn)
    deadline = time.monotonic() + timeout
    for name, thread in started:
        thread.join(max(0.0, deadline - time.monotonic()))
        if thread.is_alive():
            report["timed_out"].append(name)

    for name in collectors:
        if name in report["timed_out"] or name not in outcomes:
            continue
        ok, value = outcomes[name]
        if not ok:
            report["failed"].append(name)
        elif value:
            results[name] = value
    return results, report


# Providers that run on this machine. Any other provider (OpenAI, Anthropic,
# or one added later) counts as cloud.
LOCAL_PROVIDERS = frozenset({"ollama"})


def history_allowed_for(config: Optional[dict[str, Any]]) -> bool:
    """
    Whether shell history may go into the prompt for ``config["provider"]``.

    Ollama on this machine (a localhost or loopback base_url) always may.
    Cloud providers, and Ollama elsewhere, only when the user opted in with
    ``context.include_history_for_cloud`` (default off, #107):
    a text filter can't catch every secret a shell command can hold, and
    the risk is a secret leaving the machine. The credential filter still
    applies either way.
    """
    config = config or {}
    if (config.get("context") or {}).get("include_history_for_cloud", False):
        return True
    provider = config.get("provider", "ollama")
    if provider not in LOCAL_PROVIDERS:
        return False
    # Ollama counts as local only when it runs on this machine: a remote
    # base_url sends the prompt elsewhere just like a cloud provider.
    settings = (config.get("providers") or {}).get(provider) or {}
    return _is_loopback_url(settings.get("base_url") or "http://localhost:11434")


def _is_loopback_url(url: str) -> bool:
    """True if ``url`` points at this machine (localhost or a loopback IP)."""
    import ipaddress
    from urllib.parse import urlsplit

    try:
        host = urlsplit(str(url).strip()).hostname
    except ValueError:
        return False
    if not host:
        return False
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def collect_context(
    config: Optional[dict[str, Any]] = None,
    query: str = "",
    memory_manager: Optional["MemoryManager"] = None,
    report: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """
    Collect context from all enabled sources with relevance filtering and budgeting.

    This is the main entry point for smart context injection. It:
    1. Collects context from enabled sources (cwd, git, env, files, memory, history)
    2. Filters by relevance threshold
    3. Budgets to fit within token limit

    Args:
        config: Configuration dictionary with context settings
        query: User's query for relevance calculation
        memory_manager: Optional MemoryManager instance for memory context
        report: Optional dict, filled with the token budget
            (compute_context_budget) and what _budget_context trimmed, for
            budget_warnings()

    Returns:
        dict: Collected and budgeted context ready for prompt building
    """
    # Default configuration
    if config is None:
        config = {}

    context_config = config.get("context", {})

    # Extract settings with defaults
    include_history = context_config.get("include_history", True) and history_allowed_for(config)
    history_length = context_config.get("history_length", 10)
    include_env = context_config.get("include_env_vars", True)
    include_git = context_config.get("include_git_state", True)
    include_files = context_config.get("include_file_listing", False)
    include_session_memory = context_config.get("include_session_memory", False)
    include_dir_memory = context_config.get("include_directory_memory", False)
    include_preferences = context_config.get("include_preferences", True)
    relevance_threshold = context_config.get("context_relevance_threshold", 0.3)

    # File listing settings
    file_max_files = context_config.get("file_listing_max_files", 20)
    file_max_depth = context_config.get("file_listing_max_depth", 1)
    file_show_hidden = context_config.get("file_listing_show_hidden", False)

    # Collect raw context parts
    context_parts: dict[str, str] = {}

    # Always include CWD
    try:
        cwd = os.getcwd()
        context_parts["cwd"] = f"Current directory: {cwd}"
    except OSError:
        context_parts["cwd"] = "Current directory: unknown"

    # Sources that touch the disk or run git are collected side by side,
    # each skipped if it isn't done within collection_timeout_ms (#50)
    from hai_sh import context as ctx

    def collect_git() -> str:
        from hai_sh.context_cache import ContextCache, cache_key, git_fingerprint

        # Reused between runs while git's state is unchanged (#51)
        cwd_now = os.getcwd()
        cache = ContextCache(ttl_seconds=context_config.get("cache_ttl_seconds", 30))
        git_context = cache.get_or_compute(
            "git", cache_key(cwd_now), git_fingerprint(cwd_now), ctx.get_git_context_enhanced
        )
        return ctx.format_git_context_enhanced(git_context) if git_context.get("is_git_repo") else ""

    def collect_env() -> str:
        # Environment, with the shell session: variables and aliases (#40)
        session = ctx.format_shell_session(
            ctx.get_session_env_vars(
                include=context_config.get("env_include"),
                exclude=context_config.get("env_exclude"),
            ),
            ctx.get_shell_aliases() if context_config.get("include_aliases", True) else {},
            query=query,
        )
        return "\n".join(p for p in (ctx.format_env_context(ctx.get_env_context()), session) if p)

    def collect_files() -> str:
        return ctx.format_file_listing_context(ctx.get_file_listing_context(
            max_files=file_max_files,
            max_depth=file_max_depth,
            show_hidden=file_show_hidden,
            query=query or None,
            summary_top=context_config.get("summary_top", 5),
        ))

    def collect_history() -> str:
        return ctx.format_shell_history(ctx.get_shell_history(
            length=history_length,
            summary_window=context_config.get("history_summary_window", 100),
            summary_top=context_config.get("summary_top", 5),
        ))

    collectors = {}
    if include_git:
        collectors["git"] = collect_git
    if include_env:
        collectors["env"] = collect_env
    if include_files:
        collectors["files"] = collect_files
    if include_history:
        collectors["shell_history"] = collect_history
    collected, collection = run_collectors(
        collectors,
        timeout=context_config.get("collection_timeout_ms", DEFAULT_COLLECTION_TIMEOUT_MS) / 1000,
        parallel=context_config.get("parallel_collection", True),
    )
    context_parts.update(collected)
    if report is not None:
        report["collection"] = collection

    # Memory context
    memory_config = config.get("memory", {})
    memory_enabled = memory_config.get("enabled", True)

    if memory_enabled and memory_manager:
        # A memory store that fails to read is skipped, like any other source.
        for key, enabled, store in (
            ("memory_session", include_session_memory, "session"),
            ("memory_dir", include_dir_memory, "directory"),
            # Learned preferences: the user's frequent commands, everywhere
            ("memory_prefs", include_preferences
             and getattr(memory_manager, "preferences_enabled", True), "preferences"),
        ):
            if not enabled:
                continue
            try:
                text = getattr(memory_manager, store).format_for_context()
            except Exception:
                continue
            if text:
                context_parts[key] = text

    # Keep the sources the request needs (all of them when unsure)
    context_parts, relevance = select_relevant_parts(context_parts, query, relevance_threshold)
    if report is not None:
        report["relevance"] = relevance

    # Budget context: what fits beside the system prompt, query and reply
    budget = compute_context_budget(config, query)
    trim: dict[str, Any] = {}
    budgeted_parts = _budget_context(context_parts, budget["budget"], report=trim)
    if report is not None:
        report.update(budget)
        report.update(trim)

    # Convert to the format expected by build_system_prompt
    result: dict[str, Any] = {}

    if "cwd" in budgeted_parts:
        # Extract just the path
        cwd_line = budgeted_parts["cwd"]
        if ":" in cwd_line:
            result["cwd"] = cwd_line.split(":", 1)[1].strip()
        else:
            result["cwd"] = cwd_line

    if "git" in budgeted_parts:
        # Store raw formatted git context
        result["git"] = {"is_repo": True, "formatted": budgeted_parts["git"]}

    if "env" in budgeted_parts:
        result["env"] = {"formatted": budgeted_parts["env"]}

    if "files" in budgeted_parts:
        result["files"] = {"formatted": budgeted_parts["files"]}

    if "shell_history" in budgeted_parts:
        result["shell_history"] = budgeted_parts["shell_history"]

    if "memory_session" in budgeted_parts:
        result["memory_session"] = budgeted_parts["memory_session"]

    if "memory_dir" in budgeted_parts:
        result["memory_dir"] = budgeted_parts["memory_dir"]

    if "memory_prefs" in budgeted_parts:
        result["memory_prefs"] = budgeted_parts["memory_prefs"]

    return result
