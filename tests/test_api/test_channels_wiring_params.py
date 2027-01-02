"""HTTP and MCP channel queries take the same three wiring filters."""

from __future__ import annotations

import asyncio
import inspect
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.api.app import create_api_router
from testerkit.data.channels.store import ChannelStore
from testerkit.data.data_dir import resolve_data_dir
from testerkit.mcp.server import create_mcp_server
from testerkit.mcp.tools import channels_tool

_FILTERS = {"instrument_role", "instrument_channel", "uut_pin"}


def test_http_and_mcp_channel_queries_take_the_wiring_filters() -> None:
    router = create_api_router()
    route = next(
        r for r in router.routes if getattr(r, "path", "").endswith("/channels/{channel_id}")
    )
    assert _FILTERS <= set(inspect.signature(route.endpoint).parameters)  # type: ignore[attr-defined]
    tool = asyncio.run(create_mcp_server().get_tool("testerkit_channels"))
    assert _FILTERS <= set(tool.parameters["properties"])


def test_a_channel_that_does_not_exist_is_not_found() -> None:
    name = f"known.{uuid4().hex[:8]}"
    store = ChannelStore(resolve_data_dir(), uuid4(), serve=True)
    store.open()
    try:
        store.write(name, 1.0)
    finally:
        store.close()
    app = FastAPI()
    app.include_router(create_api_router())
    client = TestClient(app)

    unknown = client.get("/api/channels/no-such-channel")
    assert unknown.status_code == 404, unknown.text
    assert unknown.json()["detail"] == "Channel 'no-such-channel' not found"
    assert unknown.json() == channels_tool("no-such-channel")
    # A channel that exists, asked for what it does not hold, answers empty.
    empty = client.get(f"/api/channels/{name}", params={"instrument_role": "nobody"})
    assert (empty.status_code, empty.json()["data"]) == (200, []), empty.text
    assert client.get(f"/api/channels/{name}").json()["data"]
