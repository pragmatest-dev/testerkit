"""Files catalog daemon — warm DuckDB index over FileStore sidecars.

Spawned by ``FilesCatalogManager.acquire()`` as a detached process.
Owns a DuckDB catalog brought up to date from the sidecars on start, served
over Arrow Flight (SQL ``do_get`` for resolve/list; ``do_put`` of
``files\\0file_catalog`` rows for live upserts from ``FileStore.write``).
Blobs + sidecars are the durable truth; the catalog is a derived cache.

Usage (internal — not called directly)::

    python -m testerkit.data.files._catalog_daemon <files_dir>
"""

from __future__ import annotations

import functools
import logging
import sys
import threading
import time
from pathlib import Path

import pyarrow as pa

from testerkit.data import _index_epoch
from testerkit.data._daemon_lifecycle import _installed_version
from testerkit.data._duckdb_flight_server import (
    shutdown_flight_server_in_daemon,
    start_flight_server_in_daemon,
)
from testerkit.data.event_store import EventStore
from testerkit.data.files._backend import BlobBackend, files_place
from testerkit.data.files.catalog import (
    CATALOG_ARROW_SCHEMA,
    FRAME_ARROW_SCHEMA,
    FRAMES_DB,
    LISTING_DB,
    _open_index,
    index_fingerprint,
    listing_table,
    scan_sidecars,
    upsert_rows,
)
from testerkit.data.files.catalog_manager import FilesCatalogManager
from testerkit.data.files.models import ListingQuery
from testerkit.data.index_wait import (
    INDEX_STATUS_ACTION,
    SCREEN,
    IndexBuild,
    build_until_done,
    using,
)

logger = logging.getLogger(__name__)

_PLACE_POLL_SECONDS = 5.0


def _is_there(backend: BlobBackend) -> bool:
    try:
        return backend.root_exists()
    except OSError:  # a server that cannot be reached: asked again
        return False


def daemon_run(files_dir: Path) -> None:
    """Entry point for the catalog daemon process. Blocks until idle timeout."""
    mgr = FilesCatalogManager(files_dir)

    # Persistent, content-addressed catalog (``_index.<fp>.duckdb`` — see
    # "Derived-index versioning" in catalog.py, #53/#64): survives a restart
    # and is brought current by an incremental sidecar scan, vs. the old
    # in-memory rebuild-from-every-sidecar. Blobs + sidecars stay the durable
    # truth. A schema/read-path change forks a NEW fingerprinted file instead
    # of mutating this one in place; scan_sidecars below repopulates it from
    # the sidecars.
    fingerprint = index_fingerprint(files_dir)
    index_path = files_dir / _index_epoch.index_file_name(fingerprint)
    conn, _ = _open_index(index_path)
    _index_epoch.stamp_epochs_ledger(files_dir, fingerprint, _installed_version())
    # Not built until the scan of this start has ended: files written while no service ran are
    # only known then.
    build = IndexBuild()
    write_lock = threading.Lock()
    uri_by_file_id: dict[str, str] = {}  # streams whose writer said where they write

    def _catalog_put_hook(table: pa.Table) -> pa.Table:
        # Live ``FileStore.write`` do_put: upsert by uri so a re-pushed
        # (or rescanned) uri refreshes rather than conflicting with the PK.
        # The committed rows are returned so the server fans them out to
        # ``files`` subscribers (``subscribe_catalog``).
        # A stream's close names its file_id, so its open row can be matched to this row.
        # Held in memory only.
        if file_id := (table.schema.metadata or {}).get(b"file_id"):
            uri_by_file_id[file_id.decode()] = table.column("uri")[0].as_py()
        upsert_rows(conn, table)
        return table.replace_schema_metadata(None)

    events_lock = threading.Lock()
    event_stores: list[EventStore] = []  # the one this service reads with, once opened

    def _stream_events(
        query: ListingQuery, mapped: list[str]
    ) -> tuple[list[dict], set[str]] | None:
        """The stream events asked for and which of the ``mapped`` file_ids have ended, or
        ``None`` when that cannot be known now. Never starts the events service and never
        waits for its index."""
        try:
            with events_lock:
                if not event_stores:
                    event_stores.append(EventStore(_data_dir=files_dir.parent, _start_daemon=False))
            with using(SCREEN):
                if not event_stores[0].index_built():
                    return None
                events = event_stores[0]._file_stream_events(
                    session_id=query.session_id, run_id=query.run_id
                )
                return events, event_stores[0]._ended_file_ids(mapped)
        except Exception as exc:  # noqa: BLE001 - the saved files are listed without them
            logger.debug("Files being written are not known now: %s", exc)
            return None

    def _listing_hook(payload: str) -> pa.Table:
        query = ListingQuery.model_validate_json(payload)
        with write_lock:
            mapped = list(uri_by_file_id)
        read = _stream_events(query, mapped)
        events, ended = read if read is not None else (None, set())
        with write_lock:
            listing = listing_table(conn.cursor(), query, events, uri_by_file_id)
            # A stream with a ``file.ended`` carries its address itself. Without one the
            # address is kept, also past the session's end: a writer killed right after
            # saving its file leaves no other record of which file that was.
            for file_id in ended:
                uri_by_file_id.pop(file_id, None)
        return listing

    def _register_frames(server: object) -> None:
        # Ephemeral stream-frame fan-out: a hook-only db that publishes each
        # do_put frame to live subscribers without persisting it (the durable
        # record stays the on-disk artifact; the EventStore stays
        # lifecycle-only). Registered via ``extra_setup`` so it is live BEFORE
        # the daemon accepts connections — otherwise a client that streams the
        # instant the daemon is ready races the registration and its frame
        # do_put hits an "Unknown database".
        server.register_put_hook(FRAMES_DB, lambda table: table)  # type: ignore[attr-defined]
        server.register_query_hook(LISTING_DB, _listing_hook)  # type: ignore[attr-defined]
        server.register_subscribe_schema(FRAMES_DB, FRAME_ARROW_SCHEMA)  # type: ignore[attr-defined]
        # Committed catalog rows fan out the same way (lossy, from-now): a live
        # consumer learns of each new file without polling the catalog.
        server.register_subscribe_schema("files", CATALOG_ARROW_SCHEMA)  # type: ignore[attr-defined]
        server.register_action(INDEX_STATUS_ACTION, build.action)  # type: ignore[attr-defined]

    server, port_file, _ = start_flight_server_in_daemon(
        mgr=mgr,
        daemon_dir=files_dir,
        db_name="files",
        conn=conn,
        put_hook=_catalog_put_hook,
        port_file_name="_files_catalog_flight_port",
        thread_name="files-catalog-flight",
        extra_setup=_register_frames,
        lock=write_lock,
    )

    # Scanned once the service answers, so that a large folder is waited for and not timed out.
    scan = functools.partial(scan_sidecars, conn.cursor(), files_dir, build=build, lock=write_lock)

    def _scan_and_wait_for_the_place() -> None:
        build_until_done(scan, build, "files")
        # A configured backend with no folder yet, or with a share not mounted yet: search
        # it once it is there.
        backend = BlobBackend.from_uri(files_place(files_dir))
        if files_place(files_dir) == files_dir.resolve().as_uri() or backend.root_exists():
            return
        while not _is_there(backend):
            time.sleep(_PLACE_POLL_SECONDS)
        build_until_done(scan, build, "files")

    threading.Thread(
        target=_scan_and_wait_for_the_place,
        daemon=True,
        name="files-catalog-scan",
    ).start()

    mgr.monitor_refs()

    shutdown_flight_server_in_daemon(server, port_file, conn)
    mgr.cleanup_state_files()


if __name__ == "__main__":
    daemon_run(Path(sys.argv[1]))
