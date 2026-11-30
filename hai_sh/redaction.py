"""
Output redaction for sensitive data protection.

This module provides redaction capabilities to prevent sensitive
information from leaking through command outputs.
"""

import re
from typing import Optional

# For the named-value patterns (password=..., "token": ..., #106):
# - the name may be followed by a closing quote, as in a JSON key
#   ("password": ...) or a quoted YAML/dict key;
# - the value runs like a shell word: quoted pieces (double quotes may hold
#   \" escapes; each piece within one line) and other non-space
#   characters, until whitespace outside a quoted piece. So
#   PASSWORD="first"second is one value, and the value is never shorter
#   than the old first-word form ([^\s]+). This stays linear: a quoted
#   piece that finds no closing quote starts at the last quote of its line,
#   so that scan can't repeat.
_NAME_END = r'["\']?\s*[:=]\s*'
_QUOTED = r'''(?:"(?:[^"\\\n]|\\.)*"|'[^'\n]*')'''
# ...but it stops before ', "token":', '&password=', '{"token":' and the like, so the
# next credential name after a value gets its own redaction instead of being
# swallowed with its value left out. It stops only where one of the
# _NAMED_VALUES branches below will match (otherwise it would expose what
# follows): a password/token/secret/api-key name with a value, or an
# upper-case NAME_KEY-style name with a quoted or 20+ character value.
_KEY_AHEAD = (
    r'(?:'
    r'[A-Za-z0-9_.-]*?(?:aws_secret_access_key|password|token|secret|api[_-]?key)'
    r'["\']?\s*[:=]\s*[^\s]'
    r'|(?-i:[A-Z_]+(?:KEY|SECRET|TOKEN|PASSWORD|PASSWD|PWD))'
    # (unquoted: only if those characters run to the end of the piece,
    # since branch 11 hides no more than them)
    r'["\']?\s*[:=]\s*(?:["\']|[a-zA-Z0-9+/=]{20,}(?![^\s,;&|\]}]))'
    r')'
)
_NEXT_KEY = r'[,;&|{]\s*["\']?' + _KEY_AHEAD
# A value doesn't start with a bare password/token/... name and its value
# either (token=password: x), so that name gets matched with its own
# value. (Only exactly such a name: a quoted value, or one like
# abc.token=..., is still one value.)
# A backslash outside quotes escapes the next character, a space included
# (correct\ horse is one word), as in the shell. So an escaped quote never
# starts a quoted piece (otherwise a line of \" could start a failing scan
# to the end of the line at every quote).
_VALUE = (
    r'(?!(?:aws_secret_access_key|password|token|secret|api[_-]?key)'
    r'["\']?\s*[:=]\s*[^\s])'
    r'(?:' + _QUOTED + r'|\\[^\n]|(?!' + _NEXT_KEY + r')[^\s\n])+'
)

# Patterns 4, 6-9 and 11 in one pass, so the leftmost name wins: a name
# inside another's quoted value ({"token": "... password=x"},
# DEPLOY_KEY="... password=x") can't cut that value short.
_NAMED_VALUES = re.compile(
    # 4, 6-9: aws_secret_access_key, password, token, secret, api key (any case)
    # The name may come after other word characters (MY_TOKEN=), so this
    # branch starts as far left as branch 11 and wins over it: its value is
    # the longer one.
    # (tried only at the start of a word, so it costs one attempt per word).
    r'(?P<named>(?:(?<![A-Za-z0-9_-])[A-Za-z0-9_-]+?)?'
    r'(?P<name>aws_secret_access_key|password|token|secret|api[_-]?key)'
    + _NAME_END + r')' + _VALUE
    # 11: NAME_KEY, NAME_SECRET, ... in upper case, with a quoted value or
    # 20+ key-like characters. The name is bounded to 64 characters. Unbounded,
    # a long uppercase run was rescanned to its end from every position (32 KB
    # took ~11 s). The keyword must end where the run ends (it's followed by a
    # space, quote, ':' or '='), so a longer name still matches at the same
    # place with the same value; its first characters are just left as they are.
    + r'|(?P<generic>(?-i:[A-Z_]{1,64}(?:KEY|SECRET|TOKEN|PASSWORD|PASSWD|PWD))'
    + _NAME_END + r')(?:(?=["\'])' + _VALUE + r'|[a-zA-Z0-9+/=]{20,})',
    flags=re.IGNORECASE,
)
# Every _NAMED_VALUES match contains one of these (lower-cased); output
# without any of them skips the pass.
_NAMED_VALUE_WORDS = ("token", "secret", "key", "pass", "pwd")
_NAMED_MARKERS = {
    "aws_secret_access_key": "***AWS_SECRET_REDACTED***",
    "password": "***PASSWORD_REDACTED***",
    "token": "***TOKEN_REDACTED***",
    "secret": "***SECRET_REDACTED***",
}


# The named-value patterns as they were before #106 (first word after the
# name). Their values are hidden too, so nothing they hid is ever shown:
# _NAMED_VALUES only adds to them (quoted values, JSON keys).
_FIRST_WORD_VALUES = [
    (re.compile(r'(aws_secret_access_key\s*[:=]\s*)[^\s\n]+', re.IGNORECASE),
     "***AWS_SECRET_REDACTED***"),
    (re.compile(r'(password\s*[:=]\s*)[^\s\n]+', re.IGNORECASE), "***PASSWORD_REDACTED***"),
    (re.compile(r'(token\s*[:=]\s*)[^\s\n]+', re.IGNORECASE), "***TOKEN_REDACTED***"),
    (re.compile(r'(secret\s*[:=]\s*)[^\s\n]+', re.IGNORECASE), "***SECRET_REDACTED***"),
    (re.compile(r'(api[_-]?key\s*[:=]\s*)[^\s\n]+', re.IGNORECASE), "***API_KEY_REDACTED***"),
]
# The old NAME_KEY pattern. It's needed even though _NAMED_VALUES has the same
# branch: there, an earlier value can swallow the name. It runs only when an
# upper-case keyword is followed by ':' or '=' somewhere (every match needs
# one), since on a long upper-case run it costs as much as the whole pass.
_FIRST_WORD_GENERIC = re.compile(
    r'([A-Z_]{1,64}(?:KEY|SECRET|TOKEN|PASSWORD|PASSWD|PWD)\s*[:=]\s*)[a-zA-Z0-9+/=]{20,}'
)
_GENERIC_HINT = re.compile(r'(?:KEY|SECRET|TOKEN|PASSWORD|PASSWD|PWD)\s*[:=]')


def _named_value_span(m: "re.Match[str]") -> tuple[int, int, str]:
    if m.group("named") is None:
        return m.end("generic"), m.end(), "***CREDENTIAL_REDACTED***"
    name = m.group("name").lower()
    return m.end("named"), m.end(), _NAMED_MARKERS.get(name, "***API_KEY_REDACTED***")


def _redact_named_values(text: str) -> str:
    """Hide every value span found by _NAMED_VALUES or the first-word
    patterns; overlapping spans become one, marked by the earliest one."""
    spans = [_named_value_span(m) for m in _NAMED_VALUES.finditer(text)]
    for pattern, marker in _FIRST_WORD_VALUES:
        spans.extend((m.end(1), m.end(), marker) for m in pattern.finditer(text))
    if _GENERIC_HINT.search(text):
        spans.extend(
            (m.end(1), m.end(), "***CREDENTIAL_REDACTED***")
            for m in _FIRST_WORD_GENERIC.finditer(text)
        )
    if not spans:
        return text
    # Earliest start first; for the same start, the longest span (stable, so
    # a _NAMED_VALUES marker wins a tie).
    spans.sort(key=lambda span: (span[0], -span[1]))
    parts = []
    copied = 0
    start, end, marker = spans[0]
    for s, e, m in spans[1:]:
        if s < end:
            end = max(end, e)
            continue
        parts += [text[copied:start], marker]
        copied = end
        start, end, marker = s, e, m
    parts += [text[copied:start], marker, text[end:]]
    return "".join(parts)


def redact_sensitive_output(output: str) -> str:
    """
    Redact sensitive information from command output.

    Detects and redacts:
    - API keys (various formats)
    - AWS credentials
    - JWT tokens
    - Passwords and secrets
    - SSH keys
    - Generic credential patterns

    Args:
        output: Raw command output

    Returns:
        str: Output with sensitive information redacted

    Example:
        >>> output = "OPENAI_API_KEY=sk-1234567890abcdef"
        >>> redacted = redact_sensitive_output(output)
        >>> "***REDACTED***" in redacted
        True
    """
    if not output:
        return output

    redacted = output

    # Pattern 1: OpenAI API keys (sk-...)
    redacted = re.sub(
        r'sk-[a-zA-Z0-9]{32,}',
        '***OPENAI_KEY_REDACTED***',
        redacted
    )

    # Pattern 2: Anthropic API keys (sk-ant-...)
    redacted = re.sub(
        r'sk-ant-[a-zA-Z0-9_-]{32,}',
        '***ANTHROPIC_KEY_REDACTED***',
        redacted
    )

    # Pattern 3: AWS Access Key IDs
    redacted = re.sub(
        r'AKIA[0-9A-Z]{16}',
        '***AWS_ACCESS_KEY_REDACTED***',
        redacted
    )

    # Pattern 5: JWT tokens
    redacted = re.sub(
        r'eyJ[a-zA-Z0-9_-]+\.eyJ[a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]+',
        '***JWT_TOKEN_REDACTED***',
        redacted
    )

    # Pattern 10: SSH private keys (before the named values, which could
    # otherwise cut a PEM header out of a quoted value). Any PEM private key:
    # RSA, EC, OPENSSH, DSA, ENCRYPTED (PKCS#8), plain.
    redacted = _redact_pem_blocks(redacted)

    # Patterns 4, 6-9 and 11: AWS secret access keys, passwords, tokens,
    # secrets, API keys and NAME_KEY-style credentials after '=' or ':' (one
    # pass; see _NAMED_VALUES)
    # (re.IGNORECASE also matches some non-ASCII letters, like the long s,
    # so non-ASCII output always takes the pass.)
    lowered = redacted.lower()
    if not redacted.isascii() or any(word in lowered for word in _NAMED_VALUE_WORDS):
        redacted = _redact_named_values(redacted)

    # Pattern 12: GitHub tokens (ghp_, gho_, ghu_, ghs_, ghr_)
    redacted = re.sub(
        r'gh[pousr]_[a-zA-Z0-9]{36,}',
        '***GITHUB_TOKEN_REDACTED***',
        redacted
    )

    # Pattern 13: MongoDB connection strings
    redacted = _redact_connection_strings(redacted, "mongodb")

    # Pattern 14: PostgreSQL connection strings
    redacted = _redact_connection_strings(redacted, "postgres")

    # Pattern 18: other Authorization header credentials (Basic is just
    # base64 of user:password)
    redacted = re.sub(
        # (everything after the scheme up to the end of the line: Digest has
        # several fields)
        r'(Authorization:\s*(?:Basic|Digest|Token)\s+)[^\n\'"]*(?:"[^"\n]*"[^\n\'"]*)*',
        r'\1***AUTH_REDACTED***',
        redacted,
        flags=re.IGNORECASE
    )

    # Pattern 16: HTTP bearer tokens (Authorization: Bearer <token>)
    redacted = re.sub(
        r'(\bBearer\s+)[A-Za-z0-9._~+/=-]+',
        r'\1***BEARER_TOKEN_REDACTED***',
        redacted,
        flags=re.IGNORECASE
    )

    # Pattern 17: credentials in a URL of any scheme, including a password
    # with ':' in it (redis://user:pass@host, amqp://, https://, ...)
    redacted = re.sub(
        # (the scheme is bounded to 20 characters so a long run of letters
        # isn't rescanned from every position)
        r'\b([a-zA-Z][a-zA-Z0-9+.-]{0,20}://)[^\s:@/]*:[^\s@/]+@',
        r'\1***USER:PASS_REDACTED***@',
        redacted
    )

    # Pattern 15: Generic URLs with credentials
    redacted = re.sub(
        r'https?://([^:@\s]+):([^:@\s]+)@',
        r'https://***USER_REDACTED***:***PASS_REDACTED***@',
        redacted
    )

    return redacted


# Patterns 13 and 14 redact what ``re.sub(r'<scheme>://[^@]+@[^\s\n]+', ...)``
# would: from the scheme to the first '@' after it, if at least one character
# comes before that '@' and a non-space follows it, then on to the next
# whitespace. As a plain regex that rescans to the end of the text from every
# scheme when no usable '@' follows, which is quadratic (#102), so the '@' is
# found once with str.find and every scheme before it is skipped together.
_CONNECTION_STRINGS = {
    "mongodb": (
        re.compile(r'mongodb(?:\+srv)?://'),
        'mongodb://***USER:PASS_REDACTED***@***HOST_REDACTED***',
    ),
    "postgres": (
        re.compile(r'postgres(?:ql)?://'),
        'postgresql://***USER:PASS_REDACTED***@***HOST_REDACTED***',
    ),
}
_HOST_PART = re.compile(r'[^\s\n]+')


def _redact_connection_strings(text: str, kind: str) -> str:
    """Redact ``kind`` connection strings in linear time (see above)."""
    scheme, replacement = _CONNECTION_STRINGS[kind]
    parts = []
    copied = 0  # text[:copied] is already in parts
    search_from = 0
    while True:
        m = scheme.search(text, search_from)
        if not m:
            break
        at = text.find('@', m.end())
        if at == -1:
            break  # no '@' anywhere after: no later scheme can match either
        # Check the cheap failures before matching the host part, so a
        # rejected scheme never scans ahead ('postgres://@' * n).
        if at == m.end() or at + 1 >= len(text) or text[at + 1].isspace():
            # Every scheme before this '@' would stop at it and fail the
            # same way ('://@', or '@' followed by whitespace or the end).
            search_from = at + 1
            continue
        host = _HOST_PART.match(text, at + 1)
        parts.append(text[copied:m.start()])
        parts.append(replacement)
        copied = search_from = host.end()
    parts.append(text[copied:])
    return ''.join(parts)


# Pattern 10 redacts what ``re.sub(BEGIN + r'[\s\S]*?' + END, ...)`` would,
# but finds the END once per BEGIN and stops when there is none. As a
# regex, every BEGIN with no END after it rescanned the rest of the output
# (quadratic in the number of unmatched headers).
_PEM_BEGIN = re.compile(r'-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----')
_PEM_END = re.compile(r'-----END (?:[A-Z0-9]+ )*PRIVATE KEY-----')


def _redact_pem_blocks(text: str) -> str:
    parts = []
    copied = search_from = 0
    while True:
        begin = _PEM_BEGIN.search(text, search_from)
        if not begin:
            break
        end = _PEM_END.search(text, begin.end())
        if not end:
            break  # no END after this BEGIN, so none after a later one either
        parts.append(text[copied:begin.start()])
        parts.append('***SSH_PRIVATE_KEY_REDACTED***')
        copied = search_from = end.end()
    parts.append(text[copied:])
    return ''.join(parts)


def should_redact_output(config: Optional[dict] = None) -> bool:
    """
    Check if output redaction should be enabled.

    Args:
        config: Configuration dictionary (checks privacy.redact_output)

    Returns:
        bool: True if redaction should be enabled
    """
    if config is None:
        return True  # Default: always redact

    # Check privacy settings in config
    privacy_settings = config.get("privacy", {})
    return privacy_settings.get("redact_output", True)
