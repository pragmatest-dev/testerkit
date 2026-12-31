"""Shared fixtures for data exporter/subscriber tests."""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from testerkit.data import _runs_duckdb_daemon as daemon
from testerkit.data import retention
from testerkit.data._run_refusals import RefusalReason
from testerkit.data.models import UUT, Measurement, Outcome, TestRun, TestStep, TestVector


@pytest.fixture(autouse=True)
def _prune_reads_the_index_here(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """``data prune`` asks the runs service which runs were refused, and a test starts none for
    its own folder: the same ingest runs in this process instead."""

    def read_here(data_dir: Path) -> dict[Path, RefusalReason]:
        index_path = tmp_path_factory.mktemp("prune_index") / "runs.duckdb"
        return _refused_read_here(data_dir, index_path)

    monkeypatch.setattr(retention, "_refused_in_index", read_here)


def _refused_read_here(data_dir: Path, index_path: Path) -> dict[Path, RefusalReason]:
    runs_dir = (data_dir / "runs").resolve()
    conn, _fresh = daemon._open_index(index_path)
    try:
        daemon._create_inflight_tables(conn)
        daemon._create_views(conn)
        daemon._ingest_parquet_files(conn, runs_dir, threading.Lock(), None)
        rows = conn.execute(
            "SELECT path, reason FROM _ingested WHERE status = 'quarantined' AND reason <> ?",
            [str(RefusalReason.NOT_SAVED)],
        ).fetchall()
    finally:
        conn.close()
    return {Path(path): RefusalReason(reason) for path, reason in rows}


@pytest.fixture
def realistic_test_run() -> TestRun:
    """A realistic TestRun exercising all comparator types and edge cases.

    Structure:
      - 3 steps: PASS (2 vectors), FAIL (1 vector), SKIP (empty vectors)
      - All 10 comparator types spread across measurements
      - value=None measurement (error case)
      - Nested step_path ("power/output/voltage")
      - UUT with all fields, instrument_records
    """
    return TestRun(
        run_id=uuid4(),
        started_at=datetime(2026, 3, 4, 10, 0, 0, tzinfo=UTC),
        ended_at=datetime(2026, 3, 4, 10, 5, 0, tzinfo=UTC),
        uut=UUT(
            uut_serial_number="UUT-001",
            uut_part_number="PN-200",
            uut_revision="B",
            uut_lot_number="LOT-42",
        ),
        station_definition="station_alpha",
        station_name="Alpha Bench",
        station_location="Lab 3",
        part_definition="PROD-100",
        part_name="Widget Pro",
        part_revision="2.1",
        fixture_definition="FIX-007",
        test_phase="qualification",
        project_name="seq_power_validation",
        operator_id="OP-42",
        operator_name="Jane Doe",
        git_commit="abc1234",
        outcome=Outcome.FAILED,
        steps=[
            # Step 0: PASS with 2 vectors, nested path, instrument arrays
            TestStep(
                name="voltage_check",
                step_path="power/output/voltage",
                description="Output voltage under load",
                started_at=datetime(2026, 3, 4, 10, 0, 0, tzinfo=UTC),
                ended_at=datetime(2026, 3, 4, 10, 1, 0, tzinfo=UTC),
                outcome=Outcome.PASSED,
                instrument_records=[
                    {
                        "role": "DMM_01",
                        "definition": None,
                        "driver": "Keysight34465A",
                        "resource_name": "TCPIP::10.0.0.1",
                        "protocol": None,
                        "manufacturer": None,
                        "model": None,
                        "serial_number": None,
                        "firmware": None,
                        "cal_due": None,
                        "cal_last": None,
                        "cal_certificate": None,
                        "cal_lab": None,
                        "mocked": False,
                    },
                    {
                        "role": "PSU_01",
                        "definition": None,
                        "driver": "KeysightE36312A",
                        "resource_name": "TCPIP::10.0.0.2",
                        "protocol": None,
                        "manufacturer": None,
                        "model": None,
                        "serial_number": None,
                        "firmware": None,
                        "cal_due": None,
                        "cal_last": None,
                        "cal_certificate": None,
                        "cal_lab": None,
                        "mocked": False,
                    },
                ],
                vectors=[
                    TestVector(
                        index=0,
                        retry=0,
                        params={"vin": 5.0, "load": 100.0},
                        observations={"temp_ambient": 24.8},
                        outcome=Outcome.PASSED,
                        started_at=datetime(2026, 3, 4, 10, 0, 0, tzinfo=UTC),
                        ended_at=datetime(2026, 3, 4, 10, 0, 30, tzinfo=UTC),
                        measurements=[
                            Measurement(
                                name="vout",
                                value=3.30,
                                unit="V",
                                limit_low=3.0,
                                limit_high=3.6,
                                limit_comparator="GELE",
                                outcome=Outcome.PASSED,
                                uut_pin="VOUT",
                                instrument_role="DMM_01",
                                characteristic="SPEC-001",
                            ),
                            Measurement(
                                name="iout",
                                value=0.50,
                                unit="A",
                                limit_low=0.0,
                                limit_high=1.0,
                                limit_comparator="GELT",
                                outcome=Outcome.PASSED,
                                characteristic="SPEC-002",
                            ),
                            Measurement(
                                name="vout_exclusive",
                                value=3.31,
                                unit="V",
                                limit_low=3.0,
                                limit_high=3.6,
                                limit_comparator="GTLT",
                                outcome=Outcome.PASSED,
                            ),
                            Measurement(
                                name="vout_gt_low",
                                value=3.31,
                                unit="V",
                                limit_low=3.0,
                                limit_high=3.6,
                                limit_comparator="GTLE",
                                outcome=Outcome.PASSED,
                            ),
                        ],
                    ),
                    TestVector(
                        index=1,
                        retry=0,
                        params={"vin": 12.0, "load": 200.0},
                        observations={"temp_ambient": 25.1},
                        outcome=Outcome.PASSED,
                        started_at=datetime(2026, 3, 4, 10, 0, 30, tzinfo=UTC),
                        ended_at=datetime(2026, 3, 4, 10, 1, 0, tzinfo=UTC),
                        measurements=[
                            Measurement(
                                name="vout",
                                value=3.29,
                                unit="V",
                                limit_low=3.0,
                                limit_high=3.6,
                                limit_comparator="GELE",
                                outcome=Outcome.PASSED,
                            ),
                            Measurement(
                                name="vref_eq",
                                value=1.25,
                                unit="V",
                                limit_nominal=1.25,
                                limit_comparator="EQ",
                                outcome=Outcome.PASSED,
                            ),
                        ],
                    ),
                ],
            ),
            # Step 1: FAIL with 1 vector
            TestStep(
                name="current_limit",
                step_path="power/protection",
                description="Over-current protection test",
                started_at=datetime(2026, 3, 4, 10, 1, 0, tzinfo=UTC),
                ended_at=datetime(2026, 3, 4, 10, 2, 0, tzinfo=UTC),
                outcome=Outcome.FAILED,
                vectors=[
                    TestVector(
                        index=0,
                        retry=0,
                        params={"vin": 5.0},
                        outcome=Outcome.FAILED,
                        started_at=datetime(2026, 3, 4, 10, 1, 0, tzinfo=UTC),
                        ended_at=datetime(2026, 3, 4, 10, 2, 0, tzinfo=UTC),
                        measurements=[
                            Measurement(
                                name="ilimit",
                                value=2.5,
                                unit="A",
                                limit_high=2.0,
                                limit_comparator="LE",
                                outcome=Outcome.FAILED,
                            ),
                            Measurement(
                                name="threshold_ne",
                                value=0.0,
                                unit="V",
                                limit_nominal=0.0,
                                limit_comparator="NE",
                                outcome=Outcome.FAILED,
                            ),
                            Measurement(
                                name="dropout_lt",
                                value=0.3,
                                unit="V",
                                limit_high=0.5,
                                limit_comparator="LT",
                                outcome=Outcome.PASSED,
                            ),
                            Measurement(
                                name="bias_ge",
                                value=1.0,
                                unit="mA",
                                limit_low=0.5,
                                limit_comparator="GE",
                                outcome=Outcome.PASSED,
                            ),
                            Measurement(
                                name="leakage_gt",
                                value=0.01,
                                unit="uA",
                                limit_low=0.001,
                                limit_comparator="GT",
                                outcome=Outcome.PASSED,
                            ),
                            # value=None → ERROR case
                            Measurement(
                                name="broken_sensor",
                                value=None,
                                unit="V",
                                limit_low=0.0,
                                limit_high=5.0,
                                limit_comparator="GELE",
                                outcome=Outcome.ERRORED,
                            ),
                        ],
                    ),
                ],
            ),
            # Step 2: SKIP with empty vectors
            TestStep(
                name="thermal_shutdown",
                step_path="power/protection/thermal",
                description="Thermal protection (skipped)",
                started_at=datetime(2026, 3, 4, 10, 2, 0, tzinfo=UTC),
                ended_at=datetime(2026, 3, 4, 10, 2, 0, tzinfo=UTC),
                outcome=Outcome.SKIPPED,
                vectors=[],
            ),
        ],
    )


def _replay_events(
    test_run: TestRun,
    subscriber: Any,
    run_inputs: dict[str, Any] | None = None,
    run_outputs: dict[str, Any] | None = None,
) -> None:
    """Replay a TestRun as the event sequence a real run produces.

    *run_inputs* / *run_outputs* are the run's own recorded values, carried on ``RunEnded``.

    Generates: RunStarted → StepStarted → MeasurementRecorded* →
    StepEnded → ... → RunEnded, feeding each to subscriber.on_event().
    """
    from testerkit.data.events import (
        MeasurementRecorded,
        RunEnded,
        RunStarted,
        StepEnded,
        StepStarted,
    )

    session_id = test_run.session_id
    run_id = test_run.run_id

    # RunStarted
    subscriber.on_event(
        RunStarted(
            session_id=session_id,
            run_id=run_id,
            occurred_at=test_run.started_at,
            station_definition=test_run.station_definition,
            station_name=test_run.station_name,
            station_location=test_run.station_location,
            uut_serial_number=test_run.uut.uut_serial_number,
            uut_part_number=test_run.uut.uut_part_number,
            uut_revision=test_run.uut.uut_revision,
            uut_lot_number=test_run.uut.uut_lot_number,
            part_definition=test_run.part_definition,
            part_name=test_run.part_name,
            part_revision=test_run.part_revision,
            operator_id=test_run.operator_id,
            operator_name=test_run.operator_name,
            fixture_definition=test_run.fixture_definition,
            project_name=test_run.project_name,
            test_phase=test_run.test_phase,
            run_rehearsal=test_run.run_rehearsal,
            git_commit=test_run.git_commit,
        )
    )

    # Steps
    for step_idx, step in enumerate(test_run.steps):
        subscriber.on_event(
            StepStarted(
                session_id=session_id,
                run_id=run_id,
                occurred_at=step.started_at,
                step_name=step.name,
                step_index=step_idx,
                step_path=step.step_path,
                description=step.description,
                step_type=step.step_type,
                step_target=step.step_target,
            )
        )

        for vector in step.vectors:
            for meas in vector.measurements:
                subscriber.on_event(
                    MeasurementRecorded(
                        session_id=session_id,
                        run_id=run_id,
                        step_name=step.name,
                        step_index=step_idx,
                        step_path=step.step_path,
                        vector_index=vector.index,
                        retry=vector.retry,
                        measurement_name=meas.name,
                        value=meas.value,
                        unit=meas.unit,
                        outcome=str(meas.outcome) if meas.outcome else None,
                        limit_low=meas.limit_low,
                        limit_high=meas.limit_high,
                        limit_nominal=meas.limit_nominal,
                        limit_comparator=meas.limit_comparator,
                        characteristic=meas.characteristic,
                        spec_ref=meas.spec_ref,
                        uut_pin=meas.uut_pin,
                        instrument_role=meas.instrument_role,
                        instrument_channel=meas.instrument_channel,
                        fixture_connection=meas.fixture_connection,
                        inputs=vector.params,
                        outputs=vector.observations,
                    )
                )

        subscriber.on_event(
            StepEnded(
                session_id=session_id,
                run_id=run_id,
                occurred_at=step.ended_at or step.started_at,
                step_name=step.name,
                step_index=step_idx,
                step_path=step.step_path,
                outcome=str(step.outcome),
            )
        )

    # RunEnded
    subscriber.on_event(
        RunEnded(
            session_id=session_id,
            run_id=run_id,
            outcome=str(test_run.outcome),
            inputs=run_inputs or {},
            outputs=run_outputs or {},
        )
    )


@pytest.fixture
def replay_events() -> Callable[[TestRun, Any], None]:
    """Return the event replay function for subscriber tests."""
    return _replay_events
