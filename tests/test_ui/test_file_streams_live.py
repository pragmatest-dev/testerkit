"""A file stream opened before a page is shown as live, and saved once it is closed."""

from __future__ import annotations

import asyncio
from pathlib import Path
from uuid import uuid4

from nicegui import ui
from nicegui.testing.user import User
from nicegui.testing.user_simulation import user_simulation

from testerkit.data.data_dir import files_folder, resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.data.files import FileStore
from testerkit.data.files.catalog_manager import acquire, release

_MAIN = Path(__file__).parent / "file_streams_main.py"


def _rows(user: User, name: str) -> list[tuple[str, str]]:
    return [
        (row["live"], row["filename"])
        for table in user.find(ui.table).elements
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
            await user.should_see("DONE", retries=100)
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
