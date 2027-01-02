"""Power-user channel-write surface — items 7 / 8.

The test-author shape is :func:`stream` (a bare verb exposed via the
``stream`` pytest fixture; see :mod:`testerkit.pytest_plugin`). Power
users — driver code, multi-channel sweeps, cross-vector recorders —
reach for these explicit forms:

- :func:`write` — one-shot append-a-sample to a named channel
- :func:`stream` — context-managed sink with ``.write(sample)`` /
  ``.close()``

Both route to the active ChannelStore via
:func:`testerkit.execution._state.get_channel_store`. The channel kind
is pinned on first write per the C2 kind-registry rule; subsequent
writes that violate the type-stability raise.

Per §3 of the design doc, ``channels.write`` is semantically
identical to the bare ``stream`` verb — one channel write per call.
The split is API clarity: ``stream(...)`` for test-author intent
("push this sample"); ``channels.write(...)`` for power-user
explicit ("write to this specific store, no auto-association").
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import pyarrow as pa

from testerkit.config_errors import frames_to_caller, show_warning
from testerkit.data._catalog_keys import (
    SAMPLE_OFFSET_COL,
    SAMPLE_SESSION_COL,
    SAMPLE_WIRING_COL,
    SAMPLE_WRITER_COL,
)
from testerkit.data.channels import flight_manager
from testerkit.data.channels.client import ChannelClient, channel_query_client
from testerkit.data.channels.models import (
    ChannelSample,
    ChannelTypeError,
    SubscribePolicy,
    WiringFilter,
    encode_value,
    parse_channel_kind,
    sample_schema,
    stream_key,
)
from testerkit.data.channels.store import also_saying
from testerkit.data.channels.window import decode_value_column
from testerkit.data.data_dir import channels_folder, resolve_data_dir
from testerkit.data.models import as_time
from testerkit.execution._state import (
    get_channel_store,
    get_current_run_scope,
    no_active_resource_error,
)
from testerkit.utils.renamed_keywords import renamed_keywords

if TYPE_CHECKING:
    from uuid import UUID


def _resolve_run_id() -> UUID | None:
    """Active run_id for stamping on ``ChannelStarted`` / ``ChannelEnded``.

    Pulled from the active :class:`RunScope` ContextVar at write
    time. ``None`` outside a run (interactive bringup, daemon-driven
    channel writes). ChannelStore tolerates ``None`` — channel-lifecycle
    events stay valid without run context.
    """
    run_scope = get_current_run_scope()
    return getattr(getattr(run_scope, "test_run", None), "run_id", None)


def _resolve_store() -> Any:
    """Return the active ChannelStore from the ContextVar chain.

    Raises if no store is wired — call from inside an active TesterKit
    session (TestHarness + ChannelStore constructed) or via the
    pytest plugin which sets the ContextVar during test setup.
    """
    store = get_channel_store()
    if store is None:
        raise no_active_resource_error("ChannelStore")
    return store


def write(
    name: str,
    sample: Any,
    *,
    namespace: str | None = None,
    instrument_role: str = "",
    instrument_channel: str = "",
    uut_pin: str = "",
) -> str:
    """Append one sample to a channel; return its ``channel://`` URI.

    Per §3 of the design doc, this is the power-user explicit form
    of the test-author ``stream(name, sample)`` verb. Both call into
    the same ``ChannelStore.write`` body. Use ``write`` when you want
    to be explicit about the storage decision (e.g., a driver that
    knows it's recording channel data); use ``stream`` for test-author
    intent code.

    Args:
        name: Channel identifier (e.g., ``"scope.ch1"``).
        sample: One sample to append. Same shape rules as
            ``Context.observe`` for array channels — see
            :func:`testerkit.data.ref.classify_value`. Per Position 2 +
            C-3b: blobs route through FileStore at the verb layer,
            not here.
        namespace: Optional prefix sugar; effective channel_id
            becomes ``"{namespace}.{name}"``.
        instrument_role: The instrument role the stream is read through; same meaning
            as on :func:`declare`.
        instrument_channel: The instrument channel; same meaning as on :func:`declare`.
        uut_pin: The UUT pin the stream is wired to; same meaning as on :func:`declare`.

    The stream written is the name plus these three values: a write with no wiring is
    the name's unwired stream, even when a wired :func:`declare` of the same name
    exists. To write the stream a ``declare`` made, pass the same keywords.

    Returns:
        The ``channel://`` URI for this write's stream (one sample).
    """
    full_name = f"{namespace}.{name}" if namespace else name
    return _resolve_store().write(
        full_name,
        sample,
        run_id=_resolve_run_id(),
        instrument_role=instrument_role,
        instrument_channel=instrument_channel,
        uut_pin=uut_pin,
    )


@renamed_keywords({"resource": "instrument_resource_name"})
def declare(
    name: str,
    *,
    unit: str | None = None,
    instrument_role: str = "",
    instrument_resource_name: str = "",
    attributes: dict[str, Any] | None = None,
    namespace: str | None = None,
    instrument_channel: str = "",
    uut_pin: str = "",
) -> None:
    """Declare a channel's identity for this session before writing data.

    Sets ``unit``/``instrument_role``/``instrument_resource_name``/``attributes`` (and, for a
    stream from a wired port, ``instrument_channel``/``uut_pin``) once; the
    value type is locked by the first write. Optional — a first :func:`write`
    auto-registers with defaults — but it's how you attach unit to a channel.
    Identity is immutable within the session: a conflicting unit raises.

    Raises:
        TypeError: ``resource`` was passed (use ``instrument_resource_name``).
    """
    full_name = f"{namespace}.{name}" if namespace else name
    _resolve_store().declare(
        full_name,
        unit=unit,
        instrument_role=instrument_role,
        instrument_resource_name=instrument_resource_name,
        attributes=attributes,
        run_id=_resolve_run_id(),
        instrument_channel=instrument_channel,
        uut_pin=uut_pin,
    )


def write_many(
    name: str,
    samples: Sequence[tuple[Any, datetime | None]],
    *,
    namespace: str | None = None,
    instrument_role: str = "",
    instrument_channel: str = "",
    uut_pin: str = "",
) -> str:
    """Append a batch of samples to a channel in one call — :func:`write`, batched.

    ``samples`` is a list of ``(value, sampled_at)`` pairs. Each pair is one
    sample, exactly what :func:`write` takes: ``value`` is any shape ``write``
    accepts (scalar, array, dict) and ``sampled_at`` is its hardware instant or
    ``None``. The N samples ride one message instead of N — use it for a buffer
    of readings you already have in hand. For one waveform (uniform spacing, no
    per-point time) use :func:`write` with ``sample_interval_seconds``.

    Args:
        name: Channel identifier (e.g., ``"dmm.voltage"``).
        samples: ``(value, sampled_at)`` pairs, one per sample.
        namespace: Optional prefix sugar; the effective channel becomes
            ``"{namespace}.{name}"``.
        instrument_role: The instrument role the stream is read through; same meaning
            as on :func:`declare`.
        instrument_channel: The instrument channel; same meaning as on :func:`declare`.
        uut_pin: The UUT pin the stream is wired to; same meaning as on :func:`declare`.

    The stream written is the name plus these three values (see :func:`write`).

    Returns:
        The ``channel://`` URI for this stream.
    """
    full_name = f"{namespace}.{name}" if namespace else name
    return _resolve_store().write_many(
        full_name,
        samples,
        run_id=_resolve_run_id(),
        instrument_role=instrument_role,
        instrument_channel=instrument_channel,
        uut_pin=uut_pin,
    )


class _ChannelSink:
    """Context-manager sink yielded by :func:`stream`.

    Holds the resolved channel_id closed in the context manager so
    the author writes multiple samples without re-naming the channel
    on every call. Closes idempotently — no resource to release;
    Position 2 doesn't emit a per-sample close event.
    """

    # Sink-side batching: accumulate up to this many samples OR this long, then
    # flush as ONE columnar block (typed segment append built straight from the
    # value list — no per-sample object). This is what makes stream the fast path:
    # the producer loop only pays the durable columnar append; the wire push and
    # index lag off-thread. The interval bounds live latency for low-rate streams.
    # Thresholds come from the store's ``ChannelOptions`` (testerkit.yaml channels:).

    def __init__(
        self,
        store: Any,
        channel_id: str,
        run_id: UUID | None = None,
        *,
        instrument_role: str = "",
        instrument_channel: str = "",
        uut_pin: str = "",
    ) -> None:
        self._store = store
        self._channel_id = channel_id
        self._key = stream_key(
            channel_id, instrument_role, instrument_channel, uut_pin, store.site_index
        )
        # One stream of one store: its link never changes, so it is built once, not per sample.
        self._uri: str = store.link(self._key)
        self._run_id = run_id  # captured at construction; timer flushes off-thread
        self._closed = False
        self._buf: list[Any] = []
        self._lock = threading.Lock()
        self._timer: threading.Timer | None = None
        # What the timer's flush was refused with, for the next write or close to raise.
        self._refused: Exception | None = None
        store.add_sink(self)

    @property
    def store(self) -> Any:
        """The store the sink writes to."""
        return self._store

    @property
    def stream_key(self) -> Any:
        """The stream the sink writes: the name and its wiring."""
        return self._key

    @property
    def channel_id(self) -> str:
        """The resolved channel_id this sink writes to."""
        return self._channel_id

    @property
    def uri(self) -> str:
        """The ``channel://`` URI for this sink's channel.

        Satisfies the :class:`~testerkit.data.ref.Latchable` protocol —
        :meth:`Context.observe` checks for this property and stamps
        the URI without re-writing when handed a sink:

        ::

            with channels.stream("scope.ch1") as sink:
                sink.write(sample)
                observe("capture", sink)   # the output is sink.uri
        """
        return self._uri

    def write(self, sample: Any) -> str:
        """Buffer one sample; flush as a columnar batch at the size cap or the
        sink flush interval. Returns the channel URI.

        Raises what an earlier flush was refused with; *sample* is then not taken."""
        opts = self._store.options
        with self._lock:
            # under the lock: the store may be closing this sink
            if self._closed or self._store.closed:
                # A closed store refuses in its own words: a new sink would not help.
                self._store.refuse_if_closed(self._channel_id, 1)
                raise RuntimeError(
                    f"channel sink for {self._channel_id!r} is closed; opening a new "
                    "sink (or call channels.write) is required."
                )
            try:
                self._raise_refused()
            except Exception as exc:
                raise also_saying(exc, "The sample of this write was not saved either.") from exc
            self._buf.append(sample)
            self._store.add_waiting(self._key, 1)
            if len(self._buf) >= opts.sink_flush_rows:
                self._flush_locked()
            elif self._timer is None:
                self._timer = threading.Timer(opts.sink_flush_interval_seconds, self._timer_flush)
                self._timer.daemon = True
                self._timer.start()
        return self._uri

    def _timer_flush(self) -> None:
        with self._lock:
            self._timer = None
            try:
                self._flush_locked()
            except Exception as exc:  # noqa: BLE001 - nobody hears this thread
                self._refused = exc

    def _raise_refused(self) -> None:
        """Caller holds ``_lock``."""
        refused, self._refused = self._refused, None
        if refused is not None:
            raise refused

    def _flush_locked(self) -> None:
        """Flush the buffer as one columnar block. Caller holds ``_lock``."""
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        if not self._buf:
            return
        batch = self._buf
        self._buf = []
        # The shared columnar core of ``write_many``: a bare-value block flushes as
        # one typed segment append + one wire push, no per-sample objects.
        self._store.write_waiting(self._key, batch, self._run_id)

    def close(self) -> None:
        """Flush remaining buffered samples and mark closed. Idempotent."""
        with self._lock:
            try:
                self._raise_refused()
                self._flush_locked()
            finally:
                self._closed = True
                self._store.remove_sink(self)


def _channels_dir() -> Path:
    """The project's channels directory (where the daemon serves from)."""
    return channels_folder(resolve_data_dir())


# Names that :func:`query` has said no channel has: once is enough in a process.
_said_unknown: set[str] = set()
_LISTED_AGAIN_SECONDS = 0.5


def _listed_names(client: Any) -> set[str]:
    """The channel names that the service and this process's store know."""
    store = get_channel_store()
    names = {desc.channel_id for desc in client.channels()}
    names.update(desc.channel_id for desc, _ in (store.list_channel_info() if store else []))
    return names


@renamed_keywords({"site": "site_index"})
def query(
    name: str,
    *,
    namespace: str | None = None,
    session_id: str | None = None,
    start: datetime | str | None = None,
    end: datetime | str | None = None,
    last_n: int | None = None,
    max_points: int | None = None,
    instrument_role: str | None = None,
    instrument_channel: str | None = None,
    uut_pin: str | None = None,
    site_index: int | Literal[""] | None = None,
    kind: str | None = None,
) -> pa.Table:
    """One-shot at-rest read of a channel (the pull verb).

    Goes through the daemon's warm index (no per-call disk walk). Poll this in
    your own loop for a sparkline / periodic refresh. ``max_points`` reduces the
    window with M4 for charts. Returns an Arrow table.

    A name read through several wirings is several streams; the name returns
    every one. ``instrument_role``, ``instrument_channel``, ``uut_pin`` and ``site_index``
    (the number of the producing site of a multi-site launch) narrow it: ``None`` is any value,
    a value is an exact match, ``""`` selects the streams with none of that field.

    ``kind`` reads only the samples of one kind: ``number``, ``bool``, ``text``, ``list``
    or ``dict`` (``None`` reads every kind).

    ``start`` and ``end`` take a ``datetime`` or text such as ``"2026-12-24"``; without an
    offset the time is UTC. An empty answer for a name that no channel has gives a warning.

    Raises:
        ValueError: ``kind`` is not one of the five, or a time is not one.
    """
    start, end = as_time(start, "start"), as_time(end, "end")
    full_name = f"{namespace}.{name}" if namespace else name
    with channel_query_client(_channels_dir()) as client:
        table = client.query(
            full_name,
            session_id=session_id,
            start=start,
            end=end,
            last_n=last_n,
            max_points=max_points,
            wiring=WiringFilter(
                instrument_role=instrument_role,
                instrument_channel=instrument_channel,
                uut_pin=uut_pin,
                site_index=site_index,
            ),
            kind=kind,
        )
        if table.num_rows == 0 and full_name not in _said_unknown:
            # What this process just wrote may not be in the service's list yet.
            listed = full_name in _listed_names(client)
            if not listed:  # another store may have written it a moment ago
                time.sleep(_LISTED_AGAIN_SECONDS)
                listed = full_name in _listed_names(client)
            if not listed:
                _said_unknown.add(full_name)
                show_warning(f'No channel named "{full_name}".', stacklevel=frames_to_caller())
    # ``sample_offset`` is an internal ordering cursor (the window-stitch dedup key),
    # never part of the public read contract — drop it from query results.
    if "sample_offset" in table.column_names:
        table = table.drop_columns(["sample_offset"])
    return table


def index_built() -> bool:
    """Whether the channels index is built, without waiting for it. It stays true while a running
    service only reads new files. A service that starts again is not built until it has read the
    files written while none ran.

    Until then :func:`query` waits for it.
    """
    with channel_query_client(_channels_dir()) as client:
        return client.index_built()


@renamed_keywords({"site": "site_index"})
def latest(
    name: str,
    callback: Callable[[ChannelSample], None],
    *,
    namespace: str | None = None,
    instrument_role: str | None = None,
    instrument_channel: str | None = None,
    uut_pin: str | None = None,
    site_index: int | Literal[""] | None = None,
    kind: str | None = None,
) -> Callable[[], None]:
    """Subscribe to the **newest sample** of a channel, conflated per stream (the gauge).

    ``callback`` fires with a :class:`ChannelSample` each time a newer sample
    lands; if you fall behind you get the current one of each stream, never a backlog. The
    sample's value is whatever the channel carries — a number (DMM) or a whole
    array/waveform (scope). Returns an unsubscribe callable.

    A name read through several wirings or sites is several streams; ``instrument_role``,
    ``instrument_channel``, ``uut_pin`` and ``site_index`` narrow it as they do for :func:`query`
    (``None`` is any value, a value is an exact match, ``""`` selects the streams with none),
    and ``kind`` keeps the samples of one kind, also as for :func:`query`.
    """
    full_name = f"{namespace}.{name}" if namespace else name
    wiring = WiringFilter(
        instrument_role=instrument_role,
        instrument_channel=instrument_channel,
        uut_pin=uut_pin,
        site_index=site_index,
    )
    parse_channel_kind(kind)  # a wrong name fails before anything is acquired
    client = ChannelClient(flight_manager.acquire(_channels_dir()))
    unsub_reader = client.on_channel(
        full_name, callback, policy=SubscribePolicy.LATEST, wiring=wiring, kind=kind
    )

    def unsub() -> None:
        unsub_reader()
        client.close()
        flight_manager.release(_channels_dir())

    return unsub


@renamed_keywords({"site": "site_index"})
def live(
    name: str,
    callback: Callable[[pa.RecordBatch], None],
    *,
    namespace: str | None = None,
    max_hz: float | None = None,
    instrument_role: str | None = None,
    instrument_channel: str | None = None,
    uut_pin: str | None = None,
    site_index: int | Literal[""] | None = None,
    kind: str | None = None,
) -> Callable[[], None]:
    """Subscribe to **every sample** of a channel, batched (the chart edge).

    ``callback`` fires with a coalesced :class:`pyarrow.RecordBatch` — a
    lagging consumer catches up in one batch rather than per-sample. ``value``
    holds what :func:`query` returns: numbers for a numeric channel. ``max_hz``
    limits how often ``callback`` fires (coalescing in between); ``None``
    delivers each batch as it arrives. Returns an unsubscribe callable.

    A name read through several wirings or sites is several streams; ``instrument_role``,
    ``instrument_channel``, ``uut_pin`` and ``site_index`` narrow it as they do for :func:`query`
    (``None`` is any value, a value is an exact match, ``""`` selects the streams with none),
    and ``kind`` keeps the samples of one kind, also as for :func:`query`.
    """
    full_name = f"{namespace}.{name}" if namespace else name
    wiring = WiringFilter(
        instrument_role=instrument_role,
        instrument_channel=instrument_channel,
        uut_pin=uut_pin,
        site_index=site_index,
    )
    cb, stop_throttle = _batch_delivery(full_name, callback, max_hz)
    parse_channel_kind(kind)  # a wrong name fails before anything is acquired
    client = ChannelClient(flight_manager.acquire(_channels_dir()))
    unsub_reader = client.on_channel_batch(
        full_name, cb, policy=SubscribePolicy.ALL, wiring=wiring, kind=kind
    )

    def unsub() -> None:
        stop_throttle()
        unsub_reader()
        client.close()
        flight_manager.release(_channels_dir())

    return unsub


def _decode_batches(channel_id: str, batches: list[pa.RecordBatch]) -> list[pa.RecordBatch]:
    """Wire batches (``value`` as JSON text) as one batch with typed values, or one
    per wire batch when their values cannot share a column (two streams of a name)."""

    def decode(some: list[pa.RecordBatch]) -> list[pa.RecordBatch]:
        table = decode_value_column(pa.Table.from_batches(some), channel_id)
        return table.combine_chunks().to_batches()

    try:
        return decode(batches)
    except ChannelTypeError:
        return [decoded for batch in batches for decoded in decode([batch])]


def _batch_delivery(
    channel_id: str, callback: Callable[[pa.RecordBatch], None], max_hz: float | None
) -> tuple[Callable[[pa.RecordBatch], None], Callable[[], None]]:
    """``(deliver, stop)``: ``deliver`` takes wire batches and calls ``callback`` with
    typed values, at most ``max_hz`` times a second. What arrives in between is held
    and delivered together, by a timer when no further batch comes. ``stop`` ends
    the timer."""

    def emit(batches: list[pa.RecordBatch]) -> None:
        for batch in _decode_batches(channel_id, batches):
            callback(batch)

    if not max_hz:
        return lambda batch: emit([batch]), lambda: None

    interval = 1.0 / max_hz
    # Held while ``callback`` runs: the reader and timer threads never overlap in it,
    # and batches stay in order.
    lock = threading.RLock()
    pending: list[pa.RecordBatch] = []
    last = [float("-inf")]
    timer: list[threading.Timer | None] = [None]
    stopped = threading.Event()

    def flush() -> None:
        with lock:
            if timer[0] is threading.current_thread():
                timer[0] = None
            if stopped.is_set() or not pending:
                return
            # Not due yet, also for a timer that fired just before it was cancelled:
            # wait on a timer.
            if (wait := last[0] + interval - time.monotonic()) > 0:
                if timer[0] is None:
                    timer[0] = threading.Timer(wait, flush)
                    timer[0].daemon = True
                    timer[0].start()
                return
            if timer[0] is not None:
                timer[0].cancel()
                timer[0] = None
            batches = list(pending)
            pending.clear()
            last[0] = time.monotonic()
            emit(batches)

    def deliver(batch: pa.RecordBatch) -> None:
        with lock:
            pending.append(batch)
            flush()

    def stop() -> None:
        # No lock: ``stop`` can be called while ``callback`` runs.
        stopped.set()
        if (waiting := timer[0]) is not None:
            waiting.cancel()

    return deliver, stop


def _history_to_wire_batch(
    channel_id: str, table: pa.Table, site_of_wiring: dict[str, int | None] | None = None
) -> pa.RecordBatch | None:
    """Reshape a ``query`` result into one live-shaped RecordBatch.

    Each row carries the site number of its stream, found from its wiring tag in
    *site_of_wiring* (null outside a multi-site launch), as the live tail's rows do.

    ``query`` returns decoded values and drops ``channel_id``/``unit``;
    ``window`` delivers the history prefill in the same shape ``live`` uses so
    the consumer's batch handler is identical for prefill and live tail.
    """
    n = table.num_rows
    if n == 0:
        return None
    names = set(table.column_names)

    def _col(name: str, default: object) -> list:
        return table.column(name).to_pylist() if name in names else [default] * n

    wiring = _col("wiring", "")
    return pa.record_batch(
        {
            "channel_id": [channel_id] * n,
            "received_at": _col("received_at", None),
            "sampled_at": _col("sampled_at", None),
            "value": [encode_value(v) for v in _col("value", None)],
            "driver_method": [s or "" for s in _col("driver_method", "")],
            "unit": [""] * n,
            "sample_interval_seconds": _col("sample_interval_seconds", None),
            "session_id": _col("session_id", None),
            "sample_offset": _col("sample_offset", -1),
            "wiring": wiring,
            "site_index": [(site_of_wiring or {}).get(tag or "") for tag in wiring],
            "writer_key": [w or "" for w in _col("writer_key", "")],
        },
        schema=sample_schema(),
    )


def _dedup_against_history(
    batch: pa.RecordBatch, high_water: dict[tuple[str, str, str], int]
) -> pa.RecordBatch | None:
    """Drop live rows already covered by the history prefill.

    A live row duplicates a history row iff its ``sample_offset`` is at or below the
    high-water mark seen in history for its stream and writer, keyed by
    ``(session_id, wiring, writer_key)``: each writer counts its own offsets on each
    stream, so none shadows another. Returns the survivors (``None`` if every row is a duplicate).
    """
    if not high_water:
        return batch
    sessions = batch.column(SAMPLE_SESSION_COL).to_pylist()
    wirings = batch.column(SAMPLE_WIRING_COL).to_pylist()
    writers = batch.column(SAMPLE_WRITER_COL).to_pylist()
    seqs = batch.column(SAMPLE_OFFSET_COL).to_pylist()
    mask = [
        s is None or q > high_water.get((s, w or "", k or ""), -1)
        for s, w, k, q in zip(sessions, wirings, writers, seqs, strict=True)
    ]
    if all(mask):
        return batch
    if not any(mask):
        return None
    return batch.filter(pa.array(mask))


@renamed_keywords({"dur": "duration", "site": "site_index"})
def window(
    name: str,
    callback: Callable[[pa.RecordBatch], None],
    *,
    duration: float,
    namespace: str | None = None,
    max_hz: float | None = None,
    instrument_role: str | None = None,
    instrument_channel: str | None = None,
    uut_pin: str | None = None,
    site_index: int | Literal[""] | None = None,
    kind: str | None = None,
) -> Callable[[], None]:
    """Backfill the last ``duration`` seconds, then continue live (the chart window).

    Delivers the channel's last ``duration`` seconds of history as an initial
    :class:`pyarrow.RecordBatch`, then keeps ``callback`` fed with new samples —
    the "show me the last 30 seconds, live" pattern. History and live arrive in
    the same batch shape (both carry the ``wiring`` column naming each row's stream)
    and are joined at the seam with no gap (subscribe runs before the history read)
    and no double-counted sample: a live row is dropped only when its stream
    and writer already have that ``sample_offset`` in history, so a name read through
    several wirings, or written by several processes, loses no row. ``value`` is typed as for
    :func:`live`. ``max_hz`` throttles the live tail. Returns an unsubscribe callable.

    The wiring fields and ``kind`` narrow the samples (history and live) as they do for
    :func:`query`.

    Raises:
        TypeError: ``dur`` was passed (use ``duration``).
        ValueError: ``kind`` is not one of the five.
    """
    full_name = f"{namespace}.{name}" if namespace else name
    wiring = WiringFilter(
        instrument_role=instrument_role,
        instrument_channel=instrument_channel,
        uut_pin=uut_pin,
        site_index=site_index,
    )

    lock = threading.Lock()
    live_buffer: list[pa.RecordBatch] = []
    high_water: dict[tuple[str, str, str], int] = {}
    buffering = [True]
    forward, stop_throttle = _batch_delivery(full_name, callback, max_hz)

    def _on_live(batch: pa.RecordBatch) -> None:
        with lock:
            if buffering[0]:
                live_buffer.append(batch)
                return
            deduped = _dedup_against_history(batch, high_water)
        if deduped is not None and deduped.num_rows:
            forward(deduped)

    # Subscribe BEFORE the history read so nothing written in between is lost
    # (subscribe-before-query closes the gap; the sample_offset closes the dup).
    parse_channel_kind(kind)  # a wrong name fails before anything is acquired
    client = ChannelClient(flight_manager.acquire(_channels_dir()))
    unsub_reader = client.on_channel_batch(
        full_name, _on_live, policy=SubscribePolicy.ALL, wiring=wiring, kind=kind
    )

    now = datetime.now(UTC)
    max_points = int(duration * max_hz) if max_hz else None
    history = client.query(
        full_name,
        start=now - timedelta(seconds=duration),
        max_points=max_points,
        keep_wiring=True,
        wiring=wiring,
        kind=kind,
    )
    if SAMPLE_OFFSET_COL in history.column_names and history.num_rows:
        for s, w, k, q in zip(
            history.column(SAMPLE_SESSION_COL).to_pylist(),
            history.column(SAMPLE_WIRING_COL).to_pylist(),
            history.column(SAMPLE_WRITER_COL).to_pylist(),
            history.column(SAMPLE_OFFSET_COL).to_pylist(),
            strict=True,
        ):
            if s is not None and q > high_water.get((s, w or "", k or ""), -1):
                high_water[(s, w or "", k or "")] = q

    site_of_wiring = {
        d.stream_key.tag: d.site_index for d in client.channels() if d.channel_id == full_name
    }
    hist_batch = _history_to_wire_batch(full_name, history, site_of_wiring)
    if hist_batch is not None:
        for batch in _decode_batches(full_name, [hist_batch]):
            callback(batch)

    # Flush the buffered live tail (deduped) under the lock, then hand the live
    # stream straight through. Holding the lock here serializes the seam with
    # any reader-thread delivery, so the tail can't interleave with live.
    with lock:
        for b in live_buffer:
            deduped = _dedup_against_history(b, high_water)
            if deduped is not None and deduped.num_rows:
                for batch in _decode_batches(full_name, [deduped]):
                    callback(batch)
        live_buffer.clear()
        buffering[0] = False

    def unsub() -> None:
        stop_throttle()
        unsub_reader()
        client.close()
        flight_manager.release(_channels_dir())

    return unsub


@contextmanager
def stream(
    name: str,
    *,
    namespace: str | None = None,
    instrument_role: str = "",
    instrument_channel: str = "",
    uut_pin: str = "",
) -> Iterator[_ChannelSink]:
    """Context-managed channel sink — multi-sample append.

    Usage::

        with channels.stream("iv_curve.i") as sink:
            for v in voltages:
                psu.set_voltage(v)
                sink.write(dmm.read_current())

    Differs from repeated :func:`write` calls only in ergonomics —
    the author names the channel once and gets a sink to push samples
    into. Per design doc §3, this is the symmetric power-user form of
    a channel writer; the equivalent for FileStore is
    :func:`testerkit.filestore.stream` (signature today, real sink in
    build item 2 / C5).

    Args:
        name: Channel identifier.
        namespace: Optional prefix sugar; effective channel_id
            becomes ``"{namespace}.{name}"``.
        instrument_role: The instrument role the stream is read through; same meaning
            as on :func:`declare`.
        instrument_channel: The instrument channel; same meaning as on :func:`declare`.
        uut_pin: The UUT pin the stream is wired to; same meaning as on :func:`declare`.

    The stream written is the name plus these three values (see :func:`write`).

    Yields:
        :class:`_ChannelSink` with ``.write(sample)`` and ``.close()``.
    """
    full_name = f"{namespace}.{name}" if namespace else name
    sink = _ChannelSink(
        _resolve_store(),
        full_name,
        run_id=_resolve_run_id(),
        instrument_role=instrument_role,
        instrument_channel=instrument_channel,
        uut_pin=uut_pin,
    )
    try:
        yield sink
    finally:
        sink.close()


__all__ = [
    "declare",
    "latest",
    "live",
    "query",
    "stream",
    "window",
    "write",
    "write_many",
]
