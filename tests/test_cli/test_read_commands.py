"""Whatever an agent can read through an MCP tool, the command line reads too (Y261)."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import click
import pytest
from click.testing import CliRunner, Result
from fastmcp import Client

from testerkit.cli import main
from testerkit.cli.reads import _echo_history
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.run_store import RunStore
from testerkit.mcp.server import create_mcp_server
from tests.mcp_tools import input_schema
from tests.test_read_models import _Meas, _synthetic_run

# The commands written by hand under a tool's name, and the tools that act or whose readings
# have other commands: for each parameter, a command and its option or argument (by the name
# click stores it under). ``None``: the parameter belongs to a write.
_ELSEWHERE: dict[str, dict[str, list[tuple[str, str | None]]] | None] = {
    "testerkit_runs": {
        "action": [("runs", None), ("show", None), ("runs", "refused")],
        "run_id": [("show", "run_id")],
        "limit": [("runs", "limit")],
        "project": [("runs", "data_dir"), ("show", "data_dir")],
        "uut_serial_number": [("runs", "uut_serial_number")],
        "uut_part_number": [("runs", "uut_part_number")],
        "uut_lot_number": [("runs", "uut_lot_number")],
        "station_definition": [("runs", "station_definition")],
        "station_hostname": [("runs", "station_hostname")],
        "test_phase": [("runs", "test_phase")],
        "outcome": [("runs", "outcome")],
        "profile_id": [("runs", "profile_id")],
        "sequence_id": [("runs", "sequence_id")],
        "instrument_role": [("runs", "instrument_role")],
        "instrument_serial_number": [("runs", "instrument_serial_number")],
        "project_name": [("runs", "project_name")],
        "git_remote": [("runs", "git_remote")],
        "since": [("runs", "since")],
        "until": [("runs", "until")],
        "cursor": [("runs", "cursor")],
        "include_incomplete": [("show", None), ("steps", "include_incomplete")],
    },
    "testerkit_metrics": {
        "action": [
            (f"metrics {action}", None)
            for action in ("yield", "pareto", "ppk", "trend", "retest", "time-loss")
        ],
        **{
            name: [
                (f"metrics {action}", option)
                for action in ("yield", "pareto", "ppk", "trend", "retest", "time-loss")
            ]
            for name, option in (
                ("uut_part_number", "part"),
                ("station_hostname", "station"),
                ("station_definition", "definition"),
                ("test_phase", "phase"),
                ("since", "since"),
                ("until", "until_date"),
                ("uut_lot_number", "lot"),
                ("profile_id", "profile"),
                ("sequence_id", "sequence"),
                ("project", "data_dir"),
            )
        },
        "period": [
            (f"metrics {action}", "period") for action in ("yield", "trend", "retest", "time-loss")
        ],
        "top_n": [("metrics pareto", "top_n")],
        "min_samples": [("metrics ppk", "min_samples")],
        "readings": [("metrics ppk", "readings")],
    },
    "testerkit_discover": {"protocols": [("discover", "protocols")]},
    "testerkit_prompts": {
        "action": [("prompts list", None), ("prompts answer", None)],
        "prompt_id": [("prompts answer", "prompt_id")],
        "run_id": [("prompts list", "run_id")],
        "session_id": [("prompts list", "session_id")],
        "confirmed": [("prompts answer", "confirmed")],
        "choice": [("prompts answer", "choice")],
        "value": [("prompts answer", "value")],
        "stopped": [("prompts answer", "stopped")],
        "answered_by": [("prompts answer", "as_agent")],
        "project": [("prompts list", "data_dir"), ("prompts answer", "data_dir")],
    },
    "testerkit_schema": {"yaml_type": [("schema show", "yaml_type")]},
    # Starting a run reads nothing: ``pytest`` does it.
    "testerkit_run": None,
    # Reads: list, get, read, lookup_enum, enum_reference, validate. The rest write.
    "testerkit_project": {
        "action": [
            ("init", None),
            *((f"{entity} list", None) for entity in ("station", "part", "sequence")),
            *((f"{entity} list", None) for entity in ("fixture", "instrument", "asset")),
            *((f"{entity} show", None) for entity in ("station", "part", "sequence")),
            *((f"{entity} show", None) for entity in ("fixture", "instrument", "asset")),
            ("profile list", None),
            ("profile show", None),
            ("runs", None),
            ("show", None),
            ("docs show", None),
            ("validate", None),
            ("instrument new", None),
            ("schema enums", None),
        ],
        "type": [("station list", None), ("schema enums", None)],
        "id": [("station show", None), ("schema enums", "term")],
        "path": [("docs show", "path"), ("validate", None), ("init", None)],
        "project": [],
        "test_phase": [("profile list", "test_phase")],
        "sequence": [("profile list", "sequence_id")],
        "template": [("instrument new", None)],
        "include_incomplete": [("runs", None), ("steps", "include_incomplete")],
        "content": [],
        "create": [],
        "scaffold": [],
        "version": [],
        "preview": [],
    },
}


@pytest.fixture(scope="module")
def tools() -> list[Any]:
    async def listed() -> list[Any]:
        async with Client(create_mcp_server()) as client:
            return await client.list_tools()

    return asyncio.run(listed())


def _command(path: str) -> click.Command:
    command: click.Command = main
    for part in path.split():
        assert isinstance(command, click.Group) and part in command.commands, path
        command = command.commands[part]
    return command


def test_every_tool_has_a_command_with_each_of_its_parameters(tools: list[Any]) -> None:
    for tool in tools:
        parameters = set(input_schema(tool).get("properties", {}))
        if tool.name in _ELSEWHERE:
            covered = _ELSEWHERE[tool.name]
            if covered is None:
                continue
            assert parameters == set(covered), tool.name
            for places in covered.values():
                for path, option in places:
                    names = {p.name for p in _command(path).params}
                    assert option is None or option in names, f"{tool.name}: {path} {option}"
            continue
        name = tool.name.removeprefix("testerkit_").replace("_", "-")
        names = {p.name for p in _command(name).params}
        if name not in ("match", "open"):  # these two take the project's folder
            parameters = {"data_dir" if p == "project" else p for p in parameters}
        assert parameters <= names, f"{tool.name}: {parameters - names} missing"


def _run(*args: str) -> Result:
    return CliRunner().invoke(main, list(args))


def test_json_is_the_object_the_tool_returns() -> None:
    session = str(uuid4())

    async def called() -> Any:
        async with Client(create_mcp_server()) as client:
            arguments = {"session_id": session}
            result = await client.call_tool("testerkit_events", arguments)
            return result.structured_content

    result = _run("events", "--session-id", session, "--json")
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == asyncio.run(called())


def test_a_problem_goes_to_stderr_and_exits_1() -> None:
    result = _run("history", str(uuid4()))
    assert result.exit_code == 1
    assert "not found" in result.stderr and not result.stdout


def test_a_value_the_tool_refuses_is_refused() -> None:
    result = _run("events", "--session-id", "abc")
    assert result.exit_code == 2 and "Not a full UUID" in result.stderr


def test_runs_filters_narrow_before_the_limit() -> None:
    serial = f"SN-CLI-{uuid4().hex[:8]}"
    path, _ = _synthetic_run(
        Path("."),
        [_Meas(name="vout", value=3.3, unit="V")],
        part="PN-CLI",
        bench="bench_cli",
        serial=serial,
        # Older than what other tests store, so an unfiltered ``--limit 1`` would miss it.
        started=datetime(2001, 1, 1, tzinfo=UTC),
        output_dir=resolve_data_dir() / "runs" / "test-read-commands",
    )
    RunStore().notify_new_run(path)
    found = _run("runs", "--uut-serial-number", serial, "--limit", "1", "--json")
    assert found.exit_code == 0, found.output
    assert [r["uut_serial_number"] for r in json.loads(found.stdout)["runs"]] == [serial]
    refused = _run("runs", "--refused", "--uut-serial-number", serial)
    assert refused.exit_code == 2 and "does not apply" in refused.stderr


def test_schema_and_templates_print_what_the_tools_return(tmp_path: Path) -> None:
    (tmp_path / "parts").mkdir()
    (tmp_path / "parts" / "board.yaml").write_text("name: Board\n")
    shown = _run("schema", "show", "part")
    assert json.loads(shown.stdout)["title"] == "PartDefinition"
    assert "resistance_4w" in _run("schema", "enums", "FRES").stdout
    assert "def test_" in _run("docs", "show", "template:test").stdout
    base = "http://bench:8000"
    opened = _run("open", "part", "board", "--project", str(tmp_path), "--base-url", base)
    assert opened.stdout.strip() == f"{base}/parts/board"
    unknown = _run("open", "part", "nope", "--project", str(tmp_path))
    assert unknown.exit_code == 1 and "not found" in unknown.stderr


def test_history_prints_the_newest_rows_and_every_check(capsys: pytest.CaptureFixture[str]) -> None:
    rows = "\n".join(["run,vout (V)", *(f"r{n},3.3" for n in range(50))])
    reading = {"measurement_name": "vout", "conditions": "", "summary": "", "table": rows}
    _echo_history(
        {"run_id": str(uuid4()), "readings": [{**reading, "patterns": []}], "overview": rows}
    )
    out = capsys.readouterr().out
    assert "... 10 earlier readings" in out and "... 10 earlier runs" in out
    assert out.count("  r49,3.3") == 2 and "  r9,3.3" not in out
