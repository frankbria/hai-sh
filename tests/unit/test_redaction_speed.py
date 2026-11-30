"""
#102: the mongodb:// and postgres:// patterns were quadratic in the number
of prefixes when no usable '@' follows. The fix must redact exactly what the
original patterns did.
"""

import random
import re
import time

import pytest

from hai_sh import redaction
from hai_sh.redaction import redact_sensitive_output

ORIGINAL = {
    "mongodb": (
        r"mongodb(\+srv)?://[^@]+@[^\s\n]+",
        "mongodb://***USER:PASS_REDACTED***@***HOST_REDACTED***",
    ),
    "postgres": (
        r"postgres(ql)?://[^@]+@[^\s\n]+",
        "postgresql://***USER:PASS_REDACTED***@***HOST_REDACTED***",
    ),
}

PIECES = [
    "postgres://", "postgresql://", "postgres", "mongodb://", "mongodb+srv://",
    "mongodb", "://", "@", "@@", " ", "\n", "\t", "u:p", "user", "host:5432/db",
    "x", "é", "\u2003", "\x1c", "\x85", "\xa0", "\u200b", "sk-",
]


def _random_texts(n, seed=102):
    rng = random.Random(seed)
    for _ in range(n):
        yield "".join(rng.choice(PIECES) for _ in range(rng.randint(0, 25)))


FIXED = [
    "",
    "postgres://user:pass@host:5432/db",
    "postgresql://u:p@h/db and mongodb+srv://a:b@c.example.net/x",
    "postgres://@host",
    "postgres://user@ host",
    "postgres://user@",
    "postgres://a\nb@c",
    "postgres://a@b@c d",
    "postgres://postgres://u@h",
    "mongodb://x mongodb://y@z",
    "mongodb+srv://@@x",
    "postgres://" * 3 + "@ " + "postgres://u@h",
    "postgres://@" * 3 + "x",
    "postgres://@postgres://u@h",
]


@pytest.mark.unit
@pytest.mark.parametrize("name", ["mongodb", "postgres"])
def test_same_matches_as_original_pattern(name):
    pattern, repl = ORIGINAL[name]
    for text in FIXED + list(_random_texts(3000)):
        expected = re.sub(pattern, repl, text)
        assert redaction._redact_connection_strings(text, name) == expected, repr(text)


@pytest.mark.unit
def test_redaction_still_redacts_connection_strings():
    out = redact_sensitive_output("db: postgres://admin:hunter2@db.internal:5432/app")
    assert "hunter2" not in out
    assert "postgresql://***USER:PASS_REDACTED***@***HOST_REDACTED***" in out
    out = redact_sensitive_output("mongodb+srv://root:pw123@cluster0.example.net/test")
    assert "pw123" not in out


def _best_ms(fn, text, runs=5):
    # Best of five, so one stalled pass on a shared CI runner doesn't fail it.
    best = float("inf")
    for _ in range(runs):
        t0 = time.perf_counter()
        fn(text)
        best = min(best, (time.perf_counter() - t0) * 1000)
    return best


PREFIX_HEAVY = [
    "postgres://" * 5000,
    "postgresql://" * 4300,
    "mongodb://" * 5500,
    "mongodb+srv://" * 4000,
    "postgres://" * 5000 + "@ ",
    "mongodb://" * 5500 + "@\n",
    "postgres://@" * 4600,
    "mongodb://@" * 5000,
]
IDS = [
    "postgres", "postgresql", "mongodb", "mongodb+srv", "postgres-at-space",
    "mongodb-at-newline", "postgres-empty-creds", "mongodb-empty-creds",
]


@pytest.mark.unit
@pytest.mark.parametrize("text", PREFIX_HEAVY, ids=IDS)
def test_prefix_heavy_output_is_fast(text):
    """The acceptance bound: 55 KB of prefixes in < 10 ms (was ~100-140 ms)."""
    def both(t):
        redaction._redact_connection_strings(redaction._redact_connection_strings(t, "mongodb"), "postgres")

    assert _best_ms(both, text) < 10


@pytest.mark.unit
@pytest.mark.parametrize("text", PREFIX_HEAVY, ids=IDS)
def test_whole_redactor_on_prefix_heavy_output_is_fast(text):
    """The whole redactor: the quadratic patterns took 100-900 ms on these
    inputs; now a few ms (10 ms on a slow macOS CI runner). A bound relative
    to plain text broke once plain text got faster, so this one is fixed and
    generous."""
    assert _best_ms(redact_sensitive_output, text) < 50


PEM_ORIGINAL = r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----[\s\S]*?-----END (?:[A-Z0-9]+ )*PRIVATE KEY-----"
PEM_PIECES = [
    "-----BEGIN ", "-----END ", "RSA ", "EC ", "OPENSSH ", "PRIVATE ", "KEY-----", "PRIVATE KEY-----",
    "\n", " ", "x", "MIIE", "-----", "rsa ",
]


@pytest.mark.unit
def test_pem_redaction_same_as_original_pattern():
    rng = random.Random(106)
    texts = [
        "",
        "-----BEGIN RSA PRIVATE " + "KEY-----\nMIIE\n-----END RSA PRIVATE " + "KEY-----",
        "-----BEGIN PRIVATE " + "KEY-----\n" * 3,
        "a -----BEGIN EC PRIVATE " + "KEY-----x-----END PRIVATE " + "KEY----- b",
    ]
    texts += ["".join(rng.choice(PEM_PIECES) for _ in range(rng.randint(0, 30))) for _ in range(3000)]
    for text in texts:
        expected = re.sub(PEM_ORIGINAL, "***SSH_PRIVATE_KEY_REDACTED***", text)
        assert redaction._redact_pem_blocks(text) == expected, repr(text)
