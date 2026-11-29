"""
Tests for Ollama provider implementation.
"""

import json
from typing import Any
from unittest.mock import Mock, patch, MagicMock

import pytest
import requests

from hai_sh.providers.ollama import OllamaModelNotFoundError, OllamaProvider, REQUESTS_AVAILABLE

# Skip all tests if requests is not installed
pytestmark = pytest.mark.skipif(not REQUESTS_AVAILABLE, reason="requests package not installed")


@pytest.fixture
def valid_config():
    """Valid Ollama configuration."""
    return {
        "base_url": "http://localhost:11434",
        "model": "llama3.2",
        "timeout": 60,
        "stream": True,
        "temperature": 0.7,
    }


@pytest.fixture
def minimal_config():
    """Minimal valid Ollama configuration."""
    return {}


@pytest.fixture
def non_streaming_config():
    """Configuration with streaming disabled."""
    return {"base_url": "http://localhost:11434", "model": "llama3.2", "stream": False}


# ============================================================================
# Configuration Validation Tests
# ============================================================================


@pytest.mark.unit
def test_validate_config_valid(valid_config):
    """Test validation with valid configuration."""
    provider = OllamaProvider(valid_config)
    assert provider.validate_config(valid_config) is True


@pytest.mark.unit
def test_validate_config_minimal(minimal_config):
    """Test validation with minimal (empty) configuration."""
    provider = OllamaProvider(minimal_config)
    assert provider.validate_config(minimal_config) is True


@pytest.mark.unit
def test_validate_config_invalid_model():
    """Test validation fails with invalid model."""
    provider = OllamaProvider({})

    assert provider.validate_config({"model": ""}) is False
    assert provider.validate_config({"model": "   "}) is False
    assert provider.validate_config({"model": 123}) is False


@pytest.mark.unit
def test_validate_config_invalid_base_url():
    """Test validation fails with invalid base URL."""
    provider = OllamaProvider({})

    assert provider.validate_config({"base_url": ""}) is False
    assert provider.validate_config({"base_url": "   "}) is False
    assert provider.validate_config({"base_url": "localhost:11434"}) is False  # No protocol
    assert (
        provider.validate_config({"base_url": "ftp://localhost:11434"}) is False
    )  # Wrong protocol
    assert provider.validate_config({"base_url": 123}) is False


@pytest.mark.unit
def test_validate_config_valid_base_url():
    """Test validation succeeds with valid base URLs."""
    provider = OllamaProvider({})

    assert provider.validate_config({"base_url": "http://localhost:11434"}) is True
    assert provider.validate_config({"base_url": "https://ollama.example.com"}) is True
    assert provider.validate_config({"base_url": "http://192.168.1.100:11434"}) is True


@pytest.mark.unit
def test_validate_config_invalid_timeout():
    """Test validation fails with invalid timeout."""
    provider = OllamaProvider({})

    assert provider.validate_config({"timeout": -1}) is False
    assert provider.validate_config({"timeout": 0}) is False
    assert provider.validate_config({"timeout": "60"}) is False


@pytest.mark.unit
def test_validate_config_invalid_stream():
    """Test validation fails with invalid stream value."""
    provider = OllamaProvider({})

    assert provider.validate_config({"stream": "true"}) is False
    assert provider.validate_config({"stream": 1}) is False


@pytest.mark.unit
def test_validate_config_invalid_temperature():
    """Test validation fails with invalid temperature."""
    provider = OllamaProvider({})

    assert provider.validate_config({"temperature": -0.1}) is False
    assert provider.validate_config({"temperature": 2.1}) is False
    assert provider.validate_config({"temperature": "0.7"}) is False


@pytest.mark.unit
def test_validate_config_valid_temperature_range():
    """Test validation succeeds with valid temperature range."""
    provider = OllamaProvider({})

    assert provider.validate_config({"temperature": 0.0}) is True
    assert provider.validate_config({"temperature": 1.0}) is True
    assert provider.validate_config({"temperature": 2.0}) is True


# ============================================================================
# Provider Initialization Tests
# ============================================================================


@pytest.mark.unit
def test_provider_initialization(valid_config):
    """Test provider initialization with valid config."""
    provider = OllamaProvider(valid_config)

    assert provider.config == valid_config
    assert provider.base_url == "http://localhost:11434"
    assert provider.model == "llama3.2"
    assert provider.timeout == 60
    assert provider.stream is True
    assert provider.temperature == 0.7


@pytest.mark.unit
def test_provider_initialization_defaults(minimal_config):
    """Test provider initialization with default values."""
    provider = OllamaProvider(minimal_config)

    assert provider.base_url == "http://localhost:11434"
    assert provider.model == "gemma4:e2b"
    assert provider.timeout == 60
    assert provider.stream is True
    assert provider.temperature == 0.7


@pytest.mark.unit
def test_provider_initialization_strips_trailing_slash():
    """Test that base_url trailing slash is removed."""
    provider = OllamaProvider({"base_url": "http://localhost:11434/"})

    assert provider.base_url == "http://localhost:11434"


@pytest.mark.unit
def test_provider_name():
    """Test provider name property."""
    provider = OllamaProvider({})

    assert provider.name == "ollama"


# ============================================================================
# is_available Tests
# ============================================================================


@pytest.mark.unit
@patch("hai_sh.providers.ollama.requests.get")
def test_is_available_when_running(mock_get):
    """Test is_available returns True when Ollama is running."""
    provider = OllamaProvider({})

    # Mock successful API response
    mock_response = Mock()
    mock_response.raise_for_status = Mock()
    mock_get.return_value = mock_response

    assert provider.is_available() is True
    mock_get.assert_called_once_with("http://localhost:11434/api/tags", timeout=5)


@pytest.mark.unit
@patch("hai_sh.providers.ollama.requests.get")
def test_is_available_when_not_running(mock_get):
    """Test is_available returns False when Ollama is not running."""
    provider = OllamaProvider({})

    # Mock connection error
    mock_get.side_effect = Exception("Connection refused")

    assert provider.is_available() is False


@pytest.mark.unit
@patch("hai_sh.providers.ollama.requests.get")
def test_is_available_with_custom_base_url(mock_get):
    """Test is_available uses custom base URL."""
    provider = OllamaProvider({"base_url": "http://192.168.1.100:11434"})

    mock_response = Mock()
    mock_response.raise_for_status = Mock()
    mock_get.return_value = mock_response

    provider.is_available()

    mock_get.assert_called_once_with("http://192.168.1.100:11434/api/tags", timeout=5)


# ============================================================================
# generate() Tests with Streaming
# ============================================================================


@pytest.mark.unit
@patch("hai_sh.providers.ollama.requests.post")
def test_generate_streaming_simple_prompt(mock_post, valid_config):
    """Test generate with streaming enabled."""
    provider = OllamaProvider(valid_config)

    # Mock streaming response
    mock_response = Mock()
    mock_response.raise_for_status = Mock()
    mock_response.iter_lines = Mock(
        return_value=[b'{"response": "ls", "done": false}', b'{"response": " -la", "done": true}']
    )
    mock_post.return_value = mock_response

    response = provider.generate("List files")

    assert response == "ls -la"
    mock_post.assert_called_once()
    call_args = mock_post.call_args
    assert call_args.kwargs["json"]["model"] == "llama3.2"
    assert call_args.kwargs["json"]["stream"] is True


@pytest.mark.unit
@patch("hai_sh.providers.ollama.requests.post")
def test_generate_streaming_with_context(mock_post, valid_config):
    """Test generate with streaming and context."""
    provider = OllamaProvider(valid_config)

    context = {
        "cwd": "/home/user/project",
        "git": {"is_repo": True, "branch": "main", "has_changes": False},
        "env": {"user": "testuser", "shell": "/bin/bash"},
    }

    mock_response = Mock()
    mock_response.raise_for_status = Mock()
    mock_response.iter_lines = Mock(return_value=[b'{"response": "git status", "done": true}'])
    mock_post.return_value = mock_response

    response = provider.generate("Check status", context=context)

    assert response == "git status"

    # Verify context was included in prompt
    call_args = mock_post.call_args
    prompt = call_args.kwargs["json"]["prompt"]
    assert "/home/user/project" in prompt
    assert "main" in prompt
    assert "testuser" in prompt


@pytest.mark.unit
@patch("hai_sh.providers.ollama.requests.post")
def test_generate_streaming_empty_lines(mock_post, valid_config):
    """Test generate handles empty lines in streaming response."""
    provider = OllamaProvider(valid_config)

    mock_response = Mock()
    mock_response.raise_for_status = Mock()
    mock_response.iter_lines = Mock(
        return_value=[
            b'{"response": "test", "done": false}',
            b"",  # Empty line
            b'{"response": " response", "done": true}',
        ]
    )
    mock_post.return_value = mock_response

    response = provider.generate("test")

    assert response == "test response"


@pytest.mark.unit
@patch("hai_sh.providers.ollama.requests.post")
def test_generate_streaming_invalid_json(mock_post, valid_config):
    """Test generate handles invalid JSON in streaming response."""
    provider = OllamaProvider(valid_config)

    mock_response = Mock()
    mock_response.raise_for_status = Mock()
    mock_response.iter_lines = Mock(
        return_value=[
            b'{"response": "valid", "done": false}',
            b"invalid json",
            b'{"response": " response", "done": true}',
        ]
    )
    mock_post.return_value = mock_response

    response = provider.generate("test")

    # Should skip invalid JSON and continue
    assert response == "valid response"


# ============================================================================
# generate() Tests without Streaming
# ============================================================================


@pytest.mark.unit
@patch("hai_sh.providers.ollama.requests.post")
def test_generate_non_streaming(mock_post, non_streaming_config):
    """Test generate with streaming disabled."""
    provider = OllamaProvider(non_streaming_config)

    mock_response = Mock()
    mock_response.raise_for_status = Mock()
    mock_response.json = Mock(return_value={"response": "echo hello"})
    mock_post.return_value = mock_response

    response = provider.generate("Say hello")

    assert response == "echo hello"
    call_args = mock_post.call_args
    assert call_args.kwargs["json"]["stream"] is False


# ============================================================================
# Error Handling Tests
# ============================================================================


@pytest.mark.unit
@patch("hai_sh.providers.ollama.requests.post")
def test_generate_connection_error(mock_post, valid_config):
    """Test generate handles connection errors."""
    import requests

    provider = OllamaProvider(valid_config)

    mock_post.side_effect = requests.exceptions.ConnectionError("Connection refused")

    with pytest.raises(RuntimeError, match="Cannot connect to Ollama"):
        provider.generate("test")


@pytest.mark.unit
@patch("hai_sh.providers.ollama.requests.post")
def test_generate_timeout_error(mock_post, valid_config):
    """Test generate handles timeout errors."""
    import requests

    provider = OllamaProvider(valid_config)

    mock_post.side_effect = requests.exceptions.Timeout("Timeout")

    with pytest.raises(RuntimeError, match="timed out"):
        provider.generate("test")


@pytest.mark.unit
@patch("hai_sh.providers.ollama.requests.post")
def test_generate_http_error(mock_post, valid_config):
    """Test generate handles HTTP errors."""
    import requests

    provider = OllamaProvider(valid_config)

    mock_response = Mock()
    mock_response.raise_for_status.side_effect = requests.exceptions.HTTPError("500 Server Error")
    mock_post.return_value = mock_response

    with pytest.raises(RuntimeError, match="HTTP error"):
        provider.generate("test")


@pytest.mark.unit
@patch("hai_sh.providers.ollama.requests.post")
def test_generate_request_exception(mock_post, valid_config):
    """Test generate handles generic request exceptions."""
    import requests

    provider = OllamaProvider(valid_config)

    mock_post.side_effect = requests.exceptions.RequestException("Request failed")

    with pytest.raises(RuntimeError, match="request failed"):
        provider.generate("test")


@pytest.mark.unit
@patch("hai_sh.providers.ollama.requests.post")
def test_generate_unexpected_error(mock_post, valid_config):
    """Test generate handles unexpected errors."""
    provider = OllamaProvider(valid_config)

    mock_post.side_effect = Exception("Unexpected error")

    with pytest.raises(RuntimeError, match="Unexpected error"):
        provider.generate("test")


# ============================================================================
# Prompt Formatting Tests
# ============================================================================


@pytest.mark.unit
def test_format_prompt_no_context():
    """Test prompt formatting without context."""
    provider = OllamaProvider({})

    formatted = provider._format_prompt("test prompt", None)

    assert formatted == "test prompt"


@pytest.mark.unit
def test_format_prompt_with_cwd():
    """Test prompt formatting with current directory."""
    provider = OllamaProvider({})

    context = {"cwd": "/home/user/project"}
    formatted = provider._format_prompt("test", context)

    assert "Current directory: /home/user/project" in formatted
    assert "test" in formatted


@pytest.mark.unit
def test_format_prompt_with_git():
    """Test prompt formatting with git information."""
    provider = OllamaProvider({})

    context = {"git": {"is_repo": True, "branch": "feature-branch", "has_changes": True}}
    formatted = provider._format_prompt("test", context)

    assert "Git branch: feature-branch" in formatted
    assert "uncommitted changes" in formatted


@pytest.mark.unit
def test_format_prompt_with_git_no_changes():
    """Test prompt formatting with git but no changes."""
    provider = OllamaProvider({})

    context = {"git": {"is_repo": True, "branch": "main", "has_changes": False}}
    formatted = provider._format_prompt("test", context)

    assert "Git branch: main" in formatted
    assert "uncommitted changes" not in formatted


@pytest.mark.unit
def test_format_prompt_with_env():
    """Test prompt formatting with environment info."""
    provider = OllamaProvider({})

    context = {"env": {"user": "testuser", "shell": "/bin/bash"}}
    formatted = provider._format_prompt("test", context)

    assert "User: testuser" in formatted
    assert "Shell: /bin/bash" in formatted


@pytest.mark.unit
def test_format_prompt_complete():
    """Test prompt formatting with all context types."""
    provider = OllamaProvider({})

    context = {
        "cwd": "/home/user/project",
        "git": {"is_repo": True, "branch": "main", "has_changes": False},
        "env": {"user": "testuser", "shell": "/bin/zsh"},
    }
    formatted = provider._format_prompt("test prompt", context)

    assert "Current directory: /home/user/project" in formatted
    assert "Git branch: main" in formatted
    assert "User: testuser" in formatted
    assert "Shell: /bin/zsh" in formatted
    assert "test prompt" in formatted


@pytest.mark.unit
def test_format_prompt_git_not_repo():
    """Test prompt formatting when not in git repo."""
    provider = OllamaProvider({})

    context = {"git": {"is_repo": False}}
    formatted = provider._format_prompt("test", context)

    # Should not include git info when not in a repo
    assert "Git" not in formatted
    assert formatted == "test"


# ============================================================================
# System Prompt Tests (TDD - New Feature)
# ============================================================================


@pytest.mark.unit
@patch("hai_sh.providers.ollama.requests.post")
def test_generate_with_system_prompt_parameter(mock_post):
    """Test generate accepts system_prompt parameter."""
    provider = OllamaProvider({})

    system_prompt = "You are a bash command generator. Always respond in JSON format."

    # Mock streaming response
    mock_response = Mock()
    mock_response.raise_for_status = Mock()
    mock_response.iter_lines = Mock(
        return_value=[b'{"response": "ls", "done": false}', b'{"response": " -la", "done": true}']
    )
    mock_post.return_value = mock_response

    response = provider.generate("List files", system_prompt=system_prompt)

    assert response == "ls -la"

    # Verify the prompt includes system_prompt
    call_args = mock_post.call_args
    request_data = call_args.kwargs["json"]
    assert "bash command generator" in request_data["prompt"]
    assert "JSON format" in request_data["prompt"]


@pytest.mark.unit
@patch("hai_sh.providers.ollama.requests.post")
def test_generate_system_prompt_overrides_default(mock_post):
    """Test that system_prompt replaces the default instructions."""
    provider = OllamaProvider({})

    system_prompt = "Custom system instructions."

    # Mock streaming response
    mock_response = Mock()
    mock_response.raise_for_status = Mock()
    mock_response.iter_lines = Mock(return_value=[b'{"response": "response", "done": true}'])
    mock_post.return_value = mock_response

    provider.generate("test", system_prompt=system_prompt)

    # Verify custom system prompt is used
    call_args = mock_post.call_args
    request_data = call_args.kwargs["json"]
    assert "Custom system instructions" in request_data["prompt"]


@pytest.mark.unit
@patch("hai_sh.providers.ollama.requests.post")
def test_generate_system_prompt_with_context(mock_post):
    """A system prompt is used as is: hai builds it with the context already in it."""
    provider = OllamaProvider({})

    system_prompt = "You are a JSON command generator."
    context = {
        "cwd": "/home/user/project",
        "git": {"is_repo": True, "branch": "main", "has_changes": False},
    }

    # Mock streaming response
    mock_response = Mock()
    mock_response.raise_for_status = Mock()
    mock_response.iter_lines = Mock(return_value=[b'{"response": "git status", "done": true}'])
    mock_post.return_value = mock_response

    provider.generate("Check git", system_prompt=system_prompt, context=context)

    # Verify both system prompt and context are in the request
    call_args = mock_post.call_args
    request_data = call_args.kwargs["json"]
    prompt = request_data["prompt"]

    assert "JSON command generator" in prompt
    # Not appended again (it was, twice over, before #53)
    assert "/home/user/project" not in prompt


@pytest.mark.unit
@patch("hai_sh.providers.ollama.requests.post")
def test_generate_without_system_prompt_uses_default(mock_post):
    """Test that omitting system_prompt uses default behavior (backward compatibility)."""
    provider = OllamaProvider({})

    # Mock streaming response
    mock_response = Mock()
    mock_response.raise_for_status = Mock()
    mock_response.iter_lines = Mock(return_value=[b'{"response": "echo hello", "done": true}'])
    mock_post.return_value = mock_response

    # Call without system_prompt parameter
    response = provider.generate("Say hello")

    assert response == "echo hello"


@pytest.mark.unit
@patch("hai_sh.providers.ollama.requests.post")
def test_generate_empty_system_prompt(mock_post):
    """Test generate handles empty system_prompt gracefully."""
    provider = OllamaProvider({})

    # Mock streaming response
    mock_response = Mock()
    mock_response.raise_for_status = Mock()
    mock_response.iter_lines = Mock(return_value=[b'{"response": "response", "done": true}'])
    mock_post.return_value = mock_response

    # Empty string should work without errors
    provider.generate("test", system_prompt="")

    # Should still make the request
    assert mock_post.called


# ============================================================================
# Structured output / payload options (opt-in; defaults unchanged)
# ============================================================================


@pytest.mark.unit
def test_build_payload_defaults_match_legacy_shape():
    """With default config the payload keeps the historical keys only."""
    provider = OllamaProvider({"model": "llama3.2"})
    payload = provider.build_payload("list files", None, "SYS")
    assert set(payload) == {"model", "prompt", "stream", "options"}
    assert payload["prompt"] == "SYS\n\nlist files"
    assert payload["options"] == {"temperature": 0.7}


@pytest.mark.unit
def test_build_payload_schema_format_uses_response_schema():
    from hai_sh.prompt import RESPONSE_JSON_SCHEMA

    provider = OllamaProvider({"format": "schema"})
    payload = provider.build_payload("list files")
    assert payload["format"] == RESPONSE_JSON_SCHEMA
    assert RESPONSE_JSON_SCHEMA["required"] == ["explanation", "command", "confidence"]


@pytest.mark.unit
def test_build_payload_json_and_dict_format():
    assert OllamaProvider({"format": "json"}).build_payload("x")["format"] == "json"
    schema = {"type": "object"}
    assert OllamaProvider({"format": schema}).build_payload("x")["format"] == schema


@pytest.mark.unit
def test_build_payload_think_system_field_options_keep_alive():
    provider = OllamaProvider(
        {
            "think": False,
            "system_field": True,
            "temperature": 0,
            "options": {"seed": 7, "num_ctx": 4096},
            "keep_alive": "10m",
        }
    )
    payload = provider.build_payload("find logs", {"cwd": "/tmp"}, "SYS")
    assert payload["think"] is False
    assert payload["system"] == "SYS"
    # The system prompt carries the context, so the prompt is just the request.
    assert payload["prompt"] == "find logs"
    assert payload["options"] == {"temperature": 0, "seed": 7, "num_ctx": 4096}
    assert payload["keep_alive"] == "10m"


@pytest.mark.unit
def test_validate_config_new_fields():
    provider = OllamaProvider({})
    assert provider.validate_config({"format": "schema", "think": False}) is True
    assert provider.validate_config({"format": "yaml"}) is False
    assert provider.validate_config({"think": "no"}) is False
    assert provider.validate_config({"system_field": 1}) is False
    assert provider.validate_config({"options": [1]}) is False


@pytest.mark.unit
@patch("hai_sh.providers.ollama.requests.post")
def test_generate_records_metrics_and_sends_format(mock_post):
    mock_response = Mock()
    mock_response.json.return_value = {
        "response": '{"explanation": "x", "confidence": 90}',
        "eval_count": 12,
        "eval_duration": 1000,
        "prompt_eval_count": 50,
        "done": True,
    }
    mock_post.return_value = mock_response
    provider = OllamaProvider({"stream": False, "format": "schema"})
    out = provider.generate("what is ls?")
    assert out.startswith("{")
    assert mock_post.call_args.kwargs["json"]["format"]["type"] == "object"
    assert provider.last_metrics == {
        "eval_count": 12,
        "eval_duration": 1000,
        "prompt_eval_count": 50,
    }


@pytest.mark.unit
@patch("hai_sh.providers.ollama.requests.post")
def test_generate_streaming_records_metrics(mock_post, valid_config):
    mock_response = Mock()
    mock_response.iter_lines.return_value = [
        json.dumps({"response": "Hi", "done": False}).encode(),
        json.dumps({"response": "", "done": True, "eval_count": 3, "total_duration": 99}).encode(),
    ]
    mock_post.return_value = mock_response
    provider = OllamaProvider(valid_config)
    assert provider.generate("hello") == "Hi"
    assert provider.last_metrics == {"eval_count": 3, "total_duration": 99}


@pytest.mark.unit
def test_build_payload_schema_format_appends_no_command_hint():
    """The schema requires "command", so the prompt says how to leave it empty."""
    from hai_sh.prompt import RESPONSE_SCHEMA_HINT

    payload = OllamaProvider({"format": "schema"}).build_payload("what is a pid", None, "SYS")
    assert payload["prompt"].startswith(f"SYS\n\n{RESPONSE_SCHEMA_HINT}")
    plain = OllamaProvider({}).build_payload("what is a pid", None, "SYS")
    assert RESPONSE_SCHEMA_HINT not in plain["prompt"]


# ============================================================================
# think flag fallback
# ============================================================================


def _http_response(status, text="", body=None):
    resp = MagicMock()
    resp.status_code = status
    resp.text = text
    if status >= 400:
        resp.raise_for_status.side_effect = requests.exceptions.HTTPError(f"{status}")
    else:
        resp.raise_for_status.return_value = None
        resp.json.return_value = body or {"response": "ok", "done": True}
    return resp


@pytest.mark.unit
@patch("hai_sh.providers.ollama.requests.post")
def test_generate_retries_without_think_when_model_rejects_it(mock_post):
    """A model without thinking support gets the request again, minus think."""
    replies = [
        _http_response(400, '{"error":"\\"llama3.2\\" does not support thinking"}'),
        _http_response(200, body={"response": "ok", "done": True}),
    ]
    sent = []

    def fake_post(url, json, **kwargs):
        sent.append(dict(json))
        return replies[len(sent) - 1]

    mock_post.side_effect = fake_post
    provider = OllamaProvider({"model": "llama3.2", "think": False, "stream": False})

    assert provider.generate("list files") == "ok"
    assert len(sent) == 2
    assert sent[0]["think"] is False
    assert "think" not in sent[1]
    # Later requests leave the flag off.
    assert "think" not in provider.build_payload("x")


@pytest.mark.unit
@patch("hai_sh.providers.ollama.requests.post")
def test_generate_does_not_retry_other_400s(mock_post):
    """Only a refusal that mentions think triggers the retry."""
    mock_post.return_value = _http_response(400, '{"error":"model not found"}')
    provider = OllamaProvider({"model": "nope", "think": False, "stream": False})

    with pytest.raises(RuntimeError):
        provider.generate("list files")
    assert mock_post.call_count == 1


@pytest.mark.unit
@pytest.mark.parametrize("stream", [False, True])
@patch("hai_sh.providers.ollama.requests.post")
def test_generate_missing_model_names_the_pull_command(mock_post, stream):
    """A model that was never pulled gets a fix-it message, not a bare 404."""
    mock_post.return_value = _http_response(404, '{"error":"model \'gemma4:e2b\' not found"}')
    provider = OllamaProvider({"model": "gemma4:e2b", "stream": stream})

    with pytest.raises(OllamaModelNotFoundError) as exc:
        provider.generate("list files")

    assert exc.value.model == "gemma4:e2b"
    assert "ollama pull gemma4:e2b" in str(exc.value)
    # Still a RuntimeError, so existing callers keep working.
    assert isinstance(exc.value, RuntimeError)
    assert mock_post.call_count == 1


@pytest.mark.unit
@patch("hai_sh.providers.ollama.requests.post")
def test_generate_other_404_stays_a_plain_http_error(mock_post):
    """A 404 that is not about the model (e.g. wrong base_url path) is not misreported."""
    mock_post.return_value = _http_response(404, "404 page not found")
    provider = OllamaProvider({"model": "gemma4:e2b", "stream": False})

    with pytest.raises(RuntimeError) as exc:
        provider.generate("list files")

    assert not isinstance(exc.value, OllamaModelNotFoundError)
    assert "Ollama HTTP error" in str(exc.value)
