"""HTTP routes and MCP tools for input-set cells and raw values (D28 P2).

The routes return the Query API's models, and each MCP tool returns what its HTTP route returns.
Storage: the canonical singleton runs daemon, isolated by a unique ``uut_part_number``.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastmcp import Client

from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.api.app import create_api_router
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.read_models import (
    InputSetCell,
    InputSetCellsRequest,
    InputSetValueRow,
    InputSetValuesRequest,
)
from testerkit.data.run_store import RunStore
from testerkit.mcp.server import create_mcp_server
from testerkit.mcp.tools import input_set_values_tool
from tests.test_read_models import _Meas, _synthetic_run

_DAY1 = datetime(2026, 9, 26, 10, 0, tzinfo=UTC)
_DAY2 = _DAY1 + timedelta(days=1)


def _ingest(ms: list[_Meas], part: str, started: datetime) -> None:
    runs_dir = resolve_data_dir() / "runs" / "test-input-set-endpoints"
    path, _ = _synthetic_run(Path("."), ms, part=part, started=started, output_dir=runs_dir)
    notifier = RunStore()
    try:
        notifier.notify_new_run(path)
    finally:
        notifier.close()


@pytest.fixture(scope="session")
def endpoint_part() -> str:
    name = f"PN-ENDPOINTS-{uuid4().hex[:8]}"
    ms = [
        _Meas(value=1.0, vector_index=0, inputs={"vin": 3.3}),
        _Meas(value=3.0, vector_index=1, inputs={"vin": 5.0}, outputs={"v_read": 2.9}),
        _Meas(value=9.0, vector_index=2, vector_retry=0, inputs={"vin": 7.0}),
        _Meas(value=9.5, vector_index=2, vector_retry=1, inputs={"vin": 7.0}),
    ]
    _ingest(ms, name, _DAY1)
    _ingest(ms, name, _DAY2)
    return name


@pytest.fixture(scope="session")
def phased() -> str:
    """One part, the same measurement in production, validation and development."""
    name = f"PN-ENDPOINTS-PH-{uuid4().hex[:8]}"
    for phase in ("production", "validation", "development"):
        runs_dir = resolve_data_dir() / "runs" / "test-input-set-endpoints"
        path, _ = _synthetic_run(
            Path("."),
            [_Meas(value=3.0, vector_index=0, inputs={"vin": 5.0})],
            part=name,
            started=_DAY1,
            phase=phase,
            output_dir=runs_dir,
        )
        notifier = RunStore()
        try:
            notifier.notify_new_run(path)
        finally:
            notifier.close()
    return name


@pytest.fixture(scope="session")
def mixed_types() -> str:
    """Output ``flag`` holds a float and a text on the vectors of the input set vin=1."""
    name = f"PN-ENDPOINTS-MIX-{uuid4().hex[:8]}"
    _ingest(
        [
            _Meas(value=1.0, vector_index=0, inputs={"vin": 1.0}, outputs={"flag": 1.5}),
            _Meas(value=1.0, vector_index=1, inputs={"vin": 1.0}, outputs={"flag": "x"}),
        ],
        name,
        _DAY1,
    )
    return name


@pytest.fixture(scope="session")
def client() -> TestClient:
    app = FastAPI()
    app.include_router(create_api_router())
    return TestClient(app)


def _cells_body(part: str) -> dict:
    return {
        "step_path": "sum/step",
        "measurement_name": "v_out",
        "since": "2026-09-26",
        "uut_part_number": part,
    }


def test_cells_route_returns_the_query_api_models(client: TestClient, endpoint_part: str) -> None:
    resp = client.post("/api/metrics/input-set-cells", json=_cells_body(endpoint_part))
    assert resp.status_code == 200
    got = [InputSetCell.model_validate(c) for c in resp.json()["data"]]
    with MeasurementsQuery() as q:
        expected = q.input_set_cells(
            InputSetCellsRequest.model_validate(_cells_body(endpoint_part))
        )
    assert len(got) == 3
    assert sorted(got, key=lambda c: c.input_set_code) == sorted(
        expected, key=lambda c: c.input_set_code
    )


def test_values_route_returns_the_query_api_models(client: TestClient, endpoint_part: str) -> None:
    cells = client.post("/api/metrics/input-set-cells", json=_cells_body(endpoint_part)).json()[
        "data"
    ]
    code = next(c["input_set_code"] for c in cells if c["mean"] == 3.0)
    body = {
        **_cells_body(endpoint_part),
        "input_set_code": code,
        "day": "2026-09-27",
        "include": [{"role": "output", "name": "v_read"}],
    }
    resp = client.post("/api/metrics/input-set-values", json=body)
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert all("file_path" not in r for r in data)  # omitted, like the runs routes
    got = [InputSetValueRow.model_validate(r) for r in data]
    with MeasurementsQuery() as q:
        expected = q.input_set_values(InputSetValuesRequest.model_validate(body))
    assert [r.measurement_value for r in got] == [3.0]
    assert got[0].outputs == {"v_read": 2.9} and got[0].inputs == {}
    assert got == [r.model_copy(update={"file_path": None}) for r in expected]


def test_routes_reject_an_unknown_field(client: TestClient, endpoint_part: str) -> None:
    resp = client.post(
        "/api/metrics/input-set-cells", json={**_cells_body(endpoint_part), "bogus": 1}
    )
    assert resp.status_code == 422


def _call_registered_tool(name: str, arguments: dict) -> dict:
    """Call an MCP tool the way an agent does: through the registered FastMCP server."""

    async def call() -> dict:
        async with Client(create_mcp_server()) as mcp_client:
            result = await mcp_client.call_tool(name, arguments)
            return result.data

    return asyncio.run(call())


def test_mcp_cells_tool_matches_the_http_route(client: TestClient, endpoint_part: str) -> None:
    http = client.post("/api/metrics/input-set-cells", json=_cells_body(endpoint_part)).json()
    mcp = _call_registered_tool("testerkit_input_set_cells", _cells_body(endpoint_part))
    # The cell fold has no ORDER BY: compare as sets of cells.
    by_code = lambda body: sorted(body["data"], key=lambda c: c["input_set_code"])  # noqa: E731
    assert by_code(mcp) == by_code(http)


def test_mcp_values_tool_matches_the_http_route(client: TestClient, endpoint_part: str) -> None:
    cells = client.post("/api/metrics/input-set-cells", json=_cells_body(endpoint_part)).json()[
        "data"
    ]
    code = next(c["input_set_code"] for c in cells if c["mean"] == 3.0)
    body = {
        **_cells_body(endpoint_part),
        "input_set_code": code,
        "include": [{"role": "output", "name": "v_read"}, {"role": "input", "name": "vin"}],
    }
    http = client.post("/api/metrics/input-set-values", json=body).json()
    mcp = _call_registered_tool("testerkit_input_set_values", body)
    assert len(http["data"]) == 2  # one per day
    assert http["data"][0]["outputs"] == {"v_read": 2.9}
    assert mcp == http
    assert mcp == input_set_values_tool(**body)  # the wrapper adds nothing


def test_phase_list_reaches_both_surfaces(client: TestClient, phased: str) -> None:
    body = {**_cells_body(phased), "test_phase": ["production", "validation"]}
    http = client.post("/api/metrics/input-set-cells", json=body).json()["data"]
    assert {c["test_phase"] for c in http} == {"production", "validation"}
    mcp = _call_registered_tool("testerkit_input_set_cells", body)["data"]
    assert {c["test_phase"] for c in mcp} == {"production", "validation"}
    values = {**body, "input_set_code": http[0]["input_set_code"]}
    http_values = client.post("/api/metrics/input-set-values", json=values).json()["data"]
    mcp_values = _call_registered_tool("testerkit_input_set_values", values)["data"]
    assert {r["test_phase"] for r in http_values} == {"production", "validation"}
    assert mcp_values == http_values


@pytest.fixture(scope="session")
def one_set_cells() -> str:
    """One input set holding a failed and a passed measurement, with different limit sets."""
    name = f"PN-ENDPOINTS-CELL-{uuid4().hex[:8]}"
    vin = {"vin": 3.3}
    _ingest(
        [
            _Meas(value=1.0, vector_index=0, inputs=vin, low=0.5, high=1.5),
            _Meas(value=9.0, vector_index=1, inputs=vin, low=0.5, high=1.5, outcome="failed"),
            _Meas(value=1.1, vector_index=2, inputs=vin, low=0.0),
        ],
        name,
        _DAY1,
    )
    return name


def test_cell_key_filters_reach_both_surfaces(client: TestClient, one_set_cells: str) -> None:
    cells = client.post("/api/metrics/input-set-cells", json=_cells_body(one_set_cells)).json()
    failed = next(c for c in cells["data"] if c["measurement_outcome"] == "failed")
    body = {
        **_cells_body(one_set_cells),
        "input_set_code": failed["input_set_code"],
        "outcome": failed["measurement_outcome"],
        "limit_low": failed["limit_low"],
        "limit_high": failed["limit_high"],
        "limit_comparator": failed["limit_comparator"],
    }
    http = client.post("/api/metrics/input-set-values", json=body).json()["data"]
    assert [r["measurement_value"] for r in http] == [9.0]
    assert [r["attempt"] for r in http] == ["final"]
    assert _call_registered_tool("testerkit_input_set_values", body)["data"] == http
    # The cell with no upper limit: an explicit null is part of the limit set over HTTP; over
    # MCP the cell's non-null limits name it and the omitted one matches null.
    no_upper = {**body, "outcome": "passed", "limit_low": 0.0, "limit_high": None}
    http = client.post("/api/metrics/input-set-values", json=no_upper).json()["data"]
    assert [r["measurement_value"] for r in http] == [1.1]
    assert _call_registered_tool("testerkit_input_set_values", no_upper)["data"] == http


def test_include_with_mixed_types_is_a_422_and_an_mcp_error(
    client: TestClient, mixed_types: str
) -> None:
    cells = client.post("/api/metrics/input-set-cells", json=_cells_body(mixed_types)).json()
    code = next(c["input_set_code"] for c in cells["data"] if c["mean"] == 1.0)
    body = {
        **_cells_body(mixed_types),
        "input_set_code": code,
        "include": [{"role": "output", "name": "flag"}],
    }
    resp = client.post("/api/metrics/input-set-values", json=body)
    assert resp.status_code == 422
    assert "value_type" in resp.json()["detail"]
    assert "value_type" in _call_registered_tool("testerkit_input_set_values", body)["error"]


def test_include_entry_rejects_an_unknown_key(client: TestClient, endpoint_part: str) -> None:
    body = {
        **_cells_body(endpoint_part),
        "input_set_code": "x",
        "include": [{"role": "output", "name": "v_read", "bogus": 1}],
    }
    assert client.post("/api/metrics/input-set-values", json=body).status_code == 422


def test_cell_drill_down_reaches_both_surfaces(client: TestClient, endpoint_part: str) -> None:
    cells = client.post("/api/metrics/input-set-cells", json=_cells_body(endpoint_part)).json()[
        "data"
    ]
    cell = next(c for c in cells if c["mean"] == 3.0)
    body = {**_cells_body(endpoint_part), "input_set_code": cell["input_set_code"], "cell": cell}
    # the cell carries the part, so the separate part filter must go
    del body["uut_part_number"]
    http = client.post("/api/metrics/input-set-values", json=body).json()
    mcp = _call_registered_tool("testerkit_input_set_values", body)
    assert len(http["data"]) == cell["row_count"]
    assert mcp == http
    clash = client.post(
        "/api/metrics/input-set-values", json={**body, "uut_part_number": endpoint_part}
    )
    assert clash.status_code == 422
    assert "error" in _call_registered_tool(
        "testerkit_input_set_values", {**body, "uut_part_number": endpoint_part}
    )
