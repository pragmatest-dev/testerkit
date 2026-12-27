"""Refresh and a finished run load the open Metrics tab again, one load at a time; a tab change
alone does not.

The page's data reads and its event log are stand-ins, so no daemon starts.
"""

from __future__ import annotations

import asyncio
import sys
import threading
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from tests.test_ui.test_subscribe_with_refresh import _FakeEventStore


async def _until(reached: Callable[[], object]) -> None:
    for _ in range(100):
        if reached():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("the tab was not loaded")


@asynccontextmanager
async def _page(
    monkeypatch: pytest.MonkeyPatch,
    pareto: Callable[[], None],
    retest: Callable[[], None] = lambda: None,
) -> AsyncIterator[tuple[User, _FakeEventStore]]:
    """The Metrics page on its Pareto tab; ``pareto`` and ``retest`` run as those tabs read."""
    store = _FakeEventStore()
    main = Path(__file__).parent / "metrics_page_main.py"
    async with user_simulation(main_file=main) as user:
        page = sys.modules["testerkit.ui.pages.metrics_page"]

        def _pareto(*_args: object) -> tuple:
            pareto()
            return [], "Top failures", "", "Part", None

        def _retest(*_args: object) -> list:
            retest()
            return []

        monkeypatch.setattr(page, "_fetch_pareto_data", _pareto)
        monkeypatch.setattr(page, "_safe_metric_query", _retest)
        monkeypatch.setattr(page, "_fetch_day_label", lambda *_args: "Day")
        monkeypatch.setattr(page, "_fetch_development_view", lambda *_args: "none")
        monkeypatch.setattr(page, "get_runs_filter_options", lambda: {})
        monkeypatch.setattr(page.EventStore, "get_shared", lambda *_args: store)

        await user.open("/metrics?tab=Pareto")
        await _until(lambda: store.subscriber_count)
        yield user, store


async def test_refresh_and_a_finished_run_load_the_open_tab_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    loads: list[str] = []
    async with _page(
        monkeypatch, lambda: loads.append("Pareto"), lambda: loads.append("Retest")
    ) as (user, store):
        await _until(lambda: loads == ["Pareto"])

        user.find(kind=ui.button, content="Refresh").click()
        await _until(lambda: loads == ["Pareto"] * 2)

        store.emit({"event_type": "run.materialized"})
        await _until(lambda: loads == ["Pareto"] * 3)

        tabs = next(iter(user.find(kind=ui.tabs).elements))
        tabs.set_value("Retest")
        await _until(lambda: loads[-1] == "Retest")
        tabs.set_value("Pareto")
        await asyncio.sleep(0.2)
        assert loads == ["Pareto"] * 3 + ["Retest"]


async def test_a_run_shows_once_the_index_holds_it_not_when_it_ends(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    index: list[str] = []
    seen: list[int] = []
    async with _page(monkeypatch, lambda: seen.append(len(index))) as (_user, store):
        await _until(lambda: seen == [0])

        store.emit({"event_type": "run.ended"})
        await asyncio.sleep(0.5)  # the index reads the run only after the run has ended
        index.append("run")
        store.emit({"event_type": "run.materialized"})

        await _until(lambda: seen[-1] == 1)
        assert seen == [0, 1]


async def test_one_load_runs_at_a_time_and_one_more_follows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    release = threading.Event()
    lock = threading.Lock()
    running: list[int] = []
    most = [0]
    started = [0]

    def _slow() -> None:
        with lock:
            started[0] += 1
            running.append(1)
            most[0] = max(most[0], len(running))
        release.wait(5)
        with lock:
            running.pop()

    async with _page(monkeypatch, _slow) as (user, store):
        await _until(lambda: started[0] == 1)
        for _ in range(3):
            user.find(kind=ui.button, content="Refresh").click()
            store.emit({"event_type": "run.materialized"})
            await asyncio.sleep(0.3)
        assert (started[0], most[0]) == (1, 1)

        release.set()
        await _until(lambda: started[0] == 2 and not running)
        await asyncio.sleep(0.5)
        assert (started[0], most[0]) == (2, 1)
