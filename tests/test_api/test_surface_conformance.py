"""CLI / HTTP / MCP surfaces follow the one convention (B6: Y56, Y60, Y144, Y173)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.api.app import create_api_router, register_problem_handlers
from testerkit.api.responses import PartsListResponse, StationsListResponse
from testerkit.cli import main
from testerkit.data.backends.parquet import ParquetBackend
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.models import UUT, Outcome, TestRun, TestStep
from testerkit.data.run_store import RunStore
from testerkit.matching.service import MatchStationRow
from testerkit.mcp import tools as mcp_tools
from testerkit.models.config_problem import (
    NotFoundProblem,
    RequestNotValidResponse,
    is_problem,
    json_pointer,
    problem,
)
from testerkit.serve_state import running_serve, write_serve_state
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
    for part in parts.parts:  # a list row is the single-fetch body (Y218 (68))
        assert part.model_dump(mode="json") == client.get(f"/api/parts/{part.id}").json()
    stations = StationsListResponse.model_validate(client.get("/api/stations").json())
    assert [s.id for s in stations.stations] == ["bench"]
    schemas = client.get("/api/openapi.json").json()["components"]["schemas"]
    assert "PartResponse" in schemas
    assert "StationResponse" in schemas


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


def _write_banded_part(project: Path) -> None:
    (project / "parts" / "banded.yaml").write_text(
        "name: Banded\n"
        "pins:\n  VOUT: {designator: J1.1, net: VOUT}\n"
        "characteristics:\n"
        "  vout:\n    function: dc_voltage\n    direction: output\n    unit: V\n    pin: VOUT\n"
        "    bands:\n"
        "      - when: {temperature: {low: 0, high: 100}}\n        nominal: 1.0\n"
        "      - when: {temperature: {low: 20, high: 30}}\n        nominal: 2.0\n"
    )


def test_part_show_notes_the_rows_nested_in_a_band_row(project: Path) -> None:
    _write_banded_part(project)
    result = CliRunner().invoke(main, ["part", "show", "banded"])
    assert result.exit_code == 0, result.output
    assert "band regions:" not in result.output
    outer = next(line for line in result.output.splitlines() if "low: 0" in line)
    inner = next(line for line in result.output.splitlines() if "low: 20" in line)
    assert outer.endswith("# minus bands[1]")
    assert "#" not in inner


def test_part_show_is_authoring_syntax(project: Path) -> None:
    _write_banded_part(project)
    result = CliRunner().invoke(main, ["part", "show", "banded"])
    assert result.exit_code == 0, result.output
    assert "resolved_pins" not in result.output
    assert 'unit: ""' not in result.output
    assert "comparator" not in result.output


def test_instrument_show_is_authoring_syntax(project: Path) -> None:
    result = CliRunner().invoke(main, ["instrument", "show", "generic_dmm_hi"])
    assert result.exit_code == 0, result.output
    assert "comparator" not in result.output
    assert '""' not in result.output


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
    http = client.get(f"/api/{route}/nope")
    assert http.status_code == 404
    assert http.headers["content-type"].startswith("application/problem+json")
    assert http.json() == result


def test_mcp_read_of_a_missing_file_carries_suggestions(client: TestClient, project: Path) -> None:
    (project / "tests").mkdir()
    (project / "tests" / "test_rail.py").write_text("")
    result = mcp_tools.testerkit_tool(
        action="read", path="tests/test_rial.py", project=str(project)
    )
    assert result["status"] == 404
    assert "Did you mean:" in result["detail"]
    assert result["suggestions"] == ["tests/test_rail.py"]
    assert result["detail"].endswith("Did you mean: tests/test_rail.py?")
    http = client.get("/api/read", params={"path": "tests/test_rial.py", "project": str(project)})
    assert http.status_code == 404
    assert http.json() == result


def test_mcp_project_setup_bad_path_is_422(project: Path) -> None:
    missing = mcp_tools.testerkit_tool(action="init", path=str(project / "missing"), create=False)
    assert missing["status"] == 422
    assert "Path does not exist" in missing["detail"]
    a_file = project / "afile.txt"
    a_file.write_text("")
    not_dir = mcp_tools.testerkit_tool(action="init", path=str(a_file), create=False)
    assert not_dir["status"] == 422
    assert "Path is not a directory" in not_dir["detail"]


def test_http_unknown_query_parameter_is_a_problem_object(client: TestClient) -> None:
    response = client.get("/api/parts", params={"bogus": 1})
    assert response.status_code == 400
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["title"] == "Bad Request"
    assert "bogus" in body["detail"]


def test_mcp_bad_since_is_a_422_problem() -> None:
    result = mcp_tools.station_day_label_tool(since="not-a-date")
    assert result["status"] == 422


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


def _app_with_handlers() -> FastAPI:
    app = FastAPI()
    app.include_router(create_api_router())
    register_problem_handlers(app)
    return app


def test_a_malformed_request_is_the_request_not_valid_problem() -> None:
    response = TestClient(_app_with_handlers()).post(
        "/api/prompts/00000000-0000-4000-8000-000000000000/answer", json={"choice": "first"}
    )
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    payload = response.json()
    assert payload["type"] == "request-not-valid"
    assert payload["status"] == 422
    assert payload["errors"][0]["pointer"] == "#/choice"


@pytest.mark.parametrize(
    ("path", "body", "pointer"),
    [
        ("/api/runs", {"station_id": "x"}, "#/station_id"),
        ("/api/prompts/00000000-0000-4000-8000-000000000000/answer", {"bogus": 1}, "#/bogus"),
        ("/api/save/station/x", {"content": {}, "bogus": 1}, "#/bogus"),
    ],
)
def test_a_request_body_with_an_unknown_field_is_422_pointing_at_it(
    path: str, body: dict, pointer: str
) -> None:
    response = TestClient(_app_with_handlers()).post(path, json=body)
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    payload = response.json()
    assert payload["type"] == "request-not-valid"
    assert {"pointer": pointer, "detail": "Extra inputs are not permitted"} in payload["errors"]


def test_the_openapi_document_describes_the_request_not_valid_body() -> None:
    doc = TestClient(_app_with_handlers()).get("/api/openapi.json").json()
    text = json.dumps(doc)
    assert "HTTPValidationError" not in text
    assert "RequestNotValidResponse" in doc["components"]["schemas"]


def test_a_404_with_helper_data_is_the_not_found_type(project: Path) -> None:
    (project / "tests").mkdir()
    (project / "tests" / "test_rail.py").write_text("")
    missing = mcp_tools.testerkit_tool(
        action="read", path="tests/test_rial.py", project=str(project)
    )
    assert missing["type"] == "not-found"
    assert missing["title"] == "Not Found"
    assert missing["status"] == 404
    plain = mcp_tools.testerkit_tool(action="get", type="part", id="nope", project=str(project))
    assert plain["type"] == "about:blank"


def test_a_missing_file_with_nothing_close_has_no_suggestion(project: Path) -> None:
    (project / "tests").mkdir()
    (project / "tests" / "test_rail.py").write_text("")
    result = mcp_tools.testerkit_tool(action="read", path="tests/zzzz.txt", project=str(project))
    assert result["status"] == 404
    assert result["type"] == "about:blank"
    assert "suggestions" not in result
    assert "Did you mean" not in result["detail"]


def test_a_json_pointer_escapes_tilde_and_slash_and_an_empty_path_is_the_root() -> None:
    assert json_pointer(("content", "a/b", "c~d")) == "#/content/a~1b/c~0d"
    assert json_pointer(()) == "#"


def test_request_errors_take_segments_so_a_slash_in_a_key_stays_one_segment() -> None:
    body = RequestNotValidResponse.from_errors(
        [(("stations", "a/b"), "bad"), ((), "whole body")], pointer_root=("content",)
    )
    assert [e["pointer"] for e in body.model_dump()["errors"]] == [
        "#/content/stations/a~1b",
        "#/content",
    ]
    plain = RequestNotValidResponse.from_errors([((), "whole body")])
    assert plain.model_dump()["errors"][0]["pointer"] == "#"


def test_a_problem_object_has_its_four_members_and_an_error_status() -> None:
    assert is_problem(problem(404, "gone"))
    assert is_problem(NotFoundProblem(detail="x").body())
    assert not is_problem({"type": "motor", "title": "T", "status": "ok", "detail": "d"})
    assert not is_problem({"type": "motor", "title": "T", "status": 200, "detail": "d"})
    assert not is_problem({"type": "motor", "title": "T", "status": 404})
    assert not is_problem([problem(404, "gone")])


def test_the_not_found_model_dumps_only_the_helper_members_it_has() -> None:
    assert NotFoundProblem(detail="d", searched=["a"]).body() == {
        "type": "not-found",
        "title": "Not Found",
        "status": 404,
        "detail": "d",
        "searched": ["a"],
    }


def test_a_success_payload_with_problem_keys_is_not_sent_as_an_error() -> None:
    from testerkit.api.app import _tool_reply

    payload = {"type": "motor", "title": "T", "status": "ok", "detail": "d"}
    assert _tool_reply(payload) is payload


def test_an_unknown_route_is_the_404_problem_object() -> None:
    response = TestClient(_app_with_handlers()).get("/api/no-such-route")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json() == {
        "type": "about:blank",
        "title": "Not Found",
        "status": 404,
        "detail": "Not Found",
    }


def test_an_unknown_ui_page_is_not_a_problem_object() -> None:
    client = TestClient(_app_with_handlers())
    page = client.get("/no-such-page")
    assert page.status_code == 404
    assert not page.headers["content-type"].startswith("application/problem+json")
    api = client.get("/api/no-such")
    assert api.status_code == 404
    assert api.headers["content-type"].startswith("application/problem+json")


def test_a_bad_query_parameter_is_named() -> None:
    response = TestClient(_app_with_handlers()).get("/api/runs", params={"limit": "abc"})
    assert response.status_code == 422
    (error,) = response.json()["errors"]
    assert error["parameter"] == "limit"
    assert "pointer" not in error
    assert error["detail"]
    assert response.json()["detail"] == f"limit: {error['detail']}"
    body_error = (
        TestClient(_app_with_handlers())
        .post("/api/prompts/00000000-0000-4000-8000-000000000000/answer", json={"choice": "x"})
        .json()["errors"]
    )
    assert body_error[0]["pointer"] == "#/choice"


def test_request_not_valid_strips_the_request_part_and_routes_query_errors() -> None:
    body = RequestNotValidResponse.from_validation_errors(
        [
            {"loc": ("body", "name"), "msg": "Field required"},
            {"loc": ("query", "limit"), "msg": "bad int"},
            {"loc": ("name",), "msg": "no prefix"},
        ]
    )
    assert body.model_dump()["errors"] == [
        {"pointer": "#/name", "detail": "Field required"},
        {"pointer": "#/name", "detail": "no prefix"},
        {"parameter": "limit", "detail": "bad int"},
    ]


def test_request_not_valid_with_no_errors_and_a_prefix_does_not_raise() -> None:
    body = RequestNotValidResponse.from_errors([], detail_prefix="Content does not match")
    assert body.detail == "Content does not match"
    assert body.errors == []


def test_mcp_bad_since_names_the_parameter() -> None:
    result = mcp_tools.station_day_label_tool(since="nope")
    assert result["type"] == "request-not-valid"
    assert result["errors"][0]["parameter"] == "since"
    assert "pointer" not in result["errors"][0]


def test_a_wrong_method_is_the_405_problem_object() -> None:
    response = TestClient(_app_with_handlers()).delete("/api/parts")
    assert response.status_code == 405
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["type"] == "about:blank"
    assert body["title"] == "Method Not Allowed"
    assert body["status"] == 405
    assert "allow" in response.headers


def test_an_unhandled_exception_is_the_500_problem_object_without_a_traceback() -> None:
    app = _app_with_handlers()

    @app.get("/api/boom")
    def boom() -> None:
        raise RuntimeError("secret internals")

    response = TestClient(app, raise_server_exceptions=False).get("/api/boom")
    assert response.status_code == 500
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json() == {
        "type": "about:blank",
        "title": "Internal Server Error",
        "status": 500,
        "detail": "Internal Server Error",
    }
    assert "secret internals" not in response.text


@pytest.fixture
def station_on_a_base(project: Path) -> Path:
    (project / "stations" / "bench_child.yaml").write_text("name: Child\nbase: bench\n")
    return project


@pytest.mark.parametrize(
    ("kind", "folder", "definition", "base"),
    [
        ("station", "stations", "bench_child", "bench"),
        ("fixture", "fixtures", "fx_child", "fx_base"),
        ("part", "parts", "variant", "family"),
        ("instrument", "instruments", "generic_dmm_hi", "generic_dmm"),
    ],
)
def test_mcp_and_http_definition_gets_return_the_same_body_with_files(
    station_on_a_base: Path,
    client: TestClient,
    kind: str,
    folder: str,
    definition: str,
    base: str,
) -> None:
    http = client.get(f"/api/{folder}/{definition}").json()
    mcp = mcp_tools.testerkit_tool(
        action="get", type=kind, id=definition, project=str(station_on_a_base)
    )
    assert mcp == http
    assert "base" not in http
    assert http["files"] == {
        "relative_to": str(station_on_a_base.resolve()),
        "chain": [
            {"id": definition, "path": f"{folder}/{definition}.yaml"},
            {"id": base, "path": f"{folder}/{base}.yaml"},
        ],
    }


def test_openapi_definition_bodies_have_files_and_no_base(client: TestClient) -> None:
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    for name in ("StationResponse", "PartResponse", "FixtureResponse", "InstrumentResponse"):
        properties = schemas[name]["properties"]
        assert "base" not in properties, name
        assert "files" in properties, name


_MATCH_PART = """\
name: Board
pins:
  VOUT: {designator: J1.1, net: VOUT_3V3}
characteristics:
  vout:
    function: dc_voltage
    direction: output
    unit: V
    pin: VOUT
    signals:
      voltage: {value: 3.3, unit: V}
"""


@pytest.fixture
def match_project(project: Path) -> Path:
    (project / "parts" / "board.yaml").write_text(_MATCH_PART)
    (project / "stations" / "empty.yaml").write_text("name: Empty\n")
    return project


@pytest.mark.parametrize(
    "params",
    [
        {"part_definition": "board"},
        {"part_definition": "board", "station_definition": "bench"},
        {"part_definition": "board", "station_definition": "empty"},
        {"part_definition": "nope"},
        {"part_definition": "board", "station_definition": "nope"},
    ],
    ids=[
        "part-only",
        "part-and-station",
        "incompatible-station",
        "unknown-part",
        "unknown-station",
    ],
)
def test_mcp_and_http_match_return_the_same_body(
    match_project: Path, client: TestClient, params: dict[str, str]
) -> None:
    mcp = mcp_tools.match_tool(
        part_definition=params["part_definition"],
        station_definition=params.get("station_definition"),
        project=str(match_project),
    )
    assert mcp == client.get("/api/match", params=params).json()


def test_single_station_match_has_the_row_and_what_covers_each_requirement(
    match_project: Path, client: TestClient
) -> None:
    body = client.get(
        "/api/match", params={"part_definition": "board", "station_definition": "bench"}
    ).json()
    assert set(body) == set(MatchStationRow.model_fields) | {"compatible", "matches"}
    assert body["id"] == "bench"
    assert body["compatible"] is True
    (match,) = body["matches"]
    assert set(match) == {"characteristic", "function", "direction", "matched_by"}
    assert match["matched_by"]["role"] == "dmm"


def test_mcp_and_http_get_run_return_the_same_body(project: Path, client: TestClient) -> None:
    run_uuid = uuid4()
    run_id = str(run_uuid)
    test_run = TestRun(
        run_id=run_uuid,
        started_at=datetime(2026, 5, 2, 12, 0, 0, tzinfo=UTC),
        ended_at=datetime(2026, 5, 2, 12, 1, 0, tzinfo=UTC),
        uut=UUT(uut_serial_number=f"SN-{run_id[:8]}"),
        outcome=Outcome.PASSED,
        steps=[TestStep(name="s1", outcome=Outcome.PASSED, vectors=[])],
    )
    parquet_path = ParquetBackend(data_dir=resolve_data_dir()).save_test_run(test_run)
    notifier = RunStore()
    try:
        notifier.notify_new_run(parquet_path)
    finally:
        notifier.close()
    mcp = mcp_tools.testerkit_tool(action="get", type="run", id=run_id, project=str(project))
    http = client.get(f"/api/runs/{run_id}").json()
    assert http["run_id"] == run_id
    assert mcp == http


@pytest.mark.parametrize("kind", ["part", "station", "fixture"])
def test_open_refuses_what_the_project_does_not_have(project: Path, kind: str) -> None:
    answer = mcp_tools.open_tool(kind, "nope")
    assert is_problem(answer) and "not found" in answer["detail"]


def test_open_uses_the_running_server_of_the_entitys_project(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TESTERKIT_HOME", str(project / "home"))
    default = "http://localhost:8000/parts/family"
    write_serve_state("0.0.0.0", 8123, project)
    assert mcp_tools.open_tool("part", "family")["url"] == "http://127.0.0.1:8123/parts/family"
    write_serve_state("0.0.0.0", 8123, project / "another")
    assert mcp_tools.open_tool("part", "family")["url"] == default
    write_serve_state("0.0.0.0", 8123)  # a state file that names no project still loads
    assert running_serve() is not None
    assert mcp_tools.open_tool("part", "family")["url"] == default


def test_open_joins_a_base_url_that_ends_in_a_slash(project: Path) -> None:
    url = mcp_tools.open_tool("part", "family", "http://bench:8000/")["url"]
    assert url == "http://bench:8000/parts/family"


def test_http_open_gives_the_address_of_its_request(project: Path, client: TestClient) -> None:
    answer = client.get("/api/open", params={"type": "part", "id": "family"}).json()
    assert answer["url"] == "http://testserver/parts/family"


def test_open_gives_the_address_of_a_definition_with_a_problem(project: Path) -> None:
    (project / "parts" / "broken.yaml").write_text("name: [unclosed\n")
    assert mcp_tools.open_tool("part", "broken")["url"].endswith("/parts/broken")


def test_open_does_not_find_an_unknown_run(monkeypatch: pytest.MonkeyPatch) -> None:
    class _NoRuns:  # the run index is its own process: not asked here
        def __init__(self, **_kwargs: object) -> None: ...
        def get(self, _run_id: str) -> None:
            return None

        def close(self) -> None: ...

    monkeypatch.setattr("testerkit.analysis.runs_query.RunsQuery", _NoRuns)
    answer = mcp_tools.open_tool("run", uuid4().hex)
    assert is_problem(answer) and "not found" in answer["detail"]
