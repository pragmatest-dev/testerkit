"""Keep the events index in step with ``testerkit data prune``.

Prune deletes event date dirs; the derived index would otherwise keep their rows
forever. After a prune, the index drops the sessions whose files were removed
(their ``events`` rows plus the derived per-session state and ingest ledger rows),
then the index file is rebuilt so the freed space is returned to the disk.

* A running events daemon is asked to delete the rows (a ``do_action``), so it stays
  the single writer and every reader sees the rows go at once.
* The index file is then rebuilt with the daemon stopped, under the daemon manager's
  lock (the same lock ``testerkit data reindex`` uses), so nothing else has the file
  open. The next client call starts a fresh daemon on the rebuilt file; clients retry
  through the restart as they do for any respawn.
* With no daemon running, the same delete and rebuild run directly under that lock.

Only sessions with no event file left at rest are dropped, so a session that spans a
pruned and a kept date dir keeps its rows, and a not-yet-uploaded date dir (pinned by
``prune_date_dirs``) never contributes a session.
"""

from __future__ import annotations

import json
import os
import re
import warnings
from collections.abc import Iterable
from pathlib import Path

import duckdb
import pyarrow as pa
from pyarrow import flight

from testerkit._swap import replace_file
from testerkit.data import _index_epoch
from testerkit.data._daemon_lifecycle import _pid_alive, daemon_duckdb_config, maintenance_marker
from testerkit.data._flight_query import _get_pooled_client, call_options
from testerkit.data._sql_helpers import sql_escape as _sql_escape
from testerkit.data.duckdb_manager import DuckDBDaemonManager

PRUNE_ACTION = "prune_sessions"

# ``{session_id}-{pid}.arrow``, or ``{session_id}-{pid}_{segment:04d}.arrow`` (four digits
# or more) for a later segment. The session id is a UUID, so it holds dashes: the greedy
# group ends at the LAST ``-<digits>``.
_SESSION_FILE_RE = re.compile(r"^(?P<stream>(?P<session>.+)-\d+)(?:_(?P<seq>\d{4,}))?\.arrow$")

_CHUNK = 500


def session_id_of(path: Path) -> str | None:
    """The session id in an event file name, or ``None`` for a name that isn't one."""
    match = _SESSION_FILE_RE.match(path.name)
    return match["session"] if match else None


def event_file_order(path: Path) -> tuple[str, int]:
    """Sort key for the event files of one folder: a writer's segments by number."""
    match = _SESSION_FILE_RE.match(path.name)
    return (match["stream"], int(match["seq"] or 0)) if match else (path.name, 0)


def _session_ids(paths: Iterable[Path]) -> set[str]:
    return {sid for p in paths if (sid := session_id_of(p)) is not None}


def _chunks(items: list[str]) -> Iterable[list[str]]:
    for i in range(0, len(items), _CHUNK):
        yield items[i : i + _CHUNK]


def delete_sessions(
    conn: duckdb.DuckDBPyConnection, session_ids: Iterable[str], paths: Iterable[str]
) -> int:
    """Delete the index rows of *session_ids*; returns the ``events`` rows removed.

    Removes the ``events`` rows, the sessions' ``sealed_sessions`` / ``open_sessions`` /
    ``unmaterialized_runs`` / ``open_dialogs`` entries (an ``open_sessions`` row left behind
    would have the reaper write a fresh ``session.ended`` for a session whose events are
    gone), and the ``_ingested`` ledger rows of the removed files *paths*.
    """
    ids = sorted(set(session_ids))
    removed = 0
    for part in _chunks(ids):
        marks = ",".join("?" * len(part))
        conn.execute(
            "DELETE FROM unmaterialized_runs WHERE run_id IN "
            f"(SELECT run_id FROM events WHERE session_id IN ({marks}) AND run_id IS NOT NULL)",
            part,
        )
        row = conn.execute(
            f"DELETE FROM events WHERE session_id IN ({marks}) RETURNING 1", part
        ).fetchall()
        removed += len(row)
        conn.execute(f"DELETE FROM sealed_sessions WHERE session_id IN ({marks})", part)
        conn.execute(f"DELETE FROM open_sessions WHERE session_id IN ({marks})", part)
        conn.execute(f"DELETE FROM open_dialogs WHERE session_id IN ({marks})", part)
    for part in _chunks(sorted(set(paths))):
        marks = ",".join("?" * len(part))
        conn.execute(f"DELETE FROM _ingested WHERE path IN ({marks})", part)
    return removed


def stale_sessions(conn: duckdb.DuckDBPyConnection, events_dir: Path) -> tuple[set[str], list[str]]:
    """``(session ids, ledger paths)`` the index still lists that have no event file left.

    A path in the ``_ingested`` ledger that is no longer on disk belongs to a session to drop
    only when that session has no event file at rest anywhere (any date dir, ``_replicated``
    included). Nothing is reported when *events_dir* is missing or cannot be listed: an
    unreachable folder is not an empty one. Only index rows are ever dropped, never files.
    """
    try:
        remaining = _remaining_session_ids(events_dir)
        listed = [str(r[0]) for r in conn.execute("SELECT path FROM _ingested").fetchall()]
    except OSError:
        return set(), []
    if not events_dir.is_dir():
        return set(), []
    ids: set[str] = set()
    paths: list[str] = []
    for path in listed:
        sid = session_id_of(Path(path))
        if sid is None or sid in remaining or os.path.exists(path):
            continue
        ids.add(sid)
        paths.append(path)
    return ids, paths


def run_prune_action(conn: duckdb.DuckDBPyConnection, body: bytes) -> bytes:
    """The daemon's ``prune_sessions`` action: delete the rows named in the JSON *body*, and,
    when it names an ``events_dir``, the rows of sessions whose files are gone from it."""
    request = json.loads(body)
    ids, paths = set(request["session_ids"]), list(request["paths"])
    if request.get("events_dir"):
        stale_ids, stale_paths = stale_sessions(conn, Path(request["events_dir"]))
        ids |= stale_ids
        paths += stale_paths
    removed = delete_sessions(conn, ids, paths)
    return json.dumps({"events_removed": removed, "sessions": len(ids)}).encode()


def compact_index(index_path: Path) -> None:
    """Rebuild the index file so deleted rows give their space back.

    Copies every table, index and sequence into a fresh file and swaps it in. A DELETE
    alone frees blocks for reuse but leaves the file the same size. The caller must hold
    the daemon lock with no daemon running.
    """
    fresh = index_path.with_name(index_path.name + ".compact")
    _index_epoch.discard_index(fresh)
    conn = duckdb.connect(str(index_path), config=daemon_duckdb_config())
    try:
        row = conn.execute("SELECT current_database()").fetchone()
        assert row is not None
        # The fresh file keeps the events index's storage version, so the zstd payload column
        # stays compressed (Y218 170); a bare ATTACH would write DuckDB's old default format.
        from testerkit.data._duckdb_daemon import _INDEX_CONFIG  # noqa: PLC0415 - circular

        version = _INDEX_CONFIG["storage_compatibility_version"]
        conn.execute(f"ATTACH '{_sql_escape(str(fresh))}' AS fresh (STORAGE_VERSION '{version}')")
        conn.execute(f'COPY FROM DATABASE "{row[0]}" TO fresh')
        conn.execute("DETACH fresh")
    except Exception:
        conn.close()
        _index_epoch.discard_index(fresh)
        raise
    conn.close()
    Path(f"{index_path}.wal").unlink(missing_ok=True)
    replace_file(fresh, index_path)


def _remaining_session_ids(events_dir: Path) -> set[str]:
    """Sessions that still have an event file at rest (any date dir, or ``_replicated``)."""
    return _session_ids(events_dir.glob("*/*.arrow"))


def _ask_daemon_to_delete(
    mgr: DuckDBDaemonManager,
    ids: set[str],
    paths: list[str],
    events_dir: Path | None = None,
) -> int | None:
    """Have a running daemon delete the rows now (and, given *events_dir*, those of sessions
    whose files are gone). Returns how many sessions it dropped, or ``None`` when there is no
    daemon or it did not apply them; that is not an error here (the offline pass under the
    lock deletes them again, idempotently)."""
    state = mgr.read_state()
    pid, location = state.get("pid"), state.get("location")
    if not pid or not location or not _pid_alive(pid):
        return None
    request: dict[str, object] = {"session_ids": sorted(ids), "paths": paths}
    if events_dir is not None:
        request["events_dir"] = str(events_dir)
    body = json.dumps(request).encode()
    try:
        client = _get_pooled_client(location)
        replies = list(
            client.do_action(
                flight.Action(PRUNE_ACTION, pa.py_buffer(body)), options=call_options(30.0)
            )
        )
        return int(json.loads(replies[0].body.to_pybytes())["sessions"]) if replies else 0
    except (flight.FlightError, OSError, pa.ArrowException, ValueError, KeyError) as exc:
        warnings.warn(
            f"Events daemon did not apply the prune ({exc}); applying it offline.", stacklevel=2
        )
        return None


def prune_events_index(events_dir: Path, removed_files: list[Path]) -> None:
    """Drop the index rows of the sessions whose event files prune removed, and of any earlier
    prune that never reached the index (sessions the index lists whose files are gone), then
    rebuild the index file. See the module docstring for the daemon / no-daemon paths."""
    # Lazy: the daemon module imports this one (to register the action).
    from testerkit.data._duckdb_daemon import _projection_fingerprint

    events_dir = events_dir.resolve()
    if not events_dir.is_dir():
        return
    ids = _session_ids(removed_files) - _remaining_session_ids(events_dir)
    paths = [str(Path(p).resolve()) for p in removed_files]
    index_path = events_dir / _index_epoch.index_file_name(_projection_fingerprint())
    mgr = DuckDBDaemonManager(events_dir)
    dropped_by_daemon = _ask_daemon_to_delete(mgr, ids, paths, events_dir)
    if dropped_by_daemon == 0 and not ids:
        return
    compact = bool(ids) or bool(dropped_by_daemon)

    def rebuild() -> None:
        if not index_path.exists():
            return
        scan = duckdb.connect(str(index_path), read_only=True, config=daemon_duckdb_config())
        try:
            stale_ids, stale_paths = stale_sessions(scan, events_dir)
        finally:
            scan.close()
        drop_ids, drop_paths = ids | stale_ids, paths + stale_paths
        if not drop_ids and not compact:
            return
        if drop_ids:
            conn = duckdb.connect(str(index_path), config=daemon_duckdb_config())
            try:
                delete_sessions(conn, drop_ids, drop_paths)
                conn.execute("CHECKPOINT")
            finally:
                conn.close()
        compact_index(index_path)

    with maintenance_marker(events_dir, "testerkit data prune rebuilding the events index"):
        mgr.force_restart(while_stopped=rebuild)
