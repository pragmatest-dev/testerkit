"""The agent-sized measurement summary (docs/48 2026-12-13, decision D4): pure logic."""

from __future__ import annotations

import json
from datetime import date, timedelta

from testerkit.data.measurement_summary import (
    CONDITIONS_PAGE_SIZE,
    SUMMARY_MAX_BYTES,
    WEEKLY_MERGE_OVER_DAYS,
    summarize_conditions,
    summarize_days,
    week_start,
)
from testerkit.data.read_models import (
    InputSetCell,
    InputSetsCatalogRow,
    MeasurementDaySummaryRow,
    MeasurementIdentity,
)

IDENTITY = MeasurementIdentity(step_path="s", measurement_name="m")
SINCE = date(2026, 1, 1)


def _set(code: str, vin: float) -> InputSetsCatalogRow:
    entry = {"name": "vin", "value_type": "scalar:float", "value_double": vin, "unit": "V"}
    return InputSetsCatalogRow(
        step_path="s", measurement_name="m", input_set_code=code, input_set=json.dumps([entry])
    )


def _cell(code: str, outcome: str = "passed", rows: int = 4, **kw) -> InputSetCell:
    base = dict(
        input_set_code=code,
        attempt="final",
        measurement_outcome=outcome,
        limit_low=0.0,
        limit_high=10.0,
        row_count=rows,
        n=rows,
        mean=5.0,
        m2=4.0,
        vmin=4.0,
        vmax=6.0,
    )
    return InputSetCell(**{**base, **kw})


def test_conditions_are_merged_and_worst_first() -> None:
    cells = [
        _cell("a"),
        _cell("a", uut_part_number="P2"),
        _cell("b", "failed", 2, vmax=9.5),
        _cell("c", vmax=7.0),
    ]
    sets = [_set("a", 1), _set("b", 2), _set("c", 3)]
    got = summarize_conditions(IDENTITY, cells, sets, since=SINCE, until=None, matched_input_sets=3)
    assert [c.input_set_code for c in (got.conditions or [])] == [
        "b",
        "c",
        "a",
    ]  # failed, then margin
    assert (got.conditions or [])[2].row_count == 8 and (got.conditions or [])[2].n == 8
    assert (got.conditions or [])[0].failed == 2
    assert (got.conditions or [])[0].input_set == "vin=2 V"
    assert got.totals.row_count == 14 and got.totals.failed == 2
    assert got.total == 3 and got.next_offset is None


def test_a_page_is_ten_conditions_then_offset() -> None:
    cells = [_cell(f"c{i:02d}") for i in range(25)]
    sets = [_set(f"c{i:02d}", i) for i in range(25)]
    first = summarize_conditions(
        IDENTITY, cells, sets, since=SINCE, until=None, matched_input_sets=25
    )
    assert len(first.conditions or []) == CONDITIONS_PAGE_SIZE == 10
    assert first.next_offset == 10 and first.total == 25
    last = summarize_conditions(
        IDENTITY, cells, sets, since=SINCE, until=None, matched_input_sets=25, offset=20
    )
    assert len(last.conditions or []) == 5 and last.next_offset is None
    assert first.totals == last.totals  # the totals cover every condition, not the page


def test_limit_sets_stay_separate_conditions() -> None:
    cells = [_cell("a"), _cell("a", limit_high=20.0)]
    got = summarize_conditions(
        IDENTITY, cells, [_set("a", 1)], since=SINCE, until=None, matched_input_sets=1
    )
    assert len(got.conditions or []) == 2


def test_the_answer_is_capped_to_the_byte_budget() -> None:
    cells = [_cell(f"code{i:05d}") for i in range(300)]
    sets = [_set(f"code{i:05d}", i) for i in range(300)]
    got = summarize_conditions(
        IDENTITY, cells, sets, since=SINCE, until=None, matched_input_sets=300, top=300
    )
    assert len(got.model_dump_json(exclude_none=True)) <= SUMMARY_MAX_BYTES
    assert 1 <= len(got.conditions or []) < 300
    assert got.next_offset == len(got.conditions or [])


def _day(day: date, code: str = "a", n: int = 2, mean: float = 5.0) -> MeasurementDaySummaryRow:
    return MeasurementDaySummaryRow(
        day=day,
        input_set_code=code,
        attempt="final",
        limit_low=0.0,
        limit_high=10.0,
        row_count=n,
        n=n,
        mean=mean,
        m2=0.0,
        vmin=mean,
        vmax=mean,
    )


def test_short_windows_stay_daily() -> None:
    days = [_day(SINCE + timedelta(days=i)) for i in range(WEEKLY_MERGE_OVER_DAYS)]
    got = summarize_days(
        IDENTITY, days, [_set("a", 1)], since=SINCE, until=None, matched_input_sets=1
    )
    assert got.period == "day"
    assert got.total == WEEKLY_MERGE_OVER_DAYS


def test_long_windows_merge_to_exact_weeks_per_set_and_limit_set() -> None:
    days = [
        _day(SINCE + timedelta(days=i), mean=float(i)) for i in range(WEEKLY_MERGE_OVER_DAYS + 1)
    ]
    got = summarize_days(
        IDENTITY, days, [_set("a", 1)], since=SINCE, until=None, matched_input_sets=1
    )
    assert got.period == "week"
    assert all(d.period_start == week_start(d.period_start) for d in (got.days or []))
    first = (got.days or [])[
        0
    ]  # 2026-01-01 is a Thursday: Thu, Fri, Sat, Sun of the week of Dec 29
    assert first.period_start == date(2025, 12, 29)
    assert first.n == 8 and first.mean == (0 + 1 + 2 + 3) / 4
    assert got.totals.n == 2 * len(days)
