"""Shared held-open ``do_get`` subscription reader.

Channels (``on_channel`` / ``on_channel_batch``) and the files frame stream all
spawn the same thing: a daemon thread holding ONE ``do_get`` stream open,
handing each arriving batch to a decode callback until an unsubscribe signal.
This is that loop, written once — the consumer-side mirror of the shared
producer ``PushRelay``.

Per-caller differences ride flags, not copies of the loop:

- ``client_stop`` — an optional shared event (a client-wide ``close()``) that
  also ends the loop, on top of this subscription's own unsub.
- ``swallow_errors`` — drop transport errors silently (the files contract);
  otherwise a mid-stream error re-raises unless we're already stopping (the
  channels contract).
- ``on_close`` — per-subscription teardown run by ``unsub`` (files closes its
  dedicated client + releases the daemon ref).
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

import pyarrow as pa
import pyarrow.flight as flight

OPEN_TIMEOUT_S = 10.0
"""How long ``subscribe`` waits for the service's first message before giving up."""


def _open(
    client: flight.FlightClient, ticket: flight.Ticket, name: str, timeout: float
) -> flight.FlightStreamReader:
    """``do_get`` and read the schema on a helper thread, so the caller waits at most
    ``timeout`` seconds. A stream still silent by then is cancelled."""
    done = threading.Event()
    box: dict[str, Any] = {}

    def _work() -> None:
        try:
            box["reader"] = client.do_get(ticket)
            _ = box["reader"].schema
        except (OSError, pa.ArrowException) as exc:
            box["error"] = exc
        finally:
            done.set()

    threading.Thread(target=_work, daemon=True, name=f"{name}-open").start()
    if not done.wait(timeout):
        opened = box.get("reader")
        if opened is not None:
            opened.cancel()
        raise TimeoutError(f"{name}: no answer from the service within {timeout:g} s")
    if "error" in box:
        raise box["error"]
    return box["reader"]


def subscribe(
    client: flight.FlightClient,
    ticket: flight.Ticket,
    on_batch: Callable[[pa.RecordBatch], None],
    *,
    name: str = "flight-sub",
    client_stop: threading.Event | None = None,
    swallow_errors: bool = False,
    on_close: Callable[[], None] | None = None,
    open_timeout: float = OPEN_TIMEOUT_S,
) -> tuple[Callable[[], None], threading.Thread]:
    """Hold a ``do_get`` stream open, hand each batch to ``on_batch`` until unsub.

    Returns ``(unsub, thread)``. ``unsub`` ends the stream at once and runs ``on_close``;
    ``thread`` is the daemon reader (callers that join on close keep a reference).

    A daemon that accepts the call but sends no first message within ``open_timeout`` seconds
    is given up on: the stream is cancelled and ``TimeoutError`` raised, or, with
    ``swallow_errors``, the subscription starts dead like any other open failure.
    """
    stop = threading.Event()

    def _stopped() -> bool:
        return stop.is_set() or bool(client_stop and client_stop.is_set())

    # Open the stream HERE, not in the thread: reading ``schema`` blocks until the
    # server's first message, which it sends only after registering this
    # subscriber. So ``subscribe`` returns once the subscription is live —
    # live-from-now streams (no replay) can't miss a write made right after.
    reader: flight.FlightStreamReader | None = None
    try:
        reader = _open(client, ticket, name, open_timeout)
    except (OSError, pa.ArrowException):
        if not swallow_errors:
            raise

    def _run() -> None:
        if reader is None:
            return
        try:
            for chunk in reader:
                if _stopped():
                    break
                on_batch(chunk.data)
        except (OSError, pa.ArrowException):
            if not swallow_errors and not _stopped():
                raise

    thread = threading.Thread(target=_run, daemon=True, name=name)
    thread.start()

    def unsub() -> None:
        stop.set()
        if reader is not None:
            reader.cancel()  # the thread is blocked until the next batch, which may never come
        if on_close is not None:
            on_close()

    return unsub, thread
