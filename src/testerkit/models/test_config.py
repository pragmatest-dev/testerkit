"""Test execution configuration models.

Models for test limits, specifications, fixtures, markers,
sequences, and all test-runner configuration.
"""

from __future__ import annotations

import itertools
import math
from collections import Counter
from collections.abc import Mapping, Sequence
from contextvars import ContextVar
from pathlib import PureWindowsPath
from typing import Any, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    GetJsonSchemaHandler,
    ModelWrapValidatorHandler,
    RootModel,
    field_validator,
    model_serializer,
    model_validator,
)
from pydantic.json_schema import SkipJsonSchema

from testerkit.config_errors import (
    ConfigError,
    EmptyRoute,
    ImpossibleValue,
    raise_all,
    refuse_old_durations,
)
from testerkit.models.bounds import COMPARATOR_CHECKS, check_bound_sides
from testerkit.models.capability import check_band_list, parse_when_value
from testerkit.models.enums import Comparator, InstrumentType, MeasurementFunction
from testerkit.models.names_and_units import (
    UnitSymbol,
    check_units_meet,
    check_when_keys,
    project_names_and_units,
)
from testerkit.models.station import StationInstrumentConfig
from testerkit.utils.generators import (
    GENERATOR_ARGUMENTS,
    RANGE_STRING_FIX,
    RANGE_STRING_PROBLEM,
    check_call,
    generate,
    is_range_string,
)

# =============================================================================
# Marker-scope schema — runner-neutral TesterKit-marker fields, flat
# =============================================================================
#
# ``TestEntry`` carries the TesterKit-marker fields one test ends up with,
# each a typed Pydantic sub-model:
#
#   * ``limits``      → ``dict[str, MeasurementLimitConfig]``
#   * ``sweeps``      → ``list[SweepEntry]``
#   * ``mocks``       → ``list[MockEntry]``
#   * ``characteristics`` → ``list[str]``
#   * ``connections`` → ``list[str] | dict[str, list[Any] | str] | None``
#     (list shape = bind by fixture-connection name; dict shape =
#     bind by instrument → channel selectors. Pydantic discriminates
#     by literal shape — one-of enforced at YAML load.)
#   * ``retry``       → ``RetryConfig | None``
#   * ``prompts``     → ``dict[str, PromptConfig]``
#
# Pydantic validates every field at YAML load — typos and type errors
# fail with structured messages instead of silently passing through.


class ParamRef(BaseModel):
    """``{param: name}`` — a value taken from the sequence's declared params."""

    model_config = ConfigDict(extra="forbid")

    param: str = Field(description="Param of the sequence whose value is used.")


def is_param_ref(value: Any) -> bool:
    """True for exactly ``{param: <name>}``, the reference to a sequence param."""
    return isinstance(value, dict) and set(value) == {"param"} and isinstance(value["param"], str)


class GeneratorCall(BaseModel):
    """A single-key generator mapping ``{<generator name>: {named args}}``, held unexpanded.

    The generator name and argument names are checked here. A mapping with no
    ``{param: name}`` argument is expanded when the file is read, so a held
    call is one that still waits for its param values.
    """

    name: str
    args: dict[str, Any]

    @model_validator(mode="before")
    @classmethod
    def _from_mapping(cls, data: Any) -> Any:
        if isinstance(data, GeneratorCall):
            return data
        if not isinstance(data, dict) or len(data) != 1:
            raise ValueError("a generator is a single-key mapping: {<name>: {<arguments>}}")
        ((name, args),) = data.items()
        if not isinstance(args, dict):
            raise ValueError(f"generator {name!r} takes named arguments: {{{name}: {{...}}}}")
        check_call(name, args)
        return {"name": name, "args": args}

    @model_serializer
    def _to_mapping(self) -> dict[str, Any]:
        return {self.name: self.args}

    @classmethod
    def __get_pydantic_json_schema__(
        cls, core_schema: Any, handler: GetJsonSchemaHandler
    ) -> dict[str, Any]:
        """Schema of the file form: one of ``{linear: {...}}``, ``{logarithmic: {...}}``, ..."""
        return {
            "oneOf": [
                {
                    "type": "object",
                    "properties": {
                        name: {
                            "type": "object",
                            "properties": {argument: {} for argument in arguments},
                            "additionalProperties": False,
                        }
                    },
                    "required": [name],
                    "additionalProperties": False,
                }
                for name, arguments in GENERATOR_ARGUMENTS.items()
            ]
        }


def _check_sweep_values(data: Any) -> Any:
    """Every value of a sweep layer is a list; a range string gets the removal error."""
    if isinstance(data, dict):
        for name, values in data.items():
            if is_range_string(values):
                raise ConfigError(
                    field=str(name),
                    problem=RANGE_STRING_PROBLEM,
                    fix=RANGE_STRING_FIX,
                )
    return data


def _check_zipped_lengths(groups: dict[str, Any]) -> None:
    """Keys of one layer step together: the lists among them must have equal lengths."""
    if not groups:
        raise ValueError("an item under `sweeps:` needs at least one name")
    lists = [(name, values) for name, values in groups.items() if isinstance(values, list)]
    if len(lists) > 1:
        (first, first_values), *rest = lists
        for name, values in rest:
            if len(values) != len(first_values):
                (short, few), (long, many) = sorted(
                    ((first, len(first_values)), (name, len(values))), key=lambda pair: pair[1]
                )
                raise ConfigError(
                    field=short,
                    problem=f"`{short}` and `{long}` change together, so they need the same "
                    f"number of values: `{short}` has {few}, `{long}` has {many}",
                    fix="give both the same number of values, or write them as separate items "
                    "under `sweeps:`",
                )


class SweepEntry(RootModel[dict[str, list[Any]]]):
    """One sweep level: ``{argname: [values], ...}``.

    Single key = one parametrize axis. Multiple keys = a zipped axis;
    every list must have the same length (enforced here at
    YAML-load time, before the test runs).

    The root is a dict of arbitrary user-named arg keys to their
    values, so this is a :class:`RootModel` rather than a
    :class:`BaseModel`.
    """

    @model_validator(mode="before")
    @classmethod
    def _check_raw(cls, data: Any) -> Any:
        _check_sweep_values(data)
        if isinstance(data, dict):
            for name, values in data.items():
                if isinstance(values, dict):
                    raise ConfigError(
                        field=str(name),
                        problem=f"the values of `{name}` must be a list here, not a mapping",
                        fix=(
                            "write the values as a list; generators like {linear: {...}} "
                            "and {param: name} belong in a sequence's `sweeps:`"
                        ),
                    )
        return data

    @model_validator(mode="after")
    def _validate_zip_dim_coherent(self) -> Self:
        _check_zipped_lengths(self.root)
        return self


def sweep_rows(entries: Sequence[SweepEntry]) -> list[dict[str, Any]]:
    """The rows of resolved sweep layers.

    Keys in one layer step together; layers multiply, the first layer outermost. No layers
    give one empty row.
    """
    layers: list[list[dict[str, Any]]] = []
    for entry in entries:
        lists = {name: v for name, v in entry.root.items() if isinstance(v, list)}
        if len(lists) != len(entry.root):
            raise ValueError("sweep_rows takes sweeps whose references and generators are resolved")
        if len(lists) == 1:  # one name: `{value, id, marks}` is one value with its id and marks
            lists = {
                name: [x["value"] if isinstance(x, dict) and "value" in x else x for x in v]
                for name, v in lists.items()
            }
        layers.append([dict(zip(lists, row, strict=True)) for row in zip(*lists.values())])
    return [{k: v for row in combo for k, v in row.items()} for combo in itertools.product(*layers)]


def sweep_layer_rows(layers: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The rows of sweep definitions as the plan stores them.

    A layer value is a list of values, or a generator mapping (``{linear: {...}}``) that is
    expanded here with the same generators the sequence file uses.
    """
    entries = []
    for layer in layers:
        values = {
            name: generate(*next(iter(value.items()))) if isinstance(value, dict) else value
            for name, value in layer.items()
        }
        entries.append(SweepEntry.model_validate(values))
    return sweep_rows(entries)


class SequenceSweepEntry(RootModel[dict[str, list[Any] | ParamRef | GeneratorCall]]):
    """One sweep level of a sequence or step: ``{argname: argvalues, ...}``.

    Each ``argvalues`` is a list (items may be plain values or ``{param: name}``),
    a ``{param: name}`` that supplies the whole list, or a generator mapping
    (``{linear: {...}}``). Lengths of the last two are known only after they resolve,
    so only lists take part in the equal-length check here. After collection resolves
    them, a layer is a :class:`SweepEntry`.
    """

    @model_validator(mode="before")
    @classmethod
    def _check_raw(cls, data: Any) -> Any:
        return _check_sweep_values(data)

    @model_validator(mode="after")
    def _validate_zip_dim_coherent(self) -> Self:
        _check_zipped_lengths(self.root)
        return self


class MockEntry(BaseModel):
    """One per-test mock — a target plus arbitrary ``patch.object`` kwargs.

    ``target`` is ``"<fixture>.<attr>"`` — the fixture name and the
    attribute on the resolved fixture value to patch. Every other key
    is forwarded verbatim to :func:`unittest.mock.patch.object`
    (``return_value``, ``side_effect``, ``wraps``, ``spec``,
    ``spec_set``, ``autospec``, ``new_callable``, …) so the surface
    tracks the stdlib's ``mock`` documentation. ``extra="allow"``
    keeps the schema permissive.
    """

    model_config = ConfigDict(extra="allow")

    target: str = Field(
        description="What is replaced: a fixture and its attribute, such as `dmm.measure_voltage`."
    )

    @model_validator(mode="after")
    def _validate_target_shape(self) -> Self:
        if "." not in self.target:
            raise ValueError(f"mock target {self.target!r} must be '<fixture>.<attr>' form")
        return self

    def patch_kwargs(self) -> dict[str, Any]:
        """Return all kwargs (everything except ``target``) for ``patch.object``.

        ``model_dump`` includes both declared and extra fields; ``exclude``
        drops the routing-only ``target`` so the rest passes verbatim to
        :func:`unittest.mock.patch.object`.
        """
        return self.model_dump(exclude={"target"})


class RetryConfig(BaseModel):
    """Runner-neutral retry config — translates to ``flaky`` under pytest.

    ``max_retries`` is 0-based: ``max_retries=0`` means no retries (a single
    execution); ``max_retries=2`` means up to 2 retries beyond the original
    (3 total executions). Mirrors pytest-rerunfailures' ``--reruns N`` and
    STDF's ``MIR.RTST_COD`` retest counter.
    """

    model_config = ConfigDict(extra="forbid")

    max_retries: int = Field(
        default=0, ge=0, description="How many more times the test runs after its first attempt."
    )
    delay_seconds: float = Field(default=0.0, ge=0.0, description="Seconds between two attempts.")
    when: Literal["failed", "errored"] | None = Field(
        default=None,
        description="Which result is tried again: `failed` or `errored`; left out, both.",
    )

    @model_validator(mode="before")
    @classmethod
    def _refuse_on(cls, data: Any) -> Any:
        # An unquoted ``on:`` in YAML arrives as the key ``True``.
        refuse_old_durations(data, {"delay": ("delay_seconds", 1)})
        if isinstance(data, dict) and ("on" in data or True in data):
            raise ValueError(
                "retry no longer takes `on`; use `when: failed` (a missed limit or assert) or "
                "`when: errored` (no verdict was possible), or leave it out to retry both"
            )
        return data


class TestEntry(BaseModel):
    """The TesterKit-marker fields one test carries once its layers are merged.

    Built from a sequence step's effective configuration, or from a profile's ``steps:``
    entry for a discovered test, and turned into ``testerkit_<name>`` markers on the test
    item. Every field is a typed Pydantic sub-model, so typos and type mismatches fail at
    YAML load, before any test runs. ``marks`` are single-key plugin marks (``flaky``,
    ``timeout``) written in the YAML.
    """

    __test__ = False  # Prevent pytest collection (class name starts with "Test")

    model_config = ConfigDict(extra="forbid")

    limits: dict[str, MeasurementLimitConfig] = Field(default_factory=dict)
    sweeps: list[SweepEntry] = Field(default_factory=list)
    mocks: list[MockEntry] = Field(default_factory=list)
    characteristics: list[str] = Field(default_factory=list)
    # ``connections`` is a typed one-of, discriminated by shape:
    #
    #   * ``list[str]``  → bind by fixture-connection names (requires a
    #     fixture YAML to resolve the names against).
    #   * ``dict[str, Any]`` → bind by instrument → channel selectors
    #     (works pre-fixture-config for early bringup; synthesizes
    #     ``FixtureConnection`` stubs from the (instrument, channel)
    #     tuples). Values may be ``list[str | int]`` or the sentinel
    #     ``"all"`` meaning every channel on that instrument.
    #
    # Pydantic discriminates at YAML load — a string-keyed dict can't
    # be mistaken for a list, so the one-of is structurally enforced
    # without a model_validator.
    connections: list[str] | dict[str, Any] | None = None
    retry: RetryConfig | None = None
    prompts: dict[str, PromptConfig] = Field(default_factory=dict)
    marks: list[dict[str, Any]] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_judged_once(self) -> Self:
        check_prompt_limits(self.prompts, self.limits)
        return self


# =============================================================================
# Limits & Specifications
# =============================================================================


_WRONG_LIMIT_KEYS: dict[str, str] = {
    "min": "'min' is not a limit key. Did you mean 'low'?",
    "max": "'max' is not a limit key. Did you mean 'high'?",
    "above": "'above' is not a limit key. Did you mean {low: <value>, comparator: GT}?",
    "below": "'below' is not a limit key. Did you mean {high: <value>, comparator: LT}?",
    "lookup": "'lookup' is not a limit key: use `bands:` with a `when:` per row.",
    "steps": "'steps' is not a limit key: use `bands:` with a `when:` per row.",
    "expr": "'expr' is not a limit key: formula limits are not supported.",
}


def _reject_wrong_limit_keys(data: Any) -> Any:
    """Reject ``min`` / ``max`` / ``above`` / ``below`` with the replacement."""
    if isinstance(data, dict):
        for key, message in _WRONG_LIMIT_KEYS.items():
            if key in data:
                raise ConfigError(problem=message)
    return data


def _said(value: float) -> str:
    """A number of a limit in a message, a whole one without ``.0``."""
    return str(value).removesuffix(".0")


def _check_text_nominal(nominal: float | str | None, comparator: Comparator | None) -> None:
    """A text ``nominal`` is compared by ``EQ`` / ``NE`` only (unset = ``EQ``, as for a number)."""
    if isinstance(nominal, str) and comparator not in (None, Comparator.EQ, Comparator.NE):
        raise ConfigError(
            field="nominal",
            problem=f"a text nominal ({nominal!r}) cannot be compared with {comparator.value}",
            fix="use `comparator: EQ` or `comparator: NE` for a text answer",
        )


class Limit(BaseModel):
    """A test limit with optional unit and spec reference.

    The comparator field (per ATML/IEEE 1671) defines how the measured
    value is compared against the limits:
        - GELE (default): low <= value <= high (inclusive range)
        - EQ: value == nominal
        - LE: value <= high
        - GE: value >= low
        - etc.

    Traceability fields:
        - characteristic: Structured identifier of the characteristic (e.g., "output_voltage")
        - spec_ref: Human-readable reference with conditions (e.g., "Table 4.2 @ temp=25")
    """

    low: float | None = Field(default=None, description="Lowest value that passes.")
    high: float | None = Field(default=None, description="Highest value that passes.")
    nominal: float | str | None = Field(
        default=None,
        description="Expected value; it is compared only with the comparators `EQ` and `NE`.",
    )
    unit: str = Field(
        default="",
        description=(
            "Unit of the limit. A reading in a unit that differs only in the prefix, such as A "
            "and mA, is judged and saved with the limit converted to its unit."
        ),
    )
    characteristic: str | None = Field(
        default=None,
        description=(
            "Characteristic of the part that the limit comes from, by its name in the part file."
        ),
    )
    spec_ref: str | None = Field(
        default=None,
        description="Where the limit stands in the specification, saved with the reading.",
    )
    comparator: Comparator = Field(
        default=Comparator.GELE,
        description="How the reading is compared with the limit; `GELE` passes both ends.",
    )

    model_config = {
        "extra": "forbid",
        "json_schema_extra": {
            "example": {
                "low": 4.5,
                "high": 5.5,
                "nominal": 5.0,
                "unit": "V",
                "characteristic": "output_voltage",
                "spec_ref": "Table 4.2 @ temp=25, load=0.8",
                "comparator": "GELE",
            }
        },
    }

    @model_validator(mode="before")
    @classmethod
    def _reject_wrong_keys(cls, data: Any) -> Any:
        return _reject_wrong_limit_keys(data)

    @model_validator(mode="after")
    def _check_bound_sides(self) -> Self:
        check_bound_sides(self.low, self.high, self.comparator)
        _check_text_nominal(self.nominal, self.comparator)
        return self

    def __contains__(self, value: object) -> bool:
        """Return True iff ``value`` satisfies this limit's comparator.

        Supports ``value in limit`` — the pythonic assert form test
        authors use for ad-hoc checks:

            assert measured in limits["vout"]

        Pytest's assertion rewriter renders the failure via
        :meth:`__repr__` so failures include the limit fields inline.
        """
        # ``bool`` is a subclass of ``int`` in Python — explicitly reject it
        # so ``True in limits["vout"]`` doesn't silently pass.
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return False
        # NaN is "no valid result", so it satisfies no limit (!= would be true of it).
        if isinstance(value, float) and math.isnan(value):
            return False
        check = COMPARATOR_CHECKS.get(self.comparator)
        if check is None:
            return False
        return check(self, float(value))

    @classmethod
    def from_row(
        cls,
        *,
        low: float | None,
        high: float | None,
        nominal: float | None,
        unit: str | None,
        comparator: str | None,
        characteristic: str | None = None,
        spec_ref: str | None = None,
    ) -> Limit | None:
        """Build a Limit from row-level scalar fields, or None if no
        limit fields are stamped.

        Parquet rows carry the limit as scalars (``limit_low`` /
        ``limit_high`` / ``limit_nominal`` / ``limit_comparator``);
        this factory rebuilds the typed Limit so callers can use
        ``Limit.__contains__`` (and any future Limit methods) on row
        data without re-implementing the comparator logic.
        """
        if low is None and high is None and nominal is None:
            return None
        cmp = Comparator(comparator) if comparator else Comparator.GELE
        return cls(
            low=low,
            high=high,
            nominal=nominal,
            unit=unit or "",
            characteristic=characteristic,
            spec_ref=spec_ref,
            comparator=cmp,
        )

    def __repr__(self) -> str:
        parts: list[str] = []
        if self.low is not None:
            parts.append(f"low={self.low}")
        if self.high is not None:
            parts.append(f"high={self.high}")
        if self.nominal is not None:
            parts.append(f"nominal={self.nominal}")
        if self.unit:
            parts.append(f"unit={self.unit!r}")
        parts.append(f"comparator={self.comparator.value!r}")
        return f"Limit({', '.join(parts)})"


def numeric_nominal(limit: Limit | None) -> float | None:
    """The limit's ``nominal`` as stored on a measurement row; a text nominal has no column."""
    if limit is None or isinstance(limit.nominal, str):
        return None
    return limit.nominal


def coerce_limit(value: Limit | dict | None) -> Limit | None:
    """Coerce a dict-form limit into a :class:`Limit` model.

    Used by ``verify`` and ``logger.measure`` to accept the YAML /
    marker dict shape directly at the call site
    (``limit={"low": ..., "high": ..., "unit": "V"}``) without
    forcing test authors to import ``Limit``. Pydantic owns the
    validation — bad keys raise ``ValidationError`` per
    ``Limit.model_config["extra"] == "forbid"``.
    """
    if isinstance(value, dict):
        return Limit.model_validate(value)
    return value


# =============================================================================
# Fixture models
# =============================================================================


def _reject_old_fixture_keys(data: Any, replacements: dict[str, str]) -> None:
    """Raise a ``ConfigError`` naming the new key for each retired key in *data*."""
    if not isinstance(data, dict):
        return
    raise_all(
        [
            ConfigError(field=old, problem=f"`{old}` is no longer a key here", fix=f"use {new}")
            for old, new in replacements.items()
            if old in data
        ]
    )


def _reject_connection_names(connections: Any, where: str) -> None:
    """An authored ``name:`` inside a connection entry is an error: the map key is the name."""
    if not isinstance(connections, dict):
        return
    for key, entry in connections.items():
        if isinstance(entry, dict) and "name" in entry:
            raise ConfigError(
                field=f"{where}.{key}.name",
                problem="`name:` is no longer a key here",
                fix="delete it; the key of the connection is its name",
            )


class SwitchRoute(BaseModel):
    """Switch routing for a fixture point.

    Declares which switch channels to close before this point's
    instrument can be used. The platform manages the lifecycle:
    lock acquisition, channel closure, settling, and cleanup.

    Example YAML:
        route:
          switch_role: matrix
          channels: ["r0c0", "r0c1"]
          settling_seconds: 0.01
    """

    model_config = {"extra": "forbid"}

    switch_role: str = Field(description="Role of the switch on the station.")
    channels: list[str] = Field(
        description="Channels of the switch that are closed for this connection."
    )
    settling_seconds: float = Field(
        default=0, description="Seconds to wait after the channels are closed."
    )

    @model_validator(mode="before")
    @classmethod
    def _reject_old_keys(cls, data: Any) -> Any:
        _reject_old_fixture_keys(data, {"switch": "`switch_role:`"})
        refuse_old_durations(data, {"settling_ms": ("settling_seconds", 0.001)})
        return data

    @field_validator("channels")
    @classmethod
    def _closes_something_once(cls, channels: list[str]) -> list[str]:
        if not channels:
            raise EmptyRoute(
                problem="the switch route closes no channel",
                fix='list the channels to close, such as `channels: ["1"]`, or remove `route:` '
                "for a direct wire",
            )
        twice = next((c for i, c in enumerate(channels) if c in channels[:i]), None)
        if twice is not None:
            raise ImpossibleValue(
                problem=f"the switch route names channel {twice!r} twice",
                fix="list each channel once",
            )
        return channels

    @field_validator("settling_seconds")
    @classmethod
    def _wait_is_not_negative(cls, settling_seconds: float) -> float:
        if not math.isfinite(settling_seconds):
            raise ImpossibleValue(
                problem=f"`settling_seconds: {settling_seconds:g}` is not a length of time",
                fix="write 0 or more seconds",
            )
        if settling_seconds < 0:
            raise ImpossibleValue(
                problem=f"`settling_seconds: {settling_seconds:g}` is a wait below zero",
                fix="write 0 or more seconds",
            )
        return settling_seconds


class FixtureConnection(BaseModel):
    """A named connection on a test fixture.

    Maps a UUT pin to an instrument channel and terminal, enabling
    complete signal routing traceability. Each named connection is the
    addressable unit; an instrument channel alone is ambiguous because
    channels span instruments.

    Terminology:
    - Pin: Physical UUT connection point (J1.1, TP5)
    - Net: Schematic signal name (VOUT_3V3)
    - FixtureConnection: Named UUT-pin ↔ instrument-channel pairing (vout_measure)
    - InstrumentChannel: Physical channel on instrument (CH1, ai0)
    - InstrumentTerminal: Physical terminal (hi, lo, signal)

    Example YAML (direct wiring):
        vout_measure:
          instrument_role: dmm
          instrument_channel: "1"
          instrument_terminal: hi
          uut_pin: VOUT
          net: "VOUT_3V3"

    Example YAML (switched routing):
        vout_measure:
          instrument_role: dmm
          instrument_channel: "1"
          uut_pin: VOUT
          route:
            switch_role: matrix
            channels: ["r0c0"]
            settling_seconds: 0.01
    """

    model_config = {"extra": "forbid"}

    # The connection's key in the fixture's ``connections:`` map, filled in when the
    # definition loads; never authored.
    name: SkipJsonSchema[str] = Field(default="", exclude=True)
    instrument_role: str = Field(
        description=(
            "Role of the instrument that the connection leads to, on the station or built "
            "into the fixture."
        )
    )
    instrument_channel: str | None = Field(
        default=None, description="Channel of the instrument, as its driver names it."
    )
    instrument_terminal: str | None = Field(
        default=None, description="Terminal of the channel, such as `hi` or `lo`, as a note."
    )
    description: str | None = Field(
        default=None, description="What the connection is for, as free text."
    )

    # UUT-side mapping (ATML: signal routing)
    uut_pin: str | None = Field(
        default=None, description="Pin of the unit, by its name in the part file."
    )
    net: str | None = Field(
        default=None, description="Net of the unit that the connection leads to, in place of a pin."
    )

    function: MeasurementFunction | None = Field(
        default=None,
        description=(
            "What is measured or supplied here; required when several connections lead to "
            "the same pin, so that a test gets the right one."
        ),
    )

    route: SwitchRoute | None = Field(
        default=None,
        description=(
            "Switch channels to close before the instrument is used; left out, the "
            "connection is wired directly."
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def _reject_old_keys(cls, data: Any) -> Any:
        _reject_old_fixture_keys(data, {"instrument": "`instrument_role:`"})
        return data


class FixtureConnectionOverride(BaseModel):
    """The fields a site states for a connection the fixture already wires (Y122).

    A site entry with the same key as a top-level connection changes only the
    fields it names; every other field is the shared connection's.

    Example YAML:
        connections:
          vout:
            uut_pin: TP_VOUT
            instrument_role: dmm
            instrument_channel: "1"
        sites:
          - name: left
          - name: right
            connections:
              vout: {instrument_channel: "2"}
    """

    model_config = {"extra": "forbid"}

    instrument_role: str | None = Field(
        default=None, description="Role of the instrument at this site."
    )
    instrument_channel: str | None = Field(
        default=None, description="Channel of the instrument at this site."
    )
    instrument_terminal: str | None = Field(
        default=None, description="Terminal of the channel at this site, as a note."
    )
    description: str | None = Field(
        default=None, description="What the connection is for at this site, as free text."
    )
    uut_pin: str | None = Field(
        default=None, description="Pin of the unit at this site, by its name in the part file."
    )
    net: str | None = Field(
        default=None, description="Net of the unit at this site, in place of a pin."
    )
    function: MeasurementFunction | None = Field(
        default=None, description="What is measured or supplied here at this site."
    )
    route: SwitchRoute | None = Field(
        default=None, description="Switch channels to close at this site."
    )

    @model_validator(mode="before")
    @classmethod
    def _reject_old_keys(cls, data: Any) -> Any:
        _reject_old_fixture_keys(data, {"instrument": "`instrument_role:`"})
        return data


def _named_fields(entry: FixtureConnection | FixtureConnectionOverride) -> dict[str, Any]:
    """The fields a connection entry states itself (never the filled-in ``name``)."""
    return {f: getattr(entry, f) for f in entry.model_fields_set if f != "name"}


class FixtureSite(BaseModel):
    """A UUT site within a multi-UUT fixture.

    A site states only what differs from the fixture's shared ``connections``:
    an entry with a shared key overrides the fields it names, a new key adds a
    connection that site alone has (and must be complete).

    Example YAML:
        sites:
          - name: left
            uut_resource_name: /dev/ttyUSB0
            connections:
              vout_measure:
                instrument_role: dmm
                instrument_channel: "1"
                uut_pin: VOUT
    """

    model_config = {"extra": "forbid"}

    name: str | None = Field(
        default=None,
        description=(
            "Name of the site, not a number; left out, the site has only its number, "
            "counted from 0."
        ),
    )
    connections: dict[str, FixtureConnection | FixtureConnectionOverride] = Field(
        default_factory=dict,
        description=(
            "Connections of the site: only what differs from the fixture's own `connections`."
        ),
    )
    uut_resource_name: str | None = Field(
        default=None, description="Address of the unit at this site."
    )
    description: str | None = Field(default=None, description="What the site is, as free text.")

    @model_validator(mode="before")
    @classmethod
    def _reject_old_keys(cls, data: Any) -> Any:
        _reject_old_fixture_keys(data, {"uut_resource": "`uut_resource_name:`"})
        return data


def check_parts_key(data: Any) -> None:
    """Reject an empty ``parts:`` list in a fixture or sequence."""
    if isinstance(data, dict) and data.get("parts") == []:
        raise ConfigError(
            field="parts",
            problem="`parts:` is an empty list, so no part would fit",
            fix="list at least one part definition, or remove `parts:` to allow any",
        )


def check_stations_key(data: Any, *, old_key: str) -> None:
    """Reject the retired *old_key* and an empty ``stations:`` list in a profile or fixture."""
    if not isinstance(data, dict):
        return
    if old_key in data:
        raise ConfigError(
            field=old_key,
            problem=f"`{old_key}` is no longer a key here",
            fix="use `stations:` (a list of station definition names)",
        )
    if "stations" in data and data["stations"] == []:
        raise ConfigError(
            field="stations",
            problem="`stations:` is an empty list, so no station would fit",
            fix="list at least one station definition, or remove `stations:` to allow any",
        )


class FixtureDefinition(BaseModel):
    """Test fixture definition (UUT interface).

    Fixtures define how part pins connect to station instruments.
    ``parts:`` lists the part definitions the fixture wires (a family is a
    definition id in the list); omitted means any part.

    Single-UUT fixtures use ``connections`` directly. Multi-UUT fixtures
    use ``sites``: the shared ``connections`` apply to every site and a site's
    own ``connections`` entry overrides only the fields it names (Y122).

    For simple setups without formal fixtures, tests can use:
    - Direct instrument access via fixtures (dmm, psu)
    - Ad-hoc pin mappings in test config
    """

    model_config = {"extra": "forbid"}

    id: SkipJsonSchema[str] = Field(exclude=True)
    name: str | None = Field(
        default=None, description="Name shown to people; left out, the file name."
    )
    base: str | None = Field(
        default=None,
        description=(
            "Fixture definition that this one builds on: it takes over the connections "
            "and values that this file doesn't change."
        ),
    )

    parts: list[str] | None = Field(
        default=None,
        description="Parts that the fixture is made for, by file name; left out, any part.",
    )

    stations: list[str] | None = Field(
        default=None,
        description=(
            "Stations that the fixture can be used on, by file name; left out, any station."
        ),
    )

    serialized: bool = Field(
        default=False,
        description="`true` when each copy of the fixture has a serial number on its label.",
    )
    manufacturer: str | None = Field(
        default=None, description="Manufacturer of the fixture, saved with each run."
    )
    model: str | None = Field(
        default=None,
        description=(
            "Model of the fixture, saved with each run; a fixture's driver must report this model."
        ),
    )
    revision: str | None = Field(
        default=None, description="Revision of the fixture's design, as a note."
    )

    uut_resource_name: str | None = Field(
        default=None, description="Address of the unit in the fixture, such as `COM3`."
    )

    # An active fixture: a controller the fixture is reached through (``driver`` at
    # ``resource_name``, connected like an instrument under the fixture's id) and/or
    # built-in instruments (same role entries as a station's; one role namespace with
    # the station's).
    driver: str | None = Field(
        default=None, description="Driver of the fixture's own controller, as a Python import path."
    )
    resource_name: str | None = Field(
        default=None, description="Address of the fixture's own controller."
    )
    instruments: dict[str, StationInstrumentConfig] = Field(
        default_factory=dict,
        description=(
            "Instruments that are built into the fixture, by role, written as in a station."
        ),
    )

    connections: dict[str, FixtureConnection] = Field(
        default_factory=dict,
        description=(
            "Wires from the pins of the unit to the instruments, by the name that tests use."
        ),
    )
    sites: list[FixtureSite] = Field(
        default_factory=list,
        description="Places for several units that are tested at the same time, in order.",
    )

    description: str | None = Field(
        default=None, description="What the fixture is for, as free text."
    )

    @model_validator(mode="before")
    @classmethod
    def _check_old_keys(cls, data: Any) -> Any:
        _reject_old_fixture_keys(
            data,
            {
                "part_id": "`parts: [<part>]` (a list of part definition names)",
                "part_family": "`parts: [<family>]` (a family is a definition name in the list)",
                "part_revision": "`parts:`; the part's own `revision:` is checked on the part",
                "uut_resource": "`uut_resource_name:`",
            },
        )
        check_stations_key(data, old_key="station_types")
        check_parts_key(data)
        if isinstance(data, dict):
            _reject_connection_names(data.get("connections"), "connections")
            sites = data.get("sites")
            if isinstance(sites, list):
                for index, site in enumerate(sites):
                    if site is None:  # a bare `-`
                        raise ConfigError(
                            field=f"sites[{index}]",
                            problem="the entry is empty",
                            fix="write `- {}` for a site with the fixture's own connections, "
                            "or `- name: <name>`",
                        )
                    if isinstance(site, dict):
                        _reject_connection_names(
                            site.get("connections"), f"sites[{index}].connections"
                        )
        return data

    @model_validator(mode="after")
    def _fill_connection_names(self) -> Self:
        """Each connection's name is its key in the ``connections`` map."""
        for key, connection in self.connections.items():
            connection.name = key
        return self

    def site_connections(self, site_index: int) -> dict[str, FixtureConnection]:
        """The connections one site wires: the shared ones with the site's changes applied.

        A site entry with a shared key overrides only the fields it names; a new key is
        a connection that site alone has and must be complete (a pin or net, and an
        instrument role). A fixture without ``sites:`` is one site with its own connections.
        """
        if not self.sites:
            return self.connections
        merged = dict(self.connections)
        for key, entry in self.sites[site_index].connections.items():
            shared = self.connections.get(key)
            if shared is not None:
                merged[key] = shared.model_copy(update=_named_fields(entry))
                continue
            fields = _named_fields(entry)
            if not (fields.get("uut_pin") or fields.get("net")) or not fields.get(
                "instrument_role"
            ):
                raise ConfigError(
                    field=f"sites[{site_index}].connections.{key}",
                    problem=(
                        f"`{key}` is not one of the fixture's shared connections, so it must "
                        "be complete on its own"
                    ),
                    fix="give it `uut_pin` (or `net`) and `instrument_role`, or move it "
                    "under the top-level `connections:`",
                )
            merged[key] = FixtureConnection(**fields, name=key)
        return merged

    def site_uut_resource_name(self, site_index: int) -> str | None:
        """The site's UUT connection string, else the fixture's."""
        if not self.sites:
            return self.uut_resource_name
        return self.sites[site_index].uut_resource_name or self.uut_resource_name

    @property
    def is_active(self) -> bool:
        """True when the fixture has a driver or built-in instruments of its own."""
        return bool(self.driver or self.instruments)

    @model_validator(mode="after")
    def _active_fixture_has_no_sites(self) -> Self:
        if self.is_active and self.sites:
            raise ValueError(
                "an active fixture (one with `driver:` or `instruments:`) can't be shared "
                "across sites yet. Fix: remove `sites:`, or move the instruments to the station"
            )
        return self

    @model_validator(mode="after")
    def _validate_connections_and_sites(self) -> Self:
        for index in range(len(self.sites) or 1):
            self._check_one_connection_per_pin_and_function(index)
        names: list[str] = []
        for site in self.sites:
            if site.name is not None and site.name.strip().lstrip("-").isdigit():
                raise ValueError(
                    f"site name {site.name!r} is numeric; names must be non-numeric so "
                    f"--site / --uut-serial-numbers resolve index-vs-name unambiguously"
                )
            if site.name is not None:
                names.append(site.name)
        duplicates = sorted({name for name, count in Counter(names).items() if count >= 2})
        if duplicates:
            raise ValueError(
                f"FixtureDefinition has duplicate site name(s): {duplicates}. "
                "Site names must be unique within a fixture so --site / "
                "--uut-serial-numbers resolve unambiguously."
            )
        return self

    def connection_for_pin(
        self,
        pin_id: str,
        target_function: MeasurementFunction | None,
        pin_net: str | None = None,
    ) -> FixtureConnection | None:
        """The connection that routes ``(pin, function)``, or ``None`` when none wires the pin.

        Match priority, highest first:

        1. **Exact**: the characteristic's ``function`` and the connection's are both set
           and equal.
        2. **Pin-only**: at least one side has no ``function``.

        Connections where both sides set a ``function`` and the values differ are
        skipped (a DC connection is not valid for an AC characteristic). A connection
        matches by ``uut_pin``, or by ``net`` when the part's pin has one. More than one
        candidate in the winning tier is a ``ConfigError`` naming them; entry order never
        decides.
        """
        exact: list[FixtureConnection] = []
        pin_only: list[FixtureConnection] = []
        for conn in self.connections.values():
            if not (conn.uut_pin == pin_id or (pin_net is not None and conn.net == pin_net)):
                continue
            if target_function is not None and conn.function == target_function:
                exact.append(conn)
            elif target_function is None or conn.function is None:
                pin_only.append(conn)
        candidates = exact or pin_only
        if len(candidates) > 1:
            names = ", ".join(f"`{conn.name}`" for conn in candidates)
            raise ConfigError(
                field=f"fixture {self.id!r}",
                problem=f"pin `{pin_id}` is served by more than one connection ({names})",
                fix=_ONE_FEEDS_THE_PIN
                if exact
                else "add `function:` to the connections so each pin and function has one, "
                "or give the characteristic a `function:`",
            )
        return candidates[0] if candidates else None

    def _check_one_connection_per_pin_and_function(self, site_index: int) -> None:
        """Two connections on one pin with the same ``function`` (or both without) are an error."""
        seen: dict[tuple[str, MeasurementFunction | None], str] = {}
        for key, connection in self.site_connections(site_index).items():
            pin = connection.uut_pin or connection.net
            if pin is None:
                continue
            slot = (pin, connection.function)
            if slot in seen:
                where = f" in site {site_index}" if self.sites else ""
                function = (
                    f"function `{connection.function.value}`"
                    if connection.function
                    else "no `function:`"
                )
                raise ConfigError(
                    field=f"connections.{key}",
                    problem=(
                        f"connections `{seen[slot]}` and `{key}` both wire pin `{pin}` with "
                        f"{function}{where}"
                    ),
                    fix=_ONE_FEEDS_THE_PIN
                    if connection.function
                    else "add `function:` to tell them apart (for example dc_voltage and "
                    "ac_voltage), or delete one",
                )
            seen[slot] = key

    @property
    def site_count(self) -> int:
        """Number of UUT sites (1 for single-UUT fixtures)."""
        return len(self.sites) if self.sites else 1

    @property
    def is_multi_site(self) -> bool:
        """True if this fixture has multiple UUT sites."""
        return len(self.sites) > 1


# The advice for two connections that wire one pin with the same function.
_ONE_FEEDS_THE_PIN = (
    "if one of them only feeds the pin, leave out its `function:`; the connection with "
    "`function:` is the one that measures. Otherwise delete one"
)


def _check_text(message: Any) -> None:
    """A prompt without text can never be answered rightly (Y262)."""
    if message is None or (isinstance(message, str) and not message.strip()):
        raise ConfigError(
            field="message",
            problem="the prompt has no text",
            fix="write what the operator is asked under `message:`",
        )


def _check_image(image: Any) -> None:
    """A prompt's picture is named by a path inside the project."""
    if not isinstance(image, str) or not image.strip():
        raise ConfigError(
            field="image",
            problem="`image:` has no path",
            fix="name a picture in the project, such as images/connect_j3.png",
        )
    written = PureWindowsPath(image)  # reads both kinds of slash, and a drive
    if written.drive or written.root or ".." in written.parts:
        raise ConfigError(
            field="image",
            problem=f"the picture {image!r} is outside the project",
            fix="give a path from the project's folder, such as images/connect_j3.png",
        )


def _check_choices(choices: Any) -> None:
    """YAML reads an unquoted `off`, `on`, `yes` or `no` as true or false: say so, and how
    to write it as text."""
    if not isinstance(choices, list):
        return
    for index, choice in enumerate(choices):
        if isinstance(choice, bool):
            words = '"on" or "yes"' if choice else '"off" or "no"'
            raise ConfigError(
                field=f"choices.{index}",
                problem=f"YAML reads this word as {str(choice).lower()}, not as text",
                fix=f"put it in quotes, such as {words}",
            )


def _check_judged(prompt_type: Any, limit: dict[str, Any]) -> None:
    """A prompt that is judged says what it is judged by."""
    if set(limit) - {"unit", "comparator"}:
        return
    if prompt_type in ("choice", "text"):
        raise ConfigError(
            field="limit",
            problem="the prompt is judged but has no right answer",
            fix="give `limit: {nominal: <answer>}`, or drop `limit:`",
        )
    if prompt_type == "number":
        raise ConfigError(
            field="limit",
            problem="the prompt is judged but its limit is empty",
            fix="give `low:` or `high:`, or drop `limit:`",
        )


def _check_answer_is_text(prompt_type: Any, limit: dict[str, Any]) -> None:
    """A number written as the right answer of a text or choice prompt needs quotes."""
    window = {"low", "high", "tolerance_pct", "tolerance_abs"}
    nominal = limit.get("nominal")
    if prompt_type in ("choice", "text") and isinstance(nominal, (int, float)):
        if not set(limit) & window:
            raise ConfigError(
                field="limit.nominal",
                problem=f"the answer of a {prompt_type} prompt is a text, and this is a number",
                fix="put the answer in quotes, exactly as you wrote it",
            )


class PromptConfig(BaseModel):
    """Configuration for operator prompts.

    One prompt shape for a ``prompt:`` step and a test's ``prompts:`` entry. A one-line
    string is a confirm prompt. ``limit`` judges the answer: a number against
    ``low`` / ``high``, a text answer with ``EQ`` / ``NE`` and a text ``nominal`` that is
    one of ``choices``. The limit's ``unit`` defaults to the prompt's.

    Example YAML:
        prompt:
          message: "Read lux"
          prompt_type: number
          unit: lx
          limit: {low: 90, high: 110}
    """

    model_config = {"extra": "forbid"}

    @classmethod
    def __get_pydantic_json_schema__(
        cls, core_schema: Any, handler: GetJsonSchemaHandler
    ) -> dict[str, Any]:
        """The one-line form (a bare message string) is valid wherever a prompt is."""
        return {"anyOf": [{"type": "string"}, handler(core_schema)]}

    message: str = Field(description="Text that the operator reads.")
    prompt_type: Literal["confirm", "choice", "text", "number"] = Field(
        default="confirm",
        description=(
            "How the operator answers: with a button, a choice from a list, a text or a number."
        ),
    )
    choices: list[str] | None = Field(
        default=None, description="Answers to choose from, for the type `choice`."
    )
    timeout_seconds: float | None = Field(
        default=None,
        allow_inf_nan=False,
        description=(
            "Seconds to wait for the answer before the run stops; left out, the run waits "
            "without a limit."
        ),
    )
    unit: UnitSymbol | None = Field(
        default=None, description="Unit of the number that the operator enters."
    )
    image: str | None = Field(
        default=None,
        description=(
            "Picture shown with the question: a file in the project, as a path from the "
            "project's folder, such as `images/connect_j3.png`."
        ),
    )
    limit: MeasurementLimitConfig | None = Field(
        default=None,
        description=(
            "What the answer must be to pass: `low` and `high` for a number, `nominal` "
            "for a text or a choice."
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def _shape(cls, data: Any) -> Any:
        if isinstance(data, str):
            data = {"message": data}
        if isinstance(data, dict):
            _check_text(data.get("message"))
            _check_choices(data.get("choices"))
            if data.get("image") is not None:
                _check_image(data["image"])
            if data.get("prompt_type") == "input":
                raise ConfigError(
                    field="prompt_type",
                    problem="`input` is no longer a prompt type",
                    fix="use `text`",
                )
            limit = data.get("limit")
            if isinstance(limit, dict):
                _check_judged(data.get("prompt_type"), limit)
                _check_answer_is_text(data.get("prompt_type"), limit)
            # A function returns its own unit, and a part states its own.
            if isinstance(limit, dict) and data.get("unit"):
                if not {"unit", "callable", "characteristic"} & set(limit):
                    return {**data, "limit": {**limit, "unit": data["unit"]}}
        return data

    @model_validator(mode="after")
    def _check_limit(self) -> Self:
        if self.limit is not None:
            try:
                check_units_meet(self.unit, self.limit.unit, project_names_and_units())
            except ConfigError as error:
                raise ConfigError(
                    field="limit.unit", problem=error.problem, fix=error.fix
                ) from error
        if self.prompt_type == "choice" and not self.choices:
            raise ConfigError(
                field="choices",
                problem="a choice prompt has nothing to choose from",
                fix="list the options under `choices:`",
            )
        limit = self.limit
        if limit is None:
            return self
        if self.prompt_type == "confirm":
            raise ConfigError(
                field="limit",
                problem="a confirm prompt has no answer to judge",
                fix="drop `limit:`, or make the prompt a `number`, `choice` or `text` prompt",
            )
        if self.prompt_type in ("choice", "text") and not isinstance(limit.nominal, str):
            raise ConfigError(
                field="limit",
                problem=f"a {self.prompt_type} prompt is judged by a text `nominal` "
                "(with comparator EQ or NE), not by `low` / `high` / tolerance",
                fix="give `limit: {nominal: <answer>}`, or make the prompt a `number` prompt",
            )
        if not isinstance(limit.nominal, str):
            return self
        if self.prompt_type not in ("choice", "text"):
            raise ConfigError(
                field="limit.nominal",
                problem=f"a text nominal ({limit.nominal!r}) only judges a choice or text prompt",
                fix="give a number prompt numeric `low` / `high`",
            )
        if self.choices and limit.nominal not in self.choices:
            raise ConfigError(
                field="limit.nominal",
                problem=f"`{limit.nominal}` is not one of the prompt's choices",
                fix=f"use one of: {', '.join(self.choices)}",
            )
        return self


class MeasurementLimitConfig(BaseModel):
    """Per-measurement limit policy — direct, characteristic-derived, banded, or callable.

    One config supports multiple shapes (resolved at measurement time):
      * **Direct** — ``low`` / ``high`` / ``unit`` literals: judged by exactly
        those values and the ``comparator``. They are not mixed with
        ``tolerance_*``.
      * **Nominal** — ``nominal`` with ``tolerance_pct`` / ``tolerance_abs`` is a
        window around that nominal. A number as ``nominal`` alone needs a ``comparator``
        (``EQ`` / ``NE``); a text alone is judged as stated (``EQ``).
      * **Characteristic policy** — ``characteristic: <id>`` plus
        ``tolerance_pct`` / ``tolerance_abs`` (and no ``nominal``) derives a
        window from the characteristic's nominal at the active vector params.
        An entry stating no ``low`` / ``high`` / ``nominal`` and no ``characteristic``
        is about the characteristic its measurement is named after, else about the
        test's only one (listed, or the loop's). A one-sided
        ``comparator`` takes its bound from the spec.
      * **Banded** — ``bands: [...]`` is a list of nested
        :class:`MeasurementLimitConfig` entries, each with its own
        ``when:`` predicate. The band whose ``when:`` holds the active
        vector params resolves; **if none does, the parent config itself
        is the fallback** — its sibling fields (the ones next to
        ``bands:``) define the limit. A band is a complete limit: of the sibling
        fields only ``unit`` holds for it too (:func:`band_limit`).
      * **Callable** — ``callable: "pkg.module.function"`` — dotted
        path returning a :class:`Limit` per active vector params.

    ``guardband_pct`` or ``guardband_abs`` tightens whichever limit the entry resolves to.

    ``when`` matches against the active vector params using the same
    rule as :class:`SpecBand.when` (every key must match; empty
    ``when:`` always matches).
    """

    model_config = ConfigDict(extra="forbid")

    when: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Conditions under which this limit applies: a value, a list or a range for "
            "each condition; left out, always."
        ),
    )

    bands: list[MeasurementLimitConfig] = Field(
        default_factory=list,
        description=(
            "Limits that each hold under their own conditions (`when`); the narrowest one "
            "that fits is used. Each is complete by itself; of the fields beside `bands`, "
            "only `unit` holds for it too."
        ),
    )

    # Direct limit values
    low: float | None = Field(default=None, description="Lowest value that passes.")
    high: float | None = Field(default=None, description="Highest value that passes.")
    nominal: float | str | None = Field(
        default=None,
        description=(
            "Expected value: compared with `EQ` and `NE`, or the middle of a tolerance. A "
            "text stated alone is the only answer that passes."
        ),
    )
    unit: UnitSymbol | None = Field(
        default=None,
        description=(
            "Unit of the limit. A reading in a unit that differs only in the prefix, such as A "
            "and mA, is judged and saved with the limit converted to its unit."
        ),
    )
    spec_ref: str | None = Field(
        default=None,
        description="Where the limit stands in the specification, saved with the reading.",
    )

    characteristic: str | None = Field(
        default=None,
        description=(
            "Characteristic of the part that the limit comes from, by its name in the part file."
        ),
    )

    guardband_pct: float | None = Field(
        default=None,
        description=(
            "How much the limit is tightened, in %: of the distance between two ends, half "
            "off each, or of the end itself when the limit has one end."
        ),
    )
    guardband_abs: float | None = Field(
        default=None,
        description=(
            "How much each end of the limit is tightened, in the unit of the limit; not "
            "together with `guardband_pct`."
        ),
    )
    comparator: Comparator | None = Field(
        default=None,
        description="How the reading is compared with the limit; left out, both ends pass.",
    )

    tolerance_pct: float | None = Field(
        default=None, description="Allowed distance from `nominal`, in % of it."
    )
    tolerance_abs: float | None = Field(
        default=None, description="Allowed distance from `nominal`, in the unit of the limit."
    )

    callable: str | None = Field(
        default=None,
        description=(
            "Python function that returns the limit, as an import path such as "
            "`limits.for_temperature`."
        ),
    )

    @model_validator(mode="wrap")
    @classmethod
    def _check_it_can_judge(cls, data: Any, handler: ModelWrapValidatorHandler[Self]) -> Self:
        """Refuse a limit that cannot judge anything (Y230).

        Only the outermost entry is checked, with its band rows: a row's error names the
        row, a row has the `unit` of its entry, and the fields beside `bands:` are a limit
        of their own.
        """
        token = _BAND_DEPTH.set(_BAND_DEPTH.get() + 1)
        try:
            entry = handler(data)
        finally:
            _BAND_DEPTH.reset(token)
        if _BAND_DEPTH.get() == 0:
            if entry.bands:
                _check_fallback(entry)
            elif entry.has_direct_policy():
                _check_no_dead_field(entry)
                _check_entry_judges(entry)
            for index, row in enumerate(entry.bands):
                _check_no_dead_field(row, f"bands[{index}]")
                _check_band(entry, row, f"bands[{index}]")
        return entry

    @model_validator(mode="before")
    @classmethod
    def _reject_wrong_keys(cls, data: Any) -> Any:
        return _reject_wrong_limit_keys(data)

    @model_validator(mode="after")
    def _check_bound_sides(self) -> Self:
        if self.comparator is not None:
            from_spec = (
                self.characteristic is not None
                or self.tolerance_pct is not None
                or self.tolerance_abs is not None
                or self.callable is not None
            )
            # A band is checked again by its entry, which names the row.
            own_required = not from_spec and _BAND_DEPTH.get() == 0
            check_bound_sides(self.low, self.high, self.comparator, own_required=own_required)
        return self

    @field_validator("when", mode="before")
    @classmethod
    def _check_when_values(cls, when: Any) -> Any:
        """Read every ``when:`` entry once, so a bad bound is one clean error."""
        if isinstance(when, dict):
            for spec in when.values():
                parse_when_value(spec)
        return when

    @model_validator(mode="after")
    def _check_when_and_bands(self) -> Self:
        """``when:`` names are checked against the project's; the band list as covered subsets."""
        check_when_keys(self.when)
        check_band_list(self.bands, label="bands")
        return self

    @model_validator(mode="after")
    def _check_limit_shape(self) -> Self:
        """``low`` / ``high`` are not mixed with ``tolerance_*``; ``nominal`` alone is EQ / NE."""
        has_edge = self.low is not None or self.high is not None
        has_tolerance = self.tolerance_pct is not None or self.tolerance_abs is not None
        if isinstance(self.nominal, str):
            _check_text_nominal(self.nominal, self.comparator)
            has_guardband = self.guardband_pct is not None or self.guardband_abs is not None
            if has_edge or has_tolerance or has_guardband or self.callable:
                raise ConfigError(
                    field="nominal",
                    problem=f"a text nominal ({self.nominal!r}) is compared as stated; "
                    "it has no window",
                    fix="drop `low` / `high`, `tolerance_*`, `guardband_*` and `callable`",
                )
        if has_edge and has_tolerance:
            raise ConfigError(
                problem="`low` / `high` and `tolerance_pct` / `tolerance_abs` are two ways to "
                "write the same window; an entry states one",
                fix="keep `low` / `high`, or write `nominal` with `tolerance_pct` / "
                "`tolerance_abs`",
            )
        if (
            self.nominal is not None
            and not has_edge
            and not has_tolerance
            and self.callable is None
            and self.comparator is not None
            and self.comparator not in (Comparator.EQ, Comparator.NE)
        ):
            raise ConfigError(
                problem=f"`nominal` alone has no bound for comparator {self.comparator.value}",
                fix="add `tolerance_pct` / `tolerance_abs`, state `low` / `high`, "
                "or use comparator EQ or NE",
            )
        return self

    @model_validator(mode="after")
    def _check_values(self) -> Self:
        """Refuse a value that can never be right (Y262). A ``{param:}`` bound is checked
        here again once it is read."""
        low, high = self.low, self.high
        if isinstance(low, float) and isinstance(high, float) and low > high:
            raise ConfigError(
                field="low",
                problem=f"`low` ({_said(low)}) is above `high` ({_said(high)})",
                fix="swap them, or correct the one that is wrong",
            )
        for field in ("tolerance_pct", "tolerance_abs"):
            tolerance = getattr(self, field)
            if tolerance is not None and tolerance < 0:
                raise ConfigError(
                    field=field,
                    problem=f"`{field}` is {tolerance}; a tolerance cannot be negative",
                    fix="write the size of the tolerance, 0 or more",
                )
        if self.tolerance_pct is not None and self.tolerance_abs is not None:
            raise ConfigError(
                field="tolerance_abs",
                problem="`tolerance_pct` and `tolerance_abs` are both set; only one can apply",
                fix="keep one of them",
            )
        if self.guardband_pct is not None and self.guardband_abs is not None:
            raise ConfigError(
                field="guardband_abs",
                problem="`guardband_pct` and `guardband_abs` are both set; only one can apply",
                fix="keep one of them",
            )
        if self.guardband_abs is not None:
            self._check_guardband_abs(self.guardband_abs)
        if self.guardband_pct is not None:
            self._check_guardband(self.guardband_pct)
        return self

    def _check_guardband_abs(self, guardband_abs: float) -> None:
        if guardband_abs < 0:
            raise ConfigError(
                field="guardband_abs",
                problem=f"`guardband_abs` is {guardband_abs}; a margin below 0 widens the limit",
                fix="use 0 or more",
            )
        # Ends worked out from a tolerance, a part or a function are checked as they are.
        low, high = self.low, self.high
        if (
            isinstance(low, float)
            and isinstance(high, float)
            and low + guardband_abs > high - guardband_abs
            and not math.isclose(low + guardband_abs, high - guardband_abs)
        ):
            raise ConfigError(
                field="guardband_abs",
                problem=f"`guardband_abs` is {guardband_abs}; it leaves nothing between "
                f"{_said(low)} and {_said(high)}",
                fix="use a smaller margin",
            )

    def _check_guardband(self, guardband_pct: float) -> None:
        if guardband_pct < 0:
            raise ConfigError(
                field="guardband_pct",
                problem=f"`guardband_pct` is {guardband_pct}; a margin below 0 widens the limit",
                fix="use 0 or more",
            )
        # Above 100, the two sides of a window cross. A limit with one side, or no width, has
        # nothing to cross.
        tolerance = self.tolerance_pct if self.tolerance_abs is None else self.tolerance_abs
        written = isinstance(self.low, float) and isinstance(self.high, float)
        derived = (
            self.low is None
            and self.high is None
            and (tolerance is not None or self.nominal is None)
        )
        if (
            guardband_pct > 100
            and self.comparator
            in (None, Comparator.GELE, Comparator.GELT, Comparator.GTLE, Comparator.GTLT)
            and ((written and self.low != self.high) or (derived and tolerance != 0))
        ):
            raise ConfigError(
                field="guardband_pct",
                problem=f"`guardband_pct` is {guardband_pct}; above 100 the low limit passes "
                "the high limit",
                fix="use 100 or less",
            )

    def to_limit(self) -> Limit | None:
        """Convert direct limit values to a :class:`Limit`, or ``None`` if no direct values.

        A text ``nominal`` alone is judged as stated: the comparator defaults to ``EQ``.
        """
        if self.low is not None or self.high is not None or self.nominal is not None:
            has_edge = self.low is not None or self.high is not None
            return Limit(
                low=self.low,
                high=self.high,
                nominal=self.nominal,
                unit=self.unit or "",
                characteristic=self.characteristic,
                spec_ref=self.spec_ref,
                comparator=self.comparator or (Comparator.GELE if has_edge else Comparator.EQ),
            )
        return None

    def has_direct_policy(self) -> bool:
        """Return True if this config carries any directly-resolvable policy.

        Used by the resolver to detect whether the parent (sibling-to-
        ``bands:``) config has its own catch-all values, vs. being a
        pure container of bands with no fallback.
        """
        return any(
            v is not None
            for v in (
                self.low,
                self.high,
                self.nominal,
                self.characteristic,
                self.tolerance_pct,
                self.tolerance_abs,
                self.callable,
            )
        )

    @model_validator(mode="after")
    def _require_some_policy(self) -> Self:
        """Require either a direct policy or at least one band.

        An empty config (no direct fields, no bands) would silently
        return no Limit at resolve time, which is almost certainly a
        YAML typo or a stub the user forgot to fill in. Fail at load.
        """
        # A band is judged once the entry is read.
        if _BAND_DEPTH.get() == 0 and not self.has_direct_policy() and not self.bands:
            raise ConfigError(
                problem="the limit has nothing to judge by",
                fix="add `low` or `high`, a `nominal` with a tolerance or with "
                "`comparator: EQ`, or a `characteristic:`",
            )
        return self


# How many limit entries are being validated around this one: a band row is inside its entry.
_BAND_DEPTH: ContextVar[int] = ContextVar("limit_band_depth", default=0)


def band_limit(
    entry: MeasurementLimitConfig, row: MeasurementLimitConfig
) -> MeasurementLimitConfig:
    """A band row as the limit it is: only the `unit` beside `bands:` holds for it too (Y347)."""
    if row.unit or not entry.unit:
        return row
    return row.model_copy(update={"unit": entry.unit})


def _as_in_the_file(value: Any) -> str:
    """A value of a limit as a file writes it, a ``{param: name}`` too."""
    return f"{{param: {value.param}}}" if isinstance(value, ParamRef) else str(value)


def _check_band(entry: MeasurementLimitConfig, row: MeasurementLimitConfig, field: str) -> None:
    """A band is a complete limit, which can judge without the fields beside `bands:`."""
    if row.bands:
        raise ConfigError(
            field=f"{field}.bands",
            problem="a band can't have bands of its own",
            fix="write each as a band of the limit, with all its conditions under `when`",
        )
    of_nothing = (row.low, row.high, row.nominal, row.callable, row.characteristic)
    tolerance = row.tolerance_pct is not None or row.tolerance_abs is not None
    if entry.characteristic and tolerance and all(value is None for value in of_nothing):
        raise ConfigError(
            field=field,
            problem="the band states a tolerance of no characteristic; a band takes nothing "
            "from the fields beside `bands`, `characteristic` neither",
            fix="name the characteristic in the band: "
            f"`characteristic: {_as_in_the_file(entry.characteristic)}`",
        )
    try:
        check_units_meet(entry.unit, row.unit, project_names_and_units())
    except ConfigError as error:
        raise ConfigError(
            field=f"{field}.unit",
            problem=error.problem,
            fix=f"write the band in {entry.unit}, or in a unit that differs from it only in "
            "the prefix",
        ) from error
    try:
        _check_complete(band_limit(entry, row))
    except ConfigError as error:
        raise ConfigError(
            field=f"{field}.{error.field}" if error.field else field,
            problem=f"{error.problem}; a band takes nothing from the fields beside `bands`",
            fix=error.fix,
        ) from error


def _check_fallback(entry: MeasurementLimitConfig) -> None:
    """With any field but `unit`, the fields beside `bands:` are a complete limit."""
    others = (entry.guardband_pct, entry.guardband_abs, entry.comparator, entry.spec_ref)
    if not entry.has_direct_policy() and all(value is None for value in others):
        return
    try:
        _check_comparator_has_end(entry)
        if entry.has_direct_policy():
            _check_no_dead_field(entry)
        else:
            names = ("guardband_pct", "guardband_abs", "comparator", "spec_ref")
            said = ", ".join(f"`{name}`" for name in names if getattr(entry, name) is not None)
            raise ConfigError(
                problem="the limit has nothing to judge by",
                fix=f"write {said} in the bands that need it, and remove it beside `bands`",
            )
        _check_complete(entry)
    except ConfigError as error:
        raise ConfigError(
            field=error.field,
            problem=f"{error.problem}; the fields beside `bands` hold only for the fallback, "
            "not for the rows",
            fix=error.fix,
        ) from error


def _check_comparator_has_end(entry: MeasurementLimitConfig) -> None:
    """A one-sided comparator beside `bands:` needs its end there: the rows don't use it."""
    if entry.comparator is None:
        return
    own = {"LT": "high", "LE": "high", "GT": "low", "GE": "low"}.get(entry.comparator.value)
    from_spec = (entry.characteristic, entry.tolerance_pct, entry.tolerance_abs, entry.callable)
    if not own or (entry.low, entry.high) != (None, None) or any(v is not None for v in from_spec):
        return
    code = entry.comparator.value
    each = all(band.comparator == entry.comparator for band in entry.bands)
    move = f"put `comparator: {code}` into each band, beside its `{own}`, and "
    raise ConfigError(
        problem=f"comparator {code} beside `bands:` has no `{own}` of its own",
        fix=f"{'' if each else move}remove `comparator: {code}` beside `bands:`",
    )


def _check_complete(limit: MeasurementLimitConfig) -> None:
    """A band, or the fields beside `bands:`, can judge by what it states itself."""
    if not limit.has_direct_policy():
        raise ConfigError(
            problem="the limit has nothing to judge by",
            fix="add `low` or `high`, a `nominal` with a tolerance or with "
            "`comparator: EQ`, or a `characteristic:`",
        )
    limit._check_bound_sides()  # pyright: ignore[reportCallIssue]
    limit._check_limit_shape()  # pyright: ignore[reportCallIssue]
    limit._check_values()  # pyright: ignore[reportCallIssue]
    _check_entry_judges(limit)


def _check_no_dead_field(entry: MeasurementLimitConfig, row: str | None = None) -> None:
    """A field written beside one that makes it have no effect is refused.

    With ``bands:``, the rows use the entry's ``unit``, so that has an effect there.
    """
    amounts = ("low", "high", "nominal", "tolerance_abs", "guardband_abs", "callable")
    if (
        entry.unit is not None
        and entry.characteristic is not None
        and not entry.bands
        and all(getattr(entry, name) is None for name in amounts)
    ):
        raise ConfigError(
            field=f"{row}.unit" if row else "unit",
            problem="`unit` beside `characteristic` has no effect: the limit is in the unit "
            "of the part",
            fix="remove `unit`",
        )
    if entry.callable is None:
        return
    dead = ["low", "high", "nominal", "characteristic", "comparator"]
    dead += ["tolerance_pct", "tolerance_abs"]
    if not entry.bands:
        dead.append("unit")
    for name in dead:
        if getattr(entry, name) is not None:
            raise ConfigError(
                field=f"{row}.{name}" if row else name,
                problem=f"`{name}` beside `callable` has no effect, or stops the function from "
                "being called",
                fix=f"remove `{name}`; the function returns the whole limit",
            )


def _check_compared_fields(entry: MeasurementLimitConfig, row: str | None) -> None:
    """``EQ`` and ``NE`` read ``nominal`` only."""
    for name in ("low", "high", "tolerance_pct", "tolerance_abs", "guardband_pct", "guardband_abs"):
        if getattr(entry, name) is not None:
            raise ConfigError(
                field=f"{row}.{name}" if row else name,
                problem=f"`{name}` has no effect with comparator {entry.comparator}, which "
                "compares with `nominal` only",
                fix=f"remove `{name}`",
            )


def _check_entry_judges(entry: MeasurementLimitConfig, field: str | None = None) -> None:
    """An entry, or a band row, holds what its comparison needs.

    What comes from a part or a function is judged where it is read.
    """
    if entry.callable is not None:
        return
    has_tolerance = entry.tolerance_pct is not None or entry.tolerance_abs is not None
    has_edge = entry.low is not None or entry.high is not None
    if entry.comparator in (Comparator.EQ, Comparator.NE):
        from_part = not has_edge and (entry.characteristic is not None or has_tolerance)
        if entry.nominal is None and not from_part:
            raise ConfigError(
                field=field,
                problem=f"comparator {entry.comparator} needs a `nominal` to compare with",
                fix="add `nominal: <value>`",
            )
        _check_compared_fields(entry, field)
    elif isinstance(entry.nominal, (int, float)) and not has_edge and not has_tolerance:
        raise ConfigError(
            field=field,
            problem=f"a number as `nominal` alone ({_said(entry.nominal)}) does not say how "
            "to judge the value",
            fix="add `comparator: EQ` (or `NE`), a `tolerance_pct` or `tolerance_abs`, "
            "or write `low` / `high`",
        )


def check_prompt_limits(
    prompts: Mapping[str, PromptConfig | None], limits: Mapping[str, MeasurementLimitConfig | None]
) -> None:
    """A prompt that judges its answer (``limit:``) cannot also be limited under ``limits:``."""
    for name, prompt in prompts.items():
        if prompt is not None and prompt.limit is not None and name in limits:
            raise ConfigError(
                field=f"prompts.{name}",
                problem=f"`{name}` has a `limit:` in `prompts:` and an entry in `limits:`",
                fix=f"judge `{name}` in one place: remove the `limit:` or the `limits:` entry",
            )


# Resolve forward references — TestEntry's ``limits`` / ``prompts`` /
# ``connections`` / ``retry`` field annotations are strings under
# ``from __future__ import annotations`` and reference models defined
# below this point in the module. ``model_rebuild`` finalizes the
# schema once every referenced class is in scope.
TestEntry.model_rebuild()
PromptConfig.model_rebuild()


def is_switch(
    role: str, config: StationInstrumentConfig | None, fixture: FixtureDefinition | None = None
) -> bool:
    """True when the station role is a switch: it is declared ``type: switch``, or *fixture*,
    the run's chosen one, routes through it at any site (Y316)."""
    if config is not None and config.type == InstrumentType.SWITCH:
        return True
    if fixture is None:
        return False
    sites = range(len(fixture.sites))
    connection_sets = [fixture.site_connections(i) for i in sites] or [fixture.connections]
    return any(
        connection.route is not None and connection.route.switch_role == role
        for connections in connection_sets
        for connection in connections.values()
    )
