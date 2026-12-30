"""A query during an index build gives everything or an error, never a part (Y335).

The services run here as threads over a folder of their own, with the same build code and the
same Flight server as the service processes, so a build can be held halfway and a service
stopped. No service process is started.
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import duckdb
import pytest
from click.testing import CliRunner
from fastapi.testclient import TestClient
from fastmcp import Client

from testerkit import IndexNotReadyError
from testerkit.analysis.runs_query import RunsQuery
from testerkit.api.app import create_app
from testerkit.cli import main
from testerkit.data import _duckdb_daemon as events_daemon
from testerkit.data import _runs_duckdb_daemon as runs_daemon
from testerkit.data import _services, index_wait, runs_duckdb_manager
from testerkit.data._duckdb_flight_server import DuckDBFlightServer
from testerkit.data._flight_query import FlightQueryClient
from testerkit.data.channels.client import ChannelClient
from testerkit.data.channels.index import ChannelIndex
from testerkit.data.channels.store import ChannelStore
from testerkit.data.event_log import EventLog
from testerkit.data.events import SessionStarted
from testerkit.data.files import catalog
from testerkit.data.files.store import FileStore
from testerkit.data.index_wait import INDEX_STATUS_ACTION, SCREEN, IndexBuild, IndexStatus
from testerkit.mcp.server import create_mcp_server
from testerkit.ui.shared.layout import _index_notice_text
from tests.test_data.real_run import write_run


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
            assert build.status == IndexStatus(False, 3, 3)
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
            assert build.status == IndexStatus(False, 1, 2)
            assert client.index_built() is False
            rows = _asks_during_the_build(build, lambda: client.query("first").num_rows)
        client.close()
    assert rows == 2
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
            assert build.status == IndexStatus(False, 2, 2)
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
    assert len(json.loads(result.stdout)) == 1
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
