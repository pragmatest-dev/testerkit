"""Opaque keyset cursors for the agent-facing rows read (docs/48 2026-12-13, "rows paging uses
an opaque cursor").

The same token shape as the cloud's keyset pagination (``testerkit_server/keyset.py``): the
sort-key values of the last row of a page as a JSON list, base64url without padding. A caller
never builds or parses one: it passes back the ``next_cursor`` it was given.
"""

from __future__ import annotations

import base64
import json
from typing import Any


class InvalidCursor(ValueError):
    """A cursor string that is not a keyset position of this read."""


def encode_cursor(key_values: list[Any]) -> str:
    """The URL-safe cursor for a row's sort-key values (in ``ORDER BY`` order)."""
    payload = json.dumps(key_values, separators=(",", ":"))
    return base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=")


def decode_cursor(cursor: str, *, expected_len: int) -> list[Any]:
    """The sort-key values ``cursor`` holds; :class:`InvalidCursor` on anything malformed
    (a bad cursor is refused, never read as "start from the top")."""
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        values = json.loads(base64.urlsafe_b64decode(padded.encode()).decode())
    except Exception as exc:
        raise InvalidCursor(f"unreadable cursor: {cursor!r}") from exc
    if not isinstance(values, list) or len(values) != expected_len:
        raise InvalidCursor(f"cursor {cursor!r} does not match the expected key shape")
    return values
