"""Regression: steps with NULL ``step_path`` repeating an output name must not break reads.

A producer that records steps without a ``step_path`` (distinct ``step_index``
only) puts the same output name on several records. The steps/vectors io join
must tolerate the repeated name (last value wins) instead of failing with
"Map keys must be unique".
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from testerkit.analysis.steps_query import StepsQuery
from testerkit.data.backends._event_accumulator import EventAccumulator
from testerkit.data.backends.parquet import materialize_run_to_parquet
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.events import RunStarted, StepEnded, StepStarted
from testerkit.data.run_store import RunStore

_T0 = datetime(2026, 9, 26, 12, 0, 0, tzinfo=UTC)


def _record_pathless_run() -> str:
    acc = EventAccumulator()
    run_id, session_id = uuid4(), uuid4()
    acc.on_event(
        RunStarted(
            session_id=session_id,
            run_id=run_id,
            occurred_at=_T0,
            station_definition="STA-RO-1",
            station_hostname="bench-ro",
            station_name="Repeated Output Bench",
            uut_serial_number=f"SN-RO-{run_id}",
            uut_part_number="PN-RO-1",
            part_definition="PART-RO-1",
            part_name="Repeated Output Widget",
            test_phase="production",
        )
    )
    for index in (0, 1):
        step = {
            "session_id": session_id,
            "run_id": run_id,
            "step_name": f"pathless_{index}",
            "step_index": index,
            "step_path": "",
        }
        acc.on_event(StepStarted(**step))
        acc.on_event(StepEnded(**step, outcome="passed", outputs={"reading": float(index)}))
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


class TestRepeatedOutputNames:
    def test_pathless_steps_list_without_raising(self):
        run_id = _record_pathless_run()
        with StepsQuery() as q:
            rows = sorted(q.list_for_run(run_id), key=lambda r: r.step_index or 0)
        assert [r.step_index for r in rows] == [0, 1]
        assert all("reading" in r.outputs for r in rows)
