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
    assert isinstance(result.exception, SystemExit)
    assert "testerkit.yaml" in result.output


@pytest.mark.parametrize("tool", ["testerkit_sessions", "testerkit_runs"])
def test_an_mcp_tool_answers_the_422_problem_object(unreadable_project: Path, tool: str) -> None:
    async def call():
        async with Client(create_mcp_server()) as client:
            return await client.call_tool(tool, {}, raise_on_error=False)

    result = asyncio.run(call())
    assert result.is_error is True
    assert result.structured_content is not None
    assert result.structured_content["type"] == "definition-not-loaded"
    assert "testerkit.yaml" in str(result.structured_content)


@pytest.mark.parametrize("path", ["/explore", "/metrics", "/results", "/files", "/channels/ch0"])
async def test_a_page_shows_the_card_naming_the_file(unreadable_project: Path, path: str) -> None:
    main_file = Path(__file__).parent / "test_ui" / "data_dir_error_pages_main.py"
    async with user_simulation(main_file=main_file) as user:
        await user.open(path)
        await user.should_see(_CARD_TITLE, retries=50)
        await user.should_see("testerkit.yaml")


def test_testerkit_yaml_is_read_alone_by_every_setting_reader(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A broken, unselected profile never breaks the settings read from testerkit.yaml."""
    from testerkit.connect import _default_station_id, _find_project_config
    from testerkit.data.data_dir import resolve_server_url
    from testerkit.data.files._backend import resolve_files_backend
    from testerkit.data.retention import _is_project_owned

    (tmp_path / "testerkit.yaml").write_text(
        "name: demo\ndefault_station: bench\nserver:\n  url: http://example.invalid\n"
        "files:\n  backend: file:///tmp/blobs\n"
    )
    (tmp_path / "profiles").mkdir()
    (tmp_path / "profiles" / "broken.yaml").write_text("not_a_key: [\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("TESTERKIT_FILES_BACKEND", raising=False)
    monkeypatch.delenv("TESTERKIT_SERVER_URL", raising=False)

    found = _find_project_config()
    assert found is not None and found[1].default_station == "bench"
    assert _default_station_id() == "bench"
    assert resolve_server_url() == "http://example.invalid"
    assert resolve_files_backend(tmp_path / "files", allow_override=True) == "file:///tmp/blobs"
    assert _is_project_owned(tmp_path / "data") is True


async def test_the_page_shell_replaces_what_it_built_with_the_card(
    unreadable_project: Path,
) -> None:
    """A ``ConfigError`` raised while a page is built inside ``page_layout()`` ends it with the
    card: nothing built before the error stays, and the code after the block still runs."""
    main_file = Path(__file__).parent / "test_ui" / "data_dir_error_pages_main.py"
    async with user_simulation(main_file=main_file) as user:
        await user.open("/shell-error")
        await user.should_see(_CARD_TITLE, retries=50)
        await user.should_see("fix testerkit.yaml")
        await user.should_not_see("built before the error")
        await user.should_see("the code after the shell still runs")
