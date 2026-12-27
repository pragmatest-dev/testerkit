"""E5: an agent-started launch with real instruments cannot turn auto-confirm on."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from testerkit.api.models import LaunchRequest
from testerkit.api.runner import TestRunner
from testerkit.config_errors import ConfigError
from testerkit.data.data_dir import resolve_data_dir
from testerkit.execution.agent_launch import STARTED_BY_ENV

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


def _project(tmp_path: Path, profile_use_auto_answers: bool = False, mock: bool = False) -> Path:
    (tmp_path / "testerkit.yaml").write_text(
        "name: demo\n" + ("default_profile: bench\n" if profile_use_auto_answers else "")
    )
    if profile_use_auto_answers:
        (tmp_path / "profiles").mkdir()
        (tmp_path / "profiles" / "bench.yaml").write_text(
            f"use_auto_answers: true\nmock_instruments: {str(mock).lower()}\n"
        )
    return tmp_path


def test_started_by_defaults_to_operator() -> None:
    assert LaunchRequest().started_by == "operator"


def test_an_agent_cannot_use_auto_answers_by_the_request(
    tmp_path: Path, launched: list[tuple[str, ...]]
) -> None:
    with pytest.raises(ConfigError, match=r"(?s)request's `use_auto_answers`.*mock_instruments"):
        _start(
            _project(tmp_path), started_by="agent", use_auto_answers=True, mock_instruments=False
        )
    assert launched == []


def test_an_agent_cannot_use_auto_answers_by_the_inherited_env(
    tmp_path: Path, launched: list[tuple[str, ...]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TESTERKIT_USE_AUTO_ANSWERS", "confirm")
    with pytest.raises(ConfigError, match="TESTERKIT_USE_AUTO_ANSWERS"):
        _start(_project(tmp_path), started_by="agent", mock_instruments=False)
    assert launched == []


def test_an_agent_cannot_use_auto_answers_by_the_requested_profile(
    tmp_path: Path, launched: list[tuple[str, ...]]
) -> None:
    with pytest.raises(ConfigError, match="profile's `use_auto_answers`"):
        _start(
            _project(tmp_path, profile_use_auto_answers=True),
            started_by="agent",
            test_profile="bench",
            mock_instruments=False,
        )
    assert launched == []


def test_what_the_launch_cannot_see_is_left_to_the_run(
    tmp_path: Path, launched: list[tuple[str, ...]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whether the instruments are mocked, and the profile, may come from pytest's ini
    ``addopts``, which the launch does not read: it launches, and the run decides."""
    monkeypatch.setenv("TESTERKIT_USE_AUTO_ANSWERS", "confirm")
    _start(
        _project(tmp_path, profile_use_auto_answers=True), started_by="agent", use_auto_answers=True
    )
    assert launched and "--use-auto-answers" in launched[0]
    assert _ENVS[0][STARTED_BY_ENV] == "agent"


def test_the_launch_marks_an_agents_run_and_not_a_persons(
    tmp_path: Path, launched: list[tuple[str, ...]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(STARTED_BY_ENV, "agent")  # an inherited mark is not a person's
    _start(_project(tmp_path))
    assert STARTED_BY_ENV not in _ENVS[0]
    _start(_project(tmp_path), started_by="agent")
    assert _ENVS[1][STARTED_BY_ENV] == "agent"


def test_an_agent_may_use_auto_answers_with_mock_instruments(
    tmp_path: Path, launched: list[tuple[str, ...]]
) -> None:
    _start(_project(tmp_path), started_by="agent", use_auto_answers=True, mock_instruments=True)
    assert launched and "--use-auto-answers" in launched[0]


def test_a_mocking_profile_lifts_the_refusal(
    tmp_path: Path, launched: list[tuple[str, ...]]
) -> None:
    _start(_project(tmp_path, profile_use_auto_answers=True, mock=True), started_by="agent")
    assert launched


def test_an_agent_launch_without_use_auto_answers_is_not_refused(
    tmp_path: Path, launched: list[tuple[str, ...]]
) -> None:
    _start(_project(tmp_path), started_by="agent")
    assert launched


def test_an_operator_keeps_use_auto_answers_on_real_hardware(
    tmp_path: Path, launched: list[tuple[str, ...]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TESTERKIT_USE_AUTO_ANSWERS", "confirm")
    _start(_project(tmp_path, profile_use_auto_answers=True), use_auto_answers=True)
    assert launched and "--use-auto-answers" in launched[0]


def test_the_mcp_launch_declares_the_agent(tmp_path: Path, launched: list[tuple[str, ...]]) -> None:
    from testerkit.mcp.tools import run_tool

    result = asyncio.run(
        run_tool(str(_project(tmp_path)), {"use_auto_answers": True, "mock_instruments": False})
    )
    assert launched == []
    assert "run_id" not in result
    assert "an agent-started run with real instruments cannot use auto answers" in str(result)


def test_a_mocking_profile_with_use_auto_answers_is_refused_when_the_request_says_real(
    tmp_path: Path, launched: list[tuple[str, ...]]
) -> None:
    with pytest.raises(ConfigError, match="profile's `use_auto_answers`"):
        _start(
            _project(tmp_path, profile_use_auto_answers=True, mock=True),
            started_by="agent",
            test_profile="bench",
            mock_instruments=False,
        )
    assert launched == []


@pytest.mark.parametrize("value", ["0", "false"])
def test_a_disabled_use_auto_answers_env_is_not_refused(
    tmp_path: Path, launched: list[tuple[str, ...]], monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("TESTERKIT_USE_AUTO_ANSWERS", value)
    _start(_project(tmp_path), started_by="agent")
    assert launched


def test_the_mock_env_lifts_the_refusal_over_http(
    tmp_path: Path, launched: list[tuple[str, ...]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TESTERKIT_MOCK_INSTRUMENTS", "1")
    _start(_project(tmp_path, profile_use_auto_answers=True), started_by="agent")
    assert launched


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


def test_addopts_env_use_auto_answers_is_refused_when_the_instruments_are_real(
    tmp_path: Path, launched: list[tuple[str, ...]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PYTEST_ADDOPTS", "--use-auto-answers --no-mock-instruments")
    with pytest.raises(ConfigError, match="addopts"):
        _start(_project(tmp_path), started_by="agent")
    assert launched == []


def test_addopts_env_test_profile_selects_the_profile_checked(
    tmp_path: Path, launched: list[tuple[str, ...]], monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _project(tmp_path)
    (project / "profiles").mkdir()
    (project / "profiles" / "bench.yaml").write_text("use_auto_answers: true\n")
    monkeypatch.setenv("PYTEST_ADDOPTS", "--test-profile=bench --no-mock-instruments")
    with pytest.raises(ConfigError, match="profile 'bench'"):
        _start(project, started_by="agent")
    assert launched == []


def test_addopts_mock_flag_lifts_the_refusal_when_the_request_is_silent(
    tmp_path: Path, launched: list[tuple[str, ...]]
) -> None:
    project = _project(tmp_path, profile_use_auto_answers=True)
    (project / "pytest.ini").write_text("[pytest]\naddopts = --mock-instruments\n")
    _start(project, started_by="agent")
    assert launched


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


def test_mock_instruments_is_optional_on_the_mcp_tool_like_the_launch_request() -> None:
    schema = _listed_tools()["testerkit_run"]["inputSchema"]
    assert set(schema["required"]) == {"project"}
    assert LaunchRequest().mock_instruments is None


def test_the_run_description_names_what_the_approval_shows() -> None:
    description = _listed_tools()["testerkit_run"]["description"]
    for shown in ("test_path", "test_profile", "mock_instruments"):
        assert shown in description
