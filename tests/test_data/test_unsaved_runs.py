"""A run whose file can't be written is listed with the refused runs and tried again (#343).

The functions of the runs and events services are called in-process on in-memory DuckDB
indexes, with a stand-in for the events service built on its real write path.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import duckdb
import pyarrow as pa
import pyarrow.flight as flight
import pyarrow.parquet as pq
import pytest

from testerkit.analysis.runs_query import RunsQuery
from testerkit.data import _duckdb_daemon as events_daemon
from testerkit.data import _event_json, refused_runs
from testerkit.data import _runs_duckdb_daemon as daemon
from testerkit.data._accumulator_pool import AccumulatorPool
from testerkit.data._atomic import atomic_write_table
from testerkit.data._event_json import read_event_json, write_event_json
from testerkit.data._event_reader import EventReader
from testerkit.data._flight_query import FlightQueryClient
from testerkit.data._ipc_writer import read_ipc_batches
from testerkit.data._run_refusals import RefusalReason, RetryQueue
from testerkit.data.backends import parquet
from testerkit.data.event_log import EventLog
from testerkit.data.event_store import EventStore, _parse_event_row
from testerkit.data.events import (
    TYPED_PAYLOAD_COLUMNS,
    EventBase,
    RunEnded,
    RunMaterialized,
    RunStarted,
    StepEnded,
    StepStarted,
)
from testerkit.data.retention import FORWARD_TOKEN_KEY
from testerkit.data.run_store import RunStore
from testerkit.replication import _stamp_replicated

_AT = datetime(2026, 5, 31, 12, 0, tzinfo=UTC)


def _rows(conn: duckdb.DuckDBPyConnection, sql: str, *args: Any) -> list[dict[str, Any]]:
    cur = conn.execute(sql, list(args))
    names = [c[0] for c in cur.description]
    return [dict(zip(names, row, strict=True)) for row in cur.fetchall()]


class _Events:
    """The events service: its real write path and derived state, in memory."""

    def __init__(self) -> None:
        self.conn = duckdb.connect(":memory:")
        events_daemon._ensure_schema(self.conn)
        events_daemon._stamp_index_meta(self.conn)
        self._offset = 0
        self.loaded = True

    def caught_up(self) -> bool:
        return self.loaded

    def close(self) -> None:
        pass

    def put(
        self, event_type: str, session: str, run: str, payload: str, at: datetime | None = None
    ) -> None:
        self._offset += 1
        columns = {
            "id": pa.array([str(uuid4())], pa.string()),
            "event_type": pa.array([event_type], pa.string()),
            "occurred_at": pa.array(
                [at or _AT + timedelta(microseconds=self._offset)], pa.timestamp("us", tz="UTC")
            ),
            "session_id": pa.array([session], pa.string()),
            "run_id": pa.array([run], pa.string()),
            "writer_key": pa.array(["w0"], pa.string()),
            "event_offset": pa.array([self._offset], pa.int64()),
            "json": pa.array([payload], pa.string()),
        }
        for col in TYPED_PAYLOAD_COLUMNS:
            columns[col] = pa.array([None], pa.string())
        events_daemon._apply_batch(self.conn, pa.table(columns))

    def emit(self, event: EventBase) -> None:
        self.put(
            str(getattr(event, "event_type")),  # noqa: B009 - each subclass declares it
            str(event.session_id),
            str(getattr(event, "run_id", "")),
            write_event_json(event),
        )

    def events(
        self, *, run_id: UUID | None = None, event_type: str | None = None
    ) -> list[dict[str, Any]]:
        sql = "SELECT * FROM events WHERE run_id = ?"
        args: list[Any] = [str(run_id)]
        if event_type:
            sql += " AND event_type = ?"
            args.append(event_type)
        return [
            _parse_event_row(r) for r in _rows(self.conn, sql + " ORDER BY event_offset", *args)
        ]

    def open_runs(self) -> list[str]:
        return [
            str(r[0]) for r in self.conn.execute("SELECT * FROM unmaterialized_runs").fetchall()
        ]

    def replay(self) -> list[dict[str, Any]]:
        """What a reader gets when it attaches."""
        stub = SimpleNamespace(
            _event_logs={},
            _put_stream=SimpleNamespace(drain=lambda: None),
            _flight_query=lambda sql: _rows(self.conn, sql),
        )
        return EventStore.events_for_unmaterialized_runs(stub)  # type: ignore[arg-type]


class _Bench:
    """A runs service (index, pool, saver) beside one events service."""

    def __init__(self, events: _Events, runs_dir: Path) -> None:
        self.events = events
        self.runs_dir = runs_dir
        self.conn = duckdb.connect(":memory:")
        daemon._ensure_schema(self.conn)
        daemon._create_inflight_tables(self.conn)
        daemon._create_views(self.conn)
        self.pool = AccumulatorPool()
        self.lock = threading.Lock()
        self.saver = daemon.RunSaver(
            self.conn,
            self.lock,
            runs_dir,
            self.pool,
            RetryQueue(),
            event_store=lambda: events,
        )

    def attach(self) -> None:
        """Replay the open runs and save the finished ones, as the service does."""
        finished = []
        for evt in self.events.replay():
            if self.saver.take(evt):
                self.pool.dispatch(evt)
        for run in self.events.open_runs():
            acc = self.pool.get(run)
            if acc is not None and acc._run_ended is not None:
                finished.append(run)
        for run in finished:
            self.saver.save(run)

    def query(self) -> RunsQuery:
        query = RunsQuery.__new__(RunsQuery)
        query._query_dicts = lambda sql: _rows(self.conn, sql)  # type: ignore[method-assign]
        return query

    def stored(self, run: str) -> int:
        row = self.conn.execute(
            "SELECT COUNT(*) FROM runs_materialized WHERE run_id = ?", [run]
        ).fetchone()
        assert row is not None
        return row[0]

    def files(self) -> list[Path]:
        return sorted(self.runs_dir.glob("*/*.parquet"))


@pytest.fixture
def events() -> Iterator[_Events]:
    found = _Events()
    yield found
    found.conn.close()


@pytest.fixture
def bench(events: _Events, tmp_path: Path) -> Iterator[_Bench]:
    found = _Bench(events, tmp_path)
    yield found
    found.conn.close()


def _finished_run(
    events: _Events, serial: str = "SN-1", inputs: dict[str, Any] | None = None
) -> str:
    session, run = uuid4(), uuid4()
    ids: dict[str, Any] = {"session_id": session, "run_id": run, "occurred_at": _AT}
    events.emit(
        RunStarted(
            **ids,
            uut_serial_number=serial,
            project_name="demo",
            station_hostname="bench-01",
        )
    )
    step = {"step_name": "test_a", "step_index": 0, "step_path": "test_a"}
    events.emit(StepStarted(**ids, **step, inputs=inputs or {}))
    events.emit(StepEnded(**ids, **step, outcome="passed"))
    events.emit(RunEnded(**ids, outcome="passed"))
    return str(run)


@pytest.fixture
def unwritable(monkeypatch: pytest.MonkeyPatch) -> dict[str, str | None]:
    """Writing a run file fails with the message in ``state["cause"]``."""
    state: dict[str, str | None] = {"cause": "Value too large"}
    real = daemon.materialize_run_to_parquet

    def write(*args: Any, **kwargs: Any) -> Path | None:
        if state["cause"]:
            raise OverflowError(state["cause"])
        return real(*args, **kwargs)

    monkeypatch.setattr(daemon, "materialize_run_to_parquet", write)
    return state


def test_a_run_that_cannot_be_written_is_listed(
    bench: _Bench, unwritable: dict[str, str | None]
) -> None:
    run = _finished_run(bench.events)

    bench.attach()

    [listed] = bench.query().refused_runs()
    assert listed.reason is RefusalReason.NOT_SAVED
    assert listed.reason_label == "Not saved"
    assert listed.run_id == run
    assert listed.uut_serial_number == "SN-1"
    assert listed.project_name == "demo"
    assert (listed.station_label, listed.station_hostname) == ("", "bench-01")
    assert listed.started_at == _AT
    assert listed.error == "OverflowError: Value too large"
    assert listed.file == ""
    assert bench.events.open_runs() == [run]
    assert bench.pool.get(run) is None


def test_the_notice_says_the_events_are_still_there(
    bench: _Bench, unwritable: dict[str, str | None]
) -> None:
    _finished_run(bench.events)
    bench.attach()

    assert bench.query().refused_files().notice_lines("data") == [
        "1 run in data could not be saved. `testerkit runs --refused` shows why; "
        "`testerkit runs add-again` tries it again."
    ]


def test_a_scan_of_the_run_files_keeps_it_listed(
    bench: _Bench, unwritable: dict[str, str | None]
) -> None:
    _finished_run(bench.events)
    bench.attach()

    daemon._ingest_parquet_files(
        bench.conn, bench.runs_dir, bench.lock, None, RetryQueue(), every_folder=True
    )

    assert bench.query().refused_files().not_saved == 1


def test_the_next_attach_saves_it_once(bench: _Bench, unwritable: dict[str, str | None]) -> None:
    run = _finished_run(bench.events)
    bench.attach()
    unwritable["cause"] = None

    bench.attach()
    bench.attach()

    assert bench.query().refused_runs() == []
    assert bench.stored(run) == 1
    assert len(bench.files()) == 1
    assert bench.events.open_runs() == []


def test_a_run_that_fails_again_stays_with_the_new_cause(
    bench: _Bench, unwritable: dict[str, str | None]
) -> None:
    run = _finished_run(bench.events)
    bench.attach()
    unwritable["cause"] = "Another cause"

    bench.attach()

    [listed] = bench.query().refused_runs()
    assert listed.error == "OverflowError: Another cause"
    assert bench.events.open_runs() == [run]


def test_a_failed_run_is_not_tried_in_a_loop(
    bench: _Bench, unwritable: dict[str, str | None]
) -> None:
    run = _finished_run(bench.events)
    bench.attach()

    bench.saver.save(run)  # what a second queued item of the same run does

    marks = bench.events.events(run_id=UUID(run), event_type="run.materialized")
    assert [m["materializer"] for m in marks] == ["unsaved"]
    assert bench.pool.get(run) is None


def test_the_replay_gives_the_mark_after_the_run(
    bench: _Bench, unwritable: dict[str, str | None]
) -> None:
    _finished_run(bench.events)
    bench.attach()

    assert bench.events.replay()[-1]["event_type"] == "run.materialized"


def _given_up_by_an_older_version(events: _Events) -> str:
    """A finished run that an older version closed as ``failed`` and forgot."""
    run = _finished_run(events)
    started = events.events(run_id=UUID(run), event_type="run.started")[0]
    events.emit(
        RunMaterialized(
            session_id=started["session_id"],
            run_id=UUID(run),
            materializer="failed",
            destination="",
        )
    )
    events.conn.execute("DELETE FROM unmaterialized_runs")  # as the older version did
    return run


def test_a_run_lost_by_an_older_version_comes_back_once(bench: _Bench) -> None:
    run = _given_up_by_an_older_version(bench.events)

    events_daemon._reopen_unsaved_runs(bench.events.conn, "9.0")
    assert bench.events.open_runs() == [run]
    bench.attach()

    assert bench.stored(run) == 1
    assert bench.events.open_runs() == []
    events_daemon._reopen_unsaved_runs(bench.events.conn, "9.1")
    assert bench.events.open_runs() == []


def test_lost_runs_are_looked_for_once_per_version(bench: _Bench) -> None:
    events_daemon._reopen_unsaved_runs(bench.events.conn, "9.0")
    run = _given_up_by_an_older_version(bench.events)

    events_daemon._reopen_unsaved_runs(bench.events.conn, "9.0")
    assert bench.events.open_runs() == []
    events_daemon._reopen_unsaved_runs(bench.events.conn, "9.1")
    assert bench.events.open_runs() == [run]


def test_an_old_failed_run_with_a_refused_file_is_not_written_again(
    bench: _Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _given_up_by_an_older_version(bench.events)
    events_daemon._reopen_unsaved_runs(bench.events.conn, "9.0")
    started = bench.events.events(run_id=UUID(run), event_type="run.started")[0]
    path = daemon.run_file_path(bench.runs_dir, _AT, str(started["run_id"]), "SN-1")
    path.parent.mkdir(parents=True)
    path.write_bytes(b"not a run file")

    bench.attach()

    assert path.read_bytes() == b"not a run file"
    [listed] = bench.query().refused_runs()
    assert listed.reason is RefusalReason.DAMAGED_FILE
    assert bench.events.open_runs() == []


class _Service:
    """The runs service at the end of the real ``RunStore``: only the Flight call is replaced."""

    def __init__(self, bench: _Bench) -> None:
        self.bench = bench
        self.attached: list[bool] = []
        self.started: list[str] = []

    def get_client(self) -> _Service:
        return self

    def do_put(self, descriptor: Any, schema: Any, options: Any = None) -> tuple[Any, Any]:
        bench, attached = self.bench, self.attached

        def write_batch(batch: pa.RecordBatch) -> None:
            daemon._put_run_files(
                bench.conn,
                bench.lock,
                batch.to_pylist(),
                bench.saver,
                RetryQueue(),
                lambda: attached.append(True),
            )

        writer = SimpleNamespace(write_batch=write_batch, close=lambda: None)
        return writer, SimpleNamespace(read=lambda: None)

    def close(self) -> None:
        pass

    def reset(self) -> None:
        raise AssertionError("the call to the runs service failed")


@pytest.fixture
def service(bench: _Bench, monkeypatch: pytest.MonkeyPatch) -> _Service:
    found = _Service(bench)

    def init(store: RunStore, **_: Any) -> None:
        store._flight = found  # type: ignore[assignment]

    def events_service(**_: Any) -> _Events:
        found.started.append("events")
        return bench.events

    class _Query:
        def __init__(self, **_: Any) -> None:
            self.refused_runs = bench.query().refused_runs
            self.get = lambda run_id: bench.stored(run_id) or None

        def __enter__(self) -> _Query:
            return self

        def __exit__(self, *_: object) -> None:
            pass

    monkeypatch.setattr(RunStore, "__init__", init)
    monkeypatch.setattr(RunStore, "__exit__", lambda *_: None)
    monkeypatch.setattr(refused_runs, "EventStore", events_service)
    monkeypatch.setattr(refused_runs, "RunsQuery", _Query)
    monkeypatch.setattr(daemon, "_events_daemon_alive", lambda _dir: True)
    return found


def test_add_again_saves_an_unsaved_run_and_adds_a_refused_file(
    bench: _Bench, service: _Service, unwritable: dict[str, str | None]
) -> None:
    other = _finished_run(bench.events, "SN-2")
    unwritable["cause"] = None
    bench.attach()
    [file] = bench.files()
    daemon._delete_file_rows(bench.conn, str(file))
    daemon._mark_ingested(
        bench.conn, str(file), file.stat(), "quarantined", "x", reason=RefusalReason.OTHER
    )
    unwritable["cause"] = "Value too large"
    run = _finished_run(bench.events)
    bench.attach()
    unwritable["cause"] = None
    bench.pool.dispatch(bench.events.events(run_id=UUID(run), event_type="run.started")[0])

    result = refused_runs.try_adding_refused_runs_again()

    assert (result.added, result.still_not_added, result.no_longer_on_disk) == (2, 0, 0)
    assert bench.stored(run) == 1
    assert bench.stored(other) == 1
    assert len(bench.files()) == 2
    assert service.started == ["events"]
    assert service.attached == [True]
    assert bench.pool.get(run) is None


def test_while_the_events_service_still_reads_a_run_stays_listed(
    bench: _Bench, service: _Service, unwritable: dict[str, str | None]
) -> None:
    run = _finished_run(bench.events)
    bench.attach()
    bench.events.conn.execute("DELETE FROM events")
    bench.events.loaded = False

    bench.saver.save(run)

    [listed] = bench.query().refused_runs()
    assert "still reading" in (listed.error or "")
    bench.events.loaded = True
    bench.saver.save(run)
    assert bench.query().refused_runs() == []


def test_a_run_whose_events_are_gone_leaves_the_list(
    bench: _Bench, unwritable: dict[str, str | None]
) -> None:
    run = _finished_run(bench.events)
    bench.attach()
    bench.events.conn.execute("DELETE FROM events")

    bench.saver.save(run)

    assert bench.query().refused_runs() == []
    assert bench.files() == []


@pytest.mark.parametrize(
    "event_type, payload",
    [
        pytest.param(
            "output.recorded",
            '{"event_type": "output.recorded", "value": ' + "9" * 5000 + "}",
            id="too long a number",
        ),
        pytest.param(
            "measurement.recorded", '{"event_type": "measurement.recorded"', id="cut short"
        ),
        pytest.param("step.ended", '{"event_type": "step.ended"}', id="wrong shape"),
        pytest.param("run.ended", '{"event_type": "run.ended"', id="the end itself"),
    ],
)
def test_a_run_with_an_event_that_cannot_be_read_is_not_saved_short(
    bench: _Bench, event_type: str, payload: str
) -> None:
    run = _finished_run(bench.events)
    started = bench.events.events(run_id=UUID(run), event_type="run.started")[0]
    bench.events.put(event_type, str(started["session_id"]), run, payload)
    next_run = _finished_run(bench.events, "SN-2")

    bench.attach()

    assert bench.stored(run) == 0
    [listed] = bench.query().refused_runs()
    assert listed.run_id == run
    assert event_type in (listed.error or "")
    assert bench.events.open_runs() == [run]
    assert bench.stored(next_run) == 1


def _no_events_service(bench: _Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bench.saver, "_event_store", lambda: None)


def _still_reading(bench: _Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bench.events, "loaded", False)


def _no_answer(bench: _Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(**_: Any) -> list[dict[str, Any]]:
        raise OSError("gone")

    monkeypatch.setattr(bench.events, "events", fail)


@pytest.mark.parametrize("not_now", [_no_events_service, _still_reading, _no_answer])
def test_a_run_waits_while_the_events_index_cannot_be_read(
    bench: _Bench, monkeypatch: pytest.MonkeyPatch, not_now: Any
) -> None:
    run = _finished_run(bench.events)

    with monkeypatch.context() as patch:
        not_now(bench, patch)
        bench.saver.save(run)
        bench.saver.retry_waiting()

        assert bench.saver.waiting == 1
        assert bench.files() == []
        assert bench.query().refused_runs() == []
    assert bench.events.events(run_id=UUID(run), event_type="run.materialized") == []

    bench.saver.retry_waiting()

    assert bench.stored(run) == 1
    assert bench.saver.waiting == 0


def test_what_is_saved_is_read_from_the_index_not_from_the_stream(bench: _Bench) -> None:
    run = _finished_run(bench.events)
    rows = bench.events.events(run_id=UUID(run))
    # The stream brought only the run's start and end.
    for row in rows:
        if row["event_type"] in ("run.started", "run.ended"):
            bench.pool.dispatch(row)

    bench.saver.save(run)

    assert bench.conn.execute("SELECT COUNT(*) FROM steps_materialized").fetchone() == (1,)


@pytest.mark.parametrize("mark", ["parquet", "empty", "refused"])
def test_a_run_with_its_mark_is_not_written_again(
    bench: _Bench, monkeypatch: pytest.MonkeyPatch, mark: str
) -> None:
    run = _finished_run(bench.events)
    started = bench.events.events(run_id=UUID(run), event_type="run.started")[0]
    ids: dict[str, Any] = {"session_id": started["session_id"], "run_id": UUID(run)}
    bench.events.emit(RunMaterialized(**ids, materializer=mark, destination=""))
    monkeypatch.setattr(daemon, "materialize_run_to_parquet", pytest.fail)

    bench.saver.save(run)

    assert bench.query().refused_runs() == []
    assert bench.saver.waiting == 0


@pytest.mark.parametrize(
    "saved_from, writes",
    [
        pytest.param("the abort", 2, id="saved as aborted: written again with the real end"),
        pytest.param("the real end", 1, id="the real end was already in the file"),
    ],
)
def test_only_a_run_saved_as_aborted_is_written_again_for_its_real_end(
    bench: _Bench, monkeypatch: pytest.MonkeyPatch, saved_from: str, writes: int
) -> None:
    run = _finished_run(bench.events)
    [real] = bench.events.events(run_id=UUID(run), event_type="run.ended")
    bench.events.conn.execute("DELETE FROM events WHERE event_type = 'run.ended'")
    ids: dict[str, Any] = {"session_id": real["session_id"], "run_id": UUID(run)}
    bench.events.emit(RunEnded(**ids, outcome="aborted", derived=True))
    end = RunEnded(**ids, outcome="passed", occurred_at=_AT + timedelta(minutes=1))
    written: list[str | None] = []
    real_write = daemon.materialize_run_to_parquet

    def write(*args: Any, **kwargs: Any) -> Path | None:
        written.append(kwargs.get("outcome"))
        return real_write(*args, **kwargs)

    monkeypatch.setattr(daemon, "materialize_run_to_parquet", write)
    if saved_from == "the real end":
        bench.events.emit(end)
    bench.saver.save(run)
    if saved_from == "the abort":
        bench.events.emit(end)

    bench.saver.save(run)
    bench.saver.save(run)

    assert len(written) == writes
    assert written[-1] == "passed"
    assert bench.conn.execute("SELECT outcome::VARCHAR FROM runs_materialized").fetchall() == [
        ("passed",)
    ]


def test_an_event_delivered_twice_counts_once(events: _Events) -> None:
    _finished_run(events)
    pool = AccumulatorPool()
    step_end = next(e for e in events.replay() if e["event_type"] == "step.ended")
    measured = {
        **step_end,
        "id": str(uuid4()),
        "event_type": "measurement.recorded",
        "measurement_name": "v",
        "value": 1.0,
    }

    pool.dispatch(measured)
    pool.dispatch(measured)

    [run_id] = events.open_runs()
    acc = pool.get(run_id)
    assert acc is not None
    assert len(acc._measurement_events) == 1


@pytest.mark.parametrize("read, ended", [(False, []), (True, ["s"])])
def test_no_session_is_ended_before_every_file_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, read: bool, ended: list[str]
) -> None:
    reaped: list[str] = []
    monkeypatch.setattr(
        events_daemon, "reap_abandoned_sessions", lambda *_, **__: reaped.append("s")
    )
    caught_up = threading.Event()
    if read:
        caught_up.set()

    events_daemon._reap_when_read(None, None, tmp_path, caught_up)  # type: ignore[arg-type]

    assert reaped == ended


@pytest.mark.parametrize(
    "indexes, delivered",
    [
        pytest.param(["a", "a"], ["old", "new"], id="same index: on from the last position"),
        pytest.param(["a", "b"], ["old", "after"], id="built again: read from the start"),
    ],
)
def test_the_watcher_reads_a_new_index_from_the_start(
    monkeypatch: pytest.MonkeyPatch, indexes: list[str], delivered: list[str]
) -> None:
    later = datetime.now(UTC) + timedelta(hours=1)
    #: What each index holds: (event_number, occurred_at, id).
    held = {
        "a": [[(7, later, "old")], [(7, later, "old"), (8, later, "new")]],
        "b": [[], [(1, _AT, "before the watcher"), (2, later, "after")]],
    }
    stop = threading.Event()
    seen: list[str] = []
    connections = iter(enumerate(indexes))

    def connect(_location: str) -> Any:
        turn, index = next(connections)

        def do_get(ticket: Any) -> Any:
            cursor = int(ticket.ticket.decode().rsplit("=", 1)[1])
            rows = [
                {"event_number": n, "occurred_at": at, "id": key}
                for n, at, key in held[index][turn]
                if n > cursor
            ]
            if turn == len(indexes) - 1:
                stop.set()
            batch = SimpleNamespace(data=SimpleNamespace(to_pylist=lambda: rows))
            return [] if not rows else _Stream(batch, stop)

        return SimpleNamespace(
            do_get=do_get,
            do_action=lambda *_, **__: [
                SimpleNamespace(body=pa.py_buffer(json.dumps({"index": index}).encode()))
            ],
            close=lambda: None,
        )

    class _Stream(list):  # type: ignore[type-arg]
        def __init__(self, batch: Any, stop: threading.Event) -> None:
            super().__init__([batch])

        def __iter__(self) -> Iterator[Any]:
            was_last = stop.is_set()
            stop.clear()
            yield from super().__iter__()
            if was_last:
                stop.set()

    def deliver(row: dict[str, Any], _last: int) -> int:
        seen.append(row["id"])
        return row["event_number"]

    store = EventStore.__new__(EventStore)
    store._location = ""
    store._watcher_stop = stop
    store._deliver_watched_row = deliver  # type: ignore[method-assign]
    monkeypatch.setattr("testerkit.data.event_store.flight.connect", connect)

    store._watch_loop(0, SimpleNamespace(retire=threading.Event(), reader=None, stop=lambda: None))  # type: ignore[arg-type]

    assert seen == delivered


def test_rows_read_after_the_service_is_ready_are_sent_with_the_marks_last(tmp_path: Path) -> None:
    events_dir = tmp_path / "events"
    session = uuid4()
    log = EventLog(events_dir, session)
    open_run, done_run = uuid4(), uuid4()
    for run in (open_run, done_run):
        ids: dict[str, Any] = {"session_id": session, "run_id": run}
        log.emit(RunStarted(**ids, uut_serial_number="SN"))
        log.emit(RunEnded(**ids, outcome="passed"))
    for run, why in ((open_run, "unsaved"), (done_run, "parquet")):
        log.emit(RunMaterialized(session_id=session, run_id=run, materializer=why, destination=""))
    log.close()
    conn = duckdb.connect(":memory:")
    events_daemon._ensure_schema(conn)
    events_daemon._stamp_index_meta(conn)
    sent: list[pa.Table] = []
    server = SimpleNamespace(_publish=lambda _db, table: sent.append(table))
    caught_up = threading.Event()

    events_daemon._catch_up(server, conn, events_dir, caught_up)  # type: ignore[arg-type]

    assert caught_up.is_set()
    [table] = sent
    assert set(table.column("run_id").to_pylist()) == {str(open_run)}
    assert table.column("event_type").to_pylist() == [
        "run.started",
        "run.ended",
        "run.materialized",
    ]
    conn.close()


def test_a_run_saved_as_aborted_whose_real_end_cannot_be_written_is_tried_again(
    events: _Events, tmp_path: Path, unwritable: dict[str, str | None]
) -> None:
    unwritable["cause"] = None
    run = _finished_run(events)
    events.conn.execute("DELETE FROM events WHERE event_type = 'run.ended'")
    started = events.events(run_id=UUID(run), event_type="run.started")[0]
    ids: dict[str, Any] = {"session_id": started["session_id"], "run_id": UUID(run)}
    events.emit(RunEnded(**ids, outcome="aborted", derived=True))
    first = _Bench(events, tmp_path)
    first.attach()
    events.emit(RunEnded(**ids, outcome="passed"))
    unwritable["cause"] = "disk full"

    first.saver.save(run)

    assert events.open_runs() == [run]
    [(cause,)] = first.conn.execute(
        "SELECT error FROM _ingested WHERE status = 'quarantined'"
    ).fetchall()
    assert cause.startswith("Its real end could not be saved: ")
    unwritable["cause"] = None
    first.attach()
    row = first.conn.execute("SELECT outcome FROM runs_materialized").fetchall()
    assert row == [("passed",)]
    assert events.open_runs() == []


def test_the_latest_mark_wins_whatever_order_they_arrive_in(events: _Events) -> None:
    run = _finished_run(events)
    for why, seconds in (("unsaved", 20), ("parquet", 10)):
        events.put(
            "run.materialized",
            str(uuid4()),
            run,
            f'{{"materializer": "{why}"}}',
            at=_AT + timedelta(seconds=seconds),
        )

    assert events.open_runs() == [run]


def test_the_same_cause_is_not_announced_twice(
    bench: _Bench, unwritable: dict[str, str | None]
) -> None:
    run = _finished_run(bench.events)
    bench.attach()
    bench.attach()

    marks = bench.events.events(run_id=UUID(run), event_type="run.materialized")
    assert len(marks) == 1


def test_an_unsaved_run_is_not_shown_while_it_is_tried_again(
    bench: _Bench, unwritable: dict[str, str | None]
) -> None:
    _finished_run(bench.events)
    bench.attach()
    bench.pool.take_delta()

    for evt in bench.events.replay():
        if bench.saver.take(evt):
            bench.pool.dispatch(evt)

    delta = bench.pool.take_delta()
    assert delta is not None
    assert delta.run_rows == [] and delta.step_rows == []


def test_json_that_is_no_event_raises_value_error() -> None:
    with pytest.raises(ValueError):
        read_event_json("[1, 2]")


def test_json_nested_too_deeply_raises_value_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def too_deep(_: str) -> object:  # how deep Python can read depends on the machine
        raise RecursionError

    # Only for this call: the run that this test is part of reads its own events.
    with monkeypatch.context() as patch, pytest.raises(ValueError):
        patch.setattr(_event_json, "loads_numbers", too_deep)
        read_event_json("{}")


def test_a_run_started_of_the_wrong_type_is_listed(bench: _Bench) -> None:
    run = str(uuid4())
    payload = json.dumps(
        {
            "event_type": "run.started",
            "session_id": str(uuid4()),
            "run_id": run,
            "uut_serial_number": "SN-9",
            "pid": "not a number",
        }
    )
    bench.events.put("run.started", str(uuid4()), run, payload)

    bench.attach()
    bench.saver.save(run)

    [listed] = bench.query().refused_runs()
    assert listed.run_id == run
    assert listed.uut_serial_number == "SN-9"
    assert "pid" in (listed.error or "")


def test_an_end_that_cannot_be_read_does_not_keep_a_run_open(tmp_path: Path) -> None:
    session, run = uuid4(), uuid4()
    log = EventLog(tmp_path, session)
    log.emit(RunEnded(session_id=session, run_id=run, outcome="passed"))
    log.close()
    [path] = tmp_path.glob("*/*.arrow")
    table = read_ipc_batches(path)
    assert table is not None
    broken = '{"event_type": "run.ended", "session_id": "x"}'
    table = table.set_column(
        table.schema.get_field_index("json"), "json", pa.array([broken], pa.string())
    )
    with pa.OSFile(str(path), "wb") as sink, pa.ipc.new_stream(sink, table.schema) as writer:
        writer.write_table(table)

    assert daemon._files_read_without_end(
        SimpleNamespace(ingest_files=lambda _paths: True),
        tmp_path,
        session_id=session,
        run_id=str(run),
    )


def test_a_run_saved_into_an_older_folder_asks_for_a_full_forward_check(
    events: _Events, tmp_path: Path
) -> None:
    runs_dir = tmp_path / "runs"
    bench = _Bench(events, runs_dir)
    marks = tmp_path / "events" / "_forward_watermarks.json"
    _finished_run(events)  # dated 2026-05-31, long past

    bench.attach()

    assert FORWARD_TOKEN_KEY in json.loads(marks.read_text())


def test_the_cause_names_the_step_and_the_input(
    bench: _Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = parquet.table_from_rows

    def table_from_rows(rows: list[dict[str, Any]], schema: pa.Schema) -> pa.Table:
        if any(e["name"] == "big" for row in rows for e in row.get("inputs") or []):
            raise OverflowError("too large")
        return real(rows, schema)

    monkeypatch.setattr(parquet, "table_from_rows", table_from_rows)
    run = _finished_run(bench.events, inputs={"big": 1})

    bench.attach()

    [listed] = bench.query().refused_runs()
    assert listed.run_id == run
    assert listed.error == "step test_a, input 'big': OverflowError: too large"


def test_a_run_with_nothing_to_write_leaves_the_list(
    bench: _Bench, unwritable: dict[str, str | None], monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _finished_run(bench.events)
    bench.attach()
    monkeypatch.setattr(daemon, "materialize_run_to_parquet", lambda *_, **__: None)

    bench.saver.save(run)

    assert bench.query().refused_runs() == []
    assert bench.files() == []


def test_an_old_failed_run_with_a_good_file_is_added_not_written(
    bench: _Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _given_up_by_an_older_version(bench.events)
    events_daemon._reopen_unsaved_runs(bench.events.conn, "9.0")
    other = _Bench(bench.events, bench.runs_dir)
    other.attach()  # writes the file the older version wrote
    bench.events.conn.execute(
        "DELETE FROM events WHERE event_type = 'run.materialized' AND json LIKE '%parquet%'"
    )
    bench.events.conn.execute("INSERT INTO unmaterialized_runs VALUES (?)", [run])
    monkeypatch.setattr(daemon, "materialize_run_to_parquet", pytest.fail)

    bench.attach()

    assert bench.stored(run) == 1
    other.conn.close()


def test_a_closing_mark_drops_the_run_from_the_pool(bench: _Bench) -> None:
    run = _finished_run(bench.events)
    for evt in bench.events.replay():
        bench.pool.dispatch(evt)

    bench.saver.take({"event_type": "run.materialized", "run_id": run, "materializer": "parquet"})

    assert bench.pool.get(run) is None


class _Stop(Exception):
    pass


def test_the_events_service_looks_for_lost_runs_when_it_starts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    looked: list[str] = []

    def stop(**_: Any) -> None:
        raise _Stop

    monkeypatch.setattr(
        events_daemon, "_reopen_unsaved_runs", lambda _conn, version: looked.append(version)
    )
    monkeypatch.setattr(events_daemon, "start_flight_server_in_daemon", stop)

    with pytest.raises(_Stop):
        events_daemon.daemon_run(tmp_path)

    assert len(looked) == 1


_HUGE = '{"event_type": "output.recorded", "value": ' + "9" * 5000 + "}"


def test_too_long_a_number_is_skipped_by_every_reader(tmp_path: Path) -> None:
    session = uuid4()
    log = EventLog(tmp_path, session)
    log.emit(RunStarted(session_id=session, run_id=uuid4()))
    log.flush()
    [path] = tmp_path.glob("*/*.arrow")
    log._ipc.buffer.append({"json": _HUGE, "event_type": "output.recorded", "id": str(uuid4())})
    found = log.events()
    log._ipc.buffer.clear()
    log.close()
    table = read_ipc_batches(path)
    assert table is not None
    table = table.set_column(
        table.schema.get_field_index("json"), "json", pa.array([_HUGE], pa.string())
    )
    with pa.OSFile(str(path), "wb") as sink, pa.ipc.new_stream(sink, table.schema) as writer:
        writer.write_table(table)

    assert [e["event_type"] for e in found] == ["run.started"]
    assert EventReader(path).read_new() == []
    assert '"replicated"' in _stamp_replicated(table).column("json")[0].as_py()


@pytest.mark.parametrize("payload", ["[1, 2]", "3", '"text"'])
def test_replication_passes_on_a_payload_that_is_no_event(payload: str) -> None:
    table = pa.table({"json": [payload]})

    assert _stamp_replicated(table).column("json").to_pylist() == [payload]


class _Actions(flight.FlightServerBase):
    """An events service that answers its two actions, in this process."""

    def do_action(self, context: Any, action: flight.Action) -> Iterator[flight.Result]:
        yield flight.Result(pa.py_buffer(json.dumps({"caught_up": True, "read": True}).encode()))


@pytest.mark.parametrize(
    "ask", [lambda store: store.caught_up(), lambda store: store.ingest_files([])]
)
def test_the_events_service_is_found_again_after_a_restart(ask: Any) -> None:
    with _Actions("grpc://127.0.0.1:0") as server:
        store = EventStore.__new__(EventStore)
        store._flight = FlightQueryClient(
            "grpc://127.0.0.1:1",  # where the service was
            "events",
            reacquire=lambda: f"grpc://127.0.0.1:{server.port}",
        )

        assert ask(store) is True


def test_the_runs_read_before_the_service_was_killed_are_sent_too(
    events: _Events, tmp_path: Path
) -> None:
    run = _finished_run(events)  # in the index already, as the killed service left it
    sent: list[pa.Table] = []
    server = SimpleNamespace(_publish=lambda _db, table: sent.append(table))
    cur = events.conn.cursor()

    events_daemon._catch_up(server, cur, tmp_path, threading.Event())  # type: ignore[arg-type]

    [table] = sent
    assert set(table.column("run_id").to_pylist()) == {run}
    assert "run.ended" in table.column("event_type").to_pylist()


def test_a_cause_that_has_not_changed_is_recorded_once(
    bench: _Bench, unwritable: dict[str, str | None]
) -> None:
    run = _finished_run(bench.events)
    bench.attach()
    bench.events.loaded = False
    bench.saver.save(run)  # the row now says the events are still being read
    bench.events.loaded = True

    bench.saver.retry_waiting()
    bench.attach()

    assert len(bench.events.events(run_id=UUID(run), event_type="run.materialized")) == 1
    [listed] = bench.query().refused_runs()
    assert listed.error == "OverflowError: Value too large"


def test_the_cause_of_a_failed_write_names_no_temporary_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(_table: pa.Table, where: str) -> None:
        raise OSError(f"No space left on device: {where}")

    monkeypatch.setattr(pq, "write_table", fail)

    with pytest.raises(OSError) as raised:
        atomic_write_table(pa.table({"a": [1]}), tmp_path / "run.parquet")

    assert str(raised.value) == f"No space left on device: {tmp_path / 'run.parquet'}"


@pytest.mark.parametrize("writable", [True, False])
def test_the_live_view_is_not_waited_for_while_the_index_is_locked(
    bench: _Bench, unwritable: dict[str, str | None], writable: bool
) -> None:
    _finished_run(bench.events)
    bench.attach()  # listed as not saved
    if writable:
        unwritable["cause"] = None
    real = bench.pool._lock
    held: list[str] = []

    class _Watched:
        def __enter__(self) -> None:
            if bench.lock.locked():
                held.append("pool lock taken under the write lock")
            real.acquire()

        def __exit__(self, *_: object) -> None:
            real.release()

    bench.pool._lock = _Watched()  # type: ignore[assignment]

    bench.attach()

    assert held == []


def test_a_run_waits_in_the_queue_once() -> None:
    runs = daemon.RunQueue()
    for run in ("a", "b", "a"):
        runs.put(run)

    assert [runs.get_nowait(), runs.get_nowait()] == ["a", "b"]
    runs.task_done()
    runs.task_done()
    assert runs.unfinished_tasks == 0
