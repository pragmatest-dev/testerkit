"""How the runs index records a refused run file (Y218 158-162).

Real run files from the event pipeline, ingested into an in-memory index. Covers the real
cause being recorded (a failed statement inside the run's transaction must not be replaced
by "transaction is aborted"), a newer-format file being listed rather than half-stored,
the duplicate-run-id refusal, the in-the-moment retry, the start-time automatic retry, and
a refused row going away with its file.
"""

from __future__ import annotations

import json
import os
import shutil
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb
import pyarrow.parquet as pq
import pytest

from testerkit.data import _runs_duckdb_daemon as daemon
from testerkit.data._daemon_lifecycle import DaemonManager
from testerkit.data._run_refusals import IN_MOMENT_GAPS, RefusalReason, RetryQueue
from testerkit.data._runs_duckdb_daemon import IngestOutcome
from testerkit.data.schema_versions import KNOWN_SCHEMA_VERSIONS, SchemaStore
from tests.test_read_models import _Meas, _synthetic_run

NOT_STORED = RefusalReason.NOT_STORED
_STARTED = datetime(2026, 5, 31, 12, 0, tzinfo=UTC)


@pytest.fixture
def conn() -> Iterator[duckdb.DuckDBPyConnection]:
    c = duckdb.connect(":memory:")
    daemon._ensure_schema(c)
    daemon._create_inflight_tables(c)
    daemon._create_views(c)
    yield c
    c.close()


def _run_file(tmp_path: Path, serial: str = "SN-1") -> Path:
    path, _ = _synthetic_run(
        tmp_path,
        [_Meas(name="vout", value=3.3, low=3.0, high=3.6)],
        started=_STARTED,
        serial=serial,
    )
    return path


def _newer_format_file(tmp_path: Path) -> Path:
    """A real run file whose data-format stamp is newer than this TesterKit reads."""
    src = _run_file(tmp_path, "SN-NEW")
    table = pq.read_table(src)
    path = tmp_path / "newer.parquet"
    pq.write_table(table.replace_schema_metadata({b"schema_version": b"99.0"}), path)
    return path


def _ledger(conn: duckdb.DuckDBPyConnection, path: Path) -> dict[str, object] | None:
    cur = conn.execute(
        "SELECT status, reason, error, refused_version, run_id, uut_serial_number, attempts, "
        "next_retry_at FROM _ingested WHERE path = ?",
        [str(path)],
    )
    row = cur.fetchone()
    if row is None:
        return None
    return dict(zip([d[0] for d in cur.description], row, strict=True))


def _count(conn: duckdb.DuckDBPyConnection, table: str) -> int:
    row = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
    return row[0] if row else 0


# ── The real cause is recorded ───────────────────────────────────────────────


def test_a_failing_statement_is_recorded_not_the_aborted_transaction(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A real SQL error aborts DuckDB's transaction; the ledger must still say what failed."""
    path = _run_file(tmp_path)

    def fail(c: duckdb.DuckDBPyConnection, _paths: list[str], **_: object) -> None:
        c.execute("SELECT * FROM table_that_does_not_exist")

    monkeypatch.setattr(daemon, "_bulk_insert_steps", fail)

    outcome = daemon._ingest_run_file_atomic(conn, path, path.stat())

    row = _ledger(conn, path)
    assert outcome is IngestOutcome.REFUSED
    assert row is not None
    assert row["status"] == "quarantined" and row["reason"] == "not_stored"
    assert "table_that_does_not_exist" in str(row["error"])
    assert "aborted" not in str(row["error"]).lower()
    assert row["next_retry_at"] is None  # a TesterKit fault is not retried by itself
    assert _count(conn, "runs_materialized") == 0  # rolled back whole


def test_a_newer_format_file_is_listed_and_adds_no_rows(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Not stored half-way, and not turned into a permanent "unreadable" by a later insert."""
    path = _newer_format_file(tmp_path)

    def boom(*_a: object) -> None:
        raise AssertionError("a refused file must add no measurement or instrument rows")

    monkeypatch.setattr(daemon, "_bulk_insert_measurement_rows", boom)
    monkeypatch.setattr(daemon, "_bulk_insert_instrument_rows", boom)

    outcome = daemon._ingest_run_file_atomic(conn, path, path.stat())

    row = _ledger(conn, path)
    assert outcome is IngestOutcome.REFUSED
    assert row is not None
    assert (row["status"], row["reason"], row["refused_version"]) == (
        "quarantined",
        "newer_format",
        "99.0",
    )
    assert _count(conn, "measurements_materialized") == 0


def test_a_damaged_file_is_recorded_as_damaged_and_identified_by_its_name(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    path = tmp_path / "20260531T120000Z_081a168b_SN-BAD.parquet"
    path.write_bytes(b"PAR1 not really")

    outcome = daemon._ingest_run_file_atomic(conn, path, path.stat())

    row = _ledger(conn, path)
    assert outcome is IngestOutcome.REFUSED
    assert row is not None
    assert row["reason"] == "unreadable"
    assert (row["run_id"], row["uut_serial_number"]) == ("081a168b", "SN-BAD")
    assert row["next_retry_at"] is None


def test_a_refused_file_with_a_readable_footer_records_which_run_it_is(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    path = _newer_format_file(tmp_path)

    daemon._ingest_run_file_atomic(conn, path, path.stat())

    row = _ledger(conn, path)
    assert row is not None
    assert row["uut_serial_number"] == "SN-NEW"
    assert row["run_id"]


# ── Duplicate run id (Y218 161) ──────────────────────────────────────────────


def test_a_second_file_with_a_stored_run_id_is_refused_and_not_counted_twice(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    first = _run_file(tmp_path)
    copy = tmp_path / "copy.parquet"
    shutil.copy(first, copy)
    daemon._ingest_run_file_atomic(conn, first, first.stat())
    measurements = _count(conn, "measurements_materialized")

    outcome = daemon._ingest_run_file_atomic(conn, copy, copy.stat())

    row = _ledger(conn, copy)
    assert outcome is IngestOutcome.REFUSED
    assert row is not None
    assert (row["status"], row["reason"]) == ("quarantined", "not_stored")
    assert first.name in str(row["error"]) and copy.name in str(row["error"])
    assert "will not help" not in str(row["error"])
    assert "remove one copy" in str(row["error"]) and "rename" not in str(row["error"])
    assert row["next_retry_at"] is None
    assert _count(conn, "measurements_materialized") == measurements
    stored = conn.execute("SELECT file_path FROM runs_materialized").fetchall()
    assert stored == [(str(first),)]


def test_the_same_file_written_again_is_not_a_duplicate(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    path = _run_file(tmp_path)
    daemon._ingest_run_file_atomic(conn, path, path.stat())
    conn.execute("DELETE FROM _ingested")  # re-written file: same path, new mtime/size

    assert daemon._ingest_run_file_atomic(conn, path, path.stat()) is IngestOutcome.ADDED


def test_a_duplicate_inside_one_batch_is_refused(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    first = _run_file(tmp_path)
    copy = tmp_path / "zz_copy.parquet"
    shutil.copy(first, copy)
    entries = [(str(p), p.stat().st_mtime, p.stat().st_size, p.stat()) for p in (first, copy)]

    daemon._ingest_file_batch(conn, entries, collect_run_ids=False)

    statuses = {
        Path(p).name: s for p, s in conn.execute("SELECT path, status FROM _ingested").fetchall()
    }
    assert sorted(statuses.values()) == ["ok", "quarantined"]
    assert _count(conn, "runs_materialized") == 1


def test_a_duplicate_whose_other_file_is_gone_is_not_a_duplicate_and_leaves_no_old_rows(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    first = _run_file(tmp_path)
    moved = tmp_path / "moved.parquet"
    shutil.copy(first, moved)
    daemon._ingest_run_file_atomic(conn, first, first.stat())
    measurements = _count(conn, "measurements_materialized")
    first.unlink()

    assert daemon._ingest_run_file_atomic(conn, moved, moved.stat()) is IngestOutcome.ADDED

    assert conn.execute("SELECT file_path FROM runs_materialized").fetchall() == [(str(moved),)]
    assert _count(conn, "measurements_materialized") == measurements  # never counted twice
    assert _ledger(conn, first) is None


def test_a_file_is_never_a_duplicate_of_itself_under_another_spelling(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    path = _run_file(tmp_path)
    daemon._ingest_run_file_atomic(conn, path, path.stat())
    spelled = str(path.parent / "." / path.name)

    assert daemon._duplicate_run_files(conn, [spelled]) == {}


def test_a_failed_batch_duplicate_check_is_logged_and_falls_back_to_each_file(
    conn: duckdb.DuckDBPyConnection,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    first = _run_file(tmp_path)
    copy = tmp_path / "zz_copy.parquet"
    shutil.copy(first, copy)
    daemon._ingest_run_file_atomic(conn, first, first.stat())
    real = daemon._duplicate_run_files

    def fail_for_sets(c: duckdb.DuckDBPyConnection, paths: list[str]) -> dict[str, str]:
        if len(paths) > 1:
            raise duckdb.IOException("one bad file in the set")
        return real(c, paths)

    monkeypatch.setattr(daemon, "_duplicate_run_files", fail_for_sets)
    other = _run_file(tmp_path, "SN-2")
    entries = [(str(p), p.stat().st_mtime, p.stat().st_size, p.stat()) for p in (copy, other)]

    with caplog.at_level("WARNING"):
        daemon._ingest_file_batch(conn, entries, collect_run_ids=False)

    assert "Duplicate run-id check over 2 files failed" in caplog.text
    assert (_ledger(conn, copy) or {}).get("reason") == "not_stored"  # still caught as a duplicate
    assert (_ledger(conn, other) or {}).get("status") == "ok"


# ── In-the-moment retry (Y218 159) ───────────────────────────────────────────


def _unavailable(monkeypatch: pytest.MonkeyPatch, exc: BaseException) -> None:
    def fail(_fkey: str) -> None:
        raise exc

    monkeypatch.setattr(daemon, "_refuse_parquet_version", fail)


def test_a_briefly_unreadable_file_is_queued_then_recorded_after_ten_tries(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _run_file(tmp_path)
    _unavailable(monkeypatch, PermissionError(13, "Permission denied"))
    retries = RetryQueue()

    for attempt in range(len(IN_MOMENT_GAPS)):
        outcome = daemon._ingest_run_file_atomic(
            conn, path, path.stat(), retries=retries, attempt=attempt
        )
        assert outcome is IngestOutcome.RETRY_LATER
        assert _ledger(conn, path) is None  # nothing recorded while it may still work
        assert len(retries) == 1

    last = daemon._ingest_run_file_atomic(
        conn, path, path.stat(), retries=retries, attempt=len(IN_MOMENT_GAPS)
    )

    row = _ledger(conn, path)
    assert last is IngestOutcome.REFUSED
    assert row is not None
    assert (row["reason"], row["attempts"]) == ("not_stored", 0)
    assert "Permission denied" in str(row["error"])
    assert row["next_retry_at"] is not None  # temporary cause: tried again at start-up


def test_a_damaged_file_is_never_retried_in_the_moment(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    path = tmp_path / "bad.parquet"
    path.write_bytes(b"junk")
    retries = RetryQueue()

    outcome = daemon._ingest_run_file_atomic(conn, path, path.stat(), retries=retries)

    assert outcome is IngestOutcome.REFUSED
    assert len(retries) == 0


def test_a_vanished_file_is_rechecked_once_and_not_recorded(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _run_file(tmp_path)
    _unavailable(monkeypatch, FileNotFoundError(2, "gone"))
    retries = RetryQueue()

    first = daemon._ingest_run_file_atomic(conn, path, path.stat(), retries=retries)
    assert first is IngestOutcome.RETRY_LATER
    (queued,) = retries._entries.values()
    assert queued.recheck is True
    retries._entries.clear()  # the queued re-check is run by hand below
    second = daemon._ingest_run_file_atomic(
        conn, path, path.stat(), retries=retries, recheck=queued.recheck
    )

    assert second is IngestOutcome.GONE
    assert _ledger(conn, path) is None


# ── Start-time automatic retry (Y218 160) ────────────────────────────────────


def _park(
    conn: duckdb.DuckDBPyConnection,
    path: Path,
    *,
    reason: str = "not_stored",
    next_retry_at: datetime | None,
    attempts: int = 0,
) -> None:
    daemon._mark_ingested(
        conn,
        str(path),
        path.stat(),
        "quarantined",
        "Permission denied",
        reason=daemon.RefusalReason(reason),
        attempts=attempts,
        next_retry_at=next_retry_at,
    )


def test_a_parked_run_whose_time_has_come_is_added_at_start(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    path = _run_file(tmp_path)
    _park(conn, path, next_retry_at=datetime.now(UTC) - timedelta(minutes=1))

    daemon._retry_not_added_runs(conn, threading.Lock())

    row = _ledger(conn, path)
    assert row is not None and row["status"] == "ok"
    assert _count(conn, "runs_materialized") == 1


def test_a_parked_run_waits_for_its_gap(conn: duckdb.DuckDBPyConnection, tmp_path: Path) -> None:
    path = _run_file(tmp_path)
    _park(conn, path, next_retry_at=datetime.now(UTC) + timedelta(hours=1))

    daemon._retry_not_added_runs(conn, threading.Lock())

    row = _ledger(conn, path)
    assert row is not None and row["status"] == "quarantined"
    assert _count(conn, "runs_materialized") == 0


def test_a_run_with_no_saved_retry_is_left_alone(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    path = _run_file(tmp_path)
    _park(conn, path, next_retry_at=None)

    daemon._retry_not_added_runs(conn, threading.Lock())

    row = _ledger(conn, path)
    assert row is not None and row["status"] == "quarantined"


def test_a_failed_automatic_try_counts_and_doubles_the_gap(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _run_file(tmp_path)
    _park(conn, path, next_retry_at=datetime.now(UTC) - timedelta(minutes=1))
    _unavailable(monkeypatch, PermissionError(13, "Permission denied"))

    before = datetime.now(UTC)
    daemon._retry_not_added_runs(conn, threading.Lock())

    row = _ledger(conn, path)
    assert row is not None
    assert row["attempts"] == 1
    gap = row["next_retry_at"] - before  # type: ignore[operator]
    assert timedelta(minutes=9) < gap < timedelta(minutes=11)


def test_a_cloud_only_placeholder_is_not_opened(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _run_file(tmp_path)
    _park(conn, path, next_retry_at=datetime.now(UTC) - timedelta(minutes=1))
    monkeypatch.setattr(daemon, "is_cloud_placeholder", lambda _p: True)

    daemon._retry_not_added_runs(conn, threading.Lock())

    row = _ledger(conn, path)
    assert row is not None and row["status"] == "quarantined"


# ── A refused row goes with its file ─────────────────────────────────────────


def test_deleting_a_refused_file_clears_its_entry_at_the_next_scan(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    runs_dir = tmp_path / "runs"
    folder = runs_dir / "2026-05-31"
    folder.mkdir(parents=True)
    bad = folder / "20260531T120000Z_081a168b_SN-BAD.parquet"
    bad.write_bytes(b"junk")
    lock = threading.Lock()
    daemon._ingest_parquet_files(conn, runs_dir, lock)
    assert _ledger(conn, bad) is not None

    os.unlink(bad)
    daemon._ingest_parquet_files(conn, runs_dir, lock)

    assert _ledger(conn, bad) is None


def test_a_run_copied_into_an_older_folder_is_indexed_by_a_scan_of_every_folder(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    """The catch-up scan reads only the folders near its watermark; ``testerkit data index
    build`` asks for every folder, so a run copied in from another bench is not missed."""
    runs_dir = tmp_path / "runs"
    recent, older = runs_dir / "2026-12-20", runs_dir / "2026-05-31"
    recent.mkdir(parents=True), older.mkdir()
    shutil.copy(
        _run_file(tmp_path / "a", "SN-RECENT"), recent / "20261220T120000Z_a_SN-RECENT.parquet"
    )
    lock = threading.Lock()
    daemon._ingest_parquet_files(conn, runs_dir, lock)
    copied = older / "20260531T120000Z_b_SN-COPIED.parquet"
    shutil.copy(_run_file(tmp_path / "b", "SN-COPIED"), copied)

    daemon._ingest_parquet_files(conn, runs_dir, lock)
    assert _ledger(conn, copied) is None  # the catch-up scan does not look there
    daemon._ingest_parquet_files(conn, runs_dir, lock, every_folder=True)

    row = _ledger(conn, copied)
    assert row is not None and row["status"] == "ok"


# ── A queued retry on the live path (Y218 159) ───────────────────────────────


class _Recorder:
    def __init__(self) -> None:
        self.announced: list[tuple[str, str]] = []
        self.failed: list[str] = []
        self.awaiting = daemon.AwaitingIngest(
            announce=lambda _acc, run_id, path: self.announced.append((run_id, path)),
            mark_failed=lambda _acc, run_id: self.failed.append(run_id),
        )


def test_a_live_run_whose_file_is_queued_for_retry_is_neither_announced_nor_closed() -> None:
    rec = _Recorder()
    rec.awaiting.expect("/runs/a.parquet", object(), "run-a")  # type: ignore[arg-type]

    rec.awaiting.settle("/runs/a.parquet", IngestOutcome.RETRY_LATER)

    assert rec.announced == [] and rec.failed == []  # stays in the overlay
    assert len(rec.awaiting) == 1


def test_a_queued_live_run_is_announced_once_when_a_retry_adds_it() -> None:
    rec = _Recorder()
    rec.awaiting.expect("/runs/a.parquet", object(), "run-a")  # type: ignore[arg-type]
    rec.awaiting.settle("/runs/a.parquet", IngestOutcome.RETRY_LATER)

    rec.awaiting.settle("/runs/a.parquet", IngestOutcome.ADDED)
    rec.awaiting.settle("/runs/a.parquet", IngestOutcome.ADDED)  # nothing left to announce

    assert rec.announced == [("run-a", "/runs/a.parquet")]
    assert rec.failed == [] and len(rec.awaiting) == 0


def test_a_queued_live_run_that_ends_not_added_is_closed_as_failed() -> None:
    rec = _Recorder()
    for outcome in (IngestOutcome.REFUSED, IngestOutcome.GONE):
        rec.awaiting.expect(f"/runs/{outcome}.parquet", object(), str(outcome))  # type: ignore[arg-type]
        rec.awaiting.settle(f"/runs/{outcome}.parquet", outcome)

    assert rec.failed == ["refused", "gone"] and rec.announced == []


def test_an_ingest_outcome_for_a_file_no_live_run_waits_on_is_ignored() -> None:
    rec = _Recorder()

    rec.awaiting.settle("/runs/swept.parquet", IngestOutcome.ADDED)
    rec.awaiting.settle("/runs/swept.parquet", IngestOutcome.REFUSED)

    assert rec.announced == [] and rec.failed == []


def test_the_retry_loop_survives_one_entry_that_raises() -> None:
    queue = RetryQueue()
    queue.schedule("boom", 1, 0.0)
    queue.schedule("fine", 1, 0.0)
    handled: list[str] = []
    stop = threading.Event()

    def retry_one(entry: object) -> None:
        path = entry.path  # type: ignore[attr-defined]
        if path == "boom":
            raise RuntimeError("database is locked")
        handled.append(path)
        if len(handled) == 2:
            stop.set()

    queue.schedule("later", 1, 0.0)
    thread = threading.Thread(
        target=daemon._drain_retries, args=(stop, queue, retry_one), kwargs={"poll": 0.01}
    )
    thread.start()
    thread.join(timeout=10)

    assert not thread.is_alive()
    assert sorted(handled) == ["fine", "later"]  # the entries after the failing one still ran


def test_a_pending_retry_keeps_the_daemon_from_idling_out(tmp_path: Path) -> None:
    class Manager(DaemonManager):
        _state_name = "s.json"
        _lock_name = "s.lock"
        _ready_name = "s.ready"
        _pid_name = "s.pid"

    (tmp_path / "s.json").write_text(json.dumps({"pid": os.getpid(), "refs": []}))
    pending = threading.Event()
    pending.set()
    thread = threading.Thread(
        target=Manager(tmp_path).monitor_refs,
        kwargs={"idle_timeout": 0.2, "poll_interval": 0.02, "busy": pending.is_set},
    )
    thread.start()

    thread.join(timeout=1.0)
    assert thread.is_alive()  # past the idle timeout, but a retry is still queued

    pending.clear()
    thread.join(timeout=10)
    assert not thread.is_alive()


# ── Identity survives a later failed retry ───────────────────────────────────


def test_a_failed_retry_keeps_the_identity_read_from_the_file(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _run_file(tmp_path)
    daemon._mark_ingested(conn, str(path), path.stat(), "quarantined", "x", reason=NOT_STORED)
    first = _ledger(conn, path)
    assert first is not None and first["uut_serial_number"] == "SN-1"
    assert len(str(first["run_id"])) > 8  # the full run id, from the file

    monkeypatch.setattr(daemon, "read_file_identity", lambda _p: None)  # file now in use
    daemon._mark_ingested(conn, str(path), path.stat(), "quarantined", "y", reason=NOT_STORED)

    again = _ledger(conn, path)
    assert again is not None
    assert (again["run_id"], again["uut_serial_number"]) == (
        first["run_id"],
        first["uut_serial_number"],
    )
    assert again["error"] == "y"


def test_a_replaced_file_that_will_not_open_is_identified_by_its_name_not_the_old_file(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "20260531T120000Z_081a168b_SN-OLD.parquet"
    pq.write_table(pq.read_table(_run_file(tmp_path)), path)
    daemon._mark_ingested(conn, str(path), path.stat(), "quarantined", "x", reason=NOT_STORED)
    path.write_bytes(b"replaced with something else entirely")
    monkeypatch.setattr(daemon, "read_file_identity", lambda _p: None)

    daemon._mark_ingested(conn, str(path), path.stat(), "quarantined", "y", reason=NOT_STORED)

    row = _ledger(conn, path)
    assert row is not None and row["run_id"] == "081a168b"


# ── A newer-format file is read again once this TesterKit knows its format ──


def test_a_newer_format_file_is_read_again_after_the_format_becomes_readable(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _newer_format_file(tmp_path)
    before = daemon._projection_fingerprint()
    assert daemon._ingest_run_file_atomic(conn, path, path.stat()) is IngestOutcome.REFUSED

    # "Upgrading": the format joins the whitelist, which forks the index epoch (a new
    # index file, so a new ledger).
    monkeypatch.setitem(
        KNOWN_SCHEMA_VERSIONS, SchemaStore.RUNS, KNOWN_SCHEMA_VERSIONS[SchemaStore.RUNS] | {"99.0"}
    )
    after = daemon._projection_fingerprint()
    fresh = duckdb.connect(":memory:")
    daemon._ensure_schema(fresh)
    daemon._create_inflight_tables(fresh)
    daemon._create_views(fresh)
    try:
        assert after != before
        assert daemon._index_file_name(after) != daemon._index_file_name(before)
        assert daemon._ingest_run_file_atomic(fresh, path, path.stat()) is IngestOutcome.ADDED
        assert _count(fresh, "runs_materialized") == 1
    finally:
        fresh.close()


def test_batched_ledger_write_matches_the_per_file_write(tmp_path: Path) -> None:
    """One INSERT for a batch's ``ok`` files writes the same `_ingested` rows as one per
    file, including over a row already there (the re-ingest upsert)."""
    entries = []
    for i in range(3):
        path = tmp_path / f"run{i}.parquet"
        path.write_bytes(b"x" * (i + 1))
        entries.append((str(path), 0.0, 0, os.stat(path)))
    per_file = duckdb.connect(":memory:")
    batched = duckdb.connect(":memory:")
    for conn in (per_file, batched):
        daemon._ensure_schema(conn)
        daemon._mark_ingested(conn, entries[0][0], entries[0][3], "quarantined", "was bad")
    for entry in entries:
        daemon._mark_ingested(per_file, entry[0], entry[3], "ok")
    daemon._mark_ingested_ok(batched, entries)

    columns = (
        "path, mtime, size, row_count, status, error, reason, refused_version, run_id, "
        "started_at, uut_serial_number, project_name, station_name, attempts, next_retry_at"
    )
    query = f"SELECT {columns} FROM _ingested ORDER BY path"
    assert batched.execute(query).fetchall() == per_file.execute(query).fetchall()


# ── Duplicates get their turn (M7) ───────────────────────────────────────────


def _entries(*paths: Path) -> list[tuple[str, float, int, os.stat_result]]:
    return [(str(p), p.stat().st_mtime, p.stat().st_size, p.stat()) for p in paths]


def test_a_second_copy_in_a_batch_is_stored_when_the_first_copy_fails(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = _run_file(tmp_path)
    a, b = tmp_path / "a_copy.parquet", tmp_path / "b_copy.parquet"
    shutil.copy(src, a)
    shutil.copy(src, b)
    src.unlink()
    real = daemon._bulk_insert_runs

    def fail_for_a(
        c: duckdb.DuckDBPyConnection, paths: list[str], staged: str | None = None
    ) -> None:
        if str(a) in paths:
            raise duckdb.IOException("IO Error: the first copy is damaged")
        real(c, paths, staged=staged)

    monkeypatch.setattr(daemon, "_bulk_insert_runs", fail_for_a)

    daemon._ingest_file_batch(conn, _entries(a, b), collect_run_ids=False)

    assert conn.execute("SELECT file_path FROM runs_materialized").fetchall() == [(str(b),)]
    assert (_ledger(conn, b) or {}).get("status") == "ok"
    assert (_ledger(conn, a) or {}).get("status") == "quarantined"


def test_a_second_copy_in_a_batch_is_refused_once_the_first_is_stored(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    src = _run_file(tmp_path)
    a, b = tmp_path / "a_copy.parquet", tmp_path / "b_copy.parquet"
    shutil.copy(src, a)
    shutil.copy(src, b)
    src.unlink()

    ids = daemon._ingest_file_batch(conn, _entries(a, b), collect_run_ids=True)

    assert conn.execute("SELECT file_path FROM runs_materialized").fetchall() == [(str(a),)]
    row = _ledger(conn, b)
    assert row is not None and row["reason"] == "not_stored"
    assert "will not help" not in str(row["error"])
    assert len(ids) == 1


def test_a_copy_refused_as_a_duplicate_is_tried_again_when_the_stored_file_goes(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    src = _run_file(tmp_path)
    folder = tmp_path / "runs" / "2026-05-31"
    folder.mkdir(parents=True)
    a, b = folder / "a_copy.parquet", folder / "b_copy.parquet"
    shutil.copy(src, a)
    shutil.copy(src, b)
    src.unlink()
    lock = threading.Lock()
    daemon._ingest_parquet_files(conn, tmp_path / "runs", lock)
    assert (_ledger(conn, a) or {}).get("status") == "ok"
    assert (_ledger(conn, b) or {}).get("reason") == "not_stored"

    a.unlink()
    with pytest.warns(UserWarning, match="gone from disk"):
        daemon._ingest_parquet_files(conn, tmp_path / "runs", lock)

    assert conn.execute("SELECT file_path FROM runs_materialized").fetchall() == [(str(b),)]
    assert (_ledger(conn, b) or {}).get("status") == "ok"
