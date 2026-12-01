"""
#107: shell history reaches cloud providers only when the user opts in
(context.include_history_for_cloud, default off). Local Ollama is unchanged,
and the credential filter still applies on both paths.
"""

import pytest

from hai_sh.prompt import build_system_prompt, collect_context, history_allowed_for

# A recognisable harmless command, and one the credential filter drops.
SAFE = "ls -la my-unique-dir-107"
SECRET_CMD = "export API_KEY=" + "abc" + "123def456"


@pytest.fixture
def bash_history(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.delenv("HISTFILE", raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".bash_history").write_text(f"git status\n{SAFE}\n{SECRET_CMD}\n")
    return tmp_path


def _config(provider, **context):
    return {
        "provider": provider,
        "context": {
            "include_history": True,
            "history_length": 10,
            "include_env_vars": False,
            "include_git_state": False,
            "include_file_listing": False,
            "include_session_memory": False,
            "include_directory_memory": False,
            "context_relevance_threshold": 0.0,
            "parallel_collection": False,
            **context,
        },
    }


def _prompt(provider, **context):
    ctx = collect_context(config=_config(provider, **context), query="what did I just run")
    return ctx, build_system_prompt(ctx)


@pytest.mark.unit
@pytest.mark.parametrize("provider", ["openai", "anthropic"])
def test_cloud_provider_gets_no_history_by_default(bash_history, provider):
    ctx, prompt = _prompt(provider)
    assert "shell_history" not in ctx
    assert SAFE not in prompt
    assert "git status" not in prompt


@pytest.mark.unit
@pytest.mark.parametrize("provider", ["openai", "anthropic"])
def test_cloud_provider_gets_filtered_history_when_opted_in(bash_history, provider):
    ctx, prompt = _prompt(provider, include_history_for_cloud=True)
    assert SAFE in prompt
    assert "abc123def456" not in prompt  # the existing filter still applies


@pytest.mark.unit
def test_ollama_unchanged(bash_history):
    ctx, prompt = _prompt("ollama")
    assert SAFE in prompt
    assert "abc123def456" not in prompt
    # the cloud setting doesn't affect it either way
    assert SAFE in _prompt("ollama", include_history_for_cloud=False)[1]


@pytest.mark.unit
def test_include_history_false_still_wins(bash_history):
    ctx, prompt = _prompt("openai", include_history=False, include_history_for_cloud=True)
    assert SAFE not in prompt


@pytest.mark.unit
def test_no_provider_means_the_default_ollama(bash_history):
    config = _config("ollama")
    del config["provider"]
    ctx = collect_context(config=config, query="what did I just run")
    assert SAFE in build_system_prompt(ctx)


@pytest.mark.unit
@pytest.mark.parametrize(
    "provider, opted_in, allowed",
    [
        ("ollama", False, True),
        ("openai", False, False),
        ("anthropic", False, False),
        ("openai", True, True),
        ("anthropic", True, True),
        ("some-new-cloud", False, False),  # unknown providers count as cloud
    ],
)
def test_history_allowed_for(provider, opted_in, allowed):
    config = {"provider": provider, "context": {"include_history_for_cloud": opted_in}}
    assert history_allowed_for(config) is allowed


@pytest.mark.unit
def test_switch_to_cloud_after_collection_drops_history(bash_history):
    """If hai switches to a cloud provider after collecting context for
    Ollama (the missing-model flow), the history must not go along."""
    from hai_sh.__main__ import _context_for_provider

    ctx = collect_context(config=_config("ollama"), query="what did I just run")
    assert "shell_history" in ctx
    config = _config("ollama")
    cloud_ctx, cloud_prompt = _context_for_provider(ctx, config, "openai")
    assert "shell_history" not in cloud_ctx
    assert SAFE not in cloud_prompt
    # opted in: kept
    kept_ctx, kept_prompt = _context_for_provider(
        ctx, _config("ollama", include_history_for_cloud=True), "anthropic"
    )
    assert SAFE in kept_prompt
    # still local: kept
    assert SAFE in _context_for_provider(ctx, config, "ollama")[1]


@pytest.mark.unit
def test_schema_and_default_template():
    from hai_sh.config import DEFAULT_CONFIG
    from hai_sh.init import create_default_config
    from hai_sh.schema import ContextConfig

    assert ContextConfig().include_history_for_cloud is False
    assert ContextConfig(include_history_for_cloud=True).include_history_for_cloud is True
    assert DEFAULT_CONFIG["context"]["include_history_for_cloud"] is False
    assert "include_history_for_cloud: false" in create_default_config()


@pytest.mark.unit
@pytest.mark.parametrize("opted_in", [False, True])
def test_privacy_warning_mentions_the_setting(opted_in):
    from hai_sh.privacy import check_privacy_risks

    config = {"context": {"include_history_for_cloud": opted_in}}
    _risky, warnings = check_privacy_risks("openai", config)
    text = "\n".join(warnings)
    assert "include_history_for_cloud" in text
    assert ("is sent" in text) is opted_in


@pytest.mark.unit
@pytest.mark.parametrize("provider_name, expect_history", [("openai", False), ("anthropic", False), ("ollama", True)])
def test_main_sends_history_only_where_allowed(bash_history, provider_name, expect_history):
    """Through main(): the system prompt handed to the model call."""
    import io
    from unittest.mock import Mock, patch

    from hai_sh.__main__ import main

    config = _config(provider_name)
    seen = {}

    def fake_generate(**kwargs):
        seen["system_prompt"] = kwargs["system_prompt"]
        return {"explanation": "Lists files.", "command": "", "confidence": 90}

    fallback = Mock(provider=Mock(), provider_name=provider_name, had_fallback=False)
    with patch("sys.argv", ["hai", "--suggest-only", "what", "did", "I", "run"]), \
         patch("hai_sh.__main__.init_hai_directory", return_value=(True, None)), \
         patch("hai_sh.__main__.load_config", return_value=config), \
         patch("hai_sh.__main__.get_available_provider", return_value=fallback), \
         patch("hai_sh.__main__.generate_with_retry", side_effect=fake_generate), \
         patch("sys.stdout", new_callable=io.StringIO):
        assert main() == 0
    assert (SAFE in seen["system_prompt"]) is expect_history


# --- review round 1 on #133 ---------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize(
    "base_url, allowed",
    [
        (None, True),
        ("http://localhost:11434", True),
        ("http://127.0.0.1:11435", True),
        ("http://[::1]:11434", True),
        ("http://LOCALHOST:11434/", True),
        ("https://ollama.example.com", False),
        ("http://192.168.1.20:11434", False),
        ("http://gpu-box:11434", False),
        ("not a url", False),
    ],
)
def test_only_ollama_on_this_machine_counts_as_local(base_url, allowed):
    config = {"provider": "ollama", "context": {}}
    if base_url is not None:
        config["providers"] = {"ollama": {"base_url": base_url}}
    assert history_allowed_for(config) is allowed
    config["context"]["include_history_for_cloud"] = True
    assert history_allowed_for(config) is True


@pytest.mark.unit
def test_remote_ollama_gets_no_history_by_default(bash_history):
    config = _config("ollama")
    config["providers"] = {"ollama": {"base_url": "https://ollama.example.com"}}
    ctx = collect_context(config=config, query="what did I just run")
    assert SAFE not in build_system_prompt(ctx)


@pytest.mark.unit
def test_null_sections_are_tolerated():
    from hai_sh.privacy import check_privacy_risks

    assert check_privacy_risks("openai", {"context": None})[0] is True
    assert history_allowed_for({"provider": "openai", "context": None}) is False
    assert history_allowed_for({"provider": "ollama", "providers": None}) is True
    assert history_allowed_for({"provider": "ollama", "providers": {"ollama": None}}) is True


@pytest.mark.unit
def test_privacy_warning_respects_include_history_false():
    from hai_sh.privacy import check_privacy_risks

    config = {"context": {"include_history": False, "include_history_for_cloud": True}}
    text = "\n".join(check_privacy_risks("openai", config)[1])
    assert "is sent" not in text


@pytest.mark.unit
@pytest.mark.parametrize("opted_in", [False, True])
def test_privacy_warning_for_remote_ollama(opted_in):
    from hai_sh.privacy import check_privacy_risks

    remote = {
        "providers": {"ollama": {"base_url": "https://ollama.example.com"}},
        "context": {"include_history_for_cloud": opted_in},
    }
    risky, warnings = check_privacy_risks("ollama", remote)
    text = "\n".join(warnings)
    assert risky is True
    assert "another machine" in text
    assert "include_history_for_cloud" in text
    assert ("is sent" in text) is opted_in
    # Ollama on this machine: no warning, as before
    assert check_privacy_risks("ollama", {"providers": {"ollama": {"base_url": "http://localhost:11434"}}}) == (False, [])
    assert check_privacy_risks("ollama", {}) == (False, [])


@pytest.mark.unit
@pytest.mark.parametrize("opted_in", [False, True])
def test_cloud_offer_lists_recent_commands_only_when_they_are_sent(opted_in, capsys, monkeypatch):
    from hai_sh import model_flow

    config = {
        "context": {"include_history_for_cloud": opted_in},
        "providers": {"openai": {"api_key": "x", "model": "gpt-4o-mini"}},
    }
    monkeypatch.setattr(model_flow.m, "configured_cloud_providers", lambda c: [("openai", {})])
    monkeypatch.setattr(model_flow, "ask", lambda *a, **k: "n")
    assert model_flow.offer_cloud(config) is None
    out = capsys.readouterr().out
    assert ("recent commands" in out) is opted_in


@pytest.mark.unit
def test_cloud_offer_respects_include_history_false(capsys, monkeypatch):
    from hai_sh import model_flow

    config = {"context": {"include_history": False, "include_history_for_cloud": True}}
    monkeypatch.setattr(model_flow.m, "configured_cloud_providers", lambda c: [("openai", {})])
    monkeypatch.setattr(model_flow, "ask", lambda *a, **k: "n")
    model_flow.offer_cloud(config)
    assert "recent commands" not in capsys.readouterr().out


@pytest.mark.unit
@pytest.mark.parametrize(
    "config_path, named", [(None, "~/.hai/config.yaml"), ("/tmp/other.yaml", "/tmp/other.yaml")]
)
def test_cloud_offer_skips_anthropic_on_a_retired_model(config_path, named, capsys, monkeypatch):
    """
    The Ollama-unavailable fallback offers Anthropic even when it is not in
    the provider priority, so the start-up check never warned about a retired
    model there; accepting the offer then failed with a 404. The offer now
    says why Anthropic is skipped, names the file to fix, and moves on to the
    next configured provider without asking about Anthropic.
    """
    from pathlib import Path

    from hai_sh import model_flow

    monkeypatch.setattr(
        model_flow.m,
        "configured_cloud_providers",
        lambda c: [("openai", {"api_key": "x"}), ("anthropic", {"api_key": "y", "model": "claude-sonnet-4-5"})],
    )
    asked = []
    monkeypatch.setattr(model_flow, "ask", lambda q, *a, **k: asked.append(q) or "n")
    path = Path(config_path) if config_path else None
    assert model_flow.offer_cloud({}, path) is None
    out = capsys.readouterr().out
    assert "Anthropic is set up, but not offered" in out
    assert "claude-sonnet-4-5" in out and "claude-sonnet-5-5" in out
    assert named in out
    assert asked == ["Use OpenAI for this question only?"]


@pytest.mark.unit
def test_cloud_offer_still_offers_anthropic_on_a_current_model(capsys, monkeypatch):
    from hai_sh import model_flow

    monkeypatch.setattr(
        model_flow.m,
        "configured_cloud_providers",
        lambda c: [("anthropic", {"api_key": "y", "model": "claude-sonnet-5-5"})],
    )
    asked = []
    monkeypatch.setattr(model_flow, "ask", lambda q, *a, **k: asked.append(q) or "n")
    assert model_flow.offer_cloud({}) is None
    assert "not offered" not in capsys.readouterr().out
    assert asked == ["Use Anthropic for this question only?"]


@pytest.mark.unit
def test_cloud_offer_offers_a_retired_model_behind_a_gateway(capsys, monkeypatch):
    """Behind ANTHROPIC_BASE_URL a gateway may still serve the model, so
    Anthropic is offered and the gateway's own answer decides."""
    from hai_sh import model_flow

    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://gateway.example.com")
    monkeypatch.setattr(
        model_flow.m,
        "configured_cloud_providers",
        lambda c: [("anthropic", {"api_key": "y", "model": "claude-sonnet-4-5"})],
    )
    asked = []
    monkeypatch.setattr(model_flow, "ask", lambda q, *a, **k: asked.append(q) or "n")
    assert model_flow.offer_cloud({}) is None
    assert "not offered" not in capsys.readouterr().out
    assert asked == ["Use Anthropic for this question only?"]


@pytest.mark.unit
def test_ollama_unavailable_flow_passes_the_config_path(capsys, monkeypatch):
    from pathlib import Path

    from hai_sh import model_flow

    monkeypatch.setattr(
        model_flow.m,
        "configured_cloud_providers",
        lambda c: [("anthropic", {"api_key": "y", "model": "claude-sonnet-4-5"})],
    )
    monkeypatch.setattr(model_flow, "ask", lambda *a, **k: "y")
    choice = model_flow.ollama_unavailable_flow({}, ["Ollama is not running."], Path("/tmp/c.yaml"))
    assert choice is None
    out = capsys.readouterr().out
    assert "Ollama is not running." in out
    assert "/tmp/c.yaml" in out
