"""Wire a ChannelStore onto the shared ``DuckDBFlightServer``.

Channels has no SQL-over-one-table read and no plain-insert write, so it rides
the shared server through its two extension seams:

- **do_put → put-hook** (``ingest_batch``): index the live samples + return the
  batch for per-subscriber fan-out. The wire batch carries the ``channel_id``
  column, so the shared server's per-subscription equality filter routes each
  subscriber its channel with no client-side broadcast noise.
- **do_get → query-hook**: the typed read verb (range / last-N / decimate /
  ``session_id``) plus the ``__registry__`` and ``__channels__`` discovery
  verbs — so a channels db needs no DuckDB connection on the server.

Live subscribe uses the shared per-subscription buffer with a ``channel_id``
predicate; channels registers NO ``replay_sql``, so the buffer is lossy
(drop-oldest + gap, recover from the durable segment) — the channels contract.
Client-chosen ``LATEST`` conflation rides the buffer's ``conflate`` flag.
"""

from __future__ import annotations

import threading
from datetime import datetime
from functools import lru_cache
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, urlparse

import pyarrow as pa
import pyarrow.flight as flight

from testerkit.config_errors import warn
from testerkit.data._duckdb_flight_server import DuckDBFlightServer
from testerkit.data.channels.models import (
    CHANNEL_TYPE_ERROR,
    CHANNELS_FLIGHT_DB,
    SEGMENT_PATH_COLUMN,
    ChannelDescriptor,
    ChannelTypeError,
    StreamKey,
    WiringFilter,
    sample_schema,
    stream_key,
)
from testerkit.data.models import ensure_utc

if TYPE_CHECKING:
    from testerkit.data.channels.store import ChannelStore

_REGISTRY_VERB = "__registry__"
_CHANNELS_VERB = "__channels__"
# Lock-free liveness verb: answers without touching the store/index, so a busy
# daemon (writers holding _index_lock) is never falsely declared dead. A probe
# routed through store.query would contend on _index_lock under write load and
# trigger a spurious kill-and-respawn — the channels concurrent-write collapse.
_PING_VERB = "__ping__"
# ``__sql__:<statement>`` — a read-only SQL statement over the index, for the Grafana
# pgwire server (the same way the events and runs daemons answer SQL tickets).
SQL_VERB_PREFIX = "__sql__:"
# ``__writers__:{channel_id}[?session_id=...]`` — who wrote the name, per session and wiring.
WRITERS_VERB_PREFIX = "__writers__:"


def _channel_descriptors_table(store: ChannelStore) -> pa.Table:
    """Enumeration verb result: one ``descriptor`` JSON row per active channel.

    Replaces the old ``list_flights`` app_metadata carrier — the client rebuilds
    each ``ChannelDescriptor`` from the JSON.
    """
    descs = [desc for desc, _schema in store.list_channel_info()]
    return pa.table({"descriptor": pa.array([d.model_dump_json() for d in descs], type=pa.utf8())})


def _make_query_hook(store: ChannelStore):  # type: ignore[no-untyped-def]
    """do_get verb router: discovery verbs, else ``channel_id?params`` → query."""

    def hook(payload: str) -> pa.Table:
        if payload == _PING_VERB:
            return pa.table({"ok": pa.array([1], type=pa.int8())})
        if payload == _REGISTRY_VERB:
            return store.query_registry()
        if payload == _CHANNELS_VERB:
            return _channel_descriptors_table(store)
        if payload.startswith(WRITERS_VERB_PREFIX):
            name, _, query_str = payload[len(WRITERS_VERB_PREFIX) :].partition("?")
            return store.stream_writers(name, parse_qs(query_str).get("session_id", [None])[0])
        if payload.startswith(SQL_VERB_PREFIX):
            return store.sql(payload[len(SQL_VERB_PREFIX) :])
        channel_id, _, query_str = payload.partition("?")
        params = parse_qs(query_str, keep_blank_values=True)
        kwargs: dict[str, object] = {"wiring": WiringFilter.from_query_params(params)}
        if "kind" in params:
            kwargs["kind"] = params["kind"][0]
        if "session_id" in params:
            kwargs["session_id"] = params["session_id"][0]
        if params.get("keep_wiring") == ["1"]:
            kwargs["keep_wiring"] = True
        if "writer_key" in params:
            kwargs["writer_key"] = params["writer_key"][0]
        if "max_points" in params:
            kwargs["max_points"] = int(params["max_points"][0])
        if "last_n" in params:
            kwargs["last_n"] = int(params["last_n"][0])
        if "sample_offset" in params:
            kwargs["sample_offset"] = int(params["sample_offset"][0])
        if "sample_count" in params:
            kwargs["sample_count"] = int(params["sample_count"][0])
        if "start" in params:
            kwargs["start"] = ensure_utc(datetime.fromisoformat(params["start"][0]))
        if "end" in params:
            kwargs["end"] = ensure_utc(datetime.fromisoformat(params["end"][0]))
        try:
            return store.query(channel_id, **kwargs)  # type: ignore[arg-type]
        except ChannelTypeError as exc:
            # Carried as extra_info so the client raises it again, message intact.
            raise flight.FlightServerError(
                str(exc), extra_info=CHANNEL_TYPE_ERROR + str(exc).encode()
            ) from exc

    return hook


@lru_cache(maxsize=1024)
def _stream_key_from_descriptor(meta: bytes) -> StreamKey:
    """The stream key a ``do_put`` descriptor's bytes name. Bounded LRU: the per-batch
    hot path stays parse-free, and a long-lived daemon never accumulates one entry
    per descriptor it has ever seen."""
    return ChannelDescriptor.model_validate_json(meta).stream_key


def _make_put_hook(store: ChannelStore):  # type: ignore[no-untyped-def]
    """do_put handler: absorb the descriptor, index the batch.

    Returns ``None`` — fan-out is NOT driven off the hook return. Both the do_put
    path (here, via ``ingest_batch``) and an in-process ``store.write`` funnel
    through the store's ``_notify_batch``, and the ``on_batch`` bridge registered
    in :func:`register_channel_hooks` is the single fan-out into the server's
    subscribers. The producer pushes one channel per ``do_put``, so the batch is
    single-``channel_id``.
    """

    def hook(table: pa.Table) -> pa.Table | None:
        if table.num_rows == 0:
            return None
        if SEGMENT_PATH_COLUMN in table.column_names:
            # The writer's notify: a file grew or ended — index what is new.
            if store._index is not None:
                for path in table.column(SEGMENT_PATH_COLUMN).to_pylist():
                    store._index.ingest_segment(path)
            return None
        channel_id = table.column("channel_id")[0].as_py()
        # The stream key is the name plus the wiring the descriptor carries (a
        # write with no descriptor — a remote ``ChannelClient.write`` — is the
        # unwired stream).
        meta = (table.schema.metadata or {}).get(b"testerkit.channel_descriptor")
        key = _stream_key_from_descriptor(meta) if meta else stream_key(channel_id, "", "", "")
        session_id = ""
        if "session_id" in table.column_names:
            session_id = table.column("session_id")[0].as_py() or ""
        # Absorb the descriptor ONCE per stream and session (each session writes its own
        # value type). After the first batch the registry holds it, so the
        # per-batch hot path skips the metadata parse + the registry INSERT under
        # _index_lock — and keeps ingest_batch's columnar fast path alive (it
        # needs the registered scalar descriptor to take the columnar branch).
        if store._index is not None and not store._index.has_session(key, session_id):
            store._index.absorb_descriptor(channel_id, table.schema, live=True)
        for batch in table.to_batches():
            try:
                store.ingest_batch(key, batch)
            except (OSError, ValueError, pa.ArrowException) as exc:
                warn(
                    f"Channel ingest failed for {channel_id!r}: {exc}",
                    stacklevel=2,
                )
        return None

    return hook


def register_channel_hooks(server: DuckDBFlightServer, store: ChannelStore) -> None:
    """Register the channels put/query/subscribe seams on a shared server.

    The ``on_batch`` bridge is the one fan-out into the server's subscribers:
    every batch the store produces — a remote ``do_put`` (via the put-hook's
    ``ingest_batch``) or an in-process ``store.write`` — fires ``_notify_batch``,
    which the bridge relays to ``_publish``; the per-subscription ``channel_id``
    predicate then routes each subscriber its channel.
    """
    server.register_put_hook(CHANNELS_FLIGHT_DB, _make_put_hook(store))
    server.register_query_hook(CHANNELS_FLIGHT_DB, _make_query_hook(store))
    # No replay_sql → the subscribe buffer is lossy (drop-oldest + gap), the
    # channels live-tail contract. The stream yields sample_schema batches.
    server.register_subscribe_schema(CHANNELS_FLIGHT_DB, sample_schema())

    def _relay(_channel_id: str, batch: pa.RecordBatch) -> None:
        # Skip the table-build + publish when nobody is subscribed — the daemon's
        # ingest hot path (a pure-write workload has no live subscribers) pays
        # nothing for fan-out it won't do.
        if server.has_subscribers(CHANNELS_FLIGHT_DB):
            server._publish(CHANNELS_FLIGHT_DB, pa.Table.from_batches([batch]))

    store.on_batch(None, _relay)


def start_server_background(
    store: ChannelStore,
    location: str = "grpc://127.0.0.1:0",
) -> tuple[DuckDBFlightServer, str]:
    """Start a shared Flight server wired for ``store`` in a background thread.

    Returns ``(server, actual_location)`` with the OS-assigned port substituted
    when ``location`` requested port 0, preserving the requested host.
    """
    # parallel=True so concurrent producers' do_put isn't serialized on a
    # server-wide lock channels doesn't need (the store owns its index locking)
    # — matches the daemon and the bespoke server's lock-free do_put.
    server = DuckDBFlightServer(location, parallel=True)
    register_channel_hooks(server, store)
    parsed = urlparse(location)
    host = parsed.hostname or "127.0.0.1"
    actual_location = f"grpc://{host}:{server.port}"
    threading.Thread(target=server.serve, daemon=True, name="channel-flight").start()
    return server, actual_location
