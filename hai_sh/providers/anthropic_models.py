"""
Anthropic model names hai knows about.

Kept apart from ``hai_sh.providers.anthropic`` so the config code can name
them without importing the Anthropic SDK, which starting hai must not load
(tests/unit/test_performance.py).
"""

from typing import Optional

DEFAULT_ANTHROPIC_MODEL = "claude-sonnet-5-5"
"""The model hai uses when the config names none."""

RETIRED_ANTHROPIC_MODELS = {
    "claude-sonnet-4-5": "2026-11-30",
    "claude-sonnet-4-5-20250929": "2026-11-30",
}
"""Models Anthropic has retired, with the retirement date. A request to one
returns 404, so hai names it and says how to move on."""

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


def retired_model_warning(model: object, config_path: object = None) -> Optional[str]:
    """
    A config warning for a retired model, or None if it is not retired.

    ``config_path`` is the config file the fix should name (the one --config
    loaded); None names the default, ``~/.hai/config.yaml``.
    """
    retired_on = retirement_date(model)
    if not retired_on:
        return None
    return (
        f"Anthropic model '{model}' was retired by Anthropic on {retired_on}; "
        f"requests to it fail. Set providers.anthropic.model to "
        f"'{DEFAULT_ANTHROPIC_MODEL}' in {config_path or '~/.hai/config.yaml'}."
    )
