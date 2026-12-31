"""Past readings of a part's specs, through the public query API."""

from __future__ import annotations

import logging
import math
from collections import Counter, defaultdict
from collections.abc import Collection
from datetime import datetime

from pydantic import BaseModel, ConfigDict, ValidationError

from testerkit.analysis.measurement_facets import FieldRef, FieldRole, FilterSet
from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.ui.editor.readings import ALL

logger = logging.getLogger(__name__)

SHOWN = 140  # the newest readings a strip draws
_SCALARS = ("int", "float", "str", "bool")


class Reading(BaseModel):
    """One past reading and the conditions it was recorded at."""

    model_config = ConfigDict(frozen=True)

    value: float
    conditions: dict[str, float | str | bool] = {}


def past_readings(
    part_number: str, conditions: Collection[str] = ()
) -> dict[str, tuple[str, list[Reading]]]:
    """For each spec of the part: the unit its readings were recorded in, and the readings,
    oldest first, each with what it recorded of ``conditions``.

    A reading names its spec, but the query gives back one such column at a time. So a
    reading is used only where its test and measurement name have only ever meant one spec,
    and a spec only when all its readings share one unit. The test is the step; where tests of
    several files share a step path, it is the step and its file and function. A condition is
    given to a reading only when its time and value are that reading's alone.
    """
    filters = FilterSet(string_filters={"uut_part_number": [part_number]})
    found: dict[str, list[tuple[datetime, Reading]]] = defaultdict(list)
    units: dict[str, set[str]] = defaultdict(set)
    with MeasurementsQuery() as query:
        # By name, then (step path, step_target); the target is "" for a step of a sequence.
        specs: dict[str, dict[tuple[str, str], set[str | None]]]
        specs = defaultdict(lambda: defaultdict(set))
        for seen in query.measurement_identities(uut_part_number=part_number):
            if seen.measurement_name and seen.step_path:
                test = (seen.step_path, seen.step_target or "")
                specs[seen.measurement_name][test].add(seen.characteristic)
        types = _input_types(query, conditions)
        for name, steps in specs.items():
            linked = {
                test: spec
                for test, seen_specs in steps.items()
                if len(seen_specs) == 1 and (spec := next(iter(seen_specs)))
            }
            if not linked:
                continue
            value = FieldRef.measurement(name)
            try:
                timed = query.parametric(
                    y=value,
                    x="measured_at",
                    group_by="step_path",
                    filters=filters,
                    limit=ALL,
                )
                united = query.parametric(
                    y=value,
                    x="step_path",
                    group_by="measurement_unit",
                    filters=filters,
                    limit=ALL,
                )
            except ValidationError:  # a reading without a unit: which unit is unknown
                continue
            if len(timed) >= ALL or len(united) >= ALL:
                continue
            recorded = _recorded(query, value, types, filters)
            alone = Counter((str(row.x), row.y) for row in timed)
            tests_of = Counter(path for path, _ in steps)
            shared = {path for path, tests in tests_of.items() if tests > 1}
            own = _columns(query, value, filters) if shared else {}
            only = {path: target for path, target in steps if path not in shared}
            for row in united:
                path = str(row.x)
                if path not in shared and (spec := linked.get((path, only.get(path, "")))):
                    units[spec].add(row.group)
            for row in timed:
                key = (str(row.x), row.y)
                path, unit = row.group, None
                if path not in shared:
                    spec = linked.get((path, only.get(path, "")))
                elif alone[key] == 1:  # which of the tests read it
                    held = own.get(key, {})
                    test = "" if held.get("sequence_id") else held.get("step_target", "")
                    spec, unit = linked.get((path, test)), held.get("measurement_unit", "")
                else:
                    spec = None
                if spec and isinstance(row.x, datetime) and math.isfinite(row.y):
                    if unit is not None:
                        units[spec].add(unit)
                    at = recorded.get(key, {}) if alone[key] == 1 else {}
                    found[spec].append((row.x, Reading(value=row.y, conditions=at)))
    return {
        spec: (next(iter(units[spec])), [r for _, r in sorted(values, key=lambda v: v[0])])
        for spec, values in found.items()
        if len(units[spec]) == 1
    }


def _columns(
    query: MeasurementsQuery, value: FieldRef, filters: FilterSet
) -> dict[tuple[str, float], dict[str, str]]:
    """By time and value of a reading of ``value``, what tells its test and unit."""
    found: dict[tuple[str, float], dict[str, str]] = defaultdict(dict)
    for column in ("step_target", "sequence_id", "measurement_unit"):
        for row in query.parametric(
            y=value, x="measured_at", group_by=column, filters=filters, limit=ALL
        ):
            found[str(row.x), row.y][column] = row.group
    return found


def _input_types(query: MeasurementsQuery, names: Collection[str]) -> dict[str, list[str]]:
    """The recorded types of the inputs called one of ``names``."""
    if not names:
        return {}
    return {
        field.name: [t for t in field.value_types if t in _SCALARS]
        for field in query.describe_columns().fields
        if field.role is FieldRole.INPUT and field.name in names
    }


def _recorded(
    query: MeasurementsQuery,
    value: FieldRef,
    types: dict[str, list[str]],
    filters: FilterSet,
) -> dict[tuple[str, float], dict[str, float | str | bool]]:
    """By time and value of a reading of ``value``, the conditions recorded with it."""
    found: dict[tuple[str, float], dict[str, float | str | bool]] = defaultdict(dict)
    torn: set[tuple[tuple[str, float], str]] = set()
    for name, recorded_types in types.items():
        for value_type in recorded_types:
            rows = query.parametric(
                y=value,
                x=FieldRef.input(name, value_type),
                group_by="measured_at",
                filters=filters,
                limit=ALL,
            )
            if len(rows) >= ALL:
                continue
            for row in rows:
                if not isinstance(row.x, (int, float, str)):
                    continue
                at: float | str | bool = bool(row.x) if value_type == "bool" else row.x
                key = (row.group, row.y)
                if found[key].setdefault(name, at) != at:
                    torn.add((key, name))
    for key, name in torn:
        found[key].pop(name, None)
    return found
