"""Context summarization: long histories and long listings condensed (#49)."""

import time

import pytest

from hai_sh.context import (
    format_file_listing_context,
    format_shell_history,
    get_file_listing_context,
    get_shell_history,
)


def _history(monkeypatch, tmp_path, lines):
    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".bash_history").write_text("\n".join(lines) + "\n")


@pytest.mark.unit
def test_repeated_commands_are_collapsed(monkeypatch, tmp_path):
    _history(monkeypatch, tmp_path, ["ls", "git status", "git status", "git status", "pytest"])
    context = get_shell_history(length=10)
    assert context["commands"] == ["ls", "git status", "pytest"]
    assert context["repeats"] == [1, 3, 1]
    assert "git status (×3)" in format_shell_history(context)


@pytest.mark.unit
def test_older_commands_are_summarised_by_program(monkeypatch, tmp_path):
    older = ["git commit -m x"] * 6 + ["sudo apt update"] * 2 + ["FOO=1 make test"] * 3 + ["vim a.py"]
    _history(monkeypatch, tmp_path, older + [f"echo {i}" for i in range(10)])
    context = get_shell_history(length=10, summary_window=100)
    assert context["commands"] == [f"echo {i}" for i in range(10)]
    assert context["earlier"][:3] == [("git", 6), ("make", 3), ("apt", 2)]
    text = format_shell_history(context)
    assert "Earlier (12 commands): git 6, make 3, apt 2, vim 1" in text


@pytest.mark.unit
def test_summary_can_be_turned_off(monkeypatch, tmp_path):
    _history(monkeypatch, tmp_path, ["git status"] * 5 + [f"echo {i}" for i in range(10)])
    context = get_shell_history(length=10, summary_window=0)
    assert context["earlier"] == []
    assert "Earlier" not in format_shell_history(context)


@pytest.mark.unit
def test_sensitive_older_commands_are_not_counted(monkeypatch, tmp_path):
    _history(monkeypatch, tmp_path, ["export PASSWORD=x"] * 3 + ["ls"] * 2 + ["echo a"])
    context = get_shell_history(length=1, summary_window=100)
    assert ("export", 3) not in context["earlier"]
    assert context["earlier"] == [("ls", 2)]


@pytest.mark.unit
def test_summary_shows_top_programs_only(monkeypatch, tmp_path):
    older = [f"prog{i} x" for i in range(20)]
    _history(monkeypatch, tmp_path, older + ["echo last"])
    context = get_shell_history(length=1, summary_window=100, summary_top=3)
    assert len(context["earlier"]) == 3


@pytest.mark.unit
def test_truncated_listing_says_what_was_left_out(tmp_path):
    for i in range(30):
        (tmp_path / f"f{i:02d}.js").write_text("")
    for i in range(5):
        (tmp_path / f"n{i}.md").write_text("")
    for i in range(3):
        (tmp_path / f"zdir{i}").mkdir()
    context = get_file_listing_context(str(tmp_path), max_files=10, max_depth=0)
    text = format_file_listing_context(context)
    # Shown: the 3 directories and 7 .js files; left out: 23 .js and 5 .md
    assert "… not shown: 28 entries (23 .js, 5 .md)" in text
    assert context["not_shown"]["count"] == 28


@pytest.mark.unit
def test_full_listing_has_no_summary_line(tmp_path):
    (tmp_path / "a.py").write_text("")
    text = format_file_listing_context(get_file_listing_context(str(tmp_path)))
    assert "not shown" not in text


@pytest.mark.unit
def test_summaries_are_fast(monkeypatch, tmp_path):
    _history(monkeypatch, tmp_path, [f"cmd{i % 50} --flag {i}" for i in range(5000)])
    for i in range(500):
        (tmp_path / f"f{i}.txt").write_text("")
    def once():
        start = time.perf_counter()
        format_shell_history(get_shell_history(length=10, summary_window=100))
        format_file_listing_context(get_file_listing_context(str(tmp_path), max_files=20))
        return (time.perf_counter() - start) * 1000

    once()  # warm the page cache; a cold first run on CI took 126 ms
    assert min(once() for _ in range(3)) < 50


@pytest.mark.unit
def test_collect_context_uses_the_summary_settings(monkeypatch, tmp_path):
    from hai_sh.prompt import collect_context

    _history(monkeypatch, tmp_path, ["git status"] * 5 + ["echo last"])
    monkeypatch.chdir(tmp_path)
    base = {"include_git_state": False, "include_env_vars": False, "include_file_listing": False,
            "context_relevance_threshold": 0.0, "history_length": 1}
    on = collect_context(config={"context": base}, query="x")["shell_history"]
    assert "Earlier (5 commands): git 5" in on
    off = collect_context(config={"context": {**base, "history_summary_window": 0}}, query="x")["shell_history"]
    assert "Earlier" not in off


@pytest.mark.unit
def test_last_slot_keeps_its_repeat_count(monkeypatch, tmp_path):
    _history(monkeypatch, tmp_path, ["git status"] * 3)
    context = get_shell_history(length=1, summary_window=0)
    assert context["repeats"] == [3]
    assert "git status (×3)" in format_shell_history(context)


@pytest.mark.unit
def test_a_run_is_not_joined_across_other_commands(monkeypatch, tmp_path):
    _history(monkeypatch, tmp_path, ["git status", "ls", "git status"])
    context = get_shell_history(length=1, summary_window=100)
    assert context["repeats"] == [1]
    assert context["earlier"] == [("git", 1), ("ls", 1)]


@pytest.mark.unit
def test_sudo_options_are_skipped_for_the_program_name():
    from hai_sh.context import _program_name

    assert _program_name("sudo -u root apt update") == "apt"
    assert _program_name("sudo -E make install") == "make"
    assert _program_name("env -i FOO=1 python x.py") == "python"


@pytest.mark.unit
def test_file_summary_uses_summary_top(tmp_path):
    for ext in ("a", "b", "c", "d"):
        for i in range(3):
            (tmp_path / f"{ext}{i}.{ext}").write_text("")
    context = get_file_listing_context(str(tmp_path), max_files=1, max_depth=0, summary_top=1)
    assert len(context["not_shown"]["kinds"]) == 1
