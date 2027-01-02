"""A query during an index build gives everything or an error, never a part (Y335).

The services run here as threads over a folder of their own, with the same build code and the
same Flight server as the service processes, so a build can be held halfway and a service
stopped. No service process is started.
"""

from __future__ import annotations

import asyncio
import io
import json
import socket
import sys
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import duckdb
import pyarrow.parquet as pq
import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient
from fastmcp import Client
from pyarrow import flight

from testerkit import IndexNotReadyError
from testerkit.analysis.runs_query import RunsQuery
from testerkit.api import app as api_app
from testerkit.api.app import create_app
from testerkit.cli import main
from testerkit.data import _duckdb_daemon as events_daemon
from testerkit.data import _index_epoch, _services, index_wait, runs_duckdb_manager
from testerkit.data import _runs_duckdb_daemon as runs_daemon
from testerkit.data._duckdb_flight_server import DuckDBFlightServer
from testerkit.data._flight_query import FlightQueryClient
from testerkit.data.channels import index as channel_index
from testerkit.data.channels.client import ChannelClient
from testerkit.data.channels.index import ChannelIndex
from testerkit.data.channels.store import ChannelStore
from testerkit.data.event_log import EventLog
from testerkit.data.event_store import EventStore
from testerkit.data.events import RunStarted, SessionStarted, StepEnded, StepStarted
from testerkit.data.files import _catalog_daemon as files_daemon
from testerkit.data.files import catalog
from testerkit.data.files.store import FileStore
from testerkit.data.index_wait import INDEX_STATUS_ACTION, SCREEN, IndexBuild, IndexStatus
from testerkit.mcp.server import create_mcp_server
from testerkit.prompts.relay import OfferWatch, watch_open_prompts
from testerkit.ui.shared.layout import _index_notice_text
from tests.test_data.real_run import write_run
from tests.test_data.test_unsaved_runs import _Bench, _Events


class _HeldBuild(IndexBuild):
    """A build that stops after its first batch until the test lets it go on."""

    def __init__(self) -> None:
        super().__init__(built=False)
        self.held = threading.Event()
        self.go = threading.Event()

    def advance(self, files: int) -> None:
        super().advance(files)
        self.held.set()
        assert self.go.wait(30)


@contextmanager
def _service(build: IndexBuild, register: Callable[[DuckDBFlightServer], None]) -> Iterator[str]:
    server = DuckDBFlightServer("grpc://127.0.0.1:0", parallel=True)
    register(server)
    server.register_action(INDEX_STATUS_ACTION, build.action)
    try:
        yield f"grpc://127.0.0.1:{server.port}"
    finally:
        server.shutdown()


@contextmanager
def _building(build: _HeldBuild, scan: Callable[[], object]) -> Iterator[None]:
    """Run *scan* in a thread, held halfway."""
    thread = threading.Thread(target=scan, daemon=True)
    thread.start()
    try:
        assert build.held.wait(30)
        yield
    finally:
        build.go.set()
        thread.join(30)


def _asks_during_the_build(build: _HeldBuild, ask: Callable[[], int]) -> int:
    """What *ask* answers when it is asked halfway through: it must not answer before the end."""
    answers: list[int] = []
    thread = threading.Thread(target=lambda: answers.append(ask()), daemon=True)
    thread.start()
    thread.join(0.6)
    assert not answers, "answered from a half-built index"
    build.go.set()
    thread.join(30)
    return answers[0]


def _runs_index() -> duckdb.DuckDBPyConnection:
    conn = duckdb.connect()
    runs_daemon._ensure_schema(conn)
    runs_daemon._create_inflight_tables(conn)
    runs_daemon._create_views(conn)
    return conn


def _count(location: str, name: str, table: str) -> int:
    client = FlightQueryClient(location, name)
    return client.query(f"SELECT count(*) AS n FROM {table}")[0]["n"]


def test_runs_query_waits_for_the_whole_index(tmp_path: Path) -> None:
    for _ in range(3):
        write_run(tmp_path, {})
    conn = _runs_index()
    build, lock = _HeldBuild(), threading.Lock()

    def scan() -> None:
        runs_daemon._ingest_parquet_files(conn, tmp_path / "runs", lock, build=build)

    with _service(build, lambda s: s.register("runs", conn.cursor())) as location:
        with _building(build, scan):
            assert (build.status.files_read, build.status.files_total) == (3, 3)
            rows = _asks_during_the_build(build, lambda: _count(location, "runs", "runs"))
    assert rows == 3
    assert build.status.built
    conn.close()


def test_events_query_waits_for_the_whole_index(tmp_path: Path) -> None:
    events_dir = tmp_path / "events"
    for _ in range(3):
        session = uuid4()
        log = EventLog(events_dir, session)
        log.emit(SessionStarted(session_id=session, station_hostname="host"))
        log.close()
    conn, _ = events_daemon._open_index(tmp_path / "index.duckdb")
    build, lock = _HeldBuild(), threading.Lock()

    def scan() -> None:
        events_daemon._ingest_ipc_files(conn, events_dir, lock, build)

    with _service(build, lambda s: s.register("events", conn.cursor())) as location:
        with _building(build, scan):
            assert build.status.files_total == 3
            rows = _asks_during_the_build(build, lambda: _count(location, "events", "events"))
    assert rows == 3
    conn.close()


def test_channel_query_waits_for_the_whole_index(tmp_path: Path) -> None:
    for name in ("first", "second"):
        store = ChannelStore(tmp_path, uuid4())
        store.open()
        store.write(name, 1.0)
        store.close()
    index = ChannelIndex(tmp_path / "channels")
    index.open(scan=False)
    index.build = build = _HeldBuild()

    def register(server: DuckDBFlightServer) -> None:
        server.register_query_hook(
            "channels", lambda _: index.sql_arrow("SELECT * FROM channel_index")
        )

    with _service(build, register) as location:
        client = ChannelClient(location)
        with _building(build, index._scan_disk):
            assert (build.status.files_read, build.status.files_total) == (1, 2)
            assert client.index_built() is False
            rows = _asks_during_the_build(build, lambda: client.query("first").num_rows)
        client.close()
    assert rows == 2
    index.close()


def test_a_restarted_channel_index_is_not_built_until_it_has_read_what_is_new(
    tmp_path: Path,
) -> None:
    def write(name: str) -> None:
        store = ChannelStore(tmp_path, uuid4())
        store.open()
        store.write(name, 1.0)
        store.close()

    write("first")
    before = ChannelIndex(tmp_path / "channels")
    before.open()
    before.close()
    write("second")  # while no service runs
    index = ChannelIndex(tmp_path / "channels")
    index.build = build = _HeldBuild()
    index.open(scan=False)
    assert not build.status.built

    def register(server: DuckDBFlightServer) -> None:
        server.register_query_hook(
            "channels", lambda _: index.sql_arrow("SELECT * FROM channel_index")
        )

    with _service(build, register) as location:
        client = ChannelClient(location)
        with _building(build, index._scan_disk):
            rows = _asks_during_the_build(build, lambda: client.query("second").num_rows)
        client.close()
    assert rows == 2
    index.close()


def test_a_catch_up_of_a_grown_file_is_progress(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ChannelStore(tmp_path, uuid4(), flush_threshold=1)
    store.open()
    store.write("v", 0.0)
    index = ChannelIndex(tmp_path / "channels")
    index.open()
    for value in (1.0, 2.0, 3.0):
        store.write("v", value)
    store.close()
    monkeypatch.setattr(channel_index, "_GROUP_BYTES", 1)  # each batch is a part
    index.build = build = _Counted()
    starts, _ = index._open_files_to_read(set())

    index._ingest_segments(list(starts), starts)

    assert len(starts) == 1 and build.looks == 3
    index.close()


def test_a_file_still_to_be_read_on_is_not_counted_as_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ChannelStore(tmp_path, uuid4(), flush_threshold=1)
    store.open()
    store.write("v", 0.0)
    index = ChannelIndex(tmp_path / "channels")
    index.open()
    store.write("v", 1.0)  # the file the index holds a part of grows
    store.close()
    index.build = build = IndexBuild()
    read, seen = index._read_segment, []

    def reading(*args: Any) -> Any:
        seen.append(build.status)
        return read(*args)

    monkeypatch.setattr(index, "_read_segment", reading)

    index._scan_disk()

    assert [(s.files_read, s.files_total) for s in seen] == [(0, 1)]
    assert (build.status.files_read, build.status.files_total) == (1, 1)
    index.close()


def test_files_query_waits_for_the_whole_index(tmp_path: Path) -> None:
    store = FileStore(_data_dir=tmp_path)
    for name in ("a.bin", "b.bin"):
        store.write(name, b"x", session_id=uuid4().hex)
    conn, _ = catalog._open_index(tmp_path / "index.duckdb")
    build, lock = _HeldBuild(), threading.Lock()

    def scan() -> None:
        catalog.scan_sidecars(conn.cursor(), tmp_path / "files", build=build, lock=lock)

    with _service(build, lambda s: s.register("files", conn.cursor())) as location:
        with _building(build, scan):
            assert (build.status.files_read, build.status.files_total) == (2, 2)
            rows = _asks_during_the_build(build, lambda: _count(location, "files", "file_catalog"))
    assert rows == 2
    conn.close()


def test_a_screen_reads_what_there_is(tmp_path: Path) -> None:
    conn = _runs_index()
    build = IndexBuild(built=False)
    with _service(build, lambda s: s.register("runs", conn)) as location:
        with index_wait.using(SCREEN):
            assert _count(location, "runs", "runs") == 0
    conn.close()


def _runs_service(monkeypatch: pytest.MonkeyPatch, location: str) -> None:
    """Every reader of the runs index asks the service at *location*."""
    monkeypatch.setattr(runs_duckdb_manager, "acquire", lambda *_a, **_k: location)
    monkeypatch.setattr(runs_duckdb_manager, "release", lambda *_a, **_k: None)


@pytest.fixture
def stuck(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    """A runs index that has read 3 of 10 files and reads no more, with short limits."""
    build = IndexBuild(built=False)
    build.listed(total=10, already_read=3)
    conn = _runs_index()
    monkeypatch.setattr(index_wait, "_default", replace(index_wait.PYTHON, stall_seconds=0.3))
    monkeypatch.setattr(
        "testerkit.cli.root.COMMAND", replace(index_wait.COMMAND, stall_seconds=0.3)
    )
    for surface in ("testerkit.api.app.SERVER", "testerkit.mcp.server.SERVER"):
        monkeypatch.setattr(surface, index_wait.WaitPolicy(limit_seconds=0.3))
    with _service(build, lambda s: s.register("runs", conn)) as location:
        _runs_service(monkeypatch, location)
        yield
    conn.close()


_COUNTS = "3 of 10 files read"


@pytest.mark.usefixtures("stuck")
def test_python_raises_with_both_counts() -> None:
    with pytest.raises(IndexNotReadyError, match=_COUNTS) as raised, RunsQuery() as query:
        query.list_recent()
    assert (raised.value.files_read, raised.value.files_total) == (3, 10)
    assert "testerkit service stop runs" in str(raised.value)


@pytest.mark.usefixtures("stuck")
def test_a_command_ends_with_both_counts_and_clean_json() -> None:
    result = CliRunner().invoke(main, ["runs", "--json"])

    assert result.exit_code == 1
    assert result.stdout == ""
    assert f"Building the runs index: {_COUNTS}" in result.stderr
    assert f"The runs index is not ready: {_COUNTS}" in result.stderr


@pytest.mark.usefixtures("stuck")
def test_the_http_api_answers_503_with_retry_after() -> None:
    response = TestClient(create_app()).get("/api/runs")

    assert response.status_code == 503
    assert "Retry-After" in response.headers
    assert (response.json()["files_read"], response.json()["files_total"]) == (3, 10)


@pytest.mark.usefixtures("stuck")
def test_an_mcp_tool_answers_with_both_counts() -> None:
    async def call() -> object:
        async with Client(create_mcp_server()) as client:
            return await client.call_tool("testerkit_runs", {}, raise_on_error=False)

    result = asyncio.run(call())

    assert result.is_error  # type: ignore[attr-defined]
    assert result.structured_content["files_read"] == 3  # type: ignore[attr-defined]
    assert result.structured_content["files_total"] == 10  # type: ignore[attr-defined]


def test_a_command_that_waited_keeps_its_json_clean(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    write_run(tmp_path, {})
    conn = _runs_index()
    build, lock = _HeldBuild(), threading.Lock()

    def scan() -> None:
        runs_daemon._ingest_parquet_files(conn, tmp_path / "runs", lock, build=build)

    with _service(build, lambda s: s.register("runs", conn.cursor())) as location:
        _runs_service(monkeypatch, location)
        with _building(build, scan):
            threading.Timer(0.6, build.go.set).start()
            result = CliRunner().invoke(main, ["runs", "--json"])
    assert result.exit_code == 0, result.stderr
    assert len(json.loads(result.stdout)["runs"]) == 1
    assert "Building the runs index" in result.stderr
    conn.close()


def test_a_service_that_stops_ends_the_wait(tmp_path: Path) -> None:
    conn = _runs_index()
    build = IndexBuild(built=False)
    build.listed(total=10, already_read=3)
    server = DuckDBFlightServer("grpc://127.0.0.1:0")
    server.register("runs", conn)
    server.register_action(INDEX_STATUS_ACTION, build.action)
    client = FlightQueryClient(f"grpc://127.0.0.1:{server.port}", "runs")

    def stop() -> None:
        time.sleep(0.5)
        server.shutdown()

    threading.Thread(target=stop, daemon=True).start()
    with pytest.raises(IndexNotReadyError, match=_COUNTS):
        client.query("SELECT * FROM runs")
    conn.close()


def test_a_wait_without_progress_ends_and_progress_restarts_the_limit() -> None:
    build = IndexBuild(built=False)
    build.listed(total=4)
    started = time.monotonic()

    def status() -> IndexStatus:
        read = int((time.monotonic() - started) / 0.2)  # a file every 0.2 s, up to three
        if read > build.status.files_read and build.status.files_read < 3:
            build.advance(1)
        return build.status

    with index_wait.using(index_wait.WaitPolicy(stall_seconds=0.5)):
        with pytest.raises(IndexNotReadyError) as raised:
            index_wait.wait_until_built(status, "runs")
    assert raised.value.files_read == 3
    assert time.monotonic() - started > 1.0  # longer than the limit, which counts from a file


def test_a_screen_is_told_which_indexes_are_built_halfway(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    build = IndexBuild(built=False)
    build.listed(total=10, already_read=3)
    (tmp_path / "runs").mkdir()

    with _service(build, lambda _server: None) as location:

        class _Running:
            def __init__(self, _folder: Path) -> None:
                pass

            def read_state(self) -> dict[str, str]:
                return {"location": location}

            def running(self) -> int:
                return 1

        monkeypatch.setattr(_services, "service_managers", lambda: {"runs": _Running})
        building = index_wait.indexes_being_built(tmp_path)
        assert building == {"runs": IndexStatus(False, 3, 10)}
        assert _index_notice_text(building) == (
            "Lists are incomplete while an index is built (runs: 3 of 10 files read)"
        )
        build.done()
        assert index_wait.indexes_being_built(tmp_path) == {}
    assert _index_notice_text({}) == ""


class _HeldAfterAFile(_HeldBuild):
    """Held after the first file that is read, not before it."""

    def advance(self, files: int) -> None:
        if files:
            super().advance(files)


def test_a_run_is_not_recovered_from_a_half_built_events_index(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A run whose process ended without saving, read while both indexes are built again."""
    events_dir = tmp_path / "events"
    session, run = uuid4(), uuid4()
    ids: dict[str, Any] = {"session_id": session, "run_id": run}
    dead = 4194303  # above the highest process number
    log = EventLog(events_dir, session, flush_threshold=2)
    log._ipc._max_rows_per_segment = 2  # a file for every two events
    log.emit(
        RunStarted(**ids, uut_serial_number="SN", station_hostname=socket.gethostname(), pid=dead)
    )
    for index, outcome in enumerate(("passed", "failed")):
        name = f"test_{index}"
        step: dict[str, Any] = {"step_name": name, "step_index": index, "step_path": name}
        log.emit(StepStarted(**ids, **step))
        log.emit(StepEnded(**ids, **step, outcome=outcome))
    log.close()  # no run.ended: the process was killed

    index = duckdb.connect()
    events_daemon._ensure_schema(index)
    events_daemon._stamp_index_meta(index)
    monkeypatch.setattr(events_daemon._index_epoch, "GROUP_FILES", 1)
    caught_up, build = threading.Event(), _HeldAfterAFile()
    live: list[object] = []

    class _Service(_Events):
        """The events service being built: the queries read the index as far as it is."""

        def __init__(self) -> None:
            self.conn = index.cursor()
            self._offset = 1000

        def caught_up(self) -> bool:
            return caught_up.is_set()

        def ingest_files(self, _paths: list[Path]) -> bool:
            return True

    service = _Service()
    runs = _Bench(service, tmp_path)
    server = SimpleNamespace(_publish=lambda _db, table: live.append(table))

    def sweep() -> None:
        runs_daemon._sweep_once(service, runs.pool, events_dir, 0)

    def catch_up() -> None:
        events_daemon._catch_up(server, index.cursor(), events_dir, caught_up, build)  # type: ignore[arg-type]

    with _building(build, catch_up):
        half = service.events(run_id=run)
        assert 0 < len(half) < 5 and not build.status.built
        runs.attach()
        sweep()
        runs.saver.save(str(run))
        runs.saver.retry_waiting()
        assert runs.files() == []
        assert runs.stored(str(run)) == 0
        assert service.events(run_id=run, event_type="run.ended") == []
    assert caught_up.is_set() and live

    runs.attach()
    sweep()
    runs.attach()

    assert runs.stored(str(run)) == 1
    [saved] = runs.files()
    steps = pq.read_table(saved).column("step_name").to_pylist()
    assert {"test_0", "test_1"} <= set(steps)
    assert runs.conn.execute("SELECT outcome FROM runs_materialized").fetchall() == [("aborted",)]
    runs.conn.close()
    index.close()


def _event_store(location: str) -> EventStore:
    """An event store that reads *location*, without a service of its own or a watcher."""
    store = EventStore.__new__(EventStore)
    store._flight = FlightQueryClient(location, "events")
    store._lock = threading.RLock()
    store._subscriptions = []
    store._delivered_ids = OrderedDict()
    store._delivered_ids_max = 100
    store._event_logs = {}
    store._put_stream = SimpleNamespace(drain=lambda: None)  # type: ignore[assignment]
    store._ensure_watcher = lambda **_kwargs: None  # type: ignore[method-assign]
    return store


@contextmanager
def _events_built_halfway(tmp_path: Path) -> Iterator[tuple[EventStore, _HeldBuild]]:
    events_dir = tmp_path / "events"
    for _ in range(3):
        session = uuid4()
        log = EventLog(events_dir, session)
        log.emit(SessionStarted(session_id=session, station_hostname="host"))
        log.close()
    conn, _ = events_daemon._open_index(tmp_path / "index.duckdb")
    build, lock = _HeldBuild(), threading.Lock()

    def scan() -> None:
        events_daemon._ingest_ipc_files(conn, events_dir, lock, build)

    with _service(build, lambda s: s.register("events", conn.cursor())) as location:
        with _building(build, scan):
            yield _event_store(location), build
    conn.close()


def test_subscribing_and_asking_do_not_wait_for_the_events_index(tmp_path: Path) -> None:
    with _events_built_halfway(tmp_path) as (store, build):
        started = time.monotonic()
        store.on_event(lambda _event: None, replay="none")
        with OfferWatch(
            store,
            session_id=uuid4(),
            prompt_id=uuid4(),
            is_valid=lambda _answer: True,
            agent_answers_allowed=True,
        ):
            pass
        _reduced, unsubscribe = watch_open_prompts(store)
        unsubscribe()
        assert time.monotonic() - started < 5
        assert not build.status.built


def test_the_replay_of_past_events_waits_for_the_events_index(tmp_path: Path) -> None:
    seen: list[dict[str, Any]] = []
    with _events_built_halfway(tmp_path) as (store, build):
        store.on_event(seen.append, event_type="session.started")
        time.sleep(0.6)
        assert not seen, "replayed from a half-built index"
        build.go.set()
        deadline = time.monotonic() + 30
        while not seen and time.monotonic() < deadline:
            time.sleep(0.05)
    assert seen


def test_the_files_index_is_not_built_until_the_scan_of_this_start_ends(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    conn, _ = catalog._open_index(
        tmp_path / _index_epoch.index_file_name(catalog._projection_fingerprint())
    )
    _index_epoch.bump_after_scan(conn, [tmp_path / "2026-05-31"])  # built by an earlier start
    assert _index_epoch.get_scan_watermark(conn) is not None
    conn.close()
    actions: dict[str, Callable[[bytes], bytes]] = {}
    at_start: list[dict[str, Any]] = []

    def serve(**kwargs: Any) -> tuple[object, None, None]:
        kwargs["extra_setup"](
            SimpleNamespace(
                register_put_hook=lambda *_: None,
                register_query_hook=lambda *_: None,
                register_subscribe_schema=lambda *_: None,
                register_action=actions.__setitem__,
            )
        )
        return object(), None, None

    manager = SimpleNamespace(
        monitor_refs=lambda: at_start.append(json.loads(actions[INDEX_STATUS_ACTION](b""))),
        cleanup_state_files=lambda: None,
    )
    monkeypatch.setattr(files_daemon, "FilesCatalogManager", lambda _folder: manager)
    monkeypatch.setattr(files_daemon, "start_flight_server_in_daemon", serve)
    monkeypatch.setattr(files_daemon, "shutdown_flight_server_in_daemon", lambda *_: None)
    monkeypatch.setattr(files_daemon, "build_until_done", lambda *_: None)  # still scanning

    files_daemon.daemon_run(tmp_path)

    assert at_start[0]["built"] is False


@pytest.mark.parametrize("service", [runs_daemon, events_daemon], ids=["runs", "events"])
def test_a_restarted_index_is_not_built_until_the_scan_of_this_start_ends(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, service: Any
) -> None:
    name = _index_epoch.index_file_name(service._projection_fingerprint())
    conn, _ = service._open_index(tmp_path / name)
    _index_epoch.bump_after_scan(conn, [tmp_path / "2026-05-31"])  # built by an earlier start
    assert _index_epoch.get_scan_watermark(conn) is not None
    conn.close()
    builds: list[IndexBuild] = []

    class _Made(IndexBuild):
        def __init__(self, *, built: bool = False) -> None:
            super().__init__(built=built)
            builds.append(self)

    class _Served(Exception):
        pass

    def serve(**_kwargs: Any) -> None:
        raise _Served  # the service would answer from here on; its scan has not run

    monkeypatch.setattr(service, "IndexBuild", _Made)
    monkeypatch.setattr(service, "start_flight_server_in_daemon", serve)

    with pytest.raises(_Served):
        service.daemon_run(tmp_path)

    assert [build.status.built for build in builds] == [False]


class _Counted(IndexBuild):
    looks = 0
    found_at_listing = -1

    def look(self, files: int = 1) -> None:
        self.looks += files
        super().look(files)

    def listed(self, *, total: int, already_read: int = 0) -> None:
        self.found_at_listing, self.total = self.status.files_found, total
        super().listed(total=total, already_read=already_read)


def test_every_scan_reports_the_files_it_lists_and_looks_at(tmp_path: Path) -> None:
    store = FileStore(_data_dir=tmp_path)
    for name in ("a.bin", "b.bin"):
        store.write(name, b"x", session_id=uuid4().hex)
    channels = ChannelStore(tmp_path, uuid4())
    channels.open()
    channels.write("first", 1.0)
    channels.close()
    session = uuid4()
    log = EventLog(tmp_path / "events", session)
    log.emit(SessionStarted(session_id=session, station_hostname="host"))
    log.close()
    write_run(tmp_path, {})
    files, events, runs, names = _Counted(), _Counted(), _Counted(), _Counted()

    conn, _ = catalog._open_index(tmp_path / "files.duckdb")
    catalog.scan_sidecars(conn, tmp_path / "files", build=files)
    conn.close()
    conn, _ = events_daemon._open_index(tmp_path / "events.duckdb")
    events_daemon._ingest_ipc_files(conn, tmp_path / "events", threading.Lock(), events)
    conn.close()
    conn = _runs_index()
    runs_daemon._ingest_parquet_files(conn, tmp_path / "runs", threading.Lock(), build=runs)
    conn.close()
    index = ChannelIndex(tmp_path / "channels")
    index.open(scan=False)
    index.build = names
    index._scan_disk()
    index.close()

    for build in (files, events, runs, names):
        assert build.looks >= 2 and build.status.built
        assert build.found_at_listing == build.total >= 1  # each file is counted once


def _asked(statuses: Iterator[IndexStatus], *, stall: float) -> bool:
    with index_wait.using(index_wait.WaitPolicy(stall_seconds=stall)):
        return index_wait.wait_until_built(lambda: next(statuses), "channels")


def test_a_long_listing_is_progress() -> None:
    def listing() -> Iterator[IndexStatus]:
        for looked in range(1, 7):  # 1.5 s of listing, with a limit of 0.6 s
            yield IndexStatus(False, files_looked=looked)
        yield IndexStatus(True)

    assert _asked(listing(), stall=0.6)


def test_a_build_that_starts_over_is_no_progress_and_the_error_names_the_cause() -> None:
    def over_and_over() -> Iterator[IndexStatus]:
        while True:
            for read in range(3):
                yield IndexStatus(False, read, 5, read, "No space left on device")

    with pytest.raises(IndexNotReadyError, match="No space left on device"):
        _asked(over_and_over(), stall=0.6)


def test_a_scan_that_fails_is_run_again() -> None:
    build, met = IndexBuild(), []

    def scan() -> None:
        met.append(build.status.error)
        if len(met) == 1:
            raise OSError("disk full")
        build.done()

    index_wait.build_until_done(scan, build, "files", retry_seconds=0)

    assert met == ["", "disk full"] and build.status == IndexStatus(True)


def test_a_sidecar_that_cannot_be_read_is_left_out_and_named(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    store = FileStore(_data_dir=tmp_path)
    for name in ("good.bin", "bad.bin"):
        store.write(name, b"x", session_id=uuid4().hex)
    [bad] = (tmp_path / "files").rglob("bad*.meta.json")
    bad.write_text("[]")
    conn, _ = catalog._open_index(tmp_path / "files.duckdb")
    build = IndexBuild()

    assert catalog.scan_sidecars(conn, tmp_path / "files", build=build) == 1

    assert build.status.built
    assert bad.name in caplog.text
    conn.close()


def test_a_service_that_does_not_answer_is_not_taken_as_built() -> None:
    answers = iter([flight.FlightTimedOutError("busy"), IndexStatus(True)])

    def busy_once() -> IndexStatus:
        answer = next(answers)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    def busy() -> IndexStatus:
        raise flight.FlightTimedOutError("busy")

    def gone() -> IndexStatus:
        raise flight.FlightUnavailableError("gone")

    with index_wait.using(index_wait.WaitPolicy(limit_seconds=0.5)):
        assert index_wait.wait_until_built(busy_once, "runs")
        with pytest.raises(IndexNotReadyError):
            index_wait.wait_until_built(busy, "runs")
        with pytest.raises(flight.FlightUnavailableError):
            index_wait.wait_until_built(gone, "runs")


def test_the_error_starts_on_its_own_line_and_a_short_line_covers_a_long_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    written = io.StringIO()
    monkeypatch.setattr(written, "isatty", lambda: True)
    monkeypatch.setattr(sys, "stderr", written)
    report = index_wait._error_line("runs")

    report(IndexStatus(False, 1000, 2000), 1)
    report(IndexStatus(False, 0, 5), 2)
    report(IndexStatus(False, 0, 5), 3, True)

    lines = written.getvalue().split("\r")
    assert len(lines[2].rstrip("\n")) == len(lines[1])
    assert written.getvalue().endswith("\n")


def test_the_ref_endpoint_answers_503_while_the_index_is_built(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from testerkit.data.backends import parquet

    def not_ready(*_args: Any, **_kwargs: Any) -> None:
        raise IndexNotReadyError("channels", IndexStatus(False, 3, 10))

    run = SimpleNamespace(file_path="run.parquet")
    monkeypatch.setattr(parquet.ParquetBackend, "get_run", lambda _self, _run: run)
    monkeypatch.setattr(api_app, "load_ref", not_ready)

    response = TestClient(create_app()).get(
        f"/api/runs/{uuid4()}/ref", params={"uri": "file://x/y/z"}
    )

    assert response.status_code == 503
    assert "Retry-After" in response.headers


def _three_event_files(events_dir: Path) -> None:
    for _ in range(3):
        session = uuid4()
        log = EventLog(events_dir, session)
        log.emit(SessionStarted(session_id=session, station_hostname="host"))
        log.close()


def _disk_full(monkeypatch: pytest.MonkeyPatch, error: Exception) -> threading.Event:
    """Writing to the events index raises *error* until the returned event is set."""
    lifted = threading.Event()
    real = events_daemon._apply_batch

    def write(cur: duckdb.DuckDBPyConnection, table: Any) -> tuple[int, list[str]]:
        if not lifted.is_set():
            raise error
        return real(cur, table)

    monkeypatch.setattr(events_daemon, "_apply_batch", write)
    return lifted


@pytest.mark.filterwarnings("ignore::UserWarning")  # a service logs them and goes on
@pytest.mark.parametrize(
    "error",
    [
        # What DuckDB raises when the disk is full at a commit.
        duckdb.TransactionException("Failed to commit: Could not write file: File too large"),
        duckdb.IOException("Could not write file: No space left on device"),
        OSError("No space left on device"),
    ],
)
def test_an_events_build_that_cannot_write_is_not_built_and_reads_all_once_it_can(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, error: Exception
) -> None:
    _three_event_files(tmp_path / "events")
    conn, _ = events_daemon._open_index(tmp_path / "index.duckdb")
    lifted = _disk_full(monkeypatch, error)
    build, lock = IndexBuild(), threading.Lock()

    def scan() -> None:
        events_daemon._ingest_ipc_files(conn.cursor(), tmp_path / "events", lock, build)

    thread = threading.Thread(
        target=index_wait.build_until_done,
        args=(scan, build, "events"),
        kwargs={"retry_seconds": 0.05},
        daemon=True,
    )
    thread.start()
    try:
        with index_wait.using(index_wait.WaitPolicy(stall_seconds=1)):
            with pytest.raises(IndexNotReadyError, match=str(error)[-20:]):
                index_wait.wait_until_built(lambda: build.status, "events")
        assert not build.status.built
    finally:
        lifted.set()
        thread.join(30)

    assert build.status.built
    assert conn.execute("SELECT count(*) FROM events").fetchall() == [(3,)]
    conn.close()


def test_an_unreadable_event_file_is_left_out_and_named(tmp_path: Path) -> None:
    _three_event_files(tmp_path / "events")
    [folder] = [p for p in (tmp_path / "events").iterdir() if p.is_dir()]
    (folder / f"{uuid4()}-1.arrow").write_bytes(b"not an event file")
    conn, _ = events_daemon._open_index(tmp_path / "index.duckdb")
    build = IndexBuild()

    with pytest.warns(UserWarning, match="unreadable IPC file"):
        events_daemon._ingest_ipc_files(conn, tmp_path / "events", threading.Lock(), build)

    assert build.status.built
    assert conn.execute("SELECT count(*) FROM events").fetchall() == [(3,)]
    conn.close()


@pytest.mark.parametrize("content", [b"", b"not a segment"])
def test_a_channel_segment_that_cannot_be_read_is_named(tmp_path: Path, content: bytes) -> None:
    store = ChannelStore(tmp_path, uuid4())
    store.open()
    store.write("first", 1.0)
    store.close()
    [segment] = (tmp_path / "channels").rglob("*.arrow")
    bad = segment.with_name(f"other_{uuid4().hex[:8]}.arrow")
    bad.write_bytes(content)
    index = ChannelIndex(tmp_path / "channels")
    index.open(scan=False)

    with pytest.warns(UserWarning, match=bad.name):
        index._scan_disk()

    assert index.build.status.built
    index.close()
