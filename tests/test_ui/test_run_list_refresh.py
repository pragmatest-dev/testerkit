"""A run that has just ended shows on an open page: the pages read again when the index holds the
run (``run.materialized``), which can be after ``run.ended`` (#321).

The pages' data reads and their event log are stand-ins, so no daemon starts.
"""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from nicegui.testing.user_simulation import user_simulation

from testerkit.analysis.runs_query import RefusedRunFiles
from testerkit.data.event_store import EventStore
from testerkit.ui.editor import readings
from testerkit.ui.editor.readings import watch_runs  # before the conftest stub replaces it
from testerkit.ui.shared import services
from tests.test_ui.test_subscribe_with_refresh import _FakeEventStore


async def _until(reached: Callable[[], object]) -> None:
    for _ in range(250):
        if reached():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("the page did not read")


async def _a_run_ends(store: _FakeEventStore, index: list[str], seen: list[int]) -> None:
    """End a run that the index holds only a while later; the last read must have it."""
    store.emit({"event_type": "run.ended"})
    await asyncio.sleep(0.4)
    index.append("run")
    store.emit({"event_type": "run.materialized"})
    await _until(lambda: seen[-1] == 1)


async def test_the_results_list_reads_at_a_start_and_once_the_index_holds_the_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _FakeEventStore()
    index: list[str] = []
    seen: list[int] = []
    monkeypatch.setattr(EventStore, "get_shared", lambda *_args: store)
    monkeypatch.setattr(services, "get_recent_runs", lambda **_: seen.append(len(index)) or [])
    monkeypatch.setattr(services, "count_recent_runs", lambda **_: 0)
    monkeypatch.setattr(services, "get_refused_run_files", RefusedRunFiles)

    async with user_simulation(main_file=Path(__file__).parent / "results_page_main.py") as user:
        await user.open("/results")
        await _until(lambda: store.subscriber_count)
        read = len(seen)
        store.emit({"event_type": "run.started"})
        await _until(lambda: len(seen) > read)
        await _a_run_ends(store, index, seen)


async def test_the_measurements_page_reads_once_the_index_holds_the_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _FakeEventStore()
    index: list[str] = []
    seen: list[int] = []

    def _read(*_args: object) -> None:
        seen.append(len(index))
        raise ValueError("stand-in: nothing to draw")

    monkeypatch.setattr(EventStore, "get_shared", lambda *_args: store)
    async with user_simulation(main_file=Path(__file__).parent / "explore_page_main.py") as user:
        monkeypatch.setattr(sys.modules["testerkit.ui.pages.explore"], "_fetch_view", _read)
        await user.open("/explore")
        await _until(lambda: store.subscriber_count)
        await _a_run_ends(store, index, seen)


async def test_an_editors_readings_are_read_once_the_index_holds_the_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _FakeEventStore()
    index: list[str] = []
    seen: list[int] = []
    monkeypatch.setattr(EventStore, "get_shared", lambda *_args: store)
    monkeypatch.setattr(readings, "unsubscribe_when_page_closes", lambda _stop: None)

    watch_runs(lambda: seen.append(len(index)))
    seen.append(0)  # the editor's own first read
    await _a_run_ends(store, index, seen)
