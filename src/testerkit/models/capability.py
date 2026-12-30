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

import re
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from functools import partial
from typing import Annotated, Any, Protocol, Self, TypeAlias, TypeVar

from pydantic import (
    AfterValidator,
    BaseModel,
    Field,
    WithJsonSchema,
    computed_field,
    field_validator,
    model_validator,
)

from testerkit.config_errors import ConfigError, ImpossibleValue
from testerkit.models.bounds import COMPARATOR_CHECKS, check_bound_sides
from testerkit.models.enums import (
    Comparator,
    ConnectorType,
    Direction,
    GroundTopology,
    MeasurementFunction,
    TerminalRole,
)
from testerkit.models.names_and_units import (
    NamesAndUnits,
    UnitSymbol,
    check_when_keys,
    project_names_and_units,
    resolve_unit,
)
from testerkit.utils.ranges import Names, names_in, written_list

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


_WRONG_RANGE_KEYS = {"min": "low", "max": "high"}


class RangeSpec(BaseModel):
    """An interval: ``{low, high, comparator, unit}``, the one bound shape (Y22).

    ``comparator`` (default ``GELE``, both ends included) says which ends are included; a
    one-sided comparator takes only its own bound. A missing bound leaves that side open.
    """

    model_config = {"extra": "forbid"}

    low: float | None = Field(
        default=None, description="Lowest value; left out, there is no lower end."
    )
    high: float | None = Field(
        default=None, description="Highest value; left out, there is no upper end."
    )
    comparator: Comparator = Field(
        default=Comparator.GELE, description="Which ends belong to the range: `GELE` includes both."
    )
    unit: UnitSymbol = Field(default="", description="Unit of `low` and `high`.")

    @model_validator(mode="before")
    @classmethod
    def _reject_min_max(cls, data: Any) -> Any:
        if isinstance(data, dict):
            for old, new in _WRONG_RANGE_KEYS.items():
                if old in data:
                    raise ConfigError(
                        field=old,
                        problem=f"{old!r} is not a range key",
                        fix=f"use {new!r}",
                    )
        return data

    @model_validator(mode="after")
    def _check_bounds(self) -> Self:
        if self.comparator in (Comparator.EQ, Comparator.NE):
            raise ConfigError(
                field="comparator",
                problem=f"comparator {self.comparator} does not describe a range",
                fix="use `value:` for one value, or a range comparator (GELE, GELT, GTLE, GTLT)",
            )
        check_bound_sides(self.low, self.high, self.comparator)
        return self

    def __contains__(self, value: object) -> bool:
        """True when *value* lies in the interval, ends decided by the comparator."""
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return False
        return COMPARATOR_CHECKS[str(self.comparator)](self, float(value))


class PointSpec(BaseModel):
    """A single numeric value with optional unit.

    Used in SpecBand ``when`` clauses when a point value needs explicit unit
    (e.g., ``frequency: {value: 100000000, unit: Hz}``).
    """

    model_config = {"extra": "forbid"}

    value: float = Field(description="The one value that is meant.")
    unit: UnitSymbol = Field(default="", description="Unit of `value`.")


class ListSpec(BaseModel):
    """A discrete set of allowed values with optional unit.

    Used in SpecBand ``when`` clauses for membership matching
    (e.g., ``impedance: {values: [50, 600], unit: ohm}``).
    """

    model_config = {"extra": "forbid"}

    values: list[str | float | bool] = Field(
        description="The values that are meant; one of them is enough."
    )
    unit: UnitSymbol = Field(default="", description="Unit of the values.")


def _check_order(found: RangeSpec, field: str | None = None) -> RangeSpec:
    """A range whose low end is above its high end holds no value."""
    if found.low is None or found.high is None or found.low <= found.high:
        return found
    low, high = _flow(found.low), _flow(found.high)
    unit = f" {found.unit}" if found.unit else ""
    raise ImpossibleValue(
        field=field,
        problem=f"the range starts at {low}{unit} and ends at {high}{unit}, below its start",
        fix=f"write `low:` no higher than `high:`, such as {{low: {high}, high: {low}}}",
    )


def _zero_or_more(model: BaseModel, names: Sequence[str], what: str) -> None:
    for name in names:
        value = getattr(model, name)
        if value is not None and value < 0:
            raise ImpossibleValue(
                field=name,
                problem=f"`{name}: {_flow(value)}` is below zero; {what} is 0 or more",
                fix=f"write `{name}: {_flow(abs(value))}`",
            )


OrderedRange: TypeAlias = Annotated[RangeSpec, AfterValidator(_check_order)]
"""A range of an instrument or part definition: ``low`` is not above ``high``."""


WhenValue: TypeAlias = (
    RangeSpec | PointSpec | ListSpec | str | float | bool | list[str | float | bool]
)
"""One ``when:`` entry: a bound, a single value, or a list (any-of)."""


def parse_when_value(spec: Any) -> Any:
    """One ``when:`` entry; a mapping is read as the bound, point or list its keys name.

    Choosing the model by key gives a bad key one clean error (``min`` / ``max`` get the
    did-you-mean) instead of a failure for every member of :data:`WhenValue`.
    """
    if isinstance(spec, dict):
        model = ListSpec if "values" in spec else PointSpec if "value" in spec else RangeSpec
        return model.model_validate(spec)
    return spec


class AccuracySpec(BaseModel):
    """Specification for measurement accuracy."""

    model_config = {"extra": "forbid"}

    pct_reading: float | None = Field(
        default=None,
        description="Part of the error that grows with the reading, in % of the reading.",
    )
    pct_range: float | None = Field(
        default=None, description="Part of the error that depends on the range, in % of the range."
    )
    absolute: float | None = Field(default=None, description="Fixed part of the error, in `unit`.")
    unit: UnitSymbol | None = Field(
        default=None, description="Unit of `absolute`; left out, the unit of the value."
    )

    @model_validator(mode="after")
    def _not_negative(self) -> Self:
        _zero_or_more(self, ("pct_reading", "pct_range", "absolute"), "an accuracy")
        return self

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

    bits: int | None = Field(default=None, description="Resolution in bits, for a converter.")
    digits: float | None = Field(
        default=None, description="Resolution in display digits, such as `6.5`."
    )
    value: float | None = Field(
        default=None, description="Smallest step that can be told apart, in `unit`."
    )
    unit: UnitSymbol | None = Field(
        default=None, description="Unit of `value`; left out, the unit of the signal."
    )

    @model_validator(mode="after")
    def _not_negative(self) -> Self:
        _zero_or_more(self, ("bits", "digits", "value"), "a resolution")
        return self


def _pins_in(text: str) -> list[str]:
    """The pins in a text such as "9, 10", "9;10" or "9 10". A label has spaces too, such as
    "chassis ground": a space separates only numbers."""
    pins: list[str] = []
    for part in re.split(r"[,;]", text):
        words = part.split()
        pins += words if all(word.isdigit() for word in words) else [part.strip()]
    return [pin for pin in pins if pin]


# The pins of one terminal: a list in Python; a file may also write one pin on its own.
_PIN = {"anyOf": [{"type": "integer"}, {"type": "string"}]}
_Pins = Annotated[
    list[int | str],
    WithJsonSchema({"anyOf": [*_PIN["anyOf"], {"type": "array", "items": _PIN}]}),
]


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

    label: str | None = Field(
        default=None, description="Name of the channel on the front panel, such as `6V/5A Output`."
    )
    terminals: list[TerminalRole] = Field(
        default_factory=list, description="Terminals of the channel, such as `hi` and `lo`."
    )
    connector: ConnectorType | None = Field(
        default=None, description="Kind of connector, as a note."
    )
    connector_pins: dict[str, _Pins] | None = Field(
        default=None,
        description=(
            "Pins or contacts of each terminal in the connector: one, or a list of them, as a note."
        ),
    )
    ground: GroundTopology = Field(
        default=GroundTopology.SHARED,
        description=(
            "How the ground of the channel is connected to the other channels and to earth."
        ),
    )
    optional: bool = Field(
        default=False,
        description=(
            "True for a channel that only some versions of the instrument have, as a note."
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def _old_key(cls, data: Any) -> Any:
        if isinstance(data, dict) and "connector_pin" in data:
            raise ConfigError(
                field="connector_pin",
                problem="`connector_pin:` is no longer a key",
                fix="rename it to `connector_pins:`",
            )
        return data

    @field_validator("connector_pins", mode="before")
    @classmethod
    def _pins_as_lists(cls, value: Any) -> Any:
        if not isinstance(value, dict):
            return value
        pins = {
            name: found if isinstance(found, list) else [found] for name, found in value.items()
        }
        for name, found in pins.items():
            if any(isinstance(pin, bool) for pin in found):
                raise ConfigError(
                    field=f"connector_pins.{name}",
                    problem="a pin is a number or a label, not true or false",
                    fix=f"write the pin, such as {name}: 3 (YAML reads yes, no, on and off "
                    "without quotes as true or false)",
                )
            listed = [
                part for pin in found for part in (_pins_in(pin) if isinstance(pin, str) else [pin])
            ]
            if listed == found:
                continue
            raise ConfigError(
                field=f"connector_pins.{name}",
                problem="several pins are written in one text",
                fix=f"write a list: {name}: [{', '.join(str(p) for p in listed)}]",
            )
        return pins


class ConditionBand(BaseModel):
    """What every band states: the conditions it holds under, and the accuracy there."""

    model_config = {"extra": "forbid"}

    when: dict[str, WhenValue] = Field(
        default_factory=dict,
        description=(
            "Conditions under which the band applies: a value, a list or a range for each "
            "condition."
        ),
    )
    unit: UnitSymbol | None = Field(
        default=None,
        description=(
            "Unit of the band's values; left out, the unit of the entry that holds the band."
        ),
    )
    accuracy: AccuracySpec | None = Field(
        default=None, description="Accuracy that applies under these conditions."
    )
    resolution: ResolutionSpec | None = Field(
        default=None, description="Resolution that applies under these conditions."
    )

    @field_validator("when", mode="before")
    @classmethod
    def _parse_when(cls, when: Any) -> Any:
        if isinstance(when, dict):
            return {key: parse_when_value(spec) for key, spec in when.items()}
        return when

    @field_validator("when")
    @classmethod
    def _when_ranges_in_order(cls, when: dict[str, WhenValue]) -> dict[str, WhenValue]:
        for name, spec in when.items():
            if isinstance(spec, RangeSpec):
                _check_order(spec, name)
        return when

    @model_validator(mode="after")
    def _check_when_names(self) -> Self:
        """A ``when:`` name close to a name the project declares warns."""
        check_when_keys(self.when)
        return self


class SpecBand(ConditionBand):
    """Condition-dependent specification override for a parameter.

    Each band says "at this operating point, here are the specs."
    The ``when`` keys reference sibling parameter names (signals,
    conditions, or controls); multiple keys are ANDed (all must match).
    Empty dict means unconditional (always applies).

    Any field that is ``None`` means "no override — use the top-level default."

    Example YAML (accuracy varies with frequency):
        bands:
          - when:
              frequency: {low: 3, high: 5, unit: Hz}
            accuracy: {pct_reading: 0.35, pct_range: 0.03}

    Example YAML (range derated at high frequency):
        bands:
          - when:
              frequency: {low: 3e9, high: 6e9, unit: Hz}
            range: {low: -130, high: 5, unit: dBm}
            accuracy: {absolute: 0.8}
    """

    range: OrderedRange | None = Field(
        default=None, description="Range that applies under these conditions."
    )
    value: float | str | None = Field(
        default=None, description="Expected value under these conditions."
    )
    qualifier: SpecQualifier | None = Field(
        default=None, description="How binding the datasheet value is, as a note."
    )


# Keys an instrument's band takes that a part's band does not (Y291).
_PART_BAND_RETIRED = {
    "value": (
        "`value` is no longer a key in a part's band",
        "write `nominal` for a target value, or `high` or `low` if it was a maximum or a minimum",
    ),
    "range": ("`range` is not a key in a part's band", "write `low` and `high`"),
    "qualifier": (
        "`qualifier` is not a key in a part's band",
        "use `low`, `high`, `nominal` and `typical`",
    ),
}


class PartBand(ConditionBand):
    """One row of a datasheet table: what a part guarantees, aims at and typically shows.

    Example YAML:
        bands:
          - {low: 3.2, nominal: 3.3, high: 3.6}
          - when: {temperature: 85}
            nominal: 3.3
            accuracy: {pct_reading: 4}
    """

    low: float | None = Field(
        default=None, description="Minimum in the datasheet; the lower end of the limit."
    )
    high: float | None = Field(
        default=None, description="Maximum in the datasheet; the upper end of the limit."
    )
    nominal: float | str | None = Field(
        default=None,
        description=(
            "Value that the design aims at; judges only together with a tolerance or an accuracy."
        ),
    )
    typical: float | str | None = Field(
        default=None, description="What most units show, as a note; it never judges."
    )

    @model_validator(mode="before")
    @classmethod
    def _reject_instrument_keys(cls, data: Any) -> Any:
        if isinstance(data, dict):
            for key, (problem, fix) in _PART_BAND_RETIRED.items():
                if key in data:
                    raise ConfigError(field=key, problem=problem, fix=fix)
        return data

    @model_validator(mode="after")
    def _one_limit_for_a_value(self) -> Self:
        edges = [name for name in ("low", "high") if getattr(self, name) is not None]
        if edges and self.accuracy is not None:
            raise ConfigError(
                field="accuracy",
                problem="`low` / `high` and `accuracy` are two limits for one value",
                fix="keep `low` / `high`, or write `nominal` with `accuracy`",
            )
        if self.low is not None and self.high is not None and self.low > self.high:
            raise ImpossibleValue(
                field="low",
                problem=f"`low` ({_flow(self.low)}) is above `high` ({_flow(self.high)})",
                fix="swap them, or correct the one that is wrong",
            )
        return self

    @model_validator(mode="after")
    def _values_that_can_judge(self) -> Self:
        nominal = self.nominal if isinstance(self.nominal, (int, float)) else None
        if self.accuracy is not None and nominal is None:
            raise ImpossibleValue(
                field="accuracy",
                problem="`accuracy` has no number to apply to; it needs a numeric `nominal`",
                fix="add the `nominal`, or remove the `accuracy`",
            )
        if nominal is not None:
            for name, outside in (
                ("low", self.low is not None and nominal < self.low),
                ("high", self.high is not None and nominal > self.high),
            ):
                if outside:
                    raise ImpossibleValue(
                        field="nominal",
                        problem=f"`nominal` ({_flow(nominal)}) is outside the band's own "
                        f"`{name}` ({_flow(getattr(self, name))})",
                        fix="correct the one that is wrong",
                    )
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
            range: {low: 0.1, high: 1000, unit: V}
            accuracy: {pct_reading: 0.0035, pct_range: 0.0006}
            resolution: {digits: 6.5}
            bands:
              - when:
                  frequency: {low: 3, high: 5, unit: Hz}
                accuracy: {pct_reading: 0.35, pct_range: 0.03}

    Example YAML (part):
        signals:
          voltage:
            value: 3.3
            unit: V
    """

    model_config = {"extra": "forbid"}

    range: OrderedRange | None = Field(default=None, description="Range that the signal covers.")
    accuracy: AccuracySpec | None = Field(
        default=None,
        description="Accuracy of the signal over the whole range, where no band says otherwise.",
    )
    resolution: ResolutionSpec | None = Field(
        default=None,
        description=(
            "Resolution of the signal over the whole range, where no band says otherwise."
        ),
    )
    value: float | None = Field(
        default=None, description="One fixed value, for a signal without a range."
    )
    unit: UnitSymbol | None = Field(default=None, description="Unit of the signal.")
    bands: list[SpecBand] | None = Field(
        default=None,
        description="Accuracy, resolution or range that holds only under some conditions.",
    )
    qualifier: SpecQualifier | None = Field(
        default=None, description="How binding the datasheet value is, as a note."
    )


class Condition(BaseModel):
    """An operating condition that affects accuracy of other parameters.

    Conditions are NOT user-adjustable — they describe the operating
    environment or calibration state under which specs were characterized.
    Use controls for user-settable parameters.

    Example YAML (continuous):
        conditions:
          frequency:
            range: {low: 3, high: 300000, unit: Hz}

    Example YAML (discrete):
        conditions:
          calibration_interval:
            options: ["24_hour", "90_day", "1_year", "2_year"]
    """

    model_config = {"extra": "forbid"}

    range: OrderedRange | None = Field(
        default=None, description="Range of the condition within which the values hold."
    )
    options: list[float | str | bool] | None = Field(
        default=None, description="Values of the condition with which the values hold."
    )
    unit: UnitSymbol | None = Field(default=None, description="Unit of the condition.")
    default: float | str | bool | None = Field(
        default=None, description="Value that is assumed when the part states none."
    )
    bands: list[SpecBand] | None = Field(
        default=None, description="Ranges of this condition that hold only under other conditions."
    )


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
            range: {low: 0, high: 300, unit: mm}
          coupling:
            options: ["AC", "DC"]
            default: "DC"
          autorange:
            options: [true, false]
            default: true
    """

    model_config = {"extra": "forbid"}

    range: OrderedRange | None = Field(
        default=None, description="Range in which the setting can be adjusted."
    )
    options: list[float | str | bool] | None = Field(
        default=None, description="Values that the setting can take."
    )
    unit: UnitSymbol | None = Field(default=None, description="Unit of the setting.")
    default: float | str | bool | None = Field(
        default=None, description="Value that is assumed when the part states none."
    )
    resolution: ResolutionSpec | None = Field(
        default=None, description="Smallest step in which the setting can be adjusted."
    )
    bands: list[SpecBand] | None = Field(
        default=None, description="Ranges of the setting that hold only under some conditions."
    )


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
            range: {low: 0, high: 55, unit: degC}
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

    value: float | str | bool | None = Field(default=None, description="Value of the property.")
    range: OrderedRange | None = Field(default=None, description="Range of the property.")
    options: list[float | str | bool] | None = Field(
        default=None, description="Values that the property can have."
    )
    unit: UnitSymbol | None = Field(default=None, description="Unit of the property.")
    bands: list[SpecBand] | None = Field(
        default=None, description="Values of the property that hold only under some conditions."
    )
    qualifier: SpecQualifier | None = Field(
        default=None, description="How binding the datasheet value is, as a note."
    )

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

    function: MeasurementFunction = Field(
        description="What is measured or supplied, such as `dc_voltage`."
    )
    direction: Direction = Field(
        description=(
            "Direction of the signal, seen from the part or instrument that the file describes."
        )
    )
    signals: dict[str, Signal] = Field(
        default_factory=dict,
        description=(
            "Signals of the function, by name, with the range and accuracy that are "
            "compared to find a fitting instrument."
        ),
    )
    conditions: dict[str, Condition] = Field(
        default_factory=dict,
        description="Conditions under which the values hold, by name, such as `temperature`.",
    )
    controls: dict[str, Control] = Field(
        default_factory=dict,
        description="Settings that belong to the function, by name, such as `bandwidth`.",
    )
    attributes: dict[str, Attribute] = Field(
        default_factory=dict,
        description="Fixed properties of the function, by name; nothing compares them.",
    )
    unit: UnitSymbol | None = Field(default=None, description="Unit of the values in `bands`.")
    bands: list[SpecBand] = Field(
        default_factory=list,
        description=(
            "Values, ranges and accuracy, each for its conditions; a part's limits come from here."
        ),
    )

    @model_validator(mode="after")
    def _validate_band_when_keys(self) -> Self:
        """Check the capability's parameter namespaces and every band list.

        A ``when:`` value with no unit takes the unit of the sibling signal, condition
        or control of that name; each band list is checked as covered subsets.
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

        # Build units lookup from siblings: signal/condition/control name → unit
        units_map: dict[str, str] = {}
        for entries in (self.signals, self.conditions, self.controls):
            for name, entry in entries.items():
                unit = (entry.range.unit if entry.range else None) or entry.unit
                if unit:
                    units_map[name] = unit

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

        band_lists: list[tuple[str, list[SpecBand]]] = [
            *((f"signals.{n}.bands", sig.bands or []) for n, sig in self.signals.items()),
            *((f"conditions.{n}.bands", c.bands or []) for n, c in self.conditions.items()),
            *((f"controls.{n}.bands", c.bands or []) for n, c in self.controls.items()),
            *((f"attributes.{n}.bands", a.bands or []) for n, a in self.attributes.items()),
            ("bands", self.bands),
        ]
        for label, bands in band_lists:
            _resolve_band_when_units(bands)
            check_band_list(bands, label=label)
        return self


# Quantities a datasheet also states an AC level in: 10 Vpp, 13 dBm, 0.5 dB.
_AC_LEVELS = frozenset({"voltage_peak_to_peak", "power_level", "level"})

# The signal that carries a function's quantity and its base unit, as the shipped generic
# instrument definitions write them. A function not here is not checked.
FUNCTION_UNITS: dict[MeasurementFunction, tuple[str, str]] = {
    MeasurementFunction.DC_VOLTAGE: ("voltage", "V"),
    MeasurementFunction.AC_VOLTAGE: ("voltage", "V"),
    MeasurementFunction.DC_CURRENT: ("current", "A"),
    MeasurementFunction.AC_CURRENT: ("current", "A"),
    MeasurementFunction.RESISTANCE: ("resistance", "ohm"),
}


def names_written_out(field: str, value: Any) -> Any:
    """``channels:`` of a capability and ``pins:`` of a characteristic take one name or a list of
    names (Y356). A range, or several names in one text, is refused with the list to write.

    Raises:
        ConfigError: naming the field.
    """
    if value is None:
        return value
    items = value if isinstance(value, list) else [value]
    if any(isinstance(item, int | float) for item in items):
        raise ConfigError(
            field=field,
            problem=f"a name in `{field}:` is missing its quotes or was meant as a range",
            fix=f'write a list of names, such as {field}: ["1", "2"] '
            "(YAML reads 1:4 without quotes as 64)",
        )
    names: list[Names] = []
    found = False
    for item in items:
        if not isinstance(item, str):
            return value
        written = _names_in(item)
        found = found or written != [Names(item)]
        names.extend(written)
    if found:
        raise ConfigError(
            field=field,
            problem=f"`{field}:` holds a range or several names in one text",
            fix=f"write the list: {field}: {written_list(names)}",
        )
    return value


def _names_in(text: str) -> list[Names]:
    """The names a text stands for: itself, unless it is a range or holds several."""
    names: list[Names] = []
    # A comma inside brackets or parentheses, such as in "(@101,102)", does not separate names.
    for part in re.split(r",(?![^\[\]]*\])(?![^()]*\))", text):
        part = part.strip()
        if not part:
            continue
        try:
            names.extend(names_in(part) or [Names(part)])
        except ValueError:  # brackets that hold no numbers belong to the name
            names.append(Names(part))
    return names


class InstrumentCapability(Capability):
    """Instrument capability + channels + operational metadata.

    Example YAML:
        - function: dc_voltage
          direction: input
          signals:
            voltage:
              range: {low: 0.0001, high: 1000, unit: V}
              accuracy: {pct_reading: 0.0035, pct_range: 0.0006}
              resolution: {digits: 6.5}
          conditions:
            frequency:
              range: {low: 3, high: 300000, unit: Hz}
          channels: ["1"]
          readback: false
    """

    channels: str | list[str] = Field(
        default_factory=list,
        description=(
            "Channels that can do this: one name or a list of names; left out, the instrument "
            "as a whole."
        ),
    )
    readback: bool = Field(
        default=False,
        description=("True for a meter that is built into a supply and reads back its own output."),
    )

    @field_validator("channels", mode="before")
    @classmethod
    def _channels_by_name(cls, value: Any) -> Any:
        return names_written_out("channels", value)

    @model_validator(mode="after")
    def _unit_of_the_function(self) -> Self:
        """The function's own signal is written in a unit of its quantity."""
        known = FUNCTION_UNITS.get(self.function)
        if known is None:
            return self
        name, base = known
        names = project_names_and_units()
        fitting = {resolve_unit(base, names).quantity}
        if self.function is MeasurementFunction.AC_VOLTAGE:
            fitting |= _AC_LEVELS
        written = [("unit", self.unit)]
        signal = self.signals.get(name)
        if signal is not None:
            at = f"signals.{name}"
            written.append((f"{at}.unit", signal.unit))
            if signal.range is not None:
                written.append((f"{at}.range.unit", signal.range.unit))
            for index, band in enumerate(signal.bands or []):
                written.append((f"{at}.bands.{index}.unit", band.unit))
                if band.range is not None:
                    written.append((f"{at}.bands.{index}.range.unit", band.range.unit))
        for field, unit in written:
            if unit and resolve_unit(unit, names).quantity not in fitting:
                raise ImpossibleValue(
                    field=field,
                    problem=(
                        f"{self.function.value} is read in {base}, and {unit!r} is a unit of "
                        f"{resolve_unit(unit, names).quantity.replace('_', ' ')}"
                    ),
                    fix=f"write {base}, or {base} with a prefix such as m{base}",
                )
        return self

    @computed_field
    @property
    def resolved_channels(self) -> list[str]:
        """``channels`` as a list."""
        if isinstance(self.channels, str):
            return [self.channels]
        return list(self.channels)


# =============================================================================
# Bands as covered subsets (Y34)
# =============================================================================

_Member: TypeAlias = Decimal | str | bool


@dataclass(frozen=True)
class _Interval:
    low: Decimal | None
    low_closed: bool
    high: Decimal | None
    high_closed: bool


_Axis: TypeAlias = _Interval | frozenset[_Member]

# comparator -> (low end included, high end included)
_EDGES: dict[Comparator, tuple[bool, bool]] = {
    Comparator.GELE: (True, True),
    Comparator.GELT: (True, False),
    Comparator.GTLE: (False, True),
    Comparator.GTLT: (False, False),
    Comparator.LT: (False, False),
    Comparator.LE: (False, True),
    Comparator.GT: (False, False),
    Comparator.GE: (True, False),
}


_B = TypeVar("_B", bound="HasWhen")


class HasWhen(Protocol):
    """A band: anything with a ``when`` mapping."""

    when: Any


def _flow(value: Any) -> str:
    """*value* as YAML flow text (``{low: 0, high: 50}``) for error messages."""
    if isinstance(value, RangeSpec):
        parts = {
            "low": value.low,
            "high": value.high,
            "comparator": None if value.comparator == Comparator.GELE else value.comparator.value,
            "unit": value.unit or None,
        }
        return _flow({k: v for k, v in parts.items() if v is not None})
    if isinstance(value, PointSpec):
        return _flow({"value": value.value, **({"unit": value.unit} if value.unit else {})})
    if isinstance(value, ListSpec):
        return _flow({"values": value.values, **({"unit": value.unit} if value.unit else {})})
    if isinstance(value, dict):
        return "{" + ", ".join(f"{key}: {_flow(item)}" for key, item in value.items()) + "}"
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_flow(item) for item in value) + "]"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def describe_when(when: Mapping[str, Any]) -> str:
    """A ``when:`` mapping as YAML flow text: ``{temperature: {low: 0, high: 50}}``."""
    return _flow(dict(when))


def describe_values(values: Mapping[str, Any]) -> str:
    """Condition values as ``temperature=150, load=0.5``; ``no conditions`` when empty."""
    if not values:
        return "no conditions"
    return ", ".join(f"{name}={_flow(value)}" for name, value in values.items())


def _decimal(value: float | int, unit: str, names: NamesAndUnits) -> Decimal:
    """*value* as an exact Decimal in the base unit of *unit*'s quantity.

    A bound written in ``mV`` reads in ``V``. A value with no unit keeps its number.
    """
    number = Decimal(str(value))
    if not unit:
        return number
    return number.scaleb(resolve_unit(unit, names).exponent)


def to_standard_unit(value: float, unit: str | None) -> float:
    """*value* in *unit* as a number in the base unit of its quantity (``mV`` -> ``V``).

    A value with no unit keeps its number.
    """
    return float(_decimal(value, unit or "", project_names_and_units()))


def _when_unit(spec: Any) -> str:
    """The unit a ``when:`` entry is written in; ``""`` for a bare value."""
    return spec.unit if isinstance(spec, (RangeSpec, PointSpec, ListSpec)) else ""


def check_when_units(bands: Sequence[HasWhen], *, label: str) -> None:
    """One ``when:`` name is written in units of one quantity, and of one base unit.

    Bounds in ``mV`` and ``V`` of one name compare; ``V`` and ``A``, or ``degC`` and
    ``K``, do not, and are a :class:`ConfigError` naming both.
    """
    names = project_names_and_units()
    seen: dict[str, tuple[str, str, str]] = {}
    for index, band in enumerate(bands):
        for name, raw in band.when.items():
            symbol = _when_unit(parse_when_value(raw))
            if not symbol:
                continue
            unit = resolve_unit(symbol, names)
            first = seen.setdefault(name, (symbol, unit.quantity, unit.base))
            if first[1] != unit.quantity:
                raise ConfigError(
                    field=f"{label}[{index}].when.{name}",
                    problem=(
                        f"`when:` name {name!r} is written in {first[0]!r} ({first[1]}) and "
                        f"{symbol!r} ({unit.quantity}), which are different quantities"
                    ),
                    fix="write every bound of one name in units of one quantity",
                )
            if first[2] != unit.base:
                raise ConfigError(
                    field=f"{label}[{index}].when.{name}",
                    problem=f"`when:` name {name!r}: {first[0]!r} does not convert to {symbol!r}",
                    fix=f"write every bound of {name!r} in {first[0]!r}",
                )


def _member(value: Any, unit: str, names: NamesAndUnits) -> _Member:
    if isinstance(value, bool) or isinstance(value, str):
        return value
    return _decimal(value, unit, names)


def _axis(spec: WhenValue, names: NamesAndUnits) -> _Axis:
    if isinstance(spec, RangeSpec):
        low_closed, high_closed = _EDGES[spec.comparator]
        return _Interval(
            None if spec.low is None else _decimal(spec.low, spec.unit, names),
            low_closed,
            None if spec.high is None else _decimal(spec.high, spec.unit, names),
            high_closed,
        )
    if isinstance(spec, PointSpec):
        return frozenset({_decimal(spec.value, spec.unit, names)})
    if isinstance(spec, ListSpec):
        return frozenset(_member(v, spec.unit, names) for v in spec.values)
    if isinstance(spec, list):
        return frozenset(_member(v, "", names) for v in spec)
    return frozenset({_member(spec, "", names)})


def _box(when: Mapping[str, Any], names: NamesAndUnits) -> dict[str, _Axis]:
    """A band's ``when:`` as one axis per name; a name it does not mention is the whole axis."""
    return {name: _axis(parse_when_value(spec), names) for name, spec in when.items()}


def _in_interval(value: Decimal, interval: _Interval) -> bool:
    if interval.low is not None:
        if value < interval.low or (value == interval.low and not interval.low_closed):
            return False
    if interval.high is not None:
        if value > interval.high or (value == interval.high and not interval.high_closed):
            return False
    return True


def _interval_within(a: _Interval, b: _Interval) -> bool:
    if b.low is not None:
        if a.low is None or a.low < b.low:
            return False
        if a.low == b.low and a.low_closed and not b.low_closed:
            return False
    if b.high is not None:
        if a.high is None or a.high > b.high:
            return False
        if a.high == b.high and a.high_closed and not b.high_closed:
            return False
    return True


def _interval_overlap(a: _Interval, b: _Interval) -> _Interval:
    """The interval both *a* and *b* contain (it may be empty: see :func:`_interval_meets`)."""
    low, low_closed = a.low, a.low_closed
    if b.low is not None and (low is None or b.low > low):
        low, low_closed = b.low, b.low_closed
    elif b.low is not None and b.low == low:
        low_closed = low_closed and b.low_closed
    high, high_closed = a.high, a.high_closed
    if b.high is not None and (high is None or b.high < high):
        high, high_closed = b.high, b.high_closed
    elif b.high is not None and b.high == high:
        high_closed = high_closed and b.high_closed
    return _Interval(low, low_closed, high, high_closed)


def _interval_meets(a: _Interval, b: _Interval) -> bool:
    both = _interval_overlap(a, b)
    if both.low is None or both.high is None:
        return True
    return both.low < both.high or (both.low == both.high and both.low_closed and both.high_closed)


def _axis_within(a: _Axis, b: _Axis) -> bool:
    if isinstance(a, _Interval):
        return isinstance(b, _Interval) and _interval_within(a, b)
    if isinstance(b, _Interval):
        return all(isinstance(m, Decimal) and _in_interval(m, b) for m in a)
    return a <= b


def _axis_meets(a: _Axis, b: _Axis) -> bool:
    if isinstance(a, _Interval) and isinstance(b, _Interval):
        return _interval_meets(a, b)
    if isinstance(a, _Interval) or isinstance(b, _Interval):
        interval, members = (a, b) if isinstance(a, _Interval) else (b, a)
        assert isinstance(interval, _Interval) and not isinstance(members, _Interval)
        return any(isinstance(m, Decimal) and _in_interval(m, interval) for m in members)
    return bool(a & b)


def _box_within(a: dict[str, _Axis], b: dict[str, _Axis]) -> bool:
    """True when every point of box *a* is in box *b*."""
    return all(name in a and _axis_within(a[name], axis) for name, axis in b.items())


def _box_meets(a: dict[str, _Axis], b: dict[str, _Axis]) -> bool:
    return all(_axis_meets(a[name], axis) for name, axis in b.items() if name in a)


def _contains(axis: _Axis, value: Any) -> bool:
    if isinstance(value, bool) or isinstance(value, str):
        return not isinstance(axis, _Interval) and value in axis
    if not isinstance(value, (int, float, Decimal)):
        return False
    number = Decimal(str(value))
    if isinstance(axis, _Interval):
        return _in_interval(number, axis)
    return number in axis


def band_matches(band: HasWhen, params: Mapping[str, Any]) -> bool:
    """True when every ``when`` entry of *band* holds for *params*.

    Shared by part spec lookup and instrument capability matching. An empty ``when``
    matches any query (unconditional). A name the params lack does not match; names match
    exactly. A bound with a unit is read in the base unit of its quantity, the unit the
    params are in.
    """
    names = project_names_and_units()
    for name, axis in _box(band.when, names).items():
        value = params.get(name)
        if value is None or not _contains(axis, value):
            return False
    return True


def band_tests(
    bands: Sequence[HasWhen],
) -> list[tuple[dict[str, Callable[[Any], bool]], int]]:
    """Per band: for each ``when`` name, whether a value lies in it, and how deeply the band
    is nested. Of the bands that hold one point, the most deeply nested one applies."""
    names = project_names_and_units()
    boxes = [_box(band.when, names) for band in bands]
    return [
        (
            {name: partial(_contains, axis) for name, axis in box.items()},
            sum(_box_within(box, other) for other in boxes),
        )
        for box in boxes
    ]


def unsupplied_when_name(bands: Sequence[HasWhen], supplied: Collection[str]) -> str | None:
    """The first ``when:`` name of *bands* that nothing in *supplied* gives a value, else ``None``.

    Every name a band list uses needs a value source, also for the rows that do not name it
    (Y22, Y34): the one test of that, for a limit's bands and a part characteristic's.
    """
    for band in bands:
        for key in band.when:
            if key not in supplied:
                return key
    return None


def select_band(bands: Sequence[_B], values: Mapping[str, Any]) -> _B | None:
    """The band for *values*: the innermost box that contains them, or ``None``.

    Overlapping rows must be nested (:func:`check_band_list`), so the innermost row is
    unique and the order of the list does not matter.
    """
    hits = [band for band in bands if band_matches(band, values)]
    if len(hits) <= 1:
        return hits[0] if hits else None
    names = project_names_and_units()
    boxes = [(band, _box(band.when, names)) for band in hits]
    for band, box in boxes:
        if all(_box_within(box, other) for _, other in boxes):
            return band
    raise ConfigError(
        problem="more than one band holds these values and none lies inside the others",
        fix="make overlapping rows nested, or change an edge so they do not overlap",
    )


def _number(value: Decimal) -> str:
    return format(value.normalize(), "f")


def _partial_overlap_error(
    a: dict[str, _Axis], b: dict[str, _Axis], i: int, j: int, label: str
) -> ConfigError:
    """The error for rows *i* and *j* that overlap with neither inside the other."""
    row_i, row_j = f"{label}[{i}]", f"{label}[{j}]"
    shared = sorted(set(a) & set(b))
    if not shared:
        return ConfigError(
            field=row_j,
            problem=(
                f"{row_i} ({', '.join(sorted(a))}) and {row_j} ({', '.join(sorted(b))}) "
                f"constrain different conditions, so they overlap wherever both hold, and "
                f"neither lies inside the other"
            ),
            fix="add the other row's conditions to each row, or nest one row inside the other",
        )
    regions: list[str] = []
    fix = (
        "make one row's conditions fall wholly inside the other's, "
        "or change an edge so the rows do not overlap"
    )
    for name in shared:
        left, right = a[name], b[name]
        if isinstance(left, _Interval) and isinstance(right, _Interval):
            both = _interval_overlap(left, right)
            if both.low is not None and both.low == both.high:
                regions.append(f"{name} = {_number(both.low)}")
                lower, upper = (i, j) if right.low == both.low else (j, i)
                fix = (
                    f"make the shared edge belong to one row: write `comparator: GELT` on "
                    f"{label}[{lower}] (it ends at {_number(both.low)}), or `GTLE` on "
                    f"{label}[{upper}] (it starts there)"
                )
            elif both.low is not None and both.high is not None:
                regions.append(f"{name} between {_number(both.low)} and {_number(both.high)}")
            else:
                regions.append(name)
        else:
            regions.append(name)
    return ConfigError(
        field=row_j,
        problem=(
            f"{row_i} and {row_j} overlap at {', '.join(regions)}, and neither lies "
            f"inside the other"
        ),
        fix=fix,
    )


def check_band_list(bands: Sequence[HasWhen], *, label: str) -> None:
    """Load check for one band list: overlapping rows must be nested (Y34).

    A partial overlap, or two identical rows, is a :class:`ConfigError` naming the two
    rows. Compared exactly (Decimal) in the base unit of each name's quantity; one name in
    units of two quantities is an error (:func:`check_when_units`).
    """
    check_when_units(bands, label=label)
    names = project_names_and_units()
    boxes = [_box(band.when, names) for band in bands]
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            if not _box_meets(boxes[i], boxes[j]):
                continue
            inside, outside = _box_within(boxes[i], boxes[j]), _box_within(boxes[j], boxes[i])
            if inside and outside:
                raise ConfigError(
                    field=f"{label}[{j}]",
                    problem=f"{label}[{i}] and {label}[{j}] describe the same region",
                    fix="delete one of the two rows, or change a condition so they differ",
                )
            if not inside and not outside:
                raise _partial_overlap_error(boxes[i], boxes[j], i, j, label)


def _directly_nested(bands: Sequence[HasWhen]) -> list[list[int]]:
    """Per band row, the rows directly inside its box (the outermost ones of those inside)."""
    names = project_names_and_units()
    boxes = [_box(band.when, names) for band in bands]
    nested: list[list[int]] = []
    for i in range(len(bands)):
        inner = [j for j in range(len(bands)) if j != i and _box_within(boxes[j], boxes[i])]
        nested.append(
            [j for j in inner if not any(k != j and _box_within(boxes[j], boxes[k]) for k in inner)]
        )
    return nested


def band_nesting_notes(
    model: BaseModel, path: tuple[str | int, ...] = ()
) -> dict[tuple[str | int, ...], str]:
    """A ``minus bands[N]`` note for each band row that has rows nested inside it (Y217 (5)).

    The keys are paths into ``model.model_dump(mode="json")`` (field names, dict keys, list
    indexes), the form :func:`testerkit.store.dump_yaml` takes for its ``notes``.
    """
    notes: dict[tuple[str | int, ...], str] = {}
    for name in type(model).model_fields:
        value = getattr(model, name)
        here = (*path, name)
        if name == "bands" and isinstance(value, list) and value and hasattr(value[0], "when"):
            for i, direct in enumerate(_directly_nested(value)):
                if direct:
                    notes[(*here, i)] = "minus " + ", ".join(f"bands[{j}]" for j in direct)
        else:
            notes.update(_nested_band_notes(value, here))
    return notes


def _nested_band_notes(value: Any, path: tuple[str | int, ...]) -> dict[tuple[str | int, ...], str]:
    if isinstance(value, BaseModel):
        return band_nesting_notes(value, path)
    notes: dict[tuple[str | int, ...], str] = {}
    if isinstance(value, dict):
        for key, item in value.items():
            notes.update(_nested_band_notes(item, (*path, key)))
    elif isinstance(value, list):
        for i, item in enumerate(value):
            notes.update(_nested_band_notes(item, (*path, i)))
    return notes
