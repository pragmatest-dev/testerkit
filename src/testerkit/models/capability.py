"""Capability models for matching parts to stations.

Signal/Capability hierarchy: describes what an instrument or part
can measure/source, with typed parameter dictionaries for signals,
conditions, controls, and attributes.

Schema versioning
-----------------

``CATALOG_SCHEMA_VERSION`` pins the on-disk shape that catalog YAML
files must conform to. Reset to **"1.0"** at the 0.3.0 release as the
designed baseline, deliberately decoupled from the package version.
SemVer, same rule as the durable data stores: MINOR ("1.0" -> "1.1") is
additive (new optional fields; consumers ignore unknowns via Pydantic's
``extra="ignore"`` default); MAJOR ("1.x" -> "2.0") is a breaking reshape
(rename / removal / type-narrowing) that needs a migration tool + a
release-note callout. Unlike the four daemon durable stores, catalog YAML
is user-authored config — it is *not* ingested through the daemon's
read-time-adapt seam, so its version lives here rather than in
``testerkit.data.schema_versions``.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Self

from pydantic import BaseModel, Field, computed_field, model_validator

from testerkit.config_errors import ConfigError
from testerkit.models.enums import (
    ConnectorType,
    Direction,
    GroundTopology,
    MeasurementFunction,
    TerminalRole,
)
from testerkit.models.names_and_units import (
    UnitSymbol,
    project_names_and_units,
    resolve_dimension,
    standard_when_name,
)
from testerkit.utils.ranges import expand_range

CATALOG_SCHEMA_VERSION = "1.0"

# =============================================================================
# Spec-level models
# =============================================================================


class SpecQualifier(StrEnum):
    """Qualification level for a specification value.

    Industry-standard datasheet semantic (Keysight / Keithley / R&S).
    Capability matching can/should distinguish a warranted spec from
    a typical-only one when checking whether an instrument meets a
    part requirement — see ROADMAP "SpecQualifier matching" for
    the wiring plan.

    - **guaranteed**: Warranted spec — part must meet it,
      guardbanded for measurement uncertainty.
    - **typical**: Expected performance across multiple units, not
      warranted.
    - **nominal**: Design target / expected value, not warranted or
      tested.
    - **supplemental**: Informational performance data, not warranted.
    """

    GUARANTEED = "guaranteed"
    TYPICAL = "typical"
    NOMINAL = "nominal"
    SUPPLEMENTAL = "supplemental"


class RangeSpec(BaseModel):
    """Specification for measurement or output range."""

    model_config = {"extra": "forbid"}

    min: float | None = None
    max: float | None = None
    unit: UnitSymbol = ""


class PointSpec(BaseModel):
    """A single numeric value with optional unit.

    Used in SpecBand ``when`` clauses when a point value needs explicit unit
    (e.g., ``frequency: {value: 100000000, unit: Hz}``).
    """

    model_config = {"extra": "forbid"}

    value: float
    unit: UnitSymbol = ""


class ListSpec(BaseModel):
    """A discrete set of allowed values with optional unit.

    Used in SpecBand ``when`` clauses for membership matching
    (e.g., ``impedance: {values: [50, 600], unit: ohm}``).
    """

    model_config = {"extra": "forbid"}

    values: list[str | float | bool]
    unit: UnitSymbol = ""


class AccuracySpec(BaseModel):
    """Specification for measurement accuracy."""

    model_config = {"extra": "forbid"}

    pct_reading: float | None = None  # % of reading
    pct_range: float | None = None  # % of range
    absolute: float | None = None  # Fixed offset
    unit: UnitSymbol | None = (
        None  # Units of absolute value (e.g., "dB") when different from signal
    )

    def total_uncertainty(self, value: float, range_max: float) -> float:
        """Calculate total uncertainty at a given value and range.

        Combines all applicable uncertainty components:
        - pct_reading: percentage of the measured value
        - pct_range: percentage of the full-scale range
        - absolute: fixed offset

        Returns the total uncertainty as an absolute value.
        """
        u = 0.0
        if self.pct_reading is not None:
            u += (self.pct_reading / 100) * abs(value)
        if self.pct_range is not None:
            u += (self.pct_range / 100) * abs(range_max)
        if self.absolute is not None:
            u += self.absolute
        return u


class ResolutionSpec(BaseModel):
    """Specification for measurement resolution."""

    model_config = {"extra": "forbid"}

    bits: int | None = None  # ADC resolution
    digits: float | None = None  # Display digits (e.g., 6.5)
    value: float | None = None  # Absolute resolution
    unit: UnitSymbol | None = None


class ChannelTopology(BaseModel):
    """Physical topology of a single instrument channel.

    Describes the physical terminals, connector type, and ground topology
    for a channel. Used in catalog and instrument library entries to model
    how instruments physically connect to the UUT.

    Example YAML:
        "1":
          label: "6V/5A Output"
          terminals: [hi, lo, sense_hi, sense_lo]
          connector: binding_post
          ground: floating
    """

    model_config = {"extra": "forbid"}

    label: str | None = None  # Display name, e.g., "6V/5A Output"
    terminals: list[TerminalRole] = Field(default_factory=list)
    connector: ConnectorType | None = None
    connector_pin: dict[str, int | str] | None = None  # Terminal role → pin number/name
    ground: GroundTopology = GroundTopology.SHARED
    optional: bool = False  # Channel may not be present on all configurations


class SpecBand(BaseModel):
    """Condition-dependent specification override for a parameter.

    Each band says "at this operating point, here are the specs."
    The ``when`` keys reference sibling parameter names (signals,
    conditions, or controls); multiple keys are ANDed (all must match).
    Empty dict means unconditional (always applies).

    Any field that is ``None`` means "no override — use the top-level default."

    Example YAML (accuracy varies with frequency):
        bands:
          - when:
              frequency: {min: 3, max: 5, unit: Hz}
            accuracy: {pct_reading: 0.35, pct_range: 0.03}

    Example YAML (range derated at high frequency):
        bands:
          - when:
              frequency: {min: 3e9, max: 6e9, unit: Hz}
            range: {min: -130, max: 5, unit: dBm}
            accuracy: {absolute: 0.8}
    """

    model_config = {"extra": "forbid"}

    when: dict[
        str,
        RangeSpec | PointSpec | ListSpec | str | float | bool | list[str | float | bool],
    ] = Field(default_factory=dict)
    range: RangeSpec | None = None  # Derated range at this operating point
    value: float | str | None = None  # Nominal/typical at this operating point
    unit: UnitSymbol | None = None  # Override parent unit for this band
    accuracy: AccuracySpec | None = None
    resolution: ResolutionSpec | None = None
    qualifier: SpecQualifier | None = None

    @model_validator(mode="after")
    def _standard_when_names(self) -> Self:
        """``when:`` keys are stored under the standard name; a synonym warns."""
        renamed = {standard_when_name(key): spec for key, spec in self.when.items()}
        if len(renamed) != len(self.when):
            raise ConfigError(
                field="when",
                problem="two `when:` keys name the same dimension",
                fix="keep one of them",
            )
        self.when = renamed
        return self


# =============================================================================
# Parameter types
# =============================================================================


class Signal(BaseModel):
    """A measurable/sourceable parameter — the primary signal dimension.

    Used for what's being measured or sourced: range defines the operating
    envelope, accuracy/resolution define the quality of measurement.
    Top-level accuracy/resolution are defaults; ``bands`` holds condition-dependent
    overrides (e.g., accuracy varies with frequency).

    Example YAML (instrument):
        signals:
          voltage:
            range: {min: 0.1, max: 1000, unit: V}
            accuracy: {pct_reading: 0.0035, pct_range: 0.0006}
            resolution: {digits: 6.5}
            bands:
              - when:
                  frequency: {min: 3, max: 5, unit: Hz}
                accuracy: {pct_reading: 0.35, pct_range: 0.03}

    Example YAML (part):
        signals:
          voltage:
            value: 3.3
            unit: V
    """

    model_config = {"extra": "forbid"}

    range: RangeSpec | None = None
    accuracy: AccuracySpec | None = None
    resolution: ResolutionSpec | None = None
    value: float | None = None
    unit: UnitSymbol | None = None
    bands: list[SpecBand] | None = None
    qualifier: SpecQualifier | None = None


class Condition(BaseModel):
    """An operating condition that affects accuracy of other parameters.

    Conditions are NOT user-adjustable — they describe the operating
    environment or calibration state under which specs were characterized.
    Use controls for user-settable parameters.

    Example YAML (continuous):
        conditions:
          frequency:
            range: {min: 3, max: 300000, unit: Hz}

    Example YAML (discrete):
        conditions:
          calibration_interval:
            options: ["24_hour", "90_day", "1_year", "2_year"]
    """

    model_config = {"extra": "forbid"}

    range: RangeSpec | None = None
    options: list[float | str | bool] | None = None
    unit: UnitSymbol | None = None
    default: float | str | bool | None = None
    bands: list[SpecBand] | None = None


class Control(BaseModel):
    """A user-configurable knob or setting.

    Controls are instrument settings the user can adjust, like motor position,
    temperature setpoint, or compliance limit. They have a range of valid
    values or a set of discrete options.

    Unlike :class:`Signal`, controls do not carry an ``accuracy`` field —
    the user sets the value, so there's no measurement uncertainty to
    track. ``resolution`` is still meaningful (the smallest step the
    instrument honors).

    Example YAML:
        controls:
          position:
            range: {min: 0, max: 300, unit: mm}
          coupling:
            options: ["AC", "DC"]
            default: "DC"
          autorange:
            options: [true, false]
            default: true
    """

    model_config = {"extra": "forbid"}

    range: RangeSpec | None = None
    options: list[float | str | bool] | None = None
    unit: UnitSymbol | None = None
    default: float | str | bool | None = None
    resolution: ResolutionSpec | None = None
    bands: list[SpecBand] | None = None


class Attribute(BaseModel):
    """A fixed hardware fact or performance characteristic.

    Attributes are not adjustable — they describe inherent instrument
    capabilities like bandwidth, sample rate, or input impedance.

    When an attribute varies by operating condition (e.g., test current
    depends on resistance range), use ``bands`` for condition-dependent
    overrides — same pattern as ``Signal.bands``.

    Example YAML:
        attributes:
          bandwidth:
            value: 200000000
            unit: Hz
          operating_temperature:
            range: {min: 0, max: 55, unit: degC}
          test_current:
            value: 0.001
            unit: A
            bands:
              - when: {range: 100}
                value: 0.001
              - when: {range: 10000}
                value: 0.0001
          scpi_version:
            value: "1997.0"
          supported_emulations:
            options: ["8340", "8360", "83700"]
    """

    model_config = {"extra": "forbid"}

    value: float | str | bool | None = None
    range: RangeSpec | None = None
    options: list[float | str | bool] | None = None
    unit: UnitSymbol | None = None
    bands: list[SpecBand] | None = None
    qualifier: SpecQualifier | None = None

    @model_validator(mode="after")
    def _require_value_range_or_options(self) -> Self:
        has_value = self.value is not None
        has_range = self.range is not None
        has_options = self.options is not None
        has_bands = self.bands is not None and len(self.bands) > 0
        count = sum([has_value, has_range, has_options])
        if count == 0 and not has_bands:
            raise ValueError(
                "Attribute must provide one of: 'value', 'range', 'options',"
                " or 'bands' (condition-dependent)"
            )
        if count > 1:
            raise ValueError(
                "Attribute cannot have more than one of 'value', 'range', and 'options'"
            )
        return self


# =============================================================================
# Condition keys vocabulary
# =============================================================================


class ConditionKey(StrEnum):
    """Canonical keys for the ``conditions`` dict on a Capability.

    Generated from ``names_and_units.yaml``; do not edit between the markers.
    Used as a shared vocabulary so parts and instruments use the same names.

    Derived from audit of 150+ instrument datasheets across 19 vendors and IVI
    Foundation class specifications (IVI-DMM, IVI-Scope, IVI-FGen, IVI-DCPwr).
    """

    # GENERATED:condition-key:start
    FREQUENCY = "frequency"
    TEMPERATURE = "temperature"
    HUMIDITY = "humidity"
    CALIBRATION_INTERVAL = "calibration_interval"
    NPLC = "nplc"
    AUTO_ZERO = "auto_zero"
    COUPLING = "coupling"
    IMPEDANCE = "impedance"
    SENSE_MODE = "sense_mode"
    SAMPLE_RATE = "sample_rate"
    BANDWIDTH = "bandwidth"
    FILTER = "filter"
    GATE_TIME = "gate_time"
    ACQUISITION_MODE = "acquisition_mode"
    TIME_CONSTANT = "time_constant"
    SIGNAL_LEVEL = "signal_level"
    CREST_FACTOR = "crest_factor"
    LOAD = "load"
    INPUT_VOLTAGE = "input_voltage"
    VOLTAGE = "voltage"
    CURRENT = "current"
    DUTY_CYCLE = "duty_cycle"
    SLEW_RATE = "slew_rate"
    SETTLING_TIME = "settling_time"
    SENSOR = "sensor"
    WAVELENGTH = "wavelength"
    OFFSET = "offset"
    CARRIER_FREQUENCY = "carrier_frequency"
    OFFSET_FREQUENCY = "offset_frequency"
    RESISTANCE = "resistance"
    RESISTANCE_RANGE = "resistance_range"
    CURRENT_RANGE = "current_range"
    VOLTAGE_RANGE = "voltage_range"
    INPUT_RANGE = "input_range"
    OUTPUT_RANGE = "output_range"
    CAPACITANCE_RANGE = "capacitance_range"
    # GENERATED:condition-key:end


# =============================================================================
# Capability models
# =============================================================================


class Capability(BaseModel):
    """What a signal endpoint can do — shared by parts and instruments.

    Base class for both part characteristics and instrument capabilities.
    Describes a measurement function with direction and typed parameter dicts.

    Parameter categories (ATML/IVI/IEEE 1641 lineage):
    - ``signals``: What's being measured/sourced (range + accuracy + resolution + specs)
    - ``conditions``: What affects accuracy (range only, feeds SpecBand lookup)
    - ``controls``: User-configurable knobs (range or options)
    - ``attributes``: Fixed hardware facts (value + unit + compare)
    """

    model_config = {"extra": "forbid"}

    function: MeasurementFunction
    direction: Direction
    signals: dict[str, Signal] = Field(default_factory=dict)
    conditions: dict[str, Condition] = Field(default_factory=dict)
    controls: dict[str, Control] = Field(default_factory=dict)
    attributes: dict[str, Attribute] = Field(default_factory=dict)
    unit: UnitSymbol | None = None
    bands: list[SpecBand] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_band_when_keys(self) -> Self:
        """Warn when SpecBand ``when`` keys don't reference known siblings.

        Every key in ``signal.bands[].when`` should match a name in
        either ``signals``, ``conditions``, or ``controls`` on the parent
        capability. Unknown keys indicate a typo or missing declaration.
        """
        # Enforce disjoint namespaces across signals/conditions/controls
        for a_name, a_keys, b_name, b_keys in [
            ("signals", set(self.signals), "conditions", set(self.conditions)),
            ("signals", set(self.signals), "controls", set(self.controls)),
            ("conditions", set(self.conditions), "controls", set(self.controls)),
        ]:
            overlap = a_keys & b_keys
            if overlap:
                raise ValueError(
                    f"{self.function.value}: keys {sorted(overlap)} appear in "
                    f"both {a_name} and {b_name} — each dimension must appear "
                    f"in exactly one"
                )

        known = set(self.signals) | set(self.conditions) | set(self.controls)
        if not known:
            return self
        names = project_names_and_units()
        known |= {resolve_dimension(name, names) for name in known}

        def _check_bands(owner_label: str, bands: list[SpecBand] | None) -> None:
            if not bands:
                return
            for i, band in enumerate(bands):
                for key in band.when:
                    if key not in known:
                        raise ValueError(
                            f"{self.function.value}: {owner_label} "
                            f"bands[{i}] references unknown condition key "
                            f"'{key}' (known: {sorted(known)})"
                        )

        # Build units lookup from siblings: signal/condition/control name → unit
        units_map: dict[str, str] = {}
        for name, sig in self.signals.items():
            if sig.range and sig.range.unit:
                units_map[name] = sig.range.unit
        for name, cond in self.conditions.items():
            if cond.range and cond.range.unit:
                units_map[name] = cond.range.unit
        for name, ctrl in self.controls.items():
            if ctrl.range and ctrl.range.unit:
                units_map[name] = ctrl.range.unit

        def _resolve_band_when_units(bands: list[SpecBand] | None) -> None:
            if not bands:
                return
            for band in bands:
                for key, val in band.when.items():
                    if isinstance(val, RangeSpec) and not val.unit and key in units_map:
                        val.unit = units_map[key]
                    elif isinstance(val, PointSpec) and not val.unit and key in units_map:
                        val.unit = units_map[key]
                    elif isinstance(val, ListSpec) and not val.unit and key in units_map:
                        val.unit = units_map[key]

        for sig_name, sig in self.signals.items():
            _check_bands(f"signal '{sig_name}'", sig.bands)
            _resolve_band_when_units(sig.bands)
        for cond_name, cond in self.conditions.items():
            _check_bands(f"condition '{cond_name}'", cond.bands)
            _resolve_band_when_units(cond.bands)
        for ctrl_name, ctrl in self.controls.items():
            _check_bands(f"control '{ctrl_name}'", ctrl.bands)
            _resolve_band_when_units(ctrl.bands)
        for attr_name, attr in self.attributes.items():
            _check_bands(f"attribute '{attr_name}'", attr.bands)
            _resolve_band_when_units(attr.bands)
        return self


class InstrumentCapability(Capability):
    """Instrument capability + channels + operational metadata.

    Example YAML:
        - function: dc_voltage
          direction: input
          signals:
            voltage:
              range: {min: 0.0001, max: 1000, unit: V}
              accuracy: {pct_reading: 0.0035, pct_range: 0.0006}
              resolution: {digits: 6.5}
          conditions:
            frequency:
              range: {min: 3, max: 300000, unit: Hz}
          channels: ["1"]
          readback: false
    """

    channels: str | list[str] = Field(default_factory=list)  # Range: "1:4", list, or int
    readback: bool = False  # Built-in meter, not primary measurement

    @computed_field
    @property
    def resolved_channels(self) -> list[str]:
        """Expand channels to list, handling range syntax.

        Supports:
        - Explicit list: ["1", "2", "3"] → ["1", "2", "3"]
        - Range string: "CH[1:4]" → ["CH1", "CH2", "CH3", "CH4"]
        - Numeric range: "1:4" → ["1", "2", "3", "4"]
        - Single string: "1" → ["1"]
        """
        if isinstance(self.channels, list):
            return [str(ch) for ch in self.channels]
        return expand_range(self.channels)


def band_matches(band: SpecBand, params: dict[str, float | str | bool]) -> bool:
    """Check if all ``when`` clauses in a SpecBand match the given params.

    Shared by part spec lookup and instrument capability matching.
    An empty ``when`` dict matches any query (unconditional spec).
    """
    names = project_names_and_units()
    standard = {resolve_dimension(key, names): value for key, value in params.items()}
    for key, spec in band.when.items():
        val = standard.get(key)
        if val is None:
            return False
        if isinstance(spec, RangeSpec):
            if isinstance(val, (int, float)):
                if spec.min is not None and val < spec.min:
                    return False
                if spec.max is not None and val > spec.max:
                    return False
        elif isinstance(spec, PointSpec):
            if val != spec.value:
                return False
        elif isinstance(spec, ListSpec):
            if val not in spec.values:
                return False
        elif isinstance(spec, list):
            if val not in spec:
                return False
        else:  # str, float, bool — equality
            if val != spec:
                return False
    return True
