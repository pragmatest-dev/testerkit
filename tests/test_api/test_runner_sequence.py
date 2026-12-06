"""A launch with no test path follows the project sequence; `sequence` is `--sequence` (D2)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.api import runner as runner_module
from testerkit.api.app import create_api_router
from testerkit.api.models import LaunchRequest
from testerkit.api.runner import RunInfo, TestRunner
from testerkit.mcp import tools


class _FakeProcess:
    stdout = None
    returncode = 0

    async def wait(self) -> int:
        return 0


def _launched(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    envs: list[dict[str, str]] | None = None,
    **fields: Any,
) -> list[str]:
    captured: list[str] = []

    async def fake_exec(*cmd: str, **kwargs: Any) -> _FakeProcess:
        captured.extend(cmd)
        if envs is not None:
            envs.append(kwargs["env"])
        return _FakeProcess()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    fields = {"uut_serial_number": "SN1", "station_definition": "bench", **fields}
    request = LaunchRequest(**fields)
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


def test_every_launch_field_becomes_its_flag(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cmd = _launched(
        monkeypatch,
        tmp_path,
        uut_part_number="PN-100",
        uut_revision="B",
        uut_serial_number="SN1",
        uut_serial_numbers={"left": "SN1", "right": "SN2"},
        uut_lot_number="LOT-7",
        station_definition="bench",
        station_serial_number="ST-1",
        fixture_definition="fx",
        fixture_serial_number="FX-1",
        site="left",
        test_path="tests/test_x.py",
        sequence="buck",
        no_sequence=True,
        test_profile="prod",
        no_test_profile=True,
        test_phase="production",
        operator_id="ann",
        mock_instruments=True,
        auto_confirm=True,
    )
    # Exactly these arguments follow the pytest target, in this order.
    assert cmd[cmd.index("--tb=short") + 1 :] == [
        "--uut-serial=SN1",
        "--uut-serials=left=SN1,right=SN2",
        "--site=left",
        "--uut-part-number=PN-100",
        "--uut-revision=B",
        "--uut-lot-number=LOT-7",
        "--station=bench",
        "--station-serial=ST-1",
        "--fixture=fx",
        "--fixture-serial=FX-1",
        "--sequence=buck",
        "--test-profile=prod",
        "--test-phase=production",
        "--operator=ann",
        "--no-sequence",
        "--no-test-profile",
        "--auto-confirm",
        "--mock-instruments",
    ]
    assert "tests/test_x.py" in cmd[: cmd.index("--tb=short")]


def test_unset_fields_and_switches_add_no_flags(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cmd = _launched(
        monkeypatch, tmp_path, uut_serial_number=None, station_definition=None, test_phase=None
    )
    assert cmd[cmd.index("--tb=short") + 1 :] == []


def test_post_runs_with_the_launch_field_names_reaches_the_runner_argv(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    captured: list[str] = []

    async def fake_exec(*cmd: str, **_kwargs: Any) -> _FakeProcess:
        captured.extend(cmd)
        return _FakeProcess()

    class _InlineRunner:
        async def start(self, request: LaunchRequest) -> str:
            info = RunInfo(run_id="r1", request=request)
            await TestRunner(data_dir=tmp_path)._run_tests(info)
            return "r1"

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(runner_module, "get_runner", lambda: _InlineRunner())
    app = FastAPI()
    app.include_router(create_api_router())

    response = TestClient(app).post(
        "/api/runs",
        json={
            "uut_part_number": "PN-100",
            "uut_serial_number": "SN9",
            "station_definition": "bench",
            "operator_id": "ann",
            "mock_instruments": True,
        },
    )

    assert response.status_code == 200
    assert response.json()["run_id"] == "r1"
    assert cmd_tail(captured) == [
        "--uut-serial=SN9",
        "--uut-part-number=PN-100",
        "--station=bench",
        "--operator=ann",
        "--mock-instruments",
    ]


def cmd_tail(cmd: list[str]) -> list[str]:
    """The arguments after pytest's own ``--tb=short``."""
    return cmd[cmd.index("--tb=short") + 1 :]


@pytest.mark.parametrize(
    ("value", "expected"),
    [(True, ["--mock-instruments"]), (False, ["--no-mock-instruments"]), (None, [])],
)
def test_mock_instruments_true_false_or_omitted_sends_that_flag_or_neither(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, value: bool | None, expected: list[str]
) -> None:
    envs: list[dict[str, str]] = []
    monkeypatch.delenv("TESTERKIT_MOCK_INSTRUMENTS", raising=False)
    cmd = _launched(monkeypatch, tmp_path, envs, mock_instruments=value)
    assert [a for a in cmd if "mock-instruments" in a] == expected
    assert all("TESTERKIT_MOCK_INSTRUMENTS" not in env for env in envs)


def test_no_serial_passes_no_serial_flag(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    cmd = _launched(monkeypatch, tmp_path, uut_serial_number=None, station_definition=None)
    assert not any(arg.startswith("--uut-serial") for arg in cmd)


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
    assert result["status"] == 404
    assert "Searched:" in result["detail"]
    assert result["type"] == "not-found"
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
