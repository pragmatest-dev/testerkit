"""HTTP routes and MCP tools for input-set cells and raw values (D28 P2).

The routes return the Query API's models, and each MCP tool returns what its HTTP route returns.
Storage: the canonical singleton runs daemon, isolated by a unique ``uut_part_number``.
"""

from __future__ import annotations

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastmcp import Client
from fastmcp.exceptions import ToolError

from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.api.app import create_api_router, create_app, register_problem_handlers
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.read_models import (
    InputSetCell,
    InputSetCellsRequest,
    InputSetsCatalogRow,
    InputSetValueRow,
    InputSetValuesRequest,
    MeasurementCombinationsCatalogRow,
    MeasurementDaySummaryRow,
    MeasurementIdentity,
)
from testerkit.data.run_store import RunStore
from testerkit.mcp.server import create_mcp_server
from testerkit.mcp.tools import input_set_cells_tool, input_set_values_tool
from tests.mcp_tools import input_schema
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
def sequenced() -> str:
    """One part, the same measurement in sequence A, sequence B and no sequence."""
    name = f"PN-ENDPOINTS-SEQ-{uuid4().hex[:8]}"
    for sequence_id in ("seq-a", "seq-b", None):
        runs_dir = resolve_data_dir() / "runs" / "test-input-set-endpoints"
        path, _ = _synthetic_run(
            Path("."),
            [_Meas(value=3.0, vector_index=0, inputs={"vin": 5.0})],
            part=name,
            started=_DAY1,
            sequence_id=sequence_id,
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

    # asyncio.run() in the test's own thread clears that thread's current loop when it
    # finishes. After an earlier async test (tests/test_ui) the current loop is one pytest-asyncio
    # parked there and never closes, so dropping it fires its "unclosed event loop" warning in
    # whichever test GC reaches. A worker thread has its own current loop: asyncio.run() there
    # still cancels leftover tasks and closes its loop, and leaves the main thread's alone.
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, call()).result()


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
        "measurement_outcome": failed["measurement_outcome"],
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
    no_upper = {**body, "measurement_outcome": "passed", "limit_low": 0.0, "limit_high": None}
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
    with pytest.raises(ToolError, match="value_type"):
        _call_registered_tool("testerkit_input_set_values", body)


def test_an_include_field_with_two_value_types_points_at_its_entry(
    client: TestClient, mixed_types: str
) -> None:
    cells = client.post("/api/metrics/input-set-cells", json=_cells_body(mixed_types)).json()
    code = next(c["input_set_code"] for c in cells["data"] if c["mean"] == 1.0)
    body = {
        **_cells_body(mixed_types),
        "input_set_code": code,
        "include": [{"role": "output", "name": "v_read"}, {"role": "output", "name": "flag"}],
    }
    resp = client.post("/api/metrics/input-set-values", json=body)
    assert resp.status_code == 422
    problem = resp.json()
    assert problem["type"] == "request-not-valid"
    assert problem["errors"][0]["pointer"] == "#/include/1"
    assert input_set_values_tool(**body) == problem


def test_mcp_input_set_cells_validation_error_is_request_not_valid(endpoint_part: str) -> None:
    app = FastAPI()
    app.include_router(create_api_router())
    register_problem_handlers(app)
    body = {**_cells_body(endpoint_part), "since": "not-a-date"}
    http = TestClient(app).post("/api/metrics/input-set-cells", json=body)
    assert http.status_code == 422
    mcp = input_set_cells_tool(**body)
    assert mcp["type"] == "request-not-valid"
    assert mcp["errors"][0]["pointer"] == "#/since"
    assert mcp == http.json()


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
    with pytest.raises(ToolError, match="cell is given"):
        _call_registered_tool(
            "testerkit_input_set_values", {**body, "uut_part_number": endpoint_part}
        )


# ---------------------------------------------------------------------------
# D28 P7 reads: input sets, measurement identities, per-day cells
# ---------------------------------------------------------------------------

_IDENTITY = {"step_path": "sum/step", "measurement_name": "v_out"}


def test_input_sets_route_returns_the_catalog_rows(client: TestClient, endpoint_part: str) -> None:
    cells = client.post("/api/metrics/input-set-cells", json=_cells_body(endpoint_part)).json()
    codes = {c["input_set_code"] for c in cells["data"]}
    resp = client.post("/api/metrics/input-sets", json=_IDENTITY)
    assert resp.status_code == 200
    got = [InputSetsCatalogRow.model_validate(r) for r in resp.json()["data"]]
    assert codes <= {r.input_set_code for r in got}
    assert all(r.measurement_name == "v_out" and r.step_path == "sum/step" for r in got)
    assert any('"vin"' in r.input_set for r in got)
    with MeasurementsQuery() as q:
        expected = q.input_sets(MeasurementIdentity.model_validate(_IDENTITY))
    # Another test can add an input set to the shared store between two reads: compare this
    # part's own.
    mine = lambda rows: {r.input_set_code: r for r in rows if r.input_set_code in codes}  # noqa: E731
    assert mine(got) == mine(expected)
    mcp = _call_registered_tool("testerkit_input_sets", _IDENTITY)
    assert mine(InputSetsCatalogRow.model_validate(r) for r in mcp["data"]) == mine(got)


def test_input_sets_route_rejects_an_unknown_field(client: TestClient) -> None:
    assert client.post("/api/metrics/input-sets", json={**_IDENTITY, "bogus": 1}).status_code == 422


def test_measurement_identities_route_narrows_by_part_and_station(
    client: TestClient, endpoint_part: str
) -> None:
    resp = client.get(
        "/api/metrics/measurement-identities", params={"uut_part_number": endpoint_part}
    )
    assert resp.status_code == 200
    got = [MeasurementCombinationsCatalogRow.model_validate(r) for r in resp.json()["data"]]
    assert [(r.step_path, r.measurement_name, r.uut_part_number) for r in got] == [
        ("sum/step", "v_out", endpoint_part)
    ]
    assert got[0].station_hostname == "bench-sum"
    with MeasurementsQuery() as q:
        assert q.measurement_identities(uut_part_number=endpoint_part) == got
        assert (
            q.measurement_identities(uut_part_number=endpoint_part, station_hostname="nowhere")
            == []
        )
    none = client.get(
        "/api/metrics/measurement-identities",
        params={"uut_part_number": endpoint_part, "station_hostname": "nowhere"},
    )
    assert none.json()["data"] == []
    mcp = _call_registered_tool(
        "testerkit_measurement_identities", {"uut_part_number": endpoint_part}
    )
    assert mcp == resp.json()


def _codes(client: TestClient, part: str) -> list[str]:
    cells = client.post("/api/metrics/input-set-cells", json=_cells_body(part)).json()["data"]
    return sorted({c["input_set_code"] for c in cells})


def _days_body(client: TestClient, part: str, **kw: object) -> dict:
    return {**_cells_body(part), "input_set_codes": _codes(client, part), **kw}


def test_input_set_days_are_the_cells_before_the_day_fold(
    client: TestClient, endpoint_part: str
) -> None:
    body = _days_body(client, endpoint_part)
    resp = client.post("/api/metrics/input-set-days", json=body)
    assert resp.status_code == 200
    got = [MeasurementDaySummaryRow.model_validate(r) for r in resp.json()["data"]]
    assert len(got) == 6  # three input sets on two days (final attempts)
    assert [r.day for r in got] == sorted(r.day for r in got)  # ordered by day
    assert {str(r.day) for r in got} == {"2026-09-26", "2026-09-27"}
    cells = {
        c["input_set_code"]: c
        for c in client.post(
            "/api/metrics/input-set-cells", json=_cells_body(endpoint_part)
        ).json()["data"]
    }
    for code, cell in cells.items():
        days = [r for r in got if r.input_set_code == code]
        assert sum(r.n for r in days) == cell["n"]
        assert sum(r.row_count for r in days) == cell["row_count"]
    with MeasurementsQuery() as q:
        expected = q.input_set_days(InputSetCellsRequest.model_validate(body))
    assert got == expected
    mcp = _call_registered_tool("testerkit_input_set_days", body)
    assert mcp == resp.json()


def test_input_set_days_take_the_cells_filters(client: TestClient, endpoint_part: str) -> None:
    body = _days_body(client, endpoint_part, until="2026-09-26")
    days = client.post("/api/metrics/input-set-days", json=body).json()["data"]
    assert {r["day"] for r in days} == {"2026-09-26"}
    retried = _days_body(client, endpoint_part, include_retried=True)
    more = client.post("/api/metrics/input-set-days", json=retried).json()["data"]
    assert {r["attempt"] for r in more} == {"final", "retried"}
    wrong = client.post(
        "/api/metrics/input-set-days", json=_days_body(client, endpoint_part, test_phase=["x"])
    )
    assert wrong.json()["data"] == []


def test_input_set_days_narrow_to_the_named_input_sets(
    client: TestClient, endpoint_part: str
) -> None:
    code = _codes(client, endpoint_part)[0]
    body = {**_cells_body(endpoint_part), "input_set_codes": [code]}
    days = client.post("/api/metrics/input-set-days", json=body).json()["data"]
    assert {r["input_set_code"] for r in days} == {code}


def test_input_set_days_require_one_to_trend_limit_codes(
    client: TestClient, endpoint_part: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    for body in (
        _cells_body(endpoint_part),
        {**_cells_body(endpoint_part), "input_set_codes": []},
        {**_cells_body(endpoint_part), "input_set_codes": None},
    ):
        resp = client.post("/api/metrics/input-set-days", json=body)
        assert resp.status_code == 422, body
        assert "input_set_codes" in resp.text
    codes = _codes(client, endpoint_part)
    assert len(codes) == 3
    monkeypatch.setenv("TESTERKIT_MEASUREMENTS_TREND_LIMIT", "2")
    over = client.post(
        "/api/metrics/input-set-days", json={**_cells_body(endpoint_part), "input_set_codes": codes}
    )
    assert over.status_code == 422 and "input_set_codes" in over.text
    ok = client.post(
        "/api/metrics/input-set-days",
        json={**_cells_body(endpoint_part), "input_set_codes": codes[:2]},
    )
    assert ok.status_code == 200


def test_the_query_api_stays_general_for_days(endpoint_part: str) -> None:
    with MeasurementsQuery() as q:
        assert q.input_set_days(InputSetCellsRequest.model_validate(_cells_body(endpoint_part)))


def test_cells_route_refuses_past_the_cell_limit_never_partial(
    client: TestClient, endpoint_part: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TESTERKIT_MEASUREMENTS_CELL_LIMIT", "3")
    ok = client.post("/api/metrics/input-set-cells", json=_cells_body(endpoint_part))
    assert ok.status_code == 200 and len(ok.json()["data"]) == 3
    monkeypatch.setenv("TESTERKIT_MEASUREMENTS_CELL_LIMIT", "2")
    resp = client.post("/api/metrics/input-set-cells", json=_cells_body(endpoint_part))
    assert resp.status_code == 422
    assert "data" not in resp.json()
    assert "more than 2 rows" in resp.json()["detail"]
    assert resp.json()["errors"][0]["pointer"] == "#"
    with MeasurementsQuery() as q:  # the in-process API stays general
        request = InputSetCellsRequest.model_validate(_cells_body(endpoint_part))
        assert len(q.input_set_cells(request)) == 3


def test_cells_batch_aligns_with_requests_and_each_is_the_single_response(
    client: TestClient, endpoint_part: str, phased: str
) -> None:
    code = _codes(client, endpoint_part)[0]
    requests = [
        _cells_body(endpoint_part),
        {**_cells_body(endpoint_part), "input_set_codes": [code]},
        _cells_body(phased),
    ]
    resp = client.post("/api/metrics/input-set-cells/batch", json={"requests": requests})
    assert resp.status_code == 200

    def ordered(answer: dict) -> list[dict]:
        return sorted(answer["data"], key=lambda c: json.dumps(c, sort_keys=True))

    singles = [client.post("/api/metrics/input-set-cells", json=r).json() for r in requests]
    assert len(resp.json()["data"]) == 3
    for got, single in zip(resp.json()["data"], singles, strict=True):
        assert set(got) == {"data"}
        assert ordered(got) == ordered(single)
    empty = client.post("/api/metrics/input-set-cells/batch", json={"requests": []})
    assert empty.status_code == 200 and empty.json() == {"data": []}


def test_cells_batch_applies_the_cell_limit_per_request(
    client: TestClient, endpoint_part: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    code = _codes(client, endpoint_part)[0]
    monkeypatch.setenv("TESTERKIT_MEASUREMENTS_CELL_LIMIT", "2")
    narrow = {**_cells_body(endpoint_part), "input_set_codes": [code]}
    ok = client.post("/api/metrics/input-set-cells/batch", json={"requests": [narrow, narrow]})
    assert ok.status_code == 200 and len(ok.json()["data"]) == 2
    over = client.post(
        "/api/metrics/input-set-cells/batch",
        json={"requests": [narrow, _cells_body(endpoint_part)]},
    )
    assert over.status_code == 422
    assert "data" not in over.json()


def test_days_route_refuses_past_the_cell_limit_never_partial(
    client: TestClient, endpoint_part: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = _days_body(client, endpoint_part)  # 6 day rows
    monkeypatch.setenv("TESTERKIT_MEASUREMENTS_CELL_LIMIT", "6")
    assert client.post("/api/metrics/input-set-days", json=body).status_code == 200
    monkeypatch.setenv("TESTERKIT_MEASUREMENTS_CELL_LIMIT", "5")
    resp = client.post("/api/metrics/input-set-days", json=body)
    assert resp.status_code == 422
    assert "data" not in resp.json()
    assert "5" in resp.json()["detail"] and "narrow" in resp.json()["detail"].lower()


def test_cells_batch_refuses_past_the_batch_limit_before_any_query(
    client: TestClient, endpoint_part: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TESTERKIT_MEASUREMENTS_BATCH_LIMIT", "2")
    one = _cells_body(endpoint_part)
    ok = client.post("/api/metrics/input-set-cells/batch", json={"requests": [one, one]})
    assert ok.status_code == 200
    over = client.post("/api/metrics/input-set-cells/batch", json={"requests": [one, one, one]})
    assert over.status_code == 422
    assert over.json()["errors"][0]["pointer"] == "#/requests"
    assert "2" in over.json()["detail"] and "3" in over.json()["detail"]


def test_cells_batch_rejects_an_unknown_field(client: TestClient, endpoint_part: str) -> None:
    resp = client.post(
        "/api/metrics/input-set-cells/batch",
        json={"requests": [_cells_body(endpoint_part)], "bogus": 1},
    )
    assert resp.status_code == 422


def test_values_route_rejects_input_set_codes(client: TestClient, endpoint_part: str) -> None:
    code = _codes(client, endpoint_part)[0]
    body = {**_cells_body(endpoint_part), "input_set_code": code, "input_set_codes": [code]}
    resp = client.post("/api/metrics/input-set-values", json=body)
    assert resp.status_code == 422


def test_every_mcp_tool_error_is_marked() -> None:
    """A problem object leaves a registered tool as a tool error, not a plain result."""
    with pytest.raises(ToolError, match="Unknown action 'bogus'"):
        _call_registered_tool("testerkit_runs", {"action": "bogus"})


def test_sequence_id_reaches_both_surfaces(client: TestClient, sequenced: str) -> None:
    every = client.post("/api/metrics/input-set-cells", json=_cells_body(sequenced)).json()["data"]
    assert sorted(c["sequence_id"] or "" for c in every) == ["", "seq-a", "seq-b"]
    body = {**_cells_body(sequenced), "sequence_id": "seq-a"}
    http = client.post("/api/metrics/input-set-cells", json=body).json()["data"]
    assert [c["sequence_id"] for c in http] == ["seq-a"]
    assert _call_registered_tool("testerkit_input_set_cells", body)["data"] == http
    days_body = {**body, "input_set_codes": [http[0]["input_set_code"]]}
    http_days = client.post("/api/metrics/input-set-days", json=days_body).json()["data"]
    assert [d["sequence_id"] for d in http_days] == ["seq-a"]
    assert _call_registered_tool("testerkit_input_set_days", days_body)["data"] == http_days
    values = {**body, "input_set_code": http[0]["input_set_code"]}
    http_values = client.post("/api/metrics/input-set-values", json=values).json()["data"]
    assert {r["sequence_id"] for r in http_values} == {"seq-a"}
    assert _call_registered_tool("testerkit_input_set_values", values)["data"] == http_values


@pytest.mark.parametrize(
    "name",
    [
        "TESTERKIT_MEASUREMENTS_CELL_LIMIT",
        "TESTERKIT_MEASUREMENTS_TREND_LIMIT",
        "TESTERKIT_MEASUREMENTS_BATCH_LIMIT",
    ],
)
def test_a_bad_limit_setting_stops_the_app_at_startup(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    monkeypatch.setenv(name, "lots")

    with pytest.raises(ValueError, match=name):
        create_app()


# -- MCP chart tools match their HTTP routes (limits, input_set_codes, refusals) --------------


def _call_tool_raw(name: str, arguments: dict):
    """The registered tool's whole result (isError included), not just its data."""

    async def call():
        async with Client(create_mcp_server()) as mcp_client:
            return await mcp_client.call_tool(name, arguments, raise_on_error=False)

    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, call()).result()


def test_mcp_tools_take_every_cells_request_field() -> None:
    async def schemas() -> dict[str, set[str]]:
        async with Client(create_mcp_server()) as mcp_client:
            tools = {t.name: t for t in await mcp_client.list_tools()}
            return {
                name: set(input_schema(tools[name])["properties"])
                for name in ("testerkit_input_set_cells", "testerkit_input_set_days")
            }

    with ThreadPoolExecutor(max_workers=1) as pool:
        got = pool.submit(asyncio.run, schemas()).result()
    fields = set(InputSetCellsRequest.model_fields)
    assert fields  # the parity check is not vacuous
    for name, params in got.items():
        assert fields <= params, f"{name} lacks {sorted(fields - params)}"


def test_mcp_cells_tool_narrows_by_input_set_codes(client: TestClient, endpoint_part: str) -> None:
    code = _codes(client, endpoint_part)[0]
    body = {**_cells_body(endpoint_part), "input_set_codes": [code]}
    http = client.post("/api/metrics/input-set-cells", json=body).json()
    assert [c["input_set_code"] for c in http["data"]] == [code]
    assert _call_registered_tool("testerkit_input_set_cells", body) == http


def test_mcp_cells_tool_refuses_past_the_cell_limit_as_a_tool_error(
    client: TestClient, endpoint_part: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TESTERKIT_MEASUREMENTS_CELL_LIMIT", "2")
    result = _call_tool_raw("testerkit_input_set_cells", _cells_body(endpoint_part))
    assert result.is_error
    http = client.post("/api/metrics/input-set-cells", json=_cells_body(endpoint_part))
    assert result.structured_content == http.json()
    detail = http.json()["detail"]
    assert "input_set_codes" in detail and "part" in detail and "window" in detail


def test_mcp_days_tool_enforces_trend_codes_and_day_rows(
    client: TestClient, endpoint_part: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    none = _call_tool_raw("testerkit_input_set_days", _cells_body(endpoint_part))
    assert none.is_error and none.structured_content is not None
    assert "input_set_codes" in none.structured_content["detail"]
    body = _days_body(client, endpoint_part)
    monkeypatch.setenv("TESTERKIT_MEASUREMENTS_TREND_LIMIT", "2")
    too_many = _call_tool_raw("testerkit_input_set_days", body)
    assert too_many.is_error
    assert (
        too_many.structured_content == client.post("/api/metrics/input-set-days", json=body).json()
    )
    monkeypatch.delenv("TESTERKIT_MEASUREMENTS_TREND_LIMIT")
    monkeypatch.setenv("TESTERKIT_MEASUREMENTS_CELL_LIMIT", "5")
    rows = _call_tool_raw("testerkit_input_set_days", body)
    assert rows.is_error
    assert rows.structured_content == client.post("/api/metrics/input-set-days", json=body).json()
