"""
Tests for configuration file loading and parsing.
"""

import os
from pathlib import Path

import pytest
import yaml

from hai_sh.config import (
    DEFAULT_CONFIG,
    ConfigError,
    ConfigLoadError,
    expand_env_vars,
    expand_env_vars_recursive,
    get_available_provider,
    get_config_value,
    get_provider_config,
    get_provider_priority_list,
    check_provider_availability,
    load_config,
    load_config_file,
    merge_configs,
    ProviderFallbackResult,
    validate_config,
)


@pytest.mark.unit
def test_expand_env_vars_basic(monkeypatch):
    """Test basic environment variable expansion."""
    monkeypatch.setenv("TEST_VAR", "hello")

    assert expand_env_vars("${TEST_VAR}") == "hello"
    assert expand_env_vars("$TEST_VAR") == "hello"
    assert expand_env_vars("prefix ${TEST_VAR} suffix") == "prefix hello suffix"
    assert expand_env_vars("prefix $TEST_VAR suffix") == "prefix hello suffix"


@pytest.mark.unit
def test_expand_env_vars_missing(monkeypatch):
    """Test expansion of missing environment variables."""
    # Make sure TEST_MISSING doesn't exist
    monkeypatch.delenv("TEST_MISSING", raising=False)

    assert expand_env_vars("${TEST_MISSING}") == ""
    assert expand_env_vars("$TEST_MISSING") == ""
    assert expand_env_vars("prefix ${TEST_MISSING} suffix") == "prefix  suffix"


@pytest.mark.unit
def test_expand_env_vars_multiple(monkeypatch):
    """Test expansion of multiple variables."""
    monkeypatch.setenv("VAR1", "hello")
    monkeypatch.setenv("VAR2", "world")

    result = expand_env_vars("${VAR1} ${VAR2}")
    assert result == "hello world"

    result = expand_env_vars("$VAR1 $VAR2")
    assert result == "hello world"


@pytest.mark.unit
def test_expand_env_vars_non_string():
    """Test that non-string values are returned unchanged."""
    assert expand_env_vars(123) == 123
    assert expand_env_vars(None) is None
    assert expand_env_vars(True) is True


@pytest.mark.unit
def test_expand_env_vars_recursive(monkeypatch):
    """Test recursive environment variable expansion."""
    monkeypatch.setenv("API_KEY", "secret123")
    monkeypatch.setenv("BASE_URL", "http://localhost")

    config = {
        "provider": "openai",
        "api_key": "${API_KEY}",
        "nested": {
            "url": "${BASE_URL}/api",
            "number": 42,
        },
    }

    result = expand_env_vars_recursive(config)

    assert result["api_key"] == "secret123"
    assert result["nested"]["url"] == "http://localhost/api"
    assert result["nested"]["number"] == 42


@pytest.mark.unit
def test_merge_configs_simple():
    """Test simple config merging."""
    base = {"a": 1, "b": 2}
    override = {"b": 3, "c": 4}

    result = merge_configs(base, override)

    assert result == {"a": 1, "b": 3, "c": 4}


@pytest.mark.unit
def test_merge_configs_nested():
    """Test nested config merging."""
    base = {
        "provider": "ollama",
        "providers": {
            "openai": {"model": "gpt-4"},
            "ollama": {"model": "llama3.2"},
        },
    }

    override = {
        "provider": "openai",
        "providers": {
            "openai": {"api_key": "sk-test"},
        },
    }

    result = merge_configs(base, override)

    assert result["provider"] == "openai"
    assert result["providers"]["openai"]["model"] == "gpt-4"
    assert result["providers"]["openai"]["api_key"] == "sk-test"
    assert result["providers"]["ollama"]["model"] == "llama3.2"


@pytest.mark.unit
def test_load_config_file_valid(tmp_path, monkeypatch):
    """Test loading valid config file."""
    config_dir = tmp_path / ".hai"
    config_dir.mkdir()
    config_file = config_dir / "config.yaml"

    config_data = {
        "provider": "openai",
    }

    with open(config_file, "w") as f:
        yaml.dump(config_data, f)

    monkeypatch.setenv("HOME", str(tmp_path))

    config = load_config_file(config_file)

    assert config["provider"] == "openai"


@pytest.mark.unit
def test_load_config_file_missing(tmp_path, monkeypatch):
    """Test loading missing config file initializes directory."""
    monkeypatch.setenv("HOME", str(tmp_path))

    # First load should create the config
    config = load_config_file()

    # Config file should now exist
    config_path = tmp_path / ".hai" / "config.yaml"
    assert config_path.exists()


@pytest.mark.unit
def test_load_config_file_invalid_yaml(tmp_path, monkeypatch):
    """Test loading file with invalid YAML."""
    config_dir = tmp_path / ".hai"
    config_dir.mkdir()
    config_file = config_dir / "config.yaml"

    # Write invalid YAML
    config_file.write_text("invalid: yaml: content:\n  bad indentation")

    monkeypatch.setenv("HOME", str(tmp_path))

    with pytest.raises(ConfigLoadError, match="Invalid YAML syntax"):
        load_config_file(config_file)


@pytest.mark.unit
def test_load_config_file_not_dict(tmp_path, monkeypatch):
    """Test loading file that doesn't contain a dictionary."""
    config_dir = tmp_path / ".hai"
    config_dir.mkdir()
    config_file = config_dir / "config.yaml"

    # Write a list instead of dict
    config_file.write_text("- item1\n- item2\n")

    monkeypatch.setenv("HOME", str(tmp_path))

    with pytest.raises(ConfigLoadError, match="must contain a dictionary"):
        load_config_file(config_file)


@pytest.mark.unit
def test_load_config_file_empty(tmp_path, monkeypatch):
    """Test loading empty config file."""
    config_dir = tmp_path / ".hai"
    config_dir.mkdir()
    config_file = config_dir / "config.yaml"

    config_file.write_text("")

    monkeypatch.setenv("HOME", str(tmp_path))

    config = load_config_file(config_file)
    assert config == {}


@pytest.mark.unit
def test_load_config_with_defaults(tmp_path, monkeypatch):
    """Test that load_config applies defaults."""
    config_dir = tmp_path / ".hai"
    config_dir.mkdir()
    config_file = config_dir / "config.yaml"

    # Minimal config
    config_file.write_text("provider: openai\n")

    monkeypatch.setenv("HOME", str(tmp_path))

    # Test with Pydantic validation (default)
    config = load_config()
    assert config.provider == "openai"
    assert config.providers is not None
    assert config.context is not None
    assert config.output is not None

    # Test without Pydantic validation (returns dict)
    config_dict = load_config(use_pydantic=False)
    assert config_dict["provider"] == "openai"
    assert "providers" in config_dict
    assert "context" in config_dict
    assert "output" in config_dict


@pytest.mark.unit
def test_load_config_without_defaults(tmp_path, monkeypatch):
    """Test loading config without applying defaults."""
    config_dir = tmp_path / ".hai"
    config_dir.mkdir()
    config_file = config_dir / "config.yaml"

    config_file.write_text("provider: openai\n")

    monkeypatch.setenv("HOME", str(tmp_path))

    # Without defaults, we get minimal config - Pydantic will still fill in model defaults
    config = load_config(use_defaults=False, use_pydantic=False)

    # Should only have what's in the file
    assert config["provider"] == "openai"
    assert "providers" not in config


@pytest.mark.unit
def test_load_config_env_expansion(tmp_path, monkeypatch):
    """Test environment variable expansion in config."""
    config_dir = tmp_path / ".hai"
    config_dir.mkdir()
    config_file = config_dir / "config.yaml"

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("MY_API_KEY", "secret123")

    config_content = """
provider: openai
providers:
  openai:
    api_key: ${MY_API_KEY}
"""
    config_file.write_text(config_content)

    # Test with Pydantic (default)
    config = load_config()
    assert config.providers.openai.api_key == "secret123"

    # Test without Pydantic (returns dict)
    config_dict = load_config(use_pydantic=False)
    assert config_dict["providers"]["openai"]["api_key"] == "secret123"


@pytest.mark.unit
def test_load_config_no_env_expansion(tmp_path, monkeypatch):
    """Test loading config without env var expansion."""
    config_dir = tmp_path / ".hai"
    config_dir.mkdir()
    config_file = config_dir / "config.yaml"

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("MY_API_KEY", "secret123")

    config_content = """
provider: openai
providers:
  openai:
    api_key: ${MY_API_KEY}
"""
    config_file.write_text(config_content)

    # Test without Pydantic (returns dict)
    config = load_config(expand_vars=False, use_pydantic=False)

    assert config["providers"]["openai"]["api_key"] == "${MY_API_KEY}"


@pytest.mark.unit
def test_validate_config_valid():
    """Test validating a valid config."""
    config = {
        "provider": "ollama",
        "providers": {
            "ollama": {"model": "llama3.2"},
        },
    }

    warnings = validate_config(config)
    assert len(warnings) == 0


@pytest.mark.unit
def test_validate_config_unknown_provider():
    """Test validation warns about unknown provider."""
    config = {"provider": "unknown"}

    warnings = validate_config(config)
    assert len(warnings) > 0
    assert any("Unknown provider" in w for w in warnings)


@pytest.mark.unit
def test_validate_config_missing_provider_config():
    """Test validation warns when provider config is missing."""
    config = {
        "provider": "openai",
        "providers": {
            "ollama": {"model": "llama3.2"},
        },
    }

    warnings = validate_config(config)
    assert len(warnings) > 0
    assert any("no configuration found" in w for w in warnings)


@pytest.mark.unit
def test_validate_config_missing_api_key():
    """Test validation warns about missing API keys."""
    config = {
        "provider": "openai",
        "providers": {
            "openai": {"model": "gpt-4"},
        },
    }

    warnings = validate_config(config)
    assert len(warnings) > 0
    assert any("api_key" in w.lower() for w in warnings)


@pytest.mark.unit
def test_validate_config_leaves_retired_model_to_the_run():
    """The retired-model warning is decided after --provider/--model apply
    (retired_model_notice), so the loader's validator does not give it."""
    config = {
        "provider": "anthropic",
        "providers": {
            "anthropic": {"api_key": "sk-ant-x", "model": "claude-sonnet-4-5"},
        },
    }

    warnings = validate_config(config)

    assert not [w for w in warnings if "retired" in w]


@pytest.mark.unit
@pytest.mark.parametrize("section", [[], "x", 3, None])
def test_validate_config_tolerates_non_mapping_provider_section(section):
    """A provider section that is not a mapping warns about the key, never raises."""
    config = {
        "provider": "anthropic",
        "providers": {"anthropic": section, "openai": section},
    }

    warnings = validate_config(config)

    assert any("Anthropic provider configured but 'api_key' not set" in w for w in warnings)
    assert any("OpenAI provider configured but 'api_key' not set" in w for w in warnings)


@pytest.mark.unit
def test_get_provider_config_default():
    """Test getting provider config using default provider."""
    config = {
        "provider": "ollama",
        "providers": {
            "ollama": {"base_url": "http://localhost:11434"},
        },
    }

    provider_config = get_provider_config(config)
    assert provider_config["base_url"] == "http://localhost:11434"


@pytest.mark.unit
def test_get_provider_config_specific():
    """Test getting specific provider config."""
    config = {
        "provider": "ollama",
        "providers": {
            "ollama": {"base_url": "http://localhost:11434"},
            "openai": {"api_key": "sk-test"},
        },
    }

    provider_config = get_provider_config(config, "openai")
    assert provider_config["api_key"] == "sk-test"


@pytest.mark.unit
def test_get_provider_config_missing():
    """Test getting missing provider config raises error."""
    config = {
        "provider": "ollama",
        "providers": {},
    }

    with pytest.raises(ConfigError, match="not found"):
        get_provider_config(config)


@pytest.mark.unit
def test_get_provider_config_no_providers():
    """Test error when providers section missing."""
    config = {"provider": "ollama"}

    with pytest.raises(ConfigError, match="No 'providers' section"):
        get_provider_config(config)


@pytest.mark.unit
def test_get_config_value_simple():
    """Test getting simple config value."""
    config = {"provider": "ollama", "provider_priority": None}

    assert get_config_value(config, "provider") == "ollama"
    assert get_config_value(config, "provider_priority") is None


@pytest.mark.unit
def test_get_config_value_nested():
    """Test getting nested config value with dot notation."""
    config = {
        "providers": {
            "ollama": {
                "base_url": "http://localhost:11434",
            }
        }
    }

    assert get_config_value(config, "providers.ollama.base_url") == "http://localhost:11434"


@pytest.mark.unit
def test_get_config_value_missing():
    """Test getting missing config value returns default."""
    config = {"provider": "ollama"}

    assert get_config_value(config, "missing") is None
    assert get_config_value(config, "missing", "default") == "default"
    assert get_config_value(config, "nested.missing.key", 42) == 42


@pytest.mark.unit
def test_default_config_structure():
    """Test that DEFAULT_CONFIG has expected structure."""
    assert "provider" in DEFAULT_CONFIG
    assert "providers" in DEFAULT_CONFIG
    assert "context" in DEFAULT_CONFIG
    assert "output" in DEFAULT_CONFIG

    # Check providers
    assert "openai" in DEFAULT_CONFIG["providers"]
    assert "anthropic" in DEFAULT_CONFIG["providers"]
    assert "ollama" in DEFAULT_CONFIG["providers"]

    # Check context settings
    assert "include_history" in DEFAULT_CONFIG["context"]
    assert "include_git_state" in DEFAULT_CONFIG["context"]

    # Check output settings
    assert "show_conversation" in DEFAULT_CONFIG["output"]
    assert "use_colors" in DEFAULT_CONFIG["output"]


@pytest.mark.unit
def test_load_config_warnings(tmp_path, monkeypatch):
    """Test that config warnings are included in result."""
    config_dir = tmp_path / ".hai"
    config_dir.mkdir()
    config_file = config_dir / "config.yaml"

    # Config with issues that should generate warnings (without Pydantic)
    config_content = """
provider: unknown_provider
"""
    config_file.write_text(config_content)

    monkeypatch.setenv("HOME", str(tmp_path))

    # With Pydantic validation (default), invalid provider raises error
    from hai_sh.config import ConfigValidationError

    with pytest.raises(ConfigValidationError, match="Configuration validation failed"):
        load_config()

    # Without Pydantic, warnings are included in dict
    config = load_config(use_pydantic=False)
    assert "_warnings" in config
    assert len(config["_warnings"]) > 0


@pytest.mark.unit
def test_load_config_retired_warning_names_the_loaded_file(tmp_path, monkeypatch):
    """The retired-model warning points at the file load_config read, not
    at ~/.hai/config.yaml, when another file was loaded."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)
    custom = tmp_path / "elsewhere" / "hai.yaml"
    custom.parent.mkdir()
    custom.write_text(
        "provider: anthropic\n"
        "providers:\n"
        "  anthropic:\n"
        "    api_key: sk-ant-test\n"
        "    model: claude-sonnet-4-5\n"
    )

    config = load_config(config_path=custom, use_pydantic=True)

    retired = [w for w in config._warnings if "was retired" in w]
    assert len(retired) == 1
    assert str(custom) in retired[0]
    assert "~/.hai/config.yaml" not in retired[0]


@pytest.mark.unit
def test_load_config_deprecated_model_field_warning(tmp_path, monkeypatch):
    """Test that deprecated top-level model field triggers a warning."""
    import warnings

    config_dir = tmp_path / ".hai"
    config_dir.mkdir()
    config_file = config_dir / "config.yaml"

    # Config with deprecated top-level model field
    config_content = """
provider: ollama
model: llama3.2
"""
    config_file.write_text(config_content)

    monkeypatch.setenv("HOME", str(tmp_path))

    # Capture deprecation warnings
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        config = load_config()

        # Verify a DeprecationWarning was raised
        assert len(w) == 1
        assert issubclass(w[0].category, DeprecationWarning)

        # Verify warning message contains expected guidance
        warning_message = str(w[0].message)
        assert "top-level 'model' field" in warning_message
        assert "deprecated" in warning_message
        assert "providers.ollama.model" in warning_message

    # Verify the model field was removed from the config (no attribute error)
    assert not hasattr(config, "model") or "model" not in dir(config)
    # Verify config still works correctly
    assert config.provider == "ollama"


@pytest.mark.unit
def test_load_config_deprecated_model_field_removed(tmp_path, monkeypatch):
    """Test that deprecated top-level model field is removed from config."""
    import warnings

    config_dir = tmp_path / ".hai"
    config_dir.mkdir()
    config_file = config_dir / "config.yaml"

    # Config with deprecated top-level model field and custom provider
    config_content = """
provider: openai
model: gpt-4
providers:
  openai:
    api_key: sk-test
    model: gpt-4o-mini
"""
    config_file.write_text(config_content)

    monkeypatch.setenv("HOME", str(tmp_path))

    # Suppress the warning and just check the config
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        config = load_config()

    # Verify config loaded successfully without the deprecated field
    assert config.provider == "openai"
    # Provider-specific model should still work
    assert config.providers.openai.model == "gpt-4o-mini"


# --- Provider Priority List Tests ---


@pytest.mark.unit
def test_get_provider_priority_list_with_priority():
    """Test get_provider_priority_list with provider_priority set."""
    config = {
        "provider_priority": ["ollama", "openai", "anthropic"],
        "provider": "local",
    }
    result = get_provider_priority_list(config)
    assert result == ["ollama", "openai", "anthropic"]


@pytest.mark.unit
def test_get_provider_priority_list_without_priority():
    """Test get_provider_priority_list falls back to provider field."""
    config = {
        "provider": "anthropic",
    }
    result = get_provider_priority_list(config)
    assert result == ["anthropic"]


@pytest.mark.unit
def test_get_provider_priority_list_default():
    """Test get_provider_priority_list defaults to ollama."""
    config = {}
    result = get_provider_priority_list(config)
    assert result == ["ollama"]


@pytest.mark.unit
def test_default_config_includes_provider_priority():
    """Test that DEFAULT_CONFIG includes provider_priority field."""
    assert "provider_priority" in DEFAULT_CONFIG
    assert DEFAULT_CONFIG["provider_priority"] is None


# --- Check Provider Availability Tests ---


@pytest.mark.unit
def test_check_provider_availability_missing_provider():
    """Test check_provider_availability with unregistered provider."""
    success, provider, error = check_provider_availability("nonexistent", {})
    assert success is False
    assert provider is None
    assert "not registered" in error.lower() or "not found" in error.lower()


@pytest.mark.unit
def test_check_provider_availability_invalid_config():
    """Test check_provider_availability with invalid config."""
    # OpenAI requires API key starting with sk-
    success, provider, error = check_provider_availability("openai", {"api_key": "invalid-key"})
    assert success is False
    assert provider is None
    assert error is not None


@pytest.mark.unit
def test_check_provider_availability_ollama_not_running():
    """Test check_provider_availability with unavailable Ollama."""
    # Use a port that shouldn't have Ollama running
    success, provider, error = check_provider_availability(
        "ollama", {"base_url": "http://localhost:99999", "model": "test"}
    )
    assert success is False
    assert provider is None
    # Error should mention unavailability
    assert error is not None


# --- Provider Fallback Result Tests ---


@pytest.mark.unit
def test_provider_fallback_result_no_fallback():
    """Test ProviderFallbackResult when no fallback occurred."""
    result = ProviderFallbackResult(
        provider="mock_provider", provider_name="ollama", failed_providers=[]
    )
    assert result.had_fallback is False
    assert result.provider_name == "ollama"


@pytest.mark.unit
def test_provider_fallback_result_with_fallback():
    """Test ProviderFallbackResult when fallback occurred."""
    result = ProviderFallbackResult(
        provider="mock_provider",
        provider_name="openai",
        failed_providers=[
            ("ollama", "Cannot connect to Ollama"),
        ],
    )
    assert result.had_fallback is True
    assert result.provider_name == "openai"
    assert len(result.failed_providers) == 1


@pytest.mark.unit
def test_provider_fallback_result_multiple_failures():
    """Test ProviderFallbackResult with multiple failures."""
    result = ProviderFallbackResult(
        provider="mock_provider",
        provider_name="anthropic",
        failed_providers=[
            ("ollama", "Cannot connect to Ollama"),
            ("openai", "Invalid API key"),
        ],
    )
    assert result.had_fallback is True
    assert result.provider_name == "anthropic"
    assert len(result.failed_providers) == 2


# --- Get Available Provider Tests ---


@pytest.mark.unit
def test_get_available_provider_all_fail():
    """Test get_available_provider raises when all providers fail."""
    config = {
        "provider_priority": ["ollama"],
        "providers": {
            "ollama": {
                "base_url": "http://localhost:99999",  # Invalid port
                "model": "test",
            }
        },
    }
    with pytest.raises(ConfigError, match="No providers available"):
        get_available_provider(config)


@pytest.mark.unit
def test_get_available_provider_single_provider_fails():
    """Test get_available_provider with single unavailable provider."""
    config = {
        "provider": "ollama",
        "providers": {
            "ollama": {
                "base_url": "http://localhost:99999",  # Invalid port
                "model": "test",
            }
        },
    }
    with pytest.raises(ConfigError, match="No providers available"):
        get_available_provider(config)


@pytest.mark.unit
def test_get_available_provider_callback_called():
    """Test get_available_provider calls on_fallback callback."""
    fallback_calls = []

    def on_fallback(failed, error, next_provider):
        fallback_calls.append((failed, next_provider))

    config = {
        "provider_priority": ["ollama", "openai"],
        "providers": {
            "ollama": {
                "base_url": "http://localhost:99999",
                "model": "test",
            },
            "openai": {
                "api_key": "invalid",  # Will fail validation
            },
        },
    }

    # Both should fail, but callback should be called when first fails
    try:
        get_available_provider(config, on_fallback=on_fallback)
    except ConfigError:
        pass

    # Callback should have been called when ollama failed
    assert len(fallback_calls) >= 1
    assert fallback_calls[0][0] == "ollama"
    assert fallback_calls[0][1] == "openai"


@pytest.mark.unit
def test_get_available_provider_error_message_details():
    """Test get_available_provider includes details in error message."""
    config = {
        "provider_priority": ["ollama", "openai"],
        "providers": {
            "ollama": {
                "base_url": "http://localhost:99999",
                "model": "test",
            },
            "openai": {
                "api_key": "invalid",
            },
        },
    }

    with pytest.raises(ConfigError) as exc_info:
        get_available_provider(config)

    error_message = str(exc_info.value)
    # Should list both providers that were tried
    assert "ollama" in error_message.lower()
    assert "openai" in error_message.lower()
    assert "Tried 2 provider" in error_message


@pytest.mark.unit
def test_default_ollama_settings_are_the_evaluated_ones():
    """The default Ollama entry carries the settings the eval chose."""
    ollama = DEFAULT_CONFIG["providers"]["ollama"]
    assert ollama["model"] == "gemma4:e2b"
    assert ollama["format"] == "schema"
    assert ollama["temperature"] == 0
    assert ollama["think"] is False
    assert ollama["options"] == {"num_predict": 1024}


@pytest.mark.unit
def test_default_ollama_settings_build_a_constrained_payload():
    """A provider built from the defaults asks Ollama for hai's schema."""
    from hai_sh.prompt import RESPONSE_JSON_SCHEMA
    from hai_sh.providers.ollama import OllamaProvider

    provider = OllamaProvider(dict(DEFAULT_CONFIG["providers"]["ollama"]))
    payload = provider.build_payload("list files", system_prompt="sys")
    assert payload["model"] == "gemma4:e2b"
    assert payload["format"] == RESPONSE_JSON_SCHEMA
    assert payload["think"] is False
    assert payload["options"] == {"temperature": 0, "num_predict": 1024}


@pytest.mark.unit
def test_user_model_override_keeps_default_ollama_settings():
    """A config that only names another model still gets the constrained settings."""
    merged = merge_configs(DEFAULT_CONFIG, {"providers": {"ollama": {"model": "llama3.2"}}})
    ollama = merged["providers"]["ollama"]
    assert ollama["model"] == "llama3.2"
    assert ollama["format"] == "schema"
    assert ollama["temperature"] == 0


@pytest.mark.unit
@pytest.mark.parametrize("model", [["claude-sonnet-4-5"], {"name": "x"}, None, 3])
def test_validate_config_tolerates_non_string_anthropic_model(model):
    """A list or mapping model value is not a retired model and must not raise."""
    config = {
        "provider": "anthropic",
        "providers": {"anthropic": {"api_key": "sk-ant-x", "model": model}},
    }

    warnings = validate_config(config)

    assert not [w for w in warnings if "retired" in w]


@pytest.mark.unit
def test_retired_model_notice_handles_missing_sections():
    """No providers section, or a malformed one, gives no notice and no error."""
    from hai_sh.config import retired_model_notice

    assert retired_model_notice({"provider": "anthropic"}) is None
    assert retired_model_notice({"provider": "anthropic", "providers": []}) is None
    assert retired_model_notice({"provider": "anthropic", "providers": {"anthropic": "x"}}) is None
    assert (
        retired_model_notice(
            {"provider": "anthropic", "providers": {"anthropic": {"model": "claude-sonnet-5-5"}}}
        )
        is None
    )


@pytest.mark.unit
def test_retired_model_notice_in_app_mode_follows_provider_only():
    """App mode ignores provider_priority, so only ``provider`` decides."""
    from hai_sh.config import retired_model_notice

    providers = {"anthropic": {"model": "claude-sonnet-4-5"}}
    in_priority = {
        "provider": "ollama",
        "provider_priority": ["ollama", "anthropic"],
        "providers": providers,
    }
    assert retired_model_notice(in_priority) is not None
    assert retired_model_notice(in_priority, app_mode=True) is None
    assert "was retired" in retired_model_notice(
        {"provider": "anthropic", "providers": providers}, app_mode=True
    )


@pytest.mark.unit
def test_retired_model_notice_names_the_given_config_file(tmp_path):
    """The fix names the config file this run loaded, when one is given."""
    from hai_sh.config import retired_model_notice

    config = {"provider": "anthropic", "providers": {"anthropic": {"model": "claude-sonnet-4-5"}}}
    custom = tmp_path / "work.yaml"

    assert f"in {custom}" in retired_model_notice(config, config_path=custom)
    assert "in ~/.hai/config.yaml" in retired_model_notice(config)


# --- A retired Anthropic model in the priority chain (PR #139 review) ---


@pytest.mark.unit
def test_check_provider_availability_refuses_a_retired_anthropic_model():
    """A retired model fails every request, so the provider is not available.

    It is refused before the provider is built: no request is made to learn
    what the config already says.
    """
    from unittest.mock import patch

    with patch("hai_sh.providers.get_provider") as get_provider:
        success, provider, error = check_provider_availability(
            "anthropic", {"api_key": "sk-ant-test", "model": "claude-sonnet-4-5"}
        )

    assert success is False
    assert provider is None
    assert "claude-sonnet-4-5" in error
    assert "retired" in error
    get_provider.assert_not_called()


@pytest.mark.unit
def test_get_available_provider_falls_back_past_a_retired_anthropic_model():
    """With Anthropic first on a retired model, the next provider answers."""
    from unittest.mock import MagicMock, patch

    ollama = MagicMock()
    ollama.check_availability.return_value = (True, None)
    calls = []

    def fake_get_provider(name, provider_config):
        calls.append(name)
        return ollama

    config = {
        "provider_priority": ["anthropic", "ollama"],
        "providers": {
            "anthropic": {"api_key": "sk-ant-test", "model": "claude-sonnet-4-5"},
            "ollama": {"base_url": "http://localhost:11434", "model": "qwen3"},
        },
    }
    fallbacks = []
    with patch("hai_sh.providers.get_provider", side_effect=fake_get_provider):
        result = get_available_provider(config, on_fallback=lambda *args: fallbacks.append(args))

    assert result.provider_name == "ollama"
    assert result.provider is ollama
    assert calls == ["ollama"]
    assert [name for name, _ in result.failed_providers] == ["anthropic"]
    # The fallback line is cut at 50 characters: the model's name must fit
    failed, error, next_provider = fallbacks[0]
    assert (failed, next_provider) == ("anthropic", "ollama")
    assert "claude-sonnet-4-5" in error[:50]


@pytest.mark.unit
def test_get_available_provider_keeps_anthropic_on_a_current_model():
    """Only a retired model is skipped; a current one is used as before."""
    from unittest.mock import MagicMock, patch

    anthropic = MagicMock(spec=["is_available"])
    anthropic.is_available.return_value = True
    config = {
        "provider_priority": ["anthropic", "ollama"],
        "providers": {
            "anthropic": {"api_key": "sk-ant-test", "model": "claude-sonnet-5-5"},
        },
    }
    with patch("hai_sh.providers.get_provider", return_value=anthropic):
        result = get_available_provider(config)

    assert result.provider_name == "anthropic"
    assert result.had_fallback is False


@pytest.mark.unit
def test_get_available_provider_names_the_retired_model_when_nothing_else_works():
    """With Anthropic alone, the error says why it was refused."""
    config = {
        "provider_priority": ["anthropic"],
        "providers": {
            "anthropic": {"api_key": "sk-ant-test", "model": "claude-sonnet-4-5"},
        },
    }
    with pytest.raises(ConfigError, match="claude-sonnet-4-5.*retired"):
        get_available_provider(config)


def test_check_provider_availability_tolerates_a_malformed_anthropic_section():
    """A non-mapping anthropic section must not crash the retired-model check.

    The chain handled it before the check existed (get_provider's error is
    caught), so it must still fall through to that handling.
    """
    success, provider, error = check_provider_availability("anthropic", [])

    assert success is False
    assert provider is None
    assert error


def test_get_available_provider_falls_back_past_a_malformed_anthropic_section():
    config = {
        "provider_priority": ["anthropic", "ollama"],
        "providers": {
            "anthropic": [],
            "ollama": {"base_url": "http://localhost:11434", "model": "llama3.2"},
        },
    }
    from unittest.mock import MagicMock, patch

    ollama = MagicMock()
    ollama.check_availability.return_value = (True, None)

    def fake_get_provider(name, provider_config):
        if name == "ollama":
            return ollama
        raise ValueError("bad anthropic section")

    with patch("hai_sh.providers.get_provider", side_effect=fake_get_provider):
        result = get_available_provider(config)

    assert result.provider is ollama
    assert result.provider_name == "ollama"


# --- A retired model behind a custom endpoint (PR #139, eighth review) ---


@pytest.mark.unit
def test_check_provider_availability_leaves_a_retired_model_to_a_gateway(monkeypatch):
    """Behind ANTHROPIC_BASE_URL (a gateway that may still serve the model),
    the provider is built and asked, not refused on its name."""
    from unittest.mock import MagicMock, patch

    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://gateway.example.com")
    gateway = MagicMock()
    gateway.check_availability.return_value = (True, None)
    with patch("hai_sh.providers.get_provider", return_value=gateway) as get_provider:
        success, provider, error = check_provider_availability(
            "anthropic", {"api_key": "sk-ant-test", "model": "claude-sonnet-4-5"}
        )

    assert success is True
    assert provider is gateway
    get_provider.assert_called_once()


@pytest.mark.unit
def test_anthropics_own_base_url_still_refuses_a_retired_model(monkeypatch):
    """Setting ANTHROPIC_BASE_URL to Anthropic's own API is not a gateway."""
    from unittest.mock import patch

    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://api.anthropic.com/")
    with patch("hai_sh.providers.get_provider") as get_provider:
        success, _provider, error = check_provider_availability(
            "anthropic", {"api_key": "sk-ant-test", "model": "claude-sonnet-4-5"}
        )

    assert success is False
    assert "retired" in error
    get_provider.assert_not_called()


@pytest.mark.unit
def test_retired_model_notice_is_silent_behind_a_gateway(monkeypatch):
    """No warning about a retired model the gateway may still serve."""
    from hai_sh.config import retired_model_notice

    config = {
        "provider": "anthropic",
        "providers": {"anthropic": {"model": "claude-sonnet-4-5"}},
    }
    assert retired_model_notice(config) is not None
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://gateway.example.com")
    assert retired_model_notice(config) is None


# An ANTHROPIC_BASE_URL that urlparse cannot read (an unclosed IPv6
# bracket) must not stop hai before the fallback runs. It is not
# Anthropic's own address, so it counts as a custom endpoint.
MALFORMED_BASE_URL = "http://[::1"


def test_uses_custom_endpoint_treats_an_unreadable_base_url_as_custom(monkeypatch):
    from hai_sh.providers.anthropic_models import uses_custom_endpoint

    monkeypatch.setenv("ANTHROPIC_BASE_URL", MALFORMED_BASE_URL)
    assert uses_custom_endpoint() is True


@pytest.mark.parametrize(
    "base_url, custom",
    [
        ("https://api.anthropic.com", False),
        ("https://api.anthropic.com:443/", False),
        ("https://API.Anthropic.com/v1", False),
        ("https://api.anthropic.com:8443", True),
        ("http://api.anthropic.com:8080/", True),
        ("http://api.anthropic.com", True),
        ("http://api.anthropic.com:443", True),
        ("https://gateway.example.com", True),
    ],
)
def test_uses_custom_endpoint_counts_another_port_as_custom(monkeypatch, base_url, custom):
    """Anthropic's host over plain HTTP, or on a port other than 443, is
    something else answering under that name, so the retired-model checks stay off there."""
    from hai_sh.providers.anthropic_models import uses_custom_endpoint

    monkeypatch.setenv("ANTHROPIC_BASE_URL", base_url)
    assert uses_custom_endpoint() is custom


def test_uses_custom_endpoint_treats_an_unreadable_port_as_custom(monkeypatch):
    from hai_sh.providers.anthropic_models import uses_custom_endpoint

    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://api.anthropic.com:notaport")
    assert uses_custom_endpoint() is True


def test_retired_model_notice_survives_an_unreadable_base_url(monkeypatch):
    from hai_sh.config import retired_model_notice

    monkeypatch.setenv("ANTHROPIC_BASE_URL", MALFORMED_BASE_URL)
    config = {
        "provider": "anthropic",
        "providers": {"anthropic": {"model": "claude-sonnet-4-5"}},
    }
    assert retired_model_notice(config) is None


def test_get_available_provider_falls_back_with_an_unreadable_base_url(monkeypatch):
    from unittest.mock import MagicMock, patch

    monkeypatch.setenv("ANTHROPIC_BASE_URL", MALFORMED_BASE_URL)
    config = {
        "provider_priority": ["anthropic", "ollama"],
        "providers": {
            "anthropic": {"model": "claude-sonnet-4-5"},
            "ollama": {"base_url": "http://localhost:11434", "model": "llama3.2"},
        },
    }
    ollama = MagicMock()
    ollama.check_availability.return_value = (True, None)

    def fake_get_provider(name, provider_config):
        if name == "ollama":
            return ollama
        raise ValueError("Invalid IPv6 URL")

    with patch("hai_sh.providers.get_provider", side_effect=fake_get_provider):
        result = get_available_provider(config)

    assert result.provider is ollama
