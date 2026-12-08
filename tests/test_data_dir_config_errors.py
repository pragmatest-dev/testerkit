"""A ``testerkit.yaml`` that does not load is one error shape on every surface that reads the
project's data folder (Y218 (103), fix12 J3): the CLI prints it and exits 1, an MCP tool
answers the 422 problem object, an HTTP route answers 422, a UI page shows the error card.
The data folder is never guessed from a project that cannot be read."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from click.testing import CliRunner
from fastmcp import Client
from nicegui.testing.user_simulation import user_simulation

from testerkit.cli import main
from testerkit.mcp.server import create_mcp_server

_CARD_TITLE = "This definition file did not load"


@pytest.fixture
def unreadable_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "testerkit.yaml").write_text("name: demo\nnot_a_key: [\n")
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.mark.parametrize("command", [["runs"], ["daemon", "status"], ["show", "abc"]])
def test_the_cli_prints_the_error_and_exits_1(unreadable_project: Path, command: list[str]) -> None:
    result = CliRunner().invoke(main, command)
    assert result.exit_code == 1
    assert "testerkit.yaml" in result.output and "Traceback" not in result.output


def test_an_mcp_tool_answers_the_422_problem_object(unreadable_project: Path) -> None:
    async def call():
        async with Client(create_mcp_server()) as client:
            return await client.call_tool("testerkit_sessions", {}, raise_on_error=False)

    result = asyncio.run(call())
    assert result.is_error is True
    assert result.structured_content is not None
    assert result.structured_content["type"] == "definition-not-loaded"
    assert "testerkit.yaml" in str(result.structured_content)


@pytest.mark.parametrize("path", ["/explore", "/metrics", "/results"])
async def test_a_page_shows_the_card_naming_the_file(unreadable_project: Path, path: str) -> None:
    main_file = Path(__file__).parent / "test_ui" / "data_dir_error_pages_main.py"
    async with user_simulation(main_file=main_file) as user:
        await user.open(path)
        await user.should_see(_CARD_TITLE, retries=50)
        await user.should_see("testerkit.yaml")
