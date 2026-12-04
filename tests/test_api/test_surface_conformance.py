"""CLI / HTTP / MCP surfaces follow the one convention (B6: Y56, Y60, Y144, Y173)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.api.app import create_api_router
from testerkit.api.responses import PartsListResponse, StationsListResponse
from testerkit.cli import main
from testerkit.mcp import tools as mcp_tools
from testerkit.models.config_problem import problem
from testerkit.store import copy_instrument_template


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "parts").mkdir()
    (tmp_path / "parts" / "family.yaml").write_text("name: Family\n")
    (tmp_path / "parts" / "variant.yaml").write_text("name: Variant\nbase: family\n")
    (tmp_path / "stations").mkdir()
    (tmp_path / "stations" / "bench.yaml").write_text(
        "name: Bench\ninstruments:\n  dmm:\n    definition: generic_dmm\n    mock: true\n"
    )
    (tmp_path / "instruments").mkdir()
    copy_instrument_template("generic_dmm", project_root=tmp_path)
    (tmp_path / "instruments" / "generic_dmm_hi.yaml").write_text("base: generic_dmm\nmodel: C\n")
    (tmp_path / "fixtures").mkdir()
    (tmp_path / "fixtures" / "fx_base.yaml").write_text("name: Base fixture\n")
    (tmp_path / "fixtures" / "fx_child.yaml").write_text("name: Child\nbase: fx_base\n")
    (tmp_path / "assets").mkdir()
    # One serial on two different definitions: both files load, the serial is ambiguous.
    for name, definition in (("dmm_a", "generic_dmm"), ("dmm_b", "generic_dmm_hi")):
        (tmp_path / "assets" / f"{name}.yaml").write_text(
            f"instrument: {definition}\nserial_number: SN-DUP\n"
        )
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def client(project: Path) -> TestClient:
    app = FastAPI()
    app.include_router(create_api_router())
    return TestClient(app)


@pytest.mark.parametrize(
    ("command", "base", "child"),
    [
        ("part", "family", "variant"),
        ("fixture", "fx_base", "fx_child"),
        ("instrument", "generic_dmm", "generic_dmm_hi"),
    ],
)
def test_list_shows_what_a_definition_is_the_base_of(
    project: Path, command: str, base: str, child: str
) -> None:
    result = CliRunner().invoke(main, [command, "list"])
    assert result.exit_code == 0, result.output
    assert any(line.startswith(f"{base} (base of {child})") for line in result.output.splitlines())


def test_station_capability_rows_say_role(client: TestClient, project: Path) -> None:
    body = client.get("/api/stations/bench/capabilities").json()
    assert body["capabilities"]
    assert all("role" in row and "instrument_name" not in row for row in body["capabilities"])
    assert body["capabilities"][0]["role"] == "dmm"


def test_parts_and_stations_lists_are_typed_rows(client: TestClient) -> None:
    parts = PartsListResponse.model_validate(client.get("/api/parts").json())
    assert {p.id for p in parts.parts} == {"family", "variant"}
    stations = StationsListResponse.model_validate(client.get("/api/stations").json())
    assert [s.id for s in stations.stations] == ["bench"]
    schemas = client.get("/api/openapi.json").json()["components"]["schemas"]
    assert "PartSummary" in schemas
    assert "StationSummary" in schemas


def test_ambiguous_asset_serial_is_the_problem_object_on_http_and_mcp(
    client: TestClient, project: Path
) -> None:
    http = client.get("/api/assets/SN-DUP")
    assert http.status_code == 422
    assert http.headers["content-type"].startswith("application/problem+json")
    # Y144: no config file is the cause, so a plain problem with the error's own text and
    # no `problems` extension — not "a definition file did not load".
    body = http.json()
    assert body["type"] == "about:blank"
    assert body["title"] == "Unprocessable Content"
    assert "serial 'SN-DUP' is on more than one asset" in body["detail"]
    assert "problems" not in body
    mcp = mcp_tools.testerkit_tool(action="get", type="asset", id="SN-DUP", project=str(project))
    assert mcp == http.json()


def test_asset_list_json_is_the_http_response(client: TestClient, project: Path) -> None:
    result = CliRunner().invoke(main, ["asset", "list", "--json"])
    assert result.exit_code == 0, result.output
    body = json.loads(result.output)
    assert set(body) == {"assets", "problems"}
    assert body == client.get("/api/assets").json()


def test_part_show_prints_each_band_rows_effective_region(project: Path) -> None:
    (project / "parts" / "banded.yaml").write_text(
        "name: Banded\n"
        "pins:\n  VOUT: {designator: J1.1, net: VOUT}\n"
        "characteristics:\n"
        "  vout:\n    function: dc_voltage\n    direction: output\n    unit: V\n    pin: VOUT\n"
        "    bands:\n"
        "      - when: {temperature: {low: 0, high: 100}}\n        value: 1.0\n"
        "      - when: {temperature: {low: 20, high: 30}}\n        value: 2.0\n"
    )
    result = CliRunner().invoke(main, ["part", "show", "banded"])
    assert result.exit_code == 0, result.output
    assert "band regions:" in result.output
    outer = next(line for line in result.output.splitlines() if "bands[0]:" in line)
    assert outer.endswith("minus characteristics.vout.bands[1]")


@pytest.mark.parametrize(
    ("kind", "route"),
    [
        ("station", "stations"),
        ("part", "parts"),
        ("profile", "profiles"),
        ("sequence", "sequences"),
        ("fixture", "fixtures"),
        ("instrument", "instruments"),
        ("asset", "assets"),
        ("run", "runs"),
    ],
)
def test_mcp_get_of_a_missing_definition_is_the_404_problem_object(
    client: TestClient, project: Path, kind: str, route: str
) -> None:
    result = mcp_tools.testerkit_tool(action="get", type=kind, id="nope", project=str(project))
    assert result["status"] == 404
    assert result["title"] == "Not Found"
    assert result["type"] == "about:blank"
    assert "nope" in result["detail"]
    assert "error" not in result
    assert client.get(f"/api/{route}/nope").status_code == 404


def test_mcp_unknown_action_is_the_400_problem_object(project: Path) -> None:
    result = mcp_tools.testerkit_tool(action="bogus", project=str(project))
    assert result["status"] == 400
    assert result["title"] == "Bad Request"
    assert result["type"] == "about:blank"
    assert "Unknown action 'bogus'" in result["detail"]
    assert "error" not in result


def test_problem_helper_is_about_blank_with_the_status_phrase() -> None:
    result = problem(501, "Not implemented")
    assert result == {
        "type": "about:blank",
        "title": "Not Implemented",
        "status": 501,
        "detail": "Not implemented",
    }
