"""``testerkit_run_status`` and ``GET /api/runs/{id}/status`` answer for any run in the project
(Y218 (115)): here a run started by a separate pytest process, not by this one's launcher."""

from __future__ import annotations

import textwrap
import threading
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.api.app import create_api_router
from testerkit.mcp.tools import run_status_tool
from tests.polling import wait_until
from tests.test_execution.test_sequence_run import INI

pytest_plugins = ["pytester"]

_TEST = textwrap.dedent(
    """
    import time
    from pathlib import Path

    def test_first(context):
        pass

    def test_second(context):
        deadline = time.monotonic() + 60
        while not Path("release").exists() and time.monotonic() < deadline:
            time.sleep(0.05)
    """
)
_CONFTEST = "import testerkit.execution._git as git\ngit.is_git_clean = lambda: True\n"


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(create_api_router())
    return TestClient(app)


def test_status_of_a_run_nobody_here_launched(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_id = str(uuid.uuid4())
    monkeypatch.setenv("_TESTERKIT_RUN_ID", run_id)
    monkeypatch.delenv("_TESTERKIT_SESSION_ID", raising=False)
    pytester.makeini(INI)
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "conftest.py").write_text(_CONFTEST)
    (pytester.path / "test_x.py").write_text(_TEST)
    result: list[pytest.RunResult] = []
    thread = threading.Thread(
        target=lambda: result.append(
            pytester.runpytest_subprocess("--test-phase=production", "--uut-serial=SN-STATUS-1")
        ),
        daemon=True,
    )
    thread.start()
    try:
        running = wait_until(
            lambda: (s := run_status_tool(run_id)).get("current_step") == "test_second" and s,
            timeout=60,
            what="the run to reach its second step",
        )
        assert running["status"] == "running"
        assert 0 < running["progress_pct"] < 100
    finally:
        (pytester.path / "release").write_text("go")
    thread.join(90)
    result[0].assert_outcomes(passed=2)
    done = wait_until(
        lambda: (s := run_status_tool(run_id)).get("status") == "completed" and s,
        timeout=30,
        what="the run to read as completed",
    )
    assert done["progress_pct"] == 100
    assert _client().get(f"/api/runs/{run_id}/status").json() == done


def test_status_of_an_unknown_run_is_not_found() -> None:
    missing = str(uuid.uuid4())
    answer = run_status_tool(missing)
    assert answer["status"] == 404 and missing in answer["detail"]
    assert _client().get(f"/api/runs/{missing}/status").status_code == 404
