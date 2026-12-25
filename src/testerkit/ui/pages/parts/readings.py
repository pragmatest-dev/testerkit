"""Past readings of a part's specs, through the public query API."""

from __future__ import annotations

import logging
import math
from collections import defaultdict
from datetime import datetime

from pydantic import ValidationError

from testerkit.analysis.measurement_facets import FieldRef, FilterSet
from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.config_errors import ConfigError
from testerkit.models.names_and_units import project_names_and_units, resolve_unit

logger = logging.getLogger(__name__)

SHOWN = 140  # the newest readings a strip draws
_ALL = 100_000  # an answer this long may have left newer readings out


def past_readings(part_number: str) -> dict[str, tuple[str, list[float]]]:
    """For each spec of the part: the unit its readings were recorded in, and the newest
    values.

    A reading names its spec, but the query gives back one such column at a time. So a
    reading is used only where its step and measurement name have only ever meant one spec,
    and a spec only when all its readings share one unit.
    """
    filters = FilterSet(string_filters={"uut_part_number": [part_number]})
    found: dict[str, list[tuple[datetime, float]]] = defaultdict(list)
    units: dict[str, set[str]] = defaultdict(set)
    with MeasurementsQuery() as query:
        specs: dict[str, dict[str, set[str | None]]] = defaultdict(lambda: defaultdict(set))
        for seen in query.measurement_identities(part=part_number):
            if seen.measurement_name and seen.step_path:
                specs[seen.measurement_name][seen.step_path].add(seen.characteristic)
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
            for row in united:
                if spec := linked.get(str(row.x)):
                    units[spec].add(row.group)
            for row in timed:
                spec = linked.get(row.group)
                if spec and isinstance(row.x, datetime) and math.isfinite(row.y):
                    found[spec].append((row.x, row.y))
    return {
        spec: (next(iter(units[spec])), [v for _, v in sorted(values)[-SHOWN:]])
        for spec, values in found.items()
        if len(units[spec]) == 1
    }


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
