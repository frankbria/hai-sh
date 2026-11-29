"""Relevance: which context sources a request needs (#47)."""

import time

import pytest

from hai_sh.prompt import (
    _calculate_relevance,
    analyze_query,
    budget_warnings,
    select_relevant_parts,
)

PARTS = {
    "cwd": "Current directory: /home/u/proj",
    "git": "Git Repository: Yes\nBranch: main (abc1234)\nStatus: 1 unstaged\n  Unstaged: app.py",
    "env": "User: u\nShell: /bin/bash",
    "files": "Files in /home/u/proj (3 items):\n  app.py (1.0 KB)\n  notes.txt (10 B)\n  build/",
    "shell_history": "Recent Commands (bash):\n  1. pytest -x\n  2. git status",
    "memory_session": "Recent interactions:\n  - list files -> ls",
}


@pytest.mark.unit
@pytest.mark.parametrize(
    "query, needed",
    [
        ("what branch am I on", {"git"}),
        ("commit my changes", {"git"}),
        ("delete the build folder", {"files"}),
        ("show me the python files", {"files"}),
        ("which python version is installed", {"env"}),
        ("count lines in *.py", {"files"}),
        ("run that again", {"shell_history"}),
        ("undo my last command", {"shell_history"}),
        ("what is my PATH", {"env"}),
        ("stash my work and switch to the main branch", {"git"}),
    ],
)
def test_query_analysis_finds_the_sources_a_request_needs(query, needed):
    assert analyze_query(query) == needed


@pytest.mark.unit
@pytest.mark.parametrize("query", ["", "hello", "what time is it", "convert 5 km to miles"])
def test_query_with_no_clear_need_is_unsure(query):
    assert analyze_query(query) == set()


@pytest.mark.unit
def test_unsure_query_keeps_every_source():
    selected, info = select_relevant_parts(PARTS, "what time is it", threshold=0.3)
    assert selected == PARTS
    assert info["unsure"] is True
    assert info["dropped"] == []


@pytest.mark.unit
def test_git_query_keeps_git_and_drops_unrelated_sources():
    selected, info = select_relevant_parts(PARTS, "what branch am I on", threshold=0.3)
    # Session memory is always kept: follow-ups rarely say they are one (#54)
    assert set(selected) == {"cwd", "git", "memory_session"}
    assert info["unsure"] is False
    assert set(info["dropped"]) == {"env", "files", "shell_history"}


@pytest.mark.unit
def test_history_query_keeps_history_and_session_memory():
    selected, _ = select_relevant_parts(PARTS, "run that again", threshold=0.3)
    assert set(selected) == {"cwd", "shell_history", "memory_session"}


@pytest.mark.unit
def test_word_overlap_still_keeps_a_source_the_intent_missed():
    # "app.py" names a file in the git status; the request is about files.
    selected, _ = select_relevant_parts(PARTS, "delete app.py", threshold=0.3)
    assert {"cwd", "files", "git"} <= set(selected)


@pytest.mark.unit
def test_cwd_is_always_kept():
    selected, _ = select_relevant_parts(PARTS, "what branch am I on", threshold=0.9)
    assert "cwd" in selected


@pytest.mark.unit
def test_zero_threshold_or_empty_query_keeps_everything():
    assert select_relevant_parts(PARTS, "what branch", threshold=0.0)[0] == PARTS
    assert select_relevant_parts(PARTS, "", threshold=0.3)[0] == PARTS


@pytest.mark.unit
def test_stopwords_do_not_count_as_overlap():
    # "the" and "me" appear everywhere; they say nothing about relevance.
    assert _calculate_relevance("the me is the", "show me the time") == 0.0


@pytest.mark.unit
def test_selection_is_under_20ms():
    big = dict(PARTS, files=PARTS["files"] + "\n  x.txt" * 500)
    select_relevant_parts(big, "delete the old log files in build", threshold=0.3)
    timings = []
    for _ in range(5):
        start = time.perf_counter()
        select_relevant_parts(big, "delete the old log files in build", threshold=0.3)
        timings.append((time.perf_counter() - start) * 1000)
    assert min(timings) < 20


@pytest.mark.unit
def test_debug_report_lists_relevance_decisions():
    report = {"window": 4096, "budget": 1000, "used_tokens": 10, "relevance":
              {"unsure": False, "needs": ["git"], "dropped": ["env", "files"]}}
    lines = budget_warnings(report, debug=True)
    assert any("request needs: git" in line and "dropped: env, files" in line for line in lines)
    unsure = dict(report, relevance={"unsure": True, "needs": [], "dropped": []})
    assert any("keeping all context" in line for line in budget_warnings(unsure, debug=True))


@pytest.mark.unit
def test_collect_context_applies_relevance_and_reports_it(tmp_path, monkeypatch):
    from hai_sh.prompt import collect_context

    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.txt").write_text("x")
    config = {"context": {
        "include_file_listing": True, "include_git_state": False, "include_history": False,
        "include_env_vars": True, "context_relevance_threshold": 0.3,
    }}
    report = {}
    context = collect_context(config=config, query="delete a.txt", report=report)

    assert "files" in context and "env" not in context
    assert report["relevance"]["needs"] == ["files"]
    assert "env" in report["relevance"]["dropped"]


@pytest.mark.unit
def test_unsure_request_keeps_project_memory_only_if_it_overlaps():
    parts = dict(PARTS, memory_dir="Project: proj\nCommon commands:\n  - make deploy")
    selected, info = select_relevant_parts(parts, "what time is it", threshold=0.3)
    assert "memory_dir" not in selected
    assert "memory_dir" in info["dropped"]
    assert info["unsure"] is True
    assert {"git", "files", "env", "shell_history", "memory_session"} <= set(selected)

    selected, _ = select_relevant_parts(parts, "how do I deploy", threshold=0.3)
    assert "memory_dir" in selected


@pytest.mark.unit
def test_huge_pasted_value_in_the_request_is_fast():
    query = "save this to a file " + "a1" * 50_000
    start = time.perf_counter()
    select_relevant_parts(PARTS, query, threshold=0.3)
    _calculate_relevance(PARTS["env"], query)
    assert time.perf_counter() - start < 0.5


@pytest.mark.unit
def test_learned_preferences_stay_for_a_task_request():
    parts = dict(PARTS, memory_prefs="Frequently used commands:\n  - eza -la")
    selected, _ = select_relevant_parts(parts, "list files", threshold=0.3)
    assert "memory_prefs" in selected
