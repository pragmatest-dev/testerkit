"""HTTP and MCP channel queries take the same three wiring filters."""

from __future__ import annotations

import asyncio
import inspect

from testerkit.api.app import create_api_router
from testerkit.mcp.server import create_mcp_server

_FILTERS = {"instrument_role", "instrument_channel", "uut_pin"}


def test_http_and_mcp_channel_queries_take_the_wiring_filters() -> None:
    router = create_api_router()
    route = next(
        r for r in router.routes if getattr(r, "path", "").endswith("/channels/{channel_id}")
    )
    assert _FILTERS <= set(inspect.signature(route.endpoint).parameters)  # type: ignore[attr-defined]
    tool = asyncio.run(create_mcp_server().get_tool("testerkit_channels"))
    assert _FILTERS <= set(tool.parameters["properties"])
