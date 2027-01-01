"""The files service lists the files being streamed with the saved ones, each once."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from testerkit.data.data_dir import files_folder, resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.data.events import SessionEnded
from testerkit.data.files import FileStore, streaming
from testerkit.data.files.catalog import CATALOG_ARROW_SCHEMA
from testerkit.data.files.catalog_manager import (
    acquire,
    list_with_streams,
    release,
    subscribe_frames,
)
from testerkit.data.files.models import FileStream, ListingQuery
from testerkit.data.files.streaming import StreamingSink
from testerkit.mcp.tools import files_query


@pytest.fixture
def files_dir() -> Iterator[Path]:
    folder = files_folder(resolve_data_dir())
    folder.mkdir(parents=True, exist_ok=True)
    acquire(folder)
    try:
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


def _listing(files_dir: Path, session_id: UUID) -> tuple[list[dict[str, Any]], list[FileStream]]:
    return list_with_streams(files_dir, ListingQuery(session_id=str(session_id), limit=10))


def _open_now(files_dir: Path, session_id: UUID) -> list[FileStream]:
    """The open streams of the session in the list with no session or run asked for."""
    streams = list_with_streams(files_dir, ListingQuery())[1]
    return [s for s in streams if s.session_id == str(session_id)]


def _wait_for(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 10
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.05)


@pytest.mark.parametrize("service_saw_the_open", [True, False])
def test_a_stream_is_listed_open_and_then_saved_once(
    files_dir: Path, monkeypatch: pytest.MonkeyPatch, service_saw_the_open: bool
) -> None:
    if not service_saw_the_open:  # as for a stream opened while no files service ran
        monkeypatch.setattr(streaming, "open_frame_relay", lambda _files_dir: None)
    sid = uuid4()
    sink = _open(sid)

    saved, streams = _listing(files_dir, sid)
    assert saved == []
    assert [(s.name, s.format, s.open) for s in streams] == [("capture", "raw", True)]
    assert [s.file_id for s in _open_now(files_dir, sid)] == [str(sink.file_id)]
    assert files_query(session_id=str(sid))["files"] == []

    uri = sink.close()  # file.ended is still in the writer's buffer

    saved, streams = _listing(files_dir, sid)
    assert [r["uri"] for r in saved] == [uri]
    assert [(s.uri, s.open, s.size_bytes) for s in streams] == [(uri, False, 3)]
    assert _open_now(files_dir, sid) == []
    [row] = files_query(session_id=str(sid))["files"]
    assert set(row) == set(CATALOG_ARROW_SCHEMA.names)


def test_a_stream_of_an_ended_session_is_not_open(files_dir: Path) -> None:
    sid = uuid4()
    sink = _open(sid)
    assert _open_now(files_dir, sid)

    events = EventStore.get_shared(resolve_data_dir())
    events.emit(SessionEnded(session_id=sid))
    events.flush()

    assert _open_now(files_dir, sid) == []
    assert _listing(files_dir, sid) == ([], [])
    sink.close()


def test_the_opening_frame_is_not_passed_to_subscribers(files_dir: Path) -> None:
    frames: list[dict[str, Any]] = []
    unsubscribe = subscribe_frames(files_dir, frames.append)
    try:
        time.sleep(0.2)  # let the subscription attach: it carries only what follows
        sid = uuid4()
        sink = _open(sid)
        sink.close()
        _wait_for(lambda: any(f["uri"] == sink.uri for f in frames))
        assert [f["length"] for f in frames if f["uri"] == sink.uri] == [3]
    finally:
        unsubscribe()
