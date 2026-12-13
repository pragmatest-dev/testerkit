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


class _FakeProcess:
    stdout = None
    returncode = 0

    async def wait(self) -> int:
        return 0


@pytest.fixture
def launched(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, ...]]:
    """Every command a launch would run, with no process started."""
    commands: list[tuple[str, ...]] = []

    async def fake_exec(*cmd: str, **kwargs: Any) -> _FakeProcess:
        commands.append(cmd)
        return _FakeProcess()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)
    monkeypatch.delenv("TESTERKIT_MOCK_INSTRUMENTS", raising=False)
    return commands


def _start(project: Path, **fields: Any) -> None:
    async def go() -> None:
        runner = TestRunner(data_dir=resolve_data_dir())
        await runner.start(LaunchRequest(**fields), project)
        await asyncio.gather(*(r.task for r in runner.runs.values() if r.task))

    asyncio.run(go())


def _project(tmp_path: Path, profile_auto_confirm: bool = False, mock: bool = False) -> Path:
    (tmp_path / "testerkit.yaml").write_text(
        "name: demo\n" + ("default_profile: bench\n" if profile_auto_confirm else "")
    )
    if profile_auto_confirm:
        (tmp_path / "profiles").mkdir()
        (tmp_path / "profiles" / "bench.yaml").write_text(
            f"auto_confirm: true\nmock_instruments: {str(mock).lower()}\n"
        )
    return tmp_path


def test_started_by_defaults_to_operator() -> None:
    assert LaunchRequest().started_by == "operator"


def test_an_agent_cannot_auto_confirm_by_the_request(
    tmp_path: Path, launched: list[tuple[str, ...]]
) -> None:
    with pytest.raises(ConfigError, match=r"(?s)request's `auto_confirm`.*mock_instruments"):
        _start(_project(tmp_path), started_by="agent", auto_confirm=True)
    assert launched == []


def test_an_agent_cannot_auto_confirm_by_the_inherited_env(
    tmp_path: Path, launched: list[tuple[str, ...]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TESTERKIT_AUTO_CONFIRM", "confirm")
    with pytest.raises(ConfigError, match="TESTERKIT_AUTO_CONFIRM"):
        _start(_project(tmp_path), started_by="agent")
    assert launched == []


def test_an_agent_cannot_auto_confirm_by_the_profile(
    tmp_path: Path, launched: list[tuple[str, ...]]
) -> None:
    with pytest.raises(ConfigError, match="profile's `auto_confirm`"):
        _start(_project(tmp_path, profile_auto_confirm=True), started_by="agent")
    assert launched == []


def test_an_agent_may_auto_confirm_with_mock_instruments(
    tmp_path: Path, launched: list[tuple[str, ...]]
) -> None:
    _start(_project(tmp_path), started_by="agent", auto_confirm=True, mock_instruments=True)
    assert launched and "--auto-confirm" in launched[0]


def test_a_mocking_profile_lifts_the_refusal(
    tmp_path: Path, launched: list[tuple[str, ...]]
) -> None:
    _start(_project(tmp_path, profile_auto_confirm=True, mock=True), started_by="agent")
    assert launched


def test_an_agent_launch_without_auto_confirm_is_not_refused(
    tmp_path: Path, launched: list[tuple[str, ...]]
) -> None:
    _start(_project(tmp_path), started_by="agent")
    assert launched


def test_an_operator_keeps_auto_confirm_on_real_hardware(
    tmp_path: Path, launched: list[tuple[str, ...]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TESTERKIT_AUTO_CONFIRM", "confirm")
    _start(_project(tmp_path, profile_auto_confirm=True), auto_confirm=True)
    assert launched and "--auto-confirm" in launched[0]


def test_the_mcp_launch_declares_the_agent(tmp_path: Path, launched: list[tuple[str, ...]]) -> None:
    from testerkit.mcp.tools import run_tool

    result = asyncio.run(run_tool(str(_project(tmp_path)), {"auto_confirm": True}))
    assert "auto_confirm" in str(result) and "run_id" not in result
