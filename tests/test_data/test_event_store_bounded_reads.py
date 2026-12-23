"""Event reads in clients are filtered and limited, never whole-table (scaling).

No daemon: ``_flight_query`` is replaced so the test asserts on the SQL the
client asks for, not on timing.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from testerkit.data.event_store import EventStore


class _NoDrain:
    def drain(self) -> None:
        return None


def _store_capturing_sql() -> tuple[EventStore, list[str]]:
    store = EventStore.__new__(EventStore)
    store._event_logs = {}
    store._put_stream = _NoDrain()  # type: ignore[assignment]
    sqls: list[str] = []

    def _fake(sql: str, *a: Any, **k: Any) -> list:
        sqls.append(sql)
        return []

    store._flight_query = _fake  # type: ignore[method-assign]
    return store, sqls


def test_sessions_limit_is_pushed_into_sql() -> None:
    store, sqls = _store_capturing_sql()
    store.sessions(limit=10)
    assert "event_type = 'session.started'" in sqls[-1]
    assert "LIMIT 10" in sqls[-1]


def test_sessions_can_be_looked_up_by_id() -> None:
    store, sqls = _store_capturing_sql()
    sid = uuid4()
    store.sessions(session_id=sid, limit=1)
    assert f"session_id = '{sid}'" in sqls[-1]
    assert "LIMIT 1" in sqls[-1]


def test_events_filter_by_id_prefix_in_sql() -> None:
    store, sqls = _store_capturing_sql()
    store.events(run_id_prefix="abc12345")
    store.events(session_id_prefix="abc12345")
    assert "starts_with(run_id, 'abc12345')" in sqls[0]
    assert "starts_with(session_id, 'abc12345')" in sqls[1]


def test_export_reads_events_by_id_prefix_not_the_whole_store(monkeypatch, tmp_path) -> None:
    """``testerkit export`` asks the store for the id, never ``events()`` unfiltered."""
    from testerkit.cli import runs

    calls: list[dict[str, Any]] = []

    class _FakeStore:
        def __init__(self, **_: Any) -> None:
            pass

        def __enter__(self) -> _FakeStore:
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def events(self, **kw: Any) -> list[dict]:
            calls.append(kw)
            if kw.get("session_id_prefix"):
                return [{"session_id": "abc1", "writer_key": "w", "event_offset": 1}]
            return []

    monkeypatch.setattr("testerkit.data.event_store.EventStore", _FakeStore)

    events, col = runs._read_events_by_id("abc1", str(tmp_path))

    assert col == "session_id"
    assert len(events) == 1
    assert calls and all(
        c.get("run_id_prefix") == "abc1" or c.get("session_id_prefix") == "abc1" for c in calls
    )
