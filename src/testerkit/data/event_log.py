"""Event log writer and subscriber protocol.

The EventLog buffers typed events and flushes them as multi-row Arrow
batches to IPC files via ``BufferedIPCWriter`` — shared infrastructure
with ChannelStore's ``_ChannelWriter``.

Subscribers are dispatched immediately on emit; IPC writes are batched.

Storage: ``results/events/{date}/{session_id}-{writer8}_{n}.arrow``, where ``writer8`` is the
first 8 characters of the writer's key and ``n`` counts that writer's files from 0. A file
ends when its log closes, when a write releases it, before the first write after the UTC
date changes, and at 10,000 rows. Its header holds the writing process.
"""

from __future__ import annotations

import contextlib
import itertools
import logging
import os
import re
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import psutil
import pyarrow as pa
import pyarrow.ipc as ipc
from pydantic import AwareDatetime, BaseModel, StrictInt, field_serializer

from testerkit.config_errors import warn
from testerkit.data._append_file import AppendWriter, open_exclusive, read_append, utc_today
from testerkit.data._daemon_lifecycle import TesterKitUpdatedError, _pid_alive
from testerkit.data._event_filters import event_matches_role
from testerkit.data._event_json import read_event_json, write_event_json
from testerkit.data._ipc_writer import (
    BufferedIPCWriter,
    read_ipc_batches,
    read_ipc_salvaging,
)
from testerkit.data.events import (
    EVENT_CATALOG_VERSION,
    EVENT_CATALOG_VERSION_KEY,
    TYPED_PAYLOAD_COLUMNS,
    EventBase,
    RunStarted,
)
from testerkit.data.old_names import check_event_type, upgrade_event_table
from testerkit.data.schema_versions import CURRENT_SCHEMA_VERSION, SchemaStore
from testerkit.execution.step_timeout import held_step_timeout

logger = logging.getLogger(__name__)

# Event WAL IPC storage-ENVELOPE version — the first of events' two coordinates
# (the second is the payload catalog, ``EVENT_CATALOG_VERSION`` in events.py).
# The envelope is the ``_IPC_SCHEMA`` column shape; it goes MAJOR only if the
# ``id`` / ``event_type`` / ``(session_id, writer_key, event_offset)`` ordering
# keys change semantics (rare — new event types/fields ride inside the ``json``
# blob, which is a *catalog* change, not an envelope change). Sourced from the
# central registry (one home); see ``testerkit.data.schema_versions``.
EVENT_LOG_SCHEMA_VERSION = CURRENT_SCHEMA_VERSION[SchemaStore.EVENTS_ENVELOPE]

# Schema for the index columns stored in IPC files.
#
# Envelope fields (id, event_type, occurred_at, received_at,
# session_id, run_id) and the lossless ``json`` payload always exist.
# In addition, every identifier and name field used for cross-event
# traversal is promoted into its own VARCHAR column — see
# :data:`testerkit.data.events.TYPED_PAYLOAD_COLUMNS` for the rationale
# and the list. Promotion duplicates the value (it remains inside
# ``json``) but lets the daemon push WHERE filters down into DuckDB
# instead of returning rows for Python to post-filter.
#
# Two Arrow metadata keys stamp every IPC file with both of events'
# coordinates: ``schema_version`` (the envelope, ``EVENT_LOG_SCHEMA_VERSION``)
# and ``event_catalog_version`` (the payload catalog, ``EVENT_CATALOG_VERSION``)
# — the file is self-describing on both axes. The daemon ingest path selects
# columns by name and is unaffected by schema metadata.
_IPC_SCHEMA = pa.schema(
    [
        ("id", pa.string()),
        ("event_type", pa.string()),
        ("occurred_at", pa.timestamp("us", tz="UTC")),
        ("received_at", pa.timestamp("us", tz="UTC")),
        ("session_id", pa.string()),
        ("run_id", pa.string()),
        # Emit order, stamped by the writer (the emitting client) at append.
        # A writer is one EventLog instance; writer_key (uuid, per instance)
        # keeps concurrent writers of the same session from colliding,
        # event_offset is that writer's monotonic position. Consumers order by
        # (session_id, writer_key, event_offset) — order lives in the DATA, so
        # it's immune to the do_put/ingest insert race (#228) and survives a
        # backend swap. event_number (daemon nextval) stays the insert-order
        # resume cursor, never an emit-order key. Provenance (which station /
        # site) is the existing typed columns, not this key.
        ("writer_key", pa.string()),
        ("event_offset", pa.int64()),
        ("json", pa.string()),
        *((col, pa.string()) for col in TYPED_PAYLOAD_COLUMNS),
    ],
    metadata={
        b"schema_version": EVENT_LOG_SCHEMA_VERSION.encode(),
        EVENT_CATALOG_VERSION_KEY: EVENT_CATALOG_VERSION.encode(),
    },
)

_DEFAULT_FLUSH_THRESHOLD = 50

# Columns older versions wrote and the schema no longer has; all strings.
_RETIRED_COLUMNS = frozenset(
    {"slot_id", "uut_serial", "instrument_id", "node_id", "fixture_id", "station_id"}
)
# The columns that place an event in its writer's order; files from 0.1 have neither.
_ORDER_COLUMNS = frozenset({"writer_key", "event_offset"})

# The header entry of an event file that names the process writing it, as JSON. A file
# without it was written by 0.7, which put the process id in the file's name.
PROCESS_KEY = b"testerkit.process"


class WritingProcess(BaseModel):
    """The value of the :data:`PROCESS_KEY` header entry."""

    pid: StrictInt
    started_at: AwareDatetime

    @field_serializer("started_at")
    def _utc_text(self, value: datetime) -> str:
        return value.astimezone(UTC).isoformat(timespec="microseconds")


def _process_header() -> dict[bytes, bytes]:
    """The header entry for a file this process creates."""
    started = datetime.fromtimestamp(psutil.Process().create_time(), UTC)
    process = WritingProcess(pid=os.getpid(), started_at=started)
    return {PROCESS_KEY: process.model_dump_json().encode()}


# Files whose process entry could not be read and was reported, so each is reported once.
_reported_processes: set[Path] = set()


def _header_process(schema: pa.Schema, path: Path) -> WritingProcess | None:
    """The writing process in the header of the event file ``path``; ``None`` for a file
    without the entry.

    Raises:
        ValueError: the entry is there and cannot be read; logged once for each file.
    """
    raw = (schema.metadata or {}).get(PROCESS_KEY)
    if raw is None:
        return None
    try:
        return WritingProcess.model_validate_json(raw)
    except ValueError as exc:
        if path not in _reported_processes:
            _reported_processes.add(path)
            logger.warning("Unreadable writing process in the header of %s: %s", path, exc)
        raise


# A 0.7 name: ``{session_id}-{pid}.arrow``, and ``..._0001.arrow`` for each later segment.
_EVENT_FILE_STEM = re.compile(r"(?P<stem>.+-(?P<pid>\d+?))(?:_(?P<segment>\d{4,}))?")


def read_event_file(path: Path) -> tuple[pa.Table | None, bool]:
    """:func:`read_ipc_salvaging` for an event file: one whose header is damaged, naming a
    column no version writes or giving one another type, reads as no rows, not complete.

    A file may hold fewer columns than are written now, or retired ones (an older writer's).
    One written under earlier names is returned under the current ones
    (:func:`upgrade_event_table`), so what is read can be sent on beside newer files.
    """
    table, complete = read_ipc_salvaging(path)
    if table is None:
        return None, complete
    with contextlib.suppress(ValueError):
        _header_process(table.schema, path)  # reported; the rows are read all the same
    try:
        table = upgrade_event_table(table)
        names = set(table.schema.names)
        sound = (
            "id" in names
            and len(names) == len(table.schema.names)
            and len(_ORDER_COLUMNS & names) != 1
            and all(_is_event_column(f) for f in table.schema)
        )
    except (ValueError, KeyError, TypeError):  # a header that is not text, or damaged old rows
        sound = False
    return (table, complete) if sound else (None, False)


def _is_event_column(column: pa.Field) -> bool:
    if column.name in _RETIRED_COLUMNS:
        return column.type == pa.string()
    return (
        _IPC_SCHEMA.get_field_index(column.name) >= 0
        and column.nullable
        and column.type == _IPC_SCHEMA.field(column.name).type
    )


def event_file_may_be_written(path: Path) -> bool:
    """Whether the writer of the event file ``path`` may still add to it.

    Not when the file ended with its end marker, or when its writer has a later file.
    Otherwise while the process its header names is running and is not a later one given
    the same id. For a 0.7 file the name carries the process id, and a writer that has
    started a later segment has moved on.
    With a process entry that cannot be read, a file without its end marker may be written:
    that costs another look, where the other answer could lose events. No id is guessed from
    the name.
    """
    found = read_append(path)
    if found is not None:
        try:
            process = _header_process(found.schema, path)
        except ValueError:
            return not found.closed and not _has_later_file(path)
        if process is not None:
            return (
                not found.closed and not _has_later_file(path) and _may_be_writer(process.pid, path)
            )
    match = _EVENT_FILE_STEM.fullmatch(path.stem)
    if match is None or not _may_be_writer(int(match["pid"]), path):
        return False
    later = int(match["segment"] or 0) + 1
    return not path.with_name(f"{match['stem']}_{later:04d}.arrow").exists()


def _has_later_file(path: Path) -> bool:
    """Whether the writer of ``path``, a ``{stem}_{n}.arrow`` file, has started the next one,
    in this date folder or a later one."""
    stem, _, number = path.stem.rpartition("_")
    if not stem or not number.isdigit():
        return False
    return any(path.parent.parent.glob(f"*/{stem}_{int(number) + 1}.arrow"))


def _may_be_writer(pid: int, path: Path) -> bool:
    """Whether the process ``pid`` is running and can be the one that wrote ``path``."""
    if not _pid_alive(pid):
        return False
    try:
        # A writer starts before it writes: a process younger than the file is another one.
        return psutil.Process(pid).create_time() <= path.stat().st_mtime
    except (psutil.Error, OSError):
        return True  # not known: take the process for the writer


_DEFAULT_MAX_ROWS_PER_SEGMENT = 10_000


class _EventIPCWriter(BufferedIPCWriter):
    """IPC writer of one EventLog, with an optional post-flush callback.

    Its files are ``{log_dir}/{date}/{stem}_{n}.arrow``, each created exclusively. A new one
    starts after the current one is released, at the UTC date change, and after a flush that
    brings it to ``max_rows_per_segment`` rows, which bounds what is read again when a file
    changes.
    """

    def __init__(
        self,
        log_dir: Path,
        stem: str,
        schema: pa.Schema,
        flush_threshold: int = 50,
        max_rows_per_segment: int = _DEFAULT_MAX_ROWS_PER_SEGMENT,
        on_flush: Callable[[pa.RecordBatch], None] | None = None,
    ) -> None:
        super().__init__(log_dir, schema, flush_threshold=flush_threshold)
        self._written = 0  # rows of the buffer already in the file
        self._on_flush_cb = on_flush
        self._log_dir = log_dir
        self._stem = stem
        self._segment = 0
        self._date = utc_today()
        self._closed_paths: list[Path] = []
        self._max_rows_per_segment = max_rows_per_segment
        self._segment_rows = 0

    @property
    def path(self) -> Path:
        """The current file, or the next one to be written once it was released."""
        return self._log_dir / self._date / f"{self._stem}_{self._segment}.arrow"

    @property
    def all_paths(self) -> list[Path]:
        """Released files (each has a valid Arrow EOS and is fully readable)."""
        return list(self._closed_paths)

    def _ensure_writer(self) -> ipc.RecordBatchStreamWriter | AppendWriter:
        if self._closed:
            raise ValueError(f"the writer for {self.path} is closed")
        today = utc_today()
        if today > self._date:  # never back: a clock set back keeps the newest folder
            self._end_segment()
            self._date = today
        if self._writer is None:
            metadata = {**(self._schema.metadata or {}), **_process_header()}
            schema = self._schema.with_metadata(metadata)
            while self._writer is None:
                try:
                    self._writer = open_exclusive(self.path, schema)
                except FileExistsError:
                    if not self.path.exists():
                        raise  # not the file's name: a file where the folder should be
                    self._segment += 1  # taken: asking again for it would never end
        return self._writer

    @held_step_timeout()
    def write_buffered(self) -> None:
        """Write the buffered rows to the file now. They stay buffered: ``on_flush`` gets
        them with their group."""
        with self._lock:
            if len(self._buffer) > self._written:
                self._write(self._batch(self._buffer[self._written :]))
                self._written = len(self._buffer)

    def _batch(self, rows: list[dict[str, object]]) -> pa.RecordBatch:
        return pa.record_batch(
            {col: [r[col] for r in rows] for col in self._schema.names},
            schema=self._schema,
        )

    def _write(self, batch: pa.RecordBatch) -> None:
        self._ensure_writer().write_batch(batch)
        self._row_count += batch.num_rows

    def _flush_unlocked(self) -> pa.RecordBatch | None:
        """The base class's flush, leaving out of the file what is in it already."""
        if not self._buffer:
            return None
        batch = self._batch(self._buffer)
        if len(self._buffer) > self._written:
            self._write(batch.slice(self._written))
        self._buffer.clear()
        self._written = 0
        self._on_flush(batch)
        return batch

    def _on_flush(self, batch: pa.RecordBatch) -> None:
        if self._on_flush_cb is not None:
            try:
                self._on_flush_cb(batch)
            except TesterKitUpdatedError as exc:
                # Logged, not a warning: a ``filterwarnings = error`` project keeps its run.
                logger.warning("%s", exc)
            except Exception as exc:
                warn(f"on_flush callback failed: {exc}", stacklevel=2)
        # Rotate when the current file hits the row limit.
        self._segment_rows += batch.num_rows
        if self._max_rows_per_segment > 0 and self._segment_rows >= self._max_rows_per_segment:
            self._end_segment()

    def _end_segment(self) -> None:
        """Release the current file; the next write opens the next one (lock held)."""
        self._segment_rows = 0
        path = self.path
        if self._close_stream():
            self._closed_paths.append(path)
            self._segment += 1


class EventSubscriber:
    """Internal base class for event log materializers.

    Used by the ``testerkit export`` CLI replay path (per-format
    converters in :mod:`testerkit.data.exporters` — csv/json/stdf/hdf5/
    tdms/mdf4/atml). The canonical run materializer (parquet + DuckDB
    index) is now owned by the runs service and doesn't go through this
    base class.

    **Not a public extension protocol.** The set of supported formats
    is fixed by the package. Third-party packages should not subclass
    this; adding a new format requires editing
    :mod:`testerkit.data.exporters`.
    """

    format_name: str
    event_types: set[type]

    # What the format's writer library raises for a file it cannot write, beside
    # ``OSError`` and ``ValueError``.
    write_errors: tuple[type[Exception], ...] = ()

    _registry: dict[str, type[EventSubscriber]] = {}
    """Maps format_name → subscriber class. Populated by __init_subclass__."""

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        if hasattr(cls, "format_name") and cls.format_name:
            existing = EventSubscriber._registry.get(cls.format_name)
            if existing is not None and existing is not cls:
                warn(
                    f"EventSubscriber.format_name={cls.format_name!r} is "
                    f"already registered to {existing.__module__}."
                    f"{existing.__qualname__}; overriding with "
                    f"{cls.__module__}.{cls.__qualname__}",
                    stacklevel=2,
                )
            EventSubscriber._registry[cls.format_name] = cls

    @staticmethod
    def _short_run_id(run_id: UUID | None) -> str:
        """Return the first 8 characters of a run ID, for use in output filenames."""
        return str(run_id)[:8] if run_id else "unknown"

    def open(self) -> None: ...

    def on_event(self, event: EventBase) -> None:  # noqa: ARG002
        raise NotImplementedError

    def close(self) -> None: ...


class EventLog:
    """Buffers events, flushes as batched Arrow IPC writes.

    Files are date-partitioned and scoped to the writer:
    ``{date}/{session_id}-{writer8}_{n}.arrow``. Each writer creates its own files,
    so concurrent orchestrator + worker processes never clobber each other.
    """

    def __init__(
        self,
        log_dir: Path,
        session_id: UUID,
        flush_threshold: int = _DEFAULT_FLUSH_THRESHOLD,
        on_emit: Callable[[EventBase], None] | None = None,
        on_flush: Callable[[pa.RecordBatch], None] | None = None,
    ) -> None:
        self.log_dir = log_dir
        self._session_id = session_id
        self._on_emit = on_emit
        self._on_flush = on_flush
        # UTC date dir — disk is canonical UTC; only UIs localize.
        (self.log_dir / utc_today()).mkdir(parents=True, exist_ok=True)
        self._writer_key = str(uuid4())
        self._ipc = _EventIPCWriter(
            log_dir,
            f"{session_id}-{self._writer_key[:8]}",
            _IPC_SCHEMA,
            flush_threshold=flush_threshold,
            on_flush=on_flush,
        )
        self._subscribers: list[EventSubscriber] = []
        self._failed: set[EventSubscriber] = set()
        # This EventLog is one writer of its session. writer_key (uuid, per
        # instance) disambiguates concurrent writers of the same session;
        # event_offset is this writer's position in its log. Several threads
        # emit into one log (channel checkpoint timer, daemon sweeps), so the
        # offset is taken under _append_lock together with the buffer append:
        # rows reach the file in offset order, and a row that fails to build
        # never takes an offset. The forwarder's cursor and the server's
        # per-writer high-water mark both rely on that order.
        self._offset_counter = itertools.count()
        self._append_lock = threading.Lock()
        # Item 1d: events no longer own a ref dir. Pre-Position-2 events
        # held raw blob payloads and ``save_ref`` wrote them under
        # ``events/{date}/{session_id}_ref/``. Under Position 2 + C-3b
        # all blobs route through FileStore at the verb layer
        # (Context.observe / observer._store_value); events carry the
        # ``file://`` URI string and the EventLog has nothing of its own
        # to claim-check.

    @property
    def session_id(self) -> UUID:
        """The session this log writes for — set at construction, immutable."""
        return self._session_id

    @property
    def writer_key(self) -> str:
        """The id of this writer (one producing process), set at construction."""
        return self._writer_key

    @property
    def path(self) -> Path:
        return self._ipc.path

    def emit(self, event: EventBase) -> pa.RecordBatch | None:
        """Stamp received_at, buffer for IPC, dispatch to subscribers.

        Returns the flushed batch if the buffer hit the threshold, or
        None if the event was just buffered.
        """
        return self._emit(event, release_file=False)

    def emit_and_release(self, event: EventBase) -> None:
        """:meth:`emit`, with the event written and the file closed before returning.

        This writer is kept: a later emit opens its next file with the same
        ``writer_key`` and the next ``event_offset``.
        """
        self._emit(event, release_file=True)

    def _emit(self, event: EventBase, *, release_file: bool) -> pa.RecordBatch | None:
        event.received_at = datetime.now(UTC)

        row = {
            "id": str(event.id),
            "event_type": event.event_type,  # type: ignore[attr-defined]
            "occurred_at": event.occurred_at,
            "received_at": event.received_at,
            "session_id": str(event.session_id),
            "run_id": str(event.run_id) if event.run_id else None,
            "writer_key": self._writer_key,
            "json": write_event_json(event),
        }
        row.update(event.typed_payload_values())
        # The time limit is held only while a lock is taken: a subscriber that hangs is
        # still interrupted.
        with held_step_timeout(), self._append_lock:
            row["event_offset"] = next(self._offset_counter)
            batch = self._ipc.append(row, release_file=release_file)
            if isinstance(event, RunStarted):
                # Sent at once too: the runs service ends a killed run it knows of, and reads
                # the rest from this file.
                batch = self._ipc.flush() or batch
            elif event.saved_at_once:
                self._ipc.write_buffered()

        for sub in self._subscribers:
            if sub in self._failed:
                continue
            if type(event) not in sub.event_types:
                continue
            try:
                sub.on_event(event)
            except Exception as exc:
                self._failed.add(sub)
                warn(
                    f"EventSubscriber '{sub.format_name}' failed on {type(event).__name__}: {exc}",
                    stacklevel=2,
                )

        # Notify store-level callback (bridges EventLog → EventStore subscribers)
        if self._on_emit is not None:
            try:
                self._on_emit(event)
            except Exception as exc:
                warn(f"on_emit callback failed: {exc}", stacklevel=2)

        return batch

    def flush(self) -> pa.RecordBatch | None:
        """Flush buffered events to IPC file. Returns the batch, or None."""
        return self._ipc.flush()

    def add_subscriber(self, sub: EventSubscriber) -> None:
        """Register a subscriber and call open().

        If open() raises, the subscriber is not registered and the
        exception propagates to the caller.
        """
        sub.open()
        self._subscribers.append(sub)

    def events(
        self,
        *,
        event_type: str | None = None,
        role: str | None = None,
    ) -> list[dict]:
        """Read events from this session's Arrow IPC file + buffer.

        Args:
            event_type: Filter by event_type (e.g. "channel.started").
            role: Filter by instrument role (checks role,
                  instrument_role, and channel_id prefix).

        Returns:
            List of event dicts, oldest first.

        Raises:
            ConfigError: *event_type* is an old name, or no event type.
        """
        check_event_type(event_type)
        events: list[dict] = []

        # Read all released files (each has a valid Arrow EOS) plus the
        # current (possibly still-open) one.
        seg_paths = self._ipc.all_paths + [self._ipc.path]
        seen: set[str] = set()
        for seg_path in seg_paths:
            table = read_ipc_batches(seg_path)
            if table is None:
                continue
            table = upgrade_event_table(table)
            json_col = table.column("json")
            type_col = table.column("event_type")
            id_col = table.column("id")
            for j in range(table.num_rows):
                row_id = id_col[j].as_py()
                if row_id in seen:
                    continue
                seen.add(row_id)
                if event_type and type_col[j].as_py() != event_type:
                    continue
                try:
                    evt = read_event_json(json_col[j].as_py())
                except (ValueError, TypeError):
                    continue
                if role and not event_matches_role(evt, role):
                    continue
                events.append(evt)

        # Include unflushed buffer
        for row in self._ipc.buffer:
            json_str = row.get("json")
            if not isinstance(json_str, str) or not json_str:
                continue
            if event_type and row.get("event_type") != event_type:
                continue
            try:
                evt = read_event_json(json_str)
            except (ValueError, TypeError):
                continue
            if role and not event_matches_role(evt, role):
                continue
            events.append(evt)

        return events

    def close(self) -> None:
        """Close all subscribers, flush buffer, close the Arrow IPC file."""
        for sub in self._subscribers:
            try:
                sub.close()
            except Exception as exc:
                warn(
                    f"EventSubscriber '{sub.format_name}' close failed: {exc}",
                    stacklevel=2,
                )
        self._ipc.close()
