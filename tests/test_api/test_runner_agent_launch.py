"""What a launch sends to its run, and what an agent's start has to say."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from testerkit.api.models import LaunchRequest, RunStatus
from testerkit.api.runner import TestRunner
from testerkit.config_errors import ConfigError
from testerkit.data.data_dir import resolve_data_dir
from testerkit.execution.value_sources import VALUE_SOURCES_ENV

#: The environment of each launched process, in order.
_ENVS: list[dict[str, str]] = []


class _FakeProcess:
    stdout = None
    returncode = 0

    async def wait(self) -> int:
        return 0


@pytest.fixture
def launched(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, ...]]:
    """Every command a launch would run, with no process started."""
    commands: list[tuple[str, ...]] = []
    _ENVS.clear()

    async def fake_exec(*cmd: str, **kwargs: Any) -> _FakeProcess:
        commands.append(cmd)
        _ENVS.append(kwargs.get("env", {}))
        return _FakeProcess()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.delenv("TESTERKIT_USE_AUTO_ANSWERS", raising=False)
    monkeypatch.delenv("TESTERKIT_MOCK_INSTRUMENTS", raising=False)
    monkeypatch.delenv("TESTERKIT_TEST_PROFILE", raising=False)
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    return commands


def _start(project: Path, **fields: Any) -> None:
    async def go() -> None:
        runner = TestRunner(data_dir=resolve_data_dir())
        await runner.start(LaunchRequest(**fields), project)
        await asyncio.gather(*(r.task for r in runner.runs.values() if r.task))

    asyncio.run(go())


def _project(tmp_path: Path) -> Path:
    (tmp_path / "testerkit.yaml").write_text("name: demo\n")
    return tmp_path


def test_started_by_defaults_to_operator() -> None:
    assert LaunchRequest().started_by == "operator"


def test_the_mcp_launch_declares_the_agent(tmp_path: Path, launched: list[tuple[str, ...]]) -> None:
    from testerkit.mcp.tools import run_tool

    asyncio.run(run_tool(str(_project(tmp_path)), {"uut_serial_number": "A1", "relayed": []}))
    assert json.loads(_ENVS[0][VALUE_SOURCES_ENV]) == {"uut_serial_number": "agent"}


@pytest.mark.parametrize(
    "target", ["--use-auto-answers", "--test-profile=bench", "--override-ini=addopts=x", "-pfoo"]
)
def test_a_test_path_that_looks_like_an_option_is_refused(
    tmp_path: Path, launched: list[tuple[str, ...]], target: str
) -> None:
    with pytest.raises(ConfigError, match="would be read as a pytest option"):
        _start(_project(tmp_path), started_by="agent", test_path=target)
    assert launched == []


def test_a_test_path_is_otherwise_unchanged(
    tmp_path: Path, launched: list[tuple[str, ...]]
) -> None:
    _start(_project(tmp_path), test_path="tests/test_a.py::test_x")
    assert "tests/test_a.py::test_x" in launched[0]


# -- E4: the approval of an agent-started run ----------------------------------------------


def _listed_tools() -> dict[str, dict[str, Any]]:
    from fastmcp import Client

    from testerkit.mcp.server import create_mcp_server

    async def listing() -> dict[str, dict[str, Any]]:
        async with Client(create_mcp_server()) as client:
            tools = await client.list_tools()
            return {t.name: t.model_dump(by_alias=True, mode="json") for t in tools}

    return asyncio.run(listing())


def test_testerkit_run_requires_user_interaction_as_a_json_boolean() -> None:
    run = _listed_tools()["testerkit_run"]
    assert run["_meta"]["anthropic/requiresUserInteraction"] is True


def test_the_run_and_status_tools_carry_their_hints() -> None:
    tools = _listed_tools()
    assert tools["testerkit_run"]["annotations"]["destructiveHint"] is True
    assert tools["testerkit_run"]["annotations"]["openWorldHint"] is False
    assert tools["testerkit_run_status"]["annotations"]["readOnlyHint"] is True


def test_every_tool_that_only_reads_says_so() -> None:
    """An assistant asks the user before a call it can't tell is harmless. These four can start
    a run, answer for a person, change files or talk to instruments."""
    asks = {
        name
        for name, tool in _listed_tools().items()
        if not (tool["annotations"] or {}).get("readOnlyHint")
    }
    assert asks == {
        "testerkit_run",
        "testerkit_prompts",
        "testerkit_project",
        "testerkit_discover",
    }


def test_mock_instruments_is_optional_on_the_mcp_tool_like_the_launch_request() -> None:
    schema = _listed_tools()["testerkit_run"]["inputSchema"]
    assert set(schema["required"]) == {"project"}
    assert LaunchRequest().mock_instruments is None


def test_the_run_description_names_what_the_approval_shows() -> None:
    description = _listed_tools()["testerkit_run"]["description"]
    for shown in ("test_path", "test_profile", "mock_instruments"):
        assert shown in description


@pytest.mark.parametrize(
    ("sent", "name"),
    [
        ({"inputs": {"cable": "14"}}, "cable"),
        ({"uut_serial_number": "SN001"}, "uut_serial_number"),
        ({"uut_serial_numbers": {"left": "SN001"}}, "uut_serial_numbers"),
        ({"uut_part_number": "PN-1"}, "uut_part_number"),
    ],
)
def test_an_agents_start_has_to_say_what_it_only_passes_on(sent: dict[str, Any], name: str) -> None:
    needed = rf'(?s)"relayed": \[\.\.\.\].*"{name}".*"relayed": \[\]'
    with pytest.raises(ValueError, match=needed):
        LaunchRequest(started_by="agent", **sent)
    assert LaunchRequest(started_by="agent", relayed=[], **sent).value_sources() == {name: "agent"}
    said = LaunchRequest(started_by="agent", relayed=[name], **sent)
    assert said.value_sources() == {name: "agent_relayed"}
    assert LaunchRequest(**sent).value_sources() == {}  # a person says nothing


def test_an_agents_start_without_such_values_needs_no_list() -> None:
    assert LaunchRequest(started_by="agent", sequence="led", operator_id="x").value_sources() == {}


def test_a_name_the_request_does_not_send_is_refused() -> None:
    with pytest.raises(ValueError, match='names "cabel", which the request does not send'):
        LaunchRequest(started_by="agent", inputs={"cable": "14"}, relayed=["cabel"])
    with pytest.raises(ValueError, match='names "uut_part_number"'):
        LaunchRequest(started_by="agent", relayed=["uut_part_number"])


def test_a_blank_number_is_not_sent() -> None:
    """The run takes the number from elsewhere, so it must not be marked as the agent's."""
    blank = LaunchRequest(started_by="agent", uut_serial_number=" ", uut_part_number="")
    assert blank.value_sources() == {}
    with pytest.raises(ValueError, match='"uut_serial_number", which the request does not'):
        LaunchRequest(started_by="agent", uut_serial_number=" ", relayed=["uut_serial_number"])


def test_inputs_are_listed_by_their_own_names() -> None:
    with pytest.raises(ValueError, match='name the inputs themselves, such as "cable"'):
        LaunchRequest(started_by="agent", inputs={"cable": "14"}, relayed=["inputs"])


@pytest.mark.parametrize("value", [True, None, [1], {"a": 1}])
def test_an_input_is_text_or_a_number(value: Any) -> None:
    assert LaunchRequest(inputs={"ambient": 23.4, "slot": 3, "cable": "14"}).inputs == {
        "ambient": 23.4,
        "slot": 3,
        "cable": "14",
    }
    with pytest.raises(ValueError, match="inputs.ambient"):
        LaunchRequest.model_validate({"inputs": {"ambient": value}})


def test_a_persons_start_cannot_have_the_list() -> None:
    with pytest.raises(ValueError, match="only for a run that an agent starts"):
        LaunchRequest(relayed=[])


def test_the_run_tool_refuses_before_a_run_starts(
    tmp_path: Path, launched: list[tuple[str, ...]]
) -> None:
    from testerkit.mcp.tools import run_tool

    refused = asyncio.run(run_tool(str(_project(tmp_path)), {"uut_serial_number": "SN001"}))
    assert "relayed" in str(refused)
    assert launched == []


def test_an_agents_words_reach_its_run_and_not_the_next_operators(
    tmp_path: Path, launched: list[tuple[str, ...]], monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _project(tmp_path)
    _start(project, started_by="agent", uut_serial_number="SN001", relayed=["uut_serial_number"])
    assert _ENVS[0][VALUE_SOURCES_ENV] == '{"uut_serial_number":"agent_relayed"}'
    monkeypatch.setenv(VALUE_SOURCES_ENV, _ENVS[0][VALUE_SOURCES_ENV])  # as inside that run
    _start(project, uut_serial_number="SN002")
    assert VALUE_SOURCES_ENV not in _ENVS[1]


class _Refused:
    """A launch that pytest refuses before its run opens."""

    returncode = pytest.ExitCode.USAGE_ERROR

    def __init__(self) -> None:
        self.stdout = asyncio.StreamReader()
        self.stdout.feed_data(b"ERROR: policy 'require_real_hardware': mocks are on\n")
        self.stdout.feed_eof()

    async def wait(self) -> int:
        return self.returncode


def test_the_status_gives_the_refusal_and_the_warning(
    tmp_path: Path, launched: list[tuple[str, ...]], monkeypatch: pytest.MonkeyPatch
) -> None:
    async def refused(*cmd: str, **kwargs: Any) -> _Refused:
        return _Refused()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", refused)
    project = _project(tmp_path)

    async def go() -> tuple[str | None, RunStatus | None]:
        runner = TestRunner(data_dir=resolve_data_dir())
        started = await runner.start(LaunchRequest(test_phase="fct"), project)
        await asyncio.gather(*(r.task for r in runner.runs.values() if r.task))
        return started.warning, runner.get_status(started.run_id)

    warning, status = asyncio.run(go())
    assert warning is not None and "phase 'fct' is not in testerkit.yaml" in warning
    assert status is not None and status.warning == warning
    assert status.message is not None
    assert "policy 'require_real_hardware': mocks are on" in status.message


def test_the_mcp_tool_takes_the_same_input_values_as_the_launch_request() -> None:
    def kinds(inputs: dict[str, Any]) -> set[str]:
        (values,) = [kind for kind in inputs["anyOf"] if kind["type"] == "object"]
        return {kind["type"] for kind in values["additionalProperties"]["anyOf"]}

    tool = _listed_tools()["testerkit_run"]["inputSchema"]["properties"]["inputs"]
    request = LaunchRequest.model_json_schema()["properties"]["inputs"]
    assert kinds(tool) == kinds(request) == {"string", "integer", "number"}
