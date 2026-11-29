"""
hai-sh: AI-powered terminal assistant

A context-aware wrapper around bash that enables natural language
command generation and execution via LLM assistance.
"""

import warnings as _warnings

# macOS's system Python 3.9 is built with LibreSSL, and urllib3 2.x prints a
# NotOpenSSLWarning on import. hai still works there, the user can't act on
# the warning, and the Ctrl+X Ctrl+H binding without gum reads hai's stderr
# together with its JSON, so this one line broke every query. Hide it before
# anything imports requests.
_warnings.filterwarnings(
    "ignore", message="urllib3 v2 only supports OpenSSL", module="urllib3"
)

# Everything below loads on first use (PEP 562), so `hai --version` and
# a run on Ollama don't import rich, pydantic or the cloud SDKs up front (#56).
_LAZY_EXPORTS = {
    "AnthropicProvider": "hai_sh.providers",
    "OpenAIProvider": "hai_sh.providers",
    "ConfigError": "hai_sh.config",
    "ConfigLoadError": "hai_sh.config",
    "load_config": "hai_sh.config",
    "format_cwd_context": "hai_sh.context",
    "format_env_context": "hai_sh.context",
    "format_git_context": "hai_sh.context",
    "get_cwd_context": "hai_sh.context",
    "get_directory_info": "hai_sh.context",
    "get_env_context": "hai_sh.context",
    "get_git_context": "hai_sh.context",
    "get_safe_env_vars": "hai_sh.context",
    "is_sensitive_env_var": "hai_sh.context",
    "BaseLLMProvider": "hai_sh.providers",
    "OllamaProvider": "hai_sh.providers",
    "ProviderRegistry": "hai_sh.providers",
    "get_provider": "hai_sh.providers",
    "list_providers": "hai_sh.providers",
    "register_provider": "hai_sh.providers",
    "get_config_path": "hai_sh.init",
    "get_hai_dir": "hai_sh.init",
    "init_hai_directory": "hai_sh.init",
    "verify_hai_directory": "hai_sh.init",
    "build_system_prompt": "hai_sh.prompt",
    "extract_fallback_response": "hai_sh.prompt",
    "format_command_output": "hai_sh.prompt",
    "generate_with_retry": "hai_sh.prompt",
    "parse_response": "hai_sh.prompt",
    "validate_command": "hai_sh.prompt",
    "validate_response_fields": "hai_sh.prompt",
    "extract_query": "hai_sh.input_detector",
    "get_prefix_variants": "hai_sh.input_detector",
    "is_hai_input": "hai_sh.input_detector",
    "normalize_input": "hai_sh.input_detector",
    "parse_hai_input": "hai_sh.input_detector",
    "validate_query": "hai_sh.input_detector",
    "CommandExecutionError": "hai_sh.executor",
    "CommandInterruptedError": "hai_sh.executor",
    "CommandTimeoutError": "hai_sh.executor",
    "ExecutionResult": "hai_sh.executor",
    "check_command_exists": "hai_sh.executor",
    "execute_command": "hai_sh.executor",
    "execute_interactive": "hai_sh.executor",
    "execute_pipeline": "hai_sh.executor",
    "get_command_path": "hai_sh.executor",
    "get_shell_info": "hai_sh.executor",
    "validate_shell_syntax": "hai_sh.executor",
    "colorize_text": "hai_sh.output",
    "format_result_for_display": "hai_sh.output",
    "get_color_mode": "hai_sh.output",
    "get_visible_length": "hai_sh.output",
    "has_ansi_codes": "hai_sh.output",
    "is_tty": "hai_sh.output",
    "preserve_ansi_codes": "hai_sh.output",
    "should_use_color": "hai_sh.output",
    "stream_output": "hai_sh.output",
    "strip_ansi_codes": "hai_sh.output",
    "truncate_output": "hai_sh.output",
    "format_command_prompt": "hai_sh.formatter",
    "format_confidence": "hai_sh.formatter",
    "format_conversation_layer": "hai_sh.formatter",
    "format_conversation_only": "hai_sh.formatter",
    "format_dual_layer": "hai_sh.formatter",
    "format_execution_layer": "hai_sh.formatter",
    "format_execution_only": "hai_sh.formatter",
    "format_execution_result": "hai_sh.formatter",
    "format_execution_status": "hai_sh.formatter",
    "strip_formatting": "hai_sh.formatter",
    "RateLimiter": "hai_sh.rate_limit",
    "check_rate_limit": "hai_sh.rate_limit",
    "get_rate_limiter": "hai_sh.rate_limit",
    "get_remaining_calls": "hai_sh.rate_limit",
    "reset_rate_limit": "hai_sh.rate_limit",
    "redact_sensitive_output": "hai_sh.redaction",
    "should_redact_output": "hai_sh.redaction",
    "check_privacy_risks": "hai_sh.privacy",
    "get_privacy_recommendations": "hai_sh.privacy",
    "validate_privacy_config": "hai_sh.privacy",
    "warn_privacy_risks": "hai_sh.privacy",
    "gum": "hai_sh.gum",
}


def __getattr__(name):
    module = _LAZY_EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    import importlib

    if module == f"hai_sh.{name}":
        return importlib.import_module(module)
    return getattr(importlib.import_module(module), name)


__version__ = "0.1.4"
__all__ = [
    "__version__",
    "get_hai_dir",
    "get_config_path",
    "init_hai_directory",
    "verify_hai_directory",
    "load_config",
    "ConfigError",
    "ConfigLoadError",
    "get_cwd_context",
    "get_directory_info",
    "format_cwd_context",
    "get_git_context",
    "format_git_context",
    "get_env_context",
    "format_env_context",
    "is_sensitive_env_var",
    "get_safe_env_vars",
    "AnthropicProvider",
    "BaseLLMProvider",
    "OllamaProvider",
    "OpenAIProvider",
    "ProviderRegistry",
    "get_provider",
    "register_provider",
    "list_providers",
    "build_system_prompt",
    "parse_response",
    "validate_command",
    "format_command_output",
    "generate_with_retry",
    "extract_fallback_response",
    "validate_response_fields",
    "is_hai_input",
    "extract_query",
    "parse_hai_input",
    "normalize_input",
    "get_prefix_variants",
    "validate_query",
    "CommandExecutionError",
    "CommandInterruptedError",
    "CommandTimeoutError",
    "ExecutionResult",
    "execute_command",
    "execute_interactive",
    "execute_pipeline",
    "check_command_exists",
    "get_command_path",
    "validate_shell_syntax",
    "get_shell_info",
    "has_ansi_codes",
    "strip_ansi_codes",
    "preserve_ansi_codes",
    "truncate_output",
    "format_result_for_display",
    "stream_output",
    "colorize_text",
    "get_visible_length",
    "is_tty",
    "should_use_color",
    "get_color_mode",
    "format_conversation_layer",
    "format_execution_layer",
    "format_command_prompt",
    "format_execution_result",
    "format_execution_status",
    "format_confidence",
    "format_dual_layer",
    "format_conversation_only",
    "format_execution_only",
    "strip_formatting",
    # Security modules
    "RateLimiter",
    "check_rate_limit",
    "get_rate_limiter",
    "get_remaining_calls",
    "reset_rate_limit",
    "redact_sensitive_output",
    "should_redact_output",
    "check_privacy_risks",
    "get_privacy_recommendations",
    "validate_privacy_config",
    "warn_privacy_risks",
]

