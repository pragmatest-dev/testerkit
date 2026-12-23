"""Faults found in the second review of the served lock files, each as a test.

Tests that depend on timing say so in their docstring; the rest use events and fixed orders.
"""

from __future__ import annotations

import os
import signal
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from filelock import FileLock, Timeout

from testerkit.connect import StationConnection
from testerkit.data.data_dir import resolve_data_dir
from testerkit.instruments import switch as switch_module
from testerkit.instruments.locks import (
    ResourceInUse,
    ResourceMeta,
    _lock_dir,
    _sanitize_resource,
    acquire_resource,
    release_resource,
)
from testerkit.instruments.pool import InstrumentPool
from testerkit.instruments.server import InstrumentServer, RemoteInstrumentProxy
from testerkit.instruments.switch import (
    RouteConflictError,
    gate_key,
    take_channels,
    take_whole_switch,
)
from testerkit.models.instrument import InstrumentRecord
from testerkit.models.station import StationDefinition, StationInstrumentConfig
from tests.polling import wait_until


class _Dmm:
    def echo(self, value: Any) -> Any:
        return value

    def slow(self, seconds: float) -> str:
        time.sleep(seconds)
        return "slow"

    def odd(self) -> Any:
        return _CannotRebuild()

    def disconnect(self) -> None:
        pass


def _fail_to_rebuild() -> Any:
    raise RuntimeError("this answer cannot be rebuilt by the client")


class _CannotRebuild:
    def __reduce__(self) -> Any:
        return (_fail_to_rebuild, ())


class _Mux:
    def close_channels(self, channels: list[str]) -> None:
        pass

    def open_channels(self, channels: list[str]) -> None:
        pass

    def open_all(self) -> None:
        pass

    def disconnect(self) -> None:
        pass


def _meta(site: str = "") -> ResourceMeta:
    return ResourceMeta(
        pid=os.getpid(),
        session_id=uuid4(),
        station_definition="bench",
        role="x",
        acquired_at=datetime.now(UTC),
        site=site,
    )


def _addr(server: InstrumentServer) -> tuple[str, int]:
    assert server.address is not None
    return server.address


def _is_free(key: str) -> bool:
    lock = FileLock(_lock_dir() / f"{_sanitize_resource(key)}.lock")
    try:
        lock.acquire(timeout=0)
    except Timeout:
        return False
    lock.release()
    return True


@pytest.fixture(autouse=True)
def _home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "home"))


@pytest.fixture
def served() -> Iterator[Callable[..., InstrumentServer]]:
    made: list[InstrumentServer] = []

    def build(roles: dict[str, tuple[Any, str]], **kwargs: Any) -> InstrumentServer:
        server = InstrumentServer(
            {role: driver for role, (driver, _) in roles.items()},
            resources={role: resource for role, (_, resource) in roles.items()},
            **kwargs,
        )
        server.start()
        made.append(server)
        return server

    yield build
    for server in made:
        server.stop(force=True)


def _interrupt_after(seconds: float) -> Callable[[], None]:
    def raise_stop(*_: object) -> None:
        raise KeyboardInterrupt

    previous = signal.signal(signal.SIGALRM, raise_stop)
    signal.setitimer(signal.ITIMER_REAL, seconds)

    def clear() -> None:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)

    return clear


def _within(seconds: float, work: Callable[[], Any]) -> tuple[bool, BaseException | None]:
    """Run *work* in a thread: whether it ended within *seconds*, and what it raised."""
    done = threading.Event()
    box: list[BaseException] = []

    def run() -> None:
        try:
            work()
        except BaseException as exc:
            box.append(exc)
        done.set()

    threading.Thread(target=run, daemon=True).start()
    return done.wait(seconds), (box[0] if box else None)


# -- S1: data that cannot be sent or read is the caller's error --


def test_s1_an_argument_that_cannot_be_sent_raises_at_once_and_keeps_the_reservation(
    served: Callable[..., InstrumentServer],
) -> None:
    resource = f"S1::{uuid4().hex}"
    server = served({"dmm": (_Dmm(), resource)})
    proxy = RemoteInstrumentProxy(_addr(server), "dmm")
    proxy.reserve(0, holder=_meta())
    ended, error = _within(5, lambda: proxy.echo(lambda: 1))
    assert ended, "the call waited for ever"
    assert error is not None
    assert proxy.echo(2) == 2, "the reservation was lost"
    assert not _is_free(resource)


def test_s1_an_answer_the_client_cannot_rebuild_raises_and_keeps_the_reservation(
    served: Callable[..., InstrumentServer],
) -> None:
    resource = f"S1B::{uuid4().hex}"
    server = served({"dmm": (_Dmm(), resource)})
    proxy = RemoteInstrumentProxy(_addr(server), "dmm")
    proxy.reserve(0, holder=_meta())
    with pytest.raises(RuntimeError, match="cannot be rebuilt"):
        proxy.odd()
    assert proxy.echo(3) == 3
    assert not _is_free(resource)


# -- S2: serving after the session took the instrument --


def _station(resource: str, kind: str) -> StationDefinition:
    return StationDefinition(
        id="bench",
        name="Bench",
        instruments={"x": StationInstrumentConfig(type=kind, resource_name=resource)},
    )


def _patch_drivers(monkeypatch: pytest.MonkeyPatch, driver: Any) -> None:
    monkeypatch.setattr("testerkit.instruments.pool.load_and_connect", lambda *a, **kw: driver)
    monkeypatch.setattr("testerkit.instruments.pool.verify_and_wrap", lambda d, *a, **kw: d)


def test_s2_serving_after_the_session_took_the_instrument_works(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_drivers(monkeypatch, _Dmm())
    resource = f"S2::{uuid4().hex}"
    with StationConnection(_station(resource, "generic"), data_dir=resolve_data_dir()) as conn:
        conn.instrument("x")  # reserves by default
        assert conn.start_instrument_server({"x"})
        assert not _is_free(resource)
    assert _is_free(resource)


def test_s2_a_server_that_cannot_start_keeps_the_session_able_to_try_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_drivers(monkeypatch, _Dmm())
    resource = f"S2B::{uuid4().hex}"
    with StationConnection(_station(resource, "generic"), data_dir=resolve_data_dir()) as conn:
        conn.instrument("x", reserve=False)
        other = acquire_resource(resource, _meta(), timeout=0)
        with pytest.raises(ResourceInUse):
            conn.start_instrument_server({"x"})
        release_resource(resource, other)
        assert conn.start_instrument_server({"x"})  # not "already started"


# -- S3: a serving session keeps others off its switch --


def _channel_taken_by_another_process(resource: str, monkeypatch: pytest.MonkeyPatch) -> str:
    """What another process gets when it reserves channel 1 of *resource* without waiting.

    The other process is another pid: the check tells a process's own keys from the others'.
    """
    pid = os.getpid() + 1
    with monkeypatch.context() as other:
        # Only the switch module's ``os``: filelock 4 reads the real ``os.getpid`` to detect a
        # fork, and would take a changed one as this process being a child.
        other.setattr("testerkit.instruments.switch.os", SimpleNamespace(getpid=lambda: pid))
        try:
            take_channels(resource, "other", ["1"], session_id=uuid4(), timeout=0)
        except RouteConflictError:
            return "refused"
    return "reserved"


def test_s3_a_separate_process_cannot_reserve_a_channel_of_a_served_switch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_drivers(monkeypatch, _Mux())
    resource = f"S3::{uuid4().hex}"
    with StationConnection(_station(resource, "switch"), data_dir=resolve_data_dir()) as conn:
        assert conn.start_instrument_server({"x"})
        assert _channel_taken_by_another_process(resource, monkeypatch) == "refused"
    assert _channel_taken_by_another_process(resource, monkeypatch) == "reserved"


# -- S4: a release interrupted while queued behind a stuck call is not lost --


def test_s4_a_release_interrupted_behind_a_stuck_call_still_frees_the_instrument(
    served: Callable[..., InstrumentServer],
) -> None:
    """Depends on two 0.2 s interrupts and a 2 s call; the outcome is waited for up to 10 s."""
    resource = f"S4::{uuid4().hex}"
    server = served({"dmm": (_Dmm(), resource)})
    proxy = RemoteInstrumentProxy(_addr(server), "dmm")
    proxy.reserve(0, holder=_meta())
    clear = _interrupt_after(0.2)
    try:
        with pytest.raises(KeyboardInterrupt):
            proxy.slow(2)
    finally:
        clear()
    clear = _interrupt_after(0.2)
    try:
        with pytest.raises(KeyboardInterrupt):
            proxy.release_reservation()
    finally:
        clear()
    wait_until(lambda: _is_free(resource) or None, timeout=10, what="the release to be sent")


# -- S5: a whole-switch take with a busy gate --


def _hold_gate_briefly(resource: str, seconds: float) -> threading.Thread:
    """Another process in one short command: the gate is held, then let go."""
    taken = threading.Event()

    def hold() -> None:
        gate = acquire_resource(gate_key(resource), _meta("sep"), timeout=0)
        taken.set()
        time.sleep(seconds)
        release_resource(gate_key(resource), gate)

    thread = threading.Thread(target=hold)
    thread.start()
    assert taken.wait(10)
    return thread


def test_s5_a_served_whole_switch_take_with_no_wait_waits_for_a_busy_gate(
    served: Callable[..., InstrumentServer],
) -> None:
    """Depends on the gate being held for 0.5 s while the take starts at once."""
    resource = f"S5::{uuid4().hex}"
    server = served({"sw": (_Mux(), resource)}, concurrent_roles={"sw"})
    proxy = RemoteInstrumentProxy(_addr(server), "sw")
    thread = _hold_gate_briefly(resource, 0.5)
    ended, error = _within(10, lambda: proxy.reserve(0, holder=_meta()))
    thread.join()
    assert ended and error is None, error  # a busy gate is not a taken switch


def test_s5_a_local_whole_switch_take_with_no_wait_waits_for_a_busy_gate() -> None:
    """Depends on the gate being held for 0.5 s while the take starts at once."""
    resource = f"S5L::{uuid4().hex}"
    thread = _hold_gate_briefly(resource, 0.5)
    result: list[Any] = []
    ended, error = _within(10, lambda: result.append(take_whole_switch(resource, "sw", timeout=0)))
    thread.join()
    assert ended and error is None, error
    release_resource(switch_module.whole_switch_key(resource), result[0])


def test_s5_a_local_channel_take_with_no_wait_is_not_refused_for_a_busy_gate() -> None:
    """Depends on the gate being held for 0.5 s while the take starts at once."""
    resource = f"S5C::{uuid4().hex}"
    thread = _hold_gate_briefly(resource, 0.5)
    result: list[Any] = []
    ended, error = _within(
        10,
        lambda: result.append(take_channels(resource, "sw", ["2"], session_id=uuid4(), timeout=0)),
    )
    thread.join()
    assert ended and error is None, error


def test_s5_a_waiting_local_take_keeps_waiting_for_a_busy_gate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The gate is busy for the first attempts, however long each wait; the take is not given
    up for it."""
    real = switch_module._take_gate
    attempts: list[float] = []

    def busy_twice(resource_name: str, meta: ResourceMeta, timeout: float) -> Any:
        attempts.append(timeout)
        if len(attempts) <= 2:
            raise RouteConflictError("the command gate is held by another process")
        return real(resource_name, meta, timeout)

    monkeypatch.setattr(switch_module, "_take_gate", busy_twice)
    resource = f"S5W::{uuid4().hex}"
    lock = take_whole_switch(resource, "sw", timeout=-1)
    assert len(attempts) >= 3
    release_resource(switch_module.whole_switch_key(resource), lock)


# -- S6: a handed-over connection names its client --


def test_s6_a_handed_over_role_is_not_refused_through_another_name_of_its_address(
    monkeypatch: pytest.MonkeyPatch,
    served: Callable[..., InstrumentServer],
) -> None:
    resource = f"S6::{uuid4().hex}"
    driver = _Dmm()
    _patch_drivers(monkeypatch, driver)
    monkeypatch.setattr("testerkit.instruments.pool._resolve_driver_class", lambda *a, **k: None)
    server = served({"r1": (driver, resource), "r2": (driver, resource)})
    pool = InstrumentPool(uuid4(), None, None, station_definition="bench")
    for role in ("r1", "r2"):
        pool.connect(
            role,
            InstrumentRecord(role=role, resource_name=resource, driver="x.Y"),
            StationInstrumentConfig(type="psu", driver="x.Y", resource_name=resource),
        )
    pool.hand_over(pool.connect_proxies(["r1", "r2"], _addr(server)))
    try:
        pool.reserve("r1", 0)
        assert pool._remote_proxies["r2"].echo(5) == 5  # the same client, the other name
    finally:
        pool.disconnect_all()
