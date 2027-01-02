"""The timers of the page shell."""

import asyncio
import gc
from typing import Any

import pytest
from nicegui import Client, core, ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.ui.shared import components, layout


async def _read_directly(read: Any, *args: Any) -> Any:
    """In place of NiceGUI's background read, which swallows the cancel that ends a test: a timer
    this fast would then never stop."""
    return read(*args)


async def test_a_page_dropped_before_it_connected_raises_nothing() -> None:
    async def page() -> None:
        with ui.row():  # as in the header: nothing else keeps this slot
            layout._create_prompts_bell()

    async with user_simulation(root=lambda: None) as user:
        ui.page("/shell")(page)
        before = set(Client.instances)
        await user.http_client.get("/shell")  # fetched, and never connected
        [client] = [Client.instances[i] for i in set(Client.instances) - before]
        raised: list[Exception] = []
        core.app.on_exception(raised.append)
        await asyncio.sleep(0.05)
        client.delete()
        gc.collect()
        await asyncio.sleep(0.05)
        assert not raised


async def test_the_lists_are_drawn_again_only_when_they_change(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """NiceGUI searches the bindings of every open page when a list is cleared, so doing that each
    second on each page would stop a server with many pages open."""
    prompts: list[dict[str, Any]] = []
    runs: list[tuple[str, str]] = []
    reads: list[int] = []
    cleared: list[ui.element] = []
    timer, clear = layout.PageTimer, ui.element.clear

    def read() -> list[dict[str, Any]]:
        reads.append(1)
        return list(prompts)

    def counted(element: ui.element) -> None:
        cleared.append(element)
        clear(element)

    monkeypatch.setattr(layout.run, "io_bound", _read_directly)
    monkeypatch.setattr(layout, "PageTimer", lambda _seconds, callback: timer(0.01, callback))
    monkeypatch.setattr(layout, "_get_pending_prompts", read)
    monkeypatch.setattr(layout, "_read_running_runs", lambda: list(runs))
    monkeypatch.setattr(layout, "prompts_ready", lambda: True)
    monkeypatch.setattr(components, "lookup_run_label", lambda run_id: (f"unit {run_id}", True))
    monkeypatch.setattr(ui.element, "clear", counted)

    async def idle() -> int:
        """How many lists are cleared while the timers run ten more times."""
        cleared.clear()
        until = len(reads) + 10
        while len(reads) < until:
            await asyncio.sleep(0.01)
        return len(cleared)

    async with user_simulation(root=lambda: None) as user:
        ui.page("/shell")(lambda: layout.create_layout("shell"))
        await user.open("/shell")
        await user.should_see("No prompts waiting")
        assert await idle() == 0

        prompts.append({"run_id": "r1", "step_name": "rail", "title": "Connect the probe"})
        runs.append(("r1", "s1"))
        await user.should_see("Connect the probe", retries=20)
        await user.should_see("1 running", retries=20)
        assert await idle() == 0

        prompts[0] = {**prompts[0], "title": "Turn the load on"}
        await user.should_see("Turn the load on", retries=20)
        await user.should_not_see("Connect the probe")

        prompts.clear()
        runs.clear()
        await user.should_see("No prompts waiting", retries=20)
        assert await idle() == 0
