"""
#106: quoted values with spaces, and JSON keys, in the named-value patterns
(password, token, secret, api key, aws_secret_access_key, NAME_KEY=...).
"""

import time

import pytest

from hai_sh.redaction import redact_sensitive_output

# Fake values built at runtime so secret scanners don't flag literals.
PHRASE = " ".join(["correct", "horse", "battery", "staple"])
LONG = "abcdefghij" + "klmnopqrst" + "uvwxyz0123"


def _hidden(out, *pieces):
    for piece in pieces:
        assert piece not in out, out
    assert "REDACTED" in out, out


@pytest.mark.unit
@pytest.mark.parametrize("name", ["PASSWORD", "password", "db_token", "client_secret", "api_key", "API-KEY"])
@pytest.mark.parametrize("quote", ['"', "'"])
def test_quoted_value_with_spaces_is_fully_hidden(name, quote):
    out = redact_sensitive_output(f"{name}={quote}{PHRASE}{quote} next")
    _hidden(out, "horse", "battery", "staple")
    assert out.endswith(" next")


@pytest.mark.unit
@pytest.mark.parametrize("sep", [":", ": ", " : ", "="])
@pytest.mark.parametrize("name", ["password", "token", "secret", "api_key", "apiKey"])
def test_json_key_is_redacted(name, sep):
    out = redact_sensitive_output('{"' + name + '"' + sep + '"' + PHRASE + '", "user": "bob"}')
    _hidden(out, "correct", "horse", "staple")
    assert '"user": "bob"' in out


@pytest.mark.unit
def test_single_quoted_key_and_yaml_style():
    _hidden(redact_sensitive_output("{'password': '" + PHRASE + "'}"), "horse")
    _hidden(redact_sensitive_output("password: '" + PHRASE + "'"), "horse")


@pytest.mark.unit
def test_escaped_quote_inside_json_value():
    value = 'pa\\"ss ' + PHRASE
    out = redact_sensitive_output('{"password": "' + value + '"}')
    _hidden(out, "horse", "staple")


@pytest.mark.unit
def test_aws_secret_quoted_and_json():
    _hidden(redact_sensitive_output('aws_secret_access_key = "' + PHRASE + '"'), "horse")
    _hidden(redact_sensitive_output('{"aws_secret_access_key": "' + PHRASE + '"}'), "horse")


@pytest.mark.unit
@pytest.mark.parametrize(
    "text",
    [
        '{"PRIVATE_KEY": "' + LONG + '"}',
        'DEPLOY_KEY="' + LONG + '"',
        "SIGNING_KEY='" + LONG + "'",
    ],
)
def test_named_credential_quoted_or_json(text):
    _hidden(redact_sensitive_output(text), LONG)


@pytest.mark.unit
def test_unquoted_values_unchanged():
    """The unquoted form still stops at whitespace, as before."""
    assert redact_sensitive_output("password=hunter2 rest") == "password=***PASSWORD_REDACTED*** rest"


@pytest.mark.unit
def test_unterminated_quote_falls_back_to_first_word():
    out = redact_sensitive_output('password="correct horse')
    assert "correct" not in out
    assert "REDACTED" in out


@pytest.mark.unit
def test_quoted_value_does_not_run_past_the_line():
    out = redact_sensitive_output('password="abc\nnext line" stays')
    assert "next line" in out


@pytest.mark.unit
def test_many_unterminated_quotes_on_one_line_are_fast():
    text = 'password="' * 6000
    best = float("inf")
    for _ in range(5):
        t0 = time.perf_counter()
        redact_sensitive_output(text)
        best = min(best, time.perf_counter() - t0)
    assert best < 0.25


# --- review round 1 on #132 ---------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize(
    "text, hidden",
    [
        ('PASSWORD="first"second rest', ["first", "second"]),
        ("PASSWORD='it'\"'\"'s horse' rest", ["horse"]),
        ('PASSWORD=abc"def ghi"jkl rest', ["abc", "def", "ghi", "jkl"]),
        ('token="a b"\'c d\' rest', ["a b", "c d"]),
    ],
)
def test_concatenated_quoted_segments_are_one_value(text, hidden):
    out = redact_sensitive_output(text)
    _hidden(out, *hidden)
    assert out.endswith(" rest")


@pytest.mark.unit
def test_never_shorter_than_the_old_first_word_redaction():
    # An unterminated quote mid-word: the old pattern hid the whole word.
    out = redact_sensitive_output('password="first"sec"ond rest')
    _hidden(out, "first", "sec", "ond")
    assert out.endswith(" rest")


@pytest.mark.unit
def test_name_inside_another_quoted_value_does_not_break_it():
    out = redact_sensitive_output('{"token":"first secret-tail password=abc"}')
    _hidden(out, "first", "secret-tail", "abc")


@pytest.mark.unit
@pytest.mark.parametrize(
    "text",
    [
        'DEPLOY_KEY="abcdefghijklmnopqrst private-tail"',
        "DEPLOY_KEY='short private-tail'",
        '{"SIGNING_KEY": "short private-tail"}',
    ],
)
def test_named_credential_quoted_value_with_spaces(text):
    _hidden(redact_sensitive_output(text), "private-tail", "short")


@pytest.mark.unit
@pytest.mark.parametrize(
    "text",
    ['DEPLOY_KEY="first part""private-tail" rest', "DEPLOY_KEY='first part'private-tail rest"],
)
def test_named_credential_concatenated_quoted_value(text):
    out = redact_sensitive_output(text)
    _hidden(out, "first part", "private-tail")
    assert out.endswith(" rest")


@pytest.mark.unit
@pytest.mark.parametrize(
    "text",
    [
        'DEPLOY_KEY="first private-tail password=x" rest',
        '{"password": "first private-tail DEPLOY_KEY=\'x\'"} rest',
        'token="first private-tail API_SECRET=' + LONG + '" rest',
    ],
)
def test_one_named_value_inside_another_does_not_cut_it_short(text):
    out = redact_sensitive_output(text)
    _hidden(out, "first", "private-tail")
    assert out.endswith(" rest")


@pytest.mark.unit
@pytest.mark.parametrize(
    "text",
    [
        "MY_TOKEN=" + LONG + "-private-tail rest",
        "MY_API_KEY=" + LONG + "%private-tail rest",
        'MY_SECRET=' + LONG + '"private tail" rest',
    ],
)
def test_generic_name_value_is_never_shorter_than_the_named_patterns(text):
    out = redact_sensitive_output(text)
    _hidden(out, LONG, "private")
    assert out.endswith(" rest")


@pytest.mark.unit
@pytest.mark.parametrize(
    "blob",
    ["A" * 32_000 + "KEY", "A" * 32_000 + "_TOKEN x", ("a" * 63 + "_") * 500 + "password", "MY_TOKEN" * 6000],
)
def test_long_runs_with_a_name_in_them_stay_fast(blob):
    """The pre-check doesn't hide the regex here: each blob contains a name.
    (Same bound as test_long_uppercase_run_is_redacted_in_linear_time; these
    take ~5-100 ms locally, as on main, against seconds when quadratic.)"""
    best = float("inf")
    for _ in range(3):
        t0 = time.perf_counter()
        redact_sensitive_output(blob)
        best = min(best, time.perf_counter() - t0)
    assert best < 0.5


# --- review round 4 on #132 ---------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize("name", ["DEPLOY_KEY", "password", "token"])
def test_pem_inside_a_named_value_is_still_redacted(name):
    body = "MIIEow" + "IBAAKCAQEA" * 3
    pem = (
        "-----BEGIN RSA PRIVATE " + "KEY-----\n" + body + "\n"
        "-----END RSA PRIVATE " + "KEY-----"
    )
    out = redact_sensitive_output(name + '="' + pem + '"')
    assert body not in out


@pytest.mark.unit
@pytest.mark.parametrize(
    "text",
    [
        '{"password":"example","token": "sensitive value"}',
        '{"password": "example", "api_key": "sensitive value"}',
        "{'secret':'example','DB_PASSWORD': 'sensitive value'}",
    ],
)
def test_next_json_credential_key_gets_its_own_redaction(text):
    out = redact_sensitive_output(text)
    _hidden(out, "example", "sensitive value")


@pytest.mark.unit
def test_long_prefix_before_a_named_word():
    out = redact_sensitive_output("A" * 65 + "_TOKEN=" + LONG + "-sensitive rest")
    _hidden(out, LONG, "sensitive")
    assert out.endswith(" rest")


@pytest.mark.unit
def test_unicode_case_variants_still_go_through_the_named_pass():
    # re.IGNORECASE matches the long s (U+017F) against 's'.
    out = redact_sensitive_output("ſecret=example")
    _hidden(out, "example")


@pytest.mark.unit
@pytest.mark.parametrize(
    "text, hidden",
    [
        ("token=expired,password: hunter2", ["expired", "hunter2"]),
        ("password=abc&token=" + LONG + " x", ["abc", LONG]),
        ("secret=a;api_key: b c", ["a;", " b "]),
        ('{"password":"example","user":"bob","token": "sensitive value"}', ["example", "sensitive value"]),
    ],
)
def test_each_named_value_in_a_run_is_hidden(text, hidden):
    out = redact_sensitive_output(text)
    for piece in hidden:
        assert piece not in out, out


@pytest.mark.unit
@pytest.mark.parametrize(
    "text, hidden",
    [
        ("PASSWORD=alpha&key=private-tail rest", ["alpha", "private-tail"]),
        ("password=alpha,pwd=private-tail rest", ["alpha", "private-tail"]),
        ('{"password":"a","DEPLOY_KEY": "secret value"}', ['"a"', "secret value"]),
        ("password=a,DEPLOY_KEY=" + LONG + " rest", ["a,", LONG]),
    ],
)
def test_value_stops_only_where_the_next_name_will_be_redacted(text, hidden):
    out = redact_sensitive_output(text)
    for piece in hidden:
        assert piece not in out, out


@pytest.mark.unit
def test_jwt_in_a_generic_credential_is_fully_redacted():
    seg = "eyJ" + "hbGciOiJIUzI1NiJ9abcdefgh"
    jwt = seg + "." + "eyJ" + "zdWIiOiIxMjM0In0" + "." + "sigSIGsigSIGsig"
    out = redact_sensitive_output("DEPLOY_KEY=" + jwt + " rest")
    assert "zdWIiOiIxMjM0In0" not in out and "sigSIGsigSIGsig" not in out


@pytest.mark.unit
def test_next_key_with_a_long_prefix():
    out = redact_sensitive_output('{"password":"a","' + "A" * 65 + '_TOKEN": "private tail"}')
    assert "private" not in out and "tail" not in out


@pytest.mark.unit
def test_next_generic_key_whose_value_runs_on():
    out = redact_sensitive_output("password=abc,DEPLOY_KEY=" + LONG + "-private-tail rest")
    assert "private" not in out and LONG not in out
    assert out.endswith(" rest")


# --- review round 9 on #132 ---------------------------------------------------


@pytest.mark.unit
def test_long_quoted_value_is_fully_hidden():
    out = redact_sensitive_output('{"password":"prefix ' + "x" * 1025 + ' private-tail"} rest')
    assert "x" * 10 not in out and "private-tail" not in out
    assert out.endswith(" rest")


@pytest.mark.unit
def test_next_generic_key_with_a_long_prefix():
    out = redact_sensitive_output('{"password":"a","' + "A" * 65 + '_KEY": "private tail"}')
    assert "private" not in out and "tail" not in out


@pytest.mark.unit
@pytest.mark.parametrize(
    "text",
    [
        'password="a ' * 5000,
        "password='" * 3000 + 'password="' * 3000,
        'token="\\' * 15000,
        ('password="a b' + "'") * 4000,
        ('password="\\"' + "x ") * 5000,
        'password="' + "a" * 60000,
    ],
)
def test_unterminated_and_escaped_quotes_stay_linear(text):
    best = float("inf")
    for _ in range(3):
        t0 = time.perf_counter()
        redact_sensitive_output(text)
        best = min(best, time.perf_counter() - t0)
    assert best < 0.25


# --- review round 10 on #132 --------------------------------------------------


@pytest.mark.unit
def test_nested_json_credential_key():
    out = redact_sensitive_output('{"password":"a","metadata":{"token": "private value"}}')
    assert "private value" not in out


@pytest.mark.unit
def test_bare_key_name_does_not_stop_a_value():
    out = redact_sensitive_output("password=abc,KEY=" + LONG + " rest")
    assert "abc" not in out and LONG not in out


@pytest.mark.unit
@pytest.mark.parametrize("text", ['password=\\"a ' * 5000, 'token=\\"\\"x ' * 5000, 'password=a\\"b ' * 5000])
def test_escaped_quotes_outside_a_value_stay_linear(text):
    best = float("inf")
    for _ in range(3):
        t0 = time.perf_counter()
        redact_sensitive_output(text)
        best = min(best, time.perf_counter() - t0)
    assert best < 0.25


@pytest.mark.unit
def test_escaped_quote_outside_quotes_is_part_of_the_value():
    out = redact_sensitive_output('PASSWORD=ab\\"cd rest')
    assert "cd" not in out and out.endswith(" rest")


@pytest.mark.unit
@pytest.mark.parametrize(
    "text, hidden",
    [
        ('{"token":"sample","db.password": "private value"}', ["sample", "private value"]),
        ('password=abc,DEPLOY_KEY=' + LONG + '"private tail" rest', ["abc", LONG, "private tail"]),
    ],
)
def test_round_11_cases(text, hidden):
    out = redact_sensitive_output(text)
    for piece in hidden:
        assert piece not in out, out


# --- review round 12 on #132 --------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize("text", ["token=password: hunter2", "secret=api_key=hunter2", 'token="x",password=hunter2'])
def test_value_that_starts_with_another_name(text):
    assert "hunter2" not in redact_sensitive_output(text)


@pytest.mark.unit
@pytest.mark.parametrize(
    "text",
    [
        "password=-----BEGIN PRIVATE " + "KEY-----\n" * 1,
        ("password=-----BEGIN PRIVATE " + "KEY-----\n") * 3000,
        ("-----BEGIN RSA PRIVATE " + "KEY-----\nabc\n") * 3000,
    ],
)
def test_unmatched_pem_headers_stay_linear(text):
    best = float("inf")
    for _ in range(3):
        t0 = time.perf_counter()
        redact_sensitive_output(text)
        best = min(best, time.perf_counter() - t0)
    assert best < 0.25


@pytest.mark.unit
@pytest.mark.parametrize(
    "text", ['{"password":"token: private tail"}', "password='secret=private tail'", 'token="api_key: private tail"']
)
def test_quoted_value_that_starts_with_a_name_is_one_value(text):
    out = redact_sensitive_output(text)
    assert "private" not in out and "tail" not in out


@pytest.mark.unit
@pytest.mark.parametrize(
    "text, hidden",
    [
        ("password=abc.token=private rest", ["abc", "private"]),
        ("password=abc_token=private rest", ["abc", "private"]),
        ("password=ABC_KEY=" + LONG + " rest", ["ABC", LONG]),
        ("PASSWORD=correct\\ horse\\ battery rest", ["correct", "horse", "battery"]),
    ],
)
def test_round_14_cases(text, hidden):
    out = redact_sensitive_output(text)
    for piece in hidden:
        assert piece not in out, out
    assert out.endswith(" rest")


# --- never less than before ----------------------------------------------------

import random  # noqa: E402
import re  # noqa: E402

# The named-value patterns as they were before #106, applied in their old
# order: the oracle for "nothing that was hidden is shown now".
_OLD = [
    (r"(aws_secret_access_key\s*[:=]\s*)[^\s\n]+", re.IGNORECASE),
    (r"(password\s*[:=]\s*)[^\s\n]+", re.IGNORECASE),
    (r"(token\s*[:=]\s*)[^\s\n]+", re.IGNORECASE),
    (r"(secret\s*[:=]\s*)[^\s\n]+", re.IGNORECASE),
    (r"(api[_-]?key\s*[:=]\s*)[^\s\n]+", re.IGNORECASE),
    (r"([A-Z_]{1,64}(?:KEY|SECRET|TOKEN|PASSWORD|PASSWD|PWD)\s*[:=]\s*)([a-zA-Z0-9+/=]{20,})", 0),
]


def _old_named(text):
    for pattern, flags in _OLD:
        text = re.sub(pattern, r"\1#", text, flags=flags)
    return text


_PIECES = [
    "password", "token", "secret", "api_key", "PASSWORD", "DEPLOY_KEY", "MY_TOKEN", "db_", "abc.",
    "=", ":", ": ", " ", ",", ";", "&", "|", "{", "}", "]", "/", '"', "'", "\\", "\\ ", "\n",
    LONG, "x", "y z",
]


@pytest.mark.unit
def test_nothing_hidden_before_is_shown_now():
    rng = random.Random(1062)
    for _ in range(4000):
        parts = [rng.choice(_PIECES) for _ in range(rng.randint(1, 14))]
        # Unique sentinels mark the characters whose fate we check.
        sentinels = [f"Q{i}Q" for i in range(4)]
        for s in sentinels:
            parts.insert(rng.randint(0, len(parts)), s)
        text = "".join(parts)
        before = _old_named(text)
        after = redact_sensitive_output(text)
        for s in sentinels:
            if s not in before:
                assert s not in after, (text, before, after)


@pytest.mark.unit
@pytest.mark.parametrize(
    "text, hidden",
    [
        ("token=expired/db_password: sample-secret", ["expired", "sample-secret"]),
        ("password=abc,DEPLOY_KEY=" + LONG + "]private-tail rest", ["abc", LONG, "private-tail"]),
    ],
)
def test_round_15_cases(text, hidden):
    out = redact_sensitive_output(text)
    for piece in hidden:
        assert piece not in out, out
