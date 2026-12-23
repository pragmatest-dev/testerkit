"""``TesterKitClient`` results-API outcome propagation.

The catch-all results API (``TesterKitClient`` / ``RunBuilder``) must stamp
step and run outcomes for the common ``step.measure()`` path the same way
the explicit ``step.vector()`` path does. A passing default-vector step
used to end ``outcome=None`` (``StepBuilder._finish`` only propagated
``FAILED``), which excluded it from step counts and broke yield/RTY/DPMO
for any non-pytest writer (LabVIEW/TestStand/custom).
"""

from __future__ import annotations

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


def test_start_run_stores_station_definition(tmp_path):
    client = TesterKitClient(data_dir=tmp_path)
    run = client.start_run(uut_serial="SN-DEF", station_definition="bench_7")
    assert run.finish().station_definition == "bench_7"


def test_start_run_rejects_station_id_naming_station_definition(tmp_path):
    client = TesterKitClient(data_dir=tmp_path)
    with pytest.raises(TypeError, match="station_definition"):
        client.start_run(uut_serial="SN-OLD", station_id="bench")  # pyright: ignore[reportCallIssue]


def test_finished_run_is_listed_while_the_runs_service_is_up():
    from testerkit.data.run_store import RunStore

    with RunStore() as store:
        run = TesterKitClient().start_run(uut_serial="SN-LIVE", station_definition="bench_1")
        with run.step("s") as step:
            step.measure("v", 1.0)
        run.finish()
        assert store.find_run_file(str(run.id)) is not None
        assert store.get_run(str(run.id)) is not None
