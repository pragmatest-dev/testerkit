"""Every query has the same parameters and defaults over HTTP, as an MCP tool and as a command
(#382).

A parameter that one surface has and another lacks, or a default that differs, is named here with
its reason. Each entry of an ``open`` name is a difference that is still to be decided.
"""

from __future__ import annotations

import asyncio
import base64
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import click
import pytest
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi
from fastapi.testclient import TestClient
from fastmcp import Client

from testerkit.api.app import create_api_router, register_problem_handlers
from testerkit.cli import main
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.data.events import SessionStarted
from testerkit.data.files import get_filestore
from testerkit.data.run_store import RunStore
from testerkit.mcp.server import create_mcp_server
from tests.mcp_tools import input_schema
from tests.test_read_models import _Meas, _synthetic_run

_METRICS = ("yield", "pareto", "ppk", "trend", "retest", "time-loss")
_INPUT_SETS = ("input-set-cells", "input-set-days", "input-sets", "input-set-values")

# MCP tool: the queries it answers, each as its HTTP route and its command (None: it has none).
_QUERIES: dict[str, list[tuple[str, str | None]]] = {
    "testerkit_runs": [
        ("GET /api/runs", "runs"),
        ("GET /api/runs/{run_id}", "show"),
        ("GET /api/runs/refused", None),
    ],
    "testerkit_steps": [
        ("GET /api/runs/{run_id}/steps", "steps"),
        ("GET /api/runs/{run_id}/steps/tree", "steps"),
    ],
    "testerkit_history": [("GET /api/runs/{run_id}/history", "history")],
    "testerkit_run_status": [("GET /api/runs/{run_id}/status", "run-status")],
    "testerkit_events": [("GET /api/events", "events")],
    "testerkit_sessions": [("GET /api/sessions", "sessions")],
    "testerkit_files": [("GET /api/files/catalog", "files")],
    "testerkit_metrics": [(f"GET /api/metrics/{m}", f"metrics {m}") for m in _METRICS],
    **{
        f"testerkit_{name.replace('-', '_')}": [(f"POST /api/metrics/{name}", name)]
        for name in _INPUT_SETS
    },
    "testerkit_measurement_identities": [
        ("GET /api/metrics/measurement-identities", "measurement-identities")
    ],
    "testerkit_station_day_label": [("GET /api/metrics/station-day-label", "station-day-label")],
    "testerkit_match": [("GET /api/match", "match")],
    "testerkit_open": [("GET /api/open", "open")],
    "testerkit_prompts": [("GET /api/prompts", "prompts list")],
    "testerkit_discover": [("GET /api/discover", "discover")],
    "testerkit_schema": [("GET /api/schema/{yaml_type}", "schema show")],
}

# What a surface has beside the parameters of every query, and why.
_MCP_ALWAYS = {
    "project": "the HTTP server serves one project; a command names the results folder",
    "action": "HTTP has a route and the command line a command for each action",
}
_CLI_ALWAYS = {
    "data_dir": "the command line names the results folder, not the project",
    "json": "how the command prints",
    "utc": "how the command prints and reads a time without an offset",
}

# Differences of one query: what the surface has that HTTP has not.
_MCP_EXTRA = {
    "testerkit_match": {"fixture_definition", "requirements"},  # open: GET /match forms
    # The action `answer`, a write: `POST /prompts/{prompt_id}/answer`.
    "testerkit_prompts": {"prompt_id", "confirmed", "choice", "value", "stopped", "answered_by"},
}
_CLI_EXTRA = {
    "runs": {"refused"},  # `GET /runs/refused`
    "show": {"format", "output", "template", "env", "verbose"},  # what it prints or writes
    "steps": {"action"},  # HTTP has a route for each
    "metrics pareto": {"group_by"},  # open: not over HTTP and MCP
    "match": {"fixture_definition", "requirements", "project"},  # open: GET /match forms
    "open": {"project"},  # it takes the project's folder, as the tool does
    "prompts list": {"run", "session"},  # open: named `run_id` and `session_id` elsewhere
    "discover": {"visa", "ni", "serial", "lxi", "protocol", "identify"},  # open: its own options
}
# What HTTP has that a surface lacks.
_CLI_LACKS = {
    "show": {"include_incomplete"},  # it always reads the unfinished steps
    "prompts list": {"run_id", "session_id"},  # open: `--run` and `--session`
    "discover": {"protocols"},  # open: `--protocol`
    "input-set-values": {"input_set_codes"},  # open: HTTP knows it and accepts only null
}
_MCP_LACKS = {"testerkit_input_set_values": {"input_set_codes"}}  # open, as above

# Defaults that differ from HTTP's: (command, parameter) -> (command, HTTP).
_OPEN_DEFAULTS = {("runs", "limit"): (20, 50)}

# Tools, routes and commands that are not compared, and why.
_NOT_COMPARED_TOOLS = {
    "testerkit_channels": "the channels names are still being decided",
    "testerkit_project": "one tool for the definition files, by `action` and `type`",
    "testerkit_run": "starts a run",
}
_NOT_COMPARED_ROUTES = {
    "/api/active": "the runs this server started",
    "/api/assets": "a definition list without parameters",
    "/api/assets/{asset_id}": "one definition",
    "/api/enum-reference": "`testerkit_project` action",
    "/api/enum/{abbrev}": "`testerkit_project` action",
    "/api/files": "the bytes of a file",
    "/api/fixtures": "a definition list without parameters",
    "/api/fixtures/{fixture_id}": "one definition",
    "/api/instruments": "a definition list without parameters",
    "/api/instruments/types": "a list without parameters",
    "/api/instruments/{id}": "one definition",
    "/api/parts": "a definition list without parameters",
    "/api/parts/{part_id}": "one definition",
    "/api/parts/{part_id}/requirements": "no tool or command",
    "/api/profiles": "compared with `profile list` below",
    "/api/profiles/{profile_id}": "one definition",
    "/api/prompts/{prompt_id}": "no tool or command",
    "/api/read": "`testerkit_project` action",
    "/api/runs/{run_id}/measurements": "no tool or command of its own",
    "/api/runs/{run_id}/ref": "the bytes of a saved value",
    "/api/sequences": "a definition list without parameters",
    "/api/sequences/{name}": "one definition",
    "/api/sessions/{session_id}": "`events --session-id` reads them",
    "/api/stations": "a definition list without parameters",
    "/api/stations/{station_id}": "one definition",
    "/api/stations/{station_id}/capabilities": "no tool or command",
    "/api/validate": "checks files",
}
_DEFINITION_COMMANDS = {
    f"{kind} {verb}"
    for kind in ("asset", "fixture", "instrument", "part", "sequence", "station")
    for verb in ("list", "show")
} | {"profile show", "docs list", "docs show", "setup show", "data index list"}
# Parameters whose command help differs: a command also takes a time such as `7d`, and reads a
# time without an offset as local time (open).
_OWN_HELP = {"since", "until"}

Parameters = dict[str, tuple[Any, str]]  # name: default, description


def _default(value: Any) -> Any:
    """A default that says "not given" is the same however a surface writes it."""
    return value if isinstance(value, (str, int, float)) and value is not False else None


@pytest.fixture(scope="module")
def http() -> dict[str, Parameters]:
    document = get_openapi(title="t", version="1", routes=create_api_router().routes)
    found: dict[str, Parameters] = {}
    for path, operations in document["paths"].items():
        for verb, operation in operations.items():
            parameters = {
                p["name"]: (
                    _default(p["schema"].get("default")),
                    p.get("description", p["schema"].get("description", "")),
                )
                for p in operation.get("parameters", [])
            }
            if body := operation.get("requestBody"):
                schema = body["content"]["application/json"]["schema"]
                if "$ref" in schema:
                    schema = document["components"]["schemas"][schema["$ref"].rsplit("/", 1)[-1]]
                for name, field in schema.get("properties", {}).items():
                    parameters[name] = (
                        _default(field.get("default")),
                        field.get("description", ""),
                    )
            found[f"{verb.upper()} {path}"] = parameters
    return found


@pytest.fixture(scope="module")
def mcp() -> dict[str, Parameters]:
    async def listed() -> list[Any]:
        async with Client(create_mcp_server()) as client:
            return await client.list_tools()

    return {
        tool.name: {
            name: (_default(schema.get("default")), schema.get("description", ""))
            for name, schema in input_schema(tool).get("properties", {}).items()
        }
        for tool in asyncio.run(listed())
    }


def _commands(command: click.Command = main, path: str = "") -> dict[str, click.Command]:
    found: dict[str, click.Command] = {}
    if isinstance(command, click.Group):
        if command.invoke_without_command and path:
            found[path] = command
        for name, child in command.commands.items():
            if not child.hidden:
                found.update(_commands(child, f"{path} {name}".strip()))
    else:
        found[path] = command
    return found


def _cli_parameters(path: str) -> Parameters:
    found: Parameters = {}
    for p in _commands()[path].params:
        if getattr(p, "hidden", False):
            continue
        if isinstance(p, click.Option):
            name = max(p.opts, key=len).lstrip("-").replace("-", "_")
            found[name] = (_default(p.default), p.help or "")
        else:
            found[str(p.name)] = (_default(p.default), getattr(p, "help", "") or "")
    return found


def test_every_tool_route_and_query_command_is_compared_or_has_a_reason(
    http: dict[str, Parameters], mcp: dict[str, Parameters]
) -> None:
    assert set(mcp) == set(_QUERIES) | set(_NOT_COMPARED_TOOLS)
    compared = {route for queries in _QUERIES.values() for route, _ in queries}
    reads = {r for r in http if r.startswith("GET ") and "/channels" not in r}
    assert reads - compared == {f"GET {path}" for path in _NOT_COMPARED_ROUTES}
    named = {command for queries in _QUERIES.values() for _, command in queries}
    listing = {c for c in _commands() if c.split()[-1] in ("list", "show")}
    listing = {c for c in listing if not c.startswith("channel")}
    assert listing - named == _DEFINITION_COMMANDS | {"profile list"} - named


@pytest.mark.parametrize("tool", list(_QUERIES))
def test_the_tool_takes_what_its_routes_take(
    tool: str, http: dict[str, Parameters], mcp: dict[str, Parameters]
) -> None:
    routes: set[str] = set()
    for route, _ in _QUERIES[tool]:
        for name, (default, _description) in http[route].items():
            routes.add(name)
            if name in mcp[tool]:
                assert mcp[tool][name][0] == default, (route, name)
    extra = set(mcp[tool]) - set(_MCP_ALWAYS) - routes
    assert extra == _MCP_EXTRA.get(tool, set())
    assert routes - set(mcp[tool]) == _MCP_LACKS.get(tool, set())


@pytest.mark.parametrize(
    ("route", "command"),
    [(r, c) for queries in _QUERIES.values() for r, c in queries if c is not None]
    + [("GET /api/profiles", "profile list")],
)
def test_the_command_takes_what_its_route_takes(
    route: str, command: str, http: dict[str, Parameters]
) -> None:
    cli = _cli_parameters(command)
    extra = set(cli) - set(http[route]) - set(_CLI_ALWAYS)
    assert extra == _CLI_EXTRA.get(command, set())
    assert set(http[route]) - set(cli) == _CLI_LACKS.get(command, set())
    for name, (default, _description) in http[route].items():
        if name in cli:
            wanted = _OPEN_DEFAULTS.get((command, name), (default, default))
            assert (cli[name][0], default) == wanted, (command, name)


def _plain(text: str) -> str:
    return " ".join(text.replace("``", "").replace("`", "").split())


_LIST_TOOLS = (
    "testerkit_runs",
    "testerkit_events",
    "testerkit_sessions",
    "testerkit_files",
    "testerkit_metrics",
)


@pytest.mark.parametrize(
    ("tool", "route", "command"),
    [(t, r, c) for t in _LIST_TOOLS for r, c in _QUERIES[t] if c not in (None, "show")],
)
def test_a_parameter_of_a_list_is_described_the_same_everywhere(
    tool: str,
    route: str,
    command: str,
    http: dict[str, Parameters],
    mcp: dict[str, Parameters],
) -> None:
    cli = _cli_parameters(command)
    for name, (_default_value, description) in http[route].items():
        assert description, name
        assert _plain(mcp[tool][name][1]) == _plain(description), name
        if name not in _OWN_HELP:
            # A command also lists the values, which the others have in their schema.
            shown = _plain(cli[name][1]).split("; one of ")[0].removesuffix(".")
            assert shown == _plain(description).removesuffix("."), name


def _runs(serial: str, *starts: datetime) -> None:
    store = RunStore()
    for started in starts:
        path, _ = _synthetic_run(
            Path("."),
            [_Meas(name="vout", value=3.3, unit="V")],
            part="PN-PAGES",
            bench="bench_pages",
            serial=serial,
            started=started,
            output_dir=resolve_data_dir() / "runs" / "test-query-surfaces",
        )
        store.notify_new_run(path)


@pytest.fixture(scope="module")
def three_runs() -> str:
    """Three runs of one unit that started a day apart, long ago."""
    serial = f"SN-PAGES-{uuid4().hex[:8]}"
    _runs(serial, *(datetime(2002, 3, day, 12, tzinfo=UTC) for day in (1, 2, 3)))
    return serial


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.include_router(create_api_router())
    register_problem_handlers(app)
    return TestClient(app)


def _call(name: str, arguments: dict[str, Any]) -> Any:
    async def called() -> Any:
        async with Client(create_mcp_server()) as mcp_client:
            return await mcp_client.call_tool(name, arguments, raise_on_error=False)

    return asyncio.run(called())


def _tool(name: str, arguments: dict[str, Any]) -> Any:
    result = _call(name, arguments)
    assert not result.is_error, result.structured_content
    return result.structured_content


def _json(*args: str) -> Any:
    result = CliRunner().invoke(main, [*args, "--json"])
    assert result.exit_code == 0, result.output
    return json.loads(result.stdout)


def _pages(client: TestClient, path: str, key: str, params: dict[str, Any]) -> list[Any]:
    """Every entry of a list, read a page at a time."""
    entries: list[Any] = []
    cursor: str | None = None
    for _ in range(20):
        given = {**params, **({"cursor": cursor} if cursor else {})}
        page = client.get(path, params=given).json()
        entries += page[key]
        cursor = page.get("next_cursor")
        if cursor is None:
            return entries
    raise AssertionError(f"{path} does not end")


def test_the_pages_of_the_runs_are_the_same_everywhere(three_runs: str, client: TestClient) -> None:
    wanted = {"uut_serial_number": three_runs, "limit": 2}
    first = client.get("/api/runs", params=wanted).json()
    assert [r["started_at"][:10] for r in first["runs"]] == ["2002-03-03", "2002-03-02"]
    assert first["total"] == 3
    assert _tool("testerkit_runs", wanted) == first
    assert _json("runs", "--uut-serial-number", three_runs, "--limit", "2") == first

    last = client.get("/api/runs", params={**wanted, "cursor": first["next_cursor"]}).json()
    assert [r["started_at"][:10] for r in last["runs"]] == ["2002-03-01"]
    assert last["total"] == 3 and "next_cursor" not in last
    assert _tool("testerkit_runs", {**wanted, "cursor": first["next_cursor"]}) == last


def test_runs_that_started_at_once_are_each_on_one_page(client: TestClient) -> None:
    serial = f"SN-AT-ONCE-{uuid4().hex[:8]}"
    _runs(serial, *[datetime(2002, 4, 1, 12, tzinfo=UTC)] * 3)
    wanted = {"uut_serial_number": serial, "limit": 1}
    ids = [r["run_id"] for r in _pages(client, "/api/runs", "runs", wanted)]
    assert len(ids) == len(set(ids)) == 3


def test_runs_take_since_and_until_everywhere(three_runs: str, client: TestClient) -> None:
    since, until = "2002-03-02T00:00:00+00:00", "2002-03-02T23:00:00+00:00"
    wanted = {"uut_serial_number": three_runs, "since": since, "until": until}
    found = client.get("/api/runs", params=wanted).json()
    assert [r["started_at"][:10] for r in found["runs"]] == ["2002-03-02"]
    assert found["total"] == 1
    assert _tool("testerkit_runs", wanted) == found
    args = ["--uut-serial-number", three_runs, "--since", since, "--until", until]
    assert _json("runs", *args, "--limit", "50") == found


def test_a_time_before_now_can_be_read_in_pages(three_runs: str) -> None:
    args = ["runs", "--uut-serial-number", three_runs, "--since", "100000d", "--limit", "2"]
    first = _json(*args)
    assert len(_json(*args, "--cursor", first["next_cursor"])["runs"]) == 1


def test_a_cursor_of_other_filters_is_refused(three_runs: str, client: TestClient) -> None:
    wanted = {"uut_serial_number": three_runs, "limit": 1}
    cursor = client.get("/api/runs", params=wanted).json()["next_cursor"]
    changed = {**wanted, "outcome": "passed", "cursor": cursor}
    refused = client.get("/api/runs", params=changed)
    assert refused.status_code == 422
    assert "other filters" in refused.json()["errors"][0]["detail"]
    result = _call("testerkit_runs", changed)
    assert result.is_error and result.structured_content == refused.json()
    command = ["runs", "--uut-serial-number", three_runs, "--outcome", "passed", "--cursor", cursor]
    typed = CliRunner().invoke(main, command)
    assert typed.exit_code == 2 and "other filters" in typed.output


_LISTS = ["/api/runs", "/api/events", "/api/sessions", "/api/files/catalog"]


@pytest.mark.parametrize("path", _LISTS)
def test_a_made_up_cursor_is_refused(path: str, client: TestClient) -> None:
    text_key = base64.urlsafe_b64encode(b'["events", "x", null, "seven"]').decode()
    for cursor in ("abc", text_key):
        refused = client.get(path, params={"cursor": cursor})
        assert refused.status_code == 422, refused.text
        assert [e["parameter"] for e in refused.json()["errors"]] == ["cursor"]


@pytest.mark.parametrize("path", _LISTS[1:])
def test_a_cursor_of_another_list_is_refused(
    path: str, three_runs: str, client: TestClient
) -> None:
    wanted = {"uut_serial_number": three_runs, "limit": 1}
    cursor = client.get("/api/runs", params=wanted).json()["next_cursor"]
    assert client.get(path, params={"cursor": cursor}).status_code == 422


def _sessions(count: int, events_each: int) -> list[str]:
    """New sessions with that many events each."""
    ids = [uuid4() for _ in range(count)]
    events = EventStore()
    try:
        for session in ids:
            for _ in range(events_each):
                events.emit(SessionStarted(session_id=session, session_type="test"))
        # A query of the same store sends its buffered events first.
        assert events._count(session_id=ids[0]) == events_each
    finally:
        events.close()
    return [str(i) for i in ids]


def test_events_are_read_in_pages(client: TestClient) -> None:
    session = _sessions(1, 3)[0]
    wanted = {"session_id": session, "limit": 1}
    entries = _pages(client, "/api/events", "events", wanted)
    assert len({e["id"] for e in entries}) == len(entries) == 3
    assert client.get("/api/events", params=wanted).json()["total"] == 3


def test_events_take_until_as_a_utc_date_or_time(client: TestClient) -> None:
    session = _sessions(1, 3)[0]
    today = datetime.now(UTC).date()

    def total(until: str) -> int:
        wanted = {"session_id": session, "until": until}
        answer = client.get("/api/events", params=wanted).json()
        assert _tool("testerkit_events", wanted) == answer
        return answer["total"]

    # A date includes its whole day; tomorrow covers a run across UTC midnight.
    assert total((today + timedelta(days=1)).isoformat()) == 3
    assert total((today - timedelta(days=2)).isoformat()) == 0
    assert total("2000-01-01T00:00:00Z") == 0
    args = ["events", "--session-id", session, "--until", "2000-01-01", "--utc"]
    assert _json(*args)["events"] == []


def test_sessions_are_read_in_pages(client: TestClient) -> None:
    _sessions(2, 1)
    first = client.get("/api/sessions", params={"limit": 1}).json()
    assert first["total"] >= 2
    second = client.get("/api/sessions", params={"limit": 1, "cursor": first["next_cursor"]}).json()
    assert second["sessions"][0]["session_id"] != first["sessions"][0]["session_id"]


def test_files_are_read_in_pages(client: TestClient) -> None:
    session = str(uuid4())
    store = get_filestore()
    uris = {store.write(f"page-{n}", b"x", session_id=session) for n in range(3)}
    wanted = {"session_id": session, "limit": 2}
    entries = _pages(client, "/api/files/catalog", "files", wanted)
    assert {f["uri"] for f in entries} == uris and len(entries) == 3
    first = client.get("/api/files/catalog", params=wanted).json()
    assert first["total"] == 3
    assert _tool("testerkit_files", wanted) == first


def test_getting_a_run_is_what_http_returns(three_runs: str, client: TestClient) -> None:
    listed = client.get("/api/runs", params={"uut_serial_number": three_runs, "limit": 1}).json()
    run_id = listed["runs"][0]["run_id"]
    run = _tool("testerkit_runs", {"action": "get", "run_id": run_id})
    assert run == client.get(f"/api/runs/{run_id}").json()
    missing = str(uuid4())
    result = _call("testerkit_runs", {"action": "get", "run_id": missing})
    assert result.is_error
    assert result.structured_content == client.get(f"/api/runs/{missing}").json()
