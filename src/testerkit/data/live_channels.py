"""Live channels wire format and outbox — the bench's "samples were produced" feed.

``testerkit forward`` tells the server about channel samples the moment the bench
produces them (``POST /ingest/live/channels``). Channels are streaming data: the source
is the channels daemon's batch fan-out (``ChannelClient.on_channel_batch("*")``), whose
batches follow :func:`testerkit.data.channels.models.sample_schema` — including its
``wiring`` column, which names each row's stream: the outbox keys replay and gap tracking by
(channel, session, wiring) because each stream counts its own ``sample_offset``. The wire
documents below do not carry the wiring yet (the server's change). Three lists:

* ``channels`` — one descriptor per ``(channel_id, session_id)``: the local registry
  columns (``value_type``, ``unit``, ``hostname``, ``instrument_role``,
  ``instrument_resource_name``, ``instrument_channel``, ``uut_pin``) and the channel's
  ``attributes``. Sent when a
  (channel, session) is first seen or changes.
* ``chunks`` — columnar runs of consecutive samples of one (channel, session), under the
  local column names. ``lo`` / ``hi`` are the inclusive ``sample_offset`` range.
* ``gaps`` — inclusive ``sample_offset`` ranges the bench could not deliver live: the
  daemon's fan-out is lossy (drop-oldest), and an offset jump inside a (channel, session)
  is that loss. The durable upload still carries the samples.

Every record has a session: a row without a ``session_id`` is never sent.

This module is the ONE definition of the body, imported by the bench pusher and by
contract tests, so neither side hand-writes a second copy. The server validates the same
shape (extra fields are a 422; more than its per-request document cap is a 413).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime
from typing import Any

import pyarrow as pa
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, PrivateAttr, model_validator

from testerkit.data._catalog_keys import SAMPLE_WIRING_COL

LIVE_CHANNELS_WIRE_VERSION = 1
"""``v`` in every body; bumped only by a breaking wire change."""

LIVE_CHANNELS_PATH = "/ingest/live/channels"

MAX_CHUNK_BYTES = 512 * 1024
"""Largest encoded chunk (the server's document-size headroom; Firestore's limit is 1 MiB)."""

MAX_BODY_BYTES = 4 * 1024 * 1024
"""Largest request body the server accepts."""

MAX_DOCS_PER_PUSH = 400
"""Server cap on documents per request: each descriptor and each chunk is one (gaps are
counted conservatively as one each)."""

DEFAULT_MAX_BUFFER_BYTES = 32 * 1024 * 1024
"""Pending sample bytes held while sends fail or lag."""

_ROW_OVERHEAD_BYTES = 128
"""Upper bound of one row's fixed encoded cost: two ISO timestamps, offset, interval and
the commas between columns."""

_CHUNK_OVERHEAD_BYTES = 256
"""Upper bound of a chunk's fixed encoded cost: field names, ``lo`` / ``hi``, brackets."""

Key = tuple[str, str]
"""``(channel_id, session_id)``."""

StreamId = tuple[str, str, str]
"""``(channel_id, session_id, wiring)`` — the outbox's own accounting key. Each stream (a
name plus its wiring) counts its own ``sample_offset``, and the fan-out batch names the
stream in its ``wiring`` column (Y218 (90)), so replay and gap tracking key by stream. The
wire documents below still name only ``(channel_id, session_id)``."""


class LiveChannelDescriptor(BaseModel):
    """One (channel, session)'s descriptor, as the local channel registry stores it."""

    model_config = ConfigDict(extra="forbid")

    channel_id: str = Field(min_length=1)
    session_id: str = Field(min_length=1)
    value_type: str
    unit: str | None = None
    hostname: str
    instrument_role: str
    instrument_resource_name: str | None = None
    instrument_channel: str | None = None
    uut_pin: str | None = None
    attributes: dict[str, Any] | None = None

    @property
    def key(self) -> Key:
        return (self.channel_id, self.session_id)


class LiveChannelChunk(BaseModel):
    """Consecutive samples of one (channel, session), one list per local column."""

    model_config = ConfigDict(extra="forbid")

    channel_id: str = Field(min_length=1)
    session_id: str = Field(min_length=1)
    lo: int = Field(ge=0)
    hi: int
    sample_offset: list[int]
    received_at: list[AwareDatetime]
    sampled_at: list[AwareDatetime | None]
    value: list[str]
    source_method: list[str]
    unit: list[str | None]
    sample_interval: list[float | None]

    @model_validator(mode="after")
    def _check_shape(self) -> LiveChannelChunk:
        n = len(self.sample_offset)
        columns = (
            self.received_at,
            self.sampled_at,
            self.value,
            self.source_method,
            self.unit,
            self.sample_interval,
        )
        if n == 0 or any(len(c) != n for c in columns):
            raise ValueError("chunk columns must be non-empty and of equal length")
        if self.lo != self.sample_offset[0] or self.hi != self.sample_offset[-1]:
            raise ValueError("lo / hi must be the first / last sample_offset")
        if any(b <= a for a, b in zip(self.sample_offset, self.sample_offset[1:], strict=False)):
            raise ValueError("sample_offset must be ascending")
        return self


class LiveChannelGap(BaseModel):
    """Samples ``[lo, hi]`` (inclusive offsets) of a (channel, session) the bench could
    not deliver live."""

    model_config = ConfigDict(extra="forbid")

    channel_id: str = Field(min_length=1)
    session_id: str = Field(min_length=1)
    lo: int = Field(ge=0)
    hi: int


class LiveChannelsPush(BaseModel):
    """Body of ``POST /ingest/live/channels``."""

    model_config = ConfigDict(extra="forbid")

    v: int = LIVE_CHANNELS_WIRE_VERSION
    channels: list[LiveChannelDescriptor] = Field(default_factory=list)
    chunks: list[LiveChannelChunk] = Field(default_factory=list)
    gaps: list[LiveChannelGap] = Field(default_factory=list)

    @property
    def docs(self) -> int:
        """Documents this request costs the server: descriptors + chunks + gaps (gaps
        counted conservatively)."""
        return len(self.channels) + len(self.chunks) + len(self.gaps)

    @property
    def rows(self) -> int:
        """Samples carried by the chunks."""
        return sum(len(c.sample_offset) for c in self.chunks)

    def body(self) -> bytes:
        """The JSON request body."""
        return self.model_dump_json().encode("utf-8")


class LiveChannelsResponse(BaseModel):
    """The server's reply: documents written, chunks stored, and skipped (already stored)."""

    written: int = 0
    chunks: int = 0
    skipped: int = 0


def descriptor_from_registry(
    row: Mapping[str, Any], attributes: Mapping[str, Any] | None = None
) -> LiveChannelDescriptor:
    """The wire descriptor of one ``ChannelClient.channel_registry()`` row (its
    ``channel_id`` / ``session_id`` / ``hostname`` / ``value_type`` / ``instrument_role`` /
    ``instrument_resource_name`` / ``unit`` columns). ``attributes`` is the channel's
    ``ChannelDescriptor.attributes`` (the registry table does not carry it); empty means
    none."""
    return LiveChannelDescriptor(
        channel_id=str(row["channel_id"]),
        session_id=str(row.get("session_id") or ""),
        value_type=str(row.get("value_type") or ""),
        unit=row.get("unit") or None,
        hostname=str(row.get("hostname") or ""),
        instrument_role=str(row.get("instrument_role") or ""),
        instrument_resource_name=row.get("instrument_resource_name") or None,
        instrument_channel=row.get("instrument_channel") or None,
        uut_pin=row.get("uut_pin") or None,
        attributes=dict(attributes) if attributes else None,
    )


class _OutboxGap(LiveChannelGap):
    """A gap in the outbox: the wire gap plus the stream (wiring tag) it belongs to, which
    never reaches the wire."""

    _wiring: str = PrivateAttr(default="")


class _Chunk:
    """A mutable chunk in the outbox (columns are lists, encoded only at send)."""

    __slots__ = (
        "channel_id",
        "data_bytes",
        "nbytes",
        "received_at",
        "sample_interval",
        "sample_offset",
        "sampled_at",
        "session_id",
        "source_method",
        "unit",
        "value",
        "wiring",
    )

    def __init__(self, stream: StreamId) -> None:
        self.channel_id, self.session_id, self.wiring = stream
        self.data_bytes = 0
        self.nbytes = _CHUNK_OVERHEAD_BYTES + len(json.dumps(stream[:2]))
        self.sample_offset: list[int] = []
        self.received_at: list[datetime] = []
        self.sampled_at: list[datetime | None] = []
        self.value: list[str] = []
        self.source_method: list[str] = []
        self.unit: list[str | None] = []
        self.sample_interval: list[float | None] = []

    @property
    def hi(self) -> int:
        return self.sample_offset[-1]

    def append(
        self,
        offset: int,
        received_at: datetime,
        sampled_at: datetime | None,
        value: str,
        source_method: str,
        unit: str | None,
        sample_interval: float | None,
        nbytes: int,
    ) -> None:
        self.sample_offset.append(offset)
        self.received_at.append(received_at)
        self.sampled_at.append(sampled_at)
        self.value.append(value)
        self.source_method.append(source_method)
        self.unit.append(unit)
        self.sample_interval.append(sample_interval)
        self.data_bytes += nbytes
        self.nbytes += nbytes

    def wire(self) -> LiveChannelChunk:
        return LiveChannelChunk(
            channel_id=self.channel_id,
            session_id=self.session_id,
            lo=self.sample_offset[0],
            hi=self.sample_offset[-1],
            sample_offset=self.sample_offset,
            received_at=self.received_at,
            sampled_at=self.sampled_at,
            value=self.value,
            source_method=self.source_method,
            unit=self.unit,
            sample_interval=self.sample_interval,
        )


_Item = LiveChannelDescriptor | _Chunk | _OutboxGap


def _row_bytes(value: str, source_method: str, unit: str | None) -> int:
    """Upper bound of one row's encoded size inside a chunk."""
    return (
        len(json.dumps(value))
        + len(json.dumps(source_method))
        + (len(json.dumps(unit)) if unit else 4)
        + _ROW_OVERHEAD_BYTES
    )


class ChannelsOutbox:
    """Everything owed to the server, in arrival order.

    :meth:`add_batch` folds a fan-out batch in. Consecutive samples of one stream
    (channel, session, wiring) coalesce into one chunk up to ``chunk_max_bytes`` — what
    makes a send that was in flight cheap to catch up after. An offset jump is a gap. Memory is
    bounded: past ``max_buffer_bytes`` of held sample data a new sample is not kept and its
    offset becomes a gap (the durable upload still carries it).
    """

    def __init__(
        self,
        *,
        chunk_max_bytes: int = MAX_CHUNK_BYTES,
        max_buffer_bytes: int = DEFAULT_MAX_BUFFER_BYTES,
    ) -> None:
        self._chunk_max = max(1, min(chunk_max_bytes, MAX_CHUNK_BYTES))
        self._max_buffer = max_buffer_bytes
        self._items: list[_Item] = []
        self._tail: dict[StreamId, _Chunk | _OutboxGap] = {}  # last item per stream, mergeable
        self._expected: dict[StreamId, int] = {}  # next sample_offset owed, per stream
        self._announced: dict[Key, LiveChannelDescriptor] = {}
        self._buffered = 0
        self.overflowed = 0
        """Samples turned into gaps because the buffer bound was hit (a metric)."""
        self.no_session = 0
        """Rows skipped because they carry no ``session_id`` (a metric)."""
        self.invalid = 0
        """Rows skipped because they lack a stamped ``sample_offset``, ``value`` or
        ``received_at`` (a metric)."""

    def __len__(self) -> int:
        return len(self._items)

    @property
    def buffered_bytes(self) -> int:
        """Encoded-size estimate of the sample data held."""
        return self._buffered

    def add_batch(
        self, batch: pa.RecordBatch, descriptors: Mapping[Key, LiveChannelDescriptor]
    ) -> set[Key]:
        """Fold one ``sample_schema`` batch in.

        ``descriptors`` maps each (channel, session) to its descriptor. A batch row's
        stream is its ``wiring`` column (absent means the unwired stream); replay and gap
        tracking key by (channel, session, wiring). When some key in the
        batch has none, NOTHING is added and the missing keys are returned (the caller
        refreshes its descriptors and offers the batch again); otherwise returns an empty
        set. A descriptor is queued ahead of a key's first chunk, and again whenever it
        differs from the one last queued. Rows without a ``session_id`` or a stamped
        ``sample_offset`` are skipped and counted.
        """
        cols = {name: batch.column(name).to_pylist() for name in batch.schema.names}
        channel_ids, session_ids = cols["channel_id"], cols["session_id"]
        wirings = cols.get(SAMPLE_WIRING_COL) or [""] * batch.num_rows
        offsets, values, received = cols["sample_offset"], cols["value"], cols["received_at"]
        missing = {
            (cid, sid)
            for cid, sid in zip(channel_ids, session_ids, strict=True)
            if cid and sid and (cid, sid) not in descriptors
        }
        if missing:
            return missing
        sampled, methods = cols["sampled_at"], cols["source_method"]
        units, intervals = cols["unit"], cols["sample_interval"]
        for i, key_session in enumerate(session_ids):
            if not key_session:
                self.no_session += 1
                continue
            offset = offsets[i]
            if (
                not channel_ids[i]
                or offset is None
                or offset < 0
                or values[i] is None
                or received[i] is None
            ):
                self.invalid += 1
                continue
            stream = (channel_ids[i], key_session, wirings[i] or "")
            self._announce(descriptors[(channel_ids[i], key_session)])
            self._add_row(
                stream,
                offset,
                received[i],
                sampled[i],
                values[i],
                methods[i] or "",
                units[i],
                intervals[i],
            )
        return set()

    def _announce(self, descriptor: LiveChannelDescriptor) -> None:
        if self._announced.get(descriptor.key) != descriptor:
            self._announced[descriptor.key] = descriptor
            self._items.append(descriptor)

    def _add_row(  # noqa: PLR0913
        self,
        key: StreamId,
        offset: int,
        received_at: datetime,
        sampled_at: datetime | None,
        value: str,
        source_method: str,
        unit: str | None,
        sample_interval: float | None,
    ) -> None:
        expected = self._expected.get(key)
        if expected is not None:
            if offset < expected:
                return  # already covered (a replay)
            if offset > expected:
                self._add_gap(key, expected, offset - 1)
        self._expected[key] = offset + 1
        nbytes = _row_bytes(value, source_method, unit)
        if self._buffered + nbytes > self._max_buffer:
            self.overflowed += 1
            self._add_gap(key, offset, offset)
            return
        tail = self._tail.get(key)
        if not isinstance(tail, _Chunk) or tail.nbytes + nbytes > self._chunk_max:
            tail = _Chunk(key)
            self._items.append(tail)
            self._tail[key] = tail
        tail.append(
            offset, received_at, sampled_at, value, source_method, unit, sample_interval, nbytes
        )
        self._buffered += nbytes

    def _add_gap(self, key: StreamId, lo: int, hi: int) -> None:
        tail = self._tail.get(key)
        if isinstance(tail, _OutboxGap) and tail.hi == lo - 1:
            tail.hi = hi
            return
        gap = _OutboxGap(channel_id=key[0], session_id=key[1], lo=lo, hi=hi)
        gap._wiring = key[2]
        self._items.append(gap)
        self._tail[key] = gap

    def clear(self) -> None:
        """Drop the pending samples. The offsets they covered are owed again, so the next
        sample of each stream (channel, session, wiring) reports them as a gap; descriptors are
        re-announced."""
        for item in self._items:
            if isinstance(item, _Chunk):
                key, lo = (item.channel_id, item.session_id, item.wiring), item.sample_offset[0]
            elif isinstance(item, _OutboxGap):
                key, lo = (item.channel_id, item.session_id, item._wiring), item.lo
            else:
                continue
            self._expected[key] = min(self._expected.get(key, lo), lo)
        self._items = []
        self._tail = {}
        self._buffered = 0
        self._announced = {}

    def pushes(
        self, *, max_docs: int = MAX_DOCS_PER_PUSH, max_body_bytes: int = MAX_BODY_BYTES
    ) -> list[tuple[LiveChannelsPush, int]]:
        """Split the outbox, in order, into requests of at most ``max_docs`` documents and
        ``max_body_bytes`` of body. Each is paired with how many outbox items it holds, so
        the caller drops exactly those once the server acknowledges them
        (:meth:`consume`). One item bigger than the byte cap alone still goes out alone."""
        out: list[tuple[LiveChannelsPush, int]] = []
        push = LiveChannelsPush()
        count = 0
        size = len(push.body())
        for item in self._items:
            wire = item.wire() if isinstance(item, _Chunk) else item
            wire_bytes = len(wire.model_dump_json().encode("utf-8")) + 1
            if count and (push.docs >= max_docs or size + wire_bytes > max_body_bytes):
                out.append((push, count))
                push = LiveChannelsPush()
                count = 0
                size = len(push.body())
            if isinstance(wire, LiveChannelDescriptor):
                push.channels.append(wire)
            elif isinstance(wire, LiveChannelChunk):
                push.chunks.append(wire)
            else:
                push.gaps.append(wire)
            count += 1
            size += wire_bytes
        if count:
            out.append((push, count))
        return out

    def consume(self, n: int) -> None:
        """Forget the first ``n`` items (acknowledged by the server)."""
        consumed = self._items[:n]
        for item in consumed:
            if isinstance(item, _Chunk):
                self._buffered -= item.data_bytes
        del self._items[:n]
        gone = {id(item) for item in consumed}
        for key, tail in list(self._tail.items()):  # an acknowledged item must not be merged into
            if id(tail) in gone:
                del self._tail[key]


__all__ = [
    "DEFAULT_MAX_BUFFER_BYTES",
    "LIVE_CHANNELS_PATH",
    "LIVE_CHANNELS_WIRE_VERSION",
    "MAX_BODY_BYTES",
    "MAX_CHUNK_BYTES",
    "MAX_DOCS_PER_PUSH",
    "ChannelsOutbox",
    "Key",
    "LiveChannelChunk",
    "LiveChannelDescriptor",
    "LiveChannelGap",
    "LiveChannelsPush",
    "LiveChannelsResponse",
    "descriptor_from_registry",
]
