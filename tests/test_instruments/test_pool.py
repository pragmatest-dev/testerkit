"""Tests for InstrumentPool lifecycle management."""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime
from typing import cast
from uuid import UUID, uuid4

import pytest

from testerkit.data.event_log import EventLog
from testerkit.data.events import (
    InstrumentConnected,
    InstrumentDisconnected,
    InstrumentReleased,
    InstrumentReserved,
)
from testerkit.instruments.locks import (
    ResourceInUse,
    ResourceMeta,
    acquire_resource,
    lock_holder,
    release_resource,
)
from testerkit.instruments.pool import InstrumentPool
from testerkit.instruments.switch import RouteConflictError
from testerkit.models.instrument import InstrumentRecord
from testerkit.models.station import StationInstrumentConfig


class CollectingLog:
    def __init__(self) -> None:
        self.events: list = []

    def emit(self, event) -> None:
        self.events.append(event)


def _make_record(role: str = "dmm") -> InstrumentRecord:
    return InstrumentRecord(
        role=role,
        resource_name="",
        mocked=True,
    )


def _make_real_record(role: str = "dmm", resource: str = "GPIB::16::INSTR") -> InstrumentRecord:
    """Non-mocked record with a resource string — for lock behaviour tests."""
    return InstrumentRecord(
        role=role,
        resource_name=resource,
        mocked=False,
    )


@pytest.fixture(autouse=True)
def _redirect_lock_dir(tmp_path, monkeypatch):
    """Redirect TESTERKIT_HOME so lock files go to a temp dir, not the global store."""
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "testerkit_home"))


class TestAcquireRelease:
    def test_acquire_returns_proxy(self):
        log = CollectingLog()
        pool = InstrumentPool(
            session_id=uuid4(),
            event_log=cast(EventLog, log),
            channel_store=None,
            mock_all=True,
        )
        record = _make_record()
        inst = pool.acquire("dmm", record)

        assert "dmm" in pool.active
        assert inst is pool.active["dmm"]
        # InstrumentConnected event emitted
        connected = [e for e in log.events if isinstance(e, InstrumentConnected)]
        assert len(connected) == 1
        assert connected[0].instrument_role == "dmm"

    def test_release_disconnects(self):
        log = CollectingLog()
        pool = InstrumentPool(
            session_id=uuid4(),
            event_log=cast(EventLog, log),
            channel_store=None,
            mock_all=True,
        )
        pool.acquire("dmm", _make_record())
        pool.disconnect("dmm")

        assert "dmm" not in pool.active
        disconnected = [e for e in log.events if isinstance(e, InstrumentDisconnected)]
        assert len(disconnected) == 1
        assert disconnected[0].instrument_role == "dmm"

    def test_release_all_reverse_order(self):
        log = CollectingLog()
        pool = InstrumentPool(
            session_id=uuid4(),
            event_log=cast(EventLog, log),
            channel_store=None,
            mock_all=True,
        )
        pool.acquire("dmm", _make_record("dmm"))
        pool.acquire("psu", _make_record("psu"))
        pool.disconnect_all()

        assert len(pool.active) == 0
        disconnected = [e for e in log.events if isinstance(e, InstrumentDisconnected)]
        assert len(disconnected) == 2
        # Disconnected in reverse: psu first, then dmm
        assert disconnected[0].instrument_role == "psu"
        assert disconnected[1].instrument_role == "dmm"

    def test_release_nonexistent_noop(self):
        pool = InstrumentPool(
            session_id=uuid4(),
            event_log=None,
            channel_store=None,
        )
        pool.disconnect("nonexistent")  # should not raise


class TestMockAll:
    def test_mock_all_overrides_record(self):
        pool = InstrumentPool(
            session_id=uuid4(),
            event_log=None,
            channel_store=None,
            mock_all=True,
        )
        record = _make_record()
        record.mocked = False
        pool.acquire("dmm", record)
        assert record.mocked is True


class TestNoEventLog:
    def test_acquire_without_event_log(self):
        pool = InstrumentPool(
            session_id=uuid4(),
            event_log=None,
            channel_store=None,
            mock_all=True,
        )
        inst = pool.acquire("dmm", _make_record())
        assert inst is not None
        pool.disconnect_all()


class TestConnectReserveSplit:
    """Phase 2a: connect (no lock) is separate from reserve (lock)."""

    def test_connect_takes_no_lock(self, monkeypatch):
        """connect stores the driver in _records but holds no file lock."""
        monkeypatch.setattr(
            "testerkit.instruments.pool.load_and_connect", lambda *a, **kw: object()
        )
        monkeypatch.setattr(
            "testerkit.instruments.pool.verify_and_wrap", lambda driver, *a, **kw: driver
        )

        pool = InstrumentPool(session_id=uuid4(), event_log=None, channel_store=None)
        record = _make_real_record()
        pool.connect("dmm", record)

        assert "dmm" in pool._records
        assert "dmm" not in pool._locks

        pool2 = InstrumentPool(session_id=uuid4(), event_log=None, channel_store=None)
        pool2._records["dmm"] = _make_real_record()
        pool2.reserve("dmm")
        pool2.release_reservation("dmm")

    def test_connect_is_idempotent(self, monkeypatch):
        """A second connect call for the same role returns the cached driver."""
        call_count = 0

        def fake_connect(*a, **kw):
            nonlocal call_count
            call_count += 1
            return object()

        monkeypatch.setattr("testerkit.instruments.pool.load_and_connect", fake_connect)
        monkeypatch.setattr(
            "testerkit.instruments.pool.verify_and_wrap", lambda driver, *a, **kw: driver
        )

        pool = InstrumentPool(session_id=uuid4(), event_log=None, channel_store=None)
        record = _make_real_record()
        first = pool.connect("dmm", record)
        second = pool.connect("dmm", _make_real_record())

        assert first is second
        assert call_count == 1

    def test_reserve_acquires_lock(self):
        """reserve() takes the file lock; a second holder gets ResourceInUse."""
        pool1 = InstrumentPool(session_id=uuid4(), event_log=None, channel_store=None)
        pool1._records["dmm"] = _make_real_record()
        pool1.reserve("dmm")

        pool2 = InstrumentPool(session_id=uuid4(), event_log=None, channel_store=None)
        pool2._records["dmm"] = _make_real_record()
        with pytest.raises(ResourceInUse):
            pool2.reserve("dmm", timeout=0)

        pool1.release_reservation("dmm")

    def test_release_reservation_frees_lock(self):
        """release_reservation() drops the lock so another holder can acquire."""
        pool1 = InstrumentPool(session_id=uuid4(), event_log=None, channel_store=None)
        pool1._records["dmm"] = _make_real_record()
        pool1.reserve("dmm")
        pool1.release_reservation("dmm")

        pool2 = InstrumentPool(session_id=uuid4(), event_log=None, channel_store=None)
        pool2._records["dmm"] = _make_real_record()
        pool2.reserve("dmm")
        pool2.release_reservation("dmm")

    def test_release_reservation_noop_when_no_lock(self):
        """release_reservation() on an unreserved role is a silent no-op."""
        pool = InstrumentPool(session_id=uuid4(), event_log=None, channel_store=None)
        pool._records["dmm"] = _make_real_record()
        pool.release_reservation("dmm")

    def test_acquire_is_back_compat_attach_plus_reserve(self, monkeypatch):
        """acquire() = attach + reserve; a second holder cannot reserve."""
        monkeypatch.setattr(
            "testerkit.instruments.pool.load_and_connect", lambda *a, **kw: object()
        )
        monkeypatch.setattr(
            "testerkit.instruments.pool.verify_and_wrap", lambda driver, *a, **kw: driver
        )

        pool1 = InstrumentPool(session_id=uuid4(), event_log=None, channel_store=None)
        pool1.acquire("dmm", _make_real_record())

        pool2 = InstrumentPool(session_id=uuid4(), event_log=None, channel_store=None)
        pool2._records["dmm"] = _make_real_record()
        with pytest.raises(ResourceInUse):
            pool2.reserve("dmm", timeout=0)

        pool1.disconnect("dmm")

    def test_a_switch_held_elsewhere_is_refused_before_its_driver_opens(self, monkeypatch):
        opened: list[str] = []
        monkeypatch.setattr(
            "testerkit.instruments.pool.load_and_connect",
            lambda record, **kw: opened.append(record.role) or object(),
        )
        monkeypatch.setattr(
            "testerkit.instruments.pool.verify_and_wrap", lambda driver, *a, **kw: driver
        )

        def held_elsewhere(*args, **kwargs):
            raise RouteConflictError("another run owns a channel")

        monkeypatch.setattr("testerkit.instruments.pool.take_whole_switch", held_elsewhere)
        config = StationInstrumentConfig(type="switch", resource_name="GPIB::9::INSTR")
        record = InstrumentRecord(role="sw", resource_name="GPIB::9::INSTR")
        pool = InstrumentPool(session_id=uuid4(), event_log=None, channel_store=None)

        with pytest.raises(RouteConflictError):
            pool.acquire("sw", record, config)

        assert opened == []
        assert not pool.holds_reservation("sw") and not pool._locks

    def test_reentrant_reserve_refcounted(self):
        """Same holder re-acquiring is refcounted; lock held until all releases."""
        sid = uuid4()
        pool = InstrumentPool(session_id=sid, event_log=None, channel_store=None)
        pool._records["dmm"] = _make_real_record()

        pool.reserve("dmm")
        pool.reserve("dmm")

        pool.release_reservation("dmm")

        pool2 = InstrumentPool(session_id=uuid4(), event_log=None, channel_store=None)
        pool2._records["dmm"] = _make_real_record()
        with pytest.raises(ResourceInUse):
            pool2.reserve("dmm", timeout=0)

        pool.release_reservation("dmm")

        pool2.reserve("dmm")
        pool2.release_reservation("dmm")

    def test_release_drains_all_reservations(self, monkeypatch):
        """release() frees all outstanding reservations so another holder can acquire."""
        monkeypatch.setattr(
            "testerkit.instruments.pool.load_and_connect", lambda *a, **kw: object()
        )
        monkeypatch.setattr(
            "testerkit.instruments.pool.verify_and_wrap", lambda driver, *a, **kw: driver
        )

        sid = uuid4()
        pool = InstrumentPool(session_id=sid, event_log=None, channel_store=None)
        pool.connect("dmm", _make_real_record())
        pool.reserve("dmm")
        pool.reserve("dmm")

        pool.disconnect("dmm")

        pool2 = InstrumentPool(session_id=uuid4(), event_log=None, channel_store=None)
        pool2._records["dmm"] = _make_real_record()
        pool2.reserve("dmm")
        pool2.release_reservation("dmm")

    def test_reserve_noop_for_mocked_record(self):
        """reserve() is a no-op when the record is mocked (no real resource to lock)."""
        pool = InstrumentPool(session_id=uuid4(), event_log=None, channel_store=None, mock_all=True)
        pool.acquire("dmm", _make_record())
        pool.reserve("dmm")
        assert "dmm" not in pool._locks
        pool.disconnect("dmm")


class TestReservationEvents:
    """Phase 3: InstrumentReserved / InstrumentReleased emission."""

    def test_reserve_emits_instrument_reserved(self):
        """reserve() emits exactly one InstrumentReserved with waited_seconds >= 0."""
        log = CollectingLog()
        pool = InstrumentPool(
            session_id=uuid4(),
            event_log=cast(EventLog, log),
            channel_store=None,
        )
        pool._records["dmm"] = _make_real_record()
        pool.reserve("dmm")

        reserved = [e for e in log.events if isinstance(e, InstrumentReserved)]
        assert len(reserved) == 1
        ev = reserved[0]
        assert ev.instrument_role == "dmm"
        assert ev.resource_name == "GPIB::16::INSTR"
        assert ev.waited_seconds >= 0.0

        pool.release_reservation("dmm")

    def test_release_reservation_emits_instrument_released(self):
        """release_reservation() emits exactly one InstrumentReleased."""
        log = CollectingLog()
        pool = InstrumentPool(
            session_id=uuid4(),
            event_log=cast(EventLog, log),
            channel_store=None,
        )
        pool._records["dmm"] = _make_real_record()
        pool.reserve("dmm")
        pool.release_reservation("dmm")

        released = [e for e in log.events if isinstance(e, InstrumentReleased)]
        assert len(released) == 1
        ev = released[0]
        assert ev.instrument_role == "dmm"
        assert ev.resource_name == "GPIB::16::INSTR"

    def test_reserve_run_id_none_on_no_run_path(self):
        """run_id is None on events when no run is active (interactive/bench path)."""
        log = CollectingLog()
        pool = InstrumentPool(
            session_id=uuid4(),
            event_log=cast(EventLog, log),
            channel_store=None,
            run_id=None,
        )
        pool._records["dmm"] = _make_real_record()
        pool.reserve("dmm")
        pool.release_reservation("dmm")

        reserved = [e for e in log.events if isinstance(e, InstrumentReserved)]
        released = [e for e in log.events if isinstance(e, InstrumentReleased)]
        assert reserved[0].run_id is None
        assert released[0].run_id is None

    def test_reserve_emits_events_for_mocked_record(self):
        """reserve() on a mocked or resource-less role emits reservation events with no wait."""
        log = CollectingLog()
        pool = InstrumentPool(
            session_id=uuid4(),
            event_log=cast(EventLog, log),
            channel_store=None,
            mock_all=True,
        )
        pool._records["dmm"] = _make_record()
        pool.reserve("dmm")
        pool.release_reservation("dmm")

        reserved = [e for e in log.events if isinstance(e, InstrumentReserved)]
        released = [e for e in log.events if isinstance(e, InstrumentReleased)]
        assert len(reserved) == 1
        assert reserved[0].waited_seconds == 0.0
        assert len(released) == 1
        assert "dmm" not in pool._locks

        pool.disconnect("dmm")


def test_a_holder_note_names_the_run_also_when_reserved_before_it_opened() -> None:
    resource, session = f"D-{uuid4()}::1", uuid4()
    pool = InstrumentPool(session_id=session, event_log=None, channel_store=None)
    pool.note_record("psu", _make_real_record("psu", resource))
    pool.reserve("psu")
    try:
        before = lock_holder(resource)
        run_id = uuid4()
        pool.bind_run(run_id)
        after = lock_holder(resource)
    finally:
        pool.release_reservation("psu")
    assert before is not None and after is not None
    assert (before.run_id, after.run_id) == ("", str(run_id))
    assert after.acquired_at == before.acquired_at
    # The next run of the same session is not taken for this one.
    following = InstrumentPool(session_id=session, event_log=None, channel_store=None)
    following.note_record("psu", _make_real_record("psu", resource))
    following.reserve("psu")
    note = lock_holder(resource)
    following.release_reservation("psu")
    assert note is not None and note.run_id == ""


def test_who_a_step_waits_for_is_named_also_when_another_waiter_gets_it_first() -> None:
    """The other run waits already when the instrument is let go: for a moment it holds the
    turn but has written no note yet."""
    resource = f"D-{uuid4()}::1"
    first, second, mine = uuid4(), uuid4(), uuid4()

    def meta(session: UUID, run_id: str) -> ResourceMeta:
        return ResourceMeta(
            pid=1,
            session_id=session,
            station_definition="x",
            role="psu",
            acquired_at=datetime.now(UTC),
            run_id=run_id,
        )

    before = acquire_resource(resource, meta(first, "first"))
    taken, done = threading.Event(), threading.Event()

    def other_run() -> None:
        lock = acquire_resource(resource, meta(second, "second"), timeout=-1)
        taken.set()
        done.wait(10)
        release_resource(resource, lock)

    waiter = threading.Thread(target=other_run, daemon=True)
    waiter.start()
    time.sleep(0.2)  # it waits in turn
    pool = InstrumentPool(session_id=mine, event_log=None, channel_store=None)
    pool.note_record("psu", _make_real_record("psu", resource))
    told: list[tuple[str, str]] = []

    def on_wait(role: str, refusal: Exception) -> None:
        holder = getattr(refusal, "holder", None)
        told.append((role, holder.run_id if holder is not None else "unknown"))
        done.set()

    release_resource(resource, before)
    held = pool.reserve_all(["psu"], on_wait=on_wait)
    pool.release_all(held)
    waiter.join(10)
    assert taken.is_set()
    assert told == [("psu", "second")]
