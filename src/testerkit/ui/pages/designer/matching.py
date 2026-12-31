"""Capability matching helpers for the system designer.

Wraps testerkit.matching.service to provide UI-specific matching:
- Pin -> characteristic reverse map
- Compatible channels for a selected pin
"""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

from testerkit.config_errors import ConfigError
from testerkit.models.capability import Capability, InstrumentCapability, Signal
from testerkit.models.enums import Direction, MeasurementFunction
from testerkit.models.names_and_units import convert, get_names_and_units

if TYPE_CHECKING:
    from testerkit.models.part import PartDefinition


def build_pin_characteristic_map(part: PartDefinition) -> dict[str, list[str]]:
    """Build reverse map: pin_key -> [characteristic names that reference it].

    This is used to look up which characteristics apply to a given pin,
    enabling capability matching when the user selects a pin.
    """
    result: dict[str, list[str]] = {}
    for char_name, char in part.characteristics.items():
        for pin_key in char.resolved_pins:
            if pin_key not in result:
                result[pin_key] = []
            result[pin_key].append(char_name)
    return result


def get_compatible_channels_for_pin(
    pin_key: str,
    char_by_pin: dict[str, list[str]],
    part: PartDefinition | None,
    instruments: dict[str, dict],
) -> set[str]:
    """Get instrument channels compatible with a selected pin.

    Returns "role:channel" keys that can handle this pin's characteristics.
    Only channels whose capability parameters actually satisfy the requirement
    are included (not all channels on the instrument).

    When no characteristic data is available, all channels are returned
    as compatible (manual wiring mode).

    Args:
        pin_key: The selected pin key.
        char_by_pin: Reverse map from build_pin_characteristic_map().
        part: PartDefinition model (may be None).
        instruments: Dict of role -> {type, driver, capabilities, channels}.
    """
    # Get all channels across all instruments
    all_channels: set[str] = set()
    for role, inst in instruments.items():
        for ch in inst.get("channels", ["1"]):
            all_channels.add(f"{role}:{ch}")

    # If no characteristics for this pin, all channels are compatible
    char_names = char_by_pin.get(pin_key, [])
    if not char_names or not part:
        return all_channels

    # Get required capabilities from characteristics
    requirements: list[Capability] = []
    for char_name in char_names:
        char = part.characteristics.get(char_name)
        if char:
            requirements.append(char)

    if not requirements:
        return all_channels

    # Check each instrument's capabilities against requirements
    compatible: set[str] = set()
    for role, inst in instruments.items():
        caps = inst.get("capabilities", [])
        if not caps:
            # No capability data — treat all channels as compatible
            for ch in inst.get("channels", ["1"]):
                compatible.add(f"{role}:{ch}")
            continue

        # Check each requirement against each capability
        for req in requirements:
            for ch in _get_channels_satisfying(caps, req):
                compatible.add(f"{role}:{ch}")

    return compatible


def _get_channels_satisfying(
    capabilities: list[InstrumentCapability], requirement: Capability
) -> list[str]:
    """Get channels from capabilities that satisfy a requirement.

    Returns the channels of capabilities that match function,
    direction, AND parameter ranges. Readback capabilities are excluded.
    If a matching capability has no channels field, returns ["1"] as default.
    """
    req_function = requirement.function
    req_direction = requirement.direction
    req_signals = requirement.signals or {}

    matching_channels: list[str] = []

    for cap in capabilities:
        # Skip readback capabilities — not primary measurement
        if cap.readback:
            continue

        cap_function = cap.function
        cap_direction = cap.direction

        # Parse enums if they're strings
        try:
            if isinstance(cap_function, str):
                cap_function = MeasurementFunction(cap_function)
            if isinstance(cap_direction, str):
                cap_direction = Direction(cap_direction)
        except ValueError:
            continue

        # Function must match
        if cap_function != req_function:
            continue

        # Directions must be complementary:
        # - UUT input (receives) ↔ instrument output (sources)
        # - UUT output (provides) ↔ instrument input (measures)
        # BIDIR instruments match either direction
        if cap_direction == Direction.BIDIR:
            pass  # BIDIR matches anything
        elif req_direction == Direction.INPUT and cap_direction != Direction.OUTPUT:
            continue
        elif req_direction == Direction.OUTPUT and cap_direction != Direction.INPUT:
            continue
        elif req_direction == Direction.BIDIR:
            pass  # BIDIR requirement matches any capability

        # Signal range check
        if not _signals_satisfy(cap.signals or {}, req_signals):
            continue

        # This capability matches — extract its channels
        matching_channels.extend(cap.resolved_channels or ["1"])

    return matching_channels


def _signals_satisfy(cap_measures: dict[str, Signal], req_measures: dict[str, Signal]) -> bool:
    """Check if capability signals satisfy required signals.

    Numeric comparisons are normalised to SI base unit so that e.g.
    a 6 mA requirement is correctly compared against a 5 A capability.
    """
    for measure_name, req_measure in req_measures.items():
        cap_signal = cap_measures.get(measure_name)
        if cap_signal is None:
            if req_measure.range is not None or req_measure.value is not None:
                return False
            continue

        cap_range = cap_signal.range

        # Determine unit scale factor: convert requirement values into
        # the capability's unit scale so numbers are directly comparable.
        req_unit = req_measure.unit
        cap_unit = cap_signal.unit or (cap_range.unit if cap_range else None)
        scale = _unit_scale_factor(req_unit, cap_unit)

        # Check value containment (scale requirement value to cap unit)
        if req_measure.value is not None and cap_range:
            scaled_val = req_measure.value * scale
            if cap_range.low is not None and scaled_val < cap_range.low:
                return False
            if cap_range.high is not None and scaled_val > cap_range.high:
                return False

        # Check range containment (scale requirement range to cap unit)
        if req_measure.range is not None and cap_range:
            if (
                req_measure.range.low is not None
                and cap_range.low is not None
                and req_measure.range.low * scale < cap_range.low
            ):
                return False
            if (
                req_measure.range.high is not None
                and cap_range.high is not None
                and req_measure.range.high * scale > cap_range.high
            ):
                return False

    return True


def _unit_scale_factor(req_unit: str | None, cap_unit: str | None) -> float:
    """Return the multiplier to convert a requirement value into capability unit.

    ``req_value * scale`` is in *cap_unit* when the two units differ only by an SI
    prefix (``mA`` and ``A``). If a unit is absent, or the two do not convert, returns
    1.0 (no scaling).
    """
    if not req_unit or not cap_unit or req_unit == cap_unit:
        return 1.0
    try:
        return float(convert(Decimal(1), req_unit, cap_unit, get_names_and_units()))
    except ConfigError:
        return 1.0


def resolve_instrument_capabilities(station_config) -> dict:
    """Enrich station config instruments with capabilities from the instrument library.

    Converts StationDefinition model to dict, then enriches each instrument
    with capabilities from the catalog. This is the designer's model→dict
    boundary — the designer uses mutable dicts internally for NiceGUI binding.
    """
    from testerkit.models.station import StationDefinition

    if isinstance(station_config, StationDefinition):
        station_config = station_config.model_dump()
    instruments = station_config.get("instruments", {})
    for _role, inst in instruments.items():
        inst_type = inst.get("type", "")
        if not inst_type:
            continue
        # Skip if capabilities already populated
        existing_caps = inst.get("capabilities")
        if existing_caps:
            continue

        # definition takes priority (model-specific > generic library)
        definition = inst.get("definition")
        if definition:
            from testerkit.store import resolve_catalog_ref

            entry = resolve_catalog_ref(definition)
            if entry:
                # Store InstrumentCapability objects directly (not dicts)
                inst["capabilities"] = list(entry.capabilities)
                if not inst.get("channels"):
                    inst["channels"] = entry.channel_names
                continue

        # No definition — skip with warning
        import logging

        logging.getLogger(__name__).warning(
            "Instrument '%s' (type=%s) has no definition — skipping capability resolution",
            _role,
            inst_type,
        )

    return station_config
