"""Failure history: the evidence for why a reading failed.

For one reading it puts every reading of the same measurement at the same conditions side by side
with what was recorded about each run (unit, lot, station, fixture, instruments, operator, code
version, observed values), and says which variables go with a different reading, how often chance
alone would look as strong, which variables the data cannot tell apart, and what was never
recorded. It names no cause: that is for the reader, and a test confirms it. Nothing here calls a
model.

:func:`reading_history` is pure over rows already read; :func:`load_history` reads them through
the public query classes.
"""

from __future__ import annotations

import csv
import io
import math
import random
import statistics
import sys
import time
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any

from pydantic import BaseModel, TypeAdapter

from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.analysis.runs_query import RunRow, RunsQuery
from testerkit.api.schemas import load_run_view
from testerkit.config_errors import ConfigError
from testerkit.data._json_numbers import SPELLED, Number, plain_json
from testerkit.data._sql_helpers import sql_escape
from testerkit.data.backends._row_helpers import int_value
from testerkit.data.backends.parquet import read_run_level_values
from testerkit.data.measurement_text import conditions_text, limit_text, number_text
from testerkit.data.read_models import (
    InputSetValuesRequest,
    MeasurementIdentity,
    MeasurementRow,
)
from testerkit.data.run_counts import counts_sql
from testerkit.data.run_ids import short_run_id
from testerkit.data.step_names import with_files
from testerkit.models.names_and_units import (
    check_units_meet,
    converted,
    project_names_and_units,
)

_EVERY_DAY = date(1970, 1, 1)
# The table is read by a person or an agent, so it holds the readings nearest in time to the one
# asked about, not a whole production history. The result says how many were left out.
_TABLE_READINGS = 150
# Readings in the overview, for the same reason: 150 runs of 16 checks, or 20 runs of 120.
_OVERVIEW_READINGS = 2400
# Shuffles behind ``Pattern.chance``: its smallest value is 1 in 201.
_SHUFFLES = 200

# What a stored reading says about its run, under the stored names.
_RECORDED = (
    "station_definition",
    "station_hostname",
    "station_location",
    "site_index",
    "fixture_definition",
    "fixture_serial_number",
    "fixture_connection",
    "instrument_channel",
    "operator_id",
    "uut_lot_number",
    "uut_revision",
    "part_revision",
    "sequence_id",
    "profile_id",
    "step_path",
    "limit_low",
    "limit_high",
    "limit_nominal",
    "git_commit",
    "testerkit_version",
    "python_version",
    "env_fingerprint",
    "project_name",
)
# The ones a person can fill in, so worth asking about when no run has them.
_CAN_BE_ASKED = (
    "uut_lot_number",
    "uut_revision",
    "fixture_serial_number",
    "operator_id",
    "git_commit",
)

Recorded = str | int | float | bool


class ConditionedReading(BaseModel):
    """A stored reading with the conditions it was taken at, and what else its run recorded:
    instruments, configuration and observed values."""

    input_set_code: str
    conditions: str
    row: MeasurementRow
    recorded: Annotated[dict[str, Recorded], SPELLED] = {}


class SameRunReading(BaseModel):
    """This measurement at another condition of the same run."""

    conditions: str
    measurement_value: Number | None = None
    measurement_unit: str | None = None
    measurement_outcome: str | None = None
    limit_low: Number | None = None
    limit_high: Number | None = None
    limit_nominal: Number | None = None
    limit_comparator: str | None = None


class Pattern(BaseModel):
    """How the reading differs with one variable. ``chance`` is how often at least one variable in
    the table goes with the readings this strongly when they are shuffled: near 0 is unlikely to
    be chance, near 1 is what chance gives. It does not say the variable is the cause."""

    variable: str
    averages: str
    chance: Number


class ReadingHistory(BaseModel):
    """One reading beside every reading like it.

    ``table`` is CSV, oldest first: one line per reading with every variable that changed.
    ``always_together`` maps a column of the table to the variables that changed exactly when it
    did, which are left out of the table: the data cannot tell them apart. ``never_changed`` holds
    the variables with one value in every run, ``never_recorded`` those no run has.
    """

    measurement_name: str
    step_path: str | None = None
    step_target: str | None = None
    characteristic: str | None = None
    uut_pin: str | None = None
    conditions: str
    measurement_value: Number | None = None
    measurement_unit: str | None = None
    measurement_outcome: str | None = None
    limit_low: Number | None = None
    limit_high: Number | None = None
    limit_nominal: Number | None = None
    limit_comparator: str | None = None
    summary: str
    same_run: list[SameRunReading]
    table: str
    readings_left_out: int = 0
    patterns: list[Pattern]
    always_together: dict[str, list[str]]
    never_changed: Annotated[dict[str, Recorded], SPELLED]
    never_recorded: list[str]


class RunHistory(BaseModel):
    """The evidence for a run's readings. ``message`` says why there is none. ``never_changed``
    holds what every reading's own ``never_changed`` would repeat.

    ``overview`` is CSV, oldest first: one line per run of the part in this test phase
    (other rehearsals left out) and one
    column per check this run made, a check being a measurement at one set of conditions. A
    value that failed ends in ``F``. ``overview_checks_left_out`` counts the checks there was no
    room for: those where this run is closest to the other units.
    """

    run_id: str
    uut_serial_number: str | None = None
    message: str | None = None
    never_changed: Annotated[dict[str, Recorded], SPELLED] = {}
    readings: list[ReadingHistory] = []
    overview: str = ""
    overview_checks_left_out: int = 0
    text: str


# --------------------------------------------------------------------------- #
# Variables and patterns                                                      #
# --------------------------------------------------------------------------- #


def _commit(value: str) -> str:
    """A commit short enough for a table, with its ``-dirty`` mark."""
    commit, dash, mark = value.partition("-")
    return commit[:8] + dash + mark


def _cell(value: Recorded | None) -> str:
    if value is None:
        return ""
    return number_text(value) if type(value) is float else str(value)


def _station_time(started: datetime | None, offset_minutes: int | None) -> datetime | None:
    if started is None or offset_minutes is None:
        return started
    return started.astimezone(UTC) + timedelta(minutes=offset_minutes)


def _variables(readings: Sequence[ConditionedReading]) -> dict[str, list[Recorded | None]]:
    """Every variable, with its value in each reading (``None`` where it was not recorded)."""
    variables: dict[str, list[Recorded | None]] = {
        name: [getattr(r.row, name) for r in readings] for name in _RECORDED
    }
    variables["git_commit"] = [r.row.git_commit and _commit(r.row.git_commit) for r in readings]
    for name in dict.fromkeys(name for r in readings for name in r.recorded):
        # A value the run recorded under a stored field's name stands beside the field.
        shown = f"{name} (recorded)" if name in variables else name
        variables[shown] = [r.recorded.get(name) for r in readings]
    return {
        name: [None if value == "" else value for value in values]
        for name, values in variables.items()
    }


def _groups(values: Sequence[Recorded | None]) -> list[Recorded | None]:
    """The values as groups to compare: numbers with more than three values as thirds, low to
    high; anything else as it is."""
    values = [None if type(v) is float and not math.isfinite(v) else v for v in values]
    known = [v for v in values if v is not None]
    if len(set(known)) <= 3 or any(
        isinstance(v, str | bool) or abs(v) > sys.float_info.max for v in known
    ):
        return values
    low, high = statistics.quantiles([float(v) for v in known], n=3)
    return [
        None if v is None else "low" if float(v) <= low else "high" if float(v) > high else "middle"
        for v in values
    ]


def _members(groups: Sequence[Recorded | None]) -> list[list[int]]:
    members: dict[Recorded, list[int]] = {}
    for index, group in enumerate(groups):
        if group is not None:
            members.setdefault(group, []).append(index)
    return list(members.values())


def _strength(members: Sequence[Sequence[int]], values: Sequence[float]) -> float:
    """How far the groups' averages are apart against the scatter inside them: the F ratio, on
    the Wilson-Hilferty scale so that two groups of six and ten groups of one or two compare
    fairly. The bare ratio puts the unit first whenever a unit has been measured twice."""
    count = sum(len(group) for group in members)
    total = squares = between = 0.0
    for group in members:
        part = 0.0
        for index in group:
            part += values[index]
            squares += values[index] ** 2
        total += part
        between += part * part / len(group)
    between -= total * total / count
    within = squares - total * total / count - between
    few, many = len(members) - 1, count - len(members)
    a, b = 2 / (9 * few), 2 / (9 * many)
    if within <= 1e-12 * max(squares, 1e-300):
        # No scatter inside the groups: the limit of the expression below.
        return (1 - b) / math.sqrt(b) if between > 0 else -math.inf
    root = max((between / few) / (within / many), 0.0) ** (1 / 3)
    return ((1 - b) * root - (1 - a)) / math.sqrt(b * root * root + a)


def _patterns(
    variables: dict[str, list[Recorded | None]], values: Sequence[float], unit: str | None
) -> list[Pattern]:
    """Every variable, the strongest first. A reading that is not a number (NaN, infinite) has
    no average and compares with nothing, so it is left out."""
    kept = [i for i, value in enumerate(values) if math.isfinite(value)]
    values = [values[i] for i in kept]
    variables = {name: [column[i] for i in kept] for name, column in variables.items()}
    middle = statistics.fmean(values) if values else 0.0
    centred = [value - middle for value in values]
    groups = {name: _groups(column) for name, column in variables.items()}
    # Something to compare: two groups or more, and one of them with more than one reading.
    members = {
        name: found
        for name, column in groups.items()
        if 1 < len(found := _members(column)) < sum(len(group) for group in found)
    }
    strengths = {name: _strength(member, centred) for name, member in members.items()}
    if not strengths:
        return []
    shuffled, rng = list(centred), random.Random(0)
    best: list[float] = []
    for _ in range(_SHUFFLES):
        rng.shuffle(shuffled)
        best.append(max(_strength(members[name], shuffled) for name in strengths))
    patterns = []
    for name in sorted(strengths, key=lambda n: -strengths[n]):
        by_group = sorted(
            (
                (statistics.fmean(values[i] for i in group), len(group), groups[name][group[0]])
                for group in members[name]
            ),
            key=lambda g: -g[0],
        )
        said = [
            f"{group} {_quantity(float(f'{mean:.5g}'), unit)} ({count})"
            for mean, count, group in by_group
        ]
        if len(said) > 6:
            said = [*said[:3], "...", *said[-3:]]
        reached = sum(b >= strengths[name] for b in best)
        patterns.append(
            Pattern(
                variable=name,
                averages=", ".join(said),
                chance=round((reached + 1) / (_SHUFFLES + 1), 3),
            )
        )
    return patterns


# --------------------------------------------------------------------------- #
# The pure diagnosis                                                          #
# --------------------------------------------------------------------------- #


def _order(row: MeasurementRow) -> tuple[datetime, datetime, str, int, int, int]:
    never = datetime.min.replace(tzinfo=UTC)
    return (
        row.run_started_at or never,
        row.measured_at or never,
        row.run_id,
        row.step_index or 0,
        row.vector_index or 0,
        row.ordinal or 0,
    )


def _unit(serial: str | None, run_id: str) -> str:
    """Which unit a reading is of. A run with no serial is a unit of its own."""
    return serial or run_id


def _in_unit(value: float, own: str | None, wanted: str | None) -> float | None:
    """``value`` of unit ``own`` as a number of ``wanted``; ``None`` when the unit does not convert.
    A side without a unit takes the other's."""
    if not own or not wanted or own == wanted:
        return value
    try:
        return converted(value, own, wanted, project_names_and_units())
    except ConfigError:
        return None


def _row_in_unit(row: MeasurementRow, unit: str | None) -> MeasurementRow | None:
    """``row`` with its value and limits in ``unit``; ``None`` when its unit does not convert."""
    own = row.measurement_unit
    if not unit or not own or own == unit:
        return row
    try:
        check_units_meet(own, unit, project_names_and_units())
    except ConfigError:
        return None
    numbers = {
        name: _in_unit(value, own, unit)
        for name in ("measurement_value", "limit_low", "limit_high", "limit_nominal")
        if (value := getattr(row, name)) is not None
    }
    return row.model_copy(update={**numbers, "measurement_unit": unit})


def _left_out(rows: Sequence[MeasurementRow], unit: str | None) -> str:
    """The sentence that names the readings whose unit does not convert."""
    if not rows:
        return ""
    said = [
        f"{r.uut_serial_number or short_run_id(r.run_id)} "
        f"({_quantity(r.measurement_value, r.measurement_unit)})"
        for r in rows
    ]
    if len(said) > 6:
        said = [*said[:3], "...", *said[-3:]]
    count = f"{len(rows)} reading{'' if len(rows) == 1 else 's'}"
    return f" Left out {count} in a unit that does not convert to {unit}: {', '.join(said)}."


def _summary(row: MeasurementRow, others: Sequence[MeasurementRow], repeats: int) -> str:
    units = {_unit(r.uut_serial_number, r.run_id) for r in others}
    if not units:
        said = "No other unit has been measured at these conditions."
    else:
        failed = {
            _unit(r.uut_serial_number, r.run_id)
            for r in others
            if r.measurement_outcome == "failed"
        }
        values = [
            r.measurement_value
            for r in others
            if r.measurement_value is not None and math.isfinite(r.measurement_value)
        ]
        span = (
            f" and read {_quantity(min(values), None)} to "
            f"{_quantity(max(values), row.measurement_unit)}"
            if values
            else ""
        )
        said = (
            f"{len(units)} other unit{'' if len(units) == 1 else 's'} measured at these "
            f"conditions{span}; {len(failed)} failed."
        )
    if repeats:
        said += f" This unit has {repeats} other reading{'' if repeats == 1 else 's'} here."
    return said


def reading_history(
    target: ConditionedReading, readings: Sequence[ConditionedReading]
) -> ReadingHistory:
    """The evidence around ``target`` in ``readings``: the same measurement's readings, at every
    condition, this one included. Their numbers are in the unit of ``target``."""
    row = target.row
    usable: list[ConditionedReading] = []
    unconverted: list[MeasurementRow] = []
    alike: list[ConditionedReading] = []
    for reading in sorted(readings, key=lambda r: _order(r.row)):
        same = reading.input_set_code == target.input_set_code
        in_unit = _row_in_unit(reading.row, row.measurement_unit)
        if in_unit is None:
            if same:
                unconverted.append(reading.row)
            else:
                usable.append(reading)  # shown by itself, with its own unit
            continue
        if in_unit is not reading.row:
            reading = reading.model_copy(update={"row": in_unit})
        usable.append(reading)
        if same:
            alike.append(reading)
    here = next(i for i, r in enumerate(alike) if r is target or r.row == row)
    start = max(0, min(here - _TABLE_READINGS // 2, len(alike) - _TABLE_READINGS))
    shown = alike[start : start + _TABLE_READINGS]
    unit_here = _unit(row.uut_serial_number, row.run_id)
    others = [r.row for r in alike if _unit(r.row.uut_serial_number, r.row.run_id) != unit_here]
    repeats = sum(
        1
        for r in alike
        if row.uut_serial_number and r.row.uut_serial_number == row.uut_serial_number
    )

    recorded = _variables(shown)
    never_changed: dict[str, Recorded] = {}
    always_together: dict[str, list[str]] = {}
    changed: dict[str, list[Recorded | None]] = {}
    split_as: dict[tuple[int, ...], str] = {}
    for name, column in recorded.items():
        known = {v for v in column if v is not None}
        if not known:
            continue
        if len(known) == 1 and None not in column:
            (never_changed[name],) = known
            continue
        numbers: dict[Recorded | None, int] = {}
        split = tuple(numbers.setdefault(v, len(numbers)) for v in column)
        # Not when a value is blank (the ones there are may say more) or every reading has its own.
        comparable = None not in column and len(numbers) < len(column)
        first = split_as.setdefault(split, name) if comparable else name
        if first == name:
            changed[name] = column
        else:
            always_together.setdefault(first, []).append(name)

    started = [_station_time(r.row.run_started_at, r.row.station_utc_offset_minutes) for r in shown]
    table = io.StringIO()
    writer = csv.writer(table, lineterminator="\n")
    unit = row.measurement_unit
    writer.writerow(
        ["run", "started", "uut_serial_number", *changed, f"value ({unit})" if unit else "value"]
        + ["outcome"]
    )
    for index, reading in enumerate(shown):
        when = started[index]
        writer.writerow(
            [
                short_run_id(reading.row.run_id),
                when.strftime("%Y-%m-%d %H:%M") if when else "",
                reading.row.uut_serial_number or "",
                *(_cell(column[index]) for column in changed.values()),
                number_text(reading.row.measurement_value),
                reading.row.measurement_outcome or "",
            ]
        )

    numeric = [i for i, r in enumerate(shown) if r.row.measurement_value is not None]
    compared: dict[str, list[Recorded | None]] = {
        "uut_serial_number": [r.row.uut_serial_number for r in shown],
        "run order": list(range(len(shown))),
        "time of day": [t.hour + t.minute / 60 if t else None for t in started],
        **changed,
    }
    patterns = _patterns(
        {name: [column[i] for i in numeric] for name, column in compared.items()},
        [v for r in shown if (v := r.row.measurement_value) is not None],
        unit,
    )

    return ReadingHistory(
        measurement_name=row.measurement_name or "",
        step_path=row.step_path,
        step_target=row.step_target,
        characteristic=row.characteristic,
        uut_pin=row.uut_pin,
        conditions=target.conditions,
        measurement_value=row.measurement_value,
        measurement_unit=unit,
        measurement_outcome=row.measurement_outcome,
        limit_low=row.limit_low,
        limit_high=row.limit_high,
        limit_nominal=row.limit_nominal,
        limit_comparator=row.limit_comparator,
        summary=_summary(row, others, repeats - 1 if repeats else 0)
        + _left_out(unconverted, row.measurement_unit),
        same_run=[
            SameRunReading(
                conditions=r.conditions,
                measurement_value=r.row.measurement_value,
                measurement_unit=r.row.measurement_unit,
                measurement_outcome=r.row.measurement_outcome,
                limit_low=r.row.limit_low,
                limit_high=r.row.limit_high,
                limit_nominal=r.row.limit_nominal,
                limit_comparator=r.row.limit_comparator,
            )
            for r in usable
            if r.row.run_id == row.run_id and r.input_set_code != target.input_set_code
        ],
        table=table.getvalue(),
        readings_left_out=len(alike) - len(shown),
        patterns=patterns,
        always_together=always_together,
        never_changed=never_changed,
        never_recorded=[n for n in _CAN_BE_ASKED if all(v is None for v in recorded[n])],
    )


# --------------------------------------------------------------------------- #
# Text                                                                        #
# --------------------------------------------------------------------------- #


def _quantity(value: float | None, unit: str | None) -> str:
    text = number_text(value)
    return f"{text} {unit}" if unit and value is not None else text


def _against_nominal(
    conditions: str, value: float | None, nominal: float | None, unit: str | None
) -> str:
    """``load_current=0.05: 0.1275 V, 0.0075 V above nominal 0.12 V``."""
    text = _quantity(value, unit)
    if value is not None and math.isfinite(value) and nominal is not None:
        gap = value - nominal
        nominal_text = f"nominal {_quantity(nominal, unit)}"
        if math.isclose(value, nominal, rel_tol=1e-9):
            text += f", at {nominal_text}"
        else:
            size = _quantity(float(f"{abs(gap):.3g}"), unit)
            text += f", {size} {'above' if gap > 0 else 'below'} {nominal_text}"
    return f"{conditions or 'no conditions'}: {text}"


def history_text(diagnosis: ReadingHistory, unit_name: str | None = None) -> str:
    """One reading's evidence as short lines, without the table."""
    d = diagnosis
    title = d.measurement_name + (f" at {d.conditions}" if d.conditions else "")
    title += (
        f": {unit_name or 'the unit'} read {_quantity(d.measurement_value, d.measurement_unit)}"
    )
    title += f" [{d.measurement_outcome or 'not judged'}]"
    limit = limit_text(d.limit_low, d.limit_high, d.limit_nominal, d.limit_comparator)
    if limit:
        title += f", limit {limit}" + (f" {d.measurement_unit}" if d.measurement_unit else "")
    lines = [title, d.summary]
    if d.same_run or d.limit_nominal is not None:
        lines.append("In this run:")
        lines.extend(
            "- "
            + _against_nominal(
                r.conditions, r.measurement_value, r.limit_nominal, r.measurement_unit
            )
            + f" [{r.measurement_outcome or 'not judged'}]"
            for r in d.same_run
        )
        this = _against_nominal(
            d.conditions, d.measurement_value, d.limit_nominal, d.measurement_unit
        )
        lines.append(f"- {this} [{d.measurement_outcome or 'not judged'}]")
    if d.patterns:
        lines.append("Strongest patterns, with how often chance looks as strong:")
        lines.extend(f"- {p.variable}: {p.averages}. Chance {p.chance:.1%}" for p in d.patterns[:3])
    if d.always_together:
        lines.append("Changed together, so the data cannot tell them apart:")
        lines.extend(f"- {n}: {', '.join(others)}" for n, others in d.always_together.items())
    if d.never_recorded:
        lines.append(f"Never recorded: {', '.join(d.never_recorded)}.")
    if d.readings_left_out:
        lines.append(f"{d.readings_left_out} readings further away in time are left out.")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# The loader                                                                  #
# --------------------------------------------------------------------------- #


class _InputEntry(BaseModel):
    """One entry of an input set's canonical text."""

    name: str
    unit: str | None = None
    value_type: str | None = None
    value_int: int | None = None
    value_float: float | None = None
    value_bool: bool | None = None
    value_str: str | None = None
    value_datetime: str | None = None
    value_json: str | None = None


_INPUT_SET = TypeAdapter(list[_InputEntry])


def _input_set_values(input_set: str) -> dict[str, object]:
    values: dict[str, object] = {}
    for entry in _INPUT_SET.validate_json(input_set):
        if entry.value_type == "int":
            entry.value_int = int_value(entry.value_int, entry.value_str)
        value = next(
            (
                v
                for v in (
                    entry.value_int,
                    entry.value_float,
                    entry.value_bool,
                    entry.value_str,
                    entry.value_datetime,
                    None if entry.value_json is None else plain_json(entry.value_json),
                )
                if v is not None
            ),
            None,
        )
        stored_file = isinstance(value, str) and "://" in value
        if entry.unit and not stored_file:
            value = f"{number_text(value)} {entry.unit}"
        values[entry.name] = value
    return values


def input_set_conditions(input_set: str) -> str:
    """An input set's canonical text as the conditions line: ``load_current=150 mA, ...``."""
    return conditions_text(_input_set_values(input_set))


class _Measured(BaseModel, frozen=True):
    """Which readings are "the same measurement": step, name, characteristic ID and pin (the
    identity the measurement queries take), and ``target`` (:func:`_target`)."""

    identity: MeasurementIdentity
    target: str | None


def _target(sequence_id: str | None, step_target: str | None) -> str | None:
    """What tells tests of one name apart: the file and function a test run without a sequence
    holds in ``step_target``. A step of a sequence is known by its own name."""
    return None if sequence_id else step_target


def _measured(
    name: str,
    characteristic: str | None,
    uut_pin: str | None,
    step_path: str | None,
    target: str | None,
) -> _Measured:
    identity = MeasurementIdentity(
        step_path=step_path or "",
        measurement_name=name,
        characteristic=characteristic,
        uut_pin=uut_pin,
    )
    return _Measured(identity=identity, target=target)


def _readings_of(
    query: MeasurementsQuery, measured: _Measured, run: RunRow
) -> list[ConditionedReading]:
    """Every finalized final-attempt reading of ``measured`` on the run's part and test
    phase, at every condition. Rehearsals are left out, except ``run`` itself. The input-set
    values call is per input set, so the set a row came back for is the set it was taken at."""
    identity = measured.identity
    readings: list[ConditionedReading] = []
    for input_set in query.input_sets(identity):
        if input_set.step_target != measured.target:
            continue
        rows = query.input_set_values(
            InputSetValuesRequest(
                **identity.model_dump(),
                input_set_code=input_set.input_set_code,
                since=_EVERY_DAY,
                uut_part_number=run.uut_part_number,
                test_phase=[run.test_phase] if run.test_phase else None,
            ),
            with_run_id=run.run_id,
        )
        conditions = input_set_conditions(input_set.input_set)
        readings.extend(
            ConditionedReading(
                input_set_code=input_set.input_set_code, conditions=conditions, row=row
            )
            for row in rows
            if row.uut_part_number == run.uut_part_number
            and row.test_phase == run.test_phase
            and _target(row.sequence_id, row.step_target) == measured.target
        )
    return readings


class _Check(BaseModel, frozen=True):
    """One column of the overview: a measurement at one set of conditions."""

    measurement: _Measured
    input_set_code: str | None


def _differs(value: float, others: Sequence[float]) -> float:
    """How far ``value`` is from ``others``, in their own scatter."""
    if len(others) < 2:
        return 0.0
    if not math.isfinite(value):
        return math.inf  # NaN and infinity stand out, and have no distance to sort by
    distance, scatter = abs(value - statistics.fmean(others)), statistics.stdev(others)
    return distance / scatter if scatter else math.inf if distance else 0.0


def _check_names(checks: dict[_Check, dict[str, Any]]) -> dict[_Check, str]:
    """A short name for each check: its measurement and the conditions that tell it apart from
    the measurement's other checks, then its pin and step (with its file, where two files have
    that step) if two would still read the same."""
    alike: dict[_Measured, list[dict[str, object]]] = {}
    for check, row in checks.items():
        alike.setdefault(check.measurement, []).append(_input_set_values(row["input_set"] or "[]"))
    names: dict[_Check, str] = {}
    for check, row in checks.items():
        conditions = conditions_text(
            {
                name: value
                for name, value in _input_set_values(row["input_set"] or "[]").items()
                if any(other.get(name) != value for other in alike[check.measurement])
            }
        )
        name = check.measurement.identity.measurement_name
        names[check] = " ".join(filter(None, (name, conditions)))
    steps = with_files(
        [(row["step_path"] or "", c.measurement.target) for c, row in checks.items()]
    )
    for told_by in (
        {check: row["uut_pin"] for check, row in checks.items()},
        dict(zip(checks, steps, strict=True)),
    ):
        taken = list(names.values())
        names = {
            check: f"{name} [{told_by[check]}]"
            if taken.count(name) > 1 and told_by[check]
            else name
            for check, name in names.items()
        }
    return {
        check: f"{name} ({checks[check]['measurement_unit']})"
        if checks[check]["measurement_unit"]
        else name
        for check, name in names.items()
    }


def _overview(query: RunsQuery, run: RunRow) -> tuple[str, int]:
    """The run's checks beside the same checks of the part's other runs, other rehearsals left
    out, and how many checks there was no room for. Empty when the run made only one."""
    same = [f"uut_part_number = '{sql_escape(run.uut_part_number or '')}'"]
    same.append(f"test_phase = '{sql_escape(run.test_phase)}'" if run.test_phase else "true")
    same.append(f"({counts_sql(None)} OR run_id = '{sql_escape(run.run_id or '')}')")
    history = query._query_dicts(
        "SELECT run_id, started_at, station_utc_offset_minutes, uut_serial_number, "
        "uut_lot_number, station_definition, fixture_serial_number, sequence_id FROM runs "
        f"WHERE {' AND '.join(same)} AND outcome IS NOT NULL ORDER BY started_at, run_id"
    )
    here = next((i for i, r in enumerate(history) if r["run_id"] == run.run_id), None)
    if here is None:
        return "", 0
    start = max(0, min(here - _TABLE_READINGS // 2, len(history) - _TABLE_READINGS))
    history = history[start : start + _TABLE_READINGS]

    ids = ", ".join(f"'{sql_escape(r['run_id'])}'" for r in history)
    sequences = {r["run_id"]: r["sequence_id"] for r in history}
    checks: dict[_Check, dict[str, Any]] = {}
    read: dict[tuple[str, _Check], dict[str, Any]] = {}
    # In the order they were taken, so a retry replaces the attempt before it.
    for row in query._query_dicts(
        "SELECT run_id, step_path, step_target, measurement_name, characteristic, uut_pin, "
        "input_set, "
        "input_set_code, measurement_value, measurement_unit, measurement_outcome "
        # The table under the ``measurements`` view, which leaves the conditions out.
        f"FROM measurements_materialized WHERE run_id IN ({ids}) AND measurement_value IS NOT NULL "
        "ORDER BY measured_at, step_retry, vector_retry, ordinal"
    ):
        check = _Check(
            measurement=_measured(
                row["measurement_name"],
                row["characteristic"],
                row["uut_pin"],
                row["step_path"],
                _target(sequences[row["run_id"]], row["step_target"]),
            ),
            input_set_code=row["input_set_code"],
        )
        read[row["run_id"], check] = row
        if row["run_id"] == run.run_id:
            checks[check] = row
    if len(checks) < 2:
        return "", 0

    # Each check in the unit this run read it in; a value that does not convert keeps its own.
    unconverted: set[tuple[str, _Check]] = set()
    for (run_id, check), row in read.items():
        if check not in checks or run_id == run.run_id:
            continue
        value = _in_unit(
            row["measurement_value"], row["measurement_unit"], checks[check]["measurement_unit"]
        )
        if value is None:
            unconverted.add((run_id, check))
        else:
            row["measurement_value"] = value

    def stands_out(check: _Check) -> tuple[bool, float]:
        others = [
            read[r["run_id"], check]["measurement_value"]
            for r in history
            if (r["run_id"], check) in read
            and (r["run_id"], check) not in unconverted
            and _unit(r["uut_serial_number"], r["run_id"])
            != _unit(run.uut_serial_number, run.run_id or "")
            and math.isfinite(read[r["run_id"], check]["measurement_value"])
        ]
        row = checks[check]
        return row["measurement_outcome"] == "failed", _differs(row["measurement_value"], others)

    room = max(1, _OVERVIEW_READINGS // len(history))
    kept = set(sorted(checks, key=stands_out, reverse=True)[:room])
    names = {check: name for check, name in _check_names(checks).items() if check in kept}
    about = [
        name
        for name in (
            "uut_serial_number",
            "uut_lot_number",
            "station_definition",
            "fixture_serial_number",
        )
        if any(r[name] for r in history)
    ]
    table = io.StringIO()
    writer = csv.writer(table, lineterminator="\n")
    writer.writerow(["run", "started", *about, *names.values()])
    for r in history:
        cells = []
        for check in names:
            row = read.get((r["run_id"], check))
            if row is None:
                cells.append("")
                continue
            own = f" {row['measurement_unit']}" if (r["run_id"], check) in unconverted else ""
            failed = " F" if row["measurement_outcome"] == "failed" else ""
            cells.append(f"{row['measurement_value']:.5g}{own}{failed}")
        when = _station_time(r["started_at"], r["station_utc_offset_minutes"])
        writer.writerow(
            [
                short_run_id(r["run_id"]),
                when.strftime("%Y-%m-%d %H:%M") if when else "",
                *(r[name] or "" for name in about),
                *cells,
            ]
        )
    return table.getvalue(), len(checks) - len(kept)


def _entry_value(entry: dict[str, Any]) -> Recorded | None:
    """The plain value of an ``inputs`` / ``outputs`` row; ``None`` for a stored file, a
    waveform or a structure."""
    if entry["value_type"] == "int":
        return int_value(entry["value_int"], entry["value_str"])
    for name in ("value_int", "value_float", "value_bool", "value_str"):
        value = entry[name]
        if value is not None:
            return None if isinstance(value, str) and "://" in value else value
    return None


def _run_facts(runs: RunsQuery, run_ids: Sequence[str]) -> dict[str, dict[str, Recorded]]:
    """Each run's configuration and instruments, and what it recorded for the whole run."""
    ids = ", ".join(f"'{sql_escape(i)}'" for i in run_ids)
    if not ids:
        return {}
    by_run: dict[str, dict[str, Recorded]] = {}
    for run in runs._query_dicts(f"SELECT run_id, config_hash FROM runs WHERE run_id IN ({ids})"):
        if run["config_hash"]:
            by_run.setdefault(run["run_id"], {})["config_hash"] = run["config_hash"][:8]
    # What a run recorded for itself is in its file only; the index holds the steps' values.
    for run in runs._query_dicts(f"SELECT run_id, file_path FROM runs WHERE run_id IN ({ids})"):
        if not run["file_path"] or not Path(run["file_path"]).exists():
            continue
        for entry in read_run_level_values(Path(run["file_path"])):
            value = _entry_value(entry)
            if value is not None:
                by_run.setdefault(run["run_id"], {})[entry["name"]] = value
    mocked: dict[str, list[str]] = {}
    for used in runs._query_dicts(
        "SELECT DISTINCT run_id, role, serial_number, resource_name, firmware, cal_due, mocked "
        f"FROM instruments WHERE run_id IN ({ids}) ORDER BY role, resource_name, serial_number"
    ):
        facts, role = by_run.setdefault(used["run_id"], {}), used["role"]
        roles = mocked.setdefault(used["run_id"], [])
        if used["mocked"] and role not in roles:
            roles.append(role)
        for name in ("serial_number", "firmware", "cal_due"):
            if used[name]:
                facts[f"{role}.{name}"] = str(used[name])
        if not used["serial_number"] and used["resource_name"]:
            facts[f"{role}.resource_name"] = used["resource_name"]
    for run_id, roles in mocked.items():
        by_run[run_id]["mocked instruments"] = ", ".join(roles) or "none"
    return by_run


def _add_recorded(
    runs: RunsQuery,
    readings: Sequence[ConditionedReading],
    by_run: dict[str, dict[str, Recorded]],
) -> None:
    """Fill ``recorded``: what is known of the run, and what was observed with the reading.
    ``by_run`` keeps the runs already read, as each file is opened for it."""
    run_ids = list(dict.fromkeys(r.row.run_id for r in readings))
    ids = ", ".join(f"'{sql_escape(i)}'" for i in run_ids)
    if not ids:
        return
    unread = [i for i in run_ids if i not in by_run]
    by_run.update({i: {} for i in unread} | _run_facts(runs, unread))

    observed: dict[tuple[Any, ...], dict[str, Recorded]] = {}
    for entry in runs._query_dicts(
        "SELECT run_id, step_path, step_target, step_retry, vector_index, vector_outer_index, "
        "vector_retry, name, value_type, value_int, value_float, value_bool, value_str "
        f"FROM outputs WHERE run_id IN ({ids}) ORDER BY name"
    ):
        value = _entry_value(entry)
        if value is not None:
            observed.setdefault(_vector_key(entry), {})[entry["name"]] = value
    for reading in readings:
        reading.recorded = {
            **by_run.get(reading.row.run_id, {}),
            **observed.get(_vector_key(reading.row.model_dump(include=set(_VECTOR))), {}),
        }


_VECTOR = (
    "run_id",
    "step_path",
    "step_target",
    "step_retry",
    "vector_index",
    "vector_outer_index",
    "vector_retry",
)


def _vector_key(row: dict[str, Any]) -> tuple[Any, ...]:
    return tuple(row[name] for name in _VECTOR)


def load_history(
    run_id: str,
    measurement_name: str | None = None,
    *,
    data_dir: Path | str | None = None,
) -> RunHistory | None:
    """The evidence for a run's readings: every failed reading, or with ``measurement_name`` that
    measurement at every condition, passed or failed. ``None`` for an unknown run."""
    with RunsQuery(_data_dir=data_dir) as runs:
        run = runs.get(run_id)
        if run is None:
            return None
        while not runs.index_built():  # a half-read index would hide earlier units
            time.sleep(0.25)
    full_id = run.run_id or run_id

    def nothing(message: str) -> RunHistory:
        return RunHistory(
            run_id=full_id,
            uut_serial_number=run.uut_serial_number,
            message=message,
            text=message,
        )

    if run.ended_at is None:
        return nothing(f"Run {full_id} has not finished. Diagnose it when it has.")
    view = load_run_view(full_id, data_dir=data_dir)
    steps = view.steps if view else []
    recorded = [(step, m) for step in steps for m in step.measurements]
    wanted = dict.fromkeys(
        _measured(
            m.measurement_name,
            m.characteristic,
            m.uut_pin,
            step.step_path,
            _target(run.sequence_id, step.step_target),
        )
        for step, m in recorded
        if (
            m.measurement_name == measurement_name
            if measurement_name
            else m.measurement_outcome == "failed"
        )
    )

    readings: list[ReadingHistory] = []
    overview, left_out = "", 0
    if wanted:
        with MeasurementsQuery(_data_dir=data_dir) as query, RunsQuery(_data_dir=data_dir) as runs:
            by_run: dict[str, dict[str, Recorded]] = {}
            for measurement in wanted:
                rows = _readings_of(query, measurement, run)
                _add_recorded(runs, rows, by_run)
                targets = sorted(
                    (
                        r
                        for r in rows
                        if r.row.run_id == full_id
                        and (measurement_name or r.row.measurement_outcome == "failed")
                    ),
                    key=lambda r: _order(r.row),
                )
                readings.extend(reading_history(t, rows) for t in targets)
            if readings:
                overview, left_out = _overview(runs, run)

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
    first, *rest = (r.never_changed for r in readings)
    shared = {
        name: value
        for name, value in first.items()
        if all(name in other and other[name] == value for other in rest)
    }
    for reading in readings:
        reading.never_changed = {
            name: value for name, value in reading.never_changed.items() if name not in shared
        }
    return RunHistory(
        run_id=full_id,
        uut_serial_number=run.uut_serial_number,
        never_changed=shared,
        readings=readings,
        overview=overview,
        overview_checks_left_out=left_out,
        text="\n\n".join(history_text(r, run.uut_serial_number) for r in readings),
    )
