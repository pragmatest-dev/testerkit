"""Read-only query client over the runs DuckDB daemon.

Each method sends SQL to the daemon over Arrow Flight against the
``measurements`` view (the ``measurements_materialized`` table, JOINed with
``runs`` for identity, plus the in-flight overlay). Dynamic input/output
fields are read by anchoring on the core ``measurements`` view and LEFT
JOINing the typed ``inputs``/``outputs`` tables (one honestly-named table per
role — no ``role`` column, projection-normalization 0.3.1) per referenced
field. Returns typed rows (long-format, aggregated, or schema descriptions).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, get_args

from testerkit.analysis.measurement_facets import (
    ColumnSchema,
    DynamicFieldDescriptor,
    FacetOption,
    FieldRef,
    FieldRole,
    FilterSet,
    FixedColumnDescriptor,
    HistogramRow,
    LimitBandRow,
    ParametricRow,
    ParetoRow,
    PpkRow,
    ReadingChoice,
    RetestRow,
    SummaryCounts,
    TimeLossRow,
    TrendRow,
    YieldRow,
    facet_sql_expr,
)
from testerkit.config_errors import ConfigError
from testerkit.data import runs_duckdb_manager
from testerkit.data._flight_query import FlightQueryClient
from testerkit.data._input_sets import parse_input_set, set_label
from testerkit.data._json_numbers import loads_numbers, plain_json_sql
from testerkit.data._sql_helpers import (
    glob_to_like_pattern,
    has_wildcard,
    partition_exact_and_glob,
    sequence_expr,
    sql_escape,
)
from testerkit.data.backends._row_helpers import int_value, is_json_kind
from testerkit.data.data_dir import resolve_data_dir, runs_folder
from testerkit.data.measurement_projection import identity_target_expr
from testerkit.data.models import Outcome, ensure_utc
from testerkit.data.read_models import (
    InputSetCell,
    InputSetCellsRequest,
    InputSetsCatalogRow,
    InputSetValueRow,
    InputSetValuesRequest,
    MeasurementCombinationsCatalogRow,
    MeasurementDaySummaryRow,
    MeasurementIdentity,
    StationDayLabel,
    StationTimeRow,
    input_set_cells_select,
    input_set_days_select,
    input_sets_for_identity_select,
    local_input_set_include_types_select,
    local_input_set_values_select,
    local_measurement_combinations_select,
    local_station_time_select,
    station_day_expr,
    station_day_label,
    station_local_expr,
)
from testerkit.data.run_counts import counts_sql
from testerkit.models.names_and_units import project_names_and_units, resolve_unit
from testerkit.models.project import DEVELOPMENT
from testerkit.utils.renamed_keywords import renamed_keywords

_PART_AND_STATION = {"part": "uut_part_number", "station": "station_hostname"}

# The filters take the names of the saved data (Y278); the old keyword is an error.
FILTER_RENAMES = {
    **_PART_AND_STATION,
    "phase": "test_phase",
    "lot": "uut_lot_number",
    "profile": "profile_id",
    "sequence": "sequence_id",
}

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class IncludeFieldTypeError(ValueError):
    """An ``include`` field is stored under more than one ``value_type`` on the requested rows.

    ``index`` is the position of the offending entry in the request's ``include`` list."""

    def __init__(self, message: str, *, index: int) -> None:
        super().__init__(message)
        self.index = index


def _safe_ident(name: str) -> str:
    """Reject any identifier that isn't a bare SQL column name."""
    if not _IDENT_RE.match(name):
        raise ValueError(f"invalid column identifier: {name!r}")
    return name


# Join key; IS NOT DISTINCT FROM on nullable columns because NULL = NULL is FALSE in SQL.
# step_path is part of the key because step_index resets per parent bucket
# (_collection_indices.assign_indices) — two unswept steps can share
# step_index=0 with identical NULL vector coords, so step_index alone would
# cross-join their input/output values onto each other. ``step_retry`` is in
# the key (full snowflake, 0.3.1 — "step_retry all the way down") so two reruns
# of the same step don't fan their inputs/outputs into each other.
_VECTOR_KEY = (
    "{a}.run_id = m.run_id"
    " AND {a}.step_index = m.step_index"
    " AND {a}.step_path IS NOT DISTINCT FROM m.step_path"
    " AND {a}.step_target IS NOT DISTINCT FROM m.step_target"
    " AND {a}.step_retry IS NOT DISTINCT FROM m.step_retry"
    " AND {a}.vector_index IS NOT DISTINCT FROM m.vector_index"
    " AND {a}.vector_outer_index IS NOT DISTINCT FROM m.vector_outer_index"
    " AND {a}.vector_retry IS NOT DISTINCT FROM m.vector_retry"
)

# Fixed infrastructure columns that a bare string selector resolves to
# directly, bypassing the FieldRef.measurement() default.
_FIXED_COLUMNS: frozenset[str] = frozenset(
    {
        "vector_index",
        "vector_retry",
        "step_index",
        "run_started_at",
        "run_ended_at",
        "step_started_at",
        "step_ended_at",
        "measured_at",
        "limit_low",
        "limit_high",
        "limit_nominal",
        "measurement_value",
        "measurement_name",
        "measurement_outcome",
        "measurement_unit",
        "run_outcome",
        "step_outcome",
        "vector_outcome",
        "uut_serial_number",
        "uut_part_number",
        "uut_revision",
        "uut_lot_number",
        "test_phase",
        "run_rehearsal",
        "step_name",
        "step_path",
        "step_section",
        "limit_comparator",
        "uut_pin",
        "index",
    }
)

# Registry of operator-meaningful fixed columns exposed as plot axes by
# describe_columns(). Excludes identity/admin columns (UUIDs, file_path, etc.).
_PLOTTABLE_FIXED_COLUMNS: tuple[tuple[str, str], ...] = (
    ("run_started_at", "TIMESTAMPTZ"),
    ("run_ended_at", "TIMESTAMPTZ"),
    ("step_started_at", "TIMESTAMPTZ"),
    ("step_ended_at", "TIMESTAMPTZ"),
    ("measured_at", "TIMESTAMPTZ"),
    ("vector_index", "BIGINT"),
    ("vector_retry", "BIGINT"),
    ("step_index", "INTEGER"),
    ("measurement_value", "DOUBLE"),
    ("measurement_name", "VARCHAR"),
    ("measurement_outcome", "VARCHAR"),
    ("measurement_unit", "VARCHAR"),
    ("run_outcome", "VARCHAR"),
    ("step_outcome", "VARCHAR"),
    ("vector_outcome", "VARCHAR"),
    ("limit_low", "DOUBLE"),
    ("limit_high", "DOUBLE"),
    ("limit_nominal", "DOUBLE"),
    ("limit_comparator", "VARCHAR"),
    ("uut_serial_number", "VARCHAR"),
    ("uut_part_number", "VARCHAR"),
    ("uut_pin", "VARCHAR"),
    ("test_phase", "VARCHAR"),
    ("step_name", "VARCHAR"),
    ("step_section", "VARCHAR"),
    ("index", "BIGINT"),
)

assert all(  # noqa: S101
    name in _FIXED_COLUMNS for name, _ in _PLOTTABLE_FIXED_COLUMNS
), "Drift: _PLOTTABLE_FIXED_COLUMNS contains names absent from _FIXED_COLUMNS"


# ---------------------------------------------------------------------------
# Occurrence index — now a MATERIALIZED column on the ``measurements`` view
# ---------------------------------------------------------------------------
# ``index`` is the 0-based occurrence ordinal of a measurement within its run,
# per ``measurement_name``, ordered by execution position (step, then vector),
# retries EXCLUDED. Full snowflake (0.3.1 phase 8): it is computed ONCE at
# ingest (``_runs_duckdb_daemon._occurrence_index_expr``) and stored as a
# column — the ``measurements`` view exposes it directly (the daemon computes
# the same window for not-yet-materialized inflight rows). So a read that plots
# ``index`` just selects ``m.index``; there is no longer a query-time
# ``DENSE_RANK`` wrap. ``index`` stays DERIVED (rebuilt from parquet on ingest),
# not an at-rest field.


def _resolve_selector(selector: str | FieldRef) -> str | FieldRef:
    """Normalize a bare string or FieldRef.

    Returns a bare ``str`` when the selector names a fixed infrastructure
    column (caller uses ``m.<col>`` directly). Returns a ``FieldRef`` for
    real EAV/measurement fields.
    """
    if isinstance(selector, str):
        if selector in _FIXED_COLUMNS:
            return selector
        return FieldRef.measurement(selector)
    return selector


def _eav_typed_expr(ref: FieldRef, alias: str) -> str:
    """Typed SQL expression selecting the correct value_* column from an EAV alias.

    When ``value_type`` is ``None`` (field absent from the ``inputs``/
    ``outputs`` table), returns a typed-NULL expression so callers'
    ``IS NOT NULL`` filters yield empty results rather than a SQL type error.
    """
    vt = ref.value_type or ""
    if vt == "bool":
        return f"{alias}.value_bool"
    if vt == "int":
        # A number outside 64 bits is digits in value_str; rounded here, as for a plot.
        return f"COALESCE(CAST({alias}.value_int AS DOUBLE), TRY_CAST({alias}.value_str AS DOUBLE))"
    if vt == "float":
        return f"{alias}.value_float"
    if vt == "datetime":
        return f"{alias}.value_datetime"
    if is_json_kind(vt):
        return plain_json_sql(f"{alias}.value_json")
    if not vt:
        return "CAST(NULL AS DOUBLE)"
    return f"{alias}.value_str"


# Which table a role-scoped EAV read hits — the table IS the role
# (projection-normalization, 0.3.1: ``measurements_dynamic``'s ``role``
# column is gone; a role-scoped query selects its matching table instead of
# filtering ``role = 'input'``/``'output'``).
_ROLE_TABLE: dict[FieldRole, str] = {
    FieldRole.INPUT: "inputs",
    FieldRole.OUTPUT: "outputs",
}


class _EAVJoins:
    """Collects EAV joins for input/output FieldRefs and emits their SQL.

    Also accumulates measurement-name predicates for MEASUREMENT-role
    FieldRefs so ``parametric(y="v_rail")`` scopes to that measurement.
    """

    def __init__(self) -> None:
        self._joins: list[tuple[str, FieldRef]] = []  # (alias, ref)
        self._seen: dict[tuple[str, str, str | None], str] = {}
        self._meas_name_predicates: list[str] = []

    def register(self, ref: FieldRef) -> str:
        """Register a FieldRef and return its join alias."""
        key = (ref.role.value, ref.name, ref.value_type)
        existing = self._seen.get(key)
        if existing is not None:
            return existing
        alias = f"eav_{len(self._joins)}"
        self._joins.append((alias, ref))
        self._seen[key] = alias
        return alias

    def add_meas_name_predicate(self, name: str) -> None:
        """Record a measurement_name scoping predicate for a MEASUREMENT FieldRef.

        A `name` containing `*`/`?` is treated as a glob pattern, translated
        to an interpolated `LIKE … ESCAPE '\\'` clause; a plain name keeps
        the exact `=` match.
        """
        if has_wildcard(name):
            pattern = glob_to_like_pattern(name)
            pred = f"m.measurement_name LIKE '{sql_escape(pattern)}' ESCAPE '\\'"
        else:
            pred = f"m.measurement_name = '{sql_escape(name)}'"
        if pred not in self._meas_name_predicates:
            self._meas_name_predicates.append(pred)

    def meas_name_clauses(self) -> list[str]:
        """Return accumulated measurement_name predicates for the WHERE clause."""
        return list(self._meas_name_predicates)

    def join_sql(self) -> str:
        clauses = []
        for alias, ref in self._joins:
            vkey = _VECTOR_KEY.format(a=alias)
            table = _ROLE_TABLE[ref.role]
            name_pred = f" AND {alias}.name = '{sql_escape(ref.name)}'"
            vtype_pred = (
                f" AND {alias}.value_type = '{sql_escape(ref.value_type)}'"
                if ref.value_type
                else ""
            )
            clauses.append(f" LEFT JOIN {table} {alias} ON {vkey}{name_pred}{vtype_pred}")
        return "".join(clauses)


def _filter_clauses(filters: FilterSet | None) -> list[str]:
    """Build SQL WHERE-clause fragments from a ``FilterSet``.

    Multi-value filters become ``col IN ('a','b','c')``. Date range
    bounds become ``<station day> >= 'YYYY-MM-DD'`` (the station's local date).
    Empty / None filter sets contribute nothing.
    """
    if filters is None:
        return []
    clauses: list[str] = []
    for col, values in {**filters.string_filters, **filters.enum_filters}.items():
        if not values:
            continue
        escaped = ", ".join(f"'{sql_escape(v)}'" for v in values)
        col_expr = facet_sql_expr(col) or _safe_ident(col)
        clauses.append(f"{col_expr} IN ({escaped})")
    if filters.since is not None:
        clauses.append(f"{_STATION_DAY} >= '{filters.since.isoformat()}'")
    if filters.until is not None:
        clauses.append(f"{_STATION_DAY} <= '{filters.until.isoformat()}'")
    return clauses


def _filters_excluding(filters: FilterSet | None, column: str) -> FilterSet | None:
    """Return a copy of ``filters`` with ``column`` removed — for cross-filtering.

    Used when populating a facet's own options: that facet's value
    must NOT be a constraint, otherwise the option list collapses to
    whatever the user already picked.
    """
    if filters is None:
        return None
    return FilterSet(
        string_filters={k: v for k, v in filters.string_filters.items() if k != column},
        enum_filters={k: v for k, v in filters.enum_filters.items() if k != column},
        since=filters.since,
        until=filters.until,
    )


_PHASE_EXPR = "COALESCE(test_phase, 'unknown')"

logger = logging.getLogger(__name__)


def _build_filter_clauses(
    *,
    uut_part_number: str | list[str] | None = None,
    station_hostname: str | list[str] | None = None,
    station_definition: str | list[str] | None = None,
    test_phase: str | list[str] | None = None,
    since: str | None = None,
    until: str | None = None,
    uut_lot_number: str | list[str] | None = None,
    profile_id: str | list[str] | None = None,
    sequence_id: str | list[str] | None = None,
    sequence_expr: str = "sequence",
    part_expr: str = "part",
    station_expr: str = "station",
    definition_expr: str = "definition",
    phase_expr: str = "phase",
    lot_expr: str = "lot",
    profile_expr: str = "profile",
    date_expr: str = "period_day",
) -> list[str]:
    """Build SQL filter clauses from parameters.

    Each filter accepts a single value, a list (multi-select), or
    ``None`` (no filter). Lists become ``IN (...)`` clauses; single
    values become ``= ...`` clauses.

    Phase filtering:
      - test_phase=None (default): excludes ``development`` phase (the
        ``MeasurementsQuery`` methods resolve ``None`` to ``'all'`` first when
        the data in view holds only ``development``)
      - test_phase='all' or ['all']: no phase filter (includes development)
      - test_phase='<value>' or list: filters to those specific phases

    The ``*_expr`` parameters control the SQL column/expression names,
    allowing the same filter logic to work in both subquery-based queries
    (where columns are aliased) and inline queries (where raw column
    names with COALESCE wrappers are used).
    """
    clauses: list[str] = []
    phase_values = _coerce_filter_values(test_phase)
    if phase_values and "all" in phase_values:
        # 'all' is a sentinel meaning "no phase filter", also when bundled in a
        # list (e.g. ['all', 'production']).
        clauses.append(counts_sql(None))
    elif phase_values:
        clauses.extend([counts_sql(None), _in_or_eq(phase_expr, phase_values)])
    else:
        # Default: hide development phase from analytics
        clauses.append(counts_sql(phase_expr))
    part_values = _coerce_filter_values(uut_part_number)
    if part_values:
        clauses.append(_in_or_eq(part_expr, part_values, wildcards=True))
    station_values = _coerce_filter_values(station_hostname)
    if station_values:
        clauses.append(_in_or_eq(station_expr, station_values, wildcards=True))
    definition_values = _coerce_filter_values(station_definition)
    if definition_values:
        clauses.append(_in_or_eq(definition_expr, definition_values, wildcards=True))
    lot_values = _coerce_filter_values(uut_lot_number)
    if lot_values:
        clauses.append(_in_or_eq(lot_expr, lot_values))
    profile_values = _coerce_filter_values(profile_id)
    if profile_values:
        clauses.append(_in_or_eq(profile_expr, profile_values))
    sequence_values = _coerce_filter_values(sequence_id)
    if sequence_values:
        clauses.append(_in_or_eq(sequence_expr, sequence_values, wildcards=True))
    clauses.extend(window_clauses(since, until, day_expr=date_expr))
    return clauses


def _instant(value: str) -> datetime | None:
    """``value`` as a UTC instant when it names a time of day (no offset means UTC);
    ``None`` when it names a day, or is not an ISO 8601 time."""
    try:
        date.fromisoformat(value)
        return None
    except ValueError:
        pass
    try:
        return ensure_utc(datetime.fromisoformat(value))
    except ValueError:
        return None


def window_clauses(
    since: str | None,
    until: str | None,
    *,
    day_expr: str,
    started_expr: str = "run_started_at",
) -> list[str]:
    """The ``since`` / ``until`` filter, both ends included, on each run's own start.

    A date is compared with ``day_expr`` (the station's local day); a time is compared
    with ``started_expr`` (the instant the run started), as ``testerkit runs`` does.
    """
    out: list[str] = []
    for op, value in ((">=", since), ("<=", until)):
        if not value:
            continue
        instant = _instant(value)
        if instant is None:
            out.append(f"{day_expr} {op} '{sql_escape(value)}'")
        else:
            out.append(f"{started_expr} {op} '{instant.isoformat()}'")
    return out


def _coerce_filter_values(value: str | list[str] | None) -> list[str]:
    """Normalize a filter value into a list of non-empty strings.

    ``None`` / empty string / empty list → ``[]`` (no filter).
    Single string → ``[value]``.
    List → filter out empty strings.
    """
    if value is None or value == "":
        return []
    if isinstance(value, str):
        return [value]
    return [v for v in value if v]


def _in_or_eq(column_expr: str, values: list[str], *, wildcards: bool = False) -> str:
    """Render ``column = 'x'`` for one value or ``column IN (...)`` for many.

    DuckDB handles both the same way at the planner level; the
    ``=`` form is just shorter and reads better in logs.

    ``wildcards=True`` (part/station only — phase stays exact/IN-only) treats
    a value containing ``*``/``?`` as a glob pattern, translated to an
    interpolated ``LIKE … ESCAPE '\\'`` clause; exact and glob values within
    the same field are OR'd together.
    """
    if not wildcards:
        if len(values) == 1:
            return f"{column_expr} = '{sql_escape(values[0])}'"
        quoted = ", ".join(f"'{sql_escape(v)}'" for v in values)
        return f"{column_expr} IN ({quoted})"

    exact_values, glob_values = partition_exact_and_glob(values)
    ors: list[str] = []
    if exact_values:
        ors.append(_in_or_eq(column_expr, exact_values))
    for glob_value in glob_values:
        pattern = glob_to_like_pattern(glob_value)
        ors.append(f"{column_expr} LIKE '{sql_escape(pattern)}' ESCAPE '\\'")
    if len(ors) == 1:
        return ors[0]
    return "(" + " OR ".join(ors) + ")"


def _build_where(
    *,
    uut_part_number: str | list[str] | None = None,
    station_hostname: str | list[str] | None = None,
    station_definition: str | list[str] | None = None,
    test_phase: str | list[str] | None = None,
    since: str | None = None,
    until: str | None = None,
    uut_lot_number: str | list[str] | None = None,
    profile_id: str | list[str] | None = None,
    sequence_id: str | list[str] | None = None,
) -> str:
    """Build a SQL ``WHERE`` clause for subquery-based queries.

    Uses aliased column names (part, station, phase, sequence, lot, period_day).
    """
    clauses = _build_filter_clauses(
        uut_part_number=uut_part_number,
        station_hostname=station_hostname,
        station_definition=station_definition,
        test_phase=test_phase,
        since=since,
        until=until,
        uut_lot_number=uut_lot_number,
        profile_id=profile_id,
        sequence_id=sequence_id,
    )
    return (" WHERE " + " AND ".join(clauses)) if clauses else ""


def _build_and_clauses(
    *,
    uut_part_number: str | list[str] | None = None,
    station_hostname: str | list[str] | None = None,
    station_definition: str | list[str] | None = None,
    test_phase: str | list[str] | None = None,
    since: str | None = None,
    until: str | None = None,
    uut_lot_number: str | list[str] | None = None,
    profile_id: str | list[str] | None = None,
    sequence_id: str | list[str] | None = None,
) -> str:
    """Build SQL ``AND`` clauses for inline queries (pareto, ppk).

    Uses raw measurement column names with COALESCE wrappers.
    """
    clauses = _build_filter_clauses(
        uut_part_number=uut_part_number,
        station_hostname=station_hostname,
        station_definition=station_definition,
        test_phase=test_phase,
        since=since,
        until=until,
        uut_lot_number=uut_lot_number,
        profile_id=profile_id,
        sequence_id=sequence_id,
        sequence_expr=sequence_expr(),
        lot_expr="uut_lot_number",
        profile_expr="profile_id",
        part_expr="COALESCE(uut_part_number, 'unknown')",
        # Match the same column the operator's dropdown is built
        # from (``station_hostname`` first; see ``get_runs_filter_options``
        # in ``ui/shared/services.py``). ``station_name`` is admin-
        # facing — never used as a filter target.
        station_expr="COALESCE(station_hostname, 'unknown')",
        definition_expr="station_definition",
        phase_expr=_PHASE_EXPR,
        date_expr=_STATION_DAY,
    )
    # Coarse bounds the scan can prune on; the station-day filter above stays exact.
    clauses = [*_run_window_clauses(since, until), *clauses]
    return ("\n    AND " + "\n    AND ".join(clauses)) if clauses else ""


def other_phase_runs_in_view(
    query_dicts: Callable[[str], list[dict[str, Any]]],
    *,
    uut_part_number: str | list[str] | None = None,
    station_hostname: str | list[str] | None = None,
    station_definition: str | list[str] | None = None,
    since: str | None = None,
    until: str | None = None,
    uut_lot_number: str | list[str] | None = None,
    profile_id: str | list[str] | None = None,
    sequence_id: str | list[str] | None = None,
) -> bool:
    """Whether the runs under the part / station / sequence / lot / date filters hold a phase
    other than ``development``.

    The development rule of every metric that counts runs (the Pareto by Part and by Step
    lenses call it too): a run that recorded no reading counts.
    """
    return _runs_in_view(
        query_dicts,
        counts_sql("phase"),
        uut_part_number=uut_part_number,
        station_hostname=station_hostname,
        station_definition=station_definition,
        since=since,
        until=until,
        uut_lot_number=uut_lot_number,
        profile_id=profile_id,
        sequence_id=sequence_id,
    )


def _runs_in_view(
    query_dicts: Callable[[str], list[dict[str, Any]]],
    condition: str,
    *,
    uut_part_number: str | list[str] | None,
    station_hostname: str | list[str] | None,
    station_definition: str | list[str] | None,
    since: str | None,
    until: str | None,
    uut_lot_number: str | list[str] | None,
    profile_id: str | list[str] | None,
    sequence_id: str | list[str] | None,
) -> bool:
    """Whether a run under these filters meets ``condition``."""
    filters = _build_filter_clauses(
        uut_part_number=uut_part_number,
        station_hostname=station_hostname,
        station_definition=station_definition,
        test_phase="all",
        since=since,
        until=until,
        uut_lot_number=uut_lot_number,
        profile_id=profile_id,
        sequence_id=sequence_id,
        date_expr="run_day",
    )
    history = _HISTORY_CTE.replace("{period_expr}", _period_col("day"))
    where = " AND ".join([condition, *filters])
    rows = query_dicts(
        f"WITH {history} SELECT EXISTS (SELECT 1 FROM history WHERE {where}) AS found"
    )
    return bool(rows and rows[0]["found"])


def other_phase_in_view(
    query_dicts: Callable[[str], list[dict[str, Any]]],
    *,
    uut_part_number: str | list[str] | None = None,
    station_hostname: str | list[str] | None = None,
    station_definition: str | list[str] | None = None,
    since: str | None = None,
    until: str | None = None,
    uut_lot_number: str | list[str] | None = None,
    profile_id: str | list[str] | None = None,
    sequence_id: str | list[str] | None = None,
) -> bool:
    """Whether the measurements under the part / station / sequence / lot / date filters hold a
    phase other than ``development``.

    The development rule of the metrics that count only readings (Ppk and the Pareto by
    measurement): a run that recorded none does not count, and ``until`` is the inclusive day.
    """
    other_filters = _build_and_clauses(
        uut_part_number=uut_part_number,
        station_hostname=station_hostname,
        station_definition=station_definition,
        test_phase="all",
        since=since,
        until=until,
        uut_lot_number=uut_lot_number,
        profile_id=profile_id,
        sequence_id=sequence_id,
    )
    rows = query_dicts(
        "SELECT EXISTS (SELECT 1 FROM measurement_facts "
        f"WHERE {counts_sql(_PHASE_EXPR)}{other_filters}) AS has_other"
    )
    return bool(rows and rows[0]["has_other"])


_STATION_DAY = station_day_expr("run_started_at", "station_utc_offset_minutes")
_STATION_LOCAL = station_local_expr("run_started_at", "station_utc_offset_minutes")


def _run_window_clauses(since: str | None, until: str | None) -> list[str]:
    """Coarse UTC bounds on ``run_started_at`` that every run inside ``since`` .. ``until``
    satisfies.

    Pure pruning for the scan of the measurement views: the exact filter of
    :func:`window_clauses` still applies, so the result never changes. The margins cover a
    station's UTC offset (up to one day either side). A bound that is not an ISO 8601 date or
    time adds no clause.
    """
    out: list[str] = []
    try:
        if since:
            first = (_instant(since) or datetime.fromisoformat(since)).date()
            out.append(f"run_started_at >= '{first - timedelta(days=1)}'")
        if until:
            last = (_instant(until) or datetime.fromisoformat(until)).date()
            out.append(f"run_started_at < '{last + timedelta(days=2)}'")
    except ValueError:
        return []
    return out


def _period_col(period: str) -> str:
    """Return the SQL expression for a period bucket over the measurement views' columns
    ``run_started_at`` and ``station_utc_offset_minutes``: the station's local day, or the
    week or month that day falls in (a run counts on its start day)."""
    if period == "week":
        return f"DATE_TRUNC('week', {_STATION_LOCAL})::DATE"
    if period == "month":
        return f"DATE_TRUNC('month', {_STATION_LOCAL})::DATE"
    return _STATION_DAY


# ---------------------------------------------------------------------------
# SQL templates — pure-aggregate metric paths read the LEAN ``measurement_facts``
# view (fact + runs identity only); ``pareto`` (needs ``step_name``) reads the
# full ``measurements`` view. Both are daemon views (see _create_views); the
# lean one skips the ``steps``/``vectors`` reconstruction joins that DuckDB
# won't prune for an aggregate that never reads those columns (0.3.1 phase 9).
# ---------------------------------------------------------------------------

# What counts as an attempt: a run that passed, failed or errored (an errored run is an attempt
# that did not pass). A run that was stopped, or in which nothing was judged, is not one. This,
# ``_RUN_CTES`` and ``_yield_sql`` are the whole counting rule of the yield and trend queries.
ATTEMPT_OUTCOMES = (Outcome.PASSED, Outcome.FAILED, Outcome.ERRORED)
_ATTEMPT = f"run_outcome IN ({', '.join(repr(o.value) for o in ATTEMPT_OUTCOMES)})"

# One row per run, from the run index, so a run that recorded no measurement counts too.
# ``scoped`` is every run of the unit results in view: a unit's first attempt is its first
# ever. ``ranged`` is the runs of ``scoped`` that the other filters and the dates leave.
_HISTORY_CTE = f"""
history AS (
    SELECT
        run_id,
        run_rehearsal,
        COALESCE(uut_part_number, 'unknown') AS part,
        COALESCE(station_hostname, 'unknown') AS station,
        NULLIF(station_definition, '') AS definition,
        COALESCE(test_phase, 'unknown') AS phase,
        {sequence_expr()} AS sequence,
        sequence_id,
        uut_lot_number AS lot,
        profile_id AS profile,
        COALESCE(NULLIF(uut_serial_number, ''), CAST(run_id AS VARCHAR)) AS unit,
        CAST(outcome AS VARCHAR) AS run_outcome,
        run_started_at,
        ended_at AS run_ended_at,
        {_STATION_DAY} AS run_day,
        {{period_expr}} AS period_day
    FROM (SELECT *, started_at AS run_started_at FROM runs)
)"""

_RUN_CTES = f"""{_HISTORY_CTE},
scoped AS (
    SELECT * FROM history {{where}}
),
ranged AS (
    SELECT * FROM scoped {{range_where}}
)"""

_DURATION = "EPOCH(run_ended_at::TIMESTAMP - run_started_at::TIMESTAMP)"


def _significant(number: str) -> str:
    """``number`` to 12 significant digits, so that a small one is not rounded to zero."""
    return f"CAST(printf('%.12g', {number}) AS DOUBLE)"


def _yield_sql(keys: tuple[str, ...], period_placeholder: str) -> str:
    """The yield query, one row per ``keys`` (none: one pooled row).

    A unit (part and serial) has one result per phase and sequence, placed where its first
    attempt is: the station, lot, profile, dates and period of that run. It passed first if that
    attempt passed, and finally if any attempt did, wherever and whenever it ran. A unit counts
    as passed only if each of its results in the row did. Run counts, total yield and runs per
    unit are over the runs that the filters leave.
    """
    group_by = f"GROUP BY {', '.join(keys)}" if keys else ""
    select_keys = "".join(f"{k}, " for k in keys)
    unit_keys = ", ".join(dict.fromkeys((*keys, "part", "unit")))

    def join(alias: str) -> str:
        on = " AND ".join(f"{alias}.{k} IS NOT DISTINCT FROM c.{k}" for k in keys) or "TRUE"
        return f"LEFT JOIN {alias} ON {on}"

    row_fields = {
        "uut_part_number": "part",
        "station_hostname": "station",
        "station_definition": "definition",
        "test_phase": "phase",
        "sequence_id": "sequence",
        "period": "period_day",
    }
    identity = ",\n    ".join(
        f"c.{column} AS {field}" if column in keys else f"'all' AS {field}"
        for field, column in row_fields.items()
    )
    order_by = f"ORDER BY {', '.join(f'c.{k}' for k in reversed(keys))}" if keys else ""
    ctes = _RUN_CTES.replace("{period_expr}", "{" + period_placeholder + "}")
    return f"""
WITH {ctes},
results AS (
    SELECT *, BOOL_OR(run_outcome = 'passed') OVER (
        PARTITION BY part, unit, phase, sequence
    ) AS ever_passed
    FROM scoped
    WHERE {_ATTEMPT}
    QUALIFY ROW_NUMBER() OVER (
        PARTITION BY part, unit, phase, sequence ORDER BY run_started_at, run_id
    ) = 1
),
first_tried AS (
    SELECT {unit_keys},
        BOOL_AND(run_outcome = 'passed') AS first_good,
        BOOL_AND(ever_passed) AS final_good
    FROM (SELECT * FROM results {{range_where}})
    GROUP BY {unit_keys}
),
unit_counts AS (
    SELECT {select_keys}
        COUNT(*) AS total,
        COUNT(*) FILTER (WHERE first_good) AS first_good,
        COUNT(*) FILTER (WHERE final_good) AS final_good
    FROM first_tried
    {group_by}
),
run_counts AS (
    SELECT {select_keys}
        COUNT(*) AS total_runs,
        COUNT(*) FILTER (WHERE run_outcome = 'passed') AS passed,
        COUNT(*) FILTER (WHERE run_outcome = 'failed') AS failed,
        COUNT(*) FILTER (WHERE run_outcome = 'errored') AS errored,
        COUNT(*) FILTER (WHERE {_ATTEMPT}) AS attempts,
        COUNT(DISTINCT (part, unit)) AS unique_serials,
        COUNT(DISTINCT (part, unit)) FILTER (WHERE {_ATTEMPT}) AS attempt_units,
        COUNT(DISTINCT (part, unit)) FILTER (
            WHERE (part, unit) NOT IN (SELECT (part, unit) FROM results)
        ) AS units_without_attempt,
        ROUND(AVG({_DURATION}), 2) AS avg_duration_seconds,
        ROUND(QUANTILE_CONT({_DURATION}, 0.95), 2) AS p95_duration_seconds,
        ROUND(MIN({_DURATION}), 2) AS min_duration_seconds,
        ROUND(MAX({_DURATION}), 2) AS max_duration_seconds
    FROM ranged
    {group_by}
    HAVING COUNT(*) > 0
),
step_agg AS (
    SELECT {select_keys}s.step_path,
        COUNT(*) AS step_total,
        COUNT(*) FILTER (WHERE s.outcome = 'passed') AS step_passed,
        COUNT(*) FILTER (WHERE s.outcome IN ('failed', 'errored')) AS step_not_passed
    FROM steps AS s
    JOIN ranged USING (run_id)
    WHERE s.step_path IS NOT NULL AND s.outcome IS NOT NULL
    GROUP BY {select_keys}s.step_path, {{step_target}}
),
step_rty AS (
    -- RTY = product of step yields over distinct steps. LN has no value at zero, so a step
    -- that failed or errored and never passed sets the product to 0; a step that nothing
    -- judged stays out.
    SELECT {select_keys}
        CASE WHEN BOOL_OR(step_passed = 0 AND step_not_passed > 0) THEN 0.0
             ELSE EXP(SUM(LN(NULLIF(step_passed::DOUBLE / NULLIF(step_total, 0), 0)))) END AS rty
    FROM step_agg
    {group_by}
),
meas_agg AS (
    -- DPMO = failed measurement opportunities / total measurement opportunities x 1e6.
    -- Predicate mirrors pareto: failed=measurement_outcome='failed'.
    SELECT {select_keys}
        ROUND(COUNT(*) FILTER (WHERE m.measurement_outcome = 'failed') * 1000000.0
              / NULLIF(COUNT(*), 0), 0) AS dpmo
    FROM measurement_facts AS m
    JOIN ranged USING (run_id)
    {group_by}
)
SELECT
    {identity},
    c.total_runs, c.passed, c.failed, c.errored,
    c.unique_serials, c.attempts, c.attempt_units, c.units_without_attempt,
    COALESCE(unit_counts.total, 0) AS first_pass_total,
    COALESCE(unit_counts.first_good, 0) AS first_pass_passed,
    COALESCE(unit_counts.final_good, 0) AS final_passed,
    c.avg_duration_seconds, c.p95_duration_seconds, c.min_duration_seconds, c.max_duration_seconds,
    step_rty.rty,
    meas_agg.dpmo
FROM run_counts AS c
{join("unit_counts")}
{join("step_rty")}
{join("meas_agg")}
{order_by}
"""


_YIELD_SQL = _yield_sql(
    ("part", "station", "definition", "phase", "sequence", "period_day"), "period_expr"
)

_YIELD_OVERALL_SQL = _yield_sql((), "day_expr")

_YIELD_BY_SEQUENCE_SQL = _yield_sql(("sequence",), "day_expr")

_PARETO_SQL = """
SELECT
    COALESCE(uut_part_number, 'unknown') AS uut_part_number,
    COALESCE(station_hostname, 'unknown') AS station_hostname,
    NULLIF(station_definition, '') AS station_definition,
    COALESCE(NULLIF(step_path, ''), step_name) AS step_path,
    ANY_VALUE(step_name) AS step_name,
    {step_target} AS step_target,
    measurement_name,
    COUNT(*) AS total_count,
    COUNT(*) FILTER (WHERE measurement_outcome = 'failed') AS fail_count,
    ROUND(COUNT(*) FILTER (WHERE measurement_outcome = 'failed') * 100.0
          / NULLIF(COUNT(*), 0), 2) AS fail_rate
FROM measurements
WHERE true
    {and_clauses}
GROUP BY 1, 2, 3, COALESCE(NULLIF(step_path, ''), step_name), {step_target}, measurement_name
HAVING COUNT(*) FILTER (WHERE measurement_outcome = 'failed') > 0
ORDER BY fail_count DESC
LIMIT {top_n}
"""

_PPK_READINGS_SQL = """
SELECT
    COALESCE(uut_part_number, 'unknown') AS part,
    COALESCE(station_hostname, 'unknown') AS station,
    NULLIF(station_definition, '') AS definition,
    measurement_name,
    characteristic,
    uut_pin,
    measurement_value,
    measurement_unit,
    limit_low,
    limit_high,
    COALESCE(measured_at, run_started_at) AS taken_at
FROM measurement_facts
WHERE isfinite(measurement_value)
    {and_clauses}
"""

_PPK_ROWS_SQL = """
SELECT
    part AS uut_part_number,
    station AS station_hostname,
    definition AS station_definition,
    measurement_name,
    characteristic,
    uut_pin,
    measurement_unit,{columns}
    COUNT(*) AS n,
    {mean} AS mean,
    {sigma} AS sigma,
    MIN(limit_low) AS lsl,
    MAX(limit_high) AS usl,
    CASE WHEN STDDEV_SAMP(measurement_value) > 0
         AND MIN(limit_low) IS NOT NULL AND MAX(limit_high) IS NOT NULL
        THEN ROUND((MAX(limit_high) - MIN(limit_low))
                    / (6 * STDDEV_SAMP(measurement_value)), 3)
    END AS pp,
    CASE WHEN STDDEV_SAMP(measurement_value) > 0
         AND (MIN(limit_low) IS NOT NULL OR MAX(limit_high) IS NOT NULL)
        THEN ROUND(LEAST(
            COALESCE((MAX(limit_high) - AVG(measurement_value))
                     / (3 * STDDEV_SAMP(measurement_value)), 1e9),
            COALESCE((AVG(measurement_value) - MIN(limit_low))
                     / (3 * STDDEV_SAMP(measurement_value)), 1e9)
        ), 3)
    END AS ppk
FROM {source}
GROUP BY part, station, definition, measurement_name, characteristic, uut_pin, measurement_unit,
    limit_low, limit_high{groups}
HAVING COUNT(*) >= {min_samples}
ORDER BY ppk ASC NULLS LAST
"""

# Ppk of all readings as saved, not split by step or conditions. testerkit-server compares
# its own Ppk with this query.
_PPK_SQL = _PPK_ROWS_SQL.format(
    source=f"({_PPK_READINGS_SQL}) AS readings",
    columns="",
    groups="",
    mean="ROUND(AVG(measurement_value), 6)",
    sigma="ROUND(STDDEV_SAMP(measurement_value), 6)",
    min_samples="{min_samples}",
)

# What one Ppk row holds, apart from part, station and unit of measure.
_PPK_MEASURED = "step_path, step_target, measurement_name, characteristic, uut_pin, input_set_code"

_PPK_UNIT = "COALESCE(NULLIF(uut_serial_number, ''), CAST(run_id AS VARCHAR))"

# The readings of ``MeasurementsQuery.ppk`` that are finite numbers, so an empty, NaN or infinite
# one never takes a unit's place. A reading of a run that has not ended has no input set yet, so
# it is not among them.
_PPK_UNIT_READINGS_SQL = f"""
SELECT
    COALESCE(uut_part_number, 'unknown') AS part,
    COALESCE(station_hostname, 'unknown') AS station,
    NULLIF(station_definition, '') AS definition,
    step_path,
    {identity_target_expr()} AS step_target,
    measurement_name,
    characteristic,
    uut_pin,
    input_set_code,
    measurement_value,
    measurement_unit,
    limit_low,
    limit_high,
    COALESCE(measured_at, run_started_at) AS taken_at,
    {_PPK_UNIT} AS unit,
    {_PHASE_EXPR} AS phase,
    {sequence_expr()} AS sequence,
    run_id,
    run_started_at,
    step_retry,
    vector_retry,
    {{in_view}} AS in_view
FROM measurement_facts
WHERE input_set_code IS NOT NULL
    AND isfinite(measurement_value)
    {{and_clauses}}
"""

# After ``in_one_unit``. A unit's readings are ordered over its whole history (of the phases and
# sequences asked for), so a filter on station, lot, profile or dates never makes a later
# reading the first one.
_PPK_PICKED_SQL = """,
ranked AS (
    SELECT *, ROW_NUMBER() OVER (
        PARTITION BY part, unit, phase, sequence, {measured}, measurement_unit,
            limit_low, limit_high
        ORDER BY run_started_at {order}, run_id {order}, taken_at {order},
            step_retry {order}, vector_retry {order}
    ) AS pick
    FROM in_one_unit
),
viewed AS (
    SELECT *, COUNT(*) FILTER (WHERE NOT ({kept})) OVER (
        PARTITION BY part, station, definition, {measured}, measurement_unit,
            limit_low, limit_high
    ) AS left_out
    FROM ranked
    WHERE in_view
),
kept AS (SELECT * FROM viewed WHERE {kept})
"""

_TREND_SQL = f"""
WITH {_RUN_CTES}
SELECT
    part AS uut_part_number,
    station AS station_hostname,
    definition AS station_definition,
    phase AS test_phase,
    sequence AS sequence_id,
    period_day AS period,
    COUNT(*) AS total,
    COUNT(*) FILTER (WHERE run_outcome = 'passed') AS passed,
    ROUND(COUNT(*) FILTER (WHERE run_outcome = 'passed') * 100.0
          / NULLIF(COUNT(*), 0), 1) AS yield_pct
FROM ranged
WHERE {_ATTEMPT}
GROUP BY part, station, definition, phase, sequence, period_day
ORDER BY period_day, part, station, definition, phase, sequence
"""

# A unit is in the row of its first attempt ever, one row per part, phase and period, however many
# sequences it ran; it is retested when any of them was attempted again, wherever and whenever.
_RETEST_SQL = f"""
WITH {_RUN_CTES},
results AS (
    SELECT *, COUNT(*) OVER (PARTITION BY part, unit, phase, sequence) - 1 AS later_attempts
    FROM scoped
    WHERE {_ATTEMPT}
    QUALIFY ROW_NUMBER() OVER (
        PARTITION BY part, unit, phase, sequence ORDER BY run_started_at, run_id
    ) = 1
),
units AS (
    SELECT part, station, definition, phase, period_day,
        SUM(later_attempts) OVER (PARTITION BY part, unit, phase) AS retries
    FROM (SELECT * FROM results {{range_where}})
    QUALIFY ROW_NUMBER() OVER (
        PARTITION BY part, unit, phase ORDER BY run_started_at, run_id
    ) = 1
)
SELECT
    part AS uut_part_number,
    station AS station_hostname,
    definition AS station_definition,
    phase AS test_phase,
    period_day AS period,
    COUNT(*) AS total_serials,
    COUNT(*) FILTER (WHERE retries > 0) AS retested_count,
    ROUND(COUNT(*) FILTER (WHERE retries > 0) * 100.0 / NULLIF(COUNT(*), 0), 2) AS retest_rate,
    ROUND(AVG(retries), 2) AS avg_retries
FROM units
GROUP BY part, station, definition, phase, period_day
ORDER BY period_day, part, station, definition, phase
"""

# Reads ``runs``, not the measurements: a run that errored before its first reading took time too.
_TIME_LOSS_SQL = """
WITH ended AS (
    SELECT
        run_rehearsal,
        COALESCE(uut_part_number, 'unknown') AS part,
        COALESCE(station_hostname, 'unknown') AS station,
        NULLIF(station_definition, '') AS definition,
        COALESCE(test_phase, 'unknown') AS phase,
        {sequence_expr} AS sequence,
        uut_lot_number AS lot,
        profile_id AS profile,
        CAST(outcome AS VARCHAR) AS run_outcome,
        started_at AS run_started_at,
        station_utc_offset_minutes,
        EPOCH(ended_at::TIMESTAMP - started_at::TIMESTAMP) AS duration_seconds
    FROM runs
    WHERE started_at IS NOT NULL AND ended_at IS NOT NULL
),
timed AS (
    SELECT *, {period_expr} AS period_day
    FROM ended
    {window}
)
SELECT
    part AS uut_part_number,
    station AS station_hostname,
    definition AS station_definition,
    phase AS test_phase,
    period_day AS period,
    ROUND(SUM(duration_seconds), 2) AS total_time_seconds,
    ROUND(SUM(duration_seconds) FILTER (WHERE run_outcome = 'passed'), 2) AS pass_time_seconds,
    ROUND(SUM(duration_seconds) FILTER (WHERE run_outcome = 'failed'), 2) AS fail_time_seconds,
    ROUND(SUM(duration_seconds) FILTER (WHERE run_outcome = 'errored'), 2) AS error_time_seconds
FROM timed
{where}
GROUP BY part, station, definition, phase, period_day
ORDER BY period_day, part, station, definition, phase
"""


# ---------------------------------------------------------------------------
# MeasurementsQuery
# ---------------------------------------------------------------------------


class MeasurementsQuery:
    """Read-only client over the runs DuckDB service's ``measurements`` view.

    The service exposes a single ``measurements`` view that unions all
    raw measurement parquet files. Methods on this class send SQL
    queries over Arrow Flight and return typed result rows.

    Construct once and reuse — no explicit close needed::

        q = MeasurementsQuery()
        rows = q.yield_summary(uut_part_number="PN-123", period="week")

    Or use as a context manager for deterministic cleanup::

        with MeasurementsQuery() as q:
            rows = q.yield_summary(uut_part_number="PN-123", period="week")
    """

    def __init__(self, *, _data_dir: Path | str | None = None) -> None:
        data_dir = resolve_data_dir(_data_dir)
        self._runs_dir = runs_folder(data_dir)
        self._runs_dir.mkdir(parents=True, exist_ok=True)

        location = runs_duckdb_manager.acquire(self._runs_dir)
        self._flight = FlightQueryClient(
            location,
            "runs",
            reacquire=lambda: runs_duckdb_manager.acquire(self._runs_dir),
            label="MeasurementsQuery",
        )

    def _query_dicts(self, sql: str) -> list[dict[str, Any]]:
        """Execute SQL via Flight and return list of dicts."""
        return self._flight.query(sql)

    def _effective_phase(
        self,
        uut_part_number: str | list[str] | None,
        station_hostname: str | list[str] | None,
        station_definition: str | list[str] | None,
        test_phase: str | list[str] | None,
        since: str | None,
        until: str | None,
        uut_lot_number: str | list[str] | None = None,
        profile_id: str | list[str] | None = None,
        sequence_id: str | list[str] | None = None,
        *,
        readings_only: bool = False,
    ) -> str | list[str] | None:
        """The phase filter the analytics apply.

        A given phase is returned unchanged. With none given, ``development`` is hidden only
        when the data in view (the other filters) holds another phase: one existence check
        resolves ``None`` (hide development) or ``"all"`` (the view holds only development).
        ``readings_only`` is for a metric that counts only readings: it looks at them, not at runs.
        """
        if _coerce_filter_values(test_phase):
            return test_phase
        check = other_phase_in_view if readings_only else other_phase_runs_in_view
        if check(
            self._query_dicts,
            uut_part_number=uut_part_number,
            station_hostname=station_hostname,
            station_definition=station_definition,
            since=since,
            until=until,
            uut_lot_number=uut_lot_number,
            profile_id=profile_id,
            sequence_id=sequence_id,
        ):
            return None
        return "all"

    @renamed_keywords(FILTER_RENAMES)
    def development_hidden(
        self,
        *,
        uut_part_number: str | list[str] | None = None,
        station_hostname: str | list[str] | None = None,
        station_definition: str | list[str] | None = None,
        test_phase: str | list[str] | None = None,
        since: str | None = None,
        until: str | None = None,
        uut_lot_number: str | list[str] | None = None,
        profile_id: str | list[str] | None = None,
        sequence_id: str | list[str] | None = None,
        readings_only: bool = False,
    ) -> bool:
        """Whether the analytics hide ``development`` for these filters: no phase given and
        the data in view holds another phase (what a "development hidden" chip reports).
        Metrics that count runs look at the runs; ``readings_only=True`` answers for those that
        count only readings (Ppk, Pareto by measurement)."""
        found = self._effective_phase(
            uut_part_number,
            station_hostname,
            station_definition,
            test_phase,
            since,
            until,
            uut_lot_number,
            profile_id,
            sequence_id,
            readings_only=readings_only,
        )
        return found is None

    @renamed_keywords(FILTER_RENAMES)
    def only_development_in_view(
        self,
        *,
        uut_part_number: str | list[str] | None = None,
        station_hostname: str | list[str] | None = None,
        station_definition: str | list[str] | None = None,
        test_phase: str | list[str] | None = None,
        since: str | None = None,
        until: str | None = None,
        uut_lot_number: str | list[str] | None = None,
        profile_id: str | list[str] | None = None,
        sequence_id: str | list[str] | None = None,
        readings_only: bool = False,
    ) -> bool:
        """Whether, with no phase given, the analytics show ``development`` because it is the
        only phase the data in view holds (and the view holds some). ``readings_only`` as in
        ``development_hidden``."""
        if _coerce_filter_values(test_phase):
            return False  # a phase was given: the rule is not in play
        if self.development_hidden(
            uut_part_number=uut_part_number,
            station_hostname=station_hostname,
            station_definition=station_definition,
            since=since,
            until=until,
            uut_lot_number=uut_lot_number,
            profile_id=profile_id,
            sequence_id=sequence_id,
            readings_only=readings_only,
        ):
            return False  # another phase exists: development is hidden, not shown alone
        if not readings_only:
            # No other phase is in view, so any run there is a development run.
            return _runs_in_view(
                self._query_dicts,
                counts_sql(None),
                uut_part_number=uut_part_number,
                station_hostname=station_hostname,
                station_definition=station_definition,
                since=since,
                until=until,
                uut_lot_number=uut_lot_number,
                profile_id=profile_id,
                sequence_id=sequence_id,
            )
        other_filters = _build_and_clauses(
            uut_part_number=uut_part_number,
            station_hostname=station_hostname,
            station_definition=station_definition,
            test_phase="all",
            since=since,
            until=until,
            uut_lot_number=uut_lot_number,
            profile_id=profile_id,
            sequence_id=sequence_id,
        )
        rows = self._query_dicts(
            "SELECT EXISTS (SELECT 1 FROM measurement_facts "
            f"WHERE {_PHASE_EXPR} = '{DEVELOPMENT}'{other_filters}) AS has_dev"
        )
        return bool(rows and rows[0]["has_dev"])

    def close(self) -> None:
        """Release service ref and close Flight client."""
        self._flight.close()
        runs_duckdb_manager.release(self._runs_dir)

    def __enter__(self) -> MeasurementsQuery:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _yield_where(
        self,
        *,
        uut_part_number: str | list[str] | None,
        station_hostname: str | list[str] | None,
        station_definition: str | list[str] | None,
        test_phase: str | list[str] | None,
        since: str | None,
        until: str | None,
        uut_lot_number: str | list[str] | None,
        profile_id: str | list[str] | None,
        sequence_id: str | list[str] | None,
    ) -> tuple[str, str]:
        """The two filters of the yield and trend queries. The first names unit results (part,
        phase, sequence) and keeps their whole history. The second (station, lot, profile,
        dates) picks the runs that are counted and which first attempts count; it never makes
        a later attempt into a first one."""
        where = _build_where(
            uut_part_number=uut_part_number,
            test_phase=self._effective_phase(
                uut_part_number,
                station_hostname,
                station_definition,
                test_phase,
                since,
                until,
                uut_lot_number,
                profile_id,
                sequence_id,
            ),
            sequence_id=sequence_id,
        )
        picks = _build_filter_clauses(
            test_phase="all",
            station_hostname=station_hostname,
            station_definition=station_definition,
            uut_lot_number=uut_lot_number,
            profile_id=profile_id,
            since=since,
            until=until,
            date_expr="run_day",
        )
        return where, (" WHERE " + " AND ".join(picks)) if picks else ""

    @renamed_keywords(FILTER_RENAMES)
    def yield_summary(
        self,
        *,
        uut_part_number: str | list[str] | None = None,
        station_hostname: str | list[str] | None = None,
        station_definition: str | list[str] | None = None,
        test_phase: str | list[str] | None = None,
        since: str | None = None,
        until: str | None = None,
        period: str = "day",
        uut_lot_number: str | list[str] | None = None,
        profile_id: str | list[str] | None = None,
        sequence_id: str | list[str] | None = None,
    ) -> list[YieldRow]:
        """Yield summary: FPY, final yield, total yield, run counts, duration stats.

        Returns one row per (uut_part_number, station_hostname, station_definition, test_phase,
        sequence_id, period). A unit is in the row of
        its first attempt; ``first_pass_total`` is the units of that row, the denominator of
        both first-pass and final yield. ``station_hostname``, ``station_definition``,
        ``uut_lot_number``, ``profile_id``,
        ``since`` and ``until`` pick runs, and units by their first attempt; a picked unit's later
        attempts count even outside them.
        """
        where, range_where = self._yield_where(
            uut_part_number=uut_part_number,
            station_hostname=station_hostname,
            station_definition=station_definition,
            test_phase=test_phase,
            since=since,
            until=until,
            uut_lot_number=uut_lot_number,
            profile_id=profile_id,
            sequence_id=sequence_id,
        )
        sql = _YIELD_SQL.format(
            period_expr=_period_col(period),
            where=where,
            range_where=range_where,
            step_target=identity_target_expr("s.", "ranged."),
        )
        return [YieldRow(**r) for r in self._query_dicts(sql)]

    @renamed_keywords(FILTER_RENAMES)
    def yield_overall(
        self,
        *,
        uut_part_number: str | list[str] | None = None,
        station_hostname: str | list[str] | None = None,
        station_definition: str | list[str] | None = None,
        test_phase: str | list[str] | None = None,
        since: str | None = None,
        until: str | None = None,
        uut_lot_number: str | list[str] | None = None,
        profile_id: str | list[str] | None = None,
        sequence_id: str | list[str] | None = None,
    ) -> YieldRow | None:
        """Pooled yield metrics over the entire filtered set — no grouping.

        Returns one :class:`YieldRow` with ``uut_part_number``, ``station_hostname``,
        ``station_definition``,
        ``test_phase``, ``sequence_id`` and ``period`` all set to ``"all"``, or ``None`` when no
        runs match the filters.

        Use this for headline cards (FPY, Final Yield, RTY, DPMO) where
        per-group aggregation would produce incorrect values:

        - ``unique_serials`` counts units over all rows (a run with no serial is one) — no
          double-counting of serials tested on multiple stations. A unit is good only if all its
          results (one per phase and sequence) passed.
        - ``rty`` is ``EXP(SUM(LN(per-step FPY)))`` pooled over all filtered runs.
        - ``dpmo`` is pooled over all filtered measurement records.
        """
        where, range_where = self._yield_where(
            uut_part_number=uut_part_number,
            station_hostname=station_hostname,
            station_definition=station_definition,
            test_phase=test_phase,
            since=since,
            until=until,
            uut_lot_number=uut_lot_number,
            profile_id=profile_id,
            sequence_id=sequence_id,
        )
        sql = _YIELD_OVERALL_SQL.format(
            day_expr=_period_col("day"),
            where=where,
            range_where=range_where,
            step_target=identity_target_expr("s.", "ranged."),
        )
        rows = self._query_dicts(sql)
        if not rows:
            return None
        return YieldRow(**rows[0])

    @renamed_keywords(FILTER_RENAMES)
    def yield_by_sequence(
        self,
        *,
        uut_part_number: str | list[str] | None = None,
        station_hostname: str | list[str] | None = None,
        station_definition: str | list[str] | None = None,
        test_phase: str | list[str] | None = None,
        since: str | None = None,
        until: str | None = None,
        uut_lot_number: str | list[str] | None = None,
        profile_id: str | list[str] | None = None,
        sequence_id: str | list[str] | None = None,
    ) -> list[YieldRow]:
        """One pooled yield row per sequence, by name. The filters, the development rule
        among them, are those of ``yield_overall`` and decided once for all rows."""
        where, range_where = self._yield_where(
            uut_part_number=uut_part_number,
            station_hostname=station_hostname,
            station_definition=station_definition,
            test_phase=test_phase,
            since=since,
            until=until,
            uut_lot_number=uut_lot_number,
            profile_id=profile_id,
            sequence_id=sequence_id,
        )
        sql = _YIELD_BY_SEQUENCE_SQL.format(
            day_expr=_period_col("day"),
            where=where,
            range_where=range_where,
            step_target=identity_target_expr("s.", "ranged."),
        )
        return [YieldRow(**r) for r in self._query_dicts(sql)]

    @renamed_keywords(FILTER_RENAMES)
    def pareto(
        self,
        *,
        uut_part_number: str | list[str] | None = None,
        station_hostname: str | list[str] | None = None,
        station_definition: str | list[str] | None = None,
        test_phase: str | list[str] | None = None,
        since: str | None = None,
        until: str | None = None,
        top_n: int = 10,
        uut_lot_number: str | list[str] | None = None,
        profile_id: str | list[str] | None = None,
        sequence_id: str | list[str] | None = None,
    ) -> list[ParetoRow]:
        """Failure pareto analysis: top failure modes by count.

        Returns one row per (uut_part_number, station_hostname, station_definition, step,
        measurement). A step is
        identified by its path, so one that two calls of a sequence share has a row for each.
        """
        sql = _PARETO_SQL.format(
            step_target=identity_target_expr(),
            and_clauses=_build_and_clauses(
                uut_part_number=uut_part_number,
                station_hostname=station_hostname,
                station_definition=station_definition,
                test_phase=self._effective_phase(
                    uut_part_number,
                    station_hostname,
                    station_definition,
                    test_phase,
                    since,
                    until,
                    uut_lot_number,
                    profile_id,
                    sequence_id,
                    readings_only=True,
                ),
                since=since,
                until=until,
                uut_lot_number=uut_lot_number,
                profile_id=profile_id,
                sequence_id=sequence_id,
            ),
            top_n=int(top_n),
        )
        return [ParetoRow(**r) for r in self._query_dicts(sql)]

    def _in_one_unit(self, readings: str, *, key: str, numbers: Sequence[str]) -> str:
        """The ``WITH`` clause that names ``in_one_unit``: ``readings`` with ``numbers`` and
        ``measurement_unit`` in one unit for each ``key``.

        ``readings`` selects the ``key`` columns, ``numbers``, ``measurement_unit`` and
        ``taken_at``. The unit is the one of the latest reading. Units convert as in
        ``testerkit history``; one that doesn't convert keeps its readings and its name.
        A reading without a unit takes the other readings', if they agree on one quantity.
        """
        names = project_names_and_units()
        # Per unit saved: which units it converts to, and its power of ten among them.
        scales = ["(NULL::VARCHAR, NULL::VARCHAR, 0)"]
        for found in self._query_dicts(f"SELECT DISTINCT measurement_unit AS u FROM ({readings})"):
            if not (unit := found["u"]):
                continue
            try:
                resolved = resolve_unit(unit, names)
                family, exponent = f"{resolved.quantity} {resolved.base}", resolved.exponent
            except ConfigError:
                family, exponent = f"unit {unit}", 0
            scales.append(f"('{sql_escape(unit)}', '{sql_escape(family)}', {int(exponent)})")
        # 15 digits, so that a converted limit equals the same limit as written.
        converted = ", ".join(
            f"CASE WHEN shift = 0 THEN {n} ELSE CAST(printf('%.15g', CASE WHEN shift > 0 "
            f"THEN {n} * pow(10, shift) ELSE {n} / pow(10, -shift) END) AS DOUBLE) END AS {n}"
            for n in numbers
        )
        return f"""
        WITH units(unit, family, exponent) AS (VALUES {", ".join(scales)}),
        with_family AS (
            SELECT r.*, u.family, u.exponent
            FROM ({readings}) AS r LEFT JOIN units AS u ON u.unit = r.measurement_unit
        ),
        with_row_family AS (
            SELECT *, COALESCE(family, CASE
                WHEN MIN(family) OVER (PARTITION BY {key})
                   = MAX(family) OVER (PARTITION BY {key})
                THEN MIN(family) OVER (PARTITION BY {key}) END) AS row_family
            FROM with_family
        ),
        with_target AS (
            SELECT *, arg_max(
                    {{'unit': measurement_unit, 'exponent': exponent}}, taken_at
                ) FILTER (WHERE family IS NOT NULL)
                OVER (PARTITION BY {key}, row_family) AS target
            FROM with_row_family
        ),
        with_shift AS (
            SELECT * REPLACE (target.unit AS measurement_unit),
                COALESCE(exponent - target.exponent, 0) AS shift
            FROM with_target
        ),
        in_one_unit AS (SELECT * REPLACE ({converted}) FROM with_shift)
        """

    @renamed_keywords(FILTER_RENAMES)
    def ppk(
        self,
        field: str | FieldRef | None = None,
        *,
        uut_part_number: str | list[str] | None = None,
        station_hostname: str | list[str] | None = None,
        station_definition: str | list[str] | None = None,
        test_phase: str | list[str] | None = None,
        since: str | None = None,
        until: str | None = None,
        min_samples: int = 10,
        uut_lot_number: str | list[str] | None = None,
        profile_id: str | list[str] | None = None,
        sequence_id: str | list[str] | None = None,
        readings: ReadingChoice = "first",
    ) -> list[PpkRow]:
        """Process performance (Ppk/Pp) per measurement.

        ``field`` selects which measurement to scope — a bare string or
        ``FieldRef.measurement(...)``. Passing a non-measurement FieldRef
        is an error (outputs have no limits). ``None`` includes all
        measurements (existing behavior).

        Returns one row per uut_part_number, station_hostname, station_definition, step, set of
        conditions (the vector's
        inputs), measurement name, characteristic, pin and pair of limits, so Ppk is computed over
        one distribution. Readings and limits are first converted to the unit of the latest reading;
        a unit that doesn't convert to it has rows of its own.

        ``readings`` says which readings of a unit count when it was measured more than once:
        ``first`` (its first ever, for that row, phase and sequence), ``last`` or ``all``.
        ``station_hostname``, ``station_definition``, ``uut_lot_number``, ``profile_id``,
        ``since`` and ``until`` choose
        which of those are counted. Readings of a run that has not ended are not used.
        """
        if readings not in get_args(ReadingChoice):
            raise ValueError(f"readings must be 'first', 'last' or 'all', not {readings!r}")
        name_clause = ""
        if field is not None:
            resolved = _resolve_selector(field)
            if isinstance(resolved, str):
                # Fixed column — treat as a measurement_name filter
                name_clause = f"\n    AND measurement_name = '{sql_escape(resolved)}'"
            else:
                ref = resolved
                if ref.role is not FieldRole.MEASUREMENT:
                    raise ValueError(
                        f"ppk() requires a measurement FieldRef; got role={ref.role.value!r}. "
                        "Outputs and inputs have no limits — use histogram() for distributions."
                    )
                name_clause = f"\n    AND measurement_name = '{sql_escape(ref.name)}'"
        test_phase = self._effective_phase(
            uut_part_number,
            station_hostname,
            station_definition,
            test_phase,
            since,
            until,
            uut_lot_number,
            profile_id,
            sequence_id,
            readings_only=True,
        )
        history: dict[str, Any] = {
            "uut_part_number": uut_part_number,
            "test_phase": test_phase,
            "sequence_id": sequence_id,
        }
        picks: dict[str, Any] = {
            "station_hostname": station_hostname,
            "station_definition": station_definition,
            "uut_lot_number": uut_lot_number,
            "profile_id": profile_id,
            "since": since,
            "until": until,
        }
        if readings == "all":
            # No history to look at, so the filters narrow the scan itself.
            and_clauses = _build_and_clauses(**history, **picks)
            in_view = "TRUE"
        else:
            # The first reading is never after ``until``, the last never before ``since``.
            window = (None, until) if readings == "first" else (since, None)
            and_clauses = "".join(
                f"\n    AND {clause}" for clause in _run_window_clauses(*window)
            ) + _build_and_clauses(**history)
            in_view = " AND ".join(
                _build_filter_clauses(
                    **picks,
                    test_phase="all",
                    lot_expr="uut_lot_number",
                    profile_expr="profile_id",
                    station_expr="COALESCE(station_hostname, 'unknown')",
                    definition_expr="station_definition",
                    date_expr=_STATION_DAY,
                )
            )
            if any(value is not None for value in picks.values()):
                # Only a unit with a run in view can count, so only its history is ranked.
                and_clauses += (
                    f"\n    AND {_PPK_UNIT} IN (SELECT {_PPK_UNIT}"
                    " FROM (SELECT *, started_at AS run_started_at FROM runs)"
                    f" WHERE {in_view})"
                )
        source = _PPK_UNIT_READINGS_SQL.format(
            in_view=in_view or "TRUE", and_clauses=and_clauses + name_clause
        )
        sql = (
            self._in_one_unit(
                source,
                key=f"part, {_PPK_MEASURED}",
                numbers=("measurement_value", "limit_low", "limit_high"),
            )
            + _PPK_PICKED_SQL.format(
                measured=_PPK_MEASURED,
                order="DESC" if readings == "last" else "ASC",
                kept="TRUE" if readings == "all" else "pick = 1",
            )
            + _PPK_ROWS_SQL.format(
                source="kept",
                columns=(
                    "\n    step_path,\n    step_target,\n    input_set_code,"
                    f"\n    '{readings}' AS readings,"
                    "\n    ANY_VALUE(left_out) AS readings_left_out,"
                ),
                groups=", step_path, step_target, input_set_code",
                mean=_significant("AVG(measurement_value)"),
                sigma=_significant("STDDEV_SAMP(measurement_value)"),
                min_samples=int(min_samples),
            )
        )
        return self._with_conditions(self._query_dicts(sql))

    def _with_conditions(self, rows: list[dict[str, Any]]) -> list[PpkRow]:
        """Ppk rows with their conditions written out, from the codes of their input sets."""
        codes = sorted({row["input_set_code"] for row in rows})
        if not codes:
            return []
        listed = ", ".join(f"'{sql_escape(code)}'" for code in codes)
        texts = self._query_dicts(
            "SELECT input_set_code, ANY_VALUE(input_set) AS input_set FROM measurement_facts "
            f"WHERE input_set_code IN ({listed}) GROUP BY input_set_code"
        )
        sets = {
            found["input_set_code"]: parse_input_set(InputSetsCatalogRow(**found))
            for found in texts
        }
        labels = {code: set_label(info) for code, info in sets.items()}

        def shown(row: dict[str, Any]) -> tuple[Any, ...]:
            keys = ("step_path", "step_target", "measurement_name", "characteristic", "uut_pin")
            return (*(row[key] for key in keys), labels[row["input_set_code"]])

        # Sets that differ only in digits the short form drops would read the same.
        codes_shown: dict[tuple[Any, ...], set[str]] = {}
        for row in rows:
            codes_shown.setdefault(shown(row), set()).add(row["input_set_code"])
        out: list[PpkRow] = []
        for row in rows:
            code = row["input_set_code"]
            if len(codes_shown[shown(row)]) > 1:
                out.append(PpkRow(**row, conditions=set_label(sets[code], exact=True)))
            else:
                out.append(PpkRow(**row, conditions=labels[code]))
        return out

    @renamed_keywords(FILTER_RENAMES)
    def trend(
        self,
        *,
        uut_part_number: str | list[str] | None = None,
        station_hostname: str | list[str] | None = None,
        station_definition: str | list[str] | None = None,
        test_phase: str | list[str] | None = None,
        since: str | None = None,
        until: str | None = None,
        period: str = "day",
        uut_lot_number: str | list[str] | None = None,
        profile_id: str | list[str] | None = None,
        sequence_id: str | list[str] | None = None,
    ) -> list[TrendRow]:
        """Yield trend over time.

        Returns one row per (uut_part_number, station_hostname, station_definition, test_phase,
        sequence_id,
        period). ``total`` and ``yield_pct``
        count attempts (runs that passed, failed or errored).
        """
        where, range_where = self._yield_where(
            uut_part_number=uut_part_number,
            station_hostname=station_hostname,
            station_definition=station_definition,
            test_phase=test_phase,
            since=since,
            until=until,
            uut_lot_number=uut_lot_number,
            profile_id=profile_id,
            sequence_id=sequence_id,
        )
        sql = _TREND_SQL.format(
            period_expr=_period_col(period), where=where, range_where=range_where
        )
        return [TrendRow(**r) for r in self._query_dicts(sql)]

    @renamed_keywords(FILTER_RENAMES)
    def retest(
        self,
        *,
        uut_part_number: str | list[str] | None = None,
        station_hostname: str | list[str] | None = None,
        station_definition: str | list[str] | None = None,
        test_phase: str | list[str] | None = None,
        since: str | None = None,
        until: str | None = None,
        period: str = "day",
        uut_lot_number: str | list[str] | None = None,
        profile_id: str | list[str] | None = None,
        sequence_id: str | list[str] | None = None,
    ) -> list[RetestRow]:
        """Retest rates: the units that were attempted more than once.

        Returns one row per (uut_part_number, station_hostname, station_definition, test_phase,
        period). A unit is in
        the row of its first attempt, and counts once however many sequences it ran; it is retested
        when any of them was attempted again. ``station_hostname``, ``station_definition``,
        ``uut_lot_number``,
        ``profile_id``, ``since`` and ``until`` pick units by their first attempt; a picked unit's
        later attempts count even outside them.
        """
        where, range_where = self._yield_where(
            uut_part_number=uut_part_number,
            station_hostname=station_hostname,
            station_definition=station_definition,
            test_phase=test_phase,
            since=since,
            until=until,
            uut_lot_number=uut_lot_number,
            profile_id=profile_id,
            sequence_id=sequence_id,
        )
        sql = _RETEST_SQL.format(
            period_expr=_period_col(period), where=where, range_where=range_where
        )
        return [RetestRow(**r) for r in self._query_dicts(sql)]

    @renamed_keywords(FILTER_RENAMES)
    def time_loss(
        self,
        *,
        uut_part_number: str | list[str] | None = None,
        station_hostname: str | list[str] | None = None,
        station_definition: str | list[str] | None = None,
        test_phase: str | list[str] | None = None,
        since: str | None = None,
        until: str | None = None,
        period: str = "day",
        uut_lot_number: str | list[str] | None = None,
        profile_id: str | list[str] | None = None,
        sequence_id: str | list[str] | None = None,
    ) -> list[TimeLossRow]:
        """Time lost to failures and errors.

        Returns one row per (uut_part_number, station_hostname, station_definition, test_phase,
        period), over every run
        that has ended, also one without a reading.
        """
        where = _build_where(
            uut_part_number=uut_part_number,
            station_hostname=station_hostname,
            station_definition=station_definition,
            test_phase=self._effective_phase(
                uut_part_number,
                station_hostname,
                station_definition,
                test_phase,
                since,
                until,
                uut_lot_number,
                profile_id,
                sequence_id,
            ),
            uut_lot_number=uut_lot_number,
            profile_id=profile_id,
            sequence_id=sequence_id,
        )
        window = window_clauses(since, until, day_expr=_STATION_DAY)
        sql = _TIME_LOSS_SQL.format(
            period_expr=_period_col(period),
            sequence_expr=sequence_expr(),
            window=f"WHERE {' AND '.join(window)}" if window else "",
            where=where,
        )
        return [TimeLossRow(**r) for r in self._query_dicts(sql)]

    # ------------------------------------------------------------------
    # Parametric viewer — generic Y/X query over measurements
    # ------------------------------------------------------------------

    def describe_columns(self) -> ColumnSchema:
        """Return the plottable column schema — curated fixed columns plus role-keyed fields.

        Fixed columns are operator-meaningful (excludes identity/admin columns).
        Dynamic fields are sourced from the ``measurement_io_schema`` catalog and
        grouped by ``(role, name)`` with their observed ``value_type`` set.
        """
        fixed = [
            FixedColumnDescriptor(name=name, column_type=col_type)
            for name, col_type in _PLOTTABLE_FIXED_COLUMNS
        ]
        raw_fields = self._query_dicts(
            "SELECT role, name, value_type FROM measurement_io_schema"
            " WHERE role IS NOT NULL AND name IS NOT NULL"
        )
        by_key: dict[tuple[str, str], list[str]] = {}
        for row in raw_fields:
            key = (str(row["role"]), str(row["name"]))
            vt = str(row["value_type"]) if row.get("value_type") else ""
            by_key.setdefault(key, [])
            if vt and vt not in by_key[key]:
                by_key[key].append(vt)
        fields = [
            DynamicFieldDescriptor(role=FieldRole(role), name=name, value_types=vts)
            for (role, name), vts in by_key.items()
        ]
        return ColumnSchema(fixed=fixed, fields=fields)

    def _resolve_eav_field(
        self,
        selector: str | FieldRef,
        joins: _EAVJoins,
        filters: FilterSet | None = None,
    ) -> str:
        """Resolve a selector to a SQL column expression, registering any EAV join.

        A bare ``str`` from ``_resolve_selector`` is a fixed infrastructure
        column — returned as ``m.<col>`` directly. A ``FieldRef`` with role
        MEASUREMENT maps to ``m.measurement_value`` and registers a
        ``measurement_name`` predicate on ``joins`` so the query scopes to
        that measurement (e.g. ``parametric(y="v_rail")`` returns only v_rail
        rows). A bare fixed column resolved as a plain ``str`` gets no
        predicate. Input/output FieldRefs get a typed EAV join; type
        coherence is checked when ``value_type`` is not specified.

        ``filters`` is forwarded to ``_resolve_value_type`` so ambiguity is
        judged within the caller's active filter scope, not globally.
        """
        resolved = _resolve_selector(selector)
        if isinstance(resolved, str):
            _safe_ident(resolved)
            return f"m.{resolved}"

        ref = resolved
        if ref.role is FieldRole.MEASUREMENT:
            joins.add_meas_name_predicate(ref.name)
            return "m.measurement_value"

        # input/output: check type coherence if value_type not specified
        if ref.value_type is None:
            vt = self._resolve_value_type(ref, filters=filters)
            ref = FieldRef(role=ref.role, name=ref.name, value_type=vt)

        alias = joins.register(ref)
        return _eav_typed_expr(ref, alias)

    def _resolve_value_type(
        self,
        ref: FieldRef,
        filters: FilterSet | None = None,
    ) -> str | None:
        """Resolve the value_type for a (role, name) pair within the active filter scope.

        Returns ``None`` when the field has no rows in its role's table
        (``inputs``/``outputs``) within the filtered scope (the query will
        yield empty results — correct absence-as-empty behaviour). Raises
        ``ValueError`` when multiple value_types are present within the scope
        (ambiguity requires the caller to supply an explicit ``value_type=``
        on ``FieldRef``).

        ``filters`` scopes the lookup via a join on ``measurements`` so a field
        that is mixed-type globally but uniform within the user's active filter
        (e.g. a date range or part filter) resolves cleanly without raising.
        """
        table = _ROLE_TABLE[ref.role]
        filter_clauses = _filter_clauses(filters)
        if filter_clauses:
            filter_join = f" JOIN measurements m ON {_VECTOR_KEY.format(a=table)}"
            filter_where = " AND ".join(filter_clauses)
            sql = (
                f"SELECT value_type, COUNT(*) AS cnt"
                f" FROM {table}{filter_join}"
                f" WHERE {table}.name = '{sql_escape(ref.name)}'"
                f"   AND {filter_where}"
                f" GROUP BY value_type"
            )
        else:
            sql = (
                f"SELECT value_type, COUNT(*) AS cnt"
                f" FROM {table}"
                f" WHERE name = '{sql_escape(ref.name)}'"
                f" GROUP BY value_type"
            )
        rows = self._query_dicts(sql)
        if not rows:
            return None
        if len(rows) == 1:
            vt = rows[0]["value_type"]
            return str(vt) if vt else None
        breakdown = ", ".join(f"{r['value_type']} ({r['cnt']})" for r in rows)
        raise ValueError(
            f"{ref.role.value} {ref.name!r} has {len(rows)} value_types in scope: "
            f"{breakdown}. Specify value_type= on FieldRef to disambiguate."
        )

    def parametric(
        self,
        *,
        y: str | FieldRef,
        x: str | FieldRef,
        filters: FilterSet | None = None,
        group_by: str | FieldRef | None = None,
        limit: int = 5000,
        include_incomplete: bool = False,
    ) -> list[ParametricRow]:
        """Y vs X scatter/line points over measurements, optionally split by ``group_by``.

        Returns ``ParametricRow`` per measurement. Scatter vs line is a render
        choice — pass the same points to either. ``group_by`` accepts a bare
        string (fixed column name) or a ``FieldRef`` for EAV role fields.
        ``y`` and ``x`` accept a bare string (measurement shorthand) or an
        explicit ``FieldRef``.

        ``include_incomplete`` (default ``False``) excludes measurements whose
        owning run has not finalized. UI live views pass ``True``.
        """
        joins = _EAVJoins()
        y_col = self._resolve_eav_field(y, joins, filters=filters)
        x_col = self._resolve_eav_field(x, joins, filters=filters)
        group_col: str | None = None
        if group_by is not None:
            if isinstance(group_by, FieldRef):
                group_col = self._resolve_eav_field(group_by, joins, filters=filters)
            else:
                _safe_ident(group_by)
                group_col = f"m.{group_by}"

        clauses = [f"{y_col} IS NOT NULL", f"{x_col} IS NOT NULL"]
        if not include_incomplete:
            clauses.append("m.run_outcome IS NOT NULL")
        clauses.extend(joins.meas_name_clauses())
        clauses.extend(_filter_clauses(filters))
        where = " WHERE " + " AND ".join(clauses)
        base = "measurements"
        frm = f"{base} m{joins.join_sql()}"
        group_expr = group_col if group_col else "''"
        sql = f"""
        SELECT
            {x_col} AS x,
            {y_col} AS y,
            {group_expr} AS "group"
        FROM {frm}{where}
        LIMIT {int(limit)}
        """
        return [ParametricRow(**row) for row in self._query_dicts(sql)]

    def histogram(
        self,
        *,
        field: str | FieldRef,
        bins: int = 30,
        group_by: str | FieldRef | None = None,
        filters: FilterSet | None = None,
    ) -> list[HistogramRow]:
        """Distribution of one field's values, bucketed into ``bins`` bins.

        Returns one ``HistogramRow`` per (bin, group) with ``y`` = count and
        ``x`` = bin midpoint. ``field`` accepts a bare string (measurement
        shorthand) or an explicit ``FieldRef``. ``group_by`` accepts a bare
        string (fixed column name) or a ``FieldRef`` for EAV role fields.

        Measured values are converted to the unit of the latest reading; a unit
        that doesn't convert to it has bins of its own, with that unit.
        """
        joins = _EAVJoins()
        field_col = self._resolve_eav_field(field, joins, filters=filters)
        group_col: str | None = None
        if group_by is not None:
            if isinstance(group_by, FieldRef):
                group_col = self._resolve_eav_field(group_by, joins, filters=filters)
            else:
                _safe_ident(group_by)
                group_col = f"m.{group_by}"

        # NaN and infinity have no bin (and isfinite(NULL) is not true).
        clauses = [f"isfinite({field_col})", "m.run_outcome IS NOT NULL"]
        clauses.extend(joins.meas_name_clauses())
        clauses.extend(_filter_clauses(filters))
        where = " WHERE " + " AND ".join(clauses)
        base = "measurements"
        frm = f"{base} m{joins.join_sql()}"
        group_expr = group_col if group_col else "''"
        # Only a measured value has a unit of its own to convert from.
        measured = field_col == "m.measurement_value"
        unit_col = "m.measurement_unit" if measured else "NULL::VARCHAR"
        readings = f"""
            SELECT m.measurement_name, {field_col} AS value, {group_expr} AS "group",
                {unit_col} AS measurement_unit,
                COALESCE(m.measured_at, m.run_started_at) AS taken_at
            FROM {frm}{where}
        """

        sql = f"""
        {self._in_one_unit(readings, key="measurement_name", numbers=("value",))},
        stats AS (
            SELECT measurement_unit, MIN(value) AS lo, MAX(value) AS hi
            FROM in_one_unit
            GROUP BY measurement_unit
        ),
        bucketed AS (
            SELECT
                LEAST(
                    CAST(FLOOR((value - stats.lo)
                        / NULLIF((stats.hi - stats.lo) / {int(bins)}, 0)) AS INTEGER),
                    {int(bins) - 1}
                ) AS bin,
                stats.lo AS lo, stats.hi AS hi,
                stats.measurement_unit,
                "group"
            FROM in_one_unit AS r
            JOIN stats ON stats.measurement_unit IS NOT DISTINCT FROM r.measurement_unit
        )
        SELECT
            bin,
            lo + (bin + 0.5) * (hi - lo) / {int(bins)} AS x,
            COUNT(*) AS y,
            "group",
            measurement_unit
        FROM bucketed
        GROUP BY bin, lo, hi, "group", measurement_unit
        ORDER BY measurement_unit, "group", bin
        """
        return [HistogramRow(**row) for row in self._query_dicts(sql)]

    def latest_run_limits(
        self,
        *,
        x: str | FieldRef,
        filters: FilterSet | None = None,
    ) -> list[LimitBandRow]:
        """Limit envelope from the most recent run, keyed by the chart's X.

        Meaningful only when ``filters`` scope to a single
        ``measurement_name`` (the caller checks). Picks the latest
        finalized run that carries limits for the scoped rows, then
        returns its ``(x, limit_low, limit_high)`` — one row per distinct
        X, ordered by X. A condition-indexed limit renders as a step
        band; a constant limit collapses to a flat one.
        """
        joins = _EAVJoins()
        x_col = self._resolve_eav_field(x, joins, filters=filters)
        clauses = [f"{x_col} IS NOT NULL", "m.run_outcome IS NOT NULL"]
        clauses.extend(joins.meas_name_clauses())
        clauses.extend(_filter_clauses(filters))
        where = " WHERE " + " AND ".join(clauses)
        base = "measurements"
        frm = f"{base} m{joins.join_sql()}"
        sql = f"""
        WITH latest AS (
            SELECT m.run_id AS run_id
            FROM {frm}{where}
              AND (m.limit_low IS NOT NULL OR m.limit_high IS NOT NULL)
            ORDER BY m.run_started_at DESC
            LIMIT 1
        )
        SELECT
            {x_col} AS x,
            MAX(m.limit_low) AS low,
            MAX(m.limit_high) AS high
        FROM {frm}{where}
          AND m.run_id = (SELECT run_id FROM latest)
        GROUP BY {x_col}
        ORDER BY {x_col}
        """
        return [LimitBandRow(**row) for row in self._query_dicts(sql)]

    def input_set_cells(self, request: InputSetCellsRequest) -> list[InputSetCell]:
        """Cells of one measurement identity over a window of station days.

        A station day is the local calendar date at the station that ran the measurement;
        ``request.since`` and ``request.until`` are those dates, passed through unconverted
        (a run with no recorded offset counts on its UTC day).

        Reads the local ``measurements_day_summary`` view (a plain view over the ingested
        measurement rows) and folds its day rows across the window, one cell per input set,
        scope, outcome, attempt and limit set. Final attempts only unless
        ``request.include_retried``."""
        sql = input_set_cells_select(request, "measurements_day_summary")
        return [InputSetCell.model_validate(row) for row in self._query_dicts(sql)]

    def input_set_days(self, request: InputSetCellsRequest) -> list[MeasurementDaySummaryRow]:
        """The cells of :meth:`input_set_cells` one station day at a time: the day rows of the
        local ``measurements_day_summary`` view under the same filters (no default phase
        filter, final attempts unless ``request.include_retried``), unfolded, oldest day
        first. A cell's trend is its rows across the days."""
        sql = input_set_days_select(request, "measurements_day_summary")
        return [MeasurementDaySummaryRow.model_validate(row) for row in self._query_dicts(sql)]

    def input_sets(self, identity: MeasurementIdentity) -> list[InputSetsCatalogRow]:
        """The input sets seen on one measurement identity: each one's short code (the
        ``input_set_code`` a cell carries) and its full canonical set, a JSON list of
        input entries (name, pin, typed value, unit). Read from the local
        ``input_sets_catalog`` view; count-free and all-time."""
        sql = input_sets_for_identity_select(identity, "input_sets_catalog")
        return [InputSetsCatalogRow.model_validate(row) for row in self._query_dicts(sql)]

    @renamed_keywords(_PART_AND_STATION)
    def measurement_identities(
        self,
        *,
        uut_part_number: str | None = None,
        station_hostname: str | None = None,
        station_definition: str | None = None,
    ) -> list[MeasurementCombinationsCatalogRow]:
        """The measurement identities (step, name, characteristic ID, pin) seen on each part,
        hostname and station definition, narrowed to ``uut_part_number``, ``station_hostname`` and
        ``station_definition`` when given.
        Count-free and all-time; the picker's catalog."""
        sql = local_measurement_combinations_select(
            part=uut_part_number,
            station=station_hostname,
            station_definition=station_definition,
            measurements="measurements_materialized",
            runs="runs_materialized",
        )
        return [
            MeasurementCombinationsCatalogRow.model_validate(row) for row in self._query_dicts(sql)
        ]

    @renamed_keywords(_PART_AND_STATION)
    def station_day_label(
        self,
        *,
        uut_part_number: str | list[str] | None = None,
        station_hostname: str | list[str] | None = None,
        station_definition: str | list[str] | None = None,
        since: str | None = None,
        until: str | None = None,
    ) -> StationDayLabel:
        """The label for the station days of the runs of ``uut_part_number``,
        ``station_hostname`` and ``station_definition`` (each a value or a list of values; each
        narrows when given and
        non-empty; exact match) whose station day falls in ``since`` .. ``until``
        (``YYYY-MM-DD``, inclusive; the same station days as the view's window):
        ``Day (station time, America/Los_Angeles)`` for one zone name,
        ``Day (station time, UTC−07:00)`` for one offset and no name, ``Day (station
        time)`` for offsets that differ across a DST change, ``Day (each station's local
        time)`` for several zones, and ``UTC day`` when none of the runs recorded an offset.
        When only some runs recorded one, ``; older runs in UTC`` ends the parenthesis
        (``Day (station time, America/Los_Angeles; older runs in UTC)``). Runs outside the window
        add nothing, so older runs before ``since`` do not add that suffix. All-time when no
        bound is given."""
        sql = local_station_time_select(
            part=uut_part_number,
            station=station_hostname,
            station_definition=station_definition,
            runs="runs",
            since=since or None,
            until=until or None,
        )
        rows = [StationTimeRow.model_validate(row) for row in self._query_dicts(sql)]
        return station_day_label(rows)

    def _include_value_type(
        self, request: InputSetValuesRequest, ref: FieldRef, index: int
    ) -> str | None:
        """The ``value_type`` of an ``include`` field on the vectors the request picks: ``None``
        when none of them holds the field. Raises :class:`IncludeFieldTypeError` when they hold
        it under more than one type."""
        table = "inputs" if ref.role is FieldRole.INPUT else "outputs"
        rows = self._query_dicts(
            local_input_set_include_types_select(request, table=table, name=ref.name)
        )
        if len(rows) > 1:
            breakdown = ", ".join(f"{r['value_type']} ({r['cnt']})" for r in rows)
            raise IncludeFieldTypeError(
                f"include {ref.role.value} {ref.name!r} has {len(rows)} value_types on the "
                f"requested rows: {breakdown}. Give a value_type on that include entry.",
                index=index,
            )
        vt = rows[0]["value_type"] if rows else None
        return str(vt) if vt else None

    def input_set_values(
        self, request: InputSetValuesRequest, *, with_run_id: str | None = None
    ) -> list[InputSetValueRow]:
        """The raw measurement rows of one input set (``request.input_set_code``).

        The rows behind one cell of :meth:`input_set_cells` (its input set, outcome and limit
        set), in the local ``measurements`` view's row shape, read from the ingested tables
        over the window or, with ``request.day``, one station day of it. Final attempts only
        unless ``request.include_retried``; each row's ``attempt`` is ``final`` or
        ``retried``. Finalized runs only.
        ``request.include`` adds each named input / output value of the row's vector to the
        row's ``inputs`` / ``outputs`` (the typed ``inputs`` / ``outputs`` tables, joined per
        field like :meth:`parametric`). Rehearsals are left out; ``with_run_id`` names a run
        whose rows come back even when it is one."""
        joins = _EAVJoins()
        included: list[tuple[str, FieldRef]] = []  # (result column, ref)
        whole: set[str] = set()  # the columns of whole numbers, read as digits to stay exact
        nested: set[str] = set()  # the columns of lists and dicts, read as their JSON text
        select = ""
        for i, ref in enumerate(request.include or []):
            column = f"include_{i}"
            vt = ref.value_type or self._include_value_type(request, ref, index=i)
            if vt is None:  # the field is on none of the picked rows: null, key present
                expr = "CAST(NULL AS DOUBLE)"
            else:
                typed = ref.model_copy(update={"value_type": vt})
                alias = joins.register(typed)
                if vt == "int":
                    expr = f"COALESCE(CAST({alias}.value_int AS VARCHAR), {alias}.value_str)"
                    whole.add(column)
                elif is_json_kind(vt):
                    expr = f"{alias}.value_json"
                    nested.add(column)
                else:
                    expr = _eav_typed_expr(typed, alias)
            select += f", {expr} AS {column}"
            included.append((column, ref))
        sql = local_input_set_values_select(
            request, extra_select=select, extra_joins=joins.join_sql(), with_run_id=with_run_id
        )
        rows: list[InputSetValueRow] = []
        for raw in self._query_dicts(sql):
            values: dict[str, dict[str, Any]] = {"input": {}, "output": {}}
            for column, ref in included:
                value = raw.pop(column)
                if column in whole:
                    value = int_value(None, value)
                elif column in nested and value is not None:
                    value = loads_numbers(value)
                values[ref.role.value][ref.name] = value
            rows.append(
                InputSetValueRow.model_validate(
                    {**raw, "inputs": values["input"], "outputs": values["output"]}
                )
            )
        return rows

    def distinct_values(
        self,
        column: str,
        *,
        role: FieldRole | str | None = None,
        filters: FilterSet | None = None,
        exclude_self: bool = True,
        limit: int = 500,
    ) -> list[FacetOption]:
        """Return distinct values for ``column`` with their counts.

        With ``exclude_self=True`` (Tableau-style cross-filter), the
        column being enumerated is dropped from the WHERE clause —
        otherwise selecting one value would collapse the option list
        to that one value.

        ``role`` selects the ``inputs``/``outputs`` table (the table IS the
        role — projection-normalization, 0.3.1) when ``column`` is ``"name"``
        — use it to enumerate only input or output field names.

        Counts are aggregated so the UI can show "PN-100 (12,304)" —
        useful for spotting which buckets actually have data.
        """
        col = facet_sql_expr(column) or _safe_ident(column)
        if role is not None:
            role_val = FieldRole(role) if isinstance(role, str) else role
            table = _ROLE_TABLE[role_val]
            scoped = _filters_excluding(filters, column) if exclude_self else filters
            filter_clauses = _filter_clauses(scoped)
            clauses = [f"{col} IS NOT NULL", *filter_clauses]
            # inputs/outputs have no run-level columns; join measurements
            # to apply FilterSet predicates when filters are present.
            join_sql = (
                f" JOIN measurements m ON {_VECTOR_KEY.format(a=table)}" if filter_clauses else ""
            )
            dyn_where = " WHERE " + " AND ".join(clauses)
            sql = f"""
            SELECT {col} AS value, COUNT(*) AS count
            FROM {table}{join_sql}{dyn_where}
            GROUP BY {col}
            ORDER BY count DESC, value ASC
            LIMIT {int(limit)}
            """
        else:
            scoped = _filters_excluding(filters, column) if exclude_self else filters
            clauses = [f"{col} IS NOT NULL", *_filter_clauses(scoped)]
            where = " WHERE " + " AND ".join(clauses)
            sql = f"""
            SELECT {col} AS value, COUNT(*) AS count
            FROM measurements{where}
            GROUP BY {col}
            ORDER BY count DESC, value ASC
            LIMIT {int(limit)}
            """
        return [
            FacetOption(value=str(row["value"]), count=int(row["count"]))
            for row in self._query_dicts(sql)
        ]

    def summary_counts(self, *, filters: FilterSet | None = None) -> SummaryCounts:
        """Cardinality stats for the filter section's badge.

        One round-trip; empty result on no-data is zeros across the
        board so the UI can render unconditionally.
        """
        clauses = _filter_clauses(filters)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        sql = f"""
        SELECT
            COUNT(*) AS total_rows,
            COUNT(DISTINCT run_id) AS distinct_runs,
            COUNT(DISTINCT measurement_name) AS distinct_measurements,
            COUNT(DISTINCT COALESCE(uut_part_number, 'unknown')) AS distinct_parts
        FROM measurement_facts{where}
        """
        rows = self._query_dicts(sql)
        if not rows:
            return SummaryCounts(
                total_rows=0,
                distinct_runs=0,
                distinct_measurements=0,
                distinct_parts=0,
            )
        return SummaryCounts(**rows[0])
