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

import hashlib
import threading
import warnings
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.ipc as ipc

from testerkit.data import _index_epoch
from testerkit.data._catalog_keys import (
    CHANNEL_SAMPLE_KEY,
    SAMPLE_WIRING_COL,
)
from testerkit.data._daemon_lifecycle import _installed_version
from testerkit.data.channels.models import (
    SEGMENT_STEM_RE,
    ChannelDescriptor,
    ChannelSample,
    StreamKey,
    WiringFilter,
    encode_value,
    wiring_tag,
)
from testerkit.data.channels.window import decode_value_column, dedup_on_sample_offset, m4_table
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
    payload = "\n".join(
        ["--ddl--", *ddl, "--adapters--", *adapter_keys, "--whitelist--", *whitelist]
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


@dataclass(frozen=True)
class _Segment:
    """One segment read and converted, waiting for its group's insert."""

    path: Path
    desc: ChannelDescriptor | None
    newest: datetime | None
    rows: pa.Table


class ChannelIndex:
    """Warm DuckDB index over closed channel segments + a live overlay.

    Session-less: reads session_ids off the data rows and filters by a query
    parameter. Owns the index connection, the incremental scan ledger, the
    per-(channel, session) registry, and the live-row pending buffer.
    """

    _INDEX_ENVELOPE = frozenset(
        {
            "received_at",
            "sampled_at",
            "source_method",
            "session_id",
            "sample_interval",
            "sample_offset",
        }
    )

    _INDEX_ARROW_SCHEMA = pa.schema(
        [
            ("channel_id", pa.utf8()),
            ("session_id", pa.utf8()),
            ("received_at", pa.timestamp("us", tz="UTC")),
            ("sampled_at", pa.timestamp("us", tz="UTC")),
            ("source_method", pa.utf8()),
            ("sample_interval", pa.float64()),
            ("value", pa.utf8()),
            ("sample_offset", pa.int64()),
            # The sample's stream tag (``""`` = unwired) — internal to the derived
            # cache, never returned by ``query``.
            ("wiring", pa.utf8()),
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
        ("source_method", "VARCHAR"),
        ("sample_interval", "DOUBLE"),
        ("value", "VARCHAR"),
        ("sample_offset", "BIGINT"),
        ("wiring", "VARCHAR"),
    )
    # Comma-joined column names, in schema order — used to make every
    # channel_index / live.channel_live insert column-explicit (never
    # ``SELECT *``) so a table carrying an orphaned column from an older
    # on-disk schema still aligns by name instead of raising
    # ``duckdb.BinderException`` on a positional column-count mismatch.
    _INDEX_COLUMN_NAMES = ", ".join(name for name, _ in _CHANNEL_INDEX_COLUMNS)

    _REGISTRY_COLUMNS = (
        "channel_id, session_id, hostname, value_type, instrument_role, "
        "instrument_resource_name, instrument_channel, uut_pin, site, unit, "
        "first_seen, last_updated"
    )
    # The registry stores an absent instrument channel / pin as ``''`` (part of the
    # primary key); reads give it back as NULL.
    _REGISTRY_SELECT = (
        "channel_id, session_id, hostname, value_type, instrument_role, "
        "instrument_resource_name, NULLIF(instrument_channel, '') AS instrument_channel, "
        "NULLIF(uut_pin, '') AS uut_pin, site, unit, first_seen, last_updated"
    )

    def __init__(self, channels_dir: Path) -> None:
        self._channels_dir = channels_dir
        # Served descriptor cache (stream-keyed, first-wins) populated by
        # absorb_descriptor as segments/streams are read.
        self._descriptors: dict[StreamKey, ChannelDescriptor] = {}
        self._index_db: duckdb.DuckDBPyConnection | None = None
        self._index_local = threading.local()
        self._index_lock = threading.Lock()
        self._pending: list[dict[str, Any]] = []
        self._pending_lock = threading.Lock()
        self._pending_threshold = 100
        self._scan_stop = threading.Event()
        self._scan_thread: threading.Thread | None = None

    # ---- descriptor cache ----

    def has(self, key: StreamKey) -> bool:
        """Whether a descriptor has been absorbed for this stream."""
        return key in self._descriptors

    def descriptor(self, key: StreamKey) -> ChannelDescriptor | None:
        """The absorbed descriptor for a stream, or None."""
        return self._descriptors.get(key)

    def descriptors(self) -> list[ChannelDescriptor]:
        """All absorbed descriptors (one per stream)."""
        return list(self._descriptors.values())

    # ---- lifecycle ----

    def open(self, *, scan: bool = True) -> None:
        """Open the on-disk index and fold in segments closed since last run.

        The index is a persistent, content-addressed derived cache
        (``_index.<fp>.duckdb`` in the channels dir, see "Derived-index
        versioning" above): it survives a daemon restart and is brought
        current by an **incremental** scan — only segments not already in the
        ``_ingested`` ledger are read (vs. the old wipe-and-rebuild-from-all
        on every start). Producer IPC files remain the durable truth. A
        schema/read-path change forks a NEW fingerprinted file instead of
        mutating this one in place; the cold-start scan below repopulates it
        from the durable ``.arrow`` segments, so ``is_fresh`` needs no special
        handling beyond that scan.

        Live ``do_put`` rows ride a separate attached ``:memory:`` overlay
        (``live.channel_live``): they are ephemeral (lost on restart, then
        re-derived from their now-closed segments by the incremental scan),
        so they never collide with a segment-scanned row. Mirrors the runs
        daemon's persistent-index + in-memory-overlay split.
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
        # Ledger of ingested segments — keyed on path alone. A channel
        # segment is written exactly once (one batch, then closed
        # immutable), so a path that's already recorded never needs
        # re-reading. (Events key on (path, mtime, size) because its IPC
        # files grow; channel segments don't.)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS _ingested (path VARCHAR PRIMARY KEY, row_count BIGINT)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_channel_index_cid_recv "
            "ON channel_index(channel_id, received_at)"
        )
        # Derived registry: one version row per (stream, session) — a stream is a
        # channel name plus its wiring. Each session that opens a stream appends a
        # row, so current def = latest, history = all rows. ``last_updated`` (coarse) is the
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
                site VARCHAR NOT NULL DEFAULT '',
                unit VARCHAR,
                first_seen TIMESTAMPTZ,
                last_updated TIMESTAMPTZ,
                PRIMARY KEY (
                    channel_id, instrument_role, instrument_channel, uut_pin, site, session_id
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

    def _read_segment(self, arrow_file: Path) -> tuple[str, str, pa.Table] | None:
        """One closed segment as ``(channel name, filename wiring tag, table)``.

        ``None`` for a file that is not a segment, is torn / still open, or whose schema is
        refused.
        """
        path_str = str(arrow_file)
        m = SEGMENT_STEM_RE.match(arrow_file.stem)
        if not m:
            return None
        try:
            reader = ipc.open_stream(pa.OSFile(path_str, "rb"))
            table = reader.read_all()
        except (pa.ArrowInvalid, OSError):
            return None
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
        return m["name"], m["wiring"] or "", adapter(table)

    def _ingest_segment(self, arrow_file: Path) -> bool:
        """Read one closed segment into the index (idempotent via the ledger).

        Returns True when the segment is now in the index. A torn / still-open or
        schema-refused segment is left out of the ledger so a later pass re-reads it.
        """
        segment = self._read_segment(arrow_file)
        if segment is None:
            return False
        name, file_wiring, table = segment
        desc = self.absorb_descriptor(name, table.schema)
        # The descriptor names the wiring; the file's tag is the fallback. An
        # existing role-only file ``{name}_{session8}.arrow`` thereby gets the same
        # tag as new files of that wiring.
        wiring = desc.stream_key.tag if desc is not None else file_wiring
        if desc is not None and "received_at" in table.column_names:
            recv = [t for t in table.column("received_at").to_pylist() if t is not None]
            if recv:
                self.bump_last_updated(desc.stream_key, desc.session_id, max(recv))
        rows = self._segment_rows_to_index(name, table, wiring)
        self._insert_index_rows(rows, "channel_index", ledger_path=str(arrow_file))
        return True

    def _ingest_segments(self, files: list[Path]) -> None:
        """Ingest ``files`` in order, in groups, with the result of one at a time.

        A file that cannot be read or converted is left out alone. A group whose insert
        fails is ingested again file by file, which leaves the fault on its own file.
        """
        group: list[_Segment] = []
        rows = 0

        def _flush() -> None:
            nonlocal rows
            if not group:
                return
            try:
                self._ingest_group(group)
            except Exception:  # noqa: BLE001 — the file-by-file pass names the bad file
                for seg in group:
                    try:
                        self._ingest_segment(seg.path)
                    except Exception as exc:  # noqa: BLE001
                        warnings.warn(f"Ingest skipped {seg.path}: {exc}", stacklevel=2)
            group.clear()
            rows = 0

        for arrow_file in files:
            try:
                segment = self._prepare_segment(arrow_file)
            except Exception as exc:  # noqa: BLE001
                warnings.warn(f"Ingest skipped {arrow_file}: {exc}", stacklevel=2)
                continue
            if segment is None:
                continue
            if (
                len(group) >= _index_epoch.GROUP_FILES
                or rows + segment.rows.num_rows > _index_epoch.GROUP_ROWS
            ):
                _flush()
            group.append(segment)
            rows += segment.rows.num_rows
        _flush()

    def _prepare_segment(self, arrow_file: Path) -> _Segment | None:
        """Read and convert one segment for a group, writing nothing."""
        segment = self._read_segment(arrow_file)
        if segment is None:
            return None
        name, file_wiring, table = segment
        desc = self._descriptor_of(table.schema)
        wiring = desc.stream_key.tag if desc is not None else file_wiring
        newest = None
        if desc is not None and "received_at" in table.column_names:
            newest = max(
                (t for t in table.column("received_at").to_pylist() if t is not None), default=None
            )
        rows = pa.Table.from_pylist(
            self._segment_rows_to_index(name, table, wiring), schema=self._INDEX_ARROW_SCHEMA
        )
        return _Segment(arrow_file, desc, newest, rows)

    def _ingest_group(self, group: list[_Segment]) -> None:
        """One registry write per (stream, session), one row insert, one ledger write."""
        if self._index_db is None:
            return
        streams: dict[tuple[StreamKey, str | None], tuple[ChannelDescriptor, datetime | None]] = {}
        for seg in group:
            if seg.desc is None:
                continue
            key = (seg.desc.stream_key, seg.desc.session_id)
            desc, newest = streams.get(key, (seg.desc, None))
            if seg.newest is not None and (newest is None or seg.newest > newest):
                newest = seg.newest
            streams[key] = (desc, newest)
        for (stream, session_id), (desc, newest) in streams.items():
            self._absorb(desc)
            self.bump_last_updated(stream, session_id or "", newest)
        with self._index_lock:
            # The writer's notify may have ingested a file since the scan listed it.
            seen = _index_epoch.known_paths(
                self._index_db, "_ingested", [str(s.path) for s in group]
            )
            new = [s for s in group if str(s.path) not in seen]
            if not new:
                return
            self._index_db.register("_incoming", pa.concat_tables([s.rows for s in new]))
            self._index_db.register(
                "_group_ledger",
                pa.table(
                    {
                        "path": [str(s.path) for s in new],
                        "row_count": [s.rows.num_rows for s in new],
                    }
                ),
            )
            try:
                self._index_db.execute(
                    f"INSERT INTO channel_index ({self._INDEX_COLUMN_NAMES}) "
                    f"SELECT {self._INDEX_COLUMN_NAMES} FROM _incoming"
                )
                self._index_db.execute(
                    "INSERT OR IGNORE INTO _ingested (path, row_count) "
                    "SELECT path, row_count FROM _group_ledger"
                )
            finally:
                self._index_db.unregister("_incoming")
                self._index_db.unregister("_group_ledger")

    def ingest_segment(self, path: str | Path) -> None:
        """The writer's notify: a segment just closed. Fold it into the index at once
        and drop the live-overlay copies of its samples (the combined view never has
        a gap: a live row is deleted only once the index holds the same sample)."""
        if self._index_db is None:
            return
        arrow_file = Path(path)
        with self._index_lock:
            seen = _index_epoch.known_paths(self._index_db, "_ingested", [str(arrow_file)])
        if not seen and not self._ingest_segment(arrow_file):
            return
        self.trim_live()

    def trim_live(self) -> None:
        """Delete live-overlay rows the durable index already holds.

        Keyed on the sample identity (channel, wiring, session, sample_offset) — the same
        key the query dedups on — and bounded to the index rows no older than the
        oldest live row, so the cost follows the overlay, not the history.
        """
        if self._index_db is None:
            return
        self._flush_pending()  # buffered live rows count as overlay rows
        with self._index_lock:
            low = self._index_db.execute(
                "SELECT min(received_at) FROM live.channel_live"
            ).fetchone()
            if low is None or low[0] is None:
                return
            same_sample = " AND ".join(f"i.{c} = live.channel_live.{c}" for c in CHANNEL_SAMPLE_KEY)
            self._index_db.execute(
                "DELETE FROM live.channel_live WHERE EXISTS ("
                f"SELECT 1 FROM channel_index i WHERE {same_sample} AND i.received_at >= ?)",
                [low[0]],
            )

    def _scan_disk(self) -> None:
        """Catch-up scan for segments whose notify was lost (daemon down).

        Reads the date folders from the scan watermark (one day back) forward — or
        every folder once for an index with no watermark — and ingests the segments
        the ledger does not hold. The ledger is probed per path, never loaded whole.
        """
        if self._index_db is None:
            return
        with self._index_lock:
            watermark = _index_epoch.get_scan_watermark(self._index_db)
        folders, _full = _index_epoch.folders_to_scan(self._channels_dir, watermark)
        for folder in folders:
            files = sorted(folder.glob("*.arrow"))
            with self._index_lock:
                seen = _index_epoch.known_paths(
                    self._index_db, "_ingested", [str(f) for f in files]
                )
            self._ingest_segments([f for f in files if str(f) not in seen])
        self.trim_live()
        with self._index_lock:
            _index_epoch.bump_after_scan(self._index_db, folders)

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
                try:
                    self._scan_disk()
                except (duckdb.Error, OSError) as exc:
                    warnings.warn(f"Channel background scan failed: {exc}", stacklevel=2)

        self._scan_thread = threading.Thread(target=_loop, daemon=True, name="channels-scan")
        self._scan_thread.start()

    # ---- registry ----

    def absorb_descriptor(self, channel_id: str, schema: pa.Schema) -> ChannelDescriptor | None:
        """Populate the served descriptor map + registry from segment/stream metadata.

        Producers stamp the ``ChannelDescriptor`` as Arrow schema metadata on
        every segment; the daemon (which never calls ``write()``) reads it here
        so ``list_channel_info`` can serve it. Returns the parsed descriptor (or
        ``None`` if absent) so callers can reuse it without re-parsing.
        """
        desc = self._descriptor_of(schema)
        if desc is not None:
            self._absorb(desc)
        return desc

    @staticmethod
    def _descriptor_of(schema: pa.Schema) -> ChannelDescriptor | None:
        meta = (schema.metadata or {}).get(b"testerkit.channel_descriptor")
        return ChannelDescriptor.model_validate_json(meta) if meta else None

    def _absorb(self, desc: ChannelDescriptor) -> None:
        # Registry row is per (stream, session): establish it even when the
        # stream-keyed descriptor cache already holds another session's descriptor
        # (its last-write-wins would otherwise drop this session's version row).
        self._register_descriptor_row(desc)
        key = desc.stream_key
        if key not in self._descriptors:
            self._descriptors[key] = desc

    def _register_descriptor_row(self, desc: ChannelDescriptor) -> None:
        """Establish a (channel, session) registry version row (idempotent).

        Carries the per-session hostname/descriptor; ``last_updated`` starts NULL
        and is advanced by :meth:`bump_last_updated`. No-op off the indexed daemon.
        """
        if self._index_db is None:
            return
        with self._index_lock:
            self._index_db.execute(
                """
                INSERT INTO channel_registry
                    (channel_id, session_id, hostname, value_type, instrument_role,
                     instrument_resource_name, instrument_channel, uut_pin, site, unit,
                     first_seen, last_updated)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
                ON CONFLICT (
                    channel_id, instrument_role, instrument_channel, uut_pin, site, session_id
                )
                DO NOTHING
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
                    desc.site,
                    desc.unit,
                    desc.first_seen,
                ],
            )

    def bump_last_updated(self, key: StreamKey, session_id: str, ts: datetime | None) -> None:
        """Advance a registry row's ``last_updated`` to ``ts`` if newer (NULL-safe)."""
        if self._index_db is None or ts is None or not session_id:
            return
        with self._index_lock:
            self._index_db.execute(
                """
                UPDATE channel_registry
                SET last_updated = CASE
                    WHEN last_updated IS NULL OR ? > last_updated THEN ? ELSE last_updated END
                WHERE channel_id = ? AND instrument_role = ? AND instrument_channel = ?
                    AND uut_pin = ? AND site = ? AND session_id = ?
                """,
                [ts, ts, *key, session_id],
            )

    def query_registry(self) -> pa.Table:
        """All ``(hostname, channel, session)`` registry version rows.

        Daemon-side read of the derived registry (folds any newly-closed segments
        first). Off the indexed daemon this is empty.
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
        cls, channel_id: str, table: pa.Table, wiring: str
    ) -> list[dict[str, Any]]:
        """Convert a typed segment table to index rows (``value`` JSON-encoded).

        ``channel_id`` comes from the filename (segments don't store it);
        ``session_id`` from the row column. Scalar/array rows carry a
        ``value`` column; dict/struct rows fold their non-envelope columns
        back into one JSON object.
        """
        out: list[dict[str, Any]] = []
        for r in table.to_pylist():
            if "value" in r:
                payload = r["value"]
            else:
                payload = {k: v for k, v in r.items() if k not in cls._INDEX_ENVELOPE}
            out.append(
                {
                    "channel_id": channel_id,
                    "session_id": r.get("session_id"),
                    "received_at": r.get("received_at"),
                    "sampled_at": r.get("sampled_at"),
                    "source_method": r.get("source_method") or "",
                    "sample_interval": r.get("sample_interval"),
                    "value": encode_value(payload),
                    # Carry the segment's sample_offset into the index so a scanned row
                    # dedups against the same sample in the live overlay (else the
                    # runtime fold would double-count it with a null sample_offset).
                    "sample_offset": r.get("sample_offset", -1),
                    "wiring": wiring,
                }
            )
        return out

    def _insert_index_rows(
        self,
        rows: list[dict[str, Any]],
        table: str,
        *,
        ledger_path: str | None = None,
    ) -> None:
        """Insert index rows under the write lock (single writer).

        ``table`` is ``channel_index`` (durable, segment-scanned) or
        ``live.channel_live`` (ephemeral overlay). ``ledger_path``, when
        given, records the source segment in ``_ingested`` in the SAME
        transaction as the insert, so a crash can't half-record a segment.
        Column-explicit (not ``SELECT *``), like ``files/catalog.py``'s
        ``_UPSERT_SQL``, so a table carrying an orphaned column from an older
        code version still aligns by name instead of a positional
        column-count ``BinderException``.
        """
        if self._index_db is None:
            return
        if not rows:
            # An empty segment still needs its ledger mark so it isn't
            # re-read on every restart.
            if ledger_path is not None:
                with self._index_lock:
                    self._index_db.execute(
                        "INSERT OR IGNORE INTO _ingested (path, row_count) VALUES (?, 0)",
                        [ledger_path],
                    )
            return
        tbl = pa.Table.from_pylist(rows, schema=self._INDEX_ARROW_SCHEMA)
        with self._index_lock:
            self._index_db.register("_incoming", tbl)
            self._index_db.execute(
                f"INSERT INTO {table} ({self._INDEX_COLUMN_NAMES}) "
                f"SELECT {self._INDEX_COLUMN_NAMES} FROM _incoming"
            )
            self._index_db.unregister("_incoming")
            if ledger_path is not None:
                self._index_db.execute(
                    "INSERT OR IGNORE INTO _ingested (path, row_count) VALUES (?, ?)",
                    [ledger_path, len(rows)],
                )

    def insert_live_columnar(self, src_batch: pa.RecordBatch, wiring: str) -> None:
        """Columnar index insert for the scalar fast path: project the wire batch's
        columns straight into the index schema and INSERT…SELECT — no per-row
        dict build. The wire ``value`` (JSON utf8) is already the index encoding."""
        if self._index_db is None or src_batch.num_rows == 0:
            return
        idx = pa.record_batch(
            {
                name: (
                    pa.repeat(wiring, src_batch.num_rows).cast(pa.utf8())
                    if name == SAMPLE_WIRING_COL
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

    @staticmethod
    def _payload_and_interval(sample: ChannelSample) -> tuple[Any, float | None]:
        """Split an array sample's ``{value, sample_interval}`` envelope.

        ``_normalize_value`` folds arrays into ``{"value": [...],
        "sample_interval": dt}``, which is what rides on the live sample.
        Segments store the array in the ``value`` column with
        ``sample_interval`` alongside, so the index must too — otherwise a
        live-ingested array would encode differently from a disk-scanned one.
        """
        v = sample.value
        if (
            isinstance(v, dict)
            and set(v.keys()) == {"value", "sample_interval"}
            and isinstance(v.get("value"), list)
        ):
            return v["value"], v["sample_interval"]
        return v, sample.sample_interval

    def index_row(self, channel_id: str, sample: ChannelSample, wiring: str) -> dict[str, Any]:
        """Build one index row from a sample (``value`` JSON-encoded)."""
        payload, interval = self._payload_and_interval(sample)
        return {
            "channel_id": channel_id,
            "session_id": sample.session_id,
            "received_at": sample.received_at,
            "sampled_at": sample.sampled_at,
            "source_method": sample.source_method or "",
            "sample_interval": interval,
            "value": encode_value(payload),
            "sample_offset": sample.sample_offset,
            SAMPLE_WIRING_COL: wiring,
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
        """Move pending live rows into the index."""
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
        wiring: WiringFilter | None = None,
        keep_wiring: bool = False,
    ) -> pa.Table:
        """At-rest query served from the warm index (∪ pending buffer).

        ``wiring`` narrows a name to some of its streams (see :class:`WiringFilter`).
        ``keep_wiring`` keeps the per-row ``wiring`` tag column the dedup keys by; it
        is dropped otherwise.
        """
        self._flush_pending()
        cur = self._cursor()
        tags: list[str] | None = None
        if wiring is not None and not wiring.is_any:
            reg_sql = (
                "SELECT DISTINCT instrument_role, instrument_channel, uut_pin, site "
                "FROM channel_registry WHERE channel_id = ?"
            )
            reg_params: list[Any] = [channel_id]
            for col, val in wiring.to_query_params().items():
                reg_sql += f" AND {col} = ?"
                reg_params.append(val)
            wirings = cur.execute(reg_sql, reg_params).fetchall()
            tags = sorted({wiring_tag(r, c, p, st) or "" for r, c, p, st in wirings})
            if not tags:
                empty = cur.sql(
                    "SELECT received_at, sampled_at, value, source_method, "
                    "session_id, sample_interval, sample_offset"
                    f"{', ' + SAMPLE_WIRING_COL if keep_wiring else ''} FROM channel_index LIMIT 0"
                )
                return decode_value_column(empty.to_arrow_reader().read_all())
        # Union the durable index with the live overlay (same columns). A sample
        # lands in the overlay (push) and/or channel_index (segment scan), and the
        # runtime fold can put it in both (deduped at the call site below).
        sql = [
            "SELECT received_at, sampled_at, value, source_method, "
            f"session_id, sample_interval, sample_offset, {SAMPLE_WIRING_COL} FROM ("
            "SELECT * FROM channel_index UNION ALL SELECT * FROM live.channel_live"
            ") WHERE channel_id = ?"
        ]
        params: list[Any] = [channel_id]
        marks = ", ".join("?" for _ in tags) if tags is not None else ""
        if tags is not None:
            sql.append(f"AND {SAMPLE_WIRING_COL} IN ({marks})")
            params.extend(tags)
        if session_id:
            sql.append("AND left(session_id, 8) = left(?, 8)")
            params.append(session_id)
        start_utc = _to_utc(start)
        end_utc = _to_utc(end)
        if start_utc is not None:
            sql.append("AND received_at >= ?")
            params.append(start_utc)
        if end_utc is not None:
            sql.append("AND received_at <= ?")
            params.append(end_utc)
        if sample_offset is not None:
            sql.append("AND sample_offset = ?")
            params.append(sample_offset)
        if last_n is not None:
            # Newest rows first, bounded in SQL. The union can hold the same sample in
            # the overlay and the index; the dedup below collapses those, so fetch
            # ``last_n`` plus the overlay's rows for this channel (the most that can
            # collapse), then keep the last ``last_n``.
            overlay_sql = "SELECT count(*) FROM live.channel_live WHERE channel_id = ?"
            overlay_params: list[Any] = [channel_id]
            if tags is not None:
                overlay_sql += f" AND {SAMPLE_WIRING_COL} IN ({marks})"
                overlay_params.extend(tags)
            overlay = cur.execute(overlay_sql, overlay_params).fetchall()
            take = last_n + (int(overlay[0][0]) if overlay else 0)
            sql.append("ORDER BY received_at DESC LIMIT ?")
            params.append(take)
            inner = " ".join(sql)
            sql = [f"SELECT * FROM ({inner}) ORDER BY received_at"]
        else:
            sql.append("ORDER BY received_at")
        # The union above can place the same sample in both the overlay and the
        # segment scan; dedup_on_sample_offset collapses the overlap on the shared
        # CHANNEL_SAMPLE_KEY composite (docs/42 §3.2) — single-sourced with the
        # cloud's `windowed_series`.
        # The wiring tag rides along so the dedup can key by stream; it is returned
        # only to a reader that asked to key by stream itself (``keep_wiring``).
        table = dedup_on_sample_offset(
            cur.sql(" ".join(sql), params=params).to_arrow_reader().read_all()
        )
        if not keep_wiring:
            table = table.drop_columns([SAMPLE_WIRING_COL])

        if last_n is not None and table.num_rows > last_n:
            table = table.slice(table.num_rows - last_n)
        table = decode_value_column(table)
        if max_points is not None and table.num_rows > max_points:
            table = m4_table(table, max_points)
        return table
