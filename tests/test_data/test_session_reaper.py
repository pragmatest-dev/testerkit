"""Spine-derived session reaper scan — the stateless abandonment query.

``find_abandoned`` reads recency (max occurred_at) + the will (lease/grace/reason
off the SessionStarted json) from the events table and returns the sessions past
their lease + grace. No in-memory state — the same durable rows always yield the
same verdict, which is what makes daemon-down tolerance work.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import duckdb
import pyarrow as pa
import pytest

from testerkit.data import _duckdb_daemon as daemon
from testerkit.data._duckdb_daemon import _apply_batch, _ensure_schema
from testerkit.data._session_reaper import find_abandoned
from testerkit.data.events import TYPED_PAYLOAD_COLUMNS

_T0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)


def _conn() -> duckdb.DuckDBPyConnection:
    conn = duckdb.connect(":memory:")
    _ensure_schema(conn)
    return conn


def _put(conn, event_type: str, sid, t, payload: str = "{}", run_id: str | None = None) -> None:
    """Land one event through the daemon's write path (insert + derived state)."""
    cols: dict[str, pa.Array] = {
        "id": pa.array([str(uuid4())], pa.string()),
        "event_type": pa.array([event_type], pa.string()),
        "occurred_at": pa.array([t], pa.timestamp("us", tz="UTC")),
        "session_id": pa.array([str(sid)], pa.string()),
        "run_id": pa.array([run_id], pa.string()),
        "writer_key": pa.array(["w0"], pa.string()),
        "event_offset": pa.array([0], pa.int64()),
        "json": pa.array([payload], pa.string()),
    }
    for col in TYPED_PAYLOAD_COLUMNS:
        cols[col] = pa.array([None], pa.string())
    _apply_batch(conn, pa.table(cols))


def _started(
    conn, sid, t=_T0, *, lease: float = 900.0, grace: float = 300.0, reason: str = "abandoned"
) -> None:
    will = json.dumps(
        {"idle_lease_seconds": lease, "abandon_grace_seconds": grace, "abandon_reason": reason}
    )
    _put(conn, "session.started", sid, t, will)


def _activity(conn, sid, t) -> None:
    _put(conn, "measurement.recorded", sid, t)


def _ended(conn, sid, t) -> None:
    _put(conn, "session.ended", sid, t)


def test_open_session_past_lease_plus_grace_is_abandoned():
    conn = _conn()
    sid = uuid4()
    _started(conn, sid)  # lease 900 + grace 300 = 1200s window
    now = _T0 + timedelta(seconds=1500)
    assert find_abandoned(conn, now) == [(str(sid), "abandoned")]


def test_within_window_not_abandoned():
    conn = _conn()
    sid = uuid4()
    _started(conn, sid)
    now = _T0 + timedelta(seconds=1000)  # < 1200
    assert find_abandoned(conn, now) == []


def test_recent_activity_renews_the_lease():
    conn = _conn()
    sid = uuid4()
    _started(conn, sid)
    _activity(conn, sid, _T0 + timedelta(seconds=1400))  # a heartbeat
    now = _T0 + timedelta(seconds=1500)  # only 100s since the activity
    assert find_abandoned(conn, now) == []


def test_cleanly_ended_session_not_reaped():
    conn = _conn()
    sid = uuid4()
    _started(conn, sid)
    _ended(conn, sid, _T0 + timedelta(seconds=10))
    now = _T0 + timedelta(seconds=5000)
    assert find_abandoned(conn, now) == []


def test_will_lease_respected():
    conn = _conn()
    sid = uuid4()
    _started(conn, sid, lease=3600.0)  # patient interactive lease
    now = _T0 + timedelta(seconds=2000)  # past 1200 default but < 3600+300
    assert find_abandoned(conn, now) == []


def test_custom_abandon_reason_carried():
    conn = _conn()
    sid = uuid4()
    _started(conn, sid, reason="ci_timeout")
    now = _T0 + timedelta(seconds=2000)
    assert find_abandoned(conn, now) == [(str(sid), "ci_timeout")]


def test_missing_will_falls_back_to_floor():
    conn = _conn()
    sid = uuid4()
    _put(conn, "session.started", sid, _T0)  # no will fields → 900 + 300 floor
    assert find_abandoned(conn, _T0 + timedelta(seconds=1000)) == []
    assert find_abandoned(conn, _T0 + timedelta(seconds=1500)) == [(str(sid), "abandoned")]


def test_reaper_reads_only_open_sessions_never_the_events_table():
    """The scan is bounded by what is open: it must answer from ``open_sessions``
    alone, so dropping the events table (all history) cannot change the verdict."""
    conn = _conn()
    sid = uuid4()
    _started(conn, sid)
    conn.execute("DROP TABLE events")
    assert find_abandoned(conn, _T0 + timedelta(seconds=1500)) == [(str(sid), "abandoned")]


def test_ended_sessions_leave_the_open_set():
    conn = _conn()
    for _ in range(5):
        sid = uuid4()
        _started(conn, sid)
        _ended(conn, sid, _T0 + timedelta(seconds=5))
    assert conn.execute("SELECT count(*) FROM open_sessions").fetchone() == (0,)
    assert conn.execute("SELECT count(*) FROM sealed_sessions").fetchone() == (5,)


def test_late_started_after_ended_does_not_reopen_the_session():
    """File ingest can see ``session.ended`` before its ``session.started``."""
    conn = _conn()
    sid = uuid4()
    _ended(conn, sid, _T0 + timedelta(seconds=5))
    _started(conn, sid)
    assert find_abandoned(conn, _T0 + timedelta(seconds=5000)) == []


def test_unmaterialized_runs_set_is_maintained():
    conn = _conn()
    sid, run = uuid4(), str(uuid4())
    _put(conn, "run.started", sid, _T0, run_id=run)
    assert conn.execute("SELECT run_id FROM unmaterialized_runs").fetchall() == [(run,)]
    _put(conn, "run.materialized", sid, _T0, run_id=run)
    assert conn.execute("SELECT count(*) FROM unmaterialized_runs").fetchone() == (0,)


def test_materialized_before_started_is_not_reopened():
    conn = _conn()
    sid, run = uuid4(), str(uuid4())
    _put(conn, "run.materialized", sid, _T0, run_id=run)
    _put(conn, "run.started", sid, _T0, run_id=run)
    assert conn.execute("SELECT count(*) FROM unmaterialized_runs").fetchone() == (0,)


class TestTwoWritersEndOneSessionAtOnce:
    """``_apply_batch`` retries the derived state when another cursor's uncommitted seal of
    the same session makes its own insert a constraint violation."""

    def test_it_retries_and_succeeds(self, monkeypatch) -> None:
        conn = duckdb.connect()
        _ensure_schema(conn)
        real, calls = daemon._maintain_derived_state, []

        def fails_twice(cur, table):
            calls.append(1)
            if len(calls) < 3:
                raise duckdb.ConstraintException("duplicate key")
            real(cur, table)

        monkeypatch.setattr(daemon, "_maintain_derived_state", fails_twice)
        _ended(conn, uuid4(), _T0)
        assert len(calls) == 3
        assert conn.execute("SELECT count(*) FROM sealed_sessions").fetchone() == (1,)

    def test_a_violation_that_stays_is_raised(self, monkeypatch) -> None:
        conn = duckdb.connect()
        _ensure_schema(conn)
        monkeypatch.setattr(daemon, "time", SimpleNamespace(sleep=lambda seconds: None))

        def violates(cur, table):
            for _ in range(2):  # a real violation: the same primary key twice
                cur.execute("INSERT INTO sealed_sessions (session_id) VALUES ('s')")

        monkeypatch.setattr(daemon, "_maintain_derived_state", violates)
        with pytest.raises(duckdb.ConstraintException):
            _ended(conn, uuid4(), _T0)
