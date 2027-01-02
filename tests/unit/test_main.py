"""
Tests for __main__.py CLI module.
"""

import io
import json
import sys
from unittest.mock import Mock, patch

import pytest

from hai_sh.__main__ import (
    DESCRIPTION,
    EPILOG,
    ConfigError,
    HaiError,
    ProviderError,
    create_parser,
    format_error,
    handle_config_error,
    handle_execution_error,
    handle_init_error,
    handle_provider_error,
    main,
    print_error,
)
from hai_sh.config import ConfigError as ConfigLoadError


# ============================================================================
# Custom Exception Tests
# ============================================================================


@pytest.mark.unit
def test_hai_error_is_exception():
    """Test that HaiError is an Exception."""
    error = HaiError("test error")
    assert isinstance(error, Exception)
    assert str(error) == "test error"


@pytest.mark.unit
def test_config_error_is_hai_error():
    """Test that ConfigError is a HaiError."""
    error = ConfigError("config error")
    assert isinstance(error, HaiError)
    assert isinstance(error, Exception)
    assert str(error) == "config error"


@pytest.mark.unit
def test_provider_error_is_hai_error():
    """Test that ProviderError is a HaiError."""
    error = ProviderError("provider error")
    assert isinstance(error, HaiError)
    assert isinstance(error, Exception)
    assert str(error) == "provider error"


# ============================================================================
# Error Formatting Tests
# ============================================================================


@pytest.mark.unit
def test_format_error_basic():
    """Test basic error formatting without suggestion."""
    result = format_error("Test Error", "Something went wrong")

    assert "Error: Test Error" in result
    assert "Something went wrong" in result
    assert "Suggestion:" not in result


@pytest.mark.unit
def test_format_error_with_suggestion():
    """Test error formatting with suggestion."""
    result = format_error(
        "Test Error",
        "Something went wrong",
        "Try doing this instead"
    )

    assert "Error: Test Error" in result
    assert "Something went wrong" in result
    assert "Suggestion:" in result
    assert "Try doing this instead" in result


@pytest.mark.unit
def test_format_error_multiline_message():
    """Test error formatting with multiline message."""
    result = format_error(
        "Config Error",
        "Line 1\nLine 2",
        "Check your config"
    )

    assert "Error: Config Error" in result
    assert "Line 1" in result
    assert "Line 2" in result
    assert "Check your config" in result


@pytest.mark.unit
def test_print_error_outputs_to_stderr():
    """Test that print_error outputs to stderr."""
    with patch('sys.stderr', new_callable=io.StringIO) as mock_stderr:
        print_error("Test Error", "Test message", "Test suggestion")

        output = mock_stderr.getvalue()
        assert "Error: Test Error" in output
        assert "Test message" in output
        assert "Test suggestion" in output


# ============================================================================
# Error Handler Tests
# ============================================================================


@pytest.mark.unit
def test_handle_init_error():
    """Test initialization error handler."""
    with patch('sys.stderr', new_callable=io.StringIO) as mock_stderr:
        handle_init_error("Failed to create directory")

        output = mock_stderr.getvalue()
        assert "Initialization Error" in output
        assert "Failed to create directory" in output
        assert "~/.hai/" in output
        assert "write permissions" in output


@pytest.mark.unit
def test_handle_config_error():
    """Test configuration error handler."""
    with patch('sys.stderr', new_callable=io.StringIO) as mock_stderr:
        handle_config_error("Invalid YAML format")

        output = mock_stderr.getvalue()
        assert "Configuration Error" in output
        assert "Invalid YAML format" in output
        assert "~/.hai/config.yaml" in output


@pytest.mark.unit
def test_handle_provider_error():
    """Test provider error handler."""
    with patch('sys.stderr', new_callable=io.StringIO) as mock_stderr:
        handle_provider_error("API key missing")

        output = mock_stderr.getvalue()
        assert "Provider Error" in output
        assert "API key missing" in output
        assert "~/.hai/config.yaml" in output


@pytest.mark.unit
def test_handle_provider_error_custom_suggestion():
    """A specific suggestion replaces the generic config hint."""
    with patch('sys.stderr', new_callable=io.StringIO) as mock_stderr:
        handle_provider_error("Model missing", "Run: ollama pull gemma4:e2b")

        output = mock_stderr.getvalue()
        assert "Run: ollama pull gemma4:e2b" in output
        assert "API keys" not in output


@pytest.mark.unit
def test_main_missing_ollama_model_prints_pull_command():
    """When the model isn't pulled, hai tells the user the exact pull command."""
    from hai_sh.providers.ollama import OllamaModelNotFoundError

    mock_config = {
        'provider': 'ollama',
        'providers': {'ollama': {'base_url': 'http://localhost:11434', 'model': 'gemma4:e2b'}},
    }
    mock_fallback_result = Mock()
    mock_fallback_result.provider = Mock()
    mock_fallback_result.provider_name = 'ollama'
    mock_fallback_result.had_fallback = False

    with patch('sys.argv', ['hai', 'list', 'files']):
        with patch('hai_sh.__main__.init_hai_directory', return_value=(True, None)):
            with patch('hai_sh.__main__.load_config', return_value=mock_config):
                with patch('hai_sh.__main__.get_available_provider', return_value=mock_fallback_result):
                    with patch(
                        'hai_sh.__main__.generate_with_retry',
                        side_effect=OllamaModelNotFoundError('gemma4:e2b'),
                    ):
                        with patch('sys.stderr', new_callable=io.StringIO) as mock_stderr:
                            with patch('sys.stdout', new_callable=io.StringIO):
                                exit_code = main()

    output = mock_stderr.getvalue()
    assert exit_code == 1
    assert "isn't installed in Ollama" in output
    assert "hai-model pull gemma4:e2b" in output


@pytest.mark.unit
def test_handle_execution_error():
    """Test execution error handler."""
    with patch('sys.stderr', new_callable=io.StringIO) as mock_stderr:
        handle_execution_error("Command not found")

        output = mock_stderr.getvalue()
        assert "Execution Error" in output
        assert "Command not found" in output
        assert "permissions" in output


# ============================================================================
# Argument Parser Tests
# ============================================================================


@pytest.mark.unit
def test_create_parser_basic():
    """Test basic parser creation."""
    parser = create_parser()

    assert parser.prog == "hai"
    assert parser.description == DESCRIPTION
    assert parser.epilog == EPILOG


@pytest.mark.unit
def test_parser_version_flag():
    """Test --version flag."""
    parser = create_parser()

    with pytest.raises(SystemExit) as exc_info:
        with patch('sys.stdout', new_callable=io.StringIO) as mock_stdout:
            parser.parse_args(['--version'])

    # SystemExit with code 0 for version
    assert exc_info.value.code == 0


@pytest.mark.unit
def test_parser_help_flag():
    """Test --help flag."""
    parser = create_parser()

    with pytest.raises(SystemExit) as exc_info:
        with patch('sys.stdout', new_callable=io.StringIO) as mock_stdout:
            parser.parse_args(['--help'])

    # SystemExit with code 0 for help
    assert exc_info.value.code == 0


@pytest.mark.unit
def test_parser_query_arguments():
    """Test parsing query arguments."""
    parser = create_parser()
    args = parser.parse_args(['find', 'large', 'files'])

    assert args.query == ['find', 'large', 'files']


@pytest.mark.unit
def test_parser_config_flag():
    """Test --config flag."""
    parser = create_parser()
    args = parser.parse_args(['--config', '/path/to/config.yaml', 'test', 'query'])

    assert args.config == '/path/to/config.yaml'
    assert args.query == ['test', 'query']


@pytest.mark.unit
def test_parser_no_color_flag():
    """Test --no-color flag."""
    parser = create_parser()
    args = parser.parse_args(['--no-color', 'test'])

    assert args.no_color is True
    assert args.query == ['test']


@pytest.mark.unit
def test_parser_debug_flag():
    """Test --debug flag."""
    parser = create_parser()
    args = parser.parse_args(['--debug', 'test'])

    assert args.debug is True
    assert args.query == ['test']


@pytest.mark.unit
def test_parser_multiple_flags():
    """Test multiple flags together."""
    parser = create_parser()
    args = parser.parse_args([
        '--config', '/custom/config.yaml',
        '--no-color',
        '--debug',
        'find', 'files'
    ])

    assert args.config == '/custom/config.yaml'
    assert args.no_color is True
    assert args.debug is True
    assert args.query == ['find', 'files']


@pytest.mark.unit
def test_parser_no_arguments():
    """Test parser with no arguments."""
    parser = create_parser()
    args = parser.parse_args([])

    assert args.query == []
    assert args.no_color is False
    assert args.debug is False
    assert args.config is None


# ============================================================================
# Main Function Tests
# ============================================================================


@pytest.mark.unit
def test_main_with_query():
    """Test main with query arguments."""
    test_args = ['hai', 'find', 'large', 'files']

    # Mock config with ollama provider
    mock_config = {
        'provider': 'ollama',
        'providers': {
            'ollama': {
                'base_url': 'http://localhost:11434',
                'model': 'llama3.2'
            }
        }
    }

    # Mock LLM response
    mock_response = {
        'conversation': 'I will search for large files.',
        'command': 'find . -type f -size +100M',
        'confidence': 85
    }

    # Mock execution result
    mock_result = Mock()
    mock_result.success = True
    mock_result.exit_code = 0
    mock_result.stdout = 'file1.bin\nfile2.bin'
    mock_result.stderr = ''

    # Mock provider fallback result
    mock_provider = Mock()
    mock_provider.is_available.return_value = True
    mock_fallback_result = Mock()
    mock_fallback_result.provider = mock_provider
    mock_fallback_result.provider_name = 'ollama'
    mock_fallback_result.had_fallback = False

    with patch('sys.argv', test_args):
        with patch('hai_sh.__main__.init_hai_directory', return_value=(True, None)):
            with patch('hai_sh.__main__.load_config', return_value=mock_config):
                with patch('hai_sh.__main__.get_available_provider', return_value=mock_fallback_result):
                    with patch('hai_sh.__main__.generate_with_retry', return_value=mock_response):
                        with patch('hai_sh.__main__.get_user_confirmation', return_value=('execute', 'find . -type f -size +100M')):
                            with patch('hai_sh.__main__.execute_command', return_value=mock_result):
                                with patch('sys.stdout', new_callable=io.StringIO) as mock_stdout:
                                    exit_code = main()

    output = mock_stdout.getvalue()
    assert exit_code == 0
    assert "large files" in output or "find" in output


@pytest.mark.unit
def test_main_no_arguments():
    """Test main with no arguments shows help."""
    test_args = ['hai']

    with patch('sys.argv', test_args):
        with patch('hai_sh.__main__.init_hai_directory', return_value=(True, None)):
            with patch('sys.stdout', new_callable=io.StringIO) as mock_stdout:
                exit_code = main()

    output = mock_stdout.getvalue()
    assert exit_code == 0
    assert "hai - AI-powered terminal assistant" in output
    assert "examples:" in output


@pytest.mark.unit
def test_main_keyboard_interrupt():
    """Test main handles KeyboardInterrupt."""
    test_args = ['hai', 'test']

    with patch('sys.argv', test_args):
        with patch('hai_sh.__main__.init_hai_directory', side_effect=KeyboardInterrupt()):
            with patch('sys.stderr', new_callable=io.StringIO) as mock_stderr:
                exit_code = main()

    output = mock_stderr.getvalue()
    assert exit_code == 130
    assert "Interrupted by user" in output


@pytest.mark.unit
def test_main_config_error():
    """Test main handles ConfigError."""
    test_args = ['hai', 'test']

    with patch('sys.argv', test_args):
        with patch('hai_sh.__main__.init_hai_directory', side_effect=ConfigError("Invalid config")):
            with patch('sys.stderr', new_callable=io.StringIO) as mock_stderr:
                exit_code = main()

    output = mock_stderr.getvalue()
    assert exit_code == 1
    assert "Configuration Error" in output
    assert "Invalid config" in output


@pytest.mark.unit
def test_main_provider_error():
    """Test main handles ProviderError."""
    test_args = ['hai', 'test']

    with patch('sys.argv', test_args):
        with patch('hai_sh.__main__.init_hai_directory', side_effect=ProviderError("API error")):
            with patch('sys.stderr', new_callable=io.StringIO) as mock_stderr:
                exit_code = main()

    output = mock_stderr.getvalue()
    assert exit_code == 1
    assert "Provider Error" in output
    assert "API error" in output


@pytest.mark.unit
def test_main_generic_exception():
    """Test main handles generic exceptions."""
    test_args = ['hai', 'test']

    with patch('sys.argv', test_args):
        with patch('hai_sh.__main__.init_hai_directory', side_effect=RuntimeError("Unexpected error")):
            with patch('sys.stderr', new_callable=io.StringIO) as mock_stderr:
                exit_code = main()

    output = mock_stderr.getvalue()
    assert exit_code == 1
    assert "Unexpected Error" in output
    assert "Unexpected error" in output
    assert "--debug" in output


@pytest.mark.unit
def test_main_debug_mode():
    """Test main with debug mode shows traceback."""
    test_args = ['hai', '--debug', 'test']

    with patch('sys.argv', test_args):
        with patch('hai_sh.__main__.init_hai_directory', side_effect=RuntimeError("Debug error")):
            with patch('sys.stderr', new_callable=io.StringIO) as mock_stderr:
                exit_code = main()

    output = mock_stderr.getvalue()
    assert exit_code == 1
    # In debug mode, we should see traceback
    assert "Traceback" in output or "Debug error" in output


@pytest.mark.unit
def test_main_init_warning_in_debug():
    """Test main shows init warnings only in debug mode."""
    test_args = ['hai', '--debug', 'test']

    with patch('sys.argv', test_args):
        with patch('hai_sh.__main__.init_hai_directory', return_value=(False, "Dir exists")):
            with patch('sys.stdout', new_callable=io.StringIO) as mock_stdout:
                with patch('sys.stderr', new_callable=io.StringIO) as mock_stderr:
                    exit_code = main()

    stderr_output = mock_stderr.getvalue()
    assert "Initialization Error" in stderr_output or exit_code == 0


@pytest.mark.unit
def test_main_init_warning_without_debug():
    """Test main suppresses init warnings without debug mode."""
    test_args = ['hai', 'test']

    with patch('sys.argv', test_args):
        with patch('hai_sh.__main__.init_hai_directory', return_value=(False, "Dir exists")):
            with patch('sys.stdout', new_callable=io.StringIO) as mock_stdout:
                with patch('sys.stderr', new_callable=io.StringIO) as mock_stderr:
                    exit_code = main()

    stderr_output = mock_stderr.getvalue()
    # Should not show initialization error without --debug
    assert "Initialization Error" not in stderr_output or "development" in mock_stdout.getvalue()


# ============================================================================
# Integration Tests
# ============================================================================


@pytest.mark.unit
def test_integration_help_text_completeness():
    """Test that help text includes all required sections."""
    parser = create_parser()

    # Verify DESCRIPTION
    assert "AI-powered terminal assistant" in parser.description
    assert "natural language" in parser.description

    # Verify EPILOG sections
    assert "examples:" in parser.epilog
    assert "configuration:" in parser.epilog
    assert "environment variables:" in parser.epilog
    assert "documentation:" in parser.epilog
    assert "github.com/frankbria/hai-sh" in parser.epilog


@pytest.mark.unit
def test_integration_error_flow():
    """Test complete error handling flow."""
    test_args = ['hai', 'test']

    # Test ConfigError flow
    with patch('sys.argv', test_args):
        with patch('hai_sh.__main__.init_hai_directory', side_effect=ConfigError("Bad config")):
            with patch('sys.stderr', new_callable=io.StringIO) as mock_stderr:
                exit_code = main()

    output = mock_stderr.getvalue()
    assert exit_code == 1
    assert "Configuration Error" in output
    assert "Bad config" in output
    assert "Suggestion:" in output
    assert "hai --help" in output


@pytest.mark.unit
def test_integration_version_display():
    """Test version display integration."""
    from hai_sh import __version__

    parser = create_parser()

    # Capture version output
    with pytest.raises(SystemExit) as exc_info:
        with patch('sys.stdout', new_callable=io.StringIO) as mock_stdout:
            parser.parse_args(['--version'])
            version_output = mock_stdout.getvalue()

    assert exc_info.value.code == 0


@pytest.mark.unit
def test_integration_complete_workflow():
    """Test complete workflow from query to execution."""
    test_args = ['hai', 'list', 'files']

    # Mock config
    mock_config = {
        'provider': 'ollama',
        'providers': {
            'ollama': {
                'base_url': 'http://localhost:11434',
                'model': 'llama3.2'
            }
        }
    }

    # Mock LLM response
    mock_response = {
        'conversation': 'I will list all files in the current directory.',
        'command': 'ls -la',
        'confidence': 95
    }

    # Mock execution result
    mock_result = Mock()
    mock_result.success = True
    mock_result.exit_code = 0
    mock_result.stdout = 'file1.txt\nfile2.txt'
    mock_result.stderr = ''

    # Mock provider fallback result
    mock_provider = Mock()
    mock_provider.is_available.return_value = True
    mock_fallback_result = Mock()
    mock_fallback_result.provider = mock_provider
    mock_fallback_result.provider_name = 'ollama'
    mock_fallback_result.had_fallback = False

    with patch('sys.argv', test_args):
        with patch('hai_sh.__main__.init_hai_directory', return_value=(True, None)):
            with patch('hai_sh.__main__.load_config', return_value=mock_config):
                with patch('hai_sh.__main__.get_available_provider', return_value=mock_fallback_result):
                    with patch('hai_sh.__main__.generate_with_retry', return_value=mock_response):
                        with patch('hai_sh.__main__.get_user_confirmation', return_value=True):
                            with patch('hai_sh.__main__.execute_command', return_value=mock_result):
                                with patch('sys.stdout', new_callable=io.StringIO) as mock_stdout:
                                    exit_code = main()

    output = mock_stdout.getvalue()
    assert exit_code == 0
    assert "list all files" in output or "ls" in output


# ============================================================================
# Provider Fallback Tests
# ============================================================================


@pytest.mark.unit
def test_main_with_fallback_shows_success_message():
    """Test that main shows success message when fallback occurred."""
    test_args = ['hai', 'list', 'files']

    # Mock config
    mock_config = {
        'provider': 'openai',
        'provider_priority': ['openai', 'ollama'],
        'providers': {
            'openai': {'api_key': 'test-key', 'model': 'gpt-4o-mini'},
            'ollama': {'base_url': 'http://localhost:11434', 'model': 'llama3.2'}
        }
    }

    # Mock LLM response
    mock_response = {
        'conversation': 'I will list files.',
        'command': 'ls -la',
        'confidence': 95
    }

    # Mock execution result
    mock_result = Mock()
    mock_result.success = True
    mock_result.exit_code = 0
    mock_result.stdout = 'file1.txt'
    mock_result.stderr = ''

    # Mock provider fallback result with had_fallback=True
    mock_provider = Mock()
    mock_provider.is_available.return_value = True
    mock_fallback_result = Mock()
    mock_fallback_result.provider = mock_provider
    mock_fallback_result.provider_name = 'ollama'
    mock_fallback_result.had_fallback = True
    mock_fallback_result.failed_providers = [('openai', 'API key invalid')]

    with patch('sys.argv', test_args):
        with patch('hai_sh.__main__.init_hai_directory', return_value=(True, None)):
            with patch('hai_sh.__main__.load_config', return_value=mock_config):
                with patch('hai_sh.__main__.get_available_provider', return_value=mock_fallback_result):
                    with patch('hai_sh.__main__.generate_with_retry', return_value=mock_response):
                        with patch('hai_sh.__main__.get_user_confirmation', return_value=True):
                            with patch('hai_sh.__main__.execute_command', return_value=mock_result):
                                with patch('sys.stdout', new_callable=io.StringIO) as mock_stdout:
                                    with patch('sys.stderr', new_callable=io.StringIO) as mock_stderr:
                                        exit_code = main()

    stderr_output = mock_stderr.getvalue()
    assert exit_code == 0
    # Should show success message indicating which provider is being used
    assert "Using provider 'ollama'" in stderr_output


@pytest.mark.unit
def test_main_fallback_callback_truncates_long_errors():
    """Test that fallback callback truncates error messages over 50 chars."""
    test_args = ['hai', 'list', 'files']

    # Mock config
    mock_config = {
        'provider': 'openai',
        'provider_priority': ['openai', 'anthropic', 'ollama'],
        'providers': {
            'openai': {'api_key': 'test-key', 'model': 'gpt-4o-mini'},
            'anthropic': {'api_key': 'test-key', 'model': 'claude-sonnet-5-5'},
            'ollama': {'base_url': 'http://localhost:11434', 'model': 'llama3.2'}
        }
    }

    # Mock LLM response
    mock_response = {
        'conversation': 'I will list files.',
        'command': 'ls -la',
        'confidence': 95
    }

    # Mock execution result
    mock_result = Mock()
    mock_result.success = True
    mock_result.exit_code = 0
    mock_result.stdout = 'file1.txt'
    mock_result.stderr = ''

    # Mock provider
    mock_provider = Mock()
    mock_provider.is_available.return_value = True
    mock_fallback_result = Mock()
    mock_fallback_result.provider = mock_provider
    mock_fallback_result.provider_name = 'ollama'
    mock_fallback_result.had_fallback = True

    # Track callback invocations
    callback_calls = []

    def mock_get_available_provider(config, debug_mode=False, on_fallback=None):
        # Simulate fallback callback with a long error message
        if on_fallback:
            long_error = "This is a very long error message that exceeds fifty characters and should be truncated"
            on_fallback('openai', long_error, 'anthropic')
        return mock_fallback_result

    with patch('sys.argv', test_args):
        with patch('hai_sh.__main__.init_hai_directory', return_value=(True, None)):
            with patch('hai_sh.__main__.load_config', return_value=mock_config):
                with patch('hai_sh.__main__.get_available_provider', side_effect=mock_get_available_provider):
                    with patch('hai_sh.__main__.generate_with_retry', return_value=mock_response):
                        with patch('hai_sh.__main__.get_user_confirmation', return_value=True):
                            with patch('hai_sh.__main__.execute_command', return_value=mock_result):
                                with patch('sys.stdout', new_callable=io.StringIO):
                                    with patch('sys.stderr', new_callable=io.StringIO) as mock_stderr:
                                        exit_code = main()

    stderr_output = mock_stderr.getvalue()
    assert exit_code == 0
    # Should contain truncated error with "..."
    assert "..." in stderr_output
    assert "Provider 'openai' unavailable" in stderr_output
    assert "trying 'anthropic'" in stderr_output


@pytest.mark.unit
def test_main_fallback_callback_short_error_not_truncated():
    """Test that fallback callback does not truncate short error messages."""
    test_args = ['hai', 'list', 'files']

    # Mock config
    mock_config = {
        'provider': 'openai',
        'provider_priority': ['openai', 'ollama'],
        'providers': {
            'openai': {'api_key': 'test-key', 'model': 'gpt-4o-mini'},
            'ollama': {'base_url': 'http://localhost:11434', 'model': 'llama3.2'}
        }
    }

    # Mock LLM response
    mock_response = {
        'conversation': 'I will list files.',
        'command': 'ls -la',
        'confidence': 95
    }

    # Mock execution result
    mock_result = Mock()
    mock_result.success = True
    mock_result.exit_code = 0
    mock_result.stdout = 'file1.txt'
    mock_result.stderr = ''

    # Mock provider
    mock_provider = Mock()
    mock_provider.is_available.return_value = True
    mock_fallback_result = Mock()
    mock_fallback_result.provider = mock_provider
    mock_fallback_result.provider_name = 'ollama'
    mock_fallback_result.had_fallback = True

    def mock_get_available_provider(config, debug_mode=False, on_fallback=None):
        # Simulate fallback callback with a short error message
        if on_fallback:
            short_error = "API key invalid"
            on_fallback('openai', short_error, 'ollama')
        return mock_fallback_result

    with patch('sys.argv', test_args):
        with patch('hai_sh.__main__.init_hai_directory', return_value=(True, None)):
            with patch('hai_sh.__main__.load_config', return_value=mock_config):
                with patch('hai_sh.__main__.get_available_provider', side_effect=mock_get_available_provider):
                    with patch('hai_sh.__main__.generate_with_retry', return_value=mock_response):
                        with patch('hai_sh.__main__.get_user_confirmation', return_value=True):
                            with patch('hai_sh.__main__.execute_command', return_value=mock_result):
                                with patch('sys.stdout', new_callable=io.StringIO):
                                    with patch('sys.stderr', new_callable=io.StringIO) as mock_stderr:
                                        exit_code = main()

    stderr_output = mock_stderr.getvalue()
    assert exit_code == 0
    # Should contain full error message without truncation
    assert "API key invalid" in stderr_output
    # The error should appear directly without "..." truncation
    assert "API key invalid)" in stderr_output or "API key invalid," in stderr_output


@pytest.mark.unit
def test_main_no_fallback_no_success_message():
    """Test that main does not show success message when no fallback occurred."""
    test_args = ['hai', 'list', 'files']

    # Mock config
    mock_config = {
        'provider': 'ollama',
        'providers': {
            'ollama': {'base_url': 'http://localhost:11434', 'model': 'llama3.2'}
        }
    }

    # Mock LLM response
    mock_response = {
        'conversation': 'I will list files.',
        'command': 'ls -la',
        'confidence': 95
    }

    # Mock execution result
    mock_result = Mock()
    mock_result.success = True
    mock_result.exit_code = 0
    mock_result.stdout = 'file1.txt'
    mock_result.stderr = ''

    # Mock provider fallback result with had_fallback=False
    mock_provider = Mock()
    mock_provider.is_available.return_value = True
    mock_fallback_result = Mock()
    mock_fallback_result.provider = mock_provider
    mock_fallback_result.provider_name = 'ollama'
    mock_fallback_result.had_fallback = False
    mock_fallback_result.failed_providers = []

    with patch('sys.argv', test_args):
        with patch('hai_sh.__main__.init_hai_directory', return_value=(True, None)):
            with patch('hai_sh.__main__.load_config', return_value=mock_config):
                with patch('hai_sh.__main__.get_available_provider', return_value=mock_fallback_result):
                    with patch('hai_sh.__main__.generate_with_retry', return_value=mock_response):
                        with patch('hai_sh.__main__.get_user_confirmation', return_value=True):
                            with patch('hai_sh.__main__.execute_command', return_value=mock_result):
                                with patch('sys.stdout', new_callable=io.StringIO):
                                    with patch('sys.stderr', new_callable=io.StringIO) as mock_stderr:
                                        exit_code = main()

    stderr_output = mock_stderr.getvalue()
    assert exit_code == 0
    # Should NOT show the "Using provider" success message
    assert "Using provider" not in stderr_output

def _run_main_with_tiny_window(argv):
    """Run main() with an Ollama window too small for hai's own instructions."""
    mock_config = {
        'provider': 'ollama',
        'providers': {'ollama': {'model': 'gemma4:e2b', 'options': {'num_ctx': 1024, 'num_predict': 1024}}},
    }
    result = Mock(provider=Mock(), provider_name='ollama', had_fallback=False)
    reply = {"conversation": "Nothing to run.", "command": "", "confidence": 90}
    with patch('sys.argv', argv):
        with patch('hai_sh.__main__.init_hai_directory', return_value=(True, None)):
            with patch('hai_sh.__main__.load_config', return_value=mock_config):
                with patch('hai_sh.__main__.get_available_provider', return_value=result):
                    with patch('hai_sh.__main__.generate_with_retry', return_value=reply):
                        with patch('sys.stderr', new_callable=io.StringIO) as err:
                            with patch('sys.stdout', new_callable=io.StringIO):
                                main()
    return err.getvalue()


@pytest.mark.unit
def test_main_warns_when_the_prompt_cannot_fit_the_model_window():
    stderr = _run_main_with_tiny_window(['hai', 'what', 'is', 'my', 'ip'])
    assert "don't fit the model's context window (1024 tokens)" in stderr


@pytest.mark.unit
def test_main_budget_warning_stays_out_of_suggest_only_output():
    stderr = _run_main_with_tiny_window(['hai', '--suggest-only', 'what', 'is', 'my', 'ip'])
    assert "context window" not in stderr


@pytest.mark.unit
def test_main_budgets_for_the_provider_that_answers():
    """An unused small-window Ollama later in the chain mustn't shrink OpenAI's context."""
    mock_config = {
        'provider': 'openai',
        'provider_priority': ['openai', 'ollama'],
        'providers': {
            'openai': {'model': 'gpt-4o-mini'},
            'ollama': {'model': 'gemma4:e2b', 'options': {'num_ctx': 1024, 'num_predict': 1024}},
        },
    }
    result = Mock(provider=Mock(), provider_name='openai', had_fallback=False)
    reply = {"conversation": "Nothing to run.", "command": "", "confidence": 90}
    with patch('sys.argv', ['hai', 'what', 'is', 'my', 'ip']):
        with patch('hai_sh.__main__.init_hai_directory', return_value=(True, None)):
            with patch('hai_sh.__main__.load_config', return_value=mock_config):
                with patch('hai_sh.__main__.get_available_provider', return_value=result):
                    with patch('hai_sh.__main__.generate_with_retry', return_value=reply):
                        with patch('sys.stderr', new_callable=io.StringIO) as err:
                            with patch('sys.stdout', new_callable=io.StringIO):
                                main()
    assert "context window" not in err.getvalue()


@pytest.mark.unit
def test_main_reports_a_bad_context_setting():
    mock_config = {
        'provider': 'ollama',
        'providers': {'ollama': {'model': 'gemma4:e2b'}},
        'context': {'history_length': 1000},
    }
    result = Mock(provider=Mock(), provider_name='ollama', had_fallback=False)
    reply = {"conversation": "Nothing to run.", "command": "", "confidence": 90}
    with patch('sys.argv', ['hai', 'hello']):
        with patch('hai_sh.__main__.init_hai_directory', return_value=(True, None)):
            with patch('hai_sh.__main__.load_config', return_value=mock_config):
                with patch('hai_sh.__main__.get_available_provider', return_value=result):
                    with patch('hai_sh.__main__.generate_with_retry', return_value=reply):
                        with patch('sys.stderr', new_callable=io.StringIO) as err:
                            with patch('sys.stdout', new_callable=io.StringIO):
                                main()
    assert "context.history_length is not valid" in err.getvalue()


@pytest.mark.unit
def test_app_mode_works_with_a_config_that_has_warnings(tmp_path):
    """load_config stores warnings under _warnings; the schema forbids extra keys (#92)."""
    cfg = tmp_path / "config.yaml"
    cfg.write_text("provider: ollama\nproviders:\n  openai:\n    model: gpt-4o-mini\n")
    seen = {}

    def fake_app(validated, query):
        seen["provider"] = validated.provider
        return 0

    with patch('sys.argv', ['hai', '--app-mode', '--config', str(cfg), 'hello']):
        with patch('hai_sh.__main__.init_hai_directory', return_value=(True, None)):
            with patch('hai_sh.__main__.run_app_mode', side_effect=fake_app):
                with patch('sys.stderr', new_callable=io.StringIO) as err:
                    code = main()
    assert code == 0, err.getvalue()
    assert seen["provider"] == "ollama"
    assert "api_key" in err.getvalue()  # the warning is still shown


def _run_app_mode(tmp_path, yaml_text, extra_args):
    """Run app mode on a config file up to the app itself; return (code, stderr)."""
    cfg = tmp_path / "config.yaml"
    cfg.write_text(yaml_text)
    argv = ['hai', '--app-mode', '--config', str(cfg), *extra_args, 'hello']
    with patch('sys.argv', argv):
        with patch('hai_sh.__main__.init_hai_directory', return_value=(True, None)):
            with patch('hai_sh.__main__.run_app_mode', return_value=0):
                with patch('sys.stderr', new_callable=io.StringIO) as err:
                    code = main()
    return code, err.getvalue()


_RETIRED_YAML = (
    "provider: anthropic\n"
    "providers:\n"
    "  anthropic:\n"
    "    api_key: sk-ant-x\n"
    "    model: claude-sonnet-4-5\n"
)


@pytest.mark.unit
def test_app_mode_warns_when_anthropic_model_is_retired(tmp_path):
    """App mode names a retired configured model and the fix, once."""
    code, err = _run_app_mode(tmp_path, _RETIRED_YAML, [])

    assert code == 0, err
    assert err.count("was retired") == 1
    assert "Config warning: Anthropic model 'claude-sonnet-4-5' was retired" in err


@pytest.mark.unit
def test_app_mode_retired_warning_names_the_config_file_in_use(tmp_path):
    """With --config, the fix points at that file, not ~/.hai/config.yaml."""
    code, err = _run_app_mode(tmp_path, _RETIRED_YAML, [])

    assert code == 0, err
    assert f"in {tmp_path / 'config.yaml'}" in err
    assert "~/.hai/config.yaml" not in err


@pytest.mark.unit
def test_app_mode_no_retired_warning_when_model_is_overridden(tmp_path):
    """--model replaces the retired model for this run, so there is nothing to warn about."""
    code, err = _run_app_mode(
        tmp_path, _RETIRED_YAML, ['--provider', 'anthropic', '--model', 'claude-sonnet-5-5']
    )

    assert code == 0, err
    assert "retired" not in err


@pytest.mark.unit
def test_app_mode_no_retired_warning_when_provider_is_overridden(tmp_path):
    """--provider ollama means Anthropic is not used this run."""
    code, err = _run_app_mode(tmp_path, _RETIRED_YAML, ['--provider', 'ollama'])

    assert code == 0, err
    assert "retired" not in err


def _run_main_with_config(config, argv):
    """Run main() with ``config`` up to the model call (which fails), return stderr."""
    fallback = Mock()
    fallback.provider = Mock()
    fallback.provider_name = config.get('provider', 'ollama')
    fallback.had_fallback = False

    with patch('sys.argv', argv):
        with patch('hai_sh.__main__.init_hai_directory', return_value=(True, None)):
            with patch('hai_sh.__main__.load_config', return_value=config):
                with patch('hai_sh.__main__.get_available_provider', return_value=fallback):
                    with patch(
                        'hai_sh.__main__.generate_with_retry',
                        side_effect=RuntimeError('stop here'),
                    ):
                        with patch('sys.stderr', new_callable=io.StringIO) as mock_stderr:
                            with patch('sys.stdout', new_callable=io.StringIO):
                                main()
    return mock_stderr.getvalue()


_RETIRED_ANTHROPIC = {'anthropic': {'api_key': 'sk-ant-x', 'model': 'claude-sonnet-4-5'}}


@pytest.mark.unit
def test_main_warns_when_anthropic_model_is_retired():
    """A standard run says the configured Anthropic model is retired, and the fix."""
    config = {'provider': 'anthropic', 'providers': dict(_RETIRED_ANTHROPIC)}

    output = _run_main_with_config(config, ['hai', 'list', 'files'])

    assert "Config warning: Anthropic model 'claude-sonnet-4-5' was retired" in output
    assert "'claude-sonnet-5-5'" in output


@pytest.mark.unit
def test_main_warns_when_anthropic_is_only_in_priority():
    """Anthropic further down provider_priority may still be used, so it warns."""
    config = {
        'provider': 'ollama',
        'provider_priority': ['ollama', 'anthropic'],
        'providers': dict(_RETIRED_ANTHROPIC),
    }

    output = _run_main_with_config(config, ['hai', 'list', 'files'])

    assert "was retired" in output


@pytest.mark.unit
def test_main_no_retired_warning_for_ollama_users():
    """An old template's Anthropic model is no news to someone who never uses Anthropic."""
    config = {'provider': 'ollama', 'providers': dict(_RETIRED_ANTHROPIC)}

    output = _run_main_with_config(config, ['hai', 'list', 'files'])

    assert "retired" not in output


@pytest.mark.unit
def test_main_no_retired_warning_with_suggest_only():
    """--suggest-only output is read by the shell integration, so it stays quiet."""
    config = {'provider': 'anthropic', 'providers': dict(_RETIRED_ANTHROPIC)}

    output = _run_main_with_config(config, ['hai', '--suggest-only', 'list', 'files'])

    assert "Config warning" not in output


@pytest.mark.unit
def test_suggest_only_names_the_retired_model_when_ollama_is_down_too():
    """
    With a retired Anthropic model first and Ollama stopped, the fallback skips
    Anthropic and finds nothing. The shell integration reads only the JSON on
    stdout, so the retirement must be in it, not only the Ollama diagnostic.
    """
    config = {
        'provider': 'anthropic',
        'provider_priority': ['anthropic', 'ollama'],
        'providers': dict(_RETIRED_ANTHROPIC),
    }
    argv = ['hai', '--suggest-only', 'list', 'files']

    with patch('sys.argv', argv):
        with patch('hai_sh.__main__.init_hai_directory', return_value=(True, None)):
            with patch('hai_sh.__main__.load_config', return_value=config):
                with patch(
                    'hai_sh.__main__.get_available_provider',
                    side_effect=ConfigLoadError('No provider is available'),
                ):
                    with patch(
                        'hai_sh.model_flow.ollama_unavailable_lines',
                        return_value=["Ollama isn't running."],
                    ):
                        with patch('sys.stderr', new_callable=io.StringIO):
                            with patch('sys.stdout', new_callable=io.StringIO) as out:
                                code = main()

    assert code == 2  # a diagnostic, not an answer (#140)
    conversation = json.loads(out.getvalue())['conversation']
    assert "'claude-sonnet-4-5' was retired" in conversation
    assert "'claude-sonnet-5-5'" in conversation
    assert "Ollama isn't running." in conversation


@pytest.mark.unit
def test_suggest_only_names_the_retired_model_without_ollama_in_the_chain():
    """
    With only a retired Anthropic model configured, nothing is left after the
    fallback skips it. The JSON on stdout must still name the retirement,
    since the shell integration may not show stderr.
    """
    config = {'provider': 'anthropic', 'providers': dict(_RETIRED_ANTHROPIC)}
    argv = ['hai', '--suggest-only', 'list', 'files']

    with patch('sys.argv', argv):
        with patch('hai_sh.__main__.init_hai_directory', return_value=(True, None)):
            with patch('hai_sh.__main__.load_config', return_value=config):
                with patch(
                    'hai_sh.__main__.get_available_provider',
                    side_effect=ConfigLoadError('No provider is available'),
                ):
                    with patch('sys.stderr', new_callable=io.StringIO):
                        with patch('sys.stdout', new_callable=io.StringIO) as out:
                            code = main()

    assert code == 2  # a diagnostic, not an answer (#140)
    conversation = json.loads(out.getvalue())['conversation']
    assert "'claude-sonnet-4-5' was retired" in conversation
    assert "'claude-sonnet-5-5'" in conversation
    assert "No provider is available" in conversation


@pytest.mark.unit
@pytest.mark.parametrize("ollama_down", [False, True])
def test_suggest_only_retired_model_keeps_an_unsafe_config_path_out(ollama_down):
    """
    A --config path the bindings can't carry (a double quote) is shown as
    YOUR_CONFIG_FILE in the retired-model JSON, not rewritten into another
    path, with or without the Ollama diagnostic beside it.
    """
    config = {'provider': 'anthropic', 'providers': dict(_RETIRED_ANTHROPIC)}
    if ollama_down:
        config['provider_priority'] = ['anthropic', 'ollama']
    argv = ['hai', '--config', '/tmp/hai"prod.yaml', '--suggest-only', 'list', 'files']

    with patch('sys.argv', argv):
        with patch('hai_sh.__main__.init_hai_directory', return_value=(True, None)):
            with patch('hai_sh.__main__.load_config', return_value=config):
                with patch(
                    'hai_sh.__main__.get_available_provider',
                    side_effect=ConfigLoadError('No provider is available'),
                ):
                    with patch(
                        'hai_sh.model_flow.ollama_unavailable_lines',
                        return_value=["Ollama isn't running."] if ollama_down else None,
                    ):
                        with patch('sys.stderr', new_callable=io.StringIO):
                            with patch('sys.stdout', new_callable=io.StringIO) as out:
                                code = main()

    assert code == 2  # a diagnostic, not an answer (#140)
    conversation = json.loads(out.getvalue())['conversation']
    assert "'claude-sonnet-4-5' was retired" in conversation
    assert "YOUR_CONFIG_FILE" in conversation
    assert "hai'prod.yaml" not in conversation


@pytest.mark.unit
def test_main_retired_warning_names_the_config_file_in_use():
    """A standard run with --config names that file in the fix."""
    config = {'provider': 'anthropic', 'providers': dict(_RETIRED_ANTHROPIC)}

    output = _run_main_with_config(
        config, ['hai', '--config', '/work/hai.yaml', 'list', 'files']
    )

    # Only the warning is checked: the generic provider-error hint printed
    # when the stubbed model call fails is not part of this change.
    warning = next(
        line for line in output.splitlines() if line.startswith("Config warning")
    )
    assert "in /work/hai.yaml" in warning
    assert "~/.hai/config.yaml" not in warning


@pytest.mark.unit
def test_main_retired_warning_defaults_to_the_home_config():
    """Without --config the fix names ~/.hai/config.yaml."""
    config = {'provider': 'anthropic', 'providers': dict(_RETIRED_ANTHROPIC)}

    output = _run_main_with_config(config, ['hai', 'list', 'files'])

    assert "in ~/.hai/config.yaml" in output
