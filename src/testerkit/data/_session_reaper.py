"""Spine-derived session reaper — the stateless half of P3.

A session is alive while a durable spine event tagged its ``session_id`` is
recent; when none has landed for longer than its will's ``lease + grace``, the
reaper emits an additive synthetic ``SessionEnded{reason, derived=True}`` —
operator-visible, never silent.

It holds **no in-memory state**: recency and the will live in the index's
``open_sessions`` table, folded in at write time from the durable events (the will
= fields on ``SessionStarted``). So a daemon spin re-derives the exact same
verdict (daemon-down tolerance), and an index wipe rebuilds it from the IPC
outbox. The daemon idles (300s) well before any lease (>=900s), so most reaps
fire on the NEXT daemon spin, not a live sweep — correctness survives the gap,
only timeliness is lazy.

Runs on the events daemon (it spins on *any* event and owns the table): a
low-frequency periodic backstop + a final scan at shutdown. Emit goes through a
**per-reap** loopback ``EventStore`` — created only when there's something to
reap and closed straight after, so its transient self-PID ref never pins the
daemon's idle-shutdown.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from uuid import UUID

import duckdb

logger = logging.getLogger(__name__)

# Daemon floor when a SessionStarted predates the will (defensive — pre-release
# every SessionStarted carries it). Mirrors the SessionOptions defaults.
_LEASE_FLOOR = 900.0
_GRACE_FLOOR = 300.0

# Open sessions whose newest event is older than their will's lease + grace.
# ``open_sessions`` is maintained at write time by the events daemon (one row per
# started-and-not-ended session: the will off the SessionStarted, recency =
# newest event), so this reads only what is OPEN — never the events table.
# ``?`` param: now.
_SCAN_SQL = """
SELECT session_id, reason
FROM open_sessions
WHERE date_diff('second', last_event, ?::TIMESTAMPTZ) > lease + grace
"""


def find_abandoned(conn: duckdb.DuckDBPyConnection, now: datetime) -> list[tuple[str, str]]:
    """Return ``(session_id, abandon_reason)`` for every open session past its
    will's lease + grace as of ``now``. Pure read — no emission."""
    return [(str(sid), str(reason)) for sid, reason in conn.execute(_SCAN_SQL, [now]).fetchall()]


def reap_abandoned_sessions(
    conn: duckdb.DuckDBPyConnection, events_dir: Path, *, now: datetime
) -> int:
    """Emit a synthetic ``SessionEnded`` for each open session past lease+grace.

    Returns the number reaped. Idempotent: once a session has a ``SessionEnded``
    the scan no longer flags it, so each abandoned session is reaped exactly
    once and the set converges to empty.
    """
    try:
        abandoned = find_abandoned(conn, now)
    except duckdb.Error as exc:  # a bad scan must not kill the daemon
        logger.warning("Session reap scan failed: %s", exc)
        return 0
    if not abandoned:
        return 0

    # Lazy, per-reap loopback EventStore: only constructed when there's something
    # to seal, and closed straight after so its transient self-ref doesn't pin
    # idle-shutdown. emit() writes the durable IPC outbox (no drift) + pushes.
    from testerkit.data.event_store import EventStore
    from testerkit.data.events import SessionEnded

    es = EventStore(_data_dir=events_dir.parent)
    try:
        for session_id, reason in abandoned:
            es.emit(SessionEnded(session_id=UUID(session_id), reason=reason, derived=True))
            logger.info("Reaped abandoned session %s (reason=%s)", session_id, reason)
        es.flush()
    finally:
        es.close()
    return len(abandoned)
