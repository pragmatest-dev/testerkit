"""The filter box with several choices."""

import asyncio

import pytest
from nicegui import ui
from nicegui.testing import user_simulation

from testerkit.ui.shared.components import multi_select_filter


@pytest.mark.asyncio
async def test_the_hint_for_no_choice_goes_with_a_choice() -> None:
    chosen: list[list[str]] = []

    def root() -> None:
        multi_select_filter(
            "Project", ["alpha", "beta"], None, chosen.append, placeholder="All projects"
        )

    async with user_simulation(root=root) as user:
        await user.open("/")
        box = next(iter(user.find(kind=ui.select).elements))
        assert box.props["hint"] == "All projects"
        box.set_value(["alpha"])
        assert box.props["hint"].strip() == ""
        box.set_value([])
        assert box.props["hint"] == "All projects"
    assert chosen == [["alpha"], []]


@pytest.mark.asyncio
async def test_an_async_callback_is_awaited() -> None:
    called = asyncio.Event()

    async def on_change(chosen: list[str]) -> None:
        await asyncio.sleep(0)
        called.set()

    def root() -> None:
        multi_select_filter("Phase", ["alpha", "beta"], None, on_change)

    async with user_simulation(root=root) as user:
        await user.open("/")
        next(iter(user.find(kind=ui.select).elements)).set_value(["alpha"])
        await asyncio.wait_for(called.wait(), timeout=10)
