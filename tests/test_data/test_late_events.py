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

from testerkit.data import _duckdb_daemon as daemon
from testerkit.data._accumulator_pool import AccumulatorPool
from testerkit.data._duckdb_daemon import (
    _apply_batch,
    _ensure_schema,
    _ingest_ipc_files,
    _insert_events,
)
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
    event_type: str = "measurement.recorded"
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
    _write_files(folder, sid, rows)
    conn = _index()
    _ingest_ipc_files(conn, folder / "events", threading.Lock())
    return conn


def _write_files(folder: Path, sid: str, rows: Sequence[_Row]) -> None:
    day = folder / "events" / "2026-07-02"
    day.mkdir(parents=True)
    for writer in {r.writer for r in rows}:
        own = sorted((r for r in rows if r.writer == writer), key=lambda r: r.offset)
        with pa.OSFile(str(day / f"{sid}-{writer}.arrow"), "wb") as sink:
            with ipc.new_stream(sink, _SCHEMA) as stream:
                stream.write_table(_table(sid, own))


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


def test_a_runs_own_end_counts_after_the_end_of_its_session(tmp_path: Path) -> None:
    rows = [
        _Row(id="end", writer="100", offset=0, at=30, event_type=_END),
        _Row(id="run-end", writer="200", offset=0, at=40, event_type="run.ended"),
        _Row(id="reading", writer="200", offset=1, at=40),
    ]
    _check(tmp_path, rows, {"end", "run-end"})


def test_several_sites_keep_what_happened_before_the_end(tmp_path: Path) -> None:
    rows = [
        _Row(id="end", writer="100", offset=0, at=30, event_type=_END),
        _Row(id="site0", writer="200", offset=0, at=29),
        _Row(id="site1", writer="300", offset=0, at=30),  # the same time is not late
        _Row(id="site1-late", writer="300", offset=1, at=31),
    ]
    _check(tmp_path, rows, {"end", "site0", "site1"})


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
        event("run-end", 50, RunEnded, offset=1),  # a run's own end is never late
        _Row(id="late", writer="200", offset=2, at=60, run_id=run),  # here before the end
        event("end", 30, SessionEnded, "100", 1),
    ]

    with caplog.at_level(logging.WARNING):
        conn = _live(sid, arrivals)

    assert _ids(conn) == {"started", "run", "run-end", "end"}
    assert conn.execute("SELECT run_id FROM unmaterialized_runs").fetchall() == [(run,)]
    pool = AccumulatorPool()
    for (payload,) in conn.execute("SELECT json FROM events ORDER BY event_number").fetchall():
        pool.dispatch(json.loads(payload))
    assert [row["run_id"] for row in pool.snapshot_run_rows()] == [run]
    assert [r.message for r in caplog.records if sid in r.message] == [
        f"Left 1 event(s) of session {sid} out of the index: they happened after its end. "
        "Later ones of this session are not logged."
    ]


def test_two_real_ends_at_the_same_time_leave_the_same_rows_in_every_order(
    tmp_path: Path,
) -> None:
    """The writer named first gives the end, whichever end arrives first."""
    sid = str(uuid4())
    rows = [
        _Row(id="end-a", writer="100", offset=0, at=30, event_type=_END),
        # Its own writer's end protects this row; the end that counts does not.
        _Row(id="set-back", writer="200", offset=0, at=50),
        _Row(id="end-b", writer="200", offset=1, at=30, event_type=_END),
    ]
    for arrivals in permutations(rows):
        conn = _live(sid, arrivals)
        assert _ids(conn) == {"end-a", "end-b"}, [r.id for r in arrivals]
        assert conn.execute("SELECT writer_key FROM sealed_sessions").fetchall() == [("100",)]
    assert _ids(_rebuilt(tmp_path, sid, rows)) == {"end-a", "end-b"}


def test_live_batches_of_several_rows_and_sessions() -> None:
    ended, other = str(uuid4()), str(uuid4())
    conn = _index()
    first = [
        _Row(id="early", writer="200", offset=0, at=10),
        _Row(id="after", writer="200", offset=1, at=40),
    ]
    second = [
        _Row(id="end", writer="100", offset=0, at=30, event_type=_END),
        _Row(id="on-time", writer="100", offset=1, at=20),
        _Row(id="late", writer="300", offset=0, at=31),
    ]
    elsewhere = _table(other, [_Row(id="other-after", writer="400", offset=0, at=40)])

    assert _apply_batch(conn, pa.concat_tables([_table(ended, first), elsewhere])) == (3, [])
    inserted, left_out = _apply_batch(conn, _table(ended, second))

    assert (inserted, left_out) == (2, ["late"])
    assert _ids(conn) == {"early", "end", "on-time", "other-after"}


def test_a_rebuild_in_several_groups_removes_rows_an_earlier_group_indexed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One file for each group, and both file orders: in one the end's file is read last."""
    monkeypatch.setattr(daemon._index_epoch, "GROUP_FILES", 1)
    rows = [
        _Row(id="early", writer="100", offset=0, at=10),
        _Row(id="after", writer="100", offset=1, at=40),
        _Row(id="end", writer="200", offset=0, at=30, event_type=_END),
    ]
    _check(tmp_path, rows, {"early", "end"})


_LATE = _Row(id="late", writer="200", offset=0, at=40, event_type="run.started", run_id="r")
_ENDING = _Row(id="end", writer="100", offset=0, at=30, event_type=_END)


def test_an_end_saved_between_reading_the_ends_and_inserting_still_counts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sid = str(uuid4())
    conn = _index()
    read_ends = daemon._ends_known
    raced = False

    def read_then_lose_the_race(cur, table):  # noqa: ANN001, ANN202
        nonlocal raced
        ends = read_ends(cur, table)
        if not raced:
            raced = True
            _apply_batch(conn.cursor(), _table(sid, [_ENDING]))  # the other writer
        return ends

    monkeypatch.setattr(daemon, "_ends_known", read_then_lose_the_race)

    assert _apply_batch(conn, _table(sid, [_LATE])) == (0, ["late"])
    assert _ids(conn) == {"end"}
    assert conn.execute("SELECT count(*) FROM unmaterialized_runs").fetchone() == (0,)


def test_reading_a_late_row_again_removes_it_from_the_index() -> None:
    sid = str(uuid4())
    conn = _live(sid, [_ENDING])
    _insert_events(conn, _table(sid, [_LATE]))  # a row that got past the rule
    conn.execute("INSERT INTO unmaterialized_runs VALUES ('r')")

    assert _apply_batch(conn, _table(sid, [_LATE])) == (0, ["late"])
    assert _ids(conn) == {"end"}
    assert conn.execute("SELECT count(*) FROM unmaterialized_runs").fetchone() == (0,)


def test_one_log_line_for_each_session(caplog: pytest.LogCaptureFixture) -> None:
    sid = str(uuid4())
    conn = _live(sid, [_ENDING])

    with caplog.at_level(logging.WARNING):
        for offset in range(3):
            late = _Row(id=f"late{offset}", writer="200", offset=offset, at=40)
            _apply_batch(conn, _table(sid, [late]))

    assert len([r for r in caplog.records if sid in r.message]) == 1


_COPY = _LATE.model_copy(update={"payload": json.dumps({"replicated": True})})


@pytest.mark.parametrize(
    "arrivals",
    [
        [[_ENDING], [_COPY], [_LATE]],
        [[_COPY], [_ENDING], [_LATE]],
        [[_ENDING], [_LATE], [_COPY]],
        [[_COPY], [_LATE], [_ENDING]],
        [[_LATE], [_ENDING], [_COPY]],
        [[_LATE], [_COPY], [_ENDING]],
        [[_LATE, _COPY], [_ENDING]],
        [[_COPY, _LATE], [_ENDING]],
        [[_LATE], [_COPY, _ENDING]],
        [[_COPY], [_LATE, _ENDING]],
    ],
    ids=lambda batches: "-then-".join(
        "+".join("copy" if r.payload != "{}" else r.id for r in batch) for batch in batches
    ),
)
def test_a_replicated_copy_of_a_late_event_stays(arrivals: list[list[_Row]]) -> None:
    sid = str(uuid4())
    conn = _index()

    for batch in arrivals:
        _apply_batch(conn, _table(sid, batch))

    assert _ids(conn) == {"end", "late"}
    assert conn.execute("SELECT run_id FROM unmaterialized_runs").fetchall() == [("r",)]


def _end_saved_after_the_first_read(
    monkeypatch: pytest.MonkeyPatch, conn: duckdb.DuckDBPyConnection
) -> None:
    """Another writer has committed ``_ENDING``'s time and not yet looked for late rows."""
    read_ends = daemon._ends_known
    raced = False

    def read(cur, table):  # noqa: ANN001, ANN202
        nonlocal raced
        ends = read_ends(cur, table)
        if not raced:
            raced = True
            at = int((_START + timedelta(seconds=_ENDING.at)).timestamp() * 1_000_000)
            sid = table.column("session_id")[0].as_py()
            conn.cursor().execute(
                "INSERT INTO sealed_sessions VALUES (?, ?, ?, ?)",
                [sid, at, _ENDING.writer, _ENDING.offset],
            )
        return ends

    monkeypatch.setattr(daemon, "_ends_known", read)


_NEW = _Row(id="new", writer="300", offset=0, at=10)


@pytest.mark.parametrize(
    ("indexed", "batch", "answer", "left"),
    [
        ([], [_NEW, _LATE], (1, ["late"]), {"new"}),
        ([_LATE], [_NEW, _LATE], (1, ["late"]), {"new"}),
        ([_LATE], [_LATE], (0, ["late"]), set()),
        ([_COPY], [_NEW, _LATE], (1, ["late"]), {"new", "late"}),
    ],
    ids=["new-and-late", "late-was-indexed", "only-the-indexed-row", "copy-was-indexed"],
)
def test_an_end_that_lands_during_a_write(
    monkeypatch: pytest.MonkeyPatch,
    indexed: list[_Row],
    batch: list[_Row],
    answer: tuple[int, list[str]],
    left: set[str],
) -> None:
    sid = str(uuid4())
    conn = _live(sid, indexed)
    _end_saved_after_the_first_read(monkeypatch, conn)

    assert _apply_batch(conn, _table(sid, batch)) == answer
    assert _ids(conn) == left


def test_an_end_waits_while_a_copy_takes_the_originals_place(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sid = str(uuid4())
    conn = _live(sid, [_LATE])
    write = daemon._many
    ending = threading.Thread(
        target=_apply_batch, args=(conn.cursor(), _table(sid, [_ENDING])), daemon=True
    )

    def write_with_an_end_arriving(cur, sql: str, rows) -> None:  # noqa: ANN001
        if sql.startswith("UPDATE events"):
            ending.start()
            ending.join(timeout=0.5)  # it waits for this write, so this times out
        write(cur, sql, rows)

    monkeypatch.setattr(daemon, "_many", write_with_an_end_arriving)
    _apply_batch(conn, _table(sid, [_COPY]))
    ending.join(timeout=10)

    assert _ids(conn) == {"end", "late"}


class _Killed(BaseException):
    """The writer stops here, past every ``except Exception``."""


def _before_the_removal(monkeypatch: pytest.MonkeyPatch) -> None:
    def stop(cur, ends):  # noqa: ANN001, ANN202
        raise _Killed

    monkeypatch.setattr(daemon, "_remove_late_rows", stop)


def _within_the_removal(monkeypatch: pytest.MonkeyPatch) -> None:
    delete = daemon._delete_rows

    def stop(cur, rows):  # noqa: ANN001, ANN202
        if not rows:
            return delete(cur, rows)
        cur.execute("DELETE FROM events WHERE id = ?", [rows[0][0]])
        raise _Killed

    monkeypatch.setattr(daemon, "_delete_rows", stop)


@pytest.mark.parametrize("interrupt", [_before_the_removal, _within_the_removal])
@pytest.mark.parametrize("again", ["sent", "read-from-file"])
def test_an_interrupted_removal_is_finished_when_the_end_arrives_again(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    interrupt,
    again: str,  # noqa: ANN001
) -> None:
    sid = str(uuid4())
    conn = _live(sid, [_LATE])
    _write_files(tmp_path, sid, [_ENDING])

    def arrive() -> None:
        if again == "sent":
            _apply_batch(conn, _table(sid, [_ENDING]))
        else:
            _ingest_ipc_files(conn, tmp_path / "events", threading.Lock())

    with monkeypatch.context() as patched:
        interrupt(patched)
        with pytest.raises(_Killed):
            arrive()
    arrive()

    assert _ids(conn) == {"end"}
    assert conn.execute("SELECT count(*) FROM unmaterialized_runs").fetchone() == (0,)


@pytest.mark.parametrize("conflict", [duckdb.TransactionException, duckdb.ConstraintException])
def test_an_insert_that_loses_to_another_writer_is_tried_again(
    conflict: type[duckdb.Error],
) -> None:
    """Two cursors that insert one id at once raise either of the two."""
    conn = _index()
    attempts = []

    class _LosesOnce:
        def execute(self, sql: str):  # noqa: ANN202
            attempts.append(sql)
            if len(attempts) == 1:
                raise conflict("duplicate key")
            return conn.execute(sql)

        def __getattr__(self, name: str):  # noqa: ANN204
            return getattr(conn, name)

    _insert_events(_LosesOnce(), _table(str(uuid4()), [_NEW]))  # type: ignore[arg-type]

    assert _ids(conn) == {"new"}
