"""A launch with no test path follows the project sequence; `sequence` is `--sequence` (D2)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastmcp import Client

from testerkit.api import runner as runner_module
from testerkit.api.app import create_api_router
from testerkit.api.models import LaunchRequest, RunStatus
from testerkit.api.runner import RunInfo, TestRunner
from testerkit.mcp import tools
from testerkit.mcp.server import create_mcp_server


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
    info = RunInfo(run_id="r1", request=request, project_root=tmp_path)
    asyncio.run(TestRunner(data_dir=tmp_path)._run_tests(info))
    return captured


def test_no_test_path_adds_no_target_so_default_sequence_applies(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cmd = _launched(monkeypatch, tmp_path)
    assert "tests" not in cmd
    assert not any(arg.startswith("--sequence") for arg in cmd)


def test_the_run_starts_in_the_project_and_writes_to_its_data_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / "testerkit.yaml").write_text("name: demo\ndata_dir: out\n")
    seen: dict[str, Any] = {}
    captured: list[str] = []

    async def fake_exec(*cmd: str, **kwargs: Any) -> _FakeProcess:
        captured.extend(cmd)
        seen.update(kwargs)
        return _FakeProcess()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)

    async def launch() -> None:
        runner = TestRunner()
        run_id = await runner.start(LaunchRequest(uut_serial_number="SN1"), project)
        task = runner.runs[run_id].task
        assert task is not None  # the runner holds the task for the run's life
        await task

    asyncio.run(launch())
    assert seen["cwd"] == str(project)
    assert f"--data-dir={project / 'out'}" in captured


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
        async def start(self, request: LaunchRequest, project_root: Path) -> str:
            info = RunInfo(run_id="r1", request=request, project_root=project_root)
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


def _mcp_launch(
    monkeypatch: pytest.MonkeyPatch, project: Path, **fields: Any
) -> tuple[dict[str, Any], list[str], dict[str, Any], dict[str, Any]]:
    """Call the MCP run tool on a fresh runner; returns (answer, argv, env, exec kwargs)."""
    argv: list[str] = []
    seen_env: dict[str, Any] = {}
    seen_kwargs: dict[str, Any] = {}

    async def fake_exec(*cmd: str, **kwargs: Any) -> _FakeProcess:
        argv.extend(cmd)
        seen_env.update(kwargs["env"])
        seen_kwargs.update(kwargs)
        return _FakeProcess()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(runner_module, "_runner", None)

    async def launch() -> dict[str, Any]:
        answer = await tools.run_tool(str(project), fields)
        runner = runner_module.get_runner()
        if "run_id" in answer:
            task = runner.runs[answer["run_id"]].task
            assert task is not None
            await task
        return answer

    return asyncio.run(launch()), argv, seen_env, seen_kwargs


def test_the_mcp_run_tool_takes_the_launch_fields_and_runs_in_the_project(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "testerkit.yaml").write_text("name: demo\n")
    answer, argv, env, kwargs = _mcp_launch(
        monkeypatch, tmp_path, sequence="buck", uut_serial_number="SN1"
    )
    assert "--sequence=buck" in argv
    assert "--uut-serial=SN1" in argv
    assert not any(arg.endswith(".py") or arg == "tests" for arg in argv)
    assert kwargs["cwd"] == str(tmp_path)
    assert set(answer) == {"run_id", "status"}
    assert answer["status"] == "running"
    assert answer["run_id"] == env["_TESTERKIT_RUN_ID"]


def test_the_mcp_run_tool_refuses_a_field_the_launch_request_does_not_take(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "testerkit.yaml").write_text("name: demo\n")
    answer, argv, _env, _kwargs = _mcp_launch(monkeypatch, tmp_path, test="board")
    assert answer["type"] == "request-not-valid"
    assert answer["status"] == 422
    assert argv == []


def test_cli_mcp_and_http_send_the_same_fields() -> None:
    server = create_mcp_server()

    async def schema() -> dict[str, Any]:
        async with Client(server) as client:
            listed = {tool.name: tool for tool in await client.list_tools()}
            return listed["testerkit_run"].inputSchema

    properties = set(asyncio.run(schema())["properties"])
    assert properties - {"project"} == set(LaunchRequest.model_fields)
    assert "test" not in properties


def test_the_mcp_run_tool_answers_at_once_and_status_reports_the_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "testerkit.yaml").write_text("name: demo\n")

    class _Slow:
        stdout = None
        returncode = 0

        async def wait(self) -> int:
            await asyncio.sleep(0.2)
            return 0

    async def fake_exec(*_cmd: str, **_kwargs: Any) -> _Slow:
        return _Slow()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(runner_module, "_runner", None)
    server = create_mcp_server()

    async def drive() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        async with Client(server) as client:
            started = (
                await client.call_tool(
                    "testerkit_run", {"project": str(tmp_path), "uut_serial_number": "SN1"}
                )
            ).data
            status = (
                await client.call_tool("testerkit_run_status", {"run_id": started["run_id"]})
            ).data
            missing = await client.call_tool(
                "testerkit_run_status", {"run_id": "nope"}, raise_on_error=False
            )
            assert missing.structured_content is not None
            return started, status, missing.structured_content

    started, status, missing = asyncio.run(drive())
    assert started["status"] == "running"
    assert set(status) == set(RunStatus.model_fields)
    assert status["run_id"] == started["run_id"]
    assert missing["status"] == 404
    assert missing["detail"] == "Run 'nope' not found"
