"""``TesterKitClient`` results-API outcome propagation.

The catch-all results API (``TesterKitClient`` / ``RunBuilder``) must stamp
step and run outcomes for the common ``step.measure()`` path the same way
the explicit ``step.vector()`` path does. A passing default-vector step
used to end ``outcome=None`` (``StepBuilder._finish`` only propagated
``FAILED``), which excluded it from step counts and broke yield/RTY/DPMO
for any non-pytest writer (LabVIEW/TestStand/custom).
"""

from __future__ import annotations

import json
import socket
import time

import psutil
import pytest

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
