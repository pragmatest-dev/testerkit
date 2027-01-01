"""A file stream opened before a page is shown as live, and saved once it is closed."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterator
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from nicegui import ui
from nicegui.testing.user import User
from nicegui.testing.user_simulation import user_simulation

from testerkit.data._flight_errors import FlightQueryError
from testerkit.data.data_dir import files_folder, resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.data.events import SessionEnded
from testerkit.data.files import FileStore
from testerkit.data.files.catalog_manager import acquire, release
from testerkit.data.files.streaming import StreamingSink
from testerkit.ui.shared import services

_MAIN = Path(__file__).parent / "file_streams_main.py"


def _rows(user: User, name: str) -> list[tuple[str, str]]:
    try:
        tables = user.find(ui.table).elements
    except AssertionError:  # the list has not been read yet
        return []
    return [
        (row["live"], row["filename"])
        for table in tables
        for row in table.rows
        if row["filename"].startswith(name)
    ]


async def test_the_pages_show_a_stream_opened_before_them_until_it_is_saved() -> None:
    files_dir = files_folder(resolve_data_dir())
    files_dir.mkdir(parents=True, exist_ok=True)
    acquire(files_dir)  # as `testerkit serve` does
    try:
        sid = uuid4()
        name = f"live-{sid.hex[:8]}"
        events = EventStore.get_shared(resolve_data_dir())
        sink = FileStore().open_stream(
            name, format="raw", session_id=str(sid), event_log=events.get_event_log(sid)
        )
        sink.write(b"abc")
        events.flush()

        async with user_simulation(main_file=_MAIN) as user:
            await user.open(f"/files?session_id={sid}")
            await user.should_see(ui.table, retries=50)
            assert _rows(user, name) == [("● live", name)]

            await user.open(f"/panel?session={sid}")
            await user.should_see("still being written", retries=50)
            panel = user.client

            sink.close()
            events.flush()
            await user.should_see("DONE", retries=50)
            await user.should_not_see("still being written")
            assert panel is user.client

            await user.open(f"/files?session_id={sid}")
            for _ in range(100):
                if _rows(user, name) == [("○ done", f"{name}.bin")]:
                    break
                await asyncio.sleep(0.1)
            assert _rows(user, name) == [("○ done", f"{name}.bin")]
    finally:
        release(files_dir)


async def test_the_files_page_drops_the_live_row_when_the_stream_closes() -> None:
    files_dir = files_folder(resolve_data_dir())
    files_dir.mkdir(parents=True, exist_ok=True)
    acquire(files_dir)
    try:
        sid = uuid4()
        name = f"live-{sid.hex[:8]}"
        events = EventStore.get_shared(resolve_data_dir())
        sink = FileStore().open_stream(
            name, format="raw", session_id=str(sid), event_log=events.get_event_log(sid)
        )
        sink.write(b"abc")
        events.flush()

        async with user_simulation(main_file=_MAIN) as user:
            await user.open(f"/files?session_id={sid}")
            await user.should_see(ui.table, retries=50)
            sink.close()
            events.flush()
            for _ in range(100):
                if _rows(user, name) == [("○ done", f"{name}.bin")]:
                    break
                await asyncio.sleep(0.1)
            assert _rows(user, name) == [("○ done", f"{name}.bin")]
    finally:
        release(files_dir)


@pytest.fixture
def files_service() -> Iterator[None]:
    files_dir = files_folder(resolve_data_dir())
    files_dir.mkdir(parents=True, exist_ok=True)
    acquire(files_dir)
    try:
        yield
    finally:
        release(files_dir)


def _stream(session_id: UUID, name: str) -> StreamingSink:
    events = EventStore.get_shared(resolve_data_dir())
    sink = FileStore().open_stream(
        name, format="raw", session_id=str(session_id), event_log=events.get_event_log(session_id)
    )
    sink.write(b"abc")
    events.flush()
    return sink


async def _until(condition: Callable[[], bool]) -> None:
    for _ in range(100):
        if condition():
            return
        await asyncio.sleep(0.1)
    assert condition()


async def test_the_pages_say_a_stream_of_an_ended_session_was_not_closed(
    files_service: None,
) -> None:
    sid = uuid4()
    name = f"cut-{sid.hex[:8]}"
    _stream(sid, name)
    events = EventStore.get_shared(resolve_data_dir())

    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/panel?session={sid}")
        await user.should_see("still being written", retries=50)
        events.emit(SessionEnded(session_id=sid))
        events.flush()
        await user.should_see("NOT CLOSED", retries=50)
        await user.should_not_see("still being written")

        await user.open(f"/files?session_id={sid}")
        await user.should_see(ui.table, retries=50)
        await _until(lambda: _rows(user, name) == [("not closed", name)])


async def test_the_pages_keep_their_rows_while_the_streams_are_not_known(
    files_service: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    sid = uuid4()
    name = f"kept-{sid.hex[:8]}"
    sink = _stream(sid, name)
    read = services.list_with_streams
    unknown_reads: list[None] = []

    def unknown(files_dir: Path, query: services.ListingQuery) -> tuple[list, None]:
        unknown_reads.append(None)
        return read(files_dir, query)[0], None

    async with user_simulation(main_file=_MAIN) as user:
        for page in (f"/files?session_id={sid}", f"/panel?session={sid}"):
            monkeypatch.setattr(services, "list_with_streams", read)
            await user.open(page)
            await user.should_see(
                "still being written" if "panel" in page else ui.table, retries=50
            )
            monkeypatch.setattr(services, "list_with_streams", unknown)
            seen = len(unknown_reads)
            other = _stream(sid, "other")  # says that the list changed
            await _until(lambda: len(unknown_reads) > seen)
            await asyncio.sleep(0.6)
            if "panel" in page:
                await user.should_see("still being written")
            else:
                assert _rows(user, name) == [("● live", name)]
            other.close()
    sink.close()


async def test_the_files_page_says_why_the_files_cannot_be_listed(
    monkeypatch: pytest.MonkeyPatch, files_service: None
) -> None:
    def fail(*_: object) -> None:
        raise FlightQueryError("the files service does not answer")

    _stream(uuid4(), "unlisted").close()
    monkeypatch.setattr(services, "list_with_streams", fail)
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/files")
        await user.should_see("The files can't be listed now.", retries=50)
        await user.should_see("the files service does not answer")


async def test_the_session_filter_covers_the_live_rows(files_service: None) -> None:
    mine, other = uuid4(), uuid4()
    name = f"flt-{mine.hex[:8]}"
    sinks = [_stream(mine, f"{name}-mine"), _stream(other, f"{name}-other")]

    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/files?session_id={mine}")
        await user.should_see(ui.table, retries=50)
        assert _rows(user, name) == [("● live", f"{name}-mine")]
    for sink in sinks:
        sink.close()


async def test_a_stream_closed_after_its_session_ended_becomes_done(files_service: None) -> None:
    sid = uuid4()
    sink = _stream(sid, f"late-{sid.hex[:8]}")
    events = EventStore.get_shared(resolve_data_dir())

    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/panel?session={sid}")
        await user.should_see("still being written", retries=50)
        events.emit(SessionEnded(session_id=sid))
        events.flush()
        await user.should_see("NOT CLOSED", retries=100)

        sink.close()
        events.flush()
        await user.should_see("DONE", retries=100)
        await user.should_not_see("NOT CLOSED")
        await user.should_see(ui.link)


async def test_the_files_page_keeps_one_read_while_the_streams_are_not_known(
    files_service: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    sid = uuid4()
    name = f"one-{sid.hex[:8]}"
    sink = _stream(sid, name)
    read = services.list_with_streams
    unknown_reads: list[None] = []

    def unknown(files_dir: Path, query: services.ListingQuery) -> tuple[list, None]:
        unknown_reads.append(None)
        return read(files_dir, query)[0], None

    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/files?session_id={sid}")
        await _until(lambda: _rows(user, name) == [("● live", name)])
        monkeypatch.setattr(services, "list_with_streams", unknown)
        sink.close()  # saved, and the page is told
        EventStore.get_shared(resolve_data_dir()).flush()
        await _until(lambda: bool(unknown_reads))
        await asyncio.sleep(0.6)
        assert _rows(user, name) == [("● live", name)]
