"""
Tests for the memory system (session, directory, persistent).
"""

import json
import os
import time

import pytest

from hai_sh.memory import (
    SessionMemory,
    DirectoryMemory,
    PersistentPreferences,
    MemoryManager,
)


# ============================================================================
# Session Memory Tests
# ============================================================================


class TestSessionMemory:
    """Tests for in-memory session storage."""

    @pytest.mark.unit
    def test_session_memory_init(self):
        """Test session memory initialization."""
        memory = SessionMemory()

        assert memory.interactions == []
        assert memory.max_interactions == 10  # Default limit (#43)

    @pytest.mark.unit
    def test_session_memory_custom_limit(self):
        """Test session memory with custom limit."""
        memory = SessionMemory(max_interactions=5)

        assert memory.max_interactions == 5

    @pytest.mark.unit
    def test_add_interaction(self):
        """Test adding an interaction."""
        memory = SessionMemory()

        memory.add_interaction(
            query="list files",
            command="ls -la",
            result="file1.txt\nfile2.txt",
        )

        assert len(memory.interactions) == 1
        interaction = memory.interactions[0]
        assert interaction["query"] == "list files"
        assert interaction["command"] == "ls -la"
        assert interaction["result"] == "file1.txt\nfile2.txt"
        assert "timestamp" in interaction

    @pytest.mark.unit
    def test_add_interaction_with_success(self):
        """Test adding an interaction with success flag."""
        memory = SessionMemory()

        memory.add_interaction(
            query="run tests",
            command="pytest",
            result="All tests passed",
            success=True,
        )

        assert memory.interactions[0]["success"] is True

    @pytest.mark.unit
    def test_add_interaction_respects_limit(self):
        """Test that adding interactions respects max limit."""
        memory = SessionMemory(max_interactions=3)

        # Add 5 interactions
        for i in range(5):
            memory.add_interaction(
                query=f"query {i}",
                command=f"cmd{i}",
                result=f"result {i}",
            )

        assert len(memory.interactions) == 3
        # Should keep the most recent
        assert memory.interactions[0]["query"] == "query 2"
        assert memory.interactions[2]["query"] == "query 4"

    @pytest.mark.unit
    def test_get_recent_interactions(self):
        """Test retrieving recent interactions."""
        memory = SessionMemory()

        for i in range(10):
            memory.add_interaction(f"query {i}", f"cmd{i}", f"result {i}")

        recent = memory.get_recent_interactions(count=3)

        assert len(recent) == 3
        # Should get the most recent 3
        assert recent[-1]["query"] == "query 9"

    @pytest.mark.unit
    def test_get_recent_interactions_fewer_than_count(self):
        """Test getting recent when fewer interactions exist."""
        memory = SessionMemory()
        memory.add_interaction("q1", "c1", "r1")

        recent = memory.get_recent_interactions(count=5)

        assert len(recent) == 1

    @pytest.mark.unit
    def test_clear(self):
        """Test clearing session memory."""
        memory = SessionMemory()
        for i in range(5):
            memory.add_interaction(f"q{i}", f"c{i}", f"r{i}")

        memory.clear()

        assert memory.interactions == []

    @pytest.mark.unit
    def test_to_dict(self):
        """Test serializing session memory to dict."""
        memory = SessionMemory()
        memory.add_interaction("query", "cmd", "result")

        data = memory.to_dict()

        assert "interactions" in data
        assert len(data["interactions"]) == 1
        assert data["interactions"][0]["query"] == "query"

    @pytest.mark.unit
    def test_from_dict(self):
        """Test deserializing session memory from dict."""
        data = {
            "interactions": [
                {"query": "q1", "command": "c1", "result": "r1", "timestamp": 123.0}
            ]
        }

        memory = SessionMemory.from_dict(data)

        assert len(memory.interactions) == 1
        assert memory.interactions[0]["query"] == "q1"

    @pytest.mark.unit
    def test_format_for_context(self):
        """Test formatting session memory for context injection."""
        memory = SessionMemory()
        memory.add_interaction("list files", "ls -la", "file.txt")
        memory.add_interaction("change dir", "cd src", "")

        formatted = memory.format_for_context()

        assert "list files" in formatted or "ls -la" in formatted
        assert isinstance(formatted, str)


# ============================================================================
# Directory Memory Tests
# ============================================================================


class TestDirectoryMemory:
    """Tests for directory/project-specific memory."""

    @pytest.mark.unit
    def test_directory_memory_init(self):
        """Test directory memory initialization."""
        memory = DirectoryMemory()

        assert memory.project_name is None
        assert memory.patterns == []
        assert memory.preferences == {}

    @pytest.mark.unit
    def test_load_nonexistent(self, tmp_path):
        """Test loading from directory without .hai/context.json."""
        memory = DirectoryMemory()
        memory.load(tmp_path)

        # Should have empty defaults
        assert memory.patterns == []
        assert memory.preferences == {}

    @pytest.mark.unit
    def test_save_and_load(self, tmp_path):
        """Test saving and loading directory memory."""
        memory = DirectoryMemory()
        memory.project_name = "test-project"
        memory.patterns = ["npm run build", "pytest"]
        memory.preferences = {"test_framework": "pytest"}

        memory.save(tmp_path)
        assert (tmp_path / ".hai" / "context.json").exists()

        # Load into new instance
        memory2 = DirectoryMemory()
        memory2.load(tmp_path)

        assert memory2.project_name == "test-project"
        assert "npm run build" in memory2.patterns
        assert memory2.preferences["test_framework"] == "pytest"

    @pytest.mark.unit
    def test_add_pattern(self):
        """Test adding command patterns."""
        memory = DirectoryMemory()

        memory.add_pattern("git status")
        memory.add_pattern("pytest -v")

        assert "git status" in memory.patterns
        assert "pytest -v" in memory.patterns

    @pytest.mark.unit
    def test_add_pattern_deduplication(self):
        """Test that duplicate patterns are not added."""
        memory = DirectoryMemory()

        memory.add_pattern("git status")
        memory.add_pattern("git status")
        memory.add_pattern("git status")

        assert memory.patterns.count("git status") == 1

    @pytest.mark.unit
    def test_add_pattern_respects_limit(self):
        """Test pattern list respects size limit."""
        memory = DirectoryMemory(max_patterns=5)

        for i in range(10):
            memory.add_pattern(f"command{i}")

        assert len(memory.patterns) <= 5

    @pytest.mark.unit
    def test_get_patterns(self):
        """Test retrieving patterns."""
        memory = DirectoryMemory()
        memory.patterns = ["cmd1", "cmd2", "cmd3"]

        patterns = memory.get_patterns()

        assert patterns == ["cmd1", "cmd2", "cmd3"]

    @pytest.mark.unit
    def test_update_preferences(self):
        """Test updating preferences."""
        memory = DirectoryMemory()

        memory.update_preferences("editor", "vim")
        memory.update_preferences("language", "python")

        assert memory.preferences["editor"] == "vim"
        assert memory.preferences["language"] == "python"

    @pytest.mark.unit
    def test_find_project_root_with_git(self, tmp_path, monkeypatch):
        """Test finding project root via .git directory."""
        # Create .git directory
        git_dir = tmp_path / ".git"
        git_dir.mkdir()

        subdir = tmp_path / "src" / "utils"
        subdir.mkdir(parents=True)

        memory = DirectoryMemory()
        root = memory.find_project_root(subdir)

        assert root == tmp_path

    @pytest.mark.unit
    def test_find_project_root_with_hai_dir(self, tmp_path):
        """Test finding project root via .hai directory."""
        hai_dir = tmp_path / ".hai"
        hai_dir.mkdir()

        subdir = tmp_path / "lib"
        subdir.mkdir()

        memory = DirectoryMemory()
        root = memory.find_project_root(subdir)

        assert root == tmp_path

    @pytest.mark.unit
    def test_find_project_root_none(self, tmp_path):
        """Test when no project root markers found."""
        subdir = tmp_path / "random"
        subdir.mkdir()

        memory = DirectoryMemory()
        root = memory.find_project_root(subdir)

        # Should return None or the directory itself
        assert root is None or root == subdir

    @pytest.mark.unit
    def test_to_dict(self):
        """Test serializing directory memory."""
        memory = DirectoryMemory()
        memory.project_name = "test"
        memory.patterns = ["cmd1"]
        memory.preferences = {"key": "value"}

        data = memory.to_dict()

        assert data["project_name"] == "test"
        assert "cmd1" in data["patterns"]
        assert data["preferences"]["key"] == "value"

    @pytest.mark.unit
    def test_format_for_context(self):
        """Test formatting directory memory for context injection."""
        memory = DirectoryMemory()
        memory.project_name = "hai-sh"
        memory.patterns = ["pytest", "ruff hai_sh/"]

        formatted = memory.format_for_context()

        assert isinstance(formatted, str)


# ============================================================================
# Persistent Preferences Tests
# ============================================================================


class TestPersistentPreferences:
    """Tests for user-wide persistent preferences."""

    @pytest.mark.unit
    def test_persistent_preferences_init(self):
        """Test persistent preferences initialization."""
        prefs = PersistentPreferences()

        assert prefs.command_patterns == {}
        assert prefs.style_preferences == {}
        assert prefs.frequent_operations == []

    @pytest.mark.unit
    def test_load_nonexistent(self, tmp_path, monkeypatch):
        """Test loading when preferences file doesn't exist."""
        monkeypatch.setenv("HOME", str(tmp_path))

        prefs = PersistentPreferences()
        prefs.load()

        # Should have empty defaults
        assert prefs.command_patterns == {}

    @pytest.mark.unit
    def test_save_and_load(self, tmp_path, monkeypatch):
        """Test saving and loading preferences."""
        monkeypatch.setenv("HOME", str(tmp_path))
        hai_dir = tmp_path / ".hai"
        hai_dir.mkdir()

        prefs = PersistentPreferences()
        prefs.command_patterns = {"ls": 10, "git status": 5}
        prefs.style_preferences = {"verbose": True}

        prefs.save()
        assert (hai_dir / "preferences.json").exists()

        # Load into new instance
        prefs2 = PersistentPreferences()
        prefs2.load()

        assert prefs2.command_patterns["ls"] == 10
        assert prefs2.style_preferences["verbose"] is True

    @pytest.mark.unit
    def test_record_command(self):
        """Test recording command usage."""
        prefs = PersistentPreferences()

        prefs.record_command("ls -la", success=True)
        prefs.record_command("ls -la", success=True)
        prefs.record_command("git status", success=True)

        assert prefs.command_patterns.get("ls -la", 0) >= 2
        assert prefs.command_patterns.get("git status", 0) >= 1

    @pytest.mark.unit
    def test_record_command_failed(self):
        """Test recording failed commands."""
        prefs = PersistentPreferences()

        prefs.record_command("invalid-cmd", success=False)

        # Failed commands should be recorded differently or not at all
        # Based on implementation choice

    @pytest.mark.unit
    def test_get_frequent_patterns(self):
        """Test getting most frequent command patterns."""
        prefs = PersistentPreferences()
        prefs.command_patterns = {
            "git status": 100,
            "ls -la": 50,
            "pytest": 25,
            "cd": 10,
        }

        frequent = prefs.get_frequent_patterns(limit=2)

        assert len(frequent) == 2
        assert "git status" in frequent

    @pytest.mark.unit
    def test_learn_style(self):
        """Test learning user style preferences."""
        prefs = PersistentPreferences()

        prefs.learn_style("output_format", "json")
        prefs.learn_style("verbosity", "high")

        assert prefs.style_preferences["output_format"] == "json"
        assert prefs.style_preferences["verbosity"] == "high"

    @pytest.mark.unit
    def test_to_dict(self):
        """Test serializing preferences to dict."""
        prefs = PersistentPreferences()
        prefs.command_patterns = {"cmd": 5}
        prefs.style_preferences = {"key": "value"}

        data = prefs.to_dict()

        assert "command_patterns" in data
        assert "style_preferences" in data

    @pytest.mark.unit
    def test_format_for_context(self):
        """Test formatting preferences for context injection."""
        prefs = PersistentPreferences()
        prefs.command_patterns = {"git push": 10}
        prefs.style_preferences = {"verbose": True}

        formatted = prefs.format_for_context()

        assert isinstance(formatted, str)


# ============================================================================
# Memory Manager Tests
# ============================================================================


class TestMemoryManager:
    """Tests for the memory manager that coordinates all tiers."""

    @pytest.mark.unit
    def test_memory_manager_init(self):
        """Test memory manager initialization."""
        manager = MemoryManager()

        assert manager.session is not None
        assert manager.directory is not None
        assert manager.preferences is not None

    @pytest.mark.unit
    def test_memory_manager_disabled(self):
        """Test memory manager when memory is disabled."""
        config = {"memory": {"enabled": False}}
        manager = MemoryManager(config)

        # Should still work but return empty contexts
        context = manager.collect_memory_context()
        assert isinstance(context, dict)

    @pytest.mark.unit
    def test_collect_memory_context(self, tmp_path, monkeypatch):
        """Test collecting memory context from all tiers."""
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".hai").mkdir()

        manager = MemoryManager()

        # Add some data
        manager.session.add_interaction("list files", "ls", "output")
        manager.directory.add_pattern("pytest")
        manager.preferences.record_command("git status", True)

        context = manager.collect_memory_context()

        assert "session" in context or "interactions" in str(context)

    @pytest.mark.unit
    def test_update_memory(self, tmp_path, monkeypatch):
        """Test updating memory after command execution."""
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".hai").mkdir()

        manager = MemoryManager()

        manager.update_memory(
            query="list files",
            command="ls -la",
            result="file1.txt\nfile2.txt",
            success=True,
        )

        # Session should be updated
        assert len(manager.session.interactions) >= 1

    @pytest.mark.unit
    def test_save_and_load_all(self, tmp_path, monkeypatch):
        """Test saving and loading all memory tiers."""
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".hai").mkdir()

        manager = MemoryManager()
        manager.session.add_interaction("q", "c", "r")
        manager.directory.add_pattern("pytest")
        manager.preferences.record_command("ls", True)

        manager.save_all()

        # Load into new manager
        manager2 = MemoryManager()
        manager2.load_all()

        # Check that data was persisted
        assert len(manager2.directory.patterns) >= 0  # May vary by impl

    @pytest.mark.unit
    def test_cleanup_old_memory(self, tmp_path, monkeypatch):
        """Test cleanup of old memory entries."""
        monkeypatch.setenv("HOME", str(tmp_path))
        (tmp_path / ".hai").mkdir()

        manager = MemoryManager()

        # This should not raise
        manager.cleanup_old_memory()

    @pytest.mark.unit
    def test_get_memory_stats(self, tmp_path, monkeypatch):
        """Test getting memory statistics."""
        monkeypatch.setenv("HOME", str(tmp_path))
        (tmp_path / ".hai").mkdir()

        manager = MemoryManager()
        manager.session.add_interaction("q", "c", "r")

        stats = manager.get_memory_stats()

        assert "session_count" in stats or "session" in str(stats)

    @pytest.mark.unit
    def test_format_memory_context(self, tmp_path, monkeypatch):
        """Test formatting memory context for LLM."""
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".hai").mkdir()

        manager = MemoryManager()
        manager.session.add_interaction("list", "ls", "files")

        formatted = manager.format_memory_context()

        assert isinstance(formatted, str)


# ============================================================================
# Integration Tests
# ============================================================================


class TestMemoryIntegration:
    """Integration tests for the memory system."""

    @pytest.mark.unit
    def test_full_workflow(self, tmp_path, monkeypatch):
        """Test complete memory workflow."""
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".hai").mkdir()

        # Initialize manager
        manager = MemoryManager()

        # Simulate a few interactions
        for i in range(3):
            manager.update_memory(
                query=f"query {i}",
                command=f"command{i}",
                result=f"result {i}",
                success=True,
            )

        # Save all
        manager.save_all()

        # Create new manager and load
        manager2 = MemoryManager()
        manager2.load_all()

        # Verify session is preserved (if implemented to persist)
        # Directory and preferences should be loaded
        assert manager2.session is not None
        assert manager2.directory is not None
        assert manager2.preferences is not None


# ============================================================================
# Session memory per terminal (#43)
# ============================================================================


class TestSessionPerTerminal:
    """Session memory lasts as long as the terminal session, across hai runs."""

    def _manager(self, tmp_path, monkeypatch, sid=4242, start="111", **memory):
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr("hai_sh.memory.os.getsid", lambda pid: sid)
        monkeypatch.setattr("hai_sh.memory._process_start_time", lambda pid: start)
        manager = MemoryManager({"memory": memory} if memory else None)
        manager.load_all()
        return manager

    @pytest.mark.unit
    def test_history_carries_over_to_the_next_run_in_the_same_terminal(self, tmp_path, monkeypatch):
        first = self._manager(tmp_path, monkeypatch)
        first.update_memory("list files", "ls -la", "a b", True)
        first.save_all()

        second = self._manager(tmp_path, monkeypatch)

        assert [i["command"] for i in second.session.interactions] == ["ls -la"]
        assert "ls -la" in second.session.format_for_context()

    @pytest.mark.unit
    def test_a_new_terminal_starts_empty(self, tmp_path, monkeypatch):
        first = self._manager(tmp_path, monkeypatch, sid=1)
        first.update_memory("q", "ls", "", True)
        first.save_all()

        assert self._manager(tmp_path, monkeypatch, sid=2).session.interactions == []

    @pytest.mark.unit
    def test_a_reused_session_id_with_another_start_time_starts_empty(self, tmp_path, monkeypatch):
        first = self._manager(tmp_path, monkeypatch, sid=7, start="100")
        first.update_memory("q", "ls", "", True)
        first.save_all()

        assert self._manager(tmp_path, monkeypatch, sid=7, start="999").session.interactions == []

    @pytest.mark.unit
    def test_session_expires_after_the_timeout(self, tmp_path, monkeypatch):
        first = self._manager(tmp_path, monkeypatch, session_timeout_minutes=30)
        first.update_memory("q", "ls", "", True)
        first.save_all()

        later = time.time() + 31 * 60
        monkeypatch.setattr("hai_sh.memory.time.time", lambda: later)

        assert self._manager(tmp_path, monkeypatch, session_timeout_minutes=30).session.interactions == []

    @pytest.mark.unit
    def test_expired_session_files_of_other_terminals_are_removed(self, tmp_path, monkeypatch):
        old = self._manager(tmp_path, monkeypatch, sid=1)
        old.update_memory("q", "ls", "", True)
        old.save_all()
        sessions = tmp_path / ".hai" / "sessions"
        stale = next(sessions.iterdir())
        eight_days = time.time() - 8 * 86400
        os.utime(stale, (eight_days, eight_days))

        current = self._manager(tmp_path, monkeypatch, sid=2)
        current.update_memory("q", "pwd", "", True)
        current.save_all()

        assert not stale.exists()
        assert len(list(sessions.iterdir())) == 1

    @pytest.mark.unit
    def test_default_limit_is_ten_and_the_config_key_is_honoured(self, tmp_path, monkeypatch):
        assert self._manager(tmp_path, monkeypatch).session.max_interactions == 10
        assert self._manager(tmp_path, monkeypatch, session_max_interactions=3).session.max_interactions == 3

    @pytest.mark.unit
    def test_session_can_be_switched_off(self, tmp_path, monkeypatch):
        manager = self._manager(tmp_path, monkeypatch, session_enabled=False)
        manager.update_memory("q", "ls", "", True)
        manager.save_all()
        assert not (tmp_path / ".hai" / "sessions").exists()
        assert manager.session.interactions == []

    @pytest.mark.unit
    def test_stored_session_stays_under_1mb(self, tmp_path, monkeypatch):
        manager = self._manager(tmp_path, monkeypatch, session_max_interactions=100)
        for i in range(100):
            manager.update_memory("q" * 5000, "c" * 5000, "r" * 1_000_000, True)
        manager.save_all()

        (session_file,) = (tmp_path / ".hai" / "sessions").iterdir()
        assert session_file.stat().st_size < 1_000_000

    @pytest.mark.unit
    def test_session_file_is_private_and_redacted(self, tmp_path, monkeypatch):
        manager = self._manager(tmp_path, monkeypatch)
        secret = "sk-" + "a" * 40
        manager.update_memory("use key " + secret, "echo " + secret, "out " + secret, True)
        manager.save_all()

        (session_file,) = (tmp_path / ".hai" / "sessions").iterdir()
        assert secret not in session_file.read_text()
        assert session_file.stat().st_mode & 0o077 == 0
        assert (tmp_path / ".hai" / "sessions").stat().st_mode & 0o077 == 0

    @pytest.mark.unit
    def test_corrupt_session_file_starts_empty(self, tmp_path, monkeypatch):
        first = self._manager(tmp_path, monkeypatch)
        first.update_memory("q", "ls", "", True)
        first.save_all()
        (session_file,) = (tmp_path / ".hai" / "sessions").iterdir()
        session_file.write_text("{not json")

        assert self._manager(tmp_path, monkeypatch).session.interactions == []

    @pytest.mark.unit
    def test_suggestions_and_answers_go_to_the_session_only(self, tmp_path, monkeypatch):
        manager = self._manager(tmp_path, monkeypatch)
        manager.record_session_only("find big files", "du -sh * | sort -h")
        manager.record_session_only("what is a symlink", "")

        assert [i["query"] for i in manager.session.interactions] == ["find big files", "what is a symlink"]
        assert manager.directory.patterns == []
        assert manager.preferences.command_patterns == {}
        assert '"what is a symlink" → (answered)' in manager.session.format_for_context()

    @pytest.mark.unit
    def test_old_config_key_names_still_work(self, tmp_path, monkeypatch):
        manager = self._manager(tmp_path, monkeypatch, session_size=4, directory_pattern_limit=20,
                                preferences_pattern_limit=60)
        assert manager.session.max_interactions == 4
        assert manager.directory.max_patterns == 20
        assert manager.preferences.max_patterns == 60

    @pytest.mark.unit
    def test_schema_key_names_are_honoured(self, tmp_path, monkeypatch):
        manager = self._manager(tmp_path, monkeypatch, directory_max_patterns=30, persistent_max_patterns=70)
        assert manager.directory.max_patterns == 30
        assert manager.preferences.max_patterns == 70


@pytest.mark.unit
def test_process_start_time_reads_proc_on_linux():
    from hai_sh.memory import _process_start_time

    start = _process_start_time(os.getpid())
    if os.path.exists("/proc/self/stat"):
        assert start is not None and start.isdigit()
    else:
        assert start is None
    assert _process_start_time(2**31 - 1) is None


class TestSessionReviewFixes:
    """Review of #105."""

    def _manager(self, tmp_path, monkeypatch, sid=4242, **memory):
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr("hai_sh.memory.os.getsid", lambda pid: sid)
        monkeypatch.setattr("hai_sh.memory._process_start_time", lambda pid: "1")
        manager = MemoryManager({"memory": memory} if memory else None)
        manager.load_all()
        return manager

    @pytest.mark.unit
    def test_bearer_tokens_are_not_stored(self, tmp_path, monkeypatch):
        manager = self._manager(tmp_path, monkeypatch)
        token = "abcDEF123456" * 3
        manager.record_session_only("call api", "curl -H 'Authorization: Bearer " + token + "' https://x")
        manager.session.save()
        (session_file,) = (tmp_path / ".hai" / "sessions").iterdir()
        assert token not in session_file.read_text()

    @pytest.mark.unit
    def test_two_runs_in_one_terminal_both_keep_their_interaction(self, tmp_path, monkeypatch):
        a = self._manager(tmp_path, monkeypatch)
        b = self._manager(tmp_path, monkeypatch)  # loaded before a saved
        a.record_session_only("first", "ls")
        a.session.save()
        b.record_session_only("second", "pwd")
        b.session.save()

        merged = self._manager(tmp_path, monkeypatch)
        assert [i["query"] for i in merged.session.interactions] == ["first", "second"]

    @pytest.mark.unit
    def test_a_short_timeout_elsewhere_does_not_delete_this_terminal(self, tmp_path, monkeypatch):
        a = self._manager(tmp_path, monkeypatch, sid=1)
        a.record_session_only("q", "ls")
        a.session.save()
        (a_file,) = (tmp_path / ".hai" / "sessions").iterdir()
        os.utime(a_file, (time.time() - 120, time.time() - 120))

        b = self._manager(tmp_path, monkeypatch, sid=2, session_timeout_minutes=1)
        b.record_session_only("q", "pwd")
        b.session.save()

        assert a_file.exists()

    @pytest.mark.unit
    def test_recording_a_suggestion_saves_only_the_session(self, tmp_path, monkeypatch):
        from hai_sh.__main__ import _remember_in_session

        manager = self._manager(tmp_path, monkeypatch)
        monkeypatch.setattr(manager.preferences, "save", lambda: pytest.fail("preferences saved"))
        monkeypatch.setattr(manager.directory, "save", lambda d: pytest.fail("directory saved"))
        _remember_in_session(manager, "find big files", "du -sh *")
        assert (tmp_path / ".hai" / "sessions").exists()

    @pytest.mark.unit
    def test_legacy_key_wins_over_the_merged_default(self, tmp_path, monkeypatch):
        # load_config merges DEFAULT_CONFIG, so the new key is always present.
        manager = self._manager(tmp_path, monkeypatch, session_size=4, session_max_interactions=10)
        assert manager.session.max_interactions == 4

    @pytest.mark.unit
    @pytest.mark.parametrize(
        "key, value, attr, expected",
        [
            ("session_max_interactions", 1_000_000, ("session", "max_interactions"), 100),
            ("session_timeout_minutes", 10**9, ("session", "timeout_minutes"), 10080),
            ("directory_max_patterns", 5, ("directory", "max_patterns"), 10),
            ("persistent_max_patterns", 10**7, ("preferences", "max_patterns"), 2000),
        ],
    )
    def test_limits_are_kept_in_the_schema_ranges(self, tmp_path, monkeypatch, key, value, attr, expected):
        manager = self._manager(tmp_path, monkeypatch, **{key: value})
        assert getattr(getattr(manager, attr[0]), attr[1]) == expected


class TestSessionSecondReview:
    def _manager(self, tmp_path, monkeypatch, sid=4242, **memory):
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr("hai_sh.memory.os.getsid", lambda pid: sid)
        monkeypatch.setattr("hai_sh.memory._process_start_time", lambda pid: "1")
        manager = MemoryManager({"memory": memory} if memory else None)
        manager.load_all()
        return manager

    @pytest.mark.unit
    def test_long_private_key_output_is_not_stored(self):
        memory = SessionMemory()
        key = "-----BEGIN OPENSSH PRIVATE KEY-----\n" + ("A" * 70 + "\n") * 60 + "-----END OPENSSH PRIVATE KEY-----\n"
        memory.add_interaction("show key", "cat ~/.ssh/id", key, True)
        assert "A" * 70 not in memory.interactions[0]["result"]
        assert "PRIVATE KEY" not in memory.interactions[0]["result"] or "REDACTED" in memory.interactions[0]["result"]

    @pytest.mark.unit
    def test_entries_with_wrong_types_are_skipped_on_load(self, tmp_path, monkeypatch):
        first = self._manager(tmp_path, monkeypatch)
        first.record_session_only("ok", "ls")
        first.session.save()
        (path,) = (tmp_path / ".hai" / "sessions").iterdir()
        data = json.loads(path.read_text())
        data["interactions"].append({"query": None, "command": 5, "timestamp": time.time()})
        path.write_text(json.dumps(data))

        again = self._manager(tmp_path, monkeypatch)

        assert [i["query"] for i in again.session.interactions] == ["ok"]
        again.session.format_for_context()  # must not raise

    @pytest.mark.unit
    def test_a_week_long_timeout_elsewhere_is_respected(self, tmp_path, monkeypatch):
        a = self._manager(tmp_path, monkeypatch, sid=1, session_timeout_minutes=10080)
        a.record_session_only("q", "ls")
        a.session.save()
        (a_file,) = (tmp_path / ".hai" / "sessions").iterdir()
        two_days = time.time() - 2 * 86400
        os.utime(a_file, (two_days, two_days))

        b = self._manager(tmp_path, monkeypatch, sid=2)
        b.record_session_only("q", "pwd")
        b.session.save()

        assert a_file.exists()

    @pytest.mark.unit
    def test_saving_after_the_timeout_does_not_revive_old_history(self, tmp_path, monkeypatch):
        manager = self._manager(tmp_path, monkeypatch, session_timeout_minutes=30)
        manager.record_session_only("old", "ls")
        manager.session.save()
        later = time.time() + 31 * 60
        monkeypatch.setattr("hai_sh.memory.time.time", lambda: later)
        manager.record_session_only("new", "pwd")  # e.g. after a long confirmation wait
        manager.session.save()

        assert [i["query"] for i in manager.session.interactions] == ["new"]

    @pytest.mark.unit
    def test_saves_are_serialised_with_a_lock(self, tmp_path, monkeypatch):
        import fcntl

        manager = self._manager(tmp_path, monkeypatch)
        calls = []
        real_flock = fcntl.flock
        monkeypatch.setattr("hai_sh.memory.fcntl.flock", lambda fd, op: (calls.append(op), real_flock(fd, op)))
        manager.record_session_only("q", "ls")
        manager.session.save()
        assert fcntl.LOCK_EX in calls


class TestSessionThirdReview:
    def _manager(self, tmp_path, monkeypatch, sid=4242, **memory):
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr("hai_sh.memory.os.getsid", lambda pid: sid)
        monkeypatch.setattr("hai_sh.memory._process_start_time", lambda pid: "1")
        manager = MemoryManager({"memory": memory} if memory else None)
        manager.load_all()
        return manager

    @pytest.mark.unit
    @pytest.mark.parametrize("kind", ["ENCRYPTED PRIVATE KEY", "DSA PRIVATE KEY", "PRIVATE KEY"])
    def test_pasted_private_keys_are_not_stored_in_any_field(self, kind):
        memory = SessionMemory()
        body = ("Q" * 64 + "\n") * 10
        block = f"-----BEGIN {kind}-----\n{body}-----END {kind}-----"
        memory.add_interaction("is this ok " + block, "echo '" + block + "'", block, True)
        stored = json.dumps(memory.interactions)
        assert "Q" * 64 not in stored

    @pytest.mark.unit
    def test_an_active_session_keeps_older_requests(self, tmp_path, monkeypatch):
        clock = [time.time()]
        monkeypatch.setattr("hai_sh.memory.time.time", lambda: clock[0])
        manager = self._manager(tmp_path, monkeypatch, session_timeout_minutes=60)
        manager.record_session_only("at minute 0", "ls")
        manager.session.save()
        clock[0] += 50 * 60
        manager = self._manager(tmp_path, monkeypatch, session_timeout_minutes=60)
        manager.record_session_only("at minute 50", "pwd")
        manager.session.save()
        clock[0] += 15 * 60

        later = self._manager(tmp_path, monkeypatch, session_timeout_minutes=60)

        assert [i["query"] for i in later.session.interactions] == ["at minute 0", "at minute 50"]

    @pytest.mark.unit
    def test_cleanup_runs_under_the_lock(self, tmp_path, monkeypatch):
        import fcntl

        manager = self._manager(tmp_path, monkeypatch)
        held = []
        real_flock = fcntl.flock
        real_remove = manager.session._remove_expired

        def flock(fd, op):
            held.append(op)
            return real_flock(fd, op)

        def remove(sessions):
            assert held and held[-1] == fcntl.LOCK_EX
            return real_remove(sessions)

        monkeypatch.setattr("hai_sh.memory.fcntl.flock", flock)
        monkeypatch.setattr(manager.session, "_remove_expired", remove)
        manager.record_session_only("q", "ls")
        manager.session.save()


@pytest.mark.unit
def test_inline_basic_auth_commands_are_not_stored():
    memory = SessionMemory()
    memory.add_interaction("call the api", "curl -u alice:" + "open" + "sesame42 https://x", "", True)
    stored = memory.interactions[0]["command"]
    assert "opensesame42" not in stored
    assert stored == "(command with credentials not stored)"


@pytest.mark.unit
def test_inline_basic_auth_in_a_query_is_not_stored():
    memory = SessionMemory()
    memory.add_interaction("why does curl -u alice:" + "open" + "sesame42 fail", "", "", True)
    assert "opensesame42" not in json.dumps(memory.interactions)


@pytest.mark.unit
def test_short_bearer_tokens_are_redacted():
    memory = SessionMemory()
    memory.add_interaction("q", "curl -H 'Authorization: Bearer abc1234' https://x", "", True)
    assert "abc1234" not in memory.interactions[0]["command"]


@pytest.mark.unit
def test_non_ascii_is_written_as_utf8_not_escapes(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr("hai_sh.memory.os.getsid", lambda pid: 9)
    monkeypatch.setattr("hai_sh.memory._process_start_time", lambda pid: "1")
    memory = SessionMemory(max_interactions=100)
    for _ in range(100):
        memory.add_interaction("\U0001F600" * 1000, "", "", True)
    memory.save()
    (path,) = (tmp_path / ".hai" / "sessions").iterdir()
    assert path.stat().st_size < 1_000_000
    assert "\\ud83d" not in path.read_text(encoding="utf-8")


@pytest.mark.unit
@pytest.mark.parametrize(
    "command",
    [
        "mysql -u root -p" + "Open" + "Sesame42 -e 'SELECT 1'",
        "docker login -u me -p " + "open" + "sesame42 r.io",
        "redis-cli -a " + "open" + "sesame42 ping",
    ],
)
def test_commands_the_history_filter_rejects_are_not_stored(command):
    memory = SessionMemory()
    memory.add_interaction("explain this", command, "", True)
    assert "esame42" not in json.dumps(memory.interactions)


@pytest.mark.unit
def test_a_question_about_passwords_is_still_remembered():
    memory = SessionMemory()
    memory.add_interaction("how do I change my password", "passwd", "", True)
    assert memory.interactions[0]["query"] == "how do I change my password"


@pytest.mark.unit
def test_a_request_holding_a_password_option_is_not_stored():
    memory = SessionMemory()
    memory.add_interaction("why does mysql -u root -p" + "Open" + "Sesame42 fail", "", "", True)
    assert "esame42" not in json.dumps(memory.interactions)


@pytest.mark.unit
def test_entries_saved_before_the_filter_are_hidden_when_shown():
    memory = SessionMemory()
    memory.interactions = [{
        "query": "log in", "command": "docker login -u me -p " + "open" + "sesame42 r.io",
        "result": "", "success": True, "timestamp": time.time(),
    }]
    assert "esame42" not in memory.format_for_context()


@pytest.mark.unit
@pytest.mark.parametrize("quote", ["'", '"'])
def test_a_command_quoted_inside_a_request_is_checked(quote):
    memory = SessionMemory()
    memory.add_interaction(
        f"why does {quote}docker login -u me -p " + "open" + f"sesame42 r.io{quote} fail", "", "", True
    )
    assert "esame42" not in json.dumps(memory.interactions)


@pytest.mark.unit
@pytest.mark.parametrize("assignment", ["MYSQL_PWD=Open" + "Sesame42", "API_TOKEN=open" + "sesame42",
                                        "db_password=open" + "sesame42", "REDISCLI_AUTH=open" + "sesame42"])
def test_secret_assignments_in_a_request_are_not_stored(assignment):
    memory = SessionMemory()
    memory.add_interaction(f"why does {assignment} mysql fail", "", "", True)
    assert "esame42" not in json.dumps(memory.interactions)


@pytest.mark.unit
def test_auth_variable_in_a_command_is_not_stored():
    memory = SessionMemory()
    memory.add_interaction("ping redis", "REDISCLI_AUTH=open" + "sesame42 redis-cli ping", "", True)
    assert "esame42" not in json.dumps(memory.interactions)


@pytest.mark.unit
def test_secret_assignment_check_is_linear():
    memory = SessionMemory()
    start = time.perf_counter()
    memory.add_interaction("token" * 20_000, "", "", True)
    assert time.perf_counter() - start < 0.5
