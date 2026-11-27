"""``StepsQuery`` surfaces a step's ``step_type`` and ``step_target``."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from testerkit.analysis.steps_query import StepsQuery
from testerkit.data.backends._event_accumulator import EventAccumulator
from testerkit.data.backends.parquet import materialize_run_to_parquet
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.events import MeasurementRecorded, RunStarted, StepEnded, StepStarted
from testerkit.data.run_store import RunStore

_T0 = datetime(2026, 11, 26, 12, 0, 0, tzinfo=UTC)


def _record_run() -> str:
    acc = EventAccumulator()
    run_id, session_id = uuid4(), uuid4()
    acc.on_event(
        RunStarted(
            session_id=session_id,
            run_id=run_id,
            occurred_at=_T0,
            station_definition="STA-ST-1",
            station_hostname="bench-st",
            uut_serial_number=f"SN-ST-{run_id}",
            uut_part_number="PN-ST-1",
            part_definition="PART-ST-1",
            test_phase="production",
        )
    )
    step = {
        "session_id": session_id,
        "run_id": run_id,
        "step_name": "test_rail",
        "step_index": 0,
        "step_path": "test_rail",
        "step_type": "test",
        "step_target": "tests/test_rail.py::test_rail",
    }
    acc.on_event(StepStarted(**step))
    acc.on_event(
        MeasurementRecorded(
            **step,
            measurement_name="vout",
            value=3.3,
            unit="V",
            outcome="passed",
        )
    )
    acc.on_event(StepEnded(**step, outcome="passed"))
    path = materialize_run_to_parquet(
        acc, resolve_data_dir() / "runs" / "test-steps-query", outcome="passed"
    )
    assert path is not None
    notifier = RunStore()
    try:
        notifier.notify_new_run(path)
    finally:
        notifier.close()
    return str(run_id)


def test_steps_query_reads_back_step_type_and_target() -> None:
    run_id = _record_run()
    with StepsQuery() as q:
        (row,) = q.list_for_run(run_id)
    assert row.step_type == "test"
    assert row.step_target == "tests/test_rail.py::test_rail"
