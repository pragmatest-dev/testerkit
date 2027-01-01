"""Filter facets and field-reference types for the parametric viewer.

The ``/explore`` page lets users scope cross-run measurement queries by
filtering on columns of the ``measurements`` view. This module is the
single source of truth for *which columns are facetable* and *what kind
of facet each column wants* — closed enum sets vs open string sets vs
date ranges.

Closed sets (``Outcome``, ``Comparator``) come straight from the
Pydantic models in ``testerkit.data.models`` / ``testerkit.models.enums`` —
no DB query needed; the universe is known at import time. Open sets
(``part_definition``, ``station_definition``, ``uut_serial_number``, ``step_name``,
``measurement_name``, ``test_phase``) require a ``SELECT DISTINCT``
against the current filter set so the dropdowns reflect what the user
can actually pick from given their other selections.

The Pydantic types here also describe every analytics result row that
crosses a boundary — ``ParametricRow`` / ``HistogramRow`` /
``FacetOption`` / ``SummaryCounts`` / ``FilterSet``. No
``dict[str, Any]`` enters or exits ``MeasurementsQuery`` with these in
place.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from enum import StrEnum
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, Field, computed_field, model_validator

from testerkit.data.models import Outcome, RefusesOldNames
from testerkit.data.step_names import with_file_buckets
from testerkit.models.enums import Comparator

# ---------------------------------------------------------------------------
# Field identity — role + name + optional value_type
# ---------------------------------------------------------------------------


class FieldRole(StrEnum):
    """Which role a recorded field plays in a measurement vector."""

    INPUT = "input"
    OUTPUT = "output"
    MEASUREMENT = "measurement"


class FieldRef(BaseModel):
    """Reference to a named field, identified by (role, name).

    Use the classmethod constructors for everyday code::

        FieldRef.measurement("v_rail")
        FieldRef.output("v_rail")
        FieldRef.input("vin")

    The plain constructor also works and is used at wire boundaries::

        FieldRef(role=FieldRole.OUTPUT, name="v_rail")
        FieldRef(role="output", name="v_rail")  # FieldRole coerces from str

    ``value_type`` is an open string (not an enum) — it reflects the
    stored tag (e.g. ``"float"``, ``"int"``) and is only
    required when a (role, name) pair has mixed value_types in scope.
    """

    role: FieldRole = Field(
        description="What the value is: an `input`, an `output` or a `measurement`."
    )
    name: str = Field(description="Name of the value.")
    value_type: str | None = Field(
        default=None,
        description="Type of the value, needed only when one name has values of several types.",
    )

    @classmethod
    def input(cls, name: str, value_type: str | None = None) -> FieldRef:
        return cls(role=FieldRole.INPUT, name=name, value_type=value_type)

    @classmethod
    def output(cls, name: str, value_type: str | None = None) -> FieldRef:
        return cls(role=FieldRole.OUTPUT, name=name, value_type=value_type)

    @classmethod
    def measurement(cls, name: str, value_type: str | None = None) -> FieldRef:
        return cls(role=FieldRole.MEASUREMENT, name=name, value_type=value_type)


# ---------------------------------------------------------------------------
# describe_columns() result models
# ---------------------------------------------------------------------------


class FixedColumnDescriptor(BaseModel):
    """One plottable fixed column from the measurements view."""

    name: str = Field(description="Name of the column.")
    column_type: str = Field(description="Type of the column.")


class DynamicFieldDescriptor(BaseModel):
    """One role-keyed field discovered in the catalog."""

    role: FieldRole = Field(
        description="What the value is: an `input`, an `output` or a `measurement`."
    )
    name: str = Field(description="Name of the value.")
    value_types: list[str] = Field(description="Types that the value has in the runs.")


class ColumnSchema(BaseModel):
    """Return type of ``MeasurementsQuery.describe_columns()``."""

    fixed: list[FixedColumnDescriptor] = Field(description="Columns that every measurement has.")
    fields: list[DynamicFieldDescriptor] = Field(
        description="Inputs, outputs and measurements that the runs have."
    )


class FacetKind(StrEnum):
    """How a facet's options are sourced and displayed in the UI."""

    ENUM = "enum"
    STRING = "string"
    DATE = "date"


class FacetSpec(BaseModel):
    """Self-describing definition of one filter facet.

    ``column`` is the facet's storage column — the ``FilterSet`` dict key,
    and the value that's filtered and enumerated. Facets name the real
    storage column (read follows storage), so the same key means the same
    thing on every page. ``param`` gives an optional friendlier URL query
    key (e.g. ``?part=`` for ``uut_part_number``); empty ``param`` → URL
    key is ``column``. ``expr`` lets a facet filter/enumerate on a SQL
    expression instead of the bare column (e.g. ``test_phase`` labels its
    NULLs ``'unknown'``); empty ``expr`` → ``column`` directly.
    """

    column: str
    kind: FacetKind
    enum_class: type[StrEnum] | None = None
    label: str
    description: str = ""
    param: str = ""
    expr: str = ""

    @property
    def url_key(self) -> str:
        """The query-string key this facet reads/writes (``param`` or ``column``)."""
        return self.param or self.column

    @model_validator(mode="after")
    def _enum_class_required_for_enum_kind(self) -> FacetSpec:
        if self.kind is FacetKind.ENUM and self.enum_class is None:
            raise ValueError(f"{self.column}: ENUM facet requires enum_class")
        if self.kind is not FacetKind.ENUM and self.enum_class is not None:
            raise ValueError(f"{self.column}: enum_class only valid for ENUM facets")
        return self


class FacetOption(BaseModel):
    """One pickable value within a facet, with the row count it covers."""

    value: str
    count: int


class SummaryCounts(BaseModel):
    """Cardinality stats for the cardinality badge — single query result."""

    total_rows: int
    distinct_runs: int
    distinct_measurements: int
    distinct_parts: int


class ParametricRow(BaseModel):
    """One long-format row from a scatter / line / bar parametric query.

    ``x`` widens to accept datetime / date because measurements view
    columns include timestamps; the chart layer coerces these to
    epoch ms for ECharts ``time`` axes. ``group`` is always coerced to
    str so numeric EAV fields used as group_by axes render as labels.
    """

    x: float | str | datetime | date | None = None
    y: float
    group: str = ""

    @model_validator(mode="before")
    @classmethod
    def _coerce_group(cls, data: object) -> object:
        if isinstance(data, dict) and "group" in data:
            data = dict(data)
            # a column that holds nothing for a row groups it under ""
            data["group"] = "" if data["group"] is None else str(data["group"])
        return data


class HistogramRow(BaseModel):
    """One bin in a histogram result. ``x`` is the bin midpoint."""

    bin: int
    x: float
    y: int
    group: str = ""
    measurement_unit: str | None = None


_PART_AND_STATION = {"part": "uut_part_number", "station": "station_hostname"}
_PART_STATION_PHASE = {**_PART_AND_STATION, "phase": "test_phase"}
_PART_STATION_PHASE_SEQUENCE = {**_PART_STATION_PHASE, "sequence": "sequence_id"}


class YieldRow(RefusesOldNames):
    """One row from :meth:`MeasurementsQuery.yield_summary` or
    :meth:`MeasurementsQuery.yield_overall`."""

    renamed_fields: ClassVar[Mapping[str, str]] = _PART_STATION_PHASE_SEQUENCE

    uut_part_number: str
    station_hostname: str
    station_definition: str | None = None
    test_phase: str
    sequence_id: str  # "(no sequence)" for runs that have none
    period: object  # date from DuckDB — typed as object to accept date/str
    total_runs: int  # every run
    passed: int
    failed: int
    errored: int
    unique_serials: int  # units with a run in the dates
    attempts: int  # runs that passed, failed or errored
    attempt_units: int  # units with such a run
    units_without_attempt: int  # units with a run but never an attempt
    first_pass_total: int  # units first attempted in the dates: denominator of both yields
    first_pass_passed: int  # of those, passed on the first attempt
    final_passed: int  # of those, passed on any attempt
    avg_duration_seconds: float | None = None
    p95_duration_seconds: float | None = None
    min_duration_seconds: float | None = None
    max_duration_seconds: float | None = None
    # Quality metrics — rty from step records; dpmo from measurement records.
    # rty is None when no step records exist in the matching scope.
    rty: float | None = None  # Rolled Throughput Yield — product of per-step FPY
    dpmo: float | None = None  # Defects Per Million Opportunities (measurement-level)

    @computed_field
    @property
    def total_yield(self) -> float | None:
        """Passed runs per attempt."""
        return self.passed / self.attempts if self.attempts else None

    @computed_field
    @property
    def runs_per_unit(self) -> float | None:
        """Attempts per unit that has one."""
        return self.attempts / self.attempt_units if self.attempt_units else None


class ParetoRow(RefusesOldNames):
    """One row from :meth:`MeasurementsQuery.pareto`.

    Represents one (uut_part_number, station_hostname, step, measurement) failure bucket.
    """

    renamed_fields: ClassVar[Mapping[str, str]] = _PART_AND_STATION

    uut_part_number: str
    station_hostname: str
    station_definition: str | None = None
    step_path: str | None = None
    step_name: str | None = None
    step_target: str | None = None
    measurement_name: str | None = None
    total_count: int
    fail_count: int
    fail_rate: float | None = None

    def to_bucket_dict(self) -> dict[str, object]:
        """Normalize to the shared failure-pareto display shape."""
        return {
            "bucket": f"{self.step_path or ''}: {self.measurement_name or ''}",
            "step_target": self.step_target,
            "failed_count": self.fail_count,
            "total": self.total_count,
            "fail_rate_pct": self.fail_rate,
        }


def pareto_buckets(rows: list[ParetoRow]) -> list[dict[str, Any]]:
    """The rows in the shared failure-pareto display shape, the file added to the buckets that
    two files share, and the hostname and station definition to those that two stations of one
    part share."""
    buckets = with_file_buckets([row.to_bucket_dict() for row in rows])
    # Two classes of one file can hold one test and reading name: those rows add the target.
    read = [
        (r.uut_part_number, r.station_hostname, r.station_definition, b["bucket"])
        for r, b in zip(rows, buckets, strict=True)
    ]
    for row, key, bucket in zip(rows, read, buckets, strict=True):
        if read.count(key) > 1 and row.step_target:
            bucket["bucket"] = f"{bucket['bucket']} [{row.step_target}]"
    # One station's rows and another's, or they would read the same.
    stations: dict[tuple[str, str], set[str]] = {}
    named = [" · ".join(v for v in (r.station_hostname, r.station_definition) if v) for r in rows]
    for row, bucket, station in zip(rows, buckets, named, strict=True):
        stations.setdefault((row.uut_part_number, str(bucket["bucket"])), set()).add(station)
    shared = {key for key, found in stations.items() if len(found) > 1}
    for row, bucket, station in zip(rows, buckets, named, strict=True):
        if (row.uut_part_number, str(bucket["bucket"])) in shared:
            bucket["bucket"] = f"{bucket['bucket']} ({station})"
    return buckets


ReadingChoice = Literal["first", "last", "all"]
"""Which readings of a unit Ppk uses when the unit was measured more than once."""


class PpkRow(RefusesOldNames):
    """One row from :meth:`MeasurementsQuery.ppk`: one part, station, step, set of
    conditions, measurement name, characteristic, pin and pair of limits, with readings and
    limits in ``measurement_unit``.

    ``conditions`` names the vector's inputs, and ``input_set_code`` is the code of that
    input set. ``readings`` says which readings of a unit were used (``first``, ``last`` or
    ``all``) and ``readings_left_out`` how many of the row's readings were not."""

    renamed_fields: ClassVar[Mapping[str, str]] = _PART_AND_STATION

    uut_part_number: str
    station_hostname: str
    station_definition: str | None = None
    measurement_name: str
    characteristic: str | None = None
    uut_pin: str | None = None
    measurement_unit: str | None = None
    step_path: str | None = None
    step_target: str | None = None
    conditions: str | None = None
    input_set_code: str | None = None
    readings: str = "all"
    readings_left_out: int = 0
    n: int
    mean: float | None = None
    sigma: float | None = None
    lsl: float | None = None
    usl: float | None = None
    pp: float | None = None
    ppk: float | None = None


class TrendRow(RefusesOldNames):
    """One row from :meth:`MeasurementsQuery.trend` — one (uut_part_number, station_hostname,
    station_definition, test_phase, sequence_id, period)."""

    renamed_fields: ClassVar[Mapping[str, str]] = _PART_STATION_PHASE_SEQUENCE

    uut_part_number: str
    station_hostname: str
    station_definition: str | None = None
    test_phase: str
    sequence_id: str
    period: object  # date from DuckDB — typed as object to accept date/str
    total: int  # attempts
    passed: int
    yield_pct: float | None = None


class RetestRow(RefusesOldNames):
    """One row from :meth:`MeasurementsQuery.retest` — one (uut_part_number, station_hostname,
    station_definition, test_phase, period), holding the units first run there."""

    renamed_fields: ClassVar[Mapping[str, str]] = _PART_STATION_PHASE

    uut_part_number: str
    station_hostname: str
    station_definition: str | None = None
    test_phase: str
    period: object  # date from DuckDB — typed as object to accept date/str
    total_serials: int
    retested_count: int
    retest_rate: float | None = None
    avg_retries: float | None = None


class TimeLossRow(RefusesOldNames):
    """One row from :meth:`MeasurementsQuery.time_loss` — one (uut_part_number, station_hostname,
    station_definition, test_phase, period)."""

    renamed_fields: ClassVar[Mapping[str, str]] = _PART_STATION_PHASE

    uut_part_number: str
    station_hostname: str
    station_definition: str | None = None
    test_phase: str
    period: object  # date from DuckDB — typed as object to accept date/str
    total_time_seconds: float | None = None
    pass_time_seconds: float | None = None
    fail_time_seconds: float | None = None
    error_time_seconds: float | None = None


class LimitBandRow(BaseModel):
    """One point of a measurement's limit envelope, keyed by the chart's X.

    The chart layer draws ``low`` and ``high`` as step lines against the
    same X axis as the data — a staircase when limits are condition-indexed,
    a flat band when they don't vary.
    """

    x: float | str | datetime | date | None = None
    low: float | None = None
    high: float | None = None


class FilterSet(BaseModel):
    """Current filter state — URL-shareable, validated against ``MEASUREMENT_FACETS``.

    Splits enum / string filters because they take different SQL
    treatment downstream: enum filters can be passed straight through
    (their values are the enum.value strings) while string filters
    need cross-filtering when populating their own DISTINCT options.
    """

    string_filters: dict[str, list[str]] = Field(default_factory=dict)
    enum_filters: dict[str, list[str]] = Field(default_factory=dict)
    since: date | None = None
    until: date | None = None

    @model_validator(mode="after")
    def _validate_against_registry(self) -> FilterSet:
        for col in self.string_filters:
            spec = _spec_by_column(col)
            if spec is None or spec.kind is not FacetKind.STRING:
                raise ValueError(f"unknown or non-string facet column: {col}")
        for col in self.enum_filters:
            spec = _spec_by_column(col)
            if spec is None or spec.kind is not FacetKind.ENUM:
                raise ValueError(f"unknown or non-enum facet column: {col}")
        return self

    def is_empty(self) -> bool:
        return (
            not self.string_filters
            and not self.enum_filters
            and self.since is None
            and self.until is None
        )

    def to_url_params(self) -> list[tuple[str, str]]:
        """Encode as repeated query keys for ``urlencode([(k, v), ...])``.

        Each filter's URL key is its facet's ``url_key`` (the operator-
        facing ``param`` when set, else the column).
        """
        params: list[tuple[str, str]] = []
        for filters in (self.string_filters, self.enum_filters):
            for col, values in filters.items():
                spec = _spec_by_column(col)
                key = spec.url_key if spec is not None else col
                for v in values:
                    params.append((key, v))
        if self.since is not None:
            params.append(("since", self.since.isoformat()))
        if self.until is not None:
            params.append(("until", self.until.isoformat()))
        return params

    @classmethod
    def from_url_params(cls, params: dict[str, list[str]]) -> FilterSet:
        """Decode a query-string dict — unknown columns are dropped silently.

        We drop rather than raise so a stale URL gracefully degrades
        to a partially-empty filter rather than a 500. Callers can
        distinguish "user typed garbage" from "schema changed under us"
        by comparing the input keys to ``MEASUREMENT_FACETS``.
        """
        string_filters: dict[str, list[str]] = {}
        enum_filters: dict[str, list[str]] = {}
        since: date | None = None
        until: date | None = None
        for key, values in params.items():
            if key == "since" and values:
                try:
                    since = date.fromisoformat(values[0])
                except ValueError:
                    pass
                continue
            if key == "until" and values:
                try:
                    until = date.fromisoformat(values[0])
                except ValueError:
                    pass
                continue
            spec = _spec_by_url_key(key)
            if spec is None:
                continue
            if spec.kind is FacetKind.STRING:
                string_filters[spec.column] = list(values)
            elif spec.kind is FacetKind.ENUM:
                assert spec.enum_class is not None
                allowed = {m.value for m in spec.enum_class.__members__.values()}
                enum_filters[spec.column] = [v for v in values if v in allowed]
        return cls(
            string_filters=string_filters,
            enum_filters=enum_filters,
            since=since,
            until=until,
        )


# ---------------------------------------------------------------------------
# The registry — single source of truth for facetable measurement columns.
# ---------------------------------------------------------------------------

MEASUREMENT_FACETS: list[FacetSpec] = [
    FacetSpec(
        column="run_outcome",
        kind=FacetKind.ENUM,
        enum_class=Outcome,
        label="Run outcome",
        description="Did the run pass overall?",
    ),
    FacetSpec(
        column="measurement_outcome",
        kind=FacetKind.ENUM,
        enum_class=Outcome,
        label="Measurement outcome",
        description="Did this measurement meet its limit?",
    ),
    FacetSpec(
        column="limit_comparator",
        kind=FacetKind.ENUM,
        enum_class=Comparator,
        label="Limit comparator",
        description="How the measurement is checked against its limits",
    ),
    FacetSpec(
        column="uut_part_number",
        param="part",
        kind=FacetKind.STRING,
        label="Part",
        description="Manufacturer part number of the UUT (scanned, or from the part config)",
    ),
    FacetSpec(
        column="station_hostname",
        param="station",
        kind=FacetKind.STRING,
        label="Hostname",
        description="Network name of the computer that ran the test",
    ),
    FacetSpec(
        column="station_definition",
        kind=FacetKind.STRING,
        label="Station definition",
        description="Station file that the run used, by its name without `.yaml`",
    ),
    FacetSpec(
        column="test_phase",
        param="phase",
        kind=FacetKind.STRING,
        label="Test phase",
        description="Production / qual / development",
        expr="COALESCE(test_phase, 'unknown')",
    ),
    FacetSpec(
        column="step_name",
        kind=FacetKind.STRING,
        label="Step",
        description="Test step name",
    ),
    FacetSpec(
        column="step_section",
        kind=FacetKind.STRING,
        label="Section",
        description="Which list of its sequence the step sat in: setup, main or cleanup",
    ),
    FacetSpec(
        column="measurement_name",
        kind=FacetKind.STRING,
        label="Measurement",
        description="Named measurement (e.g. vout)",
    ),
    FacetSpec(
        column="uut_serial_number",
        kind=FacetKind.STRING,
        label="UUT serial",
        description="Specific unit",
    ),
    FacetSpec(
        column="run_started_at",
        kind=FacetKind.DATE,
        label="Date range",
        description="When the run started",
    ),
]


_BY_COLUMN: dict[str, FacetSpec] = {f.column: f for f in MEASUREMENT_FACETS}


def _spec_by_column(column: str) -> FacetSpec | None:
    """Look up a facet by column name, or ``None`` if not in the registry."""
    return _BY_COLUMN.get(column)


_BY_URL_KEY: dict[str, FacetSpec] = {f.url_key: f for f in MEASUREMENT_FACETS}


def _spec_by_url_key(key: str) -> FacetSpec | None:
    """Look up a facet by its URL query key (``param`` or ``column``)."""
    return _BY_URL_KEY.get(key)


def facet_sql_expr(column: str) -> str | None:
    """The SQL expression a facet filters / enumerates on.

    Returns the facet's ``expr`` (e.g. the operator-facing ``COALESCE``
    for Part / Station / Test phase) when it has one, else ``None`` — in
    which case callers quote ``column`` as a plain identifier. Lives here
    so the column→expression mapping has one source of truth.
    """
    spec = _spec_by_column(column)
    return spec.expr if (spec is not None and spec.expr) else None


def facets_by_kind(kind: FacetKind) -> list[FacetSpec]:
    """Return every facet of the given kind, in registry order."""
    return [f for f in MEASUREMENT_FACETS if f.kind is kind]
