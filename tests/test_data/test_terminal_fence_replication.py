"""Late events on the two write paths, and the ack a replication client reads (GH-62, GH-63).

Two write paths reach the events index — the live Flight put-hook and the
background IPC file-ingest — and they leave out the same late events (those timed
after their session's real end):

* **Put path:** the do_put ack carries a per-batch :class:`BatchDisposition`
  (``inserted`` / ``deduped`` / ``rejected_ids``), so a replication client advances
  its cursor on inserted/deduped only. A late event is rejected and reported; a
  ``replicated`` re-ingest of the same ended session is kept.
* **File-ingest path:** ingest judges rows by the ends the index holds and records
  any ``session.ended`` it reads, so a late event in an IPC file is left out on a
  later rebuild as the put path leaves it out.

The put-path test uses its own tmp daemon (like the write-resilience suite) so it
never disturbs the canonical daemon. The file-ingest tests drive
``_ingest_one_file`` against an in-memory DuckDB connection (like the
schema-dispatch suite) — no daemon, no shared data dir.
"""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import duckdb
import pyarrow as pa
import pyarrow.flight as flight
import pyarrow.ipc as ipc

from testerkit.data import duckdb_manager
from testerkit.data._duckdb_daemon import _ensure_schema as _ensure_events_schema
from testerkit.data._duckdb_daemon import _ingest_one_file as _ingest_events_file
from testerkit.data._duckdb_flight_server import FlightPutStream
from testerkit.data.event_log import _IPC_SCHEMA, EVENT_LOG_SCHEMA_VERSION
from testerkit.data.events import (
    EVENT_CATALOG_VERSION,
    EVENT_CATALOG_VERSION_KEY,
    TYPED_PAYLOAD_COLUMNS,
)

# --------------------------------------------------------------------------- #
# Put path (GH-62) — disposition ack + late events                            #
# --------------------------------------------------------------------------- #


def _put_batch(
    event_id: str, session_id: str, event_type: str, payload: str = "{}", *, at: int = 0
) -> pa.RecordBatch:
    """A one-row events batch carrying exactly the columns the insert selects, *at* seconds
    after one fixed time."""
    now = datetime(2026, 7, 2, tzinfo=UTC) + timedelta(seconds=at)
    cols: dict[str, pa.Array] = {
        "id": pa.array([event_id], pa.string()),
        "event_type": pa.array([event_type], pa.string()),
        "occurred_at": pa.array([now], pa.timestamp("us", tz="UTC")),
        "session_id": pa.array([session_id], pa.string()),
        "run_id": pa.array([None], pa.string()),
        "writer_key": pa.array(["w0"], pa.string()),
        "event_offset": pa.array([0], pa.int64()),
        "json": pa.array([payload], pa.string()),
    }
    for col in TYPED_PAYLOAD_COLUMNS:
        cols[col] = pa.array([None], pa.string())
    return pa.record_batch(cols)


def _query_event_ids(location: str) -> set[str]:
    client = flight.connect(location)
    try:
        table = client.do_get(flight.Ticket(b"events\0SELECT id FROM events")).read_all()
        return {row["id"] for row in table.to_pylist()}
    finally:
        client.close()


def _kill_daemon(events_dir: Path) -> None:
    import json
    import signal

    pid = json.loads((events_dir / "_duckdb.json").read_text())["pid"]
    os.kill(pid, signal.SIGKILL)
    try:
        os.waitpid(pid, 0)
    except (ChildProcessError, OSError):
        pass


def test_put_path_disposition_fences_producer_but_keeps_replicated(tmp_path: Path) -> None:
    """After a session ends, a late event is rejected and reported in the ack
    disposition, while a ``replicated`` re-ingest of the same session is kept — and
    the ack counts distinguish inserted / rejected."""
    events_dir = tmp_path / "events"
    events_dir.mkdir(parents=True)
    sid = str(uuid4())

    location = duckdb_manager.acquire(events_dir)
    put = FlightPutStream(
        location, "events", "events", reacquire=lambda: duckdb_manager.acquire(events_dir)
    )
    try:
        # End the session.
        put.write(_put_batch("seal", sid, "session.ended"))
        seal_disp = put.drain()
        assert len(seal_disp) == 1
        assert seal_disp[0].inserted == 1
        assert seal_disp[0].rejected_ids == []

        # A late event (rejected) then a replicated re-ingest (kept),
        # as two batches so each yields its own disposition in send order.
        put.write(_put_batch("revival", sid, "measurement.recorded", at=1))
        put.write(_put_batch("repl", sid, "measurement.recorded", '{"replicated": true}', at=1))
        disps = put.drain()
        assert len(disps) == 2

        revival_disp, repl_disp = disps
        assert revival_disp.inserted == 0
        assert revival_disp.rejected_ids == ["revival"]
        assert repl_disp.inserted == 1
        assert repl_disp.rejected_ids == []

        ids = _query_event_ids(location)
        assert "seal" in ids  # the end landed
        assert "repl" in ids  # replicated re-ingest was kept
        assert "revival" not in ids  # the late event was left out
    finally:
        put.close()
        try:
            _kill_daemon(events_dir)
        except (FileNotFoundError, KeyError, ProcessLookupError):
            pass


# --------------------------------------------------------------------------- #
# File-ingest path (GH-63) — same rule, records the ends it reads              #
# --------------------------------------------------------------------------- #


def _events_ipc_file(path: Path, rows: Sequence[Mapping[str, str | None]], *, at: int = 0) -> None:
    """Write a schema-stamped events IPC file (so ingest's version dispatch
    accepts it). Each row dict carries id / session_id / event_type / json. Every row
    happened *at* seconds after one fixed time."""
    meta = {
        EVENT_CATALOG_VERSION_KEY: EVENT_CATALOG_VERSION.encode(),
        b"schema_version": EVENT_LOG_SCHEMA_VERSION.encode(),
    }
    schema = _IPC_SCHEMA.with_metadata(meta)
    now = datetime(2026, 7, 2, tzinfo=UTC) + timedelta(seconds=at)
    n = len(rows)
    data: dict[str, list[object]] = {name: [None] * n for name in schema.names}
    data["id"] = [r["id"] for r in rows]
    data["event_type"] = [r["event_type"] for r in rows]
    data["occurred_at"] = [now] * n
    data["received_at"] = [now] * n
    data["session_id"] = [r["session_id"] for r in rows]
    data["json"] = [r.get("json", "{}") for r in rows]
    table = pa.table(data, schema=schema)
    with pa.OSFile(str(path), "wb") as sink, ipc.new_stream(sink, schema) as writer:
        writer.write_table(table)


def _ingested_ids(conn: duckdb.DuckDBPyConnection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT id FROM events").fetchall()}


def test_file_ingest_fences_presealed_producer_keeps_exempt(tmp_path: Path) -> None:
    """When the session has already ended, file-ingest leaves out the late row and keeps the
    exempt rows (derived + replicated) — the SAME outcome the put path produces (GH-63)."""
    conn = duckdb.connect()
    _ensure_events_schema(conn)
    sid = "S-INGEST"
    fpath = tmp_path / "sealed_session.arrow"
    _events_ipc_file(
        fpath,
        [
            {"id": "prod", "session_id": sid, "event_type": "measurement.recorded", "json": "{}"},
            {
                "id": "repl",
                "session_id": sid,
                "event_type": "measurement.recorded",
                "json": '{"replicated": true}',
            },
            {
                "id": "deriv",
                "session_id": sid,
                "event_type": "run.materialized",
                "json": '{"derived": true}',
            },
        ],
    )
    conn.execute("INSERT INTO sealed_sessions VALUES (?, 0, 'w9', 0)", [sid])
    _ingest_events_file(conn, fpath, os.stat(fpath))

    assert _ingested_ids(conn) == {"repl", "deriv"}  # "prod" fenced
    # ledger marks ok with the surviving row count, not quarantined.
    status = conn.execute(
        "SELECT status, row_count FROM _ingested WHERE path = ?", [str(fpath)]
    ).fetchone()
    assert status == ("ok", 2)
    conn.close()


def test_file_ingest_feeds_sealed_set(tmp_path: Path) -> None:
    """A ``session.ended`` read from an IPC file records the end, so later writes to that
    session are judged by it."""
    conn = duckdb.connect()
    _ensure_events_schema(conn)
    sid = "S-FEED"
    fpath = tmp_path / "closing_session.arrow"
    _events_ipc_file(
        fpath,
        [
            {"id": "m1", "session_id": sid, "event_type": "measurement.recorded", "json": "{}"},
            {"id": "end", "session_id": sid, "event_type": "session.ended", "json": "{}"},
        ],
    )
    _ingest_events_file(conn, fpath, os.stat(fpath))

    # Both rows happened no later than the end, so both land.
    assert _ingested_ids(conn) == {"m1", "end"}
    # …and the end is recorded for later writes.
    assert conn.execute("SELECT session_id FROM sealed_sessions").fetchall() == [(sid,)]
    conn.close()


def test_file_ingest_without_sealed_state_skips_fence(tmp_path: Path) -> None:
    """A session with no recorded end has nothing late, so everything is ingested."""
    conn = duckdb.connect()
    _ensure_events_schema(conn)
    sid = "S-NOFENCE"
    fpath = tmp_path / "no_fence.arrow"
    _events_ipc_file(
        fpath,
        [{"id": "only", "session_id": sid, "event_type": "measurement.recorded", "json": "{}"}],
    )
    _ingest_events_file(conn, fpath, os.stat(fpath))
    assert _ingested_ids(conn) == {"only"}
    conn.close()
