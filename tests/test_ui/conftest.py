"""UI test isolation. Pages read the project's open questions through one process-wide
subscription to the event log of the project the server serves. Most page tests have nothing
to do with questions, and the canonical data dir they share holds whatever other runs left
open, so each test starts with an empty set and no subscription state of another test.

A test of the real path marks itself ``@pytest.mark.real_event_log``: it gets a fresh,
unsubscribed module, reads the project's actual event log, and puts everything back after.
"""

from __future__ import annotations

import asyncio
import inspect
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import create_autospec

import pytest
from nicegui import background_tasks

from testerkit.analysis import measured_names
from testerkit.data.event_store import EventStore
from testerkit.prompts.relay import OpenPrompts
from testerkit.ui.editor import readings as editor_readings
from testerkit.ui.pages.sequences import readings
from testerkit.ui.shared import dialogs as dialogs_module
from testerkit.ui.shared import layout

REPO_ROOT = Path(__file__).resolve().parents[2]


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "real_event_log: the test reads the project's real event log through the UI's "
        "open-questions subscription instead of an empty one",
    )


@pytest.fixture(autouse=True)
def _tasks_start_before_the_simulation_cancels_them(monkeypatch: pytest.MonkeyPatch) -> None:
    """A simulated browser that closes cancels the page's tasks. NiceGUI runs an async handler
    inside a task of its own: cancelled before its first step, the handler's coroutine is never
    awaited, which fails whichever test is running when it is collected."""
    cancel = background_tasks.teardown

    async def teardown() -> None:
        while any(
            (coro := task.get_coro()) is not None
            and inspect.getcoroutinestate(coro) == inspect.CORO_CREATED
            for task in background_tasks.running_tasks
        ):
            await asyncio.sleep(0)
        await cancel()

    monkeypatch.setattr(background_tasks, "teardown", teardown)


@pytest.fixture(autouse=True)
def _no_past_names(monkeypatch: pytest.MonkeyPatch) -> None:
    """The sequence editor asks past results for the names a step has recorded; a temporary
    project has none, and asking would start a daemon."""
    monkeypatch.setattr(measured_names, "recorded_names", lambda *_args, **_kwargs: [])


class _NoPast:
    """A store that holds no past readings."""

    def __enter__(self) -> _NoPast:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def measurement_identities(self) -> list[object]:
        return []


@pytest.fixture(autouse=True)
def _no_past_readings(monkeypatch: pytest.MonkeyPatch) -> None:
    """The sequence editor reads past readings and listens for ended runs; a temporary
    project has none, and either would start a daemon."""
    monkeypatch.setattr(readings, "MeasurementsQuery", _NoPast)
    monkeypatch.setattr(readings, "past_phases", list)
    monkeypatch.setattr(editor_readings, "watch_runs", lambda _refresh: None)


@pytest.fixture(autouse=True)
def _no_running_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    """The sidebar of every page asks for the running runs; a temporary project has none, and
    asking would start a daemon."""
    monkeypatch.setattr(layout, "get_running_runs", list)


@pytest.fixture(autouse=True)
def _open_dialogs(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    dialogs_module.reset_open_prompts()
    if request.node.get_closest_marker("real_event_log") is not None:
        # A test that chdirs into a tmp project must not start an event daemon for it.
        monkeypatch.setattr(dialogs_module, "served_project_root", lambda: REPO_ROOT)
    else:
        monkeypatch.setattr(dialogs_module, "_watched", OpenPrompts())
        # the log it reads: a stand-in with EventStore's methods (an offer or emit on it does
        # nothing and succeeds; a test that needs the log to answer uses real_event_log)
        monkeypatch.setattr(dialogs_module, "_store", create_autospec(EventStore, instance=True))
    yield
    dialogs_module.reset_open_prompts()
