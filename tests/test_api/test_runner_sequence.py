"""A launch with no test path follows the project sequence; `sequence` is `--sequence` (D2)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from testerkit.api.models import LaunchRequest
from testerkit.api.runner import RunInfo, TestRunner
from testerkit.mcp import tools


class _FakeProcess:
    stdout = None
    returncode = 0

    async def wait(self) -> int:
        return 0


def _launched(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, **fields: Any) -> list[str]:
    captured: list[str] = []

    async def fake_exec(*cmd: str, **_kwargs: Any) -> _FakeProcess:
        captured.extend(cmd)
        return _FakeProcess()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    request = LaunchRequest(uut_serial_number="SN1", station_id="bench", **fields)
    asyncio.run(TestRunner(data_dir=tmp_path)._run_tests(RunInfo(run_id="r1", request=request)))
    return captured


def test_no_test_path_adds_no_target_so_default_sequence_applies(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cmd = _launched(monkeypatch, tmp_path)
    assert "tests" not in cmd
    assert not any(arg.startswith("--sequence") for arg in cmd)


def test_a_test_path_is_a_target(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    assert "tests/test_x.py" in _launched(monkeypatch, tmp_path, test_path="tests/test_x.py")


def test_sequence_becomes_the_sequence_flag(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    assert "--sequence=buck" in _launched(monkeypatch, tmp_path, sequence="buck")


def test_the_mcp_run_tool_takes_a_sequence_and_no_test(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    captured: list[str] = []

    class _Done:
        returncode = 0
        stdout = "1 passed"

    def fake_run(cmd: list[str], **_kwargs: Any) -> _Done:
        captured.extend(cmd)
        return _Done()

    monkeypatch.setattr(tools.subprocess, "run", fake_run)
    (tmp_path / "testerkit.yaml").write_text("name: demo\n")
    tools.run_tool(None, "bench", "SN1", str(tmp_path), sequence="buck")
    assert "--sequence=buck" in captured
    assert not any(arg.endswith(".py") or arg == "tests" for arg in captured)


def test_the_mcp_run_tool_does_not_search_part_folders(tmp_path: Path) -> None:
    (tmp_path / "testerkit.yaml").write_text("name: demo\n")
    folder = tmp_path / "parts" / "board" / "tests"
    folder.mkdir(parents=True)
    (folder / "test_board.py").write_text("def test_board():\n    pass\n")
    result = tools.run_tool("board", "bench", "SN1", str(tmp_path))
    assert "error" in result
    assert result["searched"] == [str(tmp_path / "tests" / "test_board.py")]


def test_the_mcp_run_tool_mints_the_run_id_it_returns(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: dict[str, Any] = {}

    class _Done:
        returncode = 0
        stdout = "1 passed"

    def fake_run(cmd: list[str], **kwargs: Any) -> _Done:
        seen.update(kwargs["env"])
        return _Done()

    monkeypatch.setattr(tools.subprocess, "run", fake_run)
    (tmp_path / "testerkit.yaml").write_text("name: demo\n")
    result = tools.run_tool(None, "bench", "SN1", str(tmp_path))
    assert result["run_id"] == seen["_TESTERKIT_RUN_ID"]
    assert result["run_id"] != "unknown"
