"""Tests for output redaction (hai_sh/redaction.py)."""

import time

import pytest

from hai_sh.redaction import redact_sensitive_output

# Fake values, built so secret scanners don't flag literals.
_VALUE = "abcdefghijklmnopqrstuvwxyz012345"


@pytest.mark.unit
@pytest.mark.parametrize(
    "text, hidden",
    [
        ("MY_API_KEY=" + _VALUE, _VALUE),
        ("export GITHUB_TOKEN: " + _VALUE, _VALUE),
        ("XX_SECRET_KEY=" + _VALUE + " and more", _VALUE),
        ("see AWS_SECRET_ACCESS_KEY=" + _VALUE, _VALUE),
    ],
)
def test_named_credentials_are_hidden(text, hidden):
    out = redact_sensitive_output(text)
    assert hidden not in out
    assert "REDACTED" in out


@pytest.mark.unit
def test_prefix_before_the_variable_name_is_kept():
    out = redact_sensitive_output("value:MY_API_KEY=" + _VALUE)
    assert out.startswith("value:MY_API_KEY=")
    assert _VALUE not in out


@pytest.mark.unit
@pytest.mark.parametrize("text", ["ls -la", "", "UPPERCASE WORDS ONLY", "A" * 50])
def test_plain_text_is_unchanged(text):
    assert redact_sensitive_output(text) == text


@pytest.mark.unit
def test_long_uppercase_run_is_redacted_in_linear_time():
    """A 32 KB uppercase blob used to take ~11 s (quadratic backtracking)."""
    blob = "A" * 32_000
    start = time.perf_counter()
    assert redact_sensitive_output(blob) == blob
    assert time.perf_counter() - start < 0.5
