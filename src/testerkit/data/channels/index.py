"""Session-less channel index — the warm DuckDB reader behind ChannelStore.

A channel producer *stamps* its ``session_id`` onto every sample it writes; this
index *reads* session_ids off the rows and has none of its own. It is the
cross-session corpus: a persistent, content-addressed derived cache
(``_index.<fp>.duckdb`` in the channels dir, see "Derived-index versioning"
below) over the producer IPC segments, plus an ephemeral ``:memory:`` overlay
for live ``do_put`` rows. Producer IPC files remain the durable truth; the
index survives a daemon restart and is brought current by an incremental
ledger-gated scan.

``ChannelStore`` composes one of these when indexing is enabled — on the daemon
(it ingests + serves at-rest query) and in warm-index tests (a writer that also
indexes its own writes). The index never knows which session is "active": every
read filters by a ``session_id`` query parameter, never an instance field.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.compute as pc

from testerkit.config_errors import warn
from testerkit.data import _index_epoch
from testerkit.data._append_file import (
    PROCESS_KEY,
    append_finished,
    has_later_file,
    header_says_may_be_written,
    read_append,
    read_to_its_end,
)
from testerkit.data._catalog_keys import (
    CHANNEL_SAMPLE_KEY,
    SAMPLE_WIRING_COL,
    SAMPLE_WRITER_COL,
)
from testerkit.data._daemon_lifecycle import _installed_version
from testerkit.data.channels.models import (
    OWN_COLUMNS,
    SEGMENT_STEM_RE,
    WRITER_KEY_METADATA,
    ChannelDescriptor,
    ChannelKind,
    ChannelSample,
    StreamKey,
    WiringFilter,
    _int_to_float,
    channel_kind,
    encode_value,
    is_record_segment,
    is_struct_segment,
    parse_channel_kind,
    struct_rows,
    wiring_tag,
)
from testerkit.data.channels.window import decode_value_column, dedup_on_sample_offset, m4_table
from testerkit.data.index_wait import IndexBuild

# Importing it also registers the reading of 0.7 segments.
from testerkit.data.old_names import record_columns
from testerkit.data.schema_dispatch import (
    _ADAPTERS,
    SchemaVersionRefused,
    dispatch,
    report_schema_refusal,
    stamp_from_arrow_metadata,
)
from testerkit.data.schema_versions import (
    CURRENT_SCHEMA_VERSION,
    KNOWN_SCHEMA_VERSIONS,
    SchemaStore,
)

_logger = logging.getLogger(__name__)


def _named(unreadable: dict[Path, str]) -> str:
    return ", ".join(f"{path} ({why})" for path, why in unreadable.items())


def _is_the_files(exc: Exception) -> bool:
    """Whether *exc*, raised while a segment already read is converted or written, is about
    its content, which leaves that segment out. A database, disk or memory error is not: it
    ends the scan, which is then run again."""
    if isinstance(exc, duckdb.Error):
        return isinstance(exc, duckdb.DataError)  # a value the index cannot convert
    return not isinstance(exc, (OSError, MemoryError))


# A catch-up's group of segments is also cut before the rows it holds pass this many bytes,
# which bounds its memory. It is what one full segment of 10,000-point waveforms holds at the
# default writer_flush_threshold of 100 samples (measured: 20 MB), so a group of large
# segments holds about what ingest one file at a time did. Bytes, not rows: a sample is from
# a few bytes to megabytes.
_GROUP_BYTES = 20_000_000


@dataclass(frozen=True)
class _Segment:
    """What one read of a file found, converted, waiting to be written."""

    path: Path
    desc: ChannelDescriptor | None
    newest: datetime | None  # its latest received_at
    rows: pa.Table
    start: int  # the byte position read from; 0 is the start of the file
    end: int  # where the next read starts
    finished: bool  # the file will not grow
    more: bool  # the file holds batches past ``end`` that were left for the next read


def _to_utc(dt: datetime | None) -> datetime | None:
    """Coerce a datetime to UTC (or pass through ``None``).

    Naive datetimes are interpreted as already UTC; aware datetimes
    are converted via ``astimezone(UTC)``.
    """
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


# `m4_table` / `decode_value_column` live in `testerkit.data.channels.window`
# (single-sourced with the cloud serving tier).


# ── Derived-index versioning (#53/#64 — parity with runs/events) ────────
#
# See docs/_internal/explorations/derived-index-versioning.md §3/§6. The
# channels index is content-addressed by FILENAME the same way runs/events
# already are: ``fp`` is a single fingerprint = sha256(the on-disk
# ``channel_index``/``channel_registry``/``_ingested`` DDL + the registered
# CHANNELS adapter-registry keys + the CHANNELS schema whitelist). A store
# opens ONLY the file named after its own fingerprint; every other
# ``_index.*.duckdb`` in the channels dir is left untouched. The in-file
# ``_index_meta`` (stamped by :func:`_stamp_index_meta`) is provenance + a
# build-complete marker, not a shape gate.


def _shape_ddl_prefixes() -> tuple[str, ...]:
    return ("CREATE TABLE", "ALTER TABLE", "CREATE INDEX")


def _replaces(desc: ChannelDescriptor, served: ChannelDescriptor | None) -> bool:
    """Whether *desc* is newer than *served*, or the same session's after its integers
    became floats."""
    return (
        served is None
        or desc.first_seen_at > served.first_seen_at
        or (
            desc.session_id == served.session_id
            and _int_to_float(served.value_type, desc.value_type)
        )
    )


def _projection_fingerprint() -> str:
    """Deterministic content-address of the channel index's full read-path.

    Single-sourced from the same statements :meth:`ChannelIndex._ensure_schema`
    runs — a recording proxy captures every ``execute()`` SQL as that method
    builds the schema on a throwaway ``:memory:`` DB, so the DDL half of the
    hash cannot drift from the real schema. Only shape-defining DDL (table /
    alter / index) is hashed, whitespace-normalized so indentation is
    irrelevant.

    Widened (mirroring runs/events, #53 P1) beyond DDL to fold in the
    registered ``SchemaStore.CHANNELS`` adapter-registry keys and schema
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
        ChannelIndex._ensure_schema(_Recorder(scratch))  # type: ignore[arg-type]
    finally:
        scratch.close()

    prefixes = _shape_ddl_prefixes()
    ddl = [norm for sql in recorded if (norm := " ".join(sql.split())).upper().startswith(prefixes)]
    adapter_keys = sorted(_ADAPTERS[SchemaStore.CHANNELS])
    whitelist = sorted(KNOWN_SCHEMA_VERSIONS[SchemaStore.CHANNELS])
    # How the ``value`` column is encoded: rows written another way must not be reused.
    encoding = ["--value-encoding--", encode_value("")]
    payload = "\n".join(
        ["--ddl--", *ddl, "--adapters--", *adapter_keys, "--whitelist--", *whitelist, *encoding]
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def _current_provenance() -> tuple[str, str, str]:
    """The ``(testerkit_version, schema_version, projection_fingerprint)`` a
    fresh build of this code would stamp."""
    return (
        _installed_version(),
        CURRENT_SCHEMA_VERSION[SchemaStore.CHANNELS],
        _projection_fingerprint(),
    )


def _stamp_index_meta(conn: duckdb.DuckDBPyConnection) -> None:
    """Write this build's provenance into ``_index_meta`` and mark it complete.

    Thin channels-specific wrapper (#64) around the store-agnostic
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


class ChannelIndex:
    """Warm DuckDB index over closed channel segments + a live overlay.

    Session-less: reads session_ids off the data rows and filters by a query
    parameter. Owns the index connection, the incremental scan ledger, the
    per-(channel, session) registry, and the live-row pending buffer.
    """

    _INDEX_ARROW_SCHEMA = pa.schema(
        [
            ("channel_id", pa.utf8()),
            ("session_id", pa.utf8()),
            ("received_at", pa.timestamp("us", tz="UTC")),
            ("sampled_at", pa.timestamp("us", tz="UTC")),
            ("driver_method", pa.utf8()),
            ("sample_interval_seconds", pa.float64()),
            ("value", pa.utf8()),
            ("sample_offset", pa.int64()),
            # The sample's stream tag (``""`` = unwired) — internal to the derived
            # cache, never returned by ``query``.
            ("wiring", pa.utf8()),
            # The id of the writer that produced the sample (``""`` = TesterKit 0.7).
            ("writer_key", pa.utf8()),
        ]
    )

    # Single source of truth for the on-disk ``channel_index`` DDL and its
    # ALTER-based reconciliation in ``_ensure_schema`` — same names/order as
    # ``_INDEX_ARROW_SCHEMA`` above, paired with their DuckDB SQL types.
    _CHANNEL_INDEX_COLUMNS: tuple[tuple[str, str], ...] = (
        ("channel_id", "VARCHAR"),
        ("session_id", "VARCHAR"),
        ("received_at", "TIMESTAMPTZ"),
        ("sampled_at", "TIMESTAMPTZ"),
        ("driver_method", "VARCHAR"),
        ("sample_interval_seconds", "DOUBLE"),
        ("value", "VARCHAR"),
        ("sample_offset", "BIGINT"),
        ("wiring", "VARCHAR"),
        ("writer_key", "VARCHAR"),
    )
    # Comma-joined column names, in schema order — used to make every
    # channel_index / live.channel_live insert column-explicit (never
    # ``SELECT *``) so a table carrying an orphaned column from an older
    # on-disk schema still aligns by name instead of raising
    # ``duckdb.BinderException`` on a positional column-count mismatch.
    _INDEX_COLUMN_NAMES = ", ".join(name for name, _ in _CHANNEL_INDEX_COLUMNS)

    _REGISTRY_COLUMNS = (
        "channel_id, session_id, hostname, value_type, instrument_role, "
        "instrument_resource_name, instrument_channel, uut_pin, site_index, site, unit, "
        "first_seen_at, last_updated_at"
    )
    # The registry stores an absent instrument channel / pin as ``''`` (part of the
    # primary key); reads give it back as NULL.
    _REGISTRY_SELECT = (
        "channel_id, session_id, hostname, value_type, instrument_role, "
        "instrument_resource_name, NULLIF(instrument_channel, '') AS instrument_channel, "
        "NULLIF(uut_pin, '') AS uut_pin, site_index, site, unit, first_seen_at, last_updated_at"
    )

    def __init__(self, channels_dir: Path) -> None:
        self._channels_dir = channels_dir
        self._listed_at: dict[Path, int] = {}  # older folders: their time at the last listing
        # Served descriptor caches, read back from the registry on open and kept current by
        # absorb_descriptor: the newest per stream, and the listing (the newest session's
        # descriptor per stream and kind). Then each live session's own.
        self._descriptors: dict[StreamKey, ChannelDescriptor] = {}
        self._listed: dict[tuple[StreamKey, ChannelKind | None], ChannelDescriptor] = {}
        self._sessions: dict[tuple[StreamKey, str], ChannelDescriptor] = {}
        self._index_db: duckdb.DuckDBPyConnection | None = None
        self._index_local = threading.local()
        self._index_lock = threading.Lock()
        self._pending: list[dict[str, Any]] = []
        self._pending_lock = threading.Lock()
        # Held from taking the pending rows until they are in the index.
        self._flush_lock = threading.Lock()
        self._pending_threshold = 100
        self._scan_stop = threading.Event()
        self._scan_thread: threading.Thread | None = None
        self.build = IndexBuild(built=False)
        # The segments logged as ones the system cannot read, until they are read again.
        self._unreadable: set[Path] = set()

    # ---- descriptor cache ----

    def has(self, key: StreamKey) -> bool:
        """Whether a descriptor has been absorbed for this stream."""
        return key in self._descriptors

    def has_session(self, key: StreamKey, session_id: str) -> bool:
        """Whether this live session's descriptor of the stream has been absorbed."""
        return (key, session_id) in self._sessions

    def session_descriptor(self, key: StreamKey, session_id: str) -> ChannelDescriptor | None:
        """One live session's absorbed descriptor of a stream, or None."""
        return self._sessions.get((key, session_id))

    def descriptor(self, key: StreamKey) -> ChannelDescriptor | None:
        """The newest absorbed descriptor for a stream, or None."""
        return self._descriptors.get(key)

    def descriptors(self) -> list[ChannelDescriptor]:
        """The absorbed descriptors, one per stream and kind."""
        return list(self._listed.values())

    # ---- lifecycle ----

    def open(self, *, scan: bool = True) -> None:
        """Open the on-disk index and fold in what was written since last run.

        The index is a persistent, content-addressed derived cache
        (``_index.<fp>.duckdb`` in the channels dir, see "Derived-index
        versioning" above): it survives a service restart and is brought
        current by an **incremental** scan — only what the ``_ingested`` ledger does
        not hold yet is read (vs. the old wipe-and-rebuild-from-all
        on every start). Producer IPC files remain the durable truth. A
        schema/read-path change forks a NEW fingerprinted file instead of
        mutating this one in place; the cold-start scan below repopulates it
        from the durable ``.arrow`` segments, so ``is_fresh`` needs no special
        handling beyond that scan.

        Live ``do_put`` rows ride a separate attached ``:memory:`` overlay
        (``live.channel_live``): they are ephemeral (lost on restart, then
        re-derived from their now-closed segments by the incremental scan),
        so they never collide with a segment-scanned row. Mirrors the runs
        service's persistent-index + in-memory-overlay split.
        """
        fp = _projection_fingerprint()
        index_path = self._channels_dir / _index_epoch.index_file_name(fp)
        self._index_db, _ = _index_epoch.open_index(
            index_path,
            ensure_schema=self._ensure_schema,
            stamp_meta=_stamp_index_meta,
            index_file_is_the_cause=_index_epoch.index_file_is_the_cause,
        )
        _index_epoch.stamp_epochs_ledger(self._channels_dir, fp, _installed_version())
        # Ephemeral live overlay: attached :memory: so it's visible to every
        # child read cursor (a register()'d temp view would not be), yet not
        # persisted — it's a projection of in-flight samples, re-derived from
        # segments on restart.
        self._index_db.execute("ATTACH ':memory:' AS live")
        self._index_db.execute(
            "CREATE TABLE live.channel_live AS SELECT * FROM channel_index LIMIT 0"
        )
        self._load_listing()
        # Not built until the scan of this start has ended: samples written while no service
        # ran are only known then.
        if scan:
            self._scan_disk()

    def close(self) -> None:
        """Stop the background scan and close the index connection."""
        self._scan_stop.set()
        if self._index_db is not None:
            try:
                self._index_db.close()
            except (OSError, duckdb.Error):
                pass
            self._index_db = None

    @staticmethod
    def _ensure_schema(conn: duckdb.DuckDBPyConnection) -> None:
        """Create the on-disk index schema if absent; reconcile drift in place.

        The index is a disposable projection — every row is re-derivable from
        the durable ``.arrow`` segments — but the schema itself is healed
        additively, not by rebuilding: mirrors
        ``testerkit.data.files.catalog.ensure_schema``'s
        ``ALTER TABLE ... ADD COLUMN IF NOT EXISTS`` idiom. ``CREATE TABLE IF
        NOT EXISTS`` makes the table on a fresh index; the ``ALTER`` loop right
        after it then adds any column present in ``_CHANNEL_INDEX_COLUMNS``
        but missing from an existing on-disk table. A column the on-disk table
        carries that current code no longer declares is left in place,
        orphaned but harmless, because every insert
        (``_insert_index_rows``, ``insert_live_columnar``) is column-explicit
        by name rather than ``SELECT *`` — so it never sees the extra column
        and never raises ``duckdb.BinderException`` on a column-count
        mismatch. This never touches the durable ``.arrow`` segment files
        (user data) — only the derived cache's own columns.

        This additive reconcile covers drift *within* one fingerprinted file
        (e.g. re-opening an already-current index after an in-place code
        edit, before its fingerprint was recomputed) — it does NOT retrofit
        an already-built file after a real schema change: a new/removed
        column changes :func:`_projection_fingerprint`, so the next open
        resolves a new, distinct ``_index.<fp>.duckdb`` (see "Derived-index
        versioning" above) and rebuilds from the durable segments rather than
        ``ALTER``-ing the old file in place.
        """
        columns_ddl = ", ".join(
            f"{name} {sql_type}" for name, sql_type in ChannelIndex._CHANNEL_INDEX_COLUMNS
        )
        conn.execute(f"CREATE TABLE IF NOT EXISTS channel_index ({columns_ddl})")
        for name, sql_type in ChannelIndex._CHANNEL_INDEX_COLUMNS:
            conn.execute(f"ALTER TABLE channel_index ADD COLUMN IF NOT EXISTS {name} {sql_type}")
        # Ledger of ingested files, one row for each path. A channel file grows:
        # ``byte_offset`` is where the next read of it starts, ``row_count`` the rows taken
        # from it so far, and a ``finished`` file will not grow and is not read again.
        conn.execute(
            "CREATE TABLE IF NOT EXISTS _ingested (path VARCHAR PRIMARY KEY, row_count BIGINT, "
            "byte_offset BIGINT NOT NULL DEFAULT 0, finished BOOLEAN NOT NULL DEFAULT false)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_channel_index_cid_recv "
            "ON channel_index(channel_id, received_at)"
        )
        # Derived registry: one version row per (stream, session) — a stream is a
        # channel name plus its wiring. Each session that opens a stream appends a
        # row, so current def = latest, history = all rows. ``last_updated_at`` (coarse) is the
        # freshest received_at seen, for liveness staleness.
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS channel_registry (
                channel_id VARCHAR,
                session_id VARCHAR,
                hostname VARCHAR,
                value_type VARCHAR,
                instrument_role VARCHAR NOT NULL DEFAULT '',
                instrument_resource_name VARCHAR,
                instrument_channel VARCHAR NOT NULL DEFAULT '',
                uut_pin VARCHAR NOT NULL DEFAULT '',
                site_index BIGINT,
                site VARCHAR NOT NULL DEFAULT '',
                -- the stream's site as one text, never NULL, so it can be in the key
                site_label VARCHAR NOT NULL DEFAULT '',
                unit VARCHAR,
                attributes VARCHAR,
                first_seen_at TIMESTAMPTZ,
                last_updated_at TIMESTAMPTZ,
                PRIMARY KEY (
                    channel_id, instrument_role, instrument_channel, uut_pin, site_label, session_id
                )
            )
            """
        )

    def _cursor(self) -> duckdb.DuckDBPyConnection:
        """Thread-local read cursor over the shared in-memory index."""
        cur = getattr(self._index_local, "cur", None)
        if cur is None:
            assert self._index_db is not None
            cur = self._index_db.cursor()
            self._index_local.cur = cur
        return cur

    # ---- segment scanning ----

    def _ingest_segment(self, arrow_file: Path) -> bool:
        """Read one file from its start into the index (idempotent via the ledger).

        Returns True when what it holds is now in the index. A file with nothing to read
        yet, or refused for its schema, is left out of the ledger so a later pass re-reads it.
        """
        segment = self._read_segment(arrow_file)
        return segment is not None and self._write_segments([segment])

    def _ingest_segments(
        self, files: list[Path], starts: dict[Path, int] | None = None
    ) -> dict[Path, str]:
        """Ingest ``files`` in order, in groups, with the result of one at a time. Returns
        the files the system did not let it read, each with the system's reason.

        ``starts`` is given for files the index already holds a part of, with the byte
        position to read each from: they are not counted among the build's files, only as
        progress, part by part."""
        unreadable: dict[Path, str] = {}
        group: list[_Segment] = []
        held = 0
        for arrow_file in files:
            try:
                segment = self._read_segment(arrow_file, starts[arrow_file] if starts else 0)
                # A long file is read in parts, each written before the next is read.
                while segment is not None and segment.more:
                    self._write_segments([*group, segment])
                    group, held = [], 0
                    self.build.look()
                    segment = self._read_segment(arrow_file, segment.end)
            except OSError as exc:
                unreadable[arrow_file] = os.strerror(exc.errno) if exc.errno else str(exc)
                self.build.look()
                continue
            except Exception:
                self._write_segments(group)  # the files before it are indexed
                raise
            if starts is None:
                self.build.advance(1)
            else:
                self.build.look()
            if segment is None:
                continue
            size = segment.rows.nbytes
            if len(group) >= _index_epoch.GROUP_FILES or held + size > _GROUP_BYTES:
                self._write_segments(group)
                group, held = [], 0
            group.append(segment)
            held += size
        self._write_segments(group)
        return unreadable

    def _read_segment(self, arrow_file: Path, start: int = 0) -> _Segment | None:
        """Read and convert what a file holds past byte ``start``, writing nothing. ``None``
        for a file with nothing to write: not a channel file, gone, no complete batch yet,
        refused, or not convertible. Raises when the system cannot read it (permissions,
        disk, open files)."""
        m = SEGMENT_STEM_RE.match(arrow_file.stem)
        if not m:
            return None
        path_str = str(arrow_file)
        damaged = f"Channel segment not read, cut off or damaged: {path_str}"
        try:
            over = has_later_file(arrow_file)  # before the read
            found = read_append(arrow_file, start, _GROUP_BYTES)
            if found is None:
                warn(damaged, stacklevel=2)
                return None
            finished = append_finished(arrow_file, found, over)
            if PROCESS_KEY not in (found.schema.metadata or {}):
                # Written by TesterKit 0.7 in one go: read whole, or not at all.
                if not finished:
                    warn(damaged, stacklevel=2)
                    return None
            elif not finished and not found.batches:
                return None  # nothing new in a file that still grows
            if (
                not found.cut
                and not read_to_its_end(arrow_file, found)
                and (finished or header_says_may_be_written(arrow_file, found.schema) is False)
            ):
                warn(damaged, stacklevel=2)  # its writer is gone: what can be read is kept
        except FileNotFoundError:
            warn(damaged, stacklevel=2)
            return None
        table = found.table()
        try:
            try:
                adapter = dispatch(
                    SchemaStore.CHANNELS, stamp_from_arrow_metadata(table.schema.metadata)
                )
            except SchemaVersionRefused as exc:
                # Surface it (permanent → warn-once; deferrable → debug), then skip
                # WITHOUT ledgering so a deferrable (newer) segment is re-read next
                # scan and a newer daemon ingests it (#43).
                report_schema_refusal(exc, path_str)
                return None
            table = adapter(table)
            name = m["name"]
            desc = self._descriptor_of(table.schema)
            # The descriptor names the wiring; the file's tag is the fallback. An
            # existing role-only file ``{name}_{session8}.arrow`` thereby gets the same
            # tag as new files of that wiring.
            wiring = desc.stream_key.tag if desc is not None else (m["wiring"] or "")
            named = (table.schema.metadata or {}).get(WRITER_KEY_METADATA)
            writer_key = named.decode() if named else ""
            newest = None
            if desc is not None and "received_at" in table.column_names:
                received = table.column("received_at").to_pylist()
                newest = max((t for t in received if t is not None), default=None)
            rows = pa.Table.from_pylist(
                self._segment_rows_to_index(name, table, wiring, writer_key),
                schema=self._INDEX_ARROW_SCHEMA,
            )
        except Exception as exc:  # noqa: BLE001 - one bad segment must not stop the scan
            if not _is_the_files(exc):
                raise
            warn(f"Channel segment skipped, {path_str}: {exc}", stacklevel=2)
            return None
        return _Segment(arrow_file, desc, newest, rows, start, found.offset, finished, found.cut)

    def _write_segments(self, group: list[_Segment]) -> bool:
        """Write ``group``; True when all of it is in the index. A group that fails on a
        segment's content is written one by one, which leaves that segment out alone."""
        try:
            self._write_group(group)
        except Exception as exc:  # noqa: BLE001 - one bad segment must not stop the scan
            if not _is_the_files(exc):
                raise
            if len(group) == 1:
                warn(f"Channel segment skipped, {group[0].path}: {exc}", stacklevel=2)
                return False
            return all([self._write_segments([segment]) for segment in group])
        return True

    def _write_group(self, group: list[_Segment]) -> None:
        """One registry write per distinct descriptor, then the rows and their ledger
        marks in one transaction, so that no failure or crash leaves rows unmarked (the
        next scan would add them again)."""
        if self._index_db is None or not group:
            return
        # In file order. A stream has one descriptor in a session until its integers
        # become floats, which is a second one.
        descriptors = {s.desc.model_dump_json(): s.desc for s in group if s.desc is not None}
        newest: dict[tuple[StreamKey, str], datetime] = {}
        for segment in group:
            if segment.desc is None or segment.newest is None:
                continue
            key = (segment.desc.stream_key, segment.desc.session_id)
            if key not in newest or segment.newest > newest[key]:
                newest[key] = segment.newest
        for desc in descriptors.values():
            self._absorb(desc)
        for (stream, session_id), ts in newest.items():
            self.bump_last_updated(stream, session_id, ts)
        with self._index_lock:
            # The writer's notify and the catch-up scan can read one file at once: a read is
            # taken only when it starts where the ledger says the next one does.
            stored = _index_epoch.ledger_rows(
                self._index_db,
                "_ingested",
                [str(s.path) for s in group],
                "byte_offset, finished",
            )
            new = [s for s in group if stored.get(str(s.path), (0, False)) == (s.start, False)]
            if not new:
                return
            ledger = pa.table(
                {
                    "path": pa.array([str(s.path) for s in new], pa.string()),
                    "row_count": pa.array([s.rows.num_rows for s in new], pa.int64()),
                    "byte_offset": pa.array([s.end for s in new], pa.int64()),
                    "finished": pa.array([s.finished for s in new], pa.bool_()),
                }
            )
            self._index_db.register("_incoming", pa.concat_tables([s.rows for s in new]))
            self._index_db.register("_incoming_ledger", ledger)
            try:
                self._index_db.execute("BEGIN")
                try:
                    self._index_db.execute(
                        f"INSERT INTO channel_index ({self._INDEX_COLUMN_NAMES}) "
                        f"SELECT {self._INDEX_COLUMN_NAMES} FROM _incoming"
                    )
                    self._index_db.execute(
                        "INSERT INTO _ingested (path, row_count, byte_offset, finished) "
                        "SELECT path, row_count, byte_offset, finished FROM _incoming_ledger "
                        "ON CONFLICT (path) DO UPDATE SET "
                        "row_count = _ingested.row_count + excluded.row_count, "
                        "byte_offset = excluded.byte_offset, finished = excluded.finished"
                    )
                    self._index_db.execute("COMMIT")
                except BaseException:
                    # A failed COMMIT has rolled back already.
                    with contextlib.suppress(duckdb.Error):
                        self._index_db.execute("ROLLBACK")
                    raise
            finally:
                self._index_db.unregister("_incoming")
                self._index_db.unregister("_incoming_ledger")

    def ingest_segment(self, path: str | Path) -> None:
        """The writer's notify: a file grew or ended. Fold what is new into the index at
        once and drop the live-overlay copies of its samples (the combined view never has
        a gap: a live row is deleted only once the index holds the same sample).

        A file the system cannot read is logged and left to the catch-up scan: raised
        to the writer, it would close the writer's streams."""
        if self._index_db is None:
            return
        arrow_file = Path(path)
        with self._index_lock:
            stored = _index_epoch.ledger_rows(
                self._index_db, "_ingested", [str(arrow_file)], "byte_offset, finished"
            )
        start, finished = stored.get(str(arrow_file), (0, False))
        more = not finished
        while more:
            try:
                segment = self._read_segment(arrow_file, start)
            except OSError as exc:
                why = os.strerror(exc.errno) if exc.errno else str(exc)
                self._report_unreadable(arrow_file, why)
                return
            if segment is None or not self._write_segments([segment]):
                return
            start, more = segment.end, segment.more
        self.trim_live()

    def _open_files_to_read(self, read_now: set[Path]) -> tuple[dict[Path, int], dict[Path, str]]:
        """The files the ledger does not hold as finished that have something to read, each
        with its byte position, and those the system did not let it look at. Found through
        the ledger, whatever their folder: a writer that is idle, or one that ended without
        ending its file. A file is read when it has grown, or when its writer has a later one."""
        assert self._index_db is not None
        with self._index_lock:
            rows = self._index_db.execute(
                "SELECT path, byte_offset FROM _ingested WHERE NOT finished"
            ).fetchall()
        starts: dict[Path, int] = {}
        unreadable: dict[Path, str] = {}
        gone: list[str] = []
        for name, offset in rows:
            path = Path(name)
            if path in read_now:
                continue
            try:
                if path.stat().st_size > offset or has_later_file(path):
                    starts[path] = offset
            except FileNotFoundError:
                gone.append(name)  # deleted: not looked at again
            except OSError as exc:
                unreadable[path] = os.strerror(exc.errno) if exc.errno else str(exc)
        if gone:
            with self._index_lock:
                self._index_db.executemany(
                    "UPDATE _ingested SET finished = true WHERE path = ?", [[n] for n in gone]
                )
        return starts, unreadable

    def _report_unreadable(self, path: Path, why: str) -> None:
        """Log *path* as not read by the system, once until it is read again."""
        if path not in self._unreadable:
            self._unreadable.add(path)
            _logger.warning(
                "Channel segment not read, tried again at every catch-up: %s: %s", path, why
            )

    def trim_live(self) -> None:
        """Delete live-overlay rows the durable index already holds.

        Keyed on the sample identity (channel, wiring, session, writer_key,
        sample_offset) — the same
        key the query dedups on — and bounded to the index rows no older than the
        oldest live row, so the cost follows the overlay, not the history.
        """
        if self._index_db is None:
            return
        self._flush_pending()  # buffered live rows count as overlay rows
        with self._index_lock:
            # fetchall: after fetchone the query is still open, and DuckDB refuses the
            # next register() on this connection.
            [(low,)] = self._index_db.execute(
                "SELECT min(received_at) FROM live.channel_live"
            ).fetchall()
            if low is None:
                return
            same_sample = " AND ".join(f"i.{c} = live.channel_live.{c}" for c in CHANNEL_SAMPLE_KEY)
            self._index_db.execute(
                "DELETE FROM live.channel_live WHERE EXISTS ("
                f"SELECT 1 FROM channel_index i WHERE {same_sample} AND i.received_at >= ?)",
                [low],
            )

    def _scan_disk(self) -> None:
        """Catch-up scan for what a lost notify left unread (daemon down).

        Reads the date folders from the scan watermark (one day back) forward, and those
        written since (a session that goes on for days writes into the folder of its first
        day) — or every folder once for an index with no watermark — and ingests the segments
        the ledger does not hold. The ledger is probed per path, never loaded whole. The
        files it holds as unfinished are read on from their byte position.

        A segment the system cannot read is passed, and the watermark does not pass its
        folder, so every later scan tries it again. The service's log names it when it
        first cannot be read and when it is read again; ``build.status.unreadable`` holds
        it meanwhile, which is shown only while the index is still being built (the
        building card and :class:`~testerkit.data.index_wait.IndexNotReadyError`).
        """
        if self._index_db is None:
            return
        with self._index_lock:
            watermark = _index_epoch.get_scan_watermark(self._index_db)
        folders, _full = _index_epoch.folders_to_scan(self._channels_dir, watermark)
        # An older folder written since is listed when its time has changed since the last
        # scan that read all of it.
        changed: dict[Path, int] = {}
        older: set[Path] = set()
        if watermark is not None:
            written = _index_epoch.written_date_folders([self._channels_dir], watermark)
            older = set(written) - set(folders)
            for folder in older:
                try:
                    mtime = folder.stat().st_mtime_ns
                except OSError:
                    continue
                if self._listed_at.get(folder) != mtime:
                    changed[folder] = mtime
        reading = sorted({*folders, *changed})
        listed = sum(1 for f in reading for _ in self.build.finding(f.glob("*.arrow")))
        # Files the index holds a part of and has to read on are not read yet.
        pending = set() if self.build.status.built else set(self._open_files_to_read(set())[0])
        self.build.listed(total=listed + sum(p.parent not in reading for p in pending))
        unreadable: dict[Path, str] = {}
        looked: list[Path] = []
        for folder in reading:
            files = sorted(self.build.looking(folder.glob("*.arrow")))
            with self._index_lock:
                seen = _index_epoch.known_paths(
                    self._index_db, "_ingested", [str(f) for f in files]
                )
            new = [f for f in files if str(f) not in seen]
            held = len(files) - len(new) - len(pending.intersection(files))
            if held:  # the segments the index already holds
                self.build.advance(held)
            looked += new
            unreadable |= self._ingest_segments(new)
            if unreadable:  # told to whoever waits for the rest of the build
                self.build.cannot_read(_named(unreadable))
            # A time from this moment can stay the same through one more write.
            if folder in changed and time.time() - changed[folder] / 1e9 > 2.0:
                with self._index_lock:
                    held = _index_epoch.known_paths(
                        self._index_db, "_ingested", [str(f) for f in files]
                    )
                if len(held) == len(files):  # else the next scan tries the rest again
                    self._listed_at[folder] = changed[folder]
        starts, not_looked = self._open_files_to_read(set(looked))
        unreadable |= not_looked | self._ingest_segments(list(starts), starts)
        looked += starts
        self.build.advance(len(pending - unreadable.keys()))
        self.trim_live()
        self.build.cannot_read(_named(unreadable))
        for path, why in unreadable.items():
            self._report_unreadable(path, why)
        for path in looked:
            if path in self._unreadable and path not in unreadable:
                self._unreadable.discard(path)
                _logger.warning("Channel segment read again: %s", path)
        if unreadable:
            oldest = min(path.parent.name for path in unreadable)
            folders = [folder for folder in folders if folder.name <= oldest]
        with self._index_lock:
            _index_epoch.bump_after_scan(self._index_db, sorted({*folders, *older}))
        self.build.done()

    def start_background_scan(self, interval: float = 5.0) -> None:
        """Run the catch-up scan on a timer, OFF the query path. Backstop for a notify
        that never arrived; also trims live rows whose segment landed after them."""
        if self._scan_thread is not None:
            return
        self._scan_stop.clear()

        def _loop() -> None:
            # First pass runs at once: a daemon opened with scan=False serves
            # while its cold build proceeds here, not before it answers.
            first = True
            while first or not self._scan_stop.wait(interval):
                first = False
                self.build.started()
                try:
                    self._scan_disk()
                except Exception as exc:  # noqa: BLE001 - a thread that ends leaves queries waiting
                    self.build.failed(str(exc))
                    warn(f"Channel background scan failed: {exc}", stacklevel=2)

        self._scan_thread = threading.Thread(target=_loop, daemon=True, name="channels-scan")
        self._scan_thread.start()

    # ---- registry ----

    def _load_listing(self) -> None:
        """Fill the listing from the registry: the scan reads only segments it has not
        seen, so the streams of an index already built come from here."""
        cols = [c.strip() for c in self._REGISTRY_COLUMNS.split(",") if "last_updated_at" not in c]
        rows = self._cursor().execute(
            f"SELECT {', '.join(cols)}, attributes FROM channel_registry "
            "QUALIFY row_number() OVER (PARTITION BY channel_id, instrument_role, "
            "instrument_channel, uut_pin, site_label, value_type ORDER BY first_seen_at DESC) = 1"
        )
        for *values, attributes in rows.fetchall():
            fields = dict(zip(cols, values, strict=True)) | json.loads(attributes)
            for name in ("instrument_channel", "uut_pin"):
                fields[name] = fields[name] or None
            fields["first_seen_at"] = _to_utc(fields["first_seen_at"])
            self._list_descriptor(ChannelDescriptor(**fields))

    def _list_descriptor(self, desc: ChannelDescriptor) -> None:
        """Serve *desc* where it is the newest of its stream, or of its stream and kind."""
        key = desc.stream_key
        if _replaces(desc, self._descriptors.get(key)):
            self._descriptors[key] = desc
        if _replaces(desc, self._listed.get((key, desc.kind))):
            self._listed[(key, desc.kind)] = desc

    def absorb_descriptor(
        self, channel_id: str, schema: pa.Schema, *, live: bool = False
    ) -> ChannelDescriptor | None:
        """Populate the served descriptor map + registry from segment/stream metadata.

        Producers stamp the ``ChannelDescriptor`` as Arrow schema metadata on
        every segment; the service (which never calls ``write()``) reads it here
        so ``list_channel_info`` can serve it. Returns the parsed descriptor (or
        ``None`` if absent) so callers can reuse it without re-parsing. ``live`` keeps
        it as its session's own too, for the batches that follow on the same stream.
        """
        desc = self._descriptor_of(schema)
        if desc is None:
            return None
        self._absorb(desc)
        if live:
            self._sessions[(desc.stream_key, desc.session_id)] = desc
        return desc

    @staticmethod
    def _descriptor_of(schema: pa.Schema) -> ChannelDescriptor | None:
        meta = (schema.metadata or {}).get(b"testerkit.channel_descriptor")
        if not meta:
            return None
        desc = ChannelDescriptor.model_validate_json(meta)
        # A time saved without an offset is UTC, and compares with the others.
        if desc.first_seen_at.tzinfo is None:
            desc.first_seen_at = desc.first_seen_at.replace(tzinfo=UTC)
        return desc

    def _absorb(self, desc: ChannelDescriptor) -> None:
        # Registry row is per (stream, session): establish it even when the listing
        # already holds another session's descriptor of this stream and kind.
        self._register_descriptor_row(desc)
        self._list_descriptor(desc)

    def _register_descriptor_row(self, desc: ChannelDescriptor) -> None:
        """Establish a (channel, session) registry version row (idempotent).

        A session whose integers became floats keeps one row, of floats, in whatever
        order its segments arrive.
        Carries the per-session hostname/descriptor; ``last_updated_at`` starts NULL
        and is advanced by :meth:`bump_last_updated`. No-op off the indexed daemon.
        """
        if self._index_db is None:
            return
        with self._index_lock:
            self._index_db.execute(
                """
                INSERT INTO channel_registry
                    (channel_id, session_id, hostname, value_type, instrument_role,
                     instrument_resource_name, instrument_channel, uut_pin, site_index, site,
                     site_label, unit, attributes, first_seen_at, last_updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
                ON CONFLICT (
                    channel_id, instrument_role, instrument_channel, uut_pin, site_label, session_id
                )
                DO UPDATE SET value_type = excluded.value_type
                WHERE channel_registry.value_type IN ('int', 'list[int]')
                  AND excluded.value_type = replace(channel_registry.value_type, 'int', 'float')
                """,
                [
                    desc.channel_id,
                    desc.session_id,
                    desc.hostname,
                    desc.value_type,
                    desc.instrument_role or "",
                    desc.instrument_resource_name,
                    desc.instrument_channel or "",
                    desc.uut_pin or "",
                    desc.site_index,
                    desc.site,
                    desc.stream_key.site_label,
                    desc.unit,
                    desc.model_dump_json(include={"attributes"}),
                    desc.first_seen_at,
                ],
            )

    def bump_last_updated(self, key: StreamKey, session_id: str, ts: datetime | None) -> None:
        """Advance a registry row's ``last_updated_at`` to ``ts`` if newer (NULL-safe)."""
        if self._index_db is None or ts is None or not session_id:
            return
        with self._index_lock:
            self._index_db.execute(
                """
                UPDATE channel_registry
                SET last_updated_at = CASE
                    WHEN last_updated_at IS NULL OR ? > last_updated_at THEN ?
                    ELSE last_updated_at END
                WHERE channel_id = ? AND instrument_role = ? AND instrument_channel = ?
                    AND uut_pin = ? AND site_label = ? AND session_id = ?
                """,
                [
                    ts,
                    ts,
                    key.channel_id,
                    key.instrument_role,
                    key.instrument_channel,
                    key.uut_pin,
                    key.site_label,
                    session_id,
                ],
            )

    def stream_writers(self, channel_id: str, session_id: str | None = None) -> pa.Table:
        """Every ``(session_id, wiring, writer_key)`` that stored a sample of the name.

        Read from all stored and live rows, never a reduced window, so a writer with few
        samples is in it too. ``session_id`` keeps one session's.
        """
        columns = f"session_id, {SAMPLE_WIRING_COL}, {SAMPLE_WRITER_COL}"
        if self._index_db is None:
            return pa.table({c: [] for c in columns.split(", ")})
        self._flush_pending()
        where, params = "WHERE channel_id = ?", [channel_id]
        if session_id:
            where += " AND left(session_id, 8) = left(?, 8)"
            params.append(session_id)
        result = self._cursor().sql(
            f"SELECT {columns} FROM channel_index {where} "
            f"UNION SELECT {columns} FROM live.channel_live {where}",
            params=params * 2,
        )
        return result.to_arrow_reader().read_all()

    def query_registry(self) -> pa.Table:
        """All ``(hostname, channel, session)`` registry version rows.

        Service-side read of the derived registry (folds any newly-closed segments
        first). Off the indexed service this is empty.
        """
        if self._index_db is None:
            return pa.table({c.strip(): [] for c in self._REGISTRY_COLUMNS.split(",")})
        cur = self._cursor()
        result = cur.sql(f"SELECT {self._REGISTRY_SELECT} FROM channel_registry")
        return result.to_arrow_reader().read_all()

    def sql_arrow(self, sql: str) -> pa.Table:
        """Run a read-only SQL statement over the index (``channel_index``, the live
        overlay ``live.channel_live``, ``channel_registry``) and return the Arrow result.
        Pending live rows are folded in first so the statement sees them."""
        if self._index_db is None:
            raise RuntimeError("channel index is not open")
        self._flush_pending()
        return self._cursor().sql(sql).to_arrow_reader().read_all()

    # ---- row building + insert ----

    @classmethod
    def _segment_rows_to_index(
        cls, channel_id: str, table: pa.Table, wiring: str, writer_key: str
    ) -> list[dict[str, Any]]:
        """Convert a typed segment table to index rows (``value`` JSON-encoded).

        ``channel_id`` comes from the filename (segments don't store it);
        ``session_id`` from the row column. Scalar/array rows carry a
        ``value`` column, and so does a record, as a struct. A record saved
        with a column for each field is folded back into one JSON object.
        """
        out: list[dict[str, Any]] = []
        record = is_record_segment(table.schema)
        columns = record_columns(table.schema, OWN_COLUMNS)
        method = columns.method if record else "driver_method"
        interval = columns.interval if record else "sample_interval_seconds"
        records = None
        if is_struct_segment(table.schema):
            records = struct_rows(table.column("value"))
            table = table.drop_columns(["value"])
        for at, r in enumerate(table.to_pylist()):
            if records is not None:
                payload = records[at]
            else:
                payload = {name: r[name] for name in columns.fields} if record else r["value"]
            out.append(
                {
                    "channel_id": channel_id,
                    "session_id": r.get("session_id"),
                    "received_at": r.get("received_at"),
                    "sampled_at": r.get("sampled_at"),
                    "driver_method": r.get(method) or "",
                    "sample_interval_seconds": r.get(interval) if interval else None,
                    "value": encode_value(payload),
                    # Carry the segment's sample_offset into the index so a scanned row
                    # dedups against the same sample in the live overlay (else the
                    # runtime fold would double-count it with a null sample_offset).
                    "sample_offset": r.get("sample_offset", -1),
                    "wiring": wiring,
                    "writer_key": writer_key,
                }
            )
        return out

    def _insert_index_rows(self, rows: list[dict[str, Any]], table: str) -> None:
        """Insert index rows under the write lock (single writer).

        ``table`` is ``channel_index`` (durable) or ``live.channel_live`` (ephemeral
        overlay). Segments go in through :meth:`_write_group`, with their ledger marks.
        Column-explicit (not ``SELECT *``), like ``files/catalog.py``'s
        ``_UPSERT_SQL``, so a table carrying an orphaned column from an older
        code version still aligns by name instead of a positional
        column-count ``BinderException``.
        """
        if self._index_db is None or not rows:
            return
        tbl = pa.Table.from_pylist(rows, schema=self._INDEX_ARROW_SCHEMA)
        with self._index_lock:
            self._index_db.register("_incoming", tbl)
            self._index_db.execute(
                f"INSERT INTO {table} ({self._INDEX_COLUMN_NAMES}) "
                f"SELECT {self._INDEX_COLUMN_NAMES} FROM _incoming"
            )
            self._index_db.unregister("_incoming")

    def insert_live_columnar(self, src_batch: pa.RecordBatch, wiring: str) -> None:
        """Columnar index insert for the scalar fast path: project the wire batch's
        columns straight into the index schema and INSERT…SELECT — no per-row
        dict build. The wire ``value`` (JSON utf8) is already the index encoding; the
        writer is the batch's ``writer_key`` column."""
        if self._index_db is None or src_batch.num_rows == 0:
            return
        idx = pa.record_batch(
            {
                name: (
                    pa.repeat(wiring, src_batch.num_rows).cast(pa.utf8())
                    if name == SAMPLE_WIRING_COL
                    else pc.fill_null(src_batch.column(name), "")
                    if name == SAMPLE_WRITER_COL
                    else src_batch.column(name)
                )
                for name in self._INDEX_ARROW_SCHEMA.names
            },
            schema=self._INDEX_ARROW_SCHEMA,
        )
        tbl = pa.Table.from_batches([idx])
        with self._index_lock:
            self._index_db.register("_incoming", tbl)
            self._index_db.execute(
                f"INSERT INTO live.channel_live ({self._INDEX_COLUMN_NAMES}) "
                f"SELECT {self._INDEX_COLUMN_NAMES} FROM _incoming"
            )
            self._index_db.unregister("_incoming")

    def index_row(self, channel_id: str, sample: ChannelSample, wiring: str) -> dict[str, Any]:
        """Build one index row from a sample (``value`` JSON-encoded)."""
        return {
            "channel_id": channel_id,
            "session_id": sample.session_id,
            "received_at": sample.received_at,
            "sampled_at": sample.sampled_at,
            "driver_method": sample.driver_method or "",
            "sample_interval_seconds": sample.sample_interval_seconds,
            "value": encode_value(sample.value),
            "sample_offset": sample.sample_offset,
            SAMPLE_WIRING_COL: wiring,
            SAMPLE_WRITER_COL: sample.writer_key,
        }

    def extend_pending(self, rows: list[dict[str, Any]]) -> None:
        """Append index rows to the pending buffer; flush past the threshold."""
        if not rows:
            return
        with self._pending_lock:
            self._pending.extend(rows)
            overflowed = len(self._pending) >= self._pending_threshold
        if overflowed:
            self._flush_pending()

    def _flush_pending(self) -> None:
        """Move pending live rows into the index.

        On return, rows that another thread is moving are in it too: a query that did not
        wait for them would miss them."""
        with self._flush_lock:
            with self._pending_lock:
                if not self._pending:
                    return
                pending = self._pending
                self._pending = []
            # Live rows land in the ephemeral overlay, NOT the durable index:
            # their durable copy is the producer segment, folded into
            # channel_index by the incremental scan on the next restart.
            self._insert_index_rows(pending, "live.channel_live")

    # ---- query ----

    def query(
        self,
        channel_id: str,
        *,
        session_id: str | None,
        start: datetime | None,
        end: datetime | None,
        last_n: int | None,
        max_points: int | None,
        sample_offset: int | None = None,
        sample_count: int | None = None,
        wiring: WiringFilter | None = None,
        keep_wiring: bool = False,
        kind: str | None = None,
        writer_key: str | None = None,
    ) -> pa.Table:
        """At-rest query served from the warm index (∪ pending buffer).

        ``wiring`` narrows a name to some of its streams (see :class:`WiringFilter`),
        ``writer_key`` to one writer (its first 8 characters;
        ``""`` is the data TesterKit 0.7 wrote). ``keep_wiring`` keeps the
        per-row ``wiring`` and ``writer_key`` columns the dedup keys by; they are dropped
        otherwise. ``kind`` keeps the samples of the sessions whose registry
        row has that kind.
        """
        chosen = parse_channel_kind(kind)
        self._flush_pending()
        cur = self._cursor()
        # The samples to keep, as one SQL condition: by wiring tag, or (with a kind) by
        # (session, wiring tag). Both are read from the registry.
        stream_sql = ""
        stream_params: list[Any] = []
        if chosen is not None or (wiring is not None and not wiring.is_any):
            reg_sql = (
                "SELECT DISTINCT session_id, value_type, instrument_role, instrument_channel, "
                "uut_pin, site_label FROM channel_registry WHERE channel_id = ?"
            )
            reg_params: list[Any] = [channel_id]
            for col, val in (wiring or WiringFilter()).to_query_params().items():
                if col == "site" or (col == "site_index" and not val):
                    col = "site_label"
                reg_sql += f" AND {col} = ?"
                reg_params.append(val)
            wanted: set[str] = set()
            for session, value_type, r, c, p, st in cur.execute(reg_sql, reg_params).fetchall():
                tag = wiring_tag(r, c, p, st) or ""
                if chosen is None:
                    wanted.add(tag)
                elif channel_kind(value_type) is chosen:
                    wanted.add(f"{session}|{tag}")
            column = SAMPLE_WIRING_COL
            if chosen is not None:
                column = f"(coalesce(session_id, '') || '|' || {SAMPLE_WIRING_COL})"
            stream_sql = f"AND {column} IN (SELECT unnest(?))"
            stream_params = [sorted(wanted)]
            if not wanted:
                empty = cur.sql(
                    "SELECT received_at, sampled_at, value, driver_method, "
                    "session_id, sample_interval_seconds, sample_offset"
                    f"{', ' + SAMPLE_WRITER_COL + ', ' + SAMPLE_WIRING_COL if keep_wiring else ''}"
                    " FROM channel_index LIMIT 0"
                )
                return decode_value_column(empty.to_arrow_reader().read_all())
        # Union the durable index with the live overlay (same columns). A sample
        # lands in the overlay (push) and/or channel_index (segment scan), and the
        # runtime fold can put it in both (deduped at the call site below).
        sql = [
            "SELECT received_at, sampled_at, value, driver_method, "
            "session_id, sample_interval_seconds, sample_offset, "
            f"{SAMPLE_WRITER_COL}, {SAMPLE_WIRING_COL} FROM ("
            "SELECT * FROM channel_index UNION ALL SELECT * FROM live.channel_live"
            ") WHERE channel_id = ?"
        ]
        params: list[Any] = [channel_id]
        if stream_sql:
            sql.append(stream_sql)
            params.extend(stream_params)
        if session_id:
            sql.append("AND left(session_id, 8) = left(?, 8)")
            params.append(session_id)
        writer_sql = f"AND left({SAMPLE_WRITER_COL}, 8) = left(?, 8)"
        if writer_key is not None:
            sql.append(writer_sql)
            params.append(writer_key)
        start_utc = _to_utc(start)
        end_utc = _to_utc(end)
        if start_utc is not None:
            sql.append("AND received_at >= ?")
            params.append(start_utc)
        if end_utc is not None:
            sql.append("AND received_at <= ?")
            params.append(end_utc)
        if sample_offset is not None:
            sql.append("AND sample_offset >= ? AND sample_offset < ?")
            count = 1 if sample_count is None else sample_count
            params.extend((sample_offset, sample_offset + count))
        take = 0
        if last_n is None:
            sql.append("ORDER BY received_at, sample_offset")
        else:
            # Newest rows first, bounded in SQL. Samples written as one group share a
            # ``received_at``, so ``sample_offset`` orders them. The union can hold the
            # same sample in the overlay and the index; the dedup below collapses
            # those, so start at ``last_n`` plus the overlay's rows for this channel.
            overlay_sql = "SELECT count(*) FROM live.channel_live WHERE channel_id = ?"
            overlay_params: list[Any] = [channel_id]
            if stream_sql:
                overlay_sql += f" {stream_sql}"
                overlay_params.extend(stream_params)
            if writer_key is not None:
                overlay_sql += f" {writer_sql}"
                overlay_params.append(writer_key)
            overlay = cur.execute(overlay_sql, overlay_params).fetchall()
            take = last_n + (int(overlay[0][0]) if overlay else 0)
            sql.append("ORDER BY received_at DESC, sample_offset DESC LIMIT ?")
            inner = " ".join(sql)
            sql = [f"SELECT * FROM ({inner}) ORDER BY received_at, sample_offset"]
        # The union above can place the same sample in both the overlay and the
        # segment scan; dedup_on_sample_offset collapses the overlap on the shared
        # CHANNEL_SAMPLE_KEY composite (docs/42 §3.2) — single-sourced with the
        # cloud's `windowed_series`.
        # The wiring tag rides along so the dedup can key by stream; it is returned
        # only to a reader that asked to key by stream itself (``keep_wiring``).
        statement = " ".join(sql)
        while True:
            bound = params if last_n is None else [*params, take]
            rows = cur.sql(statement, params=bound).to_arrow_reader().read_all()
            table = dedup_on_sample_offset(rows)
            # Duplicates can be more than the overlay's rows: fetch further back until
            # there are ``last_n`` samples or there are no more.
            if last_n is None or table.num_rows >= last_n or rows.num_rows < take:
                break
            take *= 2
        if not keep_wiring:
            table = table.drop_columns([SAMPLE_WRITER_COL, SAMPLE_WIRING_COL])

        if last_n is not None and table.num_rows > last_n:
            table = table.slice(table.num_rows - last_n)
        table = decode_value_column(table, channel_id)
        if max_points is not None and table.num_rows > max_points:
            table = m4_table(table, max_points)
        return table
