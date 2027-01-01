"""A request with a value the API cannot use is refused, naming the value: never answered with
no data, and never a server error. HTTP and MCP refuse the same things."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastmcp import Client
from pydantic import BaseModel, ValidationError

from testerkit.api.app import create_api_router, register_problem_handlers
from testerkit.mcp import tools as mcp_tools
from testerkit.mcp.server import _argument_error, create_mcp_server


@pytest.fixture(scope="module")
def client() -> TestClient:
    app = FastAPI()
    app.include_router(create_api_router())
    register_problem_handlers(app)
    return TestClient(app, raise_server_exceptions=False)


def _refused(tool: str, **arguments: Any) -> dict[str, Any]:
    async def call() -> Any:
        async with Client(create_mcp_server()) as mcp:
            result = await mcp.call_tool(tool, arguments, raise_on_error=False)
            assert result.is_error
            return result.structured_content

    return asyncio.run(call())


@pytest.mark.parametrize(
    ("path", "name"),
    [
        ("/events?session_id=nope", "session_id"),
        ("/events?since=yesterday", "since"),
        ("/events?since=20260101", "since"),
        ("/channels/x?until=yesterday", "until"),
        ("/prompts?run_id=nope", "run_id"),
        ("/files/content?uri=x", "uri"),
        ("/metrics/trend?since=2026-W01", "since"),
        ("/metrics/trend?since=2026-01-01T14", "since"),
        ("/metrics/station-day-label?since=yesterday", "since"),
        ("/metrics/trend?period=year", "period"),
        *((f"/metrics/{m}?since=yesterday", "since") for m in ("yield", "pareto", "ppk")),
        *((f"/metrics/{m}?until=yesterday", "until") for m in ("trend", "retest", "time-loss")),
    ],
)
def test_http_names_the_parameter_it_cannot_use(client: TestClient, path: str, name: str) -> None:
    answer = client.get(f"/api{path}")
    assert answer.status_code == 422, answer.text
    assert answer.json()["type"] == "request-not-valid"
    assert [e["parameter"] for e in answer.json()["errors"]] == [name]


def test_a_bad_id_in_the_path_is_named_too(client: TestClient) -> None:
    for path, name in (("/sessions/nope", "session_id"), ("/prompts/nope", "prompt_id")):
        answer = client.get(f"/api{path}")
        assert answer.status_code == 422, answer.text
        assert answer.json()["detail"] == f"{name}: Not a full UUID"


def test_an_empty_or_a_full_date_is_accepted(client: TestClient) -> None:
    for since in ("", "2026-01-31", "2026-01-31T14:00:00Z", "2026-01-31 14:00:00+02:00"):
        for path in ("/metrics/yield", "/metrics/station-day-label", "/events"):
            answer = client.get(
                f"/api{path}",
                params={"since": since, "session_id": ""}
                if path == "/events"
                else {"since": since},
            )
            assert answer.status_code == 200, (path, since, answer.text)


def test_a_short_or_named_session_id_still_finds_channels_and_files(client: TestClient) -> None:
    """Channels take the start of a session id, and a file can be stored under any session name."""
    for session_id in ("b990248d", "bench-run-7"):
        for path in ("/channels/no-such-channel", "/files"):
            answer = client.get(f"/api{path}", params={"session_id": session_id})
            assert answer.status_code != 422, (path, session_id, answer.text)


def test_station_day_label_takes_the_same_dates_on_mcp() -> None:
    for since in ("", "2026-01-31", "2026-01-31T14:00:00Z"):
        assert "data" in mcp_tools.station_day_label_tool(since=since), since


def test_mcp_gives_the_problem_object_http_gives(client: TestClient) -> None:
    for tool, arguments, path in (
        ("testerkit_events", {"session_id": "nope"}, "/events?session_id=nope"),
        ("testerkit_events", {"since": "yesterday"}, "/events?since=yesterday"),
        ("testerkit_prompts", {"action": "list", "run_id": "nope"}, "/prompts?run_id=nope"),
        ("testerkit_metrics", {"action": "trend", "period": "year"}, "/metrics/trend?period=year"),
    ):
        assert _refused(tool, **arguments) == client.get(f"/api{path}").json()

    # A body's error points into the body
    body = _refused("testerkit_input_set_cells")
    http = client.post("/api/metrics/input-set-cells", json={}).json()
    assert [e["pointer"] for e in body["errors"]] == [e["pointer"] for e in http["errors"]]

    # An argument that does not exist is a 400
    answer = _refused("testerkit_events", bogus=1)
    http = client.get("/api/events?bogus=1").json()
    assert (answer["status"], answer["type"]) == (400, "about:blank")
    assert (http["status"], http["type"]) == (400, "about:blank")
    assert "bogus" in answer["detail"]


def test_a_fault_inside_a_tool_is_not_blamed_on_the_caller() -> None:
    class Inner(BaseModel):
        n: int

    with pytest.raises(ValidationError) as inner:
        Inner.model_validate({"n": "x"})
    assert _argument_error(inner.value) is None
    # FastMCP 4 raises its own error with pydantic's as the cause
    call = ValidationError.from_exception_data("call[query_events]", [])
    wrapped = RuntimeError("wrapped")
    wrapped.__cause__ = call
    assert _argument_error(call) is call
    assert _argument_error(wrapped) is call


def test_an_unknown_run_is_a_404_for_its_steps(client: TestClient) -> None:
    for action, path in (("list", "steps"), ("tree", "steps/tree")):
        answer = _refused("testerkit_steps", run_id="no-such-run", action=action)
        assert (answer["status"], answer["detail"]) == (404, "Run 'no-such-run' not found")
        assert client.get(f"/api/runs/no-such-run/{path}").json() == answer


def test_discover_takes_the_protocols_to_scan(client: TestClient) -> None:
    answer = client.post("/api/discover", params={"protocols": "no-such-protocol"})
    assert answer.status_code == 200, answer.text
    assert answer.json()["protocols_scanned"] == []


def test_mcp_reads_an_instrument_from_the_project_it_is_given(tmp_path: Path) -> None:
    (tmp_path / "testerkit.yaml").write_text("name: other\n")
    where: dict[str, Any] = {"type": "instrument", "id": "mine", "project": str(tmp_path)}
    made = mcp_tools.testerkit_tool(action="new", template="generic_dmm", **where)
    assert made["id"] == "mine"
    assert mcp_tools.testerkit_tool(action="get", **where)["id"] == "mine"


def test_a_missing_docs_page_is_a_plain_404() -> None:
    answer = mcp_tools.testerkit_tool(action="read", path="docs:nope", project=".")
    assert (answer["status"], answer["type"]) == (404, "about:blank")


def test_a_get_cannot_scan_for_instruments(client: TestClient) -> None:
    """A scan contacts the instruments, so it isn't a request that may be repeated (Y429)."""
    assert client.get("/api/discover").status_code == 405


def test_a_file_address_with_a_null_byte_is_refused(client: TestClient) -> None:
    answer = client.get("/api/files/content", params={"uri": "file://2026-01-01/s/a\x00"})
    assert answer.status_code == 422, answer.text
