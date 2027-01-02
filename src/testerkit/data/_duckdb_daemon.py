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
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple
from uuid import uuid4

import duckdb
import pyarrow as pa
import pyarrow.compute as pc

from testerkit.config_errors import warn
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
from testerkit.data.index_wait import INDEX_STATUS_ACTION, IndexBuild, build_until_done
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
    materializer completion). Such an event is never late, and such an end makes nothing late."""
    if not payload:
        return False
    try:
        return bool(json.loads(payload).get("derived"))
    except (ValueError, TypeError, AttributeError, RecursionError):
        return False


def _json_is_exempt(payload: str | None) -> bool:
    """True if an event's ``json`` payload is never late: ``derived`` (the daemon's own
    spine writes) or ``replicated`` (already judged at its source daemon, re-ingested via
    replication). One parse per row."""
    if not payload:
        return False
    try:
        obj = json.loads(payload)
        return bool(obj.get("derived")) or bool(obj.get("replicated"))
    except (ValueError, TypeError, AttributeError, RecursionError):
        return False


class _End(NamedTuple):
    """The end of a session that makes later events late: its time in microseconds since
    the epoch, and its writer and position. Ends order by time, so the earliest is ``min``."""

    at: int
    writer_key: str
    offset: int


def _column(table: pa.Table, name: str) -> list[Any]:
    """The values of *name*; all ``None`` for a table that has no such column."""
    if name not in table.column_names:
        return [None] * table.num_rows
    return table.column(name).to_pylist()


def _times(table: pa.Table) -> list[int]:
    """``occurred_at`` of each row, in microseconds since the epoch."""
    at = table.column("occurred_at").cast(pa.timestamp("us", tz="UTC"))
    return at.cast(pa.int64()).to_pylist()


def _ends_in(table: pa.Table) -> dict[str, _End | None]:
    """The sessions that *table* ends: the earliest real end of each, or ``None`` when it
    holds only the reaper's (``derived``) one, which makes no event late."""
    ends: dict[str, _End | None] = {}
    if not pc.any(pc.equal(table.column("event_type"), "session.ended")).as_py():  # type: ignore[attr-defined]  # pyarrow.compute stubs omit these
        return ends
    rows = table.filter(pc.equal(table.column("event_type"), "session.ended"))  # type: ignore[attr-defined]  # pyarrow.compute stubs omit these
    for sid, at, writer, offset, payload in zip(
        rows.column("session_id").to_pylist(),
        _times(rows),
        _column(rows, "writer_key"),
        _column(rows, "event_offset"),
        rows.column("json").to_pylist(),
        strict=True,
    ):
        if not sid:
            continue
        known = ends.setdefault(sid, None)
        if _json_is_derived(payload):
            continue
        end = _End(at, writer or "", -1 if offset is None else offset)
        ends[sid] = end if known is None else min(known, end)
    return ends


def _is_late(
    end: _End,
    event_type: str,
    at: int,
    writer_key: str | None,
    offset: int | None,
    payload: str | None,
) -> bool:
    """Whether an event of an ended session is left out of the index.

    It is late when it happened after the session's end (not at the same time), unless the
    end's own writer wrote it before the end (a clock set back), or it is exempt
    (``derived`` completions and ``replicated`` re-ingests). A run's own ``run.ended`` is
    never late: without it the run has no outcome.
    """
    if event_type == "run.ended" or at <= end.at:
        return False
    if writer_key == end.writer_key and offset is not None and offset < end.offset:
        return False
    return not _json_is_exempt(payload)


def _fence_late(table: pa.Table, ends: dict[str, _End]) -> tuple[pa.Table, list[str]]:
    """Drop the late rows of *table* (:func:`_is_late`), judged by *ends*. Returns the kept
    table and the ``id``s of the rows left out (for the do_put disposition ack)."""
    if not ends:
        return table, []
    keep = [
        sid not in ends or not _is_late(ends[sid], kind, at, writer, offset, payload)
        for sid, kind, at, writer, offset, payload in zip(
            table.column("session_id").to_pylist(),
            table.column("event_type").to_pylist(),
            _times(table),
            _column(table, "writer_key"),
            _column(table, "event_offset"),
            table.column("json").to_pylist(),
            strict=True,
        )
    ]
    if all(keep):
        return table, []
    ids = table.column("id").to_pylist()
    return table.filter(keep), [str(i) for i, k in zip(ids, keep, strict=True) if not k]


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
    """Vectorized ``INSERT INTO events SELECT ... FROM <view>`` statement, returning the
    ids it inserted."""
    return (
        f"INSERT INTO events ({_INSERT_COLUMNS}) "
        f"SELECT {_SELECT_EXPRS} FROM {view} "
        "ON CONFLICT (id) DO NOTHING RETURNING id"
    )


def _insert_events(
    cur: duckdb.DuckDBPyConnection, table: pa.Table, *, attempts: int = 25
) -> set[str]:
    """Register ``table`` and insert it vectorized, retrying on conflicts.
    Returns the ids actually inserted (``ON CONFLICT (id) DO NOTHING`` leaves
    already-present rows out), so the caller can report
    ``deduped = submitted - inserted``.

    Lock-free writes (the put-hook on a per-Flight-thread cursor and the
    ingest thread on its own cursor) append to ``events`` concurrently
    under DuckDB's MVCC; the loser of a concurrent commit raises
    ``TransactionException``, or ``ConstraintException`` when both insert one id (the
    retry finds the row there). Retry is safe and idempotent — the INSERT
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
                rows = cur.execute(sql).fetchall()
            finally:
                cur.unregister(view)
            return {str(r[0]) for r in rows}
        except (duckdb.TransactionException, duckdb.ConstraintException):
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


def _ends_known(cur: duckdb.DuckDBPyConnection, table: pa.Table) -> dict[str, _End]:
    """The real ends the index holds for the sessions in ``table`` — a primary-key lookup
    per distinct session in the batch, never a set of every ended session."""
    ids = [s for s in pc.unique(table.column("session_id")).to_pylist() if s]  # type: ignore[attr-defined]  # pyarrow.compute stubs omit these
    ends: dict[str, _End] = {}
    for i in range(0, len(ids), _LOOKUP_CHUNK):
        chunk = ids[i : i + _LOOKUP_CHUNK]
        rows = cur.execute(
            "SELECT session_id, ended_us, writer_key, event_offset FROM sealed_sessions "
            f"WHERE ended_us IS NOT NULL AND session_id IN ({','.join('?' * len(chunk))})",
            chunk,
        ).fetchall()
        ends.update({str(sid): _End(at, writer, offset) for sid, at, writer, offset in rows})
    return ends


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
        r
        for r in ids
        if (r in new and latest.get(r, UNSAVED) in KEEPS_RUN_OPEN)
        or (r in seen and latest.get(r) == UNSAVED)
    ]
    _with_rows(
        cur,
        "INSERT INTO unmaterialized_runs SELECT k FROM {rows} WHERE true ON CONFLICT DO NOTHING",
        {"k": _texts(opened)},
    )
    closed = [r for r in ids if r in latest and latest[r] not in KEEPS_RUN_OPEN]
    _with_keys(cur, "DELETE FROM unmaterialized_runs WHERE run_id IN ({keys})", closed)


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


def _with_rows(
    cur: duckdb.DuckDBPyConnection, sql: str, columns: dict[str, pa.Array | pa.ChunkedArray]
) -> None:
    """Run ``sql`` once over all of ``columns``, the table ``{rows}`` in it; nothing for no
    rows. The derived state takes one statement for a batch: row by row (``executemany``)
    was about half of a rebuild of the events index."""
    rows = pa.table(columns)
    if rows.num_rows == 0:
        return
    view = f"_derived_{threading.get_ident()}"
    cur.register(view, rows)
    try:
        cur.execute(sql.format(rows=view))
    finally:
        cur.unregister(view)


def _with_keys(cur: duckdb.DuckDBPyConnection, sql: str, keys: list[str]) -> None:
    """:func:`_with_rows` for a statement over a list of keys, ``IN ({keys})`` in ``sql``."""
    _with_rows(cur, sql.replace("{keys}", "SELECT k FROM {rows}"), {"k": _texts(keys)})


def _texts(values: list[Any]) -> pa.Array:
    return pa.array(values, pa.string())


def _maintain_derived_state(cur: duckdb.DuckDBPyConnection, table: pa.Table) -> None:
    """Fold one inserted batch into ``open_sessions`` / ``sealed_sessions`` /
    ``unmaterialized_runs`` / ``open_prompts``. Cost follows the batch, never the history."""
    if table.num_rows == 0:
        return
    ets = table.column("event_type")

    def _ids(event_type: str, col: str) -> list[str]:
        sel = table.filter(pc.equal(ets, event_type)).column(col)  # type: ignore[attr-defined]  # pyarrow.compute stubs omit these
        return [s for s in pc.unique(sel).to_pylist() if s]  # type: ignore[attr-defined]  # pyarrow.compute stubs omit these

    ends = _ends_in(table)
    ended = list(ends)
    _with_rows(
        cur,
        "INSERT INTO sealed_sessions SELECT sid, ended, writer, pos FROM {rows} WHERE true "
        "ON CONFLICT (session_id) DO UPDATE "
        "SET ended_us=excluded.ended_us, writer_key=excluded.writer_key, "
        "event_offset=excluded.event_offset WHERE excluded.ended_us IS NOT NULL AND "
        "(sealed_sessions.ended_us IS NULL OR "
        "(excluded.ended_us, excluded.writer_key, excluded.event_offset) < "
        "(sealed_sessions.ended_us, sealed_sessions.writer_key, sealed_sessions.event_offset))",
        {
            "sid": _texts(ended),
            "ended": pa.array([end.at if end else None for end in ends.values()], pa.int64()),
            "writer": _texts([end.writer_key if end else None for end in ends.values()]),
            "pos": pa.array([end.offset if end else None for end in ends.values()], pa.int64()),
        },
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
        # One row per session, as one row after the other would leave it: the first
        # ``session.started`` of the batch dates a new row, the last one's will wins.
        first: dict[str, int] = {}
        wills: dict[str, tuple[float, float, str]] = {}
        for i, (sid, payload) in enumerate(
            zip(
                started.column("session_id").to_pylist(),
                started.column("json").to_pylist(),
                strict=True,
            )
        ):
            if not sid or sid in sealed:
                continue
            first.setdefault(sid, i)
            wills[sid] = _will_of(payload)
        _with_rows(
            cur,
            "INSERT INTO open_sessions "
            "SELECT sid, lease, grace, reason, seen_at FROM {rows} WHERE true "
            "ON CONFLICT (session_id) DO UPDATE SET lease=excluded.lease, "
            "grace=excluded.grace, reason=excluded.reason",
            {
                "sid": _texts(list(wills)),
                "lease": pa.array([w[0] for w in wills.values()], pa.float64()),
                "grace": pa.array([w[1] for w in wills.values()], pa.float64()),
                "reason": _texts([w[2] for w in wills.values()]),
                "seen_at": started.column("occurred_at").take(
                    pa.array(list(first.values()), pa.int64())
                ),
            },
        )
    latest = table.group_by("session_id").aggregate([("occurred_at", "max")])
    _with_rows(
        cur,
        "UPDATE open_sessions SET last_event = greatest(open_sessions.last_event, d.newest) "
        "FROM {rows} AS d WHERE open_sessions.session_id = d.sid",
        {"sid": latest.column("session_id"), "newest": latest.column("occurred_at_max")},
    )
    _with_keys(cur, "DELETE FROM open_sessions WHERE session_id IN ({keys})", ended)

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
        # One row per event id; of a repeat in the batch the first is kept.
        fresh: dict[str, tuple[Any, ...]] = {}
        for i, d, s, r in opened:
            if d not in answered and r not in run_ended and s not in session_ended:
                fresh.setdefault(i, (i, d, s, r))
        _with_rows(
            cur,
            "INSERT INTO open_prompts SELECT id, prompt_id, session_id, run_id FROM {rows} "
            "ON CONFLICT DO NOTHING",
            {
                name: _texts([row[n] for row in fresh.values()])
                for n, name in enumerate(("id", "prompt_id", "session_id", "run_id"))
            },
        )
    for event_type, column in (
        ("prompt.answered", "prompt_id"),
        ("run.ended", "run_id"),
        ("session.ended", "session_id"),
    ):
        _with_keys(
            cur,
            f"DELETE FROM open_prompts WHERE {column} IN ({{keys}})",
            [k for (k,) in _rows(event_type, column) if k],
        )


def _delete_rows(cur: duckdb.DuckDBPyConnection, rows: list[tuple[str, str, str, Any]]) -> None:
    """Remove the rows ``(id, session_id, event_type, run_id)`` from the index and from the
    derived state. Only the index changes: the event files keep them."""
    for i in range(0, len(rows), _LOOKUP_CHUNK):
        chunk = [r[0] for r in rows[i : i + _LOOKUP_CHUNK]]
        marks = ",".join("?" * len(chunk))
        cur.execute(f"DELETE FROM events WHERE id IN ({marks})", chunk)
        cur.execute(f"DELETE FROM open_prompts WHERE id IN ({marks})", chunk)
    # A run whose start was removed waits for no file.
    _with_keys(
        cur,
        "DELETE FROM unmaterialized_runs WHERE run_id IN ({keys}) AND run_id NOT IN "
        "(SELECT run_id FROM events WHERE event_type = 'run.started' AND run_id IS NOT NULL)",
        [r[3] for r in rows if r[2] == "run.started"],
    )


def _rows_of(table: pa.Table, ids: set[str]) -> list[tuple[str, str, str, Any]]:
    """``(id, session_id, event_type, run_id)`` of the rows of *table* with an id in *ids*."""
    if not ids:
        return []
    cols = (_column(table, c) for c in ("id", "session_id", "event_type", "run_id"))
    return [row for row in zip(*cols, strict=True) if row[0] in ids]


_JUDGED_SQL = (
    "SELECT id, session_id, event_type, run_id, epoch_us(occurred_at), writer_key, "
    "event_offset, json FROM events "
)


# Held by the writers that change a row already in the index: the removals and
# ``_keep_replicated``. DuckDB does not reliably report a conflict between an update and a
# delete of one row, which would remove a row another writer had just made never late.
_indexed_rows_lock = threading.Lock()


@contextlib.contextmanager
def _removing_rows(cur: duckdb.DuckDBPyConnection) -> Iterator[None]:
    """One transaction for a removal, one writer at a time."""
    with _indexed_rows_lock:
        cur.execute("BEGIN")
        try:
            yield
            cur.execute("COMMIT")
        except BaseException:
            # A failed COMMIT has rolled back already.
            with contextlib.suppress(duckdb.Error):
                cur.execute("ROLLBACK")
            raise


def _remove_late_copies(
    cur: duckdb.DuckDBPyConnection,
    rows: list[tuple[str, str, str, Any]],
    ends: dict[str, _End],
) -> None:
    """Remove what the index holds of the late ``rows`` of a batch. The stored row is judged
    itself: a copy that is never late (``replicated``) stays."""
    if not rows:
        return
    ids = list({r[0] for r in rows})
    with _removing_rows(cur):
        keep: set[str] = set()
        for i in range(0, len(ids), _LOOKUP_CHUNK):
            chunk = ids[i : i + _LOOKUP_CHUNK]
            marks = ",".join("?" * len(chunk))
            stored = cur.execute(f"{_JUDGED_SQL}WHERE id IN ({marks})", chunk).fetchall()
            keep.update(
                str(r[0])
                for r in stored
                if r[1] not in ends or not _is_late(ends[r[1]], r[2], *r[4:])
            )
        _delete_rows(cur, [r for r in rows if r[0] not in keep])


def _keep_replicated(cur: duckdb.DuckDBPyConnection, table: pa.Table, inserted: set[str]) -> None:
    """Where the index holds another copy of a replicated row of ``table``, make the stored
    row the replicated one, which is never late, whichever copy arrived first. A row that
    another writer removed meanwhile is inserted again, and added to ``inserted``.

    Raises ``TransactionException``, for the caller to try again, while that insert does
    nothing: the index can still hold the key of the row just removed."""
    replicated = {
        str(i): payload
        for i, payload in zip(_column(table, "id"), table.column("json").to_pylist(), strict=True)
        if payload and '"replicated"' in payload and _json_is_exempt(payload)
    }
    if not replicated:
        return
    ids = list(replicated)

    stored: dict[str, str | None] = {}
    with _indexed_rows_lock:
        for i in range(0, len(ids), _LOOKUP_CHUNK):
            chunk = ids[i : i + _LOOKUP_CHUNK]
            marks = ",".join("?" * len(chunk))
            sql = f"SELECT id, json FROM events WHERE id IN ({marks})"
            stored.update({str(k): v for k, v in cur.execute(sql, chunk).fetchall()})
        _many(
            cur,
            "UPDATE events SET json = ? WHERE id = ?",
            [[replicated[i], i] for i, payload in stored.items() if not _json_is_exempt(payload)],
        )
    missing = [i for i in ids if i not in stored]
    if not missing:
        return
    wanted = pc.is_in(table.column("id"), value_set=pa.array(missing))  # type: ignore[attr-defined]  # pyarrow.compute stubs omit these
    again = _insert_events(cur, table.filter(wanted))
    inserted |= again
    if len(again) < len(missing):
        raise duckdb.TransactionException("a replicated event is not stored yet")


def _remove_late_rows(cur: duckdb.DuckDBPyConnection, ends: dict[str, _End]) -> dict[str, int]:
    """Remove the indexed rows that *ends* make late; returns how many per session.

    Rows that reached the index before the end of their session did. The time bound is a
    literal, so DuckDB skips the row groups that hold nothing that late.
    """
    # A row removed against a provisional end is not restored when an earlier real end from
    # another writer arrives later, even one that keeps the row. That takes two real ends
    # and a clock set back; a reindex restores the row (#351).
    late: list[tuple[str, str, str, Any]] = []
    sessions = list(ends)
    for i in range(0, len(sessions), _LOOKUP_CHUNK):
        chunk = sessions[i : i + _LOOKUP_CHUNK]
        after = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(
            microseconds=min(ends[s].at for s in chunk)
        )
        rows = cur.execute(
            f"{_JUDGED_SQL}WHERE session_id IN ({','.join('?' * len(chunk))}) "
            f"AND occurred_at > TIMESTAMPTZ '{after.isoformat()}'",
            chunk,
        ).fetchall()
        late.extend(r[:4] for r in rows if _is_late(ends[r[1]], r[2], r[4], r[5], r[6], r[7]))
    _delete_rows(cur, late)
    return dict(Counter(r[1] for r in late))


_late_logged: set[str] = set()
_late_logged_lock = threading.Lock()


def _log_late(counts: dict[str, int]) -> None:
    """One line for each session that has late events, once in the life of the daemon."""
    for sid, count in counts.items():
        with _late_logged_lock:
            if sid in _late_logged:
                continue
            _late_logged.add(sid)
        logger.warning(
            "Left %d event(s) of session %s out of the index: they happened after its end. "
            "Later ones of this session are not logged.",
            count,
            sid,
        )


def _apply_batch(cur: duckdb.DuckDBPyConnection, table: pa.Table) -> tuple[int, list[str]]:
    """Insert ``table`` into ``events`` and fold it into the derived state, leaving out
    the late rows: those of ``table``, and those the index already holds when ``table``
    brings an earlier real end. Live writes and file reads both come through here, so
    neither the order of arrival nor that of the files decides what the index holds.

    Writers run side by side, so another cursor can save an end between the read of the
    ends and the insert here. The ends are therefore read again after the insert: either
    that read sees the end, or the writer of the end sees these rows. That needs the end
    committed before the rows are looked for, so they are not one transaction; the removal
    is one, and an end that arrives again removes again, for a writer interrupted between.

    Returns the number of rows actually inserted and the ``id``s of ``table``'s rows left out.
    """
    ends = _ends_known(cur, table)
    earlier: dict[str, _End] = {}  # ends that this batch brings or moves to an earlier one
    for sid, end in _ends_in(table).items():
        if end is not None and (sid not in ends or end <= ends[sid]):
            ends[sid] = earlier[sid] = end
    kept, left_out = _fence_late(table, ends)
    inserted = _insert_events(cur, kept) if kept.num_rows else set()
    # A left-out row can be in the index already, from a write that did not see the end.
    stale = _rows_of(table, set(left_out) - set(_column(kept, "id"))) if left_out else []
    removed: Counter[str] = Counter()
    slipped: list[str] = []  # rows of ``kept`` that another writer's end makes late
    for i in range(25):
        try:
            if len(inserted) < kept.num_rows:
                _keep_replicated(cur, kept, inserted)
            _maintain_derived_state(cur, kept)
            if earlier:
                with _removing_rows(cur):
                    found = _remove_late_rows(cur, earlier)
                removed.update(found)
            latest = _ends_known(cur, kept)
            if any(ends.get(sid) != end for sid, end in latest.items()):
                slipped = _fence_late(kept, latest)[1]
            _remove_late_copies(cur, stale + _rows_of(kept, set(slipped)), {**ends, **latest})
            break
        except (duckdb.TransactionException, duckdb.ConstraintException):
            # Two writers end one session at once: each folds the same
            # ``sealed_sessions`` key, and ``ON CONFLICT DO NOTHING`` does not cover a key the
            # other cursor has not committed yet. The retry sees it committed. Without the
            # retry the batch's fan-out is lost and the run never materializes.
            if i == 24:
                raise
            time.sleep(0.002 * (i + 1))
    counts = Counter(removed)
    counts.update(r[1] for r in stale)
    counts.update(r[1] for r in _rows_of(kept, set(slipped)))
    _log_late(counts)
    return len(inserted - set(slipped)), left_out + slipped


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
            last_attempted_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    # Derived state maintained at write time (``_maintain_derived_state``) so the
    # reaper, the late-event rule and the unmaterialised-run replay each read a
    # set bounded by what is OPEN, not by all history:
    #   open_sessions       — started, not yet ended (lease/grace/reason = the will,
    #                         last_event = newest event). The reaper's only input.
    #   sealed_sessions     — a SessionEnded landed; PK lookup gives the time after
    #                         which events are late: that of the earliest real end, NULL
    #                         when there is only the reaper's (derived) one.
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
    conn.execute("""
        CREATE TABLE IF NOT EXISTS sealed_sessions (
            session_id VARCHAR PRIMARY KEY,
            ended_us BIGINT,
            writer_key VARCHAR,
            event_offset BIGINT
        )
    """)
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
    build: IndexBuild | None = None,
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

    File-ingest and the live put-hook write through :func:`_apply_batch`, which leaves
    the same late events out, so a re-derive ends in the state live writing left (#63).
    """
    build = build or IndexBuild(built=True)  # nobody waits for this scan
    with lock:
        watermark = _index_epoch.get_scan_watermark(conn)
    folders, _full = _index_epoch.folders_to_scan(events_dir, watermark)
    # Replicated segments land in a non-date folder; always include it.
    replicated = events_dir / "_replicated"
    scan = [*folders, replicated] if replicated.is_dir() else folders
    build.listed(total=sum(1 for folder in scan for _ in build.finding(folder.glob("*.arrow"))))
    for folder in scan:
        entries: dict[str, os.stat_result] = {}
        for fpath in sorted(build.looking(folder.glob("*.arrow")), key=event_file_order):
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
        build.advance(len(entries) - len(new))
        _ingest_new_files(conn, new, lock, build.advance, build.look)
    with lock:
        _index_epoch.bump_after_scan(conn, folders)
    build.done()


@dataclass(frozen=True)
class _EventFile:
    """One IPC file read and accepted for ingest."""

    path: Path
    stat: os.stat_result
    table: pa.Table


def _ingest_new_files(
    conn: duckdb.DuckDBPyConnection,
    files: list[tuple[Path, os.stat_result]],
    lock: threading.Lock,
    on_read: Callable[[int], None] | None = None,
    looked: Callable[[], None] | None = None,
) -> None:
    """Ingest ``files`` in order, in groups, with the result of one at a time.

    A group that fails is ingested again file by file, which leaves the fault on its
    own file.
    """
    group: list[_EventFile] = []
    rows = 0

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
                except _index_epoch.NOT_THE_FILE:
                    raise
                except Exception as exc:  # noqa: BLE001
                    warn(f"Ingest skipped {f.path}: {exc}", stacklevel=2)
        if on_read is not None:
            on_read(len(group))
        group.clear()
        rows = 0

    for fpath, stat in files:
        if looked is not None:
            looked()
        try:
            with lock:
                table = _read_event_file(conn, fpath, stat)
        except _index_epoch.INDEX_ERRORS:
            raise  # an OSError here is the event file's: it is left out, below
        except Exception as exc:  # noqa: BLE001
            warn(f"Ingest skipped {fpath}: {exc}", stacklevel=2)
            table = None
        if table is None:
            if on_read is not None:
                on_read(1)
            continue
        if (
            len(group) >= _index_epoch.GROUP_FILES
            or rows + table.num_rows > _index_epoch.GROUP_ROWS
        ):
            _flush()
        group.append(_EventFile(fpath, stat, table))
        rows += table.num_rows
    _flush()


def _ingest_group(conn: duckdb.DuckDBPyConnection, group: list[_EventFile]) -> None:
    """Insert and ledger ``group`` as one batch. Raises with nothing ledgered."""
    table = pa.concat_tables([f.table for f in group]).combine_chunks()
    left_out: set[str] = set()
    if table.num_rows:
        left_out = set(_apply_batch(conn, table)[1])
    ledger = pa.table(
        {
            "path": [str(f.path) for f in group],
            "mtime": [f.stat.st_mtime for f in group],
            "size": [f.stat.st_size for f in group],
            "row_count": [_rows_kept(f.table, left_out) for f in group],
        }
    )
    conn.register("_group_ledger", ledger)
    try:
        conn.execute(
            "INSERT INTO _ingested "
            "(path, mtime, size, row_count, status, error, last_attempted_at) "
            "SELECT path, mtime, size, row_count, 'ok', NULL, now() FROM _group_ledger "
            f"{_LEDGER_UPSERT}"
        )
    finally:
        conn.unregister("_group_ledger")


_LEDGER_UPSERT = (
    "ON CONFLICT (path) DO UPDATE SET "
    "mtime=excluded.mtime, size=excluded.size, row_count=excluded.row_count, "
    "status=excluded.status, error=excluded.error, last_attempted_at=now()"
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
        "INSERT INTO _ingested "
        "(path, mtime, size, row_count, status, error, last_attempted_at) "
        f"VALUES (?, ?, ?, ?, ?, ?, now()) {_LEDGER_UPSERT}",
        [str(fpath), stat.st_mtime, stat.st_size, row_count, status, error],
    )


def _rows_kept(table: pa.Table, left_out: set[str]) -> int:
    """How many rows of one file are not in *left_out*."""
    if not left_out:
        return table.num_rows
    return sum(i not in left_out for i in table.column("id").to_pylist())


def _read_event_file(
    conn: duckdb.DuckDBPyConnection, fpath: Path, stat: os.stat_result
) -> pa.Table | None:
    """The events of one IPC file, or ``None`` when it is refused — quarantined in
    ``_ingested``, or left unledgered for a newer daemon."""

    def _mark(status: str, error: str) -> None:
        _mark_file(conn, fpath, stat, status, error)

    table = read_ipc_batches(fpath)
    if table is None:
        warn(f"Skipping unreadable IPC file: {fpath.name}", stacklevel=2)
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
        warn(f"Skipping bad schema in {fpath.name}: {exc}", stacklevel=2)
        _mark("quarantined", str(exc))
        return None


def _ingest_one_file(
    conn: duckdb.DuckDBPyConnection,
    fpath: Path,
    stat: os.stat_result,
) -> None:
    """Ingest a single IPC file. Records status in _ingested. Leaves out late events as
    the live put-hook does (:func:`_apply_batch`)."""
    table = _read_event_file(conn, fpath, stat)
    if table is None:
        return

    try:
        _, left_out = _apply_batch(conn, table)
        _mark_file(conn, fpath, stat, "ok", row_count=_rows_kept(table, set(left_out)))
    except _index_epoch.NOT_THE_FILE:
        raise
    except (duckdb.Error, UnicodeDecodeError, pa.ArrowException, ValueError) as exc:
        # ``UnicodeDecodeError`` happens when an IPC file has a torn /
        # partial string buffer (mid-write crash, FS bit-flip).
        # ``pa.ArrowException`` covers other arrow decode failures.
        # Quarantining keeps the ingest thread alive — a single bad
        # file can otherwise stop ALL future event ingestion (was
        # observed in pytest suite runs: events daemon's ingest
        # thread died on first 0xff byte, runs daemon's subscriber
        # then saw zero new events for the rest of the session).
        warn(f"Skipping bad data in {fpath.name}: {exc}", stacklevel=2)
        _mark_file(conn, fpath, stat, "quarantined", str(exc))


def _ingest_named_files(
    cur: duckdb.DuckDBPyConnection, paths: list[Path]
) -> tuple[bool, pa.Table | None]:
    """Read the event files at *paths* into the index, as the catch-up does.

    Returns whether every one of them has now been read (late rows that are left out count
    as read), and the rows this added to the index, for the live subscribers.
    """
    stats: list[tuple[Path, os.stat_result]] = []
    for path in paths:
        try:
            stats.append((path, path.stat()))
        except FileNotFoundError:
            continue
    # A file the index holds as it is now is not read again: a caller may name thousands.
    # One it could not read is tried again.
    files = _not_held(cur, stats)
    if not files:
        return True, None
    ids: list[str] = []
    for path, _ in files:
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


def _not_held(
    cur: duckdb.DuckDBPyConnection, stats: list[tuple[Path, os.stat_result]]
) -> list[tuple[Path, os.stat_result]]:
    """The files in *stats* whose events the index does not hold as the file is now."""
    paths = [str(p) for p, _ in stats]
    known = _index_epoch.ledger_rows(cur, "_ingested", paths, "mtime, size, status")
    return [(p, s) for p, s in stats if known.get(str(p)) != (s.st_mtime, s.st_size, "ok")]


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
    paths = sorted(events_dir.glob(f"*/{session_id}-*.arrow"), key=event_file_order)
    return _read_event_files(server, cur, paths)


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
    build: IndexBuild | None = None,
) -> None:
    """:func:`_ingest_ipc_files`, then sending the events of every open run to the live
    subscribers. All of them, not only those read now: a service killed while it read leaves
    rows in the index that no subscriber was sent.

    Only the runs still open are sent (a finished one would be saved again), with their
    ``run.materialized`` last. Sets *caught_up* when done."""
    _ingest_ipc_files(cur, events_dir, threading.Lock(), build)
    open_runs = cur.sql(
        "SELECT * FROM events WHERE run_id IN (SELECT run_id FROM unmaterialized_runs) "
        "ORDER BY event_type = 'run.materialized', writer_key, event_offset"
    ).to_arrow_table()
    if open_runs.num_rows:
        server._publish("events", open_runs)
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
    # Not built until the scan of this start has ended: events written while no service ran are
    # only known then.
    build = IndexBuild()

    # Fully lock-free (``parallel=True``): reads AND writes run on
    # per-thread cursors under DuckDB MVCC, no Python mutex. One batch's
    # rows go in with one atomic insert (invariants rule E1); the derived
    # state and the removal of late rows are separate transactions, which
    # ``_apply_batch`` orders so that writers side by side leave the same
    # rows; only changes to rows already indexed take ``_indexed_rows_lock``. Conflicts
    # between sibling cursors are retried.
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
        # cursor on inserted/deduped only, never on the ids left out as late).
        cur = _events_cursor()
        # Late events (after their session's end) are left out, as on a file read.
        inserted, rejected_ids = _apply_batch(cur, table)
        if rejected_ids and len(rejected_ids) == table.num_rows:
            return PutResult(None, BatchDisposition(rejected_ids=rejected_ids))
        disposition = BatchDisposition(
            inserted=inserted,
            deduped=table.num_rows - len(rejected_ids) - inserted,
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
        server.register_action(INDEX_STATUS_ACTION, build.action)
        server.register_action(PRUNE_ACTION, lambda body: run_prune_action(_events_cursor(), body))

        # The runs daemon's orphan sweep has a dead process's files read before it ends a run.
        def _ingest_action(body: bytes) -> bytes:
            paths = [Path(p) for p in json.loads(body)]
            cur = _events_cursor()
            read = _read_event_files(server, cur, paths)
            stats = [(p, p.stat()) for p in paths if p.exists()]
            unread = [str(p) for p, _ in _not_held(cur, stats)]
            return json.dumps({"read": read, "unread": unread}).encode()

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
    catch_up = functools.partial(_catch_up, server, conn.cursor(), events_dir, caught_up, build)
    threading.Thread(
        target=build_until_done,
        args=(catch_up, build, "events"),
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
