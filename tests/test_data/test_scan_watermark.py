"""Startup catch-up scans read the watermark's date folder, one day back, and
everything newer — never the whole history.

A file written while no daemon ran (its notify lost) must be indexed on the next
start; a run that crossed midnight lands in the older folder and must still be
found; a file dropped into a long-past folder waits for the explicit rebuild.
"""

from __future__ import annotations

import threading
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import pytest

from testerkit.data import _index_epoch
from testerkit.data._duckdb_daemon import _ensure_schema, _ingest_ipc_files
from tests.test_data.test_terminal_fence_replication import _events_ipc_file


def _day(offset: int) -> str:
    return (datetime.now(UTC).date() + timedelta(days=offset)).isoformat()


def _put(events_dir: Path, folder: str, name: str, event_id: str | None, *, at: int = 0) -> None:
    (events_dir / folder).mkdir(parents=True, exist_ok=True)
    _events_ipc_file(
        events_dir / folder / name,
        [{"id": event_id, "session_id": "s", "event_type": "measurement.recorded"}],
        at=at,
    )


def _ids(conn: duckdb.DuckDBPyConnection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT id FROM events").fetchall()}


def _start(conn: duckdb.DuckDBPyConnection, events_dir: Path) -> None:
    _ingest_ipc_files(conn, events_dir, threading.Lock())


def test_fresh_index_reconciles_every_folder_once(tmp_path: Path) -> None:
    conn = duckdb.connect()
    _ensure_schema(conn)
    _put(tmp_path, "2020-01-01", "a.arrow", "old")
    _put(tmp_path, _day(0), "b.arrow", "new")
    _start(conn, tmp_path)
    assert _ids(conn) == {"old", "new"}
    assert _index_epoch.get_scan_watermark(conn) == _day(0)


def test_a_file_written_while_the_daemon_was_down_is_indexed_on_next_start(tmp_path: Path) -> None:
    conn = duckdb.connect()
    _ensure_schema(conn)
    _start(conn, tmp_path)  # a first start: sets the watermark
    _put(tmp_path, _day(0), "late.arrow", "missed")  # no notify, no daemon
    _start(conn, tmp_path)
    assert _ids(conn) == {"missed"}


def test_a_run_that_crossed_midnight_in_yesterdays_folder_is_found(tmp_path: Path) -> None:
    conn = duckdb.connect()
    _ensure_schema(conn)
    _put(tmp_path, _day(0), "a.arrow", "today")
    _start(conn, tmp_path)  # watermark = today
    _put(tmp_path, _day(-1), "crossed.arrow", "crossed")  # lands in the older folder
    _start(conn, tmp_path)
    assert "crossed" in _ids(conn)


def test_a_file_in_an_older_folder_waits_for_the_explicit_rebuild(tmp_path: Path) -> None:
    conn = duckdb.connect()
    _ensure_schema(conn)
    _start(conn, tmp_path)
    _put(tmp_path, "2020-01-01", "dropped.arrow", "dropped")
    _start(conn, tmp_path)
    assert _ids(conn) == set()


def test_folders_to_scan_costs_the_downtime_not_the_history(tmp_path: Path) -> None:
    for name in ("2020-01-01", "2020-01-02", "2026-12-01", "2026-12-02", "_replicated"):
        (tmp_path / name).mkdir()
    watermark = "2026-12-02"
    folders, full = _index_epoch.folders_to_scan(tmp_path, watermark, today=date(2026, 12, 2))
    assert [f.name for f in folders] == ["2026-12-01", "2026-12-02"]
    assert not full
    everything, full = _index_epoch.folders_to_scan(tmp_path, None)
    assert full and [f.name for f in everything][:2] == ["2020-01-01", "2020-01-02"]


def test_the_watermark_never_passes_today(tmp_path: Path) -> None:
    conn = duckdb.connect()
    _ensure_schema(conn)
    future = tmp_path / "2999-01-01"
    future.mkdir()
    _index_epoch.bump_after_scan(conn, [future], today=date(2026, 12, 2))
    assert _index_epoch.get_scan_watermark(conn) == "2026-12-02"


def test_files_caught_up_together_are_fenced_as_if_read_one_by_one(tmp_path: Path) -> None:
    conn = duckdb.connect()
    _ensure_schema(conn)
    folder = tmp_path / _day(0)
    folder.mkdir()
    ending = [
        {"id": "m1", "session_id": "s", "event_type": "measurement.recorded"},
        {"id": "end", "session_id": "s", "event_type": "session.ended"},
    ]
    _events_ipc_file(folder / "a.arrow", ending)
    _put(tmp_path, _day(0), "b.arrow", "after-the-end", at=1)
    _start(conn, tmp_path)
    assert _ids(conn) == {"m1", "end"}


def test_one_bad_file_is_quarantined_without_losing_the_others(tmp_path: Path) -> None:
    conn = duckdb.connect()
    _ensure_schema(conn)
    _put(tmp_path, _day(0), "a.arrow", "first")
    _put(tmp_path, _day(0), "b.arrow", None)  # no id: the insert refuses the row
    _put(tmp_path, _day(0), "c.arrow", "last")
    with pytest.warns(UserWarning, match=r"Skipping bad data in b\.arrow"):
        _start(conn, tmp_path)
    assert _ids(conn) == {"first", "last"}
    ledger = conn.execute("SELECT path, status FROM _ingested ORDER BY path").fetchall()
    assert [(Path(p).name, status) for p, status in ledger] == [
        ("a.arrow", "ok"),
        ("b.arrow", "quarantined"),
        ("c.arrow", "ok"),
    ]
