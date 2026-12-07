"""``testerkit_run_status`` and ``GET /api/runs/{id}/status`` answer for any run in the project
(Y218 (115), (118)): started by a separate pytest process, not by this one's launcher. The
object mirrors the runs table: ``outcome``, ``message``, ``started_at``, ``ended_at``, and a
``status`` of pending, running or ended."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import textwrap
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psutil
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.api.app import create_api_router
from testerkit.api.models import LaunchRequest, RunStatus
from testerkit.api.run_status import run_status, status_of_run
from testerkit.api.runner import RunInfo, TestRunner, _outcome_of_exit
from testerkit.data.models import Outcome
from testerkit.mcp.tools import run_status_tool
from tests.polling import wait_until
from tests.test_execution.test_sequence_run import INI

_CONFTEST = "import testerkit.execution._git as git\ngit.is_git_clean = lambda: True\n"
_GATED = textwrap.dedent(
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
_UUT_FAILS = "def test_unit_fails(context):\n    assert False, 'the unit missed its limit'\n"
_RUN_BREAKS = "def test_run_breaks(context):\n    raise RuntimeError('the bench lost power')\n"


@dataclass
class _Project:
    path: Path
    run_id: str
    proc: subprocess.Popen[str]

    def finish(self, timeout: float = 120) -> None:
        self.proc.wait(timeout)


def _project(root: Path, name: str, source: str) -> Path:
    path = root / name
    path.mkdir()
    (path / "pytest.ini").write_text(INI)
    (path / "testerkit.yaml").write_text("name: demo\n")
    (path / "conftest.py").write_text(_CONFTEST)
    (path / "test_x.py").write_text(source)
    return path


def _start(path: Path) -> _Project:
    run_id = str(uuid.uuid4())
    env = {**os.environ, "_TESTERKIT_RUN_ID": run_id, "_TESTERKIT_SESSION_ID": run_id}
    env.pop("TESTERKIT_AUTO_CONFIRM", None)
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "pytest",
            "--test-phase=production",
            f"--uut-serial=SN-{uuid.uuid4().hex[:10]}",
            "-p",
            "no:cacheprovider",
        ],
        cwd=path,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    return _Project(path, run_id, proc)


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, _Project]]:
    """Three real runs started together by separate pytest processes: one held open, one whose
    unit fails, one that breaks."""
    root = tmp_path_factory.mktemp("status")
    started = {
        "held": _start(_project(root, "held", _GATED)),
        "failed": _start(_project(root, "failed", _UUT_FAILS)),
        "errored": _start(_project(root, "errored", _RUN_BREAKS)),
    }
    yield started
    (started["held"].path / "release").write_text("go")
    for project in started.values():
        project.proc.kill() if project.proc.poll() is None else None
        project.proc.communicate()


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(create_api_router())
    return TestClient(app)


def _ended(run_id: str) -> RunStatus:
    return wait_until(
        lambda: (s := run_status(run_id)) is not None and s.status == "ended" and s or None,
        timeout=90,
        what="the run to read as ended",
    )


def test_a_run_reads_running_with_its_progress_then_ended_with_its_outcome(
    runs: dict[str, _Project],
) -> None:
    held = runs["held"]
    running = wait_until(
        lambda: (s := run_status_tool(held.run_id)).get("current_step") == "test_second" and s,
        timeout=90,
        what="the run to reach its second step",
    )
    assert running["status"] == "running" and running["outcome"] is None
    assert 0 < running["progress_pct"] < 100
    assert running["started_at"] and running["ended_at"] is None
    (held.path / "release").write_text("go")
    done = _ended(held.run_id)
    assert (done.status, done.outcome, done.progress_pct) == (
        "ended",
        Outcome.DONE,
        100,
    )  # nothing judged
    assert done.message is None and done.started_at and done.ended_at
    assert done.ended_at >= done.started_at
    assert _client().get(f"/api/runs/{held.run_id}/status").json() == run_status_tool(held.run_id)


def test_a_run_whose_unit_failed_is_ended_failed(runs: dict[str, _Project]) -> None:
    done = _ended(runs["failed"].run_id)
    assert (done.status, done.outcome) == ("ended", Outcome.FAILED)


def test_a_run_that_broke_is_ended_errored(runs: dict[str, _Project]) -> None:
    done = _ended(runs["errored"].run_id)
    assert (done.status, done.outcome) == ("ended", Outcome.ERRORED)


def test_status_of_an_unknown_run_is_not_found() -> None:
    missing = str(uuid.uuid4())
    answer = run_status_tool(missing)
    assert answer["status"] == 404 and missing in answer["detail"]
    assert _client().get(f"/api/runs/{missing}/status").status_code == 404


def test_a_project_that_cannot_be_read_is_an_error_not_the_global_data_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "testerkit.yaml").write_text("name: demo\nnot_a_key: [\n")
    monkeypatch.setattr("testerkit.api.app.served_project_root", lambda: tmp_path)
    monkeypatch.setattr("testerkit.mcp.tools.served_project_root", lambda: tmp_path)
    missing = str(uuid.uuid4())
    answer = run_status_tool(missing)
    assert answer["status"] == 422 and "testerkit.yaml" in str(answer)
    over_http = _client().get(f"/api/runs/{missing}/status")
    assert over_http.status_code == 422 and "testerkit.yaml" in over_http.text


# A run whose process is killed never records its end. The runs daemon's orphan sweep finds the
# dead producer and records the run as aborted; until it does, the launcher's own record of the
# exit ends the run the same way.


def _ended_status(run_id: str) -> RunStatus | None:
    status = run_status(run_id)
    return status if status is not None and status.status == "ended" else None


def test_a_killed_run_reads_aborted_once_the_runs_daemon_sweeps_it(tmp_path: Path) -> None:
    """A real run, a real SIGKILL, the real runs daemon: nothing is faked."""
    held = _start(_project(tmp_path, "swept", _GATED))
    try:
        wait_until(
            lambda: (s := run_status(held.run_id)) is not None and s.current_step == "test_second",
            timeout=90,
            what="the run to reach its second step",
        )
        held.proc.kill()
        held.proc.wait()
        swept = wait_until(
            lambda: _ended_status(held.run_id),
            timeout=150,
            what="the runs daemon's orphan sweep to end the dead run",
        )
    finally:
        (held.path / "release").write_text("go")
        held.proc.communicate()
    assert (swept.outcome, swept.message) == (Outcome.ABORTED, None)
    assert status_of_run(held.run_id, launched=None) == swept
    assert _client().get(f"/api/runs/{held.run_id}/status").json() == run_status_tool(held.run_id)


def test_a_launched_process_that_died_reads_aborted_before_the_sweep(tmp_path: Path) -> None:
    project = _project(tmp_path, "killed", _GATED)
    runner = TestRunner()

    async def launch_and_kill() -> str:
        launched = await runner.start(LaunchRequest(mock_instruments=True), project)
        run_id = launched.run_id
        info = runner.runs[run_id]
        for _ in range(900):  # the run is in its second step
            seen = run_status(run_id)
            if seen is not None and seen.current_step == "test_second":
                break
            await asyncio.sleep(0.1)
        else:
            raise AssertionError("the launched run never reached its second step")
        assert info.process is not None
        # ``uv run`` starts pytest as its child: the run's process is what dies.
        for child in psutil.Process(info.process.pid).children(recursive=True):
            child.kill()
        info.process.kill()
        assert info.task is not None
        await info.task
        return run_id

    run_id = asyncio.run(launch_and_kill())
    try:
        status = status_of_run(run_id, launched=runner.get_status(run_id))
    finally:
        (project / "release").write_text("go")  # the orphaned test process can finish
    assert status is not None
    assert (status.status, status.outcome, status.message) == ("ended", Outcome.ABORTED, None)
    assert status.ended_at is not None


def _launcher_saw(returncode: int) -> RunStatus:
    runner = TestRunner()
    run_id = str(uuid.uuid4())
    info = RunInfo(run_id, LaunchRequest(), Path("."), Path("."))
    info.status, info.returncode = "ended", returncode
    info.outcome = _outcome_of_exit(returncode)
    runner.runs[run_id] = info
    status = runner.get_status(run_id)
    assert status is not None
    return status


@pytest.mark.parametrize(
    ("returncode", "outcome"),
    [
        (0, None),
        (1, Outcome.FAILED),
        (2, Outcome.ABORTED),
        (5, Outcome.ABORTED),
        (-9, Outcome.ABORTED),
    ],
)
def test_what_a_process_exit_says_of_its_run(returncode: int, outcome: Outcome | None) -> None:
    """pytest exits 1 when the unit failed: that is not a run that broke."""
    assert _launcher_saw(returncode).outcome is outcome


def test_active_runs_speak_the_status_vocabulary_with_unit_and_station(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Y218 (122): ``/api/active`` and the live UI read a run as status, outcome, message and
    start and end, the way ``/runs/{id}/status`` does, plus the unit and station."""
    runner = TestRunner()
    running = RunInfo(
        "r-1",
        LaunchRequest(uut_serial_number="SN-1", station_definition="bench"),
        Path("."),
        Path("."),
    )
    died = RunInfo("r-2", LaunchRequest(), Path("."), Path("."))
    died.status, died.outcome = "ended", _outcome_of_exit(-9)
    runner.runs = {"r-1": running, "r-2": died}
    monkeypatch.setattr("testerkit.api.app.get_runner", lambda: runner)

    body = _client().get("/api/active").json()

    assert body["count"] == 2
    first, second = body["active_runs"]
    assert (first["status"], first["outcome"], first["ended_at"]) == ("running", None, None)
    assert (first["uut_serial_number"], first["station_definition"]) == ("SN-1", "bench")
    assert first["started_at"] and "message" in first and "progress_pct" in first
    assert (second["status"], second["outcome"]) == ("ended", "aborted")


def test_an_exit_that_only_says_tests_failed_does_not_override_the_log(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The run's own end, with its real outcome, is about to be recorded: the log still reading
    running wins over a launcher that saw exit code 1; one that saw the process die does not."""
    log = _Log(_run_events())
    monkeypatch.setattr("testerkit.api.run_status.EventStore.get_shared", lambda _dir=None: log)
    run_id = str(uuid.uuid4())
    tests_failed = status_of_run(run_id, launched=_launcher_saw(1))
    assert tests_failed is not None and tests_failed.status == "running"
    died = status_of_run(run_id, launched=_launcher_saw(-9))
    assert died is not None and (died.status, died.outcome) == ("ended", Outcome.ABORTED)
    assert died.started_at == tests_failed.started_at, "the run's own start, not the launch's"


# Steps that run more than once, a session closed under a run, and the cost of a poll, with the
# event log replaced by a list of events.


class _Log:
    """A project's events, as ``EventStore.events`` gives them."""

    def __init__(self, events: list[dict[str, Any]]) -> None:
        self.events_by_type = events
        self.queries: list[dict[str, Any]] = []

    def events(self, **kwargs: Any) -> list[dict[str, Any]]:
        self.queries.append(kwargs)
        wanted = kwargs.get("event_type")
        return [e for e in self.events_by_type if e["event_type"] == wanted]


def _run_events(*more: dict[str, Any]) -> list[dict[str, Any]]:
    session = str(uuid.uuid4())
    return [
        {
            "event_type": "run.started",
            "occurred_at": "2026-12-07T10:00:00+00:00",
            "session_id": session,
        },
        {"event_type": "test.steps_discovered", "items": [{}, {}]},
        *more,
    ]


def _step(kind: str, name: str, *, outer: int | None = None, retry: int = 0) -> dict[str, Any]:
    return {
        "event_type": f"test.step_{kind}",
        "step_name": name,
        "step_path": name,
        "vector_outer_index": outer,
        "retry": retry,
    }


def _status_from(monkeypatch: pytest.MonkeyPatch, events: list[dict[str, Any]]) -> RunStatus:
    log = _Log(events)
    monkeypatch.setattr("testerkit.api.run_status.EventStore.get_shared", lambda _dir=None: log)
    status = run_status(str(uuid.uuid4()))
    assert status is not None
    assert all(q.get("flush") is False and q.get("event_type") for q in log.queries)
    return status


def test_a_step_run_again_under_a_sweep_is_the_step_in_flight(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    status = _status_from(
        monkeypatch,
        _run_events(
            _step("started", "sweep_step", outer=0),
            _step("ended", "sweep_step", outer=0),
            _step("started", "sweep_step", outer=1),
        ),
    )
    assert (status.status, status.current_step) == ("running", "sweep_step")
    assert status.progress_pct == 50, "one planned step of two has ended once, not twice"


def test_a_retried_step_is_the_step_in_flight(monkeypatch: pytest.MonkeyPatch) -> None:
    status = _status_from(
        monkeypatch,
        _run_events(
            _step("started", "flaky"),
            _step("ended", "flaky"),
            _step("started", "flaky", retry=1),
            _step("started", "other"),
            _step("ended", "other"),
        ),
    )
    assert status.current_step == "flaky"


def test_a_run_that_ended_errored_carries_its_message(monkeypatch: pytest.MonkeyPatch) -> None:
    """The run's own message (a crash outside any step, an operator Stop) comes through as
    recorded."""
    status = _status_from(
        monkeypatch,
        _run_events(
            _step("started", "test_a"),
            {
                "event_type": "run.ended",
                "occurred_at": "2026-12-07T10:05:00+00:00",
                "outcome": "errored",
                "message": "instrument at R2 could not connect: no route to host",
            },
        ),
    )
    assert (status.status, status.outcome) == ("ended", Outcome.ERRORED)
    assert status.message == "instrument at R2 could not connect: no route to host"
    assert status.progress_pct == 100


def test_a_session_closed_under_a_run_that_never_ended_reads_ended_aborted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    status = _status_from(
        monkeypatch,
        _run_events(
            _step("started", "test_a"),
            {
                "event_type": "session.ended",
                "occurred_at": "2026-12-07T10:30:00+00:00",
                "reason": "abandoned",
            },
        ),
    )
    assert (status.status, status.outcome) == ("ended", Outcome.ABORTED)
    assert status.message is None, "the runs table holds none for a swept run"
    assert status.current_step == "test_a"
