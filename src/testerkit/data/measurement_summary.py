"""The agent-sized summary of one measurement (docs/48 2026-12-13, MCP measurement surface,
decision D4): overall totals first, then the worst conditions (or the days), capped to a byte
budget inside this one function so every surface (MCP, HTTP, CLI, a cloud twin) answers alike.

Pure logic over the Query API's rows (cells, day rows, input-sets catalog), no store.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from datetime import date, timedelta
from typing import Literal, TypeVar

from pydantic import BaseModel, ConfigDict

from testerkit.data.input_value_match import describe_input_set
from testerkit.data.read_models import (
    InputSetCell,
    InputSetsCatalogRow,
    MeasurementDaySummaryRow,
    MeasurementIdentity,
    StatsPart,
    merge_stats,
)

# D4: the view answer is at most about this many bytes of JSON; more items than fit are left
# for the next page (`next_offset`), never cut mid-item.
SUMMARY_MAX_BYTES = 16_000
# D4: conditions per page, worst first.
CONDITIONS_PAGE_SIZE = 10
# D4: a per-day window longer than this many days is merged to weeks (Monday-start, as the
# `period="week"` summaries are), per input set and limit set.
WEEKLY_MERGE_OVER_DAYS = 120
# The bytes of the HTTP/MCP body around the result: ``{"data":`` and ``}``.
_WRAPPER_BYTES = len('{"data":}')
# D4: raw rows per page of the rows tool.
ROWS_PAGE_SIZE_DEFAULT = 50

_LimitKey = tuple[float | None, float | None, str | None]
_Summary = TypeVar("_Summary", bound="ConditionSummary")


class Stats(BaseModel):
    """Exact merged statistics (``std`` is the sample standard deviation)."""

    model_config = ConfigDict(extra="forbid")

    row_count: int
    n: int
    failed: int
    mean: float | None = None
    std: float | None = None
    vmin: float | None = None
    vmax: float | None = None


class ConditionSummary(Stats):
    """One condition: an input set and limit set, merged across part, station, phase,
    sequence, outcome and attempt."""

    input_set_code: str
    input_set: str
    limit_low: float | None = None
    limit_high: float | None = None
    limit_comparator: str | None = None
    unit: str | None = None
    margin: float | None = None


class DaySummary(ConditionSummary):
    """One condition on one station day, or (period ``week``) one Monday-start week."""

    period_start: date


class MeasurementViewResult(BaseModel):
    """The compact view answer: the resolved identity, the window, the totals over every
    matching input set, then one page of ``conditions`` (by ``condition``) or ``days`` (by
    ``day``). ``next_offset`` is set when more items remain."""

    model_config = ConfigDict(extra="forbid")

    identity: MeasurementIdentity
    by: Literal["condition", "day"]
    since: date
    until: date | None = None
    matched_input_sets: int
    totals: Stats
    period: Literal["day", "week"] | None = None
    total: int
    offset: int
    next_offset: int | None = None
    conditions: list[ConditionSummary] | None = None
    days: list[DaySummary] | None = None


def _part(row: InputSetCell | MeasurementDaySummaryRow) -> StatsPart:
    return StatsPart(
        row_count=row.row_count, n=row.n, mean=row.mean, m2=row.m2, vmin=row.vmin, vmax=row.vmax
    )


def _failed(rows: Sequence[InputSetCell | MeasurementDaySummaryRow]) -> int:
    return sum(r.row_count for r in rows if r.measurement_outcome == "failed")


def _std(part: StatsPart) -> float | None:
    if part.n < 2 or part.m2 is None:
        return None
    return math.sqrt(max(part.m2, 0.0) / (part.n - 1))


def _margin(low: float | None, high: float | None, part: StatsPart) -> float | None:
    gaps = []
    if low is not None and part.vmin is not None:
        gaps.append(part.vmin - low)
    if high is not None and part.vmax is not None:
        gaps.append(high - part.vmax)
    return min(gaps) if gaps else None


def _stats(rows: Sequence[InputSetCell | MeasurementDaySummaryRow]) -> Stats:
    merged = merge_stats([_part(r) for r in rows])
    return Stats(
        row_count=merged.row_count,
        n=merged.n,
        failed=_failed(rows),
        mean=merged.mean,
        std=_std(merged),
        vmin=merged.vmin,
        vmax=merged.vmax,
    )


def _condition(
    model: type[_Summary],
    code: str,
    limits: _LimitKey,
    rows: Sequence[InputSetCell | MeasurementDaySummaryRow],
    labels: dict[str, str],
    **extra: date,
) -> _Summary:
    """``rows`` merged into one ``model`` (a condition, or a day with ``period_start``)."""
    merged = merge_stats([_part(r) for r in rows])
    return model(
        row_count=merged.row_count,
        n=merged.n,
        failed=_failed(rows),
        mean=merged.mean,
        std=_std(merged),
        vmin=merged.vmin,
        vmax=merged.vmax,
        input_set_code=code,
        input_set=labels.get(code, code),
        limit_low=limits[0],
        limit_high=limits[1],
        limit_comparator=limits[2],
        unit=next((r.measurement_unit for r in rows if r.measurement_unit), None),
        margin=_margin(limits[0], limits[1], merged),
        **extra,
    )


def _limits(row: InputSetCell | MeasurementDaySummaryRow) -> _LimitKey:
    return (row.limit_low, row.limit_high, row.limit_comparator)


def input_set_labels(sets: Sequence[InputSetsCatalogRow]) -> dict[str, str]:
    """``{input_set_code: "load=1 A, vin=5 V"}`` for the catalog rows."""
    return {row.input_set_code: describe_input_set(row) for row in sets}


def condition_summaries(
    cells: Sequence[InputSetCell], labels: dict[str, str]
) -> list[ConditionSummary]:
    """The cells merged per input set and limit set, the worst first: most failed
    measurements, then the smallest margin to a limit (none last), then the code."""
    groups: dict[tuple[str, _LimitKey], list[InputSetCell]] = {}
    for cell in cells:
        groups.setdefault((cell.input_set_code, _limits(cell)), []).append(cell)
    found = [_condition(ConditionSummary, c, lim, rs, labels) for (c, lim), rs in groups.items()]
    return sorted(
        found,
        key=lambda s: (
            -s.failed,
            s.margin is None,
            s.margin if s.margin is not None else 0.0,
            s.input_set_code,
        ),
    )


def week_start(day: date) -> date:
    """The Monday of ``day``'s week."""
    return day - timedelta(days=day.weekday())


def day_period(
    since: date, until: date | None, days: Sequence[MeasurementDaySummaryRow]
) -> Literal["day", "week"]:
    """``week`` when the requested window, ``since`` to ``until``, is more than
    :data:`WEEKLY_MERGE_OVER_DAYS` days. A window with no ``until`` runs to the last day with
    data. Not the span of the data: 90 days of data in a 200-day window stay a weekly answer."""
    end = until if until is not None else max((d.day for d in days), default=since)
    return "week" if (end - since).days + 1 > WEEKLY_MERGE_OVER_DAYS else "day"


def day_summaries(
    days: Sequence[MeasurementDaySummaryRow],
    labels: dict[str, str],
    period: Literal["day", "week"],
) -> list[DaySummary]:
    """The day rows merged per period, input set and limit set, oldest first."""
    groups: dict[tuple[date, str, _LimitKey], list[MeasurementDaySummaryRow]] = {}
    for row in days:
        start = week_start(row.day) if period == "week" else row.day
        groups.setdefault((start, row.input_set_code, _limits(row)), []).append(row)
    return [
        _condition(DaySummary, code, lim, rows, labels, period_start=start)
        for (start, code, lim), rows in sorted(groups.items(), key=_day_order)
    ]


def _day_order(item: tuple[tuple[date, str, _LimitKey], object]) -> tuple:
    (start, code, (low, high, comparator)), _ = item
    return (start, code, low is None, low or 0.0, high is None, high or 0.0, comparator or "")


def body_bytes(result: MeasurementViewResult) -> int:
    """The UTF-8 bytes of the response body that carries ``result``: ``{"data": ...}`` with
    no unset fields, as HTTP sends it and MCP sends it as ``structuredContent`` and text."""
    return len(result.model_dump_json(exclude_none=True).encode()) + _WRAPPER_BYTES


def fit_to_budget(
    make: Callable[[int], MeasurementViewResult], available: int
) -> MeasurementViewResult:
    """The result holding as many of the ``available`` page items as fit
    :data:`SUMMARY_MAX_BYTES` of body (:func:`body_bytes`), found by bisection. One item is
    always kept, even when that one alone is over the budget."""
    whole = make(available)
    if body_bytes(whole) <= SUMMARY_MAX_BYTES or available <= 1:
        return whole
    low, high = 1, available - 1
    while low < high:
        middle = (low + high + 1) // 2
        if body_bytes(make(middle)) <= SUMMARY_MAX_BYTES:
            low = middle
        else:
            high = middle - 1
    return make(low)


def summarize_conditions(
    identity: MeasurementIdentity,
    cells: Sequence[InputSetCell],
    sets: Sequence[InputSetsCatalogRow],
    *,
    since: date,
    until: date | None,
    matched_input_sets: int,
    offset: int = 0,
    top: int = CONDITIONS_PAGE_SIZE,
) -> MeasurementViewResult:
    """Totals over every cell, then conditions ``offset`` .. ``offset + top`` (worst first),
    cut to the byte budget."""
    conditions = condition_summaries(cells, input_set_labels(sets))
    page = conditions[offset : offset + top]

    def make(count: int) -> MeasurementViewResult:
        end = offset + count
        return MeasurementViewResult(
            identity=identity,
            by="condition",
            since=since,
            until=until,
            matched_input_sets=matched_input_sets,
            totals=_stats(cells),
            total=len(conditions),
            offset=offset,
            next_offset=end if end < len(conditions) else None,
            conditions=page[:count],
        )

    return fit_to_budget(make, len(page))


def summarize_days(
    identity: MeasurementIdentity,
    days: Sequence[MeasurementDaySummaryRow],
    sets: Sequence[InputSetsCatalogRow],
    *,
    since: date,
    until: date | None,
    matched_input_sets: int,
    offset: int = 0,
) -> MeasurementViewResult:
    """Totals over every day row, then the per-period rows from ``offset`` (oldest first),
    merged to weeks over :data:`WEEKLY_MERGE_OVER_DAYS` days and cut to the byte budget."""
    period = day_period(since, until, days)
    rows = day_summaries(days, input_set_labels(sets), period)
    page = rows[offset:]

    def make(count: int) -> MeasurementViewResult:
        end = offset + count
        return MeasurementViewResult(
            identity=identity,
            by="day",
            since=since,
            until=until,
            matched_input_sets=matched_input_sets,
            totals=_stats(days),
            period=period,
            total=len(rows),
            offset=offset,
            next_offset=end if end < len(rows) else None,
            days=page[:count],
        )

    return fit_to_budget(make, len(page))
