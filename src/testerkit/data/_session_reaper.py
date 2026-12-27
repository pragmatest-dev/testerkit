"""Session reaper: the clean-up for a session whose opening process died without ending it.

The opener's own ``SessionEnded`` closes a session. This emits an additive synthetic
``SessionEnded{reason, derived=True}`` (operator-visible, never silent) only when the
opener did not:

* Members recorded on this machine (:mod:`testerkit.data._session_members`): the session ends
  once none of them is alive and its event files have been read to their end. A live
  session is never ended, however quiet.
* Members that cannot be checked (another host, no lock): the session ends when no event
  has landed for longer than its will's ``lease + grace``.

It holds **no in-memory state**: recency and the will live in the index's
``open_sessions`` table, folded in at write time from the durable events (the will
= fields on ``SessionStarted``), and membership is the lock files. So a daemon spin
re-derives the same verdict.

Runs on the events daemon (it spins on *any* event and owns the table): a
low-frequency periodic backstop + a final scan at shutdown. Emit goes through a
**per-reap** loopback ``EventStore`` — created only when there's something to
reap and closed straight after, so its transient self-PID ref never pins the
daemon's idle-shutdown.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from uuid import UUID

import duckdb

from testerkit.data._session_members import any_running, forget_members, recorded_members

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


def _ended_by_members(
    conn: duckdb.DuckDBPyConnection,
    session_id: str,
    read_session: Callable[[str], bool],
) -> bool:
    """With every member dead: read the session's files to their end, and say whether they
    still hold no end for it."""
    if not read_session(session_id):
        return False
    still_open = "SELECT 1 FROM open_sessions WHERE session_id = ?"
    # fetchall: after fetchone the query is still open, and reading the next session's
    # files could not register its table.
    return bool(conn.execute(still_open, [session_id]).fetchall())


def find_to_reap(
    conn: duckdb.DuckDBPyConnection,
    events_dir: Path,
    *,
    now: datetime,
    read_session: Callable[[str], bool],
) -> list[tuple[str, str]]:
    """``(session_id, abandon_reason)`` for every open session to end as of ``now``.

    ``read_session`` reads a session's event files into the index and says whether it read
    all of them.
    Also removes the lock files of sessions that have ended.
    """
    overdue = {sid for sid, _ in find_abandoned(conn, now)}
    members = recorded_members(events_dir)
    reap: list[tuple[str, str]] = []
    still_open = conn.execute("SELECT session_id, reason FROM open_sessions").fetchall()
    for sid, reason in still_open:
        paths = members.pop(str(sid), [])
        running = any_running(paths)
        if running is None:
            ended = sid in overdue
        else:
            ended = not running and _ended_by_members(conn, sid, read_session)
        if ended:
            reap.append((str(sid), str(reason)))
    for sid, paths in members.items():  # not open: ended, or its start has not landed yet
        sealed = "SELECT 1 FROM sealed_sessions WHERE session_id = ?"
        if conn.execute(sealed, [sid]).fetchall():
            forget_members(paths)
    return reap


def reap_abandoned_sessions(
    conn: duckdb.DuckDBPyConnection,
    events_dir: Path,
    *,
    now: datetime,
    read_session: Callable[[str], bool],
) -> int:
    """Emit a synthetic ``SessionEnded`` for each session :func:`find_to_reap` names.

    Returns the number reaped. Idempotent: once a session has a ``SessionEnded``
    it is no longer open, so each abandoned session is reaped exactly once.
    """
    try:
        abandoned = find_to_reap(conn, events_dir, now=now, read_session=read_session)
    except (duckdb.Error, OSError) as exc:  # a bad scan must not kill the daemon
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
