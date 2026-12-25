"""End-to-end tests for ``GET /api/runs/{run_id}`` typed composition.

Covers the load_run_view contract: run-level metadata from RunsQuery,
step list from StepsQuery, measurements from ParquetBackend. The
critical case: a run with steps but zero measurements must still
render its run header and step list (the bug fixed by the typed
refactor).
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.api.app import create_api_router
from testerkit.api.schemas import InstrumentView, MeasurementView, RunView, StepView
from testerkit.data.backends._row_helpers import INSTRUMENT_STRUCT_FIELDS
from testerkit.data.backends.parquet import ParquetBackend
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.models import (
    UUT,
    Measurement,
    Outcome,
    TestRun,
    TestStep,
    TestVector,
)
from testerkit.data.read_models import MeasurementRow, RunRow, StepRow
from testerkit.data.run_store import RunStore

# Stored columns GET /api/runs/{run_id} leaves out on purpose. A new column belongs in the
# response or here.
_RUN_LEFT_OUT = {  # in `GET /api/runs`, except `duration_s` and where the run is stored
    *("config_hash", "duration_s", "env_fingerprint", "file_path", "fixture_manufacturer"),
    *("fixture_model", "fixture_serial_number", "git_branch", "git_commit", "git_remote"),
    *("machine_id", "num_measurements", "num_steps", "operator_id", "operator_name"),
    *("part_name", "part_revision", "project_name", "python_version", "site_index", "site_name"),
    *("station_hostname", "station_location", "station_manufacturer", "station_model"),
    *("station_name", "station_serial_number", "station_timezone", "station_utc_offset_minutes"),
    *("testerkit_version", "uut_identity_source", "uut_lot_number", "uut_revision"),
}
_STEP_LEFT_OUT = {  # in `/steps`; `run_outcome` is the run's own `outcome`
    *("markers", "measurement_count", "run_outcome", "step_target", "step_type"),
}
_READING_LEFT_OUT = {  # in `/measurements`; the `run_` and `step_` ones are on the parent
    *("index", "ordinal", "vector_outcome", "run_started_at", "run_ended_at"),
    *("step_outcome", "step_started_at", "step_ended_at"),
}


def test_every_stored_column_is_returned_or_left_out_on_purpose() -> None:
    run, step, reading = (set(row.model_fields) for row in (RunRow, StepRow, MeasurementRow))
    assert run - set(RunView.model_fields) == _RUN_LEFT_OUT
    # A step row repeats the run's columns, and a reading row both.
    assert step - run - set(StepView.model_fields) == _STEP_LEFT_OUT
    own = {"started_at", "ended_at", "duration_s", "outcome", "message"}  # named as the run's
    assert own <= set(StepView.model_fields)
    assert reading - run - step - set(MeasurementView.model_fields) == _READING_LEFT_OUT
    assert set(INSTRUMENT_STRUCT_FIELDS) == set(InstrumentView.model_fields)


def _make_run(*, run_id, steps):
    """Build a TestRun. ``steps`` is a list of (name, vectors_or_None) tuples."""
    return TestRun(
        id=run_id,
        started_at=datetime(2026, 5, 2, 12, 0, 0, tzinfo=UTC),
        ended_at=datetime(2026, 5, 2, 12, 1, 0, tzinfo=UTC),
        uut=UUT(serial="SN-001"),
        outcome=Outcome.PASSED,
        steps=[
            TestStep(name=name, outcome=Outcome.PASSED, vectors=vectors or [])
            for name, vectors in steps
        ],
    )


@pytest.fixture
def client_with_run_factory():
    """Factory that saves a run to canonical and returns ``(client, run_id)``.

    Per-test isolation is by uuid4 ``run_id``; the API queries by id
    via ``RunsQuery.get`` / ``StepsQuery.get`` so other tests' rows
    in the canonical store don't leak in.
    """
    results_root = resolve_data_dir()
    backend = ParquetBackend(data_dir=results_root)

    def make(test_run: TestRun):
        parquet_path = backend.save_test_run(test_run)
        # Canonical daemon needs to know about this parquet so the
        # API's typed queries find it; ``TESTERKIT_SKIP_DAEMON_NOTIFY``
        # blocks the auto-notify, so we trigger it directly.
        notifier = RunStore()
        try:
            notifier.notify_new_run(parquet_path)
        finally:
            notifier.close()
        app = FastAPI()
        app.include_router(create_api_router())
        return TestClient(app), str(test_run.id)

    return make


class TestMeasurementLessRun:
    """A run whose steps recorded no measurements (setup-only / all-skipped)."""

    def test_steps_list_the_instruments_they_used(self, client_with_run_factory):
        run = _make_run(run_id=uuid4(), steps=[("power_on", None), ("idle", None)])
        run.steps[0].instrument_records = [{"role": "dmm", "resource_name": "GPIB::16"}]
        client, run_id = client_with_run_factory(run)

        steps = client.get(f"/api/runs/{run_id}").json()["steps"]

        used = {s["step_name"]: [i["role"] for i in s["instruments"]] for s in steps}
        assert used == {"power_on": ["dmm"], "idle": []}

    def test_the_reports_read_a_runs_instruments_by_the_id_or_its_start(self):
        run = _make_run(run_id=uuid4(), steps=[("power_on", None)])
        records = [{"role": "dmm", "resource_name": "GPIB::16"}]
        path = ParquetBackend(data_dir=resolve_data_dir()).save_test_run(
            run, instrument_records=records
        )
        run_id = str(run.id)
        mistyped = run_id[:-1] + ("0" if run_id[-1] != "0" else "1")

        with RunStore() as store:
            store.notify_new_run(path)
            for given in (run_id, run_id[:12]):
                assert [i["role"] for i in store.get_instruments(given)] == ["dmm"]
            assert store.get_instruments(mistyped) == []

    def test_run_metadata_renders(self, client_with_run_factory):
        run = _make_run(
            run_id=uuid4(),
            steps=[("setup", None), ("teardown", None)],
        )
        client, run_id = client_with_run_factory(run)

        resp = client.get(f"/api/runs/{run_id}")
        assert resp.status_code == 200
        body = resp.json()

        assert body["run_id"].startswith(run_id[:8])
        assert body["uut_serial_number"] == "SN-001"
        assert body["outcome"] == "passed"
        assert body["started_at"] is not None

    def test_step_list_present(self, client_with_run_factory):
        run = _make_run(
            run_id=uuid4(),
            steps=[("setup", None), ("teardown", None)],
        )
        client, run_id = client_with_run_factory(run)

        body = client.get(f"/api/runs/{run_id}").json()
        step_names = [s["step_name"] for s in body["steps"]]
        assert step_names == ["setup", "teardown"]
        # Each step renders even though it has no measurements
        assert all(s["measurements"] == [] for s in body["steps"])


class TestMeasurementFullRun:
    """A run with measurements — measurements attach to their steps."""

    def test_nan_value_is_served_as_the_word(self, client_with_run_factory):
        nan = Measurement(name="vout", value=float("nan"), outcome=Outcome.FAILED)
        vector = TestVector(outcome=Outcome.FAILED, measurements=[nan])
        run = _make_run(run_id=uuid4(), steps=[("voltage_check", [vector])])
        client, run_id = client_with_run_factory(run)

        resp = client.get(f"/api/runs/{run_id}")

        assert resp.status_code == 200, resp.text
        [row] = resp.json()["steps"][0]["measurements"]
        assert row["measurement_value"] == "NaN"
        stored = ParquetBackend(data_dir=resolve_data_dir()).get_measurements(run_id)
        assert math.isnan(stored[0]["measurement_value"])

    def test_measurements_under_correct_step(self, client_with_run_factory):
        run = _make_run(
            run_id=uuid4(),
            steps=[
                (
                    "voltage_check",
                    [
                        TestVector(
                            outcome=Outcome.PASSED,
                            measurements=[
                                Measurement(
                                    name="vout",
                                    value=3.3,
                                    outcome=Outcome.PASSED,
                                ),
                            ],
                        ),
                    ],
                ),
                ("teardown", None),
            ],
        )
        client, run_id = client_with_run_factory(run)

        body = client.get(f"/api/runs/{run_id}").json()
        steps = {s["step_name"]: s for s in body["steps"]}
        assert "voltage_check" in steps
        assert "teardown" in steps
        assert len(steps["voltage_check"]["measurements"]) == 1
        assert steps["voltage_check"]["measurements"][0]["measurement_name"] == "vout"
        assert steps["teardown"]["measurements"] == []


class TestUnknownRun:
    def test_returns_404(self, client_with_run_factory):
        # Create an unrelated run so the daemon is alive
        run = _make_run(run_id=uuid4(), steps=[("step", None)])
        client, _ = client_with_run_factory(run)
        resp = client.get("/api/runs/does-not-exist-id")
        assert resp.status_code == 404
