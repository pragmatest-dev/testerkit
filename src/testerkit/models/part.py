"""Pydantic models for part specifications.

This module defines the information model for parts (UUTs) such that specs
flow down to:
1. Required capabilities (what instruments are needed)
2. Station config (which instruments at which addresses)
3. Test limits (derived from specs with guardbands)
4. Test code (what to measure, what limits to apply)
5. Results (full traceability back to specs)

Key design principle: PartDefinition characteristics and instrument capabilities share
the same base model (Capability) with MeasurementFunction, Direction,
and typed parameter dicts (signals, conditions, controls, attributes).
This enables direct capability matching without lossy conversion — direction
pairing lives in the matching service.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Self

from pydantic import BaseModel, Field, computed_field, model_validator
from pydantic.json_schema import SkipJsonSchema

from testerkit.config_errors import ConfigError
from testerkit.models.capability import Capability, PartBand, select_band
from testerkit.models.names_and_units import check_units_meet, converted, project_names_and_units
from testerkit.utils.ranges import expand_range

_PIN_KEY_REPLACEMENTS = {"name": "designator", "role": "type"}


class PinRole(StrEnum):
    """Role of a physical UUT pin in the test system.

    Distinguishes signal, ground, power, and reference pins so the
    auto-match algorithm can route them correctly (e.g., ground pins
    fan out to instrument LO terminals instead of competing for
    measurement channels).
    """

    SIGNAL = "signal"  # Measured/stimulated signal
    GROUND = "ground"  # Current return / reference
    POWER = "power"  # Power input/output (VIN, VOUT)
    REFERENCE = "reference"  # Voltage reference, not driven


class Pin(BaseModel):
    """Physical pin/pad on the UUT (ATML: Port).

    Represents a single connection point that can be routed through
    a fixture to an instrument. The ``type`` field classifies the pin's
    purpose (signal, ground, power, reference) for fixture routing.

    Example YAML:
        pins:
          VIN:
            designator: "J1.1"
            net: "VIN_5V"
            type: power
            description: "5V power input from bench supply"
          VOUT:
            designator: "J1.3"
            net: "VOUT_3V3"
            description: "3.3V regulated output"
          GND:
            designator: "J1.2"
            net: "GND"
            type: ground
    """

    model_config = {"extra": "forbid"}

    designator: str = Field(
        description=(
            "Marking of the pin on the board or in the schematic, such as `J1.1` or `TP5`."
        )
    )
    net: str | None = Field(
        default=None,
        description=(
            "Net of the pin in the schematic; pins with the same net are one electrical point."
        ),
    )
    type: PinRole = Field(default=PinRole.SIGNAL, description="What the pin carries.")
    description: str | None = Field(default=None, description="What the pin is, as free text.")

    @model_validator(mode="before")
    @classmethod
    def _reject_old_keys(cls, data: Any) -> Any:
        if isinstance(data, dict):
            for old, new in _PIN_KEY_REPLACEMENTS.items():
                if old in data:
                    raise ConfigError(
                        field=old,
                        problem=f"`{old}` is no longer a key here",
                        fix=f"use `{new}`",
                    )
        return data


class BusSignal(BaseModel):
    """A signal within a bus group.

    Example YAML:
        signals:
          - pin: SDA
            role: data
          - pin: SCL
            role: clock
    """

    model_config = {"extra": "forbid"}

    pin: str = Field(description="Pin that carries the signal, by its name under `pins`.")
    role: str = Field(description="What the signal does on the bus, such as `clock` or `data`.")
    index: int | None = Field(
        default=None, description="Number of the bit, for a signal with several pins."
    )


class SignalGroup(BaseModel):
    """Grouped signals forming a bus interface (ATML: Bus).

    Used for protocols like I2C, SPI, UART where multiple signals
    must be treated as a unit for routing and testing.

    Example YAML:
        signal_groups:
          i2c_main:
            protocol: i2c
            signals:
              - pin: SDA
                role: data
              - pin: SCL
                role: clock
            parameters:
              frequency: 400000
    """

    model_config = {"extra": "forbid"}

    protocol: str = Field(description="Protocol of the bus, such as `i2c` or `spi`, as free text.")
    signals: list[BusSignal] = Field(
        default_factory=list, description="Pins of the bus, with what each one does."
    )
    parameters: dict[str, Any] = Field(
        default_factory=dict,
        description="Settings of the bus, such as its speed, as a note; nothing checks them.",
    )
    description: str | None = Field(default=None, description="What the bus is for, as free text.")


def band_in_unit(band: PartBand, unit: str | None) -> PartBand:
    """*band* with its values and its fixed accuracy in *unit*, the characteristic's (Y306).

    A band without a unit is in the characteristic's, an accuracy without one in the band's.

    Raises:
        ConfigError: a unit does not convert.
    """
    names = project_names_and_units()
    source = band.unit or unit
    update: dict[str, Any] = {}
    if unit and source and source != unit:
        for field in ("low", "high", "nominal", "typical"):
            value = getattr(band, field)
            if isinstance(value, (int, float)):
                update[field] = converted(value, source, unit, names)
        update["unit"] = None
    accuracy, target = band.accuracy, unit or source
    stated = accuracy.unit or source if accuracy else None
    if accuracy and stated and target and stated != target:
        size = accuracy.absolute
        if size is not None:
            size = converted(size, stated, target, names)
        update["accuracy"] = accuracy.model_copy(update={"absolute": size, "unit": None})
    return band.model_copy(update=update) if update else band


class PartCharacteristic(Capability):
    """Part capability + physical interface + traceability (ATML: UUT Characteristic).

    Extends Capability with part-specific fields: physical pin mapping,
    net names, signal groups, and datasheet references.

    The direction indicates whether the UUT provides (OUTPUT) or consumes (INPUT)
    this signal. Direction pairing for matching (UUT OUTPUT → instrument INPUT)
    lives in the matching service, not here.

    REQUIRES physical interface: Every characteristic must be tied to at least one
    physical connection point (pin, net, or signal_group).

    Example YAML:
        rail_3v3_output:
          function: dc_voltage
          direction: output
          unit: V
          pin: VOUT
          parameters:
            voltage:
              value: 3.3
              unit: V
          bands:
            - conditions:
                temperature: {low: 25, high: 25, unit: degC}
                load: {low: 0.1, high: 0.1, unit: A}
              nominal: 3.3
              accuracy: {pct_reading: 3.0}
    """

    # Physical interface - AT LEAST ONE REQUIRED
    pin: str | None = Field(
        default=None,
        description="Pin where the characteristic is measured, by its name under `pins`.",
    )
    pins: str | list[str] = Field(
        default_factory=list,
        description=(
            "Several pins with the same characteristic, as a list or a range such as `GPIO[0:7]`."
        ),
    )
    net: str | None = Field(
        default=None, description="Net where the characteristic is measured, in place of a pin."
    )
    signal_group: str | None = Field(
        default=None,
        description="Bus that the characteristic belongs to, by its name under `signal_groups`.",
    )

    # Traceability
    datasheet_ref: str | None = Field(
        default=None,
        description=(
            "Where the value stands in the datasheet; saved with each measurement of the "
            "characteristic."
        ),
    )

    bands: list[PartBand] = Field(  # pyright: ignore[reportIncompatibleVariableOverride]
        default_factory=list,
        description=(
            "Limits, targets and accuracy, each for its conditions; a part's limits come from here."
        ),
    )

    @model_validator(mode="after")
    def _band_units_convert(self) -> Self:
        """A band and its accuracy may differ from the characteristic only in the prefix."""
        names = project_names_and_units()
        for index, band in enumerate(self.bands):
            own = band.unit or self.unit
            accuracy = band.accuracy.unit if band.accuracy else None
            for field, unit, of in (
                (f"bands.{index}.unit", band.unit, self.unit),
                (f"bands.{index}.accuracy.unit", accuracy, own),
            ):
                try:
                    check_units_meet(unit, of, names)
                except ConfigError as error:
                    raise ConfigError(field=field, problem=error.problem, fix=error.fix) from error
        return self

    @computed_field
    @property
    def resolved_pins(self) -> list[str]:
        """Expand pins to list, handling range syntax.

        Supports:
        - Single pin: pin="TP_VOUT" → ["TP_VOUT"]
        - Explicit list: pins=["GPIO0", "GPIO1"] → ["GPIO0", "GPIO1"]
        - Range string: pins="GPIO[0:7]" → ["GPIO0", "GPIO1", ..., "GPIO7"]
        - Non-contiguous: pins="GPIO[0,2,4:6]" → ["GPIO0", "GPIO2", "GPIO4", "GPIO5", "GPIO6"]
        """
        if self.pin:
            return [self.pin]
        if self.pins:
            return expand_range(self.pins)
        return []

    @model_validator(mode="before")
    @classmethod
    def _reject_qualifier(cls, data: Any) -> Any:
        """A part file has no ``qualifier``, under ``signals`` and the other sections too (Y291)."""
        if not isinstance(data, dict):
            return data
        for section in ("signals", "conditions", "controls", "attributes"):
            entries = data.get(section)
            for name, entry in entries.items() if isinstance(entries, dict) else ():
                if not isinstance(entry, dict):
                    continue
                bands = entry.get("bands")
                held = [(f"{section}.{name}", entry)] + [
                    (f"{section}.{name}.bands.{i}", band)
                    for i, band in enumerate(bands if isinstance(bands, list) else [])
                ]
                for where, found in held:
                    if isinstance(found, dict) and "qualifier" in found:
                        raise ConfigError(
                            field=f"{where}.qualifier",
                            problem="`qualifier` is not a key in a part file",
                            fix="remove it; in a band, `low`, `high`, `nominal` and "
                            "`typical` say which value it is",
                        )
        return data

    @model_validator(mode="before")
    @classmethod
    def _reject_name_key(cls, data: Any) -> Any:
        if isinstance(data, dict) and "name" in data:
            raise ConfigError(
                field="name",
                problem="`name` is not a key inside a characteristic entry",
                fix="the entry's key is its name; remove `name:`",
            )
        return data

    @model_validator(mode="after")
    def validate_physical_interface(self) -> Self:
        """Ensure characteristic is tied to a physical interface.

        Every characteristic must specify WHERE on the UUT it applies.
        Resolution order if multiple are set:

        1. ``pin``           — single explicit pin (highest priority)
        2. ``pins``          — multi-pin selector / range string
        3. ``net``           — net name; resolves to all pins on that net
        4. ``signal_group``  — group name; resolves to the group's pins

        Setting more than one is allowed (the higher-priority field
        wins) but usually a sign of YAML drift — prefer the most
        specific level.
        """
        has_interface = any(
            [
                self.pin,
                self.pins,
                self.net,
                self.signal_group,
            ]
        )
        if not has_interface:
            raise ValueError(
                "Characteristic must specify physical interface: pin, pins, net, or signal_group"
            )
        return self

    def get_spec_at(self, params: dict[str, float | str | bool]) -> PartBand | None:
        """Find the PartBand matching the given operating point.

        Args:
            params: Dictionary of condition parameters (e.g., {"temperature": 25}).
                Each value is checked against the RangeSpec in the band's ``when`` clause.

        Returns:
            The innermost PartBand whose ``when`` holds for *params*, or None if no band does.
        """
        return select_band(self.bands, params)


class PartDefinition(BaseModel):
    """Part definition (ATML: UUT Description).

    Top-level model that ties together:
    - Part identification (id, name, revision)
    - Documentation references (datasheet, schematic)
    - Characteristics with condition matrices

    Example YAML:
        part:
          id: power_board_v1
          name: "DC-DC Power Board Rev A"
          revision: "A"
          datasheet: "docs/DS-001.pdf"

        characteristics:
          rail_3v3_output:
            function: dc_voltage
            direction: output
            unit: V
            pin: VOUT
            bands:
              - nominal: 3.3
                accuracy: {pct_reading: 3.0}
    """

    model_config = {"extra": "forbid"}

    id: SkipJsonSchema[str] = Field(exclude=True)
    name: str | None = Field(
        default=None, description="Name shown to people; left out, the file name."
    )
    part_number: str | None = Field(
        default=None,
        description="Part number that is saved with each run; left out, the file name.",
    )
    base: str | None = Field(
        default=None,
        description=(
            "Part definition that this one builds on: it takes over everything that this "
            "file doesn't change."
        ),
    )
    description: str | None = Field(default=None, description="What the part is, as free text.")
    revision: str | None = Field(
        default=None,
        description=(
            "Revision that this file is for; a file without one is used for all revisions "
            "that have no file of their own."
        ),
    )
    datasheet: str | None = Field(
        default=None, description="Path or web address of the datasheet, as a note."
    )
    schematic: str | None = Field(
        default=None, description="Path or web address of the schematic, as a note."
    )
    driver: str | None = Field(
        default=None,
        description=(
            "Driver that tests use to talk to the unit, as a Python import path such as "
            "`drivers.my_board.MyBoard`."
        ),
    )

    # Physical interface (ATML: UUT Ports)
    pins: dict[str, Pin] = Field(
        default_factory=dict,
        description="Pins of the part, by the name that fixtures and tests use.",
    )
    signal_groups: dict[str, SignalGroup] = Field(
        default_factory=dict, description="Buses of the part, by name."
    )

    # Electrical characteristics
    characteristics: dict[str, PartCharacteristic] = Field(
        default_factory=dict,
        description=(
            "What the part must do, by name: each one gives values with their limits and "
            "conditions."
        ),
    )

    @model_validator(mode="after")
    def _default_part_number(self) -> Self:
        if self.part_number is None:
            self.part_number = self.id
        if self.name is None:
            self.name = self.id
        return self

    def get_pins_by_net(self, net: str) -> list[str]:
        """Return pin IDs whose net matches the given name."""
        return [pid for pid, pin in self.pins.items() if pin.net == net]
