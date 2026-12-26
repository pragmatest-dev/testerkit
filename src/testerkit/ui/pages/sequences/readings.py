"""Past readings of a step, through the public query API, and what a limit makes of them.
No UI code here."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Collection
from datetime import datetime

from pydantic import BaseModel, ConfigDict, ValidationError

from testerkit.analysis.measurement_facets import FieldRef, FilterSet
from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.data._sql_helpers import has_wildcard
from testerkit.models.bounds import COMPARATOR_CHECKS
from testerkit.models.test_config import Limit
from testerkit.ui.editor import readings as kit


class Reading(BaseModel):
    """One past reading of a measurement."""

    model_config = ConfigDict(frozen=True)

    time: datetime
    value: float
    unit: str = ""
    run: str = ""
    serial: str = ""


class History(BaseModel):
    """What is past of one measurement of a step."""

    readings: list[Reading] = []
    """Oldest first."""
    full: bool = False
    """Whether there are too many readings to show."""


class Unit(BaseModel):
    """The newest run of one unit under test, as a limit sees it."""

    model_config = ConfigDict(frozen=True)

    serial: str
    """Empty for a run that names none, which counts as a unit of its own."""
    run: str
    value: float
    """With a limit, the run's vector with the least room to it."""
    passes: bool = True
    room: float | None = None
    """How far inside the limit the value is; below zero outside it."""


class Judged(BaseModel):
    """What a limit makes of the past readings of one measurement."""

    model_config = ConfigDict(frozen=True)

    unit: str = ""
    marks: list[float] = []
    """What the strip draws: with a limit one value for each run, else every reading."""
    units: list[Unit] = []
    """One for each unit under test the limit judges, the newest first."""
    unjudged: int = 0
    """The units under test recorded in another unit than the limit's, which a run would not
    compare as the strip draws them."""
    other_units: list[str] = []
    """The units those were recorded in."""


def past_readings(step: str, sequence_id: str, names: Collection[str]) -> dict[str, History]:
    """What earlier runs of ``sequence_id`` recorded in ``step``, for each of ``names`` that has
    something to show. It can take long, so a page calls it in a worker thread."""
    filters = FilterSet(string_filters={"step_name": [step]})
    found = {}
    with MeasurementsQuery() as query:
        identities = query.measurement_identities()
        recorded = {s.measurement_name for s in identities if s.step_path == step}
        for name in names:
            # a name with * or ? would be read as a pattern over other names
            if name in recorded and not has_wildcard(name):
                history = _history(query, name, filters, step, sequence_id)
                if history.readings or history.full:
                    found[name] = history
    return found


def _history(
    query: MeasurementsQuery, name: str, filters: FilterSet, step: str, sequence_id: str
) -> History:
    """The readings of one name. A query gives back one column beside the value, so the columns
    are put together by time and value, and a reading whose time and value are not its alone is
    left out. A step path and a sequence cannot be filtered on, so they are compared here.
    Of each vector of a run, only the last attempt that recorded the name is kept."""
    value = FieldRef.measurement(name)
    answers = {}
    try:
        for column in (
            "run_id",
            "step_path",
            "sequence_id",
            "uut_serial_number",
            "measurement_unit",
            "vector_outer_index",
            "vector_index",
            "step_retry",
            "vector_retry",
        ):
            rows = query.parametric(
                y=value,
                x="measurement_timestamp",
                group_by=column,
                filters=filters,
                limit=kit.ALL,
            )
            if len(rows) >= kit.ALL:
                return History(full=True)
            answers[column] = rows
    except ValidationError:  # a reading that is no number
        return History()
    timed = answers.pop("run_id")
    held = {
        column: {(str(row.x), row.y): row.group for row in rows} for column, rows in answers.items()
    }
    alone = Counter((str(row.x), row.y) for row in timed)
    attempts: defaultdict[tuple[str, ...], list[tuple[tuple[int, int], Reading]]]
    attempts = defaultdict(list)
    for row in timed:
        key = (str(row.x), row.y)
        if (
            alone[key] == 1
            and isinstance(row.x, datetime)
            and math.isfinite(row.y)
            and held["step_path"].get(key) == step
            and held["sequence_id"].get(key) == sequence_id
        ):
            vector = (row.group, held["vector_outer_index"][key], held["vector_index"][key])
            attempt = (int(held["step_retry"][key] or 0), int(held["vector_retry"][key] or 0))
            reading = Reading(
                time=row.x,
                value=row.y,
                unit=held["measurement_unit"].get(key, ""),
                run=row.group,
                serial=held["uut_serial_number"].get(key, ""),
            )
            attempts[vector].append((attempt, reading))
    readings = []
    for held_attempts in attempts.values():
        last = max(attempt for attempt, _ in held_attempts)
        readings += [reading for attempt, reading in held_attempts if attempt == last]
    return History(readings=sorted(readings, key=lambda r: r.time))


def judge(history: History, bound: Limit | None, unit: str) -> Judged:
    """The readings as numbers of ``unit`` (without one, of the newest reading's), those that
    do not convert left out, and what ``bound`` makes of them; without a bound nothing is judged.

    A run compares the number as recorded, so a reading in another unit than the limit's is
    drawn and not judged. Against a limit without a unit, the recorded number is the one.
    """
    if bound is not None and not unit:
        factors = {r.unit: [1.0] for r in history.readings}
    else:
        unit = unit or next((r.unit for r in reversed(history.readings) if r.unit), "")
        factors = {
            recorded: kit.converted([1.0], recorded, unit)
            for recorded in {r.unit for r in history.readings}
        }
    runs: defaultdict[str, list[tuple[Reading, float]]] = defaultdict(list)
    for reading in history.readings:  # oldest first
        for factor in factors[reading.unit]:
            runs[reading.run].append((reading, float(f"{reading.value * factor:.12g}")))

    def seen(value: float) -> tuple[bool, float | None]:
        if bound is None:
            return True, None
        rooms = [
            *([value - bound.low] if bound.low is not None else []),
            *([bound.high - value] if bound.high is not None else []),
        ]
        passes = COMPARATOR_CHECKS[bound.comparator.value](bound, value)
        return passes, min(rooms, default=None)

    def worst(held: list[tuple[Reading, float]]) -> tuple[Reading, float]:
        return min(held, key=lambda h: (seen(h[1])[0], seen(h[1])[1] or 0.0))

    marks: list[float] = []
    units: dict[tuple[str, str], tuple[datetime, Unit | None, set[str]]] = {}
    for run, held in runs.items():
        newest = held[-1][0]
        judged = [h for h in held if bound is None or factors[h[0].unit] == [1.0]]
        if bound is None:
            marks += [value for _, value in held]
            reading, value = held[-1]
        else:
            reading, value = worst(judged or held)
            marks.append(value)
        found = None
        if judged:
            passes, room = seen(value)
            found = Unit(serial=reading.serial, run=run, value=value, passes=passes, room=room)
        key = (newest.serial, "" if newest.serial else run)
        if key not in units or units[key][0] < newest.time:
            units[key] = (newest.time, found, {r.unit for r, _ in held} if not judged else set())
    ordered = sorted(units.values(), key=lambda u: u[0], reverse=True)
    return Judged(
        unit=unit,
        marks=marks,
        units=[found for _, found, _ in ordered if found is not None],
        unjudged=sum(found is None for _, found, _ in ordered),
        other_units=sorted({name for _, _, names in ordered for name in names}),
    )
