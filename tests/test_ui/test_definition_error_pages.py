"""Pages that use definitions render the error card instead of failing (Y145).

A broken station file still refuses to be used (Y64): the dashboard and the launch page
show the card (file, problem, link to the list's problems filter) and never an exception.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.api.app import create_api_router
from testerkit.mcp import tools as mcp_tools
from testerkit.ui.pages import dashboard

_CARD_TITLE = "This definition file did not load"
_PART = """\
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
    (stations / "good.yaml").write_text("name: good\n")
    (stations / "bad.yaml").write_text("name: bad\nbogus_key: 1\n")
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


@pytest.mark.parametrize(
    ("body", "needle"),
    [
        ("runner:\n  addopts: -x\n", "a profile cannot carry pytest options"),
        ("extends: b\n", "Cyclic profile extends chain"),
        ("extends: nope\n", "extends unknown profile 'nope'"),
        ("runner:\n  markers:\n    - usefixtures: [dmm]\n", "can't be added from config"),
    ],
)
async def test_profiles_page_shows_a_bad_profile_as_a_problem_row(
    broken_project: Path, body: str, needle: str
) -> None:
    (broken_project / "testerkit.yaml").write_text("name: demo\n")
    profiles = broken_project / "profiles"
    profiles.mkdir()
    (profiles / "a.yaml").write_text(body)
    (profiles / "b.yaml").write_text("extends: a\n" if "Cyclic" in needle else "description: ok\n")
    main = Path(__file__).parent / "definition_error_pages_main.py"
    async with user_simulation(main_file=main) as user:
        await user.open("/profiles")
        await user.should_see("with problems", retries=50)
        table = next(iter(user.find(kind=ui.table).elements))
        row_a = next(row for row in table.rows if row["name"] == "a")
        assert row_a["status"] == "error"
        assert needle in row_a["problem"]


@pytest.fixture
def duplicate_parts_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Two part files with one id, and a good station, as the working directory."""
    (tmp_path / "parts" / "lab").mkdir(parents=True)
    (tmp_path / "parts" / "dup.yaml").write_text("name: dup\ncharacteristics: {}\n")
    (tmp_path / "parts" / "lab" / "dup.yaml").write_text("name: dup\ncharacteristics: {}\n")
    (tmp_path / "stations").mkdir()
    (tmp_path / "stations" / "good.yaml").write_text("name: good\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(dashboard, "get_recent_runs", lambda _limit: [])
    return tmp_path


async def test_parts_page_shows_duplicate_ids_as_problem_rows_with_paths(
    duplicate_parts_project: Path,
) -> None:
    main = Path(__file__).parent / "definition_error_pages_main.py"
    async with user_simulation(main_file=main) as user:
        await user.open("/parts")
        await user.should_see("with problems", retries=50)
        table = next(iter(user.find(kind=ui.table).elements))
        bad = [row for row in table.rows if row["provenance"] == "error"]
        assert sorted(row["row_key"] for row in bad) == ["parts/dup.yaml", "parts/lab/dup.yaml"]
        assert all(row["problem"].startswith(row["row_key"]) for row in bad)
        assert all("also defined in" in row["problem"] for row in bad)
        keys = [row["row_key"] for row in table.rows]
        assert len(keys) == len(set(keys))


async def test_launch_page_refuses_when_part_ids_are_duplicated(
    duplicate_parts_project: Path,
) -> None:
    main = Path(__file__).parent / "definition_error_pages_main.py"
    async with user_simulation(main_file=main) as user:
        await user.open("/launch")
        await user.should_see(_CARD_TITLE, retries=50)
        await user.should_not_see("Start Test")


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


async def test_launch_page_offers_the_sequences_and_needs_no_test_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "sequences").mkdir()
    (tmp_path / "sequences" / "buck.yaml").write_text(
        "steps:\n  - {name: rail, test: tests/test_rail.py::test_rail}\n"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(dashboard, "get_recent_runs", lambda _limit: [])
    main = Path(__file__).parent / "definition_error_pages_main.py"
    async with user_simulation(main_file=main) as user:
        await user.open("/launch")
        await user.should_see("Sequence (optional)", retries=50)
        await user.should_see("Test Path (optional)")
