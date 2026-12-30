"""A page for one run, channel or session during an index build says that the index is being
built, not "not found", and loads again when it is (Y335)."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.data.index_wait import IndexStatus
from testerkit.ui.shared import components, services

_MAIN = Path(__file__).parent / "index_pages_main.py"
_NO_RUN = f"/results/{UUID(int=1)}"


@pytest.fixture
def building(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, IndexStatus]]:
    """The indexes that are not built, as the pages are told. Every lookup finds nothing."""
    monkeypatch.chdir(tmp_path)
    found: dict[str, IndexStatus] = {}
    monkeypatch.setattr(components, "indexes_being_built", lambda _data_dir: dict(found))
    monkeypatch.setattr(services, "get_run_detail", lambda _run: (None, [], [], False))
    monkeypatch.setattr(services, "list_channels", lambda: [])
    monkeypatch.setattr(services, "query_sessions", lambda: {"sessions": []})
    components._session_facts.cache_clear()
    yield found
    components._session_facts.cache_clear()


@pytest.mark.parametrize(
    ("store", "address", "not_found"),
    [
        ("runs", _NO_RUN, "Run not found."),
        ("channels", "/channels/ghost", "Channel 'ghost' is not registered."),
        ("events", "/banner", "Session not found"),
    ],
)
async def test_a_page_says_the_index_is_being_built_and_loads_when_it_is(
    building: dict[str, IndexStatus],
    monkeypatch: pytest.MonkeyPatch,
    store: str,
    address: str,
    not_found: str,
) -> None:
    building[store] = IndexStatus(False, 3, 10)
    loads: list[bool] = []
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(address)
        monkeypatch.setattr(ui.navigate, "reload", lambda: loads.append(True))
        await user.should_see(f"The {store} index is still being built.", retries=50)
        await user.should_see("3 of 10 files read.")
        await user.should_not_see(not_found)

        building[store] = IndexStatus(False, 7, 10)
        await user.should_see("7 of 10 files read.", retries=50)
        assert not loads
        del building[store]
        for _ in range(50):
            if loads:
                break
            await asyncio.sleep(0.1)
        assert loads


@pytest.mark.parametrize(
    ("address", "not_found"),
    [
        (_NO_RUN, "Run not found."),
        ("/channels/ghost", "Channel 'ghost' is not registered."),
        ("/banner", "Session not found"),
    ],
)
async def test_with_the_indexes_built_a_page_says_not_found(
    building: dict[str, IndexStatus], address: str, not_found: str
) -> None:
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(address)
        await user.should_see(not_found, retries=50)


def test_a_session_not_found_during_a_build_is_looked_for_again(
    building: dict[str, IndexStatus], monkeypatch: pytest.MonkeyPatch
) -> None:
    session = str(uuid4())
    building["events"] = IndexStatus(False, 0, 10)
    assert components.lookup_session_label(session) == ("(unknown)", False)

    listed: dict[str, Any] = {"session_id": session, "occurred_at": "2026-05-31T12:00:00+00:00"}
    monkeypatch.setattr(services, "query_sessions", lambda: {"sessions": [listed]})
    building.clear()

    assert components.lookup_session_label(session)[1]
