"""
Anthropic provider implementation.

This module provides integration with Anthropic's API using the official SDK.
"""

from typing import Any, Optional

from hai_sh.providers.base import BaseLLMProvider

try:
    from anthropic import (
        Anthropic,
        APIError,
        AuthenticationError,
        BadRequestError,
        NotFoundError,
        RateLimitError,
        UnprocessableEntityError,
    )
    ANTHROPIC_AVAILABLE = True
except ImportError:
    ANTHROPIC_AVAILABLE = False


from hai_sh.providers.anthropic_models import (  # noqa: E402
    DEFAULT_ANTHROPIC_MODEL,
    THINKING_OFF_MODELS,
    retirement_date,
    uses_custom_endpoint,
)


class AnthropicProvider(BaseLLMProvider):
    """
    Anthropic API provider implementation.

    Supports Claude models (Opus, Sonnet, Haiku) via the official API.

    Example:
        >>> config = {
        ...     "api_key": "sk-ant-...",
        ...     "model": "claude-sonnet-5-5",
        ...     "timeout": 30
        ... }
        >>> provider = AnthropicProvider(config)
        >>> response = provider.generate("List files")
        >>> print(response)
    """

    def __init__(self, config: dict[str, Any]):
        """
        Initialize Anthropic provider.

        Args:
            config: Configuration dictionary with:
                - api_key: Anthropic API key (required)
                - model: Model name (default: "claude-sonnet-5-5")
                - timeout: Request timeout in seconds (default: 30)
                - max_tokens: Maximum tokens in response (default: 1000)
                - temperature: Accepted for older configs and ignored.
                  Current Claude models reject sampling parameters, so
                  hai no longer sends one.

        Raises:
            ValueError: If configuration is invalid
            RuntimeError: If anthropic package is not installed
        """
        if not ANTHROPIC_AVAILABLE:
            raise RuntimeError(
                "Anthropic provider requires the 'anthropic' package. "
                "Install it with: pip install anthropic"
            )

        super().__init__(config)

        # Initialize Anthropic client
        self.client = Anthropic(
            api_key=self.config["api_key"],
            timeout=self.config.get("timeout", 30)
        )

        # Store model configuration
        self.model = self.config.get("model", DEFAULT_ANTHROPIC_MODEL)
        self.max_tokens = self.config.get("max_tokens", 1000)
        # Kept for callers that read it; never sent (see generate).
        self.temperature = self.config.get("temperature", 0.7)

    def generate(
        self,
        prompt: str,
        context: Optional[dict[str, Any]] = None,
        system_prompt: Optional[str] = None
    ) -> str:
        """
        Generate a response using Anthropic's API.

        Args:
            prompt: The input prompt/query
            context: Optional context dictionary (e.g., cwd, git state)
            system_prompt: Optional system prompt with JSON format instructions

        Returns:
            str: Generated response from Anthropic

        Raises:
            RuntimeError: If API request fails
        """
        try:
            # Build system message
            # Priority: system_prompt > context > default
            if system_prompt and system_prompt.strip():
                # hai's system prompt already holds the context
                # (prompt.build_system_prompt), so it's used as is.
                system_message = system_prompt
            elif context:
                # Fall back to context-based system message
                system_message = self._format_context(context)
            else:
                # Fall back to default
                system_message = "You are a helpful terminal assistant."

            request: dict[str, Any] = {
                "model": self.model,
                "max_tokens": self.max_tokens,
                "system": system_message,
                "messages": [{"role": "user", "content": prompt}],
            }
            # No temperature: current Claude models reject sampling
            # parameters with a 400.
            if self.model in THINKING_OFF_MODELS:
                # Sent as a raw body field: older SDKs don't know this value.
                request["extra_body"] = {"thinking": {"type": "between_tools"}}

            try:
                response = self.client.messages.create(**request)
            except (BadRequestError, UnprocessableEntityError):
                # A gateway (ANTHROPIC_BASE_URL) may not know this thinking
                # value, and may say so with a 400 or a 422 that names no
                # field. Ask once more without it, so hai still works there;
                # a request wrong for another reason fails again and that
                # error is reported. Anthropic's own API takes the value, so
                # a 400 there is reported at once.
                if "extra_body" not in request or not uses_custom_endpoint():
                    raise
                del request["extra_body"]
                response = self.client.messages.create(**request)
            return self._reply_text(response)

        except AuthenticationError as e:
            raise RuntimeError(f"Anthropic authentication failed: {e}")
        except NotFoundError as e:
            raise RuntimeError(self._model_not_found_message(e))
        except RateLimitError as e:
            raise RuntimeError(f"Anthropic rate limit exceeded: {e}")
        except APIError as e:
            raise RuntimeError(f"Anthropic API error: {e}")
        except RuntimeError:
            raise
        except Exception as e:
            raise RuntimeError(f"Unexpected error calling Anthropic: {e}")

    @staticmethod
    def _reply_text(response: Any) -> str:
        """
        Join the text blocks of a reply.

        A reply can open with a ``thinking`` block, which has no text, so
        blocks are picked by type rather than by position. A text block that
        is empty gives back an empty string, so the caller's parse fails and
        ``generate_with_retry`` asks again, as it did before.

        Raises:
            RuntimeError: If the reply holds no text block at all (a refusal,
                or a reply cut off while thinking), naming its stop reason.
        """
        texts = [
            block.text
            for block in response.content
            if getattr(block, "type", None) == "text"
        ]
        if not texts:
            stop_reason = getattr(response, "stop_reason", None)
            raise RuntimeError(
                f"Anthropic returned no text (stop_reason: {stop_reason})"
            )
        return "".join(texts).strip()

    def _model_not_found_message(self, error: Exception) -> str:
        """Explain a 404, naming the model and how to change it."""
        if uses_custom_endpoint():
            # A gateway answers for its own models: it may still serve one
            # Anthropic retired, and may not serve hai's default either.
            return (
                f"Anthropic model '{self.model}' was not served by the "
                f"endpoint at ANTHROPIC_BASE_URL. Check that the URL and its "
                f"path are right and that the endpoint serves this model, or "
                f"set providers.anthropic.model to another model it serves in "
                f"~/.hai/config.yaml (or the file --config names). ({error})"
            )
        if self.model == DEFAULT_ANTHROPIC_MODEL:
            # Suggesting the model that just failed would send the user in a
            # circle: the key, or the endpoint, does not reach it.
            return (
                f"Anthropic model '{self.model}' was not found. Check that "
                f"your API key has access to it, and that ANTHROPIC_BASE_URL, "
                f"if set, points to an endpoint that serves it; or set "
                f"providers.anthropic.model to another model in "
                f"~/.hai/config.yaml (or the file --config names). ({error})"
            )
        retired_on = retirement_date(self.model)
        if retired_on:
            reason = f"was retired by Anthropic on {retired_on}"
        else:
            reason = "was not found (it may be retired or misspelled)"
        return (
            f"Anthropic model '{self.model}' {reason}. "
            f"Set providers.anthropic.model to '{DEFAULT_ANTHROPIC_MODEL}' "
            f"in ~/.hai/config.yaml (or the file --config names). ({error})"
        )

    def validate_config(self, config: dict[str, Any]) -> bool:
        """
        Validate Anthropic provider configuration.

        Args:
            config: Configuration dictionary to validate

        Returns:
            bool: True if configuration is valid
        """
        # API key is required
        if "api_key" not in config:
            return False

        api_key = config["api_key"]

        # API key must be a non-empty string
        if not isinstance(api_key, str) or not api_key.strip():
            return False

        # API key should start with 'sk-ant-'
        if not api_key.startswith("sk-ant-"):
            return False

        # Validate optional fields
        if "timeout" in config:
            timeout = config["timeout"]
            if not isinstance(timeout, (int, float)) or timeout <= 0:
                return False

        if "max_tokens" in config:
            max_tokens = config["max_tokens"]
            if not isinstance(max_tokens, int) or max_tokens <= 0:
                return False

        if "temperature" in config:
            temperature = config["temperature"]
            if not isinstance(temperature, (int, float)):
                return False
            if temperature < 0 or temperature > 1:
                return False

        return True

    def is_available(self) -> bool:
        """
        Check if Anthropic provider is available.

        Returns:
            bool: True if anthropic package is installed and API key is configured
        """
        if not ANTHROPIC_AVAILABLE:
            return False

        # Check if API key is configured
        return "api_key" in self.config and bool(self.config["api_key"])

    def _format_context(self, context: dict[str, Any], include_base: bool = True) -> str:
        """
        Format context dictionary into a system message.

        Args:
            context: Context dictionary with cwd, git, env info
            include_base: Whether to include base "helpful assistant" message

        Returns:
            str: Formatted system message
        """
        parts = []

        if include_base:
            parts.append("You are a helpful terminal assistant.")

        if "cwd" in context:
            parts.append(f"Current directory: {context['cwd']}")

        if "git" in context and context["git"].get("is_repo"):
            git_info = context["git"]
            parts.append(f"Git branch: {git_info.get('branch', 'unknown')}")
            if git_info.get("has_changes"):
                parts.append("Git status: uncommitted changes")

        if "env" in context:
            env_info = context["env"]
            if "user" in env_info:
                parts.append(f"User: {env_info['user']}")
            if "shell" in env_info:
                parts.append(f"Shell: {env_info['shell']}")

        return "\n".join(parts)
