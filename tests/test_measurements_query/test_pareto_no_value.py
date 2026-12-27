"""The Pareto lists failures without a value for the grouped column; it never drops them.

Runs go through the canonical runs daemon, isolated by a unique lot.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from testerkit.analysis.runs_query import RunsQuery
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.run_store import RunStore
from tests.test_read_models import _Meas, _synthetic_run


@pytest.fixture(scope="module")
def mixed_lot() -> str:
    """Three failed runs of one lot: one with a part number, two without."""
    lot = f"LOT-NOPART-{uuid4().hex[:8]}"
    runs_dir = resolve_data_dir() / "runs" / "test-pareto-no-value"
    for i, part in enumerate(["PN-HAS-A-PART", None, ""]):
        path, _ = _synthetic_run(
            Path("."),
            [_Meas(value=9.9, outcome="failed")],
            part=part,  # type: ignore[arg-type]
            lot=lot,
            started=datetime(2026, 4, 1 + i, 10, 0, tzinfo=UTC),
            output_dir=runs_dir,
            outcome="failed",
        )
        notifier = RunStore()
        try:
            notifier.notify_new_run(path)
        finally:
            notifier.close()
    return lot


@pytest.mark.parametrize(
    ("group_by", "expected"),
    [
        ("uut_part_number", {"(no part number)": 2, "PN-HAS-A-PART": 1}),
        ("station_hostname", {"bench-sum": 3}),
        ("operator_id", None),
        ("test_phase", {"production": 3}),
        ("fixture_definition", None),
    ],
)
def test_every_group_by_counts_every_failure(
    mixed_lot: str, group_by: str, expected: dict[str, int] | None
) -> None:
    with RunsQuery() as q:
        rows = q.pareto(group_by=group_by, lot=mixed_lot)
    assert sum(r["failed_count"] for r in rows) == 3
    if expected is not None:
        assert {r["bucket"]: r["failed_count"] for r in rows} == expected
