"""The cursor of a list answered in pages (Y218 (182))."""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime

import duckdb
import pytest

from testerkit.data._sql_helpers import older_than
from testerkit.data.page_cursor import CursorError, decode_cursor, encode_cursor


def _made_up(*parts: object) -> str:
    return base64.urlsafe_b64encode(json.dumps(list(parts)).encode()).decode()


def test_a_cursor_names_the_time_and_key_of_an_entry() -> None:
    at = datetime(2026, 3, 1, 12, 0, 0, 123456, tzinfo=UTC)
    filters = {"role": "dmm", "since": None}
    cursor = encode_cursor("runs", filters, at, "r1")
    assert decode_cursor("runs", cursor, {"role": "dmm", "since": ""}) == (at.isoformat(), "r1")
    assert decode_cursor("events", encode_cursor("events", {}, None, 7), {}) == (None, 7)


def test_a_cursor_of_other_filters_is_refused() -> None:
    cursor = encode_cursor("runs", {"outcome": "failed"}, None, "r1")
    with pytest.raises(CursorError, match="other filters"):
        decode_cursor("runs", cursor, {"outcome": "passed"})


@pytest.mark.parametrize(
    ("kind", "text"),
    [
        ("runs", "abc"),
        ("runs", encode_cursor("files", {}, None, "file://x")),
        ("events", _made_up("events", "x", None, "seven")),
        ("events", _made_up("events", "x", None, True)),
        ("events", _made_up("events", "x", None, 2**70)),
        ("runs", _made_up("runs", "x", "20260101", "r1")),
    ],
)
def test_a_cursor_of_another_list_or_a_made_up_one_is_refused(kind: str, text: str) -> None:
    with pytest.raises(CursorError, match="Not the `next_cursor`"):
        decode_cursor(kind, text, {})


def test_equal_and_empty_times_are_each_on_one_page() -> None:
    """The store's own reading of the order and of what is older."""
    rows = [("2026-01-02", "b"), ("2026-01-02", "a"), ("2026-01-01", "c"), (None, "e"), (None, "d")]
    with duckdb.connect() as conn:
        conn.execute("CREATE TABLE list (t TIMESTAMPTZ, k VARCHAR)")
        conn.executemany("INSERT INTO list VALUES (?, ?)", rows)
        read: list[str] = []
        where = ""
        for _ in rows:
            found = conn.execute(
                f"SELECT CAST(t AS VARCHAR), k FROM list {where} "
                "ORDER BY t DESC NULLS LAST, k DESC LIMIT 1"
            ).fetchone()
            assert found is not None
            read.append(found[1])
            where = f"WHERE {older_than('t', 'k', found[0], found[1])}"
    assert read == ["b", "a", "c", "e", "d"]
