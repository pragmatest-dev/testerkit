"""Live events wire format and outbox — the bench's "an event was produced" feed.

``testerkit forward`` tells the server about every event the moment the bench produces it
(``POST /ingest/live/events``). Events are discrete: one entry per local event, keyed by
the event's own ``id``. An entry is the local event envelope under its local names
(``id``, ``event_type``, ``occurred_at``, ``received_at``, ``session_id``, ``run_id``,
``writer_key``, ``event_offset``) — no payload, no new field, no new event.

The events themselves still arrive through the durable ``POST /ingest/events``. This
module is the ONE definition of the body, imported by the bench pusher and by contract
tests, so neither side hand-writes a second copy. The server validates the same shape
(extra fields are a 422; more than its per-request cap is a 413).
"""

from __future__ import annotations

from collections import deque
from datetime import UTC, datetime
from typing import Any

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

LIVE_EVENTS_WIRE_VERSION = 1
"""``v`` in every body; bumped only by a breaking wire change."""

LIVE_EVENTS_PATH = "/ingest/live/events"

MAX_EVENTS_PER_PUSH = 400
"""Server cap on events per request (``TK_LIVE_MAX_DOCS_PER_REQUEST``)."""

MAX_BODY_BYTES = 4 * 1024 * 1024
"""Largest request body the server accepts."""

DEFAULT_MAX_BUFFER = 10_000
"""Pending events held while sends fail or lag (about 3 MB of envelopes)."""


class LiveEventEnvelope(BaseModel):
    """One event's local envelope, as the local event log stores it."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    event_type: str = Field(min_length=1)
    occurred_at: AwareDatetime
    received_at: AwareDatetime
    session_id: str = Field(min_length=1)
    run_id: str | None = None
    writer_key: str = Field(min_length=1)
    event_offset: int = Field(ge=0)


class LiveEventsPush(BaseModel):
    """Body of ``POST /ingest/live/events``."""

    model_config = ConfigDict(extra="forbid")

    v: int = LIVE_EVENTS_WIRE_VERSION
    events: list[LiveEventEnvelope] = Field(default_factory=list)

    def body(self) -> bytes:
        """The JSON request body."""
        return self.model_dump_json().encode("utf-8")


class LiveEventsResponse(BaseModel):
    """The server's reply: events written, and skipped (already stored)."""

    written: int = 0
    skipped: int = 0


def _aware(value: Any) -> datetime:
    """A local event timestamp (ISO string or datetime) as an aware UTC datetime."""
    parsed = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def is_eligible(evt: dict[str, Any]) -> bool:
    """Whether the durable events forward would send this event: it has a ``writer_key``
    and an ``event_offset`` (events without them are not forwarded). Every event type
    qualifies, ``run.materialized`` included."""
    return bool(evt.get("writer_key")) and evt.get("event_offset") is not None


def event_envelope(evt: dict[str, Any]) -> LiveEventEnvelope:
    """The wire envelope of one local event, as :meth:`EventStore.on_event` delivers it.

    Raises ``ValueError`` when the event is not eligible (:func:`is_eligible`), has no
    ``session_id`` (every local event has one: that is a bug) or lacks an envelope field;
    the caller skips it.
    """
    if not is_eligible(evt):
        raise ValueError("event has no writer_key / event_offset")
    if not evt.get("session_id"):
        raise ValueError("event has no session_id")
    try:
        return LiveEventEnvelope(
            id=str(evt["id"]),
            event_type=str(evt["event_type"]),
            occurred_at=_aware(evt["occurred_at"]),
            received_at=_aware(evt["received_at"]),
            session_id=str(evt["session_id"]),
            run_id=str(evt["run_id"]) if evt.get("run_id") else None,
            writer_key=str(evt["writer_key"]),
            event_offset=int(evt["event_offset"]),
        )
    except KeyError as exc:
        raise ValueError(f"event lacks {exc.args[0]}") from exc


class EventsOutbox:
    """Events owed to the server, in arrival order, bounded.

    Past ``max_buffer`` pending events the OLDEST are dropped (the durable upload still
    carries them) and counted in :attr:`overflowed`.
    """

    def __init__(self, *, max_buffer: int = DEFAULT_MAX_BUFFER) -> None:
        self._max_buffer = max(1, max_buffer)
        self._items: deque[LiveEventEnvelope] = deque()
        self.overflowed = 0
        """Pending events dropped because the buffer bound was hit (a metric)."""

    def __len__(self) -> int:
        return len(self._items)

    def add(self, envelope: LiveEventEnvelope) -> None:
        self._items.append(envelope)
        while len(self._items) > self._max_buffer:
            self._items.popleft()
            self.overflowed += 1

    def discard_covered(self, cursor: dict[str, int]) -> int:
        """Drop events the durable events cursor already covers
        (``event_offset <= cursor[writer_key]``); returns how many."""
        keep = deque(e for e in self._items if e.event_offset > cursor.get(e.writer_key, -1))
        dropped = len(self._items) - len(keep)
        self._items = keep
        return dropped

    def clear(self) -> None:
        self._items.clear()

    def pushes(
        self, *, max_events: int = MAX_EVENTS_PER_PUSH, max_body_bytes: int = MAX_BODY_BYTES
    ) -> list[tuple[LiveEventsPush, int]]:
        """Split the outbox, in order, into requests of at most ``max_events`` events and
        ``max_body_bytes`` of body. Each is paired with how many outbox items it holds, so
        the caller drops exactly those once the server acknowledges them
        (:meth:`consume`). One event bigger than the byte cap alone still goes out alone."""
        out: list[tuple[LiveEventsPush, int]] = []
        push = LiveEventsPush()
        size = len(push.body())
        for item in self._items:
            item_bytes = len(item.model_dump_json().encode("utf-8")) + 1
            if push.events and (
                len(push.events) >= max_events or size + item_bytes > max_body_bytes
            ):
                out.append((push, len(push.events)))
                push = LiveEventsPush()
                size = len(push.body())
            push.events.append(item)
            size += item_bytes
        if push.events:
            out.append((push, len(push.events)))
        return out

    def consume(self, n: int) -> None:
        """Forget the first ``n`` events (acknowledged by the server)."""
        for _ in range(min(n, len(self._items))):
            self._items.popleft()


__all__ = [
    "DEFAULT_MAX_BUFFER",
    "LIVE_EVENTS_PATH",
    "LIVE_EVENTS_WIRE_VERSION",
    "MAX_BODY_BYTES",
    "MAX_EVENTS_PER_PUSH",
    "EventsOutbox",
    "LiveEventEnvelope",
    "LiveEventsPush",
    "LiveEventsResponse",
    "event_envelope",
    "is_eligible",
]
