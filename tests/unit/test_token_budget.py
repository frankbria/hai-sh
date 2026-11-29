"""Token budget: system prompt + context + query + reply must fit the model (#48)."""

import pytest

from hai_sh.prompt import (
    RESPONSE_SCHEMA_HINT,
    _budget_context,
    _estimate_tokens,
    build_system_prompt,
    budget_warnings,
    collect_context,
    compute_context_budget,
    get_context_window,
    get_reply_reserve,
)


def _ollama(options=None, **extra):
    return {"provider": "ollama", "providers": {"ollama": {"options": options or {}, **extra}}}


# ---------------------------------------------------------------- estimation


@pytest.mark.unit
def test_estimate_rounds_up_at_three_characters_per_token():
    assert _estimate_tokens("abc") == 1
    assert _estimate_tokens("abcd") == 2
    assert _estimate_tokens("/usr/local/bin/python3") == 8


# ---------------------------------------------------------------- model limits


@pytest.mark.unit
def test_ollama_window_is_num_ctx_when_set():
    assert get_context_window(_ollama({"num_ctx": 8192})) == 8192


@pytest.mark.unit
def test_ollama_window_defaults_to_4096():
    assert get_context_window(_ollama({"num_predict": 1024})) == 4096
    assert get_context_window({"provider": "ollama"}) == 4096


@pytest.mark.unit
def test_cloud_provider_windows():
    assert get_context_window({"provider": "openai"}) == 128_000
    assert get_context_window({"provider": "anthropic"}) == 200_000


@pytest.mark.unit
def test_window_is_the_smallest_in_the_fallback_chain():
    config = _ollama({"num_ctx": 2048})
    config["provider_priority"] = ["openai", "ollama"]
    assert get_context_window(config) == 2048


@pytest.mark.unit
def test_local_provider_uses_its_context_size():
    config = {"provider": "local", "providers": {"local": {"context_size": 3000}}}
    assert get_context_window(config) == 3000


@pytest.mark.unit
def test_reply_reserve_follows_num_predict_and_max_tokens():
    assert get_reply_reserve(_ollama({"num_predict": 512})) == 512
    assert get_reply_reserve(_ollama({})) == 1024
    assert get_reply_reserve(_ollama({"num_predict": -1})) == 1024
    assert get_reply_reserve({"provider": "openai", "providers": {"openai": {"max_tokens": 300}}}) == 300
    chain = {"provider_priority": ["ollama", "anthropic"], "providers": {"ollama": {"options": {"num_predict": 200}}}}
    assert get_reply_reserve(chain) == 1000


# ---------------------------------------------------------------- budget


@pytest.mark.unit
def test_budget_leaves_room_for_system_prompt_query_and_reply():
    config = _ollama({"num_predict": 1024}, format="schema")
    config["context"] = {"max_context_tokens": 16000}
    query = "find large log files"

    budget = compute_context_budget(config, query)

    overhead = _estimate_tokens(build_system_prompt(None) + "\n\n" + RESPONSE_SCHEMA_HINT)
    assert budget["window"] == 4096
    assert budget["reply_reserve"] == 1024
    assert budget["overhead_tokens"] == overhead
    assert budget["query_tokens"] == _estimate_tokens(query)
    total = budget["budget"] + overhead + budget["query_tokens"] + budget["reply_reserve"]
    assert 0 < budget["budget"] and total <= 4096
    assert budget["overflow"] is False


@pytest.mark.unit
def test_budget_is_capped_by_max_context_tokens():
    config = {"provider": "openai", "context": {"max_context_tokens": 800}}
    assert compute_context_budget(config, "q")["budget"] == 800


@pytest.mark.unit
def test_budget_overflow_when_prompt_alone_does_not_fit():
    config = _ollama({"num_ctx": 1024, "num_predict": 1024})
    budget = compute_context_budget(config, "q")
    assert budget["budget"] == 0
    assert budget["overflow"] is True


@pytest.mark.unit
def test_budget_context_reports_dropped_and_truncated_parts():
    parts = {
        "cwd": "Current directory: /p",
        "git": "g" * 300,
        "files": "line\n" * 200,
        "memory_prefs": "p" * 60,
    }
    report = {}
    budgeted = _budget_context(parts, 150, report=report)

    assert set(budgeted) == {"cwd", "git", "files"}
    assert report["truncated"] == ["files"]
    assert report["dropped"] == ["memory_prefs"]
    assert report["used_tokens"] == sum(_estimate_tokens(v) for v in budgeted.values())
    assert report["used_tokens"] <= 150


@pytest.mark.unit
def test_collect_context_fits_the_default_ollama_window(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for i in range(300):
        (tmp_path / f"file_{i:03d}_with_a_fairly_long_name.txt").write_text("x")
    config = _ollama({"num_predict": 1024}, format="schema")
    config["context"] = {
        "include_file_listing": True, "file_listing_max_files": 1000,
        "include_git_state": False, "include_history": False, "include_env_vars": False,
        "max_context_tokens": 16000, "context_relevance_threshold": 0.0,
    }
    query = "list files"
    report = {}

    context = collect_context(config=config, query=query, report=report)

    system_prompt = build_system_prompt(context) + "\n\n" + RESPONSE_SCHEMA_HINT
    assert _estimate_tokens(system_prompt) + _estimate_tokens(query) + 1024 <= 4096
    assert report["truncated"] == ["files"]
    assert report["window"] == 4096


# ---------------------------------------------------------------- warnings


@pytest.mark.unit
def test_overflow_warning_is_always_shown():
    report = {"overflow": True, "window": 1024, "reply_reserve": 1024,
              "overhead_tokens": 1400, "query_tokens": 5, "budget": 0,
              "dropped": [], "truncated": [], "used_tokens": 0}
    lines = budget_warnings(report, debug=False)
    assert len(lines) == 1
    assert "1024" in lines[0] and "num_ctx" in lines[0]


@pytest.mark.unit
def test_trimmed_context_is_reported_only_in_debug():
    report = {"overflow": False, "window": 4096, "reply_reserve": 1024,
              "overhead_tokens": 1400, "query_tokens": 5, "budget": 1400,
              "dropped": ["memory_prefs"], "truncated": ["files"], "used_tokens": 1390}
    assert budget_warnings(report, debug=False) == []
    debug_lines = budget_warnings(report, debug=True)
    assert any("1390/1400" in line for line in debug_lines)
    assert any("files" in line and "truncated" in line for line in debug_lines)
    assert any("memory_prefs" in line and "dropped" in line for line in debug_lines)


@pytest.mark.unit
def test_no_warnings_for_an_empty_report():
    assert budget_warnings({}, debug=True) == []


@pytest.mark.unit
@pytest.mark.parametrize("options", [["seed"], "num_ctx=8192", 42])
def test_invalid_ollama_options_fall_back_to_defaults(options):
    config = {"provider_priority": ["ollama", "openai"], "providers": {"ollama": {"options": options}}}
    assert get_context_window(config) == 4096
    assert get_reply_reserve(config) == 1024
    compute_context_budget(config, "q")  # must not raise


@pytest.mark.unit
def test_invalid_provider_settings_fall_back_to_defaults():
    config = {"provider": "ollama", "providers": ["not", "a", "mapping"]}
    assert get_context_window(config) == 4096
    assert compute_context_budget(config, "q")["window"] == 4096


@pytest.mark.unit
def test_a_smaller_part_after_one_that_did_not_fit_may_use_the_rest():
    parts = {"cwd": "c" * 30, "git": "g" * 60, "env": "e" * 9}
    report = {}
    budgeted = _budget_context(parts, 18, report=report)
    assert set(budgeted) == {"cwd", "env"}
    assert report["dropped"] == ["git"]


@pytest.mark.unit
def test_budget_is_worked_out_per_provider_in_a_chain():
    """OpenAI's big reply limit mustn't be paired with Ollama's small window."""
    config = {
        "provider_priority": ["openai", "ollama"],
        "providers": {
            "openai": {"max_tokens": 4096},
            "ollama": {"options": {"num_ctx": 4096, "num_predict": 512}},
        },
        "context": {"max_context_tokens": 16000},
    }

    budget = compute_context_budget(config, "q")

    # Ollama binds: 4096 - 512 - overhead - query - margin, not 4096 - 4096 - ...
    assert budget["overflow"] is False
    assert budget["window"] == 4096 and budget["reply_reserve"] == 512
    assert budget["budget"] > 1000


@pytest.mark.unit
def test_leftover_after_a_cut_is_still_usable():
    parts = {"cwd": "c" * 30, "git": "g" * 30 + "\n" + "h" * 600, "shell_history": "s" * 60}
    report = {}
    budgeted = _budget_context(parts, 100, report=report)

    # git is cut after its first line, which leaves room for the history.
    assert budgeted["git"] == "g" * 30 + "\n..."
    assert budgeted["shell_history"] == "s" * 60
    assert report["truncated"] == ["git"]
    assert report["used_tokens"] <= 100


@pytest.mark.unit
@pytest.mark.parametrize(
    "model, window",
    [("gpt-4", 8192), ("gpt-4-0613", 8192), ("gpt-3.5-turbo", 16_385),
     ("gpt-4o-mini", 128_000), ("gpt-4-turbo", 128_000), ("gpt-4.1-mini", 128_000)],
)
def test_openai_window_depends_on_the_model(model, window):
    config = {"provider": "openai", "providers": {"openai": {"model": model}}}
    assert get_context_window(config) == window


@pytest.mark.unit
def test_non_ascii_text_counts_a_token_per_character():
    assert _estimate_tokens("東京設計") == 4
    assert _estimate_tokens("abc東京") == 3


@pytest.mark.unit
def test_current_directory_is_never_cut():
    parts = {"cwd": "Current directory: /" + "d" * 200, "git": "g" * 10}
    budgeted = _budget_context(parts, 30)
    assert budgeted.get("cwd") in (None, parts["cwd"])
    assert "..." not in budgeted.get("cwd", "")


@pytest.mark.unit
def test_cut_of_non_ascii_text_fits_the_budget():
    listing = "\n".join("  東京設計ファイル_%03d.md" % i for i in range(300))
    parts = {"cwd": "Current directory: /p", "files": listing}
    report = {}
    _budget_context(parts, 200, report=report)
    assert report["truncated"] == ["files"]
    assert report["used_tokens"] <= 200


@pytest.mark.unit
def test_overflow_ignores_the_safety_margin():
    config = _ollama({"num_ctx": 4096, "num_predict": 1024})
    overhead_and_reply = compute_context_budget(config, "")
    room = 4096 - overhead_and_reply["reply_reserve"] - overhead_and_reply["overhead_tokens"]
    # A request that leaves less than the margin, but some room, isn't an overflow.
    query = "x" * ((room - 50) * 3)
    budget = compute_context_budget(config, query)
    assert budget["overflow"] is False
    assert budget["budget"] == 0


@pytest.mark.unit
def test_a_first_line_that_does_not_fit_is_left_out_not_cut():
    parts = {"cwd": "Current directory: /p", "shell_history": "h" * 600}
    report = {}
    budgeted = _budget_context(parts, 60, report=report)
    assert "shell_history" not in budgeted
    assert report["dropped"] == ["shell_history"]


@pytest.mark.unit
def test_first_line_that_fits_exactly_is_kept():
    # 21 tokens left: a 59-char line + "\n..." is 63 chars = 21 tokens.
    parts = {"shell_history": "h" * 59 + "\n" + "more" * 100}
    budgeted = _budget_context(parts, 21)
    assert budgeted == {"shell_history": "h" * 59 + "\n..."}
