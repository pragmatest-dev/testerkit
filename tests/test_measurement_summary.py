"""The agent-sized measurement summary (docs/48 2026-12-13, decision D4): pure logic."""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest

from testerkit.data.measurement_summary import (
    CONDITIONS_PAGE_SIZE,
    SUMMARY_MAX_BYTES,
    WEEKLY_MERGE_OVER_DAYS,
    body_bytes,
    condition_summaries,
    input_set_labels,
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


def _wire_bytes(result) -> int:
    """The bytes of the body HTTP sends: ``{"data": ...}``, compact JSON, UTF-8."""
    body = {"data": result.model_dump(mode="json", exclude_none=True)}
    return len(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode())


def _many(count: int, unit: str = "V"):
    codes = [f"code{i:05d}" for i in range(count)]
    cells = [_cell(c, measurement_unit=unit) for c in codes]
    sets = [_set(c, i) for i, c in enumerate(codes)]
    return cells, sets


def test_the_answer_is_capped_to_the_byte_budget() -> None:
    cells, sets = _many(300)
    got = summarize_conditions(
        IDENTITY, cells, sets, since=SINCE, until=None, matched_input_sets=300, top=300
    )
    assert _wire_bytes(got) <= SUMMARY_MAX_BYTES
    assert 1 <= len(got.conditions or []) < 300
    assert got.next_offset == len(got.conditions or [])


def test_the_cap_counts_utf8_bytes_of_the_wrapped_body_not_characters() -> None:
    # every label and unit is multi-byte: 2 bytes per character in UTF-8, one code point each
    cells, sets = _many(300, unit="\u03a9")
    unit = "\u00b5A"
    sets = [
        InputSetsCatalogRow(
            step_path="s",
            measurement_name="m",
            input_set_code=s.input_set_code,
            input_set=json.dumps(
                [
                    {
                        "name": "ch\u00e4rge",
                        "value_type": "scalar:float",
                        "value_double": i,
                        "unit": unit,
                    }
                ]
            ),
        )
        for i, s in enumerate(sets)
    ]
    got = summarize_conditions(
        IDENTITY, cells, sets, since=SINCE, until=None, matched_input_sets=300, top=300
    )
    wire = _wire_bytes(got)
    chars = len(
        json.dumps(
            {"data": got.model_dump(mode="json", exclude_none=True)},
            ensure_ascii=False,
            separators=(",", ":"),
        )
    )
    assert wire > chars  # the answer holds multi-byte characters
    assert wire <= SUMMARY_MAX_BYTES
    assert body_bytes(got) == wire  # the code measures exactly the body that is sent


def test_the_answer_holds_as_many_items_as_fit_and_one_more_would_not() -> None:
    cells, sets = _many(300)
    got = summarize_conditions(
        IDENTITY, cells, sets, since=SINCE, until=None, matched_input_sets=300, top=300
    )
    shown = len(got.conditions or [])
    assert SUMMARY_MAX_BYTES - _wire_bytes(got) < 400  # close to the limit, not far under it
    every = condition_summaries(cells, input_set_labels(sets))
    one_more = got.model_copy(update={"conditions": every[: shown + 1]})
    assert _wire_bytes(one_more) > SUMMARY_MAX_BYTES  # one more item would not fit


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
    until = SINCE + timedelta(days=WEEKLY_MERGE_OVER_DAYS - 1)  # exactly 120 days
    got = summarize_days(
        IDENTITY, days, [_set("a", 1)], since=SINCE, until=until, matched_input_sets=1
    )
    assert got.period == "day"
    assert got.total == WEEKLY_MERGE_OVER_DAYS


def test_the_period_follows_the_requested_window_not_the_span_of_the_data() -> None:
    days = [_day(SINCE + timedelta(days=i)) for i in range(10)]  # 10 days of data
    wide = SINCE + timedelta(days=WEEKLY_MERGE_OVER_DAYS)  # a 121-day window
    got = summarize_days(
        IDENTITY, days, [_set("a", 1)], since=SINCE, until=wide, matched_input_sets=1
    )
    assert got.period == "week"
    narrow = summarize_days(
        IDENTITY,
        [*days, _day(SINCE + timedelta(days=300))],  # data far out, but the window ends at day 9
        [_set("a", 1)],
        since=SINCE,
        until=SINCE + timedelta(days=9),
        matched_input_sets=1,
    )
    assert narrow.period == "day"


def _wide_days() -> list[MeasurementDaySummaryRow]:
    """Three days a week for 18 weeks, for two input sets and two limit sets of the first."""
    days = []
    for i in range(WEEKLY_MERGE_OVER_DAYS + 1):
        day = SINCE + timedelta(days=i)
        for code, high in (("a", 10.0), ("a", 20.0), ("b", 10.0)):
            row = _day(day, code, mean=float(i % 7), n=3)
            days.append(row.model_copy(update={"limit_high": high, "m2": float(i % 5)}))
    return days


def test_long_windows_merge_to_exact_weeks_per_set_and_limit_set() -> None:
    days = _wide_days()
    until = SINCE + timedelta(days=WEEKLY_MERGE_OVER_DAYS)
    got = summarize_days(
        IDENTITY,
        days,
        [_set("a", 1), _set("b", 2)],
        since=SINCE,
        until=until,
        matched_input_sets=2,
        offset=0,
    )
    assert got.period == "week"
    merged = got.days or []
    assert all(d.period_start == week_start(d.period_start) for d in merged)
    keys = {(d.input_set_code, d.limit_high) for d in merged}
    assert keys == {("a", 10.0), ("a", 20.0), ("b", 10.0)}  # separate per set and limit set
    # 2026-01-01 is a Thursday: Thu..Sun (4 days) fall in the week of Mon 2025-12-29
    first = next(d for d in merged if (d.input_set_code, d.limit_high) == ("a", 10.0))
    assert first.period_start == date(2025, 12, 29)
    week = [
        (d.n, d.mean or 0.0, d.m2 or 0.0)
        for d in days
        if d.input_set_code == "a" and d.limit_high == 10.0
    ][:4]
    assert first.n == 12 and first.row_count == 12
    assert first.mean == sum(mean for _, mean, _ in week) / 4
    # exact merge (parallel variance): within-day m2 plus the spread of the day means
    grand = first.mean or 0.0
    expected_m2 = sum(m2 + n * (mean - grand) ** 2 for n, mean, m2 in week)
    assert first.std == pytest.approx((expected_m2 / (first.n - 1)) ** 0.5)
    assert first.std is not None and first.std > 0
    assert got.totals.n == 3 * len(days)
