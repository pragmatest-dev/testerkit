"""Files catalog — warm DuckDB index over FileStore sidecar metadata.

The catalog daemon owns this index so the UI / API / materializer query
it instead of walking the date-partitioned tree per call (req 2). It is
a derived cache: the on-disk blobs and their ``.meta.json`` sidecars are
the durable truth, so the catalog is built in-memory and rebuilt by
scanning sidecars on every daemon start, then kept warm by a do_put from
``FileStore.write`` after each artifact lands durably.

Mirrors the channels Opt-1 model (daemon indexes producer files; live
writes push; restart rebuilds from disk). Per the plan, the low-level
``FileStore`` walk stays as a fallback until Phase E removes it.
"""

from __future__ import annotations

import hashlib
import json
import logging
from contextlib import AbstractContextManager, nullcontext
from datetime import datetime
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa

from testerkit.data import _index_epoch
from testerkit.data._catalog_keys import CONTENT_FOLDER, FILE_URI_SCHEME
from testerkit.data._daemon_lifecycle import _installed_version
from testerkit.data._json_numbers import spell_floats
from testerkit.data._sql_helpers import sql_escape
from testerkit.data.files._backend import (
    SIDECAR_SUFFIX,
    BlobBackend,
    StoredFile,
    files_place,
    open_files_place,
    place_id,
)
from testerkit.data.files.models import FileArtifactMetadata, ListingQuery
from testerkit.data.index_wait import IndexBuild
from testerkit.data.schema_dispatch import (
    _ADAPTERS,
    SchemaVersionRefused,
    dispatch,
    report_schema_refusal,
)
from testerkit.data.schema_versions import (
    CURRENT_SCHEMA_VERSION,
    KNOWN_SCHEMA_VERSIONS,
    SchemaStore,
)

logger = logging.getLogger(__name__)

_SCAN_BATCH = 500

CATALOG_DDL = """
CREATE TABLE IF NOT EXISTS file_catalog (
    uri VARCHAR PRIMARY KEY,
    session_id VARCHAR,
    run_id VARCHAR,
    name VARCHAR,
    path VARCHAR,
    mime VARCHAR,
    extension VARCHAR,
    size_bytes BIGINT,
    instrument_role VARCHAR,
    instrument_resource_name VARCHAR,
    created_at TIMESTAMPTZ,
    attributes VARCHAR
)
"""

# ``uri`` is the natural key (``file://{date}/{session}/{name}`` is 1:1 with a
# blob), so the catalog is its own ingest ledger: the startup scan skips
# any sidecar whose uri is already present (incremental — no rebuild from
# every sidecar), and the live ``do_put`` from ``FileStore.write`` upserts.
# A file rewritten under the same uri refreshes its row instead of
# duplicating it (the old plain INSERT double-counted).
_CATALOG_COLUMNS = (
    "uri",
    "session_id",
    "run_id",
    "name",
    "path",
    "mime",
    "extension",
    "size_bytes",
    "instrument_role",
    "instrument_resource_name",
    "created_at",
    "attributes",
)
# Column-explicit (not ``SELECT *``) so a catalog upgraded via ALTER (which
# appends run_id at the end) still aligns with the source table by name.
_INSERT_COLS = ", ".join(_CATALOG_COLUMNS)
_UPSERT_SQL = (
    f"INSERT INTO file_catalog ({_INSERT_COLS}) SELECT {_INSERT_COLS} FROM {{src}} "
    "ON CONFLICT (uri) DO UPDATE SET "
    + ", ".join(f"{c}=excluded.{c}" for c in _CATALOG_COLUMNS if c != "uri")
)

CATALOG_ARROW_SCHEMA = pa.schema(
    [
        ("uri", pa.utf8()),
        ("session_id", pa.utf8()),
        ("run_id", pa.utf8()),
        ("name", pa.utf8()),
        ("path", pa.utf8()),
        ("mime", pa.utf8()),
        ("extension", pa.utf8()),
        ("size_bytes", pa.int64()),
        ("instrument_role", pa.utf8()),
        ("instrument_resource_name", pa.utf8()),
        ("created_at", pa.timestamp("us", tz="UTC")),
        ("attributes", pa.utf8()),
    ]
)


# Ephemeral live-stream frames. NOT a durable event (the committed design
# keeps file events lifecycle-only — FileStarted / FileEnded — to
# avoid flooding the EventStore at kHz/30 fps rates). Frames ride a
# fan-out-only Flight db so live consumers get the new bytes push-style, no
# poll. The frame carries the chunk PAYLOAD (like channels push the sample
# value) so a live consumer never has to read a still-growing object — which
# an object-store backend cannot serve anyway. ``payload`` is nullable:
# raw/jsonl fill it; format sinks (tdms/h5) leave it null and a subscriber
# rejoins via a library reload at the next boundary (byte-drop can't decode
# mid-container). ``byte_offset``/``length`` stay for ordering + at-rest seek.
FRAMES_DB = "file_frames"

FRAME_ARROW_SCHEMA = pa.schema(
    [
        ("file_id", pa.utf8()),
        ("uri", pa.utf8()),
        ("byte_offset", pa.int64()),
        ("length", pa.int64()),
        ("payload", pa.binary()),
    ]
)


# The listing a client reads: catalog rows, and rows for the streams of ``files.stream``
# (those have a ``file_id``).
LISTING_DB = "file_listing"

LISTING_ARROW_SCHEMA = pa.schema(
    [*CATALOG_ARROW_SCHEMA, ("file_id", pa.utf8()), ("format", pa.utf8()), ("state", pa.utf8())]
)
# Set in the schema metadata of a listing whose streams are not known, as opposed to none.
STREAMS_UNKNOWN = b"streams_unknown"


def listing_table(
    conn: duckdb.DuckDBPyConnection,
    query: ListingQuery,
    events: list[dict[str, Any]] | None,
    uri_by_file_id: dict[str, str],
) -> pa.Table:
    """The newest ``query.limit`` saved files and the streams, read at one moment.

    ``events`` are the ``file.started`` / ``file.ended`` events asked for. A stream is
    matched to its saved file by address (``file.ended``, or before that what the writer
    told this service), never by name or time. Without a session or run only the streams
    that are open or were not closed are given; with one, the done streams are too.
    ``events`` of ``None`` says that the streams are not known.
    """
    rows: list[dict[str, Any]] = []
    if query.limit:
        clauses = [
            f"{column} = '{sql_escape(value)}'"
            for column, value in (("session_id", query.session_id), ("run_id", query.run_id))
            if value
        ]
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        newest = conn.execute(
            f"SELECT * FROM file_catalog {where} ORDER BY created_at DESC LIMIT ?", [query.limit]
        )
        columns = [column[0] for column in newest.description or []]
        rows = [dict(zip(columns, row, strict=True)) for row in newest.fetchall()]

    unknown = events is None
    events = events or []
    ended = {e["file_id"]: e for e in events if e["event_type"] == "file.ended"}
    started = [e for e in events if e["event_type"] == "file.started"]
    uris = {
        e["file_id"]: ended.get(e["file_id"], {}).get("uri") or uri_by_file_id.get(e["file_id"])
        for e in started
    }
    saved = _saved_sizes(conn, [uri for uri in uris.values() if uri])

    scoped = bool(query.session_id or query.run_id)
    for event in started:
        file_id = event["file_id"]
        uri = uris[file_id]
        end = ended.get(file_id)
        # A row stops being open here, once its file is in the catalog or it was closed.
        # One case shows both for up to about a second: the service starts (or restarts)
        # between a stream's close and its ``file.ended`` reaching the events service, so
        # it knows no address for the stream. It heals when ``file.ended`` arrives.
        if end is not None or uri in saved:
            state = "done"
            size = saved[uri] if uri in saved else (end or {}).get("size_bytes")
        else:
            state = "not closed" if event["session_ended"] else "open"
            uri, size = None, None
        if state == "done" and not scoped:
            continue
        rows.append(
            {
                "uri": uri,
                "session_id": event["session_id"],
                "run_id": event.get("run_id"),
                "name": event.get("name") or "",
                "size_bytes": size,
                "created_at": datetime.fromisoformat(event["occurred_at"]),
                "file_id": file_id,
                "format": event.get("format") or "",
                "state": state,
            }
        )
    table = pa.Table.from_pylist(rows, schema=LISTING_ARROW_SCHEMA)
    return table.replace_schema_metadata({STREAMS_UNKNOWN: b"1"}) if unknown else table


def _saved_sizes(
    conn: duckdb.DuckDBPyConnection, uris: list[str], chunk: int = 200
) -> dict[str, int | None]:
    """The size of each of ``uris`` that is in the catalog."""
    found: dict[str, int | None] = {}
    for i in range(0, len(uris), chunk):
        part = uris[i : i + chunk]
        marks = ",".join("?" * len(part))
        found.update(
            conn.execute(
                f"SELECT uri, size_bytes FROM file_catalog WHERE uri IN ({marks})", part
            ).fetchall()
        )
    return found


def ensure_schema(conn: duckdb.DuckDBPyConnection) -> None:
    """Idempotently align the on-disk catalog schema (additive open)."""
    conn.execute(CATALOG_DDL)
    # Additive upgrade for catalogs created before run_id existed.
    conn.execute("ALTER TABLE file_catalog ADD COLUMN IF NOT EXISTS run_id VARCHAR")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_file_catalog_created ON file_catalog(created_at)")


# ── Derived-index versioning (#53/#64 — parity with runs/events/channels) ──
#
# See docs/_internal/explorations/derived-index-versioning.md §3/§6. The
# files catalog is content-addressed by FILENAME the same way runs/events/
# channels already are: ``fp`` is a single fingerprint = sha256(the on-disk
# ``file_catalog`` DDL + the registered FILES adapter-registry keys + the
# FILES schema whitelist). The daemon opens ONLY the file named after its
# own fingerprint; every other ``_index.*.duckdb`` in the files dir is left
# untouched. The in-file ``_index_meta`` (stamped by :func:`_stamp_index_meta`)
# is provenance + a build-complete marker, not a shape gate.


def _shape_ddl_prefixes() -> tuple[str, ...]:
    return ("CREATE TABLE", "ALTER TABLE", "CREATE INDEX")


def _projection_fingerprint() -> str:
    """Deterministic content-address of the files catalog's full read-path.

    Single-sourced from the same statements :func:`ensure_schema` runs — a
    recording proxy captures every ``execute()`` SQL as that function builds
    the schema on a throwaway ``:memory:`` DB, so the DDL half of the hash
    cannot drift from the real schema. Only shape-defining DDL (table / alter
    / index) is hashed, whitespace-normalized so indentation is irrelevant.

    Widened (mirroring runs/events/channels, #53 P1) beyond DDL to fold in
    the registered ``SchemaStore.FILES`` adapter-registry keys and schema
    whitelist (both sorted, so the hash is order-independent) — this forks
    the fingerprint on any read-semantics change, not just a DDL edit.
    """
    recorded: list[str] = []

    class _Recorder:
        def __init__(self, real: duckdb.DuckDBPyConnection) -> None:
            self._real = real

        def execute(self, sql: str, *args: Any, **kwargs: Any) -> Any:
            recorded.append(sql)
            return self._real.execute(sql, *args, **kwargs)

        def __getattr__(self, name: str) -> Any:
            return getattr(self._real, name)

    scratch = duckdb.connect(":memory:")
    try:
        ensure_schema(_Recorder(scratch))  # type: ignore[arg-type]
    finally:
        scratch.close()

    prefixes = _shape_ddl_prefixes()
    ddl = [norm for sql in recorded if (norm := " ".join(sql.split())).upper().startswith(prefixes)]
    adapter_keys = sorted(_ADAPTERS[SchemaStore.FILES])
    whitelist = sorted(KNOWN_SCHEMA_VERSIONS[SchemaStore.FILES])
    payload = "\n".join(
        ["--ddl--", *ddl, "--adapters--", *adapter_keys, "--whitelist--", *whitelist]
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def _current_provenance() -> tuple[str, str, str]:
    """The ``(testerkit_version, schema_version, projection_fingerprint)`` a
    fresh build of this code would stamp."""
    return (
        _installed_version(),
        CURRENT_SCHEMA_VERSION[SchemaStore.FILES],
        _projection_fingerprint(),
    )


def _stamp_index_meta(conn: duckdb.DuckDBPyConnection) -> None:
    """Write this build's provenance into ``_index_meta`` and mark it complete.

    Thin files-specific wrapper (#64) around the store-agnostic
    :func:`testerkit.data._index_epoch.stamp_index_meta` — supplies this
    store's own ``(testerkit_version, schema_version, fingerprint)`` triple
    via :func:`_current_provenance`.
    """
    testerkit_version, schema_version, fingerprint = _current_provenance()
    _index_epoch.stamp_index_meta(
        conn,
        testerkit_version=testerkit_version,
        schema_version=schema_version,
        fingerprint=fingerprint,
    )


def _open_index(index_path: Path) -> tuple[duckdb.DuckDBPyConnection, bool]:
    """Open the content-addressed derived catalog at *index_path* (named
    ``_index.<fp>.duckdb`` by the caller, see :func:`_index_epoch.index_file_name`)
    and ensure its schema is current.

    Thin files-specific wrapper (#64) around the store-agnostic
    :func:`testerkit.data._index_epoch.open_index`, injecting this catalog's
    own :func:`ensure_schema`, :func:`_stamp_index_meta`, and the shared
    :func:`_index_epoch.index_file_is_the_cause`. See the shared function's
    docstring for the full two-path self-heal rationale (unreadable file vs.
    build-incomplete).
    """
    return _index_epoch.open_index(
        index_path,
        ensure_schema=ensure_schema,
        stamp_meta=_stamp_index_meta,
        index_file_is_the_cause=_index_epoch.index_file_is_the_cause,
        names_full_paths=False,  # the rows hold keys below the files folder
    )


def upsert_rows(conn: duckdb.DuckDBPyConnection, table: pa.Table) -> None:
    """Upsert catalog rows by ``uri`` (idempotent for scan + live do_put)."""
    if table.num_rows == 0:
        return
    conn.register("_upsert", table)
    conn.execute(_UPSERT_SQL.format(src="_upsert"))
    conn.unregister("_upsert")


def catalog_row(
    *,
    uri: str,
    session_id: str | None,
    name: str,
    key: str,
    meta: FileArtifactMetadata,
    created_at: datetime,
) -> dict[str, Any]:
    """Build one catalog row from sidecar metadata + backend key.

    ``key`` is the backend-relative physical locator
    (``{date}/{session_id}/{filename}``) — NOT an absolute path — so the
    catalog stays backend-agnostic and a resolve hands back a key the
    blob backend (local or remote) can read.
    """
    return {
        "uri": uri,
        "session_id": session_id,
        "run_id": meta.run_id,
        "name": name,
        "path": key,
        "mime": meta.mime,
        "extension": meta.extension,
        "size_bytes": meta.size_bytes,
        "instrument_role": meta.instrument_role,
        "instrument_resource_name": meta.instrument_resource_name,
        "created_at": created_at,
        "attributes": json.dumps(spell_floats(meta.attributes)),
    }


def index_fingerprint(files_dir: Path) -> str:
    """The fingerprint that names the catalog file of *files_dir*: a catalog lists the files
    of one place, so a configured files backend has a catalog of its own."""
    place = files_place(files_dir)
    if place == files_dir.resolve().as_uri():
        return _projection_fingerprint()
    return hashlib.sha256(f"{_projection_fingerprint()}\n{place_id(place)}".encode()).hexdigest()


def _known_uris(conn: duckdb.DuckDBPyConnection, uris: list[str], chunk: int = 200) -> set[str]:
    """The ``uris`` already cataloged — a primary-key probe per uri, never the whole table."""
    found: set[str] = set()
    for i in range(0, len(uris), chunk):
        part = uris[i : i + chunk]
        marks = ",".join("?" * len(part))
        rows = conn.execute(f"SELECT uri FROM file_catalog WHERE uri IN ({marks})", part).fetchall()
        found.update(str(r[0]) for r in rows)
    return found


def scan_sidecars(
    conn: duckdb.DuckDBPyConnection,
    files_dir: Path,
    *,
    build: IndexBuild | None = None,
    lock: AbstractContextManager[Any] | None = None,
) -> int:
    """Fold stored files not yet cataloged into the (persistent) catalog.

    The files are searched where this data folder keeps them (see :func:`files_place`),
    laid out ``{date}/{session_id}/{filename}`` with a ``{filename}.meta.json`` sidecar
    alongside. **Incremental**: a file whose uri is already in the catalog is skipped, and
    only the date folders from the scan watermark (one day back) forward are read — every
    folder once for a fresh/rebuilt catalog. A file dropped into an older folder is picked
    up only by the explicit rebuild. Read in batches, so that ``build`` counts them; ``lock``
    is held while ``conn`` is used. Returns the count of newly-ingested rows.
    """
    lock = lock or nullcontext()
    build = build or IndexBuild(built=True)  # nobody waits for this scan
    with lock:
        watermark = _index_epoch.get_scan_watermark(conn)
    # A watermark says that files were found here before.
    backend, _missing = open_files_place(files_dir, found_before=watermark is not None)
    dates = (
        backend.all_dates()
        if watermark is None
        else backend.existing_dates(_index_epoch.recent_dates(watermark))
    )
    # The content folder is no date folder and a file in it keeps its age: read on every scan.
    folders = [*dates, CONTENT_FOLDER]
    stored = [f for folder in folders for f in build.finding(backend.stored_files(folder))]
    build.listed(total=len(stored))
    added = 0
    for start in range(0, len(stored), _SCAN_BATCH):
        batch = stored[start : start + _SCAN_BATCH]
        with lock:
            known = _known_uris(conn, [f"{FILE_URI_SCHEME}{f.key}" for f in batch])
        rows = _sidecar_rows(backend, list(build.looking(batch)), known)
        with lock:
            added += _add_rows(conn, rows)
        build.advance(len(batch))
    if dates:  # nothing found says nothing: an empty mount point looks like that
        with lock:
            _index_epoch.bump_after_scan(conn, [files_dir / day for day in dates])
    build.done()
    return added


def _add_rows(conn: duckdb.DuckDBPyConnection, rows: list[dict[str, Any]]) -> int:
    """Catalog *rows*, one by one when together they are refused, so that only the bad one is
    left out."""
    if not rows:
        return 0
    try:
        upsert_rows(conn, pa.Table.from_pylist(rows, schema=CATALOG_ARROW_SCHEMA))
        return len(rows)
    except _index_epoch.NOT_THE_FILE:
        raise  # the disk or the catalog, not a file: the scan is tried again
    except Exception as exc:  # noqa: BLE001
        if len(rows) == 1:
            logger.warning("File left out of the catalog, %s: %s", rows[0]["uri"], exc)
            return 0
    return sum(_add_rows(conn, [row]) for row in rows)


def _sidecar_rows(
    backend: BlobBackend, stored: list[StoredFile], known: set[str]
) -> list[dict[str, Any]]:
    """The catalog rows of the *stored* files whose uri is not *known*."""
    rows: list[dict[str, Any]] = []
    for file in stored:
        # URI carries the full backend key incl. date ({date}/{session_id}/{name}),
        # matching FileStore.write so _resolve_key strips the right key on rescan.
        uri = f"{FILE_URI_SCHEME}{file.key}"
        if uri in known:
            continue
        session_id, name = file.session_id, file.name
        sidecar = f"{backend.root}/{file.key}{SIDECAR_SUFFIX}"
        try:
            # Read the raw dict first so an ABSENT ``schema_version`` is
            # detectable — the Pydantic default would otherwise mask a pre-1.0
            # sidecar (no key) as the current version. Dispatch, then validate.
            data = backend.read_bytes(f"{file.key}{SIDECAR_SUFFIX}")
            if data is None:
                raise OSError("cannot be read")
            raw = json.loads(data)
            adapter = dispatch(SchemaStore.FILES, raw.get("schema_version"))
            meta = adapter(FileArtifactMetadata.model_validate(raw))
        except SchemaVersionRefused as exc:
            # Surface it (permanent → warn-once; deferrable → debug), then skip
            # WITHOUT cataloging so a deferrable (newer) sidecar is re-read next
            # scan and a newer daemon ingests it (#43). Presence-only catalog →
            # an absent/pre-1.0 sidecar is re-read too; the warning is deduped.
            report_schema_refusal(exc, sidecar)
            continue
        except Exception as exc:  # noqa: BLE001 - one bad sidecar must not stop the scan
            logger.warning("File left out of the catalog, its sidecar %s: %s", sidecar, exc)
            continue
        rows.append(
            catalog_row(
                uri=uri,
                session_id=session_id,
                name=name,
                key=file.key,
                meta=meta,
                created_at=file.modified_at,
            )
        )
    return rows
