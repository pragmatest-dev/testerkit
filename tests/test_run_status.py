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
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.analysis.runs_query import RunRow, RunsQuery
from testerkit.api.app import create_api_router
from testerkit.api.models import LaunchRequest, RunStatus
from testerkit.api.run_status import run_status, status_of_run
from testerkit.api.runner import RunInfo, TestRunner, _launch_ended_message, _usage_error_in
from testerkit.data._flight_errors import FlightTransientError
from testerkit.data._session_members import any_running, recorded_members
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.data.models import Outcome
from testerkit.data.run_store import RunStore
from testerkit.mcp import tools as mcp_tools
from testerkit.mcp.tools import run_status_tool, steps_tool
from testerkit.models.data_options import resolve_orphan_timeout
from testerkit.ui.shared.services import get_launch_sites
from tests.polling import wait_until
from tests.test_execution.test_sequence_run import INI

_CONFTEST = "import testerkit.execution._git as git\ngit.commit_problems = lambda *a, **k: []\n"
_GATED = textwrap.dedent(
    """
    import time
    from pathlib import Path

    import pytest

    @pytest.mark.testerkit_sweeps([{"temp": [25, 85]}])
    class TestTemp:
        def test_first(self, temp, measure):
            measure("volts", float(temp))

    def test_second(context):
        deadline = time.monotonic() + 60
        while not Path("release").exists() and time.monotonic() < deadline:
            time.sleep(0.05)

    def test_third(context):
        pytest.skip("no load fitted")
    """
)
# Killed right after a failed reading, the moment the file `read` appears.
_FAILS_AND_HANGS = textwrap.dedent(
    """
    import time
    from pathlib import Path

    def test_first(verify):
        try:
            verify("early", 9, limit={"high": 1})
        except AssertionError:
            pass
        Path("read").write_text("")
        time.sleep(60)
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
    (path / "testerkit.yaml").write_text("name: demo\nphases:\n  production:\n")
    (path / "conftest.py").write_text(_CONFTEST)
    (path / "test_x.py").write_text(source)
    return path


def _with_default_sequence(path: Path) -> Path:
    (path / "testerkit.yaml").write_text(
        "name: demo\ndefault_sequence: rail\nphases:\n  production:\n"
    )
    (path / "sequences").mkdir()
    (path / "sequences" / "rail.yaml").write_text(
        "steps:\n  - {name: unit, test: 'test_x.py::test_unit_fails'}\n"
    )
    return path


def _start(path: Path) -> _Project:
    run_id = str(uuid.uuid4())
    env = {**os.environ, "_TESTERKIT_RUN_ID": run_id, "_TESTERKIT_SESSION_ID": run_id}
    env.pop("TESTERKIT_USE_AUTO_ANSWERS", None)
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "pytest",
            "--test-phase=production",
            f"--uut-serial-number=SN-{uuid.uuid4().hex[:10]}",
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
        "failed": _start(_with_default_sequence(_project(root, "failed", _UUT_FAILS))),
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


def _steps_of(run_id: str, route: str, **query: Any) -> dict[str, Any]:
    answer = _client().get(f"/api/runs/{run_id}{route}", params=query)
    assert answer.status_code == 200, answer.text
    return answer.json()


def _the_steps_in_progress(run_id: str) -> None:
    """Finished steps only, unless ``include_incomplete`` asks for the rest (Y235): the running
    step has started and not ended, the waiting one has neither time and no outcome."""

    def seen(answer: dict[str, Any]) -> list[tuple[str, bool, bool]]:
        rows = [row.get("step", row) for row in answer.get("steps") or answer["tree"]]
        return [
            (row["step_name"], bool(row["started_at"]), bool(row["ended_at"]))
            for row in rows
            if row["step_name"] != "test_first"
        ]

    ended = [("TestTemp", True, True)]
    every = [*ended, ("test_second", True, False), ("test_third", False, False)]
    for route in ("/steps", "/steps/tree", ""):
        for include, expected in ((False, ended), (True, every)):
            answer = _steps_of(run_id, route, include_incomplete=include)
            assert seen(answer) == expected, (route, include)
            if route:
                action = "tree" if route.endswith("tree") else "list"
                over_mcp = steps_tool(run_id, action, include_incomplete=include)
            else:
                project = str(Path.cwd())  # the project whose data folder the run is saved in
                over_mcp = mcp_tools.testerkit_tool(
                    "get", "run", run_id, project=project, include_incomplete=include
                )
            assert over_mcp == answer, (route, include)
    assert _steps_of(run_id, "/steps", include_incomplete=True)["steps"][-1]["outcome"] is None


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
    _the_steps_in_progress(held.run_id)
    (held.path / "release").write_text("go")
    done = _ended(held.run_id)
    # The step that did not run says why, and each pass of the class has its own reading.
    view = wait_until(
        lambda: (v := _steps_of(held.run_id, "")) and v["steps"][-1]["message"] and v,
        timeout=30,
        what="the last step to be stored",
    )
    assert "no load fitted" in view["steps"][-1]["message"]
    first = [s["measurements"] for s in view["steps"] if s["step_name"] == "test_first"]
    assert [[m["measurement_value"] for m in readings] for readings in first] == [[25.0], [85.0]]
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


def test_a_run_reports_the_sequence_its_caller_did_not_name(runs: dict[str, _Project]) -> None:
    assert _ended(runs["failed"].run_id).sequence_id == "rail"  # the project's default
    assert _ended(runs["errored"].run_id).sequence_id is None  # a plain run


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


def _swept(run_id: str) -> dict[str, Any] | None:
    """The ``run.ended`` the runs daemon's orphan sweep wrote for the run (a run that died
    wrote none itself), from the event log."""
    ended = EventStore.get_shared().events(run_id=uuid.UUID(run_id), event_type="run.ended")
    return ended[-1] if ended else None


def _aborted_row(run_id: str) -> RunRow | None:
    row = RunsQuery().get(run_id)
    return row if row is not None and row.outcome == "aborted" else None


def test_a_killed_run_is_ended_aborted_by_the_runs_daemons_orphan_sweep(tmp_path: Path) -> None:
    """A real run, a real SIGKILL right after a failed reading, the real runs daemon: the
    sweep's own ``run.ended`` event and the runs table both say ``aborted``, run_status reads the
    same, and the reading is in the run. The killed process's session member lock reads held
    while it lives and free once it is gone."""
    held = _start(_project(tmp_path, "swept", _FAILS_AND_HANGS))
    try:
        wait_until((held.path / "read").exists, timeout=90, what="the failed reading")
        # The run's session id is its run id here (``_start``).
        members = recorded_members(resolve_data_dir() / "events")[held.run_id]
        running_before = any_running(members)
        held.proc.kill()
        held.proc.wait()
        running_after = any_running(members)
        wait_until(
            lambda: _swept(held.run_id),
            timeout=resolve_orphan_timeout() + 60,
            what="the runs daemon's orphan sweep to end the dead run",
        )
        row = wait_until(
            lambda: _aborted_row(held.run_id),
            timeout=30,
            what="the runs table to hold the swept run as aborted",
        )
        status = run_status(held.run_id)
        over_http = _client().get(f"/api/runs/{held.run_id}/status").json()
    finally:
        held.proc.kill()
        held.proc.communicate()
    readings = RunStore().get_measurements(held.run_id)
    assert [(m["measurement_name"], m["measurement_outcome"]) for m in readings] == [
        ("early", "failed")
    ]
    assert (running_before, running_after) == (True, False)
    assert row.outcome == "aborted"
    assert status is not None and (status.status, status.outcome) == ("ended", Outcome.ABORTED)
    assert status.message is None
    assert over_http == run_status_tool(held.run_id)
    assert status_of_run(held.run_id, launched=None) == status


_PASSES = "def test_ok(context):\n    pass\n"


def _launch(project: Path, request: LaunchRequest) -> tuple[TestRunner, str, dict[str, Any]]:
    """Launch a real run through the runner and wait for its process: the runner, the run id
    and the launch stream's ``complete`` event."""
    runner = TestRunner()

    async def go() -> tuple[str, dict[str, Any]]:
        run_id = (await runner.start(request, project)).run_id
        task = runner.runs[run_id].task
        assert task is not None
        await task
        events = [event async for event in runner.stream(run_id)]
        return run_id, events[-1]

    run_id, complete = asyncio.run(go())
    return runner, run_id, complete


def _active_entry(
    runner: TestRunner, run_id: str, monkeypatch: pytest.MonkeyPatch
) -> dict[str, Any]:
    monkeypatch.setattr("testerkit.api.app.get_runner", lambda: runner)
    monkeypatch.setattr("testerkit.mcp.tools.get_runner", lambda: runner)
    (entry,) = (
        e for e in _client().get("/api/active").json()["active_runs"] if e["run_id"] == run_id
    )
    return entry


@pytest.mark.parametrize(
    ("source", "outcome"), [(_PASSES, "done"), (_RUN_BREAKS, "errored"), (_UUT_FAILS, "failed")]
)
def test_a_launched_run_is_read_from_its_own_record_everywhere(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str, outcome: str
) -> None:
    """Y218 (123): a launched run's outcome is what the run recorded, never what its process's
    exit says (pytest exits 1 for a failed unit and for a run that broke alike, 0 for a run
    nothing judged): ``/api/runs/{id}/status``, ``/api/active`` and the launch stream agree."""
    project = _project(tmp_path, "launched", source)
    runner, run_id, complete = _launch(project, LaunchRequest(mock_instruments=True))
    entry = _active_entry(runner, run_id, monkeypatch)  # the app now serves this runner
    status = _client().get(f"/api/runs/{run_id}/status").json()
    assert status["outcome"] == outcome
    for field in ("status", "outcome", "message", "started_at", "ended_at", "progress_pct"):
        assert entry[field] == status[field], field
    assert (complete["status"], complete["outcome"], complete["message"]) == (
        "ended",
        outcome,
        status["message"],
    )


def test_a_launch_that_ended_before_a_run_started_has_no_outcome_and_says_why(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Y218 (123): a usage error (pytest exit 4) starts no run: ended, no outcome, a message."""
    project = _project(tmp_path, "usage", _PASSES)
    request = LaunchRequest(test_path="no_such_test.py", mock_instruments=True)
    runner, run_id, complete = _launch(project, request)
    status = runner.get_status(run_id)
    assert status is not None and status.message is not None
    expected = status.message
    assert expected.startswith("launch ended before a run started: ")
    assert "no_such_test.py" in expected
    entry = _active_entry(runner, run_id, monkeypatch)  # the app now serves this runner
    status = _client().get(f"/api/runs/{run_id}/status").json()
    assert (status["status"], status["outcome"], status["message"]) == ("ended", None, expected)
    assert (entry["status"], entry["outcome"], entry["message"]) == ("ended", None, expected)
    assert (complete["status"], complete["outcome"], complete["message"]) == (
        "ended",
        None,
        expected,
    )
    assert run_status_tool(run_id)["message"] == expected


_SITE_1_FAILS = (
    "import os\n\n"
    "def test_site():\n"
    "    assert os.environ.get('_TESTERKIT_SITE_INDEX') != '1', 'site 1 missed its limit'\n"
)


def test_a_multi_site_launch_reports_its_site_runs_rolled_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Y218 (131): the launch id is no run's id; its status is the stored site runs of its
    session rolled up: ended once all have, the most severe outcome, a per-site summary. The
    same answer on ``/api/active``, ``/api/runs/{id}/status``, the launch stream and the live
    page's sites table, and again from the stored runs with no launcher (a server restart)."""
    project = _project(tmp_path, "sites", _SITE_1_FAILS)
    (project / "fixture.yaml").write_text("sites:\n  - connections: {}\n  - connections: {}\n")
    (project / "station.yaml").write_text("name: Bench\ninstruments: {}\n")
    request = LaunchRequest(
        test_path="test_x.py",
        fixture_definition=str(project / "fixture.yaml"),
        station_definition=str(project / "station.yaml"),
        mock_instruments=True,
    )
    runner, run_id, complete = _launch(project, request)
    expected = ("ended", "failed", "2 sites: 1 passed, 1 failed")
    entry = _active_entry(runner, run_id, monkeypatch)
    status = _client().get(f"/api/runs/{run_id}/status").json()
    for answer in (status, entry, complete):
        assert (answer["status"], answer["outcome"], answer["message"]) == expected
    assert "before a run started" not in str(status)
    assert [s.outcome for s in get_launch_sites(run_id)] == ["passed", "failed"]
    restarted = status_of_run(run_id, launched=None)
    assert restarted is not None
    assert (restarted.status, restarted.outcome, restarted.message) == expected


def test_a_launch_rolls_up_running_while_any_site_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    from testerkit.api import run_status as module

    def row(ended: bool, outcome: str | None) -> RunRow:
        return RunRow(
            run_id=str(uuid.uuid4()),
            started_at=datetime(2026, 1, 1, tzinfo=UTC),
            ended_at=datetime(2026, 1, 1, 0, 1, tzinfo=UTC) if ended else None,
            outcome=outcome,
            sequence_id="rail",
        )

    class _Rows:
        def __init__(self, *_: Any, **__: Any) -> None: ...
        def __enter__(self) -> _Rows:
            return self

        def __exit__(self, *_: object) -> None: ...
        def get(self, *_: Any) -> None:
            return None

        def list_for_session(self, *_: Any, **__: Any) -> list[RunRow]:
            return rows

    monkeypatch.setattr(module, "RunsQuery", _Rows)
    rows = [row(True, "passed"), row(False, None), row(True, "errored")]
    status = module.launch_status("launch")
    assert status is not None
    assert (status.status, status.outcome, status.ended_at) == ("running", None, None)
    assert status.sequence_id == "rail"
    rows[1] = row(True, "failed")
    status = module.launch_status("launch")
    assert status is not None
    assert (status.status, status.outcome, status.message) == (
        "ended",
        Outcome.ERRORED,
        "3 sites: 1 passed, 1 failed, 1 errored",
    )
    assert status.sequence_id == "rail"
    # A launcher whose process is still alive holds the launch running (a site may not have
    # started its run yet).
    launch_id = str(uuid.uuid4())
    alive = RunStatus(run_id=launch_id, status="running")
    held = module.status_of_run(launch_id, launched=alive)
    assert held is not None and (held.status, held.outcome) == ("running", None)
    assert held.sequence_id == "rail"


@pytest.mark.parametrize(
    ("returncode", "message"),
    [
        (0, "launch ended before a run started: pytest exit 0 (ok)"),
        (1, "launch ended before a run started: pytest exit 1 (tests failed)"),
        (4, "launch ended before a run started: pytest exit 4 (usage error)"),
        (5, "launch ended before a run started: pytest exit 5 (no tests collected)"),
        (-9, "launch ended before a run started: killed by signal 9"),
        (77, "launch ended before a run started: pytest exit 77"),
    ],
)
def test_the_reason_a_launch_ended_without_a_run_names_the_exit(
    returncode: int, message: str
) -> None:
    assert _launch_ended_message(returncode) == message


def test_a_process_exit_never_overrides_the_runs_own_record(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Y218 (123): a log that still reads running wins over a launcher whose process ended,
    whatever its exit code was: the run records its own end, or the runs daemon's sweep does."""
    log = _Log(_run_events())
    monkeypatch.setattr("testerkit.api.run_status.EventStore.get_shared", lambda _dir=None: log)
    run_id = str(uuid.uuid4())
    for returncode in (1, -9):
        info = RunInfo(run_id, LaunchRequest(), Path("."), Path("."))
        info.status, info.message = "ended", _launch_ended_message(returncode)
        runner = TestRunner()
        runner.runs[run_id] = info
        status = status_of_run(run_id, launched=runner.get_status(run_id))
        assert status is not None
        assert (status.status, status.outcome, status.message) == ("running", None, None)


def _ended_launch(runner: TestRunner) -> RunInfo:
    info = RunInfo(str(uuid.uuid4()), LaunchRequest(), Path("."), Path("."))
    info.status, info.returncode = "ended", -9
    runner.runs[info.run_id] = info
    return info


def test_the_launch_stream_completes_only_when_the_run_has_ended(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A process that died before its run recorded an end reads running until the runs
    daemon's sweep ends it: the stream keeps reporting progress, never ``complete`` on it."""
    runner = TestRunner()
    info = _ended_launch(runner)
    answers = [
        RunStatus(run_id=info.run_id, status="running"),
        RunStatus(run_id=info.run_id, status="running"),
        RunStatus(run_id=info.run_id, status="ended", outcome=Outcome.ABORTED),
    ]
    monkeypatch.setattr("testerkit.api.runner.status_of_run", lambda *a, **k: answers.pop(0))
    monkeypatch.setattr("testerkit.api.runner._STREAM_POLL_SECONDS", 0.01)

    async def collect() -> list[dict[str, Any]]:
        return [event async for event in runner.stream(info.run_id)]

    events = asyncio.run(collect())
    assert [e["type"] for e in events] == ["progress", "progress", "complete"]
    assert events[-1]["status"] == "ended" and events[-1]["outcome"] == "aborted"


def test_active_runs_ask_the_log_only_about_runs_not_ended_and_survive_a_failing_store(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``/api/active`` costs nothing for an ended run (its record is kept), and one run whose
    record cannot be read does not fail the others."""
    runner = TestRunner()
    done, broken = _ended_launch(runner), _ended_launch(runner)
    asked: list[str] = []

    def fake(run_id: str, **_: Any) -> RunStatus:
        asked.append(run_id)
        if run_id == broken.run_id:
            raise FlightTransientError("the events daemon is down")
        return RunStatus(run_id=run_id, status="ended", outcome=Outcome.PASSED)

    monkeypatch.setattr("testerkit.api.runner.status_of_run", fake)
    by_id: dict[str, Any] = {}
    for _ in range(3):
        by_id = {r.run_id: r for r in runner.list_active()}
    assert by_id[done.run_id].outcome is Outcome.PASSED
    assert by_id[broken.run_id].outcome is None  # what the launcher knows
    # The log could not say whether runs exist: no claim that the launch ended before one did.
    message = by_id[broken.run_id].message or ""
    assert "could not be read" in message and "before a run started" not in message
    assert asked.count(done.run_id) == 1
    assert asked.count(broken.run_id) == 3


def test_the_runner_forgets_the_earliest_ended_launches() -> None:
    from testerkit.api import runner as module

    runner = TestRunner()
    for _ in range(module._KEEP_ENDED + 5):
        _ended_launch(runner)
    # A launch inserted first that ended LAST is kept; the earliest-ended are forgotten.
    latest = next(iter(runner.runs.values()))
    latest.ended_at = datetime(2030, 1, 1, tzinfo=UTC)
    for n, info in enumerate(list(runner.runs.values())[1:]):
        info.ended_at = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=n)
    forgotten = [i.run_id for i in list(runner.runs.values())[1:6]]
    runner._prune()
    assert len(runner.runs) == module._KEEP_ENDED
    assert latest.run_id in runner.runs and not set(forgotten) & set(runner.runs)


def test_the_launch_stream_stops_waiting_for_a_record_that_never_ends(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A runs daemon that never ends the run does not hold the stream open forever: it
    completes, saying the record had not ended."""
    runner = TestRunner()
    info = _ended_launch(runner)
    monkeypatch.setattr(
        "testerkit.api.runner.status_of_run",
        lambda *a, **k: RunStatus(run_id=info.run_id, status="running"),
    )
    monkeypatch.setattr("testerkit.api.runner._STREAM_POLL_SECONDS", 0.01)
    monkeypatch.setenv("TESTERKIT_RUN_ORPHAN_TIMEOUT_SECONDS", "0")
    monkeypatch.setattr("testerkit.api.runner._STREAM_RECORD_WAIT_MARGIN_SECONDS", 0.05)

    async def collect() -> list[dict[str, Any]]:
        return [event async for event in runner.stream(info.run_id)]

    events = asyncio.run(collect())
    assert events[-1]["type"] == "complete" and events[-1]["status"] == "running"
    assert "had not ended" in events[-1]["message"] and events[-1]["outcome"] is None
    # ... and says what to do next
    assert "orphan sweep" in events[-1]["message"] and "testerkit runs" in events[-1]["message"]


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


def test_a_runs_end_and_start_are_read_by_their_own_clocks_not_the_order_they_arrived(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The orphan sweep's end and the run's own can reach the log in either order: the run
    ended when the latest end says, and started when the earliest start says."""
    events = _run_events(
        {"event_type": "run.ended", "occurred_at": "2026-12-07T10:05:00+00:00", "outcome": "done"},
        {
            "event_type": "run.ended",
            "occurred_at": "2026-12-07T10:01:00+00:00",
            "outcome": "aborted",
        },
    )
    events.append(
        {
            "event_type": "run.started",
            "occurred_at": "2026-12-07T09:59:00+00:00",
            "session_id": events[0]["session_id"],
        }
    )
    status = _status_from(monkeypatch, events)
    assert status.ended_at == datetime(2026, 12, 7, 10, 5, tzinfo=UTC)
    assert status.started_at == datetime(2026, 12, 7, 9, 59, tzinfo=UTC)
    assert status.outcome is Outcome.DONE


def test_a_refused_launch_says_why() -> None:
    output = [
        "collecting ... ERROR: required_inputs.humidity: asks for a number",
        "  Fix: give a number",
        "",
    ]
    assert _usage_error_in(4, output) == (
        "launch ended before a run started: required_inputs.humidity: asks for a number "
        "Fix: give a number"
    )
    assert _usage_error_in(1, output) is None
    painted = ["\x1b[31mERROR: asks for a number\x1b[0m"]  # FORCE_COLOR=1
    assert _usage_error_in(4, painted) == "launch ended before a run started: asks for a number"
    usage = [  # an unknown option in `addopts`
        "ERROR: usage: pytest [options] [file_or_dir] [...]",
        "pytest: error: unrecognized arguments: --bogus",
        "  inifile: pyproject.toml",
    ]
    assert _usage_error_in(4, usage) == (
        "launch ended before a run started: error: unrecognized arguments: --bogus"
    )
    assert _usage_error_in(4, ["collected 0 items"]) is None
