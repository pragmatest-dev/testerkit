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
from testerkit.config_errors import ConfigError
from testerkit.models.names_and_units import project_names_and_units, resolve_unit

logger = logging.getLogger(__name__)

SHOWN = 140  # the newest readings a strip draws
_ALL = 100_000  # an answer this long may have left newer readings out
_SCALARS = ("scalar:int", "scalar:float", "scalar:str", "scalar:bool")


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
    reading is used only where its step and measurement name have only ever meant one spec,
    and a spec only when all its readings share one unit. A condition is given to a reading
    only when its time and value are that reading's alone.
    """
    filters = FilterSet(string_filters={"uut_part_number": [part_number]})
    found: dict[str, list[tuple[datetime, Reading]]] = defaultdict(list)
    units: dict[str, set[str]] = defaultdict(set)
    with MeasurementsQuery() as query:
        specs: dict[str, dict[str, set[str | None]]] = defaultdict(lambda: defaultdict(set))
        for seen in query.measurement_identities(part=part_number):
            if seen.measurement_name and seen.step_path:
                specs[seen.measurement_name][seen.step_path].add(seen.characteristic)
        types = _input_types(query, conditions)
        for name, steps in specs.items():
            linked = {
                step: spec
                for step, seen_specs in steps.items()
                if len(seen_specs) == 1 and (spec := next(iter(seen_specs)))
            }
            if not linked:
                continue
            value = FieldRef.measurement(name)
            try:
                timed = query.parametric(
                    y=value,
                    x="measurement_timestamp",
                    group_by="step_path",
                    filters=filters,
                    limit=_ALL,
                )
                united = query.parametric(
                    y=value,
                    x="step_path",
                    group_by="measurement_unit",
                    filters=filters,
                    limit=_ALL,
                )
            except ValidationError:  # a reading without a unit: which unit is unknown
                continue
            if len(timed) >= _ALL or len(united) >= _ALL:
                continue
            recorded = _recorded(query, value, types, filters)
            alone = Counter((str(row.x), row.y) for row in timed)
            for row in united:
                if spec := linked.get(str(row.x)):
                    units[spec].add(row.group)
            for row in timed:
                spec = linked.get(row.group)
                if spec and isinstance(row.x, datetime) and math.isfinite(row.y):
                    key = (str(row.x), row.y)
                    at = recorded.get(key, {}) if alone[key] == 1 else {}
                    found[spec].append((row.x, Reading(value=row.y, conditions=at)))
    return {
        spec: (next(iter(units[spec])), [r for _, r in sorted(values, key=lambda v: v[0])])
        for spec, values in found.items()
        if len(units[spec]) == 1
    }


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
                group_by="measurement_timestamp",
                filters=filters,
                limit=_ALL,
            )
            if len(rows) >= _ALL:
                continue
            for row in rows:
                if not isinstance(row.x, (int, float, str)):
                    continue
                at: float | str | bool = bool(row.x) if value_type == "scalar:bool" else row.x
                key = (row.group, row.y)
                if found[key].setdefault(name, at) != at:
                    torn.add((key, name))
    for key, name in torn:
        found[key].pop(name, None)
    return found


def converted(values: list[float], unit: str, shown: str) -> list[float]:
    """``values`` in ``unit`` as numbers of ``shown``; none when the two do not compare."""
    if unit == shown or not unit:
        return values
    names = project_names_and_units()
    try:
        recorded, wanted = resolve_unit(unit, names), resolve_unit(shown, names)
    except ConfigError:
        return []
    if recorded.base != wanted.base:
        return []
    factor = 10.0 ** (recorded.exponent - wanted.exponent)
    return [float(f"{value * factor:.12g}") for value in values]
