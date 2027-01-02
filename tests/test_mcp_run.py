"""`testerkit_run` starts a real run and answers at once; the run lands in the store."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from uuid import uuid4

import pyarrow.parquet as pq
import pytest

from testerkit.analysis.runs_query import RunsQuery
from testerkit.api.responses import RunLaunchResponse
from testerkit.api.runner import RUNNING, TestRunner
from testerkit.mcp import tools
from tests.polling import wait_until


def test_the_mcp_run_tool_returns_before_the_run_ends_and_the_run_is_stored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "testerkit.yaml").write_text(
        "name: demo\nrequired_inputs:\n"
        "  cable: {message: Cable, prompt_type: text}\n"
        "  room: {message: Room, prompt_type: text}\n"
        "  ambient: {message: Ambient, prompt_type: number}\n"
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_ok.py").write_text("def test_ok():\n    assert True\n")
    runner = TestRunner()
    monkeypatch.setattr(tools, "get_runner", lambda: runner)
    serial = uuid4().hex

    async def launch() -> tuple[dict[str, Any], Any, Any]:
        answer = await tools.run_tool(
            str(tmp_path),
            {
                "uut_serial_number": serial,
                "inputs": {"cable": "14", "room": "B2", "ambient": 23.4},
                "relayed": ["uut_serial_number", "cable"],
                "test_path": "tests/test_ok.py",
                "mock_instruments": True,
            },
        )
        # The tool has returned; the real pytest process has not produced a result yet.
        at_return = runner.get_status(answer["run_id"])
        async for _ in runner.stream(RunLaunchResponse.model_validate(answer).run_id):
            pass
        return answer, at_return, runner.get_status(answer["run_id"])

    answer, at_return, at_end = asyncio.run(launch())
    assert answer["status"] == RUNNING
    assert at_return is not None
    assert (at_return.status, at_return.progress_pct, at_return.current_step) == (RUNNING, 0, None)
    assert at_return.outcome is None and at_return.started_at is not None
    assert at_end is not None
    assert (at_end.status, at_end.outcome, at_end.progress_pct) == ("ended", None, 100)
    assert at_end.ended_at is not None
    run = wait_until(
        lambda: RunsQuery().get(answer["run_id"]), timeout=60, what="the launched run in the store"
    )
    assert run.uut_serial_number == serial
    # Who gave each value arrives with the values: nothing the agent sent reads as a person's.
    assert run.uut_identity_source == "agent_relayed"
    path = wait_until(
        lambda: getattr(RunsQuery().get(answer["run_id"]), "file_path", None),
        timeout=60,
        what="the launched run's file",
    )
    (saved,) = [r for r in pq.read_table(path).to_pylist() if r["record_type"] == "run"]
    assert {i["name"]: i["source_method"] for i in saved["inputs"]} == {
        "cable": "agent_relayed",
        "room": "agent",
        "ambient": "agent",
    }
