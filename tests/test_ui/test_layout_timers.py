"""The timers of the page shell."""

import asyncio
import gc

from nicegui import Client, core, ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.ui.shared import layout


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
