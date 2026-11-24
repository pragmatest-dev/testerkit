"""Pages that use definitions render the error card instead of failing (Y145).

A broken station file still refuses to be used (Y64): the dashboard and the launch page
show the card (file, problem, link to the list's problems filter) and never an exception.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nicegui.testing.user_simulation import user_simulation

from testerkit.api.app import create_api_router
from testerkit.mcp import tools as mcp_tools
from testerkit.ui.pages import dashboard

_CARD_TITLE = "This definition file did not load"
_PART = """\
id: p1
name: p1
characteristics:
  rail:
    function: dc_voltage
    direction: output
    unit: V
    pin: VOUT
"""


@pytest.fixture
def broken_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A project with one good and one broken station file, as the working directory."""
    stations = tmp_path / "stations"
    stations.mkdir()
    (stations / "good.yaml").write_text("id: good\nname: good\n")
    (stations / "bad.yaml").write_text("id: bad\nname: bad\nbogus_key: 1\n")
    parts = tmp_path / "parts"
    parts.mkdir()
    (parts / "p1.yaml").write_text(_PART)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(dashboard, "get_recent_runs", lambda _limit: [])
    return tmp_path


async def test_dashboard_with_a_broken_station_file_shows_the_card(broken_project: Path) -> None:
    main = Path(__file__).parent / "definition_error_pages_main.py"
    async with user_simulation(main_file=main) as user:
        await user.open("/")
        await user.should_see(_CARD_TITLE, retries=50)
        await user.should_see(str(broken_project / "stations" / "bad.yaml"), retries=50)
        await user.should_see("Show the files with problems")
        await user.should_see("bogus_key")


async def test_launch_page_refuses_to_launch_and_shows_why(broken_project: Path) -> None:
    main = Path(__file__).parent / "definition_error_pages_main.py"
    async with user_simulation(main_file=main) as user:
        await user.open("/launch")
        await user.should_see(_CARD_TITLE, retries=50)
        await user.should_see(str(broken_project / "stations" / "bad.yaml"))
        await user.should_not_see("Start Test")


async def test_part_requirements_page_shows_the_card(broken_project: Path) -> None:
    main = Path(__file__).parent / "definition_error_pages_main.py"
    async with user_simulation(main_file=main) as user:
        await user.open("/parts/p1/requirements")
        await user.should_see(_CARD_TITLE, retries=50)
        await user.should_see(str(broken_project / "stations" / "bad.yaml"))


async def test_part_stations_page_shows_the_card(broken_project: Path) -> None:
    main = Path(__file__).parent / "definition_error_pages_main.py"
    async with user_simulation(main_file=main) as user:
        await user.open("/parts/p1/stations")
        await user.should_see(_CARD_TITLE, retries=50)
        await user.should_see(str(broken_project / "stations" / "bad.yaml"))


def test_match_tool_returns_the_422_problem_object(broken_project: Path) -> None:
    result = mcp_tools.match_tool(part_id="p1", project=str(broken_project))

    assert result["type"] == "definition-not-loaded"
    assert result["status"] == 422
    assert result["problems"][0]["file"] == str(broken_project / "stations" / "bad.yaml")


def test_match_route_is_422_problem_json(broken_project: Path) -> None:
    app = FastAPI()
    app.include_router(create_api_router())

    response = TestClient(app).get("/api/match", params={"part_id": "p1"})

    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["type"] == "definition-not-loaded"
