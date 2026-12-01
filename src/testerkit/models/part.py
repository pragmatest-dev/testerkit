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
from testerkit.models.capability import Capability, SpecBand, select_band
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

    designator: str  # Pin designator: "J1.1", "TP5", "U3.14"
    net: str | None = None  # Schematic net name
    type: PinRole = PinRole.SIGNAL  # Pin type for routing
    description: str | None = None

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

    pin: str  # Reference to Pin key
    role: str  # "clock", "data", "chip_select", "strobe", etc.
    index: int | None = None  # For multi-bit: DATA[0], DATA[1]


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

    protocol: str  # "i2c", "spi", "uart", "parallel", "custom"
    signals: list[BusSignal] = Field(default_factory=list)
    parameters: dict[str, Any] = Field(default_factory=dict)
    description: str | None = None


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
              value: 3.3
              accuracy: {pct_reading: 3.0}
    """

    # Physical interface - AT LEAST ONE REQUIRED
    pin: str | None = None  # Single pin reference (Part.pins key)
    pins: str | list[str] = Field(default_factory=list)  # Multiple pins (range: "GPIO[0:7]")
    net: str | None = None  # Schematic net name (matches fixture routing)
    signal_group: str | None = None  # Reference to Part.signal_groups key

    # Traceability
    datasheet_ref: str | None = None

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

    def get_spec_at(self, params: dict[str, float | str | bool]) -> SpecBand | None:
        """Find the SpecBand matching the given operating point.

        Args:
            params: Dictionary of condition parameters (e.g., {"temperature": 25}).
                Each value is checked against the RangeSpec in the band's ``when`` clause.

        Returns:
            The innermost SpecBand whose ``when`` holds for *params*, or None if no band does.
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
              - value: 3.3
                accuracy: {pct_reading: 3.0}
    """

    model_config = {"extra": "forbid"}

    id: SkipJsonSchema[str] = Field(exclude=True)
    # A readable label; defaults to the id (the file name).
    name: str | None = None
    part_number: str | None = None
    base: str | None = None
    description: str | None = None
    revision: str | None = None
    datasheet: str | None = None
    schematic: str | None = None
    driver: str | None = None  # Dotted import path (e.g., "drivers.my_board.MyBoard")

    # Physical interface (ATML: UUT Ports)
    pins: dict[str, Pin] = Field(default_factory=dict)
    signal_groups: dict[str, SignalGroup] = Field(default_factory=dict)

    # Electrical characteristics
    characteristics: dict[str, PartCharacteristic] = Field(default_factory=dict)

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
