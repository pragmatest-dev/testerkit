"""Closing a simulated browser leaves no handler behind that never ran (``conftest.py``)."""

from __future__ import annotations

from nicegui import background_tasks, ui
from nicegui.testing import user_simulation


async def test_a_task_made_just_before_the_browser_closes_still_starts() -> None:
    started: list[bool] = []

    async def handler() -> None:
        started.append(True)

    async with user_simulation(lambda: ui.label("page")) as user:
        await user.open("/")
        background_tasks.create(handler())

    assert started == [True]
