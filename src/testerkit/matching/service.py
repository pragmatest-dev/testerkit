"""Capability matching service.

Provides deterministic matching between part requirements and station capabilities.
This is the core service layer that the UI, API, and MCP tools all use.

Key concepts:
- Parts define characteristics (PartCharacteristic extends Capability)
- Instruments define capabilities (InstrumentCapability extends Capability)
- Both share the same base: function + direction + parameters + specs
- Direction pairing happens here: UUT OUTPUT ↔ Instrument INPUT
- Matching is multi-tier: function → direction → range → accuracy → resolution
- Ranges and conditions are compared whole, from a part's signals and its bands
- A measuring channel may serve several requirements; a source serves one
"""

from __future__ import annotations

import itertools
import logging
import math
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from testerkit.models.catalog import InstrumentDefinition
    from testerkit.models.station import StationDefinition

from pydantic import BaseModel, Field

from testerkit.models.bounds import describe_bound, describe_quantity
from testerkit.models.capability import (
    AccuracySpec,
    Attribute,
    Condition,
    Control,
    InstrumentCapability,
    ListSpec,
    PartBand,
    PointSpec,
    RangeSpec,
    ResolutionSpec,
    Signal,
    SpecBand,
    describe_values,
    select_band,
    to_standard_unit,
)
from testerkit.models.enums import Direction, MatchDepth, MeasurementFunction
from testerkit.models.names_and_units import project_names_and_units, resolve_unit
from testerkit.models.part import PartCharacteristic, PartDefinition
from testerkit.models.test_config import is_switch
from testerkit.store import (
    get_part,
    get_station,
    list_catalog_entries,
    list_stations,
    resolve_catalog_ref,
)

logger = logging.getLogger(__name__)


class CapabilityRequirement(BaseModel):
    """A required instrument capability derived from a part characteristic."""

    capability: PartCharacteristic
    characteristic_name: str  # Which part characteristic this came from
    pins: list[str] = Field(default_factory=list)  # UUT pins for traceability

    # Convenience accessors
    @property
    def function(self) -> MeasurementFunction:
        return self.capability.function

    @property
    def direction(self) -> Direction:
        return self.capability.direction

    @property
    def signals(self) -> dict[str, Signal]:
        return self.capability.signals

    @property
    def conditions(self) -> dict[str, Condition]:
        return self.capability.conditions

    @property
    def attributes(self) -> dict[str, Attribute]:
        return self.capability.attributes


class StationCapability(BaseModel):
    """A capability provided by a station instrument."""

    capability: InstrumentCapability
    instrument_type: str  # Which instrument type provides this
    role: str  # Role name in the station config
    channel: str | None = None  # Specific channel this capability is on

    # Convenience accessors
    @property
    def function(self) -> MeasurementFunction:
        return self.capability.function

    @property
    def direction(self) -> Direction:
        return self.capability.direction

    @property
    def signals(self) -> dict[str, Signal]:
        return self.capability.signals

    @property
    def conditions(self) -> dict[str, Condition]:
        return self.capability.conditions

    @property
    def controls(self) -> dict[str, Control]:
        return self.capability.controls

    @property
    def attributes(self) -> dict[str, Attribute]:
        return self.capability.attributes

    @property
    def name(self) -> str:
        return f"{self.capability.function.value}_{self.capability.direction.value}"

    @property
    def readback(self) -> bool:
        return self.capability.readback


class CapabilityMatch(BaseModel):
    """Result of matching a single requirement to a capability."""

    requirement: CapabilityRequirement
    matched_by: StationCapability | None = None
    satisfied: bool = False
    # Operating points the matched capability's bands leave unspecified.
    unspecified: list[str] = Field(default_factory=list)
    unchecked: list[str] = Field(default_factory=list)


class MatchResult(BaseModel):
    """Result of matching all requirements against available capabilities."""

    compatible: bool = False
    matches: list[CapabilityMatch] = Field(default_factory=list)
    missing: list[CapabilityRequirement] = Field(default_factory=list)
    unused: list[StationCapability] = Field(default_factory=list)
    # Points whose bands use a condition the part does not give: can't check (Y207).
    unchecked: list[str] = Field(default_factory=list)
    # Every unspecified operating point, as text; the run decides warning or error.
    problems: list[str] = Field(default_factory=list)
    # One meter for several readings, and readings by a supply's readback (Y313).
    notes: list[str] = Field(default_factory=list)


class StationMatch(BaseModel):
    """Summary of a station's compatibility with a part."""

    station_id: str
    station_name: str
    compatible: bool
    match_result: MatchResult


class PartialStationMatch(BaseModel):
    """Summary of a station's partial compatibility with a part.

    Used for procurement planning - shows what's available and what's missing.
    """

    station_id: str
    station_name: str
    location: str | None = None
    coverage_pct: int  # Percentage of requirements satisfied (0-100)
    satisfied_count: int
    total_count: int
    missing: list[str] = Field(default_factory=list)  # Human-readable missing capabilities


class MatchStationRow(BaseModel):
    """One station's coverage of a part in ``GET /match?part_definition=X``."""

    id: str
    name: str | None = None
    location: str | None = None
    coverage: int
    satisfied: int
    total: int
    missing: list[str]
    problems: list[str] = []
    unchecked: list[str] = []
    notes: list[str] = []


class MatchedBy(BaseModel):
    """The station capability that covers a requirement."""

    role: str
    capability: str
    channel: str | None = None
    readback: bool = False


class RequirementMatch(BaseModel):
    """One requirement and what covers it (``None``: nothing does)."""

    characteristic: str | None = None
    function: str
    direction: str
    matched_by: MatchedBy | None = None


class MatchSingleResponse(MatchStationRow):
    """``GET /match?part_definition=X&station_definition=Y`` — that station's row plus what
    covers each requirement (Y218 (47))."""

    compatible: bool
    matches: list[RequirementMatch]


class MatchBuckets(BaseModel):
    """Stations grouped by how much of the part they cover."""

    compatible: list[MatchStationRow]
    partial: list[MatchStationRow]
    incompatible: list[MatchStationRow]


class MatchAllResponse(BaseModel):
    """``GET /match?part_definition=X`` — all-stations match result."""

    part_id: str
    stations: MatchBuckets


# -----------------------------------------------------------------------------
# Capability Extraction
# -----------------------------------------------------------------------------


def _directions_compatible_direct(required_dir: Direction, instrument_dir: Direction) -> bool:
    """Check direct direction match (requirement specifies instrument direction).

    BIDIR on either side matches anything; otherwise directions must match exactly.
    """
    if instrument_dir == Direction.BIDIR or required_dir == Direction.BIDIR:
        return True
    return required_dir == instrument_dir


def directions_compatible(part_dir: Direction, instrument_dir: Direction) -> bool:
    """Check if part and instrument directions are compatible for matching.

    Direction pairing rules:
    - UUT OUTPUT → Instrument INPUT (measure what UUT provides)
    - UUT INPUT → Instrument OUTPUT (source what UUT needs)
    - UUT BIDIR → Instrument BIDIR only
    - Instrument BIDIR satisfies any part direction
    """
    if instrument_dir == Direction.BIDIR:
        return True
    if part_dir == Direction.OUTPUT:
        return instrument_dir == Direction.INPUT
    if part_dir == Direction.INPUT:
        return instrument_dir == Direction.OUTPUT
    if part_dir == Direction.BIDIR:
        return instrument_dir == Direction.BIDIR
    if part_dir == Direction.TRANSFORM:
        return instrument_dir == Direction.TRANSFORM
    return False


def get_required_capabilities(part: PartDefinition) -> list[CapabilityRequirement]:
    """Derive required instrument capabilities from part characteristics.

    Wraps each PartCharacteristic directly — no lossy conversion.
    Direction pairing happens in capability_satisfies() via directions_compatible().
    """
    requirements = []

    for char_name, char in part.characteristics.items():
        requirements.append(
            CapabilityRequirement(
                capability=char,
                characteristic_name=char_name,
                pins=_pins(part, char),
            )
        )

    return requirements


def _pins(part: PartDefinition, char: PartCharacteristic) -> list[str]:
    """The pins a characteristic is read at, also when it names a net or a bus; a net or bus
    without pins stands for itself."""
    if char.resolved_pins:
        return char.resolved_pins
    if char.net:
        return [name for name, pin in part.pins.items() if pin.net == char.net] or [char.net]
    group = part.signal_groups.get(char.signal_group or "")
    if group and group.signals:
        return [signal.pin for signal in group.signals]
    return [char.signal_group] if char.signal_group else []


def get_station_capabilities(station_config: StationDefinition) -> list[StationCapability]:
    """Extract all capabilities from a station's instruments.

    Iterates through the station's instruments, loads each instrument's
    library definition, and extracts capabilities. Each capability is
    expanded into per-channel entries so matching can allocate individual
    channels.

    Args:
        station_config: StationDefinition model.
    """
    capabilities = []
    instruments = station_config.instruments or {}

    for inst_name, inst_config in instruments.items():
        inst_type = inst_config.type
        definition = inst_config.definition

        if not inst_type:
            continue

        if definition:
            _add_catalog_capabilities(definition, inst_type, inst_name, capabilities)
        else:
            logger.warning(
                "Instrument '%s' (type=%s) has no definition — skipping capability resolution",
                inst_name,
                inst_type,
            )

    return capabilities


def _expand_capability(
    cap: InstrumentCapability,
    inst_type: str,
    inst_name: str,
    capabilities: list[StationCapability],
) -> None:
    """Expand an InstrumentCapability into per-channel StationCapability entries."""
    if cap.resolved_channels:
        for ch in cap.resolved_channels:
            capabilities.append(
                StationCapability(
                    capability=cap,
                    instrument_type=inst_type,
                    role=inst_name,
                    channel=ch,
                )
            )
    else:
        capabilities.append(
            StationCapability(
                capability=cap,
                instrument_type=inst_type,
                role=inst_name,
            )
        )


def _add_catalog_capabilities(
    definition: str,
    inst_type: str,
    inst_name: str,
    capabilities: list[StationCapability],
) -> None:
    """Add capabilities from an instrument definition, expanded per-channel."""
    entry = resolve_catalog_ref(definition)
    if entry:
        for cap in entry.capabilities:
            _expand_capability(cap, inst_type, inst_name, capabilities)


# -----------------------------------------------------------------------------
# Matching Logic
# -----------------------------------------------------------------------------


def capability_satisfies(
    station_cap: StationCapability,
    required: CapabilityRequirement,
    depth: MatchDepth = MatchDepth.RANGE,
    direct_direction: bool = False,
) -> bool:
    """Check if a station capability satisfies a requirement.

    Matching tiers (controlled by depth):
    1. FUNCTION: MeasurementFunction must match
    2. DIRECTION: Direction must match (or station capability is BIDIR)
    3. RANGE: Parameter ranges must contain required values/ranges
    4. ACCURACY: Instrument accuracy must be better than required
    5. RESOLUTION: Instrument resolution must be at least required

    Args:
        direct_direction: If True, requirement specifies the instrument
            capability directly (e.g. "I need an input instrument" matches
            input instruments). If False (default), uses part↔instrument
            pairing (OUTPUT↔INPUT, etc.).
    """
    # Tier 1: Function must match
    if station_cap.function != required.function:
        return False
    if depth == MatchDepth.FUNCTION:
        return True

    # Tier 2: Direction compatibility
    if direct_direction:
        # Direct: requirement specifies what the instrument must be
        # (same-direction match: INPUT→INPUT, OUTPUT→OUTPUT, BIDIR matches all)
        if not _directions_compatible_direct(required.direction, station_cap.direction):
            return False
    else:
        # Part↔instrument pairing (OUTPUT↔INPUT, etc.)
        if not directions_compatible(required.direction, station_cap.direction):
            return False
    if depth == MatchDepth.DIRECTION:
        return True

    # Tier 3: values and conditions, as whole ranges
    if not _compare(station_cap, required).covered:
        return False

    if depth == MatchDepth.RANGE:
        return True

    operating_point = _build_operating_point(
        required.signals, required.conditions, station_cap.controls
    )

    # Tier 4: Accuracy check
    for measure_name, req_measure in required.signals.items():
        inst_measure = station_cap.signals.get(measure_name)
        if inst_measure is None:
            continue

        req_acc = _get_accuracy_at(req_measure, operating_point)
        inst_acc = _get_accuracy_at(inst_measure, operating_point)
        if req_acc is not None and inst_acc is not None:
            if not _accuracy_sufficient(inst_acc, req_acc):
                return False
    if depth == MatchDepth.ACCURACY:
        return True

    # Tier 5: Resolution check
    for measure_name, req_measure in required.signals.items():
        inst_measure = station_cap.signals.get(measure_name)
        if inst_measure is None:
            continue
        req_res = _get_resolution_at(req_measure, operating_point)
        inst_res = _get_resolution_at(inst_measure, operating_point)
        if req_res is not None and inst_res is not None:
            if not _resolution_sufficient(inst_res, req_res):
                return False

    return True


def _build_operating_point(
    signals: dict[str, Signal],
    conditions: dict[str, Condition] | None = None,
    controls: dict[str, Control] | None = None,
) -> dict[str, float | str | bool]:
    """Extract operating point values from requirement signals, conditions, and controls.

    Numbers are in the base unit of their quantity, the unit the bands are compared in.
    """
    point: dict[str, float | str | bool] = {}
    for name, m in signals.items():
        unit = m.unit or (m.range.unit if m.range is not None else None)
        if m.value is not None:
            point[name] = to_standard_unit(m.value, unit)
        elif m.range is not None:
            number = _range_point(m.range)
            if number is not None:
                point[name] = to_standard_unit(number, unit)
    if conditions:
        for name, c in conditions.items():
            if c.range is not None:
                number = _range_point(c.range)
                if number is not None:
                    point[name] = to_standard_unit(number, c.unit or c.range.unit)
    if controls:
        for name, ctrl in controls.items():
            if name not in point and ctrl.default is not None:
                default = ctrl.default
                if isinstance(default, (int, float)) and not isinstance(default, bool):
                    unit = ctrl.unit or (ctrl.range.unit if ctrl.range is not None else None)
                    default = to_standard_unit(default, unit)
                point[name] = default
    return point


def _range_point(range_: RangeSpec) -> float | None:
    """The middle of a range, or its one given bound."""
    if range_.low is not None and range_.high is not None:
        return (range_.low + range_.high) / 2
    if range_.low is not None:
        return range_.low
    return range_.high


def get_spec_at(measure: Signal, operating_point: dict[str, float | str | bool]) -> SpecBand | None:
    """Find the SpecBand that applies at the given operating point.

    Returns None if no band matches (caller should use top-level defaults).
    Multiple ``when`` keys are ANDed — all must match.
    """
    if not measure.bands:
        return None
    return select_band(measure.bands, operating_point)


def _get_spec_field(
    measure: Signal,
    field: str,
    operating_point: dict[str, float | str | bool],
) -> Any:
    """Get a spec field at an operating point, falling back to top-level.

    Checks the matching SpecBand first; if the field is None or missing,
    returns the top-level value from the Signal itself.
    """
    band = get_spec_at(measure, operating_point)
    if band is not None:
        band_val = getattr(band, field, None)
        if band_val is not None:
            return band_val
    return getattr(measure, field, None)


def _get_accuracy_at(
    measure: Signal,
    operating_point: dict[str, float | str | bool],
) -> AccuracySpec | None:
    return _get_spec_field(measure, "accuracy", operating_point)


def _get_resolution_at(
    measure: Signal,
    operating_point: dict[str, float | str | bool],
) -> ResolutionSpec | None:
    return _get_spec_field(measure, "resolution", operating_point)


def _accuracy_sufficient(inst: AccuracySpec, req: AccuracySpec) -> bool:
    """Check if instrument accuracy is better than (<=) required.

    Lower values = better accuracy. Each component checked independently;
    instrument must be better on every specified component.
    """
    if req.pct_reading is not None and inst.pct_reading is not None:
        if inst.pct_reading > req.pct_reading:
            return False
    if req.pct_range is not None and inst.pct_range is not None:
        if inst.pct_range > req.pct_range:
            return False
    if req.absolute is not None and inst.absolute is not None:
        if inst.absolute > req.absolute:
            return False
    return True


def _resolution_sufficient(inst: ResolutionSpec, req: ResolutionSpec) -> bool:
    """Check if instrument resolution meets or exceeds required.

    Higher bits/digits = better. Lower absolute value = better.
    """
    if req.bits is not None and inst.bits is not None:
        if inst.bits < req.bits:
            return False
    if req.digits is not None and inst.digits is not None:
        if inst.digits < req.digits:
            return False
    if req.value is not None and inst.value is not None:
        # Lower absolute resolution value = finer resolution = better
        if inst.value > req.value:
            return False
    return True


def _standard_bounds(range_: RangeSpec) -> tuple[float | None, float | None]:
    """A range's bounds in the standard unit of its quantity."""
    low = None if range_.low is None else to_standard_unit(range_.low, range_.unit)
    high = None if range_.high is None else to_standard_unit(range_.high, range_.unit)
    return low, high


def describe_requirement(requirement: CapabilityRequirement) -> str:
    """A requirement in words: its function, direction and each signal's required range; for
    one written only in bands, their values and conditions."""
    parts = [f"{requirement.function.value} {requirement.direction.value}"]
    for name, signal in requirement.signals.items():
        if signal.range is not None:
            rng = signal.range
            parts.append(
                f"{name} "
                + describe_bound(rng.low, rng.high, rng.comparator.value, rng.unit, "range")
            )
    if all(s.value is None and s.range is None for s in requirement.signals.values()):
        bands = _describe_bands(requirement)
        if bands:
            parts.append(bands)
    return ", ".join(parts)


def _describe_bands(requirement: CapabilityRequirement) -> str:
    """The values a part's bands state, each with its conditions: ``500 V at load 1``."""
    texts = []
    for band in getattr(requirement.capability, "bands", []):
        if not isinstance(band, PartBand):
            continue
        unit = band.unit or requirement.capability.unit or ""
        if band.low is not None and band.high is not None:
            value = f"{describe_quantity(band.low, unit)} to {describe_quantity(band.high, unit)}"
        elif band.high is not None:
            value = f"up to {describe_quantity(band.high, unit)}"
        elif band.low is not None:
            value = f"from {describe_quantity(band.low, unit)}"
        elif isinstance(band.nominal, (int, float)):
            value = describe_quantity(band.nominal, unit)
        else:
            continue
        conditions = {
            name: _describe_condition(c.range, c.options, c.unit)
            for name, c in requirement.conditions.items()
        } | {name: _describe_condition(spec) for name, spec in band.when.items()}
        at = ", ".join(f"{name} {text}" for name, text in conditions.items() if text)
        texts.append(f"{value} at {at}" if at else value)
    return "; ".join(dict.fromkeys(texts))


def _describe_condition(
    spec: Any, options: list[Any] | None = None, unit: str | None = None
) -> str:
    """One condition of a part, in the unit it is written in."""
    if isinstance(spec, RangeSpec):
        unit = unit or spec.unit
        if spec.low is not None and spec.high is not None and spec.low != spec.high:
            return f"{describe_quantity(spec.low, unit)} to {describe_quantity(spec.high, unit)}"
        end = spec.low if spec.low is not None else spec.high
        return describe_quantity(end, unit) if end is not None else ""
    if isinstance(spec, PointSpec):
        return describe_quantity(spec.value, spec.unit)
    if isinstance(spec, ListSpec):
        spec, unit = spec.values, spec.unit
    if spec is None:
        spec = options or []
    members = spec if isinstance(spec, list) else [spec]
    return " or ".join(
        describe_quantity(m, unit or "") if isinstance(m, float) else str(m) for m in members
    )


def _names(names: Iterable[str]) -> str:
    """``a``, ``b`` in backticks, sorted; "nothing" when there are none (Y218 (32))."""
    return ", ".join(f"`{name}`" for name in sorted(names)) or "nothing"


# -----------------------------------------------------------------------------
# Comparison of one requirement with one capability (Y313)
# -----------------------------------------------------------------------------

#: A needed value: the two ends of a range (equal for one value), or the members of a set.
_Need = tuple[float, float] | tuple[str | float | bool, ...] | list[str | float | bool]


class _Fit(BaseModel):
    """How one capability compares with one requirement."""

    lacks: bool = False  # a signal or a value the instrument does not have
    beyond: list[str] = Field(default_factory=list)  # outside all the instrument states
    gaps: list[str] = Field(default_factory=list)
    unchecked: list[str] = Field(default_factory=list)

    @property
    def covered(self) -> bool:
        return not (self.lacks or self.beyond)


def _interval(
    low: float | None, high: float | None, unit: str | None
) -> tuple[float, float] | None:
    """The ends a part gives, in the base unit; one given end stands for both."""
    ends = [to_standard_unit(v, unit) for v in (low, high) if v is not None]
    return (ends[0], ends[-1]) if ends else None


def _signal_need(signal: Signal) -> tuple[float, float] | None:
    unit = signal.unit or (signal.range.unit if signal.range is not None else None)
    if signal.value is not None:
        return _interval(signal.value, None, unit)
    if signal.range is not None:
        return _interval(signal.range.low, signal.range.high, unit)
    return None


def _signal_unit(signal: Signal) -> str | None:
    """The unit an instrument's signal is written in."""
    units = [signal.unit, signal.range.unit if signal.range else None]
    for band in signal.bands or []:
        units += [band.unit, band.range.unit if band.range else None]
    return next((unit for unit in units if unit), None)


def _condition_needs(required: CapabilityRequirement) -> dict[str, _Need]:
    needs: dict[str, _Need] = {}
    for name, condition in required.conditions.items():
        if condition.range is not None:
            found = _interval(
                condition.range.low, condition.range.high, condition.unit or condition.range.unit
            )
            if found:
                needs[name] = found
        elif condition.options:
            needs[name] = list(condition.options)
    return needs


def _when_need(spec: Any) -> _Need | None:
    """One ``when:`` entry of a part's band as a needed value."""
    if isinstance(spec, RangeSpec):
        return _interval(spec.low, spec.high, spec.unit)
    if isinstance(spec, PointSpec):
        return _interval(spec.value, None, spec.unit)
    if isinstance(spec, ListSpec):
        return [_when_member(v, spec.unit) for v in spec.values]
    if isinstance(spec, list):
        return list(spec)
    if isinstance(spec, (int, float)) and not isinstance(spec, bool):
        return (float(spec), float(spec))
    return [spec]


def _when_member(value: str | float | bool, unit: str) -> str | float | bool:
    if isinstance(value, (str, bool)):
        return value
    return to_standard_unit(value, unit)


def _needs(
    station_cap: StationCapability, required: CapabilityRequirement
) -> tuple[list[tuple[str | None, tuple[float, float] | None, dict[str, _Need]]], list[str]]:
    """What the part needs of the capability, as ``(signal, value, conditions)``.

    One entry per signal of the part and one per band that states a number. A band names no
    signal: the instrument's signal that measures the same quantity is taken, and with none
    or several the second list says why it can't be checked.
    """
    conditions = _condition_needs(required)
    needs: list[tuple[str | None, tuple[float, float] | None, dict[str, _Need]]] = [
        (name, _signal_need(signal), conditions) for name, signal in required.signals.items()
    ]
    unmatched: list[str] = []
    names = project_names_and_units()
    for band in getattr(required.capability, "bands", []):
        if not isinstance(band, PartBand):
            continue
        unit = band.unit or required.capability.unit
        value = _interval(band.low, band.high, unit)
        if value is None and isinstance(band.nominal, (int, float)):
            value = _interval(band.nominal, None, unit)
        if value is None:  # only `typical` (never judged) or a word: nothing to compare
            continue
        at = dict(conditions)
        for name, spec in band.when.items():
            need = _when_need(spec)
            if need is not None:
                at[name] = need
        quantity = resolve_unit(unit, names).quantity if unit else None
        same = [
            name
            for name, signal in station_cap.signals.items()
            if (found := _signal_unit(signal)) and resolve_unit(found, names).quantity == quantity
        ]
        if quantity is not None and len(same) == 1:
            needs.append((same[0], value, at))
            continue
        if not unit:
            unmatched.append("the part's bands name no unit")
        else:
            count = "several signals" if same else "no signal"
            unmatched.append(
                f"the part's bands are in {unit}; the instrument has {count} of that quantity"
            )
        needs.append((None, None, at))
    if not needs:
        needs.append((None, None, conditions))
    return needs, unmatched


def _stated(
    station_cap: StationCapability, name: str, signal: Signal | None
) -> tuple[bool, list[Any]]:
    """What the instrument states about the condition *name*: whether it limits it, and how.

    ``conditions``, ``controls`` and signals state a limit. Bands state one only where the
    signal has no top-level value to fall back on and every band names the condition.
    """
    stated: list[Any] = []
    for entry in (
        station_cap.conditions.get(name),
        station_cap.controls.get(name),
        station_cap.signals.get(name),
    ):
        if entry is None:
            continue
        if entry.range is not None:
            stated.append(entry.range)
        stated += getattr(entry, "options", None) or []
    measures = [signal] if signal is not None else list(station_cap.signals.values())
    bands = [band for measure in measures for band in measure.bands or []]
    fallback = signal is not None and bool(signal.range or signal.accuracy or signal.resolution)
    in_bands = [band.when[name] for band in bands if name in band.when]
    if stated:
        return True, stated + in_bands
    if in_bands and not fallback and len(in_bands) == len(bands):
        return True, in_bands
    return False, []


def _span(stated: list[Any]) -> tuple[float, float, set[Any]]:
    """The whole numeric span of the statements, and the words among them."""
    lows: list[float] = []
    highs: list[float] = []
    words: set[Any] = set()
    for spec in stated:
        if isinstance(spec, RangeSpec):
            low, high = _standard_bounds(spec)
            lows.append(-math.inf if low is None else low)
            highs.append(math.inf if high is None else high)
            continue
        need = _when_need(spec)
        for member in need if need is not None else ():
            if isinstance(member, (str, bool)):
                words.add(member)
            else:
                lows.append(member)
                highs.append(member)
    return min(lows, default=math.inf), max(highs, default=-math.inf), words


def _within(need: _Need, stated: list[Any]) -> bool:
    low, high, words = _span(stated)
    if isinstance(need, tuple) and len(need) == 2 and not isinstance(need[0], str):
        return low <= float(need[0]) and float(need[1]) <= high
    return all(
        member in words if isinstance(member, (str, bool)) else low <= member <= high
        for member in need
    )


def _beyond(name: str, need: _Need, stated: list[Any]) -> str:
    """Why *need* is not covered: what it asks for, and what the instrument states."""
    if isinstance(need, tuple) and not isinstance(need[0], str):
        low, high = float(need[0]), float(need[1])
        asked = f"{low:g}" if low == high else f"{low:g} to {high:g}"
    else:
        asked = " or ".join(str(member) for member in need)
    low, high, words = _span(stated)
    if words:
        has = ", ".join(sorted(str(word) for word in words))
    elif math.isinf(low):
        has = f"up to {high:g}"
    elif math.isinf(high):
        has = f"from {low:g}"
    else:
        has = f"{low:g} to {high:g}"
    return f"not covered at {name}={asked}; the instrument states {name} {has}"


def _samples(need: _Need, name: str, bands: Sequence[SpecBand]) -> list[Any]:
    """Values that stand for the whole of *need*: its ends, the band edges inside it, and
    one value between each two of those."""
    if isinstance(need, list):
        return need
    low, high = float(need[0]), float(need[1])
    edges = {low, high}
    for band in bands:
        if name in band.when:
            found = _when_need(band.when[name])
            edges.update(float(v) for v in found or () if not isinstance(v, str) and low < v < high)
    ordered = sorted(edges)
    return sorted(edges | {(a + b) / 2 for a, b in zip(ordered, ordered[1:])})


def _outside_range(value: float, range_: RangeSpec) -> bool:
    low, high = _standard_bounds(range_)
    return (low is not None and value < low) or (high is not None and value > high)


def _compare(station_cap: StationCapability, required: CapabilityRequirement) -> _Fit:
    """Compare the needed values and conditions, whole, with what the instrument states."""
    fit = _Fit()
    needs, unmatched = _needs(station_cap, required)
    prefix = f"{station_cap.role} {station_cap.name}"
    for why in unmatched:
        fit.unchecked.append(f"{prefix}: can't check: {why}")

    for signal_name, value, conditions in needs:
        signal = station_cap.signals.get(signal_name) if signal_name else None
        if signal_name and signal is None:
            if value is not None:
                fit.lacks = True
                continue
            signal_name = None  # nothing to compare, but its conditions still count
        label = f"{prefix} {signal_name}: " if signal_name else f"{prefix}: "
        for name, need in conditions.items():
            limits, stated = _stated(station_cap, name, signal)
            if limits and not _within(need, stated):
                fit.beyond.append(label + _beyond(name, need, stated))

        given: dict[str, _Need] = dict(conditions)
        if signal_name and value is not None:
            given = {signal_name: value, **conditions} | {signal_name: value}
        for name, control in station_cap.controls.items():
            if name not in given and control.default is not None:
                default = control.default
                if not isinstance(default, (str, bool)):
                    unit = control.unit or (control.range.unit if control.range else None)
                    default = to_standard_unit(default, unit)
                given[name] = [default]

        fallback = signal is not None and bool(signal.range or signal.accuracy or signal.resolution)
        bands = (signal.bands or []) if signal is not None else []
        used = set() if fallback else {key for band in bands for key in band.when}
        lacking = (used | station_cap.conditions.keys()) - given.keys()
        known = {
            *station_cap.conditions,
            *station_cap.controls,
            *station_cap.signals,
            *(k for m in station_cap.signals.values() for b in m.bands or [] for k in b.when),
        }
        extra = conditions.keys() - known
        if lacking:
            verb = "bands use" if lacking <= used else "capability states"
            has = set(required.signals) | set(conditions)
            if value is not None:
                has.add(str(signal_name))
            fit.unchecked.append(
                f"{label}can't check: the instrument's {verb} {_names(used | lacking)}; "
                f"the part gives {_names(has & given.keys())}"
            )
        elif extra:
            fit.unchecked.append(
                f"{label}can't check: the part gives {_names(extra)}; "
                "the instrument states nothing about it"
            )
        if signal is None or signal_name is None:
            continue

        # The signal's own value is bounded by its range, else by what its bands state.
        if value is not None and signal.range is None:
            ranges = [band.range for band in bands if band.range is not None]
            if ranges and len(ranges) == len(bands) and not _within(value, ranges):
                fit.beyond.append(label + _beyond(signal_name, value, ranges))

        axes = {name: _samples(need, name, bands) for name, need in given.items()}
        for combination in itertools.product(*axes.values()):
            point = dict(zip(axes, combination))
            band = select_band(bands, point) if bands else None
            range_ = band.range if band is not None and band.range is not None else signal.range
            if value is not None and range_ is not None:
                if _outside_range(float(point[signal_name]), range_):
                    fit.lacks = True
            if band is None and bands and not fallback and used <= point.keys() and not fit.gaps:
                text = f"unspecified at {describe_values(point)}; no band covers this point"
                fit.gaps.append(label + text)

    fit.beyond = list(dict.fromkeys(fit.beyond))
    fit.gaps = list(dict.fromkeys(fit.gaps))
    fit.unchecked = list(dict.fromkeys(fit.unchecked))
    return fit


# -----------------------------------------------------------------------------
# Which capability serves which requirement (Y313)
# -----------------------------------------------------------------------------

_Channel = tuple[str, str]  # (role, channel); "" for an instrument without channels


def _channel(cap: StationCapability) -> _Channel:
    return (cap.role, cap.channel or "")


def _shares(required: CapabilityRequirement, cap: StationCapability) -> bool:
    """A channel that measures may serve several requirements; a source, and a supply's
    readback, serve one."""
    return required.direction == Direction.OUTPUT and not cap.readback


def _maximum_matching(order: list[int], edges: dict[int, list[_Channel]]) -> dict[int, _Channel]:
    """Bipartite matching by augmenting paths: as many requirements as possible get a
    channel of their own, and those earlier in *order* are not given up for later ones."""
    owner: dict[_Channel, int] = {}

    def place(index: int, seen: set[_Channel]) -> bool:
        # A free channel first, so that nothing moves without a need.
        for channel in sorted(edges.get(index, []), key=owner.__contains__):
            if channel not in seen:
                seen.add(channel)
                if channel not in owner or place(owner[channel], seen):
                    owner[channel] = index
                    return True
        return False

    for index in order:
        place(index, set())
    return {index: channel for channel, index in owner.items()}


# requirement index -> channel -> (preference among its capabilities, capability index, fit)
_Offers = dict[int, dict[_Channel, tuple[tuple[bool, bool, str], int, _Fit]]]


def _assign(
    required: list[CapabilityRequirement], available: list[StationCapability]
) -> dict[int, tuple[int, _Fit]]:
    """``requirement index -> (capability index, fit)``.

    Covers as many requirements as possible, then uses as few readbacks, then has the fewest
    band gaps and unchecked points, then shares as little as possible. The order of the
    files does not matter: ties go by name.
    """
    meter: _Offers = {}
    single: _Offers = {}
    for r, requirement in enumerate(required):
        for c, cap in enumerate(available):
            if not capability_satisfies(cap, requirement):
                continue
            fit = _compare(cap, requirement)
            rank = (bool(fit.gaps), bool(fit.unchecked), cap.capability.model_dump_json())
            found = (meter if _shares(requirement, cap) else single).setdefault(r, {})
            channel = _channel(cap)
            if channel not in found or rank < found[channel][0]:
                found[channel] = (rank, c, fit)

    def readback(index: int) -> bool:
        return required[index].direction == Direction.OUTPUT

    order = sorted(
        range(len(required)), key=lambda r: (readback(r), required[r].characteristic_name)
    )
    metering = {channel for found in meter.values() for channel in found}
    sourcing = {channel for found in single.values() for channel in found}

    # A channel that could measure or source does one of the two. Channels that offer the
    # same are interchangeable, so only how many of each kind measure is tried.
    kinds: dict[tuple[tuple[int, str, bool, bool], ...], list[_Channel]] = {}
    for channel in sorted(metering & sourcing):
        kind = tuple(
            (r, table_name, table[r][channel][0][0], table[r][channel][0][1])
            for table_name, table in (("meter", meter), ("single", single))
            for r in sorted(table)
            if channel in table[r]
        )
        kinds.setdefault(kind, []).append(channel)

    best: tuple[tuple[int, ...], dict[int, tuple[int, _Fit]]] | None = None
    for counts in itertools.product(*(range(len(found) + 1) for found in kinds.values())):
        meters = metering - sourcing
        for channels, count in zip(kinds.values(), counts):
            meters.update(channels[:count])

        offers: dict[int, list[_Channel]] = {}
        for r, found in meter.items():
            usable = sorted((ch for ch in found if ch in meters), key=lambda ch: (found[ch][0], ch))
            if usable:
                quality = found[usable[0]][0][:2]
                offers[r] = [ch for ch in usable if found[ch][0][:2] == quality]
        own = _maximum_matching([r for r in order if r in offers], offers)
        chosen = {r: meter[r][own.get(r, offers[r][0])] for r in offers}

        rest = [r for r in order if r not in offers]
        edges = {
            r: sorted(
                (ch for ch in single.get(r, {}) if ch not in meters),
                key=lambda ch: (single[r][ch][0], ch),
            )
            for r in rest
        }
        for r, channel in _maximum_matching(rest, edges).items():
            chosen[r] = single[r][channel]

        pairs = {r: (c, fit) for r, (_, c, fit) in chosen.items()}
        score = (
            -len(pairs),
            sum(available[c].readback for c, _ in pairs.values()),
            sum(bool(fit.gaps) for _, fit in pairs.values()),
            sum(bool(fit.unchecked) for _, fit in pairs.values()),
            len(pairs) - len({_channel(available[c]) for c, _ in pairs.values()}),
        )
        if best is None or score < best[0]:
            best = (score, pairs)
    return best[1] if best else {}


def _listed(names: list[str]) -> str:
    """``a``, ``a and b``, ``a, b and c``."""
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def _notes(matches: list[CapabilityMatch], switches: Sequence[str]) -> list[str]:
    """How one meter gets to the several readings it serves, and which readings are a
    supply's readback."""
    served: dict[_Channel, dict[frozenset[str], list[str]]] = {}
    readbacks: list[str] = []
    for match in matches:
        if match.matched_by is None:
            continue
        role, channel = _channel(match.matched_by)
        name = match.requirement.characteristic_name
        # Characteristics on the same pins are read without moving anything.
        pins = frozenset(match.requirement.pins) or frozenset({name})
        served.setdefault((role, channel), {}).setdefault(pins, []).append(name)
        if match.matched_by.readback:
            who = f"{role} channel {channel}" if channel else role
            readbacks.append(f"{name} is read by the readback of {who}")
    notes = []
    for (role, channel), places in sorted(served.items()):
        names = sorted(min(found) for found in places.values())  # one for each place
        if len(names) < 2:
            continue
        who = f"{role} channel {channel}" if channel else role
        text = f"{who} serves {_listed(names)}"
        if switches:
            text += f" through a switch; the station has {_listed(sorted(switches))}"
        else:
            text += "; the station has no switch, so someone has to move the probe during the test"
        notes.append(text)
    return notes + sorted(readbacks)


def match_capabilities(
    required: list[CapabilityRequirement],
    available: list[StationCapability],
    switches: Sequence[str] = (),
) -> MatchResult:
    """Match required capabilities against available station capabilities.

    Returns a detailed result showing which requirements are satisfied,
    which are missing, and which station capabilities are unused. *switches* are the
    station's switch roles, named where one meter serves several requirements.
    """
    assigned = _assign(required, available)
    matches = []
    problems: list[str] = []

    for r, req in enumerate(required):
        match = CapabilityMatch(requirement=req)
        if r in assigned:
            c, fit = assigned[r]
            match.matched_by = available[c]
            match.satisfied = True
            match.unspecified, match.unchecked = fit.gaps, fit.unchecked
            problems += fit.gaps
        elif not any(capability_satisfies(cap, req) for cap in available):
            # A point outside what an instrument states is why nothing covers it: a problem,
            # as a gap is, so ``bands_covered`` stops the run.
            for cap in available:
                if capability_satisfies(cap, req, MatchDepth.DIRECTION):
                    fit = _compare(cap, req)
                    if not fit.lacks:
                        match.unspecified += fit.beyond
            match.unspecified = list(dict.fromkeys(match.unspecified))
            problems += match.unspecified
        matches.append(match)

    missing = [m.requirement for m in matches if not m.satisfied]
    used = {c for c, _ in assigned.values()}

    return MatchResult(
        compatible=not missing,
        matches=matches,
        missing=missing,
        unused=[cap for i, cap in enumerate(available) if i not in used],
        unchecked=list(dict.fromkeys(text for m in matches for text in m.unchecked)),
        problems=list(dict.fromkeys(problems)),
        notes=_notes(matches, switches),
    )


def match_station(
    required: list[CapabilityRequirement], station_config: StationDefinition
) -> MatchResult:
    """Match requirements against one station: its capabilities and its switches."""
    switches = [
        role
        for role, config in (station_config.instruments or {}).items()
        if is_switch(role, config)
    ]
    return match_capabilities(required, get_station_capabilities(station_config), switches)


def find_compatible_stations(
    part: PartDefinition, stations: list[StationDefinition] | None = None
) -> list[StationMatch]:
    """Find all stations that can test the given part.

    Matches against *stations* when given, else every station file.

    Returns a list of StationMatch objects with compatibility details.
    """
    required = get_required_capabilities(part)
    stations_list = list_stations() if stations is None else stations
    results = []

    for station in stations_list:
        station_config = get_station(station.id)

        if not station_config:
            continue

        match_result = match_station(required, station_config)

        results.append(
            StationMatch(
                station_id=station.id,
                station_name=station.name or station.id,
                compatible=match_result.compatible,
                match_result=match_result,
            )
        )

    return results


def check_station_compatibility(
    part_id: str,
    station_id: str,
    project: str | Path | None = None,
) -> MatchSingleResponse | None:
    """Check if a specific station can test a specific part.

    Returns detailed match report or None if part/station not found.
    """
    part = get_part(part_id)
    if not part:
        return None

    station_config = get_station(station_id)
    if not station_config:
        return None

    return station_match_report(part, station_config)


def _station_row(
    station: StationDefinition,
    match_result: MatchResult,
    satisfied: int,
    total: int,
    coverage: int,
) -> MatchStationRow:
    """One station's row: coverage, what is missing, band gaps and unchecked points."""
    return MatchStationRow(
        id=station.id,
        name=station.name,
        location=station.location,
        coverage=coverage,
        satisfied=satisfied,
        total=total,
        missing=[describe_requirement(r) for r in match_result.missing],
        problems=match_result.problems,
        unchecked=match_result.unchecked,
        notes=match_result.notes,
    )


def _coverage(match_result: MatchResult, total_count: int) -> tuple[int, int, int]:
    """``(satisfied, total, coverage percent)`` of *total_count* requirements."""
    satisfied_count = len([m for m in match_result.matches if m.satisfied])
    coverage_pct = int((satisfied_count / total_count) * 100) if total_count > 0 else 0
    return satisfied_count, total_count, coverage_pct


def station_match_report(
    part: PartDefinition, station_config: StationDefinition
) -> MatchSingleResponse:
    """The detailed match report for a part and a station that are already loaded."""
    required = get_required_capabilities(part)
    match_result = match_station(required, station_config)

    satisfied_count, total_count, coverage_pct = _coverage(match_result, len(required))
    row = _station_row(station_config, match_result, satisfied_count, total_count, coverage_pct)
    return MatchSingleResponse(
        **dict(row),
        compatible=match_result.compatible,
        matches=[
            RequirementMatch(
                characteristic=m.requirement.characteristic_name,
                function=m.requirement.function.value,
                direction=m.requirement.direction.value,
                matched_by=MatchedBy(
                    role=m.matched_by.role,
                    capability=m.matched_by.name,
                    channel=m.matched_by.channel,
                    readback=m.matched_by.readback,
                )
                if m.matched_by
                else None,
            )
            for m in match_result.matches
        ],
    )


def band_findings(part: PartDefinition, station_config: StationDefinition) -> MatchResult:
    """The match of *part* against the station's capabilities, with its band gaps
    (``problems``) and points that cannot be checked (``unchecked``)."""
    return match_station(get_required_capabilities(part), station_config)


def _evaluate_stations(
    required: list[CapabilityRequirement],
    project_root: Path | None = None,
) -> list[tuple[Any, MatchResult, int, int, int]]:
    """Evaluate all stations against requirements.

    Returns list of (station, match_result, satisfied_count, total_count, coverage_pct)
    for each station that has a loadable config.
    """
    results = []
    for station in list_stations(project_root=project_root):
        station_config = get_station(station.id, project_root=project_root)
        if not station_config:
            continue

        match_result = match_station(required, station_config)

        satisfied_count, total_count, coverage_pct = _coverage(match_result, len(required))
        results.append((station, match_result, satisfied_count, total_count, coverage_pct))
    return results


def find_partial_stations(part: PartDefinition) -> list[PartialStationMatch]:
    """Find stations with partial capability coverage for a part.

    Returns stations that have some but not all required capabilities.
    Useful for procurement planning - shows what's available and what to order.
    """
    required = get_required_capabilities(part)
    if not required:
        return []

    results = []
    for station, match_result, satisfied_count, total_count, coverage_pct in _evaluate_stations(
        required,
    ):
        if 0 < coverage_pct < 100:
            results.append(
                PartialStationMatch(
                    station_id=station.id,
                    station_name=station.name,
                    location=station.location,
                    coverage_pct=coverage_pct,
                    satisfied_count=satisfied_count,
                    total_count=total_count,
                    missing=[describe_requirement(r) for r in match_result.missing],
                )
            )

    results.sort(key=lambda x: x.coverage_pct, reverse=True)
    return results


def recommend_from_catalog(
    requirements: list[dict[str, Any]],
    project: Path | None = None,
) -> dict[str, Any]:
    """Recommend catalog instruments that satisfy ad-hoc capability requirements.

    Takes simplified requirement dicts (as an AI agent would construct) and
    searches the catalog for instruments that can satisfy them.

    Args:
        requirements: List of dicts with keys: function, direction,
            low, high, unit (all optional except function/direction).
        project: Project root for locating catalog dirs. Defaults to the project folder.

    Returns:
        Dict with requirements, recommendations (sorted by coverage), and
        coverage summary.
    """
    # Load all catalog entries
    all_entries: dict[str, Any] = {
        entry.id: entry for entry in list_catalog_entries(project_root=project)
    }

    # Convert simplified dicts to CapabilityRequirement objects
    cap_reqs, depths = _parse_requirements(requirements)

    # For each catalog entry, check which requirements it satisfies
    recommendations = []
    coverage: dict[str, list[str]] = {}

    for req_idx, req in enumerate(cap_reqs):
        key = f"{req_idx}:{req.function.value}:{req.direction.value}"
        coverage[key] = []

    for entry_id, entry in all_entries.items():
        # Expand capabilities per-channel into StationCapability objects
        caps = _catalog_entry_to_capabilities(entry)
        satisfied_indices: list[int] = []

        for req_idx, req in enumerate(cap_reqs):
            for cap in caps:
                if capability_satisfies(cap, req, depth=depths[req_idx], direct_direction=True):
                    satisfied_indices.append(req_idx)
                    break

        if satisfied_indices:
            recommendations.append(
                {
                    "catalog_id": entry.id,
                    "manufacturer": entry.manufacturer,
                    "model": entry.model,
                    "name": entry.name,
                    "type": entry.type,
                    "satisfies": satisfied_indices,
                    "channels": len(entry.channels) or 1,
                }
            )

            for idx in satisfied_indices:
                req = cap_reqs[idx]
                key = f"{idx}:{req.function.value}:{req.direction.value}"
                coverage[key].append(entry.id)

    # Sort by coverage (most requirements satisfied first), then alphabetically
    recommendations.sort(key=lambda r: (-len(r["satisfies"]), r["catalog_id"]))

    return {
        "requirements": requirements,
        "recommendations": recommendations,
        "coverage": coverage,
    }


def _infer_depth(req_dict: dict) -> MatchDepth:
    """Determine the deepest match tier from provided fields."""
    if "resolution" in req_dict:
        return MatchDepth.RESOLUTION
    if "accuracy" in req_dict:
        return MatchDepth.ACCURACY
    if "low" in req_dict or "high" in req_dict:
        return MatchDepth.RANGE
    return MatchDepth.DIRECTION


def _parse_requirements(
    raw: list[dict[str, Any]],
) -> tuple[list[CapabilityRequirement], list[MatchDepth]]:
    """Convert simplified requirement dicts to CapabilityRequirement objects.

    Returns:
        Tuple of (requirements, depths) where depths[i] is the auto-inferred
        match depth for requirements[i].
    """
    reqs = []
    depths = []
    for i, r in enumerate(raw):
        function = MeasurementFunction(r["function"])
        direction = Direction(r["direction"])

        signals: dict[str, Signal] = {}

        # Build a range measure from low/high if provided
        low = r.get("low")
        high = r.get("high")
        unit = r.get("unit", "")

        measure_name = function.value.replace("dc_", "").replace("ac_", "")

        if low is not None or high is not None:
            signals[measure_name] = Signal(
                range=RangeSpec(low=low, high=high, unit=unit),
            )

        # Apply accuracy to the signal if provided
        if "accuracy" in r:
            if measure_name not in signals:
                signals[measure_name] = Signal()
            signals[measure_name].accuracy = AccuracySpec(**r["accuracy"])

        # Apply resolution to the signal if provided
        if "resolution" in r:
            if measure_name not in signals:
                signals[measure_name] = Signal()
            signals[measure_name].resolution = ResolutionSpec(**r["resolution"])

        # Parse conditions
        conditions: dict[str, Condition] = {}
        if "conditions" in r:
            for cond_name, cond_spec in r["conditions"].items():
                conditions[cond_name] = Condition(range=RangeSpec(**cond_spec))

        # Build a synthetic PartCharacteristic for the wrapper
        char = PartCharacteristic(
            function=function,
            direction=direction,
            signals=signals,
            conditions=conditions,
            unit=unit or None,
            net=f"req_{i}",  # Synthetic physical interface
        )

        reqs.append(
            CapabilityRequirement(
                capability=char,
                characteristic_name=f"req_{i}",
            )
        )
        depths.append(_infer_depth(r))
    return reqs, depths


def _catalog_entry_to_capabilities(entry: InstrumentDefinition) -> list[StationCapability]:
    """Convert a catalog entry's capabilities to StationCapability objects."""
    caps: list[StationCapability] = []
    for cap in entry.capabilities:
        _expand_capability(cap, entry.type or "", entry.id or "", caps)
    return caps


def find_all_station_matches(
    part: PartDefinition, project_root: Path | None = None
) -> MatchBuckets:
    """Find all stations categorized by compatibility level.

    Returns buckets of station rows:
    - ``compatible``: Fully compatible stations (100% coverage)
    - ``partial``: Partially compatible stations (0 < coverage < 100%)
    - ``incompatible``: Stations with 0% coverage
    """
    required = get_required_capabilities(part)
    if not required:
        return MatchBuckets(compatible=[], partial=[], incompatible=[])

    compatible: list[MatchStationRow] = []
    partial: list[MatchStationRow] = []
    incompatible: list[MatchStationRow] = []

    for station, match_result, satisfied_count, total_count, coverage_pct in _evaluate_stations(
        required, project_root
    ):
        row = _station_row(station, match_result, satisfied_count, total_count, coverage_pct)

        if coverage_pct == 100:
            compatible.append(row)
        elif coverage_pct > 0:
            partial.append(row)
        else:
            incompatible.append(row)

    partial.sort(key=lambda x: x.coverage, reverse=True)

    return MatchBuckets(compatible=compatible, partial=partial, incompatible=incompatible)
