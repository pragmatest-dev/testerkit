"""A launch with no test path follows the project sequence; `sequence` is `--sequence` (D2)."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastmcp import Client

from testerkit.api import runner as runner_module
from testerkit.api.app import create_api_router
from testerkit.api.models import LaunchRequest, RunStatus
from testerkit.api.responses import RunLaunchResponse
from testerkit.api.runner import RUNNING, TestRunner
from testerkit.config_errors import ConfigError
from testerkit.data.data_dir import resolve_data_dir
from testerkit.mcp import tools
from testerkit.mcp.server import create_mcp_server
from tests.mcp_tools import input_schema


class _FakeProcess:
    stdout = None
    returncode = 0

    async def wait(self) -> int:
        return 0


async def _finished(runner: TestRunner, launched: RunLaunchResponse) -> dict[str, Any]:
    """Follow the run's stream to its end; the last event."""
    last: dict[str, Any] = {}
    async for event in runner.stream(launched.run_id):
        last = event
    return last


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

    async def launch() -> None:
        runner = TestRunner(data_dir=resolve_data_dir())
        await _finished(runner, await runner.start(request, tmp_path))

    asyncio.run(launch())
    return captured


def test_no_test_path_adds_no_target_so_default_sequence_applies(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cmd = _launched(monkeypatch, tmp_path)
    assert "tests" not in cmd
    assert not any(arg.startswith("--sequence") for arg in cmd)


@pytest.mark.usefixtures("stop_scratch_project_daemons")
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
        await _finished(runner, await runner.start(LaunchRequest(uut_serial_number="SN1"), project))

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
        use_auto_answers=True,
    )
    # Exactly these arguments follow the pytest target, in this order.
    assert cmd[cmd.index("--tb=short") + 1 :] == [
        "--uut-serial-number=SN1",
        "--uut-serial-numbers=left=SN1,right=SN2",
        "--site=left",
        "--uut-part-number=PN-100",
        "--uut-revision=B",
        "--uut-lot-number=LOT-7",
        "--station-definition=bench",
        "--station-serial-number=ST-1",
        "--fixture-definition=fx",
        "--fixture-serial-number=FX-1",
        "--sequence=buck",
        "--test-profile=prod",
        "--test-phase=production",
        "--operator=ann",
        "--no-sequence",
        "--no-test-profile",
        "--use-auto-answers",
        "--mock-instruments",
    ]
    assert "tests/test_x.py" in cmd[: cmd.index("--tb=short")]


def test_a_run_uses_the_python_of_the_server_that_starts_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Not `uv run`: that can build a second environment in the project, with another TesterKit."""
    assert _launched(monkeypatch, tmp_path)[:3] == [sys.executable, "-m", "pytest"]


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

    class _FinishingRunner(TestRunner):
        """A runner whose launch answers once the run has ended (the test client's loop ends
        with the request, so a background run would be cut off)."""

        async def start(self, request: LaunchRequest, project_root: Path) -> RunLaunchResponse:
            launched = await super().start(request, project_root)
            await _finished(self, launched)
            return launched

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(runner_module, "get_runner", lambda: _FinishingRunner(data_dir=tmp_path))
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
    body = RunLaunchResponse.model_validate(response.json())
    assert body.status == RUNNING
    assert cmd_tail(captured) == [
        "--uut-serial-number=SN9",
        "--uut-part-number=PN-100",
        "--station-definition=bench",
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
    assert not any(arg.startswith("--uut-serial-number") for arg in cmd)


# -- a launch that cannot be carried out is reported, not lost ----------------------------


def test_a_spawn_that_fails_ends_the_launch_with_the_reason_and_no_outcome(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    async def no_python(*_cmd: str, **_kwargs: Any) -> _FakeProcess:
        raise FileNotFoundError("python-that-is-gone")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", no_python)

    async def launch() -> tuple[dict[str, Any], RunStatus | None, list[str]]:
        runner = TestRunner(data_dir=resolve_data_dir())
        launched = await runner.start(LaunchRequest(), tmp_path)
        last = await _finished(runner, launched)
        return last, runner.get_status(launched.run_id), runner.runs[launched.run_id].output_lines

    last, status, output = asyncio.run(launch())
    assert (last["status"], last["outcome"]) == ("ended", None)  # a launch never names an outcome
    assert status is not None
    assert (status.status, status.outcome, status.progress_pct) == ("ended", None, 100)
    assert status.message and "could not be carried out" in status.message
    assert any("python-that-is-gone" in line for line in output)


def test_output_that_is_not_utf8_does_not_end_the_run_as_failed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    class _Output:
        returncode = 0

        def __init__(self) -> None:
            self.stdout = self._lines()

        @staticmethod
        async def _lines() -> Any:
            yield b"caf\xe9 PASSED\n"

        async def wait(self) -> int:
            return 0

    async def fake_exec(*_cmd: str, **_kwargs: Any) -> _Output:
        return _Output()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)

    async def launch() -> dict[str, Any]:
        runner = TestRunner(data_dir=resolve_data_dir())
        return await _finished(runner, await runner.start(LaunchRequest(), tmp_path))

    finished = asyncio.run(launch())
    assert (finished["status"], finished["returncode"]) == ("ended", 0)


def test_a_project_whose_config_does_not_load_is_refused_before_the_run_starts(
    tmp_path: Path,
) -> None:
    (tmp_path / "testerkit.yaml").write_text("name: demo\nnot_a_key: 1\n")
    runner = TestRunner()
    with pytest.raises(ConfigError):
        asyncio.run(runner.start(LaunchRequest(), tmp_path))
    assert runner.runs == {}


def test_post_runs_answers_a_project_that_does_not_load_with_a_problem_object(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    runner = TestRunner()
    monkeypatch.setattr(runner_module, "get_runner", lambda: runner)
    app = FastAPI()
    app.include_router(create_api_router())
    # The server serves the project it started in; its config breaks after it came up.
    (tmp_path / "testerkit.yaml").write_text("name: demo\nnot_a_key: 1\n")
    monkeypatch.chdir(tmp_path)

    response = TestClient(app).post("/api/runs", json={})

    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["status"] == 422
    assert runner.runs == {}


def test_the_mcp_run_tool_answers_a_project_that_does_not_load_with_the_same_problem(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "testerkit.yaml").write_text("name: demo\nnot_a_key: 1\n")
    runner = TestRunner()
    monkeypatch.setattr(tools, "get_runner", lambda: runner)

    answer = asyncio.run(tools.run_tool(str(tmp_path), {}))

    assert answer["status"] == 422
    assert "testerkit.yaml did not load" in answer["detail"]
    assert runner.runs == {}


def test_the_mcp_run_tool_answers_a_project_folder_that_is_not_there(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    runner = TestRunner()
    monkeypatch.setattr(tools, "get_runner", lambda: runner)

    answer = asyncio.run(tools.run_tool(str(tmp_path / "nowhere"), {}))

    assert answer["status"] == 404
    assert "nowhere" in answer["detail"]
    assert runner.runs == {}


# -- the MCP run tool ----------------------------------------------------------------------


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

    runner = TestRunner()
    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(tools, "get_runner", lambda: runner)

    async def launch() -> dict[str, Any]:
        answer = await tools.run_tool(str(project), fields)
        if "run_id" in answer:
            await _finished(runner, RunLaunchResponse.model_validate(answer))
        return answer

    return asyncio.run(launch()), argv, seen_env, seen_kwargs


def test_the_mcp_run_tool_takes_the_launch_fields_and_runs_in_the_project(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv(
        "TESTERKIT_USE_AUTO_ANSWERS", raising=False
    )  # the suite's switch; an agent launch is refused it
    (tmp_path / "testerkit.yaml").write_text("name: demo\n")
    answer, argv, env, kwargs = _mcp_launch(
        monkeypatch, tmp_path, sequence="buck", uut_serial_number="SN1", relayed=[]
    )
    assert "--sequence=buck" in argv
    assert "--uut-serial-number=SN1" in argv
    assert not any(arg.endswith(".py") or arg == "tests" for arg in argv)
    assert kwargs["cwd"] == str(tmp_path)
    assert set(answer) == {"run_id", "status"}
    assert answer["status"] == RUNNING
    assert answer["run_id"] == env["_TESTERKIT_RUN_ID"]


def test_the_mcp_run_tool_refuses_a_field_the_launch_request_does_not_take(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "testerkit.yaml").write_text("name: demo\n")
    answer, argv, _env, _kwargs = _mcp_launch(monkeypatch, tmp_path, bogus="board")
    assert answer["type"] == "request-not-valid"
    assert answer["status"] == 422
    assert argv == []


def test_the_mcp_tool_call_refuses_a_test_argument(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "testerkit.yaml").write_text("name: demo\n")
    runner = TestRunner()
    monkeypatch.setattr(tools, "get_runner", lambda: runner)
    server = create_mcp_server()

    async def call() -> bool:
        async with Client(server) as client:
            result = await client.call_tool(
                "testerkit_run",
                {"project": str(tmp_path), "test": "board"},
                raise_on_error=False,
            )
            return result.is_error

    assert asyncio.run(call())
    assert runner.runs == {}


def test_the_mcp_run_tool_takes_every_launch_field() -> None:
    server = create_mcp_server()

    async def schema() -> dict[str, Any]:
        async with Client(server) as client:
            listed = {tool.name: tool for tool in await client.list_tools()}
            return input_schema(listed["testerkit_run"])

    properties = set(asyncio.run(schema())["properties"])
    # `started_by` is not an argument: the tool always declares `agent` (E5).
    assert properties - {"project"} == set(LaunchRequest.model_fields) - {"started_by"}
    assert "test" not in properties


def test_the_mcp_run_tool_answers_at_once_and_status_reports_the_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv(
        "TESTERKIT_USE_AUTO_ANSWERS", raising=False
    )  # the suite's switch; an agent launch is refused it
    (tmp_path / "testerkit.yaml").write_text("name: demo\n")
    runner = TestRunner()
    monkeypatch.setattr(tools, "get_runner", lambda: runner)
    server = create_mcp_server()

    async def drive() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
        release = asyncio.Event()

        class _Held:
            stdout = None
            returncode = 0

            async def wait(self) -> int:
                await release.wait()
                return 0

        async def fake_exec(*_cmd: str, **_kwargs: Any) -> _Held:
            return _Held()

        monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
        async with Client(server) as client:
            started = (
                await client.call_tool(
                    "testerkit_run",
                    {
                        "project": str(tmp_path),
                        "mock_instruments": True,
                        "uut_serial_number": "SN1",
                        "relayed": [],
                    },
                )
            ).data
            # The process has not ended: the tool answered while the run is in progress.
            during = (
                await client.call_tool("testerkit_run_status", {"run_id": started["run_id"]})
            ).data
            missing = await client.call_tool(
                "testerkit_run_status", {"run_id": "nope"}, raise_on_error=False
            )
            assert missing.structured_content is not None
            release.set()
            await _finished(runner, RunLaunchResponse.model_validate(started))
            after = (
                await client.call_tool("testerkit_run_status", {"run_id": started["run_id"]})
            ).data
            return started, during, after, missing.structured_content

    started, during, after, missing = asyncio.run(drive())
    assert started["status"] == RUNNING
    assert set(during) == set(RunStatus.model_fields)
    assert during["run_id"] == started["run_id"]
    assert during["status"] == RUNNING
    assert (after["status"], after["outcome"]) == ("ended", None)
    assert missing["status"] == 404
    assert missing["detail"] == "Run 'nope' not found"
