"""A client interrupted while it waits (the operator's Stop) can still use the server.

The interrupt is a real signal in the main thread, as Stop is. After it the next call gets its
own answer, what the client already holds stays held, and an abandoned wait takes nothing.
"""

from __future__ import annotations

import signal
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from testerkit.instruments.locks import ResourceInUse, ResourceMeta
from testerkit.instruments.server import InstrumentServer, RemoteInstrumentProxy
from testerkit.instruments.switch import RouteConflictError


class _Driver:
    def read(self) -> float:
        return 1.0

    def slow(self, seconds: float) -> str:
        time.sleep(seconds)
        return "slow-done"

    def disconnect(self) -> None:
        pass


class _Switch:
    def close_channels(self, channels: list[str]) -> None:
        pass

    def open_channels(self, channels: list[str]) -> None:
        pass

    def open_all(self) -> None:
        pass


def _holder(role: str, session=None) -> ResourceMeta:
    return ResourceMeta(
        pid=1000,
        session_id=session or uuid4(),
        station_definition="bench",
        role=role,
        acquired_at=datetime.now(UTC),
    )


@contextmanager
def _stop_after(seconds: float) -> Iterator[None]:
    """Raise ``KeyboardInterrupt`` in the main thread after *seconds*, as an operator's Stop."""

    def _raise(signum, frame):
        raise KeyboardInterrupt

    previous = signal.signal(signal.SIGALRM, _raise)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


@pytest.fixture
def server() -> Iterator[InstrumentServer]:
    built = InstrumentServer(
        {"dmm": _Driver(), "mux": _Switch()},
        resources={"dmm": f"R::{uuid4().hex}", "mux": f"M::{uuid4().hex}"},
        concurrent_roles={"mux"},
    )
    built.start()
    yield built
    built.stop(force=True)


def _proxy(server: InstrumentServer, role: str) -> RemoteInstrumentProxy:
    assert server.address is not None
    return RemoteInstrumentProxy(server.address, role)


def test_after_an_interrupted_wait_the_next_call_gets_its_own_answer(
    server: InstrumentServer,
) -> None:
    holder, waiter = _proxy(server, "dmm"), _proxy(server, "dmm")
    holder.reserve(timeout=0, holder=_holder("dmm"))
    with pytest.raises(KeyboardInterrupt), _stop_after(0.3):
        waiter.reserve(timeout=-1, holder=_holder("dmm"))
    holder.release_reservation()
    assert waiter.read() == 1.0


def test_an_abandoned_wait_takes_no_lease_nobody_releases(server: InstrumentServer) -> None:
    holder, waiter, third = (_proxy(server, "dmm") for _ in range(3))
    holder.reserve(timeout=0, holder=_holder("dmm"))
    with pytest.raises(KeyboardInterrupt), _stop_after(0.3):
        waiter.reserve(timeout=-1, holder=_holder("dmm"))
    holder.release_reservation()
    time.sleep(0.6)  # the abandoned wait would have taken it by now
    third.reserve(timeout=0, holder=_holder("dmm"))
    assert server.holders()["dmm"].holder is not None


def test_an_interrupted_wait_leaves_what_the_client_already_holds(
    server: InstrumentServer,
) -> None:
    other, mine, third = (_proxy(server, "mux") for _ in range(3))
    other.reserve_channels(["2"], _holder("mux"), timeout=0)
    mine.reserve_channels(["1"], _holder("mux"), timeout=0)
    with pytest.raises(KeyboardInterrupt), _stop_after(0.3):
        mine.reserve(timeout=-1, holder=_holder("mux"))  # the whole switch waits for channel 2
    time.sleep(0.4)  # a dropped connection would have given channel 1 back by now
    with pytest.raises(RouteConflictError):  # channel 1 is still mine
        third.reserve_channels(["1"], _holder("mux"), timeout=0)


def test_after_an_interrupted_call_the_next_call_gets_its_own_answer(
    server: InstrumentServer,
) -> None:
    proxy = _proxy(server, "dmm")
    with pytest.raises(KeyboardInterrupt), _stop_after(0.2):
        proxy.slow(0.8)
    assert proxy.read() == 1.0
    assert proxy.slow(0.0) == "slow-done"


def test_a_reservation_granted_as_the_wait_is_cancelled_is_given_back(
    server: InstrumentServer,
) -> None:
    holder, waiter, third = (_proxy(server, "dmm") for _ in range(3))
    holder.reserve(timeout=0, holder=_holder("dmm"))

    def _release_late() -> None:
        time.sleep(0.45)
        holder.release_reservation()

    releaser = threading.Thread(target=_release_late)
    releaser.start()
    # The release and the interrupt land together: whichever wins, nothing stays held.
    with pytest.raises(KeyboardInterrupt), _stop_after(0.45):
        waiter.reserve(timeout=-1, holder=_holder("dmm"))
    releaser.join()
    waiter.read()
    time.sleep(0.4)
    third.reserve(timeout=0, holder=_holder("dmm"))


def test_holders_name_the_holder_and_who_waits(server: InstrumentServer) -> None:
    holder, waiter = _proxy(server, "dmm"), _proxy(server, "dmm")
    holder.reserve(timeout=0, holder=_holder("dmm"))
    thread = threading.Thread(
        target=lambda: pytest.raises(ResourceInUse, waiter.reserve, 1.0, _holder("dmm"))
    )
    thread.start()
    time.sleep(0.3)
    seen = server.holders()["dmm"]
    assert seen.holder is not None and seen.holder.role == "dmm"
    assert len(seen.waiting) == 1
    thread.join()
    assert server.holders()["dmm"].waiting == []
