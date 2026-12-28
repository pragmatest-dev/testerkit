"""Redaction of secrets from recorded run config, applied before anything is hashed.

Two passes, each only where the owner's ruling says. Recorded environment values and the
free-form config values (``params``, ``mock_config``, ``connections``, ``auto_answers``) get
the full pass: a secret-named key keeps its key and loses its value, and a secret-shaped string
is replaced whole. Every string in a section also has the credentials in a URL's userinfo
masked (instrument resource names, server URLs). Names the author chose (steps, limits, test
paths, sections) are never redacted.
"""

from __future__ import annotations

import re
from typing import Any

from testerkit.models.run_config import LaunchValue

REDACTED = "[redacted]"

# The free-form config fields the full pass applies to.
FREE_FORM_KEYS = frozenset({"params", "mock_config", "connections", "auto_answers"})

# Key-name words (a whole word or a snake_case / kebab / camelCase segment).
_SECRET_WORDS = frozenset(
    {
        "password", "passwords", "passwd", "pwd", "passphrase", "token", "tokens", "secret",
        "secrets", "apikey", "credential", "credentials", "auth",
    }
)  # fmt: skip
# Two-segment names: ``api_key``, ``private_key``, ``access_key``.
_SECRET_PAIRS = frozenset({("api", "key"), ("private", "key"), ("access", "key")})

_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_SPLIT = re.compile(r"[^A-Za-z0-9]+")

# A secret-shaped value anywhere in a string.
_VALUE_SHAPES = re.compile(
    r"""(?:
        \bbearer\s+\S+
      | \bauthorization\s*[:=]\s*basic\s+\S+
      | \b(?:ghp_|gho_|github_pat_)[A-Za-z0-9_]+
      | \beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+
      | -----BEGIN\ [A-Z ]*PRIVATE\ KEY-----
    )""",
    re.VERBOSE | re.IGNORECASE,
)
# ``scheme://user[:password]@host``; the password may hold ``@`` or ``/``. The ``@`` that ends
# the userinfo is the first one followed by a plain host (optional port) and then a path,
# query, fragment or the end. ``host:8000/x@y`` is a port, not a password.
_USERINFO = re.compile(
    r"([A-Za-z][A-Za-z0-9+.-]*://)"
    r"(?:[^\s/@:]*:(?!\d+/)\S*?|[^\s/@]+)"
    r"@(?=[^\s/@]+(?:[/?#]|\s|$))"
)


def is_secret_key(key: str) -> bool:
    """Whether *key* names a secret (``password``, ``api_key``; not ``keyword``)."""
    words = [w.lower() for w in _SPLIT.split(_CAMEL.sub("_", key)) if w]
    if any(w in _SECRET_WORDS for w in words):
        return True
    return any(pair in _SECRET_PAIRS for pair in zip(words, words[1:], strict=False))


def _mask_userinfo(value: str) -> str:
    return _USERINFO.sub(r"\1REDACTED:REDACTED@", value)


# What the editors show.
HIDDEN = "••••"
_SCHEME = r"[A-Za-z][A-Za-z0-9+.-]*:?//"
# in a line of text
_IN_TEXT = re.compile(
    rf"(?P<scheme>{_SCHEME})(?P<who>[^/?#@:\n]*:[^\n]*?|[^\s/?#@\"']+)"
    r"@(?=[^\s/@]+(?:[/?#\"'),;]|\s|$))"
)
# without a scheme
_NAMED = re.compile(r"(?<![\w.%+-])[\w.%+-]+:(?!//)[^\s@\"'{}\[\],]+@(?=\w)")
# an address field without a scheme; not a folder such as C:\\a@b
_BARE = re.compile(r"(?![A-Za-z]:[\\/])(?P<who>[^/@\n]+:[^\n]*|[^\s/@:]+)@")


def userinfo_in(value: str, *, address: bool = False) -> list[str]:
    """The user and password of each address in *value*, a value as it is read from a file.
    With ``address``, *value* is an address as a whole."""
    found = [m["who"] for m in _IN_TEXT.finditer(value)]
    if address:
        scheme = re.match(rf"\s*{_SCHEME}", value)
        if scheme is None:
            if bare := _BARE.match(value):
                found.append(bare["who"])
        elif not value.lstrip().lower().startswith("file:"):
            rest = value[scheme.end() :]
            if "@" in rest:
                found.append(rest[: rest.rfind("@")])
    return [who for who in found if who != HIDDEN]


def hide_userinfo(text: str, *, address: bool = False) -> str:
    """*text* as it may be shown: the user and password of each address in it as dots. With
    ``address``, *text* is an address as a whole, which may lack its scheme."""
    if address:
        for who in sorted(userinfo_in(text, address=True), key=len, reverse=True):
            text = text.replace(f"{who}@", f"{HIDDEN}@")
    return _NAMED.sub(f"{HIDDEN}@", _IN_TEXT.sub(rf"\g<scheme>{HIDDEN}@", text))


def _redact_string(value: str) -> str:
    if _VALUE_SHAPES.search(value):
        return REDACTED
    return _mask_userinfo(value)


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


def redact_section(value: Any) -> Any:
    """A copy of a section's dumped content with secrets removed.

    The full pass (:func:`redact`) applies under the free-form keys only; every other key and
    value is kept, except that URL credentials in any string are masked.
    """
    if isinstance(value, dict):
        return {
            k: redact(v) if k in FREE_FORM_KEYS else redact_section(v) for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact_section(v) for v in value]
    if isinstance(value, str):
        return _mask_userinfo(value)
    return value


def redact_value(name: str, value: str) -> LaunchValue:
    """A launch name and value with the value redacted (by the name, then by its shape)."""
    return LaunchValue(name=name, value=REDACTED if is_secret_key(name) else _redact_string(value))
