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
- The part's temperature and humidity are the unit's, not the instrument's surroundings
- A channel that measures may serve any requirements; an output serves those of one pin
"""

from __future__ import annotations

import itertools
import logging
import math
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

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
    band_tests,
    describe_values,
    select_band,
    to_standard_unit,
)
from testerkit.models.enums import Comparator, Direction, MatchDepth, MeasurementFunction
from testerkit.models.names_and_units import (
    names_looked_up_once,
    project_names_and_units,
    resolve_unit,
)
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
    # The pins as electrical points: pins of one net are one point.
    points: list[str] = Field(default_factory=list)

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

    station_definition: str
    station_name: str
    compatible: bool
    match_result: MatchResult


class PartialStationMatch(BaseModel):
    """Summary of a station's partial compatibility with a part.

    Used for procurement planning - shows what's available and what's missing.
    """

    station_definition: str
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

    part_definition: str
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
        pins = _pins(part, char)
        requirements.append(
            CapabilityRequirement(
                capability=char,
                characteristic_name=char_name,
                pins=pins,
                points=_points(part, pins),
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


def _points(part: PartDefinition, pins: list[str]) -> list[str]:
    """*pins* as electrical points: the net of each pin, or its name if it has none."""
    nets = {name: pin.net for name, pin in part.pins.items() if pin.net}
    return list(dict.fromkeys(f"net {nets[p]}" if p in nets else f"pin {p}" for p in pins))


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
    for name, condition in station_cap.conditions.items():
        if condition.default is not None:
            operating_point.setdefault(name, _default_of(condition))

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
    for name, signal in signals.items():
        need = _signal_need(signal)
        if need is not None:
            point[name] = _middle(signal.range, need)
    for name, condition in (conditions or {}).items():
        if condition.range is not None:
            need = _reading(condition.range, condition.unit)
            if need is not None:
                point[name] = _middle(condition.range, need)
    for name, control in (controls or {}).items():
        if name not in point and control.default is not None:
            point[name] = _default_of(control)
    return point


def _middle(range_: RangeSpec | None, need: _Need) -> float:
    """The middle of a range with both ends, else the one value or end."""
    low, high = (_written(end) if isinstance(end, float) else float(end) for end in need)
    if range_ is None or (range_.low is not None and range_.high is not None):
        return (low + high) / 2
    return low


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


# One place turns a stated value, range, list or band into numbers in the base unit of its
# quantity (Y313). A unit written on a range, point or list comes first, else the unit
# beside it (``unit:`` of the signal, condition, control or band).


def _base(value: str | float | bool, unit: str | None) -> str | float | bool:
    if isinstance(value, (str, bool)):
        return value
    return to_standard_unit(value, unit)


class _Excluded(float):
    """An end a range leaves out: the nearest number inside the range, which keeps the
    written end for messages. Comparing two ranges by their ends then needs no other rule."""

    end: float

    def __new__(cls, end: float, inwards: float) -> _Excluded:
        number = super().__new__(cls, math.nextafter(end, inwards))
        number.end = end
        return number


def _written(number: float) -> float:
    return number.end if isinstance(number, _Excluded) else number


def _shown(number: float) -> str:
    if isinstance(number, _Excluded):
        return f"{'below' if number < number.end else 'above'} {number.end:g}"
    return f"{number:g}"


# The comparators that leave out the low end, and those that leave out the high end.
_LOW_EXCLUDED = {Comparator.GT, Comparator.GTLE, Comparator.GTLT}
_HIGH_EXCLUDED = {Comparator.LT, Comparator.GELT, Comparator.GTLT}


def _bounds(range_: RangeSpec, unit: str | None) -> tuple[float | None, float | None]:
    unit = range_.unit or unit
    low = None if range_.low is None else to_standard_unit(range_.low, unit)
    high = None if range_.high is None else to_standard_unit(range_.high, unit)
    if low is not None and range_.comparator in _LOW_EXCLUDED:
        low = _Excluded(low, math.inf)
    if high is not None and range_.comparator in _HIGH_EXCLUDED:
        high = _Excluded(high, -math.inf)
    return low, high


def _reading(spec: Any, unit: str | None = None) -> _Need | None:
    """A range or one value as its two ends; words and lists as their members."""
    if isinstance(spec, RangeSpec):
        ends = [end for end in _bounds(spec, unit) if end is not None]
        return (ends[0], ends[-1]) if ends else None
    if isinstance(spec, PointSpec):
        return _reading(spec.value, spec.unit or unit)
    if isinstance(spec, ListSpec):
        return _reading(spec.values, spec.unit or unit)
    if isinstance(spec, list):
        return [_base(member, unit) for member in spec]
    if spec is None:
        return None
    if isinstance(spec, (str, bool)):
        return [spec]
    number = to_standard_unit(spec, unit)
    return (number, number)


def _default_of(entry: Condition | Control) -> str | float | bool:
    assert entry.default is not None
    unit = (entry.range.unit if entry.range else None) or entry.unit
    return _base(entry.default, unit)


def describe_requirement(requirement: CapabilityRequirement) -> str:
    """A requirement in words: its function, direction and each signal's required range; for
    one written only in bands, their values and conditions."""
    parts = [f"{requirement.function.value} {requirement.direction.value}"]
    for name, signal in requirement.signals.items():
        if signal.range is not None:
            rng = signal.range
            unit = rng.unit or signal.unit or ""
            parts.append(
                f"{name} " + describe_bound(rng.low, rng.high, rng.comparator.value, unit, "range")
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


def _signal_need(signal: Signal) -> tuple[float, float] | None:
    if signal.value is not None:
        number = to_standard_unit(signal.value, signal.unit)
        return (number, number)
    if signal.range is None:
        return None
    low, high = _bounds(signal.range, signal.unit)
    ends = [end for end in (low, high) if end is not None]
    return (ends[0], ends[-1]) if ends else None


def _signal_unit(signal: Signal) -> str | None:
    """The unit an instrument's signal is written in."""
    units = [signal.unit, signal.range.unit if signal.range else None]
    for band in signal.bands or []:
        units += [band.unit, band.range.unit if band.range else None]
    return next((unit for unit in units if unit), None)


def _condition_needs(required: CapabilityRequirement) -> dict[str, _Need]:
    needs: dict[str, _Need] = {}
    for name, condition in required.conditions.items():
        spec = condition.range if condition.range is not None else condition.options or None
        found = _reading(spec, condition.unit)
        if found:
            needs[name] = found
    return needs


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
        ends = [to_standard_unit(v, unit) for v in (band.low, band.high) if v is not None]
        if not ends and isinstance(band.nominal, (int, float)):
            ends = [to_standard_unit(band.nominal, unit)]
        value = (ends[0], ends[-1]) if ends else None
        if value is None:  # only `typical` (never judged) or a word: nothing to compare
            continue
        at = dict(conditions)
        for name, spec in band.when.items():
            need = _reading(spec)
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
) -> tuple[bool, list[_Need]]:
    """What the instrument states about the condition *name*: whether it limits it, and how.

    ``conditions``, ``controls`` and signals state a limit. Bands state one only where the
    signal has no top-level value to fall back on and every band names the condition.
    """
    stated: list[_Need] = []
    for entry in (
        station_cap.conditions.get(name),
        station_cap.controls.get(name),
        station_cap.signals.get(name),
    ):
        if entry is None:
            continue
        if entry.range is not None:
            low, high = _bounds(entry.range, entry.unit)
            stated.append((-math.inf if low is None else low, math.inf if high is None else high))
        elif isinstance(entry, Signal) and entry.value is not None:
            stated.append(_reading(entry.value, entry.unit) or [])
        options = getattr(entry, "options", None)
        if options:
            stated.append(_reading(options, entry.unit) or [])
    measures = [signal] if signal is not None else list(station_cap.signals.values())
    bands = [band for measure in measures for band in measure.bands or []]
    fallback = signal is not None and bool(signal.range or signal.accuracy or signal.resolution)
    in_bands = [
        found for band in bands if name in band.when if (found := _reading(band.when[name]))
    ]
    if stated:
        return True, stated + in_bands
    if in_bands and not fallback and len(in_bands) == len(bands):
        return True, in_bands
    return False, []


def _span(stated: list[_Need]) -> tuple[float, float, set[Any]]:
    """The whole numeric span of the statements, and the words among them."""
    numbers: list[float] = []
    words: set[Any] = set()
    for need in stated:
        for member in need:
            if isinstance(member, (str, bool)):
                words.add(member)
            else:
                numbers.append(member)
    return min(numbers, default=math.inf), max(numbers, default=-math.inf), words


def _within(need: _Need, stated: list[_Need]) -> bool:
    low, high, words = _span(stated)
    if isinstance(need, tuple) and len(need) == 2 and not isinstance(need[0], str):
        return low <= float(need[0]) and float(need[1]) <= high
    return all(
        member in words if isinstance(member, (str, bool)) else low <= member <= high
        for member in need
    )


def _beyond(name: str, need: _Need, stated: list[_Need]) -> str:
    """Why *need* is not covered: what it asks for, and what the instrument states."""
    if isinstance(need, tuple) and not isinstance(need[0], str):
        first, last = (_shown(end) for end in need if isinstance(end, float))
        asked = first if first == last else f"{first} to {last}"
    else:
        asked = " or ".join(str(member) for member in need)
    low, high, words = _span(stated)
    if words:
        has = ", ".join(sorted(str(word) for word in words))
    elif math.isinf(low):
        has = _shown(high) if isinstance(high, _Excluded) else f"up to {high:g}"
    elif math.isinf(high):
        has = _shown(low) if isinstance(low, _Excluded) else f"from {low:g}"
    else:
        has = f"{_shown(low)} to {_shown(high)}"
    return f"not covered at {name}={asked}; the instrument states {name} {has}"


def _samples(need: _Need, name: str, bands: Sequence[SpecBand]) -> list[Any]:
    """Values that stand for the whole of *need*: its ends, the band edges inside it, and
    one value between each two of those."""
    if isinstance(need, list):
        return need
    low, high = (end for end in need if isinstance(end, float))
    edges = {low, high}
    for band in bands:
        if name in band.when:
            found = _reading(band.when[name])
            for end in found or ():
                if isinstance(end, float):  # an excluded edge: both sides of it, and itself
                    edges.update(v for v in (end, _written(end)) if low < v < high)
    ordered = sorted(edges)
    return sorted(edges | {(a + b) / 2 for a, b in zip(ordered, ordered[1:])})


# A region of operating points: per axis, one bit for each sample of the axis.
_Region = tuple[int, ...]


def _cells(
    region: _Region, boxes: dict[int, _Region], live: list[int]
) -> Iterator[tuple[_Region, list[int]]]:
    """Cut *region* until each box holds all of a piece or none of it, and give every piece
    with the boxes that hold it. Only boxes that reach into a region cut it, so the work
    does not grow with the product of all their edges."""
    hits = [i for i in live if all(a & b for a, b in zip(region, boxes[i]))]
    for i in hits:
        for axis, (here, box) in enumerate(zip(region, boxes[i])):
            if here & ~box:
                for piece in (here & box, here & ~box):
                    yield from _cells((*region[:axis], piece, *region[axis + 1 :]), boxes, hits)
                return
    yield region, hits


def _lowest_bit(mask: int) -> int:
    return (mask & -mask).bit_length() - 1


# -----------------------------------------------------------------------------
# The instrument's surroundings (Y399)
# -----------------------------------------------------------------------------

# Conditions of the place an instrument stands in. A part's are those of the unit.
_SURROUNDINGS: tuple[str, ...] = ("temperature", "humidity")


class _Stated(NamedTuple):
    """What an instrument states about one of its surroundings: a range, or values."""

    low: float | None  # ``None``: open
    high: float | None
    members: tuple[str | float | bool, ...]  # the values, where it is not a range
    unit: str

    @property
    def values(self) -> tuple[Any, ...]:
        return (self.low, self.high, self.members)

    @property
    def width(self) -> float:
        if self.members:
            return 0
        return math.inf if self.low is None or self.high is None else self.high - self.low

    def text(self) -> str:
        if self.members:
            found = " or ".join(str(member) for member in self.members)
        elif self.low is None:
            found = "any value" if self.high is None else f"up to {_shown(self.high)}"
        elif self.high is None:
            found = f"from {_shown(self.low)}"
        elif self.low == self.high:
            found = _shown(self.low)
        else:
            found = f"{_shown(self.low)} to {_shown(self.high)}"
        return f"{found} {self.unit}".rstrip()


# The surroundings of one place: what it is in for each name that is stated.
_Room = dict[str, _Stated]


def _stated_by(spec: Any, unit: str | None = None) -> _Stated | None:
    """A ``when:`` entry, or a condition's range or options, of one of the surroundings."""
    unit = getattr(spec, "unit", None) or unit
    if isinstance(spec, RangeSpec):
        return _Stated(*_bounds(spec, unit), (), unit or "")
    found = _reading(spec, unit)
    if found is None:
        return None
    if isinstance(found, list):
        return _Stated(None, None, tuple(found), unit or "")
    low, high = found
    return _Stated(float(low), float(high), (), unit or "")


def _rooms(bands: Sequence[SpecBand], around: set[str]) -> list[tuple[_Room, list[SpecBand]]]:
    """Each place the *bands* speak of, with the bands that hold there, the widest first.
    Bands of two temperature ranges never hold together, nor of two humidity ranges."""
    stated: dict[str, dict[str, _Stated]] = {}  # name -> its ranges, by their values
    for band in bands:
        for name in _SURROUNDINGS:
            if name in around and name in band.when:
                if found := _stated_by(band.when[name]):
                    stated.setdefault(name, {})[repr(found.values)] = found
    rooms = []
    for combination in itertools.product(*(found.values() for found in stated.values())):
        room = dict(zip(stated, combination))
        inside = [
            band
            for band in bands
            if all(
                name not in band.when
                or (found := _stated_by(band.when[name])) is None
                or found.values == room[name].values
                for name in room
            )
        ]
        if not room or any(name in band.when for band in inside for name in room):
            rooms.append((room, inside))

    def widest(entry: tuple[_Room, list[SpecBand]]) -> list[tuple[float, str]]:
        return [
            (-entry[0][name].width, repr(entry[0][name].values))
            for name in _SURROUNDINGS
            if name in entry[0]
        ]

    return sorted(rooms, key=widest)


def _sweep_bands(
    fit: _Fit,
    signal: Signal,
    signal_name: str,
    value: tuple[float, float] | None,
    given: dict[str, _Need],
    fallback: bool,
    label: str,
    around: set[str],
) -> None:
    """Over every point of *given*: is the value inside the range that applies there, and
    does a band cover the point where the signal has nothing to fall back on."""
    bands = signal.bands or []
    used = {key for band in bands for key in band.when} - around
    names = list(given)
    axes = [_samples(given[name], name, bands) for name in names]
    boxes: dict[int, _Region] = {}
    depth: dict[int, int] = {}
    for i, (tests, nesting) in enumerate(band_tests(bands)):
        # A name without a value: the band never holds. The surroundings were chosen already.
        if tests.keys() - around <= given.keys():
            boxes[i] = tuple(
                sum(
                    1 << k
                    for k, sample in enumerate(axis)
                    if name not in tests or tests[name](sample)
                )
                for name, axis in zip(names, axes)
            )
            depth[i] = nesting
    full = tuple((1 << len(axis)) - 1 for axis in axes)
    uncovered: list[tuple[int, ...]] = []
    for region, hits in _cells(full, boxes, list(boxes)):
        band = bands[max(hits, key=depth.__getitem__)] if hits else None
        if value is not None:
            if band is not None and band.range is not None:
                low, high = _bounds(band.range, band.unit or signal.unit)
            elif signal.range is not None:
                low, high = _bounds(signal.range, signal.unit)
            elif signal.value is not None:
                low = high = to_standard_unit(signal.value, signal.unit)
            else:
                low = high = None
            own = names.index(signal_name)
            for k, sample in enumerate(axes[own]):
                if region[own] >> k & 1 and (
                    (low is not None and sample < low) or (high is not None and sample > high)
                ):
                    fit.lacks = True
        if band is None and bands and not fallback and used <= given.keys():
            uncovered.append(tuple(_lowest_bit(mask) for mask in region))
    if uncovered:
        point = {
            name: _shown(sample) if isinstance(sample := axis[k], _Excluded) else sample
            for name, axis, k in zip(names, axes, min(uncovered))
        }
        fit.gaps.append(
            f"{label}unspecified at {describe_values(point)}; no band covers this point"
        )


def _compare(station_cap: StationCapability, required: CapabilityRequirement) -> _Fit:
    """Compare the needed values and conditions, whole, with what the instrument states.

    The part's temperature and humidity are those of the unit, so they are not compared
    with the instrument's surroundings. What the instrument states about those is listed
    as unchecked. All values of one signal are compared in one place.
    """
    fit = _Fit()
    needs, unmatched = _needs(station_cap, required)
    prefix = f"{station_cap.role} {station_cap.name}"
    for why in unmatched:
        fit.unchecked.append(f"{prefix}: can't check: {why}")

    # A temperature or humidity that the instrument measures, sources or sets is compared.
    around = set(_SURROUNDINGS) - station_cap.signals.keys() - station_cap.controls.keys()

    # The part's signals belong to every operating point, as its conditions do.
    stimulus: dict[str, _Need] = {
        name: found
        for name, signal in required.signals.items()
        if (found := _signal_need(signal)) is not None
    }

    of_signal: dict[str | None, list[tuple[tuple[float, float] | None, dict[str, _Need]]]] = {}
    for signal_name, value, conditions in needs:
        if signal_name and station_cap.signals.get(signal_name) is None:
            if value is not None:
                fit.lacks = True
                continue
            signal_name = None  # nothing to compare, but its conditions still count
        of_signal.setdefault(signal_name, []).append((value, conditions))

    for signal_name, group in of_signal.items():
        signal = station_cap.signals.get(signal_name) if signal_name else None
        label = f"{prefix} {signal_name}: " if signal_name else f"{prefix}: "
        tried: list[tuple[_Room, _Fit]] = []
        for room, bands in _rooms((signal.bands or []) if signal else [], around):
            there = signal.model_copy(update={"bands": bands}) if signal else None
            found = _Fit()
            for value, conditions in group:
                _compare_point(
                    found,
                    station_cap,
                    required,
                    there,
                    signal_name,
                    value,
                    conditions,
                    stimulus,
                    around,
                    label,
                )
            tried.append((room, found))
        # The widest of the places that cover everything, else of those that cover most,
        # and of those one that can say what is beyond it.
        room, found = min(tried, key=lambda t: (not t[1].covered, t[1].lacks, len(t[1].gaps)))
        fit.lacks |= found.lacks
        fit.beyond += found.beyond
        fit.gaps += found.gaps
        fit.unchecked += found.unchecked

        for name in around:
            entry = station_cap.conditions.get(name)
            if entry is not None and name not in room:
                spec = entry.range if entry.range is not None else entry.options or None
                if stated := _stated_by(spec, entry.unit):
                    room = {**room, name: stated}
        if room:
            where = " and ".join(f"{n} {room[n].text()}" for n in _SURROUNDINGS if n in room)
            fit.unchecked.append(
                f"{label}the instrument's data holds at {where} around it; "
                "check that it stands in that range"
            )

    fit.beyond = list(dict.fromkeys(fit.beyond))
    fit.gaps = list(dict.fromkeys(fit.gaps))
    fit.unchecked = list(dict.fromkeys(fit.unchecked))
    return fit


def _compare_point(
    fit: _Fit,
    station_cap: StationCapability,
    required: CapabilityRequirement,
    signal: Signal | None,
    signal_name: str | None,
    value: tuple[float, float] | None,
    conditions: dict[str, _Need],
    stimulus: dict[str, _Need],
    around: set[str],
    label: str,
) -> None:
    """Add to *fit* how one value, or its conditions alone, compares with *signal*, whose
    bands are those of one place. The names in *around* are the instrument's surroundings."""
    compared = {name: need for name, need in conditions.items() if name not in around}
    for name, need in compared.items():
        limits, stated = _stated(station_cap, name, signal)
        if limits and not _within(need, stated):
            fit.beyond.append(label + _beyond(name, need, stated))

    own: dict[str, _Need] = {signal_name: value} if signal_name and value is not None else {}
    others = {name: need for name, need in stimulus.items() if name not in around}
    given: dict[str, _Need] = own | others | compared | own  # the signal named first
    for name, entry in (station_cap.conditions | station_cap.controls).items():
        if name not in given and name not in around and entry.default is not None:
            given[name] = [_default_of(entry)]

    fallback = signal is not None and bool(signal.range or signal.accuracy or signal.resolution)
    bands = (signal.bands or []) if signal is not None else []
    used = set() if fallback else {key for band in bands for key in band.when} - around
    lacking = (used | station_cap.conditions.keys()) - given.keys() - around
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
        return

    # The signal's own value is bounded by its range, else by what its bands state.
    if value is not None and signal.range is None:
        ranges: list[_Need] = [
            found
            for band in bands
            if band.range is not None and (found := _reading(band.range, band.unit or signal.unit))
        ]
        if ranges and len(ranges) == len(bands) and not _within(value, ranges):
            fit.beyond.append(label + _beyond(signal_name, value, ranges))

    _sweep_bands(fit, signal, signal_name, value, given, fallback, label, around)


# -----------------------------------------------------------------------------
# Which capability serves which requirement (Y313, Y397)
# -----------------------------------------------------------------------------

_Channel = tuple[str, str]  # (role, channel); "" for an instrument without channels
_Place = frozenset[str]  # the electrical points of a requirement
_Offer = tuple[int, str, int]  # (cost, capability as text, capability index)
_Table = dict[int, dict[_Channel, _Offer]]  # requirement -> what each channel offers it


def _channel(cap: StationCapability) -> _Channel:
    return (cap.role, cap.channel or "")


def _place(required: CapabilityRequirement) -> _Place:
    """Where the requirement is; one that names no pin is a place of its own."""
    return frozenset(required.points or required.pins) or frozenset(
        {f"requirement {required.characteristic_name}"}
    )


def _meters(required: CapabilityRequirement, cap: StationCapability) -> bool:
    """A channel that measures, which may be at any pin. A source and a supply's readback
    are an output, wired to one."""
    return required.direction == Direction.OUTPUT and not cap.readback


# One criterion's place value in a cost: larger than any count of the criteria after it.
_PLACE = 1_000_000


def _cost(cap: StationCapability, fit: _Fit) -> int:
    """What serving a requirement with *cap* costs: a readback weighs more than any number
    of band gaps, a gap more than any number of unchecked points."""
    return (cap.readback * _PLACE**2 + len(fit.gaps) * _PLACE + len(fit.unchecked)) * _PLACE


def _offer(r: int, channel: _Channel, output: bool, meter: _Table, single: _Table) -> _Offer | None:
    """What *channel* offers requirement *r*, as an output or as a meter."""
    tables = (meter, single) if output else (meter,)
    return min((t[r][channel] for t in tables if channel in t.get(r, {})), default=None)


class _Choice(NamedTuple):
    """The channels of one place: the outputs wired to it, and how many meters read it."""

    outputs: tuple[int, ...]  # a kind for each output
    meters: tuple[tuple[int, int], ...]  # (kind, how many channels of it)
    picks: tuple[tuple[int, bool, int], ...]  # (requirement, by an output, kind)
    cost: int
    metered: int  # requirements that a meter reads


def _choices(
    requirements: list[int], kinds: list[list[_Channel]], meter: _Table, single: _Table
) -> list[_Choice]:
    """Every way to serve the requirements of one place that can matter. An output serves
    at least one requirement as a source or readback, and then reads what else it can there;
    a place never takes two outputs of one kind, which are alike."""
    sources = [
        kind
        for kind, channels in enumerate(kinds)
        if any(channels[0] in single.get(r, {}) for r in requirements)
    ]
    found: dict[tuple[tuple[int, ...], tuple[tuple[int, int], ...]], _Choice] = {}
    # Most outputs and served requirements first: of equal ways, the first found stays.
    for size in reversed(range(min(len(requirements), len(sources)) + 1)):
        for outputs in itertools.combinations(sources, size):
            # (meter requirements per kind, outputs that source) -> (missing, cost, picks)
            partial: dict[
                tuple[tuple[int, ...], frozenset[int]],
                tuple[tuple[int, int], tuple[tuple[int, bool, int], ...]],
            ] = {((0,) * len(kinds), frozenset()): ((0, 0), ())}
            for r in requirements:
                by_output = min(
                    (
                        (offer[0], kind)
                        for kind in outputs
                        if (offer := _offer(r, kinds[kind][0], True, meter, single))
                    ),
                    default=None,
                )
                # A meter only where it costs less than an output that is already there.
                ways: list[tuple[int, bool, int]] = [
                    (cost, False, kind)
                    for kind, channels in enumerate(kinds)
                    if (offer := meter.get(r, {}).get(channels[0]))
                    and (by_output is None or offer[0] < by_output[0])
                    for cost in [offer[0]]
                ]
                if by_output:
                    ways.insert(0, (by_output[0], True, by_output[1]))
                following: dict = {}
                for (counts, sourcing), ((missing, total), picks) in partial.items():
                    for cost, output, kind in [*ways, (0, False, -1)]:
                        after, used = counts, sourcing
                        if kind >= 0 and output:
                            if kinds[kind][0] in single.get(r, {}):
                                used = sourcing | {kind}
                        elif kind >= 0:
                            after = (*counts[:kind], counts[kind] + 1, *counts[kind + 1 :])
                        score = (missing + (kind < 0), total + cost)
                        key = (after, used)
                        if key not in following or score < following[key][0]:
                            pick = ((r, output, kind),) if kind >= 0 else ()
                            following[key] = (score, picks + pick)
                partial = following
            for (counts, sourcing), ((_, cost), picks) in partial.items():
                if len(sourcing) < size:
                    continue
                metered = sum(counts)
                used_kinds = [kind for kind, count in enumerate(counts) if count]
                spreads = [
                    reversed(range(1, min(counts[kind], len(kinds[kind])) + 1))
                    for kind in used_kinds
                ]
                for spread in itertools.product(*spreads):
                    meters = tuple(zip(used_kinds, spread))
                    choice = _Choice(outputs, meters, picks, cost, metered)
                    held = found.get((outputs, meters))
                    if held is None or (-len(picks), cost, metered) < (
                        -len(held.picks),
                        held.cost,
                        held.metered,
                    ):
                        found[outputs, meters] = choice
    return list(found.values())


_Used = tuple[tuple[int, int], ...]  # per kind: channels used as output, as meter


def _takes(
    used: _Used, choice: _Choice, sizes: list[int], only_meters: set[int]
) -> Iterator[tuple[_Used, dict[int, int]]]:
    """``(channels used afterwards, fresh meters per kind)`` for each way to take the channels
    of *choice*. An output is always a fresh channel; a meter is a fresh one or one that
    already measures elsewhere. A channel of a kind in *only_meters* is never wanted as an
    output, so a free one always goes before one that measures elsewhere."""
    wanted: dict[int, list[int]] = {}  # kind -> [outputs, meters]
    for kind in choice.outputs:
        wanted.setdefault(kind, [0, 0])[0] += 1
    for kind, count in choice.meters:
        wanted.setdefault(kind, [0, 0])[1] = count
    ways: list[list[tuple[int, int, int, int]]] = []
    for kind, (output, count) in wanted.items():
        outputs, meters = used[kind]
        free = sizes[kind] - outputs - meters - output
        if free < 0:
            return
        most = min(count, free)
        least = most if kind in only_meters else 0
        ways.append(
            [
                (kind, outputs + output, meters + fresh, fresh)
                for fresh in reversed(range(least, most + 1))
                if count - fresh <= meters
            ]
        )
    for taken in itertools.product(*ways):
        after = list(used)
        for kind, outputs, meters, _ in taken:
            after[kind] = (outputs, meters)
        yield tuple(after), {kind: fresh for kind, *_, fresh in taken}


# (requirements not covered, cost, outputs at places, requirements metered, meters at places)
_Score = tuple[int, int, int, int, int]


def _assign(
    required: list[CapabilityRequirement],
    available: list[StationCapability],
    fits: dict[tuple[int, int], _Fit],
) -> dict[int, tuple[int, _Fit]]:
    """``requirement index -> (capability index, fit)`` from the pairs in *fits* that cover.

    A channel either measures, at any number of places, or is the output of one place,
    where it serves everything asked there. Covers as many requirements as possible, then
    uses as few readbacks, then has the fewest band gaps and unchecked points, then uses as
    few outputs at each place as it can and reads there with them, then shares a meter as
    little as possible, and then moves it as little as possible. Neither names nor the order
    of the files change these counts; among equal choices, names decide.
    """
    meter: _Table = {}
    single: _Table = {}
    for (r, c), fit in fits.items():
        if not fit.covered:
            continue
        cap = available[c]
        found = (meter if _meters(required[r], cap) else single).setdefault(r, {})
        offer = (_cost(cap, fit), cap.capability.model_dump_json(), c)
        channel = _channel(cap)
        if channel not in found or offer < found[channel]:
            found[channel] = offer

    # Channels that offer the same are alike: only how many of each kind are used matters.
    alike: dict[tuple[tuple[int, int, int], ...], list[_Channel]] = {}
    for channel in sorted({ch for t in (meter, single) for found in t.values() for ch in found}):
        offered = tuple(
            (r, which, table[r][channel][0])
            for which, table in enumerate((meter, single))
            for r in sorted(table)
            if channel in table[r]
        )
        alike.setdefault(offered, []).append(channel)
    kinds = list(alike.values())
    sizes = [len(channels) for channels in kinds]
    sourcing = {channel for found in single.values() for channel in found}
    only_meters = {kind for kind, channels in enumerate(kinds) if channels[0] not in sourcing}

    places: dict[_Place, list[int]] = {}
    for r in sorted(range(len(required)), key=lambda r: required[r].characteristic_name):
        places.setdefault(_place(required[r]), []).append(r)

    # Place by place, the best way to reach each count of used channels.
    start: _Used = ((0, 0),) * len(kinds)
    states: dict[_Used, tuple[_Score, Any]] = {start: ((0, 0, 0, 0, 0), None)}
    for requirements in places.values():
        choices = _choices(requirements, kinds, meter, single)
        following: dict[_Used, tuple[_Score, Any]] = {}
        for used, ((uncovered, cost, outputs, metered, visits), steps) in states.items():
            for choice in choices:
                score = (
                    uncovered + len(requirements) - len(choice.picks),
                    cost + choice.cost,
                    outputs + len(choice.outputs),
                    metered + choice.metered,
                    visits + sum(count for _, count in choice.meters),
                )
                for after, fresh in _takes(used, choice, sizes, only_meters):
                    if after not in following or score < following[after][0]:
                        following[after] = (score, (steps, choice, fresh))
        states = following

    def rank(used: _Used) -> tuple[int, ...]:
        *first, visits = states[used][0]
        meters = sum(count for _, count in used)
        return (*first, -meters, visits - meters)  # least shared, then least moved

    steps = states[min(states, key=rank)][1]
    path: list[tuple[_Choice, dict[int, int]]] = []
    while steps:
        steps, choice, fresh = steps
        path.append((choice, fresh))

    # Name the channels, in the order the places were taken.
    pairs: dict[int, tuple[int, _Fit]] = {}
    taken = [0] * len(kinds)
    measuring: list[list[_Channel]] = [[] for _ in kinds]
    load: dict[_Channel, int] = {}
    for choice, fresh in reversed(path):
        wired: dict[int, _Channel] = {}
        for kind in choice.outputs:
            wired[kind] = kinds[kind][taken[kind]]
            taken[kind] += 1
        reading: dict[int, list[_Channel]] = {}
        for kind, count in choice.meters:
            added = kinds[kind][taken[kind] : taken[kind] + fresh[kind]]
            taken[kind] += fresh[kind]
            again = sorted(measuring[kind], key=lambda ch: load.get(ch, 0))[: count - len(added)]
            measuring[kind] += added
            reading[kind] = added + again
        for r, output, kind in choice.picks:
            channel = wired[kind] if output else min(reading[kind], key=lambda ch: load.get(ch, 0))
            if not output:
                load[channel] = load.get(channel, 0) + 1
            offer = _offer(r, channel, output, meter, single)
            assert offer is not None  # alike channels offer the same requirements
            pairs[r] = (offer[2], fits[r, offer[2]])
    return pairs


def _listed(names: list[str]) -> str:
    """``a``, ``a and b``, ``a, b and c``."""
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def _notes(matches: list[CapabilityMatch], switches: Sequence[str]) -> list[str]:
    """How one meter gets to the several readings it serves, and which readings are a
    supply's readback."""
    served: dict[_Channel, dict[_Place, list[str]]] = {}
    readbacks: list[str] = []
    for match in matches:
        if match.matched_by is None:
            continue
        role, channel = _channel(match.matched_by)
        name = match.requirement.characteristic_name
        # Characteristics at the same place are read without moving anything.
        place = _place(match.requirement)
        served.setdefault((role, channel), {}).setdefault(place, []).append(name)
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


@names_looked_up_once()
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
    # Each pair is compared once; the channels of one capability compare alike.
    compared: dict[tuple[int, int, str], _Fit] = {}
    fits: dict[tuple[int, int], _Fit] = {}
    for r, req in enumerate(required):
        for c, cap in enumerate(available):
            if not capability_satisfies(cap, req, MatchDepth.DIRECTION):
                continue
            key = (r, id(cap.capability), cap.role)
            if key not in compared:
                compared[key] = _compare(cap, req)
            fits[r, c] = compared[key]

    assigned = _assign(required, available, fits)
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
        else:
            tried = [fit for (index, _), fit in fits.items() if index == r]
            # A point outside what an instrument states is why nothing covers it: a problem,
            # as a gap is, so ``require_band_coverage`` stops the run.
            if not any(fit.covered for fit in tried):
                match.unspecified = list(
                    dict.fromkeys(text for fit in tried if not fit.lacks for text in fit.beyond)
                )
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
                station_definition=station.id,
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
                    station_definition=station.id,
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


@names_looked_up_once()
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
