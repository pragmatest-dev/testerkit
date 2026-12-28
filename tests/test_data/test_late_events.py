"""Which events of an ended session the events index leaves out (#63).

An event is late when it happened after the session's earliest real end; the reaper's
(``derived``) end makes nothing late. Live writing and a rebuild from the event files hold
the same events, whatever order the events arrive in and whatever the files are called.

No daemon: live writing is :func:`_apply_batch`, which the put hook calls, and a rebuild
reads event files into a fresh index.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from itertools import permutations
from pathlib import Path
from uuid import UUID, uuid4

import duckdb
import pyarrow as pa
import pyarrow.ipc as ipc
import pytest
from pydantic import BaseModel

from testerkit.data._accumulator_pool import AccumulatorPool
from testerkit.data._duckdb_daemon import _apply_batch, _ensure_schema, _ingest_ipc_files
from testerkit.data.event_log import _IPC_SCHEMA, EVENT_LOG_SCHEMA_VERSION
from testerkit.data.events import (
    EVENT_CATALOG_VERSION,
    EVENT_CATALOG_VERSION_KEY,
    RunEnded,
    RunStarted,
    SessionEnded,
    SessionStarted,
)

_START = datetime(2026, 7, 2, 12, tzinfo=UTC)
_SCHEMA = _IPC_SCHEMA.with_metadata(
    {
        EVENT_CATALOG_VERSION_KEY: EVENT_CATALOG_VERSION.encode(),
        b"schema_version": EVENT_LOG_SCHEMA_VERSION.encode(),
    }
)
_END = "session.ended"
_REAPER = {"derived": True}


class _Row(BaseModel):
    """One event: ``writer`` is its file, ``offset`` its place in it, ``at`` its second."""

    id: str
    writer: str
    offset: int
    at: int
    event_type: str = "test.measurement"
    run_id: str | None = None
    payload: str = "{}"


def _table(sid: str, rows: Sequence[_Row]) -> pa.Table:
    data: dict[str, list[object]] = {name: [None] * len(rows) for name in _SCHEMA.names}
    data["id"] = [r.id for r in rows]
    data["event_type"] = [r.event_type for r in rows]
    data["occurred_at"] = [_START + timedelta(seconds=r.at) for r in rows]
    data["received_at"] = list(data["occurred_at"])
    data["session_id"] = [sid] * len(rows)
    data["run_id"] = [r.run_id for r in rows]
    data["writer_key"] = [r.writer for r in rows]
    data["event_offset"] = [r.offset for r in rows]
    data["json"] = [r.payload for r in rows]
    return pa.table(data, schema=_SCHEMA)


def _index() -> duckdb.DuckDBPyConnection:
    conn = duckdb.connect()
    _ensure_schema(conn)
    return conn


def _ids(conn: duckdb.DuckDBPyConnection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT id FROM events").fetchall()}


def _live(sid: str, arrivals: Sequence[_Row]) -> duckdb.DuckDBPyConnection:
    """The index after the rows arrive one at a time, in this order."""
    conn = _index()
    for row in arrivals:
        _apply_batch(conn, _table(sid, [row]))
    return conn


def _rebuilt(folder: Path, sid: str, rows: Sequence[_Row]) -> duckdb.DuckDBPyConnection:
    """A fresh index read from one event file for each writer, named after the writer."""
    day = folder / "events" / "2026-07-02"
    day.mkdir(parents=True)
    for writer in {r.writer for r in rows}:
        own = sorted((r for r in rows if r.writer == writer), key=lambda r: r.offset)
        with pa.OSFile(str(day / f"{sid}-{writer}.arrow"), "wb") as sink:
            with ipc.new_stream(sink, _SCHEMA) as stream:
                stream.write_table(_table(sid, own))
    conn = _index()
    _ingest_ipc_files(conn, folder / "events", threading.Lock())
    return conn


def _check(tmp_path: Path, rows: Sequence[_Row], kept: set[str]) -> None:
    """Every order of arrival, and a rebuild under both file orders, keep *kept*."""
    sid = str(uuid4())
    for arrivals in permutations(rows):
        assert _ids(_live(sid, arrivals)) == kept, [r.id for r in arrivals]
    assert _ids(_rebuilt(tmp_path / "as-named", sid, rows)) == kept
    other = {w: str(900 - n) for n, w in enumerate(sorted({r.writer for r in rows}))}
    renamed = [r.model_copy(update={"writer": other[r.writer]}) for r in rows]
    assert _ids(_rebuilt(tmp_path / "other-order", sid, renamed)) == kept


def test_workers_events_in_their_own_file_stay(tmp_path: Path) -> None:
    """The controller's file, with the end, is read first."""
    rows = [
        _Row(id="started", writer="100", offset=0, at=0, event_type="session.started"),
        _Row(id="end", writer="100", offset=1, at=30, event_type=_END),
        _Row(id="run", writer="200", offset=0, at=10, event_type="run.started"),
        _Row(id="run-end", writer="200", offset=1, at=20, event_type="run.ended"),
    ]
    _check(tmp_path, rows, {"started", "end", "run", "run-end"})


def test_several_sites_keep_what_happened_before_the_end(tmp_path: Path) -> None:
    rows = [
        _Row(id="end", writer="100", offset=0, at=30, event_type=_END),
        _Row(id="site0", writer="200", offset=0, at=10),
        _Row(id="site1", writer="300", offset=0, at=29),
        _Row(id="site1-late", writer="300", offset=1, at=31),
        _Row(id="site2", writer="400", offset=0, at=30),  # the same time is not late
        _Row(id="site2-late", writer="400", offset=1, at=40),
    ]
    _check(tmp_path, rows, {"end", "site0", "site1", "site2"})


def test_a_clock_set_back_drops_nothing_the_ending_writer_wrote_before_the_end(
    tmp_path: Path,
) -> None:
    rows = [
        _Row(id="before", writer="100", offset=0, at=50),
        _Row(id="end", writer="100", offset=1, at=30, event_type=_END),
        _Row(id="after", writer="100", offset=2, at=50),
    ]
    _check(tmp_path, rows, {"before", "end"})


def test_the_reapers_end_makes_nothing_late(tmp_path: Path) -> None:
    rows = [
        _Row(id="m", writer="200", offset=0, at=10),
        _Row(
            id="reaper", writer="999", offset=0, at=20, event_type=_END, payload=json.dumps(_REAPER)
        ),
        _Row(id="went-on", writer="200", offset=1, at=40),
    ]
    _check(tmp_path, rows, {"m", "reaper", "went-on"})


@pytest.mark.parametrize("reaped_at", [20, 60])
def test_a_real_end_sets_the_time_whatever_the_reaper_wrote(tmp_path: Path, reaped_at: int) -> None:
    rows = [
        _Row(
            id="reaper",
            writer="999",
            offset=0,
            at=reaped_at,
            event_type=_END,
            payload=json.dumps(_REAPER),
        ),
        _Row(id="between", writer="200", offset=0, at=30),
        _Row(id="end", writer="200", offset=1, at=40, event_type=_END),
        _Row(id="late", writer="300", offset=0, at=50),
    ]
    _check(tmp_path, rows, {"reaper", "between", "end"})


def test_the_earliest_real_end_sets_the_time(tmp_path: Path) -> None:
    rows = [
        _Row(id="first", writer="100", offset=0, at=20, event_type=_END),
        _Row(id="second", writer="200", offset=1, at=40, event_type=_END),
        _Row(id="between", writer="300", offset=0, at=30),
    ]
    _check(tmp_path, rows, {"first"})


def test_a_run_with_late_events_stays_listed_and_the_count_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    sid, run = str(uuid4()), str(uuid4())
    session, run_id = UUID(sid), UUID(run)

    def event(row_id: str, at: int, model: type, writer: str = "200", offset: int = 0) -> _Row:
        fields = {"session_id": session, "occurred_at": _START + timedelta(seconds=at)}
        if model in (RunStarted, RunEnded):
            fields["run_id"] = run_id
        if model is RunEnded:
            fields["outcome"] = "passed"
        built = model(**fields)
        return _Row(
            id=row_id,
            writer=writer,
            offset=offset,
            at=at,
            event_type=built.event_type,
            run_id=run if "run_id" in fields else None,
            payload=built.model_dump_json(),
        )

    arrivals = [
        event("started", 0, SessionStarted, "100"),
        event("run", 10, RunStarted),
        event("run-end", 50, RunEnded, offset=1),  # later than the end, and here before it
        event("end", 30, SessionEnded, "100", 1),
    ]

    with caplog.at_level(logging.WARNING):
        conn = _live(sid, arrivals)

    assert _ids(conn) == {"started", "run", "end"}
    assert conn.execute("SELECT run_id FROM unmaterialized_runs").fetchall() == [(run,)]
    pool = AccumulatorPool()
    for (payload,) in conn.execute("SELECT json FROM events ORDER BY event_number").fetchall():
        pool.dispatch(json.loads(payload))
    assert [row["run_id"] for row in pool.snapshot_run_rows()] == [run]
    assert [r.message for r in caplog.records if sid in r.message] == [
        f"Left 1 event(s) of session {sid} out of the index: they happened after its end"
    ]
