"""
Anthropic model names hai knows about.

Kept apart from ``hai_sh.providers.anthropic`` so the config code can name
them without importing the Anthropic SDK, which starting hai must not load
(tests/unit/test_performance.py).
"""

import os
from typing import Optional
from urllib.parse import urlparse

DEFAULT_ANTHROPIC_MODEL = "claude-sonnet-5-5"
"""The model hai uses when the config names none."""

RETIRED_ANTHROPIC_MODELS = {
    "claude-sonnet-4-5": "2026-11-30",
    "claude-sonnet-4-5-20250929": "2026-11-30",
}
"""Models Anthropic has retired, with the retirement date. A request to one
returns 404, so hai names it and says how to move on."""

ANTHROPIC_API_HOST = "api.anthropic.com"
"""Anthropic's own API host, where a retired model is known to fail."""

THINKING_OFF_MODELS = ("claude-sonnet-5-5",)
"""Models that take ``thinking: {"type": "between_tools"}``, their lowest
thinking setting. hai turns thinking off on them for speed, as it does for
Ollama (``think: false``); any other model rejects that value, so it is sent
only to these."""


def retirement_date(model: object) -> Optional[str]:
    """The date Anthropic retired ``model``, or None if it is not retired.

    A config value that is not a string (a YAML list or mapping) is not a
    retired model; it must not raise here, because the config check runs
    for every user, Ollama users included.
    """
    if not isinstance(model, str):
        return None
    return RETIRED_ANTHROPIC_MODELS.get(model)


def uses_custom_endpoint() -> bool:
    """Whether requests go somewhere other than Anthropic's own API.

    The Anthropic SDK sends them to ``ANTHROPIC_BASE_URL`` when it is set
    (a gateway or proxy). Such an endpoint may still serve a model that
    Anthropic retired, so hai does not judge the model there: the endpoint's
    own 404 does, and names it. Anthropic's own address, set explicitly,
    is not a custom endpoint, but the same host on another port is. An
    address that cannot be parsed is not
    Anthropic's either, so it counts as custom: this check never raises,
    and the provider reports the bad address when it is used.
    """
    base_url = os.environ.get("ANTHROPIC_BASE_URL", "").strip()
    if not base_url:
        return False
    try:
        parsed = urlparse(base_url)
        host = parsed.hostname
        port = parsed.port
    except ValueError:
        return True
    if (host or "").lower() != ANTHROPIC_API_HOST:
        return True
    # Anthropic serves its API over HTTPS on the default port only; plain
    # HTTP, or any other port, is something else answering under that name.
    if (parsed.scheme or "").lower() != "https":
        return True
    return port not in (None, 443)


def retired_on_this_endpoint(model: object) -> Optional[str]:
    """The retirement date of ``model`` if requests to it will fail.

    None when it is not retired, or when a custom endpoint is in use
    (``uses_custom_endpoint``), whose own answer decides.
    """
    if uses_custom_endpoint():
        return None
    return retirement_date(model)


def retired_model_warning(model: object, config_path: object = None) -> Optional[str]:
    """
    A config warning for a retired model, or None if it is not retired.

    ``config_path`` is the config file the fix should name (the one --config
    loaded); None names the default, ``~/.hai/config.yaml``. None too when
    ``ANTHROPIC_BASE_URL`` points elsewhere (``uses_custom_endpoint``).
    """
    retired_on = retired_on_this_endpoint(model)
    if not retired_on:
        return None
    return (
        f"Anthropic model '{model}' was retired by Anthropic on {retired_on}; "
        f"requests to it fail. Set providers.anthropic.model to "
        f"'{DEFAULT_ANTHROPIC_MODEL}' in {config_path or '~/.hai/config.yaml'}."
    )
