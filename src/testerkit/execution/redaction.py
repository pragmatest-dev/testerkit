"""Redaction of secrets from recorded run config, applied before anything is hashed.

One pass over free-form values: a secret-named key keeps its key and loses its value; a
secret-shaped string value is replaced whole; credentials in a URL's userinfo are masked.
"""

from __future__ import annotations

import re
from typing import Any

from testerkit.models.run_config import LaunchValue

REDACTED = "[redacted]"

# Key-name words (a whole word or a snake_case / kebab / camelCase segment).
_SECRET_WORDS = frozenset(
    {
        "password", "passwords", "passwd", "token", "tokens", "secret", "secrets",
        "apikey", "credential", "credentials", "auth",
    }
)  # fmt: skip
# Two-segment names: ``api_key``, ``private_key``.
_SECRET_PAIRS = frozenset({("api", "key"), ("private", "key")})

_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_SPLIT = re.compile(r"[^A-Za-z0-9]+")

_VALUE_SHAPES = re.compile(
    r"""^\s*(?:
        Bearer\s+\S+
      | (?:ghp_|gho_|github_pat_)[A-Za-z0-9_]+
      | eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+
      | ssh-rsa\s+\S+ | ssh-ed25519\s+\S+ | ecdsa-\S+\s+\S+
      | -----BEGIN\ [A-Z ]*PRIVATE\ KEY-----
    )""",
    re.VERBOSE | re.DOTALL,
)
_USERINFO = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*://)[^/\s@]+@")


def is_secret_key(key: str) -> bool:
    """Whether *key* names a secret (``password``, ``api_key``; not ``keyword``)."""
    words = [w.lower() for w in _SPLIT.split(_CAMEL.sub("_", key)) if w]
    if any(w in _SECRET_WORDS for w in words):
        return True
    return any(pair in _SECRET_PAIRS for pair in zip(words, words[1:], strict=False))


def _redact_string(value: str) -> str:
    if _VALUE_SHAPES.match(value):
        return REDACTED
    return _USERINFO.sub(r"\1REDACTED:REDACTED@", value)


def _redact_item(key: Any, value: Any) -> Any:
    if isinstance(key, str) and is_secret_key(key) and value is not None:
        return REDACTED
    return redact(value)


def redact(value: Any) -> Any:
    """A copy of *value* with secrets removed, recursing through dicts, lists and tuples."""
    if isinstance(value, dict):
        return {
            k: (
                REDACTED if isinstance(k, str) and is_secret_key(k) and v is not None else redact(v)
            )
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    if isinstance(value, str):
        return _redact_string(value)
    return value


def redact_value(name: str, value: str) -> LaunchValue:
    """A launch name and value with the value redacted (by the name, then by its shape)."""
    return LaunchValue(name=name, value=REDACTED if is_secret_key(name) else _redact_string(value))
