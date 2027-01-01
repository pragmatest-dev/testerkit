"""A run with no serial is a unit of its own in yield and retest, never one unit with the others."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.analysis.metrics import calculate_fpy
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.run_store import RunStore
from tests.test_read_models import _Meas, _synthetic_run


def test_runs_with_no_serial_are_separate_units() -> None:
    part = f"TEST-NOSN-{uuid4().hex[:8]}"
    store = RunStore()
    try:
        for hour, outcome in ((10, "failed"), (11, "passed")):
            path, _ = _synthetic_run(
                Path("."),
                [_Meas(value=9.9, outcome=outcome)],
                part=part,
                started=datetime(2026, 1, 1, hour, tzinfo=UTC),
                outcome=outcome,
                output_dir=resolve_data_dir() / "runs" / "test-no-serial",
                serial="",
            )
            store.notify_new_run(path)
    finally:
        store.close()

    with MeasurementsQuery() as q:
        overall = q.yield_overall(uut_part_number=part)
        [retest] = q.retest(uut_part_number=part)
        [summary] = q.yield_summary(uut_part_number=part)
    assert overall is not None
    assert (overall.unique_serials, overall.first_pass_total, overall.final_passed) == (2, 2, 1)
    assert (summary.unique_serials, summary.first_pass_passed, summary.final_passed) == (2, 1, 1)
    assert (retest.total_serials, retest.retested_count) == (2, 0)


def test_first_pass_yield_of_loose_rows_counts_each_run_with_no_serial() -> None:
    rows = [
        {"run_id": "a", "uut_serial_number": "", "run_outcome": "failed"},
        {"run_id": "b", "uut_serial_number": None, "run_outcome": "passed"},
    ]
    assert calculate_fpy(rows) == 0.5
