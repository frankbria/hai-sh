"""
Pydantic schema models for hai-sh configuration validation.

This module defines the structure and validation rules for configuration files,
as well as LLM response models for structured output parsing.
"""

from typing import Any, List, Literal, Optional, Union

from pydantic import BaseModel, Field, computed_field, field_validator

from hai_sh.providers.anthropic_models import (
    DEFAULT_ANTHROPIC_MODEL,
    retired_model_warning,
)
from hai_sh.providers.ollama import DEFAULT_OLLAMA_MODEL


class LLMResponse(BaseModel):
    """
    Structured response from LLM providers.

    This model captures the conversation/explanation, optional command,
    confidence score, and optional internal dialogue for meta reasoning.
    """

    conversation: str = Field(
        description="LLM explanation or answer to the user's query",
    )
    command: Optional[str] = Field(
        None,
        description="Bash command to execute (None for question-only responses)",
    )
    confidence: int = Field(
        description="Confidence score for the response (0-100)",
        ge=0,
        le=100,
    )
    internal_dialogue: Optional[str] = Field(
        None,
        description="Internal reasoning/meta dialogue (1-2 lines of meta reasoning)",
    )

    @computed_field
    @property
    def confidence_level(self) -> Literal["low", "medium", "high"]:
        """
        Classify confidence into low/medium/high categories.

        Returns:
            'high' for confidence >= 80
            'medium' for confidence 50-79
            'low' for confidence < 50
        """
        if self.confidence >= 80:
            return "high"
        elif self.confidence >= 50:
            return "medium"
        else:
            return "low"


class TUIConfig(BaseModel):
    """TUI (Text User Interface) configuration."""

    enabled: bool = Field(
        default=True,
        description="Enable TUI features when running in interactive mode",
    )
    meta_collapsed_by_default: bool = Field(
        default=True,
        description="Start with meta information panel collapsed",
    )
    show_internal_dialogue: bool = Field(
        default=False,
        description="Display internal dialogue from LLM responses",
    )
    show_confidence_bar: bool = Field(
        default=True,
        description="Display visual confidence bar",
    )
    theme: Literal["dark", "light", "auto"] = Field(
        default="auto",
        description="Color theme for TUI: dark, light, or auto (detect from terminal)",
    )


class OpenAIProviderConfig(BaseModel):
    """OpenAI provider configuration."""

    api_key: Optional[str] = Field(
        None,
        description="OpenAI API key (or use OPENAI_API_KEY env var)",
    )
    model: str = Field(
        default="gpt-4o-mini",
        description="OpenAI model to use",
    )
    base_url: Optional[str] = Field(
        None,
        description="Custom API endpoint (optional)",
    )

    @field_validator("model")
    @classmethod
    def validate_model(cls, v: str) -> str:
        """Validate OpenAI model name."""
        valid_models = [
            "gpt-4o",
            "gpt-4o-mini",
            "gpt-4-turbo",
            "gpt-4",
            "gpt-3.5-turbo",
        ]
        if v not in valid_models:
            # Just warn, don't fail - new models may be added
            pass
        return v


class AnthropicProviderConfig(BaseModel):
    """Anthropic provider configuration."""

    api_key: Optional[str] = Field(
        None,
        description="Anthropic API key (or use ANTHROPIC_API_KEY env var)",
    )
    model: str = Field(
        default=DEFAULT_ANTHROPIC_MODEL,
        description="Anthropic model to use",
    )

    @field_validator("model")
    @classmethod
    def validate_model(cls, v: str) -> str:
        """Validate Anthropic model name."""
        valid_prefixes = ["claude-", "claude-3-", "claude-sonnet", "claude-opus"]
        if not any(v.startswith(prefix) for prefix in valid_prefixes):
            # Just warn, don't fail
            pass
        return v


class OllamaProviderConfig(BaseModel):
    """Ollama provider configuration."""

    base_url: str = Field(
        default="http://localhost:11434",
        description="Ollama API endpoint",
    )
    model: str = Field(
        default=DEFAULT_OLLAMA_MODEL,
        description="Ollama model to use",
    )
    format: Optional[Union[str, dict[str, Any]]] = Field(
        default="schema",
        description=(
            'Structured-output constraint: "schema" (hai\'s response JSON '
            'schema), "json" (any JSON), a JSON-schema dict, or null for none'
        ),
    )
    temperature: float = Field(
        default=0,
        description="Sampling temperature",
        ge=0,
        le=2,
    )
    think: Optional[bool] = Field(
        default=False,
        description="Ollama think flag for reasoning models; null leaves it unset",
    )
    options: Optional[dict[str, Any]] = Field(
        default_factory=lambda: {"num_predict": 1024},
        description="Extra Ollama options (seed, num_ctx, num_predict, ...)",
    )

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, v: str) -> str:
        """Validate base URL format."""
        if not v.startswith(("http://", "https://")):
            raise ValueError("base_url must start with http:// or https://")
        return v


class LocalProviderConfig(BaseModel):
    """Local model provider configuration."""

    model_path: str = Field(
        description="Path to local model file",
    )
    context_size: int = Field(
        default=4096,
        description="Context window size",
        ge=512,  # Minimum 512 tokens
        le=128000,  # Maximum 128k tokens
    )


class ProvidersConfig(BaseModel):
    """Configuration for all LLM providers."""

    openai: Optional[OpenAIProviderConfig] = Field(
        default_factory=OpenAIProviderConfig,
        description="OpenAI configuration",
    )
    anthropic: Optional[AnthropicProviderConfig] = Field(
        default_factory=AnthropicProviderConfig,
        description="Anthropic configuration",
    )
    ollama: Optional[OllamaProviderConfig] = Field(
        default_factory=OllamaProviderConfig,
        description="Ollama configuration",
    )
    local: Optional[LocalProviderConfig] = Field(
        None,
        description="Local model configuration",
    )


class ContextConfig(BaseModel):
    """Context collection configuration."""

    include_history: bool = Field(
        default=True,
        description="Include command history in context",
    )
    include_history_for_cloud: bool = Field(
        default=False,
        description=(
            "Also send shell history to cloud providers (OpenAI, Anthropic). "
            "Local Ollama gets it whenever include_history is on."
        ),
    )
    history_length: int = Field(
        default=10,
        description="Number of recent commands to include",
        ge=0,
        le=100,
    )
    history_summary_window: int = Field(
        default=100,
        description="Older commands summarised by program in an 'Earlier' line (0 = off)",
        ge=0,
        le=1000,
    )
    summary_top: int = Field(
        default=5,
        description="How many programs or file kinds a summary line names",
        ge=1,
        le=20,
    )
    include_env_vars: bool = Field(
        default=True,
        description="Include environment variables",
    )
    parallel_collection: bool = Field(
        default=True,
        description="Collect git, files, history and env side by side (false: one after another)",
    )
    collection_timeout_ms: int = Field(
        default=500,
        description="Leave out a source that isn't collected within this many ms (parallel mode)",
        ge=50,
        le=10000,
    )
    cache_ttl_seconds: int = Field(
        default=30,
        description="Reuse git context for this long while git's state is unchanged (0 = off)",
        ge=0,
        le=3600,
    )
    include_aliases: bool = Field(
        default=True,
        description="Include your shell aliases (passed by the shell integration) in context",
    )
    env_include: Optional[list[str]] = Field(
        default=None,
        description="Glob patterns of session variables to show (default: VIRTUAL_ENV, EDITOR, LANG, ...)",
    )
    env_exclude: list[str] = Field(
        default_factory=list,
        description="Glob patterns of variables never to show (sensitive ones never are)",
    )
    include_git_state: bool = Field(
        default=True,
        description="Include git repository state",
    )
    include_file_listing: bool = Field(
        default=True,
        description="Include file listing of current directory in context",
    )
    file_listing_max_files: int = Field(
        default=20,
        description="Maximum number of files to include in listing",
        ge=0,
        le=1000,
    )
    file_listing_max_depth: int = Field(
        default=1,
        description="Maximum directory depth for file listing",
        ge=0,
        le=10,
    )
    file_listing_show_hidden: bool = Field(
        default=False,
        description="Include hidden files (starting with .) in listing",
    )
    include_preferences: bool = Field(
        default=True,
        description="Include your frequently used commands (learned preferences) in context",
    )
    # Enhanced context settings
    include_session_memory: bool = Field(
        default=True,
        description="Include recent session interactions in context",
    )
    include_directory_memory: bool = Field(
        default=True,
        description="Include project-specific patterns in context",
    )
    max_context_tokens: int = Field(
        default=4000,
        description="Maximum tokens to use for context (affects LLM prompt size)",
        ge=500,
        le=16000,
    )
    context_relevance_threshold: float = Field(
        default=0.3,
        description="Threshold for including context based on relevance (0.0-1.0)",
        ge=0.0,
        le=1.0,
    )


class MemoryConfig(BaseModel):
    """Memory system configuration."""

    enabled: bool = Field(
        default=True,
        description="Master switch for memory system",
    )
    session_enabled: bool = Field(
        default=True,
        description="Enable session memory (recent interactions in this terminal)",
    )
    session_max_interactions: int = Field(
        default=10,
        description="Maximum interactions to keep in a terminal session's memory",
        ge=1,
        le=100,
    )
    session_retention_hours: int = Field(
        default=24,
        description="Remove any terminal's session file older than this (hours)",
        ge=1,
        le=720,
    )
    session_timeout_minutes: int = Field(
        default=60,
        description="Forget a terminal session's memory after this many idle minutes",
        ge=1,
        le=10080,
    )
    directory_enabled: bool = Field(
        default=True,
        description="Enable directory memory (project-specific patterns)",
    )
    directory_max_patterns: int = Field(
        default=100,
        description="Maximum command patterns to store per directory",
        ge=10,
        le=500,
    )
    directory_max_size_kb: int = Field(
        default=100,
        description="Largest project memory file (.hai/context.json) in KB",
        ge=1,
        le=10240,
    )
    persistent_enabled: bool = Field(
        default=True,
        description="Enable persistent preferences (user-wide patterns)",
    )
    preferences_learning_rate: float = Field(
        default=0.1,
        description="How fast new command habits replace old ones (0-1]",
        gt=0.0,
        le=1.0,
    )
    persistent_max_patterns: int = Field(
        default=500,
        description="Maximum command patterns to store in preferences",
        ge=50,
        le=2000,
    )
    cleanup_interval_hours: int = Field(
        default=24,
        description="How often to check memory size and remove old files (hours)",
        ge=1,
        le=168,
    )
    max_total_size_mb: int = Field(
        default=10,
        description="Largest total size of hai's memory files in ~/.hai (MB)",
        ge=1,
        le=100,
    )


class OutputConfig(BaseModel):
    """Output formatting configuration."""

    show_conversation: bool = Field(
        default=True,
        description="Show LLM conversation/reasoning",
    )
    show_reasoning: bool = Field(
        default=True,
        description="Show LLM reasoning process",
    )
    use_colors: bool = Field(
        default=True,
        description="Use ANSI colors in output",
    )
    tui: TUIConfig = Field(
        default_factory=TUIConfig,
        description="TUI-specific configuration",
    )


class ExecutionConfig(BaseModel):
    """Command execution configuration."""

    auto_execute: bool = Field(
        default=True,
        description="Automatically execute commands above confidence threshold",
    )
    auto_execute_threshold: int = Field(
        default=85,
        description="Minimum confidence (0-100) for auto-execution",
        ge=0,
        le=100,
    )
    show_explanation: Literal["collapsed", "expanded", "hidden"] = Field(
        default="collapsed",
        description="How to display LLM explanation: collapsed (default), expanded, or hidden",
    )
    require_confirmation: bool = Field(
        default=False,
        description="Always require confirmation regardless of confidence (overrides auto_execute)",
    )

    @field_validator("auto_execute_threshold")
    @classmethod
    def validate_threshold(cls, v: int) -> int:
        """Validate threshold is reasonable."""
        if v < 50:
            # Warn about very low threshold but allow it
            pass
        return v


class ModelsConfig(BaseModel):
    """Which local models hai may recommend."""

    licence_policy: Literal["any", "commercial"] = Field(
        default="any",
        description=(
            '"any" recommends every model in hai\'s catalog; "commercial" only '
            "models whose licence allows commercial use. A stricter policy "
            "built into hai wins over this setting."
        ),
    )


class HaiConfig(BaseModel):
    """Main hai-sh configuration schema."""

    provider: Literal["openai", "anthropic", "ollama", "local"] = Field(
        default="ollama",
        description="Default LLM provider to use",
    )
    provider_priority: Optional[List[Literal["openai", "anthropic", "ollama", "local"]]] = Field(
        default=None,
        description="Ordered list of providers to try for fallback support. "
        "If set, overrides the 'provider' field. Providers are tried "
        "in order until one is available.",
    )
    providers: ProvidersConfig = Field(
        default_factory=ProvidersConfig,
        description="Provider-specific configurations",
    )
    context: ContextConfig = Field(
        default_factory=ContextConfig,
        description="Context collection settings",
    )
    output: OutputConfig = Field(
        default_factory=OutputConfig,
        description="Output formatting settings",
    )
    execution: ExecutionConfig = Field(
        default_factory=ExecutionConfig,
        description="Command execution settings",
    )
    memory: MemoryConfig = Field(
        default_factory=MemoryConfig,
        description="Memory system settings",
    )
    models: ModelsConfig = Field(
        default_factory=ModelsConfig,
        description="Local model recommendations (licence policy)",
    )

    @field_validator("provider")
    @classmethod
    def validate_provider_exists(cls, v: str, info) -> str:
        """Validate that selected provider has configuration."""
        # Note: This validator runs before providers field is set,
        # so we can't check it here. Will be validated in post-validation.
        return v

    @field_validator("provider_priority")
    @classmethod
    def validate_provider_priority(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        """Validate provider_priority list."""
        if v is None:
            return v
        if len(v) == 0:
            raise ValueError("provider_priority list cannot be empty")
        # Check for duplicates
        if len(v) != len(set(v)):
            raise ValueError("provider_priority list cannot contain duplicates")
        return v

    def model_post_init(self, __context) -> None:
        """Post-initialization validation."""
        # If provider_priority is set, validate those providers have configs
        if self.provider_priority:
            for provider_name in self.provider_priority:
                provider_config = getattr(self.providers, provider_name, None)
                if provider_config is None:
                    raise ValueError(
                        f"Provider '{provider_name}' in provider_priority has no configuration"
                    )
        else:
            # Fall back to single provider validation
            provider_config = getattr(self.providers, self.provider, None)
            if provider_config is None:
                raise ValueError(f"Provider '{self.provider}' is selected but has no configuration")

    def get_provider_list(self) -> List[str]:
        """
        Get the ordered list of providers to try.

        Returns provider_priority if set, otherwise a single-item list
        containing the default provider.

        Returns:
            List[str]: Ordered list of provider names to try
        """
        if self.provider_priority:
            return list(self.provider_priority)
        return [self.provider]

    class Config:
        """Pydantic configuration."""

        extra = "forbid"  # Don't allow extra fields
        validate_assignment = True  # Validate on attribute assignment


def validate_config_dict(
    config_dict: dict, config_path: object = None
) -> tuple[HaiConfig, list[str]]:
    """
    Validate configuration dictionary and return validated config with warnings.

    Args:
        config_dict: Raw configuration dictionary
        config_path: The file it was read from, named in warnings that tell
            the user to edit it (default: ~/.hai/config.yaml)

    Returns:
        tuple: (validated_config, warnings)
            - validated_config: Validated HaiConfig instance
            - warnings: List of warning messages

    Raises:
        ValueError: If config validation fails

    Example:
        >>> config_dict = {"provider": "ollama"}
        >>> config, warnings = validate_config_dict(config_dict)
        >>> print(config.provider)
        'ollama'
    """
    warnings = []

    try:
        # Validate with Pydantic
        validated_config = HaiConfig(**config_dict)

        # Warn if both provider and provider_priority are set
        if validated_config.provider_priority and "provider" in config_dict:
            warnings.append(
                "Both 'provider' and 'provider_priority' are configured. "
                "'provider_priority' takes precedence."
            )

        # Get the list of providers to check for API keys
        providers_to_check = validated_config.get_provider_list()

        for provider_name in providers_to_check:
            if provider_name == "openai":
                if not validated_config.providers.openai.api_key:
                    warnings.append(
                        "OpenAI provider in chain but 'api_key' not set. "
                        "Set OPENAI_API_KEY environment variable or add to config."
                    )

            if provider_name == "anthropic":
                if not validated_config.providers.anthropic.api_key:
                    warnings.append(
                        "Anthropic provider in chain but 'api_key' not set. "
                        "Set ANTHROPIC_API_KEY environment variable or add to config."
                    )
                retired = retired_model_warning(
                    validated_config.providers.anthropic.model, config_path
                )
                if retired:
                    warnings.append(retired)

            if provider_name == "local":
                if not validated_config.providers.local:
                    warnings.append(
                        "Local provider in chain but no local provider configuration found."
                    )

        return validated_config, warnings

    except Exception as e:
        raise ValueError(f"Configuration validation failed: {e}")
