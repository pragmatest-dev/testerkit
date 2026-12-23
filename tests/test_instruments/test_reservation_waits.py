"""Instrument reservation waits: shared per session, interruptible, ordered by resource."""

from __future__ import annotations

import os
import signal
import threading
import time
import uuid
from datetime import UTC, datetime
from multiprocessing.connection import Client

import pytest

from testerkit.instruments import locks
from testerkit.instruments import pool as pool_module
from testerkit.instruments.locks import (
    ReservationError,
    ResourceInUse,
    ResourceMeta,
    acquire_resource,
    release_resource,
)
from testerkit.instruments.pool import InstrumentPool
from testerkit.instruments.server import (
    _RESERVE,
    InstrumentServer,
    RemoteInstrumentProxy,
    ReserveRequest,
)
from testerkit.models.instrument import InstrumentRecord

# Unique per process: a served resource now holds the machine's lock file, which a test in
# another worker must not meet.
RES = f"TCPIP::{uuid.uuid4().hex}::INSTR"


class FakeDriver:
    def disconnect(self) -> None:
        pass

    def read(self) -> float:
        return 1.0


def _meta(role: str, sid: uuid.UUID, pid: int | None = None) -> ResourceMeta:
    return ResourceMeta(
        pid=os.getpid() if pid is None else pid,
        session_id=sid,
        station_definition="s",
        role=role,
        acquired_at=datetime.now(UTC),
    )


@pytest.fixture
def two_role_server():
    server = InstrumentServer(
        {"dmm": FakeDriver(), "scope": FakeDriver()},
        resources={"dmm": RES, "scope": RES},
    )
    server.start()
    yield server
    server.stop(force=True)


def _record_grants(server: InstrumentServer) -> list[int]:
    """The connections a lease is granted to from now on."""
    grants: list[int] = []
    real = server._grant_lease

    def grant(resource_key, conn_id, owner, refcount):
        grants.append(conn_id)
        real(resource_key, conn_id, owner, refcount)

    server._grant_lease = grant  # type: ignore[method-assign]
    return grants


def _interrupt_after(seconds: float):
    """Raise KeyboardInterrupt in the main thread after *seconds* (the operator's Stop)."""

    def _raise(_signum, _frame):
        raise KeyboardInterrupt

    previous = signal.signal(signal.SIGALRM, _raise)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    return previous


def _clear_interrupt(previous) -> None:
    signal.setitimer(signal.ITIMER_REAL, 0)
    signal.signal(signal.SIGALRM, previous)


class TestSharedReservation:
    def test_server_two_roles_one_resource_share_the_lease(self, two_role_server):
        sid = uuid.uuid4()
        dmm = RemoteInstrumentProxy(two_role_server.address, "dmm")
        scope = RemoteInstrumentProxy(two_role_server.address, "scope")
        dmm.reserve(0, holder=_meta("dmm", sid))
        scope.reserve(0, holder=_meta("scope", sid))  # same session: shares, no refusal
        assert scope.read() == 1.0  # and may use the instrument
        dmm.release_reservation()
        # one share still held: another session is still refused
        other = RemoteInstrumentProxy(two_role_server.address, "dmm")
        with pytest.raises(ResourceInUse):
            other.reserve(0, holder=_meta("dmm", uuid.uuid4()))
        scope.release_reservation()
        other.reserve(0, holder=_meta("dmm", uuid.uuid4()))
        other.release_reservation()

    def test_server_other_process_still_contends(self, two_role_server):
        sid = uuid.uuid4()
        dmm = RemoteInstrumentProxy(two_role_server.address, "dmm")
        scope = RemoteInstrumentProxy(two_role_server.address, "scope")
        dmm.reserve(0, holder=_meta("dmm", sid))
        with pytest.raises(ResourceInUse):
            scope.reserve(0, holder=_meta("scope", sid, pid=os.getpid() + 1))

    def test_server_disconnect_drops_only_that_connections_share(self, two_role_server):
        sid = uuid.uuid4()
        dmm = RemoteInstrumentProxy(two_role_server.address, "dmm")
        scope = RemoteInstrumentProxy(two_role_server.address, "scope")
        dmm.reserve(0, holder=_meta("dmm", sid))
        scope.reserve(0, holder=_meta("scope", sid))
        scope.disconnect()
        other = RemoteInstrumentProxy(two_role_server.address, "dmm")
        with pytest.raises(ResourceInUse):
            other.reserve(0, holder=_meta("dmm", uuid.uuid4()))
        dmm.disconnect()
        time.sleep(0.2)
        other.reserve(0, holder=_meta("dmm", uuid.uuid4()))

    def test_file_lock_two_roles_one_resource_share(self, tmp_path, monkeypatch):
        monkeypatch.setattr(locks, "_lock_dir", lambda: tmp_path)
        sid = uuid.uuid4()
        first = acquire_resource(RES, _meta("dmm", sid), timeout=0)
        second = acquire_resource(RES, _meta("scope", sid), timeout=0)
        assert first is second
        release_resource(RES, first)
        with pytest.raises(ResourceInUse):  # one share left
            acquire_resource(RES, _meta("dmm", uuid.uuid4(), pid=os.getpid() + 1), timeout=0)
        release_resource(RES, second)
        other = acquire_resource(RES, _meta("dmm", uuid.uuid4(), pid=os.getpid() + 1), timeout=0)
        release_resource(RES, other)


class TestExtraRelease:
    def test_an_extra_release_leaves_the_other_roles_share_held(self, two_role_server):
        sid = uuid.uuid4()
        dmm = RemoteInstrumentProxy(two_role_server.address, "dmm")
        scope = RemoteInstrumentProxy(two_role_server.address, "scope")
        dmm.reserve(0, holder=_meta("dmm", sid))
        scope.reserve(0, holder=_meta("scope", sid))
        dmm.release_reservation()
        dmm.release_reservation()  # one more than it took
        other = RemoteInstrumentProxy(two_role_server.address, "dmm")
        with pytest.raises(ResourceInUse):  # scope still holds its share
            other.reserve(0, holder=_meta("dmm", uuid.uuid4()))

    def test_a_disconnect_does_not_delete_a_lease_now_held_by_another_session(
        self, two_role_server
    ):
        mine, theirs = uuid.uuid4(), uuid.uuid4()
        scope = RemoteInstrumentProxy(two_role_server.address, "scope")
        scope.reserve(0, holder=_meta("scope", mine))
        ((_, conn_id),) = two_role_server._lease_counts
        scope.release_reservation()
        other = RemoteInstrumentProxy(two_role_server.address, "dmm")
        other.reserve(0, holder=_meta("dmm", theirs))
        # A stale share count of the first connection survives (as an unbalanced release
        # sequence could leave it); its disconnect must not touch the other session's lease.
        two_role_server._lease_counts[(RES, conn_id)] = 1
        two_role_server._release_all_leases(conn_id)
        assert RES in two_role_server._leases


class TestGrantTime:
    def test_the_holder_note_says_when_the_lock_was_granted(self, tmp_path, monkeypatch):
        monkeypatch.setattr(locks, "_lock_dir", lambda: tmp_path)
        asked = datetime(2020, 1, 1, tzinfo=UTC)  # when the wait began
        meta = _meta("dmm", uuid.uuid4()).model_copy(update={"acquired_at": asked})
        lock = acquire_resource(RES, meta, timeout=0)
        try:
            holder = locks.lock_holder(RES)
            assert holder is not None
            assert holder.acquired_at > asked
        finally:
            release_resource(RES, lock)


class TestReservationFailures:
    """Failures other than ResourceInUse reach the step as one specific error."""

    @pytest.mark.parametrize("failure", [RuntimeError("gate held"), EOFError(), BrokenPipeError()])
    def test_a_served_reserve_that_fails_is_a_reservation_error(self, failure, monkeypatch):
        pool = InstrumentPool(session_id=uuid.uuid4(), event_log=None, channel_store=None)
        pool._records["dmm"] = InstrumentRecord(role="dmm", resource_name=RES, mocked=False)

        class Proxy:
            def reserve(self, timeout, holder=None):
                raise failure

        pool._remote_proxies["dmm"] = Proxy()
        monkeypatch.setattr(pool_module, "served_roles", lambda: frozenset({"dmm"}))
        with pytest.raises(ReservationError):
            pool.reserve("dmm", -1)

    def test_filelocks_deadlock_error_is_a_reservation_error(self, tmp_path, monkeypatch):
        monkeypatch.setattr(locks, "_lock_dir", lambda: tmp_path)

        class Deadlocked:
            is_locked = False

            def __init__(self, *args, **kwargs):
                pass

            def acquire(self, timeout):
                raise RuntimeError("Deadlock: lock already held by this thread")

            def release(self, force=False):
                pass

        monkeypatch.setattr(locks, "FileLock", Deadlocked)
        with pytest.raises(ReservationError):
            acquire_resource(RES, _meta("dmm", uuid.uuid4()), timeout=-1)


class TestWaitingReserve:
    def test_server_wait_without_limit_proceeds_on_release(self, two_role_server):
        holder = RemoteInstrumentProxy(two_role_server.address, "dmm")
        waiter = RemoteInstrumentProxy(two_role_server.address, "scope")
        holder.reserve(0, holder=_meta("dmm", uuid.uuid4()))
        done = threading.Event()

        def wait() -> None:
            waiter.reserve(-1, holder=_meta("scope", uuid.uuid4()))
            done.set()

        thread = threading.Thread(target=wait, daemon=True)
        thread.start()
        time.sleep(0.6)
        assert not done.is_set()  # still waiting: no limit
        holder.release_reservation()
        assert done.wait(3)

    def test_server_interrupted_wait_gives_up_its_place(self, two_role_server):
        holder = RemoteInstrumentProxy(two_role_server.address, "dmm")
        waiter = RemoteInstrumentProxy(two_role_server.address, "scope")
        holder.reserve(0, holder=_meta("dmm", uuid.uuid4()))
        grants = _record_grants(two_role_server)
        previous = _interrupt_after(0.4)
        try:
            with pytest.raises(KeyboardInterrupt):
                waiter.reserve(-1, holder=_meta("scope", uuid.uuid4()))
        finally:
            _clear_interrupt(previous)
        time.sleep(0.6)  # the server noticed the closed client while the holder still holds
        holder.release_reservation()
        time.sleep(0.3)
        assert grants == []  # the abandoned wait was never granted the lease
        assert two_role_server._leases == {}

    def test_server_wait_of_a_vanished_client_takes_nothing(self, two_role_server):
        holder = RemoteInstrumentProxy(two_role_server.address, "dmm")
        holder.reserve(0, holder=_meta("dmm", uuid.uuid4()))
        grants = _record_grants(two_role_server)
        conn = Client(two_role_server.address, family="AF_INET")
        conn.send(
            (
                _RESERVE,
                ReserveRequest(role="scope", timeout=-1, holder=_meta("scope", uuid.uuid4())),
            )
        )
        time.sleep(0.2)
        conn.close()
        time.sleep(0.6)  # the server noticed the closed client while the holder still holds
        holder.release_reservation()
        time.sleep(0.3)
        assert grants == []  # the vanished client was never granted the lease
        assert two_role_server._leases == {}

    def test_file_lock_wait_is_interrupted(self, tmp_path, monkeypatch):
        monkeypatch.setattr(locks, "_lock_dir", lambda: tmp_path)
        taken: list = []
        # Another thread holds it (filelock refuses a same-thread wait on its own lock).
        thread = threading.Thread(
            target=lambda: taken.append(acquire_resource(RES, _meta("dmm", uuid.uuid4()), 0))
        )
        thread.start()
        thread.join()
        held = taken[0]
        previous = _interrupt_after(0.4)
        t0 = time.monotonic()
        try:
            with pytest.raises(KeyboardInterrupt):
                acquire_resource(RES, _meta("scope", uuid.uuid4()), timeout=-1)
        finally:
            _clear_interrupt(previous)
            release_resource(RES, held)
        assert time.monotonic() - t0 < 3
