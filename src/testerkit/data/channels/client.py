"""Arrow Flight client for cross-process channel access.

Provides the same write/subscribe API as ChannelStore but over Flight RPC.
"""

from __future__ import annotations

import itertools
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

import pyarrow as pa
import pyarrow.flight as flight

from testerkit.data._flight_query import call_options
from testerkit.data._flight_subscribe import subscribe
from testerkit.data.channels import flight_manager
from testerkit.data.channels.models import (
    CHANNEL_TYPE_ERROR,
    CHANNELS_FLIGHT_DB,
    CHANNELS_PUT_COMMAND,
    ChannelDescriptor,
    ChannelKind,
    ChannelSample,
    ChannelTypeError,
    SessionStream,
    SubscribePolicy,
    WiringFilter,
    batch_row_to_sample,
    channel_kind,
    encode_value,
    parse_channel_kind,
    sample_schema,
    stream_key,
)
from testerkit.data.index_wait import read_status, wait_until_built
from testerkit.utils.renamed_keywords import renamed_keywords


def _subscribe_ticket(
    channel_id: str, policy: SubscribePolicy, wiring: WiringFilter | None = None
) -> flight.Ticket:
    """Build a shared-server subscribe ticket.

    ``channels\\0__SUBSCRIBE__\\0channel_id=<id>`` — the server-side equality
    filter routes only this channel's rows to the subscriber (no client-side
    broadcast). The ``"*"`` wildcard subscribes to every channel: it sends NO
    ``channel_id`` predicate (empty filter = all rows). ``LATEST`` adds
    ``&conflate=latest`` (the gauge that keeps the newest batch of each stream). A *wiring*
    filter's ``site_index`` rides as a predicate (the live rows carry their site's number).
    """
    parts = [] if channel_id == "*" else [f"channel_id={quote(channel_id)}"]
    if wiring is not None and wiring.site_index is not None:
        parts.append(f"site_index={wiring.site_index}")
    if policy is SubscribePolicy.LATEST:
        parts.append("conflate=latest")
    return flight.Ticket(f"{CHANNELS_FLIGHT_DB}\0__SUBSCRIBE__\0{'&'.join(parts)}".encode())


class _StreamGate:
    """Keeps the live rows whose stream passes a :class:`WiringFilter` and a kind.

    A live row names its stream by tag and session; the stream's wiring and the kind that
    session wrote are read from the daemon's registry, fetched when a row is first seen (a
    stream that appears later is picked up the same way). The site is filtered by the
    daemon.
    """

    def __init__(
        self, client: ChannelClient, wiring: WiringFilter, kind: ChannelKind | None
    ) -> None:
        self._client = client
        self._wiring = wiring
        self._kind = kind
        self._verdicts: dict[tuple[str, str, str], bool] = {}
        self._lock = threading.Lock()

    def __call__(self, batch: pa.RecordBatch) -> pa.RecordBatch | None:
        names = batch.schema.names
        if "channel_id" not in names or "wiring" not in names or "session_id" not in names:
            return batch
        keys = list(
            zip(
                batch.column("channel_id").to_pylist(),
                (s or "" for s in batch.column("session_id").to_pylist()),
                (w or "" for w in batch.column("wiring").to_pylist()),
                strict=True,
            )
        )
        with self._lock:
            if any(key not in self._verdicts for key in keys):
                self._refresh()
            mask = [self._verdicts.get(key, False) for key in keys]
        if all(mask):
            return batch
        if not any(mask):
            return None
        return batch.filter(pa.array(mask))

    def _refresh(self) -> None:
        for session_id, key, kind, _last in self._client.stream_kinds():
            self._verdicts[(key.channel_id, session_id, key.tag)] = self._wiring.matches(key) and (
                self._kind is None or kind is self._kind
            )


class ChannelClient:
    """Connect to a ChannelStore Flight server.

    Provides write() and on_channel() matching ChannelStore's API,
    but communicating over Arrow Flight RPC.
    """

    def __init__(self, location: str = "grpc://localhost:8815") -> None:
        self._location = location
        self._client = flight.connect(location)
        self._built = False  # whether the service's index was found built
        self._readers: list[tuple[Callable[[], None], threading.Thread]] = []
        self._stop = threading.Event()
        # Per-channel monotonic write position — this remote producer stamps
        # the same sample_offset the in-process ChannelStore does, so the daemon
        # carries it unchanged into both the relayed live batch and the index.
        self._channel_seq: dict[str, itertools.count] = {}
        # This client is a writer of its own: its offsets count from 0.
        self._writer_key = str(uuid4())

    def _wait_for_index(self) -> None:
        """Wait, as the caller's policy says, until the service's index is built."""
        if not self._built:
            self._built = wait_until_built(lambda: read_status(self._client), "channels")

    def index_built(self) -> bool:
        """Whether the service's index is built. Never waits."""
        return read_status(self._client).built

    @renamed_keywords({"source": "driver_method", "sample_interval": "sample_interval_seconds"})
    def write(
        self,
        channel_id: str,
        value: object,
        *,
        driver_method: str = "",
        unit: str | None = None,
        sample_interval_seconds: float | None = None,
        sampled_at: datetime | None = None,
        session_id: str | None = None,
    ) -> None:
        """Write a value to a remote channel via do_put.

        ``sampled_at`` (build item 11) is the optional hardware-side
        acquisition timestamp; ``None`` when the remote producer
        doesn't know. ``session_id`` attributes the sample to a session
        in the service's index; ``None`` for sessionless writes.
        """
        value_str = encode_value(value)
        seq = next(self._channel_seq.setdefault(channel_id, itertools.count()))
        schema = sample_schema()
        batch = pa.record_batch(
            {
                "channel_id": [channel_id],
                "received_at": [datetime.now(UTC)],
                "sampled_at": [sampled_at],
                "value": [value_str],
                "driver_method": [driver_method],
                "unit": [unit or ""],
                "sample_interval_seconds": [sample_interval_seconds],
                "session_id": [session_id],
                "sample_offset": [seq],
                "wiring": [""],  # a remote producer writes the unwired stream
                "site_index": [None],
                "writer_key": [self._writer_key],
            },
            schema=schema,
        )
        descriptor = flight.FlightDescriptor.for_command(CHANNELS_PUT_COMMAND)
        writer, _ = self._client.do_put(descriptor, schema, options=call_options())
        writer.write_batch(batch)
        writer.close()

    def _gated(
        self,
        callback: Callable[[pa.RecordBatch], None],
        wiring: WiringFilter | None,
        kind: ChannelKind | None,
    ) -> Callable[[pa.RecordBatch], None]:
        """*callback* behind the role / channel / pin and kind check (when there is one)."""
        wiring = wiring or WiringFilter()
        if kind is None and (
            wiring.instrument_role is None
            and wiring.instrument_channel is None
            and wiring.uut_pin is None
            and wiring.site is None
        ):
            return callback
        gate = _StreamGate(self, wiring, kind)

        def gated(batch: pa.RecordBatch) -> None:
            kept = gate(batch)
            if kept is not None and kept.num_rows:
                callback(kept)

        return gated

    def on_channel(
        self,
        channel_id: str,
        callback: Callable[[ChannelSample], None],
        *,
        policy: SubscribePolicy = SubscribePolicy.ALL,
        wiring: WiringFilter | None = None,
        kind: str | None = None,
    ) -> Callable[[], None]:
        """Subscribe to live channel data via do_get (per-sample callback).

        ``policy=LATEST`` conflates to the newest sample of each stream. *wiring* and *kind*
        narrow the samples as they do for :meth:`query`. Spawns a reader thread. Returns an
        unsubscribe callable.
        """
        chosen = parse_channel_kind(kind)

        def _on_batch(batch: pa.RecordBatch) -> None:
            for i in range(batch.num_rows):
                callback(batch_row_to_sample(batch, i))

        unsub, thread = subscribe(
            self._client,
            _subscribe_ticket(channel_id, policy, wiring),
            self._gated(_on_batch, wiring, chosen),
            name=f"channel-sub-{channel_id}",
            client_stop=self._stop,
        )
        self._readers.append((unsub, thread))
        return unsub

    def on_channel_batch(
        self,
        channel_id: str,
        callback: Callable[[pa.RecordBatch], None],
        *,
        policy: SubscribePolicy = SubscribePolicy.ALL,
        wiring: WiringFilter | None = None,
        kind: str | None = None,
    ) -> Callable[[], None]:
        """Subscribe to live channel data as whole (coalesced) batches.

        Each batch the service yields is handed to ``callback`` once — the
        consumer decodes N rows columnar instead of paying a per-sample
        callback. Spawns a reader thread; returns an unsubscribe callable.
        """
        unsub, thread = subscribe(
            self._client,
            _subscribe_ticket(channel_id, policy, wiring),
            self._gated(callback, wiring, parse_channel_kind(kind)),
            name=f"channel-sub-batch-{channel_id}",
            client_stop=self._stop,
        )
        self._readers.append((unsub, thread))
        return unsub

    def query(
        self,
        channel_id: str,
        *,
        session_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        max_points: int | None = None,
        last_n: int | None = None,
        sample_offset: int | None = None,
        sample_count: int | None = None,
        wiring: WiringFilter | None = None,
        keep_wiring: bool = False,
        kind: str | None = None,
        writer_key: str | None = None,
    ) -> pa.Table:
        """Historical query via do_get with query params in ticket.

        Args:
            channel_id: Channel to query.
            session_id: If provided, only return data for this session.
            start: Filter rows after this time (zoom window start).
            end: Filter rows before this time (zoom window end).
            max_points: Downsample to at most this many rows (M4).
            last_n: Return only the last N rows.
            sample_offset: Return only the row at this ``sample_offset`` of each
                matching stream (what a single-sample link points at).
            sample_count: With ``sample_offset``, that many rows from it on.
            wiring: Which of the name's streams to read (``None`` = all of them);
                see :class:`WiringFilter`.
            keep_wiring: Keep each row's ``wiring`` tag column (the stream it
                belongs to) and ``writer_key`` — what a reader that stitches history
                to a live tail keys its seam by. Off, the columns are dropped.
            writer_key: Read only what one writer (one producing process) stored,
                named by the first 8 characters of its id (``""`` is the data TesterKit 0.7
                wrote); ``None`` reads every writer.
            kind: Read only the samples of the sessions that wrote this kind
                (see :class:`ChannelKind`); ``None`` reads every kind.
        """
        chosen = parse_channel_kind(kind)
        params: list[str] = []
        if chosen is not None:
            params.append(f"kind={chosen}")
        if session_id is not None:
            params.append(f"session_id={quote(session_id)}")
        if start is not None:
            params.append(f"start={quote(start.isoformat())}")
        if end is not None:
            params.append(f"end={quote(end.isoformat())}")
        if max_points is not None:
            params.append(f"max_points={max_points}")
        if last_n is not None:
            params.append(f"last_n={last_n}")
        if sample_offset is not None:
            params.append(f"sample_offset={sample_offset}")
        if sample_count is not None:
            params.append(f"sample_count={sample_count}")
        if wiring is not None:
            params.extend(
                f"{name}={quote(value)}" for name, value in wiring.to_query_params().items()
            )
        if keep_wiring:
            params.append("keep_wiring=1")
        if writer_key is not None:
            params.append(f"writer_key={quote(writer_key)}")
        # ``channels\0<channel_id>?params`` routes to the query-hook verb.
        payload = channel_id + "?" + "&".join(params)
        ticket = flight.Ticket(f"{CHANNELS_FLIGHT_DB}\0{payload}".encode())
        self._wait_for_index()
        try:
            return self._client.do_get(ticket, options=call_options()).read_all()
        except flight.FlightServerError as exc:
            info = exc.extra_info or b""
            if info.startswith(CHANNEL_TYPE_ERROR):
                raise ChannelTypeError(info[len(CHANNEL_TYPE_ERROR) :].decode()) from exc
            raise

    def stream_writers(
        self, channel_id: str, session_id: str | None = None
    ) -> list[tuple[str, str, str]]:
        """Every ``(session_id, wiring tag, writer_key)`` that stored a sample of the
        name, from all stored and live rows; ``session_id`` keeps one session's."""
        self._wait_for_index()
        payload = f"__writers__:{channel_id}"
        if session_id:
            payload += f"?session_id={quote(session_id)}"
        ticket = flight.Ticket(f"{CHANNELS_FLIGHT_DB}\0{payload}".encode())
        table = self._client.do_get(ticket, options=call_options()).read_all()
        return [
            (row["session_id"] or "", row["wiring"] or "", row["writer_key"] or "")
            for row in table.to_pylist()
        ]

    def channel_registry(self) -> pa.Table:
        """Fetch the service's registry rows: one version row per stream (a channel
        name plus its wiring) per session, with ``last_updated_at``.

        Unlike :meth:`channels` (one current descriptor per stream), this returns
        every session's row — for liveness/discovery.
        """
        self._wait_for_index()
        ticket = flight.Ticket(f"{CHANNELS_FLIGHT_DB}\0__registry__".encode())
        reader = self._client.do_get(ticket, options=call_options())
        return reader.read_all()

    def stream_kinds(self) -> list[SessionStream]:
        """Every registry row as what a session wrote on a stream, and when last."""
        return [
            SessionStream(
                row["session_id"] or "",
                stream_key(
                    row["channel_id"],
                    row["instrument_role"],
                    row["instrument_channel"],
                    row["uut_pin"],
                    row["site_index"],
                    row["site"],
                ),
                channel_kind(row["value_type"]),
                row["last_updated_at"] or row["first_seen_at"],
            )
            for row in self.channel_registry().to_pylist()
        ]

    def channels(self) -> list[ChannelDescriptor]:
        """List available streams with their descriptors — one per stream and kind, so
        a name read through several wirings is listed once per wiring, and a stream that
        sessions wrote with several kinds once per kind (the newest session's descriptor).

        The service serves the full ``ChannelDescriptor`` (unit, role, wiring, …) as a
        JSON row per stream over the ``__channels__`` enumeration verb.
        """
        self._wait_for_index()
        ticket = flight.Ticket(f"{CHANNELS_FLIGHT_DB}\0__channels__".encode())
        table = self._client.do_get(ticket, options=call_options()).read_all()
        return [
            ChannelDescriptor.model_validate_json(row)
            for row in table.column("descriptor").to_pylist()
        ]

    def close(self) -> None:
        """Stop all reader threads and close the connection."""
        self._stop.set()
        for unsub, _thread in self._readers:
            unsub()
        for _unsub, thread in self._readers:
            thread.join(timeout=2.0)
        self._readers.clear()
        self._client.close()


@contextmanager
def channel_query_client(channels_dir: Path) -> Iterator[ChannelClient]:
    """Connect to the channels daemon for at-rest query (req 2: no client reglob).

    Acquires (spawning if needed) the singleton channels daemon — which
    owns the warm index — and yields a client bound to it. Releases the
    daemon ref on exit. Use this instead of constructing an ephemeral
    globbing ``ChannelStore`` for reads: query goes through the daemon's
    index, never a per-call disk walk.
    """
    location = flight_manager.acquire(channels_dir)
    client = ChannelClient(location)
    try:
        yield client
    finally:
        client.close()
        flight_manager.release(channels_dir)
