"""Capability matching service.

Provides deterministic matching between part requirements and station capabilities.
This is the core service layer that the UI, API, and MCP tools all use.

Key concepts:
- Parts define characteristics (PartCharacteristic extends Capability)
- Instruments define capabilities (InstrumentCapability extends Capability)
- Both share the same base: function + direction + parameters + specs
- Direction pairing happens here: UUT OUTPUT ↔ Instrument INPUT
- Matching is multi-tier: function → direction → range → accuracy → resolution
"""

from __future__ import annotations

import logging
import os
from collections.abc import Iterable
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from testerkit.models.catalog import InstrumentDefinition
    from testerkit.models.station import StationDefinition

from pydantic import BaseModel, Field

from testerkit.models.bounds import describe_bound
from testerkit.models.capability import (
    AccuracySpec,
    Attribute,
    Condition,
    Control,
    InstrumentCapability,
    RangeSpec,
    ResolutionSpec,
    Signal,
    SpecBand,
    describe_values,
    select_band,
    to_standard_unit,
)
from testerkit.models.enums import Direction, MatchDepth, MeasurementFunction
from testerkit.models.part import PartCharacteristic, PartDefinition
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


class MatchedBy(BaseModel):
    """The station capability that covers a requirement."""

    role: str
    capability: str
    channel: str | None = None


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
# Part/Station listing for API (summary dicts)
# -----------------------------------------------------------------------------


class PartSummary(BaseModel):
    """One part in ``GET /parts``: its id and label-only fields."""

    id: str
    name: str | None = None
    description: str | None = None
    revision: str | None = None
    characteristics_count: int


def summarize_part(part: PartDefinition) -> PartSummary:
    """One part as a summary row (id and label-only fields)."""
    return PartSummary(
        id=part.id,
        name=part.name,
        description=part.description,
        revision=part.revision,
        characteristics_count=len(part.characteristics),
    )


def list_parts_summary() -> list[PartSummary]:
    """List all available parts as summary rows."""
    from testerkit.store import list_parts

    return [summarize_part(p) for p in list_parts()]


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


def _directions_compatible(part_dir: Direction, instrument_dir: Direction) -> bool:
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
    Direction pairing happens in capability_satisfies() via _directions_compatible().
    """
    requirements = []

    for char_name, char in part.characteristics.items():
        requirements.append(
            CapabilityRequirement(
                capability=char,
                characteristic_name=char_name,
                pins=char.resolved_pins,
            )
        )

    return requirements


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
        if not _directions_compatible(required.direction, station_cap.direction):
            return False
    if depth == MatchDepth.DIRECTION:
        return True

    # Build operating point early — needed for condition-dependent range checks
    operating_point = _build_operating_point(
        required.signals, required.conditions, station_cap.controls
    )

    # Tier 3: Signal range containment (condition-aware via SpecBand.range)
    for measure_name, req_measure in required.signals.items():
        inst_measure = station_cap.signals.get(measure_name)
        if inst_measure is None:
            # Instrument doesn't have this measure
            if req_measure.range is not None or req_measure.value is not None:
                return False
            continue
        if not _signal_range_contains(inst_measure, req_measure, operating_point):
            return False

    if depth == MatchDepth.RANGE:
        return True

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


def _get_range_at(
    measure: Signal,
    operating_point: dict[str, float | str | bool],
) -> RangeSpec | None:
    return _get_spec_field(measure, "range", operating_point)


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
    """A requirement in words: its function, direction and each signal's required range."""
    parts = [f"{requirement.function.value} {requirement.direction.value}"]
    for name, signal in requirement.signals.items():
        if signal.range is not None:
            rng = signal.range
            parts.append(
                f"{name} "
                + describe_bound(rng.low, rng.high, rng.comparator.value, rng.unit, "range")
            )
    return ", ".join(parts)


def _names(names: Iterable[str]) -> str:
    """``a``, ``b`` in backticks, sorted; "nothing" when there are none (Y218 (32))."""
    return ", ".join(f"`{name}`" for name in sorted(names)) or "nothing"


def _band_findings(
    station_cap: StationCapability, required: CapabilityRequirement
) -> tuple[list[str], list[str]]:
    """Where the requirement's operating point falls in a gap of the instrument's bands.

    A gap is a point no band holds on a signal with no top-level range, accuracy or
    resolution to fall back on: nothing the instrument states covers it. A point that lacks
    a condition the bands use cannot be checked: it is listed as unchecked, not as a gap
    (Y207). Returns ``(gaps, unchecked)``.
    """
    operating_point = _build_operating_point(
        required.signals, required.conditions, station_cap.controls
    )
    gaps: list[str] = []
    unchecked: list[str] = []
    for name in required.signals:
        measure = station_cap.signals.get(name)
        if measure is None or not measure.bands:
            continue
        if measure.range or measure.accuracy or measure.resolution:
            continue
        prefix = f"{station_cap.role} {station_cap.name} {name}: "
        used = {key for band in measure.bands for key in band.when}
        if used - operating_point.keys():
            given = set(required.signals) | set(required.conditions or {})
            unchecked.append(
                prefix
                + f"can't check: the instrument's bands use {_names(used)}; "
                + f"the part gives {_names(given & operating_point.keys())}"
            )
            continue
        if get_spec_at(measure, operating_point) is None:
            gaps.append(
                prefix
                + f"unspecified at {describe_values(operating_point)}; no band covers this point"
            )
    return gaps, unchecked


def _signal_range_contains(
    inst_measure: Signal,
    req_measure: Signal,
    operating_point: dict[str, float | str] | None = None,
) -> bool:
    """Check if instrument measure range contains the required value/range.

    When *operating_point* is provided, the instrument's effective range may
    come from a SpecBand override (derating).  Otherwise the top-level range
    is used.

    Handles both point values and range subsets:
    - req has value: inst range must contain that value
    - req has range: inst range must contain the entire required range
    - req has neither: always satisfied (no constraint)
    """
    inst_range = (
        _get_range_at(inst_measure, operating_point) if operating_point else inst_measure.range
    )

    # Both sides are compared in the standard unit of their quantity (mV against V).
    if inst_range is not None:
        inst_low, inst_high = _standard_bounds(inst_range)
    else:
        inst_low = inst_high = None

    # If requirement has a fixed value, check it's within instrument range
    if req_measure.value is not None and inst_range is not None:
        unit = req_measure.unit or (req_measure.range.unit if req_measure.range else None)
        value = to_standard_unit(req_measure.value, unit)
        if inst_low is not None and value < inst_low:
            return False
        if inst_high is not None and value > inst_high:
            return False
        return True

    # If requirement has a range, check containment
    if req_measure.range is not None and inst_range is not None:
        req_low, req_high = _standard_bounds(req_measure.range)
        if req_low is not None and inst_low is not None and req_low < inst_low:
            return False
        if req_high is not None and inst_high is not None and req_high > inst_high:
            return False
        return True

    # No range constraint on requirement, or instrument has no range defined —
    # treat as satisfied (instrument doesn't constrain this dimension)
    return True


def match_capabilities(
    required: list[CapabilityRequirement], available: list[StationCapability]
) -> MatchResult:
    """Match required capabilities against available station capabilities.

    Returns a detailed result showing which requirements are satisfied,
    which are missing, and which station capabilities are unused.
    """
    matches = []
    used_capabilities = set()

    for req in required:
        match = CapabilityMatch(requirement=req)

        # Find an unused capability that satisfies this requirement
        for i, avail in enumerate(available):
            if i in used_capabilities:
                continue
            if capability_satisfies(avail, req):
                match.matched_by = avail
                match.satisfied = True
                match.unspecified, match.unchecked = _band_findings(avail, req)
                used_capabilities.add(i)
                break

        matches.append(match)

    # Find missing requirements
    missing = [m.requirement for m in matches if not m.satisfied]

    # Find unused capabilities
    unused = [cap for i, cap in enumerate(available) if i not in used_capabilities]

    compatible = len(missing) == 0

    return MatchResult(
        compatible=compatible,
        matches=matches,
        missing=missing,
        unused=unused,
        unchecked=[text for m in matches for text in m.unchecked],
        problems=[text for m in matches for text in m.unspecified],
    )


def find_compatible_stations(part: PartDefinition) -> list[StationMatch]:
    """Find all stations that can test the given part.

    Returns a list of StationMatch objects with compatibility details.
    """
    required = get_required_capabilities(part)
    stations_list = list_stations()
    results = []

    for station in stations_list:
        station_config = get_station(station.id)

        if not station_config:
            continue

        available = get_station_capabilities(station_config)
        match_result = match_capabilities(required, available)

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
    available = get_station_capabilities(station_config)
    match_result = match_capabilities(required, available)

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
    return match_capabilities(
        get_required_capabilities(part), get_station_capabilities(station_config)
    )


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

        available = get_station_capabilities(station_config)
        match_result = match_capabilities(required, available)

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
        project: Project root for locating catalog dirs. Defaults to cwd.

    Returns:
        Dict with requirements, recommendations (sorted by coverage), and
        coverage summary.
    """
    old_cwd = os.getcwd() if project else None
    if project:
        os.chdir(project)

    try:
        # Load all catalog entries
        all_entries: dict[str, Any] = {entry.id: entry for entry in list_catalog_entries()}
    finally:
        if old_cwd:
            os.chdir(old_cwd)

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
