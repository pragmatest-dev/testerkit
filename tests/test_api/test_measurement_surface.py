"""``find`` / ``view`` / ``rows`` (docs/48 2026-12-13, MCP measurement surface): the HTTP
routes, the MCP tools, the CLI, and ``testerkit_runs(action="measurements")``.

Storage: the canonical singleton runs daemon, isolated by a unique part number and unique
measurement names.
"""

from __future__ import annotations

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastmcp import Client

from testerkit.analysis.measurement_surface import MeasurementRowsRequest, MeasurementViewRequest
from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.api.app import create_api_router, register_problem_handlers
from testerkit.cli import main
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.measurement_summary import MeasurementViewResult, body_bytes
from testerkit.data.read_models import InputSetCellsRequest
from testerkit.data.run_store import RunStore
from testerkit.mcp.server import create_mcp_server
from tests.test_api.test_input_set_endpoints import _call_registered_tool, _call_tool_raw
from tests.test_read_models import _Meas, _synthetic_run

_DAY = datetime(2026, 9, 26, 10, 0, tzinfo=UTC)


class Data:
    def __init__(self) -> None:
        tag = uuid4().hex[:8]
        self.part = f"PN-SURFACE-{tag}"
        self.part2 = f"PN-SURFACE2-{tag}"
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
    # the same measurement and input set on another part, so part narrowing is observable
    other_part = [
        _Meas(
            name=d.name,
            step_path=d.step_a,
            pin="OUT1",
            value=7.0,
            vector_index=0,
            inputs={"vin": 5.0},
            low=0.0,
            high=10.0,
        )
    ]
    path2, _ = _synthetic_run(
        Path("."), other_part, part=d.part2, started=_DAY, output_dir=runs_dir
    )
    notifier = RunStore()
    try:
        notifier.notify_new_run(path)
        notifier.notify_new_run(path2)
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
    assert len(resp.content) <= 16_000  # the real body, wrapper and all
    assert len(resp.content) == body_bytes(MeasurementViewResult.model_validate(view))


def test_view_where_five_is_five_point_zero(client: TestClient, data: Data) -> None:
    view = client.post("/api/metrics/measurement-view", json=_view(data, where={"vin": 5})).json()[
        "data"
    ]
    assert view["matched_input_sets"] == 2  # the float set and the int set
    assert {c["input_set"] for c in view["conditions"]} == {"vin=5"}
    assert view["totals"]["row_count"] == 2


def test_view_where_refusals_are_422(client: TestClient, data: Data) -> None:
    for where, expected in (
        ({"vin": 5.1}, "no value 5.1"),
        ({"vout": 1}, "no input 'vout'"),
        ({"vin": []}, "empty list"),
    ):
        resp = client.post("/api/metrics/measurement-view", json=_view(data, where=where))
        assert resp.status_code == 422
        body = resp.json()
        assert expected in json.dumps(body)
        assert "where" in json.dumps(body["errors"])


def test_view_where_and_input_set_codes_with_no_code_in_common_are_refused(
    client: TestClient, data: Data
) -> None:
    other = [
        c["input_set_code"]
        for c in client.post(
            "/api/metrics/measurement-view", json=_view(data, where={"vin": 12})
        ).json()["data"]["conditions"]
    ]
    assert len(other) == 1
    body = _view(data, where={"vin": 5}, input_set_codes=other)
    resp = client.post("/api/metrics/measurement-view", json=body)
    assert resp.status_code == 422  # never read as "every input set"
    assert "input_set_codes" in json.dumps(resp.json())
    raw = _call_tool_raw("testerkit_measurement_view", body)
    assert raw.is_error and raw.structured_content == resp.json()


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
    assert json.loads(out.output)["data"]["matched_input_sets"] == 2  # the HTTP body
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
    assert whole["total"] == 2 and whole["limit"] == 50 and "offset" not in whole
    assert {r["measurement_value"] for r in whole["data"]} == {3.0, 4.0}
    assert "file_path" not in whole["data"][0]
    first = client.post("/api/metrics/measurement-rows", json={**body, "limit": 1}).json()
    second = client.post(
        "/api/metrics/measurement-rows",
        json={**body, "limit": 1, "cursor": first["next_cursor"]},
    ).json()
    assert second["total"] == 2 and len(second["data"]) == 1
    assert second["data"][0] == whole["data"][1] and second["next_cursor"] is None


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
    for condition in cells:
        resp = client.post(
            "/api/metrics/measurement-rows",
            json=_view(data, input_set_code=condition["input_set_code"]),
        ).json()
        assert resp["total"] == condition["row_count"]
        assert len(resp["data"]) == condition["row_count"]


def test_rows_and_view_both_narrow_to_the_part(client: TestClient, data: Data) -> None:
    base = {"measurement_name": data.name, "step_path": data.step_a, "since": "2026-09-01"}
    rows = lambda **kw: client.post(  # noqa: E731
        "/api/metrics/measurement-rows", json={**base, "where": {"vin": 5}, **kw}
    ).json()
    view = lambda **kw: client.post(  # noqa: E731
        "/api/metrics/measurement-view", json={**base, "where": {"vin": 5}, **kw}
    ).json()["data"]
    assert rows()["total"] == 3  # both parts
    only = rows(uut_part_number=data.part)
    assert only["total"] == 2 and {r["measurement_value"] for r in only["data"]} == {3.0, 4.0}
    assert {r["measurement_value"] for r in rows(uut_part_number=data.part2)["data"]} == {7.0}
    assert view(uut_part_number=data.part)["totals"]["row_count"] == 2
    assert view()["totals"]["row_count"] == 3
    unseen = client.post(
        "/api/metrics/measurement-rows",
        json={**base, "where": {"vin": 5}, "station_hostname": "no-such-station"},
    )
    assert unseen.status_code == 422  # no such measurement on that station: refused, not read


def _a_cell(client: TestClient, data: Data) -> dict:
    cells = client.post(
        "/api/metrics/input-set-cells",
        json={
            "step_path": data.step_a,
            "measurement_name": data.name,
            "characteristic": None,
            "uut_pin": "OUT1",
            "since": "2026-09-01",
            "uut_part_number": data.part,
        },
    ).json()["data"]
    return next(c for c in cells if c["measurement_outcome"] == "failed")


def test_rows_by_cell_need_no_name_and_check_the_identity(client: TestClient, data: Data) -> None:
    cell = _a_cell(client, data)
    base = {"since": "2026-09-01", "cell": cell}
    ok = client.post("/api/metrics/measurement-rows", json=base)
    assert ok.status_code == 200, ok.text
    assert ok.json()["total"] == cell["row_count"] == 1
    named = client.post(
        "/api/metrics/measurement-rows", json={**base, "measurement_name": data.name}
    )
    assert named.json() == ok.json()
    wrong = client.post(
        "/api/metrics/measurement-rows", json={**base, "measurement_name": data.other}
    )
    assert wrong.status_code == 422 and "measurement_name" in json.dumps(wrong.json())
    wrong_step = client.post(
        "/api/metrics/measurement-rows", json={**base, "step_path": data.step_b}
    )
    assert wrong_step.status_code == 422
    nameless = client.post(
        "/api/metrics/measurement-rows", json={"since": "2026-09-01", "input_set_code": "x"}
    )
    assert nameless.status_code == 422 and "measurement_name" in json.dumps(nameless.json())
    with_part = client.post(
        "/api/metrics/measurement-rows", json={**base, "uut_part_number": data.part2}
    )
    assert with_part.status_code == 422  # a cell carries its own part: a conflicting one is refused
    assert _call_tool_raw("testerkit_measurement_rows", base).structured_content == ok.json()


def test_a_null_limit_is_named_the_same_over_http_and_mcp(client: TestClient, data: Data) -> None:
    code = client.post("/api/metrics/measurement-view", json=_view(data)).json()["data"][
        "conditions"
    ][0]["input_set_code"]
    base = _view(data, input_set_code=code)
    free = client.post("/api/metrics/measurement-rows", json=base).json()
    assert free["total"] > 0
    named = {**base, "limit_low": 0.0, "limit_high": None, "limit_comparator": None}
    http = client.post("/api/metrics/measurement-rows", json=named).json()
    assert http["total"] == 0  # the data has limit_high 10, so (0, null) matches nothing
    assert _call_registered_tool("testerkit_measurement_rows", named) == http
    # left out entirely over MCP = no limit set named
    assert _call_registered_tool("testerkit_measurement_rows", base) == free


# --- the MCP tools take every request field, and the CLI matches them -------------------------


def test_mcp_view_and_rows_tools_take_every_request_field() -> None:
    async def schemas() -> dict[str, set[str]]:
        async with Client(create_mcp_server()) as mcp_client:
            tools = {t.name: t for t in await mcp_client.list_tools()}
            return {
                name: set(tools[name].inputSchema["properties"])
                for name in ("testerkit_measurement_view", "testerkit_measurement_rows")
            }

    with ThreadPoolExecutor(max_workers=1) as pool:
        got = pool.submit(asyncio.run, schemas()).result()
    for name, request in (
        ("testerkit_measurement_view", MeasurementViewRequest),
        ("testerkit_measurement_rows", MeasurementRowsRequest),
    ):
        fields = set(request.model_fields)
        assert fields and fields <= got[name], f"{name} lacks {sorted(fields - got[name])}"


def _cli(*args: str):
    return CliRunner().invoke(main, [*args, "--data-dir", str(resolve_data_dir())])


def test_cli_view_takes_input_set_codes_and_prints_the_http_body(
    client: TestClient, data: Data
) -> None:
    codes = [
        c["input_set_code"]
        for c in client.post("/api/metrics/measurement-view", json=_view(data)).json()["data"][
            "conditions"
        ]
    ][:1]
    body = _view(data, input_set_codes=codes)
    http = client.post("/api/metrics/measurement-view", json=body).json()
    out = _cli(
        "measurement", "view", data.name, "--step-path", data.step_a, "--since", "2026-09-01",
        "--uut-part-number", data.part, "--input-set-codes", codes[0],
    )  # fmt: skip
    assert out.exit_code == 0, out.output
    assert json.loads(out.output) == http
    assert http["data"]["matched_input_sets"] == 1


def test_cli_rows_takes_include_limits_and_cell(client: TestClient, data: Data) -> None:
    base = _view(data, where={"vin": 5})
    args = [
        "measurement", "rows", data.name, "--step-path", data.step_a, "--since", "2026-09-01",
        "--uut-part-number", data.part, "--where", "vin=5",
    ]  # fmt: skip
    with_include = client.post(
        "/api/metrics/measurement-rows",
        json={**base, "include": [{"role": "input", "name": "vin"}]},
    ).json()
    out = _cli(*args, "--include", "input:vin")
    assert out.exit_code == 0, out.output
    assert json.loads(out.output) == with_include
    assert with_include["data"][0]["inputs"]
    limited = client.post(
        "/api/metrics/measurement-rows",
        json={**base, "limit_low": 0.0, "limit_high": 10.0, "limit_comparator": None},
    ).json()
    out = _cli(*args, "--limit-low", "0", "--limit-high", "10", "--limit-comparator", "null")
    assert json.loads(out.output) == limited
    assert limited["total"] == 2
    none_match = _cli(*args, "--limit-high", "null")
    assert json.loads(none_match.output)["total"] == 0  # null is named, not left out
    cell = _a_cell(client, data)
    by_cell = client.post(
        "/api/metrics/measurement-rows", json={"since": "2026-09-01", "cell": cell}
    ).json()
    out = _cli("measurement", "rows", "--since", "2026-09-01", "--cell", json.dumps(cell))
    assert out.exit_code == 0, out.output
    assert json.loads(out.output) == by_cell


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


# --- weekly merge, lookup semantics, bounds (docs/48 2026-12-13) ------------------------------


def test_a_long_window_by_day_is_merged_to_weeks_by_the_sql_read(
    client: TestClient, data: Data
) -> None:
    body = _view(data, by="day", where={"vin": 5}, since="2026-01-01", until="2026-12-31")
    got = client.post("/api/metrics/measurement-view", json=body).json()["data"]
    assert got["period"] == "week"
    # 2026-09-26 is a Saturday: its Monday-start week begins 2026-09-21
    assert [d["period_start"] for d in got["days"]] == ["2026-09-21"] * len(got["days"])
    assert sum(d["n"] for d in got["days"]) == got["totals"]["n"] == 2
    short = client.post(
        "/api/metrics/measurement-view",
        json=_view(data, by="day", where={"vin": 5}, since="2026-09-01", until="2026-09-30"),
    ).json()["data"]
    assert short["period"] == "day"
    # no until: the window runs to the last day with data (2026-09-26), time-independent
    open_ended = client.post(
        "/api/metrics/measurement-view",
        json=_view(data, by="day", where={"vin": 5}, since="2026-01-01"),
    ).json()["data"]
    assert open_ended["period"] == "week"  # 2026-01-01 .. 2026-09-26 is over 120 days


def test_omitted_lookup_field_is_any_and_empty_text_is_has_none(
    client: TestClient, data: Data
) -> None:
    def view(**extra) -> int:
        body = {"measurement_name": data.name, "since": "2026-09-01", "uut_part_number": data.part}
        return client.post("/api/metrics/measurement-view", json={**body, **extra}).status_code

    assert view(step_path=data.step_a) == 200  # pin left out: any pin
    assert view(step_path=data.step_a, uut_pin="OUT1") == 200
    assert view(step_path=data.step_a, uut_pin="") == 422  # OUT1 is recorded: not "has none"
    other = {"measurement_name": data.other, "since": "2026-09-01", "uut_part_number": data.part}
    assert (
        client.post("/api/metrics/measurement-view", json={**other, "uut_pin": ""}).status_code
        == 200
    )
    assert (
        client.post("/api/metrics/measurement-view", json={**other, "uut_pin": "X"}).status_code
        == 422
    )
    rows = {**other, "input_set_code": "nope"}
    assert (
        client.post("/api/metrics/measurement-rows", json={**rows, "uut_pin": ""}).status_code
        == 200
    )
    assert (
        client.post("/api/metrics/measurement-rows", json={**rows, "uut_pin": "X"}).status_code
        == 422
    )


def _chart_body(data: Data, **extra) -> dict:
    return {
        "step_path": data.step_a,
        "measurement_name": data.name,
        "since": "2026-09-01",
        "uut_part_number": data.part,
        **extra,
    }


def test_chart_routes_and_tools_omitted_is_any_empty_text_is_has_none(
    client: TestClient, data: Data
) -> None:
    def cells(**extra) -> list[dict]:
        resp = client.post("/api/metrics/input-set-cells", json=_chart_body(data, **extra))
        assert resp.status_code == 200
        return resp.json()["data"]

    assert {c["uut_pin"] for c in cells()} == {"OUT1"}  # pin left out: any
    assert {c["uut_pin"] for c in cells(uut_pin="OUT1")} == {"OUT1"}
    assert cells(uut_pin="") == []  # "" = has none
    assert cells(uut_pin=None) == []  # an explicit null is the model's "none" too
    assert {c["uut_pin"] for c in cells(characteristic="")} == {"OUT1"}  # none recorded: has none
    assert cells(characteristic="X") == []
    for body in (_chart_body(data), _chart_body(data, uut_pin="")):
        http = client.post("/api/metrics/input-set-cells", json=body).json()
        mcp = _call_registered_tool("testerkit_input_set_cells", body)
        assert sorted(c["input_set_code"] for c in mcp["data"]) == sorted(
            c["input_set_code"] for c in http["data"]
        )
    sets = client.post(
        "/api/metrics/input-sets",
        json={"step_path": data.step_a, "measurement_name": data.name},
    ).json()["data"]
    assert sets  # characteristic and pin left out: any
    assert (
        client.post(
            "/api/metrics/input-sets",
            json={"step_path": data.step_a, "measurement_name": data.name, "uut_pin": ""},
        ).json()["data"]
        == []
    )


def test_the_query_api_keeps_none_as_has_none_for_the_local_page(data: Data) -> None:
    def request(**named) -> InputSetCellsRequest:
        return InputSetCellsRequest(
            step_path=data.step_a,
            measurement_name=data.name,
            since=date(2026, 9, 1),
            uut_part_number=data.part,
            **named,
        )

    with MeasurementsQuery() as q:
        assert q.input_set_cells(request(characteristic=None, uut_pin=None)) == []
        assert q.input_set_cells(request(characteristic=None, uut_pin="OUT1"))


def test_find_is_bounded_default_50_max_100_and_says_how_to_narrow(
    client: TestClient, data: Data
) -> None:
    def get(**params) -> dict:
        resp = client.get("/api/metrics/measurement-identities", params=params)
        assert resp.status_code == 200
        return resp.json()

    everything = get(limit=100)
    assert everything["limit"] == 100 and everything["total"] >= 3
    assert get()["limit"] == 50
    assert get(limit=100000)["limit"] == 100  # over-max clamped, visibly
    page = get(uut_part_number=data.part, limit=2)
    assert page["total"] == 3 and len(page["data"]) == 2 and page["next_cursor"]
    assert "name_contains" in page["hint"] and "cursor=next_cursor" in page["hint"]
    last = get(uut_part_number=data.part, limit=2, cursor=page["next_cursor"])
    assert len(last["data"]) == 1 and last["next_cursor"] is None and last["hint"] is None
    bad = client.get("/api/metrics/measurement-identities", params={"cursor": "nope"})
    assert bad.status_code == 422 and "cursor" in json.dumps(bad.json())
    params = {"uut_part_number": data.part, "limit": 2}
    assert _call_registered_tool("testerkit_measurement_find", params) == page
    out = _cli("measurement", "find", "--uut-part-number", data.part, "--limit", "2", "--json")
    assert out.exit_code == 0, out.output
    assert json.loads(out.output) == page


def test_rows_are_bounded_clamped_visibly_and_page_with_an_opaque_cursor(
    client: TestClient, data: Data
) -> None:
    body = _view(data, where={"vin": 5})
    whole = client.post("/api/metrics/measurement-rows", json=body).json()
    assert whole["limit"] == 50 and whole["next_cursor"] is None and whole["hint"] is None
    huge = client.post("/api/metrics/measurement-rows", json={**body, "limit": 5000}).json()
    assert huge["limit"] == 100  # clamped, not refused
    first = client.post("/api/metrics/measurement-rows", json={**body, "limit": 1}).json()
    assert first["total"] == 2 and first["next_cursor"] and "where" in first["hint"]
    assert "cursor=next_cursor" in first["hint"]
    assert _call_registered_tool("testerkit_measurement_rows", {**body, "limit": 1}) == first
    out = _cli(
        "measurement", "rows", data.name, "--step-path", data.step_a, "--since", "2026-09-01",
        "--uut-part-number", data.part, "--where", "vin=5", "--limit", "1",
    )  # fmt: skip
    assert json.loads(out.output) == first
    again = {**body, "limit": 1, "cursor": first["next_cursor"]}
    page2 = client.post("/api/metrics/measurement-rows", json=again).json()
    assert _call_registered_tool("testerkit_measurement_rows", again) == page2
    out = _cli(
        "measurement", "rows", data.name, "--step-path", data.step_a, "--since", "2026-09-01",
        "--uut-part-number", data.part, "--where", "vin=5", "--limit", "1",
        "--cursor", first["next_cursor"],
    )  # fmt: skip
    assert json.loads(out.output) == page2


def test_paging_by_cursor_walks_every_row_once(client: TestClient, data: Data) -> None:
    body = _view(data, where={"vin": [5, 12]})
    whole = client.post("/api/metrics/measurement-rows", json=body).json()
    assert whole["total"] == 3 and len(whole["data"]) == 3
    seen, cursor = [], None
    for _ in range(5):
        page = client.post(
            "/api/metrics/measurement-rows",
            json={**body, "limit": 1, **({"cursor": cursor} if cursor else {})},
        ).json()
        seen += page["data"]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert seen == whole["data"]


def test_a_bad_cursor_is_refused_never_read_as_the_top(client: TestClient, data: Data) -> None:
    body = _view(data, where={"vin": 5})
    for bad in ("not-a-cursor", "W10"):  # unreadable; a well-formed empty list
        resp = client.post("/api/metrics/measurement-rows", json={**body, "cursor": bad})
        assert resp.status_code == 422 and "cursor" in json.dumps(resp.json())


def test_rows_push_limit_and_the_keyset_into_the_read(
    client: TestClient, data: Data, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[tuple[int | None, bool]] = []
    real = MeasurementsQuery.input_set_values

    def spy(self, request, *, limit=None, after=None):
        seen.append((limit, after is not None))
        return real(self, request, limit=limit, after=after)

    monkeypatch.setattr(MeasurementsQuery, "input_set_values", spy)
    body = _view(data, where={"vin": 5}, limit=1)
    first = client.post("/api/metrics/measurement-rows", json=body).json()
    # one extra row tells whether more remain; the second set is asked only for what is left
    assert seen == [(2, False), (1, False)]
    seen.clear()
    client.post("/api/metrics/measurement-rows", json={**body, "cursor": first["next_cursor"]})
    assert seen[0] == (2, True)  # the keyset WHERE rides in the read


def test_find_pages_by_keyset_nulls_last_never_repeating_and_reading_only_its_page(
    client: TestClient, data: Data, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[int | None] = []
    real = MeasurementsQuery.measurement_identities

    def spy(self, **kwargs):
        seen.append(kwargs.get("limit"))
        return real(self, **kwargs)

    monkeypatch.setattr(MeasurementsQuery, "measurement_identities", spy)
    params = {"uut_part_number": data.part, "limit": 1}
    keys, cursor = [], None
    for _ in range(5):
        page = client.get(
            "/api/metrics/measurement-identities",
            params={**params, **({"cursor": cursor} if cursor else {})},
        ).json()
        keys += [(r["step_path"], r["measurement_name"], r["uut_pin"]) for r in page["data"]]
        assert page["total"] == 3
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert len(keys) == 3 == len(set(keys))
    assert keys == sorted(keys, key=lambda k: (k[0], k[1], k[2] is None, k[2] or ""))
    assert seen[:3] == [2, 2, 2]  # one more than the page: the SQL LIMIT, never read-all
