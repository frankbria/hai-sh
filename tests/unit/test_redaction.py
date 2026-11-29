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


@pytest.mark.unit
def test_back_to_back_credentials_are_both_hidden():
    first, second = "A" * 20, "b" * 20
    out = redact_sensitive_output("FIRST_KEY=" + first + "_NEXT_KEY=" + second)
    assert first not in out and second not in out
    assert out.count("***CREDENTIAL_REDACTED***") == 2


@pytest.mark.unit
def test_very_long_variable_name_keeps_its_text_and_hides_the_value():
    name = "X" * 200 + "_SIGNING_KEY"
    out = redact_sensitive_output(name + "=" + _VALUE)
    assert out == name + "=***CREDENTIAL_REDACTED***"


@pytest.mark.unit
def test_long_uppercase_run_before_a_credential_is_fast():
    text = "A" * 32_000 + " MY_TOKEN=" + _VALUE
    start = time.perf_counter()
    out = redact_sensitive_output(text)
    assert time.perf_counter() - start < 0.5
    assert _VALUE not in out


@pytest.mark.unit
def test_url_credentials_of_any_scheme_are_hidden():
    out = redact_sensitive_output("REDIS_URL=redis://default:" + _VALUE + "@cache:6379/0")
    assert _VALUE not in out


@pytest.mark.unit
def test_long_letter_run_is_fast_for_the_url_pattern():
    text = "a" * 40_000 + "://x"
    start = time.perf_counter()
    redact_sensitive_output(text)
    assert time.perf_counter() - start < 0.5


@pytest.mark.unit
@pytest.mark.parametrize("scheme", ["Basic", "Digest", "Token"])
def test_authorization_header_values_are_hidden(scheme):
    out = redact_sensitive_output(f"curl -H 'Authorization: {scheme} YTpwdw==' https://x")
    assert "YTpwdw" not in out


@pytest.mark.unit
def test_digest_header_is_hidden_to_the_end():
    out = redact_sensitive_output('Authorization: Digest username="a", nonce="n123", response="abc123"\nnext line')
    assert "abc123" not in out and "n123" not in out
    assert out.endswith("next line")


@pytest.mark.unit
def test_proxy_user_credentials_are_sensitive():
    from hai_sh.context import _is_sensitive_command

    assert _is_sensitive_command("curl --proxy-user alice:" + "open" + "sesame42 https://x")
    assert _is_sensitive_command("curl --proxy-user=alice:" + "open" + "sesame42 https://x")
    assert _is_sensitive_command("curl -U alice:" + "open" + "sesame42 https://x")
