"""
LLM provider abstraction layer for hai-sh.

This module provides an abstract interface for different LLM providers
(OpenAI, Anthropic, Ollama, local models) allowing easy switching between
backends.
"""

from hai_sh.providers.base import BaseLLMProvider
from hai_sh.providers.ollama import OllamaProvider
from hai_sh.providers.registry import (
    ProviderRegistry,
    get_provider,
    get_registry,
    list_providers,
    register_provider,
)

# The OpenAI and Anthropic modules import their SDKs (~0.3 s each), so they
# load only when used; Ollama, the default, loads now.
get_registry().register_lazy("anthropic", "hai_sh.providers.anthropic", "AnthropicProvider")
get_registry().register_lazy("openai", "hai_sh.providers.openai", "OpenAIProvider")
register_provider("ollama", OllamaProvider)

_LAZY_CLASSES = {
    "AnthropicProvider": "hai_sh.providers.anthropic",
    "OpenAIProvider": "hai_sh.providers.openai",
}


def __getattr__(name):
    """`from hai_sh.providers import OpenAIProvider` still works, on demand."""
    if name in _LAZY_CLASSES:
        import importlib

        return getattr(importlib.import_module(_LAZY_CLASSES[name]), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = [
    "BaseLLMProvider",
    "AnthropicProvider",
    "OllamaProvider",
    "OpenAIProvider",
    "ProviderRegistry",
    "get_provider",
    "register_provider",
    "list_providers",
]
