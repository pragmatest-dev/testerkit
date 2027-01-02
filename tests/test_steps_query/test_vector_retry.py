"""Regression: an in-body vector retry must not break step/vector reads.

A vector retried inside a step (same ``vector_index``, ``retry`` 0 then 1)
re-records the same input names. The inputs join must key on the vector's own
``vector_retry`` or the per-vector input MAP gets duplicate keys and the
query fails with "Map keys must be unique".
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from testerkit.analysis.steps_query import StepsQuery
from testerkit.data.backends._event_accumulator import EventAccumulator
from testerkit.data.backends.parquet import materialize_run_to_parquet
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.events import (
    MeasurementRecorded,
    RunStarted,
    StepEnded,
    StepStarted,
    VectorEnded,
    VectorStarted,
)
from testerkit.data.run_store import RunStore

_T0 = datetime(2026, 9, 26, 12, 0, 0, tzinfo=UTC)


def _record_retried_vector_run() -> str:
    acc = EventAccumulator()
    run_id, session_id = uuid4(), uuid4()
    acc.on_event(
        RunStarted(
            session_id=session_id,
            run_id=run_id,
            occurred_at=_T0,
            station_definition="STA-VR-1",
            station_hostname="bench-vr",
            station_name="Vector Retry Bench",
            uut_serial_number=f"SN-VR-{run_id}",
            uut_part_number="PN-VR-1",
            part_definition="PART-VR-1",
            part_name="Vector Retry Widget",
            test_phase="production",
        )
    )
    step = {
        "session_id": session_id,
        "run_id": run_id,
        "step_name": "settle",
        "step_index": 0,
        "step_path": "retry/settle",
    }
    acc.on_event(StepStarted(**step))
    for retry, vin, outcome, value in ((0, 3.3, "failed", 0.9), (1, 5.0, "passed", 0.1)):
        acc.on_event(VectorStarted(**step, vector_index=0, vector_retry=retry, inputs={"vin": vin}))
        acc.on_event(
            MeasurementRecorded(
                **step,
                vector_index=0,
                vector_retry=retry,
                measurement_name="ripple",
                value=value,
                unit="V",
                outcome=outcome,
            )
        )
        acc.on_event(
            VectorEnded(
                **step, vector_index=0, vector_retry=retry, outcome=outcome, inputs={"vin": vin}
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


class TestInBodyVectorRetry:
    def test_vectors_keep_each_attempts_inputs(self):
        run_id = _record_retried_vector_run()
        with StepsQuery() as q:
            rows = sorted(q.list_vectors_for_run(run_id), key=lambda r: r.vector_retry or 0)
        assert [(r.vector_index, r.vector_retry) for r in rows] == [(0, 0), (0, 1)]
        assert [r.inputs["vin"] for r in rows] == [3.3, 5.0]

    def test_step_list_does_not_raise(self):
        run_id = _record_retried_vector_run()
        with StepsQuery() as q:
            rows = q.list_for_run(run_id)
        assert len(rows) == 1
        assert rows[0].vector_retry is None
