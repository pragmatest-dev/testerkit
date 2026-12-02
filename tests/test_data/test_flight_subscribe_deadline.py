"""``subscribe()`` opens its stream on the caller's thread, so it must not wait forever on a
daemon that accepts the call and never answers (L3c review m6)."""

from __future__ import annotations

import threading
from typing import Any

import pyarrow.flight as flight
import pytest

from testerkit.data._flight_subscribe import subscribe


class _SilentStream:
    """A ``do_get`` result whose first message never arrives until it is cancelled."""

    def __init__(self) -> None:
        self.cancelled = threading.Event()

    @property
    def schema(self) -> Any:
        self.cancelled.wait(30)
        raise OSError("cancelled")

    def cancel(self) -> None:
        self.cancelled.set()


class _SilentClient:
    def __init__(self) -> None:
        self.stream = _SilentStream()

    def do_get(self, ticket: flight.Ticket) -> _SilentStream:
        return self.stream


def test_a_daemon_that_never_answers_raises_after_the_deadline() -> None:
    client = _SilentClient()
    with pytest.raises(TimeoutError):
        subscribe(client, flight.Ticket(b"t"), lambda batch: None, open_timeout=0.2)  # type: ignore[arg-type]
    assert client.stream.cancelled.is_set()


def test_a_swallowing_subscriber_gets_a_dead_subscription_instead() -> None:
    client = _SilentClient()
    unsub, thread = subscribe(
        client,  # type: ignore[arg-type]
        flight.Ticket(b"t"),
        lambda batch: None,
        swallow_errors=True,
        open_timeout=0.2,
    )
    thread.join(2)
    assert not thread.is_alive()
    unsub()
