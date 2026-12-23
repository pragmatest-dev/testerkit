"""Failure history: why did a reading fail?

For one reading it gathers the earlier and later readings of the same measurement at the same
conditions, lists every cause still possible with the evidence for and against it, names a likely
cause only when the data supports one, and says which check to run next. Nothing here calls a
model.

"Outside" always means outside the control limits of units measured on benches other than the
bench the diagnosed reading was taken on. One diagnosis has one such set of limits, and every
reading in it is judged against that set.

:func:`diagnose_reading` is pure over rows already read; :func:`load_diagnosis` reads them through
the public query classes.
"""

from __future__ import annotations

import math
import statistics
import time
from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, TypeAdapter

from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.analysis.runs_query import RunRow, RunsQuery
from testerkit.api.schemas import load_run_view
from testerkit.data.measurement_text import conditions_text, limit_text, number_text
from testerkit.data.read_models import (
    InputSetValuesRequest,
    MeasurementIdentity,
    MeasurementRow,
)
from testerkit.store import scan_stations

Side = Literal["high", "low"]
CauseName = Literal["unit", "contact", "bench", "batch", "design", "limit_or_test"]
CauseStatus = Literal["possible", "likely", "less_likely"]

_EVERY_DAY = date(1970, 1, 1)
# Two-sided tail of the control limits: 99.73%, what 3 sigma covers.
_COVERAGE = 0.9973
_CAUSES: tuple[CauseName, ...] = ("unit", "contact", "bench", "batch", "design", "limit_or_test")


class ConditionedReading(BaseModel):
    """A stored reading with the conditions it was taken at."""

    input_set_code: str
    conditions: str
    row: MeasurementRow


class DiagnosisReading(BaseModel):
    """One reading in a history. ``outside`` is the side of the control limits it is on, or
    ``None`` when it is inside them or there are none."""

    run_id: str
    uut_serial_number: str | None = None
    run_started_at: datetime | None = None
    bench: str | None = None
    value: float | None = None
    unit: str | None = None
    outcome: str | None = None
    outside: Side | None = None


class SameRunReading(BaseModel):
    """This measurement at another condition of the same run."""

    conditions: str
    value: float | None = None
    unit: str | None = None
    outcome: str | None = None
    limit_low: float | None = None
    limit_high: float | None = None
    limit_nominal: float | None = None
    limit_comparator: str | None = None


class BenchHistory(BaseModel):
    """One bench's readings of other units, oldest first."""

    bench: str
    readings: list[DiagnosisReading]


class Population(BaseModel):
    """The other units measured at these conditions."""

    units: int
    failed: int


class ControlLimits(BaseModel):
    """Limits from the first reading of each other unit on the other benches."""

    low: float
    high: float
    units: int
    unit: str | None = None


class Cause(BaseModel):
    cause: CauseName
    status: CauseStatus
    evidence_for: list[str]
    evidence_against: list[str]


class NextCheck(BaseModel):
    check: str
    why: str


class ReadingDiagnosis(BaseModel):
    """One reading: what happened before and since, what may have caused it, what to check."""

    measurement_name: str
    step_path: str | None = None
    characteristic: str | None = None
    uut_pin: str | None = None
    conditions: str
    reading: DiagnosisReading
    limit_low: float | None = None
    limit_high: float | None = None
    limit_nominal: float | None = None
    limit_comparator: str | None = None
    summary: str
    unit_history: list[DiagnosisReading]
    benches: list[BenchHistory]
    population: Population
    same_run: list[SameRunReading]
    control_limits: ControlLimits | None = None
    causes: list[Cause]
    next_checks: list[NextCheck]


class Diagnosis(BaseModel):
    """The failure history of a run's readings. ``message`` says why there are none."""

    run_id: str
    uut_serial_number: str | None = None
    message: str | None = None
    readings: list[ReadingDiagnosis] = []
    text: str


# --------------------------------------------------------------------------- #
# Control limits                                                              #
# --------------------------------------------------------------------------- #


def _t_coverage(theta: float, df: int) -> float:
    """P(|T| < sqrt(df) * tan(theta)) for Student's t with a whole number of degrees of
    freedom, as the finite series (Abramowitz and Stegun 26.7.3 and 26.7.4)."""
    cos2 = math.cos(theta) ** 2
    odd = df % 2 == 1
    term = math.cos(theta) if odd else 1.0
    total = 0.0
    for k in range(2 if odd else 1, df, 2):
        total += term
        term *= cos2 * k / (k + 1)
    if odd:
        return 2 / math.pi * (theta + math.sin(theta) * total)
    return math.sin(theta) * total


def t_two_sided(df: int, coverage: float = _COVERAGE) -> float:
    """The t that ``coverage`` of Student's t distribution with ``df`` lies within."""
    low, high = 0.0, math.pi / 2
    for _ in range(60):
        middle = (low + high) / 2
        if _t_coverage(middle, df) < coverage:
            low = middle
        else:
            high = middle
    return math.sqrt(df) * math.tan((low + high) / 2)


def _control_limits(rows: Sequence[MeasurementRow]) -> ControlLimits | None:
    """Mean +/- t * s * sqrt(1 + 1/n) over the first reading of each unit in ``rows`` (oldest
    first). ``None`` with fewer than two units or no spread."""
    first: dict[str | None, MeasurementRow] = {}
    for row in rows:
        if row.measurement_value is not None:
            first.setdefault(row.uut_serial_number, row)
    values = [row.measurement_value for row in first.values() if row.measurement_value is not None]
    if len(values) < 2:
        return None
    spread = statistics.stdev(values)
    if spread == 0:
        return None
    mean = statistics.fmean(values)
    half = t_two_sided(len(values) - 1) * spread * math.sqrt(1 + 1 / len(values))
    unit = next(iter(first.values())).measurement_unit
    return ControlLimits(low=mean - half, high=mean + half, units=len(values), unit=unit)


def _climbing(rows: Sequence[MeasurementRow], limits: ControlLimits | None) -> Side | None:
    """The side the last of ``rows`` (oldest first) have moved to, by two standard control-chart
    rules: two of the last three past two thirds of the way to a control limit, or six in a row
    each further than the one before. ``None`` when neither holds."""
    values = [r.measurement_value for r in rows if r.measurement_value is not None]
    if limits is None or len(values) < 3:
        return None
    middle = (limits.low + limits.high) / 2
    warning = (limits.high - middle) * 2 / 3
    sides: tuple[tuple[Side, int], ...] = (("high", 1), ("low", -1))
    for side, sign in sides:
        gaps = [sign * (value - middle) for value in values]
        six = gaps[-6:]
        rising = len(six) == 6 and all(b > a for a, b in zip(six, six[1:], strict=False))
        if gaps[-1] > warning and (rising or sum(gap > warning for gap in gaps[-3:]) >= 2):
            return side
    return None


def _side(row: MeasurementRow, limits: ControlLimits | None) -> Side | None:
    value = row.measurement_value
    if limits is None or value is None:
        return None
    if value > limits.high:
        return "high"
    return "low" if value < limits.low else None


def _inside(row: MeasurementRow, limits: ControlLimits | None) -> bool:
    return limits is not None and row.measurement_value is not None and _side(row, limits) is None


def _failed_side(row: MeasurementRow) -> Side | None:
    """The side of its own limit a failed reading is on."""
    value = row.measurement_value
    if row.measurement_outcome != "failed" or value is None:
        return None
    if row.limit_high is not None and value >= row.limit_high:
        return "high"
    if row.limit_low is not None and value <= row.limit_low:
        return "low"
    if row.limit_nominal is not None:
        return "high" if value > row.limit_nominal else "low"
    return None


# --------------------------------------------------------------------------- #
# Wording                                                                     #
# --------------------------------------------------------------------------- #


def _quantity(value: float | None, unit: str | None) -> str:
    text = number_text(value)
    return f"{text} {unit}" if unit and value is not None else text


def _value(row: MeasurementRow) -> str:
    return _quantity(row.measurement_value, row.measurement_unit)


def _other_benches(limits: ControlLimits) -> str:
    unit = f" {limits.unit}" if limits.unit else ""
    return f"the other benches' range of {limits.low:.4g} to {limits.high:.4g}{unit}"


def _spec_limit(row: MeasurementRow) -> str:
    text = limit_text(row.limit_low, row.limit_high, row.limit_nominal, row.limit_comparator)
    if text and row.measurement_unit:
        text += f" {row.measurement_unit}"
    return text


def _serial(row: MeasurementRow) -> str:
    return row.uut_serial_number or "the unit"


def _bench(row: MeasurementRow) -> str:
    return row.station_definition or "a bench with no station name"


def _listed(items: Sequence[str]) -> str:
    if len(items) < 2:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def _between_benches(row: MeasurementRow, readings: Sequence[ConditionedReading]) -> list[str]:
    """How far the run's readings are from the same unit's nearest readings on another bench, at
    every condition both have."""
    elsewhere = [
        r
        for r in readings
        if r.row.uut_serial_number == row.uut_serial_number
        and r.row.station_definition not in (None, row.station_definition)
        and r.row.measurement_value is not None
    ]
    if row.uut_serial_number is None or not elsewhere:
        return []
    other = max(elsewhere, key=lambda r: _order(r.row)).row
    there = {
        r.input_set_code: r.row.measurement_value for r in elsewhere if r.row.run_id == other.run_id
    }
    gaps: list[str] = []
    for r in sorted(readings, key=lambda r: _order(r.row)):
        value, base = r.row.measurement_value, there.get(r.input_set_code)
        if r.row.run_id == row.run_id and value is not None and base is not None:
            sign = "+" if value >= base else "-"
            gap = _quantity(float(f"{abs(value - base):.3g}"), r.row.measurement_unit)
            gaps.append(f"{sign}{gap} at {r.conditions or 'no conditions'}")
    if len(gaps) < 2:
        return []
    return [f"{_serial(row)} on {_bench(row)}, compared with {_bench(other)}: {_listed(gaps)}."]


# --------------------------------------------------------------------------- #
# The pure diagnosis                                                          #
# --------------------------------------------------------------------------- #


def _order(row: MeasurementRow) -> tuple[datetime, datetime, str, int, int, int]:
    never = datetime.min.replace(tzinfo=UTC)
    return (
        row.run_started_at or never,
        row.measurement_timestamp or never,
        row.run_id,
        row.step_index or 0,
        row.vector_index or 0,
        row.ordinal or 0,
    )


def _beside(rows: Sequence[MeasurementRow], row: MeasurementRow) -> list[MeasurementRow]:
    """The readings of ``rows`` (oldest first) just before and just after ``row``: what the bench
    read around that time, so a later repair does not change what an old failure shows."""
    before = [r for r in rows if _order(r) <= _order(row)][-1:]
    after = [r for r in rows if _order(r) > _order(row)][:1]
    return before + after


def _key(row: MeasurementRow) -> tuple[object, ...]:
    return (
        row.run_id,
        row.step_path,
        row.step_retry,
        row.vector_outer_index,
        row.vector_index,
        row.vector_retry,
        row.ordinal,
    )


def diagnose_reading(
    reading: ConditionedReading,
    readings: Sequence[ConditionedReading],
    *,
    stations: Sequence[str] = (),
) -> ReadingDiagnosis:
    """Diagnose ``reading`` from ``readings``: every reading of the same measurement, part and
    test phase, at any condition (``reading`` itself may be among them). ``stations`` are the
    bench names the project has, used to name a bench to retest on."""
    row = reading.row
    name = row.measurement_name or ""
    bench = row.station_definition
    serial = row.uut_serial_number
    this = _key(row)

    same = sorted(
        (
            r.row
            for r in readings
            if r.input_set_code == reading.input_set_code and _key(r.row) != this
        ),
        key=_order,
    )
    history = [r for r in same if serial is not None and r.uut_serial_number == serial]
    others = [r for r in same if r.uut_serial_number not in (None, serial)]
    unit_all = sorted([*history, row], key=_order)

    failed_side = _failed_side(row)
    same_way = [r for r in others if failed_side and _failed_side(r) == failed_side]
    same_way_benches = sorted({r.station_definition for r in same_way if r.station_definition})
    lot = row.uut_lot_number
    # Always two different units, because one bad unit fails on every bench it is tried on. When
    # only this lot fails like this and other lots pass, it is the lot and not the design.
    one_lot = bool(
        lot
        and len({r.uut_serial_number for r in same_way if r.uut_lot_number != lot}) < 2
        and any(r.uut_lot_number != lot and r.measurement_outcome == "passed" for r in others)
    )
    units_fail_alike = (
        len(same_way_benches) >= 2
        and len({r.uut_serial_number for r in same_way if r.station_definition != bench}) >= 2
        and not one_lot
    )
    reference = [r for r in others if bench and r.station_definition not in (None, bench)]
    if not units_fail_alike:
        # A bad unit is not what the other benches normally read.
        reference = [r for r in reference if r.measurement_outcome != "failed"]
    limits = _control_limits(reference)
    side = _side(row, limits)

    benches: dict[str, list[MeasurementRow]] = {}
    for other in others:
        if other.station_definition:
            benches.setdefault(other.station_definition, []).append(other)

    def on(name: str | None) -> list[MeasurementRow]:
        """The other units' readings on a bench, without the units that also read outside, or
        fail, on another one: those say nothing about this bench."""
        bad_elsewhere = {
            r.uut_serial_number
            for r in others
            if r.station_definition not in (None, name)
            and (_side(r, limits) or r.measurement_outcome == "failed")
        }
        return [r for r in benches.get(name or "", []) if r.uut_serial_number not in bad_elsewhere]

    here = on(bench)
    beside_here = _beside(here, row)
    unit_here = [r for r in unit_all if bench and r.station_definition == bench]
    unit_elsewhere = [r for r in unit_all if bench and r.station_definition not in (None, bench)]

    other_units = {r.uut_serial_number for r in others}
    failed_units = {r.uut_serial_number for r in others if r.measurement_outcome == "failed"}
    passed = [r for r in others if r.measurement_outcome == "passed"]

    # ---- which rows of the table hold ------------------------------------ #
    # Units of one lot that read outside only here say as much about the lot as about the bench,
    # until the lot has read inside on another bench.
    lot_cleared = not lot or any(
        r.uut_lot_number == lot and _inside(r, limits) for r in [*reference, *unit_elsewhere]
    )
    neighbours_out = [
        r
        for r in beside_here
        if side and _side(r, limits) == side and (lot_cleared or r.uut_lot_number != lot)
    ]
    line = [r for r in here if _order(r) <= _order(row)] + [row]
    # The climb needs the same unit inside on another bench as well: on its own it is not enough.
    climbing = bool(side and unit_elsewhere and lot_cleared and _climbing(line, limits) == side)
    bench_holds = bool(
        (neighbours_out or climbing) and all(_side(r, limits) is None for r in unit_elsewhere)
    )
    unit_inside_here = [r for r in unit_here if _key(r) != this and _inside(r, limits)]
    contact_holds = bool(side and unit_inside_here and not any(_side(r, limits) for r in here))

    benches_out = {r.station_definition for r in unit_elsewhere if _side(r, limits)}
    unit_out = [r for r in unit_all if r.station_definition and _side(r, limits)]
    units_beside = [_beside(on(r.station_definition), r) for r in unit_out]
    lot_limits = _control_limits([r for r in reference if r.uut_lot_number != lot]) if lot else None
    lot_side = _side(row, lot_limits)
    lot_latest = {
        b: mates[-1]
        for b, rows in benches.items()
        if lot and (mates := [r for r in rows if r.uut_lot_number == lot])
    }
    lot_out = {b: r for b, r in lot_latest.items() if lot_side and _side(r, lot_limits) == lot_side}
    batch_holds = len(lot_out) >= 2
    unit_holds = bool(
        sum(1 for r in unit_here if _side(r, limits)) >= 2
        and benches_out
        and not lot_out  # another unit of the lot is outside too: not this unit alone
        and all(rows and all(_inside(r, limits) for r in rows) for rows in units_beside)
    )

    design_holds = units_fail_alike and _inside(row, limits)

    rows_of_the_table: tuple[tuple[str, bool, tuple[CauseName, ...]], ...] = (
        ("bench", bench_holds, ("bench",)),
        ("contact", contact_holds, ("contact",)),
        ("unit", unit_holds, ("unit",)),
        ("batch", batch_holds, ("batch",)),
        ("design or limit/test", design_holds, ("design", "limit_or_test")),
    )
    holding = [(label, causes) for label, holds, causes in rows_of_the_table if holds]
    likely = set(holding[0][1]) if len(holding) == 1 else set()

    # ---- evidence -------------------------------------------------------- #
    pro: dict[CauseName, list[str]] = {c: [] for c in _CAUSES}
    con: dict[CauseName, list[str]] = {c: [] for c in _CAUSES}

    def stands(r: MeasurementRow) -> str:
        """A reading against the control limits, or nothing when there are none."""
        if limits is None or r.measurement_value is None:
            return ""
        out = _side(r, limits)
        where = "above" if out == "high" else "below" if out == "low" else "inside"
        return f"{where} {_other_benches(limits)}"

    def read(r: MeasurementRow) -> str:
        where = stands(r)
        return f"{_value(r)} on {_bench(r)}" + (f", {where}" if where else "")

    def unit_read(r: MeasurementRow) -> str:
        judged = f" and {r.measurement_outcome}" if r.measurement_outcome else ""
        return f"This unit read {read(r)}{',' if stands(r) else ''}{judged}."

    here_out = [r for r in here if side and _side(r, limits) == side]
    if here_out and limits:
        listed = _listed([f"{_serial(r)} read {_value(r)}" for r in here_out])
        pro["bench"].append(
            f"Other units on {bench} are also {'above' if side == 'high' else 'below'} "
            f"{_other_benches(limits)}: {listed}."
        )
    if climbing:
        listed = _listed([f"{_serial(r)} {_value(r)}" for r in line[-6:]])
        pro["bench"].append(
            f"The latest readings on {bench} have moved {side}, in order: {listed}."
        )
    if side and len(unit_elsewhere) and not any(_side(r, limits) for r in unit_elsewhere):
        pro["bench"].extend(_between_benches(row, readings))
    # A good unit just before does not clear the bench: it can go bad between two units.
    for r in beside_here:
        if side and _inside(r, limits) and _order(r) > _order(row) and not climbing:
            con["bench"].append(f"The unit measured just after, {_serial(r)}, read {read(r)}.")

    failed_here = sum(1 for r in unit_here if r.measurement_outcome == "failed")
    if failed_here >= 2:
        pro["unit"].append(f"This unit failed {failed_here} times on {bench}.")
    # A reading with nothing wrong has no evidence to weigh from another good one.
    problem = side is not None or row.measurement_outcome == "failed"

    def bad(r: MeasurementRow) -> bool:
        return r.measurement_outcome == "failed" or _side(r, limits) is not None

    for other in unit_elsewhere:
        if bad(other):
            pro["unit"].append(unit_read(other))
            con["bench"].append(f"{unit_read(other)} The problem followed the unit.")
            con["contact"].append(f"{unit_read(other)} That is another set of contacts.")
        elif problem:
            con["unit"].append(unit_read(other))
            pro["bench"].append(unit_read(other))

    for other in (r for r in unit_here if _key(r) != this):
        if problem and bad(other):
            con["contact"].append(f"{unit_read(other)} It happened more than once on this bench.")
        elif bad(other):
            pro["unit"].append(unit_read(other))
        elif problem:
            con["unit"].append(unit_read(other))
            repair = " A repair in between would look the same." if side else ""
            pro["contact"].append(f"{unit_read(other)}{repair}")
    if here_out:
        con["contact"].append(
            f"{_listed([_serial(r) for r in here_out])} also read outside on {bench}."
        )

    if lot and lot_limits:
        for b, mate in sorted(lot_latest.items()):
            said = f"{_serial(mate)} of lot {lot} read {_value(mate)} on {b}"
            if _side(mate, lot_limits):
                pro["batch"].append(
                    f"{said}, outside what other lots read: {_other_benches(lot_limits)}."
                )
            else:
                con["batch"].append(
                    f"{said}, inside what other lots read: {_other_benches(lot_limits)}."
                )

    design_causes: tuple[CauseName, ...] = ("design", "limit_or_test")
    for cause in design_causes:
        if units_fail_alike:
            units = sorted({_serial(r) for r in same_way})
            pro[cause].append(
                f"{_listed(units)} failed the same way, on {_listed(same_way_benches)}."
            )
        if design_holds and limits:
            pro[cause].append(f"{_value(row)} is inside {_other_benches(limits)}.")
        passed_here = {r.uut_serial_number for r in passed if r.station_definition == bench}
        if bench and passed_here:
            con[cause].append(f"{_count(len(passed_here), 'other unit')} passed on {bench}.")

    causes = [
        Cause(
            cause=cause,
            status="likely" if cause in likely else "less_likely" if con[cause] else "possible",
            evidence_for=pro[cause],
            evidence_against=con[cause],
        )
        for cause in _CAUSES
    ]

    # ---- summary --------------------------------------------------------- #
    if row.measurement_outcome == "passed" and side is None:
        # Passed and nothing unusual about it: no cause to look for.
        causes = []
        summary = "This reading passed" + (
            f" and is inside {_other_benches(limits)}."
            if limits
            else ". There is no range from other benches to compare it with yet."
        )
    elif likely:
        if bench_holds and limits:
            summary = " ".join([f"Likely cause: bench {bench}.", *pro["bench"]])
        elif contact_holds and limits:
            summary = (
                "Likely cause: contact or leads at this one reading. "
                f"{_serial(row)} also read {_value(unit_inside_here[-1])} on {bench}, inside "
                f"{_other_benches(limits)}, and no other unit on this bench is outside it. A "
                "repair in between would look the same."
            )
        elif unit_holds and limits:
            summary = (
                f"Likely cause: unit {_serial(row)}. It was outside {_other_benches(limits)} "
                f"at least twice on {bench} and also on "
                f"{_listed(sorted(b for b in benches_out if b))}, and the units measured just "
                "before and after it there were inside."
            )
        elif batch_holds:
            summary = " ".join([f"Likely cause: lot {lot}.", *pro["batch"]])
        else:
            summary = " ".join(
                [
                    "Likely cause: the design, or the limit or test; these readings cannot "
                    "tell the two apart.",
                    *pro["design"],
                ]
            )
    else:
        parts = ["Not enough data to know the cause yet."]
        if not any(r.row.run_id != row.run_id for r in readings):
            parts.append("This is the first unit, so there is nothing to compare it with.")
        elif not other_units:
            parts.append("No other unit was measured at these conditions.")
        elif len(holding) > 1:
            named = _listed([label for label, _ in holding])
            parts.append(f"The evidence points to more than one cause: {named}.")
        elif other_units and limits is None:
            if reference:
                parts.append("The units on other benches are too few or too alike to set limits.")
            else:
                parts.append("No other unit was measured on another bench to compare with.")
        if row.measurement_outcome == "passed":
            parts.append("This reading passed, but it is unusual.")
        summary = " ".join(parts)

    # ---- next checks ----------------------------------------------------- #
    unit_name = _serial(row)
    bench_name = bench or "this bench"
    checks: list[NextCheck] = []
    if not passed:
        limit = _spec_limit(row)
        source = f" ({row.spec_ref})" if row.spec_ref else ""
        compare = f"compare the limit {limit}{source} with the datasheet and " if limit else ""
        checks.append(
            NextCheck(
                check=f"Confirm the limit and the test for {name}: {compare}check where the "
                "input is measured.",
                why="No other unit has passed at these conditions, so the limit or the test may be "
                "wrong.",
            )
        )
    if not any(_order(r) > _order(row) for r in unit_here if _key(r) != this):
        checks.append(
            NextCheck(
                check=f"Reseat {unit_name} and retest it on {bench_name}.",
                why="Tells a contact problem at this one reading from a failure that repeats.",
            )
        )
    known = sorted((b for b in benches if b != bench), key=lambda b: (-len(benches[b]), b))
    target = next(iter(known or sorted(b for b in stations if b != bench)), "another bench")
    if not unit_elsewhere:
        checks.append(
            NextCheck(
                check=f"Retest {unit_name} on {target}.",
                why="Tells the bench from the unit: a failure that moves with the unit is not "
                "the bench.",
            )
        )
    if not other_units:
        checks.append(
            NextCheck(
                check=f"Test a second unit for {name} on {bench_name}.",
                why="Tells this unit from the design, the limit and the test.",
            )
        )
    if not likely and limits and unit_elsewhere and not benches_out:
        # Normal elsewhere, so it is this bench or its contact: a good unit tells which.
        normal = [r for r in others if _inside(r, limits)]
        if side and normal and not any(_order(r) > _order(row) for r in here):
            checks.append(
                NextCheck(
                    check=f"Test {_serial(normal[-1])} on {bench_name}.",
                    why="It has read normally, so if it reads outside here too, the bench is the "
                    "cause.",
                )
            )
    if lot and problem and unit_out and lot_out.keys() != benches.keys() | {bench}:
        untried = next((b for b in (bench, target) if b and b not in lot_latest), None)
        if untried:
            checks.append(
                NextCheck(
                    check=f"Test another unit of lot {lot} on {untried}.",
                    why="Tells this unit from its lot.",
                )
            )
    if not likely and row.measurement_outcome == "failed" and side is None and other_units:
        so_far = limits.units if limits else len({r.uut_serial_number for r in reference})
        checks.append(
            NextCheck(
                check=f"Measure another unit on {target} ({_count(so_far, 'unit')} so far).",
                why="There are too few units there to know the normal range.",
            )
        )
    if "bench" in likely:
        good = [r for r in others if r.station_definition != bench and _inside(r, limits)]
        named = _serial(good[-1]) if good else "a known-good unit"
        checks.insert(
            0,
            NextCheck(
                check=f"Take {bench_name} out of use, check its leads and contacts, then retest "
                f"{named} on it.",
                why=f"{named} read inside on another bench, so it shows whether {bench_name} "
                "still reads differently."
                if good
                else f"Shows whether {bench_name} still reads differently.",
            ),
        )
    if not causes:
        checks = []

    def history_reading(r: MeasurementRow) -> DiagnosisReading:
        return DiagnosisReading(
            run_id=r.run_id,
            uut_serial_number=r.uut_serial_number,
            run_started_at=r.run_started_at,
            bench=r.station_definition,
            value=r.measurement_value,
            unit=r.measurement_unit,
            outcome=r.measurement_outcome,
            outside=_side(r, limits),
        )

    other_conditions = sorted(
        (
            r
            for r in readings
            if r.row.run_id == row.run_id and r.input_set_code != reading.input_set_code
        ),
        key=lambda r: _order(r.row),
    )
    return ReadingDiagnosis(
        measurement_name=name,
        step_path=row.step_path,
        characteristic=row.characteristic,
        uut_pin=row.uut_pin,
        conditions=reading.conditions,
        reading=history_reading(row),
        limit_low=row.limit_low,
        limit_high=row.limit_high,
        limit_nominal=row.limit_nominal,
        limit_comparator=row.limit_comparator,
        summary=summary,
        unit_history=[history_reading(r) for r in history],
        benches=[
            BenchHistory(bench=b, readings=[history_reading(r) for r in rows])
            for b, rows in sorted(benches.items())
        ],
        population=Population(units=len(other_units), failed=len(failed_units)),
        same_run=[
            SameRunReading(
                conditions=r.conditions,
                value=r.row.measurement_value,
                unit=r.row.measurement_unit,
                outcome=r.row.measurement_outcome,
                limit_low=r.row.limit_low,
                limit_high=r.row.limit_high,
                limit_nominal=r.row.limit_nominal,
                limit_comparator=r.row.limit_comparator,
            )
            for r in other_conditions
        ],
        control_limits=limits,
        causes=causes,
        next_checks=checks,
    )


def _against_nominal(
    conditions: str, value: float | None, nominal: float | None, unit: str | None
) -> str:
    """``load_current=0.05: 0.1275 V, 0.0075 V above nominal 0.12 V``."""
    text = _quantity(value, unit)
    if value is not None and nominal is not None:
        gap = value - nominal
        nominal_text = f"nominal {_quantity(nominal, unit)}"
        if math.isclose(value, nominal, rel_tol=1e-9):
            text += f", at {nominal_text}"
        else:
            size = _quantity(float(f"{abs(gap):.3g}"), unit)
            text += f", {size} {'above' if gap > 0 else 'below'} {nominal_text}"
    return f"{conditions or 'no conditions'}: {text}"


def diagnosis_text(diagnosis: ReadingDiagnosis) -> str:
    """One reading's diagnosis as short lines: summary, this run at its other conditions,
    causes, next checks."""
    reading = diagnosis.reading
    title = diagnosis.measurement_name
    if diagnosis.conditions:
        title += f" at {diagnosis.conditions}"
    title += (
        f": {reading.uut_serial_number or 'the unit'} read "
        f"{_quantity(reading.value, reading.unit)} on "
        f"{reading.bench or 'a bench with no station name'} [{reading.outcome or 'not judged'}]"
    )
    limit = limit_text(
        diagnosis.limit_low,
        diagnosis.limit_high,
        diagnosis.limit_nominal,
        diagnosis.limit_comparator,
    )
    if limit:
        title += f", limit {limit}" + (f" {reading.unit}" if reading.unit else "")
    lines = [title, diagnosis.summary]
    if not diagnosis.causes:
        return "\n".join(lines)
    this = _against_nominal(
        diagnosis.conditions, reading.value, diagnosis.limit_nominal, reading.unit
    )
    if diagnosis.same_run or diagnosis.limit_nominal is not None:
        lines.append("In this run:")
        lines.extend(
            f"- {_against_nominal(r.conditions, r.value, r.limit_nominal, r.unit)}"
            f" [{r.outcome or 'not judged'}]"
            for r in diagnosis.same_run
        )
        lines.append(f"- {this} [{reading.outcome or 'not judged'}]")
    lines.append("Causes:")
    for cause in diagnosis.causes:
        lines.append(f"- {cause.cause}: {cause.status.replace('_', ' ')}")
        lines.extend(f"    for: {evidence}" for evidence in cause.evidence_for)
        lines.extend(f"    against: {evidence}" for evidence in cause.evidence_against)
    if diagnosis.next_checks:
        lines.append("Next checks:")
        lines.extend(
            f"{number}. {check.check} {check.why}"
            for number, check in enumerate(diagnosis.next_checks, start=1)
        )
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# The loader                                                                  #
# --------------------------------------------------------------------------- #


class _InputEntry(BaseModel):
    """One entry of an input set's canonical text."""

    name: str
    unit: str | None = None
    value_int: int | None = None
    value_double: float | None = None
    value_bool: bool | None = None
    value_text: str | None = None
    value_timestamp: str | None = None
    value_json: str | None = None


_INPUT_SET = TypeAdapter(list[_InputEntry])


def _input_set_conditions(input_set: str) -> str:
    values: dict[str, object] = {}
    for entry in _INPUT_SET.validate_json(input_set):
        value = next(
            (
                v
                for v in (
                    entry.value_int,
                    entry.value_double,
                    entry.value_bool,
                    entry.value_text,
                    entry.value_timestamp,
                    entry.value_json,
                )
                if v is not None
            ),
            None,
        )
        stored_file = isinstance(value, str) and "://" in value
        if entry.unit and not stored_file:
            value = f"{number_text(value)} {entry.unit}"
        values[entry.name] = value
    return conditions_text(values)


class _Measurement(BaseModel, frozen=True):
    """Which readings are "the same measurement": any step when it has a characteristic."""

    name: str
    characteristic: str | None
    uut_pin: str | None
    step_path: str | None

    @classmethod
    def of(
        cls, name: str, characteristic: str | None, uut_pin: str | None, step_path: str | None
    ) -> _Measurement:
        return cls(
            name=name,
            characteristic=characteristic,
            uut_pin=uut_pin,
            step_path=None if characteristic else step_path,
        )


def _readings_of(
    query: MeasurementsQuery, measurement: _Measurement, run: RunRow
) -> list[ConditionedReading]:
    """Every finalized final-attempt reading of ``measurement`` on the run's part and test
    phase, at every condition. The input-set values call is per input set, so the set a row
    came back for is the set it was taken at."""
    steps = {
        row.step_path
        for row in query.measurement_identities(part=run.uut_part_number)
        if row.step_path is not None
        and row.measurement_name == measurement.name
        and row.characteristic == measurement.characteristic
        and row.uut_pin == measurement.uut_pin
        and measurement.step_path in (None, row.step_path)
    }
    readings: list[ConditionedReading] = []
    for step_path in sorted(steps):
        identity = MeasurementIdentity(
            step_path=step_path,
            measurement_name=measurement.name,
            characteristic=measurement.characteristic,
            uut_pin=measurement.uut_pin,
        )
        for input_set in query.input_sets(identity):
            rows = query.input_set_values(
                InputSetValuesRequest(
                    **identity.model_dump(),
                    input_set_code=input_set.input_set_code,
                    since=_EVERY_DAY,
                    uut_part_number=run.uut_part_number,
                    test_phase=[run.test_phase] if run.test_phase else None,
                )
            )
            conditions = _input_set_conditions(input_set.input_set)
            readings.extend(
                ConditionedReading(
                    input_set_code=input_set.input_set_code, conditions=conditions, row=row
                )
                for row in rows
                if row.uut_part_number == run.uut_part_number and row.test_phase == run.test_phase
            )
    return readings


def load_diagnosis(
    run_id: str,
    measurement_name: str | None = None,
    *,
    data_dir: Path | str | None = None,
    project_root: Path | None = None,
) -> Diagnosis | None:
    """The failure history of a run: every failed reading, or with ``measurement_name`` that
    measurement at every condition, passed or failed. ``None`` for an unknown run."""
    with RunsQuery(_data_dir=data_dir) as runs:
        run = runs.get(run_id)
        if run is None:
            return None
        while not runs.index_built():  # a half-read index would hide earlier units
            time.sleep(0.25)
    full_id = run.run_id or run_id

    def nothing(message: str) -> Diagnosis:
        return Diagnosis(
            run_id=full_id,
            uut_serial_number=run.uut_serial_number,
            message=message,
            text=message,
        )

    if run.ended_at is None:
        return nothing(f"Run {full_id} has not finished. Diagnose it when it has.")
    view = load_run_view(full_id, data_dir=data_dir)
    steps = view.steps if view else []
    recorded = [(step.step_path, m) for step in steps for m in step.measurements]
    wanted = dict.fromkeys(
        _Measurement.of(m.measurement_name, m.characteristic, m.uut_pin, step_path)
        for step_path, m in recorded
        if (m.measurement_name == measurement_name if measurement_name else m.outcome == "failed")
    )

    readings: list[ReadingDiagnosis] = []
    if wanted:
        stations = [s.id for s in scan_stations(project_root=project_root).items]
        with MeasurementsQuery(_data_dir=data_dir) as query:
            for measurement in wanted:
                rows = _readings_of(query, measurement, run)
                targets = sorted(
                    (
                        r
                        for r in rows
                        if r.row.run_id == full_id
                        and (measurement_name or r.row.measurement_outcome == "failed")
                    ),
                    key=lambda r: _order(r.row),
                )
                readings.extend(diagnose_reading(t, rows, stations=stations) for t in targets)

    if not readings:
        if not measurement_name:
            return nothing(
                f"Run {full_id} has no failed reading. Name a measurement to look at one that "
                "passed."
            )
        names = sorted({m.measurement_name for _, m in recorded})
        recorded_names = f" It recorded: {', '.join(names)}." if names else ""
        return nothing(
            f"Run {full_id} has no reading of {measurement_name!r} to look at.{recorded_names}"
        )
    return Diagnosis(
        run_id=full_id,
        uut_serial_number=run.uut_serial_number,
        readings=readings,
        text="\n\n".join(diagnosis_text(r) for r in readings),
    )
