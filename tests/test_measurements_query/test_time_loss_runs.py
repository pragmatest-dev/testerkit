"""Time loss counts every run that has ended, also one without a reading (Y229, #133)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.run_store import RunStore
from tests.test_read_models import _Meas, _synthetic_run


def test_an_errored_run_without_a_reading_is_lost_time() -> None:
    part = f"PN-LOSS-{uuid4().hex[:8]}"
    store = RunStore()
    try:
        for day, outcome, readings in ((1, "passed", [_Meas(value=1.0)]), (2, "errored", [])):
            path, _ = _synthetic_run(
                Path("."),
                readings,
                part=part,
                started=datetime(2026, 1, day, 12, tzinfo=UTC),
                outcome=outcome,
                output_dir=resolve_data_dir() / "runs" / "test-time-loss",
            )
            store.notify_new_run(path)
    finally:
        store.close()

    with MeasurementsQuery() as q:
        passed, errored = q.time_loss(uut_part_number=part)
        [alone] = q.time_loss(uut_part_number=part, since="2026-01-02", until="2026-01-02")
    assert str(passed.period) == "2026-01-01" and passed.error_time_seconds is None
    assert errored.total_time_seconds and errored.error_time_seconds == errored.total_time_seconds
    assert alone == errored
