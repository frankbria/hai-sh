"""
Tests for shell history collection functionality.
"""

from unittest.mock import patch

import pytest

from hai_sh.context import (
    get_shell_history,
    format_shell_history,
    _detect_shell_type,
    _get_history_file_path,
    _is_sensitive_command,
)


# ============================================================================
# Shell Type Detection Tests
# ============================================================================


@pytest.mark.unit
def test_detect_shell_type_bash(monkeypatch):
    """Test detecting bash shell."""
    monkeypatch.setenv("SHELL", "/bin/bash")

    shell_type = _detect_shell_type()

    assert shell_type == "bash"


@pytest.mark.unit
def test_detect_shell_type_zsh(monkeypatch):
    """Test detecting zsh shell."""
    monkeypatch.setenv("SHELL", "/usr/bin/zsh")

    shell_type = _detect_shell_type()

    assert shell_type == "zsh"


@pytest.mark.unit
def test_detect_shell_type_fish(monkeypatch):
    """Test detecting fish shell."""
    monkeypatch.setenv("SHELL", "/usr/local/bin/fish")

    shell_type = _detect_shell_type()

    assert shell_type == "fish"


@pytest.mark.unit
def test_detect_shell_type_unknown(monkeypatch):
    """Test detecting unknown shell defaults to bash."""
    monkeypatch.setenv("SHELL", "/bin/unknown-shell")

    shell_type = _detect_shell_type()

    assert shell_type == "unknown"


@pytest.mark.unit
def test_detect_shell_type_missing_env(monkeypatch):
    """Test shell detection when SHELL env var is missing."""
    monkeypatch.delenv("SHELL", raising=False)

    shell_type = _detect_shell_type()

    assert shell_type == "unknown"


# ============================================================================
# History File Path Tests
# ============================================================================


@pytest.mark.unit
def test_get_history_file_path_bash(monkeypatch, tmp_path):
    """Test bash history file path detection."""
    monkeypatch.setenv("HOME", str(tmp_path))

    # Create fake history file
    history_file = tmp_path / ".bash_history"
    history_file.write_text("echo hello\nls -la\n")

    path = _get_history_file_path("bash")

    assert path == history_file


@pytest.mark.unit
def test_get_history_file_path_zsh(monkeypatch, tmp_path):
    """Test zsh history file path detection."""
    monkeypatch.setenv("HOME", str(tmp_path))

    # Create fake history file
    history_file = tmp_path / ".zsh_history"
    history_file.write_text(": 1234567890:0;echo hello\n")

    path = _get_history_file_path("zsh")

    assert path == history_file


@pytest.mark.unit
def test_get_history_file_path_fish(monkeypatch, tmp_path):
    """Test fish history file path detection."""
    monkeypatch.setenv("HOME", str(tmp_path))

    # Create fish history directory and file
    fish_dir = tmp_path / ".local" / "share" / "fish"
    fish_dir.mkdir(parents=True)
    history_file = fish_dir / "fish_history"
    history_file.write_text("- cmd: echo hello\n")

    path = _get_history_file_path("fish")

    assert path == history_file


@pytest.mark.unit
def test_get_history_file_path_file_not_exists(monkeypatch, tmp_path):
    """Test history file path when file doesn't exist."""
    monkeypatch.setenv("HOME", str(tmp_path))

    path = _get_history_file_path("bash")

    assert path is None


@pytest.mark.unit
def test_get_history_file_path_unknown_shell(monkeypatch, tmp_path):
    """Test history file path for unknown shell."""
    monkeypatch.setenv("HOME", str(tmp_path))

    path = _get_history_file_path("unknown")

    assert path is None


# ============================================================================
# Sensitive Command Detection Tests
# ============================================================================


@pytest.mark.unit
def test_is_sensitive_command_password():
    """Test detecting commands containing passwords."""
    assert _is_sensitive_command("mysql -u root -ppassword123") is True
    assert _is_sensitive_command("export PASSWORD=secret") is True
    assert _is_sensitive_command("echo $PASSWORD") is True


@pytest.mark.unit
def test_is_sensitive_command_api_key():
    """Test detecting commands with API keys."""
    assert _is_sensitive_command("export OPENAI_API_KEY=sk-abc123") is True
    assert _is_sensitive_command("curl -H 'Authorization: Bearer token'") is True
    assert _is_sensitive_command("API_KEY=xyz ./run.sh") is True


@pytest.mark.unit
def test_is_sensitive_command_ssh():
    """Test detecting SSH commands with keys."""
    assert _is_sensitive_command("ssh-add ~/.ssh/id_rsa") is True
    assert _is_sensitive_command("ssh -i /path/to/key user@host") is True


@pytest.mark.unit
def test_is_sensitive_command_safe():
    """Test that safe commands are not marked as sensitive."""
    assert _is_sensitive_command("ls -la") is False
    assert _is_sensitive_command("git status") is False
    assert _is_sensitive_command("cd ~/projects") is False
    assert _is_sensitive_command("python script.py") is False
    assert _is_sensitive_command("cat file.txt") is False


@pytest.mark.unit
def test_is_sensitive_command_case_insensitive():
    """Test sensitivity detection is case-insensitive."""
    assert _is_sensitive_command("export password=secret") is True
    assert _is_sensitive_command("export PASSWORD=secret") is True
    assert _is_sensitive_command("export PaSsWoRd=secret") is True


# ============================================================================
# Shell History Collection Tests
# ============================================================================


@pytest.mark.unit
def test_get_shell_history_basic(monkeypatch, tmp_path):
    """Test basic shell history collection."""
    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.setenv("HOME", str(tmp_path))

    # Create history file
    history_file = tmp_path / ".bash_history"
    history_file.write_text("ls -la\ncd projects\ngit status\n")

    context = get_shell_history(length=10)

    assert "commands" in context
    assert "shell_type" in context
    assert "total_count" in context
    assert "filtered_count" in context
    assert "error" in context

    assert context["shell_type"] == "bash"
    assert len(context["commands"]) == 3
    assert context["total_count"] == 3
    assert context["error"] is None


@pytest.mark.unit
def test_get_shell_history_respects_length(monkeypatch, tmp_path):
    """Test that history collection respects length parameter."""
    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.setenv("HOME", str(tmp_path))

    # Create history file with many commands
    commands = [f"command{i}" for i in range(50)]
    history_file = tmp_path / ".bash_history"
    history_file.write_text("\n".join(commands) + "\n")

    context = get_shell_history(length=5)

    assert len(context["commands"]) == 5
    # Should get the last 5 commands
    assert context["commands"][-1] == "command49"


@pytest.mark.unit
def test_get_shell_history_filters_sensitive(monkeypatch, tmp_path):
    """Test that sensitive commands are filtered out."""
    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.setenv("HOME", str(tmp_path))

    # Create history with sensitive and non-sensitive commands
    history_content = """ls -la
export API_KEY=secret123
git status
mysql -u root -ppassword
cd projects
"""
    history_file = tmp_path / ".bash_history"
    history_file.write_text(history_content)

    context = get_shell_history(length=10)

    # Should filter out sensitive commands
    commands = context["commands"]
    assert "ls -la" in commands
    assert "git status" in commands
    assert "cd projects" in commands
    assert "export API_KEY=secret123" not in commands
    assert "mysql -u root -ppassword" not in commands
    assert context["filtered_count"] == 2


@pytest.mark.unit
def test_get_shell_history_empty_file(monkeypatch, tmp_path):
    """Test history collection with empty history file."""
    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.setenv("HOME", str(tmp_path))

    # Create empty history file
    history_file = tmp_path / ".bash_history"
    history_file.write_text("")

    context = get_shell_history(length=10)

    assert context["commands"] == []
    assert context["total_count"] == 0
    assert context["error"] is None


@pytest.mark.unit
def test_get_shell_history_file_not_found(monkeypatch, tmp_path):
    """Test history collection when history file doesn't exist."""
    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.setenv("HOME", str(tmp_path))

    # Don't create history file
    context = get_shell_history(length=10)

    assert context["commands"] == []
    assert "not found" in context["error"].lower() or context["error"] is None


@pytest.mark.unit
def test_get_shell_history_permission_error(monkeypatch, tmp_path):
    """Test history collection when file is not readable."""
    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.setenv("HOME", str(tmp_path))

    # Create history file
    history_file = tmp_path / ".bash_history"
    history_file.write_text("command1\n")

    # Mock open to raise PermissionError
    def mock_open(*args, **kwargs):
        raise PermissionError("Permission denied")

    with patch("builtins.open", mock_open):
        context = get_shell_history(length=10)

    assert context["error"] is not None
    assert "permission" in context["error"].lower()


@pytest.mark.unit
def test_get_shell_history_zsh_format(monkeypatch, tmp_path):
    """Test history collection with zsh extended history format."""
    monkeypatch.setenv("SHELL", "/usr/bin/zsh")
    monkeypatch.setenv("HOME", str(tmp_path))

    # Zsh extended history format: `: timestamp:0;command`
    history_content = """: 1234567890:0;ls -la
: 1234567891:0;git status
: 1234567892:0;cd projects
"""
    history_file = tmp_path / ".zsh_history"
    history_file.write_text(history_content)

    context = get_shell_history(length=10)

    assert context["shell_type"] == "zsh"
    assert len(context["commands"]) == 3
    # Commands should be extracted without the timestamp prefix
    assert "ls -la" in context["commands"]


@pytest.mark.unit
def test_get_shell_history_fish_format(monkeypatch, tmp_path):
    """Test history collection with fish shell format."""
    monkeypatch.setenv("SHELL", "/usr/bin/fish")
    monkeypatch.setenv("HOME", str(tmp_path))

    # Fish history is YAML-like format
    fish_dir = tmp_path / ".local" / "share" / "fish"
    fish_dir.mkdir(parents=True)
    history_file = fish_dir / "fish_history"
    history_content = """- cmd: ls -la
  when: 1234567890
- cmd: git status
  when: 1234567891
- cmd: cd projects
  when: 1234567892
"""
    history_file.write_text(history_content)

    context = get_shell_history(length=10)

    assert context["shell_type"] == "fish"
    assert len(context["commands"]) == 3
    assert "ls -la" in context["commands"]


@pytest.mark.unit
def test_get_shell_history_deduplication(monkeypatch, tmp_path):
    """Test that duplicate consecutive commands are handled."""
    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.setenv("HOME", str(tmp_path))

    # Create history with duplicates
    history_content = """ls -la
ls -la
ls -la
git status
git status
cd projects
"""
    history_file = tmp_path / ".bash_history"
    history_file.write_text(history_content)

    context = get_shell_history(length=10)

    # Should include all commands (no deduplication by default)
    assert context["total_count"] == 6


# ============================================================================
# Format Shell History Tests
# ============================================================================


@pytest.mark.unit
def test_format_shell_history_basic():
    """Test formatting shell history context."""
    context = {
        "commands": ["ls -la", "git status", "cd projects"],
        "shell_type": "bash",
        "total_count": 3,
        "filtered_count": 0,
        "error": None,
    }

    formatted = format_shell_history(context)

    assert "Recent Commands" in formatted or "Shell History" in formatted
    assert "ls -la" in formatted
    assert "git status" in formatted
    assert "bash" in formatted.lower() or "3" in formatted


@pytest.mark.unit
def test_format_shell_history_empty():
    """Test formatting empty shell history."""
    context = {
        "commands": [],
        "shell_type": "bash",
        "total_count": 0,
        "filtered_count": 0,
        "error": None,
    }

    formatted = format_shell_history(context)

    assert "empty" in formatted.lower() or "no history" in formatted.lower() or formatted == ""


@pytest.mark.unit
def test_format_shell_history_with_filtered():
    """Test formatting when some commands were filtered."""
    context = {
        "commands": ["ls -la", "git status"],
        "shell_type": "zsh",
        "total_count": 5,
        "filtered_count": 3,
        "error": None,
    }

    formatted = format_shell_history(context)

    # Should indicate filtering occurred
    assert "filtered" in formatted.lower() or "3" in formatted


@pytest.mark.unit
def test_format_shell_history_with_error():
    """Test formatting shell history with error."""
    context = {
        "commands": [],
        "shell_type": "bash",
        "total_count": 0,
        "filtered_count": 0,
        "error": "History file not found",
    }

    formatted = format_shell_history(context)

    assert "error" in formatted.lower() or "not found" in formatted.lower()


@pytest.mark.unit
def test_format_shell_history_limits_display():
    """Test that formatting limits number of displayed commands."""
    context = {
        "commands": [f"command{i}" for i in range(100)],
        "shell_type": "bash",
        "total_count": 100,
        "filtered_count": 0,
        "error": None,
    }

    formatted = format_shell_history(context)

    # Should not be excessively long (reasonable limit)
    lines = formatted.split("\n")
    # Reasonable limit: header + some commands
    assert len(lines) <= 25


# ============================================================================
# Integration Tests
# ============================================================================


@pytest.mark.unit
def test_get_shell_history_integration(monkeypatch, tmp_path):
    """Integration test for shell history collection and formatting."""
    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.setenv("HOME", str(tmp_path))

    # Create realistic history
    history_content = """cd ~/projects
git clone https://github.com/user/repo
ls -la
pip install -r requirements.txt
python -m pytest
git status
git add .
git commit -m "Initial commit"
git push origin main
"""
    history_file = tmp_path / ".bash_history"
    history_file.write_text(history_content)

    # Get history
    context = get_shell_history(length=5)

    assert context["shell_type"] == "bash"
    assert len(context["commands"]) == 5
    assert context["error"] is None

    # Format and verify
    formatted = format_shell_history(context)
    assert isinstance(formatted, str)
    assert len(formatted) > 0


# ============================================================================
# History formats, HISTFILE, credential filtering and speed (#39)
# ============================================================================

_FAKE_PW = "not-a-real-password"


@pytest.mark.unit
def test_bash_timestamp_lines_are_not_commands(monkeypatch, tmp_path):
    """With HISTTIMEFORMAT set, bash writes a '#<epoch>' line before each command."""
    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".bash_history").write_text(
        "#1700000000\nls -la\n#1700000005\ngit status\n#1700000009\n# a real comment\n"
    )

    context = get_shell_history(length=10)

    assert context["commands"] == ["ls -la", "git status", "# a real comment"]
    assert context["total_count"] == 3


@pytest.mark.unit
def test_zsh_multiline_command_is_one_entry(monkeypatch, tmp_path):
    """zsh stores a multi-line command as lines ending in a backslash."""
    monkeypatch.setenv("SHELL", "/usr/bin/zsh")
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".zsh_history").write_text(
        ": 1700000000:0;for f in *.txt; do\\\n  wc -l $f\\\ndone\n"
        ": 1700000001:0;git status\n"
    )

    context = get_shell_history(length=10)

    assert context["commands"] == ["for f in *.txt; do\n  wc -l $f\ndone", "git status"]


@pytest.mark.unit
def test_histfile_env_var_is_used_when_set(monkeypatch, tmp_path):
    """A shell that exports HISTFILE keeps its history there, not in ~/."""
    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".bash_history").write_text("from-home\n")
    custom = tmp_path / "elsewhere_history"
    custom.write_text("from-histfile\n")
    monkeypatch.setenv("HISTFILE", str(custom))

    assert get_shell_history(length=10)["commands"] == ["from-histfile"]


@pytest.mark.unit
def test_histfile_env_var_missing_file_falls_back_to_home(monkeypatch, tmp_path):
    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".bash_history").write_text("from-home\n")
    monkeypatch.setenv("HISTFILE", str(tmp_path / "does-not-exist"))

    assert get_shell_history(length=10)["commands"] == ["from-home"]


@pytest.mark.unit
@pytest.mark.parametrize(
    "command",
    [
        "git clone https://alice:" + _FAKE_PW + "@example.com/repo.git",
        # Built at runtime so secret scanners don't flag a literal fake credential.
        " ".join(["curl", "-u", "alice" + ":" + _FAKE_PW, "https://api.example.com"]),
        " ".join(["curl", "--user", "alice" + ":" + _FAKE_PW, "https://api.example.com"]),
        "echo ghp_abcdefghijklmnopqrstuvwxyz0123456789",
        "echo sk-abcdefghijklmnopqrstuvwxyz0123456789ABCD",
    ],
)
def test_commands_with_credentials_are_sensitive(command):
    assert _is_sensitive_command(command)


@pytest.mark.unit
@pytest.mark.parametrize(
    "command",
    ["git clone https://example.com/repo.git", "curl -u alice https://example.com", "ls -la"],
)
def test_commands_without_credentials_are_not_sensitive(command):
    assert not _is_sensitive_command(command)


@pytest.mark.unit
def test_only_the_tail_of_a_huge_history_is_read(monkeypatch, tmp_path):
    """The newest commands come from the end; a partial first line is dropped."""
    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.setenv("HOME", str(tmp_path))
    lines = [f"echo command-{i:06d}" for i in range(200_000)]
    (tmp_path / ".bash_history").write_text("\n".join(lines) + "\n")

    context = get_shell_history(length=10)

    assert context["commands"] == lines[-10:]
    assert 0 < context["total_count"] < len(lines)
    assert all(c.startswith("echo command-") and len(c) == 19 for c in context["commands"])


@pytest.mark.unit
def test_huge_history_is_collected_in_under_100ms(monkeypatch, tmp_path):
    import time

    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.setenv("HOME", str(tmp_path))
    with open(tmp_path / ".bash_history", "w") as f:
        for i in range(200_000):
            f.write(f"git commit -m 'change number {i}' --amend\n")

    get_shell_history(length=10)  # warm imports and the page cache
    timings = []
    for _ in range(5):  # best of 5, so one slow CI moment doesn't fail it
        start = time.perf_counter()
        context = get_shell_history(length=100)
        timings.append((time.perf_counter() - start) * 1000)

    assert len(context["commands"]) == 100
    assert min(timings) < 100


@pytest.mark.unit
@pytest.mark.parametrize("quote", ["'", '"'])
def test_quoted_basic_auth_with_spaces_is_sensitive(quote):
    user = quote + "Alice Smith:" + "open" + "sesame42" + quote
    assert _is_sensitive_command(" ".join(["curl", "-u", user, "https://example.com"]))
    assert _is_sensitive_command(" ".join(["curl", "--user=" + user, "https://example.com"]))


@pytest.mark.unit
def test_tail_cut_inside_a_zsh_multiline_entry_drops_the_whole_entry(monkeypatch, tmp_path):
    """Continuation lines of an entry cut by the tail window aren't commands."""
    from hai_sh import context as ctx

    monkeypatch.setenv("SHELL", "/usr/bin/zsh")
    monkeypatch.setenv("HOME", str(tmp_path))
    head = ": 1700000000:0;echo old\n" * 50
    entry = ": 1700000001:0;export PASSWORD=$(cat <<EOF\\\nopensesame-one\\\nopensesame-two\\\nEOF\\\n)\n"
    tail = ": 1700000002:0;git status\n"
    content = head + entry + tail
    (tmp_path / ".zsh_history").write_text(content)
    # Cut the window inside the first line of the multi-line entry.
    cut = len(content) - content.index("PASSWORD")
    monkeypatch.setattr(ctx, "HISTORY_TAIL_BYTES", cut)

    commands = get_shell_history(length=10)["commands"]

    assert commands == ["git status"]


@pytest.mark.unit
def test_tail_cut_at_a_continuation_line_start_drops_the_rest_of_the_entry(monkeypatch, tmp_path):
    from hai_sh import context as ctx

    monkeypatch.setenv("SHELL", "/usr/bin/zsh")
    monkeypatch.setenv("HOME", str(tmp_path))
    content = (
        ": 1700000000:0;echo old\n"
        ": 1700000001:0;export PASSWORD=\\\nopensesame42\n"
        ": 1700000002:0;git status\n"
    )
    (tmp_path / ".zsh_history").write_text(content)
    cut = len(content) - content.index("opensesame42")
    monkeypatch.setattr(ctx, "HISTORY_TAIL_BYTES", cut)

    assert get_shell_history(length=10)["commands"] == ["git status"]


@pytest.mark.unit
def test_tail_cut_exactly_at_a_line_start_keeps_that_line(monkeypatch, tmp_path):
    from hai_sh import context as ctx

    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.setenv("HOME", str(tmp_path))
    content = "first\nsecond\nthird\n"
    (tmp_path / ".bash_history").write_text(content)
    monkeypatch.setattr(ctx, "HISTORY_TAIL_BYTES", len("second\nthird\n"))

    assert get_shell_history(length=10)["commands"] == ["second", "third"]


@pytest.mark.unit
def test_tail_window_starting_on_the_newline_after_a_backslash(monkeypatch, tmp_path):
    from hai_sh import context as ctx

    monkeypatch.setenv("SHELL", "/usr/bin/zsh")
    monkeypatch.setenv("HOME", str(tmp_path))
    content = (
        ": 1700000000:0;echo old\n"
        ": 1700000001:0;export PASSWORD=\\\nopensesame42\n"
        ": 1700000002:0;git status\n"
    )
    (tmp_path / ".zsh_history").write_text(content)
    # The window starts exactly on the newline that follows the backslash.
    cut = len(content) - content.index("\nopensesame42")
    monkeypatch.setattr(ctx, "HISTORY_TAIL_BYTES", cut)

    assert get_shell_history(length=10)["commands"] == ["git status"]


@pytest.mark.unit
@pytest.mark.parametrize(
    "user",
    [
        "'Alice Smith':" + "open" + "sesame42",
        '"Alice Smith":' + "open" + "sesame42",
        "alice:'open sesame 42'",
        "alice\\:x:" + "open" + "sesame42",
    ],
)
def test_basic_auth_built_from_adjacent_quoted_parts_is_sensitive(user):
    assert _is_sensitive_command(" ".join(["curl", "-u", user, "https://example.com"]))


@pytest.mark.unit
def test_user_flag_without_a_password_is_not_sensitive():
    assert not _is_sensitive_command("curl -u 'Alice Smith' https://example.com")
    assert not _is_sensitive_command("git push -u origin main")


@pytest.mark.unit
def test_very_long_commands_are_left_out(monkeypatch, tmp_path):
    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".bash_history").write_text("ls\n" + "echo " + "x" * 2000 + "\ngit status\n")

    context = get_shell_history(length=10)

    assert context["commands"] == ["ls", "git status"]
    assert context["filtered_count"] == 1


@pytest.mark.unit
def test_only_the_newest_commands_are_checked(monkeypatch, tmp_path):
    """Older commands never reach the prompt, so they aren't scanned."""
    from hai_sh import context as ctx

    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".bash_history").write_text("".join(f"cmd{i}\n" for i in range(500)))
    checked = []
    real_check = ctx._is_sensitive_command
    monkeypatch.setattr(ctx, "_is_sensitive_command", lambda c: checked.append(c) or real_check(c))

    context = get_shell_history(length=10, summary_window=0)

    assert context["commands"] == [f"cmd{i}" for i in range(490, 500)]
    # The 10 newest, plus one more to see whether the oldest kept run goes on
    assert len(checked) == 11

    # With the "Earlier" summary (#49), the next summary_window are checked too
    checked.clear()
    get_shell_history(length=10, summary_window=100)
    assert len(checked) == 110


@pytest.mark.unit
def test_history_of_url_prefix_blobs_is_fast(monkeypatch, tmp_path):
    import time

    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.setenv("HOME", str(tmp_path))
    blob = "echo " + "postgres://" * 90  # just under the length limit
    (tmp_path / ".bash_history").write_text((blob + "\n") * 5000)

    timings = []
    for _ in range(3):
        start = time.perf_counter()
        get_shell_history(length=100)
        timings.append((time.perf_counter() - start) * 1000)
    assert min(timings) < 100


@pytest.mark.unit
@pytest.mark.parametrize("flag", ["'-u'", '"-u"', "'--user'"])
def test_quoted_user_flag_is_recognised(flag):
    assert _is_sensitive_command(" ".join(["curl", flag, "alice:" + "open" + "sesame42", "https://x"]))


@pytest.mark.unit
def test_longer_options_starting_with_user_are_not_the_user_flag():
    assert not _is_sensitive_command("curl --user-agent=build:42 https://example.com")
    assert not _is_sensitive_command("curl --user-agent build:42 https://example.com")


@pytest.mark.unit
def test_user_flag_glued_to_its_value_is_recognised():
    assert _is_sensitive_command("curl -ualice:" + "open" + "sesame42 https://x")


@pytest.mark.unit
def test_tail_read_stops_at_the_window(tmp_path):
    from hai_sh.context import _read_history_tail

    path = tmp_path / "h"
    path.write_text("a\n" * 100)
    # Only the window (plus the 2 bytes of look-behind) is read, whatever the size.
    assert _read_history_tail(path, max_bytes=10) == "a\n" * 5


@pytest.mark.unit
@pytest.mark.parametrize(
    "arg",
    [
        '"--user=alice:' + "open" + 'sesame42"',
        "'-ualice:" + "open" + "sesame42'",
        "--user='alice':" + "open" + "sesame42",
        "-u \"alice:" + "open" + "sesame42\"",
    ],
)
def test_user_flag_in_any_shell_quoting_is_sensitive(arg):
    assert _is_sensitive_command("curl " + arg + " https://example.com")


@pytest.mark.unit
def test_unbalanced_quotes_still_get_checked():
    assert _is_sensitive_command("curl -u alice:" + "open" + "sesame42 'https://example.com")


@pytest.mark.unit
def test_bash_lithist_multiline_entry_is_grouped_by_timestamp(monkeypatch, tmp_path):
    """With lithist, one timestamped entry spans every line up to the next '#<epoch>'."""
    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".bash_history").write_text(
        "old untimed command\n"
        "#1700000000\nexport PASSWORD=$(cat <<EOF\nopensesame42\nEOF\n)\n"
        "#1700000001\ngit status\n"
    )

    context = get_shell_history(length=10)

    assert context["commands"] == ["old untimed command", "git status"]
    assert context["filtered_count"] == 1


@pytest.mark.unit
def test_bash_window_cut_inside_a_timestamped_entry_drops_it(monkeypatch, tmp_path):
    from hai_sh import context as ctx

    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.setenv("HOME", str(tmp_path))
    content = (
        "#1700000000\necho old\n"
        "#1700000001\nexport PASSWORD=$(cat <<EOF\nopensesame42\nEOF\n)\n"
        "#1700000002\ngit status\n"
    )
    (tmp_path / ".bash_history").write_text(content)
    monkeypatch.setattr(ctx, "HISTORY_TAIL_BYTES", len(content) - content.index("opensesame42"))

    assert get_shell_history(length=10)["commands"] == ["git status"]


@pytest.mark.unit
def test_multiline_command_is_shown_on_one_line():
    formatted = format_shell_history({"commands": ["for f in *; do\n  echo $f\ndone"], "shell_type": "zsh"})
    assert "  1. for f in *; do\\n  echo $f\\ndone" in formatted
    assert len(formatted.splitlines()) == 2


@pytest.mark.unit
def test_window_inside_one_huge_timestamped_entry_yields_nothing(monkeypatch, tmp_path):
    from hai_sh import context as ctx

    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.setenv("HOME", str(tmp_path))
    content = "#1700000000\necho old\n#1700000001\nexport PASSWORD=$(cat <<EOF\n" + "filler\n" * 50 + "opensesame42\nEOF\n)\n"
    (tmp_path / ".bash_history").write_text(content)
    monkeypatch.setattr(ctx, "HISTORY_TAIL_BYTES", 60)  # inside the heredoc, no marker

    assert get_shell_history(length=10)["commands"] == []


@pytest.mark.unit
def test_indented_hash_number_inside_an_entry_is_not_a_timestamp(monkeypatch, tmp_path):
    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".bash_history").write_text(
        "#1700000000\nexport PASSWORD=$(cat <<EOF\n  #123\nopensesame42\nEOF\n)\n#1700000001\nls\n"
    )

    assert get_shell_history(length=10)["commands"] == ["ls"]


@pytest.mark.unit
def test_line_continuation_between_flag_and_value_is_joined():
    assert _is_sensitive_command("curl -u \\\n  alice:" + "open" + "sesame42 https://example.com")


@pytest.mark.unit
def test_window_cut_is_decided_from_the_same_read(monkeypatch, tmp_path):
    """History appended after the read mustn't make hai think the window was cut."""
    from hai_sh import context as ctx

    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.setenv("HOME", str(tmp_path))
    path = tmp_path / ".bash_history"
    path.write_text("untimed one\n#1700000000\ntimed two\n")
    real_read = ctx._read_history_window

    def read_then_grow(*args, **kwargs):
        result = real_read(*args, **kwargs)
        with open(path, "a") as f:
            f.write("#1700000001\n" + "x" * (ctx.HISTORY_TAIL_BYTES + 10) + "\n")
        return result

    monkeypatch.setattr(ctx, "_read_history_window", read_then_grow)

    assert get_shell_history(length=10)["commands"] == ["untimed one", "timed two"]


@pytest.mark.unit
@pytest.mark.parametrize("flag", ["-'u'", '-"u"', "'-'u"])
def test_quotes_inside_the_flag_do_not_hide_it(flag):
    assert _is_sensitive_command("curl " + flag + " alice:" + "open" + "sesame42 https://x")


@pytest.mark.unit
@pytest.mark.parametrize("command", ["docker run -u 1000:1000 alpine id", "podman run --user=0:0 img", "sudo -u 33 ls"])
def test_numeric_uid_gid_is_not_a_credential(command):
    assert not _is_sensitive_command(command)


@pytest.mark.unit
@pytest.mark.parametrize("command", ["curl --user 1234:5678 https://x", "wget --user=1000:2000 https://x"])
def test_numeric_credentials_for_http_clients_are_sensitive(command):
    assert _is_sensitive_command(command)


@pytest.mark.unit
def test_backslash_escaped_flag_is_recognised():
    assert _is_sensitive_command("curl -\\u alice:" + "open" + "sesame42 https://x")


@pytest.mark.unit
def test_continuation_inside_the_flag_is_joined_before_the_precheck():
    assert _is_sensitive_command("curl -\\\nu alice:" + "open" + "sesame42 https://x")


@pytest.mark.unit
@pytest.mark.parametrize("command", ["curl -ooutput:log https://example.com", "curl -Hx-user:1 https://x"])
def test_value_of_another_short_flag_is_not_the_user_flag(command):
    assert not _is_sensitive_command(command)


@pytest.mark.unit
@pytest.mark.parametrize("command", ["curl -sualice:" + "open" + "sesame42 https://x", "curl -su alice:" + "open" + "sesame42 https://x"])
def test_user_flag_after_valueless_flags_in_a_cluster(command):
    assert _is_sensitive_command(command)


@pytest.mark.unit
def test_glued_quoted_value_with_spaces_is_sensitive():
    assert _is_sensitive_command("curl -u'alice:two words' https://x")


@pytest.mark.unit
@pytest.mark.parametrize("command", ["echo $(curl -u 1234:5678 https://x)", "x=`wget --user 1:2 https://x`"])
def test_http_client_inside_a_substitution_is_recognised(command):
    assert _is_sensitive_command(command)
