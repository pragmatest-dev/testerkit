"""The filter ``role`` of events is now ``instrument_role``, and each way to ask says so (#466)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

import pytest
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastmcp import Client

from testerkit.api.app import create_api_router
from testerkit.cli import main
from testerkit.connect import StationConnection
from testerkit.data.event_log import EventLog
from testerkit.data.event_store import EventStore
from testerkit.mcp.server import create_mcp_server
from testerkit.mcp.tools import events_query
from testerkit.ui.shared.event_binding import ui_subscribe


def test_the_route_gives_the_new_parameter() -> None:
    app = FastAPI()
    app.include_router(create_api_router())
    client = TestClient(app, raise_server_exceptions=False)
    answer = client.get("/api/events?role=dmm")
    assert answer.status_code == 400
    assert "`role` is now `instrument_role`" in answer.text


def test_the_mcp_tool_gives_the_new_argument() -> None:
    async def call() -> str:
        async with Client(create_mcp_server()) as mcp:
            result = await mcp.call_tool("testerkit_events", {"role": "dmm"}, raise_on_error=False)
            return str(result.structured_content)

    assert "`role` is now `instrument_role`" in asyncio.run(call())


def test_the_command_gives_the_new_option() -> None:
    result = CliRunner().invoke(main, ["events", "--role", "dmm"])
    assert result.exit_code == 2
    assert "--role is now --instrument-role" in result.output


@pytest.mark.parametrize(
    "call",
    [
        EventLog.events,
        EventStore.events,
        EventStore.on_event,
        StationConnection.events,
        StationConnection.on_event,
        ui_subscribe,
    ],
)
def test_python_gives_the_new_keyword(call: Callable[..., object]) -> None:
    with pytest.raises(TypeError, match="no longer takes 'role'; use 'instrument_role'"):
        call(None, role="dmm")


def test_the_query_has_only_the_new_name() -> None:
    with pytest.raises(TypeError):
        events_query(role="dmm")  # type: ignore[call-arg]
