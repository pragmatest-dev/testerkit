"""The ``lot`` filter of the metrics analytics.

Every analytics method of ``MeasurementsQuery`` and the Pareto by Part (``RunsQuery``) and by
Step (``StepsQuery``) match ``lot`` on ``uut_lot_number`` (one value or a list), and the
development rule runs under it. One uniquely named part holds failing runs of three lots:
LOT-A two production runs, LOT-B a production and a development run, LOT-C one development run.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.run_store import RunStore
from tests.test_read_models import _Meas, _synthetic_run

_RUNS = [
    ("LOT-A", "production"),
    ("LOT-A", "production"),
    ("LOT-B", "production"),
    ("LOT-B", "development"),
    ("LOT-C", "development"),
]


@pytest.fixture(scope="module")
def lot_part() -> str:
    name = f"TEST-LOT-{uuid4().hex[:8]}"
    runs_dir = resolve_data_dir() / "runs" / "test-lot-filter"
    for i, (lot, phase) in enumerate(_RUNS):
        path, _ = _synthetic_run(
            Path("."),
            [_Meas(value=9.9, outcome="failed")],
            part=name,
            started=datetime(2026, 1, 1 + i, 10, 0, tzinfo=UTC),
            phase=phase,
            outcome="failed",
            output_dir=runs_dir,
            lot=lot,
            profile="lot-a-profile" if lot == "LOT-A" else None,
        )
        notifier = RunStore()
        try:
            notifier.notify_new_run(path)
        finally:
            notifier.close()
    return name


def test_yield_overall_filters_by_lot(lot_part: str) -> None:
    with MeasurementsQuery() as q:
        lot_a = q.yield_overall(uut_part_number=lot_part, uut_lot_number="LOT-A")
        lot_b = q.yield_overall(uut_part_number=lot_part, uut_lot_number="LOT-B")
        both = q.yield_overall(uut_part_number=lot_part, uut_lot_number=["LOT-A", "LOT-B"])
        none = q.yield_overall(uut_part_number=lot_part, uut_lot_number="LOT-NONE")
        every = q.yield_overall(uut_part_number=lot_part)
    assert lot_a is not None and lot_a.total_runs == 2
    assert lot_b is not None and lot_b.total_runs == 1  # its development run is hidden
    assert both is not None and both.total_runs == 3
    assert none is None
    assert every is not None and every.total_runs == 3


def test_development_rule_runs_under_the_lot(lot_part: str) -> None:
    """LOT-C holds only development: shown under its lot, hidden without one."""
    with MeasurementsQuery() as q:
        overall = q.yield_overall(uut_part_number=lot_part, uut_lot_number="LOT-C")
        assert overall is not None and overall.total_runs == 1
        assert q.only_development_in_view(uut_part_number=lot_part, uut_lot_number="LOT-C")
        assert not q.development_hidden(uut_part_number=lot_part, uut_lot_number="LOT-C")
        assert q.development_hidden(uut_part_number=lot_part)
        assert q.development_hidden(uut_part_number=lot_part, uut_lot_number="LOT-B")


def test_every_analytics_method_honours_lot(lot_part: str) -> None:
    with MeasurementsQuery() as q:
        assert (
            sum(
                r.total_runs
                for r in q.yield_summary(uut_part_number=lot_part, uut_lot_number="LOT-A")
            )
            == 2
        )
        assert sum(r.total for r in q.trend(uut_part_number=lot_part, uut_lot_number="LOT-A")) == 2
        # Every run of the fixture is one unit, so ask for all of its readings.
        rows = q.ppk(
            uut_part_number=lot_part, uut_lot_number="LOT-A", min_samples=1, readings="all"
        )
        assert sum(r.n for r in rows) == 2
        assert (
            sum(r.total_count for r in q.pareto(uut_part_number=lot_part, uut_lot_number="LOT-A"))
            == 2
        )
        assert q.retest(uut_part_number=lot_part, uut_lot_number="LOT-A") != []
        assert q.time_loss(uut_part_number=lot_part, uut_lot_number="LOT-A") != []
        for rows in (
            q.yield_summary(uut_part_number=lot_part, uut_lot_number="LOT-NONE"),
            q.trend(uut_part_number=lot_part, uut_lot_number="LOT-NONE"),
            q.ppk(uut_part_number=lot_part, uut_lot_number="LOT-NONE", min_samples=1),
            q.pareto(uut_part_number=lot_part, uut_lot_number="LOT-NONE"),
            q.retest(uut_part_number=lot_part, uut_lot_number="LOT-NONE"),
            q.time_loss(uut_part_number=lot_part, uut_lot_number="LOT-NONE"),
        ):
            assert rows == []


@pytest.mark.parametrize("query_cls", [RunsQuery, StepsQuery])
def test_pareto_by_part_and_by_step_filter_by_lot(query_cls, lot_part: str) -> None:
    def totals(**kw) -> list[int]:
        with query_cls() as q:
            return [r["total"] for r in q.pareto(uut_part_number=lot_part, **kw)]

    assert totals(uut_lot_number="LOT-A") == [2]
    assert totals(uut_lot_number=["LOT-A", "LOT-B"]) == [3]
    assert totals(uut_lot_number="LOT-C") == [1]  # only development under the lot: shown
    assert totals(uut_lot_number="LOT-NONE") == []
    assert totals() == [3]
