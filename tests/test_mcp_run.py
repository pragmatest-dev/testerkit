"""`testerkit_run` starts a real run and answers at once; the run lands in the store."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from uuid import uuid4

from testerkit.analysis.runs_query import RunsQuery
from testerkit.api import runner as runner_module
from testerkit.mcp import tools
from tests.polling import wait_until


def test_the_mcp_run_tool_returns_before_the_run_ends_and_the_run_is_stored(
    tmp_path: Path, monkeypatch
) -> None:
    (tmp_path / "testerkit.yaml").write_text("name: demo\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_ok.py").write_text("def test_ok():\n    assert True\n")
    monkeypatch.setattr(runner_module, "_runner", None)
    serial = uuid4().hex

    async def launch() -> tuple[dict[str, Any], bool]:
        answer = await tools.run_tool(
            str(tmp_path),
            {
                "uut_serial_number": serial,
                "test_path": "tests/test_ok.py",
                "mock_instruments": True,
            },
        )
        task = runner_module.get_runner().runs[answer["run_id"]].task
        assert task is not None
        still_running = not task.done()
        await task
        return answer, still_running

    answer, still_running = asyncio.run(launch())
    assert still_running
    assert answer["status"] == "running"
    run = wait_until(
        lambda: RunsQuery().get(answer["run_id"]), timeout=60, what="the launched run in the store"
    )
    assert run.uut_serial_number == serial
