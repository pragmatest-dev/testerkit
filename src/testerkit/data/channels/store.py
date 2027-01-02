"""Channel store — streaming Arrow IPC with live subscriptions.

Producers write directly via write(). Stores data in per-channel Arrow IPC
files, one growing file per stream and writer, with flexible per-channel schemas
inferred from the first write.
Supports live in-process subscriptions via on_channel().
"""

from __future__ import annotations

import bisect
import contextlib
import logging
import numbers
import socket
import threading
import time
import weakref
from collections.abc import Callable, Hashable, Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from testerkit.data.event_log import EventLog
from uuid import UUID, uuid4

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.flight as flight
import pyarrow.ipc as ipc
from filelock import Timeout

from testerkit.config_errors import warn
from testerkit.data._append_file import (
    AppendWriter,
    _process_header,
    open_exclusive,
    read_append,
    utc_today,
)
from testerkit.data._daemon_lifecycle import TesterKitUpdatedError
from testerkit.data._ipc_writer import BufferedIPCWriter
from testerkit.data._push_relay import PushRelay
from testerkit.data.channels import flight_manager
from testerkit.data.channels.index import ChannelIndex, _to_utc
from testerkit.data.channels.models import (
    CHANNEL_SCHEMA_VERSION,
    CHANNELS_PUT_COMMAND,
    OWN_COLUMNS,
    SCALAR_SCHEMA,
    SEGMENT_NOTIFY_KEY,
    SEGMENT_PATH_COLUMN,
    WRITER_KEY_METADATA,
    ChannelDescriptor,
    ChannelKind,
    ChannelSample,
    StreamKey,
    WiringFilter,
    _as_type,
    _infer_schema,
    _int_to_float,
    _leaf_kind,
    _plain,
    _prototype,
    _value_type_for,
    _with_record_fields,
    batch_row_to_sample,
    encode_value,
    parse_channel_kind,
    sample_schema,
    samples_to_batch,
    stamp_wiring,
    stream_key,
)
from testerkit.data.channels.window import m4_table
from testerkit.data.data_dir import channels_folder
from testerkit.data.events import ChannelCheckpointed, ChannelEnded, ChannelStarted
from testerkit.data.models import Waveform
from testerkit.data.ref import classify_value, parse_channel_uri, stream_uri
from testerkit.env_vars import read_yes_or_no
from testerkit.execution.step_timeout import held_step_timeout
from testerkit.models.data_options import ChannelOptions
from testerkit.utils.renamed_keywords import renamed_keywords

logger = logging.getLogger(__name__)

# After a failed push, the service is looked up again this often at most.
_FLIGHT_LOOKUP_INTERVAL_S = 5.0
_WRITE_ERRORS = (OSError, pa.ArrowException)  # type: ignore[attr-defined]
_OLD_WRITE_KEYWORDS = {
    "resource": "instrument_resource_name",
    "sample_interval": "sample_interval_seconds",
    "source": "driver_method",
}
# Columns every segment row has; the others carry the written value. The spacing of a list is
# written with its value.
_ENVELOPE = OWN_COLUMNS - {"sample_interval_seconds"}


def _instead_of_a_channel(value: Any) -> str:
    """What to do with a value no channel holds. The calls it prints run as written."""
    if isinstance(value, Waveform):
        return (
            "Record it with observe, which puts it in a channel: in a test, "
            "from testerkit import observe; observe(name, value); "
            "in a connect() block, station.observe(name, value)"
        )
    # Lazy: the FileStore package is not needed to write a channel.
    from testerkit.data.files.serializers import _is_pil_image

    if isinstance(value, (bytes, Path)) or _is_pil_image(value):
        return "Save it as a file: from testerkit import files; files.write(name, value)"
    return "Use file:// refs for non-numeric data."


class _ChannelWriter(BufferedIPCWriter):
    """Manages streaming IPC output for a single channel.

    Its files are ``{date}/{stem}_{n}.arrow``, append files (see
    :mod:`testerkit.data._append_file`): each flush adds batches to one growing file, which
    readers read as far as it is written. A file ends, with its end marker, when the writer
    closes, before the first write after the UTC date changes, and when the values change
    type or gain a field. After a write that failed it is left without the marker. A file is
    created exclusively: a taken name takes the next ``n``, so no file is ever overwritten.
    """

    def __init__(
        self,
        channel_id: str,
        value_type: str,
        schema: pa.Schema,
        channels_dir: Path,
        stem: str,
        flush_threshold: int = 100,
        flush_interval: float = 1.0,
        on_file_changed: Callable[[Path], None] | None = None,
    ) -> None:
        super().__init__(
            path=channels_dir,
            schema=schema,
            flush_threshold=flush_threshold,
            flush_interval=flush_interval,
        )
        self.channel_id = channel_id
        self.value_type = value_type
        self._on_file_changed = on_file_changed
        self._channels_dir = channels_dir
        # One writer's files of one stream: ``{name}[~{wiring}]_{session8}-{writer8}``.
        self._stem = stem
        self._segment = 0
        # UTC date dir — disk is canonical UTC; only UIs localize.
        self._date = utc_today()
        self._closed_paths: list[Path] = []
        self._file_has_batch = False
        # Channels buffer whole RecordBatches (the columnar write core builds
        # them) and write them once buffered rows reach the threshold — so
        # per-sample writes accumulate into one write instead of one each,
        # while staying queryable in memory before the flush (the analogue of the
        # base's per-row dict buffer, which channels no longer use).
        self._pending_batches: list[pa.RecordBatch] = []
        self._pending_rows = 0
        # False once an integer was written that a float column cannot be sure to hold.
        self._ints_fit_floats = True

    @property
    def path(self) -> Path:
        """The current file, or the next one to be written once it ended."""
        return self._channels_dir / self._date / f"{self._stem}_{self._segment}.arrow"

    @property
    def all_paths(self) -> list[Path]:
        """Every file this writer started: the ones it left and the open one."""
        return [*self._closed_paths, *([self.path] if self._writer is not None else [])]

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
                    self._file_has_batch = False
                except FileExistsError:
                    if not self.path.exists():
                        raise  # not the file's name: a file where the folder should be
                    self._segment += 1  # taken: asking again for it would never end
        return self._writer

    def append_batch(self, batch: pa.RecordBatch) -> pa.RecordBatch:
        """Buffer a columnar batch; write once buffered rows reach the threshold
        (or the idle timer fires). Overrides the base's immediate write so small
        blocks coalesce into one write instead of one each."""
        with self._lock:
            if self._closed:
                self._warn_dropped(batch.num_rows)
                return batch
            if self._ints_fit_floats and self.value_type in ("int", "list[int]"):
                self._ints_fit_floats = _fit_floats(batch.column("value"))
            self._pending_batches.append(batch)
            self._pending_rows += batch.num_rows
            if self._pending_rows >= self._flush_threshold:
                self._flush_pending()
            elif self._timer is None:
                self._start_timer()
        return batch

    def _flush_pending(self) -> None:
        """Add the buffered batches to the file. Caller holds lock.

        A write that fails leaves the file as it is, without its end marker: a part of the
        batch can be in it. The batches not written stay buffered, and go into the next
        file."""
        if not self._pending_batches:
            return
        self._cancel_timer()
        # One batch for each flush: it is in the file whole, or still buffered.
        combined = pa.Table.from_batches(self._pending_batches).combine_chunks().to_batches()
        self._pending_batches = combined or self._pending_batches[-1:]
        writer = self._ensure_writer()
        flushed = self._pending_batches[-1]
        while self._pending_batches:
            batch = self._pending_batches[0]
            try:
                writer.write_batch(batch)
            except BaseException:
                self._leave_file()
                raise
            self._file_has_batch = True
            del self._pending_batches[0]
            self._pending_rows -= batch.num_rows
            self._row_count += batch.num_rows
        self._on_flush(flushed)

    def _leave_file(self) -> None:
        """Release the file without ending it (lock held). A file no batch reached is removed
        and keeps its number: on a full disk each try would leave another empty one."""
        writer, self._writer = self._writer, None
        if isinstance(writer, AppendWriter):
            with contextlib.suppress(*_WRITE_ERRORS):
                writer.abandon()
        if not self._file_has_batch:
            # A reader that holds the file (Windows) stops the delete: the next open then
            # finds the name taken and takes the next number.
            with contextlib.suppress(OSError):
                self.path.unlink(missing_ok=True)
            return
        self._closed_paths.append(self.path)
        self._segment += 1

    def can_take(self, value_type: str) -> bool:
        """Whether values of ``value_type`` can follow: the same type, or floats after
        integers that all read back exactly beside them."""
        return value_type == self.value_type or (
            self._ints_fit_floats and _int_to_float(self.value_type, value_type)
        )

    def continue_as(self, schema: pa.Schema, value_type: str) -> None:
        """End the current file and write the next ones with ``schema``. The ended
        files keep the type they were written with."""
        with self._lock:
            self._flush_pending()
            self._end_segment()
            self._schema = schema
            self.value_type = value_type

    def _timer_flush(self) -> None:
        """Idle-timer flush — drains the pending batches (not the dict buffer)."""
        with self._lock:
            self._timer = None
            self._flush_pending()

    def read_tables(self) -> list[pa.Table]:
        """What this writer holds: its files, then the batches not written yet. The lock is
        held only to note which files there are, how far the open one is written and what is
        buffered, so a long read holds up no write; what is written meanwhile is left out."""
        with self._lock:
            ends: list[tuple[Path, int | None]] = [(path, None) for path in self._closed_paths]
            if self._writer is not None:
                with contextlib.suppress(OSError):
                    ends.append((self.path, self.path.stat().st_size))
            pending = list(self._pending_batches)
        tables: list[pa.Table] = []
        for path, end in ends:
            try:
                found = read_append(path)
            except OSError:
                continue
            if found is None:
                continue
            batches = found.batches
            if end is not None:
                batches = batches[: bisect.bisect_right(found.offsets, end)]
            tables.append(pa.Table.from_batches(batches, schema=found.schema))
        if pending:
            tables.append(pa.Table.from_batches(pending))
        return tables

    def close(self) -> int:
        """Flush pending batches, then end the open file."""
        with self._lock:
            self._cancel_timer()
            self._flush_pending()
            self._closed = True
            self._end_segment()
        return self._row_count

    def _on_flush(self, batch: pa.RecordBatch) -> None:
        """The file grew: say so."""
        del batch  # only the parent's signature requires it
        if self._on_file_changed is not None:
            self._on_file_changed(self.path)

    def _end_segment(self) -> None:
        """End the current file with its end marker; the next write opens the next one
        (lock held)."""
        path = self.path
        if self._close_stream():
            self._closed_paths.append(path)
            self._segment += 1
            if self._on_file_changed is not None:
                self._on_file_changed(path)


def _fit_floats(ints: pa.Array) -> bool:
    """Whether every integer is within the range where a float holds each one exactly."""
    leaves = ints.flatten() if pa.types.is_list(ints.type) else ints
    span = pc.min_max(leaves).as_py()  # type: ignore[attr-defined]  # stubs omit it
    return span["min"] is None or (span["min"] >= -(2**53) and span["max"] <= 2**53)


def _with_float_value(schema: pa.Schema) -> pa.Schema:
    """``schema`` with its integer ``value`` column as floats."""
    index = schema.get_field_index("value")
    is_list = pa.types.is_list(schema.field(index).type)
    leaf = pa.float64()
    return schema.set(index, schema.field(index).with_type(pa.list_(leaf) if is_list else leaf))


def _finalize_channel_store(push_relay: PushRelay) -> None:
    """Best-effort teardown for a ChannelStore that was never close()d.

    Bound via weakref.finalize to the PushRelay object (never to self). The
    relay is the only resource that won't self-clean on GC — a running thread
    keeps itself alive. Once it's stopped, the held writers / flight client are
    unreferenced and collected, and the daemon prunes our dead ref like the
    other daemons.
    """
    try:
        push_relay.close()
    except Exception:  # noqa: BLE001 — best-effort finalizer
        pass


def also_saying(exc: Exception, sentence: str) -> Exception:
    """An error of the kind of *exc* whose message goes on with *sentence*."""
    message = f"{str(exc).rstrip('.')}. {sentence}"
    try:
        return type(exc)(message)
    except Exception:  # noqa: BLE001 - a kind that is not made from one message
        return RuntimeError(message)


def _not_saved(samples: int, channel_id: str) -> str:
    """What an error says of samples that were refused."""
    count = "1 sample" if samples == 1 else f"{samples} samples"
    return f"{count} of '{channel_id}' {'was' if samples == 1 else 'were'} not saved"


class ChannelStore:
    """Streaming Arrow IPC store for instrument channel data.

    Features:
    - Flexible per-channel schemas (inferred from first write)
    - Streaming writes (flush every N rows)
    - Per-channel descriptors (unit, role) on the segment schema metadata
    - Live in-process subscriptions via on_channel()
    - Mid-session query() merging flushed files + in-memory buffer
    """

    def __init__(  # noqa: PLR0913
        self,
        data_dir: Path,
        session_id: UUID,
        flush_threshold: int | None = None,
        *,
        options: ChannelOptions | None = None,
        serve: bool = False,
        host: str = "127.0.0.1",
        port: int = 0,
        event_log: EventLog | None = None,
        index: bool = False,
        station_hostname: str | None = None,
        checkpoint_interval_seconds: float | None = None,
        site_index: int | None = None,
    ) -> None:
        # Parent-only convention — caller passes the results parent
        # (containing ``runs/``, ``channels/``, ``events/`` …); the
        # store owns its ``channels/`` subdir. Mirrors RunStore /
        # StepsQuery / MeasurementsQuery / EventStore.
        self._channels_dir = channels_folder(data_dir)
        self._session_id = session_id
        # The store runs in the producer process, so its own host IS the channel's
        # host — resolve it here rather than depending on a station config (which
        # not every producer path has). Tests may pass an explicit value.
        self._station_hostname = station_hostname or socket.gethostname()
        # The number of the producing site of a multi-site launch, None in every
        # other session. Every stream this store writes carries it as part of its identity:
        # a stream is its producer (session + site) plus its signal (Y218 (104)).
        self._site_index = site_index
        # One process is one writer of its session: the id of its event log, or its own
        # without a log. It is in every file name, sample and link the store writes, and
        # each writer counts its own sample offsets.
        self._writer_key = event_log.writer_key if event_log else str(uuid4())
        # Producer-local data options (testerkit.yaml ``channels:``). An explicit
        # ``flush_threshold`` overrides ``options.writer_flush_threshold`` — the
        # one knob with a direct shortcut, since it's the dominant test lever.
        self._options = options or ChannelOptions()
        self._flush_threshold = (
            flush_threshold if flush_threshold is not None else self._options.writer_flush_threshold
        )
        # Streams are keyed by name + wiring (Y218 (22), (56)); subscribers and the
        # offset counter stay keyed by the channel name.
        self._writers: dict[StreamKey, _ChannelWriter] = {}
        self._own_segments: dict[StreamKey, list[Path]] = {}
        self._registry: dict[StreamKey, ChannelDescriptor] = {}
        # Per-stream monotonic write position (Y218 (79)): each stream (name +
        # wiring) has its own contiguous counter. This store is session-scoped, so
        # one counter per stream mirrors EventStore's per-writer event_offset;
        # next() on itertools.count is atomic under the GIL, so concurrent writes
        # to one stream get distinct values.
        # The offset of each stream's next sample.
        self._channel_seq: dict[StreamKey, int] = {}
        # Samples that an open ``channels.stream`` sink still holds: they have no offset yet.
        self._waiting: dict[StreamKey, int] = {}
        # Guards the two counts above. Nothing else is called while it is held.
        self._offsets_lock = threading.Lock()
        self._write_locks: dict[StreamKey, threading.RLock] = {}
        self._subscribers: dict[str, list[Callable[[ChannelSample], None]]] = {}
        self._global_subscribers: list[Callable[[ChannelSample], None]] = []
        # Batch-level taps (whole RecordBatch per received chunk) — the
        # cross-process fan-out registers here so it relays a batch once instead
        # of re-exploding to per-sample deliveries.
        self._batch_subscribers: dict[str, list[Callable[[str, pa.RecordBatch], None]]] = {}
        self._global_batch_subscribers: list[Callable[[str, pa.RecordBatch], None]] = []
        self._serve = serve
        self._flight_host = host
        self._flight_port = port
        self._flight_location: str | None = None
        self._flight_client: flight.FlightClient | None = None
        # Persistent per-channel do_put writers — held open across samples so a
        # high-rate scalar producer pays the Flight stream handshake once per
        # channel, not once per sample. The batch schema is the fixed
        # ``sample_schema()`` (value is always JSON utf8), so a held stream
        # accepts every later sample. Assumes one producer thread per store
        # (the existing single-writer model); not shared across threads.
        self._flight_writers: dict[StreamKey, flight.FlightStreamWriter] = {}
        # Position 2 (item 4b): ChannelStore owns ChannelStarted /
        # ChannelEnded emission because per-(channel, session)
        # tracking lives here naturally — the registry already records
        # first write. Any writer path (observer.read /
        # Context.stream / channels.write / FileStore stream sink)
        # gets the right lifecycle events without coordinating its
        # own tracker. ``event_log`` may be ``None`` for tests /
        # bringup paths with no session event log.
        self._event_log = event_log
        # Stream liveness checkpoint: when set, the write path emits one
        # ``ChannelCheckpointed`` (carrying sample_offset) per ``checkpoint_interval_seconds``
        # of off-spine writing, so a long active channel stream renews the session
        # lease instead of going silent on the spine. ``_last_spine_emit`` tracks
        # the store's most recent event-log emission (ChannelStarted / checkpoint
        # / ChannelEnded) — any of them resets the cadence clock.
        self._checkpoint_interval_seconds = checkpoint_interval_seconds
        self._last_spine_emit: datetime | None = None
        # First-write run_id per channel — pairs with ChannelEnded
        # on session-end so the two events carry the same run context.
        # ``None`` for channels written outside any run (daemon writes,
        # interactive bringup).
        self._channel_run_ids: dict[StreamKey, UUID | None] = {}
        self._closed = False
        # The open ``channels.stream`` sinks: they hold samples that ``close`` saves first.
        self._sinks: weakref.WeakSet[Any] = weakref.WeakSet()
        self._next_flight_lookup = 0.0
        # Lazy daemon spin: the store object is cheap, but ``open()`` (Flight
        # serve + push thread) is the ~per-session cost. A session that writes
        # zero channels must spin no daemon, so ``open()`` is deferred to the
        # first append (see ``_append_and_publish``) and is idempotent.
        self._opened = False

        # Warm DuckDB index — the session-less reader (``ChannelIndex``) the
        # store composes when indexing is enabled: the daemon indexes producer
        # files and serves at-rest query (Opt 1 — no second segment copy), and
        # warm-index tests write + index through one object. The index is a
        # derived cache (producer IPC files are the durable truth); ``None`` on a
        # pure producer (``serve=True`` writers persist + push, no local index).
        self._index = ChannelIndex(self._channels_dir) if index else None

        # The synchronous daemon push is OFF the write path: write() enqueues the
        # sample and a background thread does the Flight do_put, so capture runs
        # at durable-append speed regardless of daemon/subscriber drain. The live
        # feed drops on overflow (live = from-now); the durable segment is whole.
        # Default on; TESTERKIT_CHANNELS_SYNC_PUSH=1 forces the inline sync push
        # (A/B benchmarking + rollback).
        self._async_push = not read_yes_or_no("TESTERKIT_CHANNELS_SYNC_PUSH")
        self._push_relay: PushRelay | None = None
        self._finalizer: weakref.finalize | None = None

    @property
    def writer_key(self) -> str:
        """The id of this writer (one producing process)."""
        return self._writer_key

    def open(self, *, scan: bool = True) -> None:
        if self._opened:
            return
        self._channels_dir.mkdir(parents=True, exist_ok=True)
        if self._index is not None:
            self._index.open(scan=scan)
        if self._serve:
            self._connect_or_serve()
            if self._async_push and self._flight_location is not None:
                # Weakref the relay's flush back-ref so the relay (a live thread)
                # doesn't pin the store — else the store can never be GC'd and the
                # finalizer below never fires. Behaviour is identical while the
                # store is alive; after it's collected there's nothing to flush.
                _self_ref = weakref.ref(self)

                def _relay_flush(key: Hashable, items: list) -> None:
                    s = _self_ref()
                    if s is not None and isinstance(key, StreamKey):
                        s._push_flush(key, items)

                self._push_relay = PushRelay(
                    flush=_relay_flush,
                    key=lambda item: item[0],
                    weight=lambda item: item[1].num_rows,
                    max_weight=self._options.push_max_rows,
                    max_wait=self._options.push_max_wait_seconds,
                    queue_max=self._options.push_queue_max,
                    thread_name="channel-pusher",
                )
                # Safety net: a producer that forgets close() (e.g. a notebook
                # script doing ChannelStore(..., serve=True)) won't leak the
                # pusher thread. weakref.finalize fires on GC or interpreter exit;
                # bound to the relay object, never self.
                self._finalizer = weakref.finalize(self, _finalize_channel_store, self._push_relay)
        # Set last: a failed open() can be retried; a single producer thread means
        # no concurrent re-entry to guard against (see the single-writer model).
        self._opened = True

    def list_channel_info(self) -> list[tuple[ChannelDescriptor, pa.Schema]]:
        """Return (descriptor, schema) for each known stream and kind.

        A writer populates ``_registry`` on first write (producer / warm-index
        test); the service absorbs descriptors into its index (no writer, so the
        schema falls back to ``SCALAR_SCHEMA``). Both are surfaced.
        """
        out: dict[tuple[StreamKey, ChannelKind | None], tuple[ChannelDescriptor, pa.Schema]] = {}
        for key, desc in self._registry.items():
            writer = self._writers.get(key)
            out[(key, desc.kind)] = (desc, writer.schema if writer else SCALAR_SCHEMA)
        if self._index is not None:
            for desc in self._index.descriptors():
                out.setdefault((desc.stream_key, desc.kind), (desc, SCALAR_SCHEMA))
        return list(out.values())

    def get_channel_schema(self, key: StreamKey) -> pa.Schema | None:
        """Return the Arrow schema for a stream, or None if unknown."""
        writer = self._writers.get(key)
        if writer is not None:
            return writer.schema
        if key in self._registry:
            return SCALAR_SCHEMA
        if self._index is not None and self._index.has(key):
            return SCALAR_SCHEMA
        return None

    def descriptor(self, key: StreamKey) -> ChannelDescriptor | None:
        """The descriptor of one stream (this session's registry, then the index), or None."""
        desc = self._registry.get(key)
        if desc is None and self._index is not None:
            desc = self._index.descriptor(key)
        return desc

    def channel_unit(self, channel_id: str) -> str | None:
        """Return the registered engineering unit for a channel name, or None.

        Any wiring of the name counts: a stream read through an instrument role or
        wired to a UUT pin carries its unit like an unwired one. ``None`` means the
        name is unregistered, was declared/written with no unit, or its wirings
        disagree on the unit — callers treat all of these as "no unit to inherit".
        Plain in-memory read over the registry descriptors — no I/O, no service.
        Lets ``observe`` default an observation's IO entry unit from the channel it
        routed to.
        """
        units = {
            desc.unit
            for key, desc in self._registry.items()
            if key.channel_id == channel_id and desc.unit is not None
        }
        return next(iter(units)) if len(units) == 1 else None

    def _ensure_writer(
        self,
        key: StreamKey,
        schema: pa.Schema,
        value_type: str,
    ) -> _ChannelWriter:
        """Return the channel's segment writer, creating it with ``schema`` on first
        use, or continuing it with ``schema`` when its integers become floats or a
        record has a new field.
        ``_register`` must have run first — the segment schema carries the
        registry descriptor as Arrow metadata."""
        writer = self._writers.get(key)
        if writer is not None and writer.value_type == value_type and writer.schema.equals(schema):
            return writer
        channel_id = key.channel_id
        schema = schema.with_metadata(
            {
                b"testerkit.channel_descriptor": self._registry[key].metadata_bytes(),
                b"schema_version": CHANNEL_SCHEMA_VERSION.encode(),
                WRITER_KEY_METADATA: self._writer_key.encode(),
            }
        )
        if writer is not None:
            writer.continue_as(schema, value_type)
            return writer
        session_short = str(self._session_id)[:8]
        tag = key.tag
        wiring_part = f"~{tag}" if tag else ""
        stem = f"{channel_id}{wiring_part}_{session_short}-{self._writer_key[:8]}"
        writer = _ChannelWriter(
            channel_id,
            value_type,
            schema,
            self._channels_dir,
            stem,
            self._flush_threshold,
            self._options.writer_flush_interval_seconds,
            on_file_changed=self._announce_file,
        )
        self._writers[key] = writer
        return writer

    def _announce_file(self, path: Path) -> None:
        """The writer's notify: tell the daemon a file grew or ended so it indexes it
        at once (and drops the live copies of its samples). Best-effort — a lost
        notify is caught by the daemon's watermark scan."""
        if self._flight_location is None:
            return
        wire = pa.record_batch({SEGMENT_PATH_COLUMN: pa.array([str(path)], pa.utf8())})
        if self._push_relay is not None:
            self._push_relay.publish((SEGMENT_NOTIFY_KEY, wire))
        else:
            self._flight_push_batch(SEGMENT_NOTIFY_KEY, wire)

    def _register(  # noqa: PLR0913
        self,
        channel_id: str,
        *,
        value_type: str | None = None,
        unit: str | None = None,
        instrument_role: str = "",
        instrument_resource_name: str = "",
        attributes: dict[str, Any] | None = None,
        driver_method: str = "",
        run_id: UUID | None = None,
        started: list[ChannelStarted],
        now: datetime | None = None,
        instrument_channel: str = "",
        uut_pin: str = "",
    ) -> StreamKey:
        """Register a stream's identity once, or validate a re-declare / write
        against the established identity.

        Identity is immutable within a session: a conflicting ``unit`` (or
        ``value_type``, once a writer has locked it) raises instead of being
        silently ignored. The one change allowed is from integers to floats.
        Before the first write (declare-only), the type/unit are still open — the
        first write fills them in.

        The event of a new stream is added to ``started``, for :meth:`_storing` to emit.
        """
        key = stream_key(channel_id, instrument_role, instrument_channel, uut_pin, self._site_index)
        existing = self._registry.get(key)
        if existing is not None:
            # Type is the more egregious conflict (a shape mismatch can't be
            # stored consistently) — check it before the unit so the more
            # fundamental error surfaces first when both conflict.
            writer = self._writers.get(key)
            if value_type is not None and writer is not None and not writer.can_take(value_type):
                if _int_to_float(writer.value_type, value_type):
                    raise ValueError(
                        f"Channel '{channel_id}': cannot store a float, because this session "
                        "already saved an integer above 2**53 here, and a float cannot hold "
                        "every integer of that size exactly"
                    )
                raise ValueError(
                    f"Channel '{channel_id}': type {existing.value_type!r} is fixed for "
                    f"this session; cannot change to {value_type!r}"
                )
            if unit is not None and existing.unit is not None and unit != existing.unit:
                raise ValueError(
                    f"Channel '{channel_id}': unit {existing.unit!r} is fixed for this "
                    f"session; cannot change to {unit!r}"
                )
            if value_type is not None:
                existing.value_type = value_type
            # Declare-only so far (no writer): let the first write fill in the unit.
            if writer is None and unit is not None and existing.unit is None:
                existing.unit = unit
            return key

        self._registry[key] = ChannelDescriptor(
            channel_id=channel_id,
            value_type=value_type or "float",
            unit=unit,
            instrument_role=instrument_role,
            instrument_resource_name=instrument_resource_name or None,
            instrument_channel=instrument_channel or None,
            uut_pin=uut_pin or None,
            site_index=self._site_index,
            attributes=dict(attributes) if attributes else {},
            first_seen_at=now or datetime.now(UTC),
            hostname=self._station_hostname,
            session_id=str(self._session_id),
        )
        self._channel_run_ids[key] = run_id
        started.append(
            ChannelStarted(
                session_id=self._session_id,
                run_id=run_id,
                channel_id=channel_id,
                unit=unit,
                instrument_role=instrument_role or None,
                driver_method=driver_method or None,
                instrument_resource_name=instrument_resource_name or None,
                instrument_channel=instrument_channel or None,
                uut_pin=uut_pin or None,
                site_index=self._site_index,
            )
        )
        return key

    def _maybe_checkpoint(self, key: StreamKey, offset: int, run_id: UUID | None) -> None:
        """Emit a ``ChannelCheckpointed`` if a cadence of off-spine writing has
        elapsed since the store's last spine event — bounded to one per cadence,
        carrying the channel's sample offset so the session lease renews and
        progress is recorded. No-op without a cadence or event log."""
        if self._checkpoint_interval_seconds is None or self._event_log is None:
            return
        now = datetime.now(UTC)
        if (
            self._last_spine_emit is not None
            and (now - self._last_spine_emit).total_seconds() < self._checkpoint_interval_seconds
        ):
            return
        self._event_log.emit(
            ChannelCheckpointed(
                session_id=self._session_id,
                run_id=run_id,
                uri=self.link(key, offset),
                sample_offset=offset,
            )
        )
        self._last_spine_emit = now

    @renamed_keywords({"resource": "instrument_resource_name"})
    def declare(
        self,
        channel_id: str,
        *,
        unit: str | None = None,
        instrument_role: str = "",
        instrument_resource_name: str = "",
        attributes: dict[str, Any] | None = None,
        run_id: UUID | None = None,
        instrument_channel: str = "",
        uut_pin: str = "",
    ) -> None:
        """Declare a channel's identity for this session (the producer's
        establishing verb).

        Sets ``unit``/``instrument_role``/``instrument_resource_name``/``attributes`` (and, for a
        wired port, ``instrument_channel``/``uut_pin``) once; the
        value type is locked by the first write. Idempotent for matching args;
        a conflicting unit raises. Optional — a first write auto-registers with
        defaults — but it's the only way to attach unit up front.

        Raises:
            TypeError: ``resource`` was passed (use ``instrument_resource_name``).
        """
        if "/" in channel_id or "\\" in channel_id or ".." in channel_id or "~" in channel_id:
            raise ValueError(
                f"Invalid channel_id '{channel_id}': must not contain path separators, '..' or '~'"
            )
        key = stream_key(channel_id, instrument_role, instrument_channel, uut_pin, self._site_index)
        with self._storing(key) as started:
            self.refuse_if_closed(channel_id, None)
            self._register(
                channel_id,
                unit=unit,
                instrument_role=instrument_role,
                instrument_resource_name=instrument_resource_name,
                attributes=attributes,
                run_id=run_id,
                started=started,
                instrument_channel=instrument_channel,
                uut_pin=uut_pin,
            )

    @renamed_keywords(_OLD_WRITE_KEYWORDS)
    def write(  # noqa: PLR0913
        self,
        channel_id: str,
        value: object,
        *,
        unit: str | None = None,
        sample_interval_seconds: float | None = None,
        driver_method: str = "",
        instrument_role: str = "",
        instrument_resource_name: str = "",
        sampled_at: datetime | None = None,
        attributes: dict[str, Any] | None = None,
        run_id: UUID | None = None,
        instrument_channel: str = "",
        uut_pin: str = "",
    ) -> str:
        """Write a value directly to a channel.

        Uses flexible schema inference — the first write to a channel
        determines its Arrow schema. Returns a ``channel://`` URI string.

        Args:
            channel_id: User-chosen channel name (e.g. "scope.ch1_waveform").
            value: Scalar, array, dict, string, bool, or numpy array.
            unit: Optional unit string.
            sample_interval_seconds: For array data, seconds between samples.
            driver_method: The driver method that read or set the value; empty when the
                test's own code recorded it.
            instrument_role: Station-config role of the instrument
                producing this channel (e.g. ``"psu"``, ``"dmm"``).
                Stamped on the registry descriptor on first write so
                the channels list shows which instrument owns each
                channel without parsing the channel id.
            instrument_resource_name: Driver connection string (VISA address etc.) of
                the instrument producing this channel. Same purpose
                as ``instrument_role`` — first-write provenance.
            sampled_at: Hardware-side sampling timestamp (build
                item 11). ``None`` if the driver doesn't know; the
                ``received_at`` column always captures the system-side
                write time so analytics has a fallback. Most scope /
                DAQ acquisitions carry a hardware timestamp; simple
                DMM measure calls don't.
            attributes: Channel-level metadata dict (unit string is
                redundant if also passed via ``unit=``; richer fields
                like coupling, channel name, trigger offset live
                here). Stamped on the registry descriptor on first
                write; subsequent writes' attributes are ignored (the
                channel's identity is fixed once registered). Use the
                first-write site to declare the channel's metadata
                fully.

        Returns:
            ``channel://`` URI pointing to this data in the store.

        Raises:
            ValueError: If value classifies as "blob" (not storable).
            TypeError: ``resource`` was passed (use ``instrument_resource_name``).
        """
        # One sample is the N=1 case of the shared core (see _append_and_publish).
        return self._append_and_publish(
            channel_id,
            values=[value],
            sampled_ats=[sampled_at],
            driver_method=driver_method,
            unit=unit,
            sample_interval_seconds=sample_interval_seconds,
            instrument_role=instrument_role,
            instrument_resource_name=instrument_resource_name,
            attributes=attributes,
            run_id=run_id,
            instrument_channel=instrument_channel,
            uut_pin=uut_pin,
        )

    @renamed_keywords(_OLD_WRITE_KEYWORDS)
    def write_many(  # noqa: PLR0913
        self,
        channel_id: str,
        samples: Sequence[Any],
        *,
        unit: str | None = None,
        sample_interval_seconds: float | None = None,
        driver_method: str = "",
        instrument_role: str = "",
        instrument_resource_name: str = "",
        attributes: dict[str, Any] | None = None,
        run_id: UUID | None = None,
        instrument_channel: str = "",
        uut_pin: str = "",
    ) -> str:
        """Write a batch of samples in one call — ``write``, batched.

        ``samples`` is either a plain list of values ``[v, ...]`` or a list of
        ``(value, sampled_at)`` pairs ``[(v, ts), ...]`` when you have per-sample
        timestamps. ``value`` is anything ``write`` accepts (scalar, array,
        dict); ``sampled_at`` is its hardware instant, or ``None``. N elements
        become N individually addressable rows — the opposite of
        ``write(channel, [a, b, c])``, which stores one waveform (one row). The
        whole batch is one durable append and one gRPC message instead of N. The
        keyword arguments are batch-level metadata and apply to every sample,
        exactly as on ``write``.

        Raises:
            TypeError: ``resource`` was passed (use ``instrument_resource_name``).
        """
        return self._write_many(
            channel_id,
            samples,
            unit=unit,
            sample_interval_seconds=sample_interval_seconds,
            driver_method=driver_method,
            instrument_role=instrument_role,
            instrument_resource_name=instrument_resource_name,
            attributes=attributes,
            run_id=run_id,
            instrument_channel=instrument_channel,
            uut_pin=uut_pin,
        )

    def write_waiting(self, key: StreamKey, samples: Sequence[Any], run_id: UUID | None) -> None:
        """Write what a sink held for the stream *key*, counted with :meth:`add_waiting`."""
        waiting = [len(samples)]
        try:
            self._write_many(
                key.channel_id,
                samples,
                run_id=run_id,
                instrument_role=key.instrument_role,
                instrument_channel=key.instrument_channel,
                uut_pin=key.uut_pin,
                waiting=waiting,
            )
        except Exception as exc:
            if not waiting[0]:
                raise
            lost = _not_saved(waiting[0], key.channel_id)
            if lost in str(exc):  # the closed store's own words
                raise
            raise also_saying(exc, f"{lost}.") from exc
        finally:
            if waiting[0]:  # refused: these samples get no offset
                self.add_waiting(key, -waiting[0])

    def _write_many(  # noqa: PLR0913
        self,
        channel_id: str,
        samples: Sequence[Any],
        *,
        unit: str | None = None,
        sample_interval_seconds: float | None = None,
        driver_method: str = "",
        instrument_role: str = "",
        instrument_resource_name: str = "",
        attributes: dict[str, Any] | None = None,
        run_id: UUID | None = None,
        instrument_channel: str = "",
        uut_pin: str = "",
        waiting: list[int] | None = None,
    ) -> str:
        if not samples:
            return self.link(
                stream_key(
                    channel_id, instrument_role, instrument_channel, uut_pin, self._site_index
                )
            )

        # Accept bare values ``[v, ...]`` OR ``(value, sampled_at)`` pairs. Decide
        # once from the first element: a pair is a 2-tuple whose second item is a
        # timestamp (datetime) or None. Split into parallel value/timestamp columns
        # and hand the block to the shared core — N samples is just the N>1 case.
        first_el = samples[0]
        paired = (
            isinstance(first_el, tuple)
            and len(first_el) == 2
            and (first_el[1] is None or isinstance(first_el[1], datetime))
        )
        if paired:
            values = [e[0] for e in samples]
            sampled_ats: list[datetime | None] = [e[1] for e in samples]
        else:
            values = list(samples)
            sampled_ats = [None] * len(samples)

        return self._append_and_publish(
            channel_id,
            values=values,
            sampled_ats=sampled_ats,
            waiting=waiting,
            driver_method=driver_method,
            unit=unit,
            sample_interval_seconds=sample_interval_seconds,
            instrument_role=instrument_role,
            instrument_resource_name=instrument_resource_name,
            attributes=attributes,
            run_id=run_id,
            instrument_channel=instrument_channel,
            uut_pin=uut_pin,
        )

    def _has_batch_subs(self, channel_id: str) -> bool:
        """Any co-located batch subscriber (a Flight server wrapping THIS store)."""
        return bool(self._global_batch_subscribers or self._batch_subscribers.get(channel_id))

    def _append_and_publish(  # noqa: PLR0913
        self,
        channel_id: str,
        *,
        values: Sequence[Any],
        sampled_ats: Sequence[datetime | None],
        driver_method: str,
        unit: str | None = None,
        sample_interval_seconds: float | None = None,
        instrument_role: str = "",
        instrument_resource_name: str = "",
        attributes: dict[str, Any] | None = None,
        run_id: UUID | None = None,
        instrument_channel: str = "",
        uut_pin: str = "",
        waiting: list[int] | None = None,
    ) -> str:
        """Append a block of 1+ samples to the durable segment, then best-effort
        publish — the ONE body behind ``write`` / ``write_many`` / the stream sink.

        The three verbs differ only in batching granularity (1 / N / streamed);
        this is the shared mechanism. The durable segment is written FIRST (every
        call, complete) — the live relay and the index only ever lag under push
        overflow, never lose (visibility trails the durable frontier, never
        durability).

        Scalar blocks take a columnar fast path: each column is one ``pa.array``,
        no per-sample ``ChannelSample`` or per-row dict. Array/struct/dict values
        take the per-row build (their envelope needs it). ``ChannelSample`` objects
        are materialized only when an in-process per-sample subscriber or the local
        index actually consumes them — never on the common capture path.
        """
        if not values:
            return self.link(
                stream_key(
                    channel_id, instrument_role, instrument_channel, uut_pin, self._site_index
                )
            )
        if "/" in channel_id or "\\" in channel_id or ".." in channel_id or "~" in channel_id:
            raise ValueError(
                f"Invalid channel_id '{channel_id}': must not contain path separators, '..' or '~'"
            )
        values = [_plain(v) for v in values]
        first = values[0]
        if classify_value(first) == "blob":
            raise ValueError(
                f"Channel {channel_id}: value type {type(first).__name__} is not numeric. "
                + _instead_of_a_channel(first)
            )

        self.refuse_if_closed(channel_id, len(values))  # before it opens anything

        # Lazy daemon spin: the first real append opens the store (Flight serve +
        # push thread). Idempotent — a no-op for an already-open store.
        with held_step_timeout():
            self.open()

        now = datetime.now(UTC)
        sid = str(self._session_id)
        n = len(values)
        sampled = [_to_utc(t) for t in sampled_ats]
        # Per-sample objects only when something downstream actually reads them.
        need_samples = bool(
            self._index is not None or self._subscribers.get(channel_id) or self._global_subscribers
        )

        stream = stream_key(
            channel_id, instrument_role, instrument_channel, uut_pin, self._site_index
        )

        if isinstance(first, (bool, int, float, str)):
            # ---- Scalar fast path: columnar, no per-row objects ----
            with self._storing(stream, n) as started:
                writer = self._writers.get(stream)
                try:
                    kind = _leaf_kind(values)
                    if kind == "list":
                        raise ValueError("cannot store single values and lists together")
                    # ``first`` is a value, so there is always a kind
                    value_type = self._widened(writer, str(kind))
                    schema = (
                        self._schema_for(writer, value_type)
                        if writer
                        else _infer_schema(0.0 if value_type == "float" else first)
                    )
                    # A type the writer cannot take is left for ``_register`` to refuse.
                    if writer is None or writer.can_take(value_type):
                        values = _as_type(values, pa.list_(schema.field("value").type))
                except ValueError as exc:
                    raise ValueError(f"Channel '{channel_id}': {exc}") from exc
                key = self._register(
                    channel_id,
                    value_type=value_type,
                    unit=unit,
                    instrument_role=instrument_role,
                    instrument_resource_name=instrument_resource_name,
                    attributes=attributes,
                    driver_method=driver_method,
                    run_id=run_id,
                    now=now,
                    started=started,
                    instrument_channel=instrument_channel,
                    uut_pin=uut_pin,
                )
                writer = self._ensure_writer(key, schema, value_type)
                offsets = self._take_offsets(key, n, waiting)
                received = pa.array([now] * n, type=pa.timestamp("us", tz="UTC"))
                sampled_col = pa.array(sampled, type=pa.timestamp("us", tz="UTC"))
                # Durable segment FIRST — typed columns, one pa.array each.
                writer.append_batch(
                    pa.record_batch(
                        {
                            "received_at": received,
                            "sampled_at": sampled_col,
                            "value": pa.array(values, type=writer.schema.field("value").type),
                            "driver_method": pa.array([driver_method] * n, type=pa.utf8()),
                            "session_id": pa.array([sid] * n, type=pa.utf8()),
                            "sample_offset": pa.array(offsets, type=pa.int64()),
                        },
                        schema=writer.schema,
                    )
                )
            # Live wire (sample_schema, JSON value) — identical to samples_to_batch,
            # built only when there's somewhere to send it.
            wire = None
            if self._flight_location is not None or self._has_batch_subs(channel_id):
                wire = pa.record_batch(
                    {
                        "channel_id": pa.array([channel_id] * n, type=pa.utf8()),
                        "received_at": received,
                        "sampled_at": sampled_col,
                        "value": pa.array([encode_value(v) for v in values], type=pa.utf8()),
                        "driver_method": pa.array([driver_method] * n, type=pa.utf8()),
                        "unit": pa.array([unit or ""] * n, type=pa.utf8()),
                        "sample_interval_seconds": pa.array(
                            [sample_interval_seconds] * n, type=pa.float64()
                        ),
                        "session_id": pa.array([sid] * n, type=pa.utf8()),
                        "sample_offset": pa.array(offsets, type=pa.int64()),
                        "wiring": pa.array([key.tag] * n, type=pa.utf8()),
                        "site_index": pa.array([key.site_index] * n, type=pa.int64()),
                        "writer_key": pa.array([self._writer_key] * n, type=pa.utf8()),
                    },
                    schema=sample_schema(),
                )
            samples = (
                [
                    ChannelSample(
                        channel_id=channel_id,
                        received_at=now,
                        sampled_at=sampled[i],
                        value=values[i],
                        unit=unit,
                        sample_interval_seconds=sample_interval_seconds,
                        driver_method=driver_method,
                        session_id=sid,
                        sample_offset=offsets[i],
                        wiring=key.tag,
                        site_index=key.site_index,
                        writer_key=self._writer_key,
                    )
                    for i in range(n)
                ]
                if need_samples
                else None
            )
            self._publish(key, wire, samples)
            self._maybe_checkpoint(key, offsets[-1], run_id)
            return self.link(key, offsets[0] if n == 1 else None)

        # ---- Array / struct / dict: per-row build (the envelope needs it) ----
        rows: list[dict] = []
        samples = []
        value_types: list[str] = []
        with self._storing(stream, n) as started:
            writer = self._writers.get(stream)
            try:
                for i, value in enumerate(values):
                    dt, row, sample = self._to_arrow_row(
                        channel_id,
                        value,
                        now,
                        driver_method,
                        unit=unit,
                        sample_interval_seconds=sample_interval_seconds,
                        sampled_at=sampled[i],
                    )
                    if row is None:
                        raise ValueError("could not classify value")
                    value_types.append(dt)
                    if sample is not None:
                        samples.append(sample)
                    rows.append(row)

                # One type for the whole block, from every row.
                if all(t.startswith("list") for t in value_types):
                    elements = [x for r in rows for x in r["value"]]
                    value_type = _value_type_for(elements)
                    # A list that is empty or holds only None has no type of its own.
                    if writer is not None and writer.value_type.startswith("list"):
                        if value_type == "list[float]" and _leaf_kind(elements) is None:
                            value_type = writer.value_type
                elif len(set(value_types)) == 1:
                    value_type = value_types[0]
                else:
                    raise ValueError(
                        f"cannot store {' and '.join(sorted(set(value_types)))} together"
                    )
                value_type = self._widened(writer, value_type)

                # A record goes whole into ``value``, a struct. Records can differ in their
                # fields: the struct has every field of the block.
                records = value_type == "dict"
                source = [r["value"] for r in rows] if records else rows
                names = list(
                    dict.fromkeys(n for r in source for n in r if records or n not in _ENVELOPE)
                )
                columns = {name: [r.get(name) for r in source] for name in names}
                if writer and not (value_type == "dict" == writer.value_type):
                    schema = self._schema_for(writer, value_type)
                else:
                    prototype = {name: _prototype(c) for name, c in columns.items()}
                    if not records and "sample_interval_seconds" in prototype:
                        prototype["sample_interval_seconds"] = 0.0
                    schema = (
                        _with_record_fields(writer.schema if writer else None, prototype)
                        if records
                        else _infer_schema(prototype)
                    )
                if writer is None or writer.can_take(value_type):
                    typed = schema.field("value").type if records else schema
                    for name in [n for n in names if typed.get_field_index(n) >= 0]:
                        try:
                            columns[name] = _as_type(
                                columns[name], pa.list_(typed.field(name).type)
                            )
                        except ValueError as exc:
                            if value_type != "dict":
                                raise
                            raise ValueError(f"field '{name}': {exc}") from exc
                    for i, (row, sample) in enumerate(zip(rows, samples, strict=True)):
                        stored = {name: columns[name][i] for name in names}
                        if records:
                            row["value"] = stored
                        else:
                            row.update(stored)
                        if isinstance(sample.value, dict):
                            sample.value = {k: stored.get(k, v) for k, v in sample.value.items()}
                        else:
                            sample.value = stored["value"]
            except ValueError as exc:
                raise ValueError(f"Channel '{channel_id}': {exc}") from exc
            key = self._register(
                channel_id,
                value_type=value_type,
                unit=unit,
                instrument_role=instrument_role,
                instrument_resource_name=instrument_resource_name,
                attributes=attributes,
                driver_method=driver_method,
                run_id=run_id,
                now=now,
                started=started,
                instrument_channel=instrument_channel,
                uut_pin=uut_pin,
            )
            writer = self._ensure_writer(key, schema, value_type)
            offsets = self._take_offsets(key, n, waiting)
            for row, offset in zip(rows, offsets, strict=True):
                row["sample_offset"] = offset
            for sample, offset in zip(samples, offsets, strict=True):
                sample.sample_offset = offset
                sample.wiring = key.tag
                sample.site_index = key.site_index
                sample.writer_key = self._writer_key
            writer.append_batch(
                pa.record_batch(
                    # A field that a record left out is empty.
                    {col: [r.get(col) for r in rows] for col in writer.schema.names},
                    schema=writer.schema,
                )
            )
        wire = (
            samples_to_batch(samples, key.tag, key.site_index)
            if samples and (self._flight_location is not None or self._has_batch_subs(channel_id))
            else None
        )
        self._publish(key, wire, samples if need_samples else None)
        self._maybe_checkpoint(key, offsets[-1], run_id)
        # sample_offset pins single-sample writes (write/observe) to their one row;
        # the batch verb (write_many, N>1) stays un-pinned — that's the deferred range case.
        return self.link(key, offsets[0] if n == 1 else None)

    @contextmanager
    def _storing(self, key: StreamKey, samples: int = 0) -> Iterator[list[ChannelStarted]]:
        """One thread at a time per stream, from choosing a write's type until its rows are
        with the writer: a second thread, such as a sink's timer, must not change the type
        in between.

        Yields the list for the event of a new stream. It is emitted once the lock is
        released, because a subscriber may write to the same stream, in this thread or in
        another one that this one would wait for."""
        started: list[ChannelStarted] = []
        try:
            with held_step_timeout(), self._write_locks.setdefault(key, threading.RLock()):
                if samples:  # inside the lock: ``close`` takes it to end the stream's file
                    self.refuse_if_closed(key.channel_id, samples)
                yield started
        finally:
            if self._event_log is not None:
                for event in started:
                    self._event_log.emit(event)
                    self._last_spine_emit = datetime.now(UTC)

    def refuse_if_closed(self, channel_id: str, samples: int | None) -> None:
        """Raise ``RuntimeError`` on a closed store. *samples* is what a write brought,
        ``None`` for a declare."""
        if self._closed:
            lost = (
                f"'{channel_id}' was not declared"
                if samples is None
                else _not_saved(samples, channel_id)
            )
            raise RuntimeError(
                f"The channel store of session {str(self._session_id)[:8]} is closed: {lost}."
            )

    def add_sink(self, sink: Any) -> None:
        """Have :meth:`close` save what *sink* holds."""
        self._sinks.add(sink)

    def remove_sink(self, sink: Any) -> None:
        """Forget a sink that has closed."""
        self._sinks.discard(sink)

    @staticmethod
    def _widened(writer: _ChannelWriter | None, value_type: str) -> str:
        """Ints arriving on a float stream are stored as floats."""
        # in a list at any depth: the values are cast to the floats the stream holds
        if writer is not None and "int" in value_type:
            if writer.value_type == value_type.replace("int", "float"):
                return writer.value_type
        return value_type

    @staticmethod
    def _schema_for(writer: _ChannelWriter, value_type: str) -> pa.Schema:
        """The writer's schema, with a float ``value`` when floats follow its integers."""
        if _int_to_float(writer.value_type, value_type):
            return _with_float_value(writer.schema)
        return writer.schema

    def _take_offsets(self, key: StreamKey, n: int, waiting: list[int] | None = None) -> list[int]:
        """One contiguous block of ``n`` sample offsets for the stream ``key``.

        Taken only after every check that can refuse the write (identity,
        type, writer), so a refused write never leaves a hole in the
        channel's offsets. Called with the stream's write lock held. *waiting*
        counts the samples of a sink, which stop waiting here.
        """
        with self._offsets_lock:
            first = self._channel_seq.get(key, 0)
            self._channel_seq[key] = first + n
            if waiting:
                self._waiting[key] -= waiting[0]
                waiting[0] = 0
        return list(range(first, first + n))

    def add_waiting(self, key: StreamKey, n: int) -> None:
        """Count *n* samples that a sink holds for the stream *key* in :meth:`next_offsets`."""
        with self._offsets_lock:
            self._waiting[key] = self._waiting.get(key, 0) + n

    def next_offsets(self) -> dict[StreamKey, int]:
        """The offset that the next sample of each stream will get, counting the samples
        that an open sink has not written yet."""
        with self._offsets_lock:
            offsets = dict(self._channel_seq)
            for key, waiting in self._waiting.items():
                offsets[key] = offsets.get(key, 0) + waiting
        return offsets

    def stream_of(self, uri: str) -> StreamKey | None:
        """The stream of this store that *uri* links to, or ``None``: another session's or
        writer's link, or a name this store did not write."""
        ticket = parse_channel_uri(uri)
        for key in self.next_offsets():
            if self.link(key, ticket.sample_offset) == uri:
                return key
        return None

    def link(
        self, key: StreamKey, sample_offset: int | None = None, sample_count: int | None = None
    ) -> str:
        """The ``channel://`` link to what this writer stored on the stream *key*: all of
        it, or ``sample_count`` samples (one without it) from ``sample_offset``."""
        return stream_uri(
            key,
            str(self._session_id),
            sample_offset,
            sample_count,
            writer_key=self._writer_key,
        )

    def _publish(
        self,
        key: StreamKey,
        wire: pa.RecordBatch | None,
        samples: list[ChannelSample] | None,
    ) -> None:
        """Best-effort live fan-out + local-index feed after the durable append.

        The durable segment already holds the data; nothing here can risk it. The
        relay (push) drops on overflow (live = from-now); the index lags. This is
        the dumb-tickerplant tail — append to the log already happened; this just
        publishes.
        """
        channel_id = key.channel_id
        if wire is not None and self._has_batch_subs(channel_id):
            self._notify_batch(channel_id, wire)
        if samples is not None and (self._subscribers.get(channel_id) or self._global_subscribers):
            for sample in samples:
                self._notify(channel_id, sample)
        with held_step_timeout():  # the relay's queue and the index take locks
            if wire is not None and self._flight_location is not None:
                if self._push_relay is not None:
                    self._push_relay.publish((key, wire))
                else:
                    self._flight_push_batch(key, wire)
            if self._index is not None and samples is not None:
                self._index.extend_pending(
                    [self._index.index_row(channel_id, s, wiring=key.tag) for s in samples]
                )

    @staticmethod
    def _normalize_value(
        value: object,
        sample_interval_seconds: float | None = None,
    ) -> object:
        """Normalize legacy tuple format and numpy arrays for schema inference.

        Build item 11b (C3a-pre): the array payload lands in the
        ``value`` key (uniform with the scalar shape's ``value``
        column). Pre-rename this used ``samples`` (plural); the
        column was asymmetric with scalar rows' ``value`` column for
        no semantic gain — one channel write is one sample / one
        row, regardless of whether its payload is a scalar or an
        array.
        """
        # Legacy waveform tuple: ([items], dt)
        # Any other list of lists is the data itself.
        if isinstance(value, (list, tuple)) and len(value) == 2:
            first, dt = value
            if isinstance(first, (list, tuple)) and isinstance(dt, numbers.Real):
                return {"value": list(first), "sample_interval_seconds": float(dt)}

        # numpy array → list
        tolist = getattr(value, "tolist", None)
        if tolist is not None:
            return {"value": tolist(), "sample_interval_seconds": sample_interval_seconds or 0.0}

        # Plain non-empty list/tuple → array with sample_interval_seconds (any leaf
        # type — bool / int / float / str supported per build item 14).
        if isinstance(value, (list, tuple)) and value:
            return {"value": list(value), "sample_interval_seconds": sample_interval_seconds or 0.0}

        return value

    def _to_arrow_row(
        self,
        channel_id: str,
        value: object,
        received_at: datetime,
        driver_method: str,
        *,
        unit: str | None = None,
        sample_interval_seconds: float | None = None,
        sampled_at: datetime | None = None,
    ) -> tuple[str, dict | None, ChannelSample | None]:
        """Convert a value to an Arrow-compatible row dict.

        ``received_at`` (build item 11) is the system-side write time
        — always set. ``sampled_at`` is the optional hardware-side
        sampling time; callers with a hardware-timestamped sample
        pass it through.
        """
        normalized = self._normalize_value(value, sample_interval_seconds)

        sid = str(self._session_id)

        common = {
            "received_at": received_at,
            "sampled_at": sampled_at,
            "driver_method": driver_method,
            "session_id": sid,
        }

        if isinstance(normalized, dict):
            # A normalized dict with a ``value`` list is an array
            # write (the result of ``_normalize_value`` folding an
            # array / tuple / numpy ndarray into ``{value,
            # sample_interval_seconds}``). Tag it with the typed array form
            # (build item 14: ``"list[<leaf>]"``); ``"dict"`` is kept
            # for arbitrary structured records (the dict shape).
            payload = normalized.get("value")
            # A dict the user wrote is a record, whatever its fields are called.
            if not isinstance(value, dict) and isinstance(payload, list):
                row: dict = {**common, **normalized}
                value_type = _value_type_for(payload)
                # The live sample carries the list and its spacing apart, as a query
                # reads them back.
                sample_value = payload
                sample_interval_seconds = normalized["sample_interval_seconds"]
            else:
                value_type = "dict"
                sample_value = normalized
                # A zero-dimensional array is not a dict, and is kept as ``{"value": x}``.
                record = value if isinstance(value, dict) else {"value": payload}
                row = {**common, "value": record}
        elif isinstance(normalized, (bool, int, float, str)):
            # Per build item 14, leaf type is preserved on the row's
            # ``value`` column (no more int → float cast). The order
            # ``bool, int, float, str`` matters: ``True`` is also an
            # ``int`` in Python, so the bool branch must come first via
            # the ``isinstance`` tuple ordering plus ``_value_type_for``.
            row = {**common, "value": normalized}
            value_type = _value_type_for(normalized)
            sample_value = normalized
        else:
            warn(
                f"Channel {channel_id}: cannot store {type(value).__name__}",
                stacklevel=3,
            )
            return "float", None, None

        sample = ChannelSample(
            channel_id=channel_id,
            received_at=received_at,
            sampled_at=sampled_at,
            value=sample_value,
            unit=unit,
            sample_interval_seconds=sample_interval_seconds,
            driver_method=driver_method,
            session_id=sid,
        )
        return value_type, row, sample

    def _notify(self, channel_id: str, sample: ChannelSample) -> None:
        """Notify channel and global subscribers.

        Broad ``except Exception`` is deliberate: each user-supplied
        callback runs in isolation so a bug in one subscriber doesn't
        shadow the rest of the fan-out.
        """
        for cb in self._subscribers.get(channel_id, []):
            try:
                cb(sample)
            except Exception as exc:  # noqa: BLE001 — subscriber isolation
                warn(
                    f"Channel subscriber failed on '{channel_id}': {exc}",
                    stacklevel=2,
                )
        for cb in self._global_subscribers:
            try:
                cb(sample)
            except Exception as exc:  # noqa: BLE001 — subscriber isolation
                warn(
                    f"Channel subscriber failed on '{channel_id}': {exc}",
                    stacklevel=2,
                )

    def on_channel(
        self,
        channel_id: str | None,
        callback: Callable[[ChannelSample], None],
    ) -> Callable[[], None]:
        """Subscribe to live channel data.

        Args:
            channel_id: Channel to subscribe to, or None for all channels.
            callback: Called with ChannelSample on each new data point.

        Returns:
            Unsubscribe callable.
        """
        if channel_id is None:
            self._global_subscribers.append(callback)

            def unsub() -> None:
                try:
                    self._global_subscribers.remove(callback)
                except ValueError:
                    pass

            return unsub

        self._subscribers.setdefault(channel_id, []).append(callback)

        def unsub() -> None:
            try:
                self._subscribers[channel_id].remove(callback)
            except (ValueError, KeyError):
                pass

        return unsub

    def _notify_batch(self, channel_id: str, batch: pa.RecordBatch) -> None:
        """Deliver a whole received batch to batch-level subscribers (the
        cross-process fan-out), channel-specific then global."""
        for cb in self._batch_subscribers.get(channel_id, []):
            try:
                cb(channel_id, batch)
            except Exception as exc:  # noqa: BLE001 — subscriber isolation
                warn(
                    f"Channel batch subscriber failed on '{channel_id}': {exc}",
                    stacklevel=2,
                )
        for cb in self._global_batch_subscribers:
            try:
                cb(channel_id, batch)
            except Exception as exc:  # noqa: BLE001 — subscriber isolation
                warn(
                    f"Channel batch subscriber failed on '{channel_id}': {exc}",
                    stacklevel=2,
                )

    def on_batch(
        self,
        channel_id: str | None,
        callback: Callable[[str, pa.RecordBatch], None],
    ) -> Callable[[], None]:
        """Subscribe to whole received batches (not per-sample).

        ``callback(channel_id, batch)`` fires once per ``ingest_batch`` chunk —
        the fan-out path that relays a batch without re-exploding it to rows.
        ``channel_id=None`` subscribes to all channels.
        """
        if channel_id is None:
            self._global_batch_subscribers.append(callback)

            def unsub_global() -> None:
                try:
                    self._global_batch_subscribers.remove(callback)
                except ValueError:
                    pass

            return unsub_global

        self._batch_subscribers.setdefault(channel_id, []).append(callback)

        def unsub() -> None:
            try:
                self._batch_subscribers[channel_id].remove(callback)
            except (ValueError, KeyError):
                pass

        return unsub

    def query(
        self,
        channel_id: str,
        *,
        session_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        last_n: int | None = None,
        max_points: int | None = None,
        sample_offset: int | None = None,
        sample_count: int | None = None,
        wiring: WiringFilter | None = None,
        keep_wiring: bool = False,
        kind: str | None = None,
        writer_key: str | None = None,
    ) -> pa.Table:
        """Query channel data, merging flushed files + in-memory buffer.

        Works mid-session (reads from buffer) and post-session (reads from files).

        Args:
            channel_id: Channel to query.
            session_id: If provided, only return data for this session
                (matched by first 8 chars of the session UUID).
            start: Filter rows after this time.
            end: Filter rows before this time.
            last_n: Return only the last N rows.
            max_points: Reduce to at most this many rows with M4
                (first/last/min/max per time bucket). Keeps shape and
                single-sample spikes; never smooths. Applied after all other
                filters. Stored data is never reduced.
            sample_offset: Pin the result to the row at this sample_offset of each
                matching stream (used by materialization to follow a single-sample
                link, in-process and through the service client). NOT exposed on the
                public ``channels.query`` verb.
            sample_count: With ``sample_offset``, that many rows from it on (a link that
                covers what a test recorded).
            wiring: Which of the name's streams to read (``None`` = all of them);
                see :class:`WiringFilter`. Several matching streams are merged in
                time order.
            keep_wiring: Keep each row's ``wiring`` tag and ``writer_key`` columns
                (indexed service only; the live/history seam keys by them).
            writer_key: Read only what one writer (one producing process) stored,
                named by the first 8 characters of its id (``""`` is the data TesterKit 0.7
                wrote); ``None`` reads every writer.
            kind: Read only the samples of the sessions that wrote this kind
                (see :class:`ChannelKind`); ``None`` reads every kind.
        """
        chosen = parse_channel_kind(kind)
        if self._index is not None:
            return self._index.query(
                channel_id,
                session_id=session_id,
                start=start,
                end=end,
                last_n=last_n,
                max_points=max_points,
                sample_offset=sample_offset,
                sample_count=sample_count,
                wiring=wiring,
                keep_wiring=keep_wiring,
                kind=chosen,
                writer_key=writer_key,
            )

        session_short = session_id[:8] if session_id else None
        wiring = wiring or WiringFilter()
        # An unindexed store holds only its own writer's samples.
        own = writer_key is None or writer_key[:8] == self._writer_key[:8]

        def _matches(key: StreamKey) -> bool:
            if not own or key.channel_id != channel_id or not wiring.matches(key):
                return False
            desc = self._registry.get(key)
            return chosen is None or (desc is not None and desc.kind is chosen)

        writers = [w for k, w in self._writers.items() if _matches(k)]
        matched_streams = len(writers)

        # Determine schema: from an active writer, or try reading from disk
        schema: pa.Schema | None = writers[0].schema if writers else None

        tables: list[pa.Table] = []

        # What the active writers hold: their files and the batches not written yet.
        # Skip if filtering to a different session
        writer_session = str(self._session_id)[:8] if writers else None
        include_writer = writers and (session_short is None or session_short == writer_session)
        if include_writer:
            for writer in writers:
                tables.extend(writer.read_tables())

        # History from other sessions is the derived index's to serve (the channels
        # daemon); an unindexed store answers only for what this process wrote.
        if not writers and (session_short is None or session_short == str(self._session_id)[:8]):
            for own_key, own_paths in self._own_segments.items():
                if not _matches(own_key):
                    continue
                matched_streams += 1
                for seg_path in own_paths:
                    try:
                        found = read_append(seg_path)
                    except OSError:
                        continue
                    if found is None:
                        continue
                    tables.append(found.table())
                    if schema is None:
                        schema = found.schema

        if not tables:
            # Fallback schema for empty results
            empty_schema = schema if schema is not None else SCALAR_SCHEMA
            return pa.table(
                {col: [] for col in empty_schema.names},
                schema=empty_schema,
            )

        result = pa.concat_tables(tables, promote_options="permissive")
        if matched_streams > 1 and "received_at" in result.column_names:
            # Several streams (or segments) of one name: merge in time order so
            # ``last_n`` and the M4 reduction below see one time-ordered series.
            result = result.sort_by("received_at")

        # Filter by time range. ``start``/``end`` filter against
        # ``received_at`` (the system-side write time, always present);
        # ``sampled_at`` is nullable and not all rows have it.
        if start is not None or end is not None:
            received = result.column("received_at").to_pylist()
            start_utc = _to_utc(start)
            end_utc = _to_utc(end)
            keep = [
                (not start_utc or ts >= start_utc) and (not end_utc or ts <= end_utc)
                for ts in received
            ]
            result = result.filter(keep)

        # Pin to a single sample_offset (internal ticket follow). sample_offset is
        # per-sample within (session, stream); the wiring and session filters above scoped it.
        if sample_offset is not None and "sample_offset" in result.column_names:
            wanted = range(
                sample_offset, sample_offset + (1 if sample_count is None else sample_count)
            )
            result = result.filter(
                [o in wanted for o in result.column("sample_offset").to_pylist()]
            )

        # Limit to last N
        if last_n is not None and len(result) > last_n:
            result = result.slice(len(result) - last_n)

        # M4 display reduction
        if max_points is not None and len(result) > max_points:
            result = m4_table(result, max_points)

        return result

    def query_registry(self) -> pa.Table:
        """All ``(hostname, channel, session)`` registry version rows (empty off
        the indexed service)."""
        if self._index is not None:
            return self._index.query_registry()
        cols = ChannelIndex._REGISTRY_COLUMNS.split(",")
        return pa.table({c.strip(): [] for c in cols})

    def stream_writers(self, channel_id: str, session_id: str | None = None) -> pa.Table:
        """The writers of a name, per session and wiring (empty off the indexed
        service; see :meth:`ChannelIndex.stream_writers`)."""
        if self._index is not None:
            return self._index.stream_writers(channel_id, session_id)
        return pa.table({"session_id": [], "wiring": [], "writer_key": []})

    def sql(self, statement: str) -> pa.Table:
        """Run a read-only SQL statement over the service's index (see
        :meth:`ChannelIndex.sql_arrow`)."""
        if self._index is None:
            raise RuntimeError("SQL needs the indexed channels service")
        return self._index.sql_arrow(statement)

    def ingest_batch(self, key: StreamKey, batch: pa.RecordBatch) -> None:
        """Service do_put path: fan out the live batch + feed the index (no segment
        persist — Opt 1: the service keeps no second segment copy). Live rows reach
        the index only via its pending buffer, never the disk scan, so there is no
        overlap to dedup.
        """
        # Fan out the whole batch ONCE (cross-process relay) before any index
        # work — no re-explosion to per-sample deliveries.
        channel_id = key.channel_id
        wiring = key.tag
        # The fan-out names its stream: every live batch carries the stream's wiring
        # tag (Y218 (90)), stamped from the put descriptor's key.
        batch = stamp_wiring(batch, wiring, key.site_index)
        self._notify_batch(channel_id, batch)

        # Keep the registry row's last_updated_at fresh for a live (low-rate) channel
        # whose single segment hasn't closed yet for the scan to pick up. The row
        # was established by do_put's absorb_descriptor; one host per session, so
        # (channel, session) keys the bump.
        if self._index is not None and batch.num_rows and "received_at" in batch.schema.names:
            sids = batch.column("session_id").to_pylist()
            recv = [t for t in batch.column("received_at").to_pylist() if t is not None]
            if sids and sids[0] and recv:
                self._index.bump_last_updated(key, sids[0], max(recv))

        desc = None
        if self._index is not None and batch.num_rows and "session_id" in batch.schema.names:
            desc = self._index.session_descriptor(key, batch.column("session_id")[0].as_py() or "")
        is_scalar = desc is not None and desc.value_type in ("bool", "int", "float", "str")
        has_sample_subs = bool(self._subscribers.get(channel_id) or self._global_subscribers)
        # Columnar fast path: for a scalar channel with no per-sample in-process
        # subscriber, the wire ``value`` (JSON utf8) is already the index
        # encoding, so the index projects the batch's columns straight into its
        # schema — no per-row decode / object build / re-encode loop.
        if is_scalar and not has_sample_subs:
            if self._index is not None:
                self._index.insert_live_columnar(batch, wiring=wiring)
            return

        # Array/struct channels (or a per-sample subscriber attached) need the
        # envelope split / per-sample callback, so build rows the per-row way.
        rows: list[dict[str, Any]] = []
        for i in range(batch.num_rows):
            sample = batch_row_to_sample(batch, i)
            if self._index is not None:
                rows.append(self._index.index_row(channel_id, sample, wiring=wiring))
            if has_sample_subs:
                self._notify(channel_id, sample)
        if self._index is not None:
            self._index.extend_pending(rows)

    def _connect_or_serve(self) -> None:
        """Acquire a ref-counted Flight server daemon.

        First caller spawns a detached daemon process running the Flight
        server.  Subsequent callers increment the ref count and connect.
        On ``close()``, the ref is released.  The daemon exits after an
        idle timeout once all refs are gone.
        """
        try:
            location = flight_manager.acquire(
                self._channels_dir,
                self._flight_host,
                self._flight_port,
            )
        except TesterKitUpdatedError as exc:
            # A run that is going keeps saving its samples: they are in the segment files.
            # Logged, not a warning: a project with ``filterwarnings = error`` keeps its run.
            logger.warning("Live channels are off. %s", exc)
            return
        self._flight_location = location

    def _flight_release(self) -> None:
        """Release our ref on the Flight server daemon."""
        flight_manager.release(self._channels_dir)

    def _flight_push_batch(self, key: StreamKey, batch: pa.RecordBatch) -> None:
        """Push a pre-built multi-row wire batch to the Flight daemon via do_put.

        The batched-transport core: one ``write_batch`` = one gRPC message for
        the whole batch, on the held per-channel stream. Non-fatal: data is in
        IPC files, daemon rebuilds on restart.
        """
        location = self._flight_location
        if location is None:
            return
        try:
            client = self._flight_client
            if client is None:
                client = flight.connect(location)
                self._flight_client = client
            writer = self._flight_writers.get(key)
            if writer is None:
                descriptor = flight.FlightDescriptor.for_command(
                    CHANNELS_PUT_COMMAND,
                )
                # Stamp the descriptor on the persistent stream schema so the
                # daemon absorbs it on stream-open — live channels are served
                # their full descriptor before any segment closes (same
                # Arrow-native carrier as the segments).
                put_schema = batch.schema
                desc_obj = self._registry.get(key)
                if desc_obj is not None:
                    put_schema = put_schema.with_metadata(
                        {b"testerkit.channel_descriptor": desc_obj.metadata_bytes()}
                    )
                writer, _ = client.do_put(descriptor, put_schema)
                self._flight_writers[key] = writer
            # write_batch on the held stream flushes per batch (gRPC client
            # streaming sends each message), so cross-process subscribers see
            # the sample immediately — the stream stays open, not closed.
            writer.write_batch(batch)
        except (OSError, RuntimeError, pa.ArrowException) as exc:
            logger.warning("Channel Flight push failed (non-fatal): %s", exc)
            self._reset_flight()

    def _push_flush(self, key: StreamKey, items: list[tuple[str, pa.RecordBatch]]) -> None:
        """Flush one channel's coalesced burst down the held do_put (the dumb
        relay's transport). The shared ``PushRelay`` groups by channel and bounds
        the burst; this concatenates the per-channel wire batches — pure
        transport batching, ONE do_put per channel — and never inspects or
        rebuilds a sample. A failed push is non-fatal (the segment is durable)."""
        batches = [batch for _, batch in items]
        wire = (
            batches[0]
            if len(batches) == 1
            else pa.Table.from_batches(batches).combine_chunks().to_batches()[0]
        )
        self._flight_push_batch(key, wire)

    def _reset_flight(self) -> None:
        """Tear down the Flight client + all held writers after an error, so
        the next push reconnects and reopens streams (the broken stream can't
        be reused). Data is durable in IPC files; the daemon rebuilds on
        restart, so a dropped push is non-fatal."""
        for writer in self._flight_writers.values():
            try:
                writer.close()
            except (OSError, RuntimeError, pa.ArrowException):
                pass
        self._flight_writers.clear()
        self._flight_client = None
        # A service that was started again has another address. The lookup can wait on the
        # service's lock, so it runs on a thread of its own, never on the writing one.
        if not self._closed and time.monotonic() >= self._next_flight_lookup:
            self._next_flight_lookup = time.monotonic() + _FLIGHT_LOOKUP_INTERVAL_S
            threading.Thread(
                target=self._look_up_flight, name="channel-service-lookup", daemon=True
            ).start()

    def _look_up_flight(self) -> None:
        """Take the address of the running service, if there is one. Starts none."""
        manager = flight_manager.FlightDaemonManager(
            self._channels_dir, self._flight_host, self._flight_port
        )
        try:
            self._flight_location = manager.acquire_running("channels")
        except (OSError, RuntimeError, TesterKitUpdatedError, Timeout) as exc:
            logger.debug("No channels service to push to yet: %s", exc)

    @property
    def options(self) -> ChannelOptions:
        """The producer-local data options this store writes under."""
        return self._options

    @property
    def flight_location(self) -> str | None:
        """The gRPC location of the Flight server, if running."""
        return self._flight_location

    @property
    def push_drops(self) -> int:
        """Live samples dropped when the async push queue overflowed.

        Live = from-now; an overflow drop never affects the durable segment
        (which is whole). Non-zero means a subscriber/daemon couldn't keep up
        with capture — the live feed is lossy under that load, by design.
        """
        return self._push_relay.dropped if self._push_relay is not None else 0

    @property
    def site_index(self) -> int | None:
        """The number of the site of a multi-site launch this store writes for, else None."""
        return self._site_index

    @property
    def session_id(self) -> UUID:
        """The session this store writes channels under."""
        return self._session_id

    def __enter__(self) -> ChannelStore:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    @property
    def closed(self) -> bool:
        return self._closed

    def close(self) -> None:
        """Save what the open sinks hold, flush all writers, write channel registry, close.

        Position 2 (item 4b): emits one :class:`ChannelEnded`
        (``reason="session_ended"``) per channel that received at least
        one write in this session, paired with the ``ChannelStarted``
        that fired on first write. Idempotent — second close() emits
        nothing.
        """
        if self._finalizer is not None:
            self._finalizer.detach()
        # The sinks first: what one holds can be the first samples of a channel.
        if not self._closed:
            for sink in list(self._sinks):
                try:
                    sink.close()
                except Exception as exc:  # noqa: BLE001 - the rest is still to be saved
                    warn(
                        f"ChannelStore failed to write '{sink.channel_id}': {exc}",
                        stacklevel=2,
                    )
        # Position 2: emit ChannelEnded for every channel touched in
        # this session — before tearing down Flight / writers so the
        # event log captures the lifecycle marker while the event log
        # is still live.
        if not self._closed and self._event_log is not None:
            for key in list(self._registry):
                self._event_log.emit(
                    ChannelEnded(
                        session_id=self._session_id,
                        run_id=self._channel_run_ids.get(key),
                        channel_id=key.channel_id,
                        site_index=key.site_index,
                        reason="session_ended",
                    )
                )
        self._closed = True

        # Close the segment writers first: each file that ends announces itself to the
        # daemon (the notify) while the relay and Flight client are still up.
        # Under the stream's lock: a write that is under way ends first.
        for key, lock in list(self._write_locks.items()):
            with lock:
                writer = self._writers.get(key)
                if writer is None:
                    continue
                try:
                    writer.close()
                except _WRITE_ERRORS as exc:
                    warn(
                        f"ChannelStore failed to write '{writer.channel_id}': {exc}",
                        stacklevel=2,
                    )

        # Stop the async pusher (if any) and let it drain before tearing down
        # the Flight writers it uses.
        if self._push_relay is not None:
            self._push_relay.close()
            self._push_relay = None

        # Close held do_put writers (flushes any in-flight batch) before the
        # client and server ref.
        for writer in self._flight_writers.values():
            try:
                writer.close()
            except (OSError, RuntimeError, pa.ArrowException):
                pass
        self._flight_writers.clear()

        # Close Flight client and release server ref
        if self._flight_client is not None:
            try:
                self._flight_client.close()
            except (OSError, RuntimeError):
                pass
            self._flight_client = None
        if self._flight_location is not None:
            self._flight_release()
            self._flight_location = None

        try:
            if self._index is not None:
                self._index.close()
        finally:
            # Remember this process's own segments so a closed store still answers for
            # what it wrote (the index serves everything else).
            for key, writer in self._writers.items():
                self._own_segments[key] = writer.all_paths
            self._writers.clear()
            self._subscribers.clear()
            self._global_subscribers.clear()
