"""DuckDB event index daemon.

Spawned as a detached process by ``DuckDBDaemonManager.acquire()``.
Maintains a persistent DuckDB index rebuilt incrementally from Arrow IPC
files. Clients push new events via ``do_put`` and query via ``do_get``.

Startup is O(new files since last run): the daemon opens its content-addressed
``_index.<fp>.duckdb`` (see "Derived-index versioning" below), signals ready
immediately, then ingests only files not yet recorded in the ``_ingested``
table via a background thread.

Usage: python -m testerkit.data._duckdb_daemon <events_dir>
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import json
import logging
import os
import sys
import threading
import time
import warnings
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import duckdb
import pyarrow as pa
import pyarrow.compute as pc

from testerkit.data import (
    _index_epoch,
    old_names,  # noqa: F401  (registers how 0.2 event files are read)
)
from testerkit.data._daemon_lifecycle import _installed_version
from testerkit.data._duckdb_flight_server import (
    BatchDisposition,
    DuckDBFlightServer,
    PutResult,
    shutdown_flight_server_in_daemon,
    start_flight_server_in_daemon,
)
from testerkit.data._events_prune import PRUNE_ACTION, event_file_order, run_prune_action
from testerkit.data._flight_query import CAUGHT_UP_ACTION, INGEST_FILES_ACTION
from testerkit.data._ipc_writer import read_ipc_batches
from testerkit.data._session_reaper import _GRACE_FLOOR, _LEASE_FLOOR, reap_abandoned_sessions
from testerkit.data.duckdb_manager import DuckDBDaemonManager
from testerkit.data.events import (
    EVENT_CATALOG_VERSION_KEY,
    KEEPS_RUN_OPEN,
    TYPED_PAYLOAD_COLUMNS,
    UNSAVED,
)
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

logger = logging.getLogger(__name__)

# Session-reaper cadence: a short bootstrap wait (let the ingest thread populate
# the table) then a periodic backstop. The daemon idles at 300s, so this fires a
# couple of times per daemon lifetime — most reaps happen on the NEXT spin.
_REAPER_BOOTSTRAP_DELAY = 5.0
_REAPER_INTERVAL = 60.0


def _json_is_derived(payload: str | None) -> bool:
    """True if an event's ``json`` payload is spine-derived (reaper close,
    materializer completion) — exempt from the terminal fence."""
    if not payload:
        return False
    try:
        return bool(json.loads(payload).get("derived"))
    except (ValueError, TypeError, AttributeError, RecursionError):
        return False


def _json_is_exempt(payload: str | None) -> bool:
    """True if an event's ``json`` payload is exempt from the terminal fence —
    ``derived`` (the daemon's own spine writes) OR ``replicated`` (already fenced
    at its source daemon, re-ingested via replication). Both are trusted,
    non-producer origin, not post-seal revival. One parse per row."""
    if not payload:
        return False
    try:
        obj = json.loads(payload)
        return bool(obj.get("derived")) or bool(obj.get("replicated"))
    except (ValueError, TypeError, AttributeError, RecursionError):
        return False


def _fence_post_seal(table: pa.Table, sealed: set[str]) -> tuple[pa.Table, list[str]]:
    """Drop post-seal PRODUCER writes — rows whose session is already sealed
    (has a ``SessionEnded``) and which are NOT exempt (``derived`` completions or
    ``replicated`` re-ingests ride through). Returns the kept table and the ``id``s
    of the rejected rows (for the do_put disposition ack). Cheap fast-path: returns
    the table untouched with no rejections unless some row actually targets a sealed
    session (only then is the ``json`` parsed and the ``id`` column read)."""
    if not sealed:
        return table, []
    sids = table.column("session_id").to_pylist()
    if not any(s in sealed for s in sids):
        return table, []
    jsons = table.column("json").to_pylist()
    keep = [not (s in sealed and not _json_is_exempt(j)) for s, j in zip(sids, jsons, strict=True)]
    if all(keep):
        return table, []
    ids = table.column("id").to_pylist()
    rejected_ids = [str(i) for i, k in zip(ids, keep, strict=True) if not k]
    return table.filter(keep), rejected_ids


# Columns to narrow an IPC-loaded Arrow table to before inserting. The
# IPC file's schema may be wider than what we INSERT — this narrows it to
# only the columns the daemon's events table cares about. The extra
# ``received_at`` column in the loaded table is carried but unreferenced
# (the daemon's ``now()`` overrides it on insert).
_EVENT_COLUMNS_FROM_IPC: list[str] = [
    "id",
    "event_type",
    "occurred_at",
    "received_at",
    "session_id",
    "run_id",
    "writer_key",
    "event_offset",
    "json",
    *TYPED_PAYLOAD_COLUMNS,
]

# ON CONFLICT DO NOTHING deduplicates events that arrived via do_put during
# the previous session and are now also present in the IPC files.
#
# Three columns answer three different questions:
#
# * ``occurred_at`` (in the JSON payload + top-level column) — client
#   wall-clock at event construction. The "when did this happen in the
#   source" answer for displays, analytics, time-bucket queries.
# * ``received_at`` — server-stamped via ``now()`` here. The trustworthy
#   "when did the daemon see it" answer for retention, staleness
#   detection, and any time-window operator query that can't trust
#   client clocks.
# * ``event_number`` — server-stamped via ``nextval('event_seq')`` here.
#   The "what commit-order did this land in" answer for the watcher's
#   cursor and replay ordering. Strictly monotonic with INSERT order
#   under the put-hook lock, so the ``event_number > last`` cursor never
#   advances past a row that hasn't yet been inserted. ``received_at``
#   was previously the cursor too, but ``now()`` (transaction-start
#   timestamp) has subtle wall-clock ordering issues across concurrent
#   put-hook batches even with the server lock, while ``nextval``
#   advances under the same lock as the INSERT and is bulletproof.
# Vectorized insert: register the Arrow batch as a view and
# ``INSERT ... SELECT`` it in ONE columnar statement. DuckDB is a
# columnar engine — row-by-row ``executemany`` against the VARCHAR
# primary-key index runs ~800x slower (measured 763 vs 617k rows/s on
# the same batch). ``received_at`` / ``event_number`` are server-stamped
# in the SELECT (now() + nextval); ``ON CONFLICT (id) DO NOTHING`` keeps
# re-ingest idempotent. Columns are referenced by name, so a wider IPC
# table (it also carries ``received_at``) is fine — the extra column is
# unreferenced. The typed payload columns trail the envelope; adding one
# is a single edit in ``events.py``.
_TYPED_COLS_SQL = ", ".join(TYPED_PAYLOAD_COLUMNS)
_INSERT_COLUMNS = (
    "id, event_type, occurred_at, received_at, event_number, "
    f"session_id, run_id, writer_key, event_offset, json, {_TYPED_COLS_SQL}"
)
_SELECT_EXPRS = (
    "id, event_type, occurred_at, now(), nextval('event_seq'), "
    f"session_id, run_id, writer_key, event_offset, json, {_TYPED_COLS_SQL}"
)


def _insert_sql(view: str) -> str:
    """Vectorized ``INSERT INTO events SELECT ... FROM <view>`` statement."""
    return (
        f"INSERT INTO events ({_INSERT_COLUMNS}) "
        f"SELECT {_SELECT_EXPRS} FROM {view} "
        "ON CONFLICT (id) DO NOTHING"
    )


def _insert_events(cur: duckdb.DuckDBPyConnection, table: pa.Table, *, attempts: int = 25) -> int:
    """Register ``table`` and insert it vectorized, retrying on conflicts.
    Returns the number of rows actually inserted (``ON CONFLICT (id) DO NOTHING``
    excludes already-present rows from the count), so the caller can report
    ``deduped = submitted - inserted``.

    Lock-free writes (the put-hook on a per-Flight-thread cursor and the
    ingest thread on its own cursor) append to ``events`` concurrently
    under DuckDB's MVCC; the loser of a concurrent commit raises
    ``TransactionException``. Retry is safe and idempotent — the INSERT
    is ``ON CONFLICT (id) DO NOTHING``, so re-running rows already
    committed by the prior attempt is a no-op (it only burns ``event_seq``
    values; gaps in ``event_number`` are fine — only monotonicity matters,
    not density). The view name carries the thread id so concurrent
    cursors never clobber each other's registration.
    """
    view = f"_ins_{threading.get_ident()}"
    sql = _insert_sql(view)
    for i in range(attempts):
        try:
            cur.register(view, table)
            try:
                row = cur.execute(sql).fetchone()
            finally:
                cur.unregister(view)
            return int(row[0]) if row else 0
        except duckdb.TransactionException:
            if i == attempts - 1:
                raise
            time.sleep(0.002 * (i + 1))
    raise AssertionError("unreachable: _insert_events retry loop exhausted")


_LOOKUP_CHUNK = 100


def _members(cur: duckdb.DuckDBPyConnection, sql: str, ids: list[str]) -> set[str]:
    """Run ``sql`` (one ``{ph}`` placeholder list) for ``ids`` in chunks and
    return the first column of every row. Literal IN-lists keep each lookup a
    primary-key / index probe, whatever the table's size."""
    found: set[str] = set()
    for i in range(0, len(ids), _LOOKUP_CHUNK):
        chunk = ids[i : i + _LOOKUP_CHUNK]
        rows = cur.execute(sql.format(ph=",".join("?" * len(chunk))), chunk).fetchall()
        found.update(str(r[0]) for r in rows)
    return found


def _sealed_among(cur: duckdb.DuckDBPyConnection, table: pa.Table) -> set[str]:
    """The sessions in ``table`` that already have a ``SessionEnded`` — a
    primary-key lookup per distinct session in the batch, never a set of every
    ended session."""
    ids = [s for s in pc.unique(table.column("session_id")).to_pylist() if s]  # type: ignore[attr-defined]  # pyarrow.compute stubs omit these
    if not ids:
        return set()
    return _members(cur, "SELECT session_id FROM sealed_sessions WHERE session_id IN ({ph})", ids)


def _will_of(payload: str | None) -> tuple[float, float, str]:
    """``(lease, grace, reason)`` from a ``SessionStarted`` json, floors when absent."""
    lease, grace, reason = _LEASE_FLOOR, _GRACE_FLOOR, "abandoned"
    if payload:
        try:
            obj = json.loads(payload)
        except (ValueError, TypeError, RecursionError):
            obj = {}
        if isinstance(obj, dict):
            with contextlib.suppress(TypeError, ValueError):
                lease = float(obj["idle_lease_seconds"]) if "idle_lease_seconds" in obj else lease
            with contextlib.suppress(TypeError, ValueError):
                grace = (
                    float(obj["abandon_grace_seconds"]) if "abandon_grace_seconds" in obj else grace
                )
            if obj.get("abandon_reason"):
                reason = str(obj["abandon_reason"])
    return lease, grace, reason


# What the latest ``run.materialized`` of each run says (``materializer``): the latest by the
# time it was written, so the order in which the marks are read makes no difference. Read with
# a pattern because the payload is stored as text.
_LATEST_MARKS = (
    "SELECT run_id, arg_max("
    'regexp_extract(json, \'"materializer":\\s*"([a-z]*)"\', 1), occurred_at) AS why '
    "FROM events WHERE event_type = 'run.materialized' AND run_id IS NOT NULL{where} "
    "GROUP BY run_id"
)
_OPEN_MARKS = ", ".join(f"'{why}'" for why in sorted(KEEPS_RUN_OPEN))


def _maintain_open_runs(
    cur: duckdb.DuckDBPyConnection, started: list[str], marked: list[str]
) -> None:
    """Keep ``unmaterialized_runs`` for the runs one batch started or marked. A run is open
    until a mark closes it, and an ``unsaved`` mark opens it again (a run saved as aborted
    whose real end could not be written)."""
    ids = sorted({*started, *marked})
    if not ids:
        return
    ph = ",".join("?" * len(ids))
    latest = dict(cur.execute(_LATEST_MARKS.format(where=f" AND run_id IN ({ph})"), ids).fetchall())
    new, seen = set(started), set(marked)
    opened = [
        [r]
        for r in ids
        if (r in new and latest.get(r, UNSAVED) in KEEPS_RUN_OPEN)
        or (r in seen and latest.get(r) == UNSAVED)
    ]
    _many(cur, "INSERT INTO unmaterialized_runs VALUES (?) ON CONFLICT DO NOTHING", opened)
    closed = [[r] for r in ids if r in latest and latest[r] not in KEEPS_RUN_OPEN]
    _many(cur, "DELETE FROM unmaterialized_runs WHERE run_id = ?", closed)


_REOPENED_KEY = "unsaved_runs_reopened"


def _reopen_unsaved_runs(conn: duckdb.DuckDBPyConnection, version: str) -> None:
    """Put back the runs an older version gave up on, once per installed version.

    Older versions closed a run whose file could not be written, so it was never tried again.
    Its events are still in the index: put it back among the open runs, so it is replayed."""
    if _index_epoch.read_index_meta(conn).get(_REOPENED_KEY) == version:
        return
    conn.execute(
        "INSERT INTO unmaterialized_runs SELECT run_id FROM "
        f"({_LATEST_MARKS.format(where='')}) WHERE why IN ({_OPEN_MARKS}) "
        "ON CONFLICT DO NOTHING"
    )
    conn.execute(
        "INSERT INTO _index_meta (key, value) VALUES (?, ?) "
        "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        [_REOPENED_KEY, version],
    )


def _many(cur: duckdb.DuckDBPyConnection, sql: str, rows: list[list[Any]]) -> None:
    """``executemany`` that tolerates an empty parameter list."""
    if rows:
        cur.executemany(sql, rows)


def _maintain_derived_state(cur: duckdb.DuckDBPyConnection, table: pa.Table) -> None:
    """Fold one inserted batch into ``open_sessions`` / ``sealed_sessions`` /
    ``unmaterialized_runs`` / ``open_prompts``. Cost follows the batch, never the history."""
    if table.num_rows == 0:
        return
    ets = table.column("event_type")

    def _ids(event_type: str, col: str) -> list[str]:
        sel = table.filter(pc.equal(ets, event_type)).column(col)  # type: ignore[attr-defined]  # pyarrow.compute stubs omit these
        return [s for s in pc.unique(sel).to_pylist() if s]  # type: ignore[attr-defined]  # pyarrow.compute stubs omit these

    ended = _ids("session.ended", "session_id")
    if ended:
        _many(
            cur,
            "INSERT INTO sealed_sessions VALUES (?) ON CONFLICT DO NOTHING",
            [[s] for s in ended],
        )
    started = table.filter(pc.equal(ets, "session.started")).select(  # type: ignore[attr-defined]  # pyarrow.compute stubs omit these
        ["session_id", "occurred_at", "json"]
    )
    if started.num_rows:
        sealed = _members(
            cur,
            "SELECT session_id FROM sealed_sessions WHERE session_id IN ({ph})",
            [s for s in pc.unique(started.column("session_id")).to_pylist() if s],  # type: ignore[attr-defined]  # pyarrow.compute stubs omit these
        )
        for sid, at, payload in zip(
            started.column("session_id").to_pylist(),
            started.column("occurred_at").to_pylist(),
            started.column("json").to_pylist(),
            strict=True,
        ):
            if not sid or sid in sealed:
                continue
            lease, grace, reason = _will_of(payload)
            cur.execute(
                "INSERT INTO open_sessions VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT (session_id) DO UPDATE SET lease=excluded.lease, "
                "grace=excluded.grace, reason=excluded.reason",
                [sid, lease, grace, reason, at],
            )
    latest = table.group_by("session_id").aggregate([("occurred_at", "max")])
    _many(
        cur,
        "UPDATE open_sessions SET last_event = greatest(last_event, ?) WHERE session_id = ?",
        [
            [at, sid]
            for sid, at in zip(
                latest.column("session_id").to_pylist(),
                latest.column("occurred_at_max").to_pylist(),
                strict=True,
            )
            if sid
        ],
    )
    if ended:
        _many(cur, "DELETE FROM open_sessions WHERE session_id = ?", [[s] for s in ended])

    _maintain_open_runs(cur, _ids("run.started", "run_id"), _ids("run.materialized", "run_id"))

    _maintain_open_prompts(cur, table)


def _maintain_open_prompts(cur: duckdb.DuckDBPyConnection, table: pa.Table) -> None:
    """Fold one batch into ``open_prompts``: add each ``prompt.opened`` that is not already
    answered or ended (judged against the whole log, so an out-of-order arrival is still
    right), then drop the prompts this batch answers or whose run / session it ends."""
    ets = table.column("event_type")

    def _rows(event_type: str, *cols: str) -> list[tuple[Any, ...]]:
        sel = table.filter(pc.equal(ets, event_type)).select(list(cols))  # type: ignore[attr-defined]  # pyarrow.compute stubs omit these
        return list(zip(*(sel.column(c).to_pylist() for c in cols), strict=True))

    opened = _rows("prompt.opened", "id", "prompt_id", "session_id", "run_id")
    if opened:
        prompt_ids = [d for _, d, _, _ in opened if d]
        run_ids = [r for _, _, _, r in opened if r]
        session_ids = [s for _, _, s, _ in opened if s]
        answered = _members(
            cur,
            "SELECT prompt_id FROM events WHERE event_type = 'prompt.answered' "
            "AND prompt_id IN ({ph})",
            prompt_ids,
        )
        run_ended = _members(
            cur,
            "SELECT run_id FROM events WHERE event_type = 'run.ended' AND run_id IN ({ph})",
            run_ids,
        )
        session_ended = _members(
            cur,
            "SELECT session_id FROM events WHERE event_type = 'session.ended' "
            "AND session_id IN ({ph})",
            session_ids,
        )
        _many(
            cur,
            "INSERT INTO open_prompts VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING",
            [
                [i, d, s, r]
                for i, d, s, r in opened
                if d not in answered and r not in run_ended and s not in session_ended
            ],
        )
    _many(
        cur,
        "DELETE FROM open_prompts WHERE prompt_id = ?",
        [[d] for (d,) in _rows("prompt.answered", "prompt_id") if d],
    )
    _many(
        cur,
        "DELETE FROM open_prompts WHERE run_id = ?",
        [[r] for (r,) in _rows("run.ended", "run_id") if r],
    )
    _many(
        cur,
        "DELETE FROM open_prompts WHERE session_id = ?",
        [[x] for (x,) in _rows("session.ended", "session_id") if x],
    )


def _apply_batch(cur: duckdb.DuckDBPyConnection, table: pa.Table) -> int:
    """Insert ``table`` into ``events`` and fold it into the derived state.
    Returns the number of rows actually inserted."""
    inserted = _insert_events(cur, table)
    for i in range(25):
        try:
            _maintain_derived_state(cur, table)
            break
        except (duckdb.TransactionException, duckdb.ConstraintException):
            # Two writers end one session at once: each folds the same
            # ``sealed_sessions`` key, and ``ON CONFLICT DO NOTHING`` does not cover a key the
            # other cursor has not committed yet. The retry sees it committed. Without the
            # retry the batch's fan-out is lost and the run never materializes.
            if i == 24:
                raise
            time.sleep(0.002 * (i + 1))
    return inserted


# ── Schema management ────────────────────────────────────────────────


# ── Derived-index versioning (#64 — parity with the runs daemon) ────
#
# See docs/_internal/explorations/derived-index-versioning.md §3 and the
# widened-fingerprint rationale in ``_runs_duckdb_daemon._projection_
# fingerprint``. Events is the same pattern, folding in BOTH schema
# coordinates it dispatches (``SchemaStore.EVENTS_ENVELOPE`` — the IPC
# envelope shape — and ``SchemaStore.EVENT_CATALOG`` — the event-payload
# catalog) so an adapter/whitelist change on either coordinate forks the
# fingerprint even when ``_ensure_schema``'s DDL is untouched.


def _shape_ddl_prefixes() -> tuple[str, ...]:
    return (
        "CREATE TABLE",
        "CREATE OR REPLACE VIEW",
        "ALTER TABLE",
        "CREATE INDEX",
        "CREATE TYPE",
        "CREATE SEQUENCE",
    )


def _projection_fingerprint() -> str:
    """Deterministic content-address of the events daemon's full read-path.

    A recording proxy captures every ``execute()`` SQL as :func:`_ensure_schema`
    builds the schema on a throwaway ``:memory:`` DB, so the DDL half of the
    hash cannot drift from the real schema. Only shape-defining DDL (table /
    view / alter / index / type / sequence) is hashed, whitespace-normalized.

    Widened beyond DDL (mirroring the runs daemon, #53 P1) to fold in the
    registered adapter-registry keys + schema whitelist for BOTH of events'
    schema coordinates — ``EVENTS_ENVELOPE`` (the IPC envelope) and
    ``EVENT_CATALOG`` (the event-payload catalog) — each sorted, so the hash
    is order-independent and forks on any read-semantics change on either
    axis, not just a DDL edit.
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
        _ensure_schema(_Recorder(scratch))  # type: ignore[arg-type]
    finally:
        scratch.close()

    prefixes = _shape_ddl_prefixes()
    ddl = [norm for sql in recorded if (norm := " ".join(sql.split())).upper().startswith(prefixes)]
    envelope_adapters = sorted(_ADAPTERS[SchemaStore.EVENTS_ENVELOPE])
    envelope_whitelist = sorted(KNOWN_SCHEMA_VERSIONS[SchemaStore.EVENTS_ENVELOPE])
    catalog_adapters = sorted(_ADAPTERS[SchemaStore.EVENT_CATALOG])
    catalog_whitelist = sorted(KNOWN_SCHEMA_VERSIONS[SchemaStore.EVENT_CATALOG])
    payload = "\n".join(
        [
            "--ddl--",
            *ddl,
            "--envelope-adapters--",
            *envelope_adapters,
            "--envelope-whitelist--",
            *envelope_whitelist,
            "--catalog-adapters--",
            *catalog_adapters,
            "--catalog-whitelist--",
            *catalog_whitelist,
        ]
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def _current_provenance() -> tuple[str, str, str]:
    """The ``(testerkit_version, schema_version, projection_fingerprint)`` a
    fresh build of this code would stamp.

    ``schema_version`` renders BOTH of events' independently-versioned
    coordinates (the fingerprint already gates on both; this is display/
    debug provenance only, see ``_index_epoch.stamp_index_meta``).
    """
    return (
        _installed_version(),
        f"envelope={CURRENT_SCHEMA_VERSION[SchemaStore.EVENTS_ENVELOPE]};"
        f"catalog={CURRENT_SCHEMA_VERSION[SchemaStore.EVENT_CATALOG]}",
        _projection_fingerprint(),
    )


def _stamp_index_meta(conn: duckdb.DuckDBPyConnection) -> None:
    """Write this build's provenance into ``_index_meta`` and mark it complete.

    Thin events-specific wrapper (#64) around the store-agnostic
    :func:`testerkit.data._index_epoch.stamp_index_meta` — supplies this
    daemon's own ``(testerkit_version, schema_version, fingerprint)`` triple via
    :func:`_current_provenance`.
    """
    testerkit_version, schema_version, fingerprint = _current_provenance()
    _index_epoch.stamp_index_meta(
        conn,
        testerkit_version=testerkit_version,
        schema_version=schema_version,
        fingerprint=fingerprint,
    )


# New events indexes use DuckDB's newer storage format so the ``json`` column can be
# zstd-compressed (``_ensure_schema``); the older format ignores the column option.
_INDEX_CONFIG: dict[str, Any] = {"storage_compatibility_version": "v1.2.0"}


def _open_index(index_path: Path) -> tuple[duckdb.DuckDBPyConnection, bool]:
    """Open the content-addressed derived index at *index_path* (named
    ``_index.<fp>.duckdb`` by the caller, see :func:`_index_epoch.index_file_name`)
    and ensure its schema is current.

    Thin events-specific wrapper (#64) around the store-agnostic
    :func:`testerkit.data._index_epoch.open_index`, injecting this daemon's own
    :func:`_ensure_schema`, :func:`_stamp_index_meta`, and the shared
    :func:`_index_epoch.index_file_is_the_cause`. See the shared function's
    docstring for the full two-path self-heal rationale (unreadable file vs.
    build-incomplete). Events has no cascade-delete sweep race to guard here
    (unlike runs' SATB freeze) — its ``_ingest_ipc_files`` only adds rows,
    never prunes gone files.
    """
    return _index_epoch.open_index(
        index_path,
        ensure_schema=_ensure_schema,
        stamp_meta=_stamp_index_meta,
        index_file_is_the_cause=_index_epoch.index_file_is_the_cause,
        extra_config=_INDEX_CONFIG,
    )


def _ensure_schema(conn: duckdb.DuckDBPyConnection) -> None:
    """Idempotently align the on-disk schema with the code.

    Critical: ``ORDER BY received_at DESC LIMIT N`` (the latest-N
    pattern the events page uses) is a full table scan + sort
    without an index on ``received_at``. With ~millions of rows /
    ~GB of data, that's ~10s per query — exactly the page-load
    pain operators hit.
    """
    conn.execute("""
        CREATE TABLE IF NOT EXISTS events (
            id VARCHAR PRIMARY KEY,
            event_type VARCHAR NOT NULL,
            event_number BIGINT,
            occurred_at TIMESTAMPTZ NOT NULL,
            received_at TIMESTAMPTZ,
            session_id VARCHAR,
            run_id VARCHAR,
            writer_key VARCHAR,
            event_offset BIGINT,
            json VARCHAR USING COMPRESSION zstd
        )
    """)
    for col, sql_type in _EVENTS_COLUMNS:
        conn.execute(f"ALTER TABLE events ADD COLUMN IF NOT EXISTS {col} {sql_type}")
    # Monotonic insert-order sequence. The watcher streams by
    # ``event_number > last`` which is bulletproof against the
    # wall-clock races that ``received_at >=`` had: ``received_at`` is
    # stamped via ``now()`` at transaction start, but multiple
    # concurrent put-hook batches could (in observed traces) finish
    # out of order vs. their stamped time. ``nextval()`` advances
    # under the same lock as the INSERT, so event_number is strictly
    # monotonic with commit order.
    conn.execute("CREATE SEQUENCE IF NOT EXISTS event_seq START 1")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS _ingested (
            path VARCHAR PRIMARY KEY,
            mtime DOUBLE NOT NULL,
            size BIGINT NOT NULL,
            row_count BIGINT NOT NULL DEFAULT 0,
            status VARCHAR NOT NULL DEFAULT 'ok',
            error VARCHAR,
            last_attempt TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    # Derived state maintained at write time (``_maintain_derived_state``) so the
    # reaper, the terminal fence and the unmaterialised-run replay each read a
    # set bounded by what is OPEN, not by all history:
    #   open_sessions       — started, not yet ended (lease/grace/reason = the will,
    #                         last_event = newest event). The reaper's only input.
    #   sealed_sessions     — a SessionEnded landed; PK lookup is the fence check.
    #   unmaterialized_runs — RunStarted seen, no RunMaterialized yet.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS open_sessions (
            session_id VARCHAR PRIMARY KEY,
            lease DOUBLE NOT NULL,
            grace DOUBLE NOT NULL,
            reason VARCHAR NOT NULL,
            last_event TIMESTAMPTZ NOT NULL
        )
    """)
    conn.execute("CREATE TABLE IF NOT EXISTS sealed_sessions (session_id VARCHAR PRIMARY KEY)")
    conn.execute("CREATE TABLE IF NOT EXISTS unmaterialized_runs (run_id VARCHAR PRIMARY KEY)")
    #   open_prompts        — a prompt.opened with no prompt.answered, whose run and
    #                         session have not ended. ``id`` is the opened event's id.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS open_prompts (
            id VARCHAR PRIMARY KEY,
            prompt_id VARCHAR,
            session_id VARCHAR,
            run_id VARCHAR
        )
    """)


# Columns that should exist on ``events`` regardless of when the
# on-disk DB was created. Drives ``ALTER TABLE ADD COLUMN IF NOT
# EXISTS`` for upgrade migration; ``CREATE TABLE IF NOT EXISTS``
# above covers the fresh case. Adding a typed payload column is a
# single edit in ``events.TYPED_PAYLOAD_COLUMNS`` — it flows through
# both the IPC schema and this migration list automatically.
_EVENTS_COLUMNS: tuple[tuple[str, str], ...] = (
    ("id", "VARCHAR"),
    ("event_type", "VARCHAR"),
    ("occurred_at", "TIMESTAMPTZ"),
    ("received_at", "TIMESTAMPTZ"),
    ("event_number", "BIGINT"),
    ("session_id", "VARCHAR"),
    ("run_id", "VARCHAR"),
    ("writer_key", "VARCHAR"),
    ("event_offset", "BIGINT"),
    ("json", "VARCHAR"),
    *((col, "VARCHAR") for col in TYPED_PAYLOAD_COLUMNS),
)


# ── Background ingest ────────────────────────────────────────────────


def _ingest_ipc_files(
    conn: duckdb.DuckDBPyConnection,
    events_dir: Path,
    lock: threading.Lock,
) -> None:
    """Background thread: catch up the events index from the scan watermark.

    Ingests new/changed IPC files from the watermark's date folder (one day back)
    and everything newer — or every folder once for an index with no watermark (a
    fresh/rebuilt epoch). Live writes reach the index through the put hook, so
    this is the catch-up for events written while no daemon ran; a file dropped
    into an older folder waits for the explicit rebuild. The ledger is probed per
    path, never loaded whole.

    Uses the daemon's main DuckDB connection — protected by ``lock`` —
    for the same reason the runs daemon does: a single connection +
    single lock eliminates the catalog-lock deadlock that two-connection
    ingest exposes under GIL contention. Per-file ingest releases the
    lock between files so Flight queries can interleave.

    File-ingest applies the SAME terminal fence as the live put-hook (#63
    parity), looked up in the index's ``sealed_sessions``, so a post-seal
    producer revival that reached an IPC file is not resurrected on a later
    re-derive; each ``session.ended`` it ingests seals its session.
    """
    with lock:
        watermark = _index_epoch.get_scan_watermark(conn)
    folders, _full = _index_epoch.folders_to_scan(events_dir, watermark)
    # Replicated segments land in a non-date folder; always include it.
    replicated = events_dir / "_replicated"
    scan = [*folders, replicated] if replicated.is_dir() else folders
    for folder in scan:
        entries: dict[str, os.stat_result] = {}
        for fpath in sorted(folder.glob("*.arrow"), key=event_file_order):
            try:
                entries[str(fpath)] = fpath.stat()
            except OSError:
                continue
        with lock:
            known = _index_epoch.ledger_rows(conn, "_ingested", list(entries), "mtime, size")
        new = [
            (Path(path_str), stat)
            for path_str, stat in entries.items()
            if known.get(path_str) != (stat.st_mtime, stat.st_size)
        ]
        _ingest_new_files(conn, new, lock)
    with lock:
        _index_epoch.bump_after_scan(conn, folders)


@dataclass(frozen=True)
class _EventFile:
    """One IPC file read and accepted for ingest."""

    path: Path
    stat: os.stat_result
    table: pa.Table


# A group is one insert plus one ledger write, whatever it holds. The row cap keeps
# a group's rows in one DuckDB row group, so they are numbered in file order.
_GROUP_FILES = 500
_GROUP_ROWS = 50_000


def _ingest_new_files(
    conn: duckdb.DuckDBPyConnection,
    files: list[tuple[Path, os.stat_result]],
    lock: threading.Lock,
) -> None:
    """Ingest ``files`` in order, in groups, with the result of one at a time.

    The terminal fence looks a file's sessions up before the file lands, so a group
    closes before any file whose session an earlier file in it ended. A group that
    fails is ingested again file by file, which leaves the fault on its own file.
    """
    group: list[_EventFile] = []
    rows = 0
    ended: set[str] = set()

    def _flush() -> None:
        nonlocal rows
        if not group:
            return
        try:
            with lock:
                _ingest_group(conn, group)
        except Exception:  # noqa: BLE001 — the file-by-file pass names the bad file
            for f in group:
                try:
                    with lock:
                        _ingest_one_file(conn, f.path, f.stat)
                except Exception as exc:  # noqa: BLE001
                    warnings.warn(f"Ingest skipped {f.path}: {exc}", stacklevel=2)
        group.clear()
        ended.clear()
        rows = 0

    for fpath, stat in files:
        try:
            with lock:
                table = _read_event_file(conn, fpath, stat)
            if table is None:
                continue
            sessions = table.column("session_id").to_pylist()
            types = table.column("event_type").to_pylist()
        except Exception as exc:  # noqa: BLE001
            warnings.warn(f"Ingest skipped {fpath}: {exc}", stacklevel=2)
            continue
        if (
            len(group) >= _GROUP_FILES
            or rows + table.num_rows > _GROUP_ROWS
            or not ended.isdisjoint(sessions)
        ):
            _flush()
        group.append(_EventFile(fpath, stat, table))
        rows += table.num_rows
        ended.update(
            s for s, kind in zip(sessions, types, strict=True) if kind == "session.ended" and s
        )
    _flush()


def _ingest_group(conn: duckdb.DuckDBPyConnection, group: list[_EventFile]) -> None:
    """Fence, insert and ledger ``group`` as one batch. Raises with nothing ledgered."""
    sealed = _sealed_among(conn, pa.concat_tables([f.table.select(["session_id"]) for f in group]))
    kept = [_fence_file(f.table, sealed, f.path) for f in group]
    table = pa.concat_tables(kept).combine_chunks()
    if table.num_rows:
        _apply_batch(conn, table)
    ledger = pa.table(
        {
            "path": [str(f.path) for f in group],
            "mtime": [f.stat.st_mtime for f in group],
            "size": [f.stat.st_size for f in group],
            "row_count": [t.num_rows for t in kept],
        }
    )
    conn.register("_group_ledger", ledger)
    try:
        conn.execute(
            "INSERT INTO _ingested (path, mtime, size, row_count, status, error, last_attempt) "
            "SELECT path, mtime, size, row_count, 'ok', NULL, now() FROM _group_ledger "
            f"{_LEDGER_UPSERT}"
        )
    finally:
        conn.unregister("_group_ledger")


_LEDGER_UPSERT = (
    "ON CONFLICT (path) DO UPDATE SET "
    "mtime=excluded.mtime, size=excluded.size, row_count=excluded.row_count, "
    "status=excluded.status, error=excluded.error, last_attempt=now()"
)


def _mark_file(
    conn: duckdb.DuckDBPyConnection,
    fpath: Path,
    stat: os.stat_result,
    status: str,
    error: str | None = None,
    row_count: int = 0,
) -> None:
    """Record one file's ingest status in ``_ingested``."""
    conn.execute(
        "INSERT INTO _ingested (path, mtime, size, row_count, status, error, last_attempt) "
        f"VALUES (?, ?, ?, ?, ?, ?, now()) {_LEDGER_UPSERT}",
        [str(fpath), stat.st_mtime, stat.st_size, row_count, status, error],
    )


def _fence_file(table: pa.Table, sealed: set[str], fpath: Path) -> pa.Table:
    """Terminal fence — identical to the live put-hook (#63 parity): drop post-seal
    producer revival that reached this file, so a re-derive can't resurrect it."""
    kept, rejected_ids = _fence_post_seal(table, sealed)
    if rejected_ids:
        logger.info(
            "Terminal fence rejected %d post-seal event(s) on ingest of %s",
            len(rejected_ids),
            fpath.name,
        )
    return kept


def _read_event_file(
    conn: duckdb.DuckDBPyConnection, fpath: Path, stat: os.stat_result
) -> pa.Table | None:
    """The events of one IPC file, or ``None`` when it is refused — quarantined in
    ``_ingested``, or left unledgered for a newer daemon."""

    def _mark(status: str, error: str) -> None:
        _mark_file(conn, fpath, stat, status, error)

    table = read_ipc_batches(fpath)
    if table is None:
        warnings.warn(f"Skipping unreadable IPC file: {fpath.name}", stacklevel=2)
        _mark("quarantined", "no valid batches")
        return None

    # Whitelist-dispatch both of events' coordinates (§1/§3) before ingest. Read
    # the stamps off the file's schema metadata (present on the table returned by
    # read_ipc_batches, before the column-select below drops it). Unknown/absent
    # versions quarantine, keeping the ingest thread alive.
    try:
        meta = table.schema.metadata
        adapt = dispatch(SchemaStore.EVENTS_ENVELOPE, stamp_from_arrow_metadata(meta))
        dispatch(
            SchemaStore.EVENT_CATALOG,
            stamp_from_arrow_metadata(meta, key=EVENT_CATALOG_VERSION_KEY),
        )
    except SchemaVersionRefused as exc:
        report_schema_refusal(exc, fpath.name)
        if exc.deferrable:
            # Newer than this daemon — leave UNLEDGERED so the next (newer) daemon
            # re-reads and ingests it, instead of a permanent skip (#43).
            return None
        _mark("quarantined", str(exc))
        return None

    try:
        return adapt(table).select(_EVENT_COLUMNS_FROM_IPC)
    except (KeyError, ValueError, pa.ArrowInvalid) as exc:
        warnings.warn(f"Skipping bad schema in {fpath.name}: {exc}", stacklevel=2)
        _mark("quarantined", str(exc))
        return None


def _ingest_one_file(
    conn: duckdb.DuckDBPyConnection,
    fpath: Path,
    stat: os.stat_result,
) -> None:
    """Ingest a single IPC file. Records status in _ingested. Applies the SAME
    terminal fence as the live put-hook (#63 parity) and seals the session of any
    ``session.ended`` it ingests, via the index's derived state."""
    table = _read_event_file(conn, fpath, stat)
    if table is None:
        return
    rows = table.num_rows
    table = _fence_file(table, _sealed_among(conn, table), fpath)
    if rows and table.num_rows == 0:
        _mark_file(conn, fpath, stat, "ok")
        return

    try:
        _apply_batch(conn, table)
        _mark_file(conn, fpath, stat, "ok", row_count=table.num_rows)
    except (duckdb.Error, UnicodeDecodeError, pa.ArrowException, ValueError) as exc:
        # ``UnicodeDecodeError`` happens when an IPC file has a torn /
        # partial string buffer (mid-write crash, FS bit-flip).
        # ``pa.ArrowException`` covers other arrow decode failures.
        # Quarantining keeps the ingest thread alive — a single bad
        # file can otherwise stop ALL future event ingestion (was
        # observed in pytest suite runs: events daemon's ingest
        # thread died on first 0xff byte, runs daemon's subscriber
        # then saw zero new events for the rest of the session).
        warnings.warn(f"Skipping bad data in {fpath.name}: {exc}", stacklevel=2)
        _mark_file(conn, fpath, stat, "quarantined", str(exc))


def _ingest_named_files(
    cur: duckdb.DuckDBPyConnection, paths: list[Path]
) -> tuple[bool, pa.Table | None]:
    """Read the event files at *paths* into the index, as the catch-up does.

    Returns whether every one of them has now been read (rows the terminal fence drops count
    as read), and the rows this added to the index, for the live subscribers.
    """
    files: list[tuple[Path, os.stat_result]] = []
    ids: list[str] = []
    for path in paths:
        try:
            files.append((path, path.stat()))
        except FileNotFoundError:
            continue
        table = read_ipc_batches(path)
        if table is not None and "id" in table.column_names:
            ids.extend(table.column("id").to_pylist())
    cur.register("_named_ids", pa.table({"id": pa.array(ids, pa.string())}))
    missing = cur.sql(
        "SELECT id FROM _named_ids WHERE id NOT IN (SELECT id FROM events)"
    ).to_arrow_table()
    cur.unregister("_named_ids")
    _ingest_new_files(cur, files, threading.Lock())
    cur.register("_named_ids", missing)
    added = cur.sql(
        "SELECT e.* FROM events e WHERE e.id IN (SELECT id FROM _named_ids) ORDER BY e.event_number"
    ).to_arrow_table()
    cur.unregister("_named_ids")
    ledger = _index_epoch.ledger_rows(cur, "_ingested", [str(p) for p, _ in files], "mtime, size")
    read = all(ledger.get(str(p)) == (stat.st_mtime, stat.st_size) for p, stat in files)
    return read, added if added.num_rows else None


def _read_event_files(
    server: DuckDBFlightServer, cur: duckdb.DuckDBPyConnection, paths: list[Path]
) -> bool:
    """:func:`_ingest_named_files`, sending the rows it added to the live subscribers."""
    read, added = _ingest_named_files(cur, paths)
    if added is not None:
        server._publish("events", added)
    return read


def _read_session_files(
    server: DuckDBFlightServer, cur: duckdb.DuckDBPyConnection, events_dir: Path, session_id: str
) -> bool:
    """:func:`_read_event_files` for every event file of one session."""
    return _read_event_files(server, cur, sorted(events_dir.glob(f"*/{session_id}-*.arrow")))


_INDEX_ID_KEY = "index_id"


def _index_id(conn: duckdb.DuckDBPyConnection) -> str:
    """This index's own id, made with it. A new index numbers its events from 1 again, so a
    subscriber that sees another id must not go on from its old position."""
    conn.execute(
        "INSERT INTO _index_meta (key, value) VALUES (?, ?) ON CONFLICT (key) DO NOTHING",
        [_INDEX_ID_KEY, uuid4().hex],
    )
    return _index_epoch.read_index_meta(conn)[_INDEX_ID_KEY]


def _reap_when_read(
    server: DuckDBFlightServer,
    cur: duckdb.DuckDBPyConnection,
    events_dir: Path,
    caught_up: threading.Event,
) -> None:
    """End the abandoned sessions, once every event file is read: until then a session or
    its run can look abandoned only because its end is not in the index yet."""
    if not caught_up.is_set():
        return
    reap_abandoned_sessions(
        cur,
        events_dir,
        now=datetime.now(UTC),
        read_session=functools.partial(_read_session_files, server, cur, events_dir),
    )


def _catch_up(
    server: DuckDBFlightServer,
    cur: duckdb.DuckDBPyConnection,
    events_dir: Path,
    caught_up: threading.Event,
) -> None:
    """:func:`_ingest_ipc_files`, sending what it added about the open runs to the live
    subscribers: a runs service that attached before this ended has not seen it.

    Only the runs still open are sent (a finished one would be saved again), with their
    ``run.materialized`` last. Sets *caught_up* when done."""
    last = cur.execute("SELECT MAX(event_number) FROM events").fetchone()
    _ingest_ipc_files(cur, events_dir, threading.Lock())
    added = cur.sql(
        "SELECT * FROM events WHERE event_number > ? "
        "AND run_id IN (SELECT run_id FROM unmaterialized_runs) "
        "ORDER BY event_type = 'run.materialized', writer_key, event_offset",
        params=[(last[0] if last else None) or 0],
    ).to_arrow_table()
    if added.num_rows:
        server._publish("events", added)
    caught_up.set()


# ── Daemon entry point ───────────────────────────────────────────────


def daemon_run(events_dir: Path) -> None:
    """Entry point for the events daemon process. Blocks until idle timeout.

    Ready-ordering: signal ready BEFORE background ingest. Events are
    write-heavy and callers emit new events immediately — blocking on
    a historical replay of potentially hundreds of IPC files would
    blow the 10 s spawn deadline. The runs daemon inverts this on a
    fresh/rebuild start because its first query is typically
    ``list_runs()``, which needs the index populated.
    """
    mgr = DuckDBDaemonManager(events_dir)

    fingerprint = _projection_fingerprint()
    index_path = events_dir / _index_epoch.index_file_name(fingerprint)
    conn, _ = _open_index(index_path)
    _index_epoch.stamp_epochs_ledger(events_dir, fingerprint, _installed_version())
    _reopen_unsaved_runs(conn, _installed_version())
    index_id = _index_id(conn)

    # Fully lock-free (``parallel=True``): reads AND writes run on
    # per-thread cursors under DuckDB MVCC, no Python mutex. Events
    # qualify because one batch = one atomic ``executemany`` (invariants
    # rule E1) — there is no multi-statement unit to protect. Concurrent
    # appends from sibling cursors are reconciled by ``_insert_events``'s
    # ``TransactionException`` retry.
    srv_cell: dict[str, DuckDBFlightServer] = {}
    caught_up = threading.Event()  # the event files on disk are in the index
    _put_tls = threading.local()

    def _events_cursor() -> duckdb.DuckDBPyConnection:
        # One write cursor per Flight handler thread, reused across calls.
        cur = getattr(_put_tls, "cur", None)
        if cur is None:
            cur = conn.cursor()
            _put_tls.cur = cur
        return cur

    def _events_put_hook(table: pa.Table) -> PutResult:
        # Vectorized register + INSERT ... SELECT (columnar, ~800x faster
        # than the old row-by-row executemany; no large-string segfault in
        # DuckDB >= 1.5). Returns the fan-out rows (or None) plus a per-batch
        # disposition for the do_put ack (a replication client advances its
        # cursor on inserted/deduped only, never on the fence-rejected ids).
        cur = _events_cursor()
        # Terminal fence: reject post-seal producer writes (revival) before they
        # land. Fast-path returns the table untouched unless a row targets a
        # sealed session; the check is a primary-key lookup per session in the batch.
        rejected_ids: list[str] = []
        sealed = _sealed_among(cur, table)
        if sealed:
            table, rejected_ids = _fence_post_seal(table, sealed)
            if rejected_ids:
                logger.info("Terminal fence rejected %d post-seal event(s)", len(rejected_ids))
            if table.num_rows == 0:
                return PutResult(None, BatchDisposition(rejected_ids=rejected_ids))
        inserted = _apply_batch(cur, table)
        disposition = BatchDisposition(
            inserted=inserted,
            deduped=table.num_rows - inserted,
            rejected_ids=rejected_ids,
        )
        srv = srv_cell.get("s")
        if srv is None or not srv.has_subscribers("events"):
            return PutResult(None, disposition)
        # A live subscriber is attached: fan out exactly THIS batch's rows
        # (selected by id, robust against concurrent writers on sibling
        # cursors) stamped with their server-side event_number, so push is
        # gap-free and the client's reconnect cursor advances.
        view = f"_pub_ids_{threading.get_ident()}"
        cur.register(view, table.select(["id"]))
        canonical = cur.sql(
            f"SELECT e.* FROM events e WHERE e.id IN (SELECT id FROM {view}) "
            "ORDER BY e.event_number"
        ).to_arrow_table()
        cur.unregister(view)
        return PutResult(canonical, disposition)

    def _register_events_sub(server: DuckDBFlightServer) -> None:
        # Enable lossless push: a __SUBSCRIBE__ stream replays every events
        # row past the caller's event_number cursor, then streams live rows
        # (handed in by _events_put_hook). Schema = the events table.
        # Registered via extra_setup so the subscribe surface is live BEFORE
        # the daemon accepts connections — a subscriber that connects the
        # instant it's ready must not race the registration.
        sub_schema = conn.sql("SELECT * FROM events LIMIT 0").to_arrow_table().schema
        server.register_subscribe_schema(
            "events",
            sub_schema,
            replay_sql="SELECT * FROM events WHERE event_number > {cursor} ORDER BY event_number",
        )
        # ``testerkit data prune`` asks this daemon to drop the pruned sessions' rows.
        server.register_action(PRUNE_ACTION, lambda body: run_prune_action(_events_cursor(), body))

        # The runs daemon's orphan sweep has a dead process's files read before it ends a run.
        def _ingest_action(body: bytes) -> bytes:
            paths = [Path(p) for p in json.loads(body)]
            read = _read_event_files(server, _events_cursor(), paths)
            return json.dumps({"read": read}).encode()

        server.register_action(INGEST_FILES_ACTION, _ingest_action)
        server.register_action(
            CAUGHT_UP_ACTION,
            lambda _body: json.dumps({"caught_up": caught_up.is_set(), "index": index_id}).encode(),
        )

    server, port_file, _location = start_flight_server_in_daemon(
        mgr=mgr,
        daemon_dir=events_dir,
        db_name="events",
        conn=conn,
        put_hook=_events_put_hook,
        port_file_name="_duckdb_flight_port",
        thread_name="duckdb-flight",
        extra_setup=_register_events_sub,
        parallel=True,
    )
    srv_cell["s"] = server

    # Ingest IPC files that aren't yet in the index via a background
    # thread on its OWN cursor (concurrent with the put-hook cursors;
    # _insert_events retry reconciles append conflicts). The lock is a
    # private, uncontended guard for ingest's own sequential ops.
    threading.Thread(
        target=_catch_up,
        args=(server, conn.cursor(), events_dir, caught_up),
        daemon=True,
        name="duckdb-ingest",
    ).start()

    # Session reaper — ends a session whose processes died without ending it.
    # Stateless: re-derives from the durable table and the member locks every
    # iteration, so a daemon spin (incl. this startup) catches sessions abandoned
    # while no daemon ran.
    _reap = functools.partial(_reap_when_read, server, events_dir=events_dir, caught_up=caught_up)

    reaper_stop = threading.Event()

    def _reaper_loop() -> None:
        reaper_stop.wait(_REAPER_BOOTSTRAP_DELAY)  # let ingest populate the table
        cur = conn.cursor()
        while not reaper_stop.is_set():
            try:
                _reap(cur=cur)
            except Exception as exc:  # noqa: BLE001 — a bad reap must not kill the daemon
                logger.warning("Session reaper iteration failed: %s", exc)
            reaper_stop.wait(_REAPER_INTERVAL)

    threading.Thread(target=_reaper_loop, daemon=True, name="session-reaper").start()

    # Block until idle timeout
    mgr.monitor_refs()

    # Final scan before exit: catch sessions already past their lease that went
    # quiet while other sessions kept the daemon busy (eager vs next-spin).
    reaper_stop.set()
    try:
        _reap(cur=conn.cursor())
    except Exception as exc:  # noqa: BLE001
        logger.warning("Shutdown session reap failed: %s", exc)

    shutdown_flight_server_in_daemon(server, port_file, conn)
    mgr.cleanup_state_files()


if __name__ == "__main__":
    daemon_run(Path(sys.argv[1]).resolve())
