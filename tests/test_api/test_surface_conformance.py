"""CLI / HTTP / MCP surfaces follow the one convention (B6: Y56, Y60, Y144, Y173)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.api.app import create_api_router, register_problem_handlers
from testerkit.api.responses import PartsListResponse, StationsListResponse
from testerkit.cli import main
from testerkit.mcp import tools as mcp_tools
from testerkit.models.config_problem import (
    NotFoundProblem,
    RequestNotValidResponse,
    is_problem,
    json_pointer,
    problem,
)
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


def _write_banded_part(project: Path) -> None:
    (project / "parts" / "banded.yaml").write_text(
        "name: Banded\n"
        "pins:\n  VOUT: {designator: J1.1, net: VOUT}\n"
        "characteristics:\n"
        "  vout:\n    function: dc_voltage\n    direction: output\n    unit: V\n    pin: VOUT\n"
        "    bands:\n"
        "      - when: {temperature: {low: 0, high: 100}}\n        value: 1.0\n"
        "      - when: {temperature: {low: 20, high: 30}}\n        value: 2.0\n"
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
    response = TestClient(_app_with_handlers()).post("/api/dialogs", json={"title": "t"})
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json() == {
        "type": "request-not-valid",
        "title": "Request not valid",
        "status": 422,
        "detail": "message: Field required",
        "errors": [{"pointer": "#/message", "detail": "Field required"}],
    }


@pytest.mark.parametrize(
    ("path", "body", "pointer"),
    [
        ("/api/runs", {"station_id": "x"}, "#/station_id"),
        ("/api/dialogs", {"title": "t", "message": "m", "bogus": 1}, "#/bogus"),
        ("/api/dialogs/00000000-0000-4000-8000-000000000000/respond", {"bogus": 1}, "#/bogus"),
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
    assert [e.pointer for e in body.errors] == ["#/content/stations/a~1b", "#/content"]
    plain = RequestNotValidResponse.from_errors([((), "whole body")])
    assert plain.errors[0].pointer == "#"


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

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("secret internals")

    response = TestClient(app, raise_server_exceptions=False).get("/boom")
    assert response.status_code == 500
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json() == {
        "type": "about:blank",
        "title": "Internal Server Error",
        "status": 500,
        "detail": "Internal Server Error",
    }
    assert "secret internals" not in response.text
