"""
Tests for Anthropic provider implementation.
"""

from typing import Any
from unittest.mock import Mock, patch, MagicMock

import pytest

from hai_sh.providers.anthropic import AnthropicProvider, ANTHROPIC_AVAILABLE


# Skip all tests if anthropic is not installed
pytestmark = pytest.mark.skipif(
    not ANTHROPIC_AVAILABLE,
    reason="anthropic package not installed"
)


@pytest.fixture
def valid_config():
    """Valid Anthropic configuration."""
    return {
        "api_key": "sk-ant-test-key-1234567890",
        "model": "claude-sonnet-5-5",
        "timeout": 30,
        "max_tokens": 1000,
    }


@pytest.fixture
def minimal_config():
    """Minimal valid Anthropic configuration."""
    return {
        "api_key": "sk-ant-test-key"
    }


@pytest.fixture
def mock_anthropic_client():
    """Mock Anthropic client for testing."""
    with patch('hai_sh.providers.anthropic.Anthropic') as mock:
        yield mock


# ============================================================================
# Configuration Validation Tests
# ============================================================================


@pytest.mark.unit
def test_validate_config_valid(mock_anthropic_client, valid_config):
    """Test validation with valid configuration."""
    provider = AnthropicProvider(valid_config)
    assert provider.validate_config(valid_config) is True


@pytest.mark.unit
def test_validate_config_minimal(mock_anthropic_client, minimal_config):
    """Test validation with minimal valid configuration."""
    provider = AnthropicProvider(minimal_config)
    assert provider.validate_config(minimal_config) is True


@pytest.mark.unit
def test_validate_config_missing_api_key():
    """Test validation fails without API key."""
    config = {"model": "claude-sonnet-5-5"}

    with pytest.raises(ValueError, match="Invalid configuration"):
        AnthropicProvider(config)


@pytest.mark.unit
def test_validate_config_empty_api_key():
    """Test validation fails with empty API key."""
    config = {"api_key": ""}

    with pytest.raises(ValueError, match="Invalid configuration"):
        AnthropicProvider(config)


@pytest.mark.unit
def test_validate_config_invalid_api_key_format():
    """Test validation fails with invalid API key format."""
    config = {"api_key": "invalid-key"}

    with pytest.raises(ValueError, match="Invalid configuration"):
        AnthropicProvider(config)


@pytest.mark.unit
def test_validate_config_invalid_openai_key_format():
    """Test validation fails with OpenAI-style API key."""
    config = {"api_key": "sk-test-key"}  # Missing 'ant' prefix

    with pytest.raises(ValueError, match="Invalid configuration"):
        AnthropicProvider(config)


@pytest.mark.unit
def test_validate_config_invalid_timeout(mock_anthropic_client):
    """Test validation fails with invalid timeout."""
    provider = AnthropicProvider({"api_key": "sk-ant-test"})

    assert provider.validate_config({"api_key": "sk-ant-test", "timeout": -1}) is False
    assert provider.validate_config({"api_key": "sk-ant-test", "timeout": 0}) is False
    assert provider.validate_config({"api_key": "sk-ant-test", "timeout": "30"}) is False


@pytest.mark.unit
def test_validate_config_invalid_max_tokens(mock_anthropic_client):
    """Test validation fails with invalid max_tokens."""
    provider = AnthropicProvider({"api_key": "sk-ant-test"})

    assert provider.validate_config({"api_key": "sk-ant-test", "max_tokens": -1}) is False
    assert provider.validate_config({"api_key": "sk-ant-test", "max_tokens": 0}) is False
    assert provider.validate_config({"api_key": "sk-ant-test", "max_tokens": 1.5}) is False


@pytest.mark.unit
def test_validate_config_invalid_temperature(mock_anthropic_client):
    """Test validation fails with invalid temperature."""
    provider = AnthropicProvider({"api_key": "sk-ant-test"})

    assert provider.validate_config({"api_key": "sk-ant-test", "temperature": -0.1}) is False
    assert provider.validate_config({"api_key": "sk-ant-test", "temperature": 1.1}) is False


@pytest.mark.unit
def test_validate_config_valid_temperature_range(mock_anthropic_client):
    """Test validation succeeds with valid temperature range."""
    provider = AnthropicProvider({"api_key": "sk-ant-test"})

    assert provider.validate_config({"api_key": "sk-ant-test", "temperature": 0.0}) is True
    assert provider.validate_config({"api_key": "sk-ant-test", "temperature": 0.5}) is True
    assert provider.validate_config({"api_key": "sk-ant-test", "temperature": 1.0}) is True


# ============================================================================
# Provider Initialization Tests
# ============================================================================


@pytest.mark.unit
def test_provider_initialization(mock_anthropic_client, valid_config):
    """Test provider initialization with valid config."""
    provider = AnthropicProvider(valid_config)

    assert provider.config == valid_config
    assert provider.model == "claude-sonnet-5-5"
    assert provider.max_tokens == 1000


@pytest.mark.unit
def test_provider_initialization_defaults(mock_anthropic_client, minimal_config):
    """Test provider initialization with default values."""
    provider = AnthropicProvider(minimal_config)

    assert provider.model == "claude-sonnet-5-5"
    assert provider.max_tokens == 1000


@pytest.mark.unit
def test_provider_name(mock_anthropic_client):
    """Test provider name property."""
    provider = AnthropicProvider({"api_key": "sk-ant-test"})

    assert provider.name == "anthropic"


# ============================================================================
# is_available Tests
# ============================================================================


@pytest.mark.unit
def test_is_available_with_api_key(mock_anthropic_client):
    """Test is_available returns True with API key."""
    provider = AnthropicProvider({"api_key": "sk-ant-test"})

    assert provider.is_available() is True


@pytest.mark.unit
def test_is_available_without_api_key(mock_anthropic_client):
    """Test is_available returns False without API key."""
    # This test creates a provider with a key, then checks a config without one
    provider = AnthropicProvider({"api_key": "sk-ant-test"})
    provider.config = {}

    assert provider.is_available() is False


# ============================================================================
# generate() Tests with Mocked API
# ============================================================================


@pytest.mark.unit
def test_generate_simple_prompt(mock_anthropic_client, minimal_config):
    """Test generate with a simple prompt."""
    provider = AnthropicProvider(minimal_config)

    # Mock the Anthropic API response
    mock_response = Mock()
    mock_content_block = Mock()
    mock_content_block.type = "text"
    mock_content_block.text = "ls -la"
    mock_response.content = [mock_content_block]

    with patch.object(provider.client.messages, 'create', return_value=mock_response):
        response = provider.generate("List files")

        assert response == "ls -la"


@pytest.mark.unit
def test_generate_with_context(mock_anthropic_client, minimal_config):
    """Test generate with context."""
    provider = AnthropicProvider(minimal_config)

    context = {
        "cwd": "/home/user/project",
        "git": {"is_repo": True, "branch": "main", "has_changes": True},
        "env": {"user": "testuser", "shell": "/bin/bash"}
    }

    mock_response = Mock()
    mock_content_block = Mock()
    mock_content_block.type = "text"
    mock_content_block.text = "git status"
    mock_response.content = [mock_content_block]

    with patch.object(provider.client.messages, 'create', return_value=mock_response) as mock_create:
        response = provider.generate("Check git status", context=context)

        assert response == "git status"

        # Verify API was called with context in system message
        call_args = mock_create.call_args
        system_msg = call_args.kwargs['system']
        assert '/home/user/project' in system_msg
        assert 'main' in system_msg


@pytest.mark.unit
def test_generate_without_context(mock_anthropic_client, minimal_config):
    """Test generate without context."""
    provider = AnthropicProvider(minimal_config)

    mock_response = Mock()
    mock_content_block = Mock()
    mock_content_block.type = "text"
    mock_content_block.text = "echo hello"
    mock_response.content = [mock_content_block]

    with patch.object(provider.client.messages, 'create', return_value=mock_response) as mock_create:
        response = provider.generate("Say hello")

        assert response == "echo hello"

        # Verify API was called with default system message
        call_args = mock_create.call_args
        system_msg = call_args.kwargs['system']
        assert "helpful terminal assistant" in system_msg


@pytest.mark.unit
def test_generate_uses_config_parameters(mock_anthropic_client, valid_config):
    """Test that generate uses configured parameters."""
    provider = AnthropicProvider(valid_config)

    mock_response = Mock()
    mock_content_block = Mock()
    mock_content_block.type = "text"
    mock_content_block.text = "response"
    mock_response.content = [mock_content_block]

    with patch.object(provider.client.messages, 'create', return_value=mock_response) as mock_create:
        provider.generate("test")

        call_args = mock_create.call_args
        assert call_args.kwargs['model'] == "claude-sonnet-5-5"
        assert call_args.kwargs['max_tokens'] == 1000
        # Current Claude models reject sampling parameters with a 400.
        assert 'temperature' not in call_args.kwargs
        assert call_args.kwargs['extra_body'] == {
            "thinking": {"type": "between_tools"}
        }


@pytest.mark.unit
def test_generate_strips_whitespace(mock_anthropic_client, minimal_config):
    """Test that generate strips leading/trailing whitespace."""
    provider = AnthropicProvider(minimal_config)

    mock_response = Mock()
    mock_content_block = Mock()
    mock_content_block.type = "text"
    mock_content_block.text = "  ls -la\n  "
    mock_response.content = [mock_content_block]

    with patch.object(provider.client.messages, 'create', return_value=mock_response):
        response = provider.generate("List files")

        assert response == "ls -la"


def _block(block_type, text=None):
    """A reply content block of the given type."""
    block = Mock()
    block.type = block_type
    if text is not None:
        block.text = text
    return block


@pytest.mark.unit
def test_generate_skips_thinking_block(mock_anthropic_client, minimal_config):
    """A reply that opens with a thinking block still yields its text."""
    provider = AnthropicProvider(minimal_config)

    thinking = Mock(spec=["type", "thinking"])
    thinking.type = "thinking"
    mock_response = Mock()
    mock_response.content = [thinking, _block("text", "ls -la")]

    with patch.object(provider.client.messages, 'create', return_value=mock_response):
        assert provider.generate("List files") == "ls -la"


@pytest.mark.unit
def test_generate_joins_text_blocks(mock_anthropic_client, minimal_config):
    """Several text blocks are joined in order."""
    provider = AnthropicProvider(minimal_config)

    mock_response = Mock()
    mock_response.content = [_block("text", "ls "), _block("text", "-la")]

    with patch.object(provider.client.messages, 'create', return_value=mock_response):
        assert provider.generate("List files") == "ls -la"


@pytest.mark.unit
def test_generate_no_text_names_stop_reason(mock_anthropic_client, minimal_config):
    """A reply with no text (a refusal, say) raises with its stop reason."""
    provider = AnthropicProvider(minimal_config)

    mock_response = Mock()
    mock_response.content = []
    mock_response.stop_reason = "refusal"

    with patch.object(provider.client.messages, 'create', return_value=mock_response):
        with pytest.raises(RuntimeError, match=r"no text \(stop_reason: refusal\)"):
            provider.generate("test")


@pytest.mark.unit
def test_generate_empty_text_block_returns_empty(mock_anthropic_client, minimal_config):
    """An empty text block gives back "", so the caller's parse retries."""
    provider = AnthropicProvider(minimal_config)

    mock_response = Mock()
    mock_response.content = [_block("text", "  \n")]

    with patch.object(provider.client.messages, 'create', return_value=mock_response):
        assert provider.generate("test") == ""


@pytest.mark.unit
def test_empty_text_reply_is_retried(mock_anthropic_client, minimal_config):
    """generate_with_retry asks again after an empty reply."""
    from hai_sh.prompt import generate_with_retry

    provider = AnthropicProvider(minimal_config)
    empty = Mock()
    empty.content = [_block("text", "")]
    good = Mock()
    good.content = [_block(
        "text",
        '{"explanation": "Listing files", "command": "ls", "confidence": 90}',
    )]

    with patch.object(provider.client.messages, 'create',
                      side_effect=[empty, good]) as mock_create, \
            patch("time.sleep"):
        result = generate_with_retry(provider, "list files")

    assert result["command"] == "ls"
    assert mock_create.call_count == 2


@pytest.mark.unit
def test_temperature_attribute_kept(mock_anthropic_client):
    """temperature stays readable on the provider, though it is not sent."""
    assert AnthropicProvider({"api_key": "sk-ant-test"}).temperature == 0.7
    provider = AnthropicProvider({"api_key": "sk-ant-test", "temperature": 0.2})
    assert provider.temperature == 0.2


@pytest.mark.unit
def test_generate_other_model_gets_no_thinking_setting(mock_anthropic_client):
    """Only models that take between_tools are sent it."""
    provider = AnthropicProvider(
        {"api_key": "sk-ant-test", "model": "claude-opus-5-5"}
    )

    mock_response = Mock()
    mock_response.content = [_block("text", "ok")]

    with patch.object(
        provider.client.messages, 'create', return_value=mock_response
    ) as mock_create:
        provider.generate("test")

        kwargs = mock_create.call_args.kwargs
        assert kwargs['model'] == "claude-opus-5-5"
        assert 'extra_body' not in kwargs
        assert 'temperature' not in kwargs


@pytest.mark.unit
def test_generate_ignores_configured_temperature(mock_anthropic_client):
    """A temperature left in an older config is not sent."""
    provider = AnthropicProvider({"api_key": "sk-ant-test", "temperature": 0.7})

    mock_response = Mock()
    mock_response.content = [_block("text", "ok")]

    with patch.object(
        provider.client.messages, 'create', return_value=mock_response
    ) as mock_create:
        provider.generate("test")

        assert 'temperature' not in mock_create.call_args.kwargs


# ============================================================================
# Error Handling Tests
# ============================================================================


@pytest.mark.unit
def test_generate_authentication_error(mock_anthropic_client, minimal_config):
    """Test generate handles authentication errors."""
    from anthropic import AuthenticationError

    provider = AnthropicProvider(minimal_config)

    with patch.object(
        provider.client.messages,
        'create',
        side_effect=AuthenticationError("Invalid API key", response=Mock(), body=None)
    ):
        with pytest.raises(RuntimeError, match="authentication failed"):
            provider.generate("test")


def _not_found():
    from anthropic import NotFoundError

    return NotFoundError("model not found", response=Mock(), body=None)


@pytest.mark.unit
def test_generate_retired_model_names_date_and_fix(mock_anthropic_client):
    """A 404 for a retired model says when it retired and what to use."""
    provider = AnthropicProvider(
        {"api_key": "sk-ant-test", "model": "claude-sonnet-4-5"}
    )

    with patch.object(provider.client.messages, 'create', side_effect=_not_found()):
        with pytest.raises(RuntimeError) as excinfo:
            provider.generate("test")

    message = str(excinfo.value)
    assert "'claude-sonnet-4-5' was retired by Anthropic on 2026-11-30" in message
    assert "providers.anthropic.model to 'claude-sonnet-5-5'" in message
    assert "~/.hai/config.yaml" in message
    # The provider doesn't know which file was loaded, so it names --config too
    assert "--config" in message


@pytest.mark.unit
def test_generate_unknown_model_not_found(mock_anthropic_client):
    """A 404 for a model hai doesn't know as retired says it was not found."""
    provider = AnthropicProvider(
        {"api_key": "sk-ant-test", "model": "claude-sonet-5-5"}
    )

    with patch.object(provider.client.messages, 'create', side_effect=_not_found()):
        with pytest.raises(RuntimeError) as excinfo:
            provider.generate("test")

    message = str(excinfo.value)
    assert "'claude-sonet-5-5' was not found" in message
    assert "providers.anthropic.model to 'claude-sonnet-5-5'" in message


@pytest.mark.unit
@pytest.mark.parametrize("model", ["claude-sonnet-4-5", "claude-sonnet-5-5", "my-model"])
def test_generate_not_found_behind_gateway_names_the_endpoint(
    mock_anthropic_client, monkeypatch, model
):
    """Behind a gateway the 404 is the gateway's: hai does not blame
    Anthropic's retirement, which the gateway may not follow, and does not
    send the user to a model the gateway may not serve either."""
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://gateway.example.com/v1")
    provider = AnthropicProvider({"api_key": "sk-ant-test", "model": model})

    with patch.object(provider.client.messages, 'create', side_effect=_not_found()):
        with pytest.raises(RuntimeError) as excinfo:
            provider.generate("test")

    message = str(excinfo.value)
    assert f"'{model}' was not served by the endpoint at ANTHROPIC_BASE_URL" in message
    # The URL itself is not repeated: it can carry credentials.
    assert "gateway.example.com" not in message
    assert "retired" not in message
    assert "to 'claude-sonnet-5-5'" not in message
    assert "another model it serves" in message
    assert "--config" in message


@pytest.mark.unit
def test_generate_default_model_not_found_points_past_the_model(mock_anthropic_client):
    """A 404 for the default model does not suggest the same model again;
    it names the key's access and the endpoint instead."""
    provider = AnthropicProvider(
        {"api_key": "sk-ant-test", "model": "claude-sonnet-5-5"}
    )

    with patch.object(provider.client.messages, 'create', side_effect=_not_found()):
        with pytest.raises(RuntimeError) as excinfo:
            provider.generate("test")

    message = str(excinfo.value)
    assert "'claude-sonnet-5-5' was not found" in message
    assert "to 'claude-sonnet-5-5'" not in message
    assert "API key" in message
    assert "ANTHROPIC_BASE_URL" in message
    assert "another model" in message


@pytest.mark.unit
def test_generate_rate_limit_error(mock_anthropic_client, minimal_config):
    """Test generate handles rate limit errors."""
    from anthropic import RateLimitError

    provider = AnthropicProvider(minimal_config)

    with patch.object(
        provider.client.messages,
        'create',
        side_effect=RateLimitError("Rate limit exceeded", response=Mock(), body=None)
    ):
        with pytest.raises(RuntimeError, match="rate limit exceeded"):
            provider.generate("test")


@pytest.mark.unit
def test_generate_api_error(mock_anthropic_client, minimal_config):
    """Test generate handles API errors."""
    from anthropic import APIError

    provider = AnthropicProvider(minimal_config)

    with patch.object(
        provider.client.messages,
        'create',
        side_effect=APIError("Server error", request=Mock(), body=None)
    ):
        with pytest.raises(RuntimeError, match="API error"):
            provider.generate("test")


@pytest.mark.unit
def test_generate_unexpected_error(mock_anthropic_client, minimal_config):
    """Test generate handles unexpected errors."""
    provider = AnthropicProvider(minimal_config)

    with patch.object(
        provider.client.messages,
        'create',
        side_effect=Exception("Unexpected error")
    ):
        with pytest.raises(RuntimeError, match="Unexpected error"):
            provider.generate("test")


# ============================================================================
# Context Formatting Tests
# ============================================================================


@pytest.mark.unit
def test_format_context_minimal(mock_anthropic_client, minimal_config):
    """Test context formatting with minimal context."""
    provider = AnthropicProvider(minimal_config)

    context = {}
    formatted = provider._format_context(context)

    assert "helpful terminal assistant" in formatted
    assert formatted.count('\n') == 0  # Only base message


@pytest.mark.unit
def test_format_context_with_cwd(mock_anthropic_client, minimal_config):
    """Test context formatting with current directory."""
    provider = AnthropicProvider(minimal_config)

    context = {"cwd": "/home/user/project"}
    formatted = provider._format_context(context)

    assert "Current directory: /home/user/project" in formatted


@pytest.mark.unit
def test_format_context_with_git(mock_anthropic_client, minimal_config):
    """Test context formatting with git information."""
    provider = AnthropicProvider(minimal_config)

    context = {
        "git": {
            "is_repo": True,
            "branch": "feature-branch",
            "has_changes": True
        }
    }
    formatted = provider._format_context(context)

    assert "Git branch: feature-branch" in formatted
    assert "uncommitted changes" in formatted


@pytest.mark.unit
def test_format_context_with_git_no_changes(mock_anthropic_client, minimal_config):
    """Test context formatting with git but no changes."""
    provider = AnthropicProvider(minimal_config)

    context = {
        "git": {
            "is_repo": True,
            "branch": "main",
            "has_changes": False
        }
    }
    formatted = provider._format_context(context)

    assert "Git branch: main" in formatted
    assert "uncommitted changes" not in formatted


@pytest.mark.unit
def test_format_context_with_env(mock_anthropic_client, minimal_config):
    """Test context formatting with environment info."""
    provider = AnthropicProvider(minimal_config)

    context = {
        "env": {
            "user": "testuser",
            "shell": "/bin/bash"
        }
    }
    formatted = provider._format_context(context)

    assert "User: testuser" in formatted
    assert "Shell: /bin/bash" in formatted


@pytest.mark.unit
def test_format_context_complete(mock_anthropic_client, minimal_config):
    """Test context formatting with all context types."""
    provider = AnthropicProvider(minimal_config)

    context = {
        "cwd": "/home/user/project",
        "git": {
            "is_repo": True,
            "branch": "main",
            "has_changes": False
        },
        "env": {
            "user": "testuser",
            "shell": "/bin/zsh"
        }
    }
    formatted = provider._format_context(context)

    assert "Current directory: /home/user/project" in formatted
    assert "Git branch: main" in formatted
    assert "User: testuser" in formatted
    assert "Shell: /bin/zsh" in formatted


# ============================================================================
# System Prompt Tests (TDD - New Feature)
# ============================================================================


@pytest.mark.unit
def test_generate_with_system_prompt_parameter(mock_anthropic_client, minimal_config):
    """Test generate accepts system_prompt parameter."""
    provider = AnthropicProvider(minimal_config)

    system_prompt = "You are a bash command generator. Always respond in JSON format."

    mock_response = Mock()
    mock_content_block = Mock()
    mock_content_block.type = "text"
    mock_content_block.text = '{"command": "ls -la"}'
    mock_response.content = [mock_content_block]

    with patch.object(provider.client.messages, 'create', return_value=mock_response) as mock_create:
        response = provider.generate("List files", system_prompt=system_prompt)

        assert response == '{"command": "ls -la"}'

        # Verify API was called with system_prompt in system message
        call_args = mock_create.call_args
        system_msg = call_args.kwargs['system']
        assert "bash command generator" in system_msg
        assert "JSON format" in system_msg


@pytest.mark.unit
def test_generate_system_prompt_overrides_default(mock_anthropic_client, minimal_config):
    """Test that system_prompt replaces the default system message."""
    provider = AnthropicProvider(minimal_config)

    system_prompt = "Custom system instructions."

    mock_response = Mock()
    mock_content_block = Mock()
    mock_content_block.type = "text"
    mock_content_block.text = "response"
    mock_response.content = [mock_content_block]

    with patch.object(provider.client.messages, 'create', return_value=mock_response) as mock_create:
        provider.generate("test", system_prompt=system_prompt)

        call_args = mock_create.call_args
        system_msg = call_args.kwargs['system']

        # Should use custom system prompt, not default
        assert "Custom system instructions" in system_msg
        assert "helpful terminal assistant" not in system_msg


@pytest.mark.unit
def test_generate_system_prompt_with_context(mock_anthropic_client, minimal_config):
    """A system prompt is used as is: hai builds it with the context already in it."""
    provider = AnthropicProvider(minimal_config)

    system_prompt = "You are a JSON command generator."
    context = {
        "cwd": "/home/user/project",
        "git": {"is_repo": True, "branch": "main", "has_changes": False}
    }

    mock_response = Mock()
    mock_content_block = Mock()
    mock_content_block.type = "text"
    mock_content_block.text = '{"command": "git status"}'
    mock_response.content = [mock_content_block]

    with patch.object(provider.client.messages, 'create', return_value=mock_response) as mock_create:
        provider.generate("Check git", system_prompt=system_prompt, context=context)

        call_args = mock_create.call_args
        system_msg = call_args.kwargs['system']

        # Should contain both system prompt and context
        assert "JSON command generator" in system_msg
        # Not appended again (it was, twice over, before #53)
        assert "/home/user/project" not in system_msg


@pytest.mark.unit
def test_generate_without_system_prompt_uses_default(mock_anthropic_client, minimal_config):
    """Test that omitting system_prompt uses default behavior (backward compatibility)."""
    provider = AnthropicProvider(minimal_config)

    mock_response = Mock()
    mock_content_block = Mock()
    mock_content_block.type = "text"
    mock_content_block.text = "echo hello"
    mock_response.content = [mock_content_block]

    with patch.object(provider.client.messages, 'create', return_value=mock_response) as mock_create:
        # Call without system_prompt parameter
        response = provider.generate("Say hello")

        assert response == "echo hello"

        # Verify API was called with default system message
        call_args = mock_create.call_args
        system_msg = call_args.kwargs['system']
        assert "helpful terminal assistant" in system_msg


@pytest.mark.unit
def test_generate_empty_system_prompt(mock_anthropic_client, minimal_config):
    """Test generate handles empty system_prompt gracefully."""
    provider = AnthropicProvider(minimal_config)

    mock_response = Mock()
    mock_content_block = Mock()
    mock_content_block.type = "text"
    mock_content_block.text = "response"
    mock_response.content = [mock_content_block]

    with patch.object(provider.client.messages, 'create', return_value=mock_response) as mock_create:
        # Empty string should fall back to default
        provider.generate("test", system_prompt="")

        call_args = mock_create.call_args
        system_msg = call_args.kwargs['system']
        assert "helpful terminal assistant" in system_msg


def _bad_request(message):
    from anthropic import BadRequestError

    return BadRequestError(message, response=Mock(), body=None)


@pytest.mark.unit
def test_generate_behind_gateway_retries_without_thinking_it_rejects(
    mock_anthropic_client, monkeypatch
):
    """A gateway that rejects the thinking value gets the request again
    without it, instead of failing every call."""
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://gateway.example.com/v1")
    provider = AnthropicProvider(
        {"api_key": "sk-ant-test", "model": "claude-sonnet-5-5"}
    )
    mock_response = Mock()
    mock_response.content = [_block("text", "ok")]

    with patch.object(
        provider.client.messages,
        'create',
        side_effect=[_bad_request("thinking.type: unknown value"), mock_response],
    ) as mock_create:
        assert provider.generate("test") == "ok"

    first, second = mock_create.call_args_list
    assert first.kwargs['extra_body'] == {"thinking": {"type": "between_tools"}}
    assert 'extra_body' not in second.kwargs
    assert second.kwargs['model'] == "claude-sonnet-5-5"


@pytest.mark.unit
def test_generate_on_anthropic_api_reports_a_thinking_400(mock_anthropic_client):
    """On Anthropic's own API the value is accepted, so a 400 about it is
    a real error and is reported, not retried."""
    provider = AnthropicProvider(
        {"api_key": "sk-ant-test", "model": "claude-sonnet-5-5"}
    )

    with patch.object(
        provider.client.messages,
        'create',
        side_effect=_bad_request("thinking.type: unknown value"),
    ) as mock_create:
        with pytest.raises(RuntimeError, match="Anthropic API error"):
            provider.generate("test")

    assert mock_create.call_count == 1


@pytest.mark.unit
def test_generate_behind_gateway_reports_other_400s(
    mock_anthropic_client, monkeypatch
):
    """A 400 that is not about thinking is retried once without it, then
    reported: the retry costs one request and cannot loop."""
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://gateway.example.com/v1")
    provider = AnthropicProvider(
        {"api_key": "sk-ant-test", "model": "claude-sonnet-5-5"}
    )

    with patch.object(
        provider.client.messages,
        'create',
        side_effect=_bad_request("max_tokens: too large"),
    ) as mock_create:
        with pytest.raises(RuntimeError, match="max_tokens: too large"):
            provider.generate("test")

    assert mock_create.call_count == 2


@pytest.mark.unit
def test_generate_behind_gateway_retries_a_generic_400(
    mock_anthropic_client, monkeypatch
):
    """A gateway that rejects the thinking value without naming it (a bare
    400 Bad Request) still gets the request again without it."""
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://gateway.example.com/v1")
    provider = AnthropicProvider(
        {"api_key": "sk-ant-test", "model": "claude-sonnet-5-5"}
    )
    mock_response = Mock()
    mock_response.content = [_block("text", "ok")]

    with patch.object(
        provider.client.messages,
        'create',
        side_effect=[_bad_request("Bad Request"), mock_response],
    ) as mock_create:
        assert provider.generate("test") == "ok"

    assert 'extra_body' not in mock_create.call_args_list[1].kwargs


@pytest.mark.unit
def test_generate_behind_gateway_retries_a_thinking_422(
    mock_anthropic_client, monkeypatch
):
    """A gateway whose schema check answers 422 gets the same retry."""
    from anthropic import UnprocessableEntityError

    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://gateway.example.com/v1")
    provider = AnthropicProvider(
        {"api_key": "sk-ant-test", "model": "claude-sonnet-5-5"}
    )
    mock_response = Mock()
    mock_response.content = [_block("text", "ok")]
    rejected = UnprocessableEntityError(
        "thinking.type: value not permitted", response=Mock(), body=None
    )

    with patch.object(
        provider.client.messages, 'create', side_effect=[rejected, mock_response]
    ) as mock_create:
        assert provider.generate("test") == "ok"

    assert 'extra_body' not in mock_create.call_args_list[1].kwargs
