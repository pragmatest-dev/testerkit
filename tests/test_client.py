"""``TesterKitClient`` results-API outcome propagation.

The catch-all results API (``TesterKitClient`` / ``RunBuilder``) must stamp
step and run outcomes for the common ``step.measure()`` path the same way
the explicit ``step.vector()`` path does. A passing default-vector step
used to end ``outcome=None`` (``StepBuilder._finish`` only propagated
``FAILED``), which excluded it from step counts and broke yield/RTY/DPMO
for any non-pytest writer (LabVIEW/TestStand/custom).
"""

from __future__ import annotations

import asyncio
import json
import socket
import time
from datetime import UTC, datetime

import psutil
import pytest

from testerkit.analysis.runs_query import RunRow
from testerkit.cli.runs import _echo_runs_table
from testerkit.client import TesterKitClient
from testerkit.data.models import Outcome


def test_passing_measure_step_propagates_passed(tmp_path):
    client = TesterKitClient(data_dir=tmp_path)
    run = client.start_run(uut_serial="SN-PASS", station_definition="bench")
    with run.step("rail_check") as step:
        step.measure("vcc", 3.30, unit="V", low=3.0, high=3.6)
    tr = run.finish()

    assert tr.steps[0].outcome == Outcome.PASSED
    assert tr.outcome == Outcome.PASSED


def test_failing_measure_step_propagates_failed(tmp_path):
    client = TesterKitClient(data_dir=tmp_path)
    run = client.start_run(uut_serial="SN-FAIL", station_definition="bench")
    with run.step("rail_check") as step:
        step.measure("vcc", 9.99, unit="V", low=3.0, high=3.6)
    tr = run.finish()

    assert tr.steps[0].outcome == Outcome.FAILED
    assert tr.outcome == Outcome.FAILED


def test_no_value_with_a_limit_errors_the_step_and_the_run(tmp_path):
    client = TesterKitClient(data_dir=tmp_path)
    run = client.start_run(uut_serial="SN-EMPTY", station_definition="bench")
    with run.step("rail_check") as step:
        step.measure("vcc", None, unit="V", low=3.0, high=3.6)
    tr = run.finish()

    assert (tr.steps[0].outcome, tr.outcome) == (Outcome.ERRORED, Outcome.ERRORED)


@pytest.mark.parametrize(
    ("error", "outcome", "message"),
    [
        (
            RuntimeError("the meter stopped answering"),
            Outcome.ERRORED,
            "RuntimeError: the meter stopped answering",
        ),
        (AssertionError("no light"), Outcome.FAILED, "no light"),
    ],
)
def test_an_exception_in_a_step_is_recorded_on_it(tmp_path, error, outcome, message):
    run = TesterKitClient(data_dir=tmp_path).start_run("SN-BROKE", "bench")
    with pytest.raises(type(error)), run.step("rail") as step, step.vector(vin=5) as vector:
        vector.measure("vcc", 3.30, unit="V", low=3.0, high=3.6)
        raise error
    tr = run.finish()

    assert (tr.steps[0].outcome, tr.steps[0].message, tr.outcome) == (outcome, message, outcome)
    assert [(v.outcome, v.message) for v in tr.steps[0].vectors] == [(outcome, message)]


@pytest.mark.parametrize("error", [KeyboardInterrupt(), SystemExit(1)])
def test_a_step_left_by_a_stop_is_terminated(tmp_path, error):
    run = TesterKitClient(data_dir=tmp_path).start_run("SN-STOP", "bench")
    with pytest.raises(type(error)), run.step("rail") as step, step.vector(vin=5) as vector:
        vector.measure("vcc", 3.30, unit="V", low=3.0, high=3.6)
        raise error
    tr = run.finish()

    stopped = Outcome.TERMINATED
    assert (tr.outcome, tr.steps[0].outcome, tr.steps[0].vectors[0].outcome) == (stopped,) * 3


def _pytest_fail():
    pytest.fail("no light")


def _pytest_skip():
    pytest.skip("no load board")


def _cancelled():
    raise asyncio.CancelledError


@pytest.mark.parametrize(
    ("leave", "outcome", "message"),
    [
        (_pytest_fail, Outcome.ERRORED, "Failed: no light"),
        (_cancelled, Outcome.ERRORED, "CancelledError"),
        (_pytest_skip, Outcome.PASSED, "no load board"),
    ],
)
def test_what_leaves_a_step_is_recorded_as_pytest_records_it(tmp_path, leave, outcome, message):
    run = TesterKitClient(data_dir=tmp_path).start_run("SN-LEFT", "bench")
    with pytest.raises(BaseException), run.step("rail") as step:
        step.measure("vcc", 3.30, unit="V", low=3.0, high=3.6)
        leave()
    tr = run.finish()

    assert (tr.outcome, tr.steps[0].outcome, tr.steps[0].message) == (outcome, outcome, message)


def test_finish_inside_an_open_step_keeps_its_readings(tmp_path):
    run = TesterKitClient(data_dir=tmp_path).start_run("SN-OPEN", "bench")
    with run.step("rail") as step:
        step.measure("vcc", 9.0, unit="V", high=3.6)
        with step.vector(vin=5) as vector:
            vector.measure("vout", 3.3, unit="V", high=3.6)
            tr = run.finish()

    assert tr.outcome == Outcome.FAILED
    assert [(s.name, len(s.measurements), len(s.vectors)) for s in tr.steps] == [("rail", 1, 1)]


def test_a_step_keeps_the_first_reason_it_was_given(tmp_path):
    run = TesterKitClient(data_dir=tmp_path).start_run("SN-WHY", "bench")
    with pytest.raises(RuntimeError), run.step("rail") as step:
        step.fail("smoke seen")
        raise RuntimeError("supply tripped")
    tr = run.finish()

    assert (tr.steps[0].outcome, tr.steps[0].message) == (Outcome.ERRORED, "smoke seen")


@pytest.mark.parametrize("steps", [(), ("empty reading",), ("no reading",)])
def test_a_finished_run_without_a_judged_reading_is_done(tmp_path, steps):
    run = TesterKitClient(data_dir=tmp_path).start_run("SN-NONE", "bench")
    for name in steps:
        with run.step(name) as step:
            if name == "empty reading":
                step.measure("vcc", None)
    tr = run.finish()

    assert tr.outcome == Outcome.DONE
    assert [s.outcome for s in tr.steps] == [Outcome.DONE] * len(steps)


def test_a_run_that_ended_is_never_listed_as_running(capsys):
    """Also one saved without an outcome, as 0.7.3 saved a run with nothing judged."""
    now = datetime.now(UTC)
    _echo_runs_table([RunRow(run_id="abc", started_at=now, ended_at=now)], utc_mode=True)

    listed = capsys.readouterr().out
    assert "done" in listed and "RUNNING" not in listed


def test_start_run_stores_station_definition(tmp_path):
    client = TesterKitClient(data_dir=tmp_path)
    run = client.start_run(uut_serial="SN-DEF", station_definition="bench_7")
    assert run.finish().station_definition == "bench_7"


def test_start_run_rejects_station_id_naming_station_definition(tmp_path):
    client = TesterKitClient(data_dir=tmp_path)
    with pytest.raises(TypeError, match="station_definition"):
        client.start_run(uut_serial="SN-OLD", station_id="bench")  # pyright: ignore[reportCallIssue]


def test_finished_run_is_listed_while_the_runs_service_is_up(monkeypatch):
    from testerkit.data import run_store
    from testerkit.data.run_store import RunStore

    # What is checked is that the service is told, not how soon it answers: a full test run
    # keeps the shared service busy for longer than finish() waits.
    monkeypatch.setattr(run_store, "_ANNOUNCE_TIMEOUT_S", 60.0)
    with RunStore() as store:
        run = TesterKitClient().start_run(uut_serial="SN-LIVE", station_definition="bench_1")
        with run.step("s") as step:
            step.measure("v", 1.0)
        run.finish()
        assert store.find_run_file(str(run.id)) is not None
        assert store.get_run(str(run.id)) is not None


def test_a_runs_service_that_hangs_is_waited_for_briefly_and_left_alone(tmp_path, monkeypatch):
    from testerkit.data import run_store
    from testerkit.data.runs_duckdb_manager import RunsDuckDBManager

    # A service that takes the connection and never answers. Its state file names a process
    # that does not exist, so that nothing is harmed by one that tries to stop it, and it
    # is made to count as running.
    monkeypatch.setattr(run_store, "_ANNOUNCE_TIMEOUT_S", 0.2, raising=False)
    monkeypatch.setattr(RunsDuckDBManager, "running", lambda self: psutil.Process())
    with socket.socket() as silent:
        silent.bind(("127.0.0.1", 0))
        silent.listen()
        state = tmp_path / "runs" / "_runs_duckdb.json"
        state.parent.mkdir()
        written = json.dumps(
            {"pid": 4_000_000, "location": f"grpc://127.0.0.1:{silent.getsockname()[1]}"}
        )
        state.write_text(written)

        began = time.monotonic()
        with pytest.warns(UserWarning, match="running runs service was not told"):
            run_store.announce_run_file(tmp_path, tmp_path / "run.parquet")

        assert time.monotonic() - began < 5
        assert state.read_text() == written


def test_abort_saves_the_run_with_its_reason_and_what_was_still_open(tmp_path):
    client = TesterKitClient(data_dir=tmp_path)
    run = client.start_run(uut_serial="SN-ABORT", station_definition="bench")
    with run.step("rail_check") as step:
        step.measure("vcc", 3.30, unit="V", low=3.0, high=3.6)
    with run.step("sweep") as step:
        with step.vector(vin=5) as vector:
            vector.measure("vout", 9.0, unit="V", high=3.6)
            tr = run.abort("fixture opened")

    assert (tr.outcome, tr.message) == (Outcome.ABORTED, "fixture opened")
    assert [(s.name, s.outcome) for s in tr.steps] == [
        ("rail_check", Outcome.PASSED),
        ("sweep", Outcome.ABORTED),
    ]
    assert [(v.outcome, len(v.measurements)) for v in tr.steps[1].vectors] == [(Outcome.ABORTED, 1)]
    assert len(list(tmp_path.rglob("*.parquet"))) == 1
