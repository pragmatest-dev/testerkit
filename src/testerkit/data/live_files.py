"""Live files wire format and outbox — the bench's "a file exists / is growing" feed.

``testerkit forward`` tells the server about files the moment the bench produces them
(``POST /ingest/live/files``). Two kinds:

* **discrete** — a finished file (``FileStore.write``): one ``on_bench`` entry.
* **stream** — an ``open_stream`` sink: a ``streaming`` entry, append-only tail
  ``chunks`` carrying only the new bytes (``data`` is ``None`` for tdms/h5, which are
  progress only), ``gaps`` for ranges the bench could not deliver, then an ``ended`` entry
  carrying the final size.

Every file is identified by its ``uri`` — the same key as the local files catalog. A sink's
uri is valid from construction and rides every frame, so a stream is keyed by uri from its
first frame; entries carry the local catalog columns under their local names
(``size_bytes``, ``extension``, ``instrument_role``, ``instrument_resource_name``,
``attributes``), minus the local filesystem ``path``.

The bytes of a file at rest still arrive through the durable ``POST /ingest/files``. This
module is the ONE definition of the body, imported by the bench pusher and by contract
tests, so neither side hand-writes a second copy. The server validates the same shape
(extra fields are a 422; more than its per-request document cap is a 413).
"""

from __future__ import annotations

import base64
import json
from datetime import datetime
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

LIVE_FILES_WIRE_VERSION = 1
"""``v`` in every body; bumped only by a breaking wire change."""

LIVE_FILES_PATH = "/ingest/live/files"

MAX_CHUNK_BYTES = 512 * 1024
"""Largest decoded ``data`` of one chunk (the server's document-size headroom)."""

MAX_BODY_BYTES = 4 * 1024 * 1024
"""Largest request body the server accepts."""

MAX_DOCS_PER_PUSH = 400
"""Server cap on documents per request: each file entry and each chunk is one."""


class LiveFileDoc(BaseModel):
    """One file entry: a discrete file on the bench, or a stream's state."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["discrete", "stream"]
    state: Literal["on_bench", "streaming", "ended"]
    uri: str = Field(min_length=1, max_length=2048)
    name: str | None = None
    mime: str | None = None
    extension: str | None = None
    format: str | None = None
    """Streams only: ``FileStarted.format``; ``None`` for a discrete file."""
    size_bytes: int | None = Field(default=None, ge=0)
    session_id: str = Field(min_length=1)
    """Every local file is written under a session; a record without one is a bug."""
    run_id: str | None = None
    instrument_role: str | None = None
    instrument_resource_name: str | None = None
    attributes: dict[str, Any] | None = None
    """The local catalog's ``attributes`` column, parsed from its JSON text."""
    created_at: AwareDatetime


class LiveFileChunk(BaseModel):
    """Bytes ``[lo, hi)`` of a streaming file; ``data`` is base64, ``None`` for progress."""

    model_config = ConfigDict(extra="forbid")

    uri: str = Field(min_length=1, max_length=2048)
    lo: int = Field(ge=0)
    hi: int
    data: str | None = None


class LiveFileGap(BaseModel):
    """Bytes ``[lo, hi)`` of a streaming file the bench could not deliver live."""

    model_config = ConfigDict(extra="forbid")

    uri: str = Field(min_length=1, max_length=2048)
    lo: int = Field(ge=0)
    hi: int


class LiveFilesPush(BaseModel):
    """Body of ``POST /ingest/live/files``."""

    model_config = ConfigDict(extra="forbid")

    v: int = LIVE_FILES_WIRE_VERSION
    files: list[LiveFileDoc] = Field(default_factory=list)
    chunks: list[LiveFileChunk] = Field(default_factory=list)
    gaps: list[LiveFileGap] = Field(default_factory=list)

    @property
    def docs(self) -> int:
        """Documents this request costs the server: files + chunks + gaps (gaps counted
        conservatively)."""
        return len(self.files) + len(self.chunks) + len(self.gaps)

    def body(self) -> bytes:
        """The JSON request body (explicit ``null`` for absent fields, which the wire
        contract allows)."""
        return self.model_dump_json().encode("utf-8")


class LiveFilesResponse(BaseModel):
    """The server's reply: documents written, chunks stored, and skipped (already at rest)."""

    written: int = 0
    chunks: int = 0
    skipped: int = 0


class _Chunk:
    """A mutable chunk in the outbox (bytes are joined here, encoded only at send)."""

    __slots__ = ("data", "hi", "lo", "uri")

    def __init__(self, uri: str, lo: int, hi: int, data: bytes | None) -> None:
        self.uri = uri
        self.lo = lo
        self.hi = hi
        self.data: bytearray | None = None if data is None else bytearray(data)

    def wire(self) -> LiveFileChunk:
        data = None if self.data is None else base64.b64encode(bytes(self.data)).decode("ascii")
        return LiveFileChunk(uri=self.uri, lo=self.lo, hi=self.hi, data=data)


_Item = LiveFileDoc | _Chunk | LiveFileGap


class FilesOutbox:
    """Everything owed to the server, in arrival order.

    Adjacent chunks of one uri coalesce (same nullness, contiguous, up to
    ``chunk_max_bytes``) — what makes a send that was in flight cheap to catch up after.
    Memory is bounded: past ``max_buffer_bytes`` of held chunk data a new chunk's bytes
    are not kept and its range becomes a gap (the durable upload still carries the file).
    """

    def __init__(
        self,
        *,
        chunk_max_bytes: int = MAX_CHUNK_BYTES,
        max_buffer_bytes: int = 32 * 1024 * 1024,
    ) -> None:
        self._chunk_max = max(1, min(chunk_max_bytes, MAX_CHUNK_BYTES))
        self._max_buffer = max_buffer_bytes
        self._items: list[_Item] = []
        self._tail: dict[str, _Chunk] = {}  # uri -> last chunk, while still mergeable
        self._buffered = 0
        self.overflowed = 0
        """Chunks converted to gaps because the buffer bound was hit (a metric)."""

    def __len__(self) -> int:
        return len(self._items)

    def add_doc(self, doc: LiveFileDoc) -> None:
        self._tail.pop(doc.uri, None)
        self._items.append(doc)

    def add_gap(self, uri: str, lo: int, hi: int) -> None:
        if hi <= lo:
            return
        self._tail.pop(uri, None)
        self._items.append(LiveFileGap(uri=uri, lo=lo, hi=hi))

    def add_chunk(self, uri: str, lo: int, hi: int, data: bytes | None) -> None:
        """Append bytes ``[lo, hi)``; ``data`` carries them (``None`` = progress only)."""
        if hi <= lo:
            return
        if data is not None and self._buffered + len(data) > self._max_buffer:
            self.overflowed += 1
            self.add_gap(uri, lo, hi)
            return
        if data is None:
            # Progress carries no bytes: nothing to split, merge freely.
            tail = self._tail.get(uri)
            if tail is not None and tail.data is None and tail.hi == lo:
                tail.hi = hi
            else:
                self._append_chunk(_Chunk(uri, lo, hi, None))
            return
        pos = 0
        while pos < len(data):
            tail = self._tail.get(uri)
            room = 0
            if tail is not None and tail.data is not None and tail.hi == lo + pos:
                room = self._chunk_max - len(tail.data)
            if room > 0 and tail is not None and tail.data is not None:
                piece = data[pos : pos + room]
                tail.data += piece
                tail.hi += len(piece)
            else:
                piece = data[pos : pos + self._chunk_max]
                self._append_chunk(_Chunk(uri, lo + pos, lo + pos + len(piece), piece))
            self._buffered += len(piece)
            pos += len(piece)

    def _append_chunk(self, chunk: _Chunk) -> None:
        self._items.append(chunk)
        self._tail[chunk.uri] = chunk

    def discard_discrete(self, uris: set[str]) -> int:
        """Drop on-bench entries whose uri is in ``uris``; returns how many."""
        keep: list[_Item] = []
        dropped = 0
        for item in self._items:
            if isinstance(item, LiveFileDoc) and item.kind == "discrete" and item.uri in uris:
                dropped += 1
            else:
                keep.append(item)
        self._items = keep
        return dropped

    def clear(self) -> None:
        self._items = []
        self._tail = {}
        self._buffered = 0

    def pushes(
        self, *, max_docs: int = MAX_DOCS_PER_PUSH, max_body_bytes: int = MAX_BODY_BYTES
    ) -> list[tuple[LiveFilesPush, int]]:
        """Split the outbox, in order, into requests of at most ``max_docs`` documents and
        ``max_body_bytes`` of body. Each is paired with how many outbox items it holds, so
        the caller drops exactly those once the server acknowledges them
        (:meth:`consume`). One item bigger than the byte cap alone still goes out alone."""
        out: list[tuple[LiveFilesPush, int]] = []
        push = LiveFilesPush()
        count = 0
        size = len(push.body())
        for item in self._items:
            wire = item.wire() if isinstance(item, _Chunk) else item
            wire_bytes = len(wire.model_dump_json().encode("utf-8")) + 1
            if count and (push.docs >= max_docs or size + wire_bytes > max_body_bytes):
                out.append((push, count))
                push = LiveFilesPush()
                count = 0
                size = len(push.body())
            if isinstance(wire, LiveFileDoc):
                push.files.append(wire)
            elif isinstance(wire, LiveFileChunk):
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
        for item in self._items[:n]:
            if isinstance(item, _Chunk) and item.data is not None:
                self._buffered -= len(item.data)
        del self._items[:n]
        self._tail = {}  # an acknowledged chunk must not be merged into


def stream_doc(
    *,
    state: Literal["streaming", "ended"],
    uri: str,
    created_at: datetime,
    name: str | None = None,
    format: str | None = None,
    size_bytes: int | None = None,
    session_id: str,
    run_id: str | None = None,
) -> LiveFileDoc:
    """A stream's ``streaming`` / ``ended`` entry. ``session_id`` is required and
    non-empty (``ValueError`` otherwise)."""
    if not session_id:
        raise ValueError("stream has no session_id")
    return LiveFileDoc(
        kind="stream",
        state=state,
        uri=uri,
        name=name,
        format=format or None,
        size_bytes=size_bytes,
        session_id=session_id,
        run_id=run_id,
        created_at=created_at,
    )


def _catalog_fields(row: dict[str, Any]) -> dict[str, Any]:
    """The local catalog columns of one row (minus the filesystem ``path``), as entry
    fields; ``attributes`` is parsed from its JSON text (``None`` when absent or not an
    object)."""
    created = row.get("created_at")
    if not isinstance(created, datetime):
        raise ValueError("catalog row has no created_at")
    attributes: Any = row.get("attributes")
    if isinstance(attributes, str):
        try:
            attributes = json.loads(attributes)
        except ValueError:
            attributes = None
    session_id = row.get("session_id")
    if not session_id:
        raise ValueError("catalog row has no session_id")
    size = row.get("size_bytes")
    return {
        "uri": str(row["uri"]),
        "name": row.get("name"),
        "mime": row.get("mime"),
        "extension": row.get("extension"),
        "size_bytes": int(size) if isinstance(size, int) else None,
        "session_id": str(session_id),
        "run_id": row.get("run_id"),
        "instrument_role": row.get("instrument_role"),
        "instrument_resource_name": row.get("instrument_resource_name"),
        "attributes": attributes if isinstance(attributes, dict) else None,
        "created_at": created,
    }


def discrete_doc(row: dict[str, Any]) -> LiveFileDoc:
    """An ``on_bench`` entry straight from one files-catalog row
    (``catalog_manager.subscribe_catalog``)."""
    return LiveFileDoc(kind="discrete", state="on_bench", **_catalog_fields(row))


def ended_doc(row: dict[str, Any]) -> LiveFileDoc:
    """A stream's ``ended`` entry carrying its committed catalog row (the same columns a
    discrete file carries; ``format`` stays as the ``streaming`` entry sent it)."""
    return LiveFileDoc(kind="stream", state="ended", **_catalog_fields(row))


__all__ = [
    "LIVE_FILES_PATH",
    "LIVE_FILES_WIRE_VERSION",
    "MAX_BODY_BYTES",
    "MAX_CHUNK_BYTES",
    "MAX_DOCS_PER_PUSH",
    "FilesOutbox",
    "LiveFileChunk",
    "LiveFileDoc",
    "LiveFileGap",
    "LiveFilesPush",
    "LiveFilesResponse",
    "discrete_doc",
    "ended_doc",
    "stream_doc",
]
