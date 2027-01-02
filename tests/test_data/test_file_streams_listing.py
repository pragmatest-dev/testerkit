"""The files service lists the files being streamed with the saved ones, each once."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pyarrow as pa
import pytest

from testerkit.data.data_dir import files_folder, resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.data.events import SessionEnded
from testerkit.data.files import FileStore, _catalog_daemon, store
from testerkit.data.files.catalog import CATALOG_ARROW_SCHEMA, LISTING_DB, STREAMS_UNKNOWN
from testerkit.data.files.catalog_manager import (
    acquire,
    index_built,
    list_with_streams,
    release,
)
from testerkit.data.files.models import FileStream, ListingQuery
from testerkit.data.files.streaming import StreamingSink
from testerkit.data.index_wait import IndexStatus, wait_until_built
from testerkit.mcp.tools import files_query


@pytest.fixture
def files_dir() -> Iterator[Path]:
    folder = files_folder(resolve_data_dir())
    folder.mkdir(parents=True, exist_ok=True)
    acquire(folder)
    try:
        # A service that is still scanning would catalog a file by itself.
        _wait_for(lambda: index_built(folder))
        yield folder
    finally:
        release(folder)


def _open(session_id: UUID) -> StreamingSink:
    events = EventStore.get_shared(resolve_data_dir())
    sink = FileStore().open_stream(
        "capture",
        format="raw",
        session_id=str(session_id),
        event_log=events.get_event_log(session_id),
    )
    sink.write(b"abc")
    events.flush()
    return sink


def _read(files_dir: Path, query: ListingQuery) -> tuple[list[dict[str, Any]], list[FileStream]]:
    """The list, asked again while the events index is being built."""
    answer: list[tuple[list[dict[str, Any]], list[FileStream]]] = []

    def known() -> bool:
        saved, streams = list_with_streams(files_dir, query)
        if streams is not None:
            answer.append((saved, streams))
        return streams is not None

    _wait_for(known)
    return answer[0]


def _listing(files_dir: Path, session_id: UUID) -> tuple[list[dict[str, Any]], list[FileStream]]:
    return _read(files_dir, ListingQuery(session_id=str(session_id), limit=10))


def _unscoped(files_dir: Path, session_id: UUID) -> list[tuple[str, str]]:
    """``(file_id, state)`` of the session's streams in the list asked for no session."""
    streams = _read(files_dir, ListingQuery())[1]
    return [(s.file_id, s.state) for s in streams if s.session_id == str(session_id)]


def _wait_for(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 10
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.05)


def test_a_stream_is_listed_open_and_then_saved_once(files_dir: Path) -> None:
    sid = uuid4()
    sink = _open(sid)

    saved, streams = _listing(files_dir, sid)
    assert saved == []
    assert [(s.name, s.format, s.state) for s in streams] == [("capture", "raw", "open")]
    assert _unscoped(files_dir, sid) == [(str(sink.file_id), "open")]
    assert files_query(session_id=str(sid))["files"] == []

    uri = sink.close()  # file.ended is still in the writer's buffer

    saved, streams = _listing(files_dir, sid)
    assert [r["uri"] for r in saved] == [uri]
    assert [(s.uri, s.state, s.size_bytes) for s in streams] == [(uri, "done", 3)]
    assert _unscoped(files_dir, sid) == []
    [row] = files_query(session_id=str(sid))["files"]
    assert set(row) == set(CATALOG_ARROW_SCHEMA.names)


def test_a_closed_stream_whose_catalog_push_failed_is_done(
    files_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store, "_catalog_push", lambda *_: None)
    sid = uuid4()
    sink = _open(sid)
    uri = sink.close()
    EventStore.get_shared(resolve_data_dir()).flush()

    saved, streams = _listing(files_dir, sid)
    assert saved == []
    assert [(s.uri, s.state, s.size_bytes) for s in streams] == [(uri, "done", 3)]
    assert _unscoped(files_dir, sid) == []


def test_a_stream_of_an_ended_session_was_not_closed(files_dir: Path) -> None:
    sid = uuid4()
    sink = _open(sid)

    events = EventStore.get_shared(resolve_data_dir())
    events.emit(SessionEnded(session_id=sid))
    events.flush()

    saved, streams = _listing(files_dir, sid)
    assert saved == []
    assert [(s.state, s.uri, s.size_bytes) for s in streams] == [("not closed", None, None)]
    assert _unscoped(files_dir, sid) == [(str(sink.file_id), "not closed")]


def test_a_writer_killed_after_saving_leaves_no_not_closed_row(files_dir: Path) -> None:
    sid = uuid4()
    sink = _open(sid)
    sink._event_log = None  # type: ignore[attr-defined]  # dies before file.ended
    uri = sink.close()
    events = EventStore.get_shared(resolve_data_dir())
    events.emit(SessionEnded(session_id=sid))
    events.flush()

    for _ in range(2):  # the first read must not forget what the second needs
        saved, streams = _listing(files_dir, sid)
        assert [r["uri"] for r in saved] == [uri]
        assert [(s.uri, s.state) for s in streams] == [(uri, "done")]
        assert _unscoped(files_dir, sid) == []


def _hooks(monkeypatch: pytest.MonkeyPatch, files_dir: Path) -> dict[str, Callable[..., Any]]:
    """The handlers of a files service run in this process, which serves nothing."""
    hooks: dict[str, Callable[..., Any]] = {}

    def serve(**kwargs: Any) -> tuple[object, None, None]:
        hooks["put"] = kwargs["put_hook"]
        kwargs["extra_setup"](
            SimpleNamespace(
                register_put_hook=lambda *_: None,
                register_query_hook=hooks.__setitem__,
                register_subscribe_schema=lambda *_: None,
                register_action=lambda *_: None,
            )
        )
        return object(), None, None

    manager = SimpleNamespace(monitor_refs=lambda: None, cleanup_state_files=lambda: None)
    monkeypatch.setattr(_catalog_daemon, "FilesCatalogManager", lambda _folder: manager)
    monkeypatch.setattr(_catalog_daemon, "start_flight_server_in_daemon", serve)
    monkeypatch.setattr(_catalog_daemon, "shutdown_flight_server_in_daemon", lambda *_: None)
    monkeypatch.setattr(_catalog_daemon, "build_until_done", lambda *_: None)
    _catalog_daemon.daemon_run(files_dir)
    return hooks


@pytest.mark.parametrize("says_built", [False, True])
def test_the_list_does_not_wait_for_the_events_index(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, says_built: bool
) -> None:
    """``says_built`` is an index that starts to be built again between check and read."""
    opened: list[bool] = []

    class Building:
        def __init__(self, *, _data_dir: Path, _start_daemon: bool) -> None:
            opened.append(_start_daemon)

        def index_built(self) -> bool:
            return says_built

        def _file_stream_events(self, **_: Any) -> list[dict[str, Any]]:
            # As a query does: wait as the caller's policy says. No wait reads a part.
            if wait_until_built(lambda: IndexStatus(False), "events"):
                raise AssertionError("never built")
            raise OSError("cannot be read")

    monkeypatch.setattr(_catalog_daemon, "EventStore", Building)
    hook = _hooks(monkeypatch, tmp_path)[LISTING_DB]

    started = time.monotonic()
    answers = [hook(ListingQuery().model_dump_json()) for _ in range(2)]

    assert time.monotonic() - started < 5
    assert all(STREAMS_UNKNOWN in answer.schema.metadata for answer in answers)
    assert opened == [False]  # once, and without starting the events service


def test_the_service_forgets_addresses_of_closed_streams_it_does_not_list(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    uri = "file://2026-01-01/s/capture.bin"
    started = {
        "event_type": "file.started",
        "file_id": "f1",
        "session_id": "s",
        "occurred_at": "2026-01-01T00:00:00+00:00",
        "session_ended": False,
    }
    listed: list[dict[str, Any]] = []  # a list asked for other sessions
    ended: set[str] = set()

    class Events:
        def __init__(self, **_: Any) -> None:
            pass

        def index_built(self) -> bool:
            return True

        def _file_stream_events(self, **_: Any) -> list[dict[str, Any]]:
            return listed

        def _ended_file_ids(self, file_ids: list[str]) -> set[str]:
            return ended & set(file_ids)

    monkeypatch.setattr(_catalog_daemon, "EventStore", Events)
    hooks = _hooks(monkeypatch, tmp_path)
    row = dict.fromkeys(CATALOG_ARROW_SCHEMA.names) | {"uri": uri}
    saved = pa.Table.from_pylist([row], schema=CATALOG_ARROW_SCHEMA)
    hooks["put"](saved.replace_schema_metadata({"file_id": "f1"}))

    ended.add("f1")
    hooks[LISTING_DB](ListingQuery().model_dump_json())

    # Asked again as if it had no ``file.ended``: only a forgotten address leaves it open.
    listed.append(started)
    [answer] = hooks[LISTING_DB](ListingQuery().model_dump_json()).to_pylist()
    assert answer["state"] == "open"
