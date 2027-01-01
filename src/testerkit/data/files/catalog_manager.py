"""Files catalog daemon manager + client helpers.

Subclasses ``DaemonManager`` for the files catalog DuckDB daemon and
provides the client-side query/push/discovery helpers consumers use to
reach the daemon's warm catalog (req 2) instead of walking the tree.

Blobs + ``.meta.json`` sidecars are the durable truth; the in-memory
catalog is rebuilt from them on every daemon start.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.flight as flight

from testerkit.config_errors import warn
from testerkit.data._daemon_lifecycle import (
    DaemonManager,
    _installed_version,
    _version_tuple,
)
from testerkit.data._flight_query import (
    FlightQueryClient,
    _drop_pooled_client,
    _get_pooled_client,
    call_options,
    probe_sql,
)
from testerkit.data._flight_subscribe import subscribe
from testerkit.data._push_relay import PushRelay
from testerkit.data._sql_helpers import older_than
from testerkit.data.files._backend import files_place, place_id
from testerkit.data.files.catalog import (
    CATALOG_ARROW_SCHEMA,
    FRAME_ARROW_SCHEMA,
    FRAMES_DB,
    LISTING_DB,
    STREAMS_UNKNOWN,
)
from testerkit.data.files.models import (
    FILE_METADATA_SCHEMA_VERSION,
    FileStream,
    ListingQuery,
)
from testerkit.data.page_cursor import CursorKey

# The live stream-frame relay: how frames are batched on their way to the catalog service.
_FRAME_BATCH_ROWS = 256  # batch size: a batch is sent when it has this many frames
_FRAME_MAX_WAIT_SECONDS = 0.05  # longest time a frame waits for its batch to fill
_FRAME_QUEUE_MAX = 1024  # frames waiting to be sent before the oldest is dropped


class FilesCatalogManager(DaemonManager):
    """Manages the files catalog DuckDB service."""

    _state_name = "_files_catalog.json"
    _lock_name = "_files_catalog.lock"
    _ready_name = "_files_catalog_ready"
    _pid_name = "_files_catalog_pid"
    _daemon_module = "testerkit.data.files._catalog_daemon"
    _port_file = "_files_catalog_flight_port"

    def __init__(self, daemon_dir: Path, place: str | None = None) -> None:
        super().__init__(daemon_dir)
        self._place = place_id(place or files_place(self._dir))

    def _daemon_identity(self) -> dict[str, Any]:
        """The testerkit version, the files schema stamp and the place whose files the
        service lists, so a service of another schema epoch or place is not reused."""
        return {
            "testerkit_version": _installed_version(),
            "schema_version": FILE_METADATA_SCHEMA_VERSION,
            "files_place": self._place,
        }

    def serves_place(self, running_state: dict[str, Any]) -> bool:
        return running_state.get("files_place") == self._place

    def _is_newer(self, running_state: dict[str, Any]) -> bool:
        """The version decides; at the same version number, the higher schema stamp."""
        theirs = _version_tuple(running_state.get("testerkit_version", "0.0.0"))
        if theirs != _version_tuple(_installed_version()):
            return theirs > _version_tuple(_installed_version())
        stamp = running_state.get("schema_version", "0")
        return _version_tuple(stamp) > _version_tuple(FILE_METADATA_SCHEMA_VERSION)

    def _can_reuse(self, running_state: dict[str, Any]) -> bool:
        """The version ratchet, and the running daemon's schema stamp and place must equal
        ours. A daemon without them predates them and is replaced."""
        return (
            running_state.get("schema_version") == FILE_METADATA_SCHEMA_VERSION
            and self.serves_place(running_state)
            and super()._can_reuse(running_state)
        )


def acquire(files_dir: Path) -> str:
    """Acquire a ref to the catalog daemon, starting it if needed.

    Returns the gRPC location string for Flight queries. Probes the daemon
    after acquiring: a wedged or dead Flight thread (PID alive but not
    responding) is killed and respawned so callers get a working connection.
    """
    return FilesCatalogManager(files_dir).acquire_answering(
        "files", lambda location: probe_sql(location, "files")
    )


def release(files_dir: Path) -> None:
    """Release our reference to the catalog daemon."""
    FilesCatalogManager(files_dir).release()


def is_running(files_dir: Path, place: str | None = None) -> bool:
    """Return True iff a live catalog daemon is serving ``files_dir`` and *place* (by
    default the place where this data folder keeps its files), and this program may
    send it what it writes: never one of a newer TesterKit that it cannot use.

    Inspection only — never spawns. Consumers use this to prefer the
    warm catalog when a daemon is up, and fall back to the local walk
    otherwise (so unit tests with throwaway data dirs don't spawn a
    per-test daemon). Phase E removes the walk fallback entirely.
    """
    manager = FilesCatalogManager(files_dir, place)
    if manager.running() is None:
        return False
    state = manager.read_state()
    return manager.serves_place(state) and (
        manager._can_reuse(state) or not manager._is_newer(state)
    )


def _sql_str(value: str) -> str:
    return value.replace("'", "''")


def query_catalog(files_dir: Path, sql: str) -> list[dict[str, Any]]:
    """Run a catalog SQL query against the daemon (acquires + releases)."""
    location = acquire(files_dir)
    try:
        client = FlightQueryClient(
            location,
            "files",
            reacquire=lambda: acquire(files_dir),
            label="FileCatalog",
        )
        return client.query(sql)
    finally:
        release(files_dir)


def index_built(files_dir: Path) -> bool:
    """Whether the catalog has read every stored file. Never waits."""
    location = acquire(files_dir)
    try:
        client = FlightQueryClient(
            location, "files", reacquire=lambda: acquire(files_dir), label="FileCatalog"
        )
        return client.index_built()
    finally:
        release(files_dir)


def resolve_uri(files_dir: Path, uri: str) -> str | None:
    """Resolve a ``file://`` URI to its on-disk path via the warm catalog."""
    rows = query_catalog(
        files_dir,
        f"SELECT path FROM file_catalog WHERE uri = '{_sql_str(uri)}' LIMIT 1",
    )
    return rows[0]["path"] if rows else None


def list_recent(files_dir: Path, limit: int) -> list[dict[str, Any]]:
    """Return the ``limit`` most-recent catalog rows, newest first."""
    return query_catalog(
        files_dir,
        f"SELECT * FROM file_catalog ORDER BY created_at DESC LIMIT {int(limit)}",
    )


def list_with_streams(
    files_dir: Path, query: ListingQuery
) -> tuple[list[dict[str, Any]], list[FileStream] | None]:
    """The newest ``query.limit`` catalog rows and the files being streamed, in one answer,
    so that a file is never in both or in neither (see
    :func:`~testerkit.data.files.catalog.listing_table`). The streams are ``None`` when they
    are not known now."""
    location = acquire(files_dir)
    try:
        client = FlightQueryClient(
            location,
            LISTING_DB,
            reacquire=lambda: acquire(files_dir),
            label="FileCatalog",
            store="files",
        )
        table = client.query_arrow(query.model_dump_json())
    finally:
        release(files_dir)
    rows = table.to_pylist()
    saved = [r for r in rows if r["file_id"] is None]
    streams = [
        FileStream(started_at=r["created_at"], **r) for r in rows if r["file_id"] is not None
    ]
    return saved, None if STREAMS_UNKNOWN in (table.schema.metadata or {}) else streams


def list_artifacts(
    files_dir: Path,
    *,
    uri: str | None = None,
    session_id: str | None = None,
    run_id: str | None = None,
    limit: int = 50,
    after: CursorKey | None = None,
) -> list[dict[str, Any]]:
    """Return catalog rows newest-first, optionally filtered.

    ``uri`` returns the single matching artifact; ``session_id`` /
    ``run_id`` filter the listing. SQL is built here, inside the files
    store, so callers (HTTP API, MCP tool) never touch the catalog
    table directly. ``after`` gives only the rows after that one in the list: its
    ``created_at`` and uri.
    """
    clauses = _artifact_clauses(uri, session_id, run_id)
    if after is not None:
        clauses.append(older_than("created_at", "uri", after[0], str(after[1])))
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    return query_catalog(
        files_dir,
        f"SELECT * FROM file_catalog {where} "
        f"ORDER BY created_at DESC NULLS LAST, uri DESC LIMIT {int(limit)}",
    )


def count_artifacts(
    files_dir: Path,
    *,
    uri: str | None = None,
    session_id: str | None = None,
    run_id: str | None = None,
) -> int:
    """How many catalog rows match the filters of :func:`list_artifacts`."""
    clauses = _artifact_clauses(uri, session_id, run_id)
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    rows = query_catalog(files_dir, f"SELECT COUNT(*) AS n FROM file_catalog {where}")
    return int(rows[0]["n"]) if rows else 0


def _artifact_clauses(uri: str | None, session_id: str | None, run_id: str | None) -> list[str]:
    clauses = []
    if uri:
        clauses.append(f"uri = '{_sql_str(uri)}'")
    if session_id:
        clauses.append(f"session_id = '{_sql_str(session_id)}'")
    if run_id:
        clauses.append(f"run_id = '{_sql_str(run_id)}'")
    return clauses


def push_artifact(
    files_dir: Path, row: dict[str, Any], place: str, file_id: str | None = None
) -> None:
    """Push one catalog row to the daemon (best-effort, non-fatal).

    Called by ``FileStore.write`` after the blob + sidecar land durably.
    Non-fatal: the sidecar is the durable truth, so a failed push just
    means the artifact isn't in the warm catalog until the next daemon
    restart rescans it. Skips silently when no daemon is running, so
    plain writes never spawn one, and when the daemon lists the files of another
    place than *place*, where this one was written. *file_id* is the stream's, when the
    file was streamed.
    """
    if not is_running(files_dir, place):
        return
    location = acquire(files_dir)
    try:
        client = _get_pooled_client(location)
        tbl = pa.Table.from_pylist([row], schema=CATALOG_ARROW_SCHEMA)
        if file_id:
            tbl = tbl.replace_schema_metadata({"file_id": file_id})
        descriptor = flight.FlightDescriptor.for_command(b"files\0file_catalog")
        writer, reader = client.do_put(descriptor, tbl.schema, options=call_options())
        writer.write_table(tbl)
        # Drain the server ACK(s) before returning: each ACK confirms the daemon
        # committed one batch, so a resolve_uri right after write() is guaranteed
        # to see the row (read-after-write) instead of racing the insert.
        for _ in tbl.to_batches():
            reader.read()
        writer.close()
    except (OSError, RuntimeError, pa.ArrowException) as exc:
        _drop_pooled_client(location)
        warn(f"Files catalog push failed (non-fatal): {exc}", stacklevel=2)
    finally:
        release(files_dir)


def publish_frame(
    files_dir: Path,
    *,
    file_id: str,
    uri: str,
    byte_offset: int,
    length: int,
    payload: bytes | None = None,
) -> None:
    """Publish one ephemeral stream-frame (best-effort).

    Called by a streaming sink after each ``write``. Fans out to live
    subscribers push-style (req 5: no poll). The frame carries the chunk
    ``payload`` so a consumer receives the new bytes directly — never
    range-reading a still-growing object (an object-store backend can't
    serve one). raw/jsonl pass the bytes; format sinks (tdms/h5) pass
    ``None`` and a subscriber rejoins via a library reload at the next
    boundary. NOT persisted — the on-disk artifact is the durable record.
    Skips silently when no daemon runs, so plain streaming never spawns one.
    """
    if not is_running(files_dir):
        return
    location = acquire(files_dir)
    try:
        client = _get_pooled_client(location)
        tbl = pa.Table.from_pylist(
            [
                {
                    "file_id": file_id,
                    "uri": uri,
                    "byte_offset": byte_offset,
                    "length": length,
                    "payload": payload,
                }
            ],
            schema=FRAME_ARROW_SCHEMA,
        )
        descriptor = flight.FlightDescriptor.for_command(f"{FRAMES_DB}\0frames".encode())
        writer, _ = client.do_put(descriptor, tbl.schema, options=call_options())
        writer.write_table(tbl)
        writer.close()
    except (OSError, RuntimeError, pa.ArrowException) as exc:
        _drop_pooled_client(location)
        warn(f"Files frame publish failed (non-fatal): {exc}", stacklevel=2)
    finally:
        release(files_dir)


class _FrameTransport:
    """The files-frame codec + held transport behind a :class:`PushRelay`.

    Coalesces a drained burst of frame dicts into one ``RecordBatch`` and
    ``do_put``s it to the catalog daemon's hook-only frames db on a pooled,
    held client. On error it drops + reacquires the pooled client; the on-disk
    byte stream is the durable record, so a failed push is non-fatal.
    """

    _DESCRIPTOR = flight.FlightDescriptor.for_command(f"{FRAMES_DB}\0frames".encode())

    def __init__(self, location: str) -> None:
        self._location = location
        self._client = _get_pooled_client(location)

    def flush(self, _key: object, rows: list[dict[str, Any]]) -> None:
        try:
            tbl = pa.Table.from_pylist(rows, schema=FRAME_ARROW_SCHEMA)
            writer, _ = self._client.do_put(self._DESCRIPTOR, tbl.schema, options=call_options())
            writer.write_table(tbl)
            writer.close()
        except (OSError, RuntimeError, pa.ArrowException) as exc:
            _drop_pooled_client(self._location)
            self._client = _get_pooled_client(self._location)
            warn(f"Files frame relay do_put failed (non-fatal): {exc}", stacklevel=2)


def open_frame_relay(files_dir: Path) -> PushRelay | None:
    """Start a non-blocking frame relay iff a catalog daemon is already serving.

    Resolved ONCE per stream (not per chunk). Returns ``None`` when no daemon
    runs — the common no-subscriber / benchmark case — so the writer's hot path
    skips all frame work. Never spawns a daemon. The shared :class:`PushRelay`
    owns the queue + drain + drop-oldest overflow; :class:`_FrameTransport`
    supplies the frame codec + held ``do_put``.
    """
    if not is_running(files_dir):
        return None
    transport = _FrameTransport(acquire(files_dir))
    return PushRelay(
        flush=transport.flush,
        max_weight=_FRAME_BATCH_ROWS,
        max_wait=_FRAME_MAX_WAIT_SECONDS,
        queue_max=_FRAME_QUEUE_MAX,
        thread_name="files-frame-relay",
        on_close=lambda: release(files_dir),
    )


def _subscribe_db(
    files_dir: Path,
    db: str,
    callback: Callable[[dict[str, Any]], None],
    *,
    name: str,
) -> Callable[[], None]:
    """Hold a ``__SUBSCRIBE__`` stream on one catalog-daemon db, handing ``callback`` each
    arriving row as a dict. Holds a daemon ref for the subscription's lifetime; the
    returned ``unsub`` closes the stream (a dedicated client, so the held-open ``do_get``
    is interrupted cleanly) and releases it."""
    location = acquire(files_dir)
    client = flight.connect(location)

    def _on_batch(batch: pa.RecordBatch) -> None:
        for i in range(batch.num_rows):
            callback({c: batch.column(c)[i].as_py() for c in batch.schema.names})

    def _close() -> None:
        try:
            client.close()
        except (OSError, RuntimeError, pa.ArrowException):
            pass
        release(files_dir)

    unsub, _thread = subscribe(
        client,
        flight.Ticket(f"{db}\0__SUBSCRIBE__".encode()),
        _on_batch,
        name=name,
        swallow_errors=True,
        on_close=_close,
    )
    return unsub


def subscribe_frames(
    files_dir: Path,
    callback: Callable[[dict[str, Any]], None],
) -> Callable[[], None]:
    """Subscribe to live stream-frame notifications. Returns an unsub callable.

    Spawns a reader thread that calls ``callback`` with each frame dict
    (``file_id``/``uri``/``byte_offset``/``length``/``payload``). Holds a daemon
    ref for the subscription's lifetime; ``unsub`` closes the stream and
    releases it.
    """
    return _subscribe_db(files_dir, FRAMES_DB, callback, name="files-frame-sub")


def subscribe_catalog(
    files_dir: Path,
    callback: Callable[[dict[str, Any]], None],
) -> Callable[[], None]:
    """Subscribe to newly committed catalog rows (one per ``FileStore.write`` and per
    streaming-sink close). Returns an unsub callable.

    The row dict has the catalog columns (``uri``, ``session_id``, ``run_id``, ``name``,
    ``mime``, ``size_bytes``, ``created_at``, ...). Live = from-now: rows committed before
    the subscription attached are not replayed (the catalog table and the sidecars are the
    durable record). Holds a daemon ref for the subscription's lifetime, so
    :func:`push_artifact` — which skips when no daemon runs — reaches it.
    """
    return _subscribe_db(files_dir, "files", callback, name="files-catalog-sub")
