"""Tests for EventStore — storage-agnostic event API."""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Generator
from uuid import uuid4

import pytest

from testerkit.data._flight_errors import FlightTransientError
from testerkit.data.event_store import EventStore
from testerkit.data.events import FileStarted, SessionStarted
from tests.polling import wait_until


@pytest.fixture(scope="module")
def store() -> Generator[EventStore]:
    s = EventStore()
    yield s
    s.close()


def _make_session_started(session_id, station_definition="test-station"):
    return SessionStarted(
        session_id=session_id,
        station_definition=station_definition,
        station_name="Test",
        session_type="test",
        pid=os.getpid(),
    )


class TestEmitAndQuery:
    def test_emit_and_query(self, store: EventStore):
        sid = uuid4()
        event = _make_session_started(sid)
        store.emit(event)
        results = store.events(session_id=sid)
        assert len(results) == 1
        assert results[0]["event_type"] == "session.started"

    def test_query_by_event_type(self, store: EventStore):
        sid = uuid4()
        event = _make_session_started(sid)
        store.emit(event)
        results = store.events(session_id=sid, event_type="session.started")
        assert len(results) == 1
        results = store.events(session_id=sid, event_type="instrument.set")
        assert len(results) == 0

    def test_cross_session_query(self, store: EventStore):
        s1 = uuid4()
        s2 = uuid4()
        store.emit(_make_session_started(s1, "station-a"))
        store.emit(_make_session_started(s2, "station-b"))
        r1 = store.events(session_id=s1)
        r2 = store.events(session_id=s2)
        assert len(r1) == 1
        assert len(r2) == 1

    def test_sessions_returns_session_started(self, store: EventStore):
        sid = uuid4()
        store.emit(_make_session_started(sid))
        sessions = store.events(session_id=sid, event_type="session.started")
        assert len(sessions) == 1
        assert sessions[0]["station_definition"] == "test-station"

    def test_role_filter_pushdown_matches_three_branches(self, store: EventStore):
        """``role=`` pushes into SQL as ``role OR instrument_role OR channel_id LIKE``.

        Each of the three branches in :func:`event_matches_role` is
        exercised by a different event class; the query must return
        all three. Events with no role linkage are excluded.
        """
        from testerkit.data.events import (
            ChannelStarted,
            InstrumentConnected,
            InstrumentSet,
        )

        sid = uuid4()
        # Branch 1: instrument_role= matches on ``instrument_role`` (InstrumentConnected)
        store.emit(
            InstrumentConnected(
                session_id=sid,
                instrument_role="dmm",
                definition="dmm_a",
                resource_name="GPIB::1",
            )
        )
        # Branch 2: instrument_role= matches on ``instrument_role`` (InstrumentSet)
        store.emit(
            InstrumentSet(
                session_id=sid,
                instrument_role="dmm",
                channel_id="dmm.range",
                attribute="range",
                value=10.0,
            )
        )
        # Branch 3: instrument_role= matches via channel_id LIKE 'dmm.%' (ChannelStarted
        # uses ``instrument_role`` too, so use a no-instrument-role variant
        # to prove the prefix branch independently).
        store.emit(ChannelStarted(session_id=sid, channel_id="dmm.ch1", unit="V"))
        # Negative: an instrument_role= filter must not match unrelated events
        store.emit(_make_session_started(sid))

        results = store.events(session_id=sid, instrument_role="dmm")
        assert len(results) == 3
        kinds = {r["event_type"] for r in results}
        assert kinds == {
            "instrument.connected",
            "instrument.set",
            "channel.started",
        }


class TestSubscriptions:
    def test_on_event_replays_existing(self, store: EventStore):
        sid = uuid4()
        store.emit(_make_session_started(sid))
        # Verify the event landed before subscribing
        sanity = store.events(session_id=sid)
        assert len(sanity) == 1, f"sanity check failed: {sanity}"
        received = []
        unsub = store.on_event(lambda e: received.append(e), session_id=sid)
        # Replay runs in a background thread; poll briefly for the
        # callback to fire.
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and len(received) == 0:
            time.sleep(0.05)
        assert len(received) == 1
        unsub()

    def test_no_replay_fails_the_subscribe_when_its_cursor_cannot_be_read(
        self, store: EventStore, monkeypatch: pytest.MonkeyPatch
    ):
        """Without the cursor "future events only" would stream the whole log."""

        def cursor_fails(sql: str, *args, **kwargs):
            raise FlightTransientError("the events daemon is down")

        monkeypatch.setattr(store, "_flight_query", cursor_fails)
        with pytest.raises(FlightTransientError):
            store.on_event(lambda e: None, replay="none")

    def test_on_event_receives_new(self, store: EventStore):
        sid = uuid4()
        received = []
        unsub = store.on_event(lambda e: received.append(e), session_id=sid)
        store.emit(_make_session_started(sid))
        assert len(received) == 1
        assert received[0]["event_type"] == "session.started"
        unsub()

    def test_unsubscribe_stops_delivery(self, store: EventStore):
        sid = uuid4()
        received = []
        unsub = store.on_event(lambda e: received.append(e), session_id=sid)
        unsub()
        store.emit(_make_session_started(sid))
        assert len(received) == 0

    def test_a_subscriber_removed_during_delivery_is_not_called(self, store: EventStore):
        sid = uuid4()
        received = []
        unsubscribes = []
        first = store.on_event(lambda e: unsubscribes.pop()(), session_id=sid, replay="none")
        unsubscribes.append(store.on_event(received.append, session_id=sid, replay="none"))
        store.emit(_make_session_started(sid))
        assert received == []
        first()

    def test_on_event_filters_by_type(self, store: EventStore):
        sid = uuid4()
        received = []
        unsub = store.on_event(
            lambda e: received.append(e),
            event_type="instrument.set",
            session_id=sid,
        )
        store.emit(_make_session_started(sid))
        assert len(received) == 0
        unsub()

    def test_on_event_filters_by_run_id(self, store: EventStore):
        """run_id filter: only events with matching run_id reach the subscriber.

        Live `/live/{run_id}` pages rely on this so operators only see
        streams from the run they navigated to.
        """
        sid = uuid4()
        my_run = uuid4()
        other_run = uuid4()
        received = []
        unsub = store.on_event(
            lambda e: received.append(e),
            event_type="file.started",
            run_id=my_run,
            replay="none",  # only count live events for clarity
        )
        try:
            # Same session, different runs — only ``my_run`` should land
            store.emit(
                FileStarted(
                    session_id=sid,
                    run_id=other_run,
                    file_id=uuid4(),
                    name="other",
                    format="raw",
                )
            )
            store.emit(
                FileStarted(
                    session_id=sid,
                    run_id=my_run,
                    file_id=uuid4(),
                    name="mine",
                    format="raw",
                )
            )
            store.emit(
                FileStarted(
                    session_id=sid,
                    run_id=other_run,
                    file_id=uuid4(),
                    name="other2",
                    format="raw",
                )
            )

            # Drain — give the in-process dispatcher a tick
            time.sleep(0.05)

            assert len(received) == 1
            assert received[0]["name"] == "mine"
            assert received[0]["run_id"] == str(my_run)
        finally:
            unsub()

    def test_events_query_filters_by_run_id(self, store: EventStore):
        """``events(run_id=...)`` returns only that run's events."""
        sid = uuid4()
        my_run = uuid4()
        other_run = uuid4()
        store.emit(
            FileStarted(
                session_id=sid,
                run_id=my_run,
                file_id=uuid4(),
                name="mine_query",
                format="raw",
            )
        )
        store.emit(
            FileStarted(
                session_id=sid,
                run_id=other_run,
                file_id=uuid4(),
                name="other_query",
                format="raw",
            )
        )
        store.flush()

        rows = store.events(event_type="file.started", run_id=my_run)
        names = {r.get("name") for r in rows}
        assert "mine_query" in names
        assert "other_query" not in names


class TestGetEventLog:
    def test_get_event_log_creates_log(self, store: EventStore):
        sid = uuid4()
        log = store.get_event_log(sid)
        assert log.session_id == sid

    def test_get_event_log_same_session(self, store: EventStore):
        sid = uuid4()
        log1 = store.get_event_log(sid)
        log2 = store.get_event_log(sid)
        assert log1 is log2


class TestClose:
    def test_close_cleans_up(self):
        store = EventStore()
        sid = uuid4()
        store.emit(_make_session_started(sid))
        store.on_event(lambda _: None, session_id=sid)
        store.close()
        assert len(store._event_logs) == 0
        assert len(store._subscriptions) == 0


class TestWatcherLifetime:
    """The cross-process watcher runs only while someone is subscribed."""

    def test_the_watcher_stops_with_the_last_subscriber_and_restarts_for_the_next(
        self, store: EventStore
    ):
        sid = uuid4()
        first = store.on_event(lambda _: None, session_id=sid, replay="none")
        watcher = store._watcher
        assert watcher is not None and watcher.thread is not None
        second = store.on_event(lambda _: None, session_id=sid, replay="none")
        first()
        assert store._watcher is watcher, "another subscriber is still listening"
        second()
        assert store._watcher is None
        watcher.thread.join(timeout=5)
        assert not watcher.thread.is_alive(), "the held-open stream is cancelled, not left running"

        received: list[dict] = []
        third = store.on_event(received.append, session_id=sid, replay="none")
        try:
            assert store._watcher is not None and store._watcher is not watcher
            store.emit(_make_session_started(sid))
            store.flush()
            wait_until(lambda: received or None, timeout=10, what="a later subscriber's event")
        finally:
            third()


class TestLatestRowsWindow:
    """The latest-N read looks at the top of the ``event_number`` range first and widens
    only while that window holds too few matches."""

    @staticmethod
    def _store(matching: set[int], newest: int):
        seen: list[str] = []

        def query(sql: str) -> list[dict]:
            seen.append(sql)
            if "max(event_number)" in sql:
                return [{"n": newest}]
            floor = (
                int(sql.split("event_number > ")[1].split()[0]) if "event_number >" in sql else 0
            )
            return [{"event_number": n} for n in sorted(matching) if n > floor]

        store = EventStore.__new__(EventStore)
        store._flight_query = query  # type: ignore[method-assign]
        return store, seen

    def test_recent_matches_are_found_in_the_first_window(self):
        store, seen = self._store(set(range(99_000, 100_001)), newest=100_000)
        rows = store._latest_rows("event_number", [], 100)
        assert len(rows) >= 100
        assert len(seen) == 2  # max(event_number), then one windowed query

    def test_window_widens_until_enough_matches(self):
        store, seen = self._store({10, 20, 30}, newest=1_000_000)
        rows = store._latest_rows("event_number", ["event_type = 'x'"], 3)
        assert len(rows) == 3
        assert len(seen) > 2

    def test_small_log_is_read_whole(self):
        store, seen = self._store({1, 2}, newest=2)
        assert len(store._latest_rows("event_number", [], 100)) == 2
        assert "event_number >" not in seen[-1]


def test_a_flush_the_daemon_never_confirms_is_logged(monkeypatch, caplog) -> None:
    """A process that attaches to a session relies on ``flush``: the session's owner seals it
    afterwards, so a drain that failed must not pass silently."""
    store = EventStore()
    try:

        def fails() -> None:
            raise OSError("daemon gone")

        monkeypatch.setattr(store._put_stream, "drain", fails)
        with caplog.at_level(logging.WARNING, logger="testerkit.data.event_store"):
            store.flush()
        assert "did not acknowledge 0 event(s) (daemon gone)" in caplog.text
    finally:
        store.close()
