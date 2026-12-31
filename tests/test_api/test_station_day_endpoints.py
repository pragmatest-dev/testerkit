"""HTTP route and MCP tool for the station-day label (D28 P1b).

The route returns the Query API's model and the MCP tool returns what the route returns.
Storage: the canonical singleton runs daemon, isolated by a unique ``uut_part_number``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastmcp.exceptions import ToolError

from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.api.app import create_api_router
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.read_models import StationDayLabel
from testerkit.data.run_store import RunStore
from tests.test_api.test_input_set_endpoints import _call_registered_tool
from tests.test_read_models import _Meas, _synthetic_run

_STARTED = datetime(2026, 9, 26, 10, 0, tzinfo=UTC)


@pytest.fixture(scope="module")
def zoned_part() -> str:
    part = f"PN-DAYLABEL-{uuid4().hex[:8]}"
    runs_dir = resolve_data_dir() / "runs" / "test-station-day-endpoints"
    for host, offset, zone in (
        ("bench-la", -420, "America/Los_Angeles"),
        ("bench-tokyo", 540, "Asia/Tokyo"),
    ):
        path, _ = _synthetic_run(
            Path("."),
            [_Meas(value=1.0, vector_index=0, inputs={"vin": 5.0})],
            part=part,
            station=host,
            started=_STARTED,
            offset=offset,
            zone=zone,
            output_dir=runs_dir,
        )
        notifier = RunStore()
        try:
            notifier.notify_new_run(path)
        finally:
            notifier.close()
    return part


@pytest.fixture(scope="module")
def client() -> TestClient:
    app = FastAPI()
    app.include_router(create_api_router())
    return TestClient(app)


def test_route_returns_the_query_apis_label(client: TestClient, zoned_part: str) -> None:
    resp = client.get("/api/metrics/station-day-label", params={"uut_part_number": zoned_part})
    assert resp.status_code == 200
    got = StationDayLabel.model_validate(resp.json()["data"])
    with MeasurementsQuery() as q:
        assert q.station_day_label(uut_part_number=zoned_part) == got
    assert got.label == "Day (each station's local time)"


def test_route_narrows_by_station(client: TestClient, zoned_part: str) -> None:
    resp = client.get(
        "/api/metrics/station-day-label",
        params={"uut_part_number": zoned_part, "station_hostname": "bench-la"},
    )
    assert resp.json()["data"] == {"label": "Day (station time, America/Los_Angeles)"}
    nowhere = client.get(
        "/api/metrics/station-day-label",
        params={"uut_part_number": zoned_part, "station_hostname": "nowhere"},
    )
    assert nowhere.json()["data"] == {"label": "UTC day"}


def test_route_takes_the_since_until_window(client: TestClient, zoned_part: str) -> None:
    # Both runs sit on station day 2026-09-26; a window after it holds none of them.
    inside = client.get(
        "/api/metrics/station-day-label",
        params={"uut_part_number": zoned_part, "since": "2026-09-26", "until": "2026-09-26"},
    )
    assert inside.json()["data"] == {"label": "Day (each station's local time)"}
    outside = client.get(
        "/api/metrics/station-day-label",
        params={"uut_part_number": zoned_part, "since": "2026-09-27"},
    )
    assert outside.json()["data"] == {"label": "UTC day"}


def test_mcp_tool_matches_the_http_route(client: TestClient, zoned_part: str) -> None:
    http = client.get(
        "/api/metrics/station-day-label", params={"uut_part_number": zoned_part}
    ).json()
    mcp = _call_registered_tool("testerkit_station_day_label", {"uut_part_number": zoned_part})
    assert mcp == http
    window = {"uut_part_number": zoned_part, "since": "2026-09-27"}
    assert (
        _call_registered_tool("testerkit_station_day_label", window)
        == client.get("/api/metrics/station-day-label", params=window).json()
    )


def test_route_and_mcp_take_lists(client: TestClient, zoned_part: str) -> None:
    params = {
        "uut_part_number": [zoned_part, "nowhere"],
        "station_hostname": ["bench-la", "bench-tokyo"],
    }
    http = client.get("/api/metrics/station-day-label", params=params)
    assert http.status_code == 200
    assert http.json()["data"] == {"label": "Day (each station's local time)"}
    with MeasurementsQuery() as q:
        label = q.station_day_label(
            uut_part_number=params["uut_part_number"], station_hostname=params["station_hostname"]
        ).label
        assert label == http.json()["data"]["label"]
    assert _call_registered_tool("testerkit_station_day_label", params) == http.json()
    one = {"uut_part_number": [zoned_part], "station_hostname": ["bench-la"]}
    assert (
        _call_registered_tool("testerkit_station_day_label", one)
        == client.get("/api/metrics/station-day-label", params=one).json()
        == {"data": {"label": "Day (station time, America/Los_Angeles)"}}
    )


def test_mcp_malformed_date_is_an_error_not_a_raise(zoned_part: str) -> None:
    with pytest.raises(ToolError, match="422"):
        _call_registered_tool(
            "testerkit_station_day_label", {"uut_part_number": zoned_part, "since": "2026-13-45"}
        )
