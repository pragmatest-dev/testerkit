"""Keep the runs index in step with ``testerkit data prune``.

Prune deletes run files; the derived index would otherwise keep listing them. After a prune,
the index drops the rows of the files that were removed.

* A running runs daemon is asked to delete the rows (a ``do_action``), so it stays the single
  writer and every reader sees the runs go at once.
* With no daemon running, the rows are deleted directly under the daemon manager's lock, the
  lock ``testerkit data reindex`` uses, so no daemon starts on the file meanwhile.
"""

from __future__ import annotations

import json
import os
import warnings
from pathlib import Path

import duckdb
import pyarrow as pa
from pyarrow import flight

from testerkit.data import _index_epoch
from testerkit.data._daemon_lifecycle import _pid_alive, daemon_duckdb_config
from testerkit.data._flight_query import _get_pooled_client, call_options
from testerkit.data.runs_duckdb_manager import RunsDuckDBManager

RUNS_PRUNE_ACTION = "prune_runs"
# ``testerkit data index build``: scan every date folder and answer when the scan is done.
RUNS_SCAN_ACTION = "scan_runs"


def stale_run_paths(conn: duckdb.DuckDBPyConnection, runs_dir: Path) -> list[str]:
    """Files the index lists under *runs_dir* that are no longer on disk (an earlier prune
    that was killed before it reached the index). Nothing is reported when *runs_dir* is
    missing or cannot be listed: an unreachable folder is not an empty one. Only index rows
    are ever dropped, never files."""
    if not runs_dir.is_dir() or not os.access(runs_dir, os.R_OK | os.X_OK):
        return []
    listed = conn.execute(
        "SELECT path FROM _ingested WHERE starts_with(path, ?)",
        [_index_epoch.folder_prefix(runs_dir)],
    ).fetchall()
    return [str(r[0]) for r in listed if not os.path.exists(r[0])]


def _ask_daemon_to_delete(mgr: RunsDuckDBManager, paths: list[str], runs_dir: Path) -> bool:
    """Have a running daemon delete the rows now (those named, and those of files gone from
    *runs_dir*); ``False`` when there is none or it did not apply them (the offline pass then
    deletes them, idempotently)."""
    state = mgr.read_state()
    pid, location = state.get("pid"), state.get("location")
    if not pid or not location or not _pid_alive(pid):
        return False
    body = json.dumps({"paths": paths, "runs_dir": str(runs_dir)}).encode()
    try:
        client = _get_pooled_client(location)
        list(
            client.do_action(
                flight.Action(RUNS_PRUNE_ACTION, pa.py_buffer(body)), options=call_options(30.0)
            )
        )
    except (flight.FlightError, OSError, pa.ArrowException) as exc:
        warnings.warn(
            f"Runs daemon did not apply the prune ({exc}); applying it offline.", stacklevel=2
        )
        return False
    return True


def prune_runs_index(runs_dir: Path, removed_files: list[Path]) -> None:
    """Drop the index rows of the run files prune removed, and of any the index lists that are
    no longer on disk (so a prune that was killed is repaired by the next one). *runs_dir* is
    ``<data>/runs``, the folder holding the runs index."""
    # Lazy: the daemon module imports this one (to register the action).
    from testerkit.data._runs_duckdb_daemon import (
        _delete_file_rows,
        _projection_fingerprint,
        _retry_refused_duplicates,
    )

    runs_dir = runs_dir.resolve()
    paths = [str(Path(p).resolve()) for p in removed_files]
    mgr = RunsDuckDBManager(runs_dir)
    if _ask_daemon_to_delete(mgr, paths, runs_dir):
        return
    index_path = runs_dir / _index_epoch.index_file_name(_projection_fingerprint())

    def apply_offline() -> None:
        if not index_path.exists():
            return
        conn = duckdb.connect(str(index_path), config=daemon_duckdb_config())
        try:
            freed: list[str] = []
            for path in [*paths, *stale_run_paths(conn, runs_dir)]:
                freed.extend(_delete_file_rows(conn, path))
            # A copy refused as a duplicate of a run whose stored file is gone gets its turn.
            _retry_refused_duplicates(conn, sorted(set(freed)))
            conn.execute("CHECKPOINT")
        finally:
            conn.close()

    mgr.force_restart(while_stopped=apply_offline)
