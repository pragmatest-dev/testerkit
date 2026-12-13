"""``find`` / ``view`` / ``rows`` (docs/48 2026-12-13, MCP measurement surface): the HTTP
routes, the MCP tools, the CLI, and ``testerkit_runs(action="measurements")``.

Storage: the canonical singleton runs daemon, isolated by a unique part number and unique
measurement names.
"""

from __future__ import annotations

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastmcp import Client

from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.api.app import create_api_router, register_problem_handlers
from testerkit.cli import main
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.run_store import RunStore
from testerkit.mcp.server import create_mcp_server
from tests.test_api.test_input_set_endpoints import _call_registered_tool, _call_tool_raw
from tests.test_read_models import _Meas, _synthetic_run

_DAY = datetime(2026, 9, 26, 10, 0, tzinfo=UTC)


class Data:
    def __init__(self) -> None:
        tag = uuid4().hex[:8]
        self.part = f"PN-SURFACE-{tag}"
        self.name = f"surf_{tag}"
        self.other = f"other_{tag}"
        self.step_a = f"surface/{tag}/a"
        self.step_b = f"surface/{tag}/b"


@pytest.fixture(scope="session")
def data() -> Data:
    d = Data()
    ms = [
        _Meas(
            name=d.name,
            step_path=d.step_a,
            pin="OUT1",
            value=3.0,
            vector_index=0,
            inputs={"vin": 5.0},
            low=0.0,
            high=10.0,
        ),
        _Meas(
            name=d.name,
            step_path=d.step_a,
            pin="OUT1",
            value=4.0,
            vector_index=1,
            inputs={"vin": 5},
            low=0.0,
            high=10.0,
        ),
        _Meas(
            name=d.name,
            step_path=d.step_a,
            pin="OUT1",
            value=12.0,
            vector_index=2,
            inputs={"vin": 12.0},
            low=0.0,
            high=10.0,
            outcome="failed",
        ),
        _Meas(
            name=d.name,
            step_path=d.step_b,
            pin="OUT2",
            value=1.0,
            vector_index=0,
            step_index=1,
            inputs={"vin": 5.0},
        ),
        _Meas(
            name=d.other,
            step_path=d.step_b,
            value=2.0,
            vector_index=1,
            step_index=1,
            inputs={"vin": 5.0},
        ),
    ]
    runs_dir = resolve_data_dir() / "runs" / "test-measurement-surface"
    path, _ = _synthetic_run(Path("."), ms, part=d.part, started=_DAY, output_dir=runs_dir)
    notifier = RunStore()
    try:
        notifier.notify_new_run(path)
    finally:
        notifier.close()
    return d


@pytest.fixture(scope="session")
def client() -> TestClient:
    app = FastAPI()
    register_problem_handlers(app)
    app.include_router(create_api_router())
    return TestClient(app)


def _view(d: Data, **extra) -> dict:
    return {
        "measurement_name": d.name,
        "step_path": d.step_a,
        "since": "2026-09-01",
        "uut_part_number": d.part,
        **extra,
    }


# --- find: the identities route, its filters, the MCP tool and the CLI ----------------------


def test_identities_filters_combine_with_and(client: TestClient, data: Data) -> None:
    def get(**params) -> list[dict]:
        resp = client.get("/api/metrics/measurement-identities", params=params)
        assert resp.status_code == 200
        return resp.json()["data"]

    part = {"uut_part_number": data.part}
    assert len(get(**part)) == 3
    assert len(get(**part, measurement_name=data.name)) == 2
    assert len(get(**part, measurement_name=data.name, step_path=data.step_a)) == 1
    assert len(get(**part, name_contains=data.name.upper())) == 2  # case-insensitive
    assert len(get(**part, name_contains="/B")) == 2  # over the step path
    assert get(**part, name_contains=data.name, measurement_name=data.other) == []
    assert get(**part, measurement_name=data.name.upper()) == []  # exact
    with MeasurementsQuery() as q:
        assert len(q.measurement_identities(part=data.part, name_contains=data.name)) == 2


def test_find_tool_matches_the_identities_route(client: TestClient, data: Data) -> None:
    params = {"uut_part_number": data.part, "name_contains": data.name}
    http = client.get("/api/metrics/measurement-identities", params=params).json()
    assert _call_registered_tool("testerkit_measurement_find", params) == http
    assert _call_registered_tool("testerkit_measurement_identities", params) == http


def test_find_cli(data: Data) -> None:
    out = CliRunner().invoke(
        main,
        [
            "measurement",
            "find",
            "--uut-part-number",
            data.part,
            "--name-contains",
            data.name,
            "--json",
            "--data-dir",
            str(resolve_data_dir()),
        ],
    )
    assert out.exit_code == 0, out.output
    assert len(json.loads(out.output)["data"]) == 2


# --- view -------------------------------------------------------------------------------------


def test_view_refuses_an_ambiguous_name_listing_candidates(client: TestClient, data: Data) -> None:
    body = {"measurement_name": data.name, "since": "2026-09-01", "uut_part_number": data.part}
    resp = client.post("/api/metrics/measurement-view", json=body)
    assert resp.status_code == 422
    text = json.dumps(resp.json())
    assert data.step_a in text and data.step_b in text and "step_path" in text
    raw = _call_tool_raw("testerkit_measurement_view", body)
    assert raw.is_error
    assert raw.structured_content == resp.json()


def test_view_refuses_an_unknown_name(client: TestClient, data: Data) -> None:
    body = {**_view(data), "measurement_name": f"nope_{data.name}"}
    resp = client.post("/api/metrics/measurement-view", json=body)
    assert resp.status_code == 422
    assert "no measurement" in json.dumps(resp.json())


def test_view_answers_totals_then_conditions(client: TestClient, data: Data) -> None:
    resp = client.post("/api/metrics/measurement-view", json=_view(data))
    assert resp.status_code == 200, resp.text
    view = resp.json()["data"]
    assert view["identity"]["uut_pin"] == "OUT1"
    assert view["by"] == "condition"
    assert view["totals"]["row_count"] == 3
    assert view["totals"]["failed"] == 1
    assert view["matched_input_sets"] == 3
    assert view["conditions"][0]["failed"] == 1  # worst first
    assert view["offset"] == 0 and "next_offset" not in view
    assert len(json.dumps(view)) <= 16_000


def test_view_where_five_is_five_point_zero(client: TestClient, data: Data) -> None:
    view = client.post("/api/metrics/measurement-view", json=_view(data, where={"vin": 5})).json()[
        "data"
    ]
    assert view["matched_input_sets"] == 2  # the float set and the int set
    assert {c["input_set"] for c in view["conditions"]} == {"vin=5"}
    assert view["totals"]["row_count"] == 2


def test_view_where_refusals_are_422(client: TestClient, data: Data) -> None:
    for where, expected in (({"vin": 5.1}, "recorded"), ({"vout": 1}, "recorded inputs")):
        resp = client.post("/api/metrics/measurement-view", json=_view(data, where=where))
        assert resp.status_code == 422
        assert expected in json.dumps(resp.json())


def test_view_by_day_needs_input_sets_and_answers_days(client: TestClient, data: Data) -> None:
    refused = client.post("/api/metrics/measurement-view", json=_view(data, by="day"))
    assert refused.status_code == 422  # a trend names 1 to 10 input sets
    ok = client.post(
        "/api/metrics/measurement-view", json=_view(data, by="day", where={"vin": 5})
    ).json()["data"]
    assert ok["period"] == "day" and len(ok["days"]) == 2
    assert ok["days"][0]["period_start"] == "2026-09-26"


def test_view_mcp_tool_returns_the_route_body_as_structured_content_and_text(
    client: TestClient, data: Data
) -> None:
    body = _view(data, where={"vin": 5})
    http = client.post("/api/metrics/measurement-view", json=body).json()
    raw = _call_tool_raw("testerkit_measurement_view", body)
    assert not raw.is_error
    assert raw.structured_content == http
    text = getattr(raw.content[0], "text", "")
    assert json.loads(text) == http  # D5: text is the same JSON
    assert "chart" not in text


def test_view_cli(data: Data) -> None:
    out = CliRunner().invoke(
        main,
        [
            "measurement",
            "view",
            data.name,
            "--step-path",
            data.step_a,
            "--since",
            "2026-09-01",
            "--uut-part-number",
            data.part,
            "--where",
            "vin=5",
            "--data-dir",
            str(resolve_data_dir()),
        ],
    )
    assert out.exit_code == 0, out.output
    assert json.loads(out.output)["matched_input_sets"] == 2
    ambiguous = CliRunner().invoke(
        main,
        [
            "measurement",
            "view",
            data.name,
            "--since",
            "2026-09-01",
            "--uut-part-number",
            data.part,
            "--data-dir",
            str(resolve_data_dir()),
        ],
    )
    assert ambiguous.exit_code == 1


# --- rows -------------------------------------------------------------------------------------


def test_rows_need_exactly_one_condition(client: TestClient, data: Data) -> None:
    resp = client.post("/api/metrics/measurement-rows", json=_view(data))
    assert resp.status_code == 422
    assert "exactly one of where, input_set_code or cell" in json.dumps(resp.json())


def test_rows_by_where_paged(client: TestClient, data: Data) -> None:
    body = _view(data, where={"vin": 5})
    page = client.post("/api/metrics/measurement-rows", json=body)
    assert page.status_code == 200, page.text
    whole = page.json()
    assert whole["total"] == 2 and whole["offset"] == 0 and whole["limit"] == 50
    assert {r["measurement_value"] for r in whole["data"]} == {3.0, 4.0}
    assert "file_path" not in whole["data"][0]
    second = client.post(
        "/api/metrics/measurement-rows", json={**body, "limit": 1, "offset": 1}
    ).json()
    assert second["total"] == 2 and len(second["data"]) == 1
    assert second["data"][0] == whole["data"][1]


def test_rows_mcp_tool_matches_the_route_and_cli(client: TestClient, data: Data) -> None:
    body = _view(data, where={"vin": 5}, limit=1)
    http = client.post("/api/metrics/measurement-rows", json=body).json()
    assert _call_registered_tool("testerkit_measurement_rows", body) == http
    out = CliRunner().invoke(
        main,
        [
            "measurement",
            "rows",
            data.name,
            "--step-path",
            data.step_a,
            "--since",
            "2026-09-01",
            "--uut-part-number",
            data.part,
            "--where",
            "vin=5",
            "--limit",
            "1",
            "--data-dir",
            str(resolve_data_dir()),
        ],
    )
    assert out.exit_code == 0, out.output
    assert json.loads(out.output) == http


def test_rows_by_input_set_code(client: TestClient, data: Data) -> None:
    cells = client.post("/api/metrics/measurement-view", json=_view(data)).json()["data"][
        "conditions"
    ]
    code = cells[0]["input_set_code"]
    resp = client.post(
        "/api/metrics/measurement-rows", json=_view(data, input_set_code=code)
    ).json()
    assert resp["total"] >= 1


# --- runs measurements ------------------------------------------------------------------------


def test_runs_measurements_matches_the_route(client: TestClient, data: Data) -> None:
    rows = client.post("/api/metrics/measurement-rows", json=_view(data, where={"vin": 5})).json()[
        "data"
    ]
    run_id = rows[0]["run_id"]
    http = client.get(f"/api/runs/{run_id}/measurements").json()
    mcp = _call_registered_tool("testerkit_runs", {"action": "measurements", "run_id": run_id})
    canon = lambda body: sorted(  # noqa: E731
        json.dumps(m, sort_keys=True, default=str) for m in body["measurements"]
    )
    assert canon(mcp) == canon(http)  # row order and NaN identity are not the contract
    assert http["measurements"]
    missing = _call_tool_raw("testerkit_runs", {"action": "measurements", "run_id": "nope"})
    assert missing.is_error
    needs = _call_tool_raw("testerkit_runs", {"action": "measurements"})
    assert needs.is_error


# --- the tool set -----------------------------------------------------------------------------


_CHART_TOOLS = {
    "testerkit_input_set_cells",
    "testerkit_input_set_days",
    "testerkit_input_sets",
    "testerkit_measurement_identities",
    "testerkit_station_day_label",
    "testerkit_input_set_values",
}


def test_the_new_tools_are_registered_and_the_six_chart_tools_are_app_only() -> None:
    async def listing() -> dict[str, dict]:
        async with Client(create_mcp_server()) as mcp_client:
            return {t.name: t.meta or {} for t in await mcp_client.list_tools()}

    with ThreadPoolExecutor(max_workers=1) as pool:
        tools = pool.submit(asyncio.run, listing()).result()
    assert {
        "testerkit_measurement_find",
        "testerkit_measurement_view",
        "testerkit_measurement_rows",
    } <= set(tools)
    assert len(tools) == 24  # registered: 21 + find / view / rows
    app_only = {n for n, meta in tools.items() if meta.get("ui", {}).get("visibility") == ["app"]}
    assert app_only == _CHART_TOOLS  # D7: 18 agent-visible


def test_the_chart_tools_point_agents_at_find_view_rows() -> None:
    async def descriptions() -> dict[str, str]:
        async with Client(create_mcp_server()) as mcp_client:
            return {t.name: t.description or "" for t in await mcp_client.list_tools()}

    with ThreadPoolExecutor(max_workers=1) as pool:
        got = pool.submit(asyncio.run, descriptions()).result()
    for name in _CHART_TOOLS:
        assert "testerkit_measurement_view" in got[name], name
