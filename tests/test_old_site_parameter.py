"""The ``site`` of a channel read is now ``site_index``: HTTP, MCP and the command each say so."""

from __future__ import annotations

import asyncio

from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastmcp import Client

from testerkit.api.app import create_api_router
from testerkit.cli import main
from testerkit.mcp.server import create_mcp_server


def test_the_route_gives_the_new_parameter() -> None:
    app = FastAPI()
    app.include_router(create_api_router())
    client = TestClient(app, raise_server_exceptions=False)
    answer = client.get("/api/channels/v?site=left")
    assert answer.status_code == 400
    assert "`site` is now `site_index`" in answer.text


def test_the_mcp_tool_gives_the_new_argument() -> None:
    async def call() -> str:
        async with Client(create_mcp_server()) as mcp:
            arguments = {"channel_id": "v", "site": "0"}
            result = await mcp.call_tool("testerkit_channels", arguments, raise_on_error=False)
            return str(result.structured_content)

    assert "`site` is now `site_index`" in asyncio.run(call())


def test_the_command_gives_the_new_option() -> None:
    result = CliRunner().invoke(main, ["channels", "v", "--site", "left"])
    assert result.exit_code == 2
    assert "--site is now --site-index" in result.output
