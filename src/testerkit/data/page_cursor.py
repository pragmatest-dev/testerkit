"""The ``cursor`` of a list that is answered in pages, newest first (Y218 (182)).

A cursor names the last entry of a page, the list and the filters it was answered for. The next
page is what is older than that entry, so entries that are added while a caller reads the pages
neither repeat nor push one out. Events and sessions are ordered by their number, which grows
with each one that arrives; runs and files by their time, then their id.
"""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from testerkit.data.models import ensure_utc

CursorKey = tuple[str | None, str | int]

# The lists whose entries are ordered by a number alone.
_NUMBERED = frozenset({"events", "sessions"})

NOT_A_CURSOR = "Not the `next_cursor` of an earlier answer of this list"
OTHER_FILTERS = (
    "This `next_cursor` was given for other filters: send the same ones as for the answer "
    "that gave it"
)


class CursorError(ValueError):
    """A cursor that the list cannot continue from."""


def _mark(filters: Mapping[str, Any]) -> str:
    """A short print of the filters that are given; an empty one counts as not given."""
    given = {name: value for name, value in filters.items() if value not in (None, "")}
    text = json.dumps(given, sort_keys=True, default=str)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def encode_cursor(
    kind: str, filters: Mapping[str, Any], at: datetime | None, key: str | int
) -> str:
    """The cursor after the entry of list *kind* with the time *at* and the key *key*, in the
    answer for *filters*."""
    time = ensure_utc(at).isoformat() if at is not None else None
    text = json.dumps([kind, _mark(filters), time, key])
    return base64.urlsafe_b64encode(text.encode()).decode()


def read_cursor(kind: str, cursor: str) -> tuple[str, CursorKey]:
    """The filters' print, and the time and key, that *cursor* of list *kind* names.

    Raises:
        CursorError: *cursor* is no cursor of that list.
    """
    try:
        found, mark, time, key = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        if found != kind or not isinstance(mark, str):
            raise ValueError
        if kind in _NUMBERED:
            # ``bool`` is an ``int``, and the store compares a 64-bit number.
            if type(key) is not int or not 0 <= key < 2**63 or time is not None:
                raise ValueError
        elif not isinstance(key, str) or (
            # Only the form that encode_cursor writes: the store reads fewer forms than Python.
            time is not None and datetime.fromisoformat(time).isoformat() != time
        ):
            raise ValueError
    except (TypeError, ValueError):
        raise CursorError(NOT_A_CURSOR) from None
    return mark, (time, key)


def decode_cursor(kind: str, cursor: str, filters: Mapping[str, Any]) -> CursorKey:
    """The entry after which *cursor* continues the answer for *filters*.

    Raises:
        CursorError: *cursor* is no cursor of that list, or was given for other filters.
    """
    mark, after = read_cursor(kind, cursor)
    if mark != _mark(filters):
        raise CursorError(OTHER_FILTERS)
    return after
